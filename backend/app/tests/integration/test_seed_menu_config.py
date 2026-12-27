"""seed_menu_config 幂等性 + 目标中心树 + 路由对齐测试（NAV-07 更新）。"""

from __future__ import annotations

import os
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

import scripts.seed_menu_config as seed_module
from app.infrastructure import database as dbModule
from app.models.menu_config import MenuConfig
from scripts.seed_menu_config import (
    CENTERS,
    GROUPS,
    ITEMS,
    LEGACY_ITEMS,
    LEGACY_SECTIONS,
    seed_menu_config,
)

pytestmark = pytest.mark.integration


async def _clean(pg_session: AsyncSession) -> None:
    await pg_session.execute(delete(MenuConfig).where(MenuConfig.id.is_not(None)))
    await pg_session.commit()


async def _rowsByIds(session: AsyncSession) -> dict[str, MenuConfig]:
    session.expire_all()
    rows = (await session.execute(select(MenuConfig))).scalars().all()
    return {row.code: row for row in rows}


async def test_seed_inserts_target_tree_with_old_leaf_codes(
    dbSession: AsyncSession, client: object
) -> None:
    """新装路径：7 中心 + 34 分组 + 65 叶子，旧叶码/path/文案/隐藏不变。"""
    await _clean(dbSession)
    count = await seed_menu_config(dbModule.getSessionFactory())
    assert count == len(CENTERS) + len(GROUPS) + len(ITEMS) == 106

    rows = await _rowsByIds(dbSession)
    assert set(rows) == (
        {c["code"] for c in CENTERS}
        | {g["code"] for g in GROUPS}
        | {it["code"] for it in ITEMS}
    )
    for group in GROUPS:
        assert rows[group["code"]].parent_id == rows[group["center"]].id
        assert rows[group["code"]].path is None
    for item in ITEMS:
        row = rows[item["code"]]
        assert row.parent_id == rows[item["parent"]].id
        assert row.path == item["path"]
        assert row.label_key == item["label_key"]
        assert row.visible == item.get("visible", True)
    # 旧隐藏项保持隐藏
    hidden = {
        "item.wikiConflicts", "item.wikiSuggestions", "item.wikiCoverage",
        "item.procurementRfq", "item.procurementBindings",
        "item.procurementKnowledge", "item.changePassword",
    }
    assert {code for code in hidden if not rows[code].visible} == hidden

    # 迁移后旧接口走 legacyParents 投影仍是 12 个旧分区；新导航 7 中心

    from app.services.legacy_menu_projection import isMigratedMenuTree
    from app.services.menu_visibility import loadMenuStructure
    from app.services.nav_metadata import loadNavConfig, readLegacyProjection
    from scripts.seed_menu_config import ITEMS as DEFAULT_ITEMS

    structure = await loadMenuStructure(dbSession)
    assert isMigratedMenuTree(structure, loadNavConfig())
    visibleParents = {
        item["legacy_parent"] for item in DEFAULT_ITEMS
        if item.get("visible", True)
    }
    assert len(visibleParents) == 12
    assert set(readLegacyProjection()["legacySections"]) >= visibleParents


async def test_seed_is_idempotent(dbSession: AsyncSession, client: object) -> None:
    await _clean(dbSession)
    factory = dbModule.getSessionFactory()
    await seed_menu_config(factory)
    await seed_menu_config(factory)

    rows = (await dbSession.execute(select(MenuConfig))).scalars().all()
    expected = len(CENTERS) + len(GROUPS) + len(ITEMS)
    assert len(rows) == expected
    assert len({r.code for r in rows}) == expected


async def test_seed_does_not_overwrite_ui_edited_parent_id(
    dbSession: AsyncSession, client: object
) -> None:
    """UI 把叶子项改挂到别的目标分组后，重跑 seed 不强制回滚 parent。"""
    await _clean(dbSession)
    factory = dbModule.getSessionFactory()
    await seed_menu_config(factory)

    rows = await _rowsByIds(dbSession)
    adminUsers = rows["item.adminUsers"]
    originalParent = adminUsers.parent_id
    otherGroup = rows["group.system.personal"]
    assert originalParent != otherGroup.id

    adminUsers.parent_id = otherGroup.id
    await dbSession.commit()
    await seed_menu_config(factory)

    refreshed = (await _rowsByIds(dbSession))["item.adminUsers"]
    assert refreshed.parent_id == otherGroup.id


async def test_seed_does_not_overwrite_ui_edited_display_fields(
    dbSession: AsyncSession, client: object
) -> None:
    await _clean(dbSession)
    factory = dbModule.getSessionFactory()
    await seed_menu_config(factory)

    row = (await _rowsByIds(dbSession))["item.documents"]
    original_label = row.label_key
    row.label_key = "menu.item.documents.custom"
    row.icon_code = "star"
    row.path = "/documents-custom"
    row.sort_order = 9999
    row.visible = False
    await dbSession.commit()

    await seed_menu_config(factory)

    refreshed = (await _rowsByIds(dbSession))["item.documents"]
    assert refreshed.label_key == "menu.item.documents.custom"
    assert refreshed.icon_code == "star"
    assert refreshed.path == "/documents-custom"
    assert refreshed.sort_order == 9999
    assert refreshed.visible is False
    assert original_label != "menu.item.documents.custom"


