"""默认首页（工作台）**聚合编排**（批 6 T4）。

职责：把六块统计拼成**一次请求同快照**的首页载荷，并加 30s TTL 缓存。

⚠️ **为什么独立成模块**（不是塞进 ``home_dashboard_service``）：
仓内文件体量宜 200–400 行，而 ``app/tests/unit/test_home_dashboard_service.py::
test_home_dashboard_service_is_slim_after_split`` **硬断言**该文件 ≤ 400 行
⇒ 编排层必须另起模块（与 T3 把「本体资产」拆成
``home_dashboard_assets_service`` 同一手法）。

⚠️ **依赖方向**（单向，无循环导入）：

```
home_dashboard_aggregate  →  home_dashboard_service  →  home_dashboard_assets_service
                         →  home_favorites_service  →  menu_visibility
```

``home_dashboard_service`` 侧用 PEP 562 的模块级 ``__getattr__`` **惰性**
re-export ``collectHomeOverview`` / ``clearHomeDashboardCache`` ⇒ brief 约定的
``from app.services.home_dashboard_service import collectHomeOverview`` 仍然可用，
又不会形成 import 环。

口径 SSOT：``docs/superpowers/specs/2026-12-07-home-dashboard-design.md`` §2.1
（「统计口径细则」）与 §5（「错误处理与降级」）。
"""

from __future__ import annotations

import asyncio
import copy
import logging
import time
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.rbac import ADMIN_ROLE_CODE
from app.services.document_clearance import buildClearanceFilter
from app.services.home_dashboard_service import (
    collectDocumentCount,
    collectOntologyAssets,
    collectPendingApprovals,
    collectQualityIssueCounts,
    collectRecentQuestions,
    resolveVisibleDatasourceIds,
)
from app.services.home_favorites_service import collectFavoriteCodes

if TYPE_CHECKING:
    from app.dependencies import CurrentUser

logger = logging.getLogger(__name__)

__all__ = [
    "HOME_CACHE_TTL_SECONDS",
    "PENDING_APPROVAL_LIMIT",
    "RECENT_QUESTION_LIMIT",
    "clearHomeDashboardCache",
    "clearHomeDashboardCacheForUser",
    "collectHomeOverview",
]

#: 首页缓存 TTL（秒）；只缓存**成功**响应。
HOME_CACHE_TTL_SECONDS = 30.0
#: 首页近期提问条数上限（两源合并后取前 N 条）。
RECENT_QUESTION_LIMIT = 8
#: 首页待办条数上限。
PENDING_APPROVAL_LIMIT = 5

#: 缓存项 = (过期时刻的 monotonic 秒, 载荷)。
_cache: dict[tuple[str, str, tuple[str, ...]], tuple[float, dict[str, Any]]] = {}
#: 缓存 key 的代际计数器：清用户缓存时自增 ⇒ 在途聚合的旧结果不写回。
_cacheGenerations: dict[tuple[str, str, tuple[str, ...]], int] = {}
_cacheLock: asyncio.Lock | None = None
_cacheLockLoop: asyncio.AbstractEventLoop | None = None


def _getCacheLock() -> asyncio.Lock:
    """返回当前事件循环的锁（模块级锁不能跨 loop 复用：asyncio 原语会绑定 loop）。

    与 ``ops_dashboard_service._getCacheLock`` 同款：pytest-asyncio 每个用例
    一个新 loop ⇒ 沿用旧 loop 的锁会抛 ``RuntimeError``。
    """
    global _cacheLock, _cacheLockLoop
    loop = asyncio.get_running_loop()
    if _cacheLock is None or _cacheLockLoop is not loop:
        _cacheLock = asyncio.Lock()
        _cacheLockLoop = loop
    return _cacheLock


def clearHomeDashboardCache() -> None:
    """清空**全部**首页缓存（测试 / 全局配置变更用）。

    ⚠️ 生产路径（收藏 PUT）**不要**用这个全量版：那会把所有用户的条目都清掉
    （无谓击穿）。按用户精确清理见 ``clearHomeDashboardCacheForUser``。
    """
    _cache.clear()
    _cacheGenerations.clear()


def clearHomeDashboardCacheForUser(user: CurrentUser) -> None:
    """清掉某用户（**含其全部角色指纹**）的首页缓存，并推进代际。

    ⚠️ **多 key**：``_cacheKey`` 含角色指纹 ⇒ 角色变化会产生多个条目 ⇒ 按
    ``(tenantId, userId)`` 前缀一次清全，不能只清当前角色的那一个。

    ⚠️ **代际防「写回旧数据」**：在途聚合可能已经读完库、尚未写回缓存 ⇒ 单靠
    删除会让旧快照在清除后被写回。这里对每个**已登记**的 key 自增代际，写回前
    比对（见 ``collectHomeOverview``）⇒ 失配则丢弃在途结果。
    """
    prefix = (user.tenantId, user.userId)
    for key in tuple(_cacheGenerations):
        if key[:2] == prefix:
            _cacheGenerations[key] += 1
    for key in tuple(_cache):
        if key[:2] == prefix:
            del _cache[key]


