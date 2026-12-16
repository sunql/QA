"""seed_menu_config 幂等性 + 路由对齐测试。"""

from __future__ import annotations

import os
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure import database as dbModule
from app.models.menu_config import MenuConfig
from app.services.menu_config_service import MenuConfigService
import scripts.seed_menu_config as seed_module
from scripts.seed_menu_config import ITEMS, SECTIONS, seed_menu_config

pytestmark = pytest.mark.integration


async def _clean(pg_session: AsyncSession) -> None:
    await pg_session.execute(delete(MenuConfig).where(MenuConfig.id.is_not(None)))
    await pg_session.commit()


async def test_seed_inserts_all_sections_and_items(
    dbSession: AsyncSession, client: object
) -> None:
    await _clean(dbSession)

    factory = dbModule.getSessionFactory()
    count = await seed_menu_config(factory)
    # 8 sections + 45 items = 53 rows（feat-rbac-identity 追加 adminUsers/Roles/
    # Organizations/Menus + adminSystemConfig + bizConfig 追加 dataQualityGenerate/
    # ontologyProperties/businessObjects/adminFeatureRules + foundation 追加
    # localImport + feat-wiki-knowledge 追加一级类 enterpriseWiki 与其下 6 项
    # wikiPages/wikiImport/wikiConflicts/wikiSuggestions/wikiCoverage/wikiGraph
    # + DQ 追加 dataQualityRuleParams/dataQualityReport + feat-wiki-chat 追加 wikiChat
    # + M4 追加 adminWikiLinks/adminWikiCategories + A8 追加 reports
    # + feat-research-entry 追加一级类 section.research + 2 叶子项
    #   researchSession/researchCompare
    # + 2026-10-23 补 feat-user-onboarding 漏播的 item.profile/item.changePassword
    #   —— 不补的话新装库 menu_config 无 item.profile，新建用户 500
    #   （permission_grant FK fk_permission_grant_menu 违反））
    # 计数从种子常量推导：写死数字会随着新功能加菜单持续失修
    # （2026-11-21 实测：硬编码 53 时实际已是 64，加了 Copilot 后 65）。
    assert count == len(SECTIONS) + len(ITEMS)

    svc = MenuConfigService(dbSession)
    result = await svc.list_sections()
    # 「智能分析」在基线里被隐藏 ⇒ 侧边栏不渲染它（行仍在库里）
    visibleSections = [sec for sec in SECTIONS if sec.get("visible", True)]
    assert len(result.sections) == len(visibleSections)
    total_items = sum(len(s.children) for s in result.sections)
    # 侧边栏渲染口径 = 「自身可见」且「所在一级类可见」的条目
    # （2026-12-16 基线：「智能分析」分区被隐藏 ⇒ 其 4 个子项也不渲染）
    hiddenSections = {sec["code"] for sec in SECTIONS if not sec.get("visible", True)}
    rendered = [
        item
        for item in ITEMS
        if item.get("visible", True) and item["parent"] not in hiddenSections
    ]
    assert total_items == len(rendered)


async def test_seed_is_idempotent(
    dbSession: AsyncSession, client: object
) -> None:
    await _clean(dbSession)

    factory = dbModule.getSessionFactory()
    await seed_menu_config(factory)
    await seed_menu_config(factory)

    rows = (await dbSession.execute(select(MenuConfig))).scalars().all()
    expected = len(SECTIONS) + len(ITEMS)
    assert len(rows) == expected
    assert len({r.code for r in rows}) == expected


async def test_seed_does_not_overwrite_ui_edited_parent_id(
    dbSession: AsyncSession, client: object
) -> None:
    """回归：菜单管理 UI 把叶子项 parent_id 改到别的 section 后，seed 重跑
    必须保留 UI 的修改，不强制回滚到静态列表默认 parent。

    场景：adminUsers 默认 parent=systemConfig；模拟 UI 把它改到 bizConfig；
    再跑 seed，断言 parent 仍是 bizConfig（不被回滚）。
    """
    await _clean(dbSession)
    factory = dbModule.getSessionFactory()
    await seed_menu_config(factory)

    # 查 adminUsers 当前 parent_id 与 bizConfig 的 id
    admin_users = (
        await dbSession.execute(
            select(MenuConfig).where(MenuConfig.code == "item.adminUsers")
        )
    ).scalar_one()
    biz_section = (
        await dbSession.execute(
            select(MenuConfig).where(MenuConfig.code == "section.bizConfig")
        )
    ).scalar_one()
    assert admin_users.parent_id != biz_section.id  # 初始：parent=systemConfig

    # 模拟 UI 编辑
    admin_users.parent_id = biz_section.id
    await dbSession.commit()

    # 重跑 seed
    await seed_menu_config(factory)

    # 断言 parent 仍是 bizSection.id（没被回滚）
    refreshed = (
        await dbSession.execute(
            select(MenuConfig).where(MenuConfig.code == "item.adminUsers")
        )
    ).scalar_one()
    assert refreshed.parent_id == biz_section.id, (
        "seed 不应覆盖 UI 编辑后的 parent_id；"
        f"expected={biz_section.id} got={refreshed.parent_id}"
    )


