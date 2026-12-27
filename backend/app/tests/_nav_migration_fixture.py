"""NAV-07 集成测试支撑（非 test_*.py，不被 pytest 收集）。

旧 12/13 类菜单树作为「升级输入夹具」：旧分区/旧父链/旧叶码/隐藏项，
可选带 section.analytics（13 类）与退役 3 项，用于迁移演练与回滚。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.home_favorite import UserMenuFavorite
from app.models.menu_config import MenuConfig
from app.models.rbac import PermissionGrant
from app.models.system_config import SystemConfig
from scripts.seed_menu_config import LEGACY_ITEMS, LEGACY_SECTIONS

ANALYTICS_SECTION: dict[str, Any] = {
    "code": "section.analytics",
    "label_key": "智能分析",
    "icon_code": "fund",
    "sort_order": 200,
}
RETIRED_ITEMS: list[dict[str, Any]] = [
    {
        "parent": "section.analytics", "code": "item.supplier360",
        "label_key": "menu.item.supplier360", "icon_code": "barchart",
        "sort_order": 210, "path": "/supplier-360",
    },
    {
        "parent": "section.analytics", "code": "item.supplierRisk",
        "label_key": "menu.item.supplierRisk", "icon_code": "alert",
        "sort_order": 220, "path": "/supplier-risk",
    },
    {
        "parent": "section.analytics", "code": "item.reports",
        "label_key": "menu.item.reports", "icon_code": "fund",
        "sort_order": 230, "path": "/reports",
    },
]
OPTIONAL_ITEMS: list[dict[str, Any]] = [
    {
        "parent": "agentmg", "code": "item.aiApplications",
        "label_key": "AI 应用管理", "icon_code": "cluster",
        "sort_order": 385, "path": "/admin/ai-applications",
    },
    {
        "parent": "agentmg", "code": "item.agentOrchestration",
        "label_key": "通用 Agent 编排", "icon_code": "cluster",
        "sort_order": 383, "path": "/agent-orchestrations",
    },
    {
        "parent": "agentmg", "code": "item.agentTasks",
        "label_key": "Agent 任务", "icon_code": "cluster",
        "sort_order": 384, "path": "/agent-tasks",
    },
]


async def cleanMenuDomain(session: AsyncSession) -> None:
    """清空菜单/引用/迁移快照（测试内仅用于独立造数）。"""
    await session.execute(delete(PermissionGrant))
    await session.execute(delete(UserMenuFavorite))
    await session.execute(delete(SystemConfig))
    await session.execute(delete(MenuConfig))
    await session.commit()


async def seedLegacyTree(
    session: AsyncSession,
    *,
    includeAnalytics: bool = False,
    analyticsVisible: bool = False,
    includeRetired: bool = False,
    retiredVisible: bool = False,
    includeOptional: bool = False,
    featureRulesUnderAnalytics: bool = False,
    overrides: dict[str, dict[str, Any]] | None = None,
) -> dict[str, int]:
    """按旧 12（或 13）类基线建树；返回 code → id。"""
    await cleanMenuDomain(session)
    sections = [dict(s) for s in LEGACY_SECTIONS]
    items = [dict(i) for i in LEGACY_ITEMS]
    for section in sections:
        if section["code"] == "section.research":
            section.setdefault("visible", True)
    if includeAnalytics:
        sections.append({**ANALYTICS_SECTION, "visible": analyticsVisible})
    if includeRetired:
        items.extend({**item, "visible": retiredVisible} for item in RETIRED_ITEMS)
    if includeOptional:
        items.extend({**item, "visible": True} for item in OPTIONAL_ITEMS)
    if featureRulesUnderAnalytics:
        for item in items:
            if item["code"] == "item.adminFeatureRules":
                item["parent"] = "section.analytics"
    for item in items:
        merged = dict(item)
        if overrides and item["code"] in overrides:
            merged.update(overrides[item["code"]])
        item.clear()
        item.update(merged)
    ids: dict[str, int] = {}
    for section in sections:
        row = MenuConfig(
            code=section["code"], parent_id=None, label_key=section["label_key"],
            icon_code=section.get("icon_code"), sort_order=section["sort_order"],
            path=None, visible=section.get("visible", True),
        )
        session.add(row)
        await session.flush()
        ids[section["code"]] = row.id
    for item in items:
        row = MenuConfig(
            code=item["code"], parent_id=ids[item["parent"]],
            label_key=item["label_key"], icon_code=item.get("icon_code"),
            sort_order=item["sort_order"], path=item["path"],
            visible=item.get("visible", True),
        )
        session.add(row)
        await session.flush()
        ids[item["code"]] = row.id
    await session.commit()
    return ids


async def addLegacyUser(
    session: AsyncSession,
    username: str,
    *,
    grants: tuple[str, ...] = (),
    favorites: tuple[str, ...] = (),
) -> int:
    """建真实 DB 用户 + 直接 USER 授权 + 收藏（按用户名）。"""
    from app.models.rbac import User

    user = User(username=username, display_name=username, enabled=True)
    session.add(user)
    await session.flush()
    for code in grants:
        session.add(
            PermissionGrant(subject_type="USER", subject_id=user.id, menu_code=code)
        )
    for code in favorites:
        session.add(UserMenuFavorite(user_id=username, menu_code=code))
    await session.commit()
    return user.id


async def menuRows(session: AsyncSession) -> list[MenuConfig]:
    session.expire_all()
    return list((await session.execute(select(MenuConfig))).scalars().all())


async def grantPairs(session: AsyncSession) -> list[tuple[str, int, str]]:
    rows = (
        await session.execute(
            select(
                PermissionGrant.subject_type,
                PermissionGrant.subject_id,
                PermissionGrant.menu_code,
            )
        )
    ).all()
    return sorted((r[0], int(r[1]), r[2]) for r in rows)


async def favoritePairs(session: AsyncSession) -> list[tuple[str, str]]:
    rows = (
        await session.execute(
            select(UserMenuFavorite.user_id, UserMenuFavorite.menu_code)
        )
    ).all()
    return sorted((str(r[0]), str(r[1])) for r in rows)


async def relaxMenuConstraints(session: AsyncSession) -> None:
    await session.execute(
        text("ALTER TABLE permission_grant DROP CONSTRAINT IF EXISTS fk_permission_grant_menu")
    )
    await session.execute(
        text("ALTER TABLE menu_config DROP CONSTRAINT IF EXISTS uq_menu_config_code")
    )
    await session.execute(
        text("ALTER TABLE menu_config DROP CONSTRAINT IF EXISTS fk_menu_config_parent")
    )
    await session.commit()


async def restoreMenuConstraints(session: AsyncSession) -> None:
    await session.execute(
        text(
            "DELETE FROM permission_grant WHERE menu_code NOT IN "
            "(SELECT code FROM menu_config)"
        )
    )
    await session.execute(text("DELETE FROM menu_config"))
    await session.commit()
    names = set(
        (await session.execute(text("SELECT conname FROM pg_constraint"))).scalars().all()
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
