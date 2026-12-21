"""V1.4 缺口修复线 2 · ``UNIT_GROUPING``（单位隔离）纯函数契约测试。

覆盖三件事（与 ONT-06 登记缺口 ``evidence/binding-gaps.json`` 一一对应）：

1. **单位缺失 ⇒ fail-closed**：绑定判不出逐行单位 ⇒ 明确原因码，不猜、不静默加总；
2. **单位不一致 ⇒ 按单位分开**：汇总/分组 SQL 一律带单位维度，不跨单位求和；
3. **单位一致 ⇒ 汇总**：单一单位时汇总值与既有单行口径一致。

无 DB、无外部服务（纯函数 / SQL 构形）。
"""

from __future__ import annotations

from datetime import date

import pytest

from app.services import pending_delivery_query as pending
from app.services.ontology_binding_resolver import ResolvedBinding
from app.services.procurement_unit_capability import (
    REASON_MISSING_UNIT,
    REASON_UNIT_KEY_MISMATCH,
    UnitCapabilityUnavailable,
    resolveUnitCapability,
)

_ORDER_COLUMNS = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "PO_QTY": "PO_QTY",
    "ORDER_DATE": "ORDER_DATE",
    "SUPPLIER_CODE": "SUPPLIER_CODE",
    "PUR_SITE_CODE": "PUR_SITE_CODE",
    "EXP_RCV_DATE": "EXP_RCV_DATE",
    "ITEM_CODE": "ITEM_CODE",
    # #269 的采购口径能力（组织 / 关闭状态 / 来源系统）：与单位能力**并列**，
    # 各自的原因码独立 ⇒ 本文件只测单位这一路。
    "ORG_CODE": "ORG_CODE",
    "ORDER_STATUS": "ORDER_STATUS",
    "SOURCE_SYSTEM": "SOURCE_SYSTEM",
}
_RECEIPT_COLUMNS = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "RCV_QTY_STU": "RCV_QTY_STU",
    "ORG_CODE": "ORG_CODE",
    "SOURCE_SYSTEM": "SOURCE_SYSTEM",
}


def _binding(columns: dict[str, str], *, table: str) -> ResolvedBinding:
    return ResolvedBinding(
        className=table,
        datasourceId=1,
        schemaName="THBI",
        sourceTable=table,
        columns=columns,
    )


def _order(**extra: str) -> ResolvedBinding:
    return _binding(
        {**_ORDER_COLUMNS, **extra}, table="DWD_PURCHASE_ORDER_DTL"
    )


def _receipt(**extra: str) -> ResolvedBinding:
    return _binding(
        {**_RECEIPT_COLUMNS, **extra}, table="DWD_GOODS_RECEIPT_DTL"
    )


def _filters(**overrides: object) -> pending.PendingDeliveryFilters:
    params: dict[str, object] = {
        "orderBinding": _order(UNIT="UNIT"),
        "receiptBinding": _receipt(),
    }
    params.update(overrides)
    return pending.PendingDeliveryFilters(**params)  # type: ignore[arg-type]


class TestUnitCapability:
    def test_bound_unit_property_is_resolved(self) -> None:
        capability = resolveUnitCapability(_order(UNIT="UNIT"), _receipt())

        assert capability.unitProperty == "UNIT"
        assert capability.orderUnitColumn == "UNIT"
        assert capability.receiptUnitColumn is None
        assert capability.hasReceiptUnit is False

    def test_missing_unit_property_fails_closed(self) -> None:
        with pytest.raises(UnitCapabilityUnavailable) as exc:
            resolveUnitCapability(_order(), _receipt())

        assert exc.value.reason == REASON_MISSING_UNIT

    def test_receipt_unit_property_must_share_the_same_name(self) -> None:
        with pytest.raises(UnitCapabilityUnavailable) as exc:
            resolveUnitCapability(_order(UNIT="UNIT"), _receipt(UNIT_CODE="UNIT_CODE"))

        assert exc.value.reason == REASON_UNIT_KEY_MISMATCH

    def test_receipt_unit_property_is_opt_in(self) -> None:
        capability = resolveUnitCapability(
            _order(UNIT="UNIT"), _receipt(UNIT="UNIT")
        )

        assert capability.hasReceiptUnit is True
        assert capability.receiptUnitColumn == "UNIT"

    def test_alternative_unit_property_names_are_accepted(self) -> None:
        capability = resolveUnitCapability(_order(UNIT_CODE="UNIT_CODE"), _receipt())

        assert capability.unitProperty == "UNIT_CODE"


