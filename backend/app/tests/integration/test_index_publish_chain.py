"""发布链集成测试（批 3b Task 3）：对账验证 → VERIFIED → 指针 CAS 切换 → 保留 2 清理。

链路：``upload-async`` → Worker INDEX（v2 影子写 WRITTEN）→ 发布编排
``verifyAndPublishIndexRun`` → 对账（``queryDocumentChunksV2`` 按 index_run_id
计数 == ``expected_count`` + 抽样片段可读）→ VERIFIED → 同事务 CAS 切
``document_catalog.published_index_run_id`` → 保留最近 2 个 VERIFIED 批次，
最旧批次 RETIRED + ``deleteDocumentChunksV2ByRun``。

**打桩形态**（照 ``test_index_service_pipeline``）：只打桩「外部世界」——
Milvus v2 三函数（insert / query / deleteByRun 按 index_run_id 记账替身）+
读源 / 解析 / embedding / MinIO；落库全真（真实 PG）。对账重试退避在打桩
路径关闭（无 Bounded 快照窗口，重试只拖慢测试）。

**覆盖**：

1. WRITTEN → 对账通过 → VERIFIED + 指针切换（DB 断言 published_index_run_id）
   + 重发布幂等（published=True 结果不变）；
2. 对账不齐（stub 少一条）→ 保持 WRITTEN + error_code + 指针不动
   + job 仍 SUCCEEDED（发布链绝不阻塞 v1 / job）;
3. 保留 2：第三批 VERIFIED ⇒ 最旧批次 RETIRED + deleteByRun 调用断言
   + 指针指向新批；
4. CAS：指针已被新批占用 ⇒ 旧任务晚到不覆盖（published=False，指针不动）；
5. 哨兵 run（parse_run_id NULL，内联/同步路径）对账防御 ⇒ FAILED（0 值哨兵
   受 FK 约束无法落行，NULL 即哨兵全集的可插形态）；
6. 真实 Milvus 对账：flush 后阻塞 ``refreshCollection`` 再对账（3a Task 4
   前车之鉴），Milvus 不可达显式 skip。
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import (
    INDEX_RUN_STATE_FAILED,
    INDEX_RUN_STATE_RETIRED,
    INDEX_RUN_STATE_VERIFIED,
    INDEX_RUN_STATE_WRITTEN,
    DocumentIndexRun,
    DocumentProcessingJob,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule
from app.services.document_index_service import (
    ERROR_CODE_PUBLISH_RECONCILE_ERROR,
    ERROR_CODE_PUBLISH_RECONCILE_MISMATCH,
    ERROR_CODE_PUBLISH_SENTINEL_REJECTED,
    verifyAndPublishIndexRun,
)
from app.workers.document_worker import runOnce

_PATH = "/api/v1/documents/upload-async"
_BUCKET = "qa-knowledge-sources"
_TXT_MIME = "text/plain"
_WORKER_ID = "worker-publish-chain"

#: 三块两页：切分产出 2 个 chunk（与 test_index_service_pipeline 同源同界）。
_BLOCKS = (
    ("供应商A暂停采购通知", 1, "供应商公告", 1),
    ("供应商B恢复供货计划", 1, "供应商公告", 2),
    ("特此公告周知各部门", 2, "供应商公告", 3),
)


def _announcementBlocks() -> list[Any]:
    from app.services.document_parser import TextBlock

    return [
        TextBlock(
            text=text,
            page_number=page,
            section_name=section,
            paragraph_no=paragraph,
        )
        for text, page, section, paragraph in _BLOCKS
    ]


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

    def put_object(
        self, bucket, objectName, data, length=None, content_type=None
    ) -> None:
        content = data.read() if hasattr(data, "read") else bytes(data)
        self.objects[(bucket, objectName)] = content

    def remove_object(self, bucket: str, objectName: str) -> None:
        self.objects.pop((bucket, objectName), None)


@pytest.fixture(autouse=True)
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeMinio]:
    fake = _FakeMinio()
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    yield fake


@pytest.fixture
def asyncEnabled(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.config import getSettings

    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
    # sidecar 关闭：parse_document 本身被打桩，路由层不外呼。
    monkeypatch.setenv("PARSE_ENGINE_URL", "")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


class _V2Stub:
    """Milvus v2 替身：按 index_run_id 记账 insert/query/delete。"""

    def __init__(self) -> None:
        self.recordsByRun: dict[int, list[dict[str, Any]]] = {}
        self.deletedRunIds: list[int] = []
        #: 对账负例旋钮：query 时每个 run 丢弃末尾 N 条（计数不齐）
        self.dropLast = 0
        #: 失败路径旋钮：query / deleteByRun 抛异常（F3：RECONCILE_ERROR /
        #: 清理失败只 warning）
        self.queryError: Exception | None = None
        self.deleteError: Exception | None = None

    def insert(self, records: list[dict[str, Any]]) -> int:
        for record in records:
            self.recordsByRun.setdefault(record["index_run_id"], []).append(record)
        return len(records)

    def query(
        self, expr: str, *, outputFields: list[str], limit: int = 10
    ) -> list[dict[str, Any]]:
        if self.queryError is not None:
            raise self.queryError
        match = re.search(r"index_run_id == (\d+)", expr)
        runId = int(match.group(1)) if match else -1
        rows = [dict(r) for r in self.recordsByRun.get(runId, [])]
        if self.dropLast:
            rows = rows[: len(rows) - self.dropLast] if len(rows) > self.dropLast else []
        return rows[:limit]

    def deleteByRun(self, indexRunId: int) -> None:
        if self.deleteError is not None:
            raise self.deleteError
        self.deletedRunIds.append(indexRunId)
        self.recordsByRun.pop(indexRunId, None)


@pytest.fixture()
def stubV2(monkeypatch: pytest.MonkeyPatch, fakeMinio: _FakeMinio) -> _V2Stub:
    """打桩 Milvus v2 三函数 + 读源/embedding + 关闭对账重试退避。"""
    import app.infrastructure.milvus_client as milvusModule
    import app.services.document_index_publish_service as publishModule
    import app.services.document_source_service as sourceModule
    import app.services.rag_service as ragModule

    async def fakeReadSource(storageUrl: str | None) -> bytes | None:
        # 必须返回**该 storageUrl 实际归档的字节**：Worker 在读源后用
        # ``verifySourceBytes`` 回验 ``document_version.sha256``（批 5b）。
        # 旧实现恒返 b"announcement-bytes"，只有首次上传（同字节）才碰巧过；
        # 换版 B / 未来生效等不同内容的用例会被 sha256 校验判 FAILED。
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
    # v1 三函数同打桩（真实 v1 集合 1024 维，与本替身 2 维 embedding 不匹配）
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda documentId: None)
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: len(records)
    )
    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", stub.insert)
    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", stub.query)
    monkeypatch.setattr(milvusModule, "deleteDocumentChunksV2ByRun", stub.deleteByRun)
    monkeypatch.setattr(publishModule, "RECONCILE_ATTEMPTS", 1)
    return stub


def _seedRecords(
    stub: _V2Stub,
    runId: int,
    count: int,
    documentId: str,
    *,
    versionId: int,
    runNo: int,
) -> None:
    """为合成批次预置可读的 v2 记录。

    **字段必须与生产同形**（P0-09 T01/P0-02 T04）：真实 v2 记录带
    ``chunk_id = v{versionId}r{runNo}s{seq:04d}``（seq 从 1 起）与
    ``chunk_sequence``；发布链的对账会**逐条比对 chunk_id 集合** ⇒ 替身缺这个
    字段会让「数量齐但集合不符」的批次被误判（实测：3 条既有用例因此转红）。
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
    """catalog + 版本 + 最新 index run（链路产物一次取全）。"""
    catalog = await session.get(DocumentCatalog, catalogId)
    assert catalog is not None
    version = (
        (
            await session.execute(
                select(DocumentVersion).where(
                    DocumentVersion.catalog_id == catalogId
                )
            )
        )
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
    state: str = INDEX_RUN_STATE_WRITTEN,
) -> int:
    """直接落一行 index_run（合成批次：绕过解析/切分，只测发布链记账面）。"""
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
    """(state, error_code) 直读（独立会话，避开身份map缓存）。"""
    from sqlalchemy import text as sqlText

    async with dbModule.getSessionFactory()() as session:
        row = (
            await session.execute(
                sqlText(
                    "SELECT state, error_code FROM document_index_run "
                    "WHERE id = :id"
                ),
                {"id": runId},
            )
        ).one()
    return row.state, row.error_code


