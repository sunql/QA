"""OPS-01 · V1.5.1 D 线 —— 运营指标的**聚合**（纯函数，无 IO）。

输入 = 一组不可变的 :class:`ExecutionFact`；输出 = 按维度分组的指标。

两条硬规则（贯穿本模块）：

1. **零分母 ⇒ 无数据**：比率型指标分母为 0 时 ``value = None`` 且
   ``state = "NO_DATA"``，**绝不返回 0**（0 会被读成「成功率 0%」）。
2. **可复算**：聚合只用执行事实里的字段，明细行与聚合行同源 ⇒ 任何人拿
   ``GET /ops-metrics/executions`` 的明细都能把 ``/summary`` 的数字复算一遍。

本模块不查库、不写库 ⇒ 可用纯单元测试覆盖。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from app.services.ops_metrics.facts import ExecutionFact, percentile
from app.services.ops_metrics.vocabulary import (
    CLASS_ANSWERED,
    CLASS_CANCELLED,
    CLASS_DEGRADED,
    CLASS_NO_ANSWER,
    CLASS_REJECTED,
    CLASS_UNKNOWN,
    DIMENSION_APPLICATION,
    DIMENSION_MODEL,
    DIMENSION_NONE,
    DIMENSION_PERIOD,
    DIMENSION_VERSION,
    METRIC_DEFINITIONS,
    METRIC_STATE_NO_DATA,
    METRIC_STATE_OK,
    RATIO_PRECISION,
    UNKNOWN_VALUE,
)

#: 分组明细的返回上限（避免一次响应过大；超出部分在响应里标 ``truncated``）。
MAX_GROUP_DETAIL = 200


@dataclass(frozen=True)
class MetricEntry:
    """一条指标（不可变）。"""

    key: str
    label: str
    numerator: int | None
    denominator: int | None
    value: float | None
    unit: str | None
    state: str

    def toDict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "numerator": self.numerator,
            "denominator": self.denominator,
            "value": self.value,
            "unit": self.unit,
            "state": self.state,
        }


@dataclass(frozen=True)
class GroupMetrics:
    """一个维度分组的聚合结果（不可变）。"""

    dimension: str
    dimension_value: str | None
    entries: tuple[MetricEntry, ...]
    execution_count: int

    def toDict(self) -> dict[str, Any]:
        return {
            "dimension": self.dimension,
            "dimensionValue": self.dimension_value,
            "executionCount": self.execution_count,
            "metrics": [entry.toDict() for entry in self.entries],
        }


def classifyExecution(fact: ExecutionFact) -> str:
    """执行分类（互斥；判定优先级见 ``vocabulary.py`` §2）。

    ``DEGRADED`` **只认执行侧显式降级契约**（A1 ``runContract.degradation``）；
    缺显式契约的历史执行**不推断为降级**（单列 ``degradationUnknownCount``）。
    """
    if fact.interrupted:
        return CLASS_CANCELLED
    if fact.answered and not fact.has_content:
        return CLASS_NO_ANSWER
    if not fact.answered and fact.model_call_count > 0:
        return CLASS_REJECTED
    if fact.degradation_known and fact.degradation_degraded:
        return CLASS_DEGRADED
    if fact.answered and fact.has_content:
        return CLASS_ANSWERED
    return CLASS_UNKNOWN


def groupKey(fact: ExecutionFact, dimension: str) -> str:
    """维度取值（缺失 ⇒ ``unknown``，**不编造**）。"""
    if dimension == DIMENSION_APPLICATION:
        return fact.app_key or UNKNOWN_VALUE
    if dimension == DIMENSION_VERSION:
        return str(fact.version_no) if fact.version_no is not None else UNKNOWN_VALUE
    if dimension == DIMENSION_MODEL:
        return fact.primary_model
    if dimension == DIMENSION_PERIOD:
        occurred = fact.occurred_at
        return occurred.date().isoformat() if occurred else UNKNOWN_VALUE
    return UNKNOWN_VALUE


def aggregate(
    facts: list[ExecutionFact],
    *,
    dimension: str = DIMENSION_NONE,
) -> list[GroupMetrics]:
    """按维度分组聚合（不可变结果）。

    ``dimension=none`` ⇒ 只有一个分组（``dimensionValue = None``）。
    """
    buckets: dict[str, list[ExecutionFact]] = {}
    order: list[str] = []
    for fact in facts:
        key = groupKey(fact, dimension)
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(fact)

    if dimension == DIMENSION_NONE:
        # 不分组时**恒有且仅有一个**分组（即使范围为空）⇒ 零分母时前端仍能
        # 拿到「无数据」的比率，而不是拿到空列表当成「没有指标」。
        return [_buildGroup(dimension, None, facts)]

    return [_buildGroup(dimension, key, buckets[key]) for key in order]


def _buildGroup(
    dimension: str,
    dimensionValue: str | None,
    facts: list[ExecutionFact],
) -> GroupMetrics:
    """构建一个分组的指标集合。"""
    classes = [classifyExecution(fact) for fact in facts]
    executionCount = len(facts)
    answeredCount = classes.count(CLASS_ANSWERED) + classes.count(CLASS_DEGRADED)
    noAnswerCount = classes.count(CLASS_NO_ANSWER)
    cancelledCount = classes.count(CLASS_CANCELLED)
    rejectedCount = classes.count(CLASS_REJECTED)
    degradedCount = classes.count(CLASS_DEGRADED)
    degradationKnownCount = sum(1 for fact in facts if fact.degradation_known)
    degradationUnknownCount = executionCount - degradationKnownCount
    activeUsers = len({fact.user_id for fact in facts if fact.user_id})
    retrievalHits = sum(1 for fact in facts if fact.has_citations)
    sqlAttempted = sum(1 for fact in facts if fact.has_sql)
    sqlSucceeded = sum(
        1 for fact in facts if fact.has_sql and fact.has_content and not fact.interrupted
    )
    latencies = [fact.latency_ms for fact in facts if fact.latency_ms is not None]
    modelCalls = sum(fact.model_call_count for fact in facts)
    retriedExecutions = sum(1 for fact in facts if fact.model_call_count > 1)
    totalTokens = sum(fact.total_tokens for fact in facts)
    totalCost = sum((fact.total_cost for fact in facts), Decimal("0"))

    entries: list[MetricEntry] = [
        _countEntry("questionCount", executionCount, executionCount),
        _countEntry("activeUsers", activeUsers, executionCount),
        _countEntry("answeredCount", answeredCount, executionCount),
        _countEntry("noAnswerCount", noAnswerCount, executionCount),
        _countEntry("cancelledCount", cancelledCount, executionCount),
        _countEntry("rejectedCount", rejectedCount, executionCount),
        _countEntry("degradedCount", degradedCount, executionCount),
        _countEntry("degradationKnownCount", degradationKnownCount, executionCount),
        _countEntry("degradationUnknownCount", degradationUnknownCount, executionCount),
        _ratioEntry("retrievalHitRate", retrievalHits, executionCount),
        _ratioEntry("sqlSuccessRate", sqlSucceeded, sqlAttempted),
        _percentileEntry("responseTimeP50Ms", latencies, 0.50),
        _percentileEntry("responseTimeP95Ms", latencies, 0.95),
        _countEntry("modelCallCount", modelCalls, executionCount),
        _countEntry("retriedExecutionCount", retriedExecutions, executionCount),
        _countEntry("totalTokens", totalTokens, executionCount),
        _costEntry("totalCost", totalCost, executionCount),
    ]
    return GroupMetrics(
        dimension=dimension,
        dimension_value=dimensionValue,
        entries=tuple(entries),
        execution_count=executionCount,
    )


def _labelOf(key: str) -> str:
    for definition in METRIC_DEFINITIONS:
        if definition.key == key:
            return definition.label
    return key


def _unitOf(key: str) -> str | None:
    for definition in METRIC_DEFINITIONS:
        if definition.key == key:
            return definition.unit
    return None


def _countEntry(key: str, numerator: int, denominator: int) -> MetricEntry:
    """计数型指标（分母只是参考口径，不是比率）。"""
    return MetricEntry(
        key=key,
        label=_labelOf(key),
        numerator=numerator,
        denominator=denominator,
        value=float(numerator),
        unit=_unitOf(key),
        state=METRIC_STATE_OK,
    )


def _costEntry(key: str, cost: Decimal, denominator: int) -> MetricEntry:
    """成本（保留 6 位小数；用 float 承载只是传输，聚合源是 Decimal）。"""
    return MetricEntry(
        key=key,
        label=_labelOf(key),
        numerator=None,
        denominator=denominator,
        value=float(cost),
        unit=_unitOf(key),
        state=METRIC_STATE_OK,
    )


def _ratioEntry(key: str, numerator: int, denominator: int) -> MetricEntry:
    """比率型指标（**零分母 ⇒ 无数据**）。"""
    if denominator <= 0:
        return MetricEntry(
            key=key,
            label=_labelOf(key),
            numerator=numerator,
            denominator=denominator,
            value=None,
            unit=_unitOf(key),
            state=METRIC_STATE_NO_DATA,
        )
    value = round(numerator / denominator * 100, RATIO_PRECISION)
    return MetricEntry(
        key=key,
        label=_labelOf(key),
        numerator=numerator,
        denominator=denominator,
        value=value,
        unit=_unitOf(key),
        state=METRIC_STATE_OK,
    )


def _percentileEntry(key: str, values: list[int], fraction: float) -> MetricEntry:
    """分位数指标（**无样本 ⇒ 无数据**）。"""
    computed = percentile(values, fraction)
    if computed is None:
        return MetricEntry(
            key=key,
            label=_labelOf(key),
            numerator=None,
            denominator=len(values),
            value=None,
            unit=_unitOf(key),
            state=METRIC_STATE_NO_DATA,
        )
    return MetricEntry(
        key=key,
        label=_labelOf(key),
        numerator=None,
        denominator=len(values),
        value=round(computed, RATIO_PRECISION),
        unit=_unitOf(key),
        state=METRIC_STATE_OK,
    )


def executionDetail(
    fact: ExecutionFact,
    *,
    classification: str,
) -> dict[str, Any]:
    """执行明细行（**脱敏**：不含任何正文 / 原文）。

    明细是聚合的同源依据 ⇒ 运营方可用它复算 ``/summary`` 的每个数字。
    """
    return {
        "executionId": fact.execution_id,
        "runId": fact.run_id,
        "sessionId": fact.session_id,
        "userId": fact.user_id,
        "occurredAt": fact.occurred_at.isoformat() if fact.occurred_at else None,
        "classification": classification,
        "latencyMs": fact.latency_ms,
        "hasSql": fact.has_sql,
        "hasCitations": fact.has_citations,
        "routingLayer": fact.routing_layer,
        "semanticReleaseId": fact.semantic_release_id,
        "applicationId": fact.application_id,
        "appKey": fact.app_key,
        "versionNo": fact.version_no,
        "runStatus": fact.run_status,
        "errorCode": fact.error_code,
        "modelCallCount": fact.model_call_count,
        "primaryModel": fact.primary_model,
        "totalTokens": fact.total_tokens,
        "totalCost": str(fact.total_cost),
        # 显式降级口径（历史未知 ⇒ degraded=None + degradationKnown=False）。
        "degraded": fact.degradation_degraded if fact.degradation_known else None,
        "degradationKnown": fact.degradation_known,
        "degradationReasons": list(fact.degradation_reasons),
    }


def periodKey(occurred_at: Any) -> str:
    """期间键（YYYY-MM-DD）。"""
    if isinstance(occurred_at, date) and not isinstance(occurred_at, str):
        return occurred_at.isoformat()
    return UNKNOWN_VALUE
