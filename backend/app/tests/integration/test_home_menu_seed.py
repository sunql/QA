"""首页菜单种子（``item.home``）登记与幂等性集成测试（批 6 T7）。

三条契约：
1. **播种存在**：跑完 ``seed_menu_config`` 后，``item.home`` 恰好 1 行，
   挂在 ``group.utility.brand`` 下（NAV-07 目标中心树：全局品牌入口，
   旧分区 ``section.aiAgent`` 由 legacyParents 投影保留）、``path=/home``、``label_key=首页``（用户在菜单管理里改的
   文案）、``icon_code=appstore``（``appstore`` 在前端 ``ICON_REGISTRY`` 里已注册，
   用未注册码 ⇒ 菜单项图标静默消失）。
2. **幂等**：连跑两次 seed 仍是 1 行（不产生重复条目）。
3. **UI 优先**：已存在的行不被 seed 回滚（灰度期运维手改的路径要保住）。

⚠️ 假绿防线：断言**行数**（不是「有就行」）；seed 一行都没插也必须红。
"""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure import database as dbModule
from app.models.menu_config import MenuConfig
from scripts.seed_menu_config import seed_menu_config

pytestmark = pytest.mark.integration

HOME_CODE = "item.home"
#: NAV-07 目标树：首页挂在 center.qa 的 group.utility.brand 下。
PARENT_CODE = "group.utility.brand"


async def _clean(pg_session: AsyncSession) -> None:
    await pg_session.execute(delete(MenuConfig).where(MenuConfig.id.is_not(None)))
    await pg_session.commit()


async def _rowsByCode(pg_session: AsyncSession, code: str) -> list[MenuConfig]:
    rows = (
        await pg_session.execute(select(MenuConfig).where(MenuConfig.code == code))
    ).scalars().all()
    return list(rows)


async def test_home_menu_item_seeded(dbSession: AsyncSession, client: object) -> None:
    """``item.home`` 恰好 1 行，字段与前端路由/图标对齐。"""
    await _clean(dbSession)
    factory = dbModule.getSessionFactory()
    await seed_menu_config(factory)

    rows = await _rowsByCode(dbSession, HOME_CODE)
    assert len(rows) == 1, f"{HOME_CODE} 应恰好 1 行，实际 {len(rows)}"
    row = rows[0]

    assert row.path == "/home"
    assert row.label_key == "首页"
    assert row.icon_code == "appstore"

    parent = await _rowsByCode(dbSession, PARENT_CODE)
    assert len(parent) == 1
    assert row.parent_id == parent[0].id


async def test_home_menu_seed_is_idempotent(
    dbSession: AsyncSession, client: object
) -> None:
    """连跑两次：第二次插入 0 行，库里仍恰好 1 行。"""
    await _clean(dbSession)
    factory = dbModule.getSessionFactory()

    await seed_menu_config(factory)
    await seed_menu_config(factory)

    assert len(await _rowsByCode(dbSession, HOME_CODE)) == 1


async def test_home_menu_seed_does_not_overwrite_ui_edited_row(
    dbSession: AsyncSession, client: object
) -> None:
    """UI 优先策略：已存在的行不被 seed 回滚。"""
    await _clean(dbSession)
    factory = dbModule.getSessionFactory()
    await seed_menu_config(factory)

    row = (await _rowsByCode(dbSession, HOME_CODE))[0]
    row.label_key = "menu.item.home.custom"
    row.path = "/home-custom"
    row.icon_code = "star"
    row.sort_order = 9999
    row.visible = False
    await dbSession.commit()

    await seed_menu_config(factory)

    refreshed = (await _rowsByCode(dbSession, HOME_CODE))[0]
    assert refreshed.label_key == "menu.item.home.custom"
    assert refreshed.path == "/home-custom"
    assert refreshed.icon_code == "star"
    assert refreshed.sort_order == 9999
    assert refreshed.visible is False
