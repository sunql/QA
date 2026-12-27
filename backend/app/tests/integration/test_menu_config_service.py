"""MenuConfigService.list_sections 集成测试（真实 PG）。"""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.menu_config import MenuConfig
from app.schemas.menu_config import MenuConfigRead, MenuSectionRead
from app.services.menu_config_service import MenuConfigService

pytestmark = pytest.mark.integration


async def _clean_menu_config(session: AsyncSession) -> None:
    await session.execute(delete(MenuConfig).where(MenuConfig.id.is_not(None)))
    await session.commit()


async def test_list_sections_returns_envelope(dbSession: AsyncSession) -> None:
    await _clean_menu_config(dbSession)
    session_row = MenuConfig(code="section.aiAgent", label_key="menu.section.aiAgent",
                             icon_code="robot", sort_order=100)
    leaf_row = MenuConfig(code="item.chat", parent_id=None, label_key="menu.item.chat",
                          icon_code="message", sort_order=110, path="/chat")
    dbSession.add_all([session_row, leaf_row])
    await dbSession.flush()
    leaf_row.parent_id = session_row.id
    await dbSession.commit()

    svc = MenuConfigService(dbSession)
    result = await svc.list_sections()

    assert isinstance(result, MenuConfigRead)
    assert result.version == "2026-09-01"
    assert len(result.sections) == 1
    section = result.sections[0]
    assert isinstance(section, MenuSectionRead)
    assert section.code == "section.aiAgent"
    assert section.path is None
    assert len(section.children) == 1
    assert section.children[0].code == "item.chat"
    assert section.children[0].path == "/chat"


async def test_list_sections_sorts_children_by_sort_order(dbSession: AsyncSession) -> None:
    await _clean_menu_config(dbSession)
    section = MenuConfig(code="section.x", label_key="k", sort_order=100)
    dbSession.add(section)
    await dbSession.flush()
    for code, order in [("item.b", 120), ("item.a", 110), ("item.c", 130)]:
        dbSession.add(MenuConfig(code=code, parent_id=section.id, label_key="k",
                                  sort_order=order, path=f"/{code}"))
    await dbSession.commit()

    svc = MenuConfigService(dbSession)
    result = await svc.list_sections()
    codes = [c.code for c in result.sections[0].children]
    assert codes == ["item.a", "item.b", "item.c"]


async def test_list_sections_skips_invisible(dbSession: AsyncSession) -> None:
    await _clean_menu_config(dbSession)
    dbSession.add(MenuConfig(code="section.visible", label_key="k", sort_order=100, visible=True))
    dbSession.add(MenuConfig(code="section.hidden", label_key="k", sort_order=200, visible=False))
    await dbSession.commit()

    svc = MenuConfigService(dbSession)
    result = await svc.list_sections()
    codes = [s.code for s in result.sections]
    assert codes == ["section.visible"]


async def test_list_sections_roles_split_csv(dbSession: AsyncSession) -> None:
    await _clean_menu_config(dbSession)
    dbSession.add(MenuConfig(code="section.r", label_key="k", sort_order=100,
                              roles="admin,editor, "))
    await dbSession.commit()

    svc = MenuConfigService(dbSession)
    result = await svc.list_sections()
    assert result.sections[0].roles == ["admin", "editor"]


async def test_list_sections_section_with_path_raises(dbSession: AsyncSession) -> None:
    from app.services.menu_config_service import MenuConfigStructureError

    await _clean_menu_config(dbSession)
    dbSession.add(MenuConfig(code="section.bad", label_key="k", sort_order=100, path="/bad"))
    await dbSession.commit()

    svc = MenuConfigService(dbSession)
    with pytest.raises(MenuConfigStructureError):
        await svc.list_sections()


# ---------------------------------------------------------------------------
# NAV-02: 递归祖先链 / 异常树防御 / 旧两层 DTO 形状
# ---------------------------------------------------------------------------

from sqlalchemy import text  # noqa: E402


async def _relax_menu_constraints(session: AsyncSession) -> None:
    """临时放开 menu_config 的 unique/FK 约束，用于注入异常树样本（仅测试库）。"""
    await session.execute(
        text("ALTER TABLE permission_grant DROP CONSTRAINT IF EXISTS fk_permission_grant_menu")
    )
    await session.execute(text("ALTER TABLE menu_config DROP CONSTRAINT IF EXISTS uq_menu_config_code"))
    await session.execute(text("ALTER TABLE menu_config DROP CONSTRAINT IF EXISTS fk_menu_config_parent"))
    await session.commit()


