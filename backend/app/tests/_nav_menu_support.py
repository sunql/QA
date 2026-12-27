"""NAV-02 集成测试共用支撑（非 test_*.py，不被 pytest 收集）。

提供真实 PG 造数/清理/异常约束放开与 fixtures 读取；测试文件只保留用例。
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.menu_config import MenuConfig

REPO_ROOT = Path(__file__).resolve().parents[3]
NAV_PATH = "/api/v1/menu-config/navigation"


async def cleanMenuConfig(session: AsyncSession) -> None:
    await session.execute(delete(MenuConfig).where(MenuConfig.id.is_not(None)))
    await session.commit()


async def addMenuRow(
    session: AsyncSession,
    code: str,
    *,
    parent_id: int | None = None,
    path: str | None = None,
    label_key: str | None = None,
    icon_code: str | None = None,
    sort_order: int = 0,
    visible: bool = True,
    row_id: int | None = None,
) -> MenuConfig:
    row = MenuConfig(
        id=row_id,
        code=code,
        parent_id=parent_id,
        label_key=label_key or code,
        icon_code=icon_code,
        sort_order=sort_order,
        path=path,
        visible=visible,
    )
    session.add(row)
    await session.flush()
    return row


async def relaxMenuConstraints(session: AsyncSession) -> None:
    """临时放开 menu_config 的 unique/FK 及相关 FK，用于注入异常树样本（仅测试库）。"""
    await session.execute(
        text("ALTER TABLE permission_grant DROP CONSTRAINT IF EXISTS fk_permission_grant_menu")
    )
    await session.execute(text("ALTER TABLE menu_config DROP CONSTRAINT IF EXISTS uq_menu_config_code"))
    await session.execute(text("ALTER TABLE menu_config DROP CONSTRAINT IF EXISTS fk_menu_config_parent"))
    await session.commit()


async def restoreMenuConstraints(session: AsyncSession) -> None:
    await session.execute(
        text(
            "DELETE FROM permission_grant WHERE menu_code NOT IN "
            "(SELECT code FROM menu_config)"
        )
    )
    await cleanMenuConfig(session)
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


async def seedBusinessMigratedTree(session: AsyncSession) -> None:
    """与 docs/nav/fixtures/navigation.business.json 对齐的迁移后合成天树。"""
    await cleanMenuConfig(session)
    center = await addMenuRow(
        session, "center.data", label_key="nav.center.data", icon_code="cluster", sort_order=40
    )
    arch = await addMenuRow(
        session,
        "group.data.business.architecture",
        parent_id=center.id,
        label_key="nav.group.data.business.architecture",
        sort_order=10,
    )
    await addMenuRow(
        session, "item.dataDomains", parent_id=arch.id, path="/data-domains",
        label_key="数据域", icon_code="cluster", sort_order=10,
    )
    await addMenuRow(
        session, "item.businessObjects", parent_id=arch.id, path="/business-objects",
        label_key="业务对象", icon_code="cluster", sort_order=20,
    )
    metrics = await addMenuRow(
        session,
        "group.data.business.metrics",
        parent_id=center.id,
        label_key="nav.group.data.business.metrics",
        sort_order=30,
    )
    await addMenuRow(
        session, "item.kpiCatalog", parent_id=metrics.id, path="/kpi-catalog",
        label_key="业务指标", icon_code="number", sort_order=10,
    )
    await addMenuRow(
        session, "item.kpiGovernance", parent_id=metrics.id, path="/kpi-governance",
        label_key="menu.item.kpiGovernance", icon_code="dashboard", sort_order=20,
    )
    workbench = await addMenuRow(
        session,
        "group.data.business.workbench",
        parent_id=center.id,
        label_key="nav.group.data.business.workbench",
        sort_order=40,
    )
    await addMenuRow(
        session, "item.objectWorkbench", parent_id=workbench.id, path="/object-workbench",
        label_key="对象工作台", icon_code="appstore", sort_order=10,
    )
    qaCenter = await addMenuRow(
        session, "center.qa", label_key="nav.center.qa", icon_code="message", sort_order=10
    )
    brand = await addMenuRow(
        session,
        "group.utility.brand",
        parent_id=qaCenter.id,
        label_key="nav.group.utility.brand",
        sort_order=10,
    )
    await addMenuRow(
        session, "item.home", parent_id=brand.id, path="/home",
        label_key="首页", icon_code="appstore", sort_order=10,
    )
    await session.commit()


async def seedTechnicalMigratedTree(session: AsyncSession) -> None:
    """与 docs/nav/fixtures/navigation.technical.json 对齐的迁移后合成技术天树。"""
    await cleanMenuConfig(session)
    center = await addMenuRow(
        session, "center.data", label_key="nav.center.data", icon_code="cluster", sort_order=40
    )
    specs = [
        ("group.data.tech.ingest", 60, [("item.localImport", 10, "/local-import", "menu.item.localImport", "import")]),
        (
            "group.data.tech.ontology",
            70,
            [
                ("item.ontology", 10, "/ontology", "本体管理", "partition"),
                ("item.ontologyProperties", 20, "/ontology-properties", "本体属性管理", "tags"),
            ],
        ),
        (
            "group.data.tech.ontologyGov",
            80,
            [
                ("item.discoveryReview", 10, "/discovery-review", "本体发现", "audit"),
                ("item.semanticRelease", 20, "/semantic-release", "menu.item.semanticRelease", "workflow"),
            ],
        ),
        (
            "group.data.tech.semantics",
            90,
            [
                ("item.features", 10, "/features", "menu.item.features", "cluster"),
                ("item.entityMapping", 20, "/entity-mapping", "编码映射", "code"),
            ],
        ),
        (
            "group.data.tech.quality",
            100,
            [
                ("item.dataQuality", 10, "/data-quality", "menu.item.dataQuality", "audit"),
                ("item.dataQualityRuleParams", 20, "/data-quality/rule-params", "menu.item.dataQualityRuleParams", "audit"),
                ("item.dataQualityGenerate", 30, "/data-quality/generate", "数据质量生成", "audit"),
                ("item.dataQualityReport", 40, "/data-quality/reports", "menu.item.dataQualityReport", "fund"),
            ],
        ),
        ("group.data.tech.lineage", 110, [("item.lineage", 10, "/lineage", "menu.item.lineage", "node")]),
    ]
    for groupCode, groupSort, leaves in specs:
        group = await addMenuRow(
            session, groupCode, parent_id=center.id,
            label_key=f"nav.{groupCode}", sort_order=groupSort,
        )
        for code, sort, path, label, icon in leaves:
            await addMenuRow(
                session, code, parent_id=group.id, path=path,
                label_key=label, icon_code=icon, sort_order=sort,
            )
    await session.commit()


def loadNavFixture(relative: str) -> dict:
    data = json.loads((REPO_ROOT / "docs/nav/fixtures" / relative).read_text())
    return {key: value for key, value in data.items() if not key.startswith("_")}


def walkPages(centers: list[dict]) -> list[dict]:
    pages: list[dict] = []
    for center in centers:
        for child in center["children"]:
            nodes = child["children"] if child["kind"] == "group" else [child]
            pages.extend(nodes)
    return pages


def leafCodesOf(payload: dict) -> set[str]:
    return {page["code"] for page in walkPages(payload["centers"])} | {
        page["code"] for page in payload["utilities"]
    }


async def mkDbUser(
    session: AsyncSession,
    username: str,
    *,
    role_menus: tuple[str, ...] = (),
    org_menus: tuple[str, ...] = (),
    direct_menus: tuple[str, ...] = (),
) -> tuple[int, int, int]:
    from app.domain.models import (
        Organization,
        PermissionGrant,
        Role,
        User,
        UserOrganization,
        UserRole,
    )

    user = User(username=username, display_name=username, enabled=True)
    session.add(user)
    await session.flush()
    role = Role(code=f"{username}-role", name=f"{username}-role")
    session.add(role)
    await session.flush()
    org = Organization(code=f"{username}-org", name=f"{username}-org")
    session.add(org)
    await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))
    session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    for code in role_menus:
        session.add(PermissionGrant(subject_type="ROLE", subject_id=role.id, menu_code=code))
    for code in org_menus:
        session.add(
            PermissionGrant(subject_type="ORGANIZATION", subject_id=org.id, menu_code=code)
        )
    for code in direct_menus:
        session.add(PermissionGrant(subject_type="USER", subject_id=user.id, menu_code=code))
    await session.commit()
    return user.id, role.id, org.id
