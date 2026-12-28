"""GET /api/v1/menu-config/tree + 拖拽循环检测集成测试（feat-menu-tree）。

覆盖：
  - GET /tree 返回嵌套结构（section→item 2 层，admin only）
  - GET /tree 含不可见项（与 /menu-config 可见性过滤语义独立）
  - PUT /{code} parent_code 切叶子项到另一 section → 200
  - PUT /{code} parent_code 把叶子挂到自己后代 → 422（_would_create_menu_cycle）
  - PUT /{code} parent_code self-parent → 422（重复校验）
  - DELETE /{code} section 含子项 → 409（保留原约束）
"""

from __future__ import annotations

import asyncio

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import AuditOutbox, PermissionGrant
from app.infrastructure import database as dbModule
from app.models.home_favorite import UserMenuFavorite
from app.models.menu_config import MenuConfig

pytestmark = pytest.mark.integration


ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}
USER_HEADERS = {"X-User-Id": "test-user", "X-User-Roles": "user"}


async def _clean(dbSession: AsyncSession) -> None:
    """每测试独立清理 menu_config 表，避免依赖全局 TRUNCATE 顺序。"""
    await dbSession.execute(delete(MenuConfig).where(MenuConfig.id.is_not(None)))
    await dbSession.commit()


async def _seed(dbSession: AsyncSession) -> int:
    """旧 2 层管理树夹具（旧 12 类升级输入；管理端 3 层属 NAV-04）。"""
    from app.tests._nav_migration_fixture import seedLegacyTree

    ids = await seedLegacyTree(dbSession)
    return len(ids)


def _find_section(sections: list[dict], code: str) -> dict:
    for s in sections:
        if s["code"] == code:
            return s
    raise AssertionError(f"section 不存在: {code}")


# ---------------------------------------------------------------------------
# GET /tree
# ---------------------------------------------------------------------------


