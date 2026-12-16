"""V1.3 A01 · P1-02：**入口级旁路**（`services/knowledge/entry_adapter.py`）单测。

判据要点（任务书 A01.02 / A01.03 / A01.04 / A01.05）：
1. **默认关 ⇒ 走旧路径**：旁路开关没开时，入口调用的**就是原来那条**检索
   （参数形态逐字不变）⇒ 灰度零风险；
2. **旁路开 ⇒ 走统一编排**：一次 scope + 有预算 + 跨路融合；
3. **白名单**：名单非空时，**只有名单内用户**走新路径（灰度到人）；
4. **各入口上限不许放大**：Chat ≤ 3 / Agent ≤ 20 / API ≤ 20；
5. **编排层异常 ⇒ 回落旧路径**（增强项不许把问答打挂）；
6. **四类状态可区分**：超时 / 零命中 / 预算耗尽 / 拒绝；
7. **口径下推**：身份 / 时点 / 对象键 / 文档类型 / 预算 / 阶段开关全部下推。

纯逻辑（不打库、不打向量库）⇒ 可离线复跑。
"""

from __future__ import annotations

import asyncio
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from app.services.knowledge import entry_adapter as adapter
from app.services.knowledge.entry_adapter import (
    ENTRY_AGENT,
    ENTRY_API,
    ENTRY_CHAT,
    OUTCOME_BUDGET_EXHAUSTED,
    OUTCOME_DENIED,
    OUTCOME_EMPTY,
    OUTCOME_LEGACY,
    OUTCOME_OK,
    OUTCOME_TIMEOUT,
    PATH_LEGACY,
    PATH_UNIFIED,
    retrieveEntryEvidence,
    unifiedEntryEnabled,
)
from app.services.knowledge.permission import KnowledgeScope
from app.services.knowledge.unified_retrieval import (
    UnifiedRequest,
    UnifiedRetrievalService,
)

_USER = SimpleNamespace(
    userId="u1",
    username="alice",
    roles=("user",),
    departments=("ORG_A",),
)

_SCOPE = KnowledgeScope(
    domain_codes=("PROCUREMENT",),
    org_codes=("ORG_A",),
    entity_types=("SUPPLIER",),
    max_security_level="L1",
    is_admin=False,
)


def _evidence(ref: str, *, snippet: str = "条款正文") -> Any:
    from app.domain.knowledge_schemas import KnowledgeEvidenceRead

    return KnowledgeEvidenceRead(
        channel="RAG",
        kind="DOCUMENT",
        ref=ref,
        title=ref,
        snippet=snippet,
    )


def _service(
    *,
    documentItems: list[Any] | None = None,
    scope: KnowledgeScope | None = None,
    timeout: float | None = None,
    documentSearchFn: Any = None,
    routes: tuple[str, ...] | None = None,
) -> UnifiedRetrievalService:
    """构造编排器（注入假 scope 与假召回；不打库）。"""
    resolved = scope if scope is not None else _SCOPE

    async def _scopeResolver(session: Any, **kwargs: Any) -> KnowledgeScope:
        return resolved

    async def _documentRoute(
        request: UnifiedRequest, *, topK: int, session: Any = None, user: Any = None
    ) -> list[Any]:
        return list(documentItems or [])[:topK]

    async def _ontologyRoute(
        request: UnifiedRequest, *, topK: int, session: Any = None, user: Any = None
    ) -> list[Any]:
        return []

    return UnifiedRetrievalService(
        scopeResolver=_scopeResolver,
        documentRoute=_documentRoute,
        ontologyRoute=_ontologyRoute,
        routes=routes if routes is not None else ("document",),
        routeTimeoutSeconds=timeout if timeout is not None else 5.0,
    )


