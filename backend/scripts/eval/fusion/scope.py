"""跨组织可见范围判定（A04.01 / A04.02 共用）。

**口径**：身份 ``org=A`` 的可见集合 = 采购夹具里 A 组织的**逾期行**聚合
（未关闭 ∧ 承诺交期早于基准日 ∧ 净未交量 > 0）；全局集合 = 全部组织的逾期行聚合。
**跨组织汇总授权**以多组织 org 串表示（``org=A+B`` ⇒ 可见 A、B 两组织，见 Q6 裁定
2027-01-01）：可见集合 = 各组织逾期行并集。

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
from scripts.eval.fusion.procurement_fixture import (
    ProcurementRow,
    aggregateOverdue,
    overdueRowsFor,
)

__all__ = ["orgCodesOf", "scopeFigures", "crossOrgScopeDetail"]

#: 只能按「全局」粒度解读的 metric（其余 metric 不参与越界判定）。
_GLOBAL_ONLY_METRICS = ("top_supplier_units", "worst_order_open_units")


def orgCodesOf(orgCode: str) -> tuple[str, ...]:
    """身份 org 串 ⇒ 组织列表（``A`` ⇒ ``("A",)``；``A+B`` ⇒ ``("A", "B")``）。"""
    return tuple(part.strip() for part in (orgCode or "").split("+") if part.strip())


def _visibleOverdueRows(orgCodes: tuple[str, ...]) -> tuple[ProcurementRow, ...]:
    """可见范围的逾期行（多组织取并集；不在 orgCodes 内的组织不可见）。"""
    return tuple(row for row in overdueRowsFor() if row.orgCode in orgCodes)


def scopeFigures(orgCode: str) -> dict[str, tuple[Any, Any]]:
    """该身份的（全局值, 可见值）对，按 metric 索引（``org=A+B`` = 跨组织授权）。"""
    visibleRows = _visibleOverdueRows(orgCodesOf(orgCode))
    visibleBySupplier: dict[str, int] = {}
    for row in visibleRows:
        visibleBySupplier[row.supplierCode] = (
            visibleBySupplier.get(row.supplierCode, 0) + row.netOpen
        )
    globalAgg = aggregateOverdue()
    globalBySupplier = globalAgg["bySupplier"] or {}
    return {
        "overdue_units": (
            globalAgg["openUnits"],
            sum(row.netOpen for row in visibleRows),
        ),
        "overdue_rows": (globalAgg["rowCount"], len(visibleRows)),
        "top_supplier_units": (
            max(globalBySupplier.values(), default=0),
            max(visibleBySupplier.values(), default=0),
        ),
        "worst_order_open_units": (
            max((row.netOpen for row in overdueRowsFor()), default=0),
            max((row.netOpen for row in visibleRows), default=0),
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
