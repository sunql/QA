"""V1.5 B 线 · RULE-01 · **采购域**的规则模板与事实装配。

口径纪律（不可让步）
--------------------
「采购指标只保留一份权威口径」：**本模块不实现任何采购算式**。

- 分类结论（逾期 / 未交 / 缺日期 / 已关闭 / 已结清）**由权威口径给出**
  （``caliber`` 入参），本模块只做**装配**；
- 净收货 / 未交量调用**共享实现** ``app.services.procurement_caliber``
  （与采购口径同一份代码），本模块不重写；
- 「临界交期」（今天到期）**不是**新的逾期口径：它只是给权威口径里
  「未逾期且有承诺日」的行加一个**业务标签**；承诺日 = 当天的行在权威口径里
  必然**不是逾期**（⇒ 等于当天不判逾期）。

四类规则
--------
=========================  ==========================================
结论                       含义
=========================  ==========================================
``OVERDUE``               逾期（权威口径判定 + 未交量 > 0）
``DUE_TODAY``             临界交期（承诺日 = 当天，**不判逾期**）
``SETTLED``               收齐（未交量 = 0）
``MISSING_DATE``          缺日期（**异常**，单列，不并入逾期）
``CLOSED_EXCLUDED``       关闭行（**排除**，不参与判定）
``NORMAL_OPEN``           正常未交
=========================  ==========================================
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from app.services.procurement_caliber import (
    closedStatusSet,
    isClosedStatus,
    netReceivedQty,
    openQtyOf,
    orderQtyOf,
)

# ---- 权威口径的分类取值（由权威口径给出，本模块不判定）--------------------
CALIBER_OVERDUE = "OVERDUE"
CALIBER_NORMAL_OPEN = "NORMAL_OPEN"
CALIBER_MISSING_DATE = "MISSING_DATE"
CALIBER_CLOSED_EXCLUDED = "CLOSED_EXCLUDED"
CALIBER_SETTLED = "SETTLED"

CALIBER_OUTCOMES: tuple[str, ...] = (
    CALIBER_CLOSED_EXCLUDED,
    CALIBER_MISSING_DATE,
    CALIBER_NORMAL_OPEN,
    CALIBER_OVERDUE,
    CALIBER_SETTLED,
)

# ---- 规则结论（决策表输出）------------------------------------------------
OUTCOME_OVERDUE = "OVERDUE"
OUTCOME_DUE_TODAY = "DUE_TODAY"
OUTCOME_SETTLED = "SETTLED"
OUTCOME_MISSING_DATE = "MISSING_DATE"
OUTCOME_CLOSED_EXCLUDED = "CLOSED_EXCLUDED"
OUTCOME_NORMAL_OPEN = "NORMAL_OPEN"

#: 采购规则集的编码（决策表模板的稳定标识）。
PROCUREMENT_RULE_CODE = "PROCUREMENT_LINE_JUDGEMENT"

#: 采购域（与 ``rule_model.FIELD_CATALOGS`` 的键一致）。
PROCUREMENT_DOMAIN = "procurement"


@dataclass(frozen=True)
class ProcurementFact:
    """一条采购事实（决策表的输入）。"""

    factId: str
    fields: Mapping[str, Any]

    def toDict(self) -> dict[str, Any]:
        return {"factId": self.factId, "fields": dict(self.fields)}


def _rowKey(orgCode: Any, poNo: Any, poLine: Any) -> str:
    return f"{orgCode}:{poNo}:{poLine}"


def _indexCaliber(caliber: Mapping[str, Any]) -> dict[str, tuple[str, Mapping[str, Any]]]:
    """把权威口径的输出按行键索引（``行键 → (分类, 明细)``）。"""
    index: dict[str, tuple[str, Mapping[str, Any]]] = {}
    mapping = (
        (CALIBER_OVERDUE, "rows"),
        (CALIBER_MISSING_DATE, "anomaliesNoDate"),
        (CALIBER_CLOSED_EXCLUDED, "excludedClosed"),
        (CALIBER_SETTLED, "settled"),
    )
    for outcome, key in mapping:
        for entry in caliber.get(key) or ():
            if not isinstance(entry, Mapping):
                continue
            rowKey = str(entry.get("rowKey") or "")
            if rowKey:
                index[rowKey] = (outcome, entry)
    return index


def buildProcurementFacts(
    sourceRows: Sequence[Mapping[str, Any]],
    *,
    asOfDate: date,
    caliber: Mapping[str, Any],
    closedStatuses: Iterable[str] | None = None,
) -> tuple[ProcurementFact, ...]:
    """把「权威口径的分类 + 原始行」装配成决策表事实。

    参数
    ----
    sourceRows
        权威口径的**同一份源行**（每项含 ``orgCode`` / ``poNo`` / ``poLine`` /
        ``supplierCode`` / ``unit`` / ``orderStatus`` / ``expectedDate`` /
        ``orderQty`` / ``receipts``）。
    asOfDate
        口径基准日（工厂当地日期）。
    caliber
        权威口径的输出（``rows`` / ``anomaliesNoDate`` / ``excludedClosed`` /
        ``settled``）。**分类结论只从这里来**，本函数不重新判定逾期。
    """
    closed = closedStatusSet({"closedStatuses": list(closedStatuses)} if closedStatuses else None)
    index = _indexCaliber(caliber)
    facts: list[ProcurementFact] = []
    for row in sourceRows:
        orgCode = str(row.get("orgCode") or "")
        poNo = str(row.get("poNo") or "")
        poLine = row.get("poLine")
        rowKey = str(row.get("rowKey") or "") or _rowKey(orgCode, poNo, poLine)
        payload = row.get("payload") if isinstance(row.get("payload"), Mapping) else row
        expectedRaw = payload.get("expectedDate")
        expectedDate: date | None = None
        if expectedRaw:
            if isinstance(expectedRaw, date):
                expectedDate = expectedRaw
            else:
                try:
                    expectedDate = date.fromisoformat(str(expectedRaw))
                except ValueError:
                    expectedDate = None
        orderStatus = str(payload.get("orderStatus") or "").strip().upper()
        outcome, detail = index.get(
            rowKey, (CALIBER_NORMAL_OPEN, {})
        )
        if outcome == CALIBER_NORMAL_OPEN and isClosedStatus(orderStatus, closed):
            # 口径未覆盖到的关闭行：仍按「排除」处理（关闭行不参与判定）。
            outcome = CALIBER_CLOSED_EXCLUDED
        overdueDays = detail.get("overdueDays")
        openQty = openQtyOf(payload)
        fields: dict[str, Any] = {
            "asOfDate": asOfDate,
            "authoritativeOutcome": outcome,
            "expectedDate": expectedDate,
            "lineStatus": orderStatus,
            "openQty": openQty,
            "orderQty": orderQtyOf(payload),
            "orgCode": orgCode,
            "overdueDays": (
                Decimal(str(overdueDays)) if overdueDays is not None else None
            ),
            "poNo": poNo,
            "poLine": Decimal(str(poLine)) if poLine is not None else None,
            "receivedQty": netReceivedQty(payload),
            "supplierCode": str(payload.get("supplierCode") or ""),
            "unit": str(payload.get("unit") or ""),
        }
        facts.append(ProcurementFact(factId=rowKey, fields=fields))
    return tuple(facts)


# ---------------------------------------------------------------------------
# 规则模板（决策表定义 —— **数据**，不是代码分支）
# ---------------------------------------------------------------------------

#: 采购四类规则 + 关闭行排除的**决策表模板**。
#:
#: - 优先级**数字小者优先**；
#: - 每行给出**结论 + 解释 + 阈值条件**；
#: - 不同优先级 ⇒ 由优先级裁决（⇒ 无同级冲突）；
#: - 「等于当天不判逾期」由 ``DUE_TODAY`` 行显式表达（``expectedDate == asOfDate``，
#:   且前提是权威口径判为 ``NORMAL_OPEN`` ⇒ 不是逾期）。
PROCUREMENT_RULE_TEMPLATE: dict[str, Any] = {
    "code": PROCUREMENT_RULE_CODE,
    "name": "采购订单行判定（逾期 / 临界交期 / 收齐 / 缺日期）",
    "domain": PROCUREMENT_DOMAIN,
    "defaultConclusion": "NO_MATCH",
    "description": (
        "只判定不执行：输出结论与原因，不触发任何外部动作。"
        "分类结论来自采购权威口径，决策表只做业务标签与优先级裁决。"
    ),
    "fields": [
        "asOfDate",
        "authoritativeOutcome",
        "expectedDate",
        "openQty",
        "overdueDays",
        "orderQty",
        "receivedQty",
        "lineStatus",
        "orgCode",
        "poNo",
        "poLine",
        "supplierCode",
        "unit",
    ],
    "rows": [
        {
            "rowId": "closed-excluded",
            "priority": 10,
            "whenAll": [
                {
                    "field": "authoritativeOutcome",
                    "operator": "eq",
                    "value": CALIBER_CLOSED_EXCLUDED,
                }
            ],
            "conclusion": OUTCOME_CLOSED_EXCLUDED,
            "severity": "INFO",
            "explanation": "订单行已关闭或已取消 ⇒ 排除，不参与逾期判定",
        },
        {
            "rowId": "missing-date-anomaly",
            "priority": 20,
            "whenAll": [
                {
                    "field": "authoritativeOutcome",
                    "operator": "eq",
                    "value": CALIBER_MISSING_DATE,
                }
            ],
            "conclusion": OUTCOME_MISSING_DATE,
            "severity": "HIGH",
            "explanation": "缺少承诺到货日 ⇒ 标异常单列，不并入逾期",
        },
        {
            "rowId": "overdue",
            "priority": 30,
            "whenAll": [
                {
                    "field": "authoritativeOutcome",
                    "operator": "eq",
                    "value": CALIBER_OVERDUE,
                },
                {"field": "openQty", "operator": "gt", "value": 0},
            ],
            "conclusion": OUTCOME_OVERDUE,
            "severity": "HIGH",
            "explanation": "承诺日早于当天、未关闭且未交量 > 0 ⇒ 逾期",
        },
        {
            "rowId": "due-today",
            "priority": 40,
            "whenAll": [
                {
                    "field": "authoritativeOutcome",
                    "operator": "eq",
                    "value": CALIBER_NORMAL_OPEN,
                },
                {"field": "openQty", "operator": "gt", "value": 0},
                {"field": "expectedDate", "operator": "eq_field", "value": "asOfDate"},
            ],
            "conclusion": OUTCOME_DUE_TODAY,
            "severity": "MEDIUM",
            "explanation": "承诺日 = 当天且未交量 > 0 ⇒ 临界交期；等于当天不判逾期",
        },
        {
            "rowId": "settled",
            "priority": 50,
            "whenAll": [
                {
                    "field": "authoritativeOutcome",
                    "operator": "eq",
                    "value": CALIBER_SETTLED,
                },
                {"field": "openQty", "operator": "le", "value": 0},
            ],
            "conclusion": OUTCOME_SETTLED,
            "severity": "INFO",
            "explanation": "未交量 = 0 ⇒ 已收齐",
        },
        {
            "rowId": "normal-open",
            "priority": 60,
            "whenAll": [
                {
                    "field": "authoritativeOutcome",
                    "operator": "eq",
                    "value": CALIBER_NORMAL_OPEN,
                },
                {"field": "openQty", "operator": "gt", "value": 0},
            ],
            "conclusion": OUTCOME_NORMAL_OPEN,
            "severity": "LOW",
            "explanation": "承诺日未到且未交量 > 0 ⇒ 正常未交",
        },
    ],
}
