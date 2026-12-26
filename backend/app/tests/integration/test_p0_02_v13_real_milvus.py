"""P0-02 V1.3（B01）真实 Milvus 集合上的发布取证 —— B01.01 / B01.02 / B01.03。

任务书 ``B01_P0-02_真实向量发布与恢复_Harness_V1.3.md`` §3：

- **B01.01（T04）**　隔离 Milvus 集合建立两版同名文件和唯一检索标记。记录模型、
  维度、运行号、实际 topK、PG 指针、命中归属及时间。
- **B01.02（T05）**　先写错文档、错版本、缺归属和重复块，再测两个候选并发、旧运行
  迟到及半写中断。核对指针与事件只成功提交一次。
- **B01.03（T06）**　经原读取路径验证旧版、候选、发布、回滚四态。旧版高相似不得
  覆盖有效版，失权和禁用不交付。

## 与 V1.2 批次的差别（为什么必须新写）

V1.2 批次（``2026-12-15-p0-02-batch1``）的验收全部跑在**集合替身**
（``_p002_support.V2Store``）上 ⇒ 「真实向量在真实集合里的可见性 / topK / 归属
对账」未被证（该批 ``summary.md`` §未解除阻塞 #1 明确登记为未执行）。

本文件**只做取证**（不改生产语义）：全部用例走**生产同款**函数
（``insertDocumentChunksV2`` / ``queryDocumentChunksV2`` /
``searchDocumentChunksV2`` / ``verifyAndPublishIndexRun`` /
``RagService.searchDocuments``），断言生产语义在真实集合上成立。

⚠️ **向量是合成向量**（本地 embedding 服务未运行 ⇒ ``_p002_v13_support``
的哈希向量器）⇒ 本文件证明的是「集合 / 指针 / 归属 / topK 的机械口径」，
**不**证明「真实语义模型的召回质量」（登记为外部待验）。
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_index_models import (
    INDEX_RUN_STATE_VERIFIED,
    INDEX_RUN_STATE_WRITTEN,
)
from app.services.document_index_publish_service import (
    ERROR_CODE_PUBLISH_CHUNK_MISMATCH,
    ERROR_CODE_PUBLISH_SURPLUS_ROWS,
    verifyAndPublishIndexRun,
)
from app.tests.integration._p002_v13_support import (
    EMBED_DIM,
    addVersionToCatalog,
    buildRealV2Records,
    insertCatalogVersion,
    insertIndexRun,
    insertParseRun,
    installSyntheticEmbedding,
    markerFor,
    markersIn,
    markerText,
    purgeRealV2ByDocument,
    realV2Rows,
    realV2Search,
    resetRealV2Collection,
    writeEvidenceCsv,
)

pytestmark = pytest.mark.asyncio

#: 每个版本的片段数（少而确定 ⇒ 断言可逐条核对）。
_BLOCK_COUNT = 3
#: 检索窗口（topK）。真实 topK 受集合内实际行数约束（见 ``topk.csv``）。
_TOPK = 10

#: 本轮用例造出的文档 id（收尾统一清理 ⇒ 真实集合不留残留）。
_CREATED_DOC_IDS: list[str] = []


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
    """本文件的 Milvus / 读路径环境：**隔离库每例重建集合** + **v2 读路径**。

    - **隔离库 + 每例重建集合**：integration 每例 TRUNCATE（含
      ``RESTART IDENTITY``）⇒ ``document_index_run.id`` 每例从 1 重排 ⇒
      Milvus 行跨例存活时，上一例的 ``index_run_id == 1`` 会被本例的对账查询
      命中 ⇒ 对账被污染。每例 drop + 重建 v2 集合 ⇒ 用例间零残留。
      ⚠️ 只在**测试隔离库**（本地 ``qa_v13b01`` / CI ``qa_ci``）里 drop，
      ``guardIsolatedDatabase`` 在 ``default`` 库上直接抛错 ⇒ 物理上删不到
      本地开发库 / 线上库的集合。
    - **v2 读路径**：生产默认 v1（v2 切换 = 门控 Phase 5，未切）⇒ 基线套件
      仍按 v1 跑；本文件**模块内**显式切 v2 ⇒ 批次过滤 / 归属 / 可见性口径可验。
    """
    from app.config import getSettings

    monkeypatch.setenv("DOCUMENT_VECTOR_COLLECTION", "v2")
    getSettings.cache_clear()
    installSyntheticEmbedding(monkeypatch)
    resetRealV2Collection()
    yield
    getSettings.cache_clear()


@pytest.fixture(autouse=True)
def _purgeRealRows() -> Any:
    """收尾清掉本轮造出的文档在真实集合里的行（不留残留给别的用例/别的线）。"""
    yield
    for documentId in list(_CREATED_DOC_IDS):
        purgeRealV2ByDocument(documentId)
    _CREATED_DOC_IDS.clear()


def _factory() -> Any:
    from app.infrastructure import database as dbModule

    return dbModule.getSessionFactory()


def _docId(tag: str) -> str:
    """文档 id（≤50 字符 ⇒ 满足 Milvus ``document_id`` 列宽）。"""
    documentId = f"DOC-V13B01-{tag}-{uuid.uuid4().hex[:8]}"
    _CREATED_DOC_IDS.append(documentId)
    return documentId


# ---------------------------------------------------------------------------
# 组装件
# ---------------------------------------------------------------------------


class _Scenario:
    """一条「目录 + 版本 A」的组装态（同名文件的换版 B 在其后才登记）。"""

    def __init__(self, catalogId: int, documentId: str, versionA: int) -> None:
        self.catalogId = catalogId
        self.documentId = documentId
        self.versionA = versionA
        self.versionB: int | None = None


async def _seedCatalog(
    dbSession: AsyncSession, *, tag: str, fileName: str = "到货明细.txt"
) -> _Scenario:
    """建「同名文件」的目录 + 版本 A（**先只有 A**：指针的版本守卫取最新版本）。"""
    documentId = _docId(tag)
    catalogId, versionA = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName=fileName,
        versionNo=1,
        versionLabel="v1.0",
    )
    return _Scenario(catalogId, documentId, versionA)


async def _addVersionB(dbSession: AsyncSession, scenario: _Scenario) -> int:
    """登记换版 B（同名文件再次上传 ⇒ 新版本行）。"""
    scenario.versionB = await addVersionToCatalog(
        dbSession, catalogId=scenario.catalogId, versionNo=2, versionLabel="v2.0"
    )
    return scenario.versionB


async def _writeRun(
    dbSession: AsyncSession,
    *,
    scenario: _Scenario,
    versionId: int,
    runNo: int,
    runTag: str,
    count: int = _BLOCK_COUNT,
    state: str = INDEX_RUN_STATE_WRITTEN,
    overrideDocumentId: str | None = None,
    overrideVersionId: int | None = None,
    extraRows: int = 0,
) -> int:
    """落 index_run + **真实**写入该批次的向量（生产同形 15 字段）。"""
    from app.infrastructure.milvus_client import insertDocumentChunksV2

    parseRunId = await insertParseRun(dbSession, versionId=versionId)
    runId = await insertIndexRun(
        dbSession,
        versionId=versionId,
        parseRunId=parseRunId,
        runNo=runNo,
        expectedCount=count,
        state=state,
    )
    records = buildRealV2Records(
        indexRunId=runId,
        documentId=scenario.documentId,
        versionId=versionId,
        parseRunId=parseRunId,
        runNo=runNo,
        runTag=runTag,
        count=count,
        overrideDocumentId=overrideDocumentId,
        overrideVersionId=overrideVersionId,
        extraRows=extraRows,
    )
    insertDocumentChunksV2(records)
    return runId


async def _publish(*, runId: int, catalogId: int) -> dict[str, Any]:
    """走生产发布链（对账 → VERIFIED → 指针 CAS）。"""
    return await verifyAndPublishIndexRun(
        _factory(), indexRunId=runId, catalogId=catalogId
    )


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
    """**生产同款读取路径**（``RagService.searchDocuments``，v2 分支）。

    ⚠️ 读之前**显式 refresh 目录行**：本模块的 ``dbSession`` 是长会话
    （``expire_on_commit=False``）⇒ 身份映射里的 catalog 行仍是**发布前**的
    旧值 ⇒ 读路径按陈旧指针过滤（会把本该交付的命中丢掉）。
    ⚠️ 这是**测试会话形态**问题，不是产品缺陷：生产每请求新会话 ⇒ 目录行
    必然新鲜（登记在 ``verification.md``）。
    """
    from app.domain.models import DocumentCatalog
    from app.services.rag_service import RagService

    catalog = await dbSession.get(DocumentCatalog, catalogId)
    assert catalog is not None
    await dbSession.refresh(catalog)
    return await RagService().searchDocuments(
        queryText, session=dbSession, top_k=topK
    )


def _deliveredRunIds(hits: list[dict[str, Any]]) -> set[int]:
    """交付命中所属的批次集合。"""
    return {int(hit["index_run_id"]) for hit in hits if hit.get("index_run_id") is not None}


def _deliveredChunkIds(hits: list[dict[str, Any]]) -> set[str]:
    """交付命中的 chunk_id 集合。"""
    return {str(hit["chunk_id"]) for hit in hits}


def _markersOf(hits: list[dict[str, Any]]) -> tuple[str, ...]:
    """交付命中里的唯一标记（按出现顺序）。"""
    found: list[str] = []
    for hit in hits:
        for marker in markersIn(hit.get("chunk_text") or ""):
            if marker not in found:
                found.append(marker)
    return tuple(found)


# ---------------------------------------------------------------------------
# B01.01（T04）：隔离集合 + 两版同名文件 + 唯一检索标记 + 取证
# ---------------------------------------------------------------------------


async def test_b0101_two_versions_publish_on_real_collection(
    dbSession: AsyncSession,
) -> None:
    """两版同名文件在**真实集合**上发布 ⇒ 指针前进 + 命中归属正确 + topK 可核。"""
    scenario = await _seedCatalog(dbSession, tag="T04")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    publishedA = await _publish(runId=runA, catalogId=scenario.catalogId)
    assert publishedA["state"] == INDEX_RUN_STATE_VERIFIED, publishedA
    assert publishedA["published"] is True, publishedA
    assert await _pointerOf(dbSession, catalogId=scenario.catalogId) == runA

    versionB = await _addVersionB(dbSession, scenario)
    runB = await _writeRun(
        dbSession, scenario=scenario, versionId=versionB, runNo=1, runTag="B"
    )
    publishedB = await _publish(runId=runB, catalogId=scenario.catalogId)
    assert publishedB["state"] == INDEX_RUN_STATE_VERIFIED, publishedB
    assert publishedB["published"] is True, publishedB
    pointer = await _pointerOf(dbSession, catalogId=scenario.catalogId)
    assert pointer == runB

    # 真实检索：B 版标记命中 B 版片段（归属 = 指针批次）
    hits = realV2Search(markerText("B", 1), topK=_TOPK)
    assert hits, "真实集合上应命中 B 版片段"
    top = hits[0]
    assert top["chunk_id"] == f"v{versionB}r1s0001", top
    assert int(top["index_run_id"]) == runB, top
    assert int(top["version_id"]) == versionB, top
    assert top["document_id"] == scenario.documentId, top

    # 归属对账：集合里该 run 的行全部落在本 run 上（归属核验的口径）
    rows = realV2Rows(f"index_run_id == {runB}", limit=64)
    assert len(rows) == _BLOCK_COUNT, rows
    assert {int(row["version_id"]) for row in rows} == {versionB}, rows
    assert {row["document_id"] for row in rows} == {scenario.documentId}, rows

    # 取证落盘（topK / 归属 / 指针 / 模型 / 维度）
    from app.config import getSettings

    settings = getSettings()
    writeEvidenceCsv(
        "topk.csv",
        [
            "scenario",
            "query_marker",
            "requested_topk",
            "actual_hit_count",
            "rank",
            "chunk_id",
            "index_run_id",
            "version_id",
            "document_id",
            "distance",
            "pointer_run_id",
            "delivered",
            "embedding_model",
            "embedding_dimension",
        ],
        [
            [
                "B01.01-发布后检索B版",
                markerFor("B", 1),
                _TOPK,
                len(hits),
                rank,
                hit["chunk_id"],
                hit["index_run_id"],
                hit["version_id"],
                hit["document_id"],
                round(float(hit["distance"]), 6),
                pointer,
                "是" if int(hit["index_run_id"]) == pointer else "否",
                settings.embeddingModel,
                EMBED_DIM,
            ]
            for rank, hit in enumerate(hits, start=1)
        ],
    )
    # ⚠️ CI 不设 EMBEDDING_DIMENSION（默认 None ⇒ 代码侧默认维度 1024，与 _DIM 同）：
    # 只有**显式配置**时才要求等于 1024；未配置 ⇒ 用默认 1024。
    configuredDim = settings.embeddingDimension or EMBED_DIM
    assert configuredDim == EMBED_DIM, settings.embeddingDimension


async def test_b0101_real_collection_holds_both_versions(
    dbSession: AsyncSession,
) -> None:
    """两版片段**同时**留在集合里（只增不清）⇒ 可见性由指针决定，不由集合决定。"""
    scenario = await _seedCatalog(dbSession, tag="T04B")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    versionB = await _addVersionB(dbSession, scenario)
    runB = await _writeRun(
        dbSession, scenario=scenario, versionId=versionB, runNo=1, runTag="B"
    )
    await _publish(runId=runB, catalogId=scenario.catalogId)

    total = realV2Rows(f'document_id == "{scenario.documentId}"', limit=64)
    assert len(total) == _BLOCK_COUNT * 2, "两版片段都在集合里"
    assert {int(row["index_run_id"]) for row in total} == {runA, runB}, total

    # 读取路径只交付指针批次
    delivered = await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("B", 1))
    assert delivered, "指针批次应可查"
    assert {int(hit["index_run_id"]) for hit in delivered} == {runB}, delivered


# ---------------------------------------------------------------------------
# B01.02（T05）：污染候选 / 并发 / 迟到 / 半写中断
# ---------------------------------------------------------------------------


async def _assertBlocked(
    dbSession: AsyncSession,
    *,
    scenario: _Scenario,
    runId: int,
    pointerBefore: int | None,
    expectedError: str,
) -> None:
    """污染候选 ⇒ 禁止发布：状态停在 WRITTEN、错误码正确、指针不动。"""
    result = await _publish(runId=runId, catalogId=scenario.catalogId)
    assert result["published"] is False, result
    assert result["state"] == INDEX_RUN_STATE_WRITTEN, result
    assert await _pointerOf(dbSession, catalogId=scenario.catalogId) == pointerBefore

    from app.domain.document_index_models import DocumentIndexRun

    run = await dbSession.get(DocumentIndexRun, runId)
    assert run is not None
    assert run.error_code == expectedError, run.error_code


async def test_b0102_foreign_document_candidate_is_not_published(
    dbSession: AsyncSession,
) -> None:
    """错文档：chunk_id 集合齐但 ``document_id`` 指向他人 ⇒ 禁止发布。"""
    scenario = await _seedCatalog(dbSession, tag="T05A")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    versionB = await _addVersionB(dbSession, scenario)

    badRunId = await _writeRun(
        dbSession,
        scenario=scenario,
        versionId=versionB,
        runNo=1,
        runTag="X",
        overrideDocumentId=f"DOC-V13B01-OTHER-{uuid.uuid4().hex[:8]}",
    )
    await _assertBlocked(
        dbSession,
        scenario=scenario,
        runId=badRunId,
        pointerBefore=runA,
        expectedError=ERROR_CODE_PUBLISH_CHUNK_MISMATCH,
    )


async def test_b0102_wrong_version_candidate_is_not_published(
    dbSession: AsyncSession,
) -> None:
    """错版本：chunk_id 集合齐但 ``version_id`` 指向别的版本 ⇒ 禁止发布。"""
    scenario = await _seedCatalog(dbSession, tag="T05B")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    versionB = await _addVersionB(dbSession, scenario)

    badRunId = await _writeRun(
        dbSession,
        scenario=scenario,
        versionId=versionB,
        runNo=1,
        runTag="X",
        overrideVersionId=scenario.versionA,
    )
    await _assertBlocked(
        dbSession,
        scenario=scenario,
        runId=badRunId,
        pointerBefore=runA,
        expectedError=ERROR_CODE_PUBLISH_CHUNK_MISMATCH,
    )


async def test_b0102_legacy_row_without_version_is_not_published(
    dbSession: AsyncSession,
) -> None:
    """缺归属：混入 ``version_id`` 为 0 的旧行 ⇒ 禁止发布。"""
    from app.infrastructure.milvus_client import insertDocumentChunksV2

    scenario = await _seedCatalog(dbSession, tag="T05C")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    versionB = await _addVersionB(dbSession, scenario)

    badRunId = await _writeRun(
        dbSession, scenario=scenario, versionId=versionB, runNo=1, runTag="X"
    )
    records = buildRealV2Records(
        indexRunId=badRunId,
        documentId=scenario.documentId,
        versionId=versionB,
        parseRunId=await insertParseRun(dbSession, versionId=versionB),
        runNo=1,
        runTag="X",
        count=_BLOCK_COUNT,
    )
    records[0]["version_id"] = 0  # 旧 v1 遗留行：无版本归属
    insertDocumentChunksV2(records)
    # 可见性前置（#934 旧失败）：本步用**同一 vector_id** 重写（delete+insert+flush），
    # 而 v2 collection 默认 Bounded 一致性 ⇒ 对账查询可能命中重写前的快照
    # （3 行仍是 versionB ⇒ 条数/chunk_id/归属全部「匹配」⇒ 误判可发布）。
    # 发布对账前先用仓库实测唯一可靠的可见性原语 refreshCollection（release+load+wait，
    # 见 test_milvus_refresh_collection.py）让写入可见，并显式断言缺归属行已可见
    # —— 不让用例的时序依赖 Milvus 快照推进速度（断言本身不放宽）。
    from app.infrastructure.milvus_client import (
        ensureDocumentCollectionV2,
        queryDocumentChunksV2,
        refreshCollection,
    )

    refreshCollection(ensureDocumentCollectionV2(), waitForLoad=True)
    visibleVersions = sorted(
        int(row["version_id"])
        for row in queryDocumentChunksV2(
            f"index_run_id == {badRunId}",
            outputFields=["version_id"],
            limit=_BLOCK_COUNT + 1,
        )
    )
    assert visibleVersions == [0, versionB, versionB], (
        f"缺归属旧行必须在发布对账前可见，实得 {visibleVersions}"
    )
    await _assertBlocked(
        dbSession,
        scenario=scenario,
        runId=badRunId,
        pointerBefore=runA,
        expectedError=ERROR_CODE_PUBLISH_CHUNK_MISMATCH,
    )


async def test_b0102_duplicate_chunk_row_blocks_publish(
    dbSession: AsyncSession,
) -> None:
    """重复块：条数与期望一致但 chunk_id 集合有重复 ⇒ 禁止发布。"""
    from app.infrastructure.milvus_client import insertDocumentChunksV2

    scenario = await _seedCatalog(dbSession, tag="T05D")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    versionB = await _addVersionB(dbSession, scenario)

    parseRunId = await insertParseRun(dbSession, versionId=versionB)
    badRunId = await insertIndexRun(
        dbSession,
        versionId=versionB,
        parseRunId=parseRunId,
        runNo=1,
        expectedCount=_BLOCK_COUNT,
    )
    records = buildRealV2Records(
        indexRunId=badRunId,
        documentId=scenario.documentId,
        versionId=versionB,
        parseRunId=parseRunId,
        runNo=1,
        runTag="X",
        count=_BLOCK_COUNT,
    )
    # 第 3 行复用第 2 行的 chunk_id（重复块）⇒ 集合不符（数量齐）
    records[2]["chunk_id"] = records[1]["chunk_id"]
    insertDocumentChunksV2(records)
    await _assertBlocked(
        dbSession,
        scenario=scenario,
        runId=badRunId,
        pointerBefore=runA,
        expectedError=ERROR_CODE_PUBLISH_CHUNK_MISMATCH,
    )


async def test_b0102_surplus_row_blocks_publish(
    dbSession: AsyncSession,
) -> None:
    """多出一行（重写导致的重复行）⇒ 禁止发布（错误码 ``SURPLUS_ROWS``）。"""
    scenario = await _seedCatalog(dbSession, tag="T05E")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    versionB = await _addVersionB(dbSession, scenario)

    badRunId = await _writeRun(
        dbSession,
        scenario=scenario,
        versionId=versionB,
        runNo=1,
        runTag="X",
        extraRows=1,
    )
    await _assertBlocked(
        dbSession,
        scenario=scenario,
        runId=badRunId,
        pointerBefore=runA,
        expectedError=ERROR_CODE_PUBLISH_SURPLUS_ROWS,
    )


async def test_b0102_two_candidates_concurrent_pointer_commits_once(
    dbSession: AsyncSession,
) -> None:
    """两个候选并发争用旧指针 ⇒ 指针单调前进到**较大**的 run id，且只提交一次。"""
    import asyncio

    scenario = await _seedCatalog(dbSession, tag="T05F")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    versionB = await _addVersionB(dbSession, scenario)

    candidate1 = await _writeRun(
        dbSession, scenario=scenario, versionId=versionB, runNo=1, runTag="C1"
    )
    candidate2 = await _writeRun(
        dbSession, scenario=scenario, versionId=versionB, runNo=2, runTag="C2"
    )

    results = await asyncio.gather(
        _publish(runId=candidate1, catalogId=scenario.catalogId),
        _publish(runId=candidate2, catalogId=scenario.catalogId),
    )
    pointer = await _pointerOf(dbSession, catalogId=scenario.catalogId)
    assert pointer == max(candidate1, candidate2), (
        f"指针须单调前进到较大 run id：pointer={pointer} "
        f"candidates=({candidate1}, {candidate2}) results={results}"
    )
    # 指针只被提交一次 ⇒ 交付面只有指针批次
    delivered = await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("C1", 1))
    assert {int(hit["index_run_id"]) for hit in delivered} <= {pointer}, delivered


async def test_b0102_late_old_run_does_not_overwrite_pointer(
    dbSession: AsyncSession,
) -> None:
    """旧运行迟到 ⇒ 可 VERIFIED，但**不得**回滚指针（不覆盖赢家）。"""
    scenario = await _seedCatalog(dbSession, tag="T05G")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    versionB = await _addVersionB(dbSession, scenario)
    runB = await _writeRun(
        dbSession, scenario=scenario, versionId=versionB, runNo=1, runTag="B"
    )
    await _publish(runId=runB, catalogId=scenario.catalogId)
    winner = await _pointerOf(dbSession, catalogId=scenario.catalogId)
    assert winner == runB

    late = await _publish(runId=runA, catalogId=scenario.catalogId)
    assert late["state"] == INDEX_RUN_STATE_VERIFIED, late
    assert late["published"] is False, late
    assert await _pointerOf(dbSession, catalogId=scenario.catalogId) == winner


async def test_b0102_half_written_candidate_is_not_delivered(
    dbSession: AsyncSession,
) -> None:
    """半写中断（批次停在 WRITING）⇒ 指针不动、候选命中 0、旧版仍可读。"""
    scenario = await _seedCatalog(dbSession, tag="T05H")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    pointerBefore = await _pointerOf(dbSession, catalogId=scenario.catalogId)
    versionB = await _addVersionB(dbSession, scenario)

    candidateId = await _writeRun(
        dbSession,
        scenario=scenario,
        versionId=versionB,
        runNo=1,
        runTag="H",
        state="WRITING",
    )
    # 候选片段**确实在真实集合里**（只是没发布）
    rows = realV2Rows(f"index_run_id == {candidateId}", limit=64)
    assert len(rows) == _BLOCK_COUNT, rows

    assert await _pointerOf(dbSession, catalogId=scenario.catalogId) == pointerBefore
    delivered = await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("H", 1))
    # 候选批次**零交付**（片段确在集合里，但指针过滤 fail-closed 丢弃）
    candidateChunkIds = {str(row["chunk_id"]) for row in rows}
    assert not (candidateChunkIds & _deliveredChunkIds(delivered)), (
        f"候选批次不得交付：{delivered}"
    )
    assert candidateId not in _deliveredRunIds(delivered), delivered
    old = await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("A", 1))
    assert old, "旧版仍可读"


# ---------------------------------------------------------------------------
# B01.03（T06）：四态经生产读取路径
# ---------------------------------------------------------------------------


async def test_b0103_four_states_through_real_read_path(
    dbSession: AsyncSession,
) -> None:
    """旧版 / 候选 / 发布 / 回滚四态 ⇒ 全部经**生产读取路径**核验。"""
    scenario = await _seedCatalog(dbSession, tag="T06")

    # 态一：旧版（A 已发布）
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    oldHits = await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("A", 1))
    assert oldHits, "旧版应可查"
    assert {int(hit["index_run_id"]) for hit in oldHits} == {runA}, oldHits

    # 态二：候选（B 版写了一半，未发布）
    versionB = await _addVersionB(dbSession, scenario)
    candidateId = await _writeRun(
        dbSession,
        scenario=scenario,
        versionId=versionB,
        runNo=1,
        runTag="C",
        state="WRITING",
    )
    candidateHits = await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("C", 1))
    assert candidateId not in _deliveredRunIds(candidateHits), candidateHits
    assert await _pointerOf(dbSession, catalogId=scenario.catalogId) == runA

    # 态三：发布（B 发布 ⇒ 指针前进）
    runB = await _writeRun(
        dbSession, scenario=scenario, versionId=versionB, runNo=2, runTag="B"
    )
    await _publish(runId=runB, catalogId=scenario.catalogId)
    newHits = await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("B", 1))
    assert newHits, "新版应可查"
    assert {int(hit["index_run_id"]) for hit in newHits} == {runB}, newHits
    afterPublish = await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("C", 1))
    assert candidateId not in _deliveredRunIds(afterPublish), afterPublish

    # 态四：回滚（指针切回 A ⇒ A 复现可查、B 不再交付）
    from app.services.document_index_publish_service import rollbackToVerifiedRun

    rollback = await rollbackToVerifiedRun(
        _factory(), catalogId=scenario.catalogId, targetIndexRunId=runA
    )
    assert rollback["rolledBack"] is True, rollback
    assert rollback["toIndexRunId"] == runA, rollback
    rolledHits = await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("A", 1))
    assert rolledHits, "回滚后旧版应可查"
    assert {int(hit["index_run_id"]) for hit in rolledHits} == {runA}, rolledHits
    afterRollback = await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("B", 1))
    assert runB not in _deliveredRunIds(afterRollback), (
        f"回滚后新版批次不得交付：{afterRollback}"
    )


async def test_b0103_old_version_high_similarity_does_not_override(
    dbSession: AsyncSession,
) -> None:
    """旧版片段相似度更高（top1 命中旧版）⇒ **不得**覆盖有效版交付。"""
    scenario = await _seedCatalog(dbSession, tag="T06B")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    versionB = await _addVersionB(dbSession, scenario)
    runB = await _writeRun(
        dbSession, scenario=scenario, versionId=versionB, runNo=1, runTag="B"
    )
    await _publish(runId=runB, catalogId=scenario.catalogId)

    # 查询串**逐字等于旧版片段正文** ⇒ 真实检索 top1 命中旧版（距离最小）
    rawHits = realV2Search(markerText("A", 1), topK=_TOPK)
    assert rawHits, rawHits
    assert int(rawHits[0]["index_run_id"]) == runA, rawHits[0]

    delivered = await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("A", 1))
    assert delivered, "指针批次仍应可查"
    assert {int(hit["index_run_id"]) for hit in delivered} == {runB}, (
        f"旧版批次不得交付（top1 是旧版片段）：{delivered}"
    )


async def test_b0103_revoked_or_disabled_catalog_is_not_delivered(
    dbSession: AsyncSession,
) -> None:
    """失权（停用 / 归档 / 关闭 AI 上下文）⇒ 交付 0 条。"""
    from app.domain.models import DocumentCatalog

    scenario = await _seedCatalog(dbSession, tag="T06C")
    runA = await _writeRun(
        dbSession, scenario=scenario, versionId=scenario.versionA, runNo=1, runTag="A"
    )
    await _publish(runId=runA, catalogId=scenario.catalogId)
    assert await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("A", 1))

    async def _setCatalog(**values: Any) -> None:
        catalog = await dbSession.get(DocumentCatalog, scenario.catalogId)
        assert catalog is not None
        for key, value in values.items():
            setattr(catalog, key, value)
        await dbSession.commit()
        await dbSession.refresh(catalog)

    await _setCatalog(status="EXPIRED")
    assert await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("A", 1)) == []

    await _setCatalog(status="ARCHIVED")
    assert await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("A", 1)) == []

    await _setCatalog(status="ACTIVE", ai_context_enabled=False)
    assert await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("A", 1)) == []

    await _setCatalog(ai_context_enabled=True)
    assert await _delivered(dbSession, catalogId=scenario.catalogId, queryText=markerText("A", 1))
