"""V1.3 A01 · P1-02：三个入口（Chat / Agent / API）接**统一知识检索**的入口级旁路。

这个模块做什么
--------------
批次 2（`Harness/changes/2026-12-15-p1-02-batch2/`）交付了**统一编排层**
（`services/knowledge/unified_retrieval.py`），但**没有接线**（其 `tasks.md` 的
登记项 U1：「三条入口的接线迁移」）。本模块就是那条接线。

为什么要有「入口级旁路」而不是直接改调用方
------------------------------------------
1. **默认关 ⇒ 旧行为逐字不变**：旁路关时，入口走的是**原来那条**检索调用
   （`searchProcurementDocuments`），连参数形态都不变 ⇒ 灰度风险为零；
2. **逐入口回退**：回退演练 = 逐个关掉入口的旁路开关 ⇒ 立刻回到旧路径，
   不需要回滚代码；
3. **禁止全局打开**：`ENABLE_KNOWLEDGE_FACADE` **本包不动**（保持默认关）
   ⇒ 统一编排只在本模块的**入口级开关**打开时生效，绝不随 Facade 全局打开。

三条纪律
--------
1. **旁路只改「取多少、怎么排」，不改「能看什么」**：过滤仍在既有闸里
   （密级闸 / 目录状态闸 / **P0-02 有效版本指针**闸）⇒ 扩召不扩大权限；
2. **编排层异常 ⇒ 回落旧路径**：统一编排是**增强项**，它挂了不许把问答打挂
   ⇒ 回落到旧检索（并记降级原因），既有行为优先；
3. **状态可区分**：超时 / 零命中 / 预算耗尽 / 拒绝**四者分开**（见 `outcome`），
   但**对外话术**里「受限」与「无命中」仍然相同 ⇒ 不泄露对象存在性。
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.domain.exceptions import KnowledgeScopeError
from app.domain.knowledge_schemas import KnowledgeConflictRead, KnowledgeEvidenceRead
from app.services.knowledge.budget import BudgetPlan
from app.services.knowledge.unified_retrieval import (
    UNIFIED_STATUS_DEGRADED,
    UNIFIED_STATUS_DENIED,
    UNIFIED_STATUS_EMPTY,
    UNIFIED_STATUS_OK,
    UNIFIED_STATUS_TIMEOUT,
    UnifiedRequest,
    UnifiedResult,
    UnifiedRetrievalService,
)
from app.services.knowledge.validity_time import parseValidityAt

logger = logging.getLogger(__name__)

# --- 入口标识 ---------------------------------------------------------------

#: Chat（答案阶段 / 计划阶段）。
ENTRY_CHAT = "chat"
#: Agent 工具（制度合规 / 制度检索 / 合同检索）。
ENTRY_AGENT = "agent"
#: API（采购文档检索）。
ENTRY_API = "api"

#: 入口 → 旁路开关的环境变量名（**全部默认关**）。
ENTRY_FLAGS: dict[str, str] = {
    ENTRY_CHAT: "CHAT_DOC_CONTEXT_UNIFIED",
    ENTRY_AGENT: "AGENT_PROCUREMENT_UNIFIED",
    ENTRY_API: "PROCUREMENT_DOCUMENTS_UNIFIED",
}

#: 白名单环境变量（逗号分隔的用户名/工号）——非空 ⇒ **只有名单内**的用户
#: 走新路径（灰度到人，而不是灰度到全量）。
WHITELIST_ENV = "UNIFIED_RETRIEVAL_USER_WHITELIST"

#: 本体路（语义发布面）是否参与统一编排（**默认关**）。
#: ⚠️ 为什么默认关：本体路会带**发布版本口径**与图谱/指标/SQL 结果，
#: 注入到答案/工具输出里是**语义级变更**（不只是「多取几条」）⇒ 必须显式打开。
ONTOLOGY_ROUTE_ENV = "UNIFIED_RETRIEVAL_ONTOLOGY"

#: 各入口的交付条数上限（**对齐既有上限**，统一编排不许放大）。
ENTRY_TOP_K_CAPS: dict[str, int] = {
    ENTRY_CHAT: 3,  # = chat_document_context.MAX_DOCUMENTS
    ENTRY_AGENT: 20,  # = agent_tools_procurement 既有 min(limit, 20)
    ENTRY_API: 20,  # = procurement_knowledge_documents 请求模型 topK ≤ 20
}

# --- 路径与结果口径 ----------------------------------------------------------

#: 走了**统一编排**。
PATH_UNIFIED = "unified"
#: 走了**旧路径**（旁路关，或编排层异常回落）。
PATH_LEGACY = "legacy"

#: 命中且完整。
OUTCOME_OK = "OK"
#: 查了，没查到。
OUTCOME_EMPTY = "EMPTY"
#: 无权访问（**对外话术与「无命中」相同**）。
OUTCOME_DENIED = "DENIED"
#: 召回超时（**不是「查不到」**）。
OUTCOME_TIMEOUT = "TIMEOUT"
#: 全部路降级。
OUTCOME_DEGRADED = "DEGRADED"
#: 部分路降级/超时。
OUTCOME_PARTIAL = "PARTIAL"
#: 取到结果但**预算封顶** ⇒ 可能不完整。
OUTCOME_BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
#: 旧路径（未接统一编排）—— 不参与统一状态判定。
OUTCOME_LEGACY = "LEGACY"

# --- 对外（用户可见）状态词表 ------------------------------------------------

#: 对外状态：**有结果**。
PUBLIC_STATUS_OK = "OK"
#: 对外状态：**看不到**（**「无命中」与「无权」共用此词** ⇒ 不泄露对象存在性）。
PUBLIC_STATUS_NOT_VISIBLE = "NOT_VISIBLE"
#: 对外状态：**结果可能不完整**（超时 / 降级 / 预算封顶 / 扩召无进展）。
PUBLIC_STATUS_INCOMPLETE = "INCOMPLETE"


def publicStatusOf(retrieval: EntryRetrieval) -> str:
    """入口结果 ⇒ **对外**状态词（三个词，**不泄露对象存在性**）。

    为什么单独有一层：内部 `outcome` 要能区分「无权（DENIED）」与
    「无命中（EMPTY）」（运维与编排需要），但**对外必须同词** ——
    否则「存在但你没权限」就变成了可探测的信号。

    口径（与 `entry_adapter` 的状态机一致）：

    | 内部 `outcome` | 对外状态 | 理由 |
    |---|---|---|
    | `OK` | `OK` | 命中且完整 |
    | `EMPTY` | `NOT_VISIBLE` | 查了，没查到 |
    | `DENIED` | `NOT_VISIBLE` | **与 EMPTY 同词** ⇒ 不泄露存在性 |
    | `TIMEOUT` / `DEGRADED` / `PARTIAL` / `BUDGET_EXHAUSTED` | `INCOMPLETE` | 「查不动」≠「查不到」 |
    | `LEGACY` | `OK` / `NOT_VISIBLE` | 旧路径没有状态口径 ⇒ 按有无证据判 |

    ⚠️ `incomplete=True` **优先**于一切：预算封顶 / 扩召无进展也会让结果
    变成「可能不完整」⇒ 对外必须说「不完整」，不许读成「就这些」。

    Args:
        retrieval: 一次入口检索的结果。

    Returns:
        `OK` / `NOT_VISIBLE` / `INCOMPLETE` 三者之一。
    """
    if retrieval.incomplete:
        return PUBLIC_STATUS_INCOMPLETE
    if retrieval.outcome in (OUTCOME_EMPTY, OUTCOME_DENIED):
        return PUBLIC_STATUS_NOT_VISIBLE
    if retrieval.evidence:
        return PUBLIC_STATUS_OK
    return PUBLIC_STATUS_NOT_VISIBLE


@dataclass(frozen=True, slots=True)
class EntryRetrieval:
    """一次入口检索的结果（**入口无关**的形态）。

    Attributes:
        path: 实际走的路径（`unified` / `legacy`）。
        outcome: 统一结果口径（超时/零命中/预算耗尽/拒绝**可区分**）。
        evidence: 交付的证据（已按融合序；旧路径时是原顺序）。
        incomplete: 结果是否可能不完整。
        incompleteReason: 不完整原因（可空）。
        message: 对外话术（**受限与无命中相同** ⇒ 不泄露存在性）。
        plan: 取数预算计划（统一路径才有）。
        result: 统一编排的原始结果（统一路径才有）。
        degradedReason: 降级原因（回落旧路径 / 编排层异常 / 域闸不可判定时有值）。
        conflicts: 口径冲突（C06）—— **保留、不代选**（V1.3 A01 review M2：
            冲突若在适配层被丢弃，「明确返回局限」就丢了）。
    """

    path: str
    outcome: str
    evidence: tuple[KnowledgeEvidenceRead, ...] = ()
    incomplete: bool = False
    incompleteReason: str | None = None
    message: str = ""
    plan: BudgetPlan | None = None
    result: UnifiedResult | None = None
    degradedReason: str | None = None
    conflicts: tuple[KnowledgeConflictRead, ...] = ()

    @property
    def refs(self) -> tuple[str, ...]:
        """交付的证据引用（顺序即排名；供对照与召回率计算）。"""
        return tuple(str(getattr(item, "ref", "") or "") for item in self.evidence)


def _flagOn(name: str) -> bool:
    """开关取值（与 `chat_document_context._flagOn` 同口径）。"""
    return os.environ.get(name, "0").strip().lower() in {"1", "true", "yes"}


def _whitelist() -> frozenset[str]:
    """用户白名单（小写集合；空 ⇒ 不限）。"""
    raw = os.environ.get(WHITELIST_ENV, "").strip()
    if not raw:
        return frozenset()
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


#: 用户可识别键的属性名。
#: ⚠️ **`userId` 必须在列表里**（V1.3 A01 review HIGH-1）：真实身份类型
#: `CurrentUser`（`app/dependencies.py`）的**用户名就在 `userId`**
#: （JWT 路径 `userId=user.username`）⇒ 白名单只认 `username` 的话
#: **永远匹配不到** ⇒ 「灰度到人」是假的，运维下一步就会清空白名单 = 全量开启。
_USER_KEY_ATTRS: tuple[str, ...] = (
    "userId",
    "username",
    "userName",
    "user_name",
    "code",
    "employeeCode",
    "name",
)


def _userKeys(user: Any) -> frozenset[str]:
    """候选用户的可识别键（用户名 / 工号 / 姓名……小写）。"""
    if user is None:
        return frozenset()
    keys: set[str] = set()
    for attr in _USER_KEY_ATTRS:
        value = getattr(user, attr, None)
        if isinstance(value, str) and value.strip():
            keys.add(value.strip().lower())
    return frozenset(keys)


def unifiedEntryEnabled(entry: str, user: Any = None) -> bool:
    """该入口**当前是否**走统一编排（入口开关 + 白名单）。

    Args:
        entry: 入口标识（`chat` / `agent` / `api`）。
        user: 当前调用方（白名单判定用；**身份只从服务端取**）。

    Returns:
        `True` ⇒ 走统一编排；`False` ⇒ 走旧路径。
    """
    flagName = ENTRY_FLAGS.get(entry)
    if flagName is None:
        return False
    if not _flagOn(flagName):
        return False
    allowed = _whitelist()
    if not allowed:
        return True
    return bool(_userKeys(user) & allowed)


def ontologyRouteEnabled() -> bool:
    """本体路（语义发布面）是否参与统一编排（**默认关**）。"""
    return _flagOn(ONTOLOGY_ROUTE_ENV)


def _routesFor(
    *,
    documentTypes: tuple[str, ...] = (),
    entityKeys: tuple[str, ...] = (),
    effectiveAt: date | None = None,
    validityAt: datetime | None = None,
) -> tuple[str, ...]:
    """本次参与编排的**路**（M1：文档侧收窄 ⇒ 本体路不参与）。

    为什么：本体路（语义注册表 / 发布面）**无法消费文档侧收窄**
    （`documentTypes` / `entityKeys` / `effectiveAt` / `validityAt` 在 Facade
    请求里没有对应字段）⇒ 若让它参与，**合同类型限制与对象收窄在本体路上就失效了**
    （合同工具可能混进非 CONTRACT 的语义结果）。

    ⇒ 规则：**带文档侧收窄 ⇒ 只走文档路**；不带 ⇒ 可走两路。
    """
    if not ontologyRouteEnabled():
        return ("document",)
    if documentTypes or entityKeys or effectiveAt is not None or validityAt is not None:
        return ("document",)
    return ("document", "ontology")


#: 未知入口的兜底上限（对齐 API 入口既有上限）。
MAX_ENTRY_TOP_K = 20


def _clampTopK(entry: str, topK: int) -> int:
    """交付条数上限（各入口的既有上限；统一编排不许放大）。"""
    cap = ENTRY_TOP_K_CAPS.get(entry, MAX_ENTRY_TOP_K)
    return max(1, min(int(topK), cap))


async def retrieveEntryEvidence(
    session: Any,
    user: Any,
    *,
    entry: str,
    question: str,
    topK: int,
    entityKeys: list[str] | None = None,
    documentTypes: list[str] | None = None,
    effectiveAt: date | None = None,
    validityAt: datetime | None = None,
    budget: int | None = None,
    forSql: bool = False,
    documentSearchFn: Any = None,
) -> EntryRetrieval:
    """入口级检索：旁路开 ⇒ 统一编排；旁路关 / 编排异常 ⇒ 旧路径。

    Args:
        session: 数据库会话。
        user: 当前调用方（**身份只从服务端取**；`None` ⇒ 调用方自己先 fail-closed）。
        entry: 入口标识（`chat` / `agent` / `api`）。
        question: 用户问题。
        topK: 交付条数上限（按入口上限夹紧）。
        entityKeys: 请求侧收窄的业务对象。
        documentTypes: 请求侧收窄的文档类型。
        effectiveAt: 生效期基准（时点口径）。
        validityAt: 请求业务时点（V1.5.2 INT-01；关联有效期判定；``None`` ⇒ 旧行为）。
        budget: 取数预算上限（`None` ⇒ 缺省 ``topK × 5``，可再扩召两轮）。
        forSql: 计划/SQL 阶段（`True`）还是答案阶段（`False`）。
        documentSearchFn: 文档检索实现（**注入点**：入口可自带；缺省用真实现）。

    Returns:
        `EntryRetrieval`。
    """
    resolvedValidityAt = (
        parseValidityAt(validityAt) if validityAt is not None else None
    )
    if not unifiedEntryEnabled(entry, user):
        return await _legacyEvidence(
            session,
            user,
            question=question,
            topK=topK,
            entityKeys=entityKeys,
            documentTypes=documentTypes,
            effectiveAt=effectiveAt,
            validityAt=resolvedValidityAt,
            searchFn=documentSearchFn,
        )
    try:
        result = await _unifiedEvidence(
            session,
            user,
            entry=entry,
            question=question,
            topK=topK,
            entityKeys=entityKeys,
            documentTypes=documentTypes,
            effectiveAt=effectiveAt,
            validityAt=resolvedValidityAt,
            budget=budget,
            forSql=forSql,
            searchFn=documentSearchFn,
        )
    except KnowledgeScopeError as exc:
        # ⚠️ **fail-closed**（review M3）：权限口径解析失败 ⇒ **空 + 降级**；
        # **不许**回落旧口径（回落 = 跳过域级授权 = fail-open）。
        logger.warning("统一知识检索（入口=%s）权限口径不可解析 ⇒ fail-closed：%s", entry, exc)
        return _failClosed(exc)
    except Exception as exc:  # noqa: BLE001 —— 增强项不许把问答打挂
        logger.warning(
            "统一知识检索（入口=%s）异常 ⇒ 回落旧路径：%s", entry, exc, exc_info=True
        )
        return await _legacyFallback(
            session,
            user,
            question=question,
            topK=topK,
            entityKeys=entityKeys,
            documentTypes=documentTypes,
            effectiveAt=effectiveAt,
            validityAt=resolvedValidityAt,
            searchFn=documentSearchFn,
            reason=str(exc) or "统一编排异常",
        )
    return _toEntryRetrieval(result)


def _failClosed(exc: Exception) -> EntryRetrieval:
    """权限口径不可解析 ⇒ **空 + 降级**（不回落旧口径）。"""
    return EntryRetrieval(
        path=PATH_UNIFIED,
        outcome=OUTCOME_DEGRADED,
        evidence=(),
        incomplete=True,
        incompleteReason="权限口径不可解析 ⇒ fail-closed（不回落旧口径）",
        degradedReason=str(exc) or "权限口径不可解析",
    )


async def _legacyFallback(
    session: Any,
    user: Any,
    *,
    question: str,
    topK: int,
    entityKeys: list[str] | None,
    documentTypes: list[str] | None,
    effectiveAt: date | None,
    validityAt: datetime | None = None,
    searchFn: Any = None,
    reason: str = "统一编排异常",
) -> EntryRetrieval:
    """编排层异常 ⇒ **回落旧路径**（增强项不许把问答打挂；既有行为优先）。"""
    legacy = await _legacyEvidence(
        session,
        user,
        question=question,
        topK=topK,
        entityKeys=entityKeys,
        documentTypes=documentTypes,
        effectiveAt=effectiveAt,
        validityAt=validityAt,
        searchFn=searchFn,
    )
    return EntryRetrieval(
        path=PATH_LEGACY,
        outcome=OUTCOME_LEGACY,
        evidence=legacy.evidence,
        incomplete=True,
        incompleteReason="统一编排异常 ⇒ 已回落旧路径",
        degradedReason=reason,
    )


async def _unifiedEvidence(
    session: Any,
    user: Any,
    *,
    entry: str,
    question: str,
    topK: int,
    entityKeys: list[str] | None,
    documentTypes: list[str] | None,
    effectiveAt: date | None,
    validityAt: datetime | None = None,
    budget: int | None,
    forSql: bool,
    searchFn: Any = None,
) -> UnifiedResult:
    """走统一编排（一次查询 = 一次编排）。"""
    request = UnifiedRequest(
        question=question,
        topK=_clampTopK(entry, topK),
        entityKeys=tuple(entityKeys or ()),
        documentTypes=tuple(documentTypes or ()),
        effectiveAt=effectiveAt,
        validityAt=validityAt,
        budget=budget,
        forSql=forSql,
    )
    routes = _routesFor(
        documentTypes=request.documentTypes,
        entityKeys=request.entityKeys,
        effectiveAt=request.effectiveAt,
        validityAt=request.validityAt,
    )
    service = UnifiedRetrievalService(routes=routes, documentSearchFn=searchFn)
    return await service.retrieve(request, user=user, session=session)


async def _legacyEvidence(
    session: Any,
    user: Any,
    *,
    question: str,
    topK: int,
    entityKeys: list[str] | None,
    documentTypes: list[str] | None,
    effectiveAt: date | None,
    validityAt: datetime | None = None,
    searchFn: Any = None,
) -> EntryRetrieval:
    """旧路径（**逐字保持既有调用形态**）：`searchProcurementDocuments`。

    ⚠️ 只传**调用方本来就传**的参数（其余不进 kwargs）⇒ 旧路径的调用形态
    与改造前**逐字一致**（连替身测试的函数签名都不用改）。
    ``validityAt`` 仅在**非空**时加入 kwargs ⇒ 未启用时点的旧调用形态不变。
    """
    if searchFn is None:
        from app.services.knowledge.document_search import searchProcurementDocuments

        searchFn = searchProcurementDocuments

    kwargs: dict[str, Any] = {"query": question, "topK": topK}
    if documentTypes:
        kwargs["documentTypes"] = list(documentTypes)
    if entityKeys:
        kwargs["entityKeys"] = list(entityKeys)
    if effectiveAt is not None:
        kwargs["effectiveAt"] = effectiveAt
    if validityAt is not None:
        kwargs["validityAt"] = validityAt
    evidence = await searchFn(session, user, **kwargs)
    return EntryRetrieval(
        path=PATH_LEGACY,
        outcome=OUTCOME_LEGACY,
        evidence=tuple(evidence or ()),
    )


def _toEntryRetrieval(result: UnifiedResult) -> EntryRetrieval:
    """统一结果 ⇒ 入口结果（状态口径收敛到 `outcome`；冲突**透出**）。"""
    return EntryRetrieval(
        path=PATH_UNIFIED,
        outcome=_outcomeOf(result),
        evidence=tuple(item.evidence for item in result.evidence),
        incomplete=result.incomplete,
        incompleteReason=result.incompleteReason,
        message=result.message,
        plan=result.plan,
        result=result,
        conflicts=result.conflicts,
        degradedReason=_domainGateNote(result),
    )


def _domainGateNote(result: UnifiedResult) -> str | None:
    """域可见性**不可判定**时的可观测说明（review HIGH-2）。"""
    if result.domainVisible:
        return None
    return "域可见性不可判定（用户不在域主组织）⇒ 文档路仅按既有密级闸放行"


def _outcomeOf(result: UnifiedResult) -> str:
    """统一结果 → 入口结果口径（**四类分开**：超时/零命中/预算耗尽/拒绝）。

    优先级（**取最严重的信号**）：

    1. `DENIED` —— 授权短路（对外话术与「无命中」相同 ⇒ 不泄露存在性）；
    2. `TIMEOUT` —— 任一路超时（「查不动」不是「查不到」）；
    3. `DEGRADED` —— 某路降级且**没有证据**；
    4. `PARTIAL` —— 某路降级/超时但**有证据**；
    5. `BUDGET_EXHAUSTED` —— 预算封顶（取数被压住 ⇒ 可能不完整）；
    6. `EMPTY` —— 查了，没查到；
    7. `OK` —— 命中且完整。
    """
    if result.status == UNIFIED_STATUS_DENIED:
        return OUTCOME_DENIED
    timeoutRoutes = [
        row.route for row in result.routeResults if row.status == UNIFIED_STATUS_TIMEOUT
    ]
    if timeoutRoutes:
        return OUTCOME_TIMEOUT
    if not result.domainVisible:
        # 域闸不可判定 ⇒ 域级授权口径**未生效** ⇒ 记降级（可观测，但不误导成「无命中」）
        return OUTCOME_DEGRADED
    degradedRoutes = [
        row.route for row in result.routeResults if row.status == UNIFIED_STATUS_DEGRADED
    ]
    if degradedRoutes and not result.evidence:
        return OUTCOME_DEGRADED
    if degradedRoutes:
        return OUTCOME_PARTIAL
    if result.plan is not None and result.plan.budgetExhausted:
        return OUTCOME_BUDGET_EXHAUSTED
    if result.status == UNIFIED_STATUS_EMPTY:
        return OUTCOME_EMPTY
    if result.status == UNIFIED_STATUS_OK:
        return OUTCOME_OK
    return OUTCOME_LEGACY


__all__ = [
    "ENTRY_AGENT",
    "ENTRY_API",
    "ENTRY_CHAT",
    "ENTRY_FLAGS",
    "ENTRY_TOP_K_CAPS",
    "ONTOLOGY_ROUTE_ENV",
    "OUTCOME_BUDGET_EXHAUSTED",
    "OUTCOME_DEGRADED",
    "OUTCOME_DENIED",
    "OUTCOME_EMPTY",
    "OUTCOME_LEGACY",
    "OUTCOME_OK",
    "OUTCOME_PARTIAL",
    "OUTCOME_TIMEOUT",
    "PATH_LEGACY",
    "PATH_UNIFIED",
    "PUBLIC_STATUS_INCOMPLETE",
    "PUBLIC_STATUS_NOT_VISIBLE",
    "PUBLIC_STATUS_OK",
    "WHITELIST_ENV",
    "EntryRetrieval",
    "ontologyRouteEnabled",
    "publicStatusOf",
    "retrieveEntryEvidence",
    "unifiedEntryEnabled",
]