async def _pointerOf(catalogId: int) -> int | None:
    """catalog.published_index_run_id 直读。"""
    from sqlalchemy import text as sqlText

    async with dbModule.getSessionFactory()() as session:
        return (
            await session.execute(
                sqlText(
                    "SELECT published_index_run_id FROM document_catalog "
                    "WHERE id = :id"
                ),
                {"id": catalogId},
            )
        ).scalar_one_or_none()


# ---------------------------------------------------------------------------
# (1) WRITTEN → 对账通过 → VERIFIED + 指针切换
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_publish_chain_written_to_verified_and_pointer_switch(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """全链：Worker WRITTEN ⇒ 发布编排 ⇒ VERIFIED + published_index_run_id 落值。"""
    receipt = await _upload(client, key="pub-chain-happy")
    assert await _runWorker() == "succeeded"

    catalog, version, indexRun = await _loadChain(dbSession, receipt["id"])
    state, errorCode = await _runState(indexRun.id)
    assert (state, errorCode) == (INDEX_RUN_STATE_VERIFIED, None)
    assert await _pointerOf(catalog.id) == indexRun.id

    # 重发布幂等：已 VERIFIED ⇒ 跳过对账直切指针（指针已在本批次 ⇒ 幂等成功）
    result = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(),
        indexRunId=indexRun.id,
        catalogId=catalog.id,
    )
    assert result == {
        "state": "VERIFIED", "published": True, "retired": [], "deferred": False,
    }
    assert await _pointerOf(catalog.id) == indexRun.id


