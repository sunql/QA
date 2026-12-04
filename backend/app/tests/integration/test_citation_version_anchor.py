"""引用锚点（版本 + 位置）集成测试（历史引用锁定版本 + 位置，Task 1）。

覆盖 brief §Step 1 五项：

1. **v2 态带出锚点**：`searchDocuments` 返回项含 `version_id`/`parse_run_id`/
   `block_ids`（等于写入值；逗号串 ⇒ 列表）；
2. **v1 态零破坏**：返回项 key 集合**恰为** v1 既有集合（复用批 3b 契约守卫常量
   `_V1_OUTPUT_KEYS`——同一事实源，契约漂移会同时打红两处）；
3. **QA citations 事件**：v2 态每项含 `versionId`/`pageNumber`/`sectionName`/
   `paragraphNo`/`blockIds`（camelCase 引用字段）；
4. **哨兵归一**：`page_number=-1` ⇒ `pageNumber=None`；`section_name=""` ⇒
   `sectionName=None`；`block_ids=""` ⇒ `[]`（**不产出 `[""]` 噪声**）；
5. **v1 态引用形态**：版本字段为 `None`/`[]`，定位字段（页码/章节/段号）仍可用。

打桩形态：Milvus 检索替身（``app.services.rag_service.searchDocumentChunksV2`` /
``searchDocumentChunks``）+ embedding 替身 + **真实 PG** catalog 行；
QA 侧走真 `RagQaService.answer_stream`（仅 LLM 客户端替身）⇒ 引用事件与
落库 citations 都走真代码路径。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.dependencies import CurrentUser
from app.domain.models import LlmConfig
from app.domain.schemas import DocQaRequest
from app.infrastructure.llm.base_client import StreamChunk
from app.services.rag_qa_service import RagQaService
from app.services.rag_service import RagService
from app.services.stream_events import EVENT_QA_CITATIONS
from app.tests.integration.test_search_cutover import (
    _EMB,
    _V1_OUTPUT_KEYS,
    _seedPublishedCatalog,
    _v1Hit,
    _V1SearchStub,
    _v2Hit,
    _V2SearchStub,
)

# ---------------------------------------------------------------------------
# 夹具：embedding 替身 + 开关态检索替身（形态与批 3b 守卫同款，单点来源）
# ---------------------------------------------------------------------------


@pytest.fixture
def fixedEmbedding(monkeypatch: pytest.MonkeyPatch) -> None:
    """embedding 替身：所有文本同向量（检索全命中，过滤行为由数据侧区分）。"""

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str) -> list[float]:
            return list(_EMB)

    monkeypatch.setattr(
        "app.services.rag_service._getEmbeddingService",
        lambda: _FixedEmbedding(),
    )


@pytest.fixture
def stubV2Search(monkeypatch: pytest.MonkeyPatch) -> _V2SearchStub:
    """v2 替身 + 开关切 v2（不打桩则默认 v1 态会真连 Milvus）。"""
    monkeypatch.setenv("DOCUMENT_VECTOR_COLLECTION", "v2")
    getSettings.cache_clear()
    stub = _V2SearchStub()
    monkeypatch.setattr(
        "app.services.rag_service.searchDocumentChunksV2", stub
    )
    yield stub
    getSettings.cache_clear()


@pytest.fixture
def stubV1Search(monkeypatch: pytest.MonkeyPatch) -> _V1SearchStub:
    """v1 替身（默认开关态即是 v1）。"""
    stub = _V1SearchStub()
    monkeypatch.setattr("app.services.rag_service.searchDocumentChunks", stub)
    return stub


class _FakeLlmClient:
    """LLM 客户端替身：固定吐一个 token（本任务只验引用契约，不验合成质量）。"""

    def __init__(self) -> None:
        self.calls: list[Any] = []

    async def completeStream(self, messages: Any, **kwargs: Any):
        self.calls.append(messages)
        yield StreamChunk(
            content="依据所引文档。",
            isDone=True,
            promptTokens=10,
            completionTokens=5,
            modelName="fake-anchor-mdl",
        )


async def _seedLlmConfig(dbSession: AsyncSession) -> LlmConfig:
    """种一条 llm_config（token 台账的 FK 目标，见 core 约束 #3）。"""
    config = LlmConfig(
        model_name="fake-anchor-mdl",
        provider="openai",
        cost_per_1k_input=Decimal("0.001"),
        cost_per_1k_output=Decimal("0.002"),
    )
    dbSession.add(config)
    await dbSession.commit()
    await dbSession.refresh(config)
    return config


async def _collectCitations(
    dbSession: AsyncSession,
    *,
    sessionId: str,
) -> list[dict[str, Any]]:
    """跑一轮真 ``RagQaService.answer_stream``，取回引用事件里的 citations。"""
    config = await _seedLlmConfig(dbSession)
    fakeClient = _FakeLlmClient()
    svc = RagQaService(
        rag_service=RagService(),
        llm_factory=lambda cfg: fakeClient,
    )
    dto = DocQaRequest(session_id=sessionId, question="供应商暂停供货怎么判定？")
    actor = CurrentUser(userId="u-anchor", departments=[])

    events = [
        event
        async for event in svc.answer_stream(
            dbSession, dto, actor=actor, configs=[config],
        )
    ]
    citationEvents = [e for e in events if e.event == EVENT_QA_CITATIONS]
    assert citationEvents, f"缺引用事件：{[e.event for e in events]}"
    return list(citationEvents[0].data["citations"])


