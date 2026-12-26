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

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from app.domain.knowledge_schemas import (
    PROCUREMENT_DOMAIN_CODE,
    KnowledgeConflictRead,
    KnowledgeEvidenceRead,
)
from app.domain.exceptions import KnowledgeScopeError, ValidationError
from app.services.knowledge.budget import (
    MAX_EXPANSION_ROUNDS,
    BudgetPlan,
    planExpansion,
)
from app.services.knowledge.conflicts import detectConflicts
from app.services.knowledge.fusion import (
    FusionCandidate,
    FusedEvidence,
    fuseEvidence,
    stableKey,
)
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
#: **超时**（V1.3 A01）：与「无命中」「降级」**分开**——
#: 「查不动」不是「查不到」，混在一起会把故障读成「没有这条知识」。
UNIFIED_STATUS_TIMEOUT = "TIMEOUT"

#: 对外的「查不到」话术（**受限与无命中共用** ⇒ 不泄露对象存在性）。
UNIFIED_MESSAGE_NOT_VISIBLE = "未找到与该问题相关的可见知识"
#: 对外的「部分降级」话术。
UNIFIED_MESSAGE_PARTIAL = "部分知识来源不可用，结果可能不完整"
#: 对外的「存在口径冲突」话术（**不代选**，只提示人工核对）。
UNIFIED_MESSAGE_CONFLICT = "存在口径冲突，系统不代选，请人工核对来源"

#: topK 上限（对齐既有 `MAX_TOP_K=50`）。
MAX_UNIFIED_TOP_K = 50

#: 单路召回超时（秒）。超时 ⇒ 该路状态 `TIMEOUT`。
#: ⚠️ 软超时：向量检索里的 Milvus 调用是**同步阻塞**的 ⇒ 只能在调用返回后
#: 才观察到超时（不能中断阻塞调用）⇒ 超时口径是「这一路慢到不该再等」，
#: 不是「精确掐点」。取值走环境变量，生产可调。
DEFAULT_ROUTE_TIMEOUT_SECONDS = 30.0
#: 超时的环境变量名。
ROUTE_TIMEOUT_ENV = "UNIFIED_ROUTE_TIMEOUT_SECONDS"

#: 参与编排的路（默认两路；入口可只取文档路）。
DEFAULT_ROUTES: tuple[str, ...] = ("document", "ontology")

#: 路由签名（注入点 ⇒ 单测不需要库/向量库）。
RouteRunner = Callable[..., Awaitable[list[KnowledgeEvidenceRead]]]
ScopeResolver = Callable[..., Awaitable[KnowledgeScope]]


def _routeTimeoutFromEnv() -> float:
    """单路超时（环境变量可调；非法值 ⇒ 缺省）。"""
    raw = os.environ.get(ROUTE_TIMEOUT_ENV, "").strip()
    if not raw:
        return DEFAULT_ROUTE_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        logger.warning("统一知识检索：%s 非法（%s）⇒ 用缺省值", ROUTE_TIMEOUT_ENV, raw)
        return DEFAULT_ROUTE_TIMEOUT_SECONDS
    return value if value > 0 else DEFAULT_ROUTE_TIMEOUT_SECONDS


