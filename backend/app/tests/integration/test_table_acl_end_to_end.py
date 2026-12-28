"""数据表权限端到端验收（P6，spec §16 的 8 项）。

真实 PostgreSQL 元数据库 + 真实 ``execute_read_only`` 执行漏斗；业务库用
**测试库自身**（``qa_metadata_test``）作为 PG 业务库替身（spec §16 口径：
业务库本地不可达 ⇒ 用适配器替身，但"守卫拦在哪一步、是否放行"可被断言）。

8 项对应如下：

1. ``table_acl_enabled=true`` + 只授权 PORDER ⇒ NL2SQL 执行查 BPSUPPLIER ⇒ 403；
2. 同源关开关 ⇒ 同查询通过（灰度开关的语义 + 回滚路径）；
3. Agent ``execute_sql`` 查禁表 ⇒ 工具错误；``list_tables`` 不含禁表；
4. 确定性路径（待到货跟踪）引用禁表 ⇒ **HTTP 403** 且错误含表名；
5. 三主体并集：USER / ROLE / ORGANIZATION 任一授权即可访问，且互不覆盖；
6. L0：不可见数据源 ⇒ 列表不含 + 会话创建（chat 入口）403；
7. 元数据库断开 ⇒ 503（fail-closed，绝不放行）；
8. 撤销授权经写路径（``commitGrantWrite`` → ``clearCache()``）后**立即**拒绝；
   P0-07 起缓存绑定授权版本 + 短 TTL（不再是 60s 窗口）。

⚠️ 第 7 项的替身说明：测试**不杀**元数据库（会破坏夹具与其它套件）。
按 brief 允许的"连接失败的会话"替身实现：注入一个 ``execute`` 必抛的
session factory，断言守卫抛 ``TableAclUnavailable`` 且映射 503。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.exceptions import TableAccessDenied, TableAclUnavailable, statusForError
from app.domain.models import (
    DataPermissionGrant,
    DataSource,
    OntologyClass,
    Organization,
    Role,
    User,
    UserOrganization,
    UserRole,
)
from app.infrastructure import business_db_pool
from app.infrastructure.llm.base_client import ToolCall
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.infrastructure.security.crypto import encryptApiKey
from app.services.agent_runtime_service import _dispatchSingleTool
from app.services.agent_tools_nl2sql import dispatch_tool_call
from app.services.chat_usage import UsageMixin
from app.services.data_access_guard import assertTablesAllowed
from app.services.data_permission_service import (
    DEFAULT_CACHE_TTL_SECONDS,
    getDataPermissionService,
)
from app.tests._pg_support import resolveTestDatabaseUrl
from app.tests.integration._business_pool_support import releaseAdapterForRecycledId
from app.tests.integration.test_ontology_binding_resolver_api import (
    _seedClassWithBinding,
    _seedThbiDataSource,
)

pytestmark = pytest.mark.asyncio

_BASE_PERMISSIONS = "/api/v1/data-permissions"
_ADMIN_HEADERS = {"X-User-Id": "e2e-admin", "X-User-Roles": "admin"}

#: 待到货跟踪（确定性路径）用到的两条绑定类 / 物理表。
_ORDER_COLUMNS = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "PO_QTY": "PO_QTY",
    "ORDER_DATE": "ORDER_DATE",
    "SUPPLIER_CODE": "SUPPLIER_CODE",
    "PUR_SITE_CODE": "PUR_SITE_CODE",
    "EXP_RCV_DATE": "EXP_RCV_DATE",
    "ITEM_CODE": "ITEM_CODE",
    "ORG_CODE": "ORG_CODE",
    "ORDER_STATUS": "ORDER_STATUS",
}
_RECEIPT_COLUMNS = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "RCV_QTY_STU": "RCV_QTY_STU",
    "ORG_CODE": "ORG_CODE",
}


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


@contextmanager
def _userScope(user: User | None, roleCodes: tuple[str, ...] = ()) -> Iterator[None]:
    """模拟 HTTP 依赖 ``getDataAccessScope`` 写入的 user 作用域。"""
    token = setScope(
        RequestScope(
            scope_kind="user",
            user_id=None if user is None else user.id,
            role_codes=roleCodes,
        )
    )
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


@pytest.fixture(autouse=True)
def _clearPendingCache() -> Iterator[None]:
    from app.services.pending_delivery_query import _PENDING_RESULT_CACHE

    _PENDING_RESULT_CACHE.clear()
    yield
    _PENDING_RESULT_CACHE.clear()


@asynccontextmanager
async def _businessTable(session: AsyncSession) -> AsyncIterator[None]:
    """在测试库里建一张真实业务表替身（BPSUPPLIER），用完删除。

    ⚠️ 只建**表**、不建库；测试库名已在 ``qa_metadata_test`` 白名单内。
    """
    await session.execute(text("DROP TABLE IF EXISTS bpsupplier"))
    await session.execute(
        text("CREATE TABLE bpsupplier (supplier_code text)")
    )
    await session.execute(
        text("INSERT INTO bpsupplier (supplier_code) VALUES ('S1')")
    )
    await session.commit()
    try:
        yield
    finally:
        await session.execute(text("DROP TABLE IF EXISTS bpsupplier"))
        await session.commit()


async def _mkSelfDatasource(
    session: AsyncSession,
    *,
    tableAclEnabled: bool = True,
    visibleRoles: str | None = None,
) -> DataSource:
    """把测试元数据库自身当作业务库（真实 asyncpg + 真实只读事务）。"""
    url = make_url(resolveTestDatabaseUrl())
    ds = DataSource(
        name=_unique("e2e-self-pg"),
        type=DataSourceType.POSTGRESQL,
        host=url.host,
        port=url.port or 5432,
        database_name=url.database,
        username=url.username,
        password_encrypted=encryptApiKey(url.password or ""),
        is_active=True,
        table_acl_enabled=tableAclEnabled,
        visible_roles=visibleRoles,
    )
    session.add(ds)
    await session.commit()
    await session.refresh(ds)
    # id 被 TRUNCATE ... RESTART IDENTITY 复位后**复用** ⇒ 同 id 上的旧适配器必属
    # 已被 TRUNCATE 掉的旧行 ⇒ 先释放，避免 get_adapter 取到别人的（别的主机的）适配器。
    # 见 _business_pool_support.releaseAdapterForRecycledId。
    await releaseAdapterForRecycledId(ds.id)
    return ds


async def _mkUser(
    session: AsyncSession,
    *,
    roleCode: str | None = None,
    orgCode: str | None = None,
) -> tuple[User, Role | None, Organization | None]:
    user = User(username=_unique("e2e-user"), display_name="e2e user")
    session.add(user)
    await session.flush()
    role = None
    org = None
    if roleCode is not None:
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
    await session.refresh(user)
    return user, role, org


def _grant(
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


async def _replaceGrants(
    session: AsyncSession,
    ds: DataSource,
    *,
    subjectType: str,
    subjectId: int,
    tables: list[str | None],
) -> None:
    rows = (
        await session.execute(
            select(DataPermissionGrant).where(
                DataPermissionGrant.subject_type == subjectType,
                DataPermissionGrant.subject_id == subjectId,
                DataPermissionGrant.datasource_id == ds.id,
            )
        )
    ).scalars().all()
    for row in rows:
        await session.delete(row)
    for table in tables:
        session.add(
            DataPermissionGrant(
                subject_type=subjectType,
                subject_id=subjectId,
                datasource_id=ds.id,
                table_name=table,
            )
        )
    await session.commit()


class _Nl2SqlHost:
    """只承载 ``_adapterProvider``，让 ``UsageMixin._runQuery`` 可独立调用。

    ``_runQuery`` 就是 chat 主链路的 NL2SQL 执行段（``chat_usage.py``）：
    adapter 的 ``execute_read_only`` 首行即执行层守卫。
    """

    def __init__(self) -> None:
        self._adapterProvider = business_db_pool.get_adapter


async def _runNl2Sql(ds: DataSource, sql: str) -> list[dict[str, Any]]:
    host = _Nl2SqlHost()
    dto = SimpleNamespace(datasourceId=ds.id)
    pc = SimpleNamespace(ds=ds)
    return await UsageMixin._runQuery(host, pc, dto, sql)


def _seedClass(session: AsyncSession, table: str) -> None:
    session.add(
        OntologyClass(
            class_name=_unique("E2E_CLASS"),
            source_table=table,
            valid_from=None,
            valid_to=None,
        )
    )


# ---------------------------------------------------------------------------
# 1-2. NL2SQL 执行层：开开关拒绝 / 关开关通过（灰度 + 回滚）
# ---------------------------------------------------------------------------


async def test_nl2sql_denied_when_acl_enabled_and_only_porder_granted(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """[项 1] 开关开 + 只授权 PORDER ⇒ 查询 BPSUPPLIER 在执行前被拒（403）。"""
    async with _businessTable(dbSession):
        ds = await _mkSelfDatasource(dbSession, tableAclEnabled=True)
        user, role, _ = await _mkUser(dbSession, roleCode=_unique("e2e-analyst"))
        assert role is not None
        _grant(
            dbSession,
            ds,
            subjectType=GrantSubjectType.ROLE.value,
            subjectId=role.id,
            tables=["PORDER"],
        )
        await dbSession.commit()

        try:
            with _userScope(user, (role.code,)), pytest.raises(
                TableAccessDenied
            ) as exc:
                await _runNl2Sql(ds, "SELECT * FROM BPSUPPLIER")
        finally:
            await business_db_pool.dispose_adapter(ds.id)

    details = exc.value.details or {}
    assert details["code"] == "TABLE_ACCESS_DENIED"
    assert details["datasourceId"] == ds.id
    assert details["tables"] == ["BPSUPPLIER"]
    assert statusForError(exc.value) == 403
    # 拒绝发生在执行前：SQL 没有落到数据库（表存在但无行可读也不影响判定）
    assert "BPSUPPLIER" in str(exc.value)


async def test_nl2sql_passes_when_switch_off_same_source(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """[项 2 / 灰度回滚] 同源关开关 ⇒ 同查询通过，行为回到上线前。"""
    async with _businessTable(dbSession):
        ds = await _mkSelfDatasource(dbSession, tableAclEnabled=True)
        user, role, _ = await _mkUser(dbSession, roleCode=_unique("e2e-analyst"))
        assert role is not None
        _grant(
            dbSession,
            ds,
            subjectType=GrantSubjectType.ROLE.value,
            subjectId=role.id,
            tables=["PORDER"],
        )
        await dbSession.commit()

        # 写路径关开关（admin），与生产灰度回滚同一条路径。
        resp = await client.patch(
            f"/api/v1/datasources/{ds.id}/table-acl",
            headers=_ADMIN_HEADERS,
            json={"enabled": False},
        )
        assert resp.status_code == 204, resp.text
        await dbSession.refresh(ds)
        assert ds.table_acl_enabled is False

        try:
            with _userScope(user, (role.code,)):
                rows = await _runNl2Sql(
                    ds, "SELECT COUNT(*) AS c FROM bpsupplier"
                )
        finally:
            await business_db_pool.dispose_adapter(ds.id)

    assert rows == [{"c": 1}]


async def test_gray_switch_isolates_one_source(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """[灰度] 只有开了开关的源生效；另一源保持上线前行为（互不影响）。"""
    async with _businessTable(dbSession):
        enabledDs = await _mkSelfDatasource(dbSession, tableAclEnabled=True)
        legacyDs = await _mkSelfDatasource(dbSession, tableAclEnabled=False)
        user, role, _ = await _mkUser(dbSession, roleCode=_unique("e2e-analyst"))
        assert role is not None
        _grant(
            dbSession,
            enabledDs,
            subjectType=GrantSubjectType.ROLE.value,
            subjectId=role.id,
            tables=["PORDER"],
        )
        await dbSession.commit()

        try:
            with _userScope(user, (role.code,)):
                with pytest.raises(TableAccessDenied):
                    await _runNl2Sql(enabledDs, "SELECT * FROM BPSUPPLIER")
                rows = await _runNl2Sql(
                    legacyDs, "SELECT COUNT(*) AS c FROM bpsupplier"
                )
        finally:
            await business_db_pool.dispose_adapter(enabledDs.id)
            await business_db_pool.dispose_adapter(legacyDs.id)

    assert rows == [{"c": 1}]


# ---------------------------------------------------------------------------
# 3. Agent 工具层：execute_sql 工具错误 + list_tables 不含禁表
# ---------------------------------------------------------------------------


async def test_agent_execute_sql_and_list_tables_respect_table_acl(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """[项 3] ``execute_sql`` 查禁表 ⇒ 工具错误；``list_tables`` 不含禁表。"""
    ds = await _mkSelfDatasource(dbSession, tableAclEnabled=True)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("e2e-analyst"))
    assert role is not None
    _grant(
        dbSession,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=["ORDER_HEADER"],
    )
    _seedClass(dbSession, "ORDER_HEADER")
    _seedClass(dbSession, "BPSUPPLIER")
    await dbSession.commit()

    # ① list_tables（体验层）：只返回授权表
    listResult = await dispatch_tool_call(
        ToolCall(id="t-list", name="list_tables", args={}),
        session=dbSession,
        userId=user.id,
        roles=(role.code,),
        datasourceId=ds.id,
    )
    assert not listResult.is_error
    tables = json.loads(listResult.content)["tables"]
    assert "ORDER_HEADER" in tables
    assert "BPSUPPLIER" not in tables

    # ② execute_sql（活路径：_dispatchSingleTool → 业务 adapter → 执行层守卫）
    traceSteps: list[dict[str, Any]] = []
    adapter = business_db_pool.get_adapter(ds.id, ds)
    try:
        with _userScope(user, (role.code,)):
            message = await _dispatchSingleTool(
                tc=ToolCall(
                    id="t-exec", name="execute_sql",
                    args={"sql": "SELECT * FROM BPSUPPLIER"},
                ),
                session=dbSession,
                executor=adapter,
                datasourceId=ds.id,
                userId=user.id,
                roles=(role.code,),
                trace_steps=traceSteps,
            )
    finally:
        await business_db_pool.dispose_adapter(ds.id)

    content = str(message.content)
    assert "TableAccessDenied" in content
    assert "BPSUPPLIER" in content
    assert traceSteps[0]["status"] == "error"
    assert traceSteps[0]["tool"] == "execute_sql"


# ---------------------------------------------------------------------------
# 4. 确定性路径：待到货跟踪 HTTP 403 且错误含表名
# ---------------------------------------------------------------------------


async def test_deterministic_pending_delivery_denied_with_table_name(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """[项 4] 待到货跟踪（确定性 SQL）引用禁表 ⇒ HTTP 403，错误体含表名。"""
    await _seedThbiDataSource(dbSession)
    await _seedClassWithBinding(
        dbSession,
        className="DWD_PURCHASE_ORDER_DTL",
        propertyColumns=_ORDER_COLUMNS,
        sourceTable="DWD_PURCHASE_ORDER_DTL",
    )
    await _seedClassWithBinding(
        dbSession,
        className="DWD_GOODS_RECEIPT_DTL",
        propertyColumns=_RECEIPT_COLUMNS,
        sourceTable="DWD_GOODS_RECEIPT_DTL",
    )
    thbi = (
        await dbSession.execute(select(DataSource).where(DataSource.id == 1))
    ).scalar_one()
    # THBI 夹具的密文是占位串；get_adapter 在守卫**之前**就解密 ⇒ 换成合法密文
    # （守卫拒绝前不会真的连 Oracle）。
    thbi.password_encrypted = encryptApiKey("placeholder")
    thbi.table_acl_enabled = True
    user, _, _ = await _mkUser(dbSession)
    _grant(
        dbSession,
        thbi,
        subjectType=GrantSubjectType.USER.value,
        subjectId=user.id,
        tables=["PORDER"],
    )
    await dbSession.commit()

    headers = {"X-User-Id": user.username}
    try:
        resp = await client.get(
            "/api/v1/procurement/pending-delivery/summary", headers=headers
        )
    finally:
        await business_db_pool.dispose_adapter(1)

    assert resp.status_code == 403, resp.text
    body = resp.json()
    assert body["details"]["code"] == "TABLE_ACCESS_DENIED"
    assert body["details"]["datasourceId"] == 1
    denied = body["details"]["tables"]
    assert "DWD_PURCHASE_ORDER_DTL" in denied
    assert "DWD_GOODS_RECEIPT_DTL" in denied


# ---------------------------------------------------------------------------
# 5. 三主体并集
# ---------------------------------------------------------------------------


async def test_three_subject_union_grants_access_without_override(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """[项 5] USER / ROLE / ORGANIZATION 任一授权即可访问，且并集互不覆盖。"""
    ds = await _mkSelfDatasource(dbSession, tableAclEnabled=True)

    async def _allowed(user: User, sql: str) -> None:
        with _userScope(user):
            await assertTablesAllowed(
                session=dbSession, datasourceId=ds.id, sql=sql
            )

    # ① USER 单主体授权
    userOnly, _, _ = await _mkUser(dbSession)
    _grant(
        dbSession, ds,
        subjectType=GrantSubjectType.USER.value,
        subjectId=userOnly.id, tables=["PORDER"],
    )
    await dbSession.commit()
    await _allowed(userOnly, "SELECT * FROM PORDER")

    # ② ROLE 单主体授权
    userByRole, role, _ = await _mkUser(
        dbSession, roleCode=_unique("e2e-role")
    )
    assert role is not None
    _grant(
        dbSession, ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id, tables=["PORDER"],
    )
    await dbSession.commit()
    await _allowed(userByRole, "SELECT * FROM PORDER")

    # ③ ORGANIZATION 单主体授权
    userByOrg, _, org = await _mkUser(dbSession, orgCode="e2e-org")
    assert org is not None
    _grant(
        dbSession, ds,
        subjectType=GrantSubjectType.ORGANIZATION.value,
        subjectId=org.id, tables=["PORDER"],
    )
    await dbSession.commit()
    await _allowed(userByOrg, "SELECT * FROM PORDER")

    # ④ 并集：ROLE 授 BPSUPPLIER + USER 授 PORDER ⇒ 两者都可达（用户授权不覆盖角色）
    unionUser, unionRole, _ = await _mkUser(
        dbSession, roleCode=_unique("e2e-union-role")
    )
    assert unionRole is not None
    _grant(
        dbSession, ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=unionRole.id, tables=["BPSUPPLIER"],
    )
    _grant(
        dbSession, ds,
        subjectType=GrantSubjectType.USER.value,
        subjectId=unionUser.id, tables=["PORDER"],
    )
    await dbSession.commit()

    access = await getDataPermissionService().resolveEffective(
        dbSession, user_id=unionUser.id, datasource_id=ds.id
    )
    assert access.fullAccess is False
    assert access.tables == frozenset({"PORDER", "BPSUPPLIER"})
    await _allowed(unionUser, "SELECT * FROM PORDER")
    await _allowed(unionUser, "SELECT * FROM BPSUPPLIER")

    # ⑤ set-replace 用户授权为 PORDER_ITEM ⇒ 角色的 BPSUPPLIER 不被覆盖
    await _replaceGrants(
        dbSession, ds,
        subjectType=GrantSubjectType.USER.value,
        subjectId=unionUser.id, tables=["PORDER_ITEM"],
    )
    getDataPermissionService().clearCache()
    access2 = await getDataPermissionService().resolveEffective(
        dbSession, user_id=unionUser.id, datasource_id=ds.id
    )
    assert access2.tables == frozenset({"PORDER_ITEM", "BPSUPPLIER"})
    await _allowed(unionUser, "SELECT * FROM BPSUPPLIER")
    await _allowed(unionUser, "SELECT * FROM PORDER_ITEM")


# ---------------------------------------------------------------------------
# 6. L0：列表不过滤 + 会话创建 403
# ---------------------------------------------------------------------------


async def test_invisible_datasource_absent_from_list_and_chat_403(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """[项 6] 不可见数据源 ⇒ 列表不含 + chat（会话创建）403。"""
    ds = await _mkSelfDatasource(
        dbSession, tableAclEnabled=False, visibleRoles="buyer"
    )
    user, _, _ = await _mkUser(dbSession, roleCode="e2e-viewer")
    headers = {"X-User-Id": user.username}

    listing = await client.get("/api/v1/datasources", headers=headers)
    assert listing.status_code == 200, listing.text
    names = {item["id"] for item in listing.json()}
    assert ds.id not in names

    # 会话创建（chat 入口）在进入 NL2SQL 前就拒绝
    resp = await client.post(
        "/api/v1/chat",
        headers=headers,
        json={
            "sessionId": _unique("e2e-session"),
            "question": "BPSUPPLIER 表有多少行",
            "datasourceId": ds.id,
        },
    )
    assert resp.status_code == 403, resp.text
    body = resp.json()
    assert body["details"]["code"] == "DATASOURCE_ACCESS_DENIED"


# ---------------------------------------------------------------------------
# 7. 元数据库不可用 ⇒ 503（fail-closed）
# ---------------------------------------------------------------------------


class _BrokenSession:
    """元数据库读取抛错的作用域替身（brief 允许的"连接失败会话"近似）。"""

    async def execute(self, *_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("metadata db down")

    async def get(self, *_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("metadata db down")


class _BrokenSessionContext:
    async def __aenter__(self) -> _BrokenSession:
        return _BrokenSession()

    async def __aexit__(self, *_exc: Any) -> bool:
        return False


def _brokenSessionFactory() -> _BrokenSessionContext:
    return _BrokenSessionContext()


async def test_metadata_db_unavailable_fails_closed_503(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[项 7] 元数据库断开 ⇒ TableAclUnavailable（503），绝不放行。"""
    ds = await _mkSelfDatasource(dbSession, tableAclEnabled=True)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("e2e-analyst"))
    assert role is not None
    _grant(
        dbSession, ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id, tables=["PORDER"],
    )
    await dbSession.commit()

    # 守卫自行开短会话读授权 ⇒ 注入一个 execute 必抛的 factory
    monkeypatch.setattr(
        "app.services.data_access_guard.getSessionFactory",
        _brokenSessionFactory,
    )
    try:
        with _userScope(user, (role.code,)), pytest.raises(
            TableAclUnavailable
        ) as exc:
            await _runNl2Sql(ds, "SELECT * FROM PORDER")
    finally:
        await business_db_pool.dispose_adapter(ds.id)

    assert statusForError(exc.value) == 503
    assert "元数据库读取失败" in str(exc.value)