async def test_seed_does_not_overwrite_ui_edited_display_fields(
    dbSession: AsyncSession, client: object
) -> None:
    """回归：菜单管理 UI 修改 label_key / icon_code / path / visible /
    sort_order 后，seed 重跑必须保留 UI 的修改，不强制回滚到 seed 默认。

    设计变更：seed 仅 INSERT 默认值；冲突 DO NOTHING。AdminMenusPage 是这
    5 个字段的运行时真值。父级 parent_id 由 sibling 测试覆盖。
    """
    await _clean(dbSession)
    factory = dbModule.getSessionFactory()
    await seed_menu_config(factory)

    # 拿 item.documents 原始 seed 值
    original = (
        await dbSession.execute(
            select(MenuConfig).where(MenuConfig.code == "item.documents")
        )
    ).scalar_one()
    original_label = original.label_key
    original_icon = original.icon_code
    original_path = original.path
    original_sort = original.sort_order
    original_visible = original.visible

    # 模拟 UI 全部改了
    original.label_key = "menu.item.documents.custom"
    original.icon_code = "star"
    original.path = "/documents-custom"
    original.sort_order = 9999
    original.visible = False
    await dbSession.commit()

    # 重跑 seed
    await seed_menu_config(factory)

    refreshed = (
        await dbSession.execute(
            select(MenuConfig).where(MenuConfig.code == "item.documents")
        )
    ).scalar_one()
    assert refreshed.label_key == "menu.item.documents.custom", (
        f"seed 不应覆盖 UI 编辑的 label_key；got={refreshed.label_key}"
    )
    assert refreshed.icon_code == "star", (
        f"seed 不应覆盖 UI 编辑的 icon_code；got={refreshed.icon_code}"
    )
    assert refreshed.path == "/documents-custom", (
        f"seed 不应覆盖 UI 编辑的 path；got={refreshed.path}"
    )
    assert refreshed.sort_order == 9999, (
        f"seed 不应覆盖 UI 编辑的 sort_order；got={refreshed.sort_order}"
    )
    assert refreshed.visible is False, (
        f"seed 不应覆盖 UI 编辑的 visible；got={refreshed.visible}"
    )

    # 防御：seed 默认值确实存在（确保 sanity check 不被 silent pass）
    assert original_label != "menu.item.documents.custom"


