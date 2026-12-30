"""seed_menu_config - 幂等 upsert **7 中心 34 分组 65 项**菜单（共 106 行）= 菜单基线。

**双路径（新装 / 存量）**：

1. **新装或已迁移库**（目标树）：按 ``app/nav/nav_config_v1.json``（只读消费，NAV-02）
   创建 7 个 ``center.*`` 根、34 个 ``group.*`` 分组与 65 个叶子项（叶子按
   canonical presentation 的 ``groupCode`` 挂到目标分组）。旧叶码、path、文案、
   图标、排序、隐藏状态全部沿用旧基线（``LEGACY_ITEMS``）。
2. **存量未迁移库**（旧 12 类）：库中尚无 ``center.*`` 根但已有旧分区根时，
   沿用旧 ``LEGACY_SECTIONS`` / ``LEGACY_ITEMS`` 只补缺失行 —— **不会**在启动时
   半迁移成「中心已建但叶子仍挂旧分区」的坏状态；物理迁移由
   ``scripts/migrate_menu_centers_v1.py`` 显式执行。

**基线来源（2026-12-16 快照；2026-12-27 收口「智能分析」分区）**：旧 12 类 65 项
清单见 ``LEGACY_SECTIONS`` / ``LEGACY_ITEMS``（升级输入夹具）。2026-12-27 收口：
移除一级类「智能分析」（``section.analytics``）及供应商 360° / 供应商风险 / 报告
三个入口；``item.adminFeatureRules`` 改挂「本体配置」（``section.bizConfig``）。存量
库由 ``scripts/collapse_analytics_menu.py`` 幂等收口（只隐藏 / 改挂，不删行）。

**与编排灰度脚本的分工**：编排入口（``item.agentOrchestration`` /
``item.agentTasks``）**刻意不在本清单** —— 编排能力默认关闭
（``ENABLE_AGENT_ORCHESTRATION=false`` ⇒ 后端不注册路由、Worker 不启动），
灰度时显式跑 ``scripts/seed_agent_orchestration_menu.py``（目标组
``group.app.agents``）。AI 应用管理同理（``seed_ai_applications_menu.py`` →
``group.app.design``）。**默认 seed 7 中心 + 34 分组 + 65 项 = 106 行**；+ 编排 2 项
= 108 行（基线快照守卫 ``app/tests/integration/test_menu_baseline_snapshot.py``）。

UI 优先策略：本 seed 只在「行不存在」时 INSERT 默认值；行已存在时
**不覆盖任何 UI 可编辑字段**（label_key / icon_code / path / visible /
sort_order / parent_id），让 AdminMenusPage 的用户编辑持久化。
- 字段语义：seed 提供「初始值 / SSOT 起点」，DB 是「运行时真值」。
- 新加菜单项：把条目追加一行；INSERT 时写入全套 seed 默认。
- 改菜单文案 / 图标 / URL：去 /admin/menus 改，seed 不回滚。
- 改 sort_order / 拖动改父级：去 /admin/menus 改，seed 不回滚。
- ⚠️ **别再按「不在种子清单里」清理 menu_config 行**（2026-12-16 事故）：
  用户自定义行本来就不在清单里，而 ``menu_config.parent_id`` /
  ``permission_grant.menu_code`` 外键都是 **ON DELETE CASCADE** ⇒ 删分区连同
  子项与授权一起消失且无法还原。守卫：``app/tests/unit/test_menu_config_delete_guard.py``。
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import getSettings
from app.models.menu_config import MenuConfig
from app.services.nav_metadata import loadNavConfig

# 旧 12 类 / 65 项基线（2026-12-27 收口后）。保留为「存量升级输入夹具」与旧库路径。
LEGACY_SECTIONS: list[dict[str, Any]] = [
    {"code": "section.aiAgent", "label_key": "menu.section.aiAgent", "icon_code": "robot", "sort_order": 100},
    {"code": "section.enterpriseWiki", "label_key": "menu.section.enterpriseWiki", "icon_code": "book", "sort_order": 240},
    {"code": "section.research", "label_key": "menu.section.research", "icon_code": "experiment", "sort_order": 250},
    {"code": "section.procurement", "label_key": "menu.section.procurement", "icon_code": "workflow", "sort_order": 270},
    {"code": "section.bizConfig", "label_key": "本体配置", "icon_code": "fund", "sort_order": 300},
    {"code": "ontologycon", "label_key": "本体治理", "icon_code": "cluster", "sort_order": 372},
    {"code": "serviceconfig", "label_key": "数据治理", "icon_code": "cluster", "sort_order": 374},
    {"code": "sectionprocess", "label_key": "流程管理", "icon_code": "workflow", "sort_order": 376},
    {"code": "agentmg", "label_key": "Agent 管理", "icon_code": "robot", "sort_order": 378},
    {"code": "section.foundation", "label_key": "业务基础信息", "icon_code": "api", "sort_order": 400},
    {"code": "section.auditSecurity", "label_key": "menu.section.auditSecurity", "icon_code": "safety", "sort_order": 600},
    {"code": "section.systemConfig", "label_key": "系统管理", "icon_code": "setting", "sort_order": 900},
]

LEGACY_ITEMS: list[dict[str, Any]] = [
    # ---- menu.section.aiAgent（section.aiAgent）----
    {"parent": "section.aiAgent", "code": "item.chat", "label_key": "SI智脑", "icon_code": "message", "sort_order": 1001, "path": "/chat"},
    {"parent": "section.aiAgent", "code": "item.home", "label_key": "首页", "icon_code": "appstore", "sort_order": 1002, "path": "/home"},
    # ---- menu.section.enterpriseWiki（section.enterpriseWiki）----
    {"parent": "section.enterpriseWiki", "code": "item.wikiConflicts", "label_key": "冲突检测", "icon_code": "alert", "sort_order": 270, "path": "/admin/wiki-conflicts", "visible": False},  # 用户隐藏（菜单管理里关掉）
    {"parent": "section.enterpriseWiki", "code": "item.wikiSuggestions", "label_key": "结构化建议", "icon_code": "tool", "sort_order": 280, "path": "/admin/wiki-suggestions", "visible": False},  # 用户隐藏（菜单管理里关掉）
    {"parent": "section.enterpriseWiki", "code": "item.wikiCoverage", "label_key": "覆盖度看板", "icon_code": "dashboard", "sort_order": 290, "path": "/admin/wiki-coverage", "visible": False},  # 用户隐藏（菜单管理里关掉）
    {"parent": "section.enterpriseWiki", "code": "item.documents", "label_key": "文档中心", "icon_code": "file", "sort_order": 2400, "path": "/documents"},
    {"parent": "section.enterpriseWiki", "code": "item.wikiChat", "label_key": "Wiki Chat", "icon_code": "message", "sort_order": 2401, "path": "/wiki-chat"},
    {"parent": "section.enterpriseWiki", "code": "item.wikiCategories", "label_key": "Wiki 分类管理", "icon_code": "partition", "sort_order": 2402, "path": "/admin/wiki-categories"},
    {"parent": "section.enterpriseWiki", "code": "item.wikiLinks", "label_key": "Wiki 链接管理", "icon_code": "link", "sort_order": 2403, "path": "/admin/wiki-links"},
    {"parent": "section.enterpriseWiki", "code": "item.wikiGraph", "label_key": "知识图谱", "icon_code": "node", "sort_order": 2404, "path": "/admin/wiki-graph"},
    {"parent": "section.enterpriseWiki", "code": "item.wikiPages", "label_key": "知识条目", "icon_code": "file", "sort_order": 2405, "path": "/admin/wiki-pages"},
    {"parent": "section.enterpriseWiki", "code": "item.retrievalEval", "label_key": "检索评估", "icon_code": "experiment", "sort_order": 2406, "path": "/retrieval-evals"},
    {"parent": "section.enterpriseWiki", "code": "item.wikiImport", "label_key": "知识导入", "icon_code": "import", "sort_order": 2406, "path": "/admin/wiki-import"},
    {"parent": "section.enterpriseWiki", "code": "item.contractClauses", "label_key": "合同条款复核", "icon_code": "file", "sort_order": 2407, "path": "/contract-clauses"},
    {"parent": "section.enterpriseWiki", "code": "item.opsDashboard", "label_key": "运行看板", "icon_code": "dashboard", "sort_order": 2408, "path": "/ops-dashboard"},
    # ---- menu.section.research（section.research）----
    {"parent": "section.research", "code": "item.researchSession", "label_key": "menu.item.researchSession", "icon_code": "experiment", "sort_order": 2510, "path": "/research"},
    {"parent": "section.research", "code": "item.researchCompare", "label_key": "menu.item.researchCompare", "icon_code": "barchart", "sort_order": 2520, "path": "/research/compare"},
    # ---- menu.section.procurement（section.procurement）----
    {"parent": "section.procurement", "code": "item.procurementCopilot", "label_key": "采购 Copilot", "icon_code": "message", "sort_order": 2700, "path": "/procurement/copilot"},
    {"parent": "section.procurement", "code": "item.procurementRfq", "label_key": "询价草稿", "icon_code": "file", "sort_order": 2710, "path": "/procurement/rfq", "visible": False},  # 用户隐藏（菜单管理里关掉）
    {"parent": "section.procurement", "code": "item.procurementBindings", "label_key": "采购源绑定", "icon_code": "partition", "sort_order": 2720, "path": "/procurement/bindings", "visible": False},  # 用户隐藏（菜单管理里关掉）
    {"parent": "section.procurement", "code": "item.procurementKnowledge", "label_key": "采购知识检索", "icon_code": "book", "sort_order": 2730, "path": "/procurement/knowledge", "visible": False},  # 用户隐藏（菜单管理里关掉）
    {"parent": "section.procurement", "code": "item.procurementAgents", "label_key": "menu.item.procurementAgents", "icon_code": "appstore", "sort_order": 2740, "path": "/procurement/agents"},
    {"parent": "section.procurement", "code": "item.procurementPendingDelivery", "label_key": "menu.item.procurementPendingDelivery", "icon_code": "tags", "sort_order": 2745, "path": "/procurement/pending-delivery"},
    {"parent": "section.procurement", "code": "item.procurementChase", "label_key": "menu.item.procurementChase", "icon_code": "partition", "sort_order": 2750, "path": "/procurement/chase"},
    # ---- 本体配置（section.bizConfig）----
    {"parent": "section.bizConfig", "code": "item.kpiCatalog", "label_key": "业务指标", "icon_code": "number", "sort_order": 350, "path": "/kpi-catalog"},
    {"parent": "section.bizConfig", "code": "item.kpiGovernance", "label_key": "menu.item.kpiGovernance", "icon_code": "dashboard", "sort_order": 352, "path": "/kpi-governance"},
    {"parent": "section.bizConfig", "code": "item.features", "label_key": "menu.item.features", "icon_code": "cluster", "sort_order": 360, "path": "/features"},
    {"parent": "section.bizConfig", "code": "item.adminFeatureRules", "label_key": "Feature 规则", "icon_code": "tool", "sort_order": 365, "path": "/admin/feature-rules"},
    {"parent": "section.bizConfig", "code": "item.businessObjects", "label_key": "业务对象管理", "icon_code": "cluster", "sort_order": 3004, "path": "/business-objects"},
    {"parent": "section.bizConfig", "code": "item.objectWorkbench", "label_key": "对象工作台", "icon_code": "appstore", "sort_order": 3006, "path": "/object-workbench"},
    # ---- 本体治理（ontologycon）----
    {"parent": "ontologycon", "code": "item.semanticRelease", "label_key": "menu.item.semanticRelease", "icon_code": "workflow", "sort_order": 378, "path": "/semantic-release"},
    {"parent": "ontologycon", "code": "item.discoveryReview", "label_key": "本体发现", "icon_code": "audit", "sort_order": 379, "path": "/discovery-review"},
    {"parent": "ontologycon", "code": "item.ontology", "label_key": "本体管理", "icon_code": "partition", "sort_order": 3001, "path": "/ontology"},
    {"parent": "ontologycon", "code": "item.ontologyProperties", "label_key": "本体属性管理", "icon_code": "tags", "sort_order": 3002, "path": "/ontology-properties"},
    # ---- 数据治理（serviceconfig）----
    {"parent": "serviceconfig", "code": "item.dataQuality", "label_key": "menu.item.dataQuality", "icon_code": "audit", "sort_order": 320, "path": "/data-quality"},
    {"parent": "serviceconfig", "code": "item.dataQualityRuleParams", "label_key": "menu.item.dataQualityRuleParams", "icon_code": "audit", "sort_order": 325, "path": "/data-quality/rule-params"},
    {"parent": "serviceconfig", "code": "item.dataQualityReport", "label_key": "menu.item.dataQualityReport", "icon_code": "fund", "sort_order": 326, "path": "/data-quality/reports"},
    {"parent": "serviceconfig", "code": "item.lineage", "label_key": "menu.item.lineage", "icon_code": "node", "sort_order": 330, "path": "/lineage"},
    {"parent": "serviceconfig", "code": "item.dataQualityGenerate", "label_key": "数据质量生成", "icon_code": "audit", "sort_order": 373, "path": "/data-quality/generate"},
    {"parent": "serviceconfig", "code": "item.dataDomains", "label_key": "数据域", "icon_code": "cluster", "sort_order": 3003, "path": "/data-domains"},
    {"parent": "serviceconfig", "code": "item.entityMapping", "label_key": "编码映射", "icon_code": "code", "sort_order": 3005, "path": "/entity-mapping"},
    # ---- 流程管理（sectionprocess）----
    {"parent": "sectionprocess", "code": "item.workflowInstances", "label_key": "menu.item.workflowInstances", "icon_code": "workflow", "sort_order": 377, "path": "/workflow"},
    {"parent": "sectionprocess", "code": "item.workflowApprovals", "label_key": "menu.item.workflowApprovals", "icon_code": "approval", "sort_order": 378, "path": "/workflow/approvals"},
    {"parent": "sectionprocess", "code": "item.workflowDefinitions", "label_key": "menu.item.workflowDefinitions", "icon_code": "workflow", "sort_order": 379, "path": "/workflow/definitions"},
    # ---- Agent 管理（agentmg）----
    {"parent": "agentmg", "code": "item.agentRuntime", "label_key": "menu.item.agentRuntime", "icon_code": "thunderbolt", "sort_order": 120, "path": "/agents/run"},
    {"parent": "agentmg", "code": "item.agents", "label_key": "menu.item.agents", "icon_code": "appstore", "sort_order": 130, "path": "/agents"},
    # ---- 业务基础信息（section.foundation）----
    {"parent": "section.foundation", "code": "item.datasource", "label_key": "menu.item.datasource", "icon_code": "database", "sort_order": 410, "path": "/datasource"},
    {"parent": "section.foundation", "code": "item.localImport", "label_key": "menu.item.localImport", "icon_code": "import", "sort_order": 415, "path": "/local-import"},
    {"parent": "section.foundation", "code": "item.dictionaryConfig", "label_key": "menu.item.dictionaryConfig", "icon_code": "database", "sort_order": 425, "path": "/dictionaries"},
    {"parent": "section.foundation", "code": "item.documentRelationReview", "label_key": "menu.item.documentRelationReview", "icon_code": "link", "sort_order": 427, "path": "/admin/document-relations-review"},
    {"parent": "section.foundation", "code": "item.usage", "label_key": "menu.item.usage", "icon_code": "dashboard", "sort_order": 430, "path": "/usage"},
    {"parent": "section.foundation", "code": "item.graph", "label_key": "menu.item.graph", "icon_code": "apartment", "sort_order": 440, "path": "/graph"},
    {"parent": "section.foundation", "code": "item.vectors", "label_key": "menu.item.vectors", "icon_code": "heart", "sort_order": 450, "path": "/vectors"},
    # ---- menu.section.auditSecurity（section.auditSecurity）----
    {"parent": "section.auditSecurity", "code": "item.adminAudit", "label_key": "menu.item.adminAudit", "icon_code": "audit", "sort_order": 610, "path": "/admin/audit"},
    # ---- 系统管理（section.systemConfig）----
    {"parent": "section.systemConfig", "code": "item.models", "label_key": "menu.item.models", "icon_code": "api", "sort_order": 510, "path": "/models"},
    {"parent": "section.systemConfig", "code": "item.embeddings", "label_key": "menu.item.embeddings", "icon_code": "node", "sort_order": 520, "path": "/embeddings"},
    {"parent": "section.systemConfig", "code": "item.status", "label_key": "menu.item.status", "icon_code": "heart", "sort_order": 530, "path": "/status"},
    {"parent": "section.systemConfig", "code": "item.adminUsers", "label_key": "menu.item.adminUsers", "icon_code": "user", "sort_order": 540, "path": "/admin/users"},
    {"parent": "section.systemConfig", "code": "item.adminRoles", "label_key": "menu.item.adminRoles", "icon_code": "team", "sort_order": 550, "path": "/admin/roles"},
    {"parent": "section.systemConfig", "code": "item.adminOrganizations", "label_key": "menu.item.adminOrganizations", "icon_code": "org", "sort_order": 560, "path": "/admin/organizations"},
    {"parent": "section.systemConfig", "code": "item.adminMenus", "label_key": "menu.item.adminMenus", "icon_code": "menu", "sort_order": 570, "path": "/admin/menus"},
    {"parent": "section.systemConfig", "code": "item.adminSystemConfig", "label_key": "menu.item.adminSystemConfig", "icon_code": "setting", "sort_order": 580, "path": "/admin/system-config"},
    {"parent": "section.systemConfig", "code": "item.profile", "label_key": "menu.item.profile", "icon_code": "user", "sort_order": 580, "path": "/profile"},
    {"parent": "section.systemConfig", "code": "item.changePassword", "label_key": "menu.item.changePassword", "icon_code": "lock", "sort_order": 585, "path": "/change-password", "visible": False},  # 用户隐藏（菜单管理里关掉）
    {"parent": "section.systemConfig", "code": "item.adminTools", "label_key": "menu.item.adminTools", "icon_code": "tool", "sort_order": 590, "path": "/admin/tools"},
]

# ---------------------------------------------------------------------------
# 目标中心树（新装路径）；全部从 nav_config_v1.json 只读派生，避免第二份映射漂移
# ---------------------------------------------------------------------------

_NAV_CONFIG = loadNavConfig()


def _buildCenters() -> list[dict[str, Any]]:
    metas = sorted(_NAV_CONFIG.centers.values(), key=lambda m: (m.sort_order, m.code))
    return [
        {
            "code": meta.code,
            "label_key": meta.label_key,
            "icon_code": meta.icon_code,
            "sort_order": meta.sort_order,
        }
        for meta in metas
    ]


def _buildGroups() -> list[dict[str, Any]]:
    centerSort = {code: meta.sort_order for code, meta in _NAV_CONFIG.centers.items()}
    metas = sorted(
        _NAV_CONFIG.groups.values(),
        key=lambda m: (centerSort.get(m.center_code, 999), m.sort_order, m.code),
    )
    return [
        {
            "code": meta.code,
            "center": meta.center_code,
            "label_key": meta.label_key,
            "icon_code": None,
            "sort_order": meta.sort_order,
        }
        for meta in metas
    ]


def _targetGroupCode(leafCode: str) -> str:
    leaf = _NAV_CONFIG.leaves.get(leafCode)
    if leaf is None:
        raise RuntimeError(f"nav_config_v1.json 缺少叶子映射: {leafCode}")
    canonical = [p for p in leaf.presentations if p.canonical]
    if len(canonical) != 1 or not canonical[0].group_code:
        raise RuntimeError(f"叶子 {leafCode} 必须恰有一个带 groupCode 的 canonical 投影")
    return str(canonical[0].group_code)


CENTERS: list[dict[str, Any]] = _buildCenters()

GROUPS: list[dict[str, Any]] = _buildGroups()

#: 目标种子叶子（65 项）：旧叶码/字段不变，仅把 parent 改为目标分组；
#: ``legacy_parent`` 保留旧分区码（旧库路径 / 升级夹具）。
ITEMS: list[dict[str, Any]] = [
    {**item, "parent": _targetGroupCode(item["code"]), "legacy_parent": item["parent"]}
    for item in LEGACY_ITEMS
]

_LEGACY_ROOT_CODES: frozenset[str] = frozenset(s["code"] for s in LEGACY_SECTIONS)
_CENTER_CODES: frozenset[str] = frozenset(c["code"] for c in CENTERS)


async def _detectMode(session: AsyncSession) -> str:
    """返回 ``target``（空库 / 已有中心根）或 ``legacy``（存量旧分区库）。"""
    roots = (
        await session.execute(
            select(MenuConfig.code).where(MenuConfig.parent_id.is_(None))
        )
    ).scalars().all()
    if not roots:
        return "target"
    if any(code in _CENTER_CODES for code in roots):
        return "target"
    if any(code in _LEGACY_ROOT_CODES for code in roots):
        return "legacy"
    return "target"


async def _upsertRow(
    session: AsyncSession,
    *,
    code: str,
    parentId: int | None,
    labelKey: str,
    iconCode: str | None,
    sortOrder: int,
    path: str | None,
    visible: bool,
) -> None:
    """INSERT 一行；code 冲突时 DO NOTHING（UI 优先，绝不覆盖用户编辑）。"""
    await session.execute(
        pg_insert(MenuConfig)
        .values(
            code=code,
            parent_id=parentId,
            label_key=labelKey,
            icon_code=iconCode,
            sort_order=sortOrder,
            path=path,
            visible=visible,
        )
        .on_conflict_do_nothing(index_elements=["code"])
    )


async def _parentIdByCode(
    session: AsyncSession, codes: list[str]
) -> dict[str, int]:
    rows = (
        await session.execute(
            select(MenuConfig.code, MenuConfig.id).where(MenuConfig.code.in_(codes))
        )
    ).all()
    return {code: rowId for code, rowId in rows}


async def _seedLegacyPath(session: AsyncSession) -> int:
    for section in LEGACY_SECTIONS:
        await _upsertRow(
            session, code=section["code"], parentId=None,
            labelKey=section["label_key"], iconCode=section["icon_code"],
            sortOrder=section["sort_order"], path=None,
            visible=section.get("visible", True),
        )
    oldIds = await _parentIdByCode(session, [s["code"] for s in LEGACY_SECTIONS])
    for item in LEGACY_ITEMS:
        await _upsertRow(
            session, code=item["code"], parentId=oldIds[item["parent"]],
            labelKey=item["label_key"], iconCode=item["icon_code"],
            sortOrder=item["sort_order"], path=item["path"],
            visible=item.get("visible", True),
        )
    return len(LEGACY_SECTIONS) + len(LEGACY_ITEMS)


async def _seedTargetGroups(session: AsyncSession) -> dict[str, int]:
    for center in CENTERS:
        await _upsertRow(
            session, code=center["code"], parentId=None,
            labelKey=center["label_key"], iconCode=center["icon_code"],
            sortOrder=center["sort_order"], path=None,
            visible=center.get("visible", True),
        )
    centerIds = await _parentIdByCode(session, [c["code"] for c in CENTERS])
    for group in GROUPS:
        parentCode = group["center"]
        if parentCode not in centerIds:
            raise RuntimeError(
                f"父中心 {parentCode} 不存在，无法挂载 {group['code']}"
            )
        await _upsertRow(
            session, code=group["code"], parentId=centerIds[parentCode],
            labelKey=group["label_key"], iconCode=group["icon_code"],
            sortOrder=group["sort_order"], path=None,
            visible=group.get("visible", True),
        )
    return await _parentIdByCode(session, [g["code"] for g in GROUPS])


async def _seedTargetItems(session: AsyncSession, groupIds: dict[str, int]) -> None:
    for item in ITEMS:
        targetGroup = item["parent"]
        if targetGroup not in groupIds:
            raise RuntimeError(
                f"父分组 {targetGroup} 不存在，无法挂载 {item['code']}"
            )
        await _upsertRow(
            session, code=item["code"], parentId=groupIds[targetGroup],
            labelKey=item["label_key"], iconCode=item["icon_code"],
            sortOrder=item["sort_order"], path=item["path"],
            visible=item.get("visible", True),
        )


async def seed_menu_config(
    session_factory: async_sessionmaker[AsyncSession],
) -> int:
    """幂等 upsert 7 个中心 34 个分组 + 65 个叶子项（总行数（106））。

    冲突键：`code`（全局唯一）。重复运行不新增行，也不刷新任何字段 —— 已存在的行
    完全交给菜单管理 UI 维护（见文件头「UI 优先策略」）。

    存量未迁移库（无 center.* 根、有旧分区根）走旧 12 类清单（只补缺失行），
    不在启动时半迁移；物理迁移由 ``scripts.migrate_menu_centers_v1.py`` 执行。
    """
    async with session_factory() as session:
        if await _detectMode(session) == "legacy":
            count = await _seedLegacyPath(session)
        else:
            groupIds = await _seedTargetGroups(session)
            await _seedTargetItems(session, groupIds)
            count = len(CENTERS) + len(GROUPS) + len(ITEMS)
        await session.commit()
    return count

async def main() -> None:
    """CLI 入口：独立引擎跑种子，跑完释放连接池。"""
    settings = getSettings()
    engine = create_async_engine(settings.databaseUrl, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        n = await seed_menu_config(factory)
        print(f"seed_menu_config: {n} rows upserted")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
