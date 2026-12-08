"""批 6 T6：到货跟踪卡范围解析（催货单归属 → 供应商集合）+ 字段映射。

⚠️ 本仓 unit/ 作用域**统一走真实 PostgreSQL**（``app/tests/unit/conftest.py``），
本文件只测纯函数，仍会经过该夹具链（TRUNCATE + seed）。
"""

from __future__ import annotations

import logging

import pytest

from app.services import home_copilot_cards_service as service
from app.services.home_copilot_cards_service import (
    SCOPE_ALL,
    SCOPE_MY_CHASE_DRAFTS,
    SCOPE_NONE,
    mapOverviewToCard,
    resolveCardScope,
)


def test_admin_gets_all_scope() -> None:
    scope = resolveCardScope(isAdmin=True, supplierCodes=["S1"])
    assert scope["scope"] == "ALL"
    assert scope["supplierKeys"] == ()


def test_non_admin_with_chase_drafts_gets_own_scope() -> None:
    scope = resolveCardScope(isAdmin=False, supplierCodes=["S1", "S2"])
    assert scope["scope"] == "MY_CHASE_DRAFTS"
    assert scope["supplierKeys"] == ("S1", "S2")


def test_non_admin_without_chase_drafts_gets_none_scope() -> None:
    scope = resolveCardScope(isAdmin=False, supplierCodes=[])
    assert scope["scope"] == "NONE"
    assert scope["supplierKeys"] == ()


def test_scope_dedupes_and_drops_empty_supplier_codes() -> None:
    """重复 / 空串供应商码被去重丢弃（避免把空码传进 Oracle 的 IN 条件）。"""
    scope = resolveCardScope(isAdmin=False, supplierCodes=["S1", "", "S1"])
    assert scope["scope"] == SCOPE_MY_CHASE_DRAFTS
    assert scope["supplierKeys"] == ("S1",)


def test_scope_constants_are_stable() -> None:
    """scope 三态取值是前端契约（不可随意改名）。"""
    assert (SCOPE_ALL, SCOPE_MY_CHASE_DRAFTS, SCOPE_NONE) == (
        "ALL",
        "MY_CHASE_DRAFTS",
        "NONE",
    )


def test_overview_is_mapped_to_card_fields() -> None:
    """既有返回结构 → 卡片载荷的逐字段映射。

    ``arrivalRate`` ← ``orderArrivalRate``；``overdueCount`` ← ``notArrivedOrders``。
    """
    overview = {
        "window": {"dateFrom": "2026-11-24", "dateTo": "2026-12-24", "mode": "period"},
        "summary": {
            "orderArrivalRate": 82.5,
            "notArrivedOrders": 7,
            "totalOrders": 40,
            "totalLines": 130,
        },
        "bySupplier": [
            {
                "supplierCode": "Q1630",
                "supplierName": "某供应商",
                "orderArrivalRate": 90.0,
                "notArrivedOrders": 3,
            },
            {"supplierCode": "Q202", "supplierName": None},
        ],
    }
    card = mapOverviewToCard(overview, scope=SCOPE_MY_CHASE_DRAFTS, asOf="2026-12-08")
    assert card["type"] == "DELIVERY_TRACKING"
    assert card["title"] == "到货跟踪"
    assert card["scope"] == "MY_CHASE_DRAFTS"
    assert card["scopeLabel"] == "我的催货单范围"
    assert card["asOf"] == "2026-12-08"
    assert card["error"] is None
    # scoped 合计 = Σ bySupplier.notArrivedOrders（3 + 0），**不是**全量 summary 的 7；
    # 各行到达率的分母不可得 ⇒ 合计率置 None（前端「—」），不臆造平均值。
    assert card["total"] == {"overdueCount": 3, "arrivalRate": None}
    assert card["summary"] == [
        {
            "supplierCode": "Q1630",
            "supplierName": "某供应商",
            "arrivalRate": 90.0,
            "overdueCount": 3,
        },
        {
            "supplierCode": "Q202",
            "supplierName": None,
            "arrivalRate": None,
            "overdueCount": 0,
        },
    ]


def test_all_scope_total_uses_global_summary() -> None:
    """ALL（admin）⇒ 合计仍取全量 summary（展示范围本就是全量）。"""
    overview = {
        "summary": {
            "orderArrivalRate": 82.5,
            "notArrivedOrders": 7,
            "totalOrders": 40,
        },
        "bySupplier": [{"supplierCode": "Q1630", "notArrivedOrders": 3}],
    }
    card = mapOverviewToCard(overview, scope=SCOPE_ALL, asOf="2026-12-08")
    assert card["total"] == {"overdueCount": 7, "arrivalRate": 82.5}


def test_empty_overview_maps_to_empty_card() -> None:
    """空概览（scope=NONE / 数据源降级）⇒ 卡片有值但无数据。"""
    card = mapOverviewToCard({}, scope=SCOPE_NONE, asOf="2026-12-08")
    assert card["scope"] == "NONE"
    assert card["scopeLabel"] == "暂无催货单"
    assert card["summary"] == []
    assert card["total"] == {"overdueCount": 0, "arrivalRate": None}
    assert card["error"] is None


# ---------------------------------------------------------------------------
# 供应商码失配告警（T6 复审 MINOR-3；只加日志，不改卡片载荷）
# ---------------------------------------------------------------------------


async def test_warns_when_supplier_keys_return_no_orders(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """有催货单供应商码但到货跟踪查回 0 单 ⇒ 记失配 warning。"""

    async def _codes(*args, **kwargs):
        return ["S1"]

    async def _overview(*args, **kwargs):
        return {"summary": {"totalOrders": 0}, "bySupplier": []}

    monkeypatch.setattr(service, "resolveMySupplierCodes", _codes)
    monkeypatch.setattr(service, "loadDeliveryTrackingOverview", _overview)

    with caplog.at_level(logging.WARNING):
        card = await service.collectDeliveryTrackingCard(
            None, userId="u1", isAdmin=False
        )

    assert card["scope"] == SCOPE_MY_CHASE_DRAFTS
    assert "可能失配" in caplog.text


async def test_no_warning_when_supplier_keys_have_orders(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """查回有订单 ⇒ 不误报失配。"""

    async def _codes(*args, **kwargs):
        return ["S1"]

    async def _overview(*args, **kwargs):
        # 聚合后未到货订单 > 0 ⇒ 有实际数据，不应误报失配。
        return {
            "summary": {"totalOrders": 3},
            "bySupplier": [{"supplierCode": "S1", "notArrivedOrders": 3}],
        }

    monkeypatch.setattr(service, "resolveMySupplierCodes", _codes)
    monkeypatch.setattr(service, "loadDeliveryTrackingOverview", _overview)

    with caplog.at_level(logging.WARNING):
        await service.collectDeliveryTrackingCard(None, userId="u1", isAdmin=False)

    assert "可能失配" not in caplog.text