@dataclass(frozen=True, slots=True)
class UnifiedRequest:
    """统一知识查询请求（**口径冻结**的入参）。

    Attributes:
        question: 用户问题（原文）。
        topK: 期望条数（1..50）。
        entityKeys: 请求侧收窄的业务对象（``"TYPE:KEY"``）。
        documentTypes: 请求侧收窄的文档类型。
        effectiveAt: 生效期基准（请求侧收窄）。
        validityAt: 请求业务时点（V1.5.2 INT-01；关联有效期判定）；``None`` ⇒
            不启用关联有效期过滤（旧行为）。
        budget: 取数**上限**（`None` ⇒ 缺省 ``topK × 5``；显式更大 ⇒ 留扩召余地）。
        domain: 请求的域（**跨域通用抓手**；不在可见域集合内 ⇒ 受限）。
        forSql: **答案阶段**（False）还是 **计划/SQL 阶段**（True）。
            ⚠️ V1.3 A01：两个阶段的口径注入是**独立灰度**的 ⇒ 请求里必须
            **分别标明**，否则编排层无法区分「注入到答案」与「注入到 SQL 生成」。
    """

    question: str
    topK: int = 5
    entityKeys: tuple[str, ...] = ()
    documentTypes: tuple[str, ...] = ()
    effectiveAt: date | None = None
    validityAt: datetime | None = None
    budget: int | None = None
    domain: str = PROCUREMENT_DOMAIN_CODE
    forSql: bool = False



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
        incomplete: 结果是否**不完整**（预算耗尽 / 有路降级 / 超时 / 扩召无进展）。
        incompleteReason: 不完整原因（可空）。
        message: 对外话术（**受限与无命中相同** ⇒ 不泄露存在性）。
        conflicts: 口径冲突（同对象多路给出不同内容）—— **不代选**，原样透出。
        noProgress: 扩召**无进展**（候选重复）⇒ 已停止。
        domainVisible: 域可见性是否**可判定**（`False` ⇒ 用户不在域主组织
            ⇒ 域级授权口径**未生效**，文档路按既有密级闸放行）。
    """

    status: str
    evidence: tuple[UnifiedEvidence, ...] = ()
    routeResults: tuple[UnifiedRouteResult, ...] = ()
    plan: BudgetPlan | None = None
    incomplete: bool = False
    incompleteReason: str | None = None
    message: str = ""
    conflicts: tuple[KnowledgeConflictRead, ...] = ()
    noProgress: bool = False
    domainVisible: bool = True


def _defaultDocumentRoute(
    request: UnifiedRequest,
    *,
    topK: int,
    session: Any = None,
    user: Any = None,
    searchFn: Any = None,
) -> Awaitable[list[KnowledgeEvidenceRead]]:
    """文档路默认实现：**复用既有** `searchProcurementDocuments`。

    ⚠️ 该函数内部过既有闸（密级 / 目录状态 / **P0-02 版本指针**）
    ⇒ 本服务**不重写**任何过滤。

    ``searchFn``：注入点（单测替身 / 入口自带实现）；缺省用真实现。
    """
    from app.services.knowledge.document_search import searchProcurementDocuments

    search = searchFn if searchFn is not None else searchProcurementDocuments

    async def _run() -> list[KnowledgeEvidenceRead]:
        kwargs: dict[str, Any] = {}
        if request.validityAt is not None:
            kwargs["validityAt"] = request.validityAt
        return await search(
            session,
            user,
            query=request.question,
            documentTypes=list(request.documentTypes) or None,
            entityKeys=list(request.entityKeys) or None,
            effectiveAt=request.effectiveAt,
            topK=topK,
            **kwargs,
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


def _documentRouteWith(searchFn: Any) -> RouteRunner:
    """把「自带检索实现」包成文档路（**注入点**：入口/单测可自带替身）。"""

    async def _run(
        request: UnifiedRequest,
        *,
        topK: int,
        session: Any = None,
        user: Any = None,
    ) -> list[KnowledgeEvidenceRead]:
        return await _defaultDocumentRoute(
            request, topK=topK, session=session, user=user, searchFn=searchFn
        )

    return _run




def _assemble(
    candidates: list[FusionCandidate[KnowledgeEvidenceRead]],
    routeResults: list[UnifiedRouteResult],
    plan: BudgetPlan,
    *,
    topK: int,
    degraded: bool,
    noProgress: bool,
    domainVisible: bool,
) -> UnifiedResult:
    """候选 ⇒ 融合 ⇒ 冲突检测 ⇒ 状态/不完整标记 ⇒ 最终结果。"""
    fused = fuseEvidence(candidates, topK=topK)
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
    conflicts = detectConflicts([item.evidence for item in evidence])
    status, message, incomplete, incompleteReason = _summarize(
        evidence, routeResults, plan, degraded, conflicts, noProgress
    )
    return UnifiedResult(
        status=status,
        evidence=evidence,
        routeResults=tuple(routeResults),
        plan=plan,
        incomplete=incomplete,
        incompleteReason=incompleteReason,
        message=message,
        conflicts=conflicts,
        noProgress=noProgress,
        domainVisible=domainVisible,
    )


def _validateRequest(request: UnifiedRequest) -> None:
    """请求校验（空问句 / topK 越界 ⇒ 拒绝，不查库不召回）。"""
    question = (request.question or "").strip()
    if not question:
        raise ValidationError("问题不得为空白")
    if request.topK < 1 or request.topK > MAX_UNIFIED_TOP_K:
        raise ValidationError(f"topK 必须在 1..{MAX_UNIFIED_TOP_K} 之间")


def _emptyResult(plan: BudgetPlan, domainVisible: bool) -> UnifiedResult:
    """收窄交集为空 ⇒ 空结果（**对外话术与「受限」相同** ⇒ 不泄露存在性）。"""
    return UnifiedResult(
        status=UNIFIED_STATUS_EMPTY,
        evidence=(),
        routeResults=(),
        plan=plan,
        incomplete=False,
        incompleteReason=None,
        message=UNIFIED_MESSAGE_NOT_VISIBLE,
        domainVisible=domainVisible,
    )


def _deniedResult(plan: BudgetPlan) -> UnifiedResult:
    """整轮受限（纯域级查询 + 域不可见）。"""
    return UnifiedResult(
        status=UNIFIED_STATUS_DENIED,
        evidence=(),
        routeResults=(),
        plan=plan,
        incomplete=False,
        incompleteReason=None,
        message=UNIFIED_MESSAGE_NOT_VISIBLE,
        domainVisible=False,
    )


class UnifiedRetrievalService:
    """统一知识编排器（一次查询 = 一次编排）。"""

    def __init__(
        self,
        *,
        scopeResolver: ScopeResolver | None = None,
        documentRoute: RouteRunner | None = None,
        ontologyRoute: RouteRunner | None = None,
        routes: tuple[str, ...] | None = None,
        routeTimeoutSeconds: float | None = None,
        documentSearchFn: Any = None,
    ) -> None:
        """构造编排器。

        Args:
            scopeResolver: 权限口径解析器（默认真实现；单测注入假实现）。
            documentRoute: 文档路（默认真实现；单测注入替身）。
            ontologyRoute: 本体路（默认真实现；单测注入替身）。
            routes: 参与编排的路（缺省两路都跑；入口可只取文档路）。
            routeTimeoutSeconds: 单路超时（缺省读环境变量）。
            documentSearchFn: 文档检索实现（注入点；缺省用真实现）。
        """
        from app.services.knowledge.permission import resolveKnowledgeScope

        self._scopeResolver: ScopeResolver = scopeResolver or resolveKnowledgeScope
        if documentSearchFn is not None:
            self._documentRoute: RouteRunner = _documentRouteWith(documentSearchFn)
        else:
            self._documentRoute = documentRoute or _defaultDocumentRoute
        self._ontologyRoute: RouteRunner = ontologyRoute or _defaultOntologyRoute
        self._routes: tuple[str, ...] = tuple(routes) if routes is not None else DEFAULT_ROUTES
        self._routeTimeoutSeconds: float = (
            routeTimeoutSeconds if routeTimeoutSeconds is not None else _routeTimeoutFromEnv()
        )

    def _runnerFor(self, route: str) -> RouteRunner | None:
        """取某一路的执行器（未知路 ⇒ `None` ⇒ 记「未启用」）。"""
        if route == "document":
            return self._documentRoute
        if route == "ontology":
            return self._ontologyRoute
        return None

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

        Raises:
            KnowledgeScopeError: 权限口径解析失败 ⇒ 调用方必须 **fail-closed**
                （**不许**回落旧口径：那等于跳过域级授权 = fail-open）。
        """
        _validateRequest(request)
        scope = await self._resolveScope(session, user)
        plan = planExpansion(request.topK, budget=request.budget)
        domainVisible = scope.isDomainVisible(request.domain)
        if not domainVisible:
            # ⚠️ V1.3 A01 HIGH-2：**域闸只作用于本体路**。
            # 文档路的授权是**文档级密级闸**（`document_clearance`）——与旧路径同口径。
            # 早先的实现在这里直接 DENIED ⇒ 普通用户（非域主组织成员）**整体返空**
            # ⇒ 违反「旁路只改取多少、怎么排，不改能看什么」的自述纪律。
            logger.info(
                "统一知识检索：域可见性不可判定（domain=%s）⇒ 仅文档路按既有密级闸放行",
                request.domain,
            )
        narrowed = _narrowRequest(request, scope) if domainVisible else request
        if domainVisible and request.entityKeys and not narrowed.entityKeys:
            # 请求侧点名了业务对象，但**交集为空**（点名对象全部不可见）
            # ⇒ 结果必须为空。⚠️ **不许**回落成「不按对象过滤 = 全都给」
            #    （那等于把不可见对象的名下知识放出去 = 越权）。
            logger.info(
                "统一知识检索：请求的业务对象在可见范围内无交集（requested=%d）",
                len(request.entityKeys),
            )
            return _emptyResult(plan, domainVisible)
        if not domainVisible and "document" not in self._routes:
            # 纯域级查询（只有本体路）且域不可见 ⇒ **整轮受限**（无文档路可回落）。
            logger.info("统一知识检索：域不可见（domain=%s）", request.domain)
            return _deniedResult(plan)

        candidates, routeResults, degraded, noProgress = await self._runRoutes(
            narrowed, plan, session, user, domainVisible=domainVisible
        )
        return _assemble(
            candidates,
            routeResults,
            plan,
            topK=request.topK,
            degraded=degraded,
            noProgress=noProgress,
            domainVisible=domainVisible,
        )

    async def _runRoutes(
        self,
        request: UnifiedRequest,
        plan: BudgetPlan,
        session: Any,
        user: Any,
        *,
        domainVisible: bool,
    ) -> tuple[
        list[FusionCandidate[KnowledgeEvidenceRead]],
        list[UnifiedRouteResult],
        bool,
        bool,
    ]:
        """跑参与编排的各路 ⇒ (候选, 每路状态, 是否有降级, 是否无进展)。"""
        candidates: list[FusionCandidate[KnowledgeEvidenceRead]] = []
        routeResults: list[UnifiedRouteResult] = []
        degraded = False
        noProgress = False
        for route in self._routes:
            runner = self._runnerFor(route)
            if runner is None:
                routeResults.append(
                    UnifiedRouteResult(
                        route=route,
                        status=UNIFIED_STATUS_DISABLED,
                        itemCount=0,
                        degradedReason="该路未启用",
                    )
                )
                continue
            if route == "ontology" and not domainVisible:
                # 域不可见 ⇒ 本体路（语义发布面按域组织）**不参与**。
                routeResults.append(
                    UnifiedRouteResult(
                        route=route,
                        status=UNIFIED_STATUS_DENIED,
                        itemCount=0,
                        degradedReason="域不可见（本体路按域组织）",
                    )
                )
                degraded = True
                continue
            items, routeStatus, reason, routeNoProgress = await self._runRoute(
                runner, request, plan, session, user
            )
            if routeStatus in (UNIFIED_STATUS_DEGRADED, UNIFIED_STATUS_DISABLED):
                degraded = True
            if routeNoProgress:
                noProgress = True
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
        return candidates, routeResults, degraded, noProgress

    async def _resolveScope(self, session: Any, user: Any) -> KnowledgeScope:
        """推导权限口径；**解析失败 ⇒ 抛 `KnowledgeScopeError`**（fail-closed）。

        ⚠️ 不许在这里吞掉异常：吞掉后调用方会以为「口径已解析」⇒ 可能回落旧口径
        ⇒ **跳过域级授权**（fail-open）。
        """
        try:
            return await self._scopeResolver(
                session,
                roles=getattr(user, "roles", ()) or (),
                departments=getattr(user, "departments", ()) or (),
            )
        except Exception as exc:  # noqa: BLE001 —— 统一转成 fail-closed 语义
            logger.warning("统一知识检索：权限口径解析失败：%s", exc, exc_info=True)
            raise KnowledgeScopeError(f"权限口径解析失败：{exc}") from exc

    async def _runRoute(
        self,
        runner: RouteRunner,
        request: UnifiedRequest,
        plan: BudgetPlan,
        session: Any,
        user: Any,
    ) -> tuple[list[KnowledgeEvidenceRead], str, str | None, bool]:
        """跑一路：**单路异常不许带崩整轮**（降级 + 原因）。

        返回 `(证据, 状态, 降级原因, 是否无进展)`。
        """
        try:
            items = await self._fetchPage(runner, request, plan.fetchK, session, user)
        except TimeoutError:
            logger.warning("统一知识检索：某路超时（%.1fs）", self._routeTimeoutSeconds)
            return [], UNIFIED_STATUS_TIMEOUT, "该路召回超时", False
        except Exception as exc:  # noqa: BLE001 —— 编排层兜底：单路失败不炸整轮
            logger.warning("统一知识检索：某路异常，本路降级：%s", exc, exc_info=True)
            return [], UNIFIED_STATUS_DEGRADED, str(exc) or "该路召回异常", False
        return await self._expandLoop(runner, request, plan, session, user, items)

    async def _fetchPage(
        self,
        runner: RouteRunner,
        request: UnifiedRequest,
        window: int,
        session: Any,
        user: Any,
    ) -> list[KnowledgeEvidenceRead]:
        """取一页（**软超时**）。

        ⚠️ **软超时的真实边界**（V1.3 A01 review M4）：`asyncio.wait_for` 只能中断
        **会 await** 的路；真实 Milvus 调用是**同步阻塞**的（`rag_service` 在 async def
        内直接调 Milvus）⇒ 超时只能在它**返回之后**才被观察到
        ⇒ 口径是「这一路慢到不该再等」，**不是**精确掐点、**也拦不住**阻塞调用。
        """
        return list(
            await asyncio.wait_for(
                runner(request, topK=window, session=session, user=user),
                timeout=self._routeTimeoutSeconds,
            )
            or ()
        )

    async def _expandLoop(
        self,
        runner: RouteRunner,
        request: UnifiedRequest,
        plan: BudgetPlan,
        session: Any,
        user: Any,
        firstPage: list[KnowledgeEvidenceRead],
    ) -> tuple[list[KnowledgeEvidenceRead], str, str | None, bool]:
        """扩召循环（**窗口翻倍 / 预算封顶 / 无进展停止**）。

        扩召纪律（V1.3 A01）：
        - 只在「交付条数不足」且「上一窗口**被填满**」（库里还有更多候选）
          且「预算还有余地」时才扩召 —— 否则一次召回就够（不浪费取数）；
        - **无进展停止**：一轮扩召**没有带来任何新候选**（候选重复）⇒ 立即停止
          并标记「结果可能不完整」（不许无限翻页，也不许静默当作"就这些"）。
        """
        collected: list[KnowledgeEvidenceRead] = []
        seen: set[str] = set()
        window = plan.fetchK
        items = list(firstPage)
        reason: str | None = None
        noProgress = False
        rounds = 0
        while True:
            rounds += 1
            newItems = _newItems(items, seen)
            collected.extend(newItems)
            if rounds > 1 and not newItems:
                noProgress = True
                reason = "扩召无进展（候选重复）⇒ 结果可能不完整"
                break
            if len(collected) >= plan.topK:
                break  # 已够交付
            if len(items) < window:
                break  # 窗口没被填满 ⇒ 召回侧已取尽（先取后滤的固有形态）
            if window >= plan.budget or rounds >= MAX_EXPANSION_ROUNDS:
                reason = f"扩召到预算上限（窗口={window}）仍不足 ⇒ 结果可能不完整"
                break
            window = min(window * 2, plan.budget)
            try:
                items = await self._fetchPage(runner, request, window, session, user)
            except TimeoutError:
                # 扩召超时：已取到的证据**照常交付**，但状态标 TIMEOUT（可区分）
                logger.warning("统一知识检索：扩召超时（%.1fs）", self._routeTimeoutSeconds)
                return collected, UNIFIED_STATUS_TIMEOUT, "扩召超时", noProgress
            except Exception as exc:  # noqa: BLE001 —— 扩召失败不影响已取到的
                logger.warning("统一知识检索：扩召失败，本路降级：%s", exc, exc_info=True)
                return collected, UNIFIED_STATUS_DEGRADED, str(exc) or "扩召异常", noProgress
        if not collected:
            return [], UNIFIED_STATUS_EMPTY, None, False
        return collected, UNIFIED_STATUS_OK, reason, noProgress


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
        validityAt=request.validityAt,
        budget=request.budget,
        domain=request.domain,
        forSql=request.forSql,
    )


