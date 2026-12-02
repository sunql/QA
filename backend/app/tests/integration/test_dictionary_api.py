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
    assert created.status_code == 201, created.text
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


# ── 终审 I1：禁用项可再启用（配置页全量读取）────────────────────────────────


async def _seededItemId(client, code: str) -> int:
    listed = await client.get("/api/v1/dictionaries/DOCUMENT_TYPE/items")
    items = listed.json()["items"]
    return next(i["id"] for i in items if i["itemCode"] == code)


async def test_disabled_item_hidden_by_default_visible_for_admin(client) -> None:
    """禁用 SOP → 默认 GET 里消失（下拉契约不变）→ admin 带 includeDisabled=true
    拿全量（enabled=false）→ 重新启用 → 默认 GET 里 SOP 回来。"""
    itemId = await _seededItemId(client, "SOP")

    disabled = await client.put(
        f"/api/v1/dictionaries/items/{itemId}",
        json={"enabled": False},
        headers=AUTH_ADMIN,
    )
    assert disabled.status_code == 200, disabled.text

    # 默认 GET（不带参数）：禁用项消失
    after = await client.get("/api/v1/dictionaries/DOCUMENT_TYPE/items")
    assert "SOP" not in {i["itemCode"] for i in after.json()["items"]}

    # admin 全量：禁用项在、enabled=false
    full = await client.get(
        "/api/v1/dictionaries/DOCUMENT_TYPE/items",
        params={"includeDisabled": "true"},
        headers=AUTH_ADMIN,
    )
    rows = {i["itemCode"]: i for i in full.json()["items"]}
    assert rows["SOP"]["enabled"] is False

    # 非 admin 传 includeDisabled=true 也只回启用项（防信息泄露最小化）
    leaked = await client.get(
        "/api/v1/dictionaries/DOCUMENT_TYPE/items",
        params={"includeDisabled": "true"},
        headers=AUTH_USER,
    )
    assert "SOP" not in {i["itemCode"] for i in leaked.json()["items"]}

    # 重新启用：默认 GET 里 SOP 回来
    reenabled = await client.put(
        f"/api/v1/dictionaries/items/{itemId}",
        json={"enabled": True},
        headers=AUTH_ADMIN,
    )
    assert reenabled.status_code == 200, reenabled.text
    final = await client.get("/api/v1/dictionaries/DOCUMENT_TYPE/items")
    assert "SOP" in {i["itemCode"] for i in final.json()["items"]}


# ── 终审 I2：itemCode 规范化 / 校验 ────────────────────────────────────────


async def test_create_item_normalizes_lowercase_code(client) -> None:
    """小写 code 规范化为大写落库；门规范化命中——新建文档可直接用。"""
    created = await client.post(
        "/api/v1/dictionaries/DOCUMENT_TYPE/items",
        json={"itemCode": "new_type", "itemName": "小写新增", "sortOrder": 999},
        headers=AUTH_ADMIN,
    )
    assert created.status_code == 201, created.text
    assert created.json()["itemCode"] == "NEW_TYPE"

    doc = await client.post("/api/v1/documents", json={
        "documentId": "DOC-NORM-CODE",
        "documentName": "规范化编码文档",
        "documentType": "new_type",
    })
    assert doc.status_code == 201, doc.text
    assert doc.json()["documentType"] == "NEW_TYPE"


async def test_create_item_strips_trailing_space_conflicts_with_seed(client) -> None:
    """尾随空格规范化为 SOP ⇒ 与种子 409（不是绕过唯一约束的新项）。"""
    resp = await client.post(
        "/api/v1/dictionaries/DOCUMENT_TYPE/items",
        json={"itemCode": "SOP ", "itemName": "尾随空格", "sortOrder": 999},
        headers=AUTH_ADMIN,
    )
    assert resp.status_code == 409, resp.text


async def test_create_item_rejects_overlong_and_invalid_charset(client) -> None:
    """40 字符 code ⇒ DTO 422（非 500）；连字符不在字符集内 ⇒ 422。"""
    for badCode in ("X" * 40, "WITH-DASH"):
        resp = await client.post(
            "/api/v1/dictionaries/DOCUMENT_TYPE/items",
            json={"itemCode": badCode, "itemName": "非法编码", "sortOrder": 999},
            headers=AUTH_ADMIN,
        )
        assert resp.status_code == 422, f"{badCode}: {resp.text}"
