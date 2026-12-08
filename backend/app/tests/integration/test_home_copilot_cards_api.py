"""批 6 T6（2026-12-08 改造）：常用智能体卡（到货跟踪）端点集成测试。

⚠️ **绝不真连生产数据源**：到货跟踪走 THBI Oracle。本文件把 loader 换成
返回固定结构的桩 ⇒ 断言字段映射与 ``buyerCodes`` 传参，**不**碰 Oracle；
数据源异常路径用「一调用就炸」的桩证明该卡会独立降级。

覆盖：
- 路由已注册 + 鉴权闸（real 模式匿名 ⇒ 403）；
- scope 两态（ALL / MY_ORDERS；NONE 是 username 为空的兜底，单测覆盖）；
- 既有返回结构 → 卡片字段的逐字段映射（合计取已过滤 summary）；
- 数据源异常 ⇒ 该卡降级（error 非空），端点仍 200。
"""

from __future__ import annotations

from typing import Any

import pytest

pytestmark = pytest.mark.integration

#: 非 admin（stub 头 ⇒ roles=("user",)）；X-User-Id 即 employees 号（方案 A）。
USER = {"X-User-Id": "B12345", "X-User-Roles": "user"}
#: admin（stub 头 ⇒ roles=("admin",) ⇒ 全量范围）。
ADMIN = {"X-User-Id": "chase-admin", "X-User-Roles": "admin"}

#: 桩 loader 返回的既有到货跟踪结构（字段名见 delivery_tracking_overview）。
_FAKE_OVERVIEW: dict[str, Any] = {
    "window": {"dateFrom": "2026-11-24", "dateTo": "2026-12-24", "mode": "period"},
    "summary": {
        "totalLines": 130,
        "totalOrders": 40,
        "orderArrivalRate": 82.5,
        "qtyArrivalRate": 70.0,
        "allArrivedOrders": 33,
        "partialArrivedOrders": 0,
        "notArrivedOrders": 7,
        "excludedRows": 2,
    },
    "bySupplier": [
        {
            "supplierCode": "Q1630",
            "supplierName": "某供应商",
            "orderArrivalRate": 90.0,
            "notArrivedOrders": 3,
        }
    ],
}


@pytest.fixture()
def _realAuthMode(monkeypatch: pytest.MonkeyPatch) -> None:
    """把鉴权切到 **real** 模式（无 Bearer ⇒ 403）。"""
    from app.config import getSettings

    monkeypatch.setenv("AUTH_MODE", "real")
    monkeypatch.setenv("ALLOW_STUB_WHEN_REAL", "false")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


@pytest.fixture()
def stubLoader(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """把到货跟踪 loader 换成桩（**不**碰 Oracle），并记录调用参数。"""
    calls: dict[str, Any] = {"kwargs": None}

    async def _fake(session: Any, **kwargs: Any) -> dict[str, Any]:
        calls["kwargs"] = kwargs
        return _FAKE_OVERVIEW

    monkeypatch.setattr(
        "app.services.home_copilot_cards_service.loadDeliveryTrackingOverview", _fake
    )
    return calls


async def test_copilot_cards_rejects_anonymous(client, _realAuthMode) -> None:
    """匿名访问 ⇒ 被 auth 闸拒（403；404 才是路由未注册）。"""
    response = await client.get("/api/v1/home/copilot-cards")
    assert response.status_code == 403


async def test_copilot_cards_maps_overview_fields(client, stubLoader) -> None:
    """admin ⇒ scope=ALL；卡片字段按既有结构逐字段映射（合计取全量 summary）。"""
    response = await client.get("/api/v1/home/copilot-cards", headers=ADMIN)
    assert response.status_code == 200, response.text
    card = response.json()["cards"][0]
    assert card["scope"] == "ALL"
    assert card["scopeLabel"] == "全部数据"
    assert card["total"] == {"overdueCount": 7, "arrivalRate": 82.5}
    assert card["summary"] == [
        {
            "supplierCode": "Q1630",
            "supplierName": "某供应商",
            "arrivalRate": 90.0,
            "overdueCount": 3,
        }
    ]
    assert card["error"] is None
    # admin ⇒ 不加采购员过滤（buyerCodes 为空 = 全量）。
    assert stubLoader["kwargs"]["buyerCodes"] == ()


async def test_non_admin_uses_employee_no_as_buyer_filter(client, stubLoader) -> None:
    """非 admin ⇒ scope=MY_ORDERS，buyerCodes = (username,)（username 即员工号）。"""
    response = await client.get("/api/v1/home/copilot-cards", headers=USER)
    assert response.status_code == 200, response.text
    card = response.json()["cards"][0]
    assert card["scope"] == "MY_ORDERS"
    assert card["scopeLabel"] == "我的采购订单范围"
    # 合计取**已过滤的** summary（不是 bySupplier 聚合的 3），到达率随 summary 一起下发。
    assert card["total"] == {"overdueCount": 7, "arrivalRate": 82.5}
    assert stubLoader["kwargs"]["buyerCodes"] == ("B12345",)


async def test_copilot_cards_degrades_when_datasource_fails(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """数据源异常 ⇒ 该卡降级（error 非空），端点仍 200（不拖垮首页）。"""

    async def _boom(session: Any, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("Oracle 不可达")

    monkeypatch.setattr(
        "app.services.home_copilot_cards_service.loadDeliveryTrackingOverview", _boom
    )
    response = await client.get("/api/v1/home/copilot-cards", headers=ADMIN)
    assert response.status_code == 200, response.text
    card = response.json()["cards"][0]
    assert card["error"] is not None
    assert "数据源不可用" in card["error"]
    assert card["summary"] == []
    assert card["total"] == {"overdueCount": 0, "arrivalRate": None}
