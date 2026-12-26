"""A02 · V1.4：把 A01 的入口检索接进 A02 的 ``RetrievalPort`` 契约（四入口）。

背景（V1.4 A01.03 之后的实际状态）
----------------------------------
- A01 交付了入口级检索适配 ``services/knowledge/entry_adapter.retrieveEntryEvidence``
  （返回 ``EntryRetrieval``，含 ``outcome`` 四返回语义）；
- A01 另交付了**桥** ``services/knowledge/entry_retrieval_port.py``
  （``EntryRetrievalPort`` / ``toRetrievalResult`` / ``summarizeOutcome``，
  契约版本 ``v14-a01-four-return-v1``）；
- A02 交付了编排侧契约 ``services/retrieval_execution_port.py``
  （``RetrievalPort`` 协议 / ``RetrievalResult`` / ``TwoPhaseRetrievalCoordinator``）。

⚠️ **两侧一直没接上**：``TwoPhaseRetrievalCoordinator`` 在生产代码里**没有任何
调用方**（只有协议、单测与 docstring）⇒ A02 的两阶段取证（计划阶段 / 答案阶段
共享同一份检索结果）在生产链路上**不可达**，每次检索也没有阶段计数。

本模块就是那次接线，并且**只做接线与计数**，不改任何权限判定、不改任何检索
语义（A01 的 ``retrieveEntryEvidence`` 仍是唯一的检索实现）。

四入口映射
----------
| 检索路由入口 | 业务入口 | 调用点 | 阶段 |
|---|---|---|---|
| ``chat_sync``  | Chat 同步 | ``chat_service._documentContextForPlan``（计划）＋ ``chat_usage._generateAnswer``（回答） | plan / answer |
| ``chat_stream`` | Chat 流式 | ``chat_service._documentContextForPlan``（计划）＋ ``chat_stream_query``（回答） | plan / answer |
| ``agent``       | Agent 工具 | ``agent_tools_procurement``（制度合规 / 制度检索 / 合同检索） | answer |
| ``api``         | 直接 API | ``procurement_knowledge_documents.documents/search`` | answer |

⚠️ **计划检索与回答检索必须分开记**：
- 计划阶段用 ``sub_question or question`` + 召回对象键（``entityKeys``）；
- 回答阶段用**原问题** + **无**对象键；
⇒ 两者的 ``(question, entityKeys, topK)`` **不同** ⇒ 协调器的共享缓存**不会**命中
⇒ **两次检索是真的两次**，本模块如实记录（不假装共享）。

开关
----
- ``V14_A02_RETRIEVAL_PORT``：总闸（``0`` ⇒ 全部入口回到旧路径；默认 ``1``）；
- ``V14_A02_RETRIEVAL_PORT_CHAT_SYNC`` / ``_CHAT_STREAM`` / ``_AGENT`` / ``_API``：
  **逐入口**开关，**默认关** ⇒ 未显式打开时**旧路径逐字不变**。

计数
----
每次检索（不论开关开否）都在**当前执行上下文**里记一次「入口 + 阶段」计数
（``context.shared`` 的 ``v14_a02.retrievalCounts``）⇒ 可回答「这一轮问答里，
计划阶段检索了几次、回答阶段检索了几次」。计数**只落在内存**（不写库），
且不改变任何对外响应。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.services.execution_context import (
    currentExecutionContext,
    currentExecutionIdString,
    recordEvidenceEntry,
    updateExecutionContext,
)
from app.services.knowledge.entry_adapter import (
    ENTRY_AGENT,
    ENTRY_API,
    ENTRY_CHAT,
    EntryRetrieval,
    retrieveEntryEvidence,
)
from app.services.knowledge.entry_retrieval_port import toRetrievalResult
from app.services.knowledge.validity_time import requestValidityAt
from app.services.retrieval_execution_port import (
    RetrievalResult,
    TwoPhaseRetrievalCoordinator,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 检索路由入口（A02 口径）
# ---------------------------------------------------------------------------

#: Chat 同步。
ROUTE_CHAT_SYNC = "chat_sync"
#: Chat 流式。
ROUTE_CHAT_STREAM = "chat_stream"
#: Agent（直调 + 编排）。
ROUTE_AGENT = "agent"
#: 直接 API（采购文档检索）。
ROUTE_API = "api"

#: 阶段：**计划**（生成 SQL 前）与**回答**（生成答案前）必须分开。
PHASE_PLAN = "plan"
PHASE_ANSWER = "answer"

#: 总闸（默认开；置 ``0`` ⇒ 全部入口回旧路径）。
FLAG_GLOBAL = "V14_A02_RETRIEVAL_PORT"

#: 逐入口开关（**默认关** ⇒ 旧路径逐字不变）。
ROUTE_FLAG_ENV: dict[str, str] = {
    ROUTE_CHAT_SYNC: "V14_A02_RETRIEVAL_PORT_CHAT_SYNC",
    ROUTE_CHAT_STREAM: "V14_A02_RETRIEVAL_PORT_CHAT_STREAM",
    ROUTE_AGENT: "V14_A02_RETRIEVAL_PORT_AGENT",
    ROUTE_API: "V14_A02_RETRIEVAL_PORT_API",
}

#: 计数在执行上下文 ``shared`` 里的键。
COUNTS_KEY = "v14_a02.retrievalCounts"

#: 端口契约版本（与 A01 桥的契约版本对齐，写进证据痕迹便于对账）。
PORT_CONTRACT = "v14-a01-four-return-v1"


def _flagOn(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in {"1", "true", "yes"}


def retrievalPortEnabled(routeEntry: str) -> bool:
    """该检索路由入口**当前是否**走 A02 的 ``RetrievalPort`` 契约。

    Args:
        routeEntry: 检索路由入口（`chat_sync` / `chat_stream` / `agent` / `api`）。

    Returns:
        `True` ⇒ 走端口契约；`False` ⇒ 旧路径（逐字不变）。
    """
    if not _flagOn(FLAG_GLOBAL, default="1"):
        return False
    envName = ROUTE_FLAG_ENV.get(routeEntry)
    if envName is None:
        return False
    return _flagOn(envName)


def chatRouteEntry() -> str:
    """Chat 侧当前是**同步**还是**流式**（按执行上下文判定）。

    没有执行上下文时按**同步**处理（Chat 同步是默认入口）。
    """
    context = currentExecutionContext()
    entry = context.entry if context is not None else ""
    if entry == "chat_stream":
        return ROUTE_CHAT_STREAM
    return ROUTE_CHAT_SYNC


def phaseOf(forSql: bool) -> str:
    """``forSql`` ⇒ 阶段名（**计划 vs 回答**）。"""
    return PHASE_PLAN if forSql else PHASE_ANSWER


# ---------------------------------------------------------------------------
# 端口实现与结果映射
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EntryPortOptions:
    """一次入口检索的**非逐次**参数（端口实例持有）。

    ⚠️ ``documentTypes`` 保留 ``None`` 与 ``[]`` 的区别（空列表与「未指定」
    在检索过滤里语义不同 ⇒ **不许**用 ``or ()`` 归一）。
    """

    entry: str
    documentTypes: tuple[str, ...] | None = None
    effectiveAt: date | None = None
    validityAt: datetime | None = None
    budget: int | None = None
    documentSearchFn: Any = None
    #: 检索实现（**唯一检索入口**）—— 调用方传入自己的模块级引用
    #: ⇒ 既有的 ``monkeypatch.setattr(模块, "retrieveEntryEvidence", ...)``
    #: 测试缝**不破**（A01 的单测正是这么替身检索的）。
    retrievalFn: Any = None


class EntryPortAdapter:
    """A02 侧的 ``RetrievalPort`` 实现（**全参数** ⇒ 不丢 ``documentTypes`` 等）。

    ⚠️ A01 的 ``EntryRetrievalPort`` 只透传 ``question/topK/entityKeys/forSql``
    ⇒ 合同检索（``documentTypes=CONTRACT``）与时点口径（``effectiveAt``）会丢。
    本适配器**自己**调 ``retrieveEntryEvidence``（**唯一检索实现**）⇒ 参数不丢。
    """

    def __init__(self, options: EntryPortOptions) -> None:
        self._options = options

    @property
    def options(self) -> EntryPortOptions:
        return self._options

    async def retrieve(
        self,
        *,
        session: Any,
        user: Any,
        question: str,
        topK: int,
        entityKeys: Sequence[str] | None = None,
        forSql: bool = False,
    ) -> RetrievalResult:
        """跑一次入口检索 ⇒ A02 的 ``RetrievalResult``。"""
        retrievalFn = self._options.retrievalFn or retrieveEntryEvidence
        kwargs: dict[str, Any] = {}
        if self._options.validityAt is not None:
            kwargs["validityAt"] = self._options.validityAt
        retrieval = await retrievalFn(
            session,
            user,
            entry=self._options.entry,
            question=question,
            topK=topK,
            entityKeys=list(entityKeys) if entityKeys is not None else None,
            documentTypes=(
                list(self._options.documentTypes)
                if self._options.documentTypes is not None
                else None
            ),
            effectiveAt=self._options.effectiveAt,
            budget=self._options.budget,
            forSql=forSql,
            documentSearchFn=self._options.documentSearchFn,
            **kwargs,
        )
        return toRetrievalResult(retrieval)


def toEntryRetrieval(result: RetrievalResult) -> EntryRetrieval:
    """A02 的 ``RetrievalResult`` ⇒ A01 的 ``EntryRetrieval``（回到调用方契约）。

    ⚠️ 只映射**语义字段**；``plan`` / ``result``（统一编排的预算计划与原始结果）
    在契约里本就可选 ⇒ 不回填（回填会把「旧路径」也标成统一编排 ⇒ 口径串味）。
    """
    return EntryRetrieval(
        path=result.path,
        outcome=result.outcome,
        evidence=tuple(result.evidence),
        incomplete=result.incomplete,
        incompleteReason=result.incompleteReason,
        message=result.message,
        degradedReason=result.degradedReason,
        conflicts=tuple(result.conflicts),
    )


def _legacyRetriever(options: EntryPortOptions):
    """协调器的**旧路径回落**实现（端口异常时保底 ⇒ 不丢证据）。"""

    async def _legacy(
        session: Any,
        user: Any,
        *,
        query: str,
        topK: int,
        entityKeys: Sequence[str] | None = None,
    ) -> list[Any]:
        retrievalFn = options.retrievalFn or retrieveEntryEvidence
        kwargs: dict[str, Any] = {}
        if options.validityAt is not None:
            kwargs["validityAt"] = options.validityAt
        retrieval = await retrievalFn(
            session,
            user,
            entry=options.entry,
            question=query,
            topK=topK,
            entityKeys=list(entityKeys) if entityKeys is not None else None,
            documentTypes=(
                list(options.documentTypes) if options.documentTypes is not None else None
            ),
            effectiveAt=options.effectiveAt,
            budget=options.budget,
            documentSearchFn=options.documentSearchFn,
            **kwargs,
        )
        return list(retrieval.evidence)

    return _legacy


# ---------------------------------------------------------------------------
# 阶段计数
# ---------------------------------------------------------------------------


def currentRetrievalCounts() -> dict[str, int]:
    """当前执行上下文的检索阶段计数（``{"chat_sync:plan": 1, ...}``）。

    没有执行上下文 ⇒ 空 dict（**不猜**、不写全局态）。
    """
    context = currentExecutionContext()
    if context is None:
        return {}
    value = context.sharedGet(COUNTS_KEY)
    if not isinstance(value, dict):
        return {}
    return {str(k): int(v) for k, v in value.items()}


def _recordPhase(
    *,
    routeEntry: str,
    phase: str,
    entry: str,
    retrieval: EntryRetrieval,
    viaPort: bool,
    validityAt: datetime | None = None,
) -> None:
    """记一次「入口 + 阶段」检索（计数 + 证据痕迹）。"""
    counts = currentRetrievalCounts()
    key = f"{routeEntry}:{phase}"
    counts[key] = counts.get(key, 0) + 1
    context = currentExecutionContext()
    if context is not None:
        updated = context.withShared(COUNTS_KEY, counts)
        updateExecutionContext(shared=updated.shared)
    recordEvidenceEntry(
        "retrieval.call",
        {
            "contract": PORT_CONTRACT,
            "entry": entry,
            "routeEntry": routeEntry,
            "phase": phase,
            "viaPort": viaPort,
            "path": retrieval.path,
            "outcome": retrieval.outcome,
            "evidenceCount": len(retrieval.evidence),
            "incomplete": retrieval.incomplete,
            "executionId": currentExecutionIdString(),
            # V1.5.2 INT-01：记录检索**实际读取**的业务时点（T02 四组证据对账用）。
            "validityAt": validityAt.isoformat() if validityAt is not None else None,
        },
    )


#: 检索路由入口 → 业务时点逐入口开关 id（`VALIDITY_TIME_ENTRIES`）。
_VALIDITY_ENTRY_BY_ROUTE: dict[str, str] = {
    ROUTE_CHAT_SYNC: ENTRY_CHAT,
    ROUTE_CHAT_STREAM: ENTRY_CHAT,
    ROUTE_AGENT: ENTRY_AGENT,
    ROUTE_API: ENTRY_API,
}


def _validityEntryOf(routeEntry: str) -> str:
    """检索路由入口 ⇒ 业务时点开关入口 id（未知 ⇒ 原样，默认不在名单内）。"""
    return _VALIDITY_ENTRY_BY_ROUTE.get(routeEntry, routeEntry)


def _identityOf(user: Any) -> dict[str, Any]:
    """调用方身份摘要（缓存键的「授权范围」维度；只读不可变字段）。"""
    def _tuple(value: Any) -> list[str]:
        return sorted(str(item) for item in (value or ()))

    return {
        "userId": str(getattr(user, "userId", "") or getattr(user, "username", "") or ""),
        "roles": _tuple(getattr(user, "roles", ())),
        "departments": _tuple(getattr(user, "departments", ())),
        "orgs": _tuple(getattr(user, "organization_ids", ())),
    }


def _retrievalCacheScope(
    *,
    routeEntry: str,
    entry: str,
    user: Any,
    validityAt: datetime | None,
    effectiveAt: date | None,
    documentTypes: Sequence[str] | None,
) -> str:
    """两阶段共享缓存的隔离 scope（版本/时点/授权范围/类型）。

    空 ⇒ 不需要额外隔离（旧行为：键与改造前逐字一致）。
    """
    payload = {
        "entry": entry,
        "routeEntry": routeEntry,
        "identity": _identityOf(user),
        "validityAt": validityAt.isoformat() if validityAt is not None else None,
        "effectiveAt": effectiveAt.isoformat() if effectiveAt is not None else None,
        "documentTypes": sorted(str(t) for t in (documentTypes or ())),
    }
    if not any(payload[key] for key in ("validityAt", "effectiveAt", "documentTypes")):
        return ""
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


# ---------------------------------------------------------------------------
# 统一入口
# ---------------------------------------------------------------------------


async def retrieveForPhase(
    session: Any,
    user: Any,
    *,
    entry: str,
    routeEntry: str,
    question: str,
    topK: int,
    entityKeys: Sequence[str] | None = None,
    documentTypes: Sequence[str] | None = None,
    effectiveAt: date | None = None,
    validityAt: datetime | None = None,
    budget: int | None = None,
    forSql: bool = False,
    documentSearchFn: Any = None,
    retrievalFn: Any = None,
) -> EntryRetrieval:
    """入口检索的**唯一** A02 侧入口函数（开关开 ⇒ 走端口契约；关 ⇒ 旧路径）。

    Args:
        session: 数据库会话。
        user: 当前调用方（**身份只从服务端取**）。
        entry: A01 入口标识（`chat` / `agent` / `api`）。
        routeEntry: 检索路由入口（决定逐入口开关与计数键）。
        question: 用户问题（**计划阶段可能是子问题**）。
        topK: 交付条数上限。
        entityKeys: 请求侧收窄的业务对象。
        documentTypes: 文档类型收窄。
        effectiveAt: 生效期基准。
        validityAt: 请求业务时点（V1.5.2 INT-01；关联有效期判定）。未给出时按
            逐入口开关 ``KNOWLEDGE_RELATION_VALIDITY_ENTRIES`` 决定是否固定当前
            时刻；开关未列该入口 ⇒ ``None``（旧行为逐字不变）。
        budget: 取数预算。
        forSql: 计划/SQL 阶段（`True`）还是答案阶段（`False`）。
        documentSearchFn: 检索实现注入点（Agent 工具自带）。
        retrievalFn: 检索实现（**测试缝**：调用方传自己的模块级
            ``retrieveEntryEvidence`` ⇒ 既有用例的替身仍然生效）。

    Returns:
        `EntryRetrieval`（与旧路径**同契约** ⇒ 调用方零改动）。
    """
    phase = phaseOf(forSql)
    resolvedValidityAt = requestValidityAt(_validityEntryOf(routeEntry), validityAt)
    options = EntryPortOptions(
        entry=entry,
        documentTypes=tuple(documentTypes) if documentTypes is not None else None,
        effectiveAt=effectiveAt,
        validityAt=resolvedValidityAt,
        budget=budget,
        documentSearchFn=documentSearchFn,
        retrievalFn=retrievalFn,
    )
    resolveFn = retrievalFn if retrievalFn is not None else retrieveEntryEvidence
    viaPort = retrievalPortEnabled(routeEntry)
    if not viaPort:
        # 旧路径：参数与调用点**逐字一致** ⇒ 行为不变（只是多了一次计数）。
        # 仅在业务时点非空时附加 kwargs（未启用 ⇒ 旧签字形态不变）。
        extra: dict[str, Any] = {}
        if resolvedValidityAt is not None:
            extra["validityAt"] = resolvedValidityAt
        retrieval = await resolveFn(
            session,
            user,
            entry=entry,
            question=question,
            topK=topK,
            entityKeys=list(entityKeys) if entityKeys is not None else None,
            documentTypes=list(documentTypes) if documentTypes is not None else None,
            effectiveAt=effectiveAt,
            budget=budget,
            forSql=forSql,
            documentSearchFn=documentSearchFn,
            **extra,
        )
    else:
        coordinator = TwoPhaseRetrievalCoordinator(
            EntryPortAdapter(options),
            legacyRetriever=_legacyRetriever(options),
        )
        result = await coordinator.retrieve(
            session=session,
            user=user,
            question=question,
            topK=topK,
            entityKeys=list(entityKeys) if entityKeys is not None else None,
            forSql=forSql,
            cacheScope=_retrievalCacheScope(
                routeEntry=routeEntry,
                entry=entry,
                user=user,
                validityAt=resolvedValidityAt,
                effectiveAt=effectiveAt,
                documentTypes=documentTypes,
            ),
        )
        retrieval = toEntryRetrieval(result)
    _recordPhase(
        routeEntry=routeEntry,
        phase=phase,
        entry=entry,
        retrieval=retrieval,
        viaPort=viaPort,
        validityAt=resolvedValidityAt,
    )
    return retrieval


__all__ = [
    "COUNTS_KEY",
    "ENTRY_AGENT",
    "ENTRY_API",
    "ENTRY_CHAT",
    "EntryPortAdapter",
    "EntryPortOptions",
    "PHASE_ANSWER",
    "PHASE_PLAN",
    "PORT_CONTRACT",
    "ROUTE_AGENT",
    "ROUTE_API",
    "ROUTE_CHAT_STREAM",
    "ROUTE_CHAT_SYNC",
    "ROUTE_FLAG_ENV",
    "chatRouteEntry",
    "currentRetrievalCounts",
    "phaseOf",
    "retrieveForPhase",
    "retrievalPortEnabled",
    "toEntryRetrieval",
]
