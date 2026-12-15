"""P1-02 统一知识服务 —— **统一编排服务**（T03 / T04 / T05 / T06）。

这个服务做什么
--------------
把「三个入口（Chat / Agent / API）各自的检索口径」收敛到**一处**：
一次查询里 **scope 只推导一次**、**取数有预算**、**跨路合并排序有单点事实**、
**结果完不完整有明确标记**。

它**不做**什么（红线）
----------------------
* **不实现召回**：文档路复用 `knowledge.document_search.searchProcurementDocuments`
  （其内部过既有密级闸 / 目录状态闸 / **P0-02 有效版本指针**闸）；
  本体路复用既有 `knowledge.facade` 的路由表。
  ⇒ **P0-01 资产键授权 / P0-02 版本指针 / batch3b v1-v2 切换一律复用，不重写**。
* **不调 LLM**：产出的是「证据 + 确定性摘要」（与既有 Facade 同口径）。
* **不改既有接口契约**：本服务是新编排层，由调用方选择接入。

三条纪律
--------
1. **scope 只推导一次**（T03）：三路共用同一份 `KnowledgeScope`
   ⇒ 「同一身份、同一发布版本下可见证据集合一致」由**构造**保证。
2. **扩召不扩大权限**（T03/T04）：扩召只改**取数条数**；
   **过滤在召回之后照常执行**（复用既有闸）⇒ 扩召不绕过任何权限/版本判定。
3. **统一状态 + 不泄露**（T06）：内部区分 禁用/无命中/受限/冲突/超时/部分/成功；
   对外「受限」与「无命中」**话术相同**（都只说「查不到」）
   ⇒ 不给探测者「这个对象存在但你没权限」的信号。
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.domain.knowledge_schemas import (
    PROCUREMENT_DOMAIN_CODE,
    KnowledgeEvidenceRead,
)
from app.domain.exceptions import ValidationError
from app.services.knowledge.budget import BudgetPlan, planExpansion
from app.services.knowledge.fusion import FusionCandidate, FusedEvidence, fuseEvidence
from app.services.knowledge.permission import KnowledgeScope

logger = logging.getLogger(__name__)

# --- 统一状态（内部区分，对外不泄露）---------------------------------------

#: 成功（命中证据）。
UNIFIED_STATUS_OK = "OK"
#: 无命中（查了，没查到）。
UNIFIED_STATUS_EMPTY = "EMPTY"
#: 受限（无权访问该范围）—— **对外与无命中话术相同**。
UNIFIED_STATUS_DENIED = "DENIED"
#: 部分（某路降级，其余路正常）。
UNIFIED_STATUS_PARTIAL = "PARTIAL"
#: 全部路降级。
UNIFIED_STATUS_DEGRADED = "DEGRADED"
#: 该路/该能力被禁用。
UNIFIED_STATUS_DISABLED = "DISABLED"

#: 对外的「查不到」话术（**受限与无命中共用** ⇒ 不泄露对象存在性）。
UNIFIED_MESSAGE_NOT_VISIBLE = "未找到与该问题相关的可见知识"
#: 对外的「部分降级」话术。
UNIFIED_MESSAGE_PARTIAL = "部分知识来源不可用，结果可能不完整"

#: topK 上限（对齐既有 `MAX_TOP_K=50`）。
MAX_UNIFIED_TOP_K = 50

#: 路由签名（注入点 ⇒ 单测不需要库/向量库）。
RouteRunner = Callable[..., Awaitable[list[KnowledgeEvidenceRead]]]
ScopeResolver = Callable[..., Awaitable[KnowledgeScope]]


@dataclass(frozen=True, slots=True)
class UnifiedRequest:
    """统一知识查询请求（**口径冻结**的入参）。

    Attributes:
        question: 用户问题（原文）。
        topK: 期望条数（1..50）。
        entityKeys: 请求侧收窄的业务对象（``"TYPE:KEY"``）。
        documentTypes: 请求侧收窄的文档类型。
        effectiveAt: 生效期基准（请求侧收窄）。
        budget: 取数总量上限（`None` ⇒ 缺省 ``topK × 5``）。
        domain: 请求的域（**跨域通用抓手**；不在可见域集合内 ⇒ 受限）。
    """

    question: str
    topK: int = 5
    entityKeys: tuple[str, ...] = ()
    documentTypes: tuple[str, ...] = ()
    effectiveAt: date | None = None
    budget: int | None = None
    domain: str = PROCUREMENT_DOMAIN_CODE


@dataclass(frozen=True, slots=True)
class UnifiedRouteResult:
    """一路的结果（状态 + 条数 + 降级原因）。"""

    route: str
    status: str
    itemCount: int = 0
    degradedReason: str | None = None


@dataclass(frozen=True, slots=True)
class UnifiedEvidence:
    """一条融合后的证据（对外形态）。

    Attributes:
        evidence: 证据本体。
        ref: 证据引用。
        channels: 来源通道（已排序）。
        fusedScore: 融合分（只用于排序/解释）。
        bestRank: 各路最佳名次。
    """

    evidence: KnowledgeEvidenceRead
    ref: str
    channels: tuple[str, ...]
    fusedScore: float
    bestRank: int

    @property
    def item(self) -> KnowledgeEvidenceRead:
        """兼容访问（与融合层同形的 ``item``）。"""
        return self.evidence


@dataclass(frozen=True, slots=True)
class UnifiedResult:
    """统一查询的结果。

    Attributes:
        status: 统一状态。
        evidence: 融合后的证据（已按融合序）。
        routeResults: 每路的状态。
        plan: 本次取数预算计划。
        incomplete: 结果是否**不完整**（预算耗尽 / 有路降级）。
        incompleteReason: 不完整原因（可空）。
        message: 对外话术（**受限与无命中相同** ⇒ 不泄露存在性）。
    """

    status: str
    evidence: tuple[UnifiedEvidence, ...] = ()
    routeResults: tuple[UnifiedRouteResult, ...] = ()
    plan: BudgetPlan | None = None
    incomplete: bool = False
    incompleteReason: str | None = None
    message: str = ""


def _defaultDocumentRoute(
    request: UnifiedRequest,
    *,
    topK: int,
    session: Any = None,
    user: Any = None,
) -> Awaitable[list[KnowledgeEvidenceRead]]:
    """文档路默认实现：**复用既有** `searchProcurementDocuments`。

    ⚠️ 该函数内部过既有闸（密级 / 目录状态 / **P0-02 版本指针**）
    ⇒ 本服务**不重写**任何过滤。
    """

    async def _run() -> list[KnowledgeEvidenceRead]:
        from app.services.knowledge.document_search import searchProcurementDocuments

        return await searchProcurementDocuments(
            session,
            user,
            query=request.question,
            documentTypes=list(request.documentTypes) or None,
            entityKeys=list(request.entityKeys) or None,
            effectiveAt=request.effectiveAt,
            topK=topK,
        )

    return _run()


def _defaultOntologyRoute(
    request: UnifiedRequest,
    *,
    topK: int,
    session: Any = None,
    user: Any = None,
) -> Awaitable[list[KnowledgeEvidenceRead]]:
    """本体路默认实现：**复用既有** `KnowledgeFacade`（四路 + 一次 scope/发布面）。"""

    async def _run() -> list[KnowledgeEvidenceRead]:
        from app.domain.knowledge_schemas import KnowledgeQueryRequest
        from app.services.knowledge.facade import KnowledgeFacade

        facadeRequest = KnowledgeQueryRequest(
            domain="PROCUREMENT",
            question=request.question,
            topK=topK,
        )
        response = await KnowledgeFacade().query(
            facadeRequest, user=user, session=session
        )
        return list(response.evidence)

    return _run()


class UnifiedRetrievalService:
    """统一知识编排器（一次查询 = 一次编排）。"""

    def __init__(
        self,
        *,
        scopeResolver: ScopeResolver | None = None,
        documentRoute: RouteRunner | None = None,
        ontologyRoute: RouteRunner | None = None,
    ) -> None:
        """构造编排器。

        Args:
            scopeResolver: 权限口径解析器（默认真实现；单测注入假实现）。
            documentRoute: 文档路（默认真实现；单测注入替身）。
            ontologyRoute: 本体路（默认真实现；单测注入替身）。
        """
        from app.services.knowledge.permission import resolveKnowledgeScope

        self._scopeResolver: ScopeResolver = scopeResolver or resolveKnowledgeScope
        self._documentRoute: RouteRunner = documentRoute or _defaultDocumentRoute
        self._ontologyRoute: RouteRunner = ontologyRoute or _defaultOntologyRoute

    async def retrieve(
        self,
        request: UnifiedRequest,
        *,
        user: Any,
        session: Any = None,
    ) -> UnifiedResult:
        """编排一次统一知识查询。

        Args:
            request: 请求（口径冻结）。
            user: 当前调用方（身份**只从服务端取**）。
            session: 数据库会话（真实现要查库；替身实现可空）。

        Returns:
            `UnifiedResult`。
        """
        question = (request.question or "").strip()
        if not question:
            raise ValidationError("问题不得为空白")
        if request.topK < 1 or request.topK > MAX_UNIFIED_TOP_K:
            raise ValidationError(f"topK 必须在 1..{MAX_UNIFIED_TOP_K} 之间")

        scope = await self._scopeResolver(
            session,
            roles=getattr(user, "roles", ()) or (),
            departments=getattr(user, "departments", ()) or (),
        )
        plan = planExpansion(request.topK, budget=request.budget)
        if not scope.isDomainVisible(request.domain):
            # 域不可见 ⇒ **受限**（不是「无命中」）；对外话术与无命中相同
            # ⇒ 不泄露「这个域存在但你没权限」。
            logger.info("统一知识检索：域不可见（domain=%s）", request.domain)
            return UnifiedResult(
                status=UNIFIED_STATUS_DENIED,
                evidence=(),
                routeResults=(),
                plan=plan,
                incomplete=False,
                incompleteReason=None,
                message=UNIFIED_MESSAGE_NOT_VISIBLE,
            )
        narrowed = _narrowRequest(request, scope)
        if request.entityKeys and not narrowed.entityKeys:
            # 请求侧点名了业务对象，但**交集为空**（点名对象全部不可见）
            # ⇒ 结果必须为空。⚠️ **不许**回落成「不按对象过滤 = 全都给」
            #    （那等于把不可见对象的名下知识放出去 = 越权）。
            # 对外话术与「无命中」相同 ⇒ 不泄露「这些对象存在但你没权限」。
            logger.info(
                "统一知识检索：请求的业务对象在可见范围内无交集（requested=%d）",
                len(request.entityKeys),
            )
            return UnifiedResult(
                status=UNIFIED_STATUS_EMPTY,
                evidence=(),
                routeResults=(),
                plan=plan,
                incomplete=False,
                incompleteReason=None,
                message=UNIFIED_MESSAGE_NOT_VISIBLE,
            )

        candidates: list[FusionCandidate[KnowledgeEvidenceRead]] = []
        routeResults: list[UnifiedRouteResult] = []
        degraded = False
        for route, runner in (("document", self._documentRoute), ("ontology", self._ontologyRoute)):
            items, routeStatus, reason = await self._runRoute(runner, narrowed, plan, session, user)
            if routeStatus in (UNIFIED_STATUS_DEGRADED, UNIFIED_STATUS_DISABLED):
                degraded = True
            routeResults.append(
                UnifiedRouteResult(
                    route=route,
                    status=routeStatus,
                    itemCount=len(items),
                    degradedReason=reason,
                )
            )
            for rank, item in enumerate(items, start=1):
                # route = **哪条路召回的**（document / ontology）——
                # 与 item.channel（知识的通道 DOCUMENT/GRAPH）不是一回事；
                # 「同一知识被两路召回」时要保留的是**路**的集合。
                candidates.append(FusionCandidate(item, payload=item, rank=rank, route=route))

        fused = fuseEvidence(candidates, topK=request.topK)
        evidence = tuple(
            UnifiedEvidence(
                evidence=item.payload,
                ref=item.ref,
                channels=item.channels,
                fusedScore=item.fusedScore,
                bestRank=item.bestRank,
            )
            for item in fused
        )
        status, message, incomplete, incompleteReason = _summarize(
            evidence, routeResults, plan, degraded, scope
        )
        return UnifiedResult(
            status=status,
            evidence=evidence,
            routeResults=tuple(routeResults),
            plan=plan,
            incomplete=incomplete,
            incompleteReason=incompleteReason,
            message=message,
        )

    async def _runRoute(
        self,
        runner: RouteRunner,
        request: UnifiedRequest,
        plan: BudgetPlan,
        session: Any,
        user: Any,
    ) -> tuple[list[KnowledgeEvidenceRead], str, str | None]:
        """跑一路：**单路异常不许带崩整轮**（降级 + 原因）。"""
        try:
            items = await runner(request, topK=plan.fetchK, session=session, user=user)
        except Exception as exc:  # noqa: BLE001 —— 编排层兜底：单路失败不炸整轮
            logger.warning("统一知识检索：某路异常，本路降级：%s", exc, exc_info=True)
            return [], UNIFIED_STATUS_DEGRADED, str(exc) or "该路召回异常"
        if not items:
            return [], UNIFIED_STATUS_EMPTY, None
        return list(items), UNIFIED_STATUS_OK, None


def _narrowRequest(request: UnifiedRequest, scope: KnowledgeScope) -> UnifiedRequest:
    """请求侧收窄 ∩ 可见范围（**只能收窄，不能放宽**）。

    - 业务对象：请求要的 ∩ 可见的；
    - ⚠️ **交集为空 ⇒ 结果为空**（调用方 `retrieve` 负责短路成 EMPTY）：
      **不许**回落成「不按对象过滤 = 全都给」——那等于把不可见对象名下
      的知识放出去 = 越权。
    - 组织维度**不在本层收窄**：既有 `KnowledgeScope` 已把可见组织并入域可见性
      推导（`permission.resolveAllowedOrgCodes`）⇒ 此处再收一次会与既有口径打架。
    """
    requested = request.entityKeys
    if not requested:
        return request
    allowed = set(scope.entity_types)
    effective = tuple(key for key in requested if key.split(":", 1)[0].upper() in allowed)
    return UnifiedRequest(
        question=request.question,
        topK=request.topK,
        entityKeys=effective,
        documentTypes=request.documentTypes,
        effectiveAt=request.effectiveAt,
        budget=request.budget,
        domain=request.domain,
    )


def _summarize(
    evidence: tuple[UnifiedEvidence, ...],
    routeResults: list[UnifiedRouteResult],
    plan: BudgetPlan,
    degraded: bool,
    scope: KnowledgeScope,
) -> tuple[str, str, bool, str | None]:
    """状态 + 对外话术 + 不完整标记（**受限与无命中话术相同**）。"""
    incompleteReasons: list[str] = []
    if plan.budgetExhausted and plan.incompleteReason:
        incompleteReasons.append(plan.incompleteReason)
    degradedRoutes = [row.route for row in routeResults if row.status == UNIFIED_STATUS_DEGRADED]
    if degradedRoutes:
        incompleteReasons.append(f"部分知识来源降级（{','.join(degradedRoutes)}）")

    if not evidence:
        if degradedRoutes:
            return (
                UNIFIED_STATUS_DEGRADED,
                UNIFIED_MESSAGE_PARTIAL,
                True,
                "；".join(incompleteReasons),
            )
        return UNIFIED_STATUS_EMPTY, UNIFIED_MESSAGE_NOT_VISIBLE, False, None

    if degradedRoutes:
        return (
            UNIFIED_STATUS_PARTIAL,
            UNIFIED_MESSAGE_PARTIAL,
            True,
            "；".join(incompleteReasons),
        )
    if incompleteReasons:
        return (
            UNIFIED_STATUS_OK,
            UNIFIED_MESSAGE_PARTIAL,
            True,
            "；".join(incompleteReasons),
        )
    return UNIFIED_STATUS_OK, "", False, None


__all__ = [
    "MAX_UNIFIED_TOP_K",
    "UNIFIED_MESSAGE_NOT_VISIBLE",
    "UNIFIED_MESSAGE_PARTIAL",
    "UNIFIED_STATUS_DEGRADED",
    "UNIFIED_STATUS_DENIED",
    "UNIFIED_STATUS_DISABLED",
    "UNIFIED_STATUS_EMPTY",
    "UNIFIED_STATUS_OK",
    "UNIFIED_STATUS_PARTIAL",
    "UnifiedEvidence",
    "UnifiedRequest",
    "UnifiedResult",
    "UnifiedRetrievalService",
    "UnifiedRouteResult",
]
