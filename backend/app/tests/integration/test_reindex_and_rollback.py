"""REINDEX INDEX_ONLY + 批次回退集成测试（批 3b Task 5，真实 PG + 打桩外部世界）。

覆盖（brief §Step 1 四组）：

1. **REINDEX_INDEX 只跑 INDEX**：seed 有 READY parse_run 的文档 →
   ``kind=REINDEX_INDEX`` → **无新 parse_run**（计数断言）+ 新 index_run
   （run_no 前进、溯源沿用目标 parse_run）→ 走发布链 VERIFIED + 指针前进
   （同版本 REINDEX 场景；既有 ``kind=REINDEX`` 完整管线语义不变，见
   ``test_document_versions_api``）；
2. **回退**：三批次（run1 被 run3 取代 ⇒ RETIRED + 数据删；run2 窗口内）→
   回退到窗口内批次成功（指针切换 + 开关 v2 态检索返回旧批内容）+
   RETIRED 批次显式目标 ⇒ 409 不可复活 + 无 VERIFIED 可回退 ⇒ 409；
3. **REINDEX 后 v1 行为**（契约不变：删旧写新照旧，chunk_id 旧口径）；
4. **REINDEX 幂等**：活动任务重复触发 ⇒ deduplicated（job 去重语义照既有）；
   完成后再触发 ⇒ 新 job（SUCCEEDED 不是活动态）。

打桩形态（照 ``test_index_publish_chain``）：Milvus v1/v2 函数 + 读源 +
embedding；解析走真实 ``parse_document``（text/plain 纯文本，单块单 chunk）；
落库全真。
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.document_pipeline_models import (
    INDEX_RUN_STATE_RETIRED,
    INDEX_RUN_STATE_VERIFIED,
    DocumentIndexRun,
    DocumentParseRun,
    DocumentProcessingJob,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule
from app.services.document_index_publish_service import (
    rollbackToVerifiedRun,
    verifyAndPublishIndexRun,
)
from app.services.rag_service import RagService
from app.workers.document_worker import runOnce

_PATH = "/api/v1/documents/upload-async"
_JOBS_PATH = "/api/v1/documents/{catalogId}/jobs"
_ROLLBACK_PATH = "/api/v1/documents/{catalogId}/index-runs/rollback"
_BUCKET = "qa-knowledge-sources"
_TXT_MIME = "text/plain"
_WORKER_ID = "worker-reindex-rollback"

ADMIN = {"X-User-Id": "reindex-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "reindex-viewer", "X-User-Roles": "viewer"}


# ---------------------------------------------------------------------------
# 打桩（外部世界；照 test_index_publish_chain 同款形态）
# ---------------------------------------------------------------------------


class _FakeMinio:
    """最小 MinIO 替身（upload-async 归档路径需要；内容不被读源消费）。"""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def bucket_exists(self, bucket: str) -> bool:
        return True

    def make_bucket(self, bucket: str) -> None:
        return None

    def stat_object(self, bucket: str, objectName: str) -> Any:
        if (bucket, objectName) not in self.objects:
            raise RuntimeError("NoSuchKey: not found")
        return SimpleNamespace(size=len(self.objects[(bucket, objectName)]))

    def put_object(self, bucket, objectName, data, length=None, content_type=None) -> None:
        content = data.read() if hasattr(data, "read") else bytes(data)
        self.objects[(bucket, objectName)] = content

    def remove_object(self, bucket: str, objectName: str) -> None:
        self.objects.pop((bucket, objectName), None)


@pytest.fixture(autouse=True)
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeMinio]:
    fake = _FakeMinio()
    monkeypatch.setattr("app.infrastructure.object_storage._getClient", lambda: fake)
    yield fake


@pytest.fixture
def asyncEnabled(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.config import getSettings

    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
    monkeypatch.setenv("PARSE_ENGINE_URL", "")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


class _V1Recorder:
    """v1 三函数替身：记录删旧写新调用（契约断言用）。"""

    def __init__(self) -> None:
        self.queries: list[str] = []
        self.deletes: list[str] = []
        self.inserts: list[list[dict[str, Any]]] = []

    def query(self, documentId: str) -> list[dict[str, Any]]:
        self.queries.append(documentId)
        return [{"placeholder": True}]  # 非空 ⇒ 走删旧分支

    def delete(self, documentId: str) -> None:
        self.deletes.append(documentId)

    def insert(self, records: list[dict[str, Any]]) -> int:
        self.inserts.append([dict(r) for r in records])
        return len(records)


class _V2Stub:
    """Milvus v2 替身：按 index_run_id 记账 insert/query/delete。"""

    def __init__(self) -> None:
        self.recordsByRun: dict[int, list[dict[str, Any]]] = {}
        self.deletedRunIds: list[int] = []

    def insert(self, records: list[dict[str, Any]]) -> int:
        for record in records:
            self.recordsByRun.setdefault(record["index_run_id"], []).append(record)
        return len(records)

    def query(self, expr: str, *, outputFields: list[str], limit: int = 10) -> list[dict[str, Any]]:
        import re

        match = re.search(r"index_run_id == (\d+)", expr)
        runId = int(match.group(1)) if match else -1
        return [dict(r) for r in self.recordsByRun.get(runId, [])][:limit]

    def deleteByRun(self, indexRunId: int) -> None:
        self.deletedRunIds.append(indexRunId)
        self.recordsByRun.pop(indexRunId, None)


@pytest.fixture()
def stubV1(monkeypatch: pytest.MonkeyPatch) -> _V1Recorder:
    """打桩 v1 三函数（真实 v1 集合 1024 维，与 2 维替身 embedding 不匹配）。"""
    import app.infrastructure.milvus_client as milvusModule

    rec = _V1Recorder()
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", rec.query)
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", rec.delete)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", rec.insert)
    return rec


@pytest.fixture()
def stubV2(monkeypatch: pytest.MonkeyPatch, fakeMinio: _FakeMinio) -> _V2Stub:
    """打桩 Milvus v2 三函数 + 读源 / embedding（对账重试退避在 stub 路径关闭）。"""
    import app.infrastructure.milvus_client as milvusModule
    import app.services.document_index_publish_service as publishModule
    import app.services.document_source_service as sourceModule
    import app.services.rag_service as ragModule

    async def fakeReadSource(storageUrl: str | None) -> bytes | None:
        # 返回该 storageUrl 实际归档的字节：Worker 读源后会用
        # ``verifySourceBytes`` 回验 ``document_version.sha256``（批 5b）。
        # 旧实现恒返 b"announcement-bytes"，换版 B / 未来生效（不同内容）
        # 会因哈希不一致被判 FAILED。
        if not storageUrl:
            return None
        objectName = sourceModule.objectNameFromStorageUrl(storageUrl)
        return fakeMinio.objects.get((_BUCKET, objectName)) if objectName else None

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1] * 2

    stub = _V2Stub()
    monkeypatch.setattr(sourceModule, "readSourceBytes", fakeReadSource)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    # v1 三函数同打桩（真实 v1 集合 1024 维，与本替身 2 维 embedding 不匹配；
    # 用例要断言 v1 契约时再叠 stubV1 夹具覆盖为记录器）
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda documentId: None)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda records: len(records))
    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", stub.insert)
    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", stub.query)
    monkeypatch.setattr(milvusModule, "deleteDocumentChunksV2ByRun", stub.deleteByRun)
    monkeypatch.setattr(publishModule, "RECONCILE_ATTEMPTS", 1)
    return stub


@pytest.fixture
def v2Mode(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """检索开关切 v2（回退后的检索内容断言用 Task 4 的开关态）。"""
    monkeypatch.setenv("DOCUMENT_VECTOR_COLLECTION", "v2")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


@pytest.fixture
def stubV2Search(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """searchDocumentChunksV2（检索路径）替身：返回预置命中行。

    与 ``_V2Stub``（写入/对账路径）互不干扰——rag_service 顶层 import 的
    绑定目标独立打桩。
    """
    holder: dict[str, Any] = {"hits": []}

    def _search(
        queryEmbedding: list[float],
        *,
        securityLevel: str | None = None,
        clearanceLevels: list[str] | None = None,
        topK: int = 5,
        documentIds: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        return list(holder["hits"][:topK])

    monkeypatch.setattr("app.services.rag_service.searchDocumentChunksV2", _search)
    return holder


# ---------------------------------------------------------------------------
# 复用助手（照 test_index_publish_chain 同款）
# ---------------------------------------------------------------------------


def _seedRecords(
    stub: _V2Stub,
    runId: int,
    count: int,
    documentId: str,
    *,
    versionId: int,
    runNo: int,
) -> None:
    """预置可读的 v2 记录（字段与生产同形）。

    ⚠️ 必须带 ``chunk_id``（``v{versionId}r{runNo}s{seq:04d}``）：发布链的对账
    会**逐条比对片段集合**（P0-02 T04 / C03）⇒ 替身缺这个字段会被判「集合不符」。
    """
    stub.recordsByRun[runId] = [
        {
            "vector_id": f"i{runId}s{seq:04d}",
            "index_run_id": runId,
            "version_id": versionId,
            "document_id": documentId,
            "chunk_id": f"v{versionId}r{runNo}s{seq:04d}",
            "chunk_sequence": seq,
            "page_number": seq,
        }
        for seq in range(1, count + 1)
    ]


async def _upload(client: AsyncClient, *, key: str) -> dict:
    resp = await client.post(
        _PATH,
        files={"file": ("供应商公告.txt", b"announcement-bytes", _TXT_MIME)},
        data={"documentType": "SOP", "processingMode": "INDEX"},
        headers={"Idempotency-Key": key},
    )
    assert resp.status_code == 202, resp.text
    return resp.json()


async def _runWorker() -> str:
    return await runOnce(dbModule.getSessionFactory(), workerId=_WORKER_ID)


async def _loadChain(
    session: AsyncSession, catalogId: int
) -> tuple[DocumentCatalog, DocumentVersion, DocumentIndexRun]:
    catalog = await session.get(DocumentCatalog, catalogId)
    assert catalog is not None
    version = (
        (await session.execute(select(DocumentVersion).where(DocumentVersion.catalog_id == catalogId)))
        .scalars()
        .one()
    )
    indexRun = (
        (
            await session.execute(
                select(DocumentIndexRun)
                .where(DocumentIndexRun.version_id == version.id)
                .order_by(DocumentIndexRun.run_no.desc())
                .limit(1)
            )
        )
        .scalars()
        .one()
    )
    return catalog, version, indexRun


async def _insertRun(
    *,
    versionId: int | None,
    parseRunId: int | None,
    runNo: int,
    expectedCount: int,
    state: str = "WRITTEN",
) -> int:
    from app.config import getSettings

    async with dbModule.getSessionFactory()() as session:
        run = DocumentIndexRun(
            version_id=versionId,
            parse_run_id=parseRunId,
            run_no=runNo,
            model_id=getSettings().embeddingModel,
            chunk_profile="stub-profile",
            expected_count=expectedCount,
            written_count=expectedCount,
            state=state,
        )
        session.add(run)
        await session.commit()
        return run.id


async def _runState(runId: int) -> tuple[str | None, str | None]:
    from sqlalchemy import text as sqlText

    async with dbModule.getSessionFactory()() as session:
        row = (
            await session.execute(
                sqlText("SELECT state, error_code FROM document_index_run WHERE id = :id"),
                {"id": runId},
            )
        ).one()
    return row.state, row.error_code


async def _pointerOf(catalogId: int) -> int | None:
    from sqlalchemy import text as sqlText

    async with dbModule.getSessionFactory()() as session:
        return (
            await session.execute(
                sqlText("SELECT published_index_run_id FROM document_catalog WHERE id = :id"),
                {"id": catalogId},
            )
        ).scalar_one_or_none()


async def _parseRunCount(versionId: int) -> int:
    async with dbModule.getSessionFactory()() as session:
        rows = (
            (
                await session.execute(
                    select(DocumentParseRun.id).where(DocumentParseRun.version_id == versionId)
                )
            )
            .scalars()
            .all()
        )
    return len(rows)


async def _triggerReindex(
    client: AsyncClient, catalogId: int, *, key: str, kind: str = "REINDEX_INDEX"
) -> dict:
    resp = await client.post(
        _JOBS_PATH.format(catalogId=catalogId),
        headers=ADMIN,
        json={"kind": kind, "idempotencyKey": key},
    )
    assert resp.status_code == 202, resp.text
    return resp.json()


async def _searchV2(topK: int = 5) -> list[dict]:
    """全新会话跑 v2 检索（生产请求同形态；避免测试会话身份映射陈旧指针）。"""
    async with dbModule.getSessionFactory()() as session:
        return await RagService().searchDocuments("查询", session=session, top_k=topK)


# ---------------------------------------------------------------------------
# (1) REINDEX_INDEX：无新 parse_run + 新 index_run 走发布链 + 指针前进
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reindex_index_only_skips_parse_and_publishes(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """REINDEX_INDEX：沿用 READY parse_run ⇒ 无新 parse_run；发布链与首次索引一致。"""
    receipt = await _upload(client, key="reindex-idx-basic")
    assert await _runWorker() == "succeeded"
    catalog, version, run1 = await _loadChain(dbSession, receipt["id"])
    assert (await _runState(run1.id))[0] == INDEX_RUN_STATE_VERIFIED
    assert await _pointerOf(catalog.id) == run1.id
    assert await _parseRunCount(version.id) == 1

    result = await _triggerReindex(client, catalog.id, key="reindex-idx-1")
    assert result["deduplicated"] is False
    assert await _runWorker() == "succeeded"

    # 无新 parse_run（计数断言——REINDEX 只跑 INDEX 的核心语义）
    assert await _parseRunCount(version.id) == 1
    # 新 index_run：run_no 前进、溯源沿用目标 parse_run、走发布链 VERIFIED
    run2 = (
        (
            await dbSession.execute(
                select(DocumentIndexRun)
                .where(DocumentIndexRun.version_id == version.id)
                .order_by(DocumentIndexRun.run_no.desc())
                .limit(1)
            )
        )
        .scalars()
        .one()
    )
    assert run2.id != run1.id
    assert run2.run_no == 2
    assert run2.parse_run_id == run1.parse_run_id
    assert (await _runState(run2.id)) == (INDEX_RUN_STATE_VERIFIED, None)
    # 同版本 REINDEX 场景：指针前进到新批次（run id 单调前进守卫放行）
    assert await _pointerOf(catalog.id) == run2.id

    job = await dbSession.get(DocumentProcessingJob, result["jobId"])
    assert job is not None
    assert job.state == "SUCCEEDED"
    assert job.kind == "INDEX_ONLY"
    assert job.stage == "INDEX"


# ---------------------------------------------------------------------------
# (2) 回退：窗口内批次成功（指针切换 + v2 态检索返回旧批内容）；RETIRED ⇒ 409
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rollback_to_verified_run_in_retention_window(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
    stubV2Search: dict[str, Any],
    v2Mode: None,
) -> None:
    """run3 取代 run1（RETIRED+删数据）后回退到窗口内的 run2：指针切换 + 检索回旧批。"""
    receipt = await _upload(client, key="rollback-basic")
    assert await _runWorker() == "succeeded"
    catalog, version, run1 = await _loadChain(dbSession, receipt["id"])
    documentId = catalog.document_id

    run2 = await _insertRun(
        versionId=version.id,
        parseRunId=run1.parse_run_id,
        runNo=2,
        expectedCount=1,
    )
    _seedRecords(
        stubV2, run2, 1, documentId, versionId=version.id, runNo=2
    )
    run3 = await _insertRun(
        versionId=version.id,
        parseRunId=run1.parse_run_id,
        runNo=3,
        expectedCount=1,
    )
    _seedRecords(
        stubV2, run3, 1, documentId, versionId=version.id, runNo=3
    )
    assert (
        await verifyAndPublishIndexRun(dbModule.getSessionFactory(), indexRunId=run2, catalogId=catalog.id)
    )["published"] is True
    result3 = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(), indexRunId=run3, catalogId=catalog.id
    )
    assert result3["retired"] == [run1.id]
    assert (await _runState(run1.id))[0] == INDEX_RUN_STATE_RETIRED
    assert stubV2.deletedRunIds == [run1.id]  # run1 数据已删
    assert await _pointerOf(catalog.id) == run3

    # 开关 v2 态：新旧两批命中都在 ⇒ 只回当前指针批次（run3）。
    # ⚠️ 检索用**全新会话**：dbSession 在指针更新前已加载 catalog 行，
    # 身份映射不随重查刷新（populate_existing 语义），会读到陈旧指针。
    stubV2Search["hits"] = [
        {
            "document_id": documentId,
            "chunk_id": f"chunk-{runId}",
            "chunk_text": f"批次{runId}内容",
            "chunk_sequence": 0,
            "distance": 0.2,
            "page_number": 1,
            "index_run_id": runId,
        }
        for runId in (run2, run3)
    ]
    hits = await _searchV2()
    assert [h["index_run_id"] for h in hits] == [run3]

    # 回退（缺省目标 = 指针外最近 VERIFIED = run2）：走 HTTP admin 端点
    resp = await client.post(_ROLLBACK_PATH.format(catalogId=catalog.id), headers=ADMIN, json={})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body == {
        "rolledBack": True,
        "fromIndexRunId": run3,
        "toIndexRunId": run2,
    }
    assert await _pointerOf(catalog.id) == run2
    # 目标批次保持 VERIFIED；不自动删新批次（run3 仍 VERIFIED 在窗口内，可再切回）
    assert (await _runState(run2))[0] == INDEX_RUN_STATE_VERIFIED
    assert (await _runState(run3))[0] == INDEX_RUN_STATE_VERIFIED
    assert stubV2.deletedRunIds == [run1.id]  # 回退不触发任何删除

    # 回退后检索返回旧批内容（指针切换生效）
    hits = await _searchV2()
    assert [h["index_run_id"] for h in hits] == [run2]

    # RETIRED 且数据已删的批次：显式目标 ⇒ 409（不可复活）
    resp = await client.post(
        _ROLLBACK_PATH.format(catalogId=catalog.id),
        headers=ADMIN,
        json={"targetIndexRunId": run1.id},
    )
    assert resp.status_code == 409, resp.text
    # 回退失败不改变指针
    assert await _pointerOf(catalog.id) == run2


@pytest.mark.asyncio
async def test_rollback_rejects_non_verified_and_missing_target(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """非 VERIFIED 目标（WRITTEN/不存在）与无可回退批次 ⇒ 明确报错。"""
    from app.domain.exceptions import ConflictError, NotFoundError

    receipt = await _upload(client, key="rollback-neg")
    assert await _runWorker() == "succeeded"
    catalog, version, run1 = await _loadChain(dbSession, receipt["id"])
    assert await _pointerOf(catalog.id) == run1.id

    # 唯一 VERIFIED 批次就是当前指针 ⇒ 缺省回退无可去之处 ⇒ 409
    with pytest.raises(ConflictError):
        await rollbackToVerifiedRun(dbModule.getSessionFactory(), catalogId=catalog.id)

    # 显式目标：不存在 / 不属于该目录 ⇒ 404
    with pytest.raises(NotFoundError):
        await rollbackToVerifiedRun(
            dbModule.getSessionFactory(),
            catalogId=catalog.id,
            targetIndexRunId=999999,
        )

    # 显式目标：WRITTEN（未对账发布）⇒ 409
    runPending = await _insertRun(
        versionId=version.id,
        parseRunId=run1.parse_run_id,
        runNo=2,
        expectedCount=0,
    )
    with pytest.raises(ConflictError):
        await rollbackToVerifiedRun(
            dbModule.getSessionFactory(),
            catalogId=catalog.id,
            targetIndexRunId=runPending,
        )
    assert await _pointerOf(catalog.id) == run1.id

    # 非 admin ⇒ 403（ACL 先行）
    resp = await client.post(_ROLLBACK_PATH.format(catalogId=catalog.id), headers=VIEWER, json={})
    assert resp.status_code == 403, resp.text


# ---------------------------------------------------------------------------
# (3) REINDEX 后 v1 行为：契约不变（删旧写新照旧，chunk_id 旧口径）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reindex_v1_contract_unchanged(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
    stubV1: _V1Recorder,
) -> None:
    """REINDEX_INDEX 的 v1 写与首次索引同契约：query → delete → insert（旧口径）。"""
    receipt = await _upload(client, key="reindex-v1")
    assert await _runWorker() == "succeeded"
    catalog, _version, _run1 = await _loadChain(dbSession, receipt["id"])

    stubV1.inserts.clear()
    assert await _triggerReindex(client, catalog.id, key="reindex-v1-1")
    assert await _runWorker() == "succeeded"

    documentId = catalog.document_id
    assert stubV1.queries[-1] == documentId
    assert stubV1.deletes[-1] == documentId
    assert len(stubV1.inserts) == 1
    records = stubV1.inserts[0]
    assert len(records) == 1
    record = records[0]
    # v1 契约 10 键逐字段不变（chunk_id 旧口径 chunk-{seq}、sequence 从 0 起）
    assert set(record) == {
        "document_id",
        "chunk_id",
        "chunk_text",
        "chunk_sequence",
        "effective_date",
        "security_level",
        "page_number",
        "section_name",
        "paragraph_no",
        "embedding",
    }
    assert record["chunk_id"] == "chunk-0"
    assert record["chunk_sequence"] == 0
    assert record["document_id"] == documentId
    # v1 不携带 v2 溯源字段
    assert "index_run_id" not in record


# ---------------------------------------------------------------------------
# (4) REINDEX 幂等：活动任务去重照既有；完成后可再触发
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reindex_dedup_and_retrigger(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """活动任务存在 ⇒ deduplicated=True 复用；SUCCEEDED 后再触发 ⇒ 新 job。"""
    receipt = await _upload(client, key="reindex-dedup")
    assert await _runWorker() == "succeeded"
    catalog, version, _run1 = await _loadChain(dbSession, receipt["id"])

    first = await _triggerReindex(client, catalog.id, key="reindex-dedup-1")
    # 同 catalog 已有活动任务（QUEUED）⇒ 幂等复用，不新建
    second = await _triggerReindex(client, catalog.id, key="reindex-dedup-2")
    assert second["deduplicated"] is True
    assert second["jobId"] == first["jobId"]

    assert await _runWorker() == "succeeded"
    job = await dbSession.get(DocumentProcessingJob, first["jobId"])
    assert job is not None
    assert job.state == "SUCCEEDED"

    # 完成后再触发（重复同目标）⇒ 新 job（去重只对活动态）
    third = await _triggerReindex(client, catalog.id, key="reindex-dedup-3")
    assert third["deduplicated"] is False
    assert third["jobId"] != first["jobId"]
    assert await _runWorker() == "succeeded"
    # 两次 REINDEX 各追加一个 index_run，parse_run 始终一个
    runs = (
        (
            await dbSession.execute(
                select(DocumentIndexRun)
                .where(DocumentIndexRun.version_id == version.id)
                .order_by(DocumentIndexRun.run_no.asc())
            )
        )
        .scalars()
        .all()
    )
    assert [r.run_no for r in runs] == [1, 2, 3]
    assert await _parseRunCount(version.id) == 1


# ---------------------------------------------------------------------------
# (5) 负路径：无 READY parse_run ⇒ job 走批 0 退避（不静默假成功）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reindex_index_only_without_ready_parse_run_fails_job(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """无 READY parse_run 的版本 ⇒ ValueError → job 回 QUEUED 带诊断（批 0 语义）。"""
    import uuid

    from app.domain.document_pipeline_models import VERSION_STATUS_PUBLISHED

    catalog = DocumentCatalog(
        document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
        document_name="无解析运行.txt",
        document_type="OTHER",
        version="v1.0",
        status="ACTIVE",
        security_level="L1",
    )
    dbSession.add(catalog)
    await dbSession.flush()
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key=f"s3://{_BUCKET}/seed/{uuid.uuid4().hex}.txt",
        sha256=None,
        mime_type=_TXT_MIME,
        status=VERSION_STATUS_PUBLISHED,
    )
    dbSession.add(version)
    await dbSession.commit()

    result = await _triggerReindex(client, catalog.id, key="reindex-neg-1")
    assert await _runWorker() == "failed"
    job = await dbSession.get(DocumentProcessingJob, result["jobId"])
    assert job is not None
    # attempt 1 < 3 ⇒ 回 QUEUED 退避重试（与解析失败同路径），诊断落 error_code
    assert job.state == "QUEUED"
    assert job.error_code == "DOCUMENT_PIPELINE_FAILED"


# ---------------------------------------------------------------------------
# 修复轮 1 F1/F2/F4：显式目标回退、往返切回、换版静默语义、404
# ---------------------------------------------------------------------------


async def _seedThreeBatches(
    client: AsyncClient,
    dbSession: AsyncSession,
    *,
    key: str,
    stubV2: _V2Stub,
) -> tuple[DocumentCatalog, DocumentVersion, DocumentIndexRun, int, int]:
    """铺三批次：run1 全链发布 → run2/run3 合成发布 ⇒ run1 RETIRED（数据删）。

    返回 (catalog, version, run1 行, run2Id, run3Id)；终态指针 = run3，
    VERIFIED 集合 = {run2, run3}（保留窗口），run1 已 RETIRED + deleteByRun。
    """
    receipt = await _upload(client, key=key)
    assert await _runWorker() == "succeeded"
    catalog, version, run1 = await _loadChain(dbSession, receipt["id"])
    documentId = catalog.document_id
    run2 = await _insertRun(
        versionId=version.id,
        parseRunId=run1.parse_run_id,
        runNo=2,
        expectedCount=1,
    )
    _seedRecords(
        stubV2, run2, 1, documentId, versionId=version.id, runNo=2
    )
    run3 = await _insertRun(
        versionId=version.id,
        parseRunId=run1.parse_run_id,
        runNo=3,
        expectedCount=1,
    )
    _seedRecords(
        stubV2, run3, 1, documentId, versionId=version.id, runNo=3
    )
    assert (
        await verifyAndPublishIndexRun(dbModule.getSessionFactory(), indexRunId=run2, catalogId=catalog.id)
    )["published"] is True
    result3 = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(), indexRunId=run3, catalogId=catalog.id
    )
    assert result3["retired"] == [run1.id]
    return catalog, version, run1, run2, run3


def _twoBatchHits(documentId: str, run2Id: int, run3Id: int) -> list[dict]:
    """run2/run3 各一条 v2 命中（批次过滤行为由指针侧区分）。"""
    return [
        {
            "document_id": documentId,
            "chunk_id": f"chunk-{runId}",
            "chunk_text": f"批次{runId}内容",
            "chunk_sequence": 0,
            "distance": 0.2,
            "page_number": 1,
            "index_run_id": runId,
        }
        for runId in (run2Id, run3Id)
    ]


@pytest.mark.asyncio
async def test_rollback_explicit_target_switches_pointer_and_retrieval(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
    stubV2Search: dict[str, Any],
    v2Mode: None,
) -> None:
    """F1(a)：显式 targetIndexRunId 指窗口内 VERIFIED 批次 ⇒ 成功切指针 + 检索回目标批。"""
    catalog, _version, _run1, run2, run3 = await _seedThreeBatches(
        client, dbSession, key="rollback-expl", stubV2=stubV2
    )
    assert await _pointerOf(catalog.id) == run3
    stubV2Search["hits"] = _twoBatchHits(catalog.document_id, run2, run3)

    resp = await client.post(
        _ROLLBACK_PATH.format(catalogId=catalog.id),
        headers=ADMIN,
        json={"targetIndexRunId": run2},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "rolledBack": True,
        "fromIndexRunId": run3,
        "toIndexRunId": run2,
    }
    assert await _pointerOf(catalog.id) == run2
    # 检索开关 v2 态返回目标批次内容（用 Task 4 开关态）
    hits = await _searchV2()
    assert [h["index_run_id"] for h in hits] == [run2]


@pytest.mark.asyncio
async def test_rollback_round_trip_back_to_newer_batch(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
    stubV2Search: dict[str, Any],
    v2Mode: None,
) -> None:
    """F1(b)：回退 run3→run2 后再切回 run3（缺省回退 = 指针外最近 VERIFIED）。"""
    catalog, _version, run1, run2, run3 = await _seedThreeBatches(
        client, dbSession, key="rollback-roundtrip", stubV2=stubV2
    )
    stubV2Search["hits"] = _twoBatchHits(catalog.document_id, run2, run3)

    # 第一跳：run3 → run2（缺省目标）
    resp = await client.post(_ROLLBACK_PATH.format(catalogId=catalog.id), headers=ADMIN, json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["toIndexRunId"] == run2
    assert await _pointerOf(catalog.id) == run2

    # 第二跳（再切回）：指针已在 run2 ⇒ 指针外最近 VERIFIED = run3
    resp = await client.post(_ROLLBACK_PATH.format(catalogId=catalog.id), headers=ADMIN, json={})
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "rolledBack": True,
        "fromIndexRunId": run2,
        "toIndexRunId": run3,
    }
    assert await _pointerOf(catalog.id) == run3
    # 往返不触发任何删除；run1 保持 RETIRED，两窗内批次保持 VERIFIED
    assert stubV2.deletedRunIds == [run1.id]
    assert (await _runState(run1.id))[0] == INDEX_RUN_STATE_RETIRED
    assert (await _runState(run2))[0] == INDEX_RUN_STATE_VERIFIED
    assert (await _runState(run3))[0] == INDEX_RUN_STATE_VERIFIED
    # 检索跟随指针回到新批
    hits = await _searchV2()
    assert [h["index_run_id"] for h in hits] == [run3]


@pytest.mark.asyncio
async def test_old_version_batch_after_version_switch_stays_unpublished(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """F2：换版 B 后旧版本 A 的批次发布 ⇒ VERIFIED 但 published=False、指针不动。

    换版后 REINDEX_INDEX 恒取**当前活动版本**（snapshot 优先 PENDING/最新
    PUBLISHED），公开 API 无法对旧版本 A 直接触发 ⇒ 本用例以「直插 A 的
    WRITTEN 批次 + 发布链重放」钉住版本守卫的静默语义（等价于换版竞态窗口内
    已产生的 A 批次晚到发布）：批次 VERIFIED、published=False、指针不动，
    调用方无感知（job 照常 SUCCEEDED——发布链绝不回灌调用方）。
    """
    from sqlalchemy import select as saSelect

    receiptA = await _upload(client, key="reindex-versw-a")
    assert await _runWorker() == "succeeded"
    catalog, versionA, runA1 = await _loadChain(dbSession, receiptA["id"])
    assert await _pointerOf(catalog.id) == runA1.id

    # 换版 B（admin；内容不同字节避开 sha256 去重）+ worker 全链
    resp = await client.post(
        f"/api/v1/documents/{catalog.id}/versions",
        files={"file": ("供应商公告B.txt", b"version-b-bytes", _TXT_MIME)},
        data={"versionLabel": "v2.0"},
        headers={
            "X-User-Id": "reindex-admin",
            "X-User-Roles": "admin",
            "Idempotency-Key": "reindex-versw-b",
        },
    )
    assert resp.status_code == 202, resp.text
    assert await _runWorker() == "succeeded"

    versionB = (
        (
            await dbSession.execute(
                saSelect(DocumentVersion)
                .where(DocumentVersion.catalog_id == catalog.id)
                .order_by(DocumentVersion.id.desc())
                .limit(1)
            )
        )
        .scalars()
        .one()
    )
    runB = (
        (
            await dbSession.execute(
                saSelect(DocumentIndexRun)
                .where(DocumentIndexRun.version_id == versionB.id)
                .order_by(DocumentIndexRun.run_no.desc())
                .limit(1)
            )
        )
        .scalars()
        .one()
    )
    assert (await _runState(runB.id))[0] == INDEX_RUN_STATE_VERIFIED
    assert await _pointerOf(catalog.id) == runB.id

    # 旧版本 A 的批次走发布链：版本守卫（A != 最新版本 B）⇒ 只 VERIFIED 不发布
    runA2 = await _insertRun(
        versionId=versionA.id,
        parseRunId=runA1.parse_run_id,
        runNo=2,
        expectedCount=1,
    )
    _seedRecords(
        stubV2, runA2, 1, catalog.document_id, versionId=versionA.id, runNo=2
    )
    result = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(), indexRunId=runA2, catalogId=catalog.id
    )
    assert result["state"] == INDEX_RUN_STATE_VERIFIED
    assert result["published"] is False
    assert await _pointerOf(catalog.id) == runB.id  # 指针不动
    assert (await _runState(runA2)) == (INDEX_RUN_STATE_VERIFIED, None)

    # 调用方无感知：换版后的 REINDEX_INDEX（指向当前版本 B）job 照常 SUCCEEDED，
    # 批次 VERIFIED + 指针前进（admin 视角任务成功——静默语义的挂账签核依据）
    reindex = await _triggerReindex(client, catalog.id, key="reindex-versw-1")
    assert await _runWorker() == "succeeded"
    job = await dbSession.get(DocumentProcessingJob, reindex["jobId"])
    assert job is not None
    assert job.state == "SUCCEEDED"
    runB2 = (
        (
            await dbSession.execute(
                saSelect(DocumentIndexRun)
                .where(DocumentIndexRun.version_id == versionB.id)
                .order_by(DocumentIndexRun.run_no.desc())
                .limit(1)
            )
        )
        .scalars()
        .one()
    )
    assert runB2.run_no == 2
    assert (await _runState(runB2.id))[0] == INDEX_RUN_STATE_VERIFIED
    assert await _pointerOf(catalog.id) == runB2.id


@pytest.mark.asyncio
async def test_rollback_unknown_catalog_returns_404(
    client: AsyncClient,
) -> None:
    """F4：回退端点对不存在的 catalog ⇒ 404（ACL/存在性先行，admin 亦然）。"""
    resp = await client.post(_ROLLBACK_PATH.format(catalogId=999999999), headers=ADMIN, json={})
    assert resp.status_code == 404, resp.text


# ---------------------------------------------------------------------------
# 终审修复（Critical 1）：回退不得选中「待生效版本的延后批次」
# ---------------------------------------------------------------------------


async def _addDeferredPendingBatch(
    dbSession: AsyncSession,
    *,
    catalogId: int,
    parseRunId: int,
    runNo: int,
) -> tuple[int, int]:
    """加一个「未来生效 PENDING 版本 + 其 deferred VERIFIED 批次」，返回 (versionId, runId)。"""
    import uuid
    from datetime import UTC, datetime, timedelta

    from app.domain.document_pipeline_models import VERSION_STATUS_PENDING

    future = datetime.now(UTC).date() + timedelta(days=10)
    version = DocumentVersion(
        catalog_id=catalogId,
        version_no=2,
        version_label="v2.0",
        source_key=f"s3://{_BUCKET}/pending/{uuid.uuid4().hex}.txt",
        sha256="b" * 64,
        mime_type=_TXT_MIME,
        file_size=1,
        effective_at=future,
        status=VERSION_STATUS_PENDING,
    )
    dbSession.add(version)
    await dbSession.flush()
    versionId = version.id
    await dbSession.commit()
    runId = await _insertRun(
        versionId=versionId,
        parseRunId=parseRunId,
        runNo=runNo,
        expectedCount=1,
        state=INDEX_RUN_STATE_VERIFIED,
    )
    return versionId, runId


@pytest.mark.asyncio
async def test_rollback_default_skips_pending_version_deferred_batch(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """缺省回退：旧版本指针外 VERIFIED A 与 PENDING 未来版本的 deferred B（id 更大）并存 ⇒ 选 A。"""
    receipt = await _upload(client, key="rollback-skip-pending")
    assert await _runWorker() == "succeeded"
    catalog, versionA, runPointer = await _loadChain(dbSession, receipt["id"])
    assert await _pointerOf(catalog.id) == runPointer.id

    # A：旧版本（PUBLISHED）指针外的 VERIFIED 批次
    runA = await _insertRun(
        versionId=versionA.id,
        parseRunId=runPointer.parse_run_id,
        runNo=2,
        expectedCount=1,
        state=INDEX_RUN_STATE_VERIFIED,
    )
    # B：未来生效 PENDING 版本的 deferred 批次（id 更大，缺省查询若不过滤会选中它）
    _versionB, runB = await _addDeferredPendingBatch(
        dbSession,
        catalogId=catalog.id,
        parseRunId=runPointer.parse_run_id,
        runNo=1,
    )
    assert runPointer.id < runA < runB, "前提：B 的 id 最大"

    resp = await client.post(
        _ROLLBACK_PATH.format(catalogId=catalog.id), headers=ADMIN, json={}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["toIndexRunId"] == runA, "必须跳过待生效版本的延后批次"
    assert await _pointerOf(catalog.id) == runA

    # 显式指定 B ⇒ 409（该批次属于待生效版本，不可回退）
    resp = await client.post(
        _ROLLBACK_PATH.format(catalogId=catalog.id),
        headers=ADMIN,
        json={"targetIndexRunId": runB},
    )
    assert resp.status_code == 409, resp.text
    assert await _pointerOf(catalog.id) == runA, "拒绝不得移动指针"


@pytest.mark.asyncio
async def test_rollback_default_409_when_only_pending_deferred_batch_exists(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """仅有 PENDING 未来版本的 deferred 批次（指针外无其他 VERIFIED）⇒ 缺省回退 409。"""
    receipt = await _upload(client, key="rollback-only-pending")
    assert await _runWorker() == "succeeded"
    catalog, _versionA, runPointer = await _loadChain(dbSession, receipt["id"])
    assert await _pointerOf(catalog.id) == runPointer.id

    _versionB, runB = await _addDeferredPendingBatch(
        dbSession,
        catalogId=catalog.id,
        parseRunId=runPointer.parse_run_id,
        runNo=1,
    )
    assert runB > runPointer.id

    resp = await client.post(
        _ROLLBACK_PATH.format(catalogId=catalog.id), headers=ADMIN, json={}
    )
    assert resp.status_code == 409, resp.text
    assert await _pointerOf(catalog.id) == runPointer.id


# ---------------------------------------------------------------------------
# 终审修复（Minor）：首次发布即未来生效 E2E
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_first_publish_future_effective_defers_then_publishes(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
    stubV1: _V1Recorder,
    stubV2Search: dict[str, Any],
    v2Mode: None,
) -> None:
    """无已发布版本（指针 NULL）+ 未来 PENDING 首次上传 ⇒ 延后 → 改期 → 促进发布 → 检索可见。"""
    from datetime import UTC, datetime, timedelta

    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
    )
    from app.services.document_version_promotion_service import promoteDueVersions

    todayUtc = datetime.now(UTC).date()
    future = todayUtc + timedelta(days=10)
    resp = await client.post(
        _PATH,
        files={"file": ("未来公告.txt", b"future-bytes", _TXT_MIME)},
        data={
            "documentType": "SOP",
            "processingMode": "INDEX",
            "effectiveDate": future.isoformat(),
        },
        headers={"Idempotency-Key": "first-future-effective"},
    )
    assert resp.status_code == 202, resp.text
    catalogId = resp.json()["id"]

    assert await _runWorker() == "succeeded"

    # 延后：v1 空、指针 NULL、版本仍 PENDING、run VERIFIED
    assert stubV1.inserts == [], "未到期首次发布不得写 v1"
    assert await _pointerOf(catalogId) is None, "首次发布延后 ⇒ v2 指针保持 NULL（fail-closed）"
    async with dbModule.getSessionFactory()() as session:
        version = (
            await session.execute(
                select(DocumentVersion).where(DocumentVersion.catalog_id == catalogId)
            )
        ).scalars().one()
        versionId = version.id
        assert version.status == VERSION_STATUS_PENDING
        run = (
            await session.execute(
                select(DocumentIndexRun)
                .where(DocumentIndexRun.version_id == versionId)
                .order_by(DocumentIndexRun.run_no.desc())
                .limit(1)
            )
        ).scalars().one()
        assert run.state == INDEX_RUN_STATE_VERIFIED

    # 改期到今天（模拟时间流逝）→ 空闲轮促进登记 INDEX_ONLY
    async with dbModule.getSessionFactory()() as session:
        version = await session.get(DocumentVersion, versionId)
        assert version is not None
        version.effective_at = todayUtc
        await session.commit()
    jobIds = await promoteDueVersions(
        dbModule.getSessionFactory(), now=datetime.now(UTC)
    )
    assert len(jobIds) == 1

    assert await _runWorker() == "succeeded"

    # 发布成功：v1 写入、指针前进、版本 PUBLISHED
    assert len(stubV1.inserts) == 1, "到期后 INDEX_ONLY 补写 v1"
    pointer = await _pointerOf(catalogId)
    assert pointer is not None
    async with dbModule.getSessionFactory()() as session:
        version = await session.get(DocumentVersion, versionId)
        assert version is not None and version.status == VERSION_STATUS_PUBLISHED
        catalog = await session.get(DocumentCatalog, catalogId)
        assert catalog is not None
        documentId = catalog.document_id

    # 检索可见（v2 开关态：只返回当前指针批次）
    stubV2Search["hits"] = [
        {
            "document_id": documentId,
            "chunk_id": "chunk-0",
            "chunk_text": "未来公告正文",
            "chunk_sequence": 0,
            "distance": 0.2,
            "page_number": 1,
            "index_run_id": pointer,
        }
    ]
    hits = await _searchV2()
    assert [h["index_run_id"] for h in hits] == [pointer]

