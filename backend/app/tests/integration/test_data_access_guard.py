"""执行层表级守卫（唯一安全边界）—— 真实 PostgreSQL 集成测试。

覆盖 spec §7 / §15 的判定顺序：

1. **scope 缺失 ⇒ fail-closed**（``TableAclUnavailable``），绝不推断为 system；
2. scope=system ⇒ 显式豁免（直接返回，不读元数据库）；
3. scope=user ⇒ L0 数据源可见性（不可见 ⇒ 403 类 ``PermissionDeniedError``）；
4. ``table_acl_enabled=false`` ⇒ 仅 L0，不校验表（与上线前行为一致）；
5. true + 未授权表 ⇒ ``TableAccessDenied``（403，含表名）；
6. true + 授权表 ⇒ 放行；
7. 元数据库读取失败 ⇒ ``TableAclUnavailable``（503，fail-closed）。

以及端到端：``_SqlaAdapter.execute_read_only`` 的**实现体**接入守卫后，
受限用户的禁表 SQL 在执行前被拒（69 个调用点零改动即被覆盖）。
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType
from app.domain.exceptions import (
    PermissionDeniedError,
    TableAccessDenied,
    TableAclUnavailable,
)
from app.domain.models import (
    DataPermissionGrant,
    DataSource,
    Organization,
    Role,
    User,
    UserOrganization,
    UserRole,
)
from app.infrastructure import business_db_pool
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.infrastructure.security.crypto import encryptApiKey
from app.services.data_access_guard import assertTablesAllowed
from app.services.data_permission_service import getDataPermissionService
from app.tests._pg_support import resolveTestDatabaseUrl
from app.tests.integration._business_pool_support import releaseAdapterForRecycledId

pytestmark = pytest.mark.asyncio


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


@contextmanager
def _scope(scope: RequestScope | None) -> Iterator[None]:
    token = setScope(scope)
    try:
        yield
    finally:
        resetScope(token)


@pytest.fixture(autouse=True)
def _clearPermissionCache() -> Iterator[None]:
    """进程内 TTL 缓存是单例；每用例清空，避免跨用例授权串味。"""
    getDataPermissionService().clearCache()
    yield
    getDataPermissionService().clearCache()


async def _mkDataSource(
    session: AsyncSession,
    *,
    tableAclEnabled: bool,
    visibleRoles: str | None = None,
    dsType: DataSourceType = DataSourceType.POSTGRESQL,
) -> DataSource:
    ds = DataSource(
        name=_unique("guard-ds"),
        type=dsType,
        host="localhost",
        port=5432,
        database_name="qa_metadata_test",
        username="tester",
        password_encrypted=encryptApiKey("secret"),
        table_acl_enabled=tableAclEnabled,
        visible_roles=visibleRoles,
    )
    session.add(ds)
    await session.commit()
    await session.refresh(ds)
    return ds


async def _mkUser(
    session: AsyncSession,
    *,
    roleCode: str | None = None,
    orgCode: str | None = None,
) -> tuple[User, Role | None, Organization | None]:
    user = User(username=_unique("guard-user"), display_name="guard user")
    session.add(user)
    await session.flush()
    role = None
    org = None
    if roleCode is not None:
        role = (
            await session.execute(select(Role).where(Role.code == roleCode))
        ).scalar_one_or_none()
        if role is None:
            role = Role(code=roleCode, name=roleCode)
            session.add(role)
            await session.flush()
        session.add(UserRole(user_id=user.id, role_id=role.id))
    if orgCode is not None:
        org = Organization(code=_unique(orgCode), name=orgCode)
        session.add(org)
        await session.flush()
        session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    await session.commit()
    return user, role, org


def _grantTables(
    session: AsyncSession,
    ds: DataSource,
    *,
    subjectType: str,
    subjectId: int,
    tables: list[str | None],
) -> None:
    for table in tables:
        session.add(
            DataPermissionGrant(
                subject_type=subjectType,
                subject_id=subjectId,
                datasource_id=ds.id,
                table_name=table,
            )
        )


# ---------------------------------------------------------------------------
# 判定顺序
# ---------------------------------------------------------------------------


async def test_missing_scope_fails_closed(dbSession: AsyncSession) -> None:
    """无 scope ⇒ TableAclUnavailable（这是「不得推断为 system」的钉子）。"""
    with _scope(None), pytest.raises(TableAclUnavailable):
        await assertTablesAllowed(
            session=dbSession, datasourceId=123456, sql="SELECT * FROM PORDER"
        )


async def test_system_scope_explicitly_bypasses_without_db_read(
    dbSession: AsyncSession,
) -> None:
    """system 是显式豁免：即使 datasourceId 不存在也不读元数据库、直接放行。"""
    with _scope(RequestScope(scope_kind="system")):
        await assertTablesAllowed(
            session=dbSession, datasourceId=999999, sql="SELECT * FROM PORDER"
        )


async def test_invisible_datasource_is_denied(dbSession: AsyncSession) -> None:
    ds = await _mkDataSource(
        dbSession, tableAclEnabled=False, visibleRoles="buyer"
    )
    user, _, _ = await _mkUser(dbSession, roleCode=_unique("viewer"))

    with _scope(
        RequestScope(scope_kind="user", user_id=user.id, role_codes=("viewer",))
    ), pytest.raises(PermissionDeniedError) as exc:
        await assertTablesAllowed(
            session=dbSession, datasourceId=ds.id, sql="SELECT * FROM PORDER"
        )
    assert exc.value.details is not None
    assert exc.value.details["code"] == "DATASOURCE_ACCESS_DENIED"


async def test_acl_disabled_allows_any_table_after_l0(dbSession: AsyncSession) -> None:
    """开关关闭 ⇒ 仅做 L0；SQL 引用未授权表也放行（与上线前行为一致）。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=False)
    user, _, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    with _scope(
        RequestScope(scope_kind="user", user_id=user.id, role_codes=("analyst",))
    ):
        await assertTablesAllowed(
            session=dbSession, datasourceId=ds.id, sql="SELECT * FROM PORDER"
        )


