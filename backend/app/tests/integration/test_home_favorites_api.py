"""批 6 T5：收藏 API 集成测试（真实 PostgreSQL + 完整 API 链路）。

覆盖：
- 路由已注册（匿名访问 **不是 404**）且受 auth 闸约束（real 模式 ⇒ 403）；
- 存量为空 ⇒ 默认组 ∩ 该用户可见的菜单；
- PUT 全量覆盖（幂等）+ GET 回读一致；
- 不可见 / 不存在的菜单码被**忽略**（不 400）；
- 与 ``GET /api/v1/menu-config`` **同一份**可见性口径（防分叉回归）。

⚠️ 夹具链：``client`` = 真实 PG + 每测试 TRUNCATE + 完整 ASGI 链路。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.infrastructure import database as dbModule
from app.models.home_favorite import UserMenuFavorite
from app.models.menu_config import MenuConfig
from app.services.home_dashboard_aggregate import clearHomeDashboardCache
from app.services.home_favorites_service import (
    DEFAULT_FAVORITE_CODES,
    MENU_CODE_CLEARED_SENTINEL,
)
from app.services.menu_visibility import resolveVisibleMenuCodes

pytestmark = pytest.mark.integration

#: stub 头（测试环境默认 AUTH_MODE=stub ⇒ stub 头可解析身份）。
#: ``X-User-Roles: user`` ⇒ 非 admin；该用户名查无 DB 账号 ⇒ dbUserId=None
#: ⇒ stub 回退口径（不过滤，返回全部可见叶码）。
USER = {"X-User-Id": "fav-user", "X-User-Roles": "user"}


@pytest.fixture(autouse=True)
async def _seedMenu(dbSession: AsyncSession) -> None:
    """每测试：清空收藏 + 重建菜单种子（收藏可见性判定依赖菜单表）。"""
    await dbSession.execute(delete(UserMenuFavorite))
    await dbSession.execute(delete(MenuConfig))
    await dbSession.commit()
    from scripts.seed_menu_config import seed_menu_config

    await seed_menu_config(dbModule.getSessionFactory())


@pytest.fixture(autouse=True)
def _clearHomeDashboardCache() -> None:
    """首页 30s 缓存跨用例共享 ⇒ 每个用例前后清零（与 T4 用例同款夹具）。"""
    clearHomeDashboardCache()
    yield
    clearHomeDashboardCache()


@pytest.fixture()
def _realAuthMode(monkeypatch: pytest.MonkeyPatch) -> None:
    """把鉴权切到 **real** 模式（无 Bearer ⇒ 403）。

    ⚠️ 测试环境默认 ``AUTH_MODE=stub``，此时**匿名会被解析成 admin**
    ⇒ 匿名请求根本不会被拒 ⇒ 断言不了「auth 闸」。
    """
    from app.config import getSettings

    monkeypatch.setenv("AUTH_MODE", "real")
    monkeypatch.setenv("ALLOW_STUB_WHEN_REAL", "false")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


async def _menuConfigCodes(client: AsyncClient) -> set[str]:
    """``GET /api/v1/menu-config`` 渲染出的叶子菜单码集合。"""
    resp = await client.get("/api/v1/menu-config", headers=USER)
    assert resp.status_code == 200, resp.text
    return {
        child["code"]
        for section in resp.json()["sections"]
        for child in section["children"]
    }


async def test_favorites_rejects_anonymous(client, _realAuthMode) -> None:
    """匿名访问收藏端点 ⇒ 被 auth 闸拒（本系统匿名拒绝码为 403）。"""
    response = await client.get("/api/v1/home/favorites")
    assert response.status_code == 403


async def test_favorites_default_group_when_never_favorited(client) -> None:
    """存量为空 ⇒ 返回默认组 ∩ 可见菜单（不是空列表、也不是全量菜单）。"""
    response = await client.get("/api/v1/home/favorites", headers=USER)
    assert response.status_code == 200, response.text
    visible = await _menuConfigCodes(client)
    expected = [code for code in DEFAULT_FAVORITE_CODES if code in visible]
    assert response.json()["codes"] == expected
    assert "item.chat" in expected


async def test_favorites_roundtrip(client) -> None:
    """PUT 后 GET 回读一致。"""
    put = await client.put(
        "/api/v1/home/favorites", headers=USER, json={"codes": ["item.chat", "item.documents"]}
    )
    assert put.status_code == 200, put.text
    assert set(put.json()["codes"]) <= {"item.chat", "item.documents"}
    get = await client.get("/api/v1/home/favorites", headers=USER)
    assert get.status_code == 200, get.text
    assert set(get.json()["codes"]) == set(put.json()["codes"])


async def test_invisible_menu_code_is_ignored(client) -> None:
    """不可见 / 不存在的菜单码被忽略，不 400。"""
    put = await client.put(
        "/api/v1/home/favorites", headers=USER, json={"codes": ["item.chat", "item.doesNotExist"]}
    )
    assert put.status_code == 200, put.text
    assert "item.doesNotExist" not in put.json()["codes"]


async def test_hidden_menu_code_is_ignored(client, dbSession: AsyncSession) -> None:
    """菜单被置为 ``visible=false`` ⇒ 收藏写入时该码被忽略（防越权收藏）。"""
    await dbSession.execute(
        update(MenuConfig).where(MenuConfig.code == "item.chat").values(visible=False)
    )
    await dbSession.commit()
    put = await client.put(
        "/api/v1/home/favorites", headers=USER, json={"codes": ["item.chat"]}
    )
    assert put.status_code == 200, put.text
    assert "item.chat" not in put.json()["codes"]
    stored = (
        await dbSession.execute(
            select(UserMenuFavorite.menu_code).where(
                UserMenuFavorite.user_id == "fav-user"
            )
        )
    ).all()
    assert [row.menu_code for row in stored] == []


async def test_replace_favorites_is_idempotent(client, dbSession: AsyncSession) -> None:
    """重复 PUT 同一份 payload ⇒ 结果一致、库里不重复。"""
    payload = {"codes": ["item.chat", "item.documents"]}
    first = await client.put("/api/v1/home/favorites", headers=USER, json=payload)
    second = await client.put("/api/v1/home/favorites", headers=USER, json=payload)
    assert first.status_code == second.status_code == 200
    assert first.json()["codes"] == second.json()["codes"]
    stored = (
        await dbSession.execute(
            select(UserMenuFavorite.menu_code).where(
                UserMenuFavorite.user_id == "fav-user"
            )
        )
    ).all()
    assert sorted(row.menu_code for row in stored) == ["item.chat", "item.documents"]


async def test_get_with_no_stored_rows_falls_back_to_default_group(
    client, dbSession: AsyncSession
) -> None:
    """**从未设置过**（库里一行都没有）⇒ GET 仍回落默认组 ∩ 可见菜单。"""
    neverUser = {"X-User-Id": "fav-never-user", "X-User-Roles": "user"}
    rows = (
        await dbSession.execute(
            select(UserMenuFavorite).where(
                UserMenuFavorite.user_id == neverUser["X-User-Id"]
            )
        )
    ).all()
    assert rows == []

    response = await client.get("/api/v1/home/favorites", headers=neverUser)
    assert response.status_code == 200, response.text
    visible = await _menuConfigCodes(client)
    expected = [code for code in DEFAULT_FAVORITE_CODES if code in visible]
    assert response.json()["codes"] == expected


async def test_put_empty_codes_clears_favorites(
    client, dbSession: AsyncSession
) -> None:
    """PUT [] ⇒ 用户显式清空：PUT 与 GET 都返回 ``[]``（不再回弹默认组）。"""
    put = await client.put("/api/v1/home/favorites", headers=USER, json={"codes": []})
    assert put.status_code == 200, put.text
    assert put.json()["codes"] == []

    get = await client.get("/api/v1/home/favorites", headers=USER)
    assert get.status_code == 200, get.text
    assert get.json()["codes"] == []

    stored = (
        await dbSession.execute(
            select(UserMenuFavorite.menu_code).where(
                UserMenuFavorite.user_id == "fav-user"
            )
        )
    ).all()
    assert [row.menu_code for row in stored] == [MENU_CODE_CLEARED_SENTINEL]


async def test_put_non_empty_after_clear_replaces_sentinel(
    client, dbSession: AsyncSession
) -> None:
    """PUT [] 清空后再 PUT 非空 ⇒ 正常写入、哨兵行被清掉。"""
    await client.put("/api/v1/home/favorites", headers=USER, json={"codes": []})

    put = await client.put(
        "/api/v1/home/favorites", headers=USER, json={"codes": ["item.chat"]}
    )
    assert put.status_code == 200, put.text
    assert put.json()["codes"] == ["item.chat"]

    stored = (
        await dbSession.execute(
            select(UserMenuFavorite.menu_code).where(
                UserMenuFavorite.user_id == "fav-user"
            )
        )
    ).all()
    assert [row.menu_code for row in stored] == ["item.chat"]
    assert MENU_CODE_CLEARED_SENTINEL not in {row.menu_code for row in stored}

    get = await client.get("/api/v1/home/favorites", headers=USER)
    assert get.status_code == 200, get.text
    assert get.json()["codes"] == ["item.chat"]


async def test_cleared_favorites_reflect_in_overview(client) -> None:
    """显式清空后首页汇总的收藏块也返回空列表（读路径同口径）。"""
    put = await client.put("/api/v1/home/favorites", headers=USER, json={"codes": []})
    assert put.status_code == 200, put.text

    resp = await client.get("/api/v1/home/overview", headers=USER)
    assert resp.status_code == 200, resp.text
    assert resp.json()["favorites"] == []


async def test_visible_codes_match_menu_config_endpoint(
    client, dbSession: AsyncSession
) -> None:
    """可见性判定与 ``/api/v1/menu-config`` **同一份口径**（防分叉回归）。

    ⚠️ ``menu_config.getMenuConfig`` 与首页收藏都调
    ``app.services.menu_visibility.resolveVisibleMenuCodes`` ⇒ 同一用户下
    两侧给出的叶码集合必须完全相同。
    """
    resolved = await resolveVisibleMenuCodes(
        dbSession, user=CurrentUser(userId="fav-user", roles=("user",), dbUserId=None)
    )
    assert resolved == await _menuConfigCodes(client)


async def test_overview_favorites_block_reflects_stored_favorites(client) -> None:
    """首页汇总的收藏块读**真实**收藏（不再是 T4 的空列表占位）。"""
    put = await client.put(
        "/api/v1/home/favorites", headers=USER, json={"codes": ["item.chat"]}
    )
    assert put.status_code == 200, put.text
    resp = await client.get("/api/v1/home/overview", headers=USER)
    assert resp.status_code == 200, resp.text
    assert resp.json()["favorites"] == ["item.chat"]
