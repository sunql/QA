"""批 6 T6：常用智能体卡（到货跟踪）端点集成测试。

⚠️ **绝不真连生产数据源**：到货跟踪走 THBI Oracle。本文件用两条安全策略：

1. **scope=NONE 路径**：无催货单 ⇒ **不查数据源**（loader 换成「一调用就炸」
   的桩 ⇒ 证明确实没查）；
2. **scope=ALL / MY_CHASE_DRAFTS 路径**：loader 换成返回固定结构的桩 ⇒ 断言
   字段映射与 supplierKeys 传参，**不**碰 Oracle。

覆盖：
- 路由已注册 + 鉴权闸（real 模式匿名 ⇒ 403）；
- scope 三态（ALL / MY_CHASE_DRAFTS / NONE）；
- 既有返回结构 → 卡片字段的逐字段映射；
- 数据源异常 ⇒ 该卡降级（error 非空），端点仍 200。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.procurement_chase_models import ProcurementChaseDraft

pytestmark = pytest.mark.integration

#: 非 admin（stub 头 ⇒ roles=("user",)）。
USER = {"X-User-Id": "chase-user", "X-User-Roles": "user"}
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


@pytest.fixture()
def forbiddenLoader(monkeypatch: pytest.MonkeyPatch) -> None:
    """scope=NONE 时**绝不允许**查数据源（真调会打到生产 Oracle）。"""

    async def _boom(session: Any, **kwargs: Any) -> dict[str, Any]:
        raise AssertionError("scope=NONE 时不应查询数据源")

    monkeypatch.setattr(
        "app.services.home_copilot_cards_service.loadDeliveryTrackingOverview", _boom
    )


async def _seedChaseDraft(
    dbSession: AsyncSession,
    *,
    createdBy: str,
    supplierCode: str = "Q1630",
) -> None:
    """种一张催货单（``created_by`` = 用户名）。"""
    await dbSession.execute(delete(ProcurementChaseDraft))
    dbSession.add(
        ProcurementChaseDraft(
            chase_draft_id=uuid4(),
            version=1,
            status="DRAFT",
            request_id="req-home-cards",
            supplier_enterprise_key=900123456,
            supplier_code=supplierCode,
            expected_reply_deadline=datetime(2026, 12, 20, tzinfo=UTC),
            payload_json={},
            payload_hash="home-cards-hash",
            idempotency_key=f"home-cards-{uuid4()}",
            created_by=createdBy,
        )
    )
    await dbSession.commit()


async def test_copilot_cards_rejects_anonymous(client, _realAuthMode) -> None:
    """匿名访问 ⇒ 被 auth 闸拒（403；404 才是路由未注册）。"""
    response = await client.get("/api/v1/home/copilot-cards")
    assert response.status_code == 403


async def test_copilot_cards_returns_none_scope_without_drafts(
    client, forbiddenLoader
) -> None:
    """无催货单的用户 ⇒ scope=NONE，且**不查数据源**。"""
    response = await client.get("/api/v1/home/copilot-cards", headers=USER)
    assert response.status_code == 200, response.text
    cards = response.json()["cards"]
    assert len(cards) == 1
    card = cards[0]
    assert card["type"] == "DELIVERY_TRACKING"
    assert card["title"] == "到货跟踪"
    assert card["scope"] == "NONE"
    assert card["scopeLabel"] == "暂无催货单"
    assert card["summary"] == []
    assert card["total"] == {"overdueCount": 0, "arrivalRate": None}
    assert card["error"] is None
    assert card["asOf"]


async def test_copilot_cards_maps_overview_fields(
    client, stubLoader, dbSession: AsyncSession
) -> None:
    """admin ⇒ scope=ALL；卡片字段按既有结构逐字段映射。

    ``arrivalRate`` ← ``orderArrivalRate``；``overdueCount`` ← ``notArrivedOrders``。
    """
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
    # admin ⇒ 不加供应商过滤（supplierKeys 为空 = 全量）。
    assert stubLoader["kwargs"]["supplierKeys"] == ()


async def test_copilot_cards_uses_own_chase_drafts_scope(
    client, stubLoader, dbSession: AsyncSession
) -> None:
    """非 admin 且有催货单 ⇒ scope=MY_CHASE_DRAFTS，supplierKeys = 本人的供应商码。"""
    await _seedChaseDraft(dbSession, createdBy="chase-user", supplierCode="Q1630")
    response = await client.get("/api/v1/home/copilot-cards", headers=USER)
    assert response.status_code == 200, response.text
    card = response.json()["cards"][0]
    assert card["scope"] == "MY_CHASE_DRAFTS"
    assert card["scopeLabel"] == "我的催货单范围"
    # 合计取 scoped bySupplier 聚合（该行 notArrivedOrders=3），**不是**全量 summary 的 7；
    # 合计到达率不可得 ⇒ None。
    assert card["total"] == {"overdueCount": 3, "arrivalRate": None}
    assert stubLoader["kwargs"]["supplierKeys"] == ("Q1630",)


async def test_copilot_cards_other_users_drafts_are_not_included(
    client, stubLoader, dbSession: AsyncSession
) -> None:
    """别人的催货单**不**计入我的范围（归属口径 = created_by）。"""
    await _seedChaseDraft(dbSession, createdBy="someone-else", supplierCode="Q9999")
    response = await client.get("/api/v1/home/copilot-cards", headers=USER)
    assert response.status_code == 200, response.text
    assert response.json()["cards"][0]["scope"] == "NONE"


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