@pytest.fixture()
def _patchedService(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """把适配层用的编排器换成假实现（记录调用参数）。"""
    calls: list[Any] = []

    def _factory(**kwargs: Any) -> UnifiedRetrievalService:
        service = _service(**kwargs)
        original = service.retrieve

        async def _retrieve(request: UnifiedRequest, *, user: Any, session: Any = None):
            calls.append(request)
            return await original(request, user=user, session=session)

        service.retrieve = _retrieve  # type: ignore[method-assign]
        return service

    monkeypatch.setattr(adapter, "UnifiedRetrievalService", _factory)
    return calls


# ---------------------------------------------------------------------------
# 1. 开关与白名单
# ---------------------------------------------------------------------------


def test_bypassIsOffByDefault(monkeypatch: pytest.MonkeyPatch) -> None:
    for flag in adapter.ENTRY_FLAGS.values():
        monkeypatch.delenv(flag, raising=False)

    assert unifiedEntryEnabled(ENTRY_CHAT) is False
    assert unifiedEntryEnabled(ENTRY_AGENT) is False
    assert unifiedEntryEnabled(ENTRY_API) is False


def test_unknownEntryHasNoBypass() -> None:
    assert unifiedEntryEnabled("unknown-entry", _USER) is False


def test_whitelistRestrictsToListedUsers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")
    monkeypatch.setenv(adapter.WHITELIST_ENV, "bob")

    assert unifiedEntryEnabled(ENTRY_CHAT, _USER) is False  # alice 不在名单
    listed = SimpleNamespace(username="Bob")
    assert unifiedEntryEnabled(ENTRY_CHAT, listed) is True


def test_emptyWhitelistMeansAllUsers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")
    monkeypatch.delenv(adapter.WHITELIST_ENV, raising=False)

    assert unifiedEntryEnabled(ENTRY_CHAT, _USER) is True


# ---------------------------------------------------------------------------
# 2. 旧路径 vs 统一路径
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bypassOffKeepsLegacyCallShape(monkeypatch: pytest.MonkeyPatch) -> None:
    """旁路关 ⇒ 旧路径，且**参数形态逐字不变**（只传调用方本来就传的）。"""
    monkeypatch.delenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], raising=False)
    captured: dict[str, Any] = {}

    async def _legacy(session: Any, user: Any, **kwargs: Any) -> list[Any]:
        captured.update(kwargs)
        return [_evidence("DOC-1")]

    result = await retrieveEntryEvidence(
        None,
        _USER,
        entry=ENTRY_CHAT,
        question="询价几家",
        topK=3,
        documentSearchFn=_legacy,
    )

    assert result.path == PATH_LEGACY
    assert result.outcome == OUTCOME_LEGACY
    assert captured == {"query": "询价几家", "topK": 3}


@pytest.mark.asyncio
async def test_bypassOnUsesUnifiedPath(
    monkeypatch: pytest.MonkeyPatch, _patchedService: list[Any]
) -> None:
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")

    async def _legacy(session: Any, user: Any, **kwargs: Any) -> list[Any]:
        raise AssertionError("旁路打开时不该走旧路径")

    result = await retrieveEntryEvidence(
        None,
        _USER,
        entry=ENTRY_CHAT,
        question="询价几家",
        topK=3,
        documentSearchFn=_legacy,
    )

    assert result.path == PATH_UNIFIED
    assert len(_patchedService) == 1


@pytest.mark.asyncio
async def test_orchestrationFailureFallsBackToLegacy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """编排层异常 ⇒ 回落旧路径（增强项不许把问答打挂）。"""
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")
    calls: list[str] = []

    async def _boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("编排层炸了")

    async def _legacy(session: Any, user: Any, **kwargs: Any) -> list[Any]:
        calls.append("legacy")
        return [_evidence("DOC-1")]

    original = adapter.UnifiedRetrievalService

    def _factory(**kwargs: Any) -> Any:
        service = original(**kwargs)

        async def _retrieve(*args: Any, **kw: Any) -> Any:
            raise RuntimeError("编排层炸了")

        service.retrieve = _retrieve  # type: ignore[method-assign]
        return service

    adapter.UnifiedRetrievalService = _factory  # type: ignore[assignment]
    try:
        result = await retrieveEntryEvidence(
            None,
            _USER,
            entry=ENTRY_CHAT,
            question="询价几家",
            topK=3,
            documentSearchFn=_legacy,
        )
    finally:
        adapter.UnifiedRetrievalService = original  # type: ignore[assignment]

    assert result.path == PATH_LEGACY
    assert result.incomplete is True
    assert calls == ["legacy"]


# ---------------------------------------------------------------------------
# 3. 口径下推
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_requestCarriesAllDimensions(
    monkeypatch: pytest.MonkeyPatch, _patchedService: list[Any]
) -> None:
    """身份/时点/对象键/文档类型/预算/阶段开关**全部下推**。"""
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_API], "1")

    await retrieveEntryEvidence(
        None,
        _USER,
        entry=ENTRY_API,
        question="交付违约金",
        topK=5,
        entityKeys=["SUPPLIER:S001"],
        documentTypes=["CONTRACT"],
        effectiveAt=date(2026, 12, 14),
        budget=25,
        forSql=True,
    )

    request = _patchedService[0]
    assert request.entityKeys == ("SUPPLIER:S001",)
    assert request.documentTypes == ("CONTRACT",)
    assert request.effectiveAt == date(2026, 12, 14)
    assert request.budget == 25
    assert request.forSql is True
    assert request.topK == 5


