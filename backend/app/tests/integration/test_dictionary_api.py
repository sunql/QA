"""字典 API（真实 PG + 完整 API 链路）。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration

AUTH_ADMIN = {"X-User-Id": "admin", "X-User-Roles": "admin", "X-User-Departments": "IT"}
AUTH_USER = {"X-User-Id": "u1", "X-User-Roles": "analyst", "X-User-Departments": "procurement"}


async def test_list_items_returns_seeded_document_types(client) -> None:
    resp = await client.get("/api/v1/dictionaries/DOCUMENT_TYPE/items")
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) == 12
    # CamelModel 别名：item_code → itemCode（不是 code）
    assert {i["itemCode"] for i in items} >= {"CONTRACT", "OTHER"}
    assert items[0]["itemCode"] == "CONTRACT"  # 按 sortOrder 升序


async def test_list_items_unknown_dict_type_returns_empty(client) -> None:
    resp = await client.get("/api/v1/dictionaries/NOPE/items")
    assert resp.status_code == 200, resp.text
    assert resp.json()["items"] == []


async def test_non_admin_cannot_create_item(client) -> None:
    resp = await client.post(
        "/api/v1/dictionaries/DOCUMENT_TYPE/items",
        json={"itemCode": "X_TEST", "itemName": "测试", "sortOrder": 999},
        headers=AUTH_USER,
    )
    assert resp.status_code == 403


async def test_admin_can_create_update_delete_item(client) -> None:
    created = await client.post(
        "/api/v1/dictionaries/DOCUMENT_TYPE/items",
        json={"itemCode": "X_TEST", "itemName": "测试类型", "sortOrder": 999},
        headers=AUTH_ADMIN,
    )
    assert created.status_code == 200, created.text
    itemId = created.json()["id"]

    updated = await client.put(
        f"/api/v1/dictionaries/items/{itemId}",
        json={"itemName": "测试类型改名", "sortOrder": 998, "enabled": False},
        headers=AUTH_ADMIN,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["itemName"] == "测试类型改名"
    assert updated.json()["enabled"] is False

    # 禁用项不出现在启用列表里
    listed = await client.get("/api/v1/dictionaries/DOCUMENT_TYPE/items")
    assert "X_TEST" not in {i["itemCode"] for i in listed.json()["items"]}

    deleted = await client.delete(
        f"/api/v1/dictionaries/items/{itemId}", headers=AUTH_ADMIN
    )
    assert deleted.status_code == 204


async def test_duplicate_code_is_rejected(client) -> None:
    resp = await client.post(
        "/api/v1/dictionaries/DOCUMENT_TYPE/items",
        json={"itemCode": "CONTRACT", "itemName": "重复合同", "sortOrder": 999},
        headers=AUTH_ADMIN,
    )
    assert resp.status_code == 409
