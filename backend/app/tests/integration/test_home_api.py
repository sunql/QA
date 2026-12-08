"""批 6 T4：首页 API 集成测试（真实 PostgreSQL + 完整 API 链路）。

覆盖：
- 路由已注册（匿名访问 **不是 404**）且受 auth 闸约束（real 模式 ⇒ 403）；
- 登录后返回六块聚合，字段形状与 camelCase 输出名固定；
- **待办块降级**：待办聚合抛异常时首页仍 200（``approvals.available=false``），
  其余五块照常；
- 30s 缓存：第二次同用户请求**不再打库**（缓存命中）。
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.services.home_dashboard_service import clearHomeDashboardCache

pytestmark = pytest.mark.integration

#: 一定不存在的表 ⇒ 执行即抛 ``ProgrammingError``（DBAPIError 子类）并把当前
#: PG 事务置为 aborted（这正是 savepoint 要隔离的场景）。
_INVALID_SQL = "SELECT * FROM __home_dashboard_no_such_table__"

#: stub 头（测试环境默认 AUTH_MODE=stub ⇒ stub 头可解析身份）。
USER = {"X-User-Id": "home-user", "X-User-Roles": "user"}


@pytest.fixture(autouse=True)
def _clearHomeDashboardCache() -> None:
    """30s 缓存跨用例共享 ⇒ 每个用例前后清零，避免读到别的用例的旧快照。"""
    clearHomeDashboardCache()
    yield
    clearHomeDashboardCache()


@pytest.fixture()
def _realAuthMode(monkeypatch: pytest.MonkeyPatch) -> None:
    """把鉴权切到 **real** 模式（无 Bearer ⇒ 403）。

    ⚠️ 测试环境默认 ``AUTH_MODE=stub``，此时**匿名会被解析成 admin**
    （``DEFAULT_STUB_ROLES``）⇒ 匿名请求根本不会被拒 ⇒ 断言不了「auth 闸」。
    故此用例显式切 real 模式：``getCurrentUser`` 抛 ``PermissionDeniedError``
    ⇒ 领域异常映射 **403**（404 才是路由未注册）。
    """
    from app.config import getSettings

    monkeypatch.setenv("AUTH_MODE", "real")
    monkeypatch.setenv("ALLOW_STUB_WHEN_REAL", "false")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


async def test_home_overview_rejects_anonymous(client, _realAuthMode) -> None:
    """匿名访问首页汇总 ⇒ 被 auth 闸拒（本系统匿名拒绝码为 403）。"""
    response = await client.get("/api/v1/home/overview")
    assert response.status_code == 403


async def test_home_overview_returns_six_blocks(client) -> None:
    """登录后返回六块聚合。"""
    response = await client.get("/api/v1/home/overview", headers=USER)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) >= {
        "greeting",
        "metrics",
        "approvals",
        "recentQuestions",
        "ontologyAssets",
        "favorites",
    }
    assert body["metrics"]["documentCount"] >= 0
    assert body["metrics"]["qualityIssueCount"] >= 0
    assert isinstance(body["recentQuestions"], list)
    assert isinstance(body["favorites"], list)


async def test_home_overview_uses_global_ontology_totals(client) -> None:
    """「一共定义了多少本体」取 **全局合计**（``totals``），不是各行之和。

    ⚠️ 本体资产三档**不可相加**（同名物理表跨数据源时一类被多行计）⇒
    指标卡必须等于 ``ontologyAssets.totals.classCount``。
    """
    response = await client.get("/api/v1/home/overview", headers=USER)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (
        body["metrics"]["ontologyAssetTotal"]
        == body["ontologyAssets"]["totals"]["classCount"]
    )
    assert body["metrics"]["datasourceCount"] == body["ontologyAssets"]["datasourceCount"]
    # 各行之和**不要求**等于合计（口径本就允许不等）⇒ 只断言类型与下限。
    assert isinstance(body["ontologyAssets"]["unbound"]["classCount"], int)


async def test_home_overview_degrades_when_approvals_block_fails(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """待办块失败 ⇒ 降级为「不可用」，**不**把整个首页打成 500。"""

    async def _boom(*args, **kwargs):
        raise RuntimeError("审批服务不可用")

    monkeypatch.setattr(
        "app.services.home_dashboard_aggregate.collectPendingApprovals", _boom
    )
    response = await client.get("/api/v1/home/overview", headers=USER)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["approvals"]["available"] is False
    assert body["approvals"]["items"] == []
    assert body["approvals"]["total"] == 0
    # 其余五块照常返回。
    assert body["metrics"]["documentCount"] >= 0
    assert "ontologyAssets" in body


async def test_home_overview_survives_approvals_db_error(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """待办块触发 **DB 级**异常 ⇒ SAVEPOINT 回滚，其余块仍返回、整页 200。

    ⚠️ 每个用例都走真实 REPEATABLE READ 事务：若降级块不包 ``begin_nested``，
    PG 会把整个事务置为 aborted ⇒ 紧接着的块抛 ``InFailedSqlTransactionError``
    ⇒ 整页 500。这里用非法 SQL（``ProgrammingError``）复现该场景。
    """

    async def _dbBoom(session, **kwargs):
        await session.execute(text(_INVALID_SQL))

    monkeypatch.setattr(
        "app.services.home_dashboard_aggregate.collectPendingApprovals", _dbBoom
    )
    response = await client.get("/api/v1/home/overview", headers=USER)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["approvals"] == {"items": [], "total": 0, "available": False}
    # 后续块（含收藏 / 近期提问）仍正常返回 ⇒ 事务没被 aborted。
    assert isinstance(body["favorites"], list)
    assert isinstance(body["recentQuestions"], list)
    assert body["greeting"]["displayName"]


async def test_home_overview_survives_favorites_db_error(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """收藏块触发 DB 级异常 ⇒ 降级为空列表，其余块仍返回、整页 200。"""

    async def _dbBoom(session, *, user):
        await session.execute(text(_INVALID_SQL))
        return []

    monkeypatch.setattr(
        "app.services.home_dashboard_aggregate.collectFavoriteCodes", _dbBoom
    )
    response = await client.get("/api/v1/home/overview", headers=USER)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["favorites"] == []
    # 收藏块之后的显示名查询仍能执行 ⇒ savepoint 隔离生效。
    assert body["greeting"]["displayName"]
    assert isinstance(body["recentQuestions"], list)


async def test_home_overview_serves_second_request_from_cache(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """30s 缓存命中 ⇒ 第二次同用户请求**不再打库**。"""
    first = await client.get("/api/v1/home/overview", headers=USER)
    assert first.status_code == 200, first.text

    async def _boom(*args, **kwargs):
        raise AssertionError("缓存命中时不应再触发聚合")

    monkeypatch.setattr(
        "app.services.home_dashboard_aggregate.collectOntologyAssets", _boom
    )
    second = await client.get("/api/v1/home/overview", headers=USER)
    assert second.status_code == 200, second.text
    assert second.json() == first.json()