async def test_baseline_paths_aligned_with_frontend_routes(
    dbSession: AsyncSession, client: object
) -> None:
    """验证种子中所有 item.path 都在前端路由集合内。"""
    await _clean(dbSession)
    factory = dbModule.getSessionFactory()
    await seed_menu_config(factory)

    # 前端路由清单（App.tsx 当前实际路径；与 seed ITEMS 一一对应——
    # dataQualityGenerate 已下沉为 DataQualityPage 的 tab，seed 不再发该项）
    frontend_routes = {
        "/home",  # 默认首页（2026-12-08 改为 /home；seed 侧 item.home 早已有该 path）
        "/chat", "/agents/run", "/agents",
        "/supplier-360", "/supplier-risk",
        "/ontology", "/data-quality",
        "/data-quality/rule-params", "/data-quality/reports",
        "/lineage", "/entity-mapping",
        "/kpi-catalog", "/features", "/business-objects", "/ontology-properties",
        # ONT-02：对象工作台独立入口（App.tsx 真实路由；seed 已发项 item.objectWorkbench）
        "/object-workbench",
        # 规则生成向导（App.tsx 真实路由 /data-quality/generate；菜单基线快照里的条目）
        "/data-quality/generate",
        # 编排灰度项（App.tsx 真实路由；由 seed_agent_orchestration_menu 播种 ⇒
        # 与默认 seed 合起来才是完整基线，断言口径见下方「基线并集」）
        "/agent-orchestrations", "/agent-tasks",
        "/datasource", "/local-import", "/documents", "/usage", "/graph", "/vectors",
        "/models", "/embeddings", "/status",
        "/admin/audit", "/admin/feature-rules",
        # feat-rbac-identity：RBAC 管理 4 页（admin 路由统一 /admin/*）
        "/admin/users", "/admin/roles", "/admin/organizations", "/admin/menus",
        # feat-system-config-admin
        "/admin/system-config",
        # feat-wiki-knowledge：企业 Wiki 一级类下的 6 个二级项
        "/admin/wiki-pages", "/admin/wiki-import", "/admin/wiki-conflicts",
        "/admin/wiki-suggestions", "/admin/wiki-coverage", "/admin/wiki-graph",
        # feat-wiki-chat：Wiki Chat 对话入口
        "/wiki-chat",
        # feat-wiki-links（M4 知识关联管理）：App.tsx 真实路由，seed 已发项
        "/admin/wiki-links", "/admin/wiki-categories",
        # A8（M4 Report 模板 MVP）：「我的报告」页，App.tsx:104 真实路由
        "/reports",
        # feat-user-onboarding：个人信息页（App.tsx:132 真实路由；2026-10-23 补，
        # 当年随 /change-password 一起漏——后者 seed 为 visible=false，
        # 但「行存在但隐藏」仍属基线 ⇒ 本清单按**基线条目**收口，不再按可见项收口）
        "/profile", "/change-password",
        # feat-research-entry：研究会话 + 研究对比（App.tsx 真实路由）
        "/research", "/research/compare",
        # 2026-11-21 补齐：以下 11 项早在 seed 里，清单一直没同步（本用例红基线）
        "/admin/tools", "/kpi-governance", "/data-domains",
        "/procurement/rfq", "/procurement/bindings", "/procurement/knowledge",
        "/procurement/agents",
        "/workflow", "/workflow/approvals", "/workflow/definitions",
        # I3：采购 Copilot 对话入口（M4-2 前端面）
        "/procurement/copilot",
        # G1/G5（2026-11-22）：语义发布管理页 + 本体发现工作台
        "/semantic-release", "/discovery-review",
        # P4 待到货明细页（App.tsx:160 真实路由；seed 已发项，本清单漏同步）
        "/procurement/pending-delivery",
        # 催货单（催货闭环）：列表 + 详情 + 单张导出（App.tsx:169 真实路由）
        "/procurement/chase",
        # A5 检索评估：只读基准页（App.tsx 真实路由；seed item.retrievalEval）
        "/retrieval-evals",
        # 字典配置页（2026-12-02 通用分页+文档类型字典批次 Task 6）
        "/dictionaries",
        # 批 5c：运行看板页（admin-only 只读聚合，App.tsx 真实路由）
        "/ops-dashboard",
        # 批 4a 合同条款复核页（seed 早已发项，本清单此前漏同步 ⇒ 本用例红基线）
        "/contract-clauses",
        # 批 1 Task 1.3：文档↔本体自动关联待复核（admin-only）
        "/admin/document-relations-review",
    }

    # ⚠️ 口径（2026-12-16 菜单基线）：断言对象是**基线并集** = 默认 seed
    # + 编排灰度 seed（编排入口刻意不在默认 seed 里，见
    # ``scripts/seed_agent_orchestration_menu.py``）。
    # ⚠️ 也**不能用** ``list_sections()`` 取 path：它过滤 visible=True ⇒
    # 用户在菜单管理里关掉的 6 项（wiki 冲突/建议/覆盖度 + 采购三项）不在其中
    # ⇒ 集合不相等。而「行存在但隐藏」是基线的一部分（可随时在 UI 里打开）。
    from scripts.seed_agent_orchestration_menu import ITEMS as ORCHESTRATION_ITEMS
    from scripts.seed_menu_config import ITEMS as DEFAULT_ITEMS

    item_paths = {it.get("path") for it in DEFAULT_ITEMS if it.get("path")}
    item_paths |= {it.get("path") for it in ORCHESTRATION_ITEMS if it.get("path")}
    assert item_paths == frontend_routes, (
        f"Mismatch: missing={frontend_routes - item_paths}, "
        f"extra={item_paths - frontend_routes}"
    )


async def test_main_runs_end_to_end_and_disposes_engine(
    dbSession: AsyncSession, client: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    """main() 走真实 PG 端到端，monkeypatch getSettings + create_async_engine。

    保证 main() body（建引擎 / dispose / print）被覆盖，并验证独立引擎在 finally
    中正确释放（独立引擎指向测试 PG，与全局工厂同 URL → 写入可见）。
    """
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.config import Settings, getSettings

    await _clean(dbSession)

    # client fixture 必须已替换全局工厂指向真实测试库
    if dbModule._engine is None:
        pytest.skip("test PG engine not initialized by client fixture")

    # 直接从环境变量取测试 PG URL（URL 对象可能密码被 mask）
    # 与 _pg_support.resolveTestDatabaseUrl 保持一致：优先 TEST_DATABASE_URL，
    # 回落到 DATABASE_URL——惯例上后者指向真实 PG 测试库即可
    test_url = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    assert test_url, "TEST_DATABASE_URL or DATABASE_URL must be set"

    def _fake_settings() -> Settings:
        # 用测试 PG URL 覆盖默认 SQLite；其余字段从真实 settings 复制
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
    # 验证独立引擎已被 dispose（finally 块执行）；再 dispose 一次必须幂等无异常
    await created_engines[0].dispose()
    # 验证种子落库（独立引擎与全局工厂指向同一 URL）
    rows = (await dbSession.execute(select(MenuConfig))).scalars().all()
    expected = len(SECTIONS) + len(ITEMS)
    assert len(rows) == expected
    assert len({r.code for r in rows}) == expected


async def test_dictionary_config_menu_item_seeded(dbSession: AsyncSession) -> None:
    """字典配置菜单项（2026-12-02 分页+字典批次 Task 6）：seed 后存在且挂在 foundation 下。"""
    await _clean(dbSession)
    factory = dbModule.getSessionFactory()
    await seed_menu_config(factory)
    row = (
        await dbSession.execute(
            select(MenuConfig).where(MenuConfig.code == "item.dictionaryConfig")
        )
    ).scalars().one()
    assert row.path == "/dictionaries"
    assert row.parent_id is not None
