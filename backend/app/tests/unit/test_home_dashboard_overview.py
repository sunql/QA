"""批 6 T4：首页编排层（缓存 key / 缓存命中 / 失败不落缓存 / 待办降级）单测。

⚠️ 本仓 unit/ 作用域**统一走真实 PostgreSQL**（``app/tests/unit/conftest.py``），
本文件只测纯逻辑（缓存 + 降级），仍会经过该夹具链（TRUNCATE + seed）。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.exc import DBAPIError

from app.dependencies import CurrentUser
from app.services import home_dashboard_aggregate as service


class _FakeNested:
    """假 savepoint 上下文（异常原样向上抛，由调用方 catch）。"""

    def __init__(self, session: _FakeSession) -> None:
        self._session = session

    async def __aenter__(self) -> _FakeSession:
        return self._session

    async def __aexit__(self, *excInfo: Any) -> bool:
        return False


class _FakeSession:
    """假会话（支持 async context manager + ``begin_nested`` savepoint）。"""

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *excInfo: Any) -> bool:
        return False

    def begin_nested(self) -> _FakeNested:
        return _FakeNested(self)


def _dbApiError(message: str) -> DBAPIError:
    """构造真实 ``DBAPIError``（测 DB 级异常，而非纯 Python 异常）。"""
    return DBAPIError("SELECT 1", {}, Exception(message))


def _fakeFactory() -> _FakeSession:
    return _FakeSession()


def _user(userId: str, roles: tuple[str, ...] = ("user",)) -> CurrentUser:
    return CurrentUser(userId=userId, tenantId="default", roles=roles)


# ---------------------------------------------------------------------------
# 模块拆分后的契约（brief 约定的导入路径必须仍可用）
# ---------------------------------------------------------------------------


def test_collect_home_overview_reexport_keeps_brief_import_path() -> None:
    """brief 约定的 ``home_dashboard_service.collectHomeOverview`` 必须仍可用。

    ⚠️ 实现是 PEP 562 的**惰性** re-export（避免与聚合模块循环导入）⇒ 这里
    顺带锁住「惰性路径不炸」这条契约。
    """
    from app.services.home_dashboard_aggregate import (
        collectHomeOverview as fromAggregateModule,
    )
    from app.services.home_dashboard_service import collectHomeOverview

    assert collectHomeOverview is fromAggregateModule


# ---------------------------------------------------------------------------
# 缓存 key
# ---------------------------------------------------------------------------


def test_cacheKey_separates_different_users() -> None:
    """不同用户 ⇒ 不同缓存条目（可见数据源不同 ⇒ 统计不同）。"""
    assert service._cacheKey(_user("alice")) != service._cacheKey(_user("bob"))


def test_cacheKey_separates_different_role_sets() -> None:
    """同一用户、角色不同 ⇒ 不同条目（角色决定可见数据源）。"""
    assert service._cacheKey(_user("alice", ("user",))) != service._cacheKey(
        _user("alice", ("admin",))
    )


def test_cacheKey_ignores_role_order() -> None:
    """角色顺序无关 ⇒ 指纹是**集合**语义（否则同一用户会算出两个条目）。"""
    assert service._cacheKey(_user("alice", ("a", "b"))) == service._cacheKey(
        _user("alice", ("b", "a"))
    )


# ---------------------------------------------------------------------------
# 缓存命中 / 失败不落缓存
# ---------------------------------------------------------------------------


async def test_collectHomeOverview_caches_successful_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """成功响应落缓存 ⇒ 第二次调用不再触发聚合。"""
    calls: list[str] = []

    async def _fakeUncached(session: Any, *, user: CurrentUser) -> dict[str, Any]:
        calls.append(user.userId)
        return {"greeting": {"displayName": user.userId, "roleCodes": [], "date": "2026-12-08"}}

    monkeypatch.setattr(service, "_collectHomeOverviewUncached", _fakeUncached)
    service.clearHomeDashboardCache()

    first = await service.collectHomeOverview(_fakeFactory, user=_user("alice"))
    second = await service.collectHomeOverview(_fakeFactory, user=_user("alice"))

    assert calls == ["alice"]
    assert first == second


async def test_collectHomeOverview_does_not_cache_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """聚合抛错 ⇒ **不**落缓存（下次请求重试，而不是 30s 内一直失败）。"""
    calls: list[str] = []

    async def _boom(session: Any, *, user: CurrentUser) -> dict[str, Any]:
        raise RuntimeError("聚合失败")

    async def _fakeUncached(session: Any, *, user: CurrentUser) -> dict[str, Any]:
        calls.append(user.userId)
        return {"greeting": {"displayName": user.userId, "roleCodes": [], "date": "2026-12-08"}}

    monkeypatch.setattr(service, "_collectHomeOverviewUncached", _boom)
    service.clearHomeDashboardCache()

    with pytest.raises(RuntimeError):
        await service.collectHomeOverview(_fakeFactory, user=_user("bob"))
    assert service._cache == {}

    monkeypatch.setattr(service, "_collectHomeOverviewUncached", _fakeUncached)
    await service.collectHomeOverview(_fakeFactory, user=_user("bob"))
    assert calls == ["bob"]


async def test_collectHomeOverview_serves_different_users_separately(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """不同用户不共享缓存条目（否则会把 A 的统计给 B 看）。"""
    calls: list[str] = []

    async def _fakeUncached(session: Any, *, user: CurrentUser) -> dict[str, Any]:
        calls.append(user.userId)
        return {"greeting": {"displayName": user.userId, "roleCodes": [], "date": "2026-12-08"}}

    monkeypatch.setattr(service, "_collectHomeOverviewUncached", _fakeUncached)
    service.clearHomeDashboardCache()

    await service.collectHomeOverview(_fakeFactory, user=_user("alice"))
    await service.collectHomeOverview(_fakeFactory, user=_user("bob"))

    assert calls == ["alice", "bob"]


# ---------------------------------------------------------------------------
# 待办块降级
# ---------------------------------------------------------------------------


async def test_approvalsBlock_degrades_on_dbapi_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """待办块抛**DB 级**异常 ⇒ 降级为「不可用」，不向上抛。

    ⚠️ 必须用 ``DBAPIError``（不是 ``RuntimeError``）：只有前者会让 PG 把事务
    置为 aborted ⇒ 才能验证 savepoint 隔离真的生效。
    """

    async def _boom(*args: Any, **kwargs: Any) -> dict[str, Any]:
        raise _dbApiError("审批服务不可用")

    monkeypatch.setattr(service, "collectPendingApprovals", _boom)

    result = await service._collectApprovalsSafely(
        _FakeSession(), user=_user("alice")
    )
    assert result == {"items": [], "total": 0, "available": False}


async def test_approvalsBlock_passes_through_normal_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """正常路径原样透传（不被降级逻辑吞掉）。"""
    payload = {"items": [{"id": 1}], "total": 1, "available": True}

    async def _fake(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return payload

    monkeypatch.setattr(service, "collectPendingApprovals", _fake)

    result = await service._collectApprovalsSafely(
        _FakeSession(), user=_user("alice")
    )
    assert result == payload


# ---------------------------------------------------------------------------
# 收藏块降级
# ---------------------------------------------------------------------------


async def test_favoritesBlock_degrades_on_dbapi_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """收藏块抛 DB 级异常 ⇒ 降级为空列表，不向上抛。"""

    async def _boom(*args: Any, **kwargs: Any) -> list[str]:
        raise _dbApiError("菜单表不可读")

    monkeypatch.setattr(service, "collectFavoriteCodes", _boom)

    result = await service._collectFavoritesSafely(_FakeSession(), user=_user("alice"))
    assert result == []


async def test_favoritesBlock_passes_through_normal_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """正常路径原样透传。"""

    async def _fake(*args: Any, **kwargs: Any) -> list[str]:
        return ["item.chat"]

    monkeypatch.setattr(service, "collectFavoriteCodes", _fake)

    result = await service._collectFavoritesSafely(_FakeSession(), user=_user("alice"))
    assert result == ["item.chat"]


# ---------------------------------------------------------------------------
# 按用户精确清缓存 + 代际（防在途聚合写回旧数据）
# ---------------------------------------------------------------------------


async def test_clear_cache_for_user_only_clears_that_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按用户清缓存不误伤其他用户（含该用户全部角色指纹）。"""

    async def _fakeUncached(session: Any, *, user: CurrentUser) -> dict[str, Any]:
        return {"greeting": {"displayName": user.userId, "roleCodes": [], "date": "2026-12-08"}}

    monkeypatch.setattr(service, "_collectHomeOverviewUncached", _fakeUncached)
    service.clearHomeDashboardCache()

    await service.collectHomeOverview(_fakeFactory, user=_user("alice", ("user",)))
    await service.collectHomeOverview(_fakeFactory, user=_user("alice", ("admin",)))
    await service.collectHomeOverview(_fakeFactory, user=_user("bob"))

    service.clearHomeDashboardCacheForUser(_user("alice", ("user",)))

    assert service._cacheKey(_user("alice", ("user",))) not in service._cache
    assert service._cacheKey(_user("alice", ("admin",))) not in service._cache
    assert service._cacheKey(_user("bob")) in service._cache


async def test_clear_cache_for_user_discards_in_flight_stale_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """聚合途中清空该用户缓存 ⇒ 在途的旧结果**不**写回（代际失配）。"""

    async def _clearDuringCollect(session: Any, *, user: CurrentUser) -> dict[str, Any]:
        service.clearHomeDashboardCacheForUser(user)  # 模拟 PUT 收藏并发清缓存
        return {"greeting": {"displayName": user.userId, "roleCodes": [], "date": "2026-12-08"}}

    monkeypatch.setattr(service, "_collectHomeOverviewUncached", _clearDuringCollect)
    service.clearHomeDashboardCache()

    await service.collectHomeOverview(_fakeFactory, user=_user("alice"))

    assert service._cacheKey(_user("alice")) not in service._cache
