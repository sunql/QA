"""P1-02 统一知识服务 —— **预算与扩召**单测（T04）。

判据要点：
1. **扩召倍数**：默认先取 ``EXPANSION_FACTOR`` 倍 topK（任务书 T04 建议 5 倍）；
2. **预算封顶**：预算耗尽 ⇒ **显式标记不完整**，**不许无限翻页**；
3. **扩召不扩大权限**：扩召只改**取数条数**，不改任何可见范围（口径由调用方保证）；
4. **稳定**：同一入参 ⇒ 同一结果（可复跑）。

纯函数（无 IO）⇒ 不需要真实 PG。
"""

from __future__ import annotations

import pytest

from app.services.knowledge.budget import (
    EXPANSION_FACTOR,
    MAX_EXPANSION_FACTOR,
    BudgetPlan,
    planExpansion,
)


def test_expansionFactorIsFiveByDefault() -> None:
    """任务书 T04：建议先取 5 倍 topK。"""
    assert EXPANSION_FACTOR == 5


def test_planUsesFiveTimesTopK() -> None:
    plan = planExpansion(topK=3)

    assert plan.topK == 3
    assert plan.fetchK == 15  # 3 * 5
    assert plan.expansionFactor == 5
    assert plan.isExpanded is True


def test_planDoesNotExpandWhenBudgetHasNoHeadroom() -> None:
    """预算 == topK ⇒ 没有扩召余地 ⇒ 只取 topK 条。

    ⚠️ 此时 ``budgetExhausted`` 为 **True**：预算把「本想扩召取 15 条」压成了 3 条
    ⇒ 结果**可能不完整**（过滤掉的条目可能不止 3 条）⇒ 必须显式标记，不能静默截断。
    """
    plan = planExpansion(topK=3, budget=3)

    assert plan.fetchK == 3
    assert plan.isExpanded is False
    assert plan.budgetExhausted is True
    assert plan.incompleteReason is not None


def test_planCapsFetchByBudget() -> None:
    """预算封顶 ⇒ 取数条数**不超过**预算。"""
    plan = planExpansion(topK=10, budget=7)

    assert plan.fetchK == 7
    assert plan.budgetExhausted is True


def test_planClampsExpansionFactor() -> None:
    """扩召倍数有上限 ⇒ 不许无限扩。"""
    plan = planExpansion(topK=2, expansionFactor=999)

    assert plan.expansionFactor == MAX_EXPANSION_FACTOR
    assert plan.fetchK == 2 * MAX_EXPANSION_FACTOR


def test_planRejectsNonPositiveTopK() -> None:
    with pytest.raises(ValueError):
        planExpansion(topK=0)


def test_planRejectsNegativeBudget() -> None:
    with pytest.raises(ValueError):
        planExpansion(topK=3, budget=-1)


def test_planIsDeterministic() -> None:
    """同一入参 ⇒ 同一结果（可复跑 ⇒ 金标可复跑）。"""
    first = planExpansion(topK=4, budget=100)
    second = planExpansion(topK=4, budget=100)

    assert first == second


def test_budgetPlanIsImmutable() -> None:
    """不可变数据（仓内硬约束）。"""
    plan = planExpansion(topK=3)

    with pytest.raises(Exception):
        plan.topK = 5  # type: ignore[misc]


def test_budgetPlanExposesIncompleteReasonWhenExhausted() -> None:
    """预算耗尽 ⇒ 有明确的「不完整」理由（不是静默截断）。"""
    plan = planExpansion(topK=10, budget=4)

    assert plan.budgetExhausted is True
    assert plan.incompleteReason is not None


def test_budgetPlanHasNoIncompleteReasonWhenWithinBudget() -> None:
    plan = planExpansion(topK=3, budget=100)

    assert plan.budgetExhausted is False
    assert plan.incompleteReason is None


def test_budgetPlanDefaultBudget() -> None:
    """缺省预算 = topK × 扩召倍数（自洽：刚好够扩召一轮）。"""
    plan = planExpansion(topK=4)

    assert plan.budget == 20
    assert isinstance(plan, BudgetPlan)
