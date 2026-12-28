"""seed_ai_applications_menu — 显式播种 AI 应用管理菜单（灰度期手动执行）。

NAV-07：目标父级改为中心分组 ``group.app.design``（缺父级明确失败）；
默认关闭（不并入默认 seed，由 ``ENABLE_AI_APPLICATIONS`` 灰度）；
UI 优先：重复执行不覆盖管理员编辑。

⚠️ 刻意**不**并入 ``seed_menu_config.ITEMS``：AI 应用管理与路由由
``ENABLE_AI_APPLICATIONS`` 开关（默认关）控制；默认 seed 是「新装库即有」，
提前放进去会让未启用功能的入口出现在菜单里。需要时由运维显式执行本脚本。

与既有 seed 同款 UI 优先策略：只在行不存在时 INSERT；已存在时不覆盖
label_key / icon_code / path / visible / sort_order / parent_id。

用法：
    cd backend && python -m scripts.seed_ai_applications_menu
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

GROUP_CODE = "group.app.design"
SECTION_CODE = GROUP_CODE  # 兼容旧名（NAV-07：目标改为中心分组）

ITEMS: list[dict[str, Any]] = [
    {
        "code": "item.aiApplications",
        "label_key": "AI 应用管理",
        "icon_code": "cluster",
        "sort_order": 385,
        "path": "/admin/ai-applications",
    },
]


async def seed_ai_applications_menu(
    session_factory: async_sessionmaker[AsyncSession],
) -> int:
    """幂等插入 AI 应用管理菜单项；返回本次实际插入行数。"""
    async with session_factory() as session:
        parentId = (
            await session.execute(
                select(MenuConfig.id).where(MenuConfig.code == GROUP_CODE)
            )
        ).scalar_one_or_none()
        if parentId is None:
            raise RuntimeError(
                f"父分组 {GROUP_CODE} 不存在：请先执行 seed_menu_config（或完成 NAV-07 迁移），再执行本脚本"
            )

        inserted = 0
        for item in ITEMS:
            stmt = (
                pg_insert(MenuConfig)
                .values(
                    code=item["code"],
                    parent_id=parentId,
                    label_key=item["label_key"],
                    icon_code=item["icon_code"],
                    sort_order=item["sort_order"],
                    path=item["path"],
                    visible=True,
                )
                .on_conflict_do_nothing(index_elements=["code"])
                .returning(MenuConfig.id)
            )
            result = await session.execute(stmt)
            inserted += len(result.all())

        await session.commit()
    return inserted


async def main() -> None:
    settings = getSettings()
    engine = create_async_engine(settings.databaseUrl, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        n = await seed_ai_applications_menu(factory)
        print(f"seed_ai_applications_menu: {n} rows inserted")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
