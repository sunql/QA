"""OPS-01 · V1.5.1 D 线 —— 运营指标的**事实读取**（只读）。

本模块只做一件事：把散落在三张表里的事实读成**不可变的执行事实**
（``ExecutionFact``），供聚合层按统一口径计算。

## 事实来源（全部只读）

| 来源 | 提供的事实 |
|---|---|
| ``session_message``（assistant 行） | 执行号、会话、用户、耗时、正文、SQL、引用、路由层、语义发布号 |
| ``session_token_usage`` | 每次真实模型调用（模型、Token、成本、耗时） |
| ``ai_application_run`` | 应用、应用版本、运行状态、错误码、显式降级契约（``result.runContract.degradation``） |

## 为什么不用 JOIN 一把梭

三个来源的**执行号列类型不同**（UUID ↔ 文本），且粒度不同（一次执行 ↔ 多次
调用）⇒ 直接 JOIN 会把「一次执行多次调用」放大成多行，**问答量会被算重**。
本模块先各自读取、再在 Python 侧按执行号归并 ⇒ 去重键唯一（``execution_id``）。

## 窗口口径

每个来源按**自己的时间列**落在 ``[from, to]`` 窗口内筛选，然后按执行号归并；
归并后该执行的发生时间取「窗口内最早的消息时间」或「窗口内最早的调用时间」。
⇒ 窗口边界上「消息在窗口外、调用在窗口内」的执行会被计入（按调用计），
这是**已知且写明**的口径（口径见 ``vocabulary.py`` §1）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import AiApplicationRun
from app.domain.models import SessionMessage, SessionTokenUsage

#: 单次扫描最多读取的执行数（**有界查询**：不把整库拉进内存）。
MAX_EXECUTION_SCAN = 5000

#: 单次扫描最多读取的模型调用流水行数。
MAX_ATTEMPT_SCAN = 20000


@dataclass(frozen=True)
class AttemptFact:
    """一次真实模型调用（不可变）。"""

    model_name: str
    model_config_id: int | None
    total_tokens: int
    cost: Decimal
    cost_source: str | None
    purpose: str | None
    request_time: datetime

    def toDict(self) -> dict[str, Any]:
        return {
            "modelName": self.model_name,
            "modelConfigId": self.model_config_id,
            "totalTokens": self.total_tokens,
            "cost": str(self.cost),
            "costSource": self.cost_source,
            "purpose": self.purpose,
        }


@dataclass(frozen=True)
class ExecutionFact:
    """一次问答执行的事实（不可变）。

    ``answered`` = 是否存在 assistant 行；``has_content`` = 正文是否非空。
    二者不同 ⇒ 「无回答」（有行、无正文）与「拒绝」（连行都没有）可区分。
    """

    execution_id: str
    session_id: str | None = None
    #: 应用运行号（``ai_application_run.run_id``；APP-02 关联键，无运行则 None）。
    run_id: str | None = None
    user_id: str | None = None
    occurred_at: datetime | None = None
    latency_ms: int | None = None
    answered: bool = False
    has_content: bool = False
    interrupted: bool = False
    has_sql: bool = False
    has_citations: bool = False
    routing_layer: str | None = None
    semantic_release_id: int | None = None
    application_id: int | None = None
    app_key: str | None = None
    version_no: int | None = None
    run_status: str | None = None
    error_code: str | None = None
    #: 执行侧**显式**降级契约（A1 ``runContract.degradation``）：
    #: ``degradation_known=False`` = 无显式契约（历史数据 / 非应用运行）
    #: ⇒ 单列「未知」，**不推断为降级**（替换旧的 ``semantic_release_id`` 代理口径）。
    degradation_known: bool = False
    degradation_degraded: bool = False
    degradation_reasons: tuple[str, ...] = ()
    attempts: tuple[AttemptFact, ...] = field(default_factory=tuple)

    @property
    def model_call_count(self) -> int:
        """真实模型调用次数。"""
        return len(self.attempts)

    @property
    def total_tokens(self) -> int:
        return sum(attempt.total_tokens for attempt in self.attempts)

    @property
    def total_cost(self) -> Decimal:
        return sum((attempt.cost for attempt in self.attempts), Decimal("0"))

    @property
    def primary_model(self) -> str:
        """归属模型（调用次数最多者；并列时按模型名升序取第一个）。

        ⇒ 「按模型分组后的执行数之和 = 执行总数」恒成立（分组可复算）。
        """
        if not self.attempts:
            return "unknown"
        counts: dict[str, int] = {}
        for attempt in self.attempts:
            name = attempt.model_name or "unknown"
            counts[name] = counts.get(name, 0) + 1
        best = max(counts.values())
        return sorted(name for name, count in counts.items() if count == best)[0]


def percentile(values: list[int], fraction: float) -> float | None:
    """线性插值分位数（numpy 默认口径）；无样本 ⇒ ``None``（无数据）。

    不用 ``statistics.quantiles``：它在样本数 < 2 时抛异常，且不同 Python
    版本的插值口径会漂 ⇒ 运营数字必须**跨版本可复算**。
    """
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = fraction * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return float(ordered[low])
    weight = rank - low
    return ordered[low] + (ordered[high] - ordered[low]) * weight


def _executionKey(value: Any) -> str | None:
    """执行号归一化为字符串（UUID 与文本两种来源共用一个去重键）。"""
    if value is None:
        return None
    return str(value)


def explicitDegradation(result: Any) -> tuple[bool, bool, tuple[str, ...]]:
    """读取执行侧**显式**降级契约（A1 ``runContract.degradation``）。

    返回 ``(known, degraded, reasons)``：
    - ``known=False``：结果里没有契约 / 契约标 ``unknown`` / ``degradation.known``
      不是 ``True`` ⇒ **历史未知**（不冒充未降级，也不推断为降级）；
    - ``known=True``：``degraded`` 与 ``reasons`` 取自执行侧显式记录。

    本函数**只读**，不修改入参。
    """
    if not isinstance(result, dict):
        return False, False, ()
    contract = result.get("runContract")
    if not isinstance(contract, dict) or contract.get("unknown") is True:
        return False, False, ()
    degradation = contract.get("degradation")
    if not isinstance(degradation, dict) or degradation.get("known") is not True:
        return False, False, ()
    rawDegraded = degradation.get("degraded")
    if not isinstance(rawDegraded, bool):
        # known=true 但 degraded 不是布尔（契约残缺）⇒ 仍按未知，不冒充未降级。
        return False, False, ()
    degraded = rawDegraded
    rawReasons = degradation.get("reasons")
    reasons = (
        tuple(str(item) for item in rawReasons if isinstance(item, str) and item)
        if isinstance(rawReasons, list)
        else ()
    )
    return True, degraded, reasons


async def loadExecutionFacts(
    session: AsyncSession,
    *,
    period_from: datetime | None = None,
    period_to: datetime | None = None,
    user_ids: tuple[str, ...] | None = None,
    application_ids: tuple[int, ...] | None = None,
    version_nos: tuple[int, ...] | None = None,
    models: tuple[str, ...] | None = None,
) -> list[ExecutionFact]:
    """读取范围内的执行事实（**不可变**列表）。

    过滤在**读取阶段**收敛（不先取全量再裁剪）：
    - ``user_ids``：会话归属用户（受限运营账号只看自己的）；
    - ``application_ids`` / ``version_nos``：应用与应用版本；
    - ``models``：按归属模型过滤（模型归属依赖尝试 ⇒ 先归并再过滤）。

    ``models`` 过滤在归并之后执行（因为「归属模型」是尝试的派生属性），
    其余过滤在 SQL 层完成。
    """
    messageRows = await _loadMessages(
        session,
        period_from=period_from,
        period_to=period_to,
        user_ids=user_ids,
    )
    scopedSessions: tuple[str, ...] | None = None
    if user_ids:
        # **受限范围必须同时收敛「调用流水」与「应用运行」**：
        # 只过滤消息行不够 —— 别人的会话里发生的模型调用仍会被归并成一个执行
        # ⇒ 非 admin 会看到别人的执行（越权）。流水表没有 user_id，只能靠
        # 会话归属收敛（fail-closed：拿不到归属的执行对受限账号不可见）。
        scopedSessions = await _loadScopedSessions(session, user_ids=user_ids)
    attemptRows = await _loadAttempts(
        session,
        period_from=period_from,
        period_to=period_to,
        session_ids=scopedSessions,
    )
    runRows = await _loadApplicationRuns(
        session,
        period_from=period_from,
        period_to=period_to,
        application_ids=application_ids,
        version_nos=version_nos,
        user_ids=user_ids,
    )

    facts = _mergeFacts(messageRows, attemptRows, runRows)
    if application_ids:
        allowed = set(application_ids)
        facts = [
            fact
            for fact in facts
            if fact.application_id is not None and fact.application_id in allowed
        ]
    if version_nos:
        allowedVersions = set(version_nos)
        facts = [
            fact
            for fact in facts
            if fact.version_no is not None and fact.version_no in allowedVersions
        ]
    if models:
        allowedModels = {name or "unknown" for name in models}
        facts = [fact for fact in facts if fact.primary_model in allowedModels]
    return facts


async def _loadMessages(
    session: AsyncSession,
    *,
    period_from: datetime | None,
    period_to: datetime | None,
    user_ids: tuple[str, ...] | None,
) -> list[tuple[Any, ...]]:
    """读取 assistant 行事实（已存在的执行号才有效）。"""
    stmt = select(
        SessionMessage.execution_id,
        SessionMessage.session_id,
        SessionMessage.user_id,
        SessionMessage.content,
        SessionMessage.sql_generated,
        SessionMessage.latency_ms,
        SessionMessage.interrupted,
        SessionMessage.citations,
        SessionMessage.routing_layer,
        SessionMessage.semantic_release_id,
        SessionMessage.created_time,
    ).where(SessionMessage.role == "assistant")
    stmt = stmt.where(SessionMessage.execution_id.isnot(None))
    if period_from is not None:
        stmt = stmt.where(SessionMessage.created_time >= period_from)
    if period_to is not None:
        stmt = stmt.where(SessionMessage.created_time <= period_to)
    if user_ids:
        stmt = stmt.where(SessionMessage.user_id.in_(user_ids))
    stmt = stmt.order_by(SessionMessage.created_time).limit(MAX_EXECUTION_SCAN)
    return [tuple(row) for row in (await session.execute(stmt)).all()]


async def _loadScopedSessions(
    session: AsyncSession,
    *,
    user_ids: tuple[str, ...],
) -> tuple[str, ...]:
    """受限范围下的**会话白名单**（按 ``session_message.user_id`` 收敛）。"""
    if not user_ids:
        return ()
    stmt = select(SessionMessage.session_id).where(
        SessionMessage.user_id.in_(user_ids)
    )
    rows = (await session.execute(stmt)).all()
    return tuple(sorted({row[0] for row in rows if row[0]}))


async def _loadAttempts(
    session: AsyncSession,
    *,
    period_from: datetime | None,
    period_to: datetime | None,
    session_ids: tuple[str, ...] | None = None,
) -> list[tuple[Any, ...]]:
    """读取模型调用流水（按执行号归并前的原始行）。"""
    stmt = select(
        SessionTokenUsage.execution_id,
        SessionTokenUsage.model_name,
        SessionTokenUsage.model_config_id,
        SessionTokenUsage.total_tokens,
        SessionTokenUsage.cost,
        SessionTokenUsage.cost_source,
        SessionTokenUsage.purpose,
        SessionTokenUsage.request_time,
    ).where(SessionTokenUsage.execution_id.isnot(None))
    if period_from is not None:
        stmt = stmt.where(SessionTokenUsage.request_time >= period_from)
    if period_to is not None:
        stmt = stmt.where(SessionTokenUsage.request_time <= period_to)
    if session_ids is not None:
        if not session_ids:
            return []
        stmt = stmt.where(SessionTokenUsage.session_id.in_(session_ids))
    stmt = stmt.order_by(SessionTokenUsage.request_time).limit(MAX_ATTEMPT_SCAN)
    return [tuple(row) for row in (await session.execute(stmt)).all()]


async def _loadApplicationRuns(
    session: AsyncSession,
    *,
    period_from: datetime | None,
    period_to: datetime | None,
    application_ids: tuple[int, ...] | None,
    version_nos: tuple[int, ...] | None,
    user_ids: tuple[str, ...] | None = None,
) -> list[tuple[Any, ...]]:
    """读取应用运行事实（应用 / 版本 / 运行状态 / 错误码）。"""
    stmt = select(
        AiApplicationRun.execution_id,
        AiApplicationRun.application_id,
        AiApplicationRun.app_key,
        AiApplicationRun.version_no,
        AiApplicationRun.status,
        AiApplicationRun.error_code,
        AiApplicationRun.principal,
        # A1 统一响应契约（``result.runContract.degradation``）：显式降级来源。
        AiApplicationRun.result,
        # APP-02 运行关联键（RunRead.runId）：统计明细 / 导出 / 追踪共用。
        AiApplicationRun.run_id,
    )
    if period_from is not None:
        stmt = stmt.where(AiApplicationRun.created_time >= period_from)
    if period_to is not None:
        stmt = stmt.where(AiApplicationRun.created_time <= period_to)
    if application_ids:
        stmt = stmt.where(AiApplicationRun.application_id.in_(application_ids))
    if version_nos:
        stmt = stmt.where(AiApplicationRun.version_no.in_(version_nos))
    if user_ids is not None:
        if not user_ids:
            return []
        stmt = stmt.where(AiApplicationRun.principal.in_(user_ids))
    stmt = stmt.order_by(AiApplicationRun.created_time).limit(MAX_EXECUTION_SCAN)
    return [tuple(row) for row in (await session.execute(stmt)).all()]


def _mergeFacts(
    messageRows: list[tuple[Any, ...]],
    attemptRows: list[tuple[Any, ...]],
    runRows: list[tuple[Any, ...]],
) -> list[ExecutionFact]:
    """把三个来源按执行号归并成不可变执行事实列表。

    **只增不改**：每个执行号聚合出**一份**事实（重复消息行取第一条，
    重复运行行取第一条），不修改任何入参。
    """
    messages: dict[str, tuple[Any, ...]] = {}
    for row in messageRows:
        key = _executionKey(row[0])
        if key is not None and key not in messages:
            messages[key] = row

    attempts: dict[str, list[AttemptFact]] = {}
    attemptTimes: dict[str, datetime] = {}
    for row in attemptRows:
        key = _executionKey(row[0])
        if key is None:
            continue
        attempt = AttemptFact(
            model_name=row[1] or "unknown",
            model_config_id=row[2],
            total_tokens=int(row[3] or 0),
            cost=Decimal(str(row[4] or 0)),
            cost_source=row[5],
            purpose=row[6],
            request_time=row[7],
        )
        attempts.setdefault(key, []).append(attempt)
        current = attemptTimes.get(key)
        if current is None or attempt.request_time < current:
            attemptTimes[key] = attempt.request_time

    runs: dict[str, tuple[Any, ...]] = {}
    for row in runRows:
        key = _executionKey(row[0])
        if key is not None and key not in runs:
            runs[key] = row

    keys = set(messages) | set(attempts) | set(runs)
    facts: list[ExecutionFact] = []
    for key in sorted(keys):
        facts.append(
            _buildFact(
                key,
                messages.get(key),
                tuple(attempts.get(key, ())),
                attemptTimes.get(key),
                runs.get(key),
            )
        )
    return facts


def _buildFact(
    execution_id: str,
    message: tuple[Any, ...] | None,
    attempts: tuple[AttemptFact, ...],
    attempt_time: datetime | None,
    run: tuple[Any, ...] | None,
) -> ExecutionFact:
    """由三份来源拼出一份执行事实（不可变）。"""
    if message is not None:
        (
            _executionId,
            sessionId,
            userId,
            content,
            sqlGenerated,
            latencyMs,
            interrupted,
            citations,
            routingLayer,
            semanticReleaseId,
            createdTime,
        ) = message
        occurred = createdTime
        answered = True
        hasContent = bool(content and content.strip())
        hasSql = bool(sqlGenerated and sqlGenerated.strip())
        hasCitations = bool(citations)
    else:
        sessionId = None
        userId = None
        occurred = None
        answered = False
        hasContent = False
        hasSql = False
        hasCitations = False
        latencyMs = None
        interrupted = False
        routingLayer = None
        semanticReleaseId = None

    if occurred is None:
        occurred = attempt_time

    applicationId = None
    appKey = None
    versionNo = None
    runStatus = None
    errorCode = None
    runId = None
    degradationKnown = False
    degradationDegraded = False
    degradationReasons: tuple[str, ...] = ()
    if run is not None:
        applicationId = run[1]
        appKey = run[2]
        versionNo = run[3]
        runStatus = run[4]
        errorCode = run[5]
        if userId is None:
            userId = run[6]
        degradationKnown, degradationDegraded, degradationReasons = (
            explicitDegradation(run[7])
        )
        runId = run[8] if len(run) > 8 else None

    return ExecutionFact(
        execution_id=execution_id,
        session_id=sessionId,
        run_id=runId,
        user_id=userId,
        occurred_at=occurred,
        latency_ms=latencyMs,
        answered=answered,
        has_content=hasContent,
        interrupted=bool(interrupted),
        has_sql=hasSql,
        has_citations=hasCitations,
        routing_layer=routingLayer,
        semantic_release_id=semanticReleaseId,
        application_id=applicationId,
        app_key=appKey,
        version_no=versionNo,
        run_status=runStatus,
        error_code=errorCode,
        degradation_known=degradationKnown,
        degradation_degraded=degradationDegraded,
        degradation_reasons=degradationReasons,
        attempts=attempts,
    )