async def _restore_menu_constraints(session: AsyncSession) -> None:
    await session.execute(
        text(
            "DELETE FROM permission_grant WHERE menu_code NOT IN "
            "(SELECT code FROM menu_config)"
        )
    )
    await _clean_menu_config(session)
    names = set(
        (
            await session.execute(text("SELECT conname FROM pg_constraint"))
        ).scalars().all()
    )
    if "uq_menu_config_code" not in names:
        await session.execute(
            text("ALTER TABLE menu_config ADD CONSTRAINT uq_menu_config_code UNIQUE (code)")
        )
    if "fk_menu_config_parent" not in names:
        await session.execute(
            text(
                "ALTER TABLE menu_config ADD CONSTRAINT fk_menu_config_parent "
                "FOREIGN KEY (parent_id) REFERENCES menu_config(id) ON DELETE CASCADE"
            )
        )
    if "fk_permission_grant_menu" not in names:
        await session.execute(
            text(
                "ALTER TABLE permission_grant ADD CONSTRAINT fk_permission_grant_menu "
                "FOREIGN KEY (menu_code) REFERENCES menu_config(code) ON DELETE CASCADE"
            )
        )
    await session.commit()


@pytest.fixture()
async def relaxedMenuConstraints(dbSession: AsyncSession):
    await _relax_menu_constraints(dbSession)
    try:
        yield
    finally:
        await _restore_menu_constraints(dbSession)


async def test_leaf_codes_requires_full_ancestor_visibility_across_nested_groups(
    dbSession: AsyncSession,
) -> None:
    """隐藏根 → 可见中间组 → 可见叶：整条祖先链都可见才算可见（NAV-02 修复）。"""
    await _clean_menu_config(dbSession)
    root = MenuConfig(code="center.data", label_key="nav.center.data", sort_order=40, visible=False)
    dbSession.add(root)
    await dbSession.flush()
    mid = MenuConfig(
        code="group.data.tech.ontology",
        parent_id=root.id,
        label_key="nav.group.data.tech.ontology",
        sort_order=70,
        visible=True,
    )
    dbSession.add(mid)
    await dbSession.flush()
    dbSession.add(
        MenuConfig(
            code="item.ontology",
            parent_id=mid.id,
            label_key="本体管理",
            sort_order=10,
            path="/ontology",
            visible=True,
        )
    )
    healthyRoot = MenuConfig(code="center.app", label_key="nav.center.app", sort_order=20)
    dbSession.add(healthyRoot)
    await dbSession.flush()
    healthyGroup = MenuConfig(
        code="group.app.agents",
        parent_id=healthyRoot.id,
        label_key="nav.group.app.agents",
        sort_order=40,
    )
    dbSession.add(healthyGroup)
    await dbSession.flush()
    dbSession.add(
        MenuConfig(
            code="item.agents",
            parent_id=healthyGroup.id,
            label_key="menu.item.agents",
            sort_order=10,
            path="/agents",
        )
    )
    await dbSession.commit()

    svc = MenuConfigService(dbSession)
    assert await svc.leaf_codes(only_visible=True) == frozenset({"item.agents"})


async def test_leaf_codes_excludes_cycle_and_missing_parent(
    dbSession: AsyncSession, relaxedMenuConstraints: None
) -> None:
    """环成员后代与缺父孤儿均排除（fail-closed），健康叶保留。"""
    await _clean_menu_config(dbSession)
    center = MenuConfig(code="center.data", label_key="nav.center.data", sort_order=40)
    dbSession.add(center)
    await dbSession.flush()
    group = MenuConfig(
        code="group.data.tech.ontology",
        parent_id=center.id,
        label_key="nav.group.data.tech.ontology",
        sort_order=70,
    )
    dbSession.add(group)
    await dbSession.flush()
    a = MenuConfig(code="group.data.tech.cycleA", label_key="a", sort_order=10)
    b = MenuConfig(code="group.data.tech.cycleB", label_key="b", sort_order=20)
    dbSession.add_all([a, b])
    await dbSession.flush()
    a.parent_id = b.id
    b.parent_id = a.id
    await dbSession.commit()
    dbSession.add_all(
        [
            MenuConfig(
                code="item.cycleLeaf",
                parent_id=a.id,
                label_key="cycle leaf",
                sort_order=10,
                path="/cycle-leaf",
            ),
            MenuConfig(
                code="item.orphan",
                parent_id=999,
                label_key="orphan",
                sort_order=20,
                path="/orphan",
            ),
            MenuConfig(
                code="item.ontology",
                parent_id=group.id,
                label_key="本体管理",
                sort_order=10,
                path="/ontology",
            ),
        ]
    )
    await dbSession.commit()

    svc = MenuConfigService(dbSession)
    assert await svc.leaf_codes(only_visible=True) == frozenset({"item.ontology"})


