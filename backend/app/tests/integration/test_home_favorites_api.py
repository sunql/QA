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


# ---------------------------------------------------------------------------
# NAV-02: 首页/收藏/旧接口/导航叶码口径统一（含功能开关与授权变更）
# ---------------------------------------------------------------------------


async def test_optional_flagged_leaf_respects_feature_flag_everywhere(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ENABLE_AI_APPLICATIONS=false ⇒ 收藏/旧菜单/可见码口径一致排除该叶；开启即恢复。"""
    from app.config import getSettings

    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "false")
    getSettings.cache_clear()
    try:
        section = (
            await dbSession.execute(
                select(MenuConfig).where(MenuConfig.code == "group.app.design")
            )
        ).scalar_one()
        dbSession.add(
            MenuConfig(
                code="item.aiApplications",
                parent_id=section.id,
                label_key="AI 应用管理",
                icon_code="cluster",
                sort_order=9999,
                path="/admin/ai-applications",
            )
        )
        await dbSession.commit()

        visible = await resolveVisibleMenuCodes(
            dbSession,
            user=CurrentUser(userId="fav-user", roles=("user",), dbUserId=None),
        )
        assert "item.aiApplications" not in visible
        menu = await _menuConfigCodes(client)
        assert "item.aiApplications" not in menu
        put = await client.put(
            "/api/v1/home/favorites",
            headers=USER,
            json={"codes": ["item.aiApplications", "item.chat"]},
        )
        assert put.status_code == 200, put.text
        assert "item.aiApplications" not in put.json()["codes"]

        monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
        getSettings.cache_clear()
        visibleOn = await resolveVisibleMenuCodes(
            dbSession,
            user=CurrentUser(userId="fav-user", roles=("user",), dbUserId=None),
        )
        assert "item.aiApplications" in visibleOn
        assert "item.aiApplications" in await _menuConfigCodes(client)
        putOn = await client.put(
            "/api/v1/home/favorites",
            headers=USER,
            json={"codes": ["item.aiApplications"]},
        )
        assert putOn.json()["codes"] == ["item.aiApplications"]
    finally:
        getSettings.cache_clear()


async def test_grant_change_invalidates_visibility_across_favorites_and_old_menu(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """撤权后下一请求立即生效：收藏过滤、旧接口与可见码同口径（无陈旧缓存）。"""
    from app.domain.models import PermissionGrant, Role, User, UserRole

    user = User(username="nav-revoke-user", display_name="nav-revoke-user", enabled=True)
    dbSession.add(user)
    await dbSession.flush()
    role = Role(code="nav-revoke-role", name="nav-revoke-role")
    dbSession.add(role)
    await dbSession.flush()
    dbSession.add(UserRole(user_id=user.id, role_id=role.id))
    dbSession.add(
        PermissionGrant(subject_type="ROLE", subject_id=role.id, menu_code="item.chat")
    )
    await dbSession.commit()
    headers = {"X-User-Id": "nav-revoke-user"}

    put = await client.put("/api/v1/home/favorites", headers=headers, json={"codes": ["item.chat"]})
    assert put.json()["codes"] == ["item.chat"]
    assert "item.chat" in await _menuConfigCodesAs(client, headers)

    grant = (
        await dbSession.execute(
            select(PermissionGrant).where(
                PermissionGrant.subject_type == "ROLE",
                PermissionGrant.subject_id == role.id,
                PermissionGrant.menu_code == "item.chat",
            )
        )
    ).scalar_one()
    await dbSession.delete(grant)
    await dbSession.commit()

    get = await client.get("/api/v1/home/favorites", headers=headers)
    assert get.status_code == 200, get.text
    assert get.json()["codes"] == []
    assert "item.chat" not in await _menuConfigCodesAs(client, headers)


async def _menuConfigCodesAs(client: AsyncClient, headers: dict) -> set[str]:
    resp = await client.get("/api/v1/menu-config", headers=headers)
    assert resp.status_code == 200, resp.text
    return {
        child["code"]
        for section in resp.json()["sections"]
        for child in section["children"]
    }


async def test_new_nav_old_menu_favorites_and_visible_codes_share_one_effective_set(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """新树去重叶码 / 旧接口有效集 / 可收藏集合 / resolveVisibleMenuCodes 同口径。"""
    from app.config import getSettings
    from app.domain.models import User
    from app.tests._nav_menu_support import (
        NAV_PATH,
        addMenuRow,
        cleanMenuConfig,
        leafCodesOf,
        mkDbUser,
        walkPages,
    )

    monkeypatch.setenv("ENABLE_NAV_CENTERS", "true")
    getSettings.cache_clear()
    try:
        await cleanMenuConfig(dbSession)
        center = await addMenuRow(
            dbSession, "center.data", label_key="nav.center.data", icon_code="cluster", sort_order=40
        )
        arch = await addMenuRow(
            dbSession, "group.data.business.architecture", parent_id=center.id,
            label_key="nav.group.data.business.architecture", sort_order=10,
        )
        await addMenuRow(
            dbSession, "item.dataDomains", parent_id=arch.id, path="/data-domains",
            label_key="数据域", icon_code="cluster", sort_order=10,
        )
        await addMenuRow(
            dbSession, "group.data.business.semantics", parent_id=center.id,
            label_key="nav.group.data.business.semantics", sort_order=20,
        )
        tech = await addMenuRow(
            dbSession, "group.data.tech.ontology", parent_id=center.id,
            label_key="nav.group.data.tech.ontology", sort_order=70,
        )
        await addMenuRow(
            dbSession, "item.ontology", parent_id=tech.id, path="/ontology",
            label_key="本体管理", icon_code="partition", sort_order=10,
        )
        await addMenuRow(
            dbSession, "item.ontologyProperties", parent_id=tech.id, path="/ontology-properties",
            label_key="本体属性管理", icon_code="tags", sort_order=20,
        )
        await addMenuRow(
            dbSession, "item.hiddenLeaf", parent_id=tech.id, path="/hidden-leaf",
            label_key="隐藏", icon_code="file", sort_order=30, visible=False,
        )
        qaCenter = await addMenuRow(
            dbSession, "center.qa", label_key="nav.center.qa", icon_code="message", sort_order=10
        )
        entry = await addMenuRow(
            dbSession, "group.qa.entry", parent_id=qaCenter.id,
            label_key="nav.group.qa.entry", sort_order=10,
        )
        await addMenuRow(
            dbSession, "item.chat", parent_id=entry.id, path="/chat",
            label_key="SI智脑", icon_code="message", sort_order=10,
        )
        brand = await addMenuRow(
            dbSession, "group.utility.brand", parent_id=qaCenter.id,
            label_key="nav.group.utility.brand", sort_order=10,
        )
        await addMenuRow(
            dbSession, "item.home", parent_id=brand.id, path="/home",
            label_key="首页", icon_code="appstore", sort_order=10,
        )
        await dbSession.commit()

        await mkDbUser(
            dbSession,
            "nav-sync-user",
            role_menus=("item.dataDomains", "item.ontology"),
            org_menus=("item.chat", "item.dataDomains"),
            direct_menus=("item.home", "item.ontology"),
        )
        headers = {"X-User-Id": "nav-sync-user"}
        oldResp = await client.get("/api/v1/menu-config", headers=headers)
        assert oldResp.status_code == 200, oldResp.text
        oldCodes = {
            child["code"]
            for section in oldResp.json()["sections"]
            for child in section["children"]
        }
        navResp = await client.get(NAV_PATH, headers=headers)
        assert navResp.status_code == 200, navResp.text
        navCodes = leafCodesOf(navResp.json())
        expected = {"item.home", "item.ontology", "item.dataDomains", "item.chat"}
        assert oldCodes == expected
        assert navCodes == expected
        # dbUserId 路径（真实授权合集）与旧/新一致
        userRow = (
            await dbSession.execute(select(User).where(User.username == "nav-sync-user"))
        ).scalar_one()
        assert await resolveVisibleMenuCodes(
            dbSession,
            user=CurrentUser(
                userId="nav-sync-user", roles=("nav-sync-user-role",), dbUserId=userRow.id
            ),
        ) == expected
        # stub 回退（dbUserId=None）为 admin 口径：全部可见叶（含未授权 ontologyProperties）
        assert await resolveVisibleMenuCodes(
            dbSession,
            user=CurrentUser(userId="stub-admin", roles=("user",), dbUserId=None),
        ) == {*expected, "item.ontologyProperties"}
        # 可收藏集合 = 同一份 E(user)：未授权/隐藏码被忽略
        put = await client.put(
            "/api/v1/home/favorites",
            headers=headers,
            json={
                "codes": [
                    "item.home",
                    "item.ontology",
                    "item.dataDomains",
                    "item.chat",
                    "item.ontologyProperties",
                    "item.hiddenLeaf",
                    "item.doesNotExist",
                ]
            },
        )
        assert put.status_code == 200, put.text
        assert set(put.json()["codes"]) == expected
        assert len(put.json()["codes"]) == len(expected)

        # 仅技术叶授权：业务投影不单独解锁 business 视角
        await mkDbUser(dbSession, "tech-only", direct_menus=("item.ontology",))
        techResp = await client.get(NAV_PATH, headers={"X-User-Id": "tech-only"})
        assert techResp.status_code == 200, techResp.text
        techBody = techResp.json()
        assert techBody["centers"][0]["perspectives"] == ["technical"]
        assert techBody["centers"][0]["defaultPerspective"] == "technical"
        assert {
            p["presentationId"] for p in walkPages(techBody["centers"])
        } == {"item.ontology#technical"}
    finally:
        getSettings.cache_clear()
