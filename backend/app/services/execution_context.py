"""统一执行上下文（V1.3 · A02 · P1-01）。

「一次执行」的身份与边界收口在一个不可变上下文里，经 ContextVar 沿请求任务传播：

============================  ==================================================
字段                          用途
============================  ==================================================
``executionId``               执行号（对外契约 / 证据 / 消息 / 会话状态的连接键）
``parentExecutionId``         上级执行号（续跑 / L4 回退 L2 等派生执行）
``stepId``                    编排步骤 id（Agent 编排的 PLAN/TOOL step 行）
``entry``                     入口（chat_sync / chat_stream / agent_runtime / ...）
``routeMode``                 分流模式（legacy / shadow / candidate）
``subject``                   调用主体（服务端 actor，不是客户端自报）
``permissionVersion``         权限策略版本（诊断 / 续问核权口径）
``sessionId``                 会话 id
``datasourceId``              数据源 id
``cancelSignal``              取消信号（断流 / 超时 ⇒ 停止后续模型与工具调用）
``evidenceCollector``         证据收集器（阶段 / 证据 / 持久化意图）
``logicalRequestKey``         逻辑请求幂等键（跨请求去重）
``attempt`` / ``attemptKey``  尝试序号与尝试键（逻辑请求与单次尝试分离）
``stage``                     当前阶段（plan / execute / answer ...）
============================  ==================================================

不可变原则：``ExecutionContext`` 与 ``EvidenceCollector`` 都是 frozen dataclass；
更新一律 ``dataclasses.replace`` 返回新对象（``updateExecutionContext``）。

⚠️ 两个例外是有意的「可变信号」对象：
- ``CancellationSignal`` 必须能被不同任务同时置位（断连 watcher 置位、模型/工具
  循环检查）；
- ContextVar 本身是任务级槽位，更新即换绑新值，旧上下文对象不被修改。

分流开关（**全部默认 legacy = 旧行为**）：
- ``V13_A02_CHAT_SYNC_MODE``
- ``V13_A02_CHAT_STREAM_MODE``
- ``V13_A02_AGENT_MODE``（Agent 直调 + 编排）
- ``V13_A02_API_MODE``（doc_qa / wiki_qa）
取值：``legacy`` / ``shadow`` / ``candidate``。未知值按 ``legacy`` 处理（安全默认）。
"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field, replace
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 入口与分流
# ---------------------------------------------------------------------------

ENTRY_CHAT_SYNC = "chat_sync"
ENTRY_CHAT_STREAM = "chat_stream"
ENTRY_AGENT_RUNTIME = "agent_runtime"
ENTRY_AGENT_ORCHESTRATION = "agent_orchestration"
ENTRY_API_DOC_QA = "api_doc_qa"
ENTRY_API_WIKI_QA = "api_wiki_qa"
#: V1.4 A02：采购文档检索 API（``/api/v1/procurement/knowledge/documents/search``）
#: —— 与 doc_qa / wiki_qa 同属「直接 API」入口族，但**不是**问答入口
#: ⇒ 单列一个入口标识（不借用问答入口的号 ⇒ 归档可分辨）。
ENTRY_API_KNOWLEDGE = "api_knowledge"
ENTRY_INTERNAL = "internal"

ROUTE_LEGACY = "legacy"
ROUTE_SHADOW = "shadow"
ROUTE_CANDIDATE = "candidate"
VALID_ROUTE_MODES = frozenset({ROUTE_LEGACY, ROUTE_SHADOW, ROUTE_CANDIDATE})

_ENTRY_MODE_ENV: dict[str, str] = {
    ENTRY_CHAT_SYNC: "V13_A02_CHAT_SYNC_MODE",
    ENTRY_CHAT_STREAM: "V13_A02_CHAT_STREAM_MODE",
    ENTRY_AGENT_RUNTIME: "V13_A02_AGENT_MODE",
    ENTRY_AGENT_ORCHESTRATION: "V13_A02_AGENT_MODE",
    ENTRY_API_DOC_QA: "V13_A02_API_MODE",
    ENTRY_API_WIKI_QA: "V13_A02_API_MODE",
    ENTRY_API_KNOWLEDGE: "V13_A02_API_MODE",
    ENTRY_INTERNAL: "V13_A02_INTERNAL_MODE",
}

#: 幂等执行号的命名空间（同 session + 同 Idempotency-Key ⇒ 同一把执行号）。
IDEMPOTENCY_NAMESPACE = uuid.UUID("9c1f2b54-7a2e-4d1e-9f2a-6c1b0a2e4a02")


def routeModeOf(entry: str) -> str:
    """该入口当前的分流模式（环境变量；默认 legacy）。"""
    envName = _ENTRY_MODE_ENV.get(entry, "V13_A02_INTERNAL_MODE")
    raw = os.environ.get(envName, "").strip().lower()
    return raw if raw in VALID_ROUTE_MODES else ROUTE_LEGACY


def deterministicExecutionId(sessionId: str, logicalRequestKey: str) -> uuid.UUID:
    """逻辑请求 ⇒ 确定性执行号（UUIDv5）。

    同一 session + 同一 Idempotency-Key 重复投递得到同一把执行号 ⇒ 可据
    ``session_message (session_id, execution_id)`` 唯一键识别并回放首次结果，
    不产生重复消息 / 重复业务写入。
    """
    return uuid.uuid5(IDEMPOTENCY_NAMESPACE, f"{sessionId}:{logicalRequestKey}")


# ---------------------------------------------------------------------------
# 取消信号与取消异常
# ---------------------------------------------------------------------------


class ExecutionCancelledError(BaseException):
    """执行被取消（断流 / 显式取消）。

    继承 ``BaseException`` 是刻意的：仓库内大量 ``except Exception`` 是不可回答 /
    工具失败降级路径；取消不是「失败降级」，而是「停止并**不再**追加成功事件」。
    若被它们吞掉，L4 降级 L2、单步降级多步会继续烧模型与工具。
    """


class CancellationSignal:
    """取消信号（可跨任务共享的可变信号）。

    只用 ``is_set()`` / ``set()``；不绑定事件循环（``asyncio.Event`` 在 3.10+
    构造时不要求运行中 loop）。
    """

    __slots__ = ("_event",)

    def __init__(self, *, cancelled: bool = False) -> None:
        self._event = asyncio.Event()
        if cancelled:
            self._event.set()

    def cancel(self) -> None:
        self._event.set()

    def isCancelled(self) -> bool:
        return self._event.is_set()


# ---------------------------------------------------------------------------
# 证据收集器
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EvidenceEntry:
    """一条收集到的执行痕迹（阶段 / 证据 / 持久化意图）。"""

    kind: str
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EvidenceCollector:
    """不可变证据收集器：``record`` 返回新实例（不原地修改）。"""

    entries: tuple[EvidenceEntry, ...] = ()

    def record(self, kind: str, payload: Mapping[str, Any] | None = None) -> EvidenceCollector:
        return EvidenceCollector(
            entries=self.entries + (EvidenceEntry(kind=kind, payload=dict(payload or {})),)
        )

    def kinds(self) -> tuple[str, ...]:
        return tuple(entry.kind for entry in self.entries)


# ---------------------------------------------------------------------------
# 执行上下文
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExecutionContext:
    """一次执行的统一上下文（frozen；更新用 ``replace``）。"""

    executionId: uuid.UUID | None = None
    parentExecutionId: uuid.UUID | None = None
    stepId: str | None = None
    entry: str = ENTRY_INTERNAL
    routeMode: str = ROUTE_LEGACY
    subject: str | None = None
    permissionVersion: int | None = None
    sessionId: str | None = None
    datasourceId: int | None = None
    policyFingerprint: str | None = None
    # ⚠️ 默认值不用 ``field(default_factory=本地类)``：本模块在 CI 的
    # **收集前传递闭包**里（conftest 链会 import 它）⇒ 守卫
    # ``test_ci_conftest_chain`` 要求闭包文件「模块顶层只含定义性代码」，
    # 而 ``field(default_factory=CancellationSignal)`` 是**类体里以本地可调用
    # 作实参的调用**（被判为 import 期执行不可证 ⇒ fail-closed）。
    # ⇒ 默认 None + ``__post_init__`` 里补默认实例（对象构造时才执行）。
    cancelSignal: CancellationSignal | None = None
    evidenceCollector: EvidenceCollector | None = None
    logicalRequestKey: str | None = None
    attempt: int = 0
    attemptKey: str | None = None
    stage: str | None = None
    #: 阶段间共享产出（如两阶段检索复用同一份证据），key → value 元组。
    shared: tuple[tuple[str, Any], ...] = ()

    def __post_init__(self) -> None:
        if self.cancelSignal is None:
            object.__setattr__(self, "cancelSignal", CancellationSignal())
        if self.evidenceCollector is None:
            object.__setattr__(self, "evidenceCollector", EvidenceCollector())

    def sharedGet(self, key: str, default: Any = None) -> Any:
        for existingKey, value in self.shared:
            if existingKey == key:
                return value
        return default

    def withShared(self, key: str, value: Any) -> ExecutionContext:
        kept = tuple((k, v) for k, v in self.shared if k != key)
        return replace(self, shared=kept + ((key, value),))


_currentContext: ContextVar[ExecutionContext | None] = ContextVar(
    "v13_a02_execution_context", default=None
)


def currentExecutionContext() -> ExecutionContext | None:
    return _currentContext.get()


def enterExecutionContext(context: ExecutionContext) -> Token:
    return _currentContext.set(context)


def resetExecutionContext(token: Token) -> None:
    _currentContext.reset(token)


def clearExecutionContext() -> None:
    _currentContext.set(None)


@contextmanager
def executionScope(context: ExecutionContext) -> Iterator[ExecutionContext]:
    """在上下文作用域内执行（退出恢复先前上下文）。"""
    token = enterExecutionContext(context)
    try:
        yield context
    finally:
        resetExecutionContext(token)


@contextmanager
def stepExecutionScope(stepId: str | None) -> Iterator[ExecutionContext]:
    """把当前执行上下文的 ``stepId`` 临时设为该步骤 id（退出时恢复原值）。

    V1.4 A03.01：**Chat 多步**此前从不设 ``stepId`` ⇒ 多步问答落下的 SQL /
    指标证据 ``step_id`` 恒 NULL（= 未知）⇒ 「数值结论 ↔ 步骤」在生产上
    对不上号。

    本作用域让每一步的执行期间上下文带上该步 id ⇒
    ``evidence_record_service.peekStepId()`` 读到真值 ⇒ 证据行落
    ``step_id``。

    ⚠️ 只改 ``stepId``，**执行号不变**（同一把执行号下的逐步 ⇒ 重试复用同号，
    与 ``execution_recorder`` 既有语义一致）。
    """
    existing = _currentContext.get()
    if existing is None:
        context = ExecutionContext(stepId=stepId)
    else:
        context = replace(existing, stepId=stepId)
    token = _currentContext.set(context)
    try:
        yield context
    finally:
        _currentContext.reset(token)


def newExecutionContext(
    *,
    entry: str = ENTRY_INTERNAL,
    routeMode: str | None = None,
    subject: str | None = None,
    sessionId: str | None = None,
    permissionVersion: int | None = None,
    datasourceId: int | None = None,
    executionId: uuid.UUID | None = None,
    parentExecutionId: uuid.UUID | None = None,
    stepId: str | None = None,
    logicalRequestKey: str | None = None,
    cancelSignal: CancellationSignal | None = None,
    evidenceCollector: EvidenceCollector | None = None,
) -> ExecutionContext:
    """构造新上下文（不登记到 ContextVar）。"""
    resolvedMode = routeMode if routeMode in VALID_ROUTE_MODES else routeModeOf(entry)
    context = ExecutionContext(
        executionId=executionId,
        parentExecutionId=parentExecutionId,
        stepId=stepId,
        entry=entry,
        routeMode=resolvedMode,
        subject=subject,
        permissionVersion=permissionVersion,
        sessionId=sessionId,
        datasourceId=datasourceId,
        logicalRequestKey=logicalRequestKey,
        cancelSignal=cancelSignal or CancellationSignal(),
        evidenceCollector=evidenceCollector or EvidenceCollector(),
    )
    if logicalRequestKey and executionId is None and sessionId:
        context = replace(
            context,
            executionId=deterministicExecutionId(sessionId, logicalRequestKey),
        )
    return context


def updateExecutionContext(**changes: Any) -> ExecutionContext:
    """以不可变方式更新当前上下文（无上下文时以默认值新建并登记）。"""
    existing = _currentContext.get() or ExecutionContext()
    updated = replace(existing, **changes)
    _currentContext.set(updated)
    return updated


def currentOrNewExecutionContext(
    *,
    entry: str = ENTRY_INTERNAL,
    subject: str | None = None,
    sessionId: str | None = None,
    permissionVersion: int | None = None,
    datasourceId: int | None = None,
    logicalRequestKey: str | None = None,
) -> ExecutionContext:
    """上下文已有 ⇒ 复用并补齐缺失字段；没有 ⇒ 新建并登记。"""
    existing = _currentContext.get()
    if existing is not None:
        changes: dict[str, Any] = {}
        if existing.subject is None and subject is not None:
            changes["subject"] = subject
        if existing.permissionVersion is None and permissionVersion is not None:
            changes["permissionVersion"] = permissionVersion
        if existing.sessionId is None and sessionId is not None:
            changes["sessionId"] = sessionId
        if existing.datasourceId is None and datasourceId is not None:
            changes["datasourceId"] = datasourceId
        if existing.logicalRequestKey is None and logicalRequestKey is not None:
            changes["logicalRequestKey"] = logicalRequestKey
            if existing.sessionId and existing.executionId is None:
                changes["executionId"] = deterministicExecutionId(
                    existing.sessionId or sessionId or "", logicalRequestKey
                )
        if changes:
            return updateExecutionContext(**changes)
        return existing
    context = newExecutionContext(
        entry=entry,
        subject=subject,
        sessionId=sessionId,
        permissionVersion=permissionVersion,
        datasourceId=datasourceId,
        logicalRequestKey=logicalRequestKey,
    )
    _currentContext.set(context)
    return context


# ---------------------------------------------------------------------------
# 取消 / 证据 / 尝试 操作
# ---------------------------------------------------------------------------


async def watchDisconnectForCancellation(
    request: Any,
    signal: CancellationSignal,
    *,
    intervalSeconds: float = 0.05,
) -> None:
    """轮询 ASGI 断连：客户端断开 ⇒ 置位取消信号（供本任务外的流式入口使用）。"""
    try:
        while not signal.isCancelled():
            try:
                if await request.is_disconnected():
                    signal.cancel()
                    return
            except Exception:  # noqa: BLE001 - 断连探测失败不杀主流程
                return
            await asyncio.sleep(intervalSeconds)
    except asyncio.CancelledError:
        return


def cancelCurrentExecution() -> bool:
    """置位当前上下文的取消信号；无上下文返回 False。"""
    context = _currentContext.get()
    if context is None:
        return False
    context.cancelSignal.cancel()
    return True


def isExecutionCancelled() -> bool:
    context = _currentContext.get()
    return bool(context and context.cancelSignal.isCancelled())


def raiseIfCancelled() -> None:
    if isExecutionCancelled():
        raise ExecutionCancelledError("execution cancelled")


def recordEvidenceEntry(kind: str, payload: Mapping[str, Any] | None = None) -> EvidenceCollector:
    """向当前上下文证据收集器追加一条痕迹（返回新收集器）。"""
    context = _currentContext.get() or ExecutionContext()
    collector = context.evidenceCollector.record(kind, payload)
    _currentContext.set(replace(context, evidenceCollector=collector))
    return collector


def collectEvidenceEntries() -> tuple[EvidenceEntry, ...]:
    context = _currentContext.get()
    return context.evidenceCollector.entries if context is not None else ()


def isShadowMode() -> bool:
    """当前执行是否处于 shadow 旁路（只记录、不写业务表）。"""
    context = _currentContext.get()
    return bool(context is not None and context.routeMode == ROUTE_SHADOW)


def currentExecutionIdString() -> str | None:
    context = _currentContext.get()
    return str(context.executionId) if context and context.executionId is not None else None


def beginAttempt(reason: str = "") -> ExecutionContext:
    """进入下一次尝试：attempt +1，生成区分逻辑请求与尝试的 attemptKey。

    逻辑请求键（``logicalRequestKey`` / ``executionId``）保持不变；只换 attemptKey。
    """
    context = _currentContext.get() or ExecutionContext()
    nextAttempt = context.attempt + 1
    base = context.logicalRequestKey or (
        str(context.executionId) if context.executionId is not None else "anonymous"
    )
    suffix = f"{base}#attempt-{nextAttempt}"
    if reason:
        suffix = f"{suffix}#{reason}"
    updated = replace(context, attempt=nextAttempt, attemptKey=suffix)
    _currentContext.set(updated)
    return updated


async def readPermissionVersionSafe(session: Any, *, datasourceId: int | None = None) -> int | None:
    """best-effort 读取权限策略版本（读失败 ⇒ None，不阻断主链路）。

    只对真实 ``AsyncSession`` 发查询：单测里的 MagicMock/AsyncMock 会话会记录
    ``execute`` 的 side_effect 序列，多发一条诊断查询会挤掉被测查询。
    """
    try:
        from sqlalchemy.ext.asyncio import AsyncSession

        if not isinstance(session, AsyncSession):
            return None
        from app.services.policy_version_service import readVersion

        return int(await readVersion(session, datasourceId=datasourceId))
    except Exception:  # noqa: BLE001 - 诊断字段，失败不阻断
        logger.debug("读取权限策略版本失败（按未知处理）", exc_info=True)
        return None


__all__ = [
    "CancellationSignal",
    "ENTRY_AGENT_ORCHESTRATION",
    "ENTRY_AGENT_RUNTIME",
    "ENTRY_API_DOC_QA",
    "ENTRY_API_KNOWLEDGE",
    "ENTRY_API_WIKI_QA",
    "ENTRY_CHAT_STREAM",
    "ENTRY_CHAT_SYNC",
    "ENTRY_INTERNAL",
    "EvidenceCollector",
    "EvidenceEntry",
    "ExecutionContext",
    "ExecutionCancelledError",
    "IDEMPOTENCY_NAMESPACE",
    "ROUTE_CANDIDATE",
    "ROUTE_LEGACY",
    "ROUTE_SHADOW",
    "beginAttempt",
    "cancelCurrentExecution",
    "clearExecutionContext",
    "collectEvidenceEntries",
    "currentExecutionContext",
    "currentExecutionIdString",
    "currentOrNewExecutionContext",
    "deterministicExecutionId",
    "enterExecutionContext",
    "executionScope",
    "isExecutionCancelled",
    "isShadowMode",
    "newExecutionContext",
    "raiseIfCancelled",
    "readPermissionVersionSafe",
    "recordEvidenceEntry",
    "resetExecutionContext",
    "routeModeOf",
    "stepExecutionScope",
    "updateExecutionContext",
    "watchDisconnectForCancellation",
]
