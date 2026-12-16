"""V1.3 A01 · 代码审查整改用例（2026-12-16 review：2 HIGH / 5 MEDIUM / 3 LOW）。

本文件锁住整改后的**真实行为**（每条都对应一条 review 意见）：

| 编号 | 判据 |
|---|---|
| HIGH-1 | 白名单必须**认得真实身份对象**（`CurrentUser.userId`）⇒ 名单里写自己就能进 |
| HIGH-2 | 域可见性**不可判定**（`primary_org_id IS NULL`）⇒ 统一路径**不得**对用户返空 |
| M1 | 请求带**文档侧收窄**（类型/对象/时点）⇒ 本体路**不参与**（否则收窄在本体路失效） |
| M2 | 冲突（C06）必须**透出到适配层与注入块/工具输出**（不代选） |
| M3 | 权限口径（scope）解析失败 ⇒ **fail-closed**（空 + 降级），**不许回落旧口径** |
| M4 | 阻塞型召回（`time.sleep`）**中断不了** ⇒ 软超时的真实边界被锁住 |
| L3 | 默认预算下**分批扩召可达**（第二轮不是死代码） |

纯逻辑（不打库）⇒ 可离线复跑；HIGH-2 的 PG 场景在 `test_v13_a01_entry_cases.py`。
"""

from __future__ import annotations

import time
from typing import Any

import pytest

from app.dependencies import CurrentUser
from app.domain.knowledge_schemas import KnowledgeEvidenceRead
from app.services.knowledge import entry_adapter as adapter
from app.services.knowledge.entry_adapter import (
    ENTRY_CHAT,
    OUTCOME_EMPTY,
    PATH_UNIFIED,
    retrieveEntryEvidence,
    unifiedEntryEnabled,
)
from app.services.knowledge.permission import KnowledgeScope
from app.services.knowledge.unified_retrieval import (
    UnifiedRequest,
    UnifiedRetrievalService,
)

_USER = CurrentUser(userId="alice", roles=("user",), departments=("ORG_A",))

_SCOPE = KnowledgeScope(
    domain_codes=("PROCUREMENT",),
    org_codes=("ORG_A",),
    entity_types=("SUPPLIER",),
    max_security_level="L1",
    is_admin=False,
)


def _evidence(ref: str, *, snippet: str = "条款正文", channel: str = "RAG") -> KnowledgeEvidenceRead:
    return KnowledgeEvidenceRead(
        channel=channel,
        kind="DOCUMENT",
        ref=ref,
        title=ref,
        snippet=snippet,
    )


def _service(
    *,
    documentItems: list[Any] | None = None,
    scope: KnowledgeScope | None = None,
    documentSearchFn: Any = None,
    routes: tuple[str, ...] | None = None,
) -> UnifiedRetrievalService:
    """构造编排器（假 scope + 假召回；不打库）。"""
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
        routeTimeoutSeconds=5.0,
        documentSearchFn=documentSearchFn,
    )


# ---------------------------------------------------------------------------
# HIGH-1：白名单必须认得真实身份对象
# ---------------------------------------------------------------------------


def test_whitelistMatchesRealCurrentUser(monkeypatch: pytest.MonkeyPatch) -> None:
    """`CurrentUser` 的用户名在 ``userId`` ⇒ 白名单必须认它（否则灰度到人是假的）。"""
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")
    monkeypatch.setenv(adapter.WHITELIST_ENV, "alice")

    assert unifiedEntryEnabled(ENTRY_CHAT, _USER) is True


def test_whitelistExcludesOtherUsers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")
    monkeypatch.setenv(adapter.WHITELIST_ENV, "alice")

    other = CurrentUser(userId="bob", roles=("user",), departments=("ORG_A",))

    assert unifiedEntryEnabled(ENTRY_CHAT, other) is False


def test_whitelistIsCaseInsensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")
    monkeypatch.setenv(adapter.WHITELIST_ENV, "ALICE")

    assert unifiedEntryEnabled(ENTRY_CHAT, _USER) is True