async def test_acl_enabled_denies_unauthorized_table(dbSession: AsyncSession) -> None:
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    assert role is not None
    # 只授权 BPSUPPLIER；SQL 查 PORDER ⇒ 拒绝
    _grantTables(
        dbSession,
        ds,
        subjectType="ROLE",
        subjectId=role.id,
        tables=["BPSUPPLIER"],
    )
    await dbSession.commit()

    with _scope(
        RequestScope(scope_kind="user", user_id=user.id, role_codes=("analyst",))
    ), pytest.raises(TableAccessDenied) as exc:
        await assertTablesAllowed(
            session=dbSession,
            datasourceId=ds.id,
            sql="SELECT * FROM PORDER",
        )
    assert exc.value.details is not None
    assert exc.value.details["code"] == "TABLE_ACCESS_DENIED"
    assert exc.value.details["tables"] == ["PORDER"]
    assert exc.value.details["datasourceId"] == ds.id


async def test_acl_enabled_allows_authorized_table(dbSession: AsyncSession) -> None:
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    assert role is not None
    _grantTables(
        dbSession, ds, subjectType="ROLE", subjectId=role.id, tables=["PORDER"]
    )
    await dbSession.commit()

    with _scope(
        RequestScope(scope_kind="user", user_id=user.id, role_codes=("analyst",))
    ):
        await assertTablesAllowed(
            session=dbSession, datasourceId=ds.id, sql="SELECT * FROM PORDER"
        )


async def test_acl_enabled_full_access_grant_allows_any_table(
    dbSession: AsyncSession,
) -> None:
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    assert role is not None
    # table_name NULL ⇒ 该源全表授权
    _grantTables(dbSession, ds, subjectType="ROLE", subjectId=role.id, tables=[None])
    await dbSession.commit()

    with _scope(
        RequestScope(scope_kind="user", user_id=user.id, role_codes=("analyst",))
    ):
        await assertTablesAllowed(
            session=dbSession, datasourceId=ds.id, sql="SELECT * FROM PORDER"
        )


async def test_unparseable_sql_fails_closed(dbSession: AsyncSession) -> None:
    """方言解析失败 ⇒ 503 fail-closed（不得当成「无表引用」放行）。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    assert role is not None
    _grantTables(
        dbSession, ds, subjectType="ROLE", subjectId=role.id, tables=["PORDER"]
    )
    await dbSession.commit()

    with _scope(
        RequestScope(scope_kind="user", user_id=user.id, role_codes=("analyst",))
    ), pytest.raises(TableAclUnavailable):
        await assertTablesAllowed(
            session=dbSession, datasourceId=ds.id, sql="SELECT FROM WHERE ("
        )


class _BrokenSession:
    """元数据库读取抛错的作用域替身。"""

    async def execute(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("metadata db down")


async def test_metadata_read_failure_fails_closed(
    dbSession: AsyncSession,
) -> None:
    user, _, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    with _scope(
        RequestScope(scope_kind="user", user_id=user.id, role_codes=("analyst",))
    ), pytest.raises(TableAclUnavailable):
        await assertTablesAllowed(
            session=_BrokenSession(),  # type: ignore[arg-type]
            datasourceId=123456,
            sql="SELECT * FROM PORDER",
        )


async def test_scope_datasource_mismatch_fails_closed(
    dbSession: AsyncSession,
) -> None:
    """adapter 的 datasourceId 与请求选择的数据源不一致 ⇒ 拒绝（防查错源授权集）。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=False)
    user, _, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    with _scope(
        RequestScope(
            scope_kind="user",
            user_id=user.id,
            role_codes=("analyst",),
            datasource_id=ds.id + 1,
        )
    ), pytest.raises(TableAclUnavailable):
        await assertTablesAllowed(
            session=dbSession, datasourceId=ds.id, sql="SELECT * FROM PORDER"
        )