def _newItems(items: list[Any], seen: set[str]) -> list[KnowledgeEvidenceRead]:
    """本页里**没见过的**候选（按稳定键去重；已见过的并入 `seen`）。"""
    fresh: list[KnowledgeEvidenceRead] = []
    for item in items:
        key = stableKey(item)
        if key in seen:
            continue
        seen.add(key)
        fresh.append(item)
    return fresh


def _incompleteReasons(
    routeResults: list[UnifiedRouteResult],
    plan: BudgetPlan,
    noProgress: bool,
) -> list[str]:
    """「结果可能不完整」的**全部原因**（预算 / 降级 / 超时 / 无进展）。"""
    reasons: list[str] = []
    if plan.budgetExhausted and plan.incompleteReason:
        reasons.append(plan.incompleteReason)
    degradedRoutes = [row.route for row in routeResults if row.status == UNIFIED_STATUS_DEGRADED]
    if degradedRoutes:
        reasons.append(f"部分知识来源降级（{','.join(degradedRoutes)}）")
    timeoutRoutes = [row.route for row in routeResults if row.status == UNIFIED_STATUS_TIMEOUT]
    if timeoutRoutes:
        reasons.append(f"部分知识来源超时（{','.join(timeoutRoutes)}）")
    if noProgress:
        reasons.append("扩召无进展（候选重复）⇒ 结果可能不完整")
    return reasons


