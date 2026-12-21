"""V1.4 缺口修复线（绑定补键）· 三类能力**一次判定、原因码互不遮蔽**契约测试。

背景
----
采购只读此前是**两套并列闸门**：

- ``resolveQueryBindingCapabilities``（组织 / 状态 / 来源键）—— 缺任一 ⇒ 立即抛，
  **后续的缺口看不见**（改一个再发现下一个）；
- ``resolveUnitCapability``（单位属性）—— 独立抛。

⇒ 补录方拿到 422 只知道「缺一个」，补完才发现还缺别的。

本包把两者**合并与排序**（不改任一判定口径），使一次判定**列出全部缺失原因码**：
``resolveProcurementCapabilities`` ⇒ 组织 / 状态 / 来源 / 单位四类**互不遮蔽**。

同时固化两条既有行为（**不得因聚合而改变**）：

1. primary 是**单位**码 ⇒ 待到货面仍抛 ``UnitCapabilityUnavailable``（422，
   ``details.reason`` = 该码）；primary 是组织/状态/来源 ⇒ 仍抛 ``BindingResolutionError``（422），
   **新增** ``details.reason`` 与 ``details.missing``；
2. 候选名单**顺序敏感**（取第一个命中项）⇒ 新增候选名（``COM_CODE`` / ``PO_UOM``）放在既有名
   **之后** ⇒ 既有绑定（绑 ``ORG_CODE`` / ``UNIT``）的解析结果**逐条不变**。

无 DB、无外部服务（纯函数）。
"""

from __future__ import annotations

import pytest

from app.services.ontology_binding_resolver import ResolvedBinding
from app.services.procurement_query_utils import (
    CAPABILITY_REASON_ORDER,
    ProcurementCapabilityError,
    QueryBindingCapabilityError,
    resolveProcurementCapabilities,
    resolveQueryBindingCapabilities,
)
from app.services.procurement_unit_capability import (
    REASON_MISSING_UNIT,
    REASON_UNIT_KEY_MISMATCH,
    UNIT_CAPABILITY_REASONS,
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
    "ORG_CODE": "ORG_CODE",
    "ORDER_STATUS": "ORDER_STATUS",
    "SOURCE_SYSTEM": "SOURCE_SYSTEM",
    "UNIT": "UNIT",
}
_RECEIPT_COLUMNS = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "RCV_QTY_STU": "RCV_QTY_STU",
    "ORG_CODE": "ORG_CODE",
    "SOURCE_SYSTEM": "SOURCE_SYSTEM",
}


def _binding(className: str, table: str, columns: dict[str, str]) -> ResolvedBinding:
    return ResolvedBinding(
        className=className,
        datasourceId=1,
        schemaName="THBI",
        sourceTable=table,
        columns=columns,
    )


def _order(columns: dict[str, str] | None = None) -> ResolvedBinding:
    return _binding(
        "DWD_PURCHASE_ORDER_DTL", "DWD_PURCHASE_ORDER_DTL", columns or _ORDER_COLUMNS
    )


def _receipt(columns: dict[str, str] | None = None) -> ResolvedBinding:
    return _binding(
        "DWD_GOODS_RECEIPT_DTL", "DWD_GOODS_RECEIPT_DTL", columns or _RECEIPT_COLUMNS
    )


