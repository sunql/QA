"""检索开关 v1|v2 + v2 批次过滤集成测试（批 3b Task 4）。

覆盖（brief §Step 1 七项）：

1. **v1 态回归守卫**：默认开关（DOCUMENT_VECTOR_COLLECTION=v1）下
   ``searchDocuments`` 行为逐字段与现状一致（含「无 index_run_id」的输出契约）；
2. **v2 两批次**：旧 WRITTEN 批 + 新 VERIFIED 批（catalog 指针指新）⇒
   只回新批次内容（旧批次命中被丢）；
3. **指针 NULL fail-closed**（Task 3 复审硬约束）：无已验证批次的 catalog
   文档在 v2 检索中不返回（宁空勿错，不放过未对账批次）；
4. 批次过滤丢弃过多（保留 < top_k 半数）⇒ warning 监控位；
5. A5 字段直出（document_id/page_number）+ 哨兵语义（-1/""）原样透传；
6. 真实 Milvus 端到端：写 v2 两批 + 发布链（verifyAndPublishIndexRun）→
   v2 态检索只命中新批；flush 后走阻塞 ``refreshCollection``（3a 前车之鉴）；
   Milvus 不可达显式 skip；
7. 密级平移：clearanceLevels/securityLevel expr 与 v1 同语义
   （``_securityExpr`` 断言 + 真实 Milvus 执行验证）。

打桩形态：stub 场景打 ``app.services.rag_service.searchDocumentChunksV2`` /
``searchDocumentChunks``（rag_service 顶层 import 的绑定目标）+ embedding +
真实 PG catalog 行；e2e 场景全真（真实 Milvus v2 集合 + 真实发布链）。
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.document_index_models import (
    INDEX_RUN_STATE_WRITTEN,
    DocumentIndexRun,
)
from app.domain.document_pipeline_models import (
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.enums import DocumentSecurityLevel, DocumentStatus
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule
from app.services.rag_service import RagService, _filterHitsByPointer

_EMB = [0.1] * 1024  # e2e 固定向量（与真实 v2 集合维度一致；所有记录同向量 ⇒ 检索全命中）

#: v1 输出契约字段（回归守卫判据：v1 态不得多/少字段）
_V1_OUTPUT_KEYS = {
    "document_id",
    "chunk_id",
    "chunk_text",
    "chunk_sequence",
    "distance",
    "score",
    "document_name",
    "page_number",
    "paragraph_no",
    "section_name",
}


@pytest.fixture(scope="module", autouse=True)
def ensureMilvusTestDatabase() -> None:
    """确保 Milvus 隔离库存在（分片归属无关，见 test_rag_clearance 同名夹具）。"""
    from app.tests.milvus_isolation import ensureIsolatedDatabaseForTest

    ensureIsolatedDatabaseForTest()


@pytest.fixture
def fixedEmbedding(monkeypatch: pytest.MonkeyPatch) -> None:
    """embedding 替身：所有文本同向量（检索全命中，过滤行为由数据侧区分）。"""

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return list(_EMB)

    monkeypatch.setattr(
        "app.services.rag_service._getEmbeddingService",
        lambda: _FixedEmbedding(),
    )


class _V2SearchStub:
    """searchDocumentChunksV2 替身：返回预置命中行并记录调用参数。"""

    def __init__(self) -> None:
        self.hits: list[dict[str, Any]] = []
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self,
        queryEmbedding: list[float],
        *,
        securityLevel: str | None = None,
        clearanceLevels: list[str] | None = None,
        topK: int = 5,
        documentIds: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        call: dict[str, Any] = {
            "securityLevel": securityLevel,
            "clearanceLevels": clearanceLevels,
            "topK": topK,
        }
        if documentIds is not None:
            call["documentIds"] = documentIds
        self.calls.append(call)
        return list(self.hits[:topK])


@pytest.fixture
def stubV2Search(monkeypatch: pytest.MonkeyPatch) -> _V2SearchStub:
    """v2 替身 + 开关切 v2：v2 stub 用例必须在 DOCUMENT_VECTOR_COLLECTION=v2 下跑，
    否则默认 v1 态会真连 Milvus（打桩形同虚设）。"""
    monkeypatch.setenv("DOCUMENT_VECTOR_COLLECTION", "v2")
    getSettings.cache_clear()
    stub = _V2SearchStub()
    monkeypatch.setattr(
        "app.services.rag_service.searchDocumentChunksV2", stub
    )
    yield stub
    getSettings.cache_clear()


class _V1SearchStub:
    """searchDocumentChunks（v1）替身：回归守卫用，记录调用并返回预置命中。"""

    def __init__(self) -> None:
        self.hits: list[dict[str, Any]] = []
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self,
        queryEmbedding: list[float],
        *,
        securityLevel: str | None = None,
        clearanceLevels: list[str] | None = None,
        topK: int = 5,
        consistencyLevel: str | None = None,
        documentIds: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        call: dict[str, Any] = {
            "securityLevel": securityLevel,
            "clearanceLevels": clearanceLevels,
            "topK": topK,
        }
        # 与 v1 调用形态对齐：None 不进 kwargs（语料口径仅显式传入时下推）
        if documentIds is not None:
            call["documentIds"] = documentIds
        self.calls.append(call)
        return list(self.hits[:topK])


@pytest.fixture
def stubV1Search(monkeypatch: pytest.MonkeyPatch) -> _V1SearchStub:
    stub = _V1SearchStub()
    monkeypatch.setattr("app.services.rag_service.searchDocumentChunks", stub)
    return stub


def _v1Hit(documentId: str, **overrides: Any) -> dict[str, Any]:
    """v1 形态的命中行（milvus_client.searchDocumentChunks 返回契约）。"""
    hit = {
        "document_id": documentId,
        "chunk_id": f"chunk-{documentId}",
        "chunk_text": f"条款内容 {documentId}",
        "chunk_sequence": 0,
        "security_level": "L1",
        "page_number": 3,
        "section_name": "总则",
        "paragraph_no": 1,
        "distance": 0.25,
    }
    hit.update(overrides)
    return hit


def _v2Hit(
    documentId: str,
    indexRunId: int,
    *,
    text: str | None = None,
    page_number: int | None = 1,
    **overrides: Any,
) -> dict[str, Any]:
    """v2 形态的命中行（milvus_client.searchDocumentChunksV2 返回契约）。"""
    hit = {
        "vector_id": f"i{indexRunId}s0001",
        "document_id": documentId,
        "version_id": None,
        "index_run_id": indexRunId,
        "parse_run_id": None,
        "block_ids": "",
        "chunk_id": f"chunk-{documentId}",
        "chunk_text": text or f"新批次内容 {documentId}",
        "chunk_sequence": 0,
        "effective_date": "",
        "security_level": "L1",
        "page_number": page_number,
        "section_name": "",
        "paragraph_no": -1,
        "distance": 0.2,
    }
    hit.update(overrides)
    return hit


async def _seedCatalog(dbSession: AsyncSession, documentId: str) -> int:
    """插一行 document_catalog（指针 NULL = 无已验证批次），返回 id。"""
    catalog = DocumentCatalog(
        document_id=documentId,
        document_name=f"目录{documentId}",
        document_type="SOP",
        version="v1.0",
        status=DocumentStatus.ACTIVE,
        security_level=DocumentSecurityLevel.L1,
        owner=None,
    )
    dbSession.add(catalog)
    await dbSession.commit()
    return catalog.id


async def _seedPublishedCatalog(dbSession: AsyncSession, documentId: str) -> int:
    """插 catalog + 一个可被指针引用的 index_run 行（FK RESTRICT），指针指它。

    返回新批次 run id（stub 命中行的 index_run_id 用它对齐；version_id=NULL
    是哨兵 run 形态，(NULL, run_no) 在 PG 唯一索引下互不冲突）。
    """
    run = DocumentIndexRun(
        version_id=None,
        parse_run_id=None,
        run_no=1,
        model_id=getSettings().embeddingModel,
        chunk_profile="cutover-stub",
        expected_count=1,
        written_count=1,
        state=INDEX_RUN_STATE_WRITTEN,
    )
    dbSession.add(run)
    await dbSession.flush()
    catalog = DocumentCatalog(
        document_id=documentId,
        document_name=f"目录{documentId}",
        document_type="SOP",
        version="v1.0",
        status=DocumentStatus.ACTIVE,
        security_level=DocumentSecurityLevel.L1,
        owner=None,
        published_index_run_id=run.id,
    )
    dbSession.add(catalog)
    await dbSession.commit()
    return run.id


async def _seedVersionedChain(
    dbSession: AsyncSession,
    documentId: str,
) -> tuple[int, int, int, int]:
    """造最小发布链：catalog → version(PUBLISHED) → parse_run → index_run(WRITTEN)。

    返回 (catalog_id, version_id, parse_run_id, index_run_id)。index_run
    expected_count=2（由调用方往真实 Milvus 写同 run 的 2 条 v2 记录）。
    """
    catalog = DocumentCatalog(
        document_id=documentId,
        document_name=f"e2e切换目录{documentId}",
        document_type="SOP",
        version="v1.0",
        status=DocumentStatus.ACTIVE,
        security_level=DocumentSecurityLevel.L1,
        owner=None,
    )
    dbSession.add(catalog)
    await dbSession.flush()
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key="s3://qa-knowledge-sources/e2e-cutover",
        sha256=None,
        mime_type="text/plain",
        file_size=64,
        created_by="e2e",
        status="PUBLISHED",
    )
    dbSession.add(version)
    await dbSession.flush()
    parseRun = DocumentParseRun(
        version_id=version.id,
        run_no=1,
        parser_name="e2e-stub",
        parser_config_hash="e2e-hash",
        schema_version=1,
        block_count=2,
        page_count=2,
        quality_status="READY",
    )
    dbSession.add(parseRun)
    await dbSession.flush()
    run = DocumentIndexRun(
        version_id=version.id,
        parse_run_id=parseRun.id,
        run_no=1,
        model_id=getSettings().embeddingModel,
        chunk_profile="e2e-cutover",
        expected_count=2,
        written_count=2,
        state=INDEX_RUN_STATE_WRITTEN,
    )
    dbSession.add(run)
    await dbSession.commit()
    return catalog.id, version.id, parseRun.id, run.id


# ---------------------------------------------------------------------------
# (1) v1 态回归守卫：默认开关下行为逐字段与现状一致
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v1_mode_output_contract_unchanged(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV1Search: _V1SearchStub,
) -> None:
    """默认（v1）态：输出契约逐字段与现状一致，不含 v2 增量字段。"""
    stubV1Search.hits = [_v1Hit("DOC-A")]
    result = await RagService().searchDocuments("查询", session=dbSession)
    assert len(result) == 1
    out = result[0]
    assert set(out) == _V1_OUTPUT_KEYS, (
        f"v1 输出契约漂移：{set(out) ^ _V1_OUTPUT_KEYS}"
    )
    assert out["document_id"] == "DOC-A"
    assert out["distance"] == 0.25
    assert out["score"] == round(1 / (1 + 0.25), 4)  # L2 距离 → 相似度口径不变
    assert out["page_number"] == 3 and out["paragraph_no"] == 1
    # catalog 无该行 ⇒ document_name 降级回 document_id（现状语义）
    assert out["document_name"] == "DOC-A"
    # 密级参数原样透传（v1 检索函数不变）
    result2 = await RagService().searchDocuments(
        "查询", session=dbSession, security_level="L2",
    )
    assert result2[0]["document_id"] == "DOC-A"
    assert stubV1Search.calls[-1] == {
        "securityLevel": "L2",
        "clearanceLevels": None,
        "topK": 5,
    }


# ---------------------------------------------------------------------------
# (2) v2 两批次：指针指新 ⇒ 只回新批次
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v2_mode_keeps_only_published_batch(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
) -> None:
    """v2 态：旧 WRITTEN 批命中被丢，只回指针所在新批次。"""
    newRunId = await _seedPublishedCatalog(dbSession, "DOC-B")
    stubV2Search.hits = [
        _v2Hit("DOC-B", newRunId - 1, text="旧批次条款一"),
        _v2Hit("DOC-B", newRunId - 1, text="旧批次条款二"),
        _v2Hit("DOC-B", newRunId, text="新批次条款一"),
        _v2Hit("DOC-B", newRunId, text="新批次条款二"),
    ]
    result = await RagService().searchDocuments("查询", session=dbSession)
    assert [h["chunk_text"] for h in result] == ["新批次条款一", "新批次条款二"]
    assert all(h["index_run_id"] == newRunId for h in result)
    # document_name 回填沿用（catalog 行存在）
    assert all(h["document_name"] == "目录DOC-B" for h in result)


# ---------------------------------------------------------------------------
# (3) 指针 NULL fail-closed（Task 3 复审硬约束）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v2_mode_fail_closed_on_null_pointer(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
) -> None:
    """指针 NULL（无已验证批次）⇒ 该 catalog 文档被丢弃，宁空勿错。"""
    await _seedCatalog(dbSession, "DOC-C")
    stubV2Search.hits = [
        _v2Hit("DOC-C", 9200, text="未发布批次内容"),
        # catalog 无该行的文档同样丢弃（指针未知）
        _v2Hit("DOC-MISSING", 9200, text="无目录行内容"),
    ]
    result = await RagService().searchDocuments("查询", session=dbSession)
    assert result == [], "指针 NULL / 无目录行 ⇒ fail-closed 空结果"


@pytest.mark.asyncio
async def test_v2_mode_fail_closed_without_session(
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
) -> None:
    """无 session 无法核验指针 ⇒ fail-closed 空结果（不放过未对账批次）。"""
    stubV2Search.hits = [_v2Hit("DOC-X", 9300)]
    result = await RagService().searchDocuments("查询", session=None)
    assert result == []


def test_filterHitsByPointer_semantics() -> None:
    """批次过滤单元口径：指针命中保留，过期批次/NULL 指针/无目录行丢弃。"""
    hits = [
        _v2Hit("DOC-1", 101),
        _v2Hit("DOC-2", 100),  # 过期批次
        _v2Hit("DOC-3", 103),  # 指针 NULL
        _v2Hit("DOC-4", 104),  # 无 catalog 行
    ]
    pointerById = {"DOC-1": 101, "DOC-2": 101, "DOC-3": None}
    kept, dropped = _filterHitsByPointer(hits, pointerById)
    assert [h["document_id"] for h in kept] == ["DOC-1"]
    assert dropped == 3


# ---------------------------------------------------------------------------
# (4) 批次过滤丢弃过多 ⇒ warning 监控位
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v2_mode_warns_when_pointer_filter_drops_most(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """top_k=5、保留 1 条（< 半数）且有丢弃 ⇒ logger.warning 触发。"""
    newRunId = await _seedPublishedCatalog(dbSession, "DOC-D")
    stubV2Search.hits = (
        [_v2Hit("DOC-D", newRunId - 1, text=f"旧批次条款{i}") for i in range(4)]
        + [_v2Hit("DOC-D", newRunId, text="新批次条款")]
    )
    import logging

    with caplog.at_level(logging.WARNING, logger="app.services.rag_service"):
        result = await RagService().searchDocuments("查询", session=dbSession, top_k=5)
    assert [h["index_run_id"] for h in result] == [newRunId]
    warnings = [r for r in caplog.records if "批次过滤丢弃过多" in r.getMessage()]
    assert warnings, "批次过滤丢弃过多必须有 warning 监控位"


@pytest.mark.asyncio
async def test_v2_mode_no_warning_when_most_hits_kept(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """过滤后保留数 ≥ top_k 半数 ⇒ 不告警（正常换版场景）。"""
    newRunId = await _seedPublishedCatalog(dbSession, "DOC-E")
    stubV2Search.hits = [
        _v2Hit("DOC-E", newRunId - 1, text="旧批次条款"),
        _v2Hit("DOC-E", newRunId, text="新批次条款一"),
        _v2Hit("DOC-E", newRunId, text="新批次条款二"),
        _v2Hit("DOC-E", newRunId, text="新批次条款三"),
    ]
    import logging

    with caplog.at_level(logging.WARNING, logger="app.services.rag_service"):
        result = await RagService().searchDocuments("查询", session=dbSession, top_k=5)
    assert len(result) == 3
    assert not [r for r in caplog.records if "批次过滤丢弃过多" in r.getMessage()]


# ---------------------------------------------------------------------------
# (5) A5 字段直出 + 哨兵语义
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v2_mode_passthrough_a5_fields_and_sentinels(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
) -> None:
    """document_id/page_number 直出；哨兵 -1/"" 原样透传（消费方解释）。

    stub 命中行按 milvus 层返回契约给哨兵值（真实 Milvus 标量无 NULL，
    缺失定位符在写入侧已落 -1/""，检索原样返回）⇒ 这里验 rag 层不吞哨兵。
    """
    newRunId = await _seedPublishedCatalog(dbSession, "DOC-F")
    stubV2Search.hits = [
        _v2Hit("DOC-F", newRunId, page_number=-1, section_name=""),
    ]
    result = await RagService().searchDocuments("查询", session=dbSession)
    out = result[0]
    assert out["document_id"] == "DOC-F"
    assert out["page_number"] == -1, "无页码哨兵 -1 原样透传（A5 消费方解释）"
    assert out["paragraph_no"] == -1
    assert out["section_name"] == "", "无章节哨兵空串原样透传"


# ---------------------------------------------------------------------------
# (7) 密级平移：expr 与 v1 同语义
# ---------------------------------------------------------------------------


def test_securityExpr_same_semantics_as_v1() -> None:
    """密级 expr 构造：clearanceLevels IN 优先 / securityLevel 等值 / 不过滤。"""
    from app.infrastructure.milvus_client import _securityExpr

    assert _securityExpr(None, ["L1", "L2"]) == 'security_level in ["L1", "L2"]'
    assert _securityExpr("L2", None) == 'security_level == "L2"'
    assert _securityExpr("L2", []) == 'security_level == "L2"', (
        "空列表不等于不限（与 v1 同语义：回落到单一等值）"
    )
    assert _securityExpr(None, None) is None


@pytest.mark.asyncio
async def test_v2_mode_passes_clearance_to_milvus(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
) -> None:
    """v2 态把 securityLevel 原样传给检索函数（密级过滤在 Milvus 层做）。"""
    await _seedPublishedCatalog(dbSession, "DOC-G")
    await RagService().searchDocuments(
        "查询", session=dbSession, security_level="L3",
    )
    assert stubV2Search.calls[-1]["securityLevel"] == "L3"
    assert stubV2Search.calls[-1]["topK"] == 5


# ---------------------------------------------------------------------------
# (6) 真实 Milvus 端到端：写 v2 两批 + 发布链 → v2 态检索只命中新批
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def v2Switch(monkeypatch: pytest.MonkeyPatch) -> None:
    """开关 v2（测试内生效，退出恢复缓存）。"""
    monkeypatch.setenv("DOCUMENT_VECTOR_COLLECTION", "v2")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


@pytest.mark.asyncio
async def test_v2_cutover_real_milvus_end_to_end(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    v2Switch: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """全真链：v2 写两批 + 发布链切指针 → v2 态检索只回新批（旧批命中被丢）。

    真实 PG 链行 + 真实 Milvus v2 集合 + 真实 ``verifyAndPublishIndexRun``；
    flush 后先阻塞 ``refreshCollection``（3a Bounded 快照窗口前车之鉴）。
    """
    from pymilvus import utility

    from app.infrastructure.milvus_client import (
        _connAlias,
        ensureDocumentCollectionV2,
        insertDocumentChunksV2,
        refreshCollection,
        searchDocumentChunksV2,
    )
    from app.infrastructure.milvus_collections import (
        DOCUMENT_EMBEDDINGS_V2_COLLECTION,
    )
    from app.services.document_index_publish_service import (
        verifyAndPublishIndexRun,
    )
    from app.tests.milvus_isolation import (
        _connect as _isolationConnect,
    )
    from app.tests.milvus_isolation import (
        ensureIsolatedDatabaseForTest,
        guardIsolatedDatabase,
    )

    try:
        ensureIsolatedDatabaseForTest()
        guardIsolatedDatabase()
        _isolationConnect()
        if utility.has_collection(
            DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias()
        ):
            utility.drop_collection(
                DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias()
            )
        ensureDocumentCollectionV2()
    except Exception as exc:  # noqa: BLE001 —— 环境缺真实 Milvus 时显式跳过
        pytest.skip(f"真实 Milvus 不可达，跳过 v2 切换 e2e：{exc!r}")

    documentId = f"DOC-{uuid.uuid4().hex[:12].upper()}"
    catalogId, versionId, parseRunId, runId = await _seedVersionedChain(
        dbSession, documentId,
    )
    oldRunId = runId + 100_000  # 旧批次：只写 Milvus，不进发布链（WRITTEN 候选等价物）

    # 写两批 v2 记录（同一 embedding ⇒ 检索全命中；批次/密级区分内容）
    insertDocumentChunksV2([
        {
            "vector_id": f"i{runId}s0001",
            "document_id": documentId,
            "version_id": versionId,
            "index_run_id": runId,
            "parse_run_id": parseRunId,
            "block_ids": "",
            # ⚠️ chunk_id 必须是**生产口径**（P0-02 T04）：发布链的对账会
            # 按 run 行推导期望集合 ``v{version_id}r{run_no}s{seq:04d}`` 并逐条
            # 比对 ⇒ 这里写任意串（"chunk-new-1"）会被判「集合不符」而拒绝发布。
            "chunk_id": f"v{versionId}r1s0001",
            "chunk_text": "新批次条款：供应商暂停供货通知",
            "chunk_sequence": 0,
            "effective_date": "",
            "security_level": "L1",
            "page_number": 1,
            "section_name": "公告",
            "paragraph_no": 1,
            "embedding": _EMB,
        },
        {
            "vector_id": f"i{runId}s0002",
            "document_id": documentId,
            "version_id": versionId,
            "index_run_id": runId,
            "parse_run_id": parseRunId,
            "block_ids": "",
            "chunk_id": f"v{versionId}r1s0002",
            "chunk_text": "新批次条款：恢复供货计划安排",
            "chunk_sequence": 1,
            "effective_date": "",
            "security_level": "L1",
            "page_number": None,  # 哨兵 -1 语义
            "section_name": None,
            "paragraph_no": None,
            "embedding": _EMB,
        },
    ])
    insertDocumentChunksV2([
        {
            "vector_id": f"i{oldRunId}s0001",
            "document_id": documentId,
            "version_id": versionId,
            "index_run_id": oldRunId,
            "parse_run_id": parseRunId,
            "block_ids": "",
            "chunk_id": "chunk-old-1",
            "chunk_text": "旧批次条款：历史版本内容甲",
            "chunk_sequence": 0,
            "effective_date": "",
            "security_level": "L2",
            "page_number": 9,
            "section_name": "旧版",
            "paragraph_no": 1,
            "embedding": _EMB,
        },
    ])

    refreshCollection(ensureDocumentCollectionV2())  # 阻塞版：刷新完再对账/检索

    # 发布链：对账 → VERIFIED → 指针 CAS
    result = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(), indexRunId=runId, catalogId=catalogId,
    )
    assert result["state"] == "VERIFIED" and result["published"] is True, result

    # (7) 密级 expr 真实执行：L2 只回旧批、L1 只回新批（与 v1 expr 同语义）
    l2Hits = searchDocumentChunksV2(_EMB, clearanceLevels=["L2"], topK=10)
    assert [h["index_run_id"] for h in l2Hits] == [oldRunId]
    l1Hits = searchDocumentChunksV2(_EMB, securityLevel="L1", topK=10)
    assert {h["index_run_id"] for h in l1Hits} == {runId}

    # v2 态检索：全集合 3 条命中 ⇒ 指针过滤只留新批 2 条
    results = await RagService().searchDocuments(
        "供应商供货", session=dbSession, top_k=10,
    )
    assert len(results) == 2, f"应只回新批 2 条：{results}"
    assert all(h["index_run_id"] == runId for h in results)
    assert all("旧批次" not in h["chunk_text"] for h in results)
    # A5 字段直出 + 哨兵（其中一条 page_number=None → -1；同向量距离并列 ⇒ 只断集合）
    assert {h["page_number"] for h in results} == {1, -1}
    assert {h["document_name"] for h in results} == {f"e2e切换目录{documentId}"}

    # 清理：v1/v2 集合 drop + 重建空 v1（过闸 helper，防污染同分片后续用例）
    from app.tests.milvus_isolation import dropDocumentCollectionsForTest

    dropDocumentCollectionsForTest()
