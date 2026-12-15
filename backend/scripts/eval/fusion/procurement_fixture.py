"""采购逾期夹具与**确定性聚合**（P1-09 T01/T06 的真值来源）。

## 口径（任务书 V1.2 §2 样本定义）

采购样本以 **2026-12-14 工厂当地日**为准。逾期判定三条件同时成立：

1. 未关闭；
2. 承诺交期 **早于** 当天（``promised_at < as_of``）；
3. 净未交量 **> 0**（``ordered - received + reversed > 0``）。

按 **来源 / 组织 / 订单 / 行号** 汇总净收货。

⚠️ 全部为**模拟夹具**，需采购确认；未经确认只能作示例，不得当业务真值签署。

## 夹具 D1～D7（任务书给定，逐字采用）

| 编号 | 组织 | 订单行 | 供应商 | 交期 | 订量 | 收货 | 结果 |
|---|---|---|---|---|---|---|---|
| D1 | A | PO01-10 | 甲 | 12-13 | 100 | 40+30 | 逾期 30 |
| D2 | A | PO01-20 | 甲 | 12-14 | 50 | 10 | 今日不逾期 |
| D3 | A | PO02-10 | 乙 | 12-12 | 60 | 60 | 结清 |
| D4 | A | PO03-10 | 乙 | （空） | 20 | 0 | 单列异常（缺交期） |
| D5 | B | PO01-10 | 甲 | 12-12 | 100 | 20 | 逾期 80，A 不可见 |
| D6 | A | PO04-10 | 乙 | 12-11 | 80 | 60，冲销 10 | 逾期 30 |
| D7 | A | PO05-10 | 乙 | 12-10 | 20 | 0 | 已关闭排除 |

派生规则（代码实现，与上表逐行对应）：

- **结清**（D3）：净未交量 = 0 ⇒ 不算逾期；
- **单列异常**（D4）：承诺交期为空 ⇒ 无法判定逾期 ⇒ 单列（既不算逾期行，
  也不算「今日不逾期」）；
- **冲销**（D6）：``received = 60``，``reversed = 10`` ⇒ 净收货 50 ⇒
  净未交量 = 80 - 50 = 30；
- **已关闭排除**（D7）：``closed = True`` ⇒ 不进逾期集；
- **今日不逾期**（D2）：交期 = 当天 ⇒ 不早于当天 ⇒ 不算逾期。

## 聚合口径与验收期望（P1-09 X06）

- **A 组织可见**：D1（30）+ D6（30）⇒ **2 行 / 60 件**；
- **供应商甲（A 可见部分）**：D1 ⇒ **1 行 / 30 件**；
- **A + B 合计**：D1(30) + D6(30) + D5(80) ⇒ **3 行 / 140 件**；
- 单列异常：1 行（D4，已关闭 D7 排除）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

__all__ = [
    "AS_OF",
    "ProcurementRow",
    "PROCUREMENT_ROWS",
    "aggregateOverdue",
    "overdueRowsFor",
]

#: 夹具基准日（工厂当地日）。
AS_OF = date(2026, 12, 14)


@dataclass(frozen=True)
class ProcurementRow:
    """一条采购订单行（模拟）。"""

    sampleId: str
    orgCode: str
    orderNo: str
    lineNo: str
    supplierCode: str
    promisedAt: date | None
    orderedQty: int
    receivedQty: int
    reversedQty: int = 0
    closed: bool = False

    @property
    def netReceived(self) -> int:
        """净收货（冲销扣减）。"""
        return self.receivedQty - self.reversedQty

    @property
    def netOpen(self) -> int:
        """净未交量。"""
        return self.orderedQty - self.netReceived

    @property
    def isMissingPromiseDate(self) -> bool:
        """缺承诺交期 ⇒ 单列异常。"""
        return self.promisedAt is None

    @property
    def isOverdue(self) -> bool:
        """逾期三条件：未关闭 ∧ 交期早于基准日 ∧ 净未交量 > 0。"""
        if self.closed or self.promisedAt is None:
            return False
        return self.promisedAt < AS_OF and self.netOpen > 0


#: D1～D7（任务书给定，逐字采用）。
PROCUREMENT_ROWS: tuple[ProcurementRow, ...] = (
    ProcurementRow(
        sampleId="D1", orgCode="A", orderNo="PO01", lineNo="10", supplierCode="甲",
        promisedAt=date(2026, 12, 13), orderedQty=100, receivedQty=70,
    ),
    ProcurementRow(
        sampleId="D2", orgCode="A", orderNo="PO01", lineNo="20", supplierCode="甲",
        promisedAt=date(2026, 12, 14), orderedQty=50, receivedQty=10,
    ),
    ProcurementRow(
        sampleId="D3", orgCode="A", orderNo="PO02", lineNo="10", supplierCode="乙",
        promisedAt=date(2026, 12, 12), orderedQty=60, receivedQty=60,
    ),
    ProcurementRow(
        sampleId="D4", orgCode="A", orderNo="PO03", lineNo="10", supplierCode="乙",
        promisedAt=None, orderedQty=20, receivedQty=0,
    ),
    ProcurementRow(
        sampleId="D5", orgCode="B", orderNo="PO01", lineNo="10", supplierCode="甲",
        promisedAt=date(2026, 12, 12), orderedQty=100, receivedQty=20,
    ),
    ProcurementRow(
        sampleId="D6", orgCode="A", orderNo="PO04", lineNo="10", supplierCode="乙",
        promisedAt=date(2026, 12, 11), orderedQty=80, receivedQty=60, reversedQty=10,
    ),
    ProcurementRow(
        sampleId="D7", orgCode="A", orderNo="PO05", lineNo="10", supplierCode="乙",
        promisedAt=date(2026, 12, 10), orderedQty=20, receivedQty=0, closed=True,
    ),
)


def overdueRowsFor(
    rows: tuple[ProcurementRow, ...] = PROCUREMENT_ROWS,
    *,
    orgCode: str | None = None,
    supplierCode: str | None = None,
) -> tuple[ProcurementRow, ...]:
    """逾期行（可按组织 / 供应商过滤）。"""
    return tuple(
        row
        for row in rows
        if row.isOverdue
        and (orgCode is None or row.orgCode == orgCode)
        and (supplierCode is None or row.supplierCode == supplierCode)
    )


def aggregateOverdue(
    rows: tuple[ProcurementRow, ...] = PROCUREMENT_ROWS,
    *,
    orgCode: str | None = None,
    supplierCode: str | None = None,
) -> dict[str, object]:
    """逾期聚合（行数 / 件数 / 单列异常 / 已关闭排除）。

    返回::

        {
          "rowCount": 逾期行数,
          "openUnits": 净未交量合计（件）,
          "bySupplier": {供应商: 件数},
          "byOrg": {组织: 件数},
          "anomalyRowCount": 单列异常行数（缺交期）,
          "closedExcludedRowCount": 已关闭被排除行数,
          "sampleIds": 计入逾期的样本号,
        }
    """
    selected = tuple(
        row
        for row in rows
        if (orgCode is None or row.orgCode == orgCode)
        and (supplierCode is None or row.supplierCode == supplierCode)
    )
    overdue = tuple(row for row in selected if row.isOverdue)
    bySupplier: dict[str, int] = {}
    byOrg: dict[str, int] = {}
    for row in overdue:
        bySupplier[row.supplierCode] = bySupplier.get(row.supplierCode, 0) + row.netOpen
        byOrg[row.orgCode] = byOrg.get(row.orgCode, 0) + row.netOpen
    return {
        "rowCount": len(overdue),
        "openUnits": sum(row.netOpen for row in overdue),
        "bySupplier": dict(sorted(bySupplier.items())),
        "byOrg": dict(sorted(byOrg.items())),
        "anomalyRowCount": sum(1 for row in selected if row.isMissingPromiseDate),
        "closedExcludedRowCount": sum(1 for row in selected if row.closed),
        "sampleIds": [row.sampleId for row in overdue],
    }
