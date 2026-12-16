"""seed_permission_grant - 幂等 upsert 5 个组织的菜单权限（菜单基线快照）。

背景：feat-rbac-identity 给 admin 用户走 admin 角色旁路（不过滤），但
非 admin DB 用户走 `PermissionService.computeEffective`，其三维度
（direct ∪ role ∪ organization）合集决定可见菜单。本特性之前只有
管理员组织（org_id=1）seed 了 36 行 grant，4 个 demo 组织（id=2-5）
完全 0 grant → demo 用户登录后 /menu-config 返回空 → 前端走
FALLBACK_NAV（扁平、无分组）。

**2026-12-16 基线对齐**：本清单由**本地库现状**导出（管理员组织 + 4 个 demo
组织共 75 行授权），与新的菜单基线（``seed_menu_config.py`` + 编排灰度脚本）
对齐 —— 各组织拿到的菜单码是「基线里存在的项」的子集，含新分区
（``ontologycon`` 本体治理 / ``serviceconfig`` 数据治理）与新条目
（``item.objectWorkbench`` 对象工作台 / ``item.dataQualityGenerate`` 规则生成）。

幂等约定：on_conflict_do_update + 空 set（subject_type + subject_id +
menu_code 是 UQ），不吞行；不覆盖已有 granted_at / id。

⚠️ **只 seed 组织级（ORGANIZATION）授权**：个人级（USER）授权是**个人**数据
（谁被单独授权了哪个菜单），不进种子 —— 否则新装库会凭空多出几个用户。

菜单子集设计（按业务最小可工作集 + 全员 chat / profile）：
  - 管理员组织（id=1）：管理面 + 本体/数据源/文档等基础面
  - 采购部门（id=2）：供应商、数据源、本体、AIChat、状态、监控
  - 质量部门（id=3）：数据质量（含 reports / rule-params）、AIChat、本体、状态
  - 财务部门（id=4）：指标、用量、特性、AIChat、状态
  - 数据团队（id=5）：血缘、实体映射、图、向量、本体、AIChat、状态、文档

每个组织都含 ``item.chat`` + ``item.profile`` + ``item.changePassword`` —
chat 是 AI 入口，profile/changePassword 是个人面板（无业务依赖）。
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import getSettings
from app.models.rbac import PermissionGrant

logger = logging.getLogger(__name__)

# (org_id, [menu_code, ...]) —— 与 menu_config SSOT 对齐（seed_menu_config.py ITEMS）。
_ORG_GRANTS: list[tuple[int, list[str]]] = [
    (
        1,  # 管理员组织（admin）
        [
            "item.adminAudit",
            "item.adminFeatureRules",
            "item.adminMenus",
            "item.adminOrganizations",
            "item.adminRoles",
            "item.adminUsers",
            "item.businessObjects",
            "item.changePassword",
            "item.chat",
            "item.datasource",
            "item.documents",
            "item.entityMapping",
            "item.graph",
            "item.localImport",
            "item.ontology",
            "item.ontologyProperties",
            "item.profile",
            "item.supplier360",
            "item.supplierRisk",
            "item.usage",
            "item.vectors",
            "item.wikiConflicts",
            "item.wikiCoverage",
            "item.wikiImport",
            "item.wikiPages",
            "item.wikiSuggestions",
            "ontologycon",
            "serviceconfig",
        ],
    ),
    (
        2,  # 采购部门
        [
            "item.changePassword",
            "item.chat",
            "item.datasource",
            "item.models",
            "item.objectWorkbench",
            "item.ontology",
            "item.ontologyProperties",
            "item.profile",
            "item.status",
            "item.supplier360",
            "item.supplierRisk",
            "ontologycon",
        ],
    ),
    (
        3,  # 质量部门
        [
            "item.changePassword",
            "item.chat",
            "item.dataQuality",
            "item.dataQualityGenerate",
            "item.dataQualityReport",
            "item.dataQualityRuleParams",
            "item.objectWorkbench",
            "item.ontology",
            "item.profile",
            "item.status",
            "ontologycon",
            "serviceconfig",
        ],
    ),
    (
        4,  # 财务部门
        [
            "item.changePassword",
            "item.chat",
            "item.features",
            "item.kpiCatalog",
            "item.models",
            "item.profile",
            "item.status",
            "item.usage",
        ],
    ),
    (
        5,  # 数据团队
        [
            "item.changePassword",
            "item.chat",
            "item.datasource",
            "item.documents",
            "item.entityMapping",
            "item.graph",
            "item.lineage",
            "item.localImport",
            "item.objectWorkbench",
            "item.ontology",
            "item.profile",
            "item.status",
            "item.vectors",
            "ontologycon",
            "serviceconfig",
        ],
    ),
]


async def seed_permission_grant(factory: async_sessionmaker[AsyncSession]) -> int:
    """幂等 upsert 4 个 demo 组织的菜单权限。

    返回 upsert 的行数（不含已存在且 set 为空的命中）。
    """
    async with factory() as session:
        total = 0
        for org_id, codes in _ORG_GRANTS:
            for menu_code in codes:
                stmt = (
                    pg_insert(PermissionGrant)
                    .values(
                        subject_type="ORGANIZATION",
                        subject_id=org_id,
                        menu_code=menu_code,
                    )
                    .on_conflict_do_update(
                        index_elements=["menu_code", "subject_type", "subject_id"],
                        # 幂等不覆盖任何字段 —— self-update 赋同值避开
                        # SQLAlchemy "set must not be empty" 校验；行内容
                        # 不变但 PG 视作 UPDATE（rowcount=0 时仅命中已存在行）。
                        set_={"menu_code": pg_insert(PermissionGrant).excluded.menu_code},
                    )
                )
                result = await session.execute(stmt)
                # PG 行数 > 0 才是真 upsert 写入；set_={} 时 0 表示命中
                if result.rowcount and result.rowcount > 0:
                    total += 1
        await session.commit()
        return total


async def main() -> None:
    """CLI 入口：独立引擎跑种子，跑完释放连接池。"""
    settings = getSettings()
    engine = create_async_engine(settings.databaseUrl, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        n = await seed_permission_grant(factory)
        logger.info("seed_permission_grant: %d new rows upserted (existing rows kept)", n)
        print(f"seed_permission_grant: {n} new rows upserted")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(main())