@pytest.mark.asyncio
async def test_entryTopKCapsAreRespected(
    monkeypatch: pytest.MonkeyPatch, _patchedService: list[Any]
) -> None:
    """各入口的既有上限不许被统一编排放大。"""
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_AGENT], "1")

    await retrieveEntryEvidence(
        None, _USER, entry=ENTRY_CHAT, question="q", topK=50
    )
    await retrieveEntryEvidence(
        None, _USER, entry=ENTRY_AGENT, question="q", topK=50
    )

    assert _patchedService[0].topK == adapter.ENTRY_TOP_K_CAPS[ENTRY_CHAT]
    assert _patchedService[1].topK == adapter.ENTRY_TOP_K_CAPS[ENTRY_AGENT]


# ---------------------------------------------------------------------------
# 4. 四类状态可区分（A01.04）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_timeoutIsDistinctFromEmpty(monkeypatch: pytest.MonkeyPatch) -> None:
    """超时 ≠ 零命中（「查不动」不是「查不到」）。"""
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")

    async def _slow(
        request: UnifiedRequest, *, topK: int, session: Any = None, user: Any = None
    ) -> list[Any]:
        await asyncio.sleep(0.5)
        return []

    original = adapter.UnifiedRetrievalService

    def _factory(**kwargs: Any) -> Any:
        service = _service(**kwargs)
        service._documentRoute = _slow
        service._routeTimeoutSeconds = 0.05
        return service

    adapter.UnifiedRetrievalService = _factory  # type: ignore[assignment]
    try:
        result = await retrieveEntryEvidence(
            None, _USER, entry=ENTRY_CHAT, question="q", topK=3
        )
    finally:
        adapter.UnifiedRetrievalService = original  # type: ignore[assignment]

    assert result.outcome == OUTCOME_TIMEOUT
    assert result.incomplete is True


@pytest.mark.asyncio
async def test_emptyAndDeniedAreDistinct(monkeypatch: pytest.MonkeyPatch) -> None:
    """零命中 ≠ 拒绝（但**对外话术相同** ⇒ 不泄露存在性）。"""
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")

    def _factory(**kwargs: Any) -> Any:
        return _service(**kwargs)

    original = adapter.UnifiedRetrievalService

    # 零命中
    adapter.UnifiedRetrievalService = _factory  # type: ignore[assignment]
    try:
        empty = await retrieveEntryEvidence(
            None, _USER, entry=ENTRY_CHAT, question="q", topK=3
        )
    finally:
        adapter.UnifiedRetrievalService = original  # type: ignore[assignment]

    # 拒绝：**纯域级查询**（只有本体路）+ 域不可见 ⇒ 整轮受限
    def _deniedFactory(**kwargs: Any) -> Any:
        return _service(
            scope=KnowledgeScope(
                domain_codes=(),
                org_codes=(),
                entity_types=(),
                max_security_level="L1",
                is_admin=False,
            ),
            routes=("ontology",),
        )

    adapter.UnifiedRetrievalService = _deniedFactory  # type: ignore[assignment]
    try:
        denied = await retrieveEntryEvidence(
            None, _USER, entry=ENTRY_CHAT, question="q", topK=3
        )
    finally:
        adapter.UnifiedRetrievalService = original  # type: ignore[assignment]

    assert empty.outcome == OUTCOME_EMPTY
    assert denied.outcome == OUTCOME_DENIED
    # 对外话术相同 ⇒ 不泄露「存在但无权」
    assert empty.message == denied.message


@pytest.mark.asyncio
async def test_budgetExhaustedIsVisible(monkeypatch: pytest.MonkeyPatch) -> None:
    """预算封顶 ⇒ 明确的「预算耗尽」口径（不静默截断）。"""
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")

    def _factory(**kwargs: Any) -> Any:
        return _service()

    original = adapter.UnifiedRetrievalService
    adapter.UnifiedRetrievalService = _factory  # type: ignore[assignment]
    try:
        result = await retrieveEntryEvidence(
            None, _USER, entry=ENTRY_CHAT, question="q", topK=10, budget=4
        )
    finally:
        adapter.UnifiedRetrievalService = original  # type: ignore[assignment]

    assert result.outcome == OUTCOME_BUDGET_EXHAUSTED
    assert result.incomplete is True
    assert result.incompleteReason


@pytest.mark.asyncio
async def test_okOutcomeWhenEvidenceFound(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")

    def _factory(**kwargs: Any) -> Any:
        return _service(documentItems=[_evidence("DOC-1")])

    original = adapter.UnifiedRetrievalService
    adapter.UnifiedRetrievalService = _factory  # type: ignore[assignment]
    try:
        result = await retrieveEntryEvidence(
            None, _USER, entry=ENTRY_CHAT, question="q", topK=3
        )
    finally:
        adapter.UnifiedRetrievalService = original  # type: ignore[assignment]

    assert result.outcome == OUTCOME_OK
    assert result.refs == ("DOC-1",)
