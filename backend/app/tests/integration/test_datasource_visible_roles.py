"""数据源「可见角色」读写链路集成测试（批 6 默认首页，迁移 0199）。

覆盖 DTO（``list[str]``）⇄ ORM 列（逗号串）的**三处**转换：

1. **创建** ``POST /api/v1/datasources`` 带 ``visibleRoles`` ⇒ 响应回显数组，
   **库里存的是逗号串**（不是 list —— 直接塞 list 进 VARCHAR 会 asyncpg DataError）。
2. **更新** ``PUT /api/v1/datasources/{id}`` 带 ``visibleRoles`` ⇒ 不 500，
   库里存逗号串。
3. **读取** ``GET /api/v1/datasources`` 在有行非 NULL 时 ⇒ 200 且 ``visibleRoles``
   是**数组**（ORM 给的是字符串，不归一 ⇒ pydantic ``list_type`` 错 ⇒ 500）。

外加边界：空数组 ``[]`` ⇒ 存成 NULL（= 全员可见）。

真实 PostgreSQL + 完整 API 链路（``client`` 夹具自带真实 PG 会话工厂）。
"""

from __future__ import annotations

import pytest
from sqlalchemy import text


def _make_payload(name: str, **overrides) -> dict:
    payload = {
        "name": name,
        "type": "postgresql",
        "host": "db.example.com",
        "port": 5432,
        "databaseName": "appdb",
        "username": "u",
        "password": "p",
        "description": None,
        "isActive": True,
        "isDefault": False,
    }
    payload.update(overrides)
    return payload


async def _readColumn(dbSession, datasourceId: int) -> object:
    """直查库里 `data_source.visible_roles` 的**原始**值（绕过 DTO 归一）。"""
    result = await dbSession.execute(
        text("SELECT visible_roles FROM data_source WHERE id = :datasourceId"),
        {"datasourceId": datasourceId},
    )
    return result.scalar_one()


@pytest.mark.asyncio
class TestDataSourceVisibleRoles:
    async def test_create_persists_comma_string(self, client, dbSession) -> None:
        """创建：DTO 数组 ⇒ 落库逗号串；响应回显数组。"""
        resp = await client.post(
            "/api/v1/datasources",
            json=_make_payload("DS-VR-CREATE", visibleRoles=["admin", "user"]),
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["visibleRoles"] == ["admin", "user"]
        assert await _readColumn(dbSession, body["id"]) == "admin,user"

    async def test_update_persists_comma_string(self, client, dbSession) -> None:
        """更新：带 visibleRoles 的 PUT 不能 500，且落库逗号串。"""
        created = await client.post(
            "/api/v1/datasources",
            json=_make_payload("DS-VR-UPDATE"),
        )
        assert created.status_code == 201, created.text
        dsId = created.json()["id"]

        resp = await client.put(
            f"/api/v1/datasources/{dsId}",
            json={"visibleRoles": ["buyer", "auditor"]},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["visibleRoles"] == ["buyer", "auditor"]
        assert await _readColumn(dbSession, dsId) == "buyer,auditor"

    async def test_list_returns_array_for_non_null_row(self, client) -> None:
        """读取：有行非 NULL 时列表接口 200 且 visibleRoles 是数组（读路径归一）。"""
        created = await client.post(
            "/api/v1/datasources",
            json=_make_payload("DS-VR-LIST", visibleRoles=["admin"]),
        )
        assert created.status_code == 201, created.text

        resp = await client.get("/api/v1/datasources")
        assert resp.status_code == 200, resp.text
        items = resp.json()
        matched = [item for item in items if item["name"] == "DS-VR-LIST"]
        assert len(matched) == 1
        assert matched[0]["visibleRoles"] == ["admin"]

    async def test_get_by_id_returns_array(self, client) -> None:
        """读取：详情接口同样要归一成数组。"""
        created = await client.post(
            "/api/v1/datasources",
            json=_make_payload("DS-VR-GET", visibleRoles=["admin", "user"]),
        )
        dsId = created.json()["id"]

        resp = await client.get(f"/api/v1/datasources/{dsId}")
        assert resp.status_code == 200, resp.text
        assert resp.json()["visibleRoles"] == ["admin", "user"]

    async def test_empty_array_stores_null(self, client, dbSession) -> None:
        """空数组 ⇒ 存 NULL（= 全员可见），不是空字符串。"""
        created = await client.post(
            "/api/v1/datasources",
            json=_make_payload("DS-VR-EMPTY-CREATE", visibleRoles=[]),
        )
        assert created.status_code == 201, created.text
        dsId = created.json()["id"]
        assert created.json()["visibleRoles"] is None
        assert await _readColumn(dbSession, dsId) is None

    async def test_update_with_empty_array_clears_to_null(self, client, dbSession) -> None:
        """已有值 ⇒ 用空数组清回 NULL（全员可见）。"""
        created = await client.post(
            "/api/v1/datasources",
            json=_make_payload("DS-VR-EMPTY-UPDATE", visibleRoles=["admin"]),
        )
        dsId = created.json()["id"]
        assert await _readColumn(dbSession, dsId) == "admin"

        resp = await client.put(
            f"/api/v1/datasources/{dsId}",
            json={"visibleRoles": []},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["visibleRoles"] is None
        assert await _readColumn(dbSession, dsId) is None

    async def test_update_with_explicit_null_clears_to_null(self, client, dbSession) -> None:
        """显式 ``null``（前端「清空选择」同款 payload）⇒ 库列变 NULL（全员可见）。

        2026-12-08 终审 IMPORTANT-1：update 循环曾把显式 null 当成「不修改」跳过，
        前端永远恢复不了「全员可见」。``exclude_unset`` 仍区分「未传」（不更新）。
        """
        created = await client.post(
            "/api/v1/datasources",
            json=_make_payload("DS-VR-NULL-UPDATE", visibleRoles=["admin"]),
        )
        dsId = created.json()["id"]
        assert await _readColumn(dbSession, dsId) == "admin"

        resp = await client.put(
            f"/api/v1/datasources/{dsId}",
            json={"visibleRoles": None},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["visibleRoles"] is None
        assert await _readColumn(dbSession, dsId) is None

    async def test_update_without_visible_roles_keeps_existing(self, client, dbSession) -> None:
        """不传该字段 ⇒ 存量值不变（``exclude_unset`` 语义，防豁免集扩大误伤）。"""
        created = await client.post(
            "/api/v1/datasources",
            json=_make_payload("DS-VR-KEEP-UPDATE", visibleRoles=["admin"]),
        )
        dsId = created.json()["id"]

        resp = await client.put(
            f"/api/v1/datasources/{dsId}",
            json={"description": "只改描述"},
        )
        assert resp.status_code == 200, resp.text
        assert await _readColumn(dbSession, dsId) == "admin"

    async def test_create_without_visible_roles_stores_null(self, client, dbSession) -> None:
        """不传该字段 ⇒ NULL（存量行零改动，向后兼容）。"""
        created = await client.post(
            "/api/v1/datasources",
            json=_make_payload("DS-VR-OMIT"),
        )
        assert created.status_code == 201, created.text
        assert created.json()["visibleRoles"] is None
        assert await _readColumn(dbSession, created.json()["id"]) is None
