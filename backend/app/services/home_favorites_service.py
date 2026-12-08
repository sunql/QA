"""用户菜单收藏 service（批 6 T5）。

收藏项 = ``menu_config.code``（叶子菜单码，如 ``item.chat``）。

**可见性口径**：写入前由调用方传入 ``visibleCodes``（该用户**实际可见**的
菜单码集合，落点见 ``app.services.menu_visibility.resolveVisibleMenuCodes``）
⇒ 不可见 / 不存在的码被**静默忽略**并记 warning（**不** 400 打断前端：
侧栏 ☆ 交互可能带着已下架的菜单码回来）。

**默认组回落**：用户从未收藏过（库里没有任何行）⇒ 回落默认组
``DEFAULT_FAVORITE_CODES``，且只保留其中该用户**看得见**的那些。

**显式清空（哨兵行）**：``replaceFavorites`` 收到空 payload（``codes=[]``）时
写入一条 ``MENU_CODE_CLEARED_SENTINEL`` 行 ⇒ 读路径据此返回**空列表**，
**不再**回落默认组。这样「从未设置过」与「用户显式清空」可区分，用户能真正
拥有空收藏列表（旧实现在写路径也套「空 ⇒ 默认组」⇒ 默认组被写回库）。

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
    "MENU_CODE_CLEARED_SENTINEL",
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

#: 显式清空哨兵码（无迁移方案：表无 FK / CHECK，``uq_user_menu_favorite``
#: 可容纳该值）。语义：
#:
#: - **写路径**：``replaceFavorites`` 收到空 payload ⇒ 删除全部后写入这一行；
#: - **读路径**：存量含该行 ⇒ 视为「用户显式清空」⇒ 返回 ``[]``（不回落默认组）；
#: - **无任何行** ⇒ 仍回落默认组（从未设置过的存量行为不变）。
#:
#: 该值不是真实菜单码 ⇒ 用户无法通过 PUT 主动写入（会被可见性过滤掉）。
MENU_CODE_CLEARED_SENTINEL = "__cleared__"


def _filterVisible(source: Sequence[str], visibleCodes: set[str]) -> list[str]:
    """按可见集合过滤（保序、去重）。"""
    seen: set[str] = set()
    result: list[str] = []
    for code in source:
        if code in visibleCodes and code not in seen:
            seen.add(code)
            result.append(code)
    return result


def resolveEffectiveFavorites(
    stored: Sequence[str],
    visibleCodes: set[str],
) -> list[str]:
    """**读路径**：存量 → 生效收藏列表（保序、去重、可见性过滤）。

    - ``stored`` 含哨兵 ``MENU_CODE_CLEARED_SENTINEL`` ⇒ 用户**显式清空**
      ⇒ ``[]``（**不再**回落默认组）；
    - ``stored`` 为空（一点存量都没有）⇒ 用默认组回落（用户还没收藏过）；
    - ``stored`` 非空 ⇒ **不**与默认组合并（用户显式取消过某项就不该又出现）；
    - 不可见 / 不存在的码被过滤掉（防越权收藏）。

    ⚠️ **读 / 写路径已拆开**：写路径（``replaceFavorites``）不再走
    「空 ⇒ 默认组」，空 payload 落哨兵行；本函数只负责读路径语义。
    """
    if MENU_CODE_CLEARED_SENTINEL in stored:
        return []
    source = list(stored) if stored else list(DEFAULT_FAVORITE_CODES)
    return _filterVisible(source, visibleCodes)


async def _loadStoredCodes(
    session: sa.AsyncSession,
    *,
    userId: str,
) -> list[str]:
    """原始存量行（**含哨兵**；仅供本模块内部判定用，不对外暴露）。"""
    rows = (
        await session.execute(
            select(UserMenuFavorite.menu_code)
            .where(UserMenuFavorite.user_id == userId)
            .order_by(UserMenuFavorite.id)
        )
    ).all()
    return [row.menu_code for row in rows]


async def listFavoriteCodes(
    session: sa.AsyncSession,
    *,
    userId: str,
) -> list[str]:
    """该用户已存的收藏码（按创建顺序）；读到哨兵 ⇒ 显式清空 ⇒ ``[]``。"""
    stored = await _loadStoredCodes(session, userId=userId)
    if MENU_CODE_CLEARED_SENTINEL in stored:
        return []
    return stored


async def replaceFavorites(
    session: sa.AsyncSession,
    *,
    userId: str,
    codes: Sequence[str],
    visibleCodes: set[str],
) -> list[str]:
    """全量覆盖收藏（幂等）；不可见码忽略并记 warning。

    ⚠️ **空 payload 的语义**（批 6 T4+T5 复审 IMPORTANT-3 修复）：
    ``codes`` 为空（``[]``）⇒ 用户**显式清空**收藏。旧实现把读路径的
    「空 ⇒ 默认组」也套在写路径上 ⇒ 默认组被写回库、用户永远清不掉最后一个
    收藏。现在空 payload 只写一条哨兵行 ``MENU_CODE_CLEARED_SENTINEL``
    ⇒ 读路径返回空列表（见 ``resolveEffectiveFavorites``）。

    ⚠️ 非空但**全部**不可见 / 不存在 ⇒ 不写哨兵（库里无行 ⇒ 读路径仍按
    「从未设置过」回落默认组，保持旧行为）；返回值与 GET 同口径。
    """
    codesList = list(codes)
    if not codesList:
        await session.execute(
            delete(UserMenuFavorite).where(UserMenuFavorite.user_id == userId)
        )
        session.add(
            UserMenuFavorite(user_id=userId, menu_code=MENU_CODE_CLEARED_SENTINEL)
        )
        await session.commit()
        return []

    accepted = _filterVisible(codesList, visibleCodes)
    rejected = sorted({code for code in codesList if code not in set(accepted)})
    if rejected:
        logger.warning("收藏写入忽略不可见菜单码 user=%s codes=%s", userId, rejected)
    await session.execute(
        delete(UserMenuFavorite).where(UserMenuFavorite.user_id == userId)
    )
    for code in accepted:
        session.add(UserMenuFavorite(user_id=userId, menu_code=code))
    await session.commit()
    return accepted or resolveEffectiveFavorites([], visibleCodes)


async def collectFavoriteCodes(
    session: sa.AsyncSession,
    *,
    user: CurrentUser,
) -> list[str]:
    """该用户当前**生效**的收藏码（存量 → 默认组/哨兵判定，再按可见性过滤）。

    首页汇总块与 ``GET /home/favorites`` 共用此函数 ⇒ 两处口径一致。
    这里读**原始存量**（含哨兵）再交给 ``resolveEffectiveFavorites`` ⇒ 才能
    区分「显式清空」（哨兵）与「从未设置过」（无行）。
    """
    visibleCodes = await resolveVisibleMenuCodes(session, user=user)
    stored = await _loadStoredCodes(session, userId=user.userId)
    return resolveEffectiveFavorites(stored, visibleCodes)
