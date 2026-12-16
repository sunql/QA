"""P1-02 统一知识服务 —— **检索预算与扩召**（T04）。

为什么要有这个模块
------------------
任务书 T04：「无法下推对象约束时从可授权候选中分批扩召，建议先取 5 倍 topK、
按预算封顶」；完成判据：「预算耗尽**显式标记不完整**，不无限翻页」。

现状的缺口
----------
* 既有 `knowledge/document_search.py` 的文档检索是**先取后滤**（Milvus 侧不支持
  按业务维度过滤 ⇒ 先按 topK 取回再内存过滤）⇒ 过滤后条数**可能少于 topK**，
  且**没有任何机制**去补齐这个缺口；
* 既有 `knowledge/facade.py` 的四路编排**各自**按 `topK` 取数，没有跨路的取数预算
  ⇒ 「一次查询最多读多少」这件事**没有单点事实**。

三条纪律
--------
1. **扩召只改取数条数，不改可见范围**：扩召倍数作用于 `topK`，
   权限/版本过滤**在扩召之后照常执行** ⇒ 「扩召不扩大权限」由构造保证
   （本模块**不接触**任何过滤逻辑）。
2. **预算封顶 ⇒ 显式不完整**：预算用尽时 `budgetExhausted=True` 且
   `incompleteReason` 有值 ⇒ 调用方**能**把「结果不完整」透出去，
   **不许**静默截断（静默截断会被误读成「就这些内容」）。
3. **有上限**：扩召倍数封顶（`MAX_EXPANSION_FACTOR`）⇒ 不许无限翻页。

纯函数（无 IO）⇒ 可直接单测，且**同一入参必得同一结果**（金标可复跑的前提）。
"""

from __future__ import annotations

from dataclasses import dataclass

#: 默认扩召倍数（任务书 T04 建议：先取 5 倍 topK）。
EXPANSION_FACTOR = 5

#: 扩召倍数上限（防「无限翻页」）。
MAX_EXPANSION_FACTOR = 20

#: 扩召**轮数**上限（分批扩召：窗口翻倍，最多这么多轮）。
#: ⚠️ V1.3 A01 review L3：默认预算必须**留出这么多轮的余地**
#: ⇒ 否则第二轮扩召不可达（`hasHeadroom` 成了死代码，X01 也测不到）。
MAX_EXPANSION_ROUNDS = 3

#: 取数条数上限（对齐既有 `document_search` 的 `min(topK, 50)` 口径）。
MAX_FETCH_K = 50


@dataclass(frozen=True, slots=True)
class BudgetPlan:
    """一次检索的**取数预算**（一次查询内所有路共用这一份口径）。

    Attributes:
        topK: 最终交付给调用方的条数上限。
        fetchK: **第一轮取数**条数（= 扩召后的条数，≤ 预算）。
        expansionFactor: 实际使用的扩召倍数。
        budget: 本次允许的取数**上限**（**扩召可达的最大窗口**）。
            ⚠️ V1.3 A01 起语义微调：预算不再只封顶「取多少」，还表示
            「最多能扩召到多大的窗口」⇒ 编排层可以在预算内**分批扩召**
            （窗口翻倍），预算用尽 ⇒ 显式不完整。
        budgetExhausted: 是否因预算封顶而**未能取满**计划条数。
        incompleteReason: 不完整原因（`budgetExhausted` 时有值，否则 `None`）。
        isExpanded: 是否发生了扩召（`fetchK > topK`）。
    """

    topK: int
    fetchK: int
    expansionFactor: int
    budget: int
    budgetExhausted: bool
    incompleteReason: str | None = None

    @property
    def isExpanded(self) -> bool:
        """是否发生了扩召。"""
        return self.fetchK > self.topK

    @property
    def hasHeadroom(self) -> bool:
        """预算是否留有**扩召余地**（`budget > fetchK` ⇒ 还能再扩一轮）。"""
        return self.budget > self.fetchK


def planExpansion(
    topK: int,
    *,
    budget: int | None = None,
    expansionFactor: int = EXPANSION_FACTOR,
) -> BudgetPlan:
    """算出这一轮**取多少条**（扩召 + 预算封顶）。

    Args:
        topK: 最终交付条数上限（≥1）。
        budget: 本次取数**上限**；`None` ⇒ 缺省 ``topK × expansionFactor``
            （自洽：刚好够扩召一轮）。
            ⚠️ V1.3 A01：显式传**大于**计划值的预算 ⇒ 留出**扩召余地**
            （编排层可在预算内分批扩召，窗口翻倍）；显式传**小于**计划值的
            预算 ⇒ 把取数压住 ⇒ `budgetExhausted=True`（显式不完整）。
        expansionFactor: 扩召倍数（封顶 `MAX_EXPANSION_FACTOR`）。

    Returns:
        `BudgetPlan`（不可变）。

    Raises:
        ValueError: `topK` 非正 / `budget` 为负。
    """
    if topK < 1:
        raise ValueError(f"topK 必须 ≥1，实际：{topK}")
    if budget is not None and budget < 0:
        raise ValueError(f"budget 不得为负，实际：{budget}")

    factor = max(1, min(int(expansionFactor), MAX_EXPANSION_FACTOR))
    planned = min(topK * factor, MAX_FETCH_K)
    # 预算 = **扩召可达的最大窗口**（不是「只取这么多」）：
    # - 缺省 ⇒ 留出 `MAX_EXPANSION_ROUNDS` 轮的扩召余地（分批扩召可达）；
    # - 显式更大 ⇒ 同样按上限截断（不许无限翻页）；
    # - 显式更小 ⇒ 取数被压住（`budgetExhausted` ⇒ 显式不完整）。
    defaultCeiling = min(planned * MAX_EXPANSION_ROUNDS, MAX_FETCH_K)
    ceiling = defaultCeiling if budget is None else min(budget, MAX_FETCH_K)
    fetchK = min(planned, ceiling)
    exhausted = ceiling < planned
    reason = (
        f"取数预算封顶（预算={ceiling}，计划取数={planned}）"
        "⇒ 结果可能不完整"
        if exhausted
        else None
    )
    return BudgetPlan(
        topK=topK,
        fetchK=fetchK,
        expansionFactor=factor,
        budget=ceiling,
        budgetExhausted=exhausted,
        incompleteReason=reason,
    )


__all__ = [
    "EXPANSION_FACTOR",
    "MAX_EXPANSION_FACTOR",
    "MAX_EXPANSION_ROUNDS",
    "MAX_FETCH_K",
    "BudgetPlan",
    "planExpansion",
]