# ---------------------------------------------------------------------------
# 端到端：守卫接进 execute_read_only 实现体
# ---------------------------------------------------------------------------


async def _mkSelfDatasource(
    session: AsyncSession, *, tableAclEnabled: bool
) -> DataSource:
    """把测试元数据库自身当作业务库（真实 asyncpg + 真实只读事务）。"""
    url = make_url(resolveTestDatabaseUrl())
    ds = DataSource(
        name=_unique("guard-self-pg"),
        type=DataSourceType.POSTGRESQL,
        host=url.host,
        port=url.port or 5432,
        database_name=url.database,
        username=url.username,
        password_encrypted=encryptApiKey(url.password or ""),
        table_acl_enabled=tableAclEnabled,
    )
    session.add(ds)
    await session.commit()
    await session.refresh(ds)
    # id 被 TRUNCATE ... RESTART IDENTITY 复位后**复用** ⇒ 同 id 上的旧适配器必属
    # 已被 TRUNCATE 掉的旧行 ⇒ 先释放，避免 get_adapter 取到别人的（别的主机的）适配器。
    # 见 _business_pool_support.releaseAdapterForRecycledId。
    await releaseAdapterForRecycledId(ds.id)
    return ds


async def test_execute_read_only_denies_forbidden_table_end_to_end(
    dbSession: AsyncSession,
) -> None:
    ds = await _mkSelfDatasource(dbSession, tableAclEnabled=True)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    assert role is not None
    _grantTables(
        dbSession, ds, subjectType="ROLE", subjectId=role.id, tables=["KPI_CATALOG"]
    )
    await dbSession.commit()
    adapter = business_db_pool.get_adapter(ds.id, ds)
    try:
        with _scope(
            RequestScope(scope_kind="user", user_id=user.id, role_codes=("analyst",))
        ), pytest.raises(TableAccessDenied):
            await adapter.execute_read_only("SELECT COUNT(*) AS c FROM users")
    finally:
        await business_db_pool.dispose_adapter(ds.id)


async def test_execute_read_only_allows_authorized_table_end_to_end(
    dbSession: AsyncSession,
) -> None:
    ds = await _mkSelfDatasource(dbSession, tableAclEnabled=True)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    assert role is not None
    _grantTables(
        dbSession, ds, subjectType="ROLE", subjectId=role.id, tables=["KPI_CATALOG"]
    )
    await dbSession.commit()
    adapter = business_db_pool.get_adapter(ds.id, ds)
    try:
        with _scope(
            RequestScope(scope_kind="user", user_id=user.id, role_codes=("analyst",))
        ):
            rows = await adapter.execute_read_only(
                "SELECT COUNT(*) AS c FROM kpi_catalog"
            )
    finally:
        await business_db_pool.dispose_adapter(ds.id)
    assert rows and "c" in rows[0]


# ---------------------------------------------------------------------------
# Oracle 规整顺序回归（复审 HIGH）：守卫必须在**规整后**的 SQL 上抽取表
# ---------------------------------------------------------------------------


class _FakeOracleCursor:
    def __init__(self, rows: list) -> None:
        self._rows = rows
        self._offset = 0
        self.description: list[tuple[str]] = [("N",)]
        self.executed: list[str] = []

    async def execute(self, sql: str) -> None:
        self.executed.append(sql)
        self._offset = 0

    async def fetchmany(self, limit: int) -> list:
        # 必须按 offset 前进：QUERY_ROW_LIMIT=0 时适配器按批循环取，直到空批。
        batch = self._rows[self._offset : self._offset + limit]
        self._offset += len(batch)
        return batch

    def close(self) -> None:
        return None


class _FakeOracleConnection:
    def __init__(self, rows: list) -> None:
        self._cursor = _FakeOracleCursor(rows)
        self.closed = False

    def cursor(self) -> _FakeOracleCursor:
        return self._cursor

    async def close(self) -> None:
        self.closed = True


