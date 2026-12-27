"""collapse_analytics_menu — 存量菜单收口脚本集成测试（真实 PG）。

覆盖：
1. 首次运行：section.analytics 隐藏、adminFeatureRules 改挂 section.bizConfig
   （sort_order=365）、supplier360/supplierRisk/reports 隐藏；**不删除/不改动**
   其它行，**不删除** permission_grant 行；
2. 幂等：二次运行不产生新变更，状态不变；
3. UI 优先：adminFeatureRules 已被菜单管理挪走时不覆盖；
4. 存量真实形态：section.analytics 已是隐藏时仍能改挂 Feature 规则；
5. 目标分区 bizConfig 缺失：不改挂且保持 analytics 可见（避免入口丢失）；
6. dry-run（apply=False）：不写库；
7. 新装库（无 section.analytics）：脚本正常跳过，不报错。
"""

from __future__ import annotations

import argparse

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure import database as dbModule
from app.models.menu_config import MenuConfig
from app.models.rbac import PermissionGrant
from scripts.collapse_analytics_menu import (
    ANALYTICS_SECTION_CODE,
    BIZ_CONFIG_SECTION_CODE,
    FEATURE_RULES_CODE,
    collapseAnalyticsMenu,
)

pytestmark = pytest.mark.integration

UNTOUCHED_CODE = "item.untouched"


async def _clean(session: AsyncSession) -> None:
    await session.execute(delete(PermissionGrant).where(PermissionGrant.id.is_not(None)))
    await session.execute(delete(MenuConfig).where(MenuConfig.id.is_not(None)))
    await session.commit()


async def _seedLegacy(
    session: AsyncSession,
    *,
    analyticsVisible: bool = True,
    withBiz: bool = True,
) -> dict[str, int]:
    """造出收口前的存量库形态：智能分析分区 + 4 个叶子 + 1 条组织授权 + 1 行无关项。"""
    analytics = MenuConfig(
        code=ANALYTICS_SECTION_CODE,
        parent_id=None,
        label_key="智能分析",
        icon_code="fund",
        sort_order=200,
        path=None,
        visible=analyticsVisible,
    )
    session.add(analytics)
    biz = None
    if withBiz:
        biz = MenuConfig(
            code=BIZ_CONFIG_SECTION_CODE,
            parent_id=None,
            label_key="本体配置",
            icon_code="fund",
            sort_order=300,
            path=None,
            visible=True,
        )
        session.add(biz)
    await session.flush()
    feature = MenuConfig(
        code=FEATURE_RULES_CODE,
        parent_id=analytics.id,
        label_key="Feature 规则",
        icon_code="tool",
        sort_order=2001,
        path="/admin/feature-rules",
        visible=True,
    )
    supplier = MenuConfig(
        code="item.supplier360",
        parent_id=analytics.id,
        label_key="menu.item.supplier360",
        icon_code="barchart",
        sort_order=210,
        path="/supplier-360",
        visible=True,
    )
    risk = MenuConfig(
        code="item.supplierRisk",
        parent_id=analytics.id,
        label_key="menu.item.supplierRisk",
        icon_code="alert",
        sort_order=220,
        path="/supplier-risk",
        visible=True,
    )
    reports = MenuConfig(
        code="item.reports",
        parent_id=analytics.id,
        label_key="menu.item.reports",
        icon_code="fund",
        sort_order=230,
        path="/reports",
        visible=True,
    )
    untouched = MenuConfig(
        code=UNTOUCHED_CODE,
        parent_id=None,
        label_key="无关项",
        icon_code="tool",
        sort_order=999,
        path="/untouched",
        visible=True,
    )
    session.add_all([feature, supplier, risk, reports, untouched])
    await session.flush()
    session.add(
        PermissionGrant(
            subject_type="ORGANIZATION",
            subject_id=2,
            menu_code="item.supplier360",
        )
    )
    await session.commit()
    return {
        "analytics": analytics.id,
        "biz": biz.id if biz is not None else None,
    }


async def _row(session: AsyncSession, code: str) -> MenuConfig:
    session.expire_all()
    return (
        await session.execute(select(MenuConfig).where(MenuConfig.code == code))
    ).scalar_one()