# ---------------------------------------------------------------------------
# M3：scope 解析失败 ⇒ fail-closed（不回落旧口径）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scopeFailureIsFailClosed(monkeypatch: pytest.MonkeyPatch) -> None:
    """权限口径解析失败 ⇒ **空 + 降级**；**不许**回落旧路径（那会跳过域级授权）。"""
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")

    async def _boom(session: Any, **kwargs: Any) -> KnowledgeScope:
        raise RuntimeError("权限口径解析失败")

    async def _forbiddenLegacy(session: Any, user: Any, **kwargs: Any) -> list[Any]:
        raise AssertionError("scope 不可解析时不许回落旧口径（fail-open）")

    monkeypatch.setattr(
        "app.services.knowledge.permission.resolveKnowledgeScope", _boom
    )

    result = await retrieveEntryEvidence(
        None,
        _USER,
        entry=ENTRY_CHAT,
        question="q",
        topK=3,
        documentSearchFn=_forbiddenLegacy,
    )

    assert result.path == PATH_UNIFIED
    assert result.evidence == ()
    assert result.incomplete is True
    assert result.degradedReason


# ---------------------------------------------------------------------------
# M1：文档侧收窄 ⇒ 本体路不参与
# ---------------------------------------------------------------------------


def test_ontologyRouteIsExcludedWhenDocumentNarrowing(monkeypatch: pytest.MonkeyPatch) -> None:
    """合同类型/对象/时点收窄**无法下推本体路** ⇒ 带收窄时本体路不参与。"""
    monkeypatch.setenv(adapter.ONTOLOGY_ROUTE_ENV, "1")

    assert adapter._routesFor(documentTypes=("CONTRACT",)) == ("document",)
    assert adapter._routesFor(entityKeys=("SUPPLIER:S001",)) == ("document",)
    assert adapter._routesFor(effectiveAt="2026-12-14") == ("document",)
    assert adapter._routesFor() == ("document", "ontology")


