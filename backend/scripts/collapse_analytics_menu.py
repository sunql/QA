"""collapse_analytics_menu — 「智能分析」分区收口（存量库幂等迁移，2026-12-27）。

背景：菜单基线（``seed_menu_config.py``）已移除「智能分析」分区（``section.analytics``）
及其叶子项，但菜单遵循 **UI 优先策略** —— 种子只 INSERT，存量库不会自动变化。
本脚本把存量库收口到同一形态：

1. ``section.analytics``：保持行存在且 ``visible=False``（墓碑，不删除）；
2. ``item.adminFeatureRules``：仅当仍挂在 ``section.analytics`` 下时改挂
   ``section.bizConfig``（``sort_order=365``）；已被菜单管理挪走则跳过；
   若目标分区 ``section.bizConfig`` 缺失 ⇒ 不改挂且**保持分区可见**（避免入口丢失）；
3. ``item.supplier360`` / ``item.supplierRisk`` / ``item.reports``：``visible=False``
   （保留行与授权，菜单不渲染）。

⚠️ **只做 UPDATE，绝不 DELETE** ``menu_config`` / ``permission_grant``：
外键 ``ON DELETE CASCADE``（2026-12-16 事故教训），守卫见
``app/tests/unit/test_menu_config_delete_guard.py``。

安全闸：默认 **dry-run**（只打印计划，不提交）；加 ``--apply`` 才落库。
目标库守卫复用 ``scripts.kpi_metric_db_guard.assertSafeTarget``：
仅允许 ``qa_metadata`` / ``qa_metadata_test*``；目标为正式库名 ``qa_metadata``
（dev 与 prod 同名）时必须显式加 ``--allow-prod-write``（执行前先备份）。

用法：
    cd backend && python -m scripts.collapse_analytics_menu
    cd backend && python -m scripts.collapse_analytics_menu --apply --allow-prod-write
"""

from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import getSettings
from app.models.menu_config import MenuConfig
from scripts.kpi_metric_db_guard import assertSafeTarget, maskDsn

ANALYTICS_SECTION_CODE = "section.analytics"
BIZ_CONFIG_SECTION_CODE = "section.bizConfig"
FEATURE_RULES_CODE = "item.adminFeatureRules"
FEATURE_RULES_SORT_ORDER = 365
RETIRED_ITEM_CODES: tuple[str, ...] = (
    "item.supplier360",
    "item.supplierRisk",
    "item.reports",
)


async def collapseAnalyticsMenu(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    apply: bool = True,
) -> list[str]:
    """幂等收口：返回本次变更摘要（无变更时为跳过说明）。

    ``apply=False`` 时为 dry-run：执行同样的计算但不提交（rollback）。
    """
    changes: list[str] = []
    async with session_factory() as session:
        rows = {
            row.code: row
            for row in (
                await session.execute(select(MenuConfig).with_for_update())
            )
            .scalars()
            .all()
        }

        analytics = rows.get(ANALYTICS_SECTION_CODE)
        biz = rows.get(BIZ_CONFIG_SECTION_CODE)
        feature = rows.get(FEATURE_RULES_CODE)

        featureBlocked = False
        if feature is None:
            changes.append(f"{FEATURE_RULES_CODE}: 不存在，跳过")
        elif analytics is None:
            changes.append(f"{FEATURE_RULES_CODE}: {ANALYTICS_SECTION_CODE} 不存在（新装库），跳过")
        elif feature.parent_id != analytics.id:
            changes.append(f"{FEATURE_RULES_CODE}: 已不在 {ANALYTICS_SECTION_CODE} 下，跳过")
        elif biz is None:
            featureBlocked = True
            changes.append(
                f"{FEATURE_RULES_CODE}: 目标分区 {BIZ_CONFIG_SECTION_CODE} 缺失，跳过改挂"
            )
        else:
            feature.parent_id = biz.id
            feature.sort_order = FEATURE_RULES_SORT_ORDER
            changes.append(
                f"{FEATURE_RULES_CODE}: parent {ANALYTICS_SECTION_CODE} -> "
                f"{BIZ_CONFIG_SECTION_CODE}, sort_order -> {FEATURE_RULES_SORT_ORDER}"
            )

        if analytics is None:
            changes.append(f"{ANALYTICS_SECTION_CODE}: 不存在（新装库，跳过）")
        elif featureBlocked:
            changes.append(
                f"{ANALYTICS_SECTION_CODE}: 保持当前 visible（{FEATURE_RULES_CODE} 改挂失败，避免入口丢失）"
            )
        elif analytics.visible:
            analytics.visible = False
            changes.append(f"{ANALYTICS_SECTION_CODE}: visible True -> False")
        else:
            changes.append(f"{ANALYTICS_SECTION_CODE}: 已隐藏，跳过")

        for code in RETIRED_ITEM_CODES:
            row = rows.get(code)
            if row is None:
                changes.append(f"{code}: 不存在，跳过")
            elif row.visible:
                row.visible = False
                changes.append(f"{code}: visible True -> False")
            else:
                changes.append(f"{code}: 已隐藏，跳过")

        if apply:
            await session.commit()
        else:
            await session.rollback()
    return changes


def _parseArgs(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="收口存量库「智能分析」菜单（默认 dry-run，加 --apply 才写库）"
    )
    parser.add_argument("--apply", action="store_true", help="实际写库；缺省为 dry-run")
    parser.add_argument(
        "--allow-prod-write",
        action="store_true",
        help="目标是正式库名 qa_metadata（dev/prod 同名）时必须显式确认（先备份）",
    )
    return parser.parse_args(argv)


async def main() -> None:
    """CLI 入口：独立引擎跑收口，跑完释放连接池。"""
    args = _parseArgs()
    settings = getSettings()
    url = settings.databaseUrl
    dbName = assertSafeTarget(url, allowProdWrite=args.allow_prod_write)
    mode = "apply" if args.apply else "dry-run"
    print(f"collapse_analytics_menu: targetDb={dbName} dsn={maskDsn(url)} mode={mode}")

    engine = create_async_engine(url, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        changes = await collapseAnalyticsMenu(factory, apply=args.apply)
        for line in changes:
            print(f"collapse_analytics_menu: {line}")
        if not args.apply:
            print("collapse_analytics_menu: dry-run 未写库；确认目标后加 --apply 落库")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
