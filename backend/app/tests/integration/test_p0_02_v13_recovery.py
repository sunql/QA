"""P0-02 V1.3（B01）恢复与回退取证 —— B01.04 / B01.05。

任务书 ``B01_P0-02_真实向量发布与恢复_Harness_V1.3.md`` §3：

- **B01.04（T07）**　模拟 flush 超时、进程重启、乱序重发、模型或维度变化。先复查
  状态再有界重试，维度变化隔离重建，超时未证实可查不得发布。
- **B01.05（T08）**　反向切回旧指针与关联索引，核对真实业务查询和重放幂等，附隔离
  集合清理记录。

## 边界

- 只做**取证**（不改生产语义）：全部走生产同款函数
  （``shadowWriteV2`` / ``recoverAfterFlushTimeout`` / ``verifyAndPublishIndexRun`` /
  ``rollbackToVerifiedRun`` / ``RagService.searchDocuments``）。
- Milvus 只用本模块**独占**的逻辑库（``<基库>_p002v13``）；``default`` 库
  由 ``guardIsolatedDatabase`` 物理拦截。
- 业务源只读；不部署生产；不外发业务内容。
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_index_models import (
    INDEX_RUN_STATE_FAILED,
    INDEX_RUN_STATE_VERIFIED,
    INDEX_RUN_STATE_WRITTEN,
)
from app.services.document_index_publish_service import verifyAndPublishIndexRun
from app.tests.integration._p002_v13_support import (
    insertCatalogVersion,
    insertIndexRun,
    insertParseRun,
    installSyntheticEmbedding,
    markerText,
    realV2DatabaseName,
    realV2Rows,
    resetRealV2Collection,
)

pytestmark = pytest.mark.asyncio

_BLOCK_COUNT = 3
_TOPK = 10


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session", autouse=True)
def _isolatedMilvusDatabase() -> None:
    """确保**隔离库**存在（惰性创建；不设则连接报 ``database not found``）。"""
    from app.tests.milvus_isolation import ensureIsolatedDatabaseForTest

    ensureIsolatedDatabaseForTest()


@pytest.fixture(autouse=True)
def _realMilvusEnv(monkeypatch: pytest.MonkeyPatch) -> Any:
    """隔离库每例重建 v2 集合 + v2 读路径（口径同 ``test_p0_02_v13_real_milvus.py``）。"""
    from app.config import getSettings

    monkeypatch.setenv("DOCUMENT_VECTOR_COLLECTION", "v2")
    getSettings.cache_clear()
    installSyntheticEmbedding(monkeypatch)
    resetRealV2Collection()
    yield
    getSettings.cache_clear()


def _factory() -> Any:
    from app.infrastructure import database as dbModule

    return dbModule.getSessionFactory()


def _docId(tag: str) -> str:
    return f"DOC-V13R-{tag}-{uuid.uuid4().hex[:8]}"


def _flushTimeoutError() -> Exception:
    """构造与 pymilvus flush 超时同款的异常（消息特征一致）。"""
    from pymilvus.exceptions import MilvusException

    return MilvusException(
        message="wait for flush timeout, collection: document_embeddings_v2, flusht_ts: 1"
    )


async def _seedCatalog(
    dbSession: AsyncSession, *, tag: str
) -> tuple[int, str, int]:
    """建目录 + 版本 A ⇒ 返回 ``(catalogId, documentId, versionId)``。"""
    documentId = _docId(tag)
    catalogId, versionId = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName="到货明细.txt",
        versionNo=1,
        versionLabel="v1.0",
    )
    return catalogId, documentId, versionId


def _versionedChunks(versionId: int, runNo: int, tag: str, count: int) -> list[Any]:
    """构造**生产同形**的版本化切分产物（chunk_id 走稳定口径）。"""
    from app.services.chunk_splitter import VersionedChunk

    return [
        VersionedChunk(
            chunk_id=f"v{versionId}r{runNo}s{seq:04d}",
            text=markerText(tag, seq),
            sequence=seq,
            block_ids=(f"blk-{tag}-{seq:04d}",),
            page_number=seq,
            section_name=f"章节{seq}",
            paragraph_no=seq,
        )
        for seq in range(1, count + 1)
    ]


def _v1Chunks(versionedChunks: list[Any]) -> list[Any]:
    """v1 侧 chunk（只需 ``.text`` 供对齐守卫逐片比对）。"""
    from types import SimpleNamespace

    return [SimpleNamespace(text=chunk.text) for chunk in versionedChunks]


def _embeddingsFor(versionedChunks: list[Any]) -> list[list[float]]:
    from app.tests.integration._p002_v13_support import syntheticEmbedding

    return [syntheticEmbedding(chunk.text) for chunk in versionedChunks]


async def _writeThroughProductionPath(
    dbSession: AsyncSession,
    *,
    documentId: str,
    versionId: int,
    runNo: int,
    tag: str,
    count: int = _BLOCK_COUNT,
) -> int:
    """走**生产写路径**（``shadowWriteV2``）写入一个批次 ⇒ 返回 index_run id。"""
    from app.services.document_index_service import shadowWriteV2

    parseRunId = await insertParseRun(dbSession, versionId=versionId)
    runId = await insertIndexRun(
        dbSession,
        versionId=versionId,
        parseRunId=parseRunId,
        runNo=runNo,
        expectedCount=count,
        state="WRITING",
    )
    versioned = _versionedChunks(versionId, runNo, tag, count)
    written, status = await shadowWriteV2(
        _factory(),
        origin="v13-b01-test",
        snapshot={
            "document_id": documentId,
            "version_id": versionId,
            "effective_date": "",
            "security_level": "",
        },
        chunks=_v1Chunks(versioned),
        embeddings=_embeddingsFor(versioned),
        versionedChunks=versioned,
        indexRunId=runId,
        parseRunId=parseRunId,
    )
    assert status == "WRITTEN", (status, written)
    assert written == count, written
    return runId


async def _pointerOf(dbSession: AsyncSession, *, catalogId: int) -> int | None:
    from app.domain.models import DocumentCatalog

    catalog = await dbSession.get(DocumentCatalog, catalogId)
    assert catalog is not None
    await dbSession.refresh(catalog)
    return catalog.published_index_run_id


async def _delivered(
    dbSession: AsyncSession,
    *,
    catalogId: int,
    queryText: str,
    topK: int = _TOPK,
) -> list[dict[str, Any]]:
    """生产同款读取路径（读前显式 refresh 目录行 ⇒ 指针不陈旧）。"""
    from app.domain.models import DocumentCatalog
    from app.services.rag_service import RagService

    catalog = await dbSession.get(DocumentCatalog, catalogId)
    assert catalog is not None
    await dbSession.refresh(catalog)
    return await RagService().searchDocuments(queryText, session=dbSession, top_k=topK)


def _deliveredRunIds(hits: list[dict[str, Any]]) -> set[int]:
    return {int(hit["index_run_id"]) for hit in hits if hit.get("index_run_id") is not None}


# ---------------------------------------------------------------------------
# B01.04（T07）：flush 超时 / 进程重启 / 乱序重发 / 模型与维度变化
# ---------------------------------------------------------------------------


async def test_b0104_flush_timeout_with_landed_data_is_not_duplicated(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """flush 超时但数据**已落库** ⇒ 复查确认后按已写入记账，**不重复插入**。"""
    import app.infrastructure.milvus_client as milvusModule

    catalogId, documentId, versionId = await _seedCatalog(dbSession, tag="T07A")
    original = milvusModule.insertDocumentChunksV2
    calls: list[int] = []

    def flakyInsert(records):
        calls.append(len(records))
        original(records)  # 数据**真的**落库
        raise _flushTimeoutError()

    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", flakyInsert)

    runId = await _writeThroughProductionPath(
        dbSession, documentId=documentId, versionId=versionId, runNo=1, tag="A"
    )

    assert calls == [_BLOCK_COUNT], f"每批次只写一次：{calls}"
    rows = realV2Rows(f"index_run_id == {runId}", limit=64)
    assert len(rows) == _BLOCK_COUNT, f"行数不得增（重复插入）：{len(rows)}"
    from app.domain.document_index_models import DocumentIndexRun

    run = await dbSession.get(DocumentIndexRun, runId)
    assert run is not None
    assert run.state == INDEX_RUN_STATE_WRITTEN, run.state
    assert run.written_count == _BLOCK_COUNT, run.written_count
    assert run.error_code is None, run.error_code

    # 复查通过 ⇒ 正常发布
    result = await verifyAndPublishIndexRun(
        _factory(), indexRunId=runId, catalogId=catalogId
    )
    assert result["state"] == INDEX_RUN_STATE_VERIFIED, result
    assert result["published"] is True, result
    assert await _pointerOf(dbSession, catalogId=catalogId) == runId
    delivered = await _delivered(
        dbSession, catalogId=catalogId, queryText=markerText("A", 1)
    )
    assert delivered, "已落库批次应可查"


async def test_b0104_flush_timeout_without_data_must_not_publish(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """flush 超时且**未证实可查** ⇒ 批次 FAILED，**不得发布**（指针不动）。"""
    import app.infrastructure.milvus_client as milvusModule

    catalogId, documentId, versionId = await _seedCatalog(dbSession, tag="T07B")

    def failingInsert(records):
        raise _flushTimeoutError()

    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", failingInsert)

    parseRunId = await insertParseRun(dbSession, versionId=versionId)
    runId = await insertIndexRun(
        dbSession,
        versionId=versionId,
        parseRunId=parseRunId,
        runNo=1,
        expectedCount=_BLOCK_COUNT,
        state="WRITING",
    )
    from app.services.document_index_service import shadowWriteV2

    versioned = _versionedChunks(versionId, 1, "A", _BLOCK_COUNT)
    written, status = await shadowWriteV2(
        _factory(),
        origin="v13-b01-test",
        snapshot={
            "document_id": documentId,
            "version_id": versionId,
            "effective_date": "",
            "security_level": "",
        },
        chunks=_v1Chunks(versioned),
        embeddings=_embeddingsFor(versioned),
        versionedChunks=versioned,
        indexRunId=runId,
        parseRunId=parseRunId,
    )
    assert written == 0, written
    assert status == "FAILED", status

    from app.domain.document_index_models import DocumentIndexRun

    run = await dbSession.get(DocumentIndexRun, runId)
    assert run is not None
    assert run.state == INDEX_RUN_STATE_FAILED, run.state
    assert run.error_code == "INDEX_V2_FLUSH_UNKNOWN", run.error_code
    assert realV2Rows(f"index_run_id == {runId}", limit=64) == []

    # 超时未证实可查 ⇒ 不得发布
    result = await verifyAndPublishIndexRun(
        _factory(), indexRunId=runId, catalogId=catalogId
    )
    assert result["published"] is False, result
    assert result["state"] == INDEX_RUN_STATE_FAILED, result
    assert await _pointerOf(dbSession, catalogId=catalogId) is None


async def test_b0104_reconcile_retries_are_bounded(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """对账查询瞬时异常 ⇒ **有界重试**（退避后成功），不是一次就钉死。"""
    import app.infrastructure.milvus_client as milvusModule
    import app.services.document_index_publish_service as publishModule

    catalogId, documentId, versionId = await _seedCatalog(dbSession, tag="T07C")
    runId = await _writeThroughProductionPath(
        dbSession, documentId=documentId, versionId=versionId, runNo=1, tag="A"
    )
    real = milvusModule.queryDocumentChunksV2
    calls = {"n": 0}

    def flakyQuery(expr, *, outputFields, limit=10, **kwargs):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("milvus query transient failure")
        return real(expr, outputFields=outputFields, limit=limit, **kwargs)

    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", flakyQuery)
    monkeypatch.setattr(publishModule, "RECONCILE_RETRY_INTERVAL_SECONDS", 0.01)

    result = await verifyAndPublishIndexRun(
        _factory(), indexRunId=runId, catalogId=catalogId
    )
    assert calls["n"] == 3, f"应退避重试到第三次，实得 {calls['n']} 次"
    assert result["state"] == INDEX_RUN_STATE_VERIFIED, result
    assert result["published"] is True, result


async def test_b0104_process_restart_replay_is_idempotent(
    dbSession: AsyncSession,
) -> None:
    """进程重启（**新会话工厂**）后重放发布 ⇒ 指针不动、行数不增（幂等）。"""
    from sqlalchemy.ext.asyncio import AsyncSession as _AsyncSession
    from sqlalchemy.ext.asyncio import async_sessionmaker

    catalogId, documentId, versionId = await _seedCatalog(dbSession, tag="T07D")
    runId = await _writeThroughProductionPath(
        dbSession, documentId=documentId, versionId=versionId, runNo=1, tag="A"
    )
    first = await verifyAndPublishIndexRun(
        _factory(), indexRunId=runId, catalogId=catalogId
    )
    assert first["published"] is True, first
    pointer = await _pointerOf(dbSession, catalogId=catalogId)
    assert pointer == runId
    rowsBefore = len(realV2Rows(f"index_run_id == {runId}", limit=64))

    # 模拟「进程重启」：用**新的会话工厂**（新连接池）再发一次同样的发布
    from app.infrastructure import database as dbModule

    engine = dbModule._engine
    assert engine is not None
    restartedFactory = async_sessionmaker(
        engine, class_=_AsyncSession, expire_on_commit=False, autoflush=False
    )
    replay = await verifyAndPublishIndexRun(
        restartedFactory, indexRunId=runId, catalogId=catalogId
    )
    assert replay["state"] == INDEX_RUN_STATE_VERIFIED, replay
    assert replay["published"] is True, replay
    assert await _pointerOf(dbSession, catalogId=catalogId) == pointer
    rowsAfter = len(realV2Rows(f"index_run_id == {runId}", limit=64))
    assert rowsAfter == rowsBefore, f"重放不得增行：{rowsBefore} → {rowsAfter}"


async def test_b0104_out_of_order_resend_does_not_roll_pointer_back(
    dbSession: AsyncSession,
) -> None:
    """乱序重发（先发新版、后发旧版）⇒ 指针**不回滚**。"""
    from app.tests.integration._p002_v13_support import addVersionToCatalog

    catalogId, documentId, versionA = await _seedCatalog(dbSession, tag="T07E")
    runA = await _writeThroughProductionPath(
        dbSession, documentId=documentId, versionId=versionA, runNo=1, tag="A"
    )
    await verifyAndPublishIndexRun(_factory(), indexRunId=runA, catalogId=catalogId)

    versionB = await addVersionToCatalog(
        dbSession, catalogId=catalogId, versionNo=2, versionLabel="v2.0"
    )
    runB = await _writeThroughProductionPath(
        dbSession, documentId=documentId, versionId=versionB, runNo=1, tag="B"
    )
    await verifyAndPublishIndexRun(_factory(), indexRunId=runB, catalogId=catalogId)
    winner = await _pointerOf(dbSession, catalogId=catalogId)
    assert winner == runB

    # 乱序重发：旧批次后到
    late = await verifyAndPublishIndexRun(
        _factory(), indexRunId=runA, catalogId=catalogId
    )
    assert late["state"] == INDEX_RUN_STATE_VERIFIED, late
    assert late["published"] is False, late
    assert await _pointerOf(dbSession, catalogId=catalogId) == winner


async def test_b0104_model_or_dimension_change_isolates_old_batch(
    dbSession: AsyncSession,
) -> None:
    """模型 / 维度变化 ⇒ **旧批次被隔离**（不交付）⇒ 需重建才能恢复。"""
    from app.domain.document_index_models import DocumentIndexRun

    catalogId, documentId, versionId = await _seedCatalog(dbSession, tag="T07F")
    runId = await _writeThroughProductionPath(
        dbSession, documentId=documentId, versionId=versionId, runNo=1, tag="A"
    )
    await verifyAndPublishIndexRun(_factory(), indexRunId=runId, catalogId=catalogId)
    delivered = await _delivered(
        dbSession, catalogId=catalogId, queryText=markerText("A", 1)
    )
    assert delivered, "同模型同维度时旧批次可查"

    # 模型换版 ⇒ 旧批次与当前身份不一致 ⇒ 隔离（零交付）
    run = await dbSession.get(DocumentIndexRun, runId)
    assert run is not None
    run.embedding_model = "bge-m3-v2"
    await dbSession.commit()
    afterModel = await _delivered(
        dbSession, catalogId=catalogId, queryText=markerText("A", 1)
    )
    assert afterModel == [], f"换模型后旧批次不得交付：{afterModel}"

    # 维度变化 ⇒ 同样隔离
    run.embedding_model = "bge-m3:latest"
    run.embedding_dimension = 512
    await dbSession.commit()
    afterDimension = await _delivered(
        dbSession, catalogId=catalogId, queryText=markerText("A", 1)
    )
    assert afterDimension == [], f"换维度后旧批次不得交付：{afterDimension}"


# ---------------------------------------------------------------------------
# B01.05（T08）：反向切回旧指针 + 真实业务查询 + 重放幂等 + 清理记录
# ---------------------------------------------------------------------------


async def test_b0105_rollback_restores_old_pointer_and_real_query(
    dbSession: AsyncSession,
) -> None:
    """回退到旧批次 ⇒ 指针反向切回、真实业务查询回到旧内容。"""
    from app.services.document_index_publish_service import rollbackToVerifiedRun
    from app.tests.integration._p002_v13_support import addVersionToCatalog

    catalogId, documentId, versionA = await _seedCatalog(dbSession, tag="T08A")
    runA = await _writeThroughProductionPath(
        dbSession, documentId=documentId, versionId=versionA, runNo=1, tag="A"
    )
    await verifyAndPublishIndexRun(_factory(), indexRunId=runA, catalogId=catalogId)

    versionB = await addVersionToCatalog(
        dbSession, catalogId=catalogId, versionNo=2, versionLabel="v2.0"
    )
    runB = await _writeThroughProductionPath(
        dbSession, documentId=documentId, versionId=versionB, runNo=1, tag="B"
    )
    await verifyAndPublishIndexRun(_factory(), indexRunId=runB, catalogId=catalogId)
    assert await _pointerOf(dbSession, catalogId=catalogId) == runB
    newHits = await _delivered(
        dbSession, catalogId=catalogId, queryText=markerText("B", 1)
    )
    assert _deliveredRunIds(newHits) == {runB}, newHits

    # 反向切回旧指针
    rollback = await rollbackToVerifiedRun(
        _factory(), catalogId=catalogId, targetIndexRunId=runA
    )
    assert rollback["rolledBack"] is True, rollback
    assert rollback["fromIndexRunId"] == runB, rollback
    assert rollback["toIndexRunId"] == runA, rollback
    assert await _pointerOf(dbSession, catalogId=catalogId) == runA

    # 真实业务查询回到旧内容
    oldHits = await _delivered(
        dbSession, catalogId=catalogId, queryText=markerText("A", 1)
    )
    assert oldHits, "回退后旧批次应可查"
    assert _deliveredRunIds(oldHits) == {runA}, oldHits
    afterRollback = await _delivered(
        dbSession, catalogId=catalogId, queryText=markerText("B", 1)
    )
    assert runB not in _deliveredRunIds(afterRollback), afterRollback


async def test_b0105_rollback_rejects_invalid_targets(
    dbSession: AsyncSession,
) -> None:
    """回退目标失效（RETIRED / 非 VERIFIED / 待生效版本）⇒ 拒绝，不静默降级。"""
    from app.domain.exceptions import ConflictError
    from app.services.document_index_publish_service import rollbackToVerifiedRun

    catalogId, documentId, versionId = await _seedCatalog(dbSession, tag="T08B")
    runId = await _writeThroughProductionPath(
        dbSession, documentId=documentId, versionId=versionId, runNo=1, tag="A"
    )
    await verifyAndPublishIndexRun(_factory(), indexRunId=runId, catalogId=catalogId)

    # 目标不存在 ⇒ NotFound
    from app.domain.exceptions import NotFoundError

    with pytest.raises(NotFoundError):
        await rollbackToVerifiedRun(
            _factory(), catalogId=catalogId, targetIndexRunId=999999
        )

    # 目标批次非 VERIFIED（WRITTEN）⇒ ConflictError
    from app.domain.document_index_models import DocumentIndexRun

    pendingRun = await insertIndexRun(
        dbSession,
        versionId=versionId,
        parseRunId=await insertParseRun(dbSession, versionId=versionId),
        runNo=9,
        expectedCount=_BLOCK_COUNT,
        state=INDEX_RUN_STATE_WRITTEN,
    )
    with pytest.raises(ConflictError):
        await rollbackToVerifiedRun(
            _factory(), catalogId=catalogId, targetIndexRunId=pendingRun
        )
    assert await _pointerOf(dbSession, catalogId=catalogId) == runId

    # 目标批次 RETIRED（已清理）⇒ ConflictError
    retired = await dbSession.get(DocumentIndexRun, runId)
    assert retired is not None
    retired.state = "RETIRED"
    await dbSession.commit()
    with pytest.raises(ConflictError):
        await rollbackToVerifiedRun(
            _factory(), catalogId=catalogId, targetIndexRunId=runId
        )


async def test_b0105_isolated_collection_cleanup_record(
    dbSession: AsyncSession,
) -> None:
    """**隔离集合清理记录**：清空独占库的 v2 集合 ⇒ 残留行归零 + 记录落盘。"""
    from pymilvus import Collection, utility

    from app.infrastructure.milvus_client import _connAlias, ensureDocumentCollectionV2
    from app.infrastructure.milvus_collections import (
        DOCUMENT_EMBEDDINGS_V2_COLLECTION,
    )
    from app.tests.integration._p002_v13_support import writeEvidenceCsv

    catalogId, documentId, versionId = await _seedCatalog(dbSession, tag="T08C")
    runId = await _writeThroughProductionPath(
        dbSession, documentId=documentId, versionId=versionId, runNo=1, tag="A"
    )
    before = len(realV2Rows(f"index_run_id == {runId}", limit=64))
    assert before == _BLOCK_COUNT, before

    # 清理：删除独占库里的 v2 集合（default 库被 guardIsolatedDatabase 拦死）
    ensureDocumentCollectionV2()
    if utility.has_collection(
        DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias()
    ):
        Collection(
            DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias()
        ).drop()
    ensureDocumentCollectionV2()
    after = len(realV2Rows(f"index_run_id == {runId}", limit=64))
    assert after == 0, f"清理后残留行应归零：{after}"

    writeEvidenceCsv(
        "collection-cleanup.csv",
        ["item", "value"],
        [
            ["milvus_database", realV2DatabaseName()],
            ["collection", DOCUMENT_EMBEDDINGS_V2_COLLECTION],
            ["rows_before_cleanup", before],
            ["rows_after_cleanup", after],
            ["guard", "app/tests/milvus_isolation.py::guardIsolatedDatabase"],
        ],
    )
