"""GET /api/v1/menu-config 集成测试。

覆盖：
  - 无 header 走 stub auth 兜底仍返回 200 + 6 类（默认 admin）；
  - admin headers + seed 后顶层 envelope 字段 + section camelCase shape 正确。
"""

from __future__ import annotations

import json

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.infrastructure import database as dbModule
from app.models.menu_config import MenuConfig
from app.tests._nav_menu_support import (
    NAV_PATH,
    REPO_ROOT,
    relaxMenuConstraints,
    restoreMenuConstraints,
)
from app.tests._nav_menu_support import (
    addMenuRow as _addRow,
)
from app.tests._nav_menu_support import (
    leafCodesOf as _leafCodes,
)
from app.tests._nav_menu_support import (
    loadNavFixture as _loadFixture,
)
from app.tests._nav_menu_support import (
    mkDbUser as _mkDbUser,
)
from app.tests._nav_menu_support import (
    seedBusinessMigratedTree as _seedBusinessMigratedTree,
)
from app.tests._nav_menu_support import (
    seedTechnicalMigratedTree as _seedTechnicalMigratedTree,
)
from app.tests._nav_menu_support import (
    walkPages as _walkPages,
)

pytestmark = pytest.mark.integration


def _visibleSectionCount() -> int:
    """迁移后旧接口投影里可见旧分区数量（由种子条目 + 旧父级推导）。"""
    from scripts.seed_menu_config import ITEMS

    return len({
        item["legacy_parent"] for item in ITEMS if item.get("visible", True)
    })


ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}


async def _clean(dbSession: AsyncSession) -> None:
    """每测试独立清理 menu_config 表，避免依赖全局 TRUNCATE 顺序。"""
    await dbSession.execute(delete(MenuConfig).where(MenuConfig.id.is_not(None)))
    await dbSession.commit()


async def _seedMenuConfig(dbSession: AsyncSession) -> int:
    """通过全局会话工厂跑幂等 seed。"""
    from scripts.seed_menu_config import seed_menu_config

    factory = dbModule.getSessionFactory()
    return await seed_menu_config(factory)