# ---------------------------------------------------------------------------
# (2) 对账不齐 ⇒ 保持 WRITTEN + 指针不动 + job 不受影响
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_reconcile_mismatch_keeps_written_and_pointer_untouched(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """stub 少一条 ⇒ 对账不齐 ⇒ WRITTEN + error_code；v1/job 完全不受影响。"""
    stubV2.dropLast = 1
    receipt = await _upload(client, key="pub-chain-mismatch")
    assert await _runWorker() == "succeeded"

    catalog, _version, indexRun = await _loadChain(dbSession, receipt["id"])
    state, errorCode = await _runState(indexRun.id)
    assert state == INDEX_RUN_STATE_WRITTEN
    assert errorCode == ERROR_CODE_PUBLISH_RECONCILE_MISMATCH
    assert await _pointerOf(catalog.id) is None
    assert stubV2.deletedRunIds == []

    job = await dbSession.get(DocumentProcessingJob, receipt["jobId"])
    assert job is not None
    assert job.state == "SUCCEEDED"  # 发布失败不阻塞 job（v1 仍是检索担当）

    # 修复对账数据后可重入：WRITTEN ⇒ 重新对账 ⇒ VERIFIED（失败面可恢复）；
    # 晋升 VERIFIED 时清 error_code（修复轮 1 F4：VERIFIED 带失败码是矛盾账面）
    stubV2.dropLast = 0
    result = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(),
        indexRunId=indexRun.id,
        catalogId=catalog.id,
    )
    assert result == {
        "state": "VERIFIED", "published": True, "retired": [], "deferred": False,
    }
    assert await _pointerOf(catalog.id) == indexRun.id
    assert await _runState(indexRun.id) == (INDEX_RUN_STATE_VERIFIED, None)