async def test_oracle_adapter_regularizes_before_guard_extracts_tables(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """数字开头别名（跨年对比常见）在规整前无法被 sqlglot 解析。

    若守卫先于 ``_quote_digit_leading_identifiers`` 运行 ⇒ 误判 503；
    本用例钉住「规整 → 守卫抽取 → 执行」的顺序：SQL 正常执行且引用表被正确判定。
    """
    ds = await _mkDataSource(
        dbSession, tableAclEnabled=True, dsType=DataSourceType.ORACLE
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    assert role is not None
    _grantTables(
        dbSession, ds, subjectType="ROLE", subjectId=role.id, tables=["PORDERQ"]
    )
    await dbSession.commit()

    fakeConn = _FakeOracleConnection([(1,)])

    async def _fakeConnectAsync(**kwargs: Any) -> _FakeOracleConnection:
        return fakeConn

    monkeypatch.setattr(
        business_db_pool.oracledb, "connect_async", _fakeConnectAsync
    )
    adapter = business_db_pool._OracleAdapter("h", 1521, "svc", "u", "p")
    adapter.datasourceId = ds.id
    sql = (
        "SELECT ITMREF_0, SUM(QTYUOM_0) AS 2025采购量 FROM ZJTH.PORDERQ "
        "GROUP BY ITMREF_0 ORDER BY ITMREF_0"
    )

    with _scope(
        RequestScope(scope_kind="user", user_id=user.id, role_codes=("analyst",))
    ):
        rows = await adapter.execute_read_only(sql)

    executed = fakeConn._cursor.executed
    assert rows == [{"n": 1}]
    # 守卫放行（未抛 TableAclUnavailable），且真正执行的是**规整后**的 SQL
    assert any('"2025采购量"' in statement for statement in executed), executed
    assert any("FROM ZJTH.PORDERQ" in statement for statement in executed), executed


# ---------------------------------------------------------------------------
# 回归（NAV-R03）：业务连接池适配器缓存 × 数据源 id 复用
# ---------------------------------------------------------------------------
#
# ``business_db_pool._adapters`` 是**进程级**注册表，键**只有** ``datasourceId``；
# 集成夹具每个用例都 ``TRUNCATE ... RESTART IDENTITY CASCADE`` ⇒ data_source 的
# 自增序列**被复位** ⇒ **后一个用例新建的数据源会复用同一个 id**。
#
# ⇒ 前一个用例留在该 id 上的适配器（可能指向**别的主机**，例如占位域名
# ``db.example.com``）会被后一个用例的 ``get_adapter`` **直接取用** ⇒ 真实查询时
# 连到错误的主机（NAV-R03 在 CI 上表现为 ``socket.gaierror``）。
#
# 下面两条用例钉住"新建数据源 ⇒ 不继承同 id 上的陈旧适配器"。


async def test_recycledDatasourceIdDoesNotInheritStaleAdapter(
    dbSession: AsyncSession,
) -> None:
    """新建数据源（id 复用）后，不得继承同 id 上残留的陈旧适配器。

    复现顺序与 CI 事故一致：先让缓存里存在一条**别的主机**的适配器，再新建
    数据源并取适配器 ⇒ 断言拿到的是**本用例**数据源（真实测试库）的适配器。

    只用回环地址 + 独立测试库；占位主机仅作为 URL 字符串参与断言，不发起连接。
    """
    # 夹具级隔离（2026-12-29 补）：integration 夹具在**每个用例前**清空业务数据源
    # 适配器缓存 ⇒ 用例开始时缓存必为空 ⇒ 不可能继承上一个用例的陈旧适配器
    # （否则：分片里前一个文件留下的 Oracle 适配器落在 id=1 上，后一个文件新建的
    #  PostgreSQL 数据源复用 id=1 ⇒ get_adapter 直接取到 Oracle 适配器 ⇒ 去连真
    # Oracle ⇒ 触发 conftest 的真实连接守卫 ⇒ 用例 409 UNAVAILABLE）。
    assert business_db_pool._adapters == {}, (
        "integration 夹具未在用例前清空业务数据源适配器缓存 ⇒ 存在跨用例污染"
    )

    stale = DataSource(
        id=1,
        name="stale-pool-entry",
        type=DataSourceType.POSTGRESQL,
        host="db.example.com",
        port=5433,
        database_name="db",
        username="pg",
        password_encrypted=encryptApiKey("secret"),
        is_active=True,
    )
    business_db_pool.get_adapter(stale.id, stale)
    try:
        # Arrange：确认陈旧条目确实在缓存里（否则本用例是假绿）。
        assert business_db_pool._adapters.get(stale.id) is not None

        # Act：新建数据源 ⇒ TRUNCATE ... RESTART IDENTITY 后 id 复用为 1。
        ds = await _mkSelfDatasource(dbSession, tableAclEnabled=True)
        assert ds.id == stale.id, "前提：本用例数据源确实复用了同一个 id"

        # Assert：拿到的是**本用例**数据源的适配器（不是占位主机的）。
        adapter = business_db_pool.get_adapter(ds.id, ds)
        try:
            assert getattr(adapter, "_url", "") != (
                "postgresql+asyncpg://pg:secret@db.example.com:5433/db"
            )
        finally:
            await business_db_pool.dispose_adapter(ds.id)
    finally:
        await business_db_pool.dispose_adapter(stale.id)
