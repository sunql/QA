"""批 6 T6（2026-12-08 改造）：到货跟踪卡范围解析（采购员工号归属）+ 字段映射。

⚠️ 本仓 unit/ 作用域**统一走真实 PostgreSQL**（``app/tests/unit/conftest.py``），
本文件只测纯函数，仍会经过该夹具链（TRUNCATE + seed）。
"""

from __future__ import annotations

import logging

import pytest

from app.services import home_copilot_cards_service as service
from app.services.home_copilot_cards_service import (
    SCOPE_ALL,
    SCOPE_MY_ORDERS,
    SCOPE_NONE,
    mapOverviewToCard,
    resolveCardScope,
)


def test_admin_gets_all_scope() -> None:
    scope = resolveCardScope(isAdmin=True, username="buyer01")
    assert scope["scope"] == "ALL"
    assert scope["buyerCodes"] == ()


def test_non_admin_gets_own_orders_scope() -> None:
    """非 admin ⇒ MY_ORDERS，buyerCodes = (username,)（方案 A：username 即员工号）。"""
    scope = resolveCardScope(isAdmin=False, username="B12345")
    assert scope["scope"] == "MY_ORDERS"
    assert scope["buyerCodes"] == ("B12345",)


def test_non_admin_with_empty_username_gets_none_scope() -> None:
    """username 为空（理论不可达）⇒ NONE 兜底，不查数据源。"""
    scope = resolveCardScope(isAdmin=False, username="")
    assert scope["scope"] == "NONE"
    assert scope["buyerCodes"] == ()


@pytest.mark.parametrize("blank", ["", "   ", None])
def test_blank_username_is_trimmed_to_none(blank: object) -> None:
    scope = resolveCardScope(isAdmin=False, username=blank)  # type: ignore[arg-type]
    assert scope["scope"] == SCOPE_NONE


def test_username_is_trimmed_but_case_preserved() -> None:
    """空白被去掉；大小写保留（SQL 侧 UPPER 折叠，不在 Python 侧改写身份）。"""
    scope = resolveCardScope(isAdmin=False, username="  b12345  ")
    assert scope["buyerCodes"] == ("b12345",)


def test_scope_constants_are_stable() -> None:
    """scope 三态取值是前端契约（不可随意改名）。"""
    assert (SCOPE_ALL, SCOPE_MY_ORDERS, SCOPE_NONE) == (
        "ALL",
        "MY_ORDERS",
        "NONE",
    )


def test_chase_draft_scope_is_gone() -> None:
    """催货单归属方案已废弃：MY_CHASE_DRAFTS 常量与分支不得再出现。"""
    assert not hasattr(service, "SCOPE_MY_CHASE_DRAFTS")
    assert "MY_CHASE_DRAFTS" not in {
        value for value in vars(service).values() if isinstance(value, str)
    }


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
    card = mapOverviewToCard(overview, scope=SCOPE_MY_ORDERS, asOf="2026-12-08")
    assert card["type"] == "DELIVERY_TRACKING"
    assert card["title"] == "到货跟踪"
    assert card["scope"] == "MY_ORDERS"
    assert card["scopeLabel"] == "我的采购订单范围"
    assert card["asOf"] == "2026-12-08"
    assert card["error"] is None
    # scoped 合计直接取**已过滤的** summary（7），不再由 bySupplier 聚合绕路（3）；
    # 到达率也随 summary 一起下发（SQL 已同过滤，率是范围内口径）。
    assert card["total"] == {"overdueCount": 7, "arrivalRate": 82.5}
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
    """ALL（admin）⇒ 合计取全量 summary（展示范围本就是全量）。"""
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
    assert card["scopeLabel"] == "暂无采购订单数据"
    assert card["summary"] == []
    assert card["total"] == {"overdueCount": 0, "arrivalRate": None}
    assert card["error"] is None


# ---------------------------------------------------------------------------
# 采集：buyerCodes 透传 + 员工号失配告警（只加日志，不改卡片载荷）
# ---------------------------------------------------------------------------


async def test_non_admin_loader_gets_buyer_codes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """非 admin ⇒ loader 收到 buyerCodes=(username,)；不再有 supplierKeys。"""
    calls: dict[str, object] = {}

    async def _overview(*args, **kwargs):
        calls.update(kwargs)
        return {"summary": {"totalOrders": 3, "notArrivedOrders": 1}, "bySupplier": []}

    monkeypatch.setattr(service, "loadDeliveryTrackingOverview", _overview)

    card = await service.collectDeliveryTrackingCard(
        None, userId="B12345", isAdmin=False
    )

    assert card["scope"] == SCOPE_MY_ORDERS
    assert calls["buyerCodes"] == ("B12345",)
    assert "supplierKeys" not in calls


async def test_admin_loader_gets_no_buyer_filter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """admin ⇒ buyerCodes 为空（全量口径）。"""

    async def _overview(*args, **kwargs):
        return {"summary": {"totalOrders": 3}, "bySupplier": []}

    monkeypatch.setattr(service, "loadDeliveryTrackingOverview", _overview)

    card = await service.collectDeliveryTrackingCard(None, userId="admin", isAdmin=True)

    assert card["scope"] == SCOPE_ALL


async def test_none_scope_does_not_query_datasource(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """username 为空 ⇒ NONE，**不**调用 loader。"""

    async def _boom(*args, **kwargs):
        raise AssertionError("scope=NONE 时不应查询数据源")

    monkeypatch.setattr(service, "loadDeliveryTrackingOverview", _boom)

    card = await service.collectDeliveryTrackingCard(None, userId="", isAdmin=False)

    assert card["scope"] == SCOPE_NONE
    assert card["summary"] == []


async def test_warns_when_buyer_codes_return_no_orders(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """scoped 场景过滤后 totalOrders == 0 ⇒ 记员工号失配 warning。"""

    async def _overview(*args, **kwargs):
        return {"summary": {"totalOrders": 0}, "bySupplier": []}

    monkeypatch.setattr(service, "loadDeliveryTrackingOverview", _overview)

    with caplog.at_level(logging.WARNING):
        card = await service.collectDeliveryTrackingCard(
            None, userId="B12345", isAdmin=False
        )

    assert card["scope"] == SCOPE_MY_ORDERS
    assert "可能失配" in caplog.text


async def test_no_warning_when_buyer_codes_have_orders(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """过滤后有订单 ⇒ 不误报失配。"""

    async def _overview(*args, **kwargs):
        return {"summary": {"totalOrders": 3}, "bySupplier": []}

    monkeypatch.setattr(service, "loadDeliveryTrackingOverview", _overview)

    with caplog.at_level(logging.WARNING):
        await service.collectDeliveryTrackingCard(
            None, userId="B12345", isAdmin=False
        )

    assert "可能失配" not in caplog.text


async def test_admin_zero_orders_does_not_warn(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """ALL（admin）0 单不代表失配 ⇒ 不告警。"""

    async def _overview(*args, **kwargs):
        return {"summary": {"totalOrders": 0}, "bySupplier": []}

    monkeypatch.setattr(service, "loadDeliveryTrackingOverview", _overview)

    with caplog.at_level(logging.WARNING):
        await service.collectDeliveryTrackingCard(None, userId="admin", isAdmin=True)

    assert "可能失配" not in caplog.text
