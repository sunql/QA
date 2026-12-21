"""ONT-04 · 纯函数 / 契约单元测试（无 DB、无外部服务）。

覆盖：
- 绑定能力判定：缺组织键 / 缺状态键必须拒绝（不降级猜）；金额属性可选；
- SQL 构形：按组织分组 / 关联、关闭行排除、异常行单列、PostgreSQL 方言；
- 共享收货聚合：``groupColumns`` 默认不改变既有输出；
- 定位符脱敏：白名单化，任何地址 / 未知字段一律丢弃；
- 缓存键：身份 / 范围 / 权限版本 / 语义与知识版本隔离；
- C4 未交付契约：要求字段清单与 legacy 来源标识。
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from app.domain.exceptions import ValidationError
from app.schemas.object_knowledge import C4Availability
from app.services import object_instance_query as query
from app.services import object_instance_service as service
from app.services.object_evidence_service import sanitizeEvidenceLocator
from app.services.ontology_binding_resolver import ResolvedBinding
from app.services.procurement_query_utils import SqlDialect, receiptAggregate

_ORDER_COLUMNS = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "PO_QTY": "PO_QTY",
    "ORDER_DATE": "ORDER_DATE",
    "SUPPLIER_CODE": "SUPPLIER_CODE",
    "EXP_RCV_DATE": "EXP_RCV_DATE",
    "ITEM_CODE": "ITEM_CODE",
    # 单位属性（V1.4 缺口修复线 2 · UNIT_GROUPING）：不同单位不直接加总。
    "UNIT": "UNIT",
}
_RECEIPT_COLUMNS = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "RCV_QTY_STU": "RCV_QTY_STU",
}


def _binding(columns: dict[str, str], *, table: str = "DWD_T") -> ResolvedBinding:
    return ResolvedBinding(
        className=table,
        datasourceId=1,
        schemaName="THBI",
        sourceTable=table,
        columns=columns,
    )


def _filters(**kwargs) -> query.ControlledInstanceFilters:
    orderCols = {
        **_ORDER_COLUMNS,
        "ORG_CODE": "ORG_CODE",
        "LINE_STATUS": "LINE_STATUS",
        "ORDER_AMT": "ORDER_AMT",
    }
    receiptCols = {**_RECEIPT_COLUMNS, "ORG_CODE": "ORG_CODE"}
    order = _binding(orderCols, table="DWD_PURCHASE_ORDER_DTL")
    receipt = _binding(receiptCols, table="DWD_GOODS_RECEIPT_DTL")
    caps = query.resolveInstanceBindingCapabilities(order, receipt)
    return query.ControlledInstanceFilters(
        orderBinding=order,
        receiptBinding=receipt,
        capabilities=caps,
        **kwargs,
    )


class TestBindingCapabilities:
    def test_missing_org_key_rejects_ambiguity(self) -> None:
        order = _binding({**_ORDER_COLUMNS, "LINE_STATUS": "LINE_STATUS"})
        receipt = _binding(_RECEIPT_COLUMNS)
        with pytest.raises(query.InstanceQueryUnavailable) as exc:
            query.resolveInstanceBindingCapabilities(order, receipt)
        assert exc.value.reason == "BINDING_MISSING_ORG_KEY"

    def test_receipt_missing_org_key_rejects(self) -> None:
        order = _binding(
            {**_ORDER_COLUMNS, "ORG_CODE": "ORG_CODE", "LINE_STATUS": "LINE_STATUS"}
        )
        receipt = _binding(_RECEIPT_COLUMNS)
        with pytest.raises(query.InstanceQueryUnavailable) as exc:
            query.resolveInstanceBindingCapabilities(order, receipt)
        assert exc.value.reason == "BINDING_MISSING_ORG_KEY"

    def test_missing_status_key_rejects(self) -> None:
        order = _binding({**_ORDER_COLUMNS, "ORG_CODE": "ORG_CODE"})
        receipt = _binding({**_RECEIPT_COLUMNS, "ORG_CODE": "ORG_CODE"})
        with pytest.raises(query.InstanceQueryUnavailable) as exc:
            query.resolveInstanceBindingCapabilities(order, receipt)
        assert exc.value.reason == "BINDING_MISSING_STATUS"

    def test_amount_property_optional(self) -> None:
        order = _binding(
            {**_ORDER_COLUMNS, "ORG_CODE": "ORG_CODE", "LINE_STATUS": "LINE_STATUS"}
        )
        receipt = _binding({**_RECEIPT_COLUMNS, "ORG_CODE": "ORG_CODE"})
        caps = query.resolveInstanceBindingCapabilities(order, receipt)
        assert caps.orgProperty == "ORG_CODE"
        assert caps.statusProperty == "LINE_STATUS"
        assert caps.amountProperty is None

    def test_missing_unit_property_rejects_cross_unit_summing(self) -> None:
        """缺单位属性 ⇒ 拒绝（不同单位不直接加总 ⇒ 判不出单位就不能给量）。"""
        columns = {
            key: value
            for key, value in {
                **_ORDER_COLUMNS,
                "ORG_CODE": "ORG_CODE",
                "LINE_STATUS": "LINE_STATUS",
            }.items()
            if key != "UNIT"
        }
        order = _binding(columns)
        receipt = _binding({**_RECEIPT_COLUMNS, "ORG_CODE": "ORG_CODE"})
        with pytest.raises(query.InstanceQueryUnavailable) as exc:
            query.resolveInstanceBindingCapabilities(order, receipt)
        assert exc.value.reason == "BINDING_MISSING_UNIT"

    def test_unit_capability_is_shared_with_pending_delivery(self) -> None:
        """单位能力判定与采购只读工具**同一份**（同源判定 ⇒ 不会两套漂移）。"""
        order = _binding(
            {**_ORDER_COLUMNS, "ORG_CODE": "ORG_CODE", "LINE_STATUS": "LINE_STATUS"}
        )
        receipt = _binding({**_RECEIPT_COLUMNS, "ORG_CODE": "ORG_CODE"})
        caps = query.resolveInstanceBindingCapabilities(order, receipt)
        assert caps.unitCapability.unitProperty == "UNIT"
        assert caps.unitCapability.orderUnitColumn == "UNIT"
        assert caps.unitCapability.hasReceiptUnit is False


class TestSqlBuilders:
    def test_receipt_group_columns_additive_default_unchanged(self) -> None:
        receipt = _binding(_RECEIPT_COLUMNS, table="DWD_GOODS_RECEIPT_DTL")
        groupedReceipt = _binding(
            {**_RECEIPT_COLUMNS, "ORG_CODE": "ORG_CODE"},
            table="DWD_GOODS_RECEIPT_DTL",
        )
        base = receiptAggregate(receipt)
        grouped = receiptAggregate(groupedReceipt, groupColumns=("ORG_CODE",))
        assert base == (
            "(SELECT PO_NO AS PO_NO, PO_LINE_NO AS PO_LINE_NO, "
            "SUM(RCV_QTY_STU) AS RECEIVED_QTY FROM THBI.DWD_GOODS_RECEIPT_DTL "
            "GROUP BY PO_NO, PO_LINE_NO)"
        )
        assert "ORG_CODE AS ORG_CODE" in grouped
        assert "GROUP BY PO_NO, PO_LINE_NO, ORG_CODE" in grouped

    def test_lines_sql_joins_by_org_and_excludes_closed(self) -> None:
        filters = _filters(orgCodes=("A",), supplierKeys=("JIA",))
        sql = query.buildControlledLinesSql(
            filters,
            today=date(2026, 12, 14),
            dialect="oracle",
            limit=20,
            offset=0,
        )
        assert "R.ORG_CODE = O.ORG_CODE" in sql
        assert "GROUP BY PO_NO, PO_LINE_NO, ORG_CODE" in sql
        assert "O.ORG_CODE IN ('A')" in sql
        assert "O.SUPPLIER_CODE IN ('JIA')" in sql
        assert "UPPER(O.LINE_STATUS)" in sql
        assert "CLOSED" in sql
        assert "ORDER BY OPEN_QTY DESC, ORG_CODE ASC, PO_NO ASC, PO_LINE_NO ASC" in sql
        assert "1000000" in sql
        assert ";" not in sql

    def test_summary_separates_normal_overdue_missing_and_excluded(self) -> None:
        sql = query.buildControlledSummarySql(
            _filters(), today=date(2026, 12, 14), dialect="oracle"
        )
        for alias in (
            "OPEN_LINES",
            "OPEN_QTY",
            "OVERDUE_LINES",
            "OVERDUE_QTY",
            "NORMAL_OPEN_LINES",
            "NORMAL_OPEN_QTY",
            "MISSING_DATE_LINES",
            "EXCLUDED_ROWS",
        ):
            assert alias in sql
        # 逾期基于承诺日（早于当天）且未交 > 0；无日期不计逾期。
        assert "EXPECTED_DATE IS NULL OR OVERDUE_DAYS <= 0" in sql
        assert "OPEN_QTY >= 1000000" in sql

    def test_excluded_rows_sql_lists_abnormal_separately(self) -> None:
        sql = query.buildControlledExcludedSql(
            _filters(), today=date(2026, 12, 14), dialect="oracle"
        )
        assert "ORDERED_QTY" in sql and "OPEN_QTY" in sql
        assert ">= 1000000" in sql
        assert "LIMIT" not in sql and "FETCH FIRST 50 ROWS ONLY" in sql

    def test_postgres_dialect_uses_standard_syntax(self) -> None:
        d = SqlDialect("postgresql")
        assert d.coalesce("x", "0") == "COALESCE(x, 0)"
        assert d.tail(10, 5) == "LIMIT 10 OFFSET 5"
        assert "CAST(" in d.overdueDays("DATE '2026-12-14'", "O.EXP")
        sql = query.buildControlledLinesSql(
            _filters(orgCodes=("A",)),
            today=date(2026, 12, 14),
            dialect="postgresql",
            limit=10,
            offset=5,
        )
        assert "LIMIT 10 OFFSET 5" in sql
        assert "COALESCE" in sql and "NVL(" not in sql and "TRUNC(" not in sql

    def test_filter_dates_validate_and_windows_are_left_closed(self) -> None:
        with pytest.raises(ValidationError):
            _filters(dateFrom="2026/01/01", dateTo="2026-02-01")
        with pytest.raises(ValidationError):
            _filters(dateFrom="2026-01-01")
        sql = query.buildControlledLinesSql(
            _filters(dateFrom="2026-12-01", dateTo="2026-12-15"),
            today=date(2026, 12, 14),
            dialect="oracle",
            limit=5,
            offset=0,
        )
        assert "DATE '2026-12-01'" in sql
        assert "< DATE '2026-12-15'" in sql

    def test_overdue_predicate_only_when_requested(self) -> None:
        sql = query.buildControlledLinesSql(
            _filters(overdueOnly=True),
            today=date(2026, 12, 14),
            dialect="oracle",
            limit=5,
            offset=0,
        )
        assert "> 0" in sql

    def test_c4_contract_declares_not_delivered(self) -> None:
        availability = C4Availability(
            available=False,
            reason=service.C4_NOT_DELIVERED_REASON,
            required_contract=list(service.C4_REQUIRED_CONTRACT),
        )
        assert availability.available is False
        assert "semanticVersion" in availability.required_contract
        assert "grain" in availability.required_contract


class TestEvidenceSanitizer:
    def test_strips_storage_addresses_and_keeps_pdf_excel_image_fields(self) -> None:
        locator = {
            "kind": "pdf",
            "page": 3,
            "bbox": [0.1, 0.2, 0.5, 0.4],
            "coordSystem": "normalized-0-1-top-left",
            "originalPointer": "s3://secret/bucket/contract.pdf",
            "storageUrl": "https://internal/path",
            "secretToken": "do-not-leak",
        }
        cleaned = sanitizeEvidenceLocator(locator)
        assert cleaned is not None
        assert cleaned.page == 3
        assert cleaned.bbox == [0.1, 0.2, 0.5, 0.4]
        assert cleaned.coord_system == "normalized-0-1-top-left"
        dumped = cleaned.model_dump()
        assert "originalPointer" not in dumped
        assert "secretToken" not in dumped
        assert "s3://" not in str(dumped)

    def test_sanitizes_excel_graphics_anchor(self) -> None:
        cleaned = sanitizeEvidenceLocator(
            {
                "kind": "excel",
                "sheet": "送货表",
                "cellRange": "A1:D3",
                "rowStart": 1,
                "colStart": 1,
                "graphics": [
                    {
                        "kind": "excelImage",
                        "sheet": "送货表",
                        "cellRange": "F13",
                        "mediaSha256": "c" * 64,
                        "anchor": {
                            "objectId": "7",
                            "anchorType": "one_cell",
                            "pageCoords": {"page": 1},
                            "credit": "internal-only",
                        },
                        "storageUrl": "s3://x",
                    }
                ],
            }
        )
        assert cleaned is not None
        assert cleaned.sheet == "送货表"
        assert len(cleaned.graphics) == 1
        graphic = cleaned.graphics[0]
        assert graphic["anchor"]["objectId"] == "7"
        assert "credit" not in graphic["anchor"]
        assert "storageUrl" not in graphic


class TestCacheKeyIsolation:
    def _key(self, **overrides):
        params = service.InstanceQueryParams(orgCodes=("A",), supplierKeys=("JIA",))
        kwargs = {
            "kind": "instances",
            "code": "PUR_ORDER_DETAIL",
            "user": SimpleNamespace(userId="u1", roles=("user",)),
            "params": params,
            "today": date(2026, 12, 14),
            "policyVersion": 1,
            "bindingSignature": "THBI.T[ORG_CODE=ORG_CODE]",
        }
        kwargs.update(overrides)
        return service._cacheKey(**kwargs)

    def test_identity_scope_version_semantic_and_knowledge_isolate(self) -> None:
        baseline = self._key()
        assert baseline != self._key(
            user=SimpleNamespace(userId="u2", roles=("user",))
        )
        assert baseline != self._key(policyVersion=2)
        assert baseline != self._key(
            params=service.InstanceQueryParams(orgCodes=("A", "B"), supplierKeys=("JIA",))
        )
        assert baseline != self._key(
            params=service.InstanceQueryParams(orgCodes=("A",), supplierKeys=())
        )
        original = service._SEMANTIC_VERSION_UNSET
        try:
            service._SEMANTIC_VERSION_UNSET = "v2"
            assert baseline != self._key()
        finally:
            service._SEMANTIC_VERSION_UNSET = original

    def test_clear_cache_empties_entries(self) -> None:
        service._INSTANCE_CACHE["x"] = (9e18, object())
        service.clearObjectInstanceCache()
        assert service._INSTANCE_CACHE == {}