class TestAggregatedCapabilityResolution:
    """一次判定、全部上报。"""

    def test_all_capabilities_present_resolves(self) -> None:
        caps, unit = resolveProcurementCapabilities(_order(), _receipt())
        assert caps.orgProperty == "ORG_CODE"
        assert caps.statusProperty == "ORDER_STATUS"
        assert unit.unitProperty == "UNIT"

    def test_missing_unit_only_reports_unit(self) -> None:
        order = {k: v for k, v in _ORDER_COLUMNS.items() if k != "UNIT"}
        with pytest.raises(ProcurementCapabilityError) as exc:
            resolveProcurementCapabilities(_order(order), _receipt(_RECEIPT_COLUMNS))
        assert exc.value.reason == REASON_MISSING_UNIT
        assert exc.value.missing == (REASON_MISSING_UNIT,)

    def test_missing_org_and_unit_are_both_reported(self) -> None:
        """⭐ 核心改进：缺组织 + 缺单位 ⇒ **两个**原因码都上报（互不遮蔽）。"""
        order = {
            k: v for k, v in _ORDER_COLUMNS.items() if k not in ("ORG_CODE", "UNIT")
        }
        receipt = {k: v for k, v in _RECEIPT_COLUMNS.items() if k != "ORG_CODE"}
        with pytest.raises(ProcurementCapabilityError) as exc:
            resolveProcurementCapabilities(_order(order), _receipt(receipt))
        assert "BINDING_MISSING_ORG_KEY" in exc.value.missing
        assert REASON_MISSING_UNIT in exc.value.missing
        assert len(exc.value.missing) == 2, exc.value.missing

    def test_missing_status_and_unit_are_both_reported(self) -> None:
        order = {
            k: v
            for k, v in _ORDER_COLUMNS.items()
            if k not in ("ORDER_STATUS", "UNIT")
        }
        with pytest.raises(ProcurementCapabilityError) as exc:
            resolveProcurementCapabilities(_order(order), _receipt())
        assert "BINDING_MISSING_STATUS" in exc.value.missing
        assert REASON_MISSING_UNIT in exc.value.missing

    def test_missing_all_four_reports_four(self) -> None:
        """组织 / 状态 / 来源 / 单位**四项全缺** ⇒ 四个原因码一次报全。

        注：来源键**两侧都缺**是合法的（单来源等价 ⇒ 按组织键汇总）⇒ 本例让
        **收货侧有**来源键而订单侧没有 ⇒ 触发来源键不一致码，四类才凑齐。
        """
        order = {
            k: v
            for k, v in _ORDER_COLUMNS.items()
            if k not in ("ORG_CODE", "ORDER_STATUS", "SOURCE_SYSTEM", "UNIT")
        }
        receipt = {k: v for k, v in _RECEIPT_COLUMNS.items() if k != "ORG_CODE"}
        with pytest.raises(ProcurementCapabilityError) as exc:
            resolveProcurementCapabilities(_order(order), _receipt(receipt))
        assert len(exc.value.missing) == 4, exc.value.missing
        assert set(exc.value.missing) <= set(CAPABILITY_REASON_ORDER)

    def test_primary_reason_is_the_highest_priority_one(self) -> None:
        """主码 = 判定顺序里的第一个（组织 → 状态 → 来源 → 单位）。"""
        order = {
            k: v for k, v in _ORDER_COLUMNS.items() if k not in ("ORG_CODE", "UNIT")
        }
        with pytest.raises(ProcurementCapabilityError) as exc:
            resolveProcurementCapabilities(_order(order), _receipt())
        assert exc.value.reason == "BINDING_MISSING_ORG_KEY"
        assert exc.value.missing[0] == exc.value.reason

    def test_message_does_not_duplicate_the_primary_reason(self) -> None:
        """外层会拼 ``{reason}：{message}`` ⇒ message 自身不得再带 reason 前缀。"""
        order = {k: v for k, v in _ORDER_COLUMNS.items() if k != "UNIT"}
        with pytest.raises(ProcurementCapabilityError) as exc:
            resolveProcurementCapabilities(_order(order), _receipt(_RECEIPT_COLUMNS))
        assert not exc.value.message.startswith(exc.value.reason)
        assert exc.value.reason in exc.value.message

    def test_unit_gap_is_attached_without_preempting_acl(self) -> None:
        """⭐ 组织/状态/来源缺失时，**单位缺口一并附上**（一次报全），
        但**不抢先抛单位错** —— 执行顺序是「入口能力 → 表 ACL 守卫(403) → 单位判定」，
        单位错提前抛会抢在 ACL 之前 ⇒ 破坏「权限边界优先」的安全语义。"""
        order = {
            k: v for k, v in _ORDER_COLUMNS.items() if k not in ("ORG_CODE", "UNIT")
        }
        with pytest.raises(QueryBindingCapabilityError) as exc:
            resolveQueryBindingCapabilities(_order(order), _receipt(_RECEIPT_COLUMNS))
        assert exc.value.reason == "BINDING_MISSING_ORG_KEY"
        assert "BINDING_MISSING_ORG_KEY" in exc.value.reasons
        assert REASON_MISSING_UNIT in exc.value.reasons

    def test_unit_reason_codes_come_from_the_unit_module(self) -> None:
        """单位族原因码只有**一份**权威定义（不在聚合方另抄）。"""
        assert UNIT_CAPABILITY_REASONS == (
            REASON_MISSING_UNIT,
            REASON_UNIT_KEY_MISMATCH,
        )
        for reason in UNIT_CAPABILITY_REASONS:
            assert reason in CAPABILITY_REASON_ORDER


