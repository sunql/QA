"""默认首页端点（批 6 T4 / T5 收藏 / T6 常用智能体卡）。

鉴权：登录即可（非 admin-only —— 这是每个人的工作台）。
"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser
from app.domain.home_schemas import (
    HomeCopilotCards,
    HomeFavorites,
    HomeFavoritesUpdate,
    HomeOverview,
)
from app.infrastructure.database import getDb, getSessionFactory
from app.models.rbac import ADMIN_ROLE_CODE
from app.services.home_copilot_cards_service import collectDeliveryTrackingCard
from app.services.home_dashboard_aggregate import clearHomeDashboardCacheForUser
from app.services.home_dashboard_service import collectHomeOverview
from app.services.home_favorites_service import (
    collectFavoriteCodes,
    replaceFavorites,
)
from app.services.menu_visibility import resolveVisibleMenuCodes

router = APIRouter(prefix="/home", tags=["home"])


@router.get("/overview", response_model=HomeOverview)
async def readHomeOverview(
    _user: CurrentUser = Depends(getCurrentUser),
) -> HomeOverview:
    """首页汇总（六块：问候 / 指标 / 待办 / 近期提问 / 本体资产 / 收藏）。

    事务契约：只读快照的 ``SET TRANSACTION ... READ ONLY`` 必须是**会话首句**
    ⇒ service 内部**新建** session factory 会话，**不**复用 ``Depends(getDb)``
    的请求级会话（后者已开隐式事务 ⇒ 快照失效）。

    降级：待办块单独失败时降级为「不可用」（``approvals.available=false``），
    其余五块照常返回；整页失败 ⇒ 5xx（前端整页错误态，设计稿 §5）。
    """
    overview = await collectHomeOverview(getSessionFactory(), user=_user)
    return HomeOverview.model_validate(overview)


@router.get("/favorites", response_model=HomeFavorites)
async def readHomeFavorites(
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> HomeFavorites:
    """我的收藏菜单码（存量为空 ⇒ 默认组 ∩ 该用户可见的菜单）。"""
    codes = await collectFavoriteCodes(session, user=_user)
    return HomeFavorites(codes=codes)


@router.put("/favorites", response_model=HomeFavorites)
async def writeHomeFavorites(
    payload: HomeFavoritesUpdate,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> HomeFavorites:
    """全量覆盖我的收藏（幂等；不可见 / 不存在的菜单码忽略并记 warning）。

    ⚠️ 写入后清空**该用户**的首页缓存（30s TTL）⇒ 收藏变更立即反映到
    ``/home/overview`` 的收藏块，而不是等 TTL 自然过期。按用户精确清理
    （``clearHomeDashboardCacheForUser``）避免误伤其他用户的条目。
    """
    visibleCodes = await resolveVisibleMenuCodes(session, user=_user)
    codes = await replaceFavorites(
        session, userId=_user.userId, codes=payload.codes, visibleCodes=visibleCodes
    )
    clearHomeDashboardCacheForUser(_user)
    return HomeFavorites(codes=codes)


@router.get("/copilot-cards", response_model=HomeCopilotCards)
async def readHomeCopilotCards(
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> HomeCopilotCards:
    """常用智能体卡（到货跟踪；非 admin 按采购员工号过滤，admin 全量）。

    降级：数据源不可用 ⇒ 该卡 ``error`` 非空（前端只降级此卡），不影响其余
    首页块（设计稿 §5）。
    """
    card = await collectDeliveryTrackingCard(
        session,
        userId=_user.userId,
        isAdmin=ADMIN_ROLE_CODE in (_user.roles or ()),
    )
    return HomeCopilotCards(cards=[card])