async def test_leaf_codes_excludes_all_duplicate_code_rows(
    dbSession: AsyncSession, relaxedMenuConstraints: None
) -> None:
    """重复 code 的全部行排除（不择一），健康叶照常。"""
    await _clean_menu_config(dbSession)
    center = MenuConfig(code="center.data", label_key="nav.center.data", sort_order=40)
    dbSession.add(center)
    await dbSession.flush()
    for code, order in [("group.data.tech.ontology", 70), ("group.data.tech.lineage", 110)]:
        dbSession.add(
            MenuConfig(code=code, parent_id=center.id, label_key=f"nav.{code}", sort_order=order)
        )
    await dbSession.flush()
    groups = {
        code: row_id
        for code, row_id in (
            await dbSession.execute(
                select(MenuConfig.code, MenuConfig.id).where(
                    MenuConfig.code.in_(["group.data.tech.ontology", "group.data.tech.lineage"])
                )
            )
        ).all()
    }
    dbSession.add_all(
        [
            MenuConfig(
                code="item.ontology",
                parent_id=groups["group.data.tech.ontology"],
                label_key="本体管理",
                sort_order=10,
                path="/ontology",
            ),
            MenuConfig(
                code="item.ontology",
                parent_id=groups["group.data.tech.ontology"],
                label_key="本体管理",
                sort_order=11,
                path="/ontology",
            ),
            MenuConfig(
                code="item.lineage",
                parent_id=groups["group.data.tech.lineage"],
                label_key="数据血缘",
                sort_order=10,
                path="/lineage",
            ),
        ]
    )
    await dbSession.commit()

    svc = MenuConfigService(dbSession)
    assert await svc.leaf_codes(only_visible=True) == frozenset({"item.lineage"})


async def test_list_menu_tree_does_not_promote_orphans_to_root(
    dbSession: AsyncSession, relaxedMenuConstraints: None
) -> None:
    """parent_id 指向不存在行的孤儿不得提升为根（旧接口/管理树同一修复）。"""
    await _clean_menu_config(dbSession)
    root = MenuConfig(code="center.data", label_key="nav.center.data", sort_order=40)
    dbSession.add(root)
    await dbSession.flush()
    dbSession.add(
        MenuConfig(
            code="item.ontology", parent_id=root.id, label_key="本体管理", sort_order=1, path="/ontology"
        )
    )
    orphan = MenuConfig(code="item.orphan", parent_id=999, label_key="orphan", sort_order=2, path="/orphan")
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

    tree = await MenuConfigService(dbSession).list_menu_tree()
    assert [node.code for node in tree] == ["center.data"]
    all_codes = {node.code for root_node in tree for node in [root_node, *root_node.children]}
    assert all_codes == {"center.data", "item.ontology"}


async def test_list_sections_stays_two_level_flat_leaves(dbSession: AsyncSession) -> None:
    """旧接口 DTO 只保留两层：path=NULL 的嵌套组不作为叶子，三级叶不拍平/塞进旧 DTO。"""
    await _clean_menu_config(dbSession)
    section = MenuConfig(code="section.aiAgent", label_key="menu.section.aiAgent", sort_order=100)
    dbSession.add(section)
    await dbSession.flush()
    nested = MenuConfig(
        code="group.data.tech.ontology",
        parent_id=section.id,
        label_key="nav.group.data.tech.ontology",
        sort_order=10,
    )
    dbSession.add(nested)
    await dbSession.flush()
    dbSession.add_all(
        [
            MenuConfig(code="item.chat", parent_id=section.id, label_key="SI智脑", sort_order=20, path="/chat"),
            MenuConfig(
                code="item.ontology", parent_id=nested.id, label_key="本体管理", sort_order=10, path="/ontology"
            ),
        ]
    )
    await dbSession.commit()

    result = await MenuConfigService(dbSession).list_sections()
    assert len(result.sections) == 1
    assert [child.code for child in result.sections[0].children] == ["item.chat"]


async def test_nav_metadata_legacy_projection_covers_baseline_codes() -> None:
    """NAV-07 读取契约：基线 68 个叶码均有旧父级投影；每个 leaf 恰有一个 canonical。"""
    from app.services.nav_metadata import (
        loadNavConfig,
        missingLegacyProjectionCodes,
        readLegacyProjection,
    )
    from scripts.seed_menu_config import ITEMS

    baselineCodes = [item["code"] for item in ITEMS] + [
        "item.aiApplications",
        "item.agentOrchestration",
        "item.agentTasks",
    ]
    assert missingLegacyProjectionCodes(baselineCodes) == ()
    config = loadNavConfig()
    assert config.config_version == "nav-config-v1"
    for meta in config.leaves.values():
        assert sum(1 for item in meta.presentations if item.canonical) == 1
    legacy = readLegacyProjection()
    assert set(baselineCodes) <= set(legacy["legacyParents"])
    assert "section.aiAgent" in legacy["legacySections"]