# ---------------------------------------------------------------------------
# 8. 撤销授权 ≤ 60s：写路径 clearCache 后**立即**拒绝
# ---------------------------------------------------------------------------


async def test_revocation_is_immediate_after_write_path_clear_cache(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """[项 8] 写路径撤销后立即生效（刷新缓存）；TTL 不再是 60s 旧窗口。"""
    ds = await _mkSelfDatasource(dbSession, tableAclEnabled=True)
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("e2e-analyst"))
    assert role is not None
    _grant(
        dbSession, ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id, tables=["BPSUPPLIER"],
    )
    await dbSession.commit()

    # 先走一次判定 ⇒ 授权集进入进程内缓存
    with _userScope(user, (role.code,)):
        await assertTablesAllowed(
            session=dbSession, datasourceId=ds.id, sql="SELECT * FROM BPSUPPLIER"
        )

    # 写路径 set-replace 清空该角色授权 ⇒ commitGrantWrite 内 clearCache()
    resp = await client.put(
        f"{_BASE_PERMISSIONS}/roles/{role.id}",
        headers=_ADMIN_HEADERS,
        json={"datasourceId": ds.id, "tables": []},
    )
    assert resp.status_code == 204, resp.text

    # 立即（无 sleep）再判定 ⇒ 必须拒绝
    with _userScope(user, (role.code,)), pytest.raises(TableAccessDenied):
        await assertTablesAllowed(
            session=dbSession, datasourceId=ds.id, sql="SELECT * FROM BPSUPPLIER"
        )

    # P0-07 T08：禁止恢复 60s 旧授权窗口；缓存绑定版本 + 短 TTL。
    assert DEFAULT_CACHE_TTL_SECONDS < 5.0