async def test_tree_admin_only_returns_nested_structure(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """GET /tree：admin 返回嵌套结构（每 section 含 children 数组）。"""
    await _clean(dbSession)
    await _seed(dbSession)

    resp = await client.get("/api/v1/menu-config/tree", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    sections = resp.json()
    assert isinstance(sections, list)
    assert len(sections) >= 1

    # 至少一个 section 含 children + children 项必为 dict
    ai_agent = _find_section(sections, "section.aiAgent")
    assert isinstance(ai_agent["children"], list)
    assert len(ai_agent["children"]) >= 1
    first_leaf = ai_agent["children"][0]
    assert first_leaf["path"] is not None  # 叶子项 path 非空
    assert "children" in first_leaf  # Pydantic 仍产出 children 字段


async def test_tree_non_admin_forbidden(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """GET /tree：非 admin → 403。"""
    await _clean(dbSession)
    await _seed(dbSession)

    resp = await client.get("/api/v1/menu-config/tree", headers=USER_HEADERS)
    assert resp.status_code == 403, resp.text


async def test_tree_includes_invisible_nodes(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """GET /tree：含不可见项（与 /menu-config 的可见性过滤语义独立）。"""
    await _clean(dbSession)
    await _seed(dbSession)

    # 先把 item.chat 置为不可见
    put_resp = await client.put(
        "/api/v1/menu-config/item.chat",
        json={"visible": False},
        headers=ADMIN_HEADERS,
    )
    assert put_resp.status_code == 200, put_resp.text

    # /menu-config 默认仅返回可见项 → 验证 item.chat 不在侧边栏
    sidebar = await client.get("/api/v1/menu-config", headers=ADMIN_HEADERS)
    assert sidebar.status_code == 200
    sidebar_codes = {
        c["code"]
        for s in sidebar.json()["sections"]
        for c in s["children"]
    }
    assert "item.chat" not in sidebar_codes

    # /tree 应仍含 item.chat（visible=false 也在管理树里）
    tree = await client.get("/api/v1/menu-config/tree", headers=ADMIN_HEADERS)
    assert tree.status_code == 200
    found = next(
        (
            n
            for s in tree.json()
            for n in s["children"]
            if n["code"] == "item.chat"
        ),
        None,
    )
    assert found is not None
    assert found["visible"] is False


# ---------------------------------------------------------------------------
# PUT /{code} parent_code：合法移动
# ---------------------------------------------------------------------------


async def test_update_leaf_parent_moves_to_new_section(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """叶子项改 parent_code：从 section.aiAgent 切到 section.systemConfig → 200。"""
    await _clean(dbSession)
    await _seed(dbSession)

    resp = await client.put(
        "/api/v1/menu-config/item.chat",
        json={"parentCode": "section.systemConfig"},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["code"] == "item.chat"
    assert body["parentCode"] == "section.systemConfig"

    # 验证 /tree 也跟着移动
    tree = await client.get("/api/v1/menu-config/tree", headers=ADMIN_HEADERS)
    assert tree.status_code == 200
    ai_agent_codes = {n["code"] for n in _find_section(tree.json(), "section.aiAgent")["children"]}
    sys_codes = {n["code"] for n in _find_section(tree.json(), "section.systemConfig")["children"]}
    assert "item.chat" not in ai_agent_codes
    assert "item.chat" in sys_codes


# ---------------------------------------------------------------------------
# PUT /{code} parent_code：循环 / 非法
# ---------------------------------------------------------------------------


async def test_update_parent_self_cycle_rejected(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """section.parent_code = section 自身 → 422（重复校验 + 后端保护）。"""
    await _clean(dbSession)
    await _seed(dbSession)

    resp = await client.put(
        "/api/v1/menu-config/section.systemConfig",
        json={"parentCode": "section.systemConfig"},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 422, resp.text


async def test_update_section_into_another_section_rejected(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """section.parent_code = 另一个 section → 422（schema 强制：section 不能挂 parent）。"""
    await _clean(dbSession)
    await _seed(dbSession)

    resp = await client.put(
        "/api/v1/menu-config/section.systemConfig",
        json={"parentCode": "section.aiAgent"},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 422, resp.text


async def test_update_leaf_to_non_section_rejected(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """叶子.parent_code = 另一个叶子 → 422（_resolve_parent 校验）。"""
    await _clean(dbSession)
    await _seed(dbSession)

    # 把 item.chat 挂到 item.agentRuntime 下（叶子不能作为父级）
    resp = await client.put(
        "/api/v1/menu-config/item.chat",
        json={"parentCode": "item.agentRuntime"},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------------------
# DELETE /{code}：section 含子项 → 409（保留原约束）
# ---------------------------------------------------------------------------


async def test_delete_section_with_children_conflicts(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """section 含子项 → 409（与列表 UI 一致，UI 上 disabled 按钮 + 后端兜底）。"""
    await _clean(dbSession)
    await _seed(dbSession)

    resp = await client.delete(
        "/api/v1/menu-config/section.aiAgent",
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 409, resp.text


# ---------------------------------------------------------------------------
# NAV-02: 管理树孤儿不提升为根
# ---------------------------------------------------------------------------


async def test_tree_does_not_promote_orphans_to_root(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """/tree：parent_id 指向不存在行的孤儿及其子树不提升、不返回。"""
    await _clean(dbSession)
    await dbSession.execute(
        text("ALTER TABLE menu_config DROP CONSTRAINT IF EXISTS fk_menu_config_parent")
    )
    await dbSession.commit()
    try:
        root = MenuConfig(code="center.data", label_key="nav.center.data", sort_order=40)
        dbSession.add(root)
        await dbSession.flush()
        dbSession.add(
            MenuConfig(
                code="item.ontology",
                parent_id=root.id,
                label_key="本体管理",
                sort_order=10,
                path="/ontology",
            )
        )
        orphan = MenuConfig(
            code="item.orphan",
            parent_id=999,
            label_key="orphan",
            sort_order=20,
            path="/orphan",
        )
        dbSession.add(orphan)
        await dbSession.commit()
        dbSession.add(
            MenuConfig(
                code="item.orphanChild",
                parent_id=orphan.id,
                label_key="orphan child",
                sort_order=1,
                path="/orphan-child",
            )
        )
        await dbSession.commit()

        resp = await client.get("/api/v1/menu-config/tree", headers=ADMIN_HEADERS)
        assert resp.status_code == 200, resp.text
        roots = resp.json()
        assert [node["code"] for node in roots] == ["center.data"]
        codes = set()
        for node in roots:
            codes.add(node["code"])
            codes.update(child["code"] for child in node["children"])
        assert codes == {"center.data", "item.ontology"}
    finally:
        await _clean(dbSession)
        names = set(
            (
                await dbSession.execute(
                    text(
                        "SELECT conname FROM pg_constraint "
                        "WHERE conrelid = 'menu_config'::regclass"
                    )
                )
            ).scalars().all()
        )
        if "fk_menu_config_parent" not in names:
            await dbSession.execute(
                text(
                    "ALTER TABLE menu_config ADD CONSTRAINT fk_menu_config_parent "
                    "FOREIGN KEY (parent_id) REFERENCES menu_config(id) ON DELETE CASCADE"
                )
            )
            await dbSession.commit()


# ---------------------------------------------------------------------------
# NAV-04: 统一校验 / 层级约束 / 移动一致性 / 删除守卫 / 并发重验
# ---------------------------------------------------------------------------


async def _addNode(
    dbSession: AsyncSession,
    code: str,
    *,
    parentId: int | None = None,
    path: str | None = None,
    sortOrder: int = 0,
    visible: bool = True,
) -> MenuConfig:
    row = MenuConfig(
        code=code,
        parent_id=parentId,
        label_key=code,
        sort_order=sortOrder,
        path=path,
        visible=visible,
    )
    dbSession.add(row)
    await dbSession.flush()
    return row


def _findNode(
    nodes: list[dict], code: str
) -> dict | None:
    for node in nodes:
        if node["code"] == code:
            return node
        hit = _findNode(node.get("children", []), code)
        if hit is not None:
            return hit
    return None


async def test_create_supports_center_page_and_center_group_page(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """合法形状：中心→页、中心→组→页均 201，节点类型字段正确。"""
    await _clean(dbSession)
    center = await client.post(
        "/api/v1/menu-config",
        headers=ADMIN_HEADERS,
        json={"code": "center.c1", "label_key": "中心C1"},
    )
    assert center.status_code == 201, center.text
    assert center.json()["kind"] == "center"
    assert center.json()["legacyRoot"] is False

    page = await client.post(
        "/api/v1/menu-config",
        headers=ADMIN_HEADERS,
        json={
            "code": "item.p1",
            "label_key": "页面P1",
            "path": "/p1",
            "parent_code": "center.c1",
        },
    )
    assert page.status_code == 201, page.text
    assert page.json()["kind"] == "page"

    group = await client.post(
        "/api/v1/menu-config",
        headers=ADMIN_HEADERS,
        json={
            "code": "group.g1",
            "label_key": "分组G1",
            "parent_code": "center.c1",
        },
    )
    assert group.status_code == 201, group.text
    assert group.json()["kind"] == "group"

    nested = await client.post(
        "/api/v1/menu-config",
        headers=ADMIN_HEADERS,
        json={
            "code": "item.p2",
            "label_key": "页面P2",
            "path": "/p2",
            "parent_code": "group.g1",
        },
    )
    assert nested.status_code == 201, nested.text

    tree = await client.get("/api/v1/menu-config/tree", headers=ADMIN_HEADERS)
    assert tree.status_code == 200
    root = _find_section(tree.json(), "center.c1")
    assert {c["code"] for c in root["children"]} == {"item.p1", "group.g1"}
    groupNode = _findNode(root["children"], "group.g1")
    assert groupNode is not None
    assert [c["code"] for c in groupNode["children"]] == ["item.p2"]


async def test_create_fourth_level_and_leaf_child_rejected_without_write(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """四级菜单（分组嵌分组 / 页面挂子项）→ 422，且库内无新增行。"""
    await _clean(dbSession)
    center = await _addNode(dbSession, "center.c1")
    group = await _addNode(dbSession, "group.g1", parentId=center.id)
    page = await _addNode(
        dbSession, "item.p1", parentId=group.id, path="/p1"
    )
    await dbSession.commit()

    deep = await client.post(
        "/api/v1/menu-config",
        headers=ADMIN_HEADERS,
        json={
            "code": "group.g2",
            "label_key": "四级分组",
            "parent_code": "group.g1",
        },
    )
    assert deep.status_code == 422, deep.text

    leafChild = await client.post(
        "/api/v1/menu-config",
        headers=ADMIN_HEADERS,
        json={
            "code": "item.child",
            "label_key": "叶子子项",
            "path": "/child",
            "parent_code": "item.p1",
        },
    )
    assert leafChild.status_code == 422, leafChild.text

    rows = (await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)).json()
    codes = {r["code"] for r in rows}
    assert "group.g2" not in codes
    assert "item.child" not in codes
    assert page.path == "/p1"


async def test_create_eighth_top_level_center_rejected_legacy_roots_not_counted(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """顶层中心上限 7：第八个 center.* 422；旧根存档不占额度。"""
    await _clean(dbSession)
    for i in range(7):
        await _addNode(dbSession, f"center.c{i}")
    await _addNode(dbSession, "section.legacyA")
    await _addNode(dbSession, "ontologycon")
    await dbSession.commit()

    eighth = await client.post(
        "/api/v1/menu-config",
        headers=ADMIN_HEADERS,
        json={"code": "center.eighth", "label_key": "第八中心"},
    )
    assert eighth.status_code == 422, eighth.text
    assert "7" in eighth.json().get("error", "") + eighth.json().get("message", "")

    legacy = await client.post(
        "/api/v1/menu-config",
        headers=ADMIN_HEADERS,
        json={"code": "section.legacyB", "label_key": "旧根B"},
    )
    assert legacy.status_code == 201, legacy.text

    rows = (await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)).json()
    codes = {r["code"] for r in rows}
    assert "center.eighth" not in codes
    assert "section.legacyB" in codes


async def test_valid_move_persists_and_preserves_id_code_grants_favorites(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """合法换组后刷新保持；id/code/授权/收藏与 visible 均不变。"""
    await _clean(dbSession)
    center = await _addNode(dbSession, "center.c1")
    g1 = await _addNode(dbSession, "group.g1", parentId=center.id)
    await _addNode(dbSession, "group.g2", parentId=center.id)
    page = await _addNode(dbSession, "item.p", parentId=g1.id, path="/p", visible=False)
    dbSession.add(PermissionGrant(subject_type="USER", subject_id=42, menu_code="item.p"))
    dbSession.add(UserMenuFavorite(user_id="u1", menu_code="item.p"))
    await dbSession.commit()

    beforeRows = (
        await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)
    ).json()
    before = next(r for r in beforeRows if r["code"] == "item.p")
    assert before["hasGrants"] is True
    assert before["favoriteCount"] == 1

    resp = await client.put(
        "/api/v1/menu-config/item.p",
        headers=ADMIN_HEADERS,
        json={"parentCode": "group.g2"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["parentCode"] == "group.g2"
    assert resp.json()["id"] == before["id"]
    assert resp.json()["visible"] is False

    afterRows = (
        await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)
    ).json()
    after = next(r for r in afterRows if r["code"] == "item.p")
    assert after["parentCode"] == "group.g2"
    assert after["id"] == before["id"]
    assert after["visible"] is False

    grants = (
        await dbSession.execute(
            select(PermissionGrant.menu_code).where(PermissionGrant.menu_code == "item.p")
        )
    ).scalars().all()
    favorites = (
        await dbSession.execute(
            select(UserMenuFavorite.menu_code).where(UserMenuFavorite.menu_code == "item.p")
        )
    ).scalars().all()
    assert grants == ["item.p"]
    assert favorites == ["item.p"]
    assert page.id == before["id"]


async def test_move_cycle_rejected_without_partial_write(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """把分组移到自身后代（页面）下 → 422，原树保持不变。"""
    await _clean(dbSession)
    center = await _addNode(dbSession, "center.c1")
    group = await _addNode(dbSession, "group.g1", parentId=center.id)
    await _addNode(dbSession, "item.p", parentId=group.id, path="/p")
    await dbSession.commit()

    resp = await client.put(
        "/api/v1/menu-config/group.g1",
        headers=ADMIN_HEADERS,
        json={"parentCode": "item.p"},
    )
    assert resp.status_code == 422, resp.text

    tree = await client.get("/api/v1/menu-config/tree", headers=ADMIN_HEADERS)
    root = _find_section(tree.json(), "center.c1")
    groupNode = _findNode(root["children"], "group.g1")
    assert groupNode is not None and groupNode["parentCode"] == "center.c1"
    assert [c["code"] for c in groupNode["children"]] == ["item.p"]


async def test_move_group_under_group_or_center_under_node_rejected(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """超深（分组挂分组）/ 中心不能移动 → 422 且无部分写入。"""
    await _clean(dbSession)
    c1 = await _addNode(dbSession, "center.c1")
    c2 = await _addNode(dbSession, "center.c2")
    g1 = await _addNode(dbSession, "group.g1", parentId=c1.id)
    await _addNode(dbSession, "group.g2", parentId=c2.id)
    await _addNode(dbSession, "item.p", parentId=g1.id, path="/p")
    await dbSession.commit()

    deep = await client.put(
        "/api/v1/menu-config/group.g2",
        headers=ADMIN_HEADERS,
        json={"parentCode": "group.g1"},
    )
    assert deep.status_code == 422, deep.text

    centerMove = await client.put(
        "/api/v1/menu-config/center.c2",
        headers=ADMIN_HEADERS,
        json={"parentCode": "center.c1"},
    )
    assert centerMove.status_code == 422, centerMove.text

    rows = (await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)).json()
    byCode = {r["code"]: r for r in rows}
    assert byCode["group.g2"]["parentCode"] == "center.c2"
    assert byCode["center.c2"]["parentCode"] is None
    assert byCode["center.c1"]["parentCode"] is None


async def test_invalid_path_updates_rejected_and_kind_flip_rejected(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """非法 path（无 / 前缀 / 空白）与目录↔页面互转 → 422 且不落库。"""
    await _clean(dbSession)
    center = await _addNode(dbSession, "center.c1")
    await _addNode(dbSession, "item.p", parentId=center.id, path="/p")
    await dbSession.commit()

    for badPath in ("p-no-slash", " /space", "/has space", ""):
        resp = await client.put(
            "/api/v1/menu-config/item.p",
            headers=ADMIN_HEADERS,
            json={"path": badPath},
        )
        assert resp.status_code == 422, f"{badPath!r}: {resp.status_code} {resp.text}"

    clear = await client.put(
        "/api/v1/menu-config/item.p",
        headers=ADMIN_HEADERS,
        json={"path": None},
    )
    assert clear.status_code == 422, clear.text

    dirToPage = await client.put(
        "/api/v1/menu-config/center.c1",
        headers=ADMIN_HEADERS,
        json={"path": "/center-as-page"},
    )
    assert dirToPage.status_code == 422, dirToPage.text

    rows = (await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)).json()
    byCode = {r["code"]: r for r in rows}
    assert byCode["item.p"]["path"] == "/p"
    assert byCode["center.c1"]["path"] is None

    ok = await client.put(
        "/api/v1/menu-config/item.p",
        headers=ADMIN_HEADERS,
        json={"path": "/p2"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["path"] == "/p2"


async def test_code_immutable_on_update(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """code 创建后不可变：PUT 带 code 变更 → 422，原行不变。"""
    await _clean(dbSession)
    center = await _addNode(dbSession, "center.c1")
    await _addNode(dbSession, "item.p", parentId=center.id, path="/p")
    await dbSession.commit()

    resp = await client.put(
        "/api/v1/menu-config/item.p",
        headers=ADMIN_HEADERS,
        json={"code": "item.hacked", "labelKey": "改名"},
    )
    assert resp.status_code == 422, resp.text

    rows = (await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)).json()
    codes = {r["code"] for r in rows}
    assert "item.hacked" not in codes
    p = next(r for r in rows if r["code"] == "item.p")
    assert p["labelKey"] == "item.p"


async def test_missing_parent_orphan_rejected(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """父级不存在（孤儿）→ 404，且不产生新行/不改变原父级。"""
    await _clean(dbSession)
    center = await _addNode(dbSession, "center.c1")
    await _addNode(dbSession, "item.p", parentId=center.id, path="/p")
    await dbSession.commit()

    create = await client.post(
        "/api/v1/menu-config",
        headers=ADMIN_HEADERS,
        json={
            "code": "item.orphan",
            "label_key": "孤儿",
            "path": "/orphan",
            "parent_code": "missing.parent",
        },
    )
    assert create.status_code == 404, create.text

    move = await client.put(
        "/api/v1/menu-config/item.p",
        headers=ADMIN_HEADERS,
        json={"parentCode": "missing.parent"},
    )
    assert move.status_code == 404, move.text

    rows = (await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)).json()
    byCode = {r["code"]: r for r in rows}
    assert "item.orphan" not in byCode
    assert byCode["item.p"]["parentCode"] == "center.c1"


async def test_delete_guards_children_grants_favorites_and_clean_leaf(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """删除守卫：含子项 / 有授权 / 有收藏均 409 且不级联误删；干净叶子 204。"""
    await _clean(dbSession)
    center = await _addNode(dbSession, "center.c1")
    group = await _addNode(dbSession, "group.g1", parentId=center.id)
    granted = await _addNode(dbSession, "item.granted", parentId=group.id, path="/g")
    favorited = await _addNode(dbSession, "item.fav", parentId=center.id, path="/f")
    await _addNode(dbSession, "item.clean", parentId=center.id, path="/c")
    dbSession.add(
        PermissionGrant(subject_type="USER", subject_id=7, menu_code="item.granted")
    )
    dbSession.add(UserMenuFavorite(user_id="u1", menu_code="item.fav"))
    await dbSession.commit()

    nonEmpty = await client.delete(
        "/api/v1/menu-config/group.g1", headers=ADMIN_HEADERS
    )
    assert nonEmpty.status_code == 409, nonEmpty.text

    withGrant = await client.delete(
        "/api/v1/menu-config/item.granted", headers=ADMIN_HEADERS
    )
    assert withGrant.status_code == 409, withGrant.text
    assert "授权" in withGrant.json().get("error", "")

    withFav = await client.delete(
        "/api/v1/menu-config/item.fav", headers=ADMIN_HEADERS
    )
    assert withFav.status_code == 409, withFav.text
    assert "收藏" in withFav.json().get("error", "")

    clean = await client.delete(
        "/api/v1/menu-config/item.clean", headers=ADMIN_HEADERS
    )
    assert clean.status_code == 204, clean.text

    rows = (await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)).json()
    byCode = {r["code"]: r for r in rows}
    assert "item.clean" not in byCode
    assert "item.granted" in byCode and "item.fav" in byCode
    assert byCode["item.granted"]["hasGrants"] is True
    assert byCode["item.fav"]["favoriteCount"] == 1
    assert granted.parent_id == group.id and favorited.parent_id == center.id
    grants = (
        await dbSession.execute(
            select(PermissionGrant.menu_code).where(
                PermissionGrant.menu_code == "item.granted"
            )
        )
    ).scalars().all()
    favorites = (
        await dbSession.execute(
            select(UserMenuFavorite.menu_code).where(
                UserMenuFavorite.menu_code == "item.fav"
            )
        )
    ).scalars().all()
    assert grants == ["item.granted"]
    assert favorites == ["item.fav"]


async def test_admin_tree_and_rows_expose_kinds_and_queryable_legacy_roots(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """旧根可查并标记 legacyRoot；center/group/page 类型在 /tree 与 /admin 一致。"""
    await _clean(dbSession)
    center = await _addNode(dbSession, "center.c1")
    await _addNode(dbSession, "group.g1", parentId=center.id)
    await _addNode(dbSession, "item.p", parentId=center.id, path="/p")
    await _addNode(dbSession, "section.aiAgent")
    await dbSession.commit()

    rows = (await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)).json()
    byCode = {r["code"]: r for r in rows}
    assert byCode["center.c1"]["kind"] == "center"
    assert byCode["center.c1"]["legacyRoot"] is False
    assert byCode["group.g1"]["kind"] == "group"
    assert byCode["item.p"]["kind"] == "page"
    assert byCode["section.aiAgent"]["legacyRoot"] is True

    tree = await client.get("/api/v1/menu-config/tree", headers=ADMIN_HEADERS)
    assert tree.status_code == 200
    legacy = _find_section(tree.json(), "section.aiAgent")
    assert legacy["legacyRoot"] is True


async def test_concurrent_move_and_delete_serialize_and_revalidate(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """并发移动 + 删除：外部持有行锁时排队；拿到锁后重读状态并重验，无部分写入。

    T1: DELETE group.g2（空分组，初始可删）
    T2: PUT item.p parentCode=group.g2（初始合法）
    行锁串行化后只能一个成功：若 T1 先删成功 ⇒ T2 父级不存在 404；
    若 T2 先移成功 ⇒ T1 因含子项 409（禁止级联误删）。
    """
    await _clean(dbSession)
    center = await _addNode(dbSession, "center.c1")
    g1 = await _addNode(dbSession, "group.g1", parentId=center.id)
    await _addNode(dbSession, "group.g2", parentId=center.id)
    await _addNode(dbSession, "item.p", parentId=g1.id, path="/p")
    await dbSession.commit()

    factory = dbModule.getSessionFactory()
    async with factory() as lockSession:
        await lockSession.execute(
            text("SELECT id FROM menu_config ORDER BY id FOR UPDATE")
        )
        t1 = asyncio.create_task(
            client.delete("/api/v1/menu-config/group.g2", headers=ADMIN_HEADERS)
        )
        await asyncio.sleep(0.3)
        assert not t1.done(), "外部事务持锁期间 DELETE 不应完成（未行锁）"
        t2 = asyncio.create_task(
            client.put(
                "/api/v1/menu-config/item.p",
                headers=ADMIN_HEADERS,
                json={"parentCode": "group.g2"},
            )
        )
        await asyncio.sleep(0.3)
        assert not t2.done(), "外部事务持锁期间 PUT 不应完成（未行锁）"
        await lockSession.rollback()

    r1 = await t1
    r2 = await t2
    rows = (await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)).json()
    byCode = {r["code"]: r for r in rows}
    assert byCode["item.p"]["parentCode"] in {"group.g1", "group.g2"}
    updatedEvents = (
        await dbSession.execute(
            select(AuditOutbox).where(
                AuditOutbox.event_type.in_(["menu_updated", "menu_deleted"]),
                AuditOutbox.actor == "test-admin",
            )
        )
    ).scalars().all()
    if r1.status_code == 204:
        # 删除先执行成功 → 移动随后重读父级不存在，整体失败无部分写入。
        assert r2.status_code == 404, r2.text
        assert "group.g2" not in byCode
        assert byCode["item.p"]["parentCode"] == "group.g1"
        assert [e.event_type for e in updatedEvents] == ["menu_deleted"]
    else:
        assert r1.status_code == 409, r1.text
        assert r2.status_code == 200, r2.text
        assert "group.g2" in byCode
        assert byCode["item.p"]["parentCode"] == "group.g2"
        assert [e.event_type for e in updatedEvents] == ["menu_updated"]


async def test_concurrent_center_creates_cannot_exceed_limit(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """并发新增中心：6 个现有中心 + 两个并发 center.* ⇒ 仅一个成功，最终仍为 7。"""
    await _clean(dbSession)
    for i in range(6):
        await _addNode(dbSession, f"center.c{i}")
    await dbSession.commit()

    factory = dbModule.getSessionFactory()
    async with factory() as lockSession:
        await lockSession.execute(
            text("SELECT id FROM menu_config ORDER BY id FOR UPDATE")
        )
        t1 = asyncio.create_task(
            client.post(
                "/api/v1/menu-config",
                headers=ADMIN_HEADERS,
                json={"code": "center.c6", "label_key": "中心6"},
            )
        )
        await asyncio.sleep(0.3)
        t2 = asyncio.create_task(
            client.post(
                "/api/v1/menu-config",
                headers=ADMIN_HEADERS,
                json={"code": "center.c7", "label_key": "中心7"},
            )
        )
        await asyncio.sleep(0.3)
        assert not t1.done() and not t2.done(), "外部事务持锁期间 POST 不应完成（未行锁）"
        await lockSession.rollback()

    r1 = await t1
    r2 = await t2
    assert sorted([r1.status_code, r2.status_code]) == [201, 422], (
        f"T1={r1.status_code} T2={r2.status_code}"
    )
    rows = (await client.get("/api/v1/menu-config/admin", headers=ADMIN_HEADERS)).json()
    centerCodes = sorted(
        r["code"] for r in rows if r["code"].startswith("center.")
    )
    assert len(centerCodes) == 7