def _statusFromRoutes(routeResults: list[UnifiedRouteResult]) -> tuple[str, bool]:
    """每路状态 ⇒ (是否有降级路, 是否有超时路)。"""
    degraded = any(row.status == UNIFIED_STATUS_DEGRADED for row in routeResults)
    timedOut = any(row.status == UNIFIED_STATUS_TIMEOUT for row in routeResults)
    return degraded, timedOut


def _summarize(
    evidence: tuple[UnifiedEvidence, ...],
    routeResults: list[UnifiedRouteResult],
    plan: BudgetPlan,
    degraded: bool,
    conflicts: tuple[KnowledgeConflictRead, ...],
    noProgress: bool,
) -> tuple[str, str, bool, str | None]:
    """状态 + 对外话术 + 不完整标记（**受限与无命中话术相同**）。

    ⚠️ V1.3 A01：**超时 / 降级 / 无命中 / 拒绝 / 预算耗尽**必须**可区分**
    （调用方要能说清「查不动」与「查不到」的区别），但**对外话术**里
    「受限」与「无命中」仍然相同 ⇒ 不泄露对象存在性。
    """
    reasons = _incompleteReasons(routeResults, plan, noProgress)
    degradedRoutes = [row.route for row in routeResults if row.status == UNIFIED_STATUS_DEGRADED]
    timeoutRoutes = [row.route for row in routeResults if row.status == UNIFIED_STATUS_TIMEOUT]
    reasonText = "；".join(reasons)

    if not evidence:
        if timeoutRoutes:
            return UNIFIED_STATUS_TIMEOUT, UNIFIED_MESSAGE_PARTIAL, True, reasonText
        if degradedRoutes:
            return UNIFIED_STATUS_DEGRADED, UNIFIED_MESSAGE_PARTIAL, True, reasonText
        if reasons:
            # 预算封顶 / 扩召无进展 ⇒ **零命中也可能是被压出来的**
            # ⇒ 显式标记不完整（不许读成「库里就没有」）。
            return UNIFIED_STATUS_EMPTY, UNIFIED_MESSAGE_PARTIAL, True, reasonText
        return UNIFIED_STATUS_EMPTY, UNIFIED_MESSAGE_NOT_VISIBLE, False, None

    if degradedRoutes or timeoutRoutes:
        return UNIFIED_STATUS_PARTIAL, UNIFIED_MESSAGE_PARTIAL, True, reasonText
    if reasons:
        return UNIFIED_STATUS_OK, UNIFIED_MESSAGE_PARTIAL, True, reasonText
    if conflicts:
        # 冲突**保留**（不代选）⇒ 明确返回局限。
        return UNIFIED_STATUS_OK, UNIFIED_MESSAGE_CONFLICT, False, None
    return UNIFIED_STATUS_OK, "", False, None


__all__ = [
    "DEFAULT_ROUTE_TIMEOUT_SECONDS",
    "MAX_EXPANSION_ROUNDS",
    "MAX_UNIFIED_TOP_K",
    "UNIFIED_MESSAGE_CONFLICT",
    "UNIFIED_MESSAGE_NOT_VISIBLE",
    "UNIFIED_MESSAGE_PARTIAL",
    "UNIFIED_STATUS_DEGRADED",
    "UNIFIED_STATUS_DENIED",
    "UNIFIED_STATUS_DISABLED",
    "UNIFIED_STATUS_EMPTY",
    "UNIFIED_STATUS_OK",
    "UNIFIED_STATUS_PARTIAL",
    "UNIFIED_STATUS_TIMEOUT",
    "UnifiedEvidence",
    "UnifiedRequest",
    "UnifiedResult",
    "UnifiedRetrievalService",
    "UnifiedRouteResult",
]