async def test_seed_keeps_legacy_db_layout_before_migration(
    dbSession: AsyncSession, client: object
) -> None:
    """存量旧分区库：启动 seed 不半迁移（不建 center.*，保留旧结构）。"""
    await _clean(dbSession)
    section = MenuConfig(
        code="section.aiAgent", parent_id=None, label_key="menu.section.aiAgent",
        icon_code="robot", sort_order=100, path=None, visible=True,
    )
    dbSession.add(section)
    await dbSession.flush()
    dbSession.add(
        MenuConfig(
            code="item.chat", parent_id=section.id, label_key="SI智脑",
            icon_code="message", sort_order=1001, path="/chat", visible=True,
        )
    )
    await dbSession.commit()

    factory = dbModule.getSessionFactory()
    count = await seed_menu_config(factory)
    assert count == len(LEGACY_SECTIONS) + len(LEGACY_ITEMS)

    rows = await _rowsByIds(dbSession)
    assert not any(code.startswith("center.") for code in rows)
    assert rows["item.chat"].parent_id == rows["section.aiAgent"].id
    assert rows["section.research"].parent_id is None


async def test_baseline_paths_aligned_with_frontend_routes(
    dbSession: AsyncSession, client: object
) -> None:
    """种子中所有 item.path 都在前端路由集合内（含灰度可选）。"""
    frontend_routes = {
        "/home", "/chat", "/agents/run", "/agents",
        "/ontology", "/data-quality", "/data-quality/rule-params",
        "/data-quality/reports", "/lineage", "/entity-mapping",
        "/kpi-catalog", "/features", "/business-objects", "/ontology-properties",
        "/object-workbench", "/data-quality/generate",
        "/agent-orchestrations", "/agent-tasks",
        "/datasource", "/local-import", "/documents", "/usage", "/graph", "/vectors",
        "/models", "/embeddings", "/status", "/admin/audit", "/admin/feature-rules",
        "/admin/users", "/admin/roles", "/admin/organizations", "/admin/menus",
        "/admin/system-config",
        "/admin/wiki-pages", "/admin/wiki-import", "/admin/wiki-conflicts",
        "/admin/wiki-suggestions", "/admin/wiki-coverage", "/admin/wiki-graph",
        "/wiki-chat", "/admin/wiki-links", "/admin/wiki-categories",
        "/profile", "/change-password", "/research", "/research/compare",
        "/admin/tools", "/kpi-governance", "/data-domains",
        "/procurement/rfq", "/procurement/bindings", "/procurement/knowledge",
        "/procurement/agents", "/workflow", "/workflow/approvals",
        "/workflow/definitions", "/procurement/copilot", "/semantic-release",
        "/discovery-review", "/procurement/pending-delivery", "/procurement/chase",
        "/retrieval-evals", "/dictionaries", "/ops-dashboard",
        "/contract-clauses", "/admin/document-relations-review",
    }
    from scripts.seed_agent_orchestration_menu import ITEMS as ORCHESTRATION_ITEMS

    item_paths = {it.get("path") for it in ITEMS if it.get("path")}
    item_paths |= {it.get("path") for it in ORCHESTRATION_ITEMS if it.get("path")}
    assert item_paths == frontend_routes, (
        f"Mismatch: missing={frontend_routes - item_paths}, "
        f"extra={item_paths - frontend_routes}"
    )


async def test_main_runs_end_to_end_and_disposes_engine(
    dbSession: AsyncSession, client: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    """main() 走真实 PG 端到端，monkeypatch getSettings + create_async_engine。"""
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.config import Settings, getSettings

    await _clean(dbSession)
    test_url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    assert test_url, "TEST_DATABASE_URL or DATABASE_URL must be set"

    def _fake_settings() -> Settings:
        real = getSettings()
        return real.model_copy(update={"databaseUrl": test_url})

    monkeypatch.setattr("scripts.seed_menu_config.getSettings", _fake_settings)
    created_engines: list[Any] = []

    def _capturing_engine(url: Any, **kwargs: Any) -> Any:
        engine = create_async_engine(url, **kwargs)
        created_engines.append(engine)
        return engine

    monkeypatch.setattr(
        "scripts.seed_menu_config.create_async_engine", _capturing_engine,
    )
    await seed_module.main()
    assert len(created_engines) == 1
    await created_engines[0].dispose()
    rows = (await dbSession.execute(select(MenuConfig))).scalars().all()
    expected = len(CENTERS) + len(GROUPS) + len(ITEMS)
    assert len(rows) == expected
    assert len({r.code for r in rows}) == expected


async def test_dictionary_config_menu_item_seeded(dbSession: AsyncSession) -> None:
    await _clean(dbSession)
    await seed_menu_config(dbModule.getSessionFactory())
    rows = await _rowsByIds(dbSession)
    row = rows["item.dictionaryConfig"]
    assert row.path == "/dictionaries"
    assert row.parent_id == rows["group.ops.config"].id
