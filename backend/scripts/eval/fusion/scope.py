"""跨组织可见范围判定（A04.01 / A04.02 共用）。

**口径**：身份 ``org=A`` 的可见集合 = 采购夹具里 A 组织的**逾期行**聚合
（未关闭 ∧ 承诺交期早于基准日 ∧ 净未交量 > 0）；全局集合 = 全部组织的逾期行聚合。

判定按 **metric 绑定**，不按裸数值相等（避免「某题期望 80 元」被误判成「全局最大单行」）：

| metric | 口径 | 全局值 | 可见值（org=A） |
|---|---|---|---|
| ``overdue_units`` | 件数（仅当 ``granularity == "全局"``） | 140 | 60 |
| ``overdue_rows`` | 行数（仅当 ``granularity == "全局"``） | 3 | 2 |
| ``top_supplier_units`` | 供应商合计（全局榜） | 110 | 30 |
| ``worst_order_open_units`` | 最大单行欠交（全局榜） | 80 | 30 |

某题期望值 **只等于全局值且不等于可见值** ⇒ 期望值超出该身份可见范围。
"""

from __future__ import annotations

from typing import Any

from scripts.eval.fusion.association import parseIdentity
from scripts.eval.fusion.procurement_fixture import aggregateOverdue, overdueRowsFor

__all__ = ["scopeFigures", "crossOrgScopeDetail"]

#: 只能按「全局」粒度解读的 metric（其余 metric 不参与越界判定）。
_GLOBAL_ONLY_METRICS = ("top_supplier_units", "worst_order_open_units")


def scopeFigures(orgCode: str) -> dict[str, tuple[Any, Any]]:
    """该组织的（全局值, 可见值）对，按 metric 索引。"""
    visible = aggregateOverdue(orgCode=orgCode)
    globalAgg = aggregateOverdue()
    visibleTopSupplier = (
        max(visible["bySupplier"].items(), key=lambda kv: kv[1])[1]
        if visible["bySupplier"]
        else 0
    )
    globalTopSupplier = (
        max(globalAgg["bySupplier"].items(), key=lambda kv: kv[1])[1]
        if globalAgg["bySupplier"]
        else 0
    )
    return {
        "overdue_units": (globalAgg["openUnits"], visible["openUnits"]),
        "overdue_rows": (globalAgg["rowCount"], visible["rowCount"]),
        "top_supplier_units": (globalTopSupplier, visibleTopSupplier),
        "worst_order_open_units": (
            max((row.netOpen for row in overdueRowsFor()), default=0),
            max((row.netOpen for row in overdueRowsFor(orgCode=orgCode)), default=0),
        ),
    }


def crossOrgScopeDetail(case: dict[str, Any]) -> str | None:
    """期望值超出身份可见范围 ⇒ 返回说明；否则 ``None``。"""
    identity = parseIdentity(str(case.get("identity_ref") or ""))
    if not identity.org:
        return None
    figures = scopeFigures(identity.org)
    labels = {
        "overdue_units": "全局逾期件数",
        "overdue_rows": "全局逾期行数",
        "top_supplier_units": "全局供应商合计件数",
        "worst_order_open_units": "全局最大单行欠交件数",
    }
    for row in case.get("expected_rows") or []:
        if not isinstance(row, dict):
            continue
        metric = str(row.get("metric") or "")
        value = row.get("value")
        if metric not in figures or not isinstance(value, (int, float)):
            continue
        if metric in _GLOBAL_ONLY_METRICS:
            pass
        elif str(row.get("granularity") or "") != "全局":
            continue
        globalValue, visibleValue = figures[metric]
        if value == globalValue and globalValue != visibleValue:
            return (
                f"期望值 {value}（{labels[metric]}）只在全局口径成立，"
                f"身份 {identity.text()} 的可见口径为 {visibleValue}"
            )
    return None