class TestCandidateNameOrdering:
    """候选名单**顺序敏感** ⇒ 新增候选名必须放在既有名之后（向后兼容）。"""

    def test_existing_org_binding_resolution_is_unchanged(self) -> None:
        """既有绑定绑 ``ORG_CODE`` ⇒ 仍解析为 ``ORG_CODE``（不被 ``COM_CODE`` 抢走）。"""
        caps, _ = resolveProcurementCapabilities(_order(), _receipt())
        assert caps.orgProperty == "ORG_CODE"

    def test_existing_unit_binding_resolution_is_unchanged(self) -> None:
        """既有绑定绑 ``UNIT`` ⇒ 仍解析为 ``UNIT``（不被 ``PO_UOM`` 抢走）。"""
        _, unit = resolveProcurementCapabilities(_order(), _receipt())
        assert unit.unitProperty == "UNIT"

    def test_production_thbi_org_property_is_accepted(self) -> None:
        """生产 THBI 侧的组织属性 ``COM_CODE``（两侧同名）⇒ 可承担组织键角色。"""
        order = {
            k: v for k, v in _ORDER_COLUMNS.items() if k != "ORG_CODE"
        } | {"COM_CODE": "COM_CODE"}
        receipt = {
            k: v for k, v in _RECEIPT_COLUMNS.items() if k != "ORG_CODE"
        } | {"COM_CODE": "COM_CODE"}
        caps, _ = resolveProcurementCapabilities(_order(order), _receipt(receipt))
        assert caps.orgProperty == "COM_CODE"

    def test_production_thbi_unit_property_is_accepted(self) -> None:
        """生产 THBI 侧的采购单位属性 ``PO_UOM``（两侧同名）⇒ 可承担单位角色。"""
        order = {k: v for k, v in _ORDER_COLUMNS.items() if k != "UNIT"} | {
            "PO_UOM": "PO_UOM"
        }
        receipt = {k: v for k, v in _RECEIPT_COLUMNS.items() if k != "UNIT"} | {
            "PO_UOM": "PO_UOM"
        }
        _, unit = resolveProcurementCapabilities(_order(order), _receipt(receipt))
        assert unit.unitProperty == "PO_UOM"

    def test_mismatched_unit_names_are_reported(self) -> None:
        """两侧单位属性**不同名**（都在候选名单内）⇒ 单位键不匹配码。"""
        order = {k: v for k, v in _ORDER_COLUMNS.items() if k != "UNIT"} | {
            "UNIT": "UNIT"
        }
        receipt = {k: v for k, v in _RECEIPT_COLUMNS.items() if k != "UNIT"} | {
            "PO_UOM": "PO_UOM"
        }
        with pytest.raises(ProcurementCapabilityError) as exc:
            resolveProcurementCapabilities(_order(order), _receipt(receipt))
        assert REASON_UNIT_KEY_MISMATCH in exc.value.missing

    def test_receipt_unit_property_outside_candidates_is_accepted(self) -> None:
        """收货侧绑了**候选名单外**的单位属性（如 ``PCS_UOM``）⇒ 视为未绑单位属性
        （合法：收货量按标准单位计，与订单行同单位）⇒ 不报不匹配码。"""
        order = {k: v for k, v in _ORDER_COLUMNS.items() if k != "UNIT"} | {
            "PO_UOM": "PO_UOM"
        }
        receipt = {k: v for k, v in _RECEIPT_COLUMNS.items() if k != "UNIT"} | {
            "PCS_UOM": "PCS_UOM"
        }
        _, unit = resolveProcurementCapabilities(_order(order), _receipt(receipt))
        assert unit.unitProperty == "PO_UOM"
        assert unit.receiptUnitColumn is None
        assert unit.receiptUnitProperty is None

    def test_business_ruling_po_uom_pairs_with_stk_uom(self) -> None:
        """⭐ 2026-12-21 采购口径裁决：订单侧**采购单位** ``PO_UOM`` ↔ 收货侧
        **库存单位** ``STK_UOM`` ⇒ 两侧**不同名但同一口径**（系数 1）⇒ 配对命中，
        允许按单位分组抵减（不再报 ``BINDING_UNIT_KEY_MISMATCH``）。"""
        order = {k: v for k, v in _ORDER_COLUMNS.items() if k != "UNIT"} | {
            "PO_UOM": "PO_UOM"
        }
        receipt = {k: v for k, v in _RECEIPT_COLUMNS.items() if k != "UNIT"} | {
            "STK_UOM": "STK_UOM"
        }
        _, unit = resolveProcurementCapabilities(_order(order), _receipt(receipt))
        assert unit.unitProperty == "PO_UOM"
        assert unit.orderUnitColumn == "PO_UOM"
        assert unit.receiptUnitProperty == "STK_UOM"
        assert unit.receiptUnitColumn == "STK_UOM"

    def test_receipt_side_prefers_stk_uom_over_po_uom(self) -> None:
        """收货侧同时绑了 ``PO_UOM`` 与 ``STK_UOM`` ⇒ 按裁决取**库存单位**
        ``STK_UOM``（收货候选名单里它排前）。"""
        order = {k: v for k, v in _ORDER_COLUMNS.items() if k != "UNIT"} | {
            "PO_UOM": "PO_UOM"
        }
        receipt = {k: v for k, v in _RECEIPT_COLUMNS.items() if k != "UNIT"} | {
            "PO_UOM": "PO_UOM",
            "STK_UOM": "STK_UOM",
        }
        _, unit = resolveProcurementCapabilities(_order(order), _receipt(receipt))
        assert unit.receiptUnitProperty == "STK_UOM"

    def test_unpaired_cross_side_names_still_fail_closed(self) -> None:
        """**未**在配对表里的跨侧不同名组合 ⇒ 仍 fail-closed（不猜、不静默抵减）。"""
        order = {k: v for k, v in _ORDER_COLUMNS.items() if k != "UNIT"} | {
            "MEASURE_UNIT": "MEASURE_UNIT"
        }
        receipt = {k: v for k, v in _RECEIPT_COLUMNS.items() if k != "UNIT"} | {
            "QTY_UNIT": "QTY_UNIT"
        }
        with pytest.raises(ProcurementCapabilityError) as exc:
            resolveProcurementCapabilities(_order(order), _receipt(receipt))
        assert REASON_UNIT_KEY_MISMATCH in exc.value.missing
