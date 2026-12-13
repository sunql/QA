"""pytest 共享 fixtures。

提供：
- settings：测试专用 Settings（用固定 Fernet 密钥）
- mockLlmClient：确定性 LLM 客户端
- pg_engine / db_session / pg_client：真实 PostgreSQL fixtures（强制规则：
  Harness/rules/测试规范.md — 禁止 sqlite 内存库，所有测试必须走真实 PG）

真实 PG fixtures 由 _pg_support.py 提供 pgApiClient 机制，integration 测试通过
conftest/integration/conftest.py 注入完整 API 链路客户端。
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import dotenv
import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient

# 优先从 .env 加载真实 PG URL（覆盖后续 sqlite setdefault）
# .env 在 backend/，conftest.py 在 backend/app/tests/，需 parents[2]
_backend_dotenv = Path(__file__).resolve().parents[2] / ".env"
dotenv.load_dotenv(_backend_dotenv, override=True)

# 本地 ⇄ CI 同构（2026-11-18）：CI 里 `DATABASE_URL` 与 `TEST_DATABASE_URL` **同一个库**
# （5434/qa_metadata_test）；本地 `backend/.env` 的 `DATABASE_URL` 却指向**开发库**
# （5433/qa_metadata）⇒ 同一份代码在两处 `settings.databaseUrl` 指向不同的库 ⇒
# 「本地绿 / CI 红」这类**verdict 分叉**（假绿）。
# ⇒ 只要显式给了 TEST_DATABASE_URL，就让 DATABASE_URL 跟它对齐。
# 守卫：`app/tests/unit/test_test_db_url_guard.py` 的 R3 禁止测试直接读
# `.databaseUrl`（那才是分叉的根源）；这里是让「万一有人读了」时两边仍然一致。
if os.environ.get("TEST_DATABASE_URL"):
    # 覆盖前先过测试库双白名单（库名 + 回环主机）：这行是**进程级**环境改写，
    # 一旦 TEST_DATABASE_URL 被误配成远端/生产，所有非 `_newEngine()` 路径
    # （`settings.databaseUrl`、后台 `getEngine()`）都会跟着指向它。
    from app.tests._pg_support import assertTestDatabase as _assertTestDatabase

    _assertTestDatabase(os.environ["TEST_DATABASE_URL"])
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

# 在导入 app 之前设定测试环境变量
_TEST_FERNET = Fernet.generate_key().decode()
os.environ.setdefault("APP_ENV", "test")
# SECRET_KEY **无条件覆盖**（不是 setdefault）：CI/本地预设或 `backend/.env`
# （上面 dotenv 以 override=True 载入）都可能给一个无效 / 非 Fernet 形状的值，
# setdefault 会把它留下 ⇒ 加密路径 `crypto.getFernet()` 直接抛 ConfigError ⇒
# 6 条 datasource_service_probe 用例只能在白名单里跑红（2026-12-11 P0-06 遗留）。
# 测试运行器只用本次进程生成的临时密钥，不读也不改任何真实密钥。
# ⚠️ 密钥必须在**导入 app 之前**替换，并在导入后清掉 `getSettings` 的 lru_cache
# 与 `crypto` 的 Fernet 单例（见下方），否则早先固化的 Settings 仍指向旧值。
os.environ["SECRET_KEY"] = _TEST_FERNET
os.environ.setdefault("SESSION_BUDGET", "0.1")
# 限流在测试环境强制关闭，避免影响既有用例；限流专项测试自行临时开启
os.environ["RATE_LIMIT_ENABLED"] = "false"
# Milvus 指向独立测试库：integration 的清理夹具会 drop 本体集合，若连默认库就是
# 删线上向量（2026-09-30 事故）。用 setdefault 之外还要覆盖：外部若不慎预设了
# 空值/默认库，测试必须仍然隔离。故直接赋值，并保留显式覆盖测试库名的能力。
os.environ["MILVUS_DB_NAME"] = os.environ.get("MILVUS_TEST_DB_NAME", "qa_test")
# KPI 向量/图同步钩子（feat-kpi-vector-graph-sync）在测试环境**强制关闭**：
# 该钩子的后台 best-effort 任务会用 **app 侧配置**自开 session + 连 Neo4j
# （settings.neo4jUri 默认 = 生产 bolt://localhost:7687）+ 写 Milvus ⇒ 任何
# 调 createKpi/updateKpi/deleteKpi 的既有用例都可能**污染生产图/向量库**
# （半隔离比不隔离更危险：夹具连测试实例、被测代码连生产）。
# 与 MILVUS_DB_NAME 同款隔离思路：测试环境统一用 env 杀闸关掉；
# 要验钩子本身的用例自己 monkeypatch 掉（见 test_kpi_catalog_hooks.py）。
# ⚠️ 这**不改**代码里的默认值（KPI_SYNC_ENABLED 默认 on，见
# kpi_metric_switches.isKpiSyncEnabled）——只是测试环境的显式覆盖。
os.environ["KPI_SYNC_ENABLED"] = "false"
# 删文档时清业务图孤儿（Contract 节点 + SIGNED 边，批 4a Task 1）在测试环境
# **默认关闭**：deleteDocument 现在会写 Neo4j，而 unit/ 与 services/ 作用域
# **没有 Neo4j 隔离夹具** ⇒ 被测代码连的是 app 侧配置（settings.neo4jUri 默认
# = bolt://localhost:7687 = 本机生产实例）⇒ 不关就有「拿生产图谱当靶子删」的
# 风险（2026-10-03 事故同款：夹具连测试实例、被测代码连生产）。
# 与 KPI_SYNC_ENABLED / MILVUS_DB_NAME 同款隔离思路：测试环境统一用 env 杀闸
# 关掉；**要验图清理本身的用例自己打开**（integration/ 作用域用 per-test
# monkeypatch 打开，见 app/tests/integration/conftest.py）。
# ⚠️ 这**不改**代码里的默认值（生产默认开）——只是测试环境的显式覆盖。
# ⚠️ 必须**调用时**读 env：getSettings 是 lru_cache，其 Settings 对象在本文件
# 写 env 之前就固化了 ⇒ 走 Settings 读不到这里的覆盖值（见
# app/services/document_service.py::_graphCleanupEnabled 的注释）。
os.environ["DOCUMENT_GRAPH_CLEANUP_ENABLED"] = "false"

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker  # noqa: E402

from app.config import getSettings  # noqa: E402
from app.infrastructure import database as dbModule  # noqa: E402
from app.infrastructure.security import crypto  # noqa: E402

# 上面的 SECRET_KEY 覆盖发生在进程启动早期：任何在本文件导入期间走过的
# `getSettings()` 都会把**旧**密钥固化进 lru_cache，`crypto` 也可能已缓存了用
# 旧密钥构造的 Fernet ⇒ 这里统一清一次。之后每个用例的 `settings` fixture /
# integration 的 `client` fixture 还会再清（防用例内 monkeypatch 泄漏）。
getSettings.cache_clear()
crypto.resetFernet()

#: 本次测试期间「试图发起真实 Oracle 连接」的次数（被禁令拦下）。
_FORBIDDEN_ORACLE_ATTEMPTS = {"count": 0}


@pytest.fixture(autouse=True)
def _defaultSystemRequestScope() -> Iterator[None]:
    """测试默认给出**显式 system** ``RequestScope``（P2 执行层守卫兼容方案）。

    为什么需要：``execute_read_only`` 的两个实现体现在首行调
    ``assertTablesAllowed``；既有大量 SQL 路径测试（``_SqlaAdapter`` /
    ``_OracleAdapter`` 真实类、KPI Tier A、evidence hook 等）**没有用户身份**
    ⇒ 守卫会按设计 fail-closed（scope 缺失 ⇒ 503）把无关用例全部打红。

    兼容方案是**测试入口显式声明 system**（spec §7.1「测试：fixture 显式 set，
    禁止默认值放行」）——而不是在生产路径放行：生产代码的默认值是 ``None``
    （见 ``request_scope.py``），HTTP/作业入口必须自行 set。想验证 fail-closed
    的用例在用例内 ``setScope(None)`` 即可；想验证 user 语义的用例显式
    ``RequestScope(scope_kind="user", ...)``。

    ⚠️ 测作用域原语本身的模块（``test_request_scope.py``）用同名 fixture
    覆盖本 fixture，以保留 ContextVar 的真实默认值（None）。
    """
    from app.infrastructure.request_scope import RequestScope, resetScope, setScope

    token = setScope(RequestScope(scope_kind="system"))
    try:
        yield
    finally:
        resetScope(token)


@pytest.fixture(autouse=True)
def assertNoForbiddenOracleAttempt() -> Iterator[None]:
    """测试**结束后**断言没有发生过真实 Oracle 连接尝试。

    ⚠️ 为什么还需要这一层（禁令已经掐断连接）：
    下游是 best-effort 降级 —— ``business_db_pool._OracleAdapter.test()`` 与
    ``datasource_service._probeServerVersion`` 都 ``except Exception`` 把失败吞成
    warning ⇒ 「测试试图连生产库」**不留任何红灯信号**，而这正是 2026-12-08 事故的
    第 2 条根因（探测静默失败 ⇒ 测试照常全绿）。⇒ 禁令负责**物理阻断**，
    本 fixture 负责**留下信号**（teardown 阶段 pytest.fail ⇒ CI 变红）。
    """
    _FORBIDDEN_ORACLE_ATTEMPTS["count"] = 0
    yield
    attempts = _FORBIDDEN_ORACLE_ATTEMPTS["count"]
    if attempts:
        _FORBIDDEN_ORACLE_ATTEMPTS["count"] = 0
        pytest.fail(
            f"测试期间发起了 {attempts} 次真实 Oracle 连接尝试"
            "（已被 conftest 禁令阻断）。生产数据源不得出现在测试里。"
        )


@pytest.fixture(scope="session", autouse=True)
def forbidRealOracleConnections() -> Iterator[None]:
    """**全仓测试不得发起任何真实 Oracle 连接**（最后一道防线）。

    2026-12-08 事故：集成测试的数据源 payload 写了**生产主机 + 生产账号 + 假口令**，
    而 create/update 的内部版本探测（``_probeServerVersion``）会**真连一次**
    ⇒ 每个用例一次失败登录 ⇒ 28 次 ⇒ 触发 Oracle 默认 10 次策略 ⇒ **生产账号锁死**，
    业务全线 ORA-28000。

    为什么在 conftest 而不是各测试文件里 monkeypatch ``build_adapter``：
    ``business_db_pool`` 是**模块级** ``import oracledb``，属性查找发生在调用时 ⇒
    在这里 patch ``oracledb.connect`` / ``oracledb.connect_async`` **全局生效**，
    覆盖所有连接路径（``business_db_pool.get_adapter`` → ``_OracleAdapter``、
    ``schema_introspection_service``、``chat_service``、各 evaluator…）。
    逐文件 patch ``datasource_service.build_adapter`` 只能挡住一条路 ——
    ``from ... import build_adapter`` 产生的是**独立绑定**，patch 模块属性对它无效。

    作用域说明：session 级 ``MonkeyPatch.context()`` 先设，function 级 monkeypatch
    后设后撤 ⇒ 需要模拟 Oracle 的用例（如 ``test_datasource_pool`` 用自己的
    ``connect_async`` fake）仍然优先，行为不变。
    """
    import oracledb

    class RealOracleConnectionForbidden(AssertionError):
        """测试试图发起真实 Oracle 连接。

        ⚠️ 必须是**专属异常类型**（而不是裸 AssertionError）：下游
        ``except Exception`` 会把裸 AssertionError 一起吞掉（business_db_pool 的
        ``_OracleAdapter.test()``、``datasource_service._probeServerVersion`` 都是
        best-effort 降级）⇒ 禁令和守卫之间会留一道缝：「测试想连生产库」这件事
        不留任何红灯信号 —— 而这正是 2026-12-08 事故的第 2 条根因
        （探测静默失败 ⇒ 测试照常全绿）。专属类型让下游可以（并且应该）重新抛出。
        """

    def _refuse(*args: object, **kwargs: object) -> None:
        _FORBIDDEN_ORACLE_ATTEMPTS["count"] += 1
        raise RealOracleConnectionForbidden(
            "测试不得发起真实 Oracle 连接（守卫：app/tests/conftest.py::"
            "forbidRealOracleConnections）。若本用例需要 Oracle，请像 "
            "test_datasource_pool.py 那样 monkeypatch oracledb.connect_async。"
        )

    with pytest.MonkeyPatch.context() as monkey:
        monkey.setattr(oracledb, "connect", _refuse)
        monkey.setattr(oracledb, "connect_async", _refuse)
        yield


@pytest.fixture(scope="session")
def eventLoop() -> Iterator[asyncio.AbstractEventLoop]:
    """会话级事件循环。"""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture()
def settings() -> Any:
    """返回测试 Settings（重置缓存确保使用测试环境变量）。"""
    getSettings.cache_clear()
    crypto.resetFernet()
    return getSettings()


class MockLlmClient:
    """确定性 LLM 客户端，供测试注入。"""

    def __init__(self, responseText: str = "mocked response", usage: dict[str, int] | None = None) -> None:
        self.responseText = responseText
        self.usage = usage or {"prompt_tokens": 10, "completion_tokens": 5}
        self.callCount = 0
        self.lastMessages: list[dict[str, Any]] | None = None

    async def complete(self, messages: list[dict[str, Any]], **kwargs: Any) -> Any:
        self.callCount += 1
        self.lastMessages = messages

        class _Usage:
            prompt_tokens = self.usage.get("prompt_tokens", 0)
            completion_tokens = self.usage.get("completion_tokens", 0)
            total_tokens = prompt_tokens + completion_tokens

        class _Resp:
            content = self.responseText
            usage = _Usage()
            modelName = kwargs.get("model", "mock-model")

        return _Resp()


@pytest.fixture()
def mockLlmClient() -> MockLlmClient:
    return MockLlmClient()


# ---------------------------------------------------------------------------
# 真实 PostgreSQL fixtures（强制规则：Harness/rules/测试规范.md）
# ---------------------------------------------------------------------------

from app.tests._pg_support import _newEngine, _truncateAll  # noqa: E402


@pytest.fixture()
async def pg_engine(settings: Any) -> Any:
    """每个测试新建真实 PG 引擎，测试结束后 dispose。"""
    engine = await _newEngine()
    yield engine
    await engine.dispose()


@pytest.fixture()
async def db_session(pg_engine: Any) -> AsyncIterator[AsyncSession]:
    """提供真实 PG 会话（用于数据准备与断言）。"""
    factory = async_sessionmaker(
        pg_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    async with factory() as session:
        yield session


@pytest.fixture()
async def pg_client(pg_engine: Any) -> AsyncIterator[AsyncClient]:
    """完整 API 链路测试客户端：真实 PG + 每个测试前 truncate 清库 + 已认证。"""
    # truncate 清库（隔离测试）
    await _truncateAll(pg_engine)
    # 替换全局会话工厂，使 getDb() 走真实 PG
    old_factory = dbModule._sessionFactory
    old_engine = dbModule._engine
    factory = async_sessionmaker(
        pg_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    dbModule._sessionFactory = factory
    dbModule._engine = pg_engine
    try:
        from app.tests._testapp import buildTestApp

        transport = ASGITransport(app=buildTestApp(factory))
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            headers={
                "X-User-Id": "test-user-001",
                "X-User-Departments": "IT,QA",
            },
        ) as ac:
            yield ac
    finally:
        dbModule._sessionFactory = old_factory
        dbModule._engine = old_engine