# ---------------------------------------------------------------------------
# (1) v2 态：检索返回项带出版本 / 解析批次 / 块证据链
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v2_search_returns_version_anchor_fields(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
) -> None:
    """v2 态：返回项含 version_id/parse_run_id/block_ids（等于写入值）。"""
    runId = await _seedPublishedCatalog(dbSession, "DOC-ANCHOR")
    stubV2Search.hits = [
        _v2Hit(
            "DOC-ANCHOR",
            runId,
            version_id=77,
            parse_run_id=88,
            block_ids="12,13",
            page_number=3,
            section_name="公告",
            paragraph_no=2,
        ),
    ]
    result = await RagService().searchDocuments("查询", session=dbSession)
    assert len(result) == 1
    out = result[0]
    assert out["version_id"] == 77
    assert out["parse_run_id"] == 88
    # 逗号串 ⇒ 列表（引用侧按列表消费）
    assert out["block_ids"] == ["12", "13"]
    # 定位符仍是原样透传（检索层哨兵契约不变，批 3b 守卫钉死）
    assert out["page_number"] == 3
    assert out["section_name"] == "公告"


# ---------------------------------------------------------------------------
# (2) v1 态零破坏：返回项 key 集合逐字不变
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v1_search_key_set_unchanged(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV1Search: _V1SearchStub,
) -> None:
    """v1 态：返回项 key 集合恰为既有 v1 集合（**不新增**版本锚点字段）。"""
    stubV1Search.hits = [_v1Hit("DOC-V1")]
    result = await RagService().searchDocuments("查询", session=dbSession)
    assert len(result) == 1
    out = result[0]
    assert set(out) == _V1_OUTPUT_KEYS, (
        f"v1 输出契约漂移：{set(out) ^ _V1_OUTPUT_KEYS}"
    )
    assert "version_id" not in out
    assert "parse_run_id" not in out
    assert "block_ids" not in out


# ---------------------------------------------------------------------------
# (3) QA citations 事件：v2 态带出版本 + 定位（camelCase 引用字段）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v2_qa_citations_carry_version_and_anchor(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
) -> None:
    """v2 态：引用事件每项含 versionId/parseRunId/pageNumber/sectionName/
    paragraphNo/blockIds。"""
    runId = await _seedPublishedCatalog(dbSession, "DOC-QA-V2")
    stubV2Search.hits = [
        _v2Hit(
            "DOC-QA-V2",
            runId,
            version_id=501,
            parse_run_id=601,
            block_ids="701,702",
            page_number=5,
            section_name="暂停供货",
            paragraph_no=3,
        ),
    ]
    citations = await _collectCitations(dbSession, sessionId="sess-anchor-v2")
    assert len(citations) == 1
    citation = citations[0]
    assert citation["id"] == 1
    assert citation["versionId"] == 501
    assert citation["parseRunId"] == 601
    assert citation["pageNumber"] == 5
    assert citation["sectionName"] == "暂停供货"
    assert citation["paragraphNo"] == 3
    assert citation["blockIds"] == ["701", "702"]
    # 旧字段（snake_case）逐字保留 ⇒ 旧消费方零破坏
    assert citation["document_id"] == "DOC-QA-V2"
    assert citation["chunk_text"]


# ---------------------------------------------------------------------------
# (4) 哨兵归一：-1 / "" / 纯逗号 ⇒ None / None / []
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sentinels_normalized_in_citations(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
) -> None:
    """哨兵值进引用侧必须归一：``-1`` 页 ⇒ None、``""`` 章节 ⇒ None、
    ``""`` 块链 ⇒ ``[]``（不产出 ``[""]`` 噪声）。"""
    runId = await _seedPublishedCatalog(dbSession, "DOC-SENTINEL")
    stubV2Search.hits = [
        _v2Hit(
            "DOC-SENTINEL",
            runId,
            version_id=0,      # 无版本哨兵
            parse_run_id=0,    # 内联路径哨兵
            block_ids="",      # 无 DB 块证据
            page_number=-1,    # 无页码哨兵
            section_name="",   # 无章节哨兵
            paragraph_no=-1,   # 无段号哨兵
        ),
    ]
    citations = await _collectCitations(dbSession, sessionId="sess-anchor-sentinel")
    assert len(citations) == 1
    citation = citations[0]
    assert citation["pageNumber"] is None
    assert citation["sectionName"] is None
    assert citation["paragraphNo"] is None
    assert citation["blockIds"] == []
    assert citation["blockIds"] != [""], "空块链不得产出伪块 id"
    assert citation["versionId"] is None
    assert citation["parseRunId"] is None


# ---------------------------------------------------------------------------
# (5) v1 态引用形态：版本字段 None/[]，定位字段仍可用
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v1_qa_citations_keep_locator_without_version(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV1Search: _V1SearchStub,
) -> None:
    """v1 态：versionId/parseRunId 为 None、blockIds 为 []，定位字段照常可用。"""
    stubV1Search.hits = [
        _v1Hit("DOC-QA-V1", page_number=3, section_name="总则", paragraph_no=1),
    ]
    citations = await _collectCitations(dbSession, sessionId="sess-anchor-v1")
    assert len(citations) == 1
    citation = citations[0]
    assert citation["versionId"] is None
    assert citation["parseRunId"] is None
    assert citation["blockIds"] == []
    # 定位字段 v1 仍可用（点回原文对 v1 成立，只是锁不了当时版本）
    assert citation["pageNumber"] == 3
    assert citation["sectionName"] == "总则"
    assert citation["paragraphNo"] == 1
