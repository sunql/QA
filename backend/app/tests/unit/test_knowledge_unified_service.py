"""P1-02 统一知识服务 —— **统一编排服务**单测（T03 / T04 / T05 / T06）。

判据要点：
1. **scope 只推导一次**（T03）：多路共用一份权威口径，请求侧只能收窄；
2. **扩召不扩大权限**（T03/T04）：扩召只改**取数条数**，过滤照常执行；
3. **统一状态**（T06）：内部区分 禁用/无命中/受限/冲突/超时/部分/成功，
   **对外不得透露无权对象存在**（受限与无命中**话术相同**）；
4. **不完整标记**（T04/T06）：预算耗尽 / 有路降级 ⇒ 显式标记「结果不完整」；
5. **稳定**（T05）：同请求重复执行 ⇒ 结果一致。

⚠️ 本文件用**注入的替身召回**（不打 Milvus/PG）⇒ 可离线复跑；
真实链路的集成验证见 `app/tests/integration/test_p1_02_acceptance.py`。
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from app.domain.knowledge_schemas import KnowledgeEvidenceRead
from app.services.knowledge.permission import KnowledgeScope
from app.services.knowledge.unified_retrieval import (
    UNIFIED_STATUS_DENIED,
    UNIFIED_STATUS_EMPTY,
    UNIFIED_STATUS_OK,
    UNIFIED_STATUS_PARTIAL,
    UnifiedRequest,
    UnifiedRetrievalService,
    UnifiedResult,
)


def _evidence(
    ref: str,
    *,
    channel: str = "DOCUMENT",
    snippet: str = "条款正文",
) -> KnowledgeEvidenceRead:
    return KnowledgeEvidenceRead(
        channel=channel,
        kind="DOCUMENT",
        ref=ref,
        title=ref,
        snippet=snippet,
    )


def _scope(
    *,
    domainCodes: tuple[str, ...] = ("PROCUREMENT",),
    entityTypes: tuple[str, ...] = ("SUPPLIER",),
) -> KnowledgeScope:
    return KnowledgeScope(
        domain_codes=domainCodes,
        org_codes=("procurement",),
        entity_types=entityTypes,
        max_security_level="L1",
        is_admin=False,
    )


def _request(
    question: str = "询价必须邀请几家供应商",
    *,
    topK: int = 5,
    entityKeys: tuple[str, ...] = (),
    budget: int | None = None,
    domain: str = "PROCUREMENT",
) -> UnifiedRequest:
    return UnifiedRequest(
        question=question,
        topK=topK,
        entityKeys=entityKeys,
        documentTypes=(),
        effectiveAt=None,
        budget=budget,
        domain=domain,
    )


class _StubRoutes:
    """召回替身：记录每路的取数条数与收到的收窄（**扩召只体现在这里**）。"""

    def __init__(self, hits: dict[str, list[KnowledgeEvidenceRead]]) -> None:
        self._hits = hits
        self.calls: list[dict[str, Any]] = []

    async def documentRoute(
        self, request: Any, *, topK: int, session: Any = None, user: Any = None
    ) -> list[KnowledgeEvidenceRead]:
        self.calls.append(
            {"route": "document", "topK": topK, "entityKeys": request.entityKeys}
        )
        return list(self._hits.get("document", ()))[:topK]

    async def ontologyRoute(
        self, request: Any, *, topK: int, session: Any = None, user: Any = None
    ) -> list[KnowledgeEvidenceRead]:
        self.calls.append({"route": "ontology", "topK": topK})
        return list(self._hits.get("ontology", ()))[:topK]


def _asyncScope(scope: KnowledgeScope) -> Any:
    async def _resolver(session: Any, **kwargs: Any) -> KnowledgeScope:
        return scope

    return _resolver


def _service(
    routes: _StubRoutes,
    *,
    scope: KnowledgeScope | None = None,
    scopeCalls: list[int] | None = None,
) -> UnifiedRetrievalService:
    """构造服务：注入假 scope 解析器与召回替身（不打库）。"""
    resolved = scope if scope is not None else _scope()
    calls = scopeCalls if scopeCalls is not None else []

    async def _scopeResolver(session: Any, **kwargs: Any) -> KnowledgeScope:
        calls.append(1)
        return resolved

    return UnifiedRetrievalService(
        scopeResolver=_scopeResolver,
        documentRoute=routes.documentRoute,
        ontologyRoute=routes.ontologyRoute,
    )


_USER = SimpleNamespace(roles=("user",), departments=("procurement",))


# ---------------------------------------------------------------------------
# T03 可见范围
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scopeIsResolvedOncePerQuery() -> None:
    """scope 只推导一次（多路共用一份口径）。"""
    routes = _StubRoutes({"document": [_evidence("DOC-1")]})
    calls: list[int] = []

    await _service(routes, scopeCalls=calls).retrieve(_request(), user=_USER)

    assert len(calls) == 1


@pytest.mark.asyncio
async def test_visibleEntityKeysArePassedDown() -> None:
    """请求的业务对象**可见** ⇒ 原样下推到召回（不被编排层吃掉）。"""
    routes = _StubRoutes({"document": [_evidence("DOC-1")]})

    result = await _service(routes).retrieve(
        _request(entityKeys=("SUPPLIER:S001",)), user=_USER
    )

    assert result.status == UNIFIED_STATUS_OK
    assert routes.calls[0]["entityKeys"] == ("SUPPLIER:S001",)


@pytest.mark.asyncio
async def test_invisibleEntityKeysYieldEmptyResult() -> None:
    """请求的业务对象**不可见** ⇒ 空结果（**不许**回落成「全都给」）。"""
    routes = _StubRoutes({"document": [_evidence("DOC-1")]})

    result = await _service(routes, scope=_scope(entityTypes=())).retrieve(
        _request(entityKeys=("SUPPLIER:S001",)), user=_USER
    )

    assert result.status == UNIFIED_STATUS_EMPTY
    assert result.evidence == ()


@pytest.mark.asyncio
async def test_expansionDoesNotWidenPermission() -> None:
    """扩召只改**取数条数**：权限过滤照常执行 ⇒ 扩召后仍看不到无权对象。

    可见业务对象为空 + 请求要了不可见的对象 ⇒ 扩召取 25 条，结果仍是空。
    """
    routes = _StubRoutes({"document": [_evidence("DOC-1")]})

    result = await _service(routes, scope=_scope(entityTypes=())).retrieve(
        _request(topK=5, entityKeys=("SUPPLIER:S001",)), user=_USER
    )

    assert result.evidence == ()
    assert result.plan.isExpanded is True  # 确实扩召了
    assert result.plan.fetchK == 25  # 5 × 5


@pytest.mark.asyncio
async def test_invisibleDomainDoesNotBlockDocumentRoute() -> None:
    """域不可见 ⇒ **文档路不被拦**（V1.3 A01 review HIGH-2 的语义变更）。

    ⚠️ **语义变更**（review HIGH-2）：原先「域不可见 ⇒ 整轮 DENIED」，
    但文档路的授权是**文档级密级闸**（旧路径没有域级闸）⇒ 域级闸一刀切会让
    **非域主组织的普通用户整体返空**（违反「旁路只改取多少、怎么排，不改能看什么」）。

    ⇒ 现在：域闸**只作用于本体路**；文档路照跑（域闸不可判定的事实由
    `domainVisible=False` 透出，入口层记 DEGRADED）。
    """
    routes = _StubRoutes({"document": [_evidence("DOC-1")]})

    result = await _service(routes, scope=_scope(domainCodes=())).retrieve(
        _request(), user=_USER
    )

    assert result.status == UNIFIED_STATUS_OK
    assert [item.ref for item in result.evidence] == ["DOC-1"]
    assert result.domainVisible is False


@pytest.mark.asyncio
async def test_ontologyRouteIsDeniedWhenDomainInvisible() -> None:
    """域不可见 ⇒ **本体路**受限（route 级 DENIED）。"""
    routes = _StubRoutes({"document": [], "ontology": [_evidence("DOC-9")]})

    result = await _service(routes, scope=_scope(domainCodes=())).retrieve(
        _request(), user=_USER
    )

    ontologyRows = [row for row in result.routeResults if row.route == "ontology"]
    assert ontologyRows and ontologyRows[0].status == UNIFIED_STATUS_DENIED
    assert result.evidence == ()


@pytest.mark.asyncio
async def test_domainOnlyQueryIsDeniedWhenDomainInvisible() -> None:
    """**纯域级查询**（只有本体路）+ 域不可见 ⇒ 整轮受限（无文档路可回落）。"""
    routes = _StubRoutes({"ontology": [_evidence("DOC-9")]})
    service = UnifiedRetrievalService(
        scopeResolver=_asyncScope(_scope(domainCodes=())),
        documentRoute=routes.documentRoute,
        ontologyRoute=routes.ontologyRoute,
        routes=("ontology",),
    )

    result = await service.retrieve(_request(), user=_USER)

    assert result.status == UNIFIED_STATUS_DENIED
    assert result.evidence == ()


# ---------------------------------------------------------------------------
# T04 预算与扩召
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_expansionAsksRoutesForMoreRows() -> None:
    """扩召 ⇒ 召回替身收到更大的 topK（取数变多）。"""
    routes = _StubRoutes({"document": [_evidence("DOC-1")]})

    result = await _service(routes).retrieve(_request(topK=3), user=_USER)

    assert routes.calls[0]["topK"] == 15  # 3 × 5
    assert result.plan.fetchK == 15


@pytest.mark.asyncio
async def test_budgetCapsFetchAndMarksIncomplete() -> None:
    """预算封顶 ⇒ 取数被压住 ⇒ **显式标记不完整**。"""
    routes = _StubRoutes({"document": [_evidence("DOC-1")]})

    result = await _service(routes).retrieve(_request(topK=10, budget=4), user=_USER)

    assert routes.calls[0]["topK"] == 4
    assert result.incomplete is True
    assert result.incompleteReason is not None


@pytest.mark.asyncio
async def test_completeResultHasNoIncompleteMarker() -> None:
    """预算充足 ⇒ 不标记不完整（不制造噪音）。"""
    routes = _StubRoutes({"document": [_evidence("DOC-1")]})

    result = await _service(routes).retrieve(_request(topK=3, budget=100), user=_USER)

    assert result.incomplete is False
    assert result.incompleteReason is None


# ---------------------------------------------------------------------------
# T05 合并与排序
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sameKnowledgeFromTwoRoutesMerged() -> None:
    """同一知识被两路召回 ⇒ 合并成一条（保留来源通道）。"""
    routes = _StubRoutes(
        {"document": [_evidence("DOC-1")], "ontology": [_evidence("DOC-1")]}
    )

    result = await _service(routes).retrieve(_request(), user=_USER)

    assert len(result.evidence) == 1
    assert set(result.evidence[0].channels) == {"document", "ontology"}


@pytest.mark.asyncio
async def test_conflictingContentBothKept() -> None:
    """同 ref 但内容不同（互相矛盾）⇒ **各自保留**（冲突不被吞）。"""
    routes = _StubRoutes(
        {
            "document": [_evidence("DOC-1", snippet="条款A")],
            "ontology": [_evidence("DOC-1", snippet="条款B")],
        }
    )

    result = await _service(routes).retrieve(_request(), user=_USER)

    assert len(result.evidence) == 2


@pytest.mark.asyncio
async def test_resultIsStableAcrossRuns() -> None:
    """同请求重复执行 ⇒ 结果一致（可复现）。"""
    routes = _StubRoutes(
        {
            "document": [_evidence("DOC-2"), _evidence("DOC-1")],
            "ontology": [_evidence("DOC-3")],
        }
    )

    first = await _service(routes).retrieve(_request(), user=_USER)
    second = await _service(routes).retrieve(_request(), user=_USER)

    assert [item.ref for item in first.evidence] == [item.ref for item in second.evidence]


# ---------------------------------------------------------------------------
# T06 状态映射
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_statusIsOkWhenEvidenceFound() -> None:
    routes = _StubRoutes({"document": [_evidence("DOC-1")]})

    result = await _service(routes).retrieve(_request(), user=_USER)

    assert result.status == UNIFIED_STATUS_OK
    assert isinstance(result, UnifiedResult)


@pytest.mark.asyncio
async def test_statusIsEmptyWhenNothingFound() -> None:
    """查了但没命中 ⇒ **无命中**（不是「无权」，两者必须分开）。"""
    routes = _StubRoutes({})

    result = await _service(routes).retrieve(_request(), user=_USER)

    assert result.status == UNIFIED_STATUS_EMPTY
    assert result.evidence == ()


@pytest.mark.asyncio
async def test_deniedAndEmptyShareSameMessage() -> None:
    """受限与无命中**对外话术相同** ⇒ 不给探测者「对象存在但你没权限」的信号。

    ⚠️ 「受限」用例改用**纯域级查询**（只有本体路）⇒ 域不可见 ⇒ 整轮 DENIED
    （review HIGH-2 后，文档路不再被域闸拦 ⇒ 整轮 DENIED 只发生在域级查询上）。
    """
    routes = _StubRoutes({"document": [_evidence("DOC-1")]})

    domainOnly = UnifiedRetrievalService(
        scopeResolver=_asyncScope(_scope(domainCodes=())),
        documentRoute=routes.documentRoute,
        ontologyRoute=routes.ontologyRoute,
        routes=("ontology",),
    )
    denied = await domainOnly.retrieve(_request(), user=_USER)
    empty = await _service(routes, scope=_scope(entityTypes=())).retrieve(
        _request(entityKeys=("SUPPLIER:S001",)), user=_USER
    )

    assert denied.status == UNIFIED_STATUS_DENIED
    assert denied.evidence == ()
    assert denied.message == empty.message
    assert denied.message  # 非空（有话术）


@pytest.mark.asyncio
async def test_routeFailureDegradesOnlyThatRoute() -> None:
    """单路异常 ⇒ **只降级该路**，另一路照常（单路异常不冒充无命中）。"""

    async def _boom(
        request: Any, *, topK: int, session: Any = None, user: Any = None
    ) -> list[KnowledgeEvidenceRead]:
        raise RuntimeError("向量库不可用")

    routes = _StubRoutes({"ontology": [_evidence("DOC-9")]})
    service = UnifiedRetrievalService(
        scopeResolver=_asyncScope(_scope()),
        documentRoute=_boom,
        ontologyRoute=routes.ontologyRoute,
    )

    result = await service.retrieve(_request(), user=_USER)

    assert result.status == UNIFIED_STATUS_PARTIAL
    assert len(result.evidence) == 1  # 另一路仍在
    assert result.incomplete is True


# ---------------------------------------------------------------------------
# 契约
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_emptyQuestionIsRejected() -> None:
    """空问句 ⇒ 拒绝（不查库、不召回）。"""
    from app.domain.exceptions import ValidationError

    routes = _StubRoutes({})

    with pytest.raises(ValidationError):
        await _service(routes).retrieve(_request("   "), user=_USER)


@pytest.mark.asyncio
async def test_topKIsClampedToMax() -> None:
    """topK 有上限（不许一次要 1000 条）。"""
    from app.domain.exceptions import ValidationError

    routes = _StubRoutes({})

    with pytest.raises(ValidationError):
        await _service(routes).retrieve(_request(topK=9999), user=_USER)


@pytest.mark.asyncio
async def test_requestIsImmutable() -> None:
    """请求对象不可变（仓内硬约束）。"""
    request = _request()

    with pytest.raises(Exception):
        request.topK = 10  # type: ignore[misc]


@pytest.mark.asyncio
async def test_effectiveAtIsPassedToRoutes() -> None:
    """生效期（请求侧收窄）下推到召回（不许在编排层被丢掉）。"""
    captured: dict[str, Any] = {}

    async def _capture(
        request: Any, *, topK: int, session: Any = None, user: Any = None
    ) -> list[KnowledgeEvidenceRead]:
        captured["effectiveAt"] = request.effectiveAt
        return []

    routes = _StubRoutes({})
    service = UnifiedRetrievalService(
        scopeResolver=_asyncScope(_scope()),
        documentRoute=_capture,
        ontologyRoute=routes.ontologyRoute,
    )
    request = UnifiedRequest(
        question="问句",
        topK=5,
        entityKeys=(),
        documentTypes=(),
        effectiveAt=date(2026, 12, 15),
        budget=None,
        domain="PROCUREMENT",
    )

    await service.retrieve(request, user=_USER)

    assert captured["effectiveAt"] == date(2026, 12, 15)