# ---------------------------------------------------------------------------
# (3) 保留 2：第三批 VERIFIED ⇒ 最旧 RETIRED + deleteByRun + 指针指向新批
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_retention_keeps_two_verified_runs(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """三批 VERIFIED ⇒ 最旧 RETIRED + v2 记录按 run 清理 + 指针前进到新批。"""
    receipt = await _upload(client, key="pub-chain-keep2")
    assert await _runWorker() == "succeeded"
    catalog, version, run1 = await _loadChain(dbSession, receipt["id"])
    assert run1.state == INDEX_RUN_STATE_VERIFIED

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
    result2 = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(), indexRunId=run2, catalogId=catalog.id
    )
    assert result2 == {
        "state": "VERIFIED", "published": True, "retired": [], "deferred": False,
    }
    assert stubV2.deletedRunIds == []  # 两批在窗口内，无人被清

    run3 = await _insertRun(
        versionId=version.id,
        parseRunId=run1.parse_run_id,
        runNo=3,
        expectedCount=1,
    )
    _seedRecords(
        stubV2, run3, 1, documentId, versionId=version.id, runNo=3
    )
    result3 = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(), indexRunId=run3, catalogId=catalog.id
    )
    assert result3 == {
        "state": "VERIFIED", "published": True, "retired": [run1.id], "deferred": False,
    }
    assert stubV2.deletedRunIds == [run1.id]  # deleteByRun 打桩断言
    assert (await _runState(run1.id))[0] == INDEX_RUN_STATE_RETIRED
    assert (await _runState(run2))[0] == INDEX_RUN_STATE_VERIFIED
    assert await _pointerOf(catalog.id) == run3  # 指针指向新批


# ---------------------------------------------------------------------------
# (4) CAS：旧任务晚到不覆盖新指针
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_cas_rejects_late_arrival_over_newer_pointer(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """指针已被新批占用 ⇒ 旧任务晚到发布 CAS 落空（指针只前进不回退）。"""
    receipt = await _upload(client, key="pub-chain-cas")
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

    # 新批先发布（并发/乱序：run3 先完成发布，指针 = run3）
    result3 = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(), indexRunId=run3, catalogId=catalog.id
    )
    assert result3["published"] is True
    assert await _pointerOf(catalog.id) == run3

    # 旧任务晚到：run2 此时才发布 ⇒ 对账可过（VERIFIED）但 CAS 落空
    result2 = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(), indexRunId=run2, catalogId=catalog.id
    )
    assert result2["state"] == "VERIFIED"
    assert result2["published"] is False
    assert await _pointerOf(catalog.id) == run3  # 指针不被旧任务回滚

    # CAS 落空的批次同样参与保留窗口记账（VERIFIED 3 批 ⇒ 最旧 run1 被清）
    assert result2["retired"] == [run1.id]
    assert (await _runState(run1.id))[0] == INDEX_RUN_STATE_RETIRED
    assert stubV2.deletedRunIds == [run1.id]


# ---------------------------------------------------------------------------
# (5) 哨兵 run 对账防御
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_sentinel_run_is_rejected_from_publish_chain(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """parse_run_id NULL（内联哨兵）⇒ 发布编排直接 FAILED，不碰对账/指针。"""
    receipt = await _upload(client, key="pub-chain-sentinel")
    assert await _runWorker() == "succeeded"
    catalog, _version, run1 = await _loadChain(dbSession, receipt["id"])
    assert await _pointerOf(catalog.id) == run1.id

    sentinelId = await _insertRun(
        versionId=None,
        parseRunId=None,  # 哨兵：内联/同步路径无 DB parse_run（迁移 0189 可空）
        runNo=1,
        expectedCount=5,
    )
    _seedRecords(
        stubV2, sentinelId, 5, catalog.document_id, versionId=0, runNo=1
    )  # 数据齐全也不放过

    result = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(), indexRunId=sentinelId, catalogId=catalog.id
    )
    assert result == {
        "state": "FAILED", "published": False, "retired": [], "deferred": False,
    }
    state, errorCode = await _runState(sentinelId)
    assert (state, errorCode) == (
        INDEX_RUN_STATE_FAILED,
        ERROR_CODE_PUBLISH_SENTINEL_REJECTED,
    )
    assert await _pointerOf(catalog.id) == run1.id  # 指针不被哨兵抢走
    assert stubV2.deletedRunIds == []