class TestUnitAwareSql:
    def test_summary_groups_by_unit(self) -> None:
        sql = pending.buildPendingDeliverySummarySql(
            monthsBack=12, today=date(2026, 12, 14), filters=_filters()
        )

        assert "GROUP BY UNIT" in sql
        assert "AS UNIT" in sql

    def test_by_supplier_groups_by_supplier_and_unit(self) -> None:
        sql = pending.buildPendingDeliveryBySupplierSql(
            monthsBack=12, today=date(2026, 12, 14), limit=5, filters=_filters()
        )

        assert "GROUP BY SUPPLIER_CODE, UNIT" in sql

    def test_lines_carry_the_unit(self) -> None:
        sql = pending.buildPendingDeliveryLinesSql(
            monthsBack=12, today=date(2026, 12, 14), filters=_filters(),
            minOverdueDays=None, limit=20,
        )

        assert "AS UNIT" in sql

    def test_receipt_join_adds_unit_when_receipt_binds_one(self) -> None:
        filters = _filters(receiptBinding=_receipt(UNIT="UNIT"))
        sql = pending.buildPendingDeliverySummarySql(
            monthsBack=12, today=date(2026, 12, 14), filters=filters
        )

        assert "R.UNIT = O.UNIT" in sql

    def test_missing_unit_property_blocks_the_query(self) -> None:
        filters = _filters(orderBinding=_order())

        with pytest.raises(UnitCapabilityUnavailable) as exc:
            pending.buildPendingDeliverySummarySql(
                monthsBack=12, today=date(2026, 12, 14), filters=filters
            )

        assert exc.value.reason == REASON_MISSING_UNIT


def _bucket(
    unit: str,
    *,
    openLines: int = 0,
    openQty: float = 0,
    overdueLines: int = 0,
    missingDateLines: int = 0,
    missingDateQty: float = 0,
    excludedRows: int = 0,
) -> dict:
    """一个单位桶（形状对齐汇总 SQL 的列）。"""
    return {
        "unit": unit,
        "openLines": openLines,
        "openQty": openQty,
        "overdueLines": overdueLines,
        "missingDateLines": missingDateLines,
        "missingDateQty": missingDateQty,
        "excludedRows": excludedRows,
    }


class TestSummaryAssembly:
    def test_single_unit_keeps_the_total(self) -> None:
        summary = pending._summaryByUnit(
            [
                _bucket("件", openLines=3, openQty=140, overdueLines=2),
            ]
        )

        assert summary["openQty"] == 140
        assert summary["unit"] == "件"
        assert summary["mixedUnits"] is False
        assert summary["openLines"] == 3
        assert summary["overdueLines"] == 2

    def test_mixed_units_give_no_cross_unit_total(self) -> None:
        summary = pending._summaryByUnit(
            [
                _bucket("件", openLines=2, openQty=60, overdueLines=1),
                _bucket("吨", openLines=1, openQty=5, overdueLines=1),
            ]
        )

        # 计数与单位无关 ⇒ 合计；**数量不跨单位加总** ⇒ None。
        assert summary["openLines"] == 3
        assert summary["overdueLines"] == 2
        assert summary["openQty"] is None
        assert summary["unit"] is None
        assert summary["mixedUnits"] is True
        assert [bucket["unit"] for bucket in summary["byUnit"]] == ["件", "吨"]

    def test_zero_quantity_units_do_not_force_mixed_units(self) -> None:
        summary = pending._summaryByUnit(
            [
                _bucket("件", openLines=2, openQty=60, overdueLines=1),
                _bucket("吨", openLines=0, openQty=0),
            ]
        )

        assert summary["openQty"] == 60
        assert summary["unit"] == "件"
        assert summary["mixedUnits"] is False

    def test_missing_date_quantity_is_also_unit_scoped(self) -> None:
        """无日期异常量也是**数量** ⇒ 同样不跨单位加总。"""
        summary = pending._summaryByUnit(
            [
                _bucket("件", openLines=1, openQty=60, missingDateLines=1,
                        missingDateQty=20),
                _bucket("吨", openLines=1, openQty=5, missingDateLines=1,
                        missingDateQty=7),
            ]
        )

        assert summary["missingDateLines"] == 2
        assert summary["missingDateQty"] is None
        assert summary["mixedUnits"] is True