def _cacheKey(user: CurrentUser) -> tuple[str, str, tuple[str, ...]]:
    """缓存 key = (tenantId, userId, 角色指纹)。

    ⚠️ **必须含用户维度**：不同用户可见数据源不同 ⇒ 本体资产 / 文档数 / 待办
    统计都不同 ⇒ 混用会串号（把 A 的可见范围统计给 B 看）。

    ⚠️ **指纹只覆盖角色**：密级（L3 ACL / ``restricted_access``）不在指纹内 ⇒
    用户密级变更后**最多 30s** 才反映到首页（TTL 窗口内可接受，见任务报告顾虑）。
    """
    return (user.tenantId, user.userId, tuple(sorted(user.roles or ())))


async def collectHomeOverview(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    user: CurrentUser,
) -> dict[str, Any]:
    """首页六块聚合（30s TTL 缓存 + ``asyncio.Lock`` 防击穿）。

    只缓存**成功**响应：聚合抛错时不落缓存（下次请求重试）。

    ⚠️ 事务契约：``SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY``
    必须是**会话首句** ⇒ 这里**新建**会话（``session_factory``），**不能**复用
    ``Depends(getDb)`` 的请求级会话（后者已开隐式事务 ⇒ SET 报错 / 快照失效）。
    """
    key = _cacheKey(user)
    # 登记代际（即使当前无条目）：否则在途聚合期间发生清空时无从自增。
    generation = _cacheGenerations.setdefault(key, 0)
    cached = _cache.get(key)
    if cached is not None and cached[0] > time.monotonic():
        return copy.deepcopy(cached[1])
    async with _getCacheLock():
        cached = _cache.get(key)
        if cached is not None and cached[0] > time.monotonic():
            return copy.deepcopy(cached[1])
        async with session_factory() as session:
            overview = await _collectHomeOverviewUncached(session, user=user)
        # 代际失配 ⇒ 聚合期间该用户缓存被清过（PUT 收藏等）⇒ 不写回旧快照。
        if _cacheGenerations.get(key, 0) != generation:
            return overview
        _cache[key] = (
            time.monotonic() + HOME_CACHE_TTL_SECONDS,
            copy.deepcopy(overview),
        )
        return overview


async def _collectHomeOverviewUncached(
    session: AsyncSession,
    *,
    user: CurrentUser,
) -> dict[str, Any]:
    """**一次请求同快照**聚合六块（调用方负责会话生命周期）。

    六块共用同一个 ``REPEATABLE READ READ ONLY`` 事务 ⇒ 同一瞬间的库状态 ⇒
    跨块数字互相自洽（例如「本体合计」与「各数据源行」不会跨时刻）。

    ⚠️ ``SET TRANSACTION`` 必须是**本会话的第一条语句** ⇒ 放在所有查询之前。
    """
    try:
        await session.execute(
            text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        )
        clearanceLevels = await buildClearanceFilter(session, user)
        datasourceIds = await resolveVisibleDatasourceIds(
            session,
            roleCodes=user.roles or (),
            isAdmin=ADMIN_ROLE_CODE in (user.roles or ()),
        )
        assets = await collectOntologyAssets(session, datasourceIds=datasourceIds)
        documentCount = await collectDocumentCount(
            session, clearanceLevels=clearanceLevels
        )
        quality = await collectQualityIssueCounts(session)
        approvals = await _collectApprovalsSafely(session, user=user)
        recent = await collectRecentQuestions(
            session, userId=user.userId, limit=RECENT_QUESTION_LIMIT
        )
        favorites = await _collectFavoritesSafely(session, user=user)
        displayName = await _resolveDisplayName(session, user=user)
    finally:
        # 只读事务：显式回滚，绝不留下悬挂事务占住连接 / 锁。
        await session.rollback()
    return _assembleHomeOverview(
        user=user,
        displayName=displayName,
        datasourceIds=datasourceIds,
        documentCount=documentCount,
        quality=quality,
        approvals=approvals,
        recent=recent,
        assets=assets,
        favorites=favorites,
    )