async def test_collapse_hides_and_reparents_without_deleting(
    dbSession: AsyncSession, client: object
) -> None:
    await _clean(dbSession)
    ids = await _seedLegacy(dbSession)
    beforeIds = {
        row.code: row.id
        for row in (await dbSession.execute(select(MenuConfig))).scalars().all()
    }
    factory = dbModule.getSessionFactory()

    changes = await collapseAnalyticsMenu(factory)
    assert any(FEATURE_RULES_CODE in line and "->" in line for line in changes)

    analytics = await _row(dbSession, ANALYTICS_SECTION_CODE)
    assert analytics.visible is False
    feature = await _row(dbSession, FEATURE_RULES_CODE)
    assert feature.parent_id == ids["biz"]
    assert feature.sort_order == 365
    for code in ("item.supplier360", "item.supplierRisk", "item.reports"):
        assert (await _row(dbSession, code)).visible is False
    # 无关行完全未被改动
    untouched = await _row(dbSession, UNTOUCHED_CODE)
    assert untouched.visible is True
    assert untouched.parent_id is None
    assert untouched.sort_order == 999
    assert untouched.path == "/untouched"

    # 不删行、id 不变：7 行 menu_config（6 目标 + 1 无关）+ 1 行 permission_grant 都在
    menuRows = (await dbSession.execute(select(MenuConfig))).scalars().all()
    grants = (await dbSession.execute(select(PermissionGrant))).scalars().all()
    assert len(menuRows) == 7
    assert {row.code: row.id for row in menuRows} == beforeIds
    assert len(grants) == 1
    assert grants[0].menu_code == "item.supplier360"


async def test_collapse_is_idempotent(
    dbSession: AsyncSession, client: object
) -> None:
    await _clean(dbSession)
    ids = await _seedLegacy(dbSession)
    factory = dbModule.getSessionFactory()

    await collapseAnalyticsMenu(factory)
    second = await collapseAnalyticsMenu(factory)
    assert all("->" not in line for line in second), second

    analytics = await _row(dbSession, ANALYTICS_SECTION_CODE)
    assert analytics.visible is False
    feature = await _row(dbSession, FEATURE_RULES_CODE)
    assert feature.parent_id == ids["biz"]
    assert feature.sort_order == 365
    for code in ("item.supplier360", "item.supplierRisk", "item.reports"):
        assert (await _row(dbSession, code)).visible is False


async def test_collapse_respects_ui_moved_feature_rules(
    dbSession: AsyncSession, client: object
) -> None:
    """adminFeatureRules 已被用户挪到别处 ⇒ 不覆盖其 parent / sort_order。"""
    await _clean(dbSession)
    await _seedLegacy(dbSession)
    factory = dbModule.getSessionFactory()

    feature = await _row(dbSession, FEATURE_RULES_CODE)
    other = MenuConfig(
        code="section.systemConfig",
        parent_id=None,
        label_key="系统管理",
        icon_code="setting",
        sort_order=900,
        path=None,
        visible=True,
    )
    dbSession.add(other)
    await dbSession.flush()
    otherId = other.id
    feature.parent_id = otherId
    feature.sort_order = 999
    await dbSession.commit()

    changes = await collapseAnalyticsMenu(factory)
    assert any("跳过" in line and FEATURE_RULES_CODE in line for line in changes), changes
    refreshed = await _row(dbSession, FEATURE_RULES_CODE)
    assert refreshed.parent_id == otherId
    assert refreshed.sort_order == 999


async def test_collapse_handles_already_hidden_analytics(
    dbSession: AsyncSession, client: object
) -> None:
    """存量真实形态：section.analytics 已隐藏（2026-12-16 基线）⇒ 仍改挂 Feature 规则。"""
    await _clean(dbSession)
    ids = await _seedLegacy(dbSession, analyticsVisible=False)
    factory = dbModule.getSessionFactory()

    changes = await collapseAnalyticsMenu(factory)
    assert any(FEATURE_RULES_CODE in line and "->" in line for line in changes)
    assert any(f"{ANALYTICS_SECTION_CODE}: 已隐藏，跳过" in line for line in changes)
    feature = await _row(dbSession, FEATURE_RULES_CODE)
    assert feature.parent_id == ids["biz"]
    assert feature.sort_order == 365


async def test_collapse_keeps_analytics_visible_when_biz_config_missing(
    dbSession: AsyncSession, client: object
) -> None:
    """目标分区缺失 ⇒ 不改挂，且保持 analytics 可见（避免入口丢失）。"""
    await _clean(dbSession)
    ids = await _seedLegacy(dbSession, withBiz=False)
    factory = dbModule.getSessionFactory()

    changes = await collapseAnalyticsMenu(factory)
    assert any(
        "目标分区" in line and "缺失" in line and FEATURE_RULES_CODE in line
        for line in changes
    ), changes
    analytics = await _row(dbSession, ANALYTICS_SECTION_CODE)
    assert analytics.visible is True
    feature = await _row(dbSession, FEATURE_RULES_CODE)
    assert feature.parent_id == ids["analytics"]
    assert feature.sort_order == 2001


