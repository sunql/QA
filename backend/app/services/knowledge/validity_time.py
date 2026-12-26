"""V1.5.2 · B1 INT-01：统一查询业务时点（``validityAt``）契约服务（**唯一口径**）。

为什么单独一层
--------------
「业务时点」在仓内被多条链路各自读取：对象知识面板读 ``_now()`` / ``_today()``、
文档检索（``searchProcurementDocuments``）调用 ``resolveEffectiveRelations`` 时
**从未传** ``validityAt``、统一语义查询缓存只带 ``today``（日期粒度）——
⇒ 同一请求里不同环节可能用不同的「此刻」，跨环节缓存也可能混用（任务书 Δ / T02 / T03）。

本模块是 **B 线维护的那一份统一时点服务**（向 A/D 提供）：

1. **解析唯一口径**（:func:`parseValidityAt`）：输入可为 ``datetime`` / ``date`` /
   ISO8601 字符串；**不带时区的时刻按签署的业务时区**（``Asia/Shanghai``）解释后再
   归一为 UTC 带时区（与 ``relation_validity.asUtc`` 的比较口径一致）——
   不臆造、不丢时区；
2. **一次请求只固定一次**（:func:`fixedRequestValidityAt`）：有执行上下文时写进
   ``ExecutionContext.shared``（计划阶段 / 回答阶段复用**同一时刻**）；无上下文时
   固定为本次调用时刻（UTC 带时区）；
3. **逐入口开关**（``KNOWLEDGE_RELATION_VALIDITY_ENTRIES``，默认空）：
   - 显式传入 ``validityAt`` ⇒ **总是生效**（调用方明确要求按该时点判定）；
   - 未显式传入 ⇒ 仅当入口在开关列表内时固定「当前时刻」并下传；否则返回
     ``None`` ⇒ **旧行为逐字不变**（关联有效期过滤不启用、旧替身测试不受影响）。
   入口 id 见 :data:`VALIDITY_TIME_ENTRIES`；清空 ⇒ 全部回旧行为（回退粒度 = 入口）。

协议版本：:data:`QUERY_TIME_PROTOCOL_VERSION`（写进下游契约与样例，不另立版本）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from app.domain.exceptions import ValidationError
from app.services.execution_context import (
    currentExecutionContext,
    updateExecutionContext,
)
from app.services.knowledge.relation_validity import (
    RELATION_VALIDITY_TIMEZONE,
    asUtc,
)

#: 统一查询时点契约的协议版本（下发给 A1 / B2 / B3 / D2）。
QUERY_TIME_PROTOCOL_VERSION = "v152-int01-query-time-v1"

#: 支持「默认固定请求时点」的入口 id（逐入口开关；与统一语义查询入口风格一致）。
VALIDITY_TIME_ENTRIES: tuple[str, ...] = (
    "chat",             # 问答（含计划 / 回答两阶段检索）
    "agent",            # Agent 工具（制度检索 / 合规 / 合同）
    "api",              # 采购文档检索 API
    "object_knowledge",  # 对象知识面板（ONT-04 /knowledge）
    "workbench",        # 工作台汇总 / 下钻（ONT-04 /instances /metrics）
    "canvas",           # 本体画布节点详情（ONT-07 /ontology/canvas/classes/{code}）
)

#: 逐入口开关环境变量（逗号分隔；默认空 ⇒ 旧行为）。
VALIDITY_TIME_ENTRIES_ENV = "KNOWLEDGE_RELATION_VALIDITY_ENTRIES"

#: 执行上下文 shared 键：一次请求固定一次业务时点。
CONTEXT_SHARED_KEY = "v152_int01.validityAt"


@dataclass(frozen=True, slots=True)
class QueryTimeContext:
    """一次请求的业务时点上下文（不可变）。

    Attributes:
        validityAt: 归一后的 UTC 带时区时刻（关联有效期判定的**唯一**输入）。
        timezone: 签署的业务时区（只用于「业务日」换算与对外说明）。
        businessDate: 该时刻在业务时区的当地日期（采购口径的「工厂当地日期」）。
        source: ``request``（调用方显式给出）或 ``now``（入口固定为当前时刻）。
    """

    validityAt: datetime
    timezone: str
    businessDate: date
    source: str


def validityTimeEntries() -> tuple[str, ...]:
    """当前开启「默认固定请求时点」的入口 id（``KNOWLEDGE_RELATION_VALIDITY_ENTRIES``）。"""
    raw = str(os.environ.get(VALIDITY_TIME_ENTRIES_ENV, "") or "")
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def validityTimeEnabled(entry: str) -> bool:
    """该入口是否开启默认固定请求时点（**逐入口**可关 ⇒ 回退粒度 = 入口）。"""
    return entry in validityTimeEntries()


def parseValidityAt(
    value: datetime | date | str,
    *,
    timezone: str = RELATION_VALIDITY_TIMEZONE,
) -> datetime:
    """把请求业务时点解析为 **UTC 带时区** 时刻（唯一口径；非法 ⇒ 422）。

    口径：
    - 带时区的 ``datetime`` / ISO 字符串 ⇒ 换算到 UTC；
    - **不带时区**的 ``datetime`` / ISO 字符串 ⇒ 按签署的业务时区
      （``Asia/Shanghai``）解释后换算到 UTC（保留时区语义，不臆造 UTC）；
    - 纯日期 ``YYYY-MM-DD`` ⇒ 该业务日 ``00:00:00``（业务时区）对应的 UTC 时刻。

    Raises:
        ValidationError: 无法解析为时刻/日期（HTTP 422；不静默忽略）。
    """
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, date):
        moment = datetime.combine(value, time.min)
    elif isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise ValidationError("validityAt 不得为空白")
        moment = _parseIsoMoment(raw)
    else:
        raise ValidationError("validityAt 必须为 ISO8601 时刻或日期")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=ZoneInfo(timezone))
    return moment.astimezone(UTC)


def _parseIsoMoment(raw: str) -> datetime:
    """ISO8601 字符串 ⇒ ``datetime``（纯日期按当日 0 点；非法 ⇒ ``ValidationError``）。"""
    normalized = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        pass
    try:
        parsedDate = date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(
            f"validityAt 格式不合法（需 ISO8601 时刻或日期）：{raw}"
        ) from exc
    return datetime.combine(parsedDate, time.min)


def businessDateOf(
    moment: datetime,
    *,
    timezone: str = RELATION_VALIDITY_TIMEZONE,
) -> date:
    """某 UTC 时刻在**签署业务时区**的当地日期（工厂当地日期口径）。"""
    return asUtc(moment).astimezone(ZoneInfo(timezone)).date()


def resolveQueryTime(
    validityAt: datetime | date | str | None = None,
    *,
    now: datetime | None = None,
    timezone: str = RELATION_VALIDITY_TIMEZONE,
) -> QueryTimeContext:
    """解析一次请求的统一业务时点上下文（显式给出优先，否则固定当前时刻）。"""
    if validityAt is not None:
        moment = parseValidityAt(validityAt, timezone=timezone)
        source = "request"
    else:
        moment = asUtc(now if now is not None else datetime.now(UTC))
        source = "now"
    return QueryTimeContext(
        validityAt=moment,
        timezone=timezone,
        businessDate=businessDateOf(moment, timezone=timezone),
        source=source,
    )


def fixedRequestValidityAt(*, now: datetime | None = None) -> datetime:
    """**一次请求固定一次**业务时点（有执行上下文 ⇒ 写入共享并复用）。

    计划阶段与回答阶段、同请求内的多次检索都读回同一个时刻 ⇒ 不出现
    「同一请求两个『此刻』」导致的行集漂移。
    """
    context = currentExecutionContext()
    if context is not None:
        cached = context.sharedGet(CONTEXT_SHARED_KEY)
        if isinstance(cached, str) and cached:
            return parseValidityAt(cached)
    moment = asUtc(now if now is not None else datetime.now(UTC))
    if context is not None:
        updated = context.withShared(CONTEXT_SHARED_KEY, moment.isoformat())
        updateExecutionContext(shared=updated.shared)
    return moment


def requestValidityAt(
    entry: str,
    explicit: datetime | date | str | None = None,
    *,
    now: datetime | None = None,
) -> datetime | None:
    """入口边界解析本次请求的业务时点。

    - ``explicit`` 给出 ⇒ 总是按它判定（显式优先，不看开关）；
    - 未给出且入口在开关列表内 ⇒ 固定当前时刻（一次请求只固定一次）；
    - 否则 ⇒ ``None``（调用方保持旧行为：不启用关联有效期过滤）。
    """
    if explicit is not None:
        return parseValidityAt(explicit)
    if validityTimeEnabled(entry):
        return fixedRequestValidityAt(now=now)
    return None


__all__ = [
    "CONTEXT_SHARED_KEY",
    "QUERY_TIME_PROTOCOL_VERSION",
    "VALIDITY_TIME_ENTRIES",
    "VALIDITY_TIME_ENTRIES_ENV",
    "QueryTimeContext",
    "businessDateOf",
    "fixedRequestValidityAt",
    "parseValidityAt",
    "requestValidityAt",
    "resolveQueryTime",
    "validityTimeEnabled",
    "validityTimeEntries",
]