async def _collectApprovalsSafely(
    session: AsyncSession,
    *,
    user: CurrentUser,
) -> dict[str, Any]:
    """待办块（**降级**：失败不拖垮整页）。

    ``collectPendingApprovals`` 已处理「未实名 ⇒ 不展示待办」（``available=False``）；
    这里再兜一层**任何**异常 ⇒ 同样降级（空列表 + ``available=False``）。

    ⚠️ 为什么单独兜底：设计稿 §5「overview 端点失败 ⇒ 整页错误态」，但
    **单块**失败不应把整页打成 500 —— 待办是唯一一块**跨用户读**（依赖审批
    服务的 holder 匹配）⇒ 最可能单独出错 ⇒ 降级 + warning，其余五块照常返回。

    ⚠️ **必须包 savepoint**（``begin_nested``）：DB 级异常（``DBAPIError``）会让
    PG 把**整个 REPEATABLE READ 事务**置为 aborted ⇒ 即使这里 catch 掉，后续
    块在同 session 上执行仍会抛 ``InFailedSqlTransactionError`` ⇒ 整页 500。
    SAVEPOINT 只回滚本块（READ ONLY 事务内允许）⇒ 外层事务仍可用。
    """
    try:
        async with session.begin_nested():
            return await collectPendingApprovals(
                session,
                actor=user.userId,
                roles=user.roles or (),
                isRealIdentity=user.isRealIdentity,
                limit=PENDING_APPROVAL_LIMIT,
            )
    except Exception:
        logger.warning(
            "首页待办块聚合失败，降级为「不可用」（用户=%s）",
            user.userId,
            exc_info=True,
        )
        return {"items": [], "total": 0, "available": False}


async def _collectFavoritesSafely(
    session: AsyncSession,
    *,
    user: CurrentUser,
) -> list[str]:
    """收藏块（**降级**：失败不拖垮整页）。

    批 6 T5 起收藏块读**真实**收藏表（``user_menu_favorite``），不再返回占位
    空列表。可见性口径与 ``GET /api/v1/menu-config`` 共用
    ``app.services.menu_visibility.resolveVisibleMenuCodes``。

    ⚠️ 收藏块失败（菜单表不可读 / 授权查询异常）⇒ 降级为**空列表**，
    其余五块照常返回（与待办块同一降级策略）。

    ⚠️ **控制器裁决（批 6 T4+T5 复审 IMPORTANT-2）**：保留收藏块降级 ——
    首页显示「收藏为空」远好于整页 500。设计稿 §5 的降级表已由控制者同步
    更新（本批**不改** ``docs/``）。

    ⚠️ 与待办块同款：用 ``begin_nested`` SAVEPOINT 隔离 DB 级异常，避免
    aborted 事务污染后续块（见 ``_collectApprovalsSafely`` 的说明）。
    """
    try:
        async with session.begin_nested():
            return await collectFavoriteCodes(session, user=user)
    except Exception:
        logger.warning(
            "首页收藏块聚合失败，降级为空列表（用户=%s）", user.userId, exc_info=True
        )
        return []


async def _resolveDisplayName(session: AsyncSession, *, user: CurrentUser) -> str:
    """显示名（``users.display_name``）；查不到 ⇒ 回落到 ``userId``。

    ⚠️ stub / 匿名身份在 ``users`` 表里**没有行** ⇒ 必须回落，不能让首页 500。
    """
    from app.models.rbac import User

    row = (
        await session.execute(
            select(User.display_name).where(User.username == user.userId)
        )
    ).scalar_one_or_none()
    name = (row or "").strip()
    return name or user.userId


def _todayIso() -> str:
    """当天日期（``YYYY-MM-DD``，服务器本地时区）。"""
    return datetime.now().astimezone().date().isoformat()


def _assembleHomeOverview(
    *,
    user: CurrentUser,
    displayName: str,
    datasourceIds: Sequence[int],
    documentCount: int,
    quality: Mapping[str, Any],
    approvals: Mapping[str, Any],
    recent: Sequence[Mapping[str, Any]],
    assets: Mapping[str, Any],
    favorites: Sequence[str],
) -> dict[str, Any]:
    """拼装首页六块（dict；端点层再用 ``HomeOverview`` 校验）。

    ⚠️ **本体资产三档不可相加**（见 ``home_dashboard_assets_service`` docstring）：
    ``metrics.ontologyAssetTotal`` 取 **``totals.classCount``**（全局口径），
    **不是**「未归属 + 各数据源之和」。
    """
    totals = assets.get("totals", {})
    return {
        "greeting": {
            "displayName": displayName,
            "roleCodes": list(user.roles or ()),
            "date": _todayIso(),
        },
        "metrics": {
            "documentCount": int(documentCount),
            "pendingApprovalCount": int(approvals.get("total", 0)),
            "qualityIssueCount": int(quality.get("total", 0)),
            "dqViolationCount": int(quality.get("dqViolationCount", 0)),
            "workbookIssueCount": int(quality.get("workbookIssueCount", 0)),
            "ontologyAssetTotal": int(totals.get("classCount", 0)),
            "datasourceCount": len(datasourceIds),
        },
        "approvals": {
            "items": [dict(item) for item in approvals.get("items", [])],
            "total": int(approvals.get("total", 0)),
            "available": bool(approvals.get("available", False)),
        },
        "recentQuestions": [dict(item) for item in recent],
        "ontologyAssets": {
            "datasourceCount": len(datasourceIds),
            "rows": [dict(row) for row in assets.get("rows", [])],
            "unbound": dict(assets.get("unbound", {})),
            "totals": dict(totals),
        },
        "favorites": list(favorites),
    }