async def test_collapse_dry_run_does_not_write(
    dbSession: AsyncSession, client: object
) -> None:
    await _clean(dbSession)
    ids = await _seedLegacy(dbSession)
    factory = dbModule.getSessionFactory()

    changes = await collapseAnalyticsMenu(factory, apply=False)
    assert any(FEATURE_RULES_CODE in line and "->" in line for line in changes)
    analytics = await _row(dbSession, ANALYTICS_SECTION_CODE)
    assert analytics.visible is True
    feature = await _row(dbSession, FEATURE_RULES_CODE)
    assert feature.parent_id == ids["analytics"]
    assert feature.sort_order == 2001


async def test_collapse_skips_new_install_without_analytics(
    dbSession: AsyncSession, client: object
) -> None:
    await _clean(dbSession)
    biz = MenuConfig(
        code=BIZ_CONFIG_SECTION_CODE,
        parent_id=None,
        label_key="本体配置",
        icon_code="fund",
        sort_order=300,
        path=None,
        visible=True,
    )
    dbSession.add(biz)
    await dbSession.flush()
    feature = MenuConfig(
        code=FEATURE_RULES_CODE,
        parent_id=biz.id,
        label_key="Feature 规则",
        icon_code="tool",
        sort_order=365,
        path="/admin/feature-rules",
        visible=True,
    )
    dbSession.add(feature)
    await dbSession.commit()
    bizId = biz.id
    factory = dbModule.getSessionFactory()

    changes = await collapseAnalyticsMenu(factory)
    assert any(
        f"{FEATURE_RULES_CODE}: {ANALYTICS_SECTION_CODE} 不存在（新装库），跳过" in line
        for line in changes
    ), changes
    refreshed = await _row(dbSession, FEATURE_RULES_CODE)
    assert refreshed.parent_id == bizId
    assert refreshed.sort_order == 365


async def test_collapse_reports_missing_feature_rules(
    dbSession: AsyncSession, client: object
) -> None:
    """库中没有 item.adminFeatureRules ⇒ 输出不存在并跳过，其余项照常收口。"""
    await _clean(dbSession)
    analytics = MenuConfig(
        code=ANALYTICS_SECTION_CODE,
        parent_id=None,
        label_key="智能分析",
        icon_code="fund",
        sort_order=200,
        path=None,
        visible=True,
    )
    dbSession.add(analytics)
    await dbSession.commit()
    factory = dbModule.getSessionFactory()

    changes = await collapseAnalyticsMenu(factory)
    assert f"{FEATURE_RULES_CODE}: 不存在，跳过" in changes, changes


def test_parse_args_defaults_and_flags() -> None:
    """CLI 默认 dry-run；必须显式 --apply / --allow-prod-write。"""
    from scripts.collapse_analytics_menu import _parseArgs

    assert _parseArgs([]) == argparse.Namespace(apply=False, allow_prod_write=False)
    parsed = _parseArgs(["--apply", "--allow-prod-write"])
    assert parsed.apply is True
    assert parsed.allow_prod_write is True


async def test_main_cli_apply_and_dry_run(
    dbSession: AsyncSession,
    client: object,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """main() 走安全闸与目标库打印：测试库免 opt-in，--apply 落库，缺省 dry-run。"""
    import sys

    from scripts import collapse_analytics_menu as mod

    await _clean(dbSession)
    ids = await _seedLegacy(dbSession)

    monkeypatch.setattr(sys, "argv", ["collapse_analytics_menu", "--apply"])
    await mod.main()
    appliedOut = capsys.readouterr().out
    assert "targetDb=qa_metadata_test" in appliedOut
    assert "mode=apply" in appliedOut
    feature = await _row(dbSession, FEATURE_RULES_CODE)
    assert feature.parent_id == ids["biz"]
    assert feature.sort_order == 365

    monkeypatch.setattr(sys, "argv", ["collapse_analytics_menu"])
    await mod.main()
    dryOut = capsys.readouterr().out
    assert "mode=dry-run" in dryOut
    assert "dry-run 未写库" in dryOut
