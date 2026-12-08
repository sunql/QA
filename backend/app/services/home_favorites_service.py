"""用户菜单收藏 service（批 6 T5）。

收藏项 = ``menu_config.code``（叶子菜单码，如 ``item.chat``）。

**可见性口径**：写入前由调用方传入 ``visibleCodes``（该用户**实际可见**的
菜单码集合，落点见 ``app.services.menu_visibility.resolveVisibleMenuCodes``）
⇒ 不可见 / 不存在的码被**静默忽略**并记 warning（**不** 400 打断前端：
侧栏 ☆ 交互可能带着已下架的菜单码回来）。

**默认组回落**：用户从未收藏过（存量为空）⇒ 回落默认组
``DEFAULT_FAVORITE_CODES``，且只保留其中该用户**看得见**的那些。

**幂等**：``replaceFavorites`` 是**全量覆盖**（先删后写）⇒ 重复 PUT 同一份
payload 结果一致；写入顺序 = payload 顺序（前端按 ☆ 点击顺序展示）。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING

import sqlalchemy as sa
from sqlalchemy import delete, select

from app.models.home_favorite import UserMenuFavorite
from app.services.menu_visibility import resolveVisibleMenuCodes

if TYPE_CHECKING:  # pragma: no cover —— 仅类型标注
    from app.dependencies import CurrentUser

logger = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_FAVORITE_CODES",
    "collectFavoriteCodes",
    "listFavoriteCodes",
    "replaceFavorites",
    "resolveEffectiveFavorites",
]

#: 默认收藏组（用户从未收藏过时的回落集合；**不**保证全部对该用户可见）。
DEFAULT_FAVORITE_CODES: tuple[str, ...] = (
    "item.home",
    "item.chat",
    "item.documents",
    "item.opsDashboard",
)


def resolveEffectiveFavorites(
    stored: Sequence[str],
    visibleCodes: set[str],
) -> list[str]:
    """生效收藏列表 =（存量 或 默认组）∩ 可见集合（保序、去重）。

    - ``stored`` 为空 ⇒ 用默认组回落（用户还没收藏过）；
    - ``stored`` 非空 ⇒ **不**与默认组合并（用户显式取消过某项就不该又出现）；
    - 不可见 / 不存在的码被过滤掉（防越权收藏）。
    """
    source = list(stored) if stored else list(DEFAULT_FAVORITE_CODES)
    seen: set[str] = set()
    result: list[str] = []
    for code in source:
        if code in visibleCodes and code not in seen:
            seen.add(code)
            result.append(code)
    return result


async def listFavoriteCodes(
    session: sa.AsyncSession,
    *,
    userId: str,
) -> list[str]:
    """该用户已存的收藏码（按创建顺序）。"""
    rows = (
        await session.execute(
            select(UserMenuFavorite.menu_code)
            .where(UserMenuFavorite.user_id == userId)
            .order_by(UserMenuFavorite.id)
        )
    ).all()
    return [row.menu_code for row in rows]


async def replaceFavorites(
    session: sa.AsyncSession,
    *,
    userId: str,
    codes: Sequence[str],
    visibleCodes: set[str],
) -> list[str]:
    """全量覆盖收藏（幂等）；不可见码忽略并记 warning。

    ⚠️ **空 payload 的语义**：``codes`` 为空 ⇒ 落库为空 ⇒ 下次读取按
    「存量为空 ⇒ 默认组回落」返回默认组（即**清不掉**收藏，这是设计稿
    §2.3「空 ⇒ 返回默认组」的直接推论）。此处仍把生效结果一并返回，
    让前端与 GET 保持同一口径。
    """
    accepted = resolveEffectiveFavorites(codes, visibleCodes)
    rejected = sorted({code for code in codes if code not in set(accepted)})
    if rejected:
        logger.warning("收藏写入忽略不可见菜单码 user=%s codes=%s", userId, rejected)
    await session.execute(
        delete(UserMenuFavorite).where(UserMenuFavorite.user_id == userId)
    )
    for code in accepted:
        session.add(UserMenuFavorite(user_id=userId, menu_code=code))
    await session.commit()
    return accepted


async def collectFavoriteCodes(
    session: sa.AsyncSession,
    *,
    user: CurrentUser,
) -> list[str]:
    """该用户当前**生效**的收藏码（存量 ∪ 默认组，再按可见性过滤）。

    首页汇总块与 ``GET /home/favorites`` 共用此函数 ⇒ 两处口径一致。
    """
    visibleCodes = await resolveVisibleMenuCodes(session, user=user)
    stored = await listFavoriteCodes(session, userId=user.userId)
    return resolveEffectiveFavorites(stored, visibleCodes)
