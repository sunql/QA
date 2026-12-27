"""OPS-01 · V1.5.1 D 线 —— 同一题目的**版本对比**（重放前后）。

回答「修完之后到底变好了没有」：拿**同一条题目**（``sample_key`` 相同）的两次
执行做逐字段对照。

**只读**：本模块不写库；数据来自 :mod:`app.services.ops_metrics.facts` 的执行
事实 ⇒ 与运营指标同一套口径（不会出现「看板一种数、对比另一种数」）。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.services.ops_metrics.aggregate import classifyExecution
from app.services.ops_metrics.facts import ExecutionFact


def _snapshot(fact: ExecutionFact) -> dict[str, Any]:
    """一次执行的对比快照（脱敏：不含正文）。"""
    classification = classifyExecution(fact)
    return {
        "executionId": fact.execution_id,
        "runId": fact.run_id,
        "classification": classification,
        "latencyMs": fact.latency_ms,
        "primaryModel": fact.primary_model,
        "modelCallCount": fact.model_call_count,
        "totalTokens": fact.total_tokens,
        "totalCost": str(fact.total_cost),
        "routingLayer": fact.routing_layer,
        "semanticReleaseId": fact.semantic_release_id,
        "applicationId": fact.application_id,
        "versionNo": fact.version_no,
        "hasSql": fact.has_sql,
        "hasCitations": fact.has_citations,
        "runStatus": fact.run_status,
        "errorCode": fact.error_code,
        "degraded": fact.degradation_degraded if fact.degradation_known else None,
        "degradationKnown": fact.degradation_known,
        "degradationReasons": list(fact.degradation_reasons),
    }


def compareExecutions(
    before: ExecutionFact,
    after: ExecutionFact,
) -> dict[str, Any]:
    """对比两次执行（不可变新对象）。

    ``delta`` 只给**可做差**的量（耗时 / Token / 成本 / 调用次数）；分类变化
    单列 ``classificationChanged``（分类是枚举，不能做差）。
    """
    beforeSnapshot = _snapshot(before)
    afterSnapshot = _snapshot(after)
    return {
        "before": beforeSnapshot,
        "after": afterSnapshot,
        "delta": {
            "latencyMs": _deltaInt(
                before.latency_ms, after.latency_ms
            ),
            "totalTokens": _deltaInt(before.total_tokens, after.total_tokens),
            "modelCallCount": _deltaInt(
                before.model_call_count, after.model_call_count
            ),
            "totalCost": _deltaCost(before.total_cost, after.total_cost),
        },
        "classificationChanged": (
            beforeSnapshot["classification"] != afterSnapshot["classification"]
        ),
    }


def _deltaInt(before: int | None, after: int | None) -> int | None:
    """整数差（任一侧缺失 ⇒ 未知，不做差）。"""
    if before is None or after is None:
        return None
    return after - before


def _deltaCost(before: Decimal, after: Decimal) -> str | None:
    """成本差（字符串承载，避免浮点误差；任一侧缺失 ⇒ 未知）。"""
    return str(after - before)