# ---------------------------------------------------------------------------
# (6) 真实 Milvus 对账（flush 后阻塞 refreshCollection；不可达显式 skip）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_publish_reconcile_against_real_milvus(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """真实 Milvus 写 + 阻塞 refresh 后发布对账：VERIFIED + 指针落值。

    Worker 内联对账撞 Bounded 快照窗口时批次停在 WRITTEN（可重入），本用例
    在 ``refreshCollection``（阻塞版）后重跑发布编排再断言终态——两条时序
    殊途同归到 VERIFIED。
    """
    from pymilvus import utility

    import app.infrastructure.milvus_client as milvusModule
    import app.services.document_parser as parserModule
    import app.services.document_source_service as sourceModule
    import app.services.rag_service as ragModule
    from app.infrastructure.milvus_client import (
        ensureDocumentCollectionV2,
        queryDocumentChunksV2,
        refreshCollection,
    )
    from app.infrastructure.milvus_collections import (
        DOCUMENT_EMBEDDINGS_V2_COLLECTION,
    )
    from app.tests.milvus_isolation import (
        _connAlias,
        _connect,
        ensureIsolatedDatabaseForTest,
        guardIsolatedDatabase,
    )

    try:
        ensureIsolatedDatabaseForTest()
        guardIsolatedDatabase()
        _connect()
        # 计数型对账要求干净起点：run id 每测试 RESTART IDENTITY ⇒ 清掉上一
        # 轮真实 Milvus 测试留下的同 id 残留记录。
        if utility.has_collection(
            DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias()
        ):
            utility.drop_collection(
                DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias()
            )
        ensureDocumentCollectionV2()
    except Exception as exc:  # noqa: BLE001 —— 环境缺真实 Milvus 时显式跳过
        pytest.skip(f"真实 Milvus 不可达，跳过发布对账用例：{exc!r}")

    # 只打桩 v1 / 解析 / embedding / 读源（v2 全真，1024 维对齐真实集合）
    async def fakeReadSource(storageUrl: str | None) -> bytes:
        return b"announcement-bytes"

    async def fakeParse(content: bytes, mime: str, filename: str) -> list[Any]:
        return _announcementBlocks()

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1] * 1024

    monkeypatch.setattr(sourceModule, "readSourceBytes", fakeReadSource)
    monkeypatch.setattr(parserModule, "parse_document", fakeParse)
    monkeypatch.setattr(ragModule, "parse_document", fakeParse)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    # v1 照 roundtrip 形态：query/delete 打桩、insert 真写（v1 集合 1024 维
    # 与真实 embedding 匹配；v1/v2 是独立集合，不影响 v2 对账）
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda documentId: None)

    receipt = await _upload(client, key="pub-chain-real-milvus")
    assert await _runWorker() == "succeeded"
    catalog, _version, indexRun = await _loadChain(dbSession, receipt["id"])

    refreshCollection(ensureDocumentCollectionV2())  # 阻塞版：刷新完再对账
    result = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(),
        indexRunId=indexRun.id,
        catalogId=catalog.id,
    )
    assert result["state"] == INDEX_RUN_STATE_VERIFIED
    assert result["published"] is True
    assert result["retired"] == []
    assert await _pointerOf(catalog.id) == indexRun.id

    # 真实计数对账：Milvus 里该 run 的记录数 == expected_count
    rows = queryDocumentChunksV2(
        f"index_run_id == {indexRun.id}",
        outputFields=["document_id", "page_number"],
        limit=10,
    )
    assert len(rows) == indexRun.expected_count == 2
    assert rows[0]["document_id"] == catalog.document_id


# ---------------------------------------------------------------------------
# (7) 换版路径（修复轮 1 F1）：换版 B 的 run 发布 ⇒ 指针前进到 B 批次
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_version_switch_advances_pointer_to_new_batch(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """审查员构造的搁浅场景：A 发布 → 换版 B → B 的 run 发布 ⇒ 指针 = B 批次。

    版本守卫（修复轮 1）对齐「catalog 最新版本 id」：B 的 job 在 INDEX 段调
    发布链时 published_version_id 仍是 A（finishJob 才切）⇒ 旧形态会把 B 的
    run 拦成 VERIFIED 永不发布；新形态放行（B 即最新版本），指针前进。
    """
    from sqlalchemy import select as saSelect

    # 1) 版本 A 全链发布
    receiptA = await _upload(client, key="pub-chain-ver-a")
    assert await _runWorker() == "succeeded"
    catalogA, _versionA, runA = await _loadChain(dbSession, receiptA["id"])
    assert await _pointerOf(catalogA.id) == runA.id

    # 2) 换版 B（POST versions，admin；内容不同字节避开 sha256 去重）
    resp = await client.post(
        f"/api/v1/documents/{catalogA.id}/versions",
        files={"file": ("供应商公告B.txt", b"version-b-bytes", _TXT_MIME)},
        data={"versionLabel": "v2.0"},
        headers={
            "X-User-Id": "pub-chain-admin",
            "X-User-Roles": "admin",
            "Idempotency-Key": "pub-chain-ver-b",
        },
    )
    assert resp.status_code == 202, resp.text

    # 3) Worker 跑 B 的 job ⇒ INDEX 段发布链（换版时 published_version_id 仍 = A）
    assert await _runWorker() == "succeeded"

    # 4) B run VERIFIED + 指针前进到 B 批次（不再搁浅在 A 批次）
    versionB = (
        (
            await dbSession.execute(
                saSelect(DocumentVersion)
                .where(DocumentVersion.catalog_id == catalogA.id)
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
    state, errorCode = await _runState(runB.id)
    assert (state, errorCode) == (INDEX_RUN_STATE_VERIFIED, None)
    assert await _pointerOf(catalogA.id) == runB.id
    # A 批次不受影响（换版本 ≠ 保留窗口清理维度；A 的 VERIFIED 原样保留）
    assert (await _runState(runA.id))[0] == INDEX_RUN_STATE_VERIFIED


# ---------------------------------------------------------------------------
# (8) F3：对账查询异常 ⇒ RECONCILE_ERROR 停 WRITTEN（可重入恢复）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_reconcile_query_error_keeps_written(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """对账 Milvus 查询抛异常 ⇒ 保持 WRITTEN + RECONCILE_ERROR（非 FAILED）。"""
    stubV2.queryError = RuntimeError("milvus query down")
    receipt = await _upload(client, key="pub-chain-query-err")
    assert await _runWorker() == "succeeded"

    catalog, _version, indexRun = await _loadChain(dbSession, receipt["id"])
    assert await _runState(indexRun.id) == (
        INDEX_RUN_STATE_WRITTEN,
        ERROR_CODE_PUBLISH_RECONCILE_ERROR,
    )
    assert await _pointerOf(catalog.id) is None

    # 异常恢复后可重入：WRITTEN ⇒ 重新对账 ⇒ VERIFIED + 指针
    stubV2.queryError = None
    result = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(),
        indexRunId=indexRun.id,
        catalogId=catalog.id,
    )
    assert result == {
        "state": "VERIFIED", "published": True, "retired": [], "deferred": False,
    }
    assert await _runState(indexRun.id) == (INDEX_RUN_STATE_VERIFIED, None)


# ---------------------------------------------------------------------------
# (9) F3：deleteByRun 失败只 warning ⇒ RETIRED 照落、指针照前进
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_retire_delete_failure_does_not_block_pointer(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    stubV2: _V2Stub,
) -> None:
    """清理 Milvus 删除抛错 ⇒ RETIRED 落库 + 指针前进不阻塞（可按 run 补删）。"""
    stubV2.deleteError = RuntimeError("milvus delete down")
    receipt = await _upload(client, key="pub-chain-del-err")
    assert await _runWorker() == "succeeded"
    catalog, version, run1 = await _loadChain(dbSession, receipt["id"])

    run2 = await _insertRun(
        versionId=version.id,
        parseRunId=run1.parse_run_id,
        runNo=2,
        expectedCount=1,
    )
    _seedRecords(
        stubV2, run2, 1, catalog.document_id, versionId=version.id, runNo=2
    )
    run3 = await _insertRun(
        versionId=version.id,
        parseRunId=run1.parse_run_id,
        runNo=3,
        expectedCount=1,
    )
    _seedRecords(
        stubV2, run3, 1, catalog.document_id, versionId=version.id, runNo=3
    )

    # run2 先发布（凑满三批 VERIFIED，触发保留窗口清理路径）
    result2 = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(), indexRunId=run2, catalogId=catalog.id
    )
    assert result2["published"] is True

    result3 = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(), indexRunId=run3, catalogId=catalog.id
    )
    # 清理失败不改发布结果：run1 RETIRED（清理标记）+ 指针前进到 run3
    assert result3 == {
        "state": "VERIFIED", "published": True, "retired": [run1.id], "deferred": False,
    }
    assert (await _runState(run1.id))[0] == INDEX_RUN_STATE_RETIRED
    assert await _pointerOf(catalog.id) == run3
    # 失败的删除调用不计入成功记录（未删净，可按 run 补删）
    assert stubV2.deletedRunIds == []