def test_ontologyRouteStaysOffByDefault(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(adapter.ONTOLOGY_ROUTE_ENV, raising=False)

    assert adapter._routesFor() == ("document",)


# ---------------------------------------------------------------------------
# M2：冲突透出（C06）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_conflictsAreCarriedByAdapter(monkeypatch: pytest.MonkeyPatch) -> None:
    """统一结果的冲突必须**透出到适配层**（否则 C06 的「明确返回局限」丢失）。"""
    from app.domain.knowledge_schemas import KnowledgeConflictRead

    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")

    conflict = KnowledgeConflictRead(
        key="DOCUMENT:DOC-1",
        reason="同一对象在多个通道给出不同内容",
        channels=("GRAPH", "RAG"),
        entries=(),
    )

    original = adapter.UnifiedRetrievalService

    def _factory(**kwargs: Any) -> Any:
        service = _service()

        async def _retrieve(request: UnifiedRequest, *, user: Any, session: Any = None):
            return adapter.UnifiedResult(
                status="OK",
                evidence=(),
                conflicts=(conflict,),
            )

        service.retrieve = _retrieve  # type: ignore[method-assign]
        return service

    adapter.UnifiedRetrievalService = _factory  # type: ignore[assignment]
    try:
        result = await retrieveEntryEvidence(
            None, _USER, entry=ENTRY_CHAT, question="q", topK=3
        )
    finally:
        adapter.UnifiedRetrievalService = original  # type: ignore[assignment]

    assert len(result.conflicts) == 1
    assert result.conflicts[0].key == "DOCUMENT:DOC-1"


# ---------------------------------------------------------------------------
# M4：阻塞型召回 ⇒ 软超时中断不了（真实边界）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_blockingRouteIsNotInterruptedBySoftTimeout(monkeypatch) -> None:
    """**真实行为**：同步阻塞的召回**中断不了** ⇒ 软超时只在「会 await 的路」有效。

    ⚠️ 这条用例锁住的是**局限**（不是保护能力）：真实 Milvus 调用是同步阻塞的
    （`rag_service.searchDocuments` 在 async def 内直接调 Milvus）⇒
    `asyncio.wait_for` 只能等它返回后才观察到超时。
    """
    monkeypatch.setenv(adapter.ENTRY_FLAGS[ENTRY_CHAT], "1")

    async def _blockingRoute(
        request: UnifiedRequest, *, topK: int, session: Any = None, user: Any = None
    ) -> list[Any]:
        time.sleep(0.25)  # 同步阻塞（模拟 Milvus 调用）
        return []

    original = adapter.UnifiedRetrievalService

    def _factory(**kwargs: Any) -> Any:
        service = _service()
        service._documentRoute = _blockingRoute
        service._routeTimeoutSeconds = 0.05
        return service

    adapter.UnifiedRetrievalService = _factory  # type: ignore[assignment]
    started = time.perf_counter()
    try:
        result = await retrieveEntryEvidence(
            None, _USER, entry=ENTRY_CHAT, question="q", topK=3
        )
    finally:
        adapter.UnifiedRetrievalService = original  # type: ignore[assignment]
    elapsed = time.perf_counter() - started

    assert elapsed >= 0.2, "阻塞调用跑完了（没被中断）⇒ 软超时对阻塞路无效"
    assert result.outcome == OUTCOME_EMPTY, "阻塞路返回了 ⇒ 不是超时"


# ---------------------------------------------------------------------------
# L3：默认预算下分批扩召可达
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_defaultBudgetAllowsSecondExpansionRound() -> None:
    """默认预算必须留出**扩召余地** ⇒ 第二轮不是死代码（否则 X01 不可达）。"""
    calls: list[int] = []

    async def _stuckRoute(
        request: UnifiedRequest, *, topK: int, session: Any = None, user: Any = None
    ) -> list[Any]:
        """窗口填满但**全是同一条候选** ⇒ 去重后不足 topK ⇒ 应当继续扩召。"""
        calls.append(topK)
        return [_evidence("DOC-1") for _ in range(topK)]

    service = UnifiedRetrievalService(
        scopeResolver=_scopeResolverFor(_SCOPE),
        documentRoute=_stuckRoute,
        ontologyRoute=_stuckRoute,
        routes=("document",),
    )

    result = await service.retrieve(
        UnifiedRequest(question="交付违约金", topK=3), user=_USER
    )

    assert len(calls) >= 2, "默认预算下第二轮扩召必须可达"
    assert result.noProgress is True
    assert result.incomplete is True


def _scopeResolverFor(scope: KnowledgeScope) -> Any:
    """假 scope 解析器（异步函数 ⇒ 服务侧 await 它）。"""

    async def _resolver(session: Any, **kwargs: Any) -> KnowledgeScope:
        return scope

    return _resolver


# ---------------------------------------------------------------------------
# HIGH-2（服务层口径）：域不可见 ⇒ 文档路**不被域闸拦住**
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_documentRouteIsNotBlockedByDomainGate() -> None:
    """域不可见 ⇒ **文档路照跑**（域闸只作用于本体路），否则普通用户整体返空。"""
    service = UnifiedRetrievalService(
        scopeResolver=_scopeResolverFor(_INVISIBLE_SCOPE),
        documentRoute=lambda request, *, topK, session=None, user=None: _asyncItems(
            [_evidence("DOC-1")]
        ),
        ontologyRoute=lambda request, *, topK, session=None, user=None: _asyncItems([]),
        routes=("document",),
    )

    result = await service.retrieve(
        UnifiedRequest(question="交付违约金", topK=3), user=_USER
    )

    assert [item.ref for item in result.evidence] == ["DOC-1"]


_INVISIBLE_SCOPE = KnowledgeScope(
    domain_codes=(),
    org_codes=("ORG_A",),
    entity_types=(),
    max_security_level="L1",
    is_admin=False,
)


def _asyncItems(items: list[Any]) -> Any:
    async def _runner(*args: Any, **kwargs: Any) -> list[Any]:
        return list(items)

    return _runner()
