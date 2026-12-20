"""P0-02 共享夹具：两个文件版本 + 同版本两次索引 + 唯一内容标记。

**为什么需要它**（任务书 P0-02.T02）：
> 准备两个文件版本和同版本两次索引，生成唯一内容标记。先记录正常检索与故障时
> 的指针、可见集合及运行状态。

本模块提供**可重放**的构造件与读数件，让验收用例只描述「期望」，不重复
拼装状态机：

- **两个文件版本**：同一 catalog 下的版本 A / B（字节不同 ⇒ sha256 不同 ⇒
  各自独立 parse run 与 index run）；
- **同版本两次索引**：对版本 A 再跑一次 ``REINDEX_INDEX`` ⇒ 同 ``version_id``
  下两个 index run（run_no 递增）⇒ 可验「重复投递不产生重复有效片段」；
- **唯一内容标记**：每个块正文带 ``P002-<run 标记>-<序号>`` ⇒ 命中哪一条、
  首中尾各是什么都能逐字断言（不靠「看起来对」）；
- **读数件**：指针（``published_index_run_id`` / ``published_version_id``）、
  可见集合（v2 命中按指针过滤后的集合）、运行状态（各 index_run 的
  state/error_code/written_count）。

⚠️ 本模块**不是**测试文件（无 ``test_`` 前缀）⇒ 不进 CI 分片、不被收集。
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_index_models import DocumentIndexRun
from app.domain.document_pipeline_models import DocumentVersion
from app.domain.models import DocumentCatalog

#: 上传路径与对象存储桶名（与既有测试同款）。
UPLOAD_PATH = "/api/v1/documents/upload-async"
BUCKET = "qa-knowledge-sources"
TEXT_MIME = "text/plain"
WORKER_ID = "worker-p002"

#: 标记前缀（断言用；出现在 chunk 正文里）。
MARKER_PREFIX = "P002"


def uniqueSuffix() -> str:
    return uuid.uuid4().hex[:10]


def markerFor(runTag: str, seq: int) -> str:
    """唯一内容标记（``runTag`` 区分批次，``seq`` 区分块）。"""
    return f"{MARKER_PREFIX}-{runTag}-{seq:04d}"


def markerBlocks(runTag: str, count: int) -> list[Any]:
    """造 ``count`` 个块：每块独立页 ⇒ 切分不跨页 ⇒ 一块一片（标记可逐字断言）。"""
    from app.services.document_parser import TextBlock

    return [
        TextBlock(
            text=f"{markerFor(runTag, i)} 供应商 {i} 号的到货明细",
            page_number=i + 1,
            section_name=f"章节{i + 1}",
            paragraph_no=i + 1,
        )
        for i in range(count)
    ]


class FakeMinio:
    """最小 MinIO 替身（upload-async 归档路径需要）。"""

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


@dataclass
class V2Store:
    """Milvus v2 集合替身（按 run 记账 + 按 chunk_id 检索）。

    只实现 P0-02 需要的两个读面：

    - ``index_run_id == N``（发布对账）；
    - ``chunk_id in [...]`` / ``document_id == "..."``（标记检索与删除链）。

    写面（``insert``）按调用方给的记录原样记账 ⇒ 与生产同形状（15 字段）。
    """

    recordsByRun: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    deletedRunIds: list[int] = field(default_factory=list)
    allRecords: list[dict[str, Any]] = field(default_factory=list)

    def insert(self, records: list[dict[str, Any]]) -> int:
        """按**生产同形**写入：先删同 ``vector_id`` 的旧行，再插新行。

        生产 ``insertDocumentChunksV2`` 是「delete(vector_id in [...]) → insert」
        ⇒ 同一 vector_id 永远只有一行。替身若只是追加，写两次就会出现**重复行**
        ⇒ 被新的「多余片段」检测判成永远对不上账（假失败）。
        """
        for record in records:
            vectorId = record.get("vector_id")
            self.allRecords[:] = [
                r for r in self.allRecords if r.get("vector_id") != vectorId
            ]
            self.recordsByRun.setdefault(record["index_run_id"], []).append(record)
            self.allRecords.append(record)
        return len(records)

    def query(
        self, expr: str, *, outputFields: list[str], limit: int = 10
    ) -> list[dict[str, Any]]:
        runMatch = re.search(r"index_run_id == (\d+)", expr)
        chunkMatch = re.search(r'chunk_id in \[([^\]]*)\]', expr)
        docMatch = re.search(r'document_id == "([^"]*)"', expr)
        rows = list(self.allRecords)
        if runMatch is not None:
            rows = [r for r in rows if r.get("index_run_id") == int(runMatch.group(1))]
        if chunkMatch is not None:
            wanted = {
                item.strip().strip('"')
                for item in chunkMatch.group(1).split(",")
                if item.strip()
            }
            rows = [r for r in rows if r.get("chunk_id") in wanted]
        if docMatch is not None:
            rows = [r for r in rows if r.get("document_id") == docMatch.group(1)]
        projected = [
            {field: row.get(field) for field in outputFields} for row in rows
        ]
        return projected[:limit]

    def deleteByRun(self, indexRunId: int) -> None:
        self.deletedRunIds.append(indexRunId)
        self.recordsByRun.pop(indexRunId, None)
        self.allRecords[:] = [
            r for r in self.allRecords if r.get("index_run_id") != int(indexRunId)
        ]

    def rowsOfRun(self, indexRunId: int) -> list[dict[str, Any]]:
        return list(self.recordsByRun.get(indexRunId, []))

    def addRows(self, indexRunId: int, rows: list[dict[str, Any]]) -> None:
        """往某个 run 的记录里追加（合成批次：直接造 Milvus 侧的实际片段）。

        同形：同 ``vector_id`` 替换而非追加（与 ``insert`` 一致）。
        """
        for row in rows:
            vectorId = row.get("vector_id")
            self.allRecords[:] = [
                r for r in self.allRecords if r.get("vector_id") != vectorId
            ]
            self.recordsByRun.setdefault(int(indexRunId), []).append(row)
            self.allRecords.append(row)


def installFakeMinio(monkeypatch: pytest.MonkeyPatch) -> FakeMinio:
    """打桩对象存储（upload-async 归档路径需要）。"""
    fake = FakeMinio()
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    return fake


def enableAsyncUploads(monkeypatch: pytest.MonkeyPatch) -> None:
    """打开异步上传、关掉 sidecar 解析（解析由用例打桩）。"""
    from app.config import getSettings

    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
    monkeypatch.setenv("PARSE_ENGINE_URL", "")
    getSettings.cache_clear()


def installV2Store(
    monkeypatch: pytest.MonkeyPatch, fakeMinio: FakeMinio
) -> V2Store:
    """打桩 Milvus v2 三函数 + 读源 / embedding / v1 三函数。

    对账重试退避在打桩路径关闭（无 Bounded 快照窗口，重试只拖慢测试）。
    """
    import app.infrastructure.milvus_client as milvusModule
    import app.services.document_index_publish_service as publishModule
    import app.services.document_source_service as sourceModule
    import app.services.rag_service as ragModule

    store = V2Store()

    async def fakeReadSource(storageUrl: str | None) -> bytes | None:
        if not storageUrl:
            return None
        objectName = sourceModule.objectNameFromStorageUrl(storageUrl)
        return fakeMinio.objects.get((BUCKET, objectName)) if objectName else None

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1] * 2

    monkeypatch.setattr(sourceModule, "readSourceBytes", fakeReadSource)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda documentId: None)
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: len(records)
    )
    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", store.insert)
    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", store.query)
    monkeypatch.setattr(milvusModule, "deleteDocumentChunksV2ByRun", store.deleteByRun)
    monkeypatch.setattr(publishModule, "RECONCILE_ATTEMPTS", 1)
    return store


def stubParser(monkeypatch: pytest.MonkeyPatch, blocks: list[Any]) -> None:
    """把解析打桩成固定块集（Worker / 同步两路径都打）。"""
    import app.services.document_parser as parserModule
    import app.services.rag_service as ragModule

    async def fakeParse(content: bytes, mime: str, filename: str) -> list[Any]:
        return list(blocks)

    monkeypatch.setattr(parserModule, "parse_document", fakeParse)
    monkeypatch.setattr(ragModule, "parse_document", fakeParse)


async def uploadAsync(
    client: Any, *, key: str, filename: str, content: bytes
) -> dict[str, Any]:
    """走 upload-async 上传（返回 receipt）。"""
    resp = await client.post(
        UPLOAD_PATH,
        files={"file": (filename, content, TEXT_MIME)},
        data={"documentType": "SOP", "processingMode": "INDEX"},
        headers={"Idempotency-Key": key},
    )
    assert resp.status_code == 202, resp.text
    return resp.json()


async def uploadVersion(
    client: Any, *, catalogId: int, key: str, filename: str, content: bytes
) -> dict[str, Any]:
    """登记新版本（换版 B 的入口）。"""
    resp = await client.post(
        f"/api/v1/documents/{catalogId}/versions",
        files={"file": (filename, content, TEXT_MIME)},
        data={"versionLabel": "v2.0"},
        headers={
            "X-User-Id": "p002-admin",
            "X-User-Roles": "admin",
            "Idempotency-Key": key,
        },
    )
    assert resp.status_code == 202, resp.text
    return resp.json()


async def reindexIndex(
    client: Any, *, catalogId: int, key: str
) -> dict[str, Any]:
    """同版本再索引一次（``REINDEX_INDEX`` ⇒ 新 INDEX_ONLY 作业 ⇒ 同版本新 run）。"""
    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        json={"kind": "REINDEX_INDEX"},
        headers={
            "X-User-Id": "p002-admin",
            "X-User-Roles": "admin",
            "Idempotency-Key": key,
        },
    )
    assert resp.status_code in (200, 201, 202), resp.text
    return resp.json()


async def runWorker() -> str:
    """跑一轮 Worker（消费队列里的作业）。"""
    from app.infrastructure import database as dbModule
    from app.workers.document_worker import runOnce

    return await runOnce(dbModule.getSessionFactory(), workerId=WORKER_ID)


@dataclass(frozen=True)
class RunState:
    """一个 index_run 的账面快照。"""

    id: int
    versionId: int | None
    runNo: int
    state: str
    errorCode: str | None
    expectedCount: int
    writtenCount: int


@dataclass(frozen=True)
class ChainSnapshot:
    """一次「指针 + 可见集合 + 运行状态」读数。"""

    catalog: DocumentCatalog
    pointerRunId: int | None
    pointerVersionId: int | None
    runs: tuple[RunState, ...]
    visibleChunkIds: tuple[str, ...]

    def runOf(self, runId: int) -> RunState:
        for run in self.runs:
            if run.id == runId:
                return run
        raise KeyError(f"index_run 不在快照里：{runId}")


async def readChain(
    dbSession: AsyncSession,
    store: V2Store,
    *,
    catalogId: int,
    viewerUserId: str | None = None,
) -> ChainSnapshot:
    """读指针、可见集合（按指针过滤）与各 run 的账面。

    ``visibleChunkIds`` 走**生产同款**过滤：v2 全集合命中后按
    ``catalog.published_index_run_id`` 逐条对账（``_filterHitsByPointer``），
    指针 NULL / 不匹配 ⇒ 不可见（fail-closed）。
    """
    from app.services.rag_service import _filterHitsByPointer

    catalog = await dbSession.get(DocumentCatalog, catalogId)
    assert catalog is not None
    # 发布链在**自己的会话**里提交指针 ⇒ 本会话的 identity map 里可能是旧值
    # ⇒ 显式 refresh 一次（READ COMMITTED 下拿到最新已提交行）。
    await dbSession.refresh(catalog)
    runRows = (
        (
            await dbSession.execute(
                select(DocumentIndexRun)
                .join(
                    DocumentVersion,
                    DocumentIndexRun.version_id == DocumentVersion.id,
                )
                .where(DocumentVersion.catalog_id == catalogId)
                .order_by(DocumentIndexRun.id.asc())
            )
        )
        .scalars()
        .all()
    )
    runs = tuple(
        RunState(
            id=run.id,
            versionId=run.version_id,
            runNo=run.run_no,
            state=run.state,
            errorCode=run.error_code,
            expectedCount=run.expected_count,
            writtenCount=run.written_count,
        )
        for run in runRows
    )
    pointerById = {catalog.document_id: catalog.published_index_run_id}
    kept, _dropped = _filterHitsByPointer(store.allRecords, pointerById)
    visible = tuple(
        sorted(str(row.get("chunk_id")) for row in kept)
    )
    return ChainSnapshot(
        catalog=catalog,
        pointerRunId=catalog.published_index_run_id,
        pointerVersionId=catalog.published_version_id,
        runs=runs,
        visibleChunkIds=visible,
    )


def expectedChunkIds(versionId: int, runNo: int, count: int) -> tuple[str, ...]:
    """独立算一遍「本 run 应有的 chunk_id 集合」（**不复用生产推导**）。

    生产侧对账会按 ``(version_id, run_no, expected_count)`` 推导期望集合；测试
    侧独立算一遍 ⇒ 两边任一处口径写错都会被抓到（不会自证自洽）。
    """
    return tuple(
        f"v{versionId}r{runNo}s{seq:04d}" for seq in range(1, count + 1)
    )


def markersIn(text: str) -> tuple[str, ...]:
    """抽出正文里的全部唯一标记（按出现顺序）。"""
    return tuple(re.findall(rf"{MARKER_PREFIX}-[A-Za-z0-9]+-\d{{4}}", text or ""))