async def test_returns_200_with_default_stub_user_when_no_headers(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """stub auth 兜底：无 header 也返回 200（生产部署必须关闭 stub）。

    复盘：dependencies.py 的 getCurrentUser 在 AUTH_STUB_ENABLED=1 时
    不抛 401 而是回退到 CurrentUser(userId='anonymous', roles=('user','admin'))，
    所以这个端点对所有登录用户都开放（菜单渲染需要）。
    """
    await _clean(dbSession)
    await _seedMenuConfig(dbSession)

    resp = await client.get("/api/v1/menu-config")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["version"] == "2026-09-01"
    # 分区数从种子推导（2026-12-27 收口后：12 个一级类，均可见）—— 写死数字会随新分区持续失修。
    assert len(body["sections"]) == _visibleSectionCount()


async def test_authenticated_returns_sections_with_expected_shape(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """admin headers + seed：顶层 envelope + section camelCase 字段。"""
    await _clean(dbSession)
    await _seedMenuConfig(dbSession)

    resp = await client.get("/api/v1/menu-config", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["version"] == "2026-09-01"
    assert isinstance(body["sections"], list)
    assert len(body["sections"]) == _visibleSectionCount()

    first = body["sections"][0]
    # Pydantic CamelModel 产出的字段名（与 brief 一致）
    assert set(first.keys()) >= {
        "code",
        "labelKey",
        "iconCode",
        "sortOrder",
        "permissionCode",
        "roles",
        "children",
    }
    assert isinstance(first["children"], list)
    # AI Agent 类别有 3 个叶子项（chat / agentRuntime / agents）
    assert len(first["children"]) >= 1


async def test_section_children_have_path_and_camel_case_keys(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """叶子项：camelCase 字段齐全 + path 非空。"""
    await _clean(dbSession)
    await _seedMenuConfig(dbSession)

    resp = await client.get("/api/v1/menu-config", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    sections = resp.json()["sections"]

    # 找一个含叶子项的 section（AI Agent 必有 item.chat）
    children = next(s["children"] for s in sections if s["children"])
    assert len(children) >= 1

    leaf = children[0]
    assert set(leaf.keys()) >= {
        "code",
        "labelKey",
        "iconCode",
        "sortOrder",
        "permissionCode",
        "roles",
        "path",
    }
    assert isinstance(leaf["path"], str) and leaf["path"].startswith("/")


async def test_empty_db_returns_zero_sections_not_error(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """空库：返回 0 sections 而非 5xx（允许菜单系统尚未初始化）。"""
    await _clean(dbSession)

    resp = await client.get("/api/v1/menu-config", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["version"] == "2026-09-01"
    assert body["sections"] == []


# ---------------------------------------------------------------------------
# NAV-02: 递归用户导航 / 旧接口兼容 / 异常树 / 查询计数
# ---------------------------------------------------------------------------

@pytest.fixture()
def enableNavCenters(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_NAV_CENTERS", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


@pytest.fixture()
def disableNavCenters(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_NAV_CENTERS", "false")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


@pytest.fixture()
async def relaxedMenuConstraints(dbSession: AsyncSession):
    await relaxMenuConstraints(dbSession)
    try:
        yield
    finally:
        await restoreMenuConstraints(dbSession)


async def test_navigation_disabled_by_default_returns_404_code(
    client: AsyncClient, dbSession: AsyncSession, disableNavCenters: None
) -> None:
    """ENABLE_NAV_CENTERS=false ⇒ 新接口 404 NAV_CENTERS_DISABLED；旧接口照常。"""
    await _seedMenuConfig(dbSession)
    resp = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
    assert resp.status_code == 404, resp.text
    assert resp.json()["detail"] == {"code": "NAV_CENTERS_DISABLED", "message": "新导航未启用"}

    old = await client.get("/api/v1/menu-config", headers=ADMIN_HEADERS)
    assert old.status_code == 200, old.text


async def test_navigation_matches_business_fixture_exactly(
    client: AsyncClient, dbSession: AsyncSession, enableNavCenters: None
) -> None:
    """业务视角最小响应与 NAV-01 冻结样本逐字段一致（v1 响应样本）。"""
    await _seedBusinessMigratedTree(dbSession)
    resp = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    assert resp.headers.get("cache-control") == "no-store"
    assert resp.json() == _loadFixture("navigation.business.json")


async def test_navigation_matches_technical_fixture_exactly(
    client: AsyncClient, dbSession: AsyncSession, enableNavCenters: None
) -> None:
    """技术视角最小响应与冻结样本一致（含 focusTarget / allowedQuery）。"""
    await _seedTechnicalMigratedTree(dbSession)
    resp = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    assert resp.json() == _loadFixture("navigation.technical.json")


async def test_navigation_dual_perspective_emits_aliases_without_extra_grants(
    client: AsyncClient, dbSession: AsyncSession, enableNavCenters: None
) -> None:
    """双视角：同一 code 多投影（canonical:false, aliasOf=code），投影不新增叶数/授权。"""
    await _clean(dbSession)
    center = await _addRow(
        session=dbSession, code="center.data", label_key="nav.center.data",
        icon_code="cluster", sort_order=40,
    )
    businessGroup = await _addRow(
        dbSession, "group.data.business.architecture", parent_id=center.id,
        label_key="nav.group.data.business.architecture", sort_order=10,
    )
    await _addRow(
        dbSession, "item.dataDomains", parent_id=businessGroup.id, path="/data-domains",
        label_key="数据域", icon_code="cluster", sort_order=10,
    )
    await _addRow(
        dbSession, "group.data.business.semantics", parent_id=center.id,
        label_key="nav.group.data.business.semantics", sort_order=20,
    )
    techGroup = await _addRow(
        dbSession, "group.data.tech.ontology", parent_id=center.id,
        label_key="nav.group.data.tech.ontology", sort_order=70,
    )
    await _addRow(
        dbSession, "item.ontology", parent_id=techGroup.id, path="/ontology",
        label_key="本体管理", icon_code="partition", sort_order=10,
    )
    await _addRow(
        dbSession, "item.ontologyProperties", parent_id=techGroup.id, path="/ontology-properties",
        label_key="本体属性管理", icon_code="tags", sort_order=20,
    )
    await dbSession.commit()

    resp = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    centerData = body["centers"][0]
    assert centerData["code"] == "center.data"
    assert centerData["perspectives"] == ["business", "technical"]
    assert centerData["defaultPerspective"] == "business"
    pages = _walkPages(body["centers"])
    ontologyNodes = [p for p in pages if p["code"] == "item.ontology"]
    assert len(ontologyNodes) == 3
    canonical = [p for p in ontologyNodes if p["canonical"]]
    assert len(canonical) == 1
    assert canonical[0]["presentationId"] == "item.ontology#technical"
    aliasIds = {p["presentationId"] for p in ontologyNodes if not p["canonical"]}
    assert aliasIds == {"item.ontology#business-semantics", "item.ontology#business-relation"}
    assert all(p["aliasOf"] == "item.ontology" for p in ontologyNodes if not p["canonical"])
    for alias in ontologyNodes:
        if alias["presentationId"] == "item.ontology#business-relation":
            assert alias["focusTarget"] == {"path": "/ontology", "query": {"tab": "semanticRelation"}}
    propsNodes = [p for p in pages if p["code"] == "item.ontologyProperties"]
    assert {p["presentationId"] for p in propsNodes} == {
        "item.ontologyProperties#technical",
        "item.ontologyProperties#business-property",
    }
    # 投影不增加授权叶数：去重叶码就是三个物理叶
    assert _leafCodes(body) == {"item.dataDomains", "item.ontology", "item.ontologyProperties"}


async def test_navigation_user_grants_union_and_empty_auth_is_empty(
    client: AsyncClient, dbSession: AsyncSession, enableNavCenters: None
) -> None:
    """空授权返回空树（不等于全部）；direct∪role∪org 合集生效且不越权。"""
    await _clean(dbSession)
    qaCenter = await _addRow(dbSession, "center.qa", label_key="nav.center.qa", sort_order=10)
    entry = await _addRow(
        dbSession, "group.qa.entry", parent_id=qaCenter.id,
        label_key="nav.group.qa.entry", sort_order=10,
    )
    await _addRow(
        dbSession, "item.chat", parent_id=entry.id, path="/chat",
        label_key="SI智脑", icon_code="message", sort_order=10,
    )
    brand = await _addRow(
        dbSession, "group.utility.brand", parent_id=qaCenter.id,
        label_key="nav.group.utility.brand", sort_order=10,
    )
    await _addRow(
        dbSession, "item.home", parent_id=brand.id, path="/home",
        label_key="首页", icon_code="appstore", sort_order=10,
    )
    knowledge = await _addRow(
        dbSession, "center.knowledge", label_key="nav.center.knowledge", sort_order=30
    )
    asset = await _addRow(
        dbSession, "group.knowledge.asset", parent_id=knowledge.id,
        label_key="nav.group.knowledge.asset", sort_order=10,
    )
    await _addRow(
        dbSession, "item.documents", parent_id=asset.id, path="/documents",
        label_key="文档中心", icon_code="file", sort_order=10,
    )
    await _addRow(
        dbSession, "item.wikiChat", parent_id=asset.id, path="/wiki-chat",
        label_key="Wiki Chat", icon_code="message", sort_order=20,
    )
    await dbSession.commit()

    await _mkDbUser(dbSession, "empty-user")
    emptyResp = await client.get(NAV_PATH, headers={"X-User-Id": "empty-user"})
    assert emptyResp.status_code == 200, emptyResp.text
    assert emptyResp.json()["centers"] == []
    assert emptyResp.json()["utilities"] == []

    await _mkDbUser(
        dbSession,
        "union-user",
        role_menus=("item.documents",),
        org_menus=("item.chat", "item.documents"),
        direct_menus=("item.home", "item.chat"),
    )
    resp = await client.get(NAV_PATH, headers={"X-User-Id": "union-user"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert _leafCodes(body) == {"item.chat", "item.home", "item.documents"}
    assert "item.wikiChat" not in _leafCodes(body)
    assert [p["code"] for p in body["utilities"]] == ["item.home"]

    await _mkDbUser(dbSession, "home-only", direct_menus=("item.home",))
    homeResp = await client.get(NAV_PATH, headers={"X-User-Id": "home-only"})
    assert homeResp.status_code == 200, homeResp.text
    assert homeResp.json()["centers"] == []
    assert [p["code"] for p in homeResp.json()["utilities"]] == ["item.home"]


async def test_navigation_admin_still_subject_to_visibility_and_flags(
    client: AsyncClient, dbSession: AsyncSession, enableNavCenters: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """admin 受 visible 与功能开关约束；隐藏祖先子树不泄漏、不产生告警。"""
    await _clean(dbSession)
    data = await _addRow(dbSession, "center.data", label_key="nav.center.data", sort_order=40)
    hiddenGroup = await _addRow(
        dbSession, "group.data.business.architecture", parent_id=data.id,
        label_key="nav.group.data.business.architecture", sort_order=10, visible=False,
    )
    await _addRow(
        dbSession, "item.businessObjects", parent_id=hiddenGroup.id, path="/business-objects",
        label_key="业务对象", sort_order=20, visible=True,
    )
    visibleGroup = await _addRow(
        dbSession, "group.data.business.metrics", parent_id=data.id,
        label_key="nav.group.data.business.metrics", sort_order=30,
    )
    await _addRow(
        dbSession, "item.kpiCatalog", parent_id=visibleGroup.id, path="/kpi-catalog",
        label_key="业务指标", sort_order=10,
    )
    hiddenLeaf = await _addRow(
        dbSession, "item.kpiGovernance", parent_id=visibleGroup.id, path="/kpi-governance",
        label_key="menu.item.kpiGovernance", sort_order=20, visible=False,
    )
    appCenter = await _addRow(dbSession, "center.app", label_key="nav.center.app", sort_order=20)
    design = await _addRow(
        dbSession, "group.app.design", parent_id=appCenter.id,
        label_key="nav.group.app.design", sort_order=10,
    )
    await _addRow(
        dbSession, "item.aiApplications", parent_id=design.id, path="/admin/ai-applications",
        label_key="AI 应用管理", sort_order=10,
    )
    await dbSession.commit()

    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "false")
    getSettings.cache_clear()
    resp = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert _leafCodes(body) == {"item.kpiCatalog"}
    assert hiddenLeaf.code not in _leafCodes(body)
    assert "center.app" not in {c["code"] for c in body["centers"]}
    assert body["warnings"] == []

    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    getSettings.cache_clear()
    resp2 = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
    assert "item.aiApplications" in _leafCodes(resp2.json())


@pytest.mark.parametrize(
    "fixture_name",
    ["cycle.json", "missing-parent.json", "hidden-ancestor.json", "duplicate-code.json"],
)
async def test_navigation_abnormal_trees_match_fixture_expectations(
    client: AsyncClient,
    dbSession: AsyncSession,
    enableNavCenters: None,
    relaxedMenuConstraints: None,
    fixture_name: str,
) -> None:
    """异常树（环/缺父/隐藏祖先/重复码）：排除且保留健康分支 + warnings。"""
    await _clean(dbSession)
    fixture = json.loads((REPO_ROOT / "docs/nav/fixtures/abnormal" / fixture_name).read_text())
    for row in fixture["input"]["rows"]:
        await _addRow(
            dbSession,
            row["code"],
            row_id=row["id"],
            parent_id=row["parent_id"],
            path=row["path"],
            label_key=row["label_key"],
            icon_code=row.get("icon_code"),
            sort_order=row["sort_order"],
            visible=row["visible"],
        )
    await dbSession.commit()

    resp = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    expected = fixture["expected"]
    assert [c["code"] for c in body["centers"]] == expected["centerCodes"]
    leafCodes = _leafCodes(body)
    assert leafCodes == set(expected["leafCodes"])
    assert leafCodes.isdisjoint(set(expected["omittedLeafCodes"]))
    assert sorted(body["warnings"], key=lambda w: (w["code"], w["reason"])) == sorted(
        expected["warnings"], key=lambda w: (w["code"], w["reason"])
    )


async def test_navigation_pre_migration_seed_is_empty_with_outside_center_warnings(
    client: AsyncClient, dbSession: AsyncSession, enableNavCenters: None
) -> None:
    """迁移前旧根（section.* 等）即使误开开关也按 OUTSIDE_CENTER 排除，不当作中心。"""
    from app.tests._nav_migration_fixture import seedLegacyTree

    await seedLegacyTree(dbSession)
    resp = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["centers"] == []
    assert body["utilities"] == []
    outside = [w for w in body["warnings"] if w["reason"] == "OUTSIDE_CENTER"]
    assert {w["code"] for w in outside} >= {"section.aiAgent", "ontologycon", "serviceconfig"}
    assert not any(p["path"] for c in body["centers"] for p in _walkPages([c]))


async def test_navigation_query_count_does_not_grow_with_node_count(
    client: AsyncClient, dbSession: AsyncSession, enableNavCenters: None
) -> None:
    """节点数从 3 → 30 不产生逐节点 SQL（查询计数恒定）。"""
    await _clean(dbSession)
    center = await _addRow(dbSession, "center.data", label_key="nav.center.data", sort_order=40)
    group = await _addRow(
        dbSession, "group.data.tech.ontology", parent_id=center.id,
        label_key="nav.group.data.tech.ontology", sort_order=70,
    )
    await _addRow(
        dbSession, "item.ontology", parent_id=group.id, path="/ontology",
        label_key="本体管理", sort_order=1,
    )

    async def _addCustomLeaves(count: int) -> None:
        for idx in range(count):
            await _addRow(
                dbSession,
                f"item.navQueryTest{idx}",
                parent_id=group.id,
                path=f"/nav-query-test-{idx}",
                label_key=f"q{idx}",
                sort_order=10 + idx,
            )
        await dbSession.commit()

    async def _countQueries() -> int:
        engine = dbModule.getEngine()
        statements: list[str] = []

        def _before(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", _before)
        try:
            resp = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
            assert resp.status_code == 200, resp.text
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", _before)
        return len(statements)

    await _addCustomLeaves(3)
    countWith3 = await _countQueries()
    await dbSession.execute(delete(MenuConfig).where(MenuConfig.code.like("item.navQueryTest%")))
    await dbSession.commit()
    await _addCustomLeaves(30)
    countWith30 = await _countQueries()
    assert countWith3 == countWith30
    assert countWith3 < 10


async def test_navigation_internal_error_returns_structured_500(
    client: AsyncClient, enableNavCenters: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.api.v1.menu_config as menuConfigApi

    async def _boom(*_args, **_kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(menuConfigApi, "buildNavigation", _boom)
    resp = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
    assert resp.status_code == 500, resp.text
    detail = resp.json()["detail"]
    assert detail["code"] == "NAV_INTERNAL_ERROR"
    assert "secret internal detail" not in json.dumps(detail)


async def test_old_menu_config_post_migration_uses_legacy_projection(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """迁移后旧接口按 legacyParents 重建两层 DTO，叶子字段取 DB 当前值。"""
    await _seedBusinessMigratedTree(dbSession)
    # 模拟迁移后旧分区成为隐藏墓碑（旧接口不得依赖旧分区行）
    await _addRow(
        dbSession, "section.aiAgent", label_key="menu.section.aiAgent",
        icon_code="robot", sort_order=100, visible=False,
    )
    await dbSession.commit()

    resp = await client.get("/api/v1/menu-config", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["version"] == "2026-09-01"
    assert body["sections"], "迁移后旧投影不能为空"
    assert all(section["path"] is None for section in body["sections"])
    assert all(child["path"] for section in body["sections"] for child in section["children"])
    # 旧 section 是冻结合成元数据 + legacyParents 分组，不出现新中心/分组行
    sections = {s["code"]: s for s in body["sections"]}
    assert list(sections) == ["section.aiAgent", "section.bizConfig", "serviceconfig"]
    assert sections["section.aiAgent"]["labelKey"] == "menu.section.aiAgent"
    assert sections["section.aiAgent"]["iconCode"] == "robot"
    assert sections["section.bizConfig"]["labelKey"] == "本体配置"
    assert sections["serviceconfig"]["labelKey"] == "数据治理"
    assert {c["code"] for c in sections["section.aiAgent"]["children"]} == {"item.home"}
    assert {c["code"] for c in sections["section.bizConfig"]["children"]} == {
        "item.businessObjects",
        "item.kpiCatalog",
        "item.kpiGovernance",
        "item.objectWorkbench",
    }
    assert {c["code"] for c in sections["serviceconfig"]["children"]} == {"item.dataDomains"}
    # DB 当前字段沿用
    home = next(c for c in sections["section.aiAgent"]["children"] if c["code"] == "item.home")
    assert home["labelKey"] == "首页" and home["path"] == "/home"

    # 旧版有效叶码与新导航叶码集合一致（同一 E(user)）
    from app.dependencies import CurrentUser
    from app.services.menu_visibility import resolveVisibleMenuCodes

    assert await resolveVisibleMenuCodes(
        dbSession,
        user=CurrentUser(userId="admin-sync", roles=("admin",), dbUserId=None),
    ) == {c["code"] for s in body["sections"] for c in s["children"]}


async def test_old_menu_config_projection_does_not_restore_revoked_grant(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """撤权后旧投影实时重建：不能从旧快照恢复已撤权入口。"""
    await _seedBusinessMigratedTree(dbSession)
    userId, _, _ = await _mkDbUser(dbSession, "legacy-revoke", direct_menus=("item.home",))
    headers = {"X-User-Id": "legacy-revoke"}
    before = await client.get("/api/v1/menu-config", headers=headers)
    assert before.status_code == 200, before.text
    assert {
        c["code"] for s in before.json()["sections"] for c in s["children"]
    } == {"item.home"}

    from app.domain.models import PermissionGrant

    grant = (
        await dbSession.execute(
            select(PermissionGrant).where(
                PermissionGrant.subject_type == "USER",
                PermissionGrant.subject_id == userId,
                PermissionGrant.menu_code == "item.home",
            )
        )
    ).scalar_one()
    await dbSession.delete(grant)
    await dbSession.commit()

    after = await client.get("/api/v1/menu-config", headers=headers)
    assert after.status_code == 200, after.text
    assert after.json()["sections"] == []


async def test_old_menu_config_projection_missing_legacy_parent_is_fail_closed(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """缺失旧父级投影的叶不猜归属（fail-closed），并提供 07 可读缺口接口。"""
    await _seedBusinessMigratedTree(dbSession)
    group = (
        await dbSession.execute(
            select(MenuConfig).where(MenuConfig.code == "group.data.business.architecture")
        )
    ).scalar_one()
    await _addRow(
        dbSession,
        "item.customNoLegacyParent",
        parent_id=group.id,
        path="/custom-no-legacy-parent",
        label_key="自定义入口",
        sort_order=99,
    )
    await dbSession.commit()

    old = await client.get("/api/v1/menu-config", headers=ADMIN_HEADERS)
    assert old.status_code == 200, old.text
    codes = {c["code"] for s in old.json()["sections"] for c in s["children"]}
    assert "item.customNoLegacyParent" not in codes

    from app.services.nav_metadata import missingLegacyProjectionCodes

    assert missingLegacyProjectionCodes(
        ["item.customNoLegacyParent", "item.home"]
    ) == ("item.customNoLegacyParent",)


async def test_navigation_hidden_root_does_not_leak_leaves(
    client: AsyncClient, dbSession: AsyncSession, enableNavCenters: None
) -> None:
    """隐藏根中心（visible=false）即使叶自身可见也绝不泄漏，且无异常告警。"""
    await _clean(dbSession)
    center = await _addRow(
        dbSession, "center.data", label_key="nav.center.data", icon_code="cluster",
        sort_order=40, visible=False,
    )
    group = await _addRow(
        dbSession, "group.data.tech.ontology", parent_id=center.id,
        label_key="nav.group.data.tech.ontology", sort_order=70,
    )
    await _addRow(
        dbSession, "item.ontology", parent_id=group.id, path="/ontology",
        label_key="本体管理", icon_code="partition", sort_order=10, visible=True,
    )
    await dbSession.commit()

    resp = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["centers"] == []
    assert body["utilities"] == []
    assert body["warnings"] == []


async def test_navigation_isolates_no_path_node_with_warning(
    client: AsyncClient, dbSession: AsyncSession, enableNavCenters: None
) -> None:
    """无路径畸形节点（path=NULL 且非中心根/一级组）隔离 + OUTSIDE_CENTER 告警。"""
    await _clean(dbSession)
    center = await _addRow(
        dbSession, "center.data", label_key="nav.center.data", icon_code="cluster", sort_order=40
    )
    group = await _addRow(
        dbSession, "group.data.tech.ontology", parent_id=center.id,
        label_key="nav.group.data.tech.ontology", sort_order=70,
    )
    await _addRow(
        dbSession, "item.ontology", parent_id=group.id, path="/ontology",
        label_key="本体管理", icon_code="partition", sort_order=10,
    )
    malformed = await _addRow(
        dbSession, "item.noPathMalformed", parent_id=group.id, path=None,
        label_key="无路径畸形节点", sort_order=20,
    )
    await _addRow(
        dbSession, "item.underNoPath", parent_id=malformed.id, path="/under-no-path",
        label_key="畸形节点下叶", sort_order=10,
    )
    await dbSession.commit()

    resp = await client.get(NAV_PATH, headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert _leafCodes(body) == {"item.ontology"}
    assert sorted(body["warnings"], key=lambda w: (w["code"], w["reason"])) == [
        {"code": "item.noPathMalformed", "reason": "OUTSIDE_CENTER"}
    ]
