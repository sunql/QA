"""Agent 工具层身份贯通 + 元数据库边界（spec §5.4 / §9）。

覆盖：
1. HTTP 依赖 ``getDataAccessScope`` 把 ``CurrentUser`` 写成 ``RequestScope``
   （``user_id = dbUserId``，不是字符串用户名）；
2. ``list_tables`` / ``describe_table`` 按用户在该数据源的有效授权过滤；
3. 元数据库路径（``execute_sql`` / ``sample_rows``）拒绝非元数据库自有表
   （本地 seed 的 ``PORDER`` 副本 ⇒ ``TABLE_NOT_IN_DATASOURCE``），
   平台自有表（``menu_config``）放行；
4. ``_dispatchSingleTool`` → ``dispatch_tool_call`` 身份参数透传；
5. ``run_agent_loop`` 把身份写进 loop 状态并送达工具层；
6. 采购工具用 run 选定的数据源 adapter（datasourceId 一致）。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getDataAccessScope
from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.models import (
    DataPermissionGrant,
    DataSource,
    OntologyClass,
    Role,
    User,
    UserRole,
)
from app.infrastructure.llm.base_client import ToolCall
from app.infrastructure.request_scope import currentScope
from app.infrastructure.security.crypto import encryptApiKey
from app.services import agent_runtime_service, agent_tools_nl2sql
from app.services.agent_runtime_service import (
    AgentRuntimeService,
    _dispatchSingleTool,
)
from app.services.agent_tool_types import AgentToolContext
from app.services.agent_tools_nl2sql import dispatch_tool_call
from app.services.agent_tools_procurement import quotationQueryHandler
from app.services.data_permission_service import getDataPermissionService

pytestmark = pytest.mark.asyncio


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


@pytest.fixture(autouse=True)
def _clearPermissionCache() -> Iterator[None]:
    """进程内 TTL 缓存是单例；每用例清空，避免跨用例授权串味。"""
    getDataPermissionService().clearCache()
    yield
    getDataPermissionService().clearCache()


async def _mkDataSource(
    session: AsyncSession, *, tableAclEnabled: bool
) -> DataSource:
    ds = DataSource(
        name=_unique("agent-acl-ds"),
        type=DataSourceType.POSTGRESQL,
        host="localhost",
        port=5432,
        database_name="qa_metadata_test",
        username="tester",
        password_encrypted=encryptApiKey("secret"),
        table_acl_enabled=tableAclEnabled,
    )
    session.add(ds)
    await session.commit()
    await session.refresh(ds)
    return ds


async def _mkUser(
    session: AsyncSession, *, roleCode: str
) -> tuple[User, Role]:
    user = User(username=_unique("agent-acl-user"), display_name="acl user")
    role = Role(code=roleCode, name=roleCode)
    session.add_all([user, role])
    await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))
    await session.commit()
    await session.refresh(user)
    await session.refresh(role)
    return user, role


def _grantTables(
    session: AsyncSession,
    ds: DataSource,
    *,
    role: Role,
    tables: list[str | None],
) -> None:
    for table in tables:
        session.add(
            DataPermissionGrant(
                subject_type=GrantSubjectType.ROLE.value,
                subject_id=role.id,
                datasource_id=ds.id,
                table_name=table,
            )
        )


def _seedClass(session: AsyncSession, table: str) -> None:
    session.add(
        OntologyClass(
            class_name=_unique("ACL_CLASS"),
            source_table=table,
            valid_from=None,
            valid_to=None,
        )
    )


# ---------------------------------------------------------------------------
# 1. HTTP 依赖：CurrentUser → RequestScope
# ---------------------------------------------------------------------------


async def test_data_access_scope_dependency_uses_db_user_id() -> None:
    """依赖写入 user 作用域；``user_id`` 必须是 dbUserId（int），roles 透传。"""
    user = CurrentUser(
        userId="someone@example.com", roles=("analyst",), dbUserId=42
    )
    dependency = getDataAccessScope(user=user)
    await dependency.__anext__()
    try:
        scope = currentScope()
        assert scope is not None
        assert scope.scope_kind == "user"
        assert scope.user_id == 42
        assert scope.role_codes == ("analyst",)
        assert scope.datasource_id is None
    finally:
        await dependency.aclose()

    # 退出后还原到 conftest 的 system 作用域（依赖只覆盖请求生命周期）
    scope = currentScope()
    assert scope is not None and scope.scope_kind == "system"


# ---------------------------------------------------------------------------
# 2. 读工具按授权过滤（体验层；执行层守卫仍是边界）
# ---------------------------------------------------------------------------


async def test_agent_list_tables_excludes_unauthorized(
    dbSession: AsyncSession,
) -> None:
    """受限用户 ⇒ list_tables 不返回未授权的本体表。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    user, role = await _mkUser(dbSession, roleCode=_unique("analyst"))
    _grantTables(dbSession, ds, role=role, tables=["ORDER_HEADER"])
    _seedClass(dbSession, "ORDER_HEADER")
    _seedClass(dbSession, "SUPPLIER_MASTER")
    await dbSession.commit()

    result = await dispatch_tool_call(
        ToolCall(id="t1", name="list_tables", args={}),
        session=dbSession,
        userId=user.id,
        roles=("analyst",),
        datasourceId=ds.id,
    )
    assert not result.is_error
    tables = json.loads(result.content)["tables"]
    assert tables == ["ORDER_HEADER"]


async def test_agent_list_tables_unfiltered_when_acl_disabled(
    dbSession: AsyncSession,
) -> None:
    """``table_acl_enabled=false`` ⇒ 与上线前一致，不按授权过滤。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=False)
    user, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    _seedClass(dbSession, "ORDER_HEADER")
    _seedClass(dbSession, "SUPPLIER_MASTER")
    await dbSession.commit()

    result = await dispatch_tool_call(
        ToolCall(id="t2", name="list_tables", args={}),
        session=dbSession,
        userId=user.id,
        roles=("analyst",),
        datasourceId=ds.id,
    )
    tables = json.loads(result.content)["tables"]
    # 测试库可能带有其它 seed 本体行：只断言本次种下的两张表都在（未被过滤）
    assert {"ORDER_HEADER", "SUPPLIER_MASTER"} <= set(tables)


async def test_agent_describe_table_denies_unauthorized(
    dbSession: AsyncSession,
) -> None:
    """describe_table 对未授权表返回 TABLE_ACCESS_DENIED（is_error，不中断 run）。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    user, role = await _mkUser(dbSession, roleCode=_unique("analyst"))
    _grantTables(dbSession, ds, role=role, tables=["ORDER_HEADER"])
    _seedClass(dbSession, "ORDER_HEADER")
    _seedClass(dbSession, "SUPPLIER_MASTER")
    await dbSession.commit()

    result = await dispatch_tool_call(
        ToolCall(
            id="t3", name="describe_table", args={"table_name": "SUPPLIER_MASTER"}
        ),
        session=dbSession,
        userId=user.id,
        roles=("analyst",),
        datasourceId=ds.id,
    )
    assert result.is_error
    body = json.loads(result.content)
    assert body["error"] == "TABLE_ACCESS_DENIED"
    assert body["tables"] == ["SUPPLIER_MASTER"]


# ---------------------------------------------------------------------------
# 3. 元数据库边界（§5.4）
# ---------------------------------------------------------------------------


async def test_agent_execute_sql_rejects_business_table_in_metadata_db(
    dbSession: AsyncSession,
) -> None:
    """PORDER 是元数据库里的 seed 业务表副本（非 ORM 自有表）⇒ 拒绝。"""
    result = await dispatch_tool_call(
        ToolCall(
            id="t4", name="execute_sql", args={"sql": 'SELECT * FROM "PORDER"'}
        ),
        session=dbSession,
    )
    assert result.is_error
    body = json.loads(result.content)
    assert body["error"] == "TABLE_NOT_IN_DATASOURCE"
    assert body["tables"] == ["PORDER"]


async def test_agent_execute_sql_allows_metadata_own_table(
    dbSession: AsyncSession,
) -> None:
    """menu_config 是元数据库自有表（ORM 建模）⇒ 放行。"""
    result = await dispatch_tool_call(
        ToolCall(
            id="t5", name="execute_sql", args={"sql": "SELECT * FROM menu_config"}
        ),
        session=dbSession,
    )
    assert not result.is_error
    body = json.loads(result.content)
    assert "columns" in body


async def test_agent_execute_sql_without_table_reference_is_allowed(
    dbSession: AsyncSession,
) -> None:
    """``SELECT 1`` 不引用表 ⇒ 元数据库边界不拦。"""
    result = await dispatch_tool_call(
        ToolCall(id="t6", name="execute_sql", args={"sql": "SELECT 1 AS a"}),
        session=dbSession,
    )
    assert not result.is_error


async def test_agent_sample_rows_rejects_business_table_in_metadata_db(
    dbSession: AsyncSession,
) -> None:
    """sample_rows 也在元数据库路径上：PORDER ⇒ TABLE_NOT_IN_DATASOURCE。"""
    result = await dispatch_tool_call(
        ToolCall(
            id="t7", name="sample_rows", args={"table_name": "PORDER", "limit": 3}
        ),
        session=dbSession,
    )
    assert result.is_error
    body = json.loads(result.content)
    assert body["error"] == "TABLE_NOT_IN_DATASOURCE"


# ---------------------------------------------------------------------------
# 4-5. L4 Agent Loop 身份贯通
# ---------------------------------------------------------------------------


async def test_dispatch_single_tool_threads_identity(monkeypatch) -> None:
    """``_dispatchSingleTool`` 必须把 userId/roles/datasourceId 传给 dispatcher。"""
    captured: dict[str, Any] = {}

    async def fakeDispatch(tc, *, session, pinnedReleaseId=None, **identity):
        captured.update(identity)
        captured["name"] = tc.name
        return agent_tools_nl2sql.ToolResult(
            tool_call_id=tc.id, name=tc.name, content=json.dumps({"tables": []})
        )

    monkeypatch.setattr(agent_runtime_service, "dispatch_tool_call", fakeDispatch)

    tc = ToolCall(id="tc1", name="list_tables", args={})
    await _dispatchSingleTool(
        tc=tc,
        session=None,
        executor=None,
        userId=7,
        roles=("analyst",),
        datasourceId=3,
    )
    assert captured["name"] == "list_tables"
    assert captured["userId"] == 7
    assert captured["roles"] == ("analyst",)
    assert captured["datasourceId"] == 3


class _FakeLlmStep:
    def __init__(self, tool_calls=None, content=None):
        self.tool_calls = tool_calls or []
        self.content = content
        self.usage = None
        self.model = "fake"


class _FakeLlm:
    def __init__(self, responses) -> None:
        self._responses = list(responses)

    async def complete_with_tools(self, **kwargs):  # noqa: ARG002
        return self._responses.pop(0)


async def test_run_agent_loop_threads_identity_to_tools(monkeypatch) -> None:
    """``run_agent_loop`` 的 userId/roles/datasourceId 送达工具层（不是字符串 user_id）。"""
    captured: dict[str, Any] = {}

    async def fakeDispatch(tc, *, session, pinnedReleaseId=None, **identity):
        captured.update(identity)
        return agent_tools_nl2sql.ToolResult(
            tool_call_id=tc.id, name=tc.name, content=json.dumps({"tables": []})
        )

    monkeypatch.setattr(agent_runtime_service, "dispatch_tool_call", fakeDispatch)

    llm = _FakeLlm(
        [
            _FakeLlmStep(
                tool_calls=[
                    ToolCall(id="c1", name="list_tables", args={})
                ]
            ),
            _FakeLlmStep(content="done"),
        ]
    )
    result = await AgentRuntimeService().run_agent_loop(
        session=None,
        user_id="someone@example.com",  # 审计日志用字符串用户名
        question="有哪些表",
        llm_client=llm,
        executor=None,
        ontology=None,
        userId=7,
        roles=("analyst",),
        datasourceId=3,
    )
    assert result.terminated_reason == "answered"
    assert captured["userId"] == 7
    assert captured["roles"] == ("analyst",)
    assert captured["datasourceId"] == 3


# ---------------------------------------------------------------------------
# 6. 采购工具：run 选定的数据源即 adapter 的数据源
# ---------------------------------------------------------------------------


async def test_procurement_tool_uses_run_datasource_id(
    dbSession: AsyncSession, monkeypatch
) -> None:
    """ctx.datasource ⇒ adapterFor(ds.id, ds)，返回体 datasourceId 与 run 记录一致。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=False)
    captured: dict[str, Any] = {}

    class _FakeAdapter:
        async def execute_read_only(self, sql):  # noqa: ARG002
            return [
                {
                    "SUPPLIER_CODE": "S1",
                    "ITEM_CODE": "I1",
                    "SEG_YEAR": 2026,
                    "UNIT_PRICE_EX_TAX": 10,
                    "SEG_START_DATE": None,
                    "SEG_END_DATE": None,
                    "CURRENCY_CODE": "CNY",
                    "UOM": "UN",
                }
            ]

    def fakeAdapterFor(dsId: int, datasource: DataSource):
        captured["dsId"] = dsId
        return _FakeAdapter()

    monkeypatch.setattr(
        "app.services.agent_tools_procurement._adapterFor", fakeAdapterFor
    )

    ctx = AgentToolContext(datasource=ds)
    result = await quotationQueryHandler(
        dbSession, {"supplierKey": "S1", "limit": 5}, ctx
    )
    assert captured["dsId"] == ds.id
    assert result.data["datasourceId"] == ds.id


# ---------------------------------------------------------------------------
# 7. 元数据库边界加固（F2 / F8）：含凭据的表 + 解析失败
# ---------------------------------------------------------------------------

#: 含凭据的平台表（口令哈希 / 会话令牌 / 加密口令 / API Key / 分享令牌 / 租约令牌）。
CREDENTIAL_TABLES: tuple[str, ...] = (
    "users",
    "user_sessions",
    "data_source",
    "embedding_provider",
    "llm_config",
    "evaluation_report_share",
    "document_processing_job",
    "system_config",
    # 含用户内容 / 授权配置（无凭据列，但同样不得让 Agent 读）
    "session_message",
    "audit_log",
    "data_permission_grant",
)


@pytest.mark.parametrize("table", CREDENTIAL_TABLES)
async def test_metadata_boundary_rejects_credential_tables(
    dbSession: AsyncSession, table: str
) -> None:
    """含凭据的平台表 ⇒ 拒绝。

    平台自有 ≠ 可让 Agent 读：``users`` 存口令哈希、``data_source`` 存加密
    业务库口令、``embedding_provider`` / ``llm_config`` 存加密 API Key ⇒
    ``SELECT * FROM users`` 等于把凭据摘要喂给 LLM（复审 I2）。
    """
    result = await dispatch_tool_call(
        ToolCall(
            id=f"cred-{table}",
            name="execute_sql",
            args={"sql": f"SELECT * FROM {table}"},
        ),
        session=dbSession,
    )
    assert result.is_error
    body = json.loads(result.content)
    assert body["error"] == "TABLE_NOT_IN_DATASOURCE"
    assert body["tables"] == [table.upper()]


async def test_credential_deny_list_covers_every_credential_column_table() -> None:
    """守卫：任何含凭据列的表都必须进 deny-list ⇒ 新表加凭据列时本测试红。

    这是「清单不会悄悄过期」的保证：deny-list 是手写的，探测器是按列名特征
    机械反查 ORM 元数据的，两者对不上就是漏网。
    """
    from app.domain.models import Base
    from app.services.agent_tool_metadata_boundary import (
        CREDENTIAL_COLUMN_MARKERS,
        CREDENTIAL_OWN_TABLES,
    )

    offending: set[str] = set()
    for name, table in Base.metadata.tables.items():
        for column in table.columns:
            if any(marker.search(column.name) for marker in CREDENTIAL_COLUMN_MARKERS):
                offending.add(name.upper())
                break

    assert offending, "探测器失灵：ORM 里已经没有任何凭据列了（正则需要更新）"
    assert offending <= CREDENTIAL_OWN_TABLES, (
        f"这些表含凭据列但不在 deny-list 里：{sorted(offending - CREDENTIAL_OWN_TABLES)}"
    )


async def test_metadata_boundary_parse_failure_is_structured_rejection(
    dbSession: AsyncSession,
) -> None:
    """SQL 无法解析 ⇒ 结构化 ``TABLE_NOT_IN_DATASOURCE``（fail-closed，绝不放行）。

    解析不出来 ⇒ 不可能证明它只引用了白名单表 ⇒ 按拒绝处理，且错误码形态与
    「表不在白名单」完全一致（LLM 侧只需认一个码）。
    """
    result = await dispatch_tool_call(
        ToolCall(
            id="parse-fail-1",
            name="execute_sql",
            args={"sql": "SELECT * FROM ((("},
        ),
        session=dbSession,
    )
    assert result.is_error
    body = json.loads(result.content)
    assert body["error"] == "TABLE_NOT_IN_DATASOURCE"


# ---------------------------------------------------------------------------
# 8. sample_rows 的 limit 归一（F6）
# ---------------------------------------------------------------------------


async def test_normalize_sample_rows_limit_bounds_llm_input() -> None:
    """LLM 给的 ``limit`` 必须归一成有界 int —— 原样插进 SQL 等于执行 LLM 字符串。"""
    from app.services.agent_tool_sample_query import (
        SAMPLE_ROWS_DEFAULT_LIMIT,
        SAMPLE_ROWS_MAX_LIMIT,
        normalizeSampleRowsLimit,
    )

    assert normalizeSampleRowsLimit(7) == 7
    assert normalizeSampleRowsLimit("7") == 7
    assert normalizeSampleRowsLimit(None) == SAMPLE_ROWS_DEFAULT_LIMIT
    assert normalizeSampleRowsLimit("abc") == SAMPLE_ROWS_DEFAULT_LIMIT
    assert normalizeSampleRowsLimit("5; DROP TABLE x") == SAMPLE_ROWS_DEFAULT_LIMIT
    assert normalizeSampleRowsLimit(0) == SAMPLE_ROWS_DEFAULT_LIMIT
    assert normalizeSampleRowsLimit(-3) == SAMPLE_ROWS_DEFAULT_LIMIT
    assert normalizeSampleRowsLimit(True) == SAMPLE_ROWS_DEFAULT_LIMIT
    assert normalizeSampleRowsLimit(10**9) == SAMPLE_ROWS_MAX_LIMIT


async def test_sample_rows_boundary_and_execution_use_the_same_sql(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """边界校验的 SQL 与执行的 SQL 必须是同一份 ⇒ ``limit`` 夹带不了表名。

    旧实现校验的是 ``SELECT * FROM {table}``，执行的却是
    ``SELECT * FROM {table} FETCH FIRST {limit} ROWS ONLY`` ⇒ ``limit`` 在
    校验范围之外（复审 I6）。
    """
    from app.services.agent_tool_sample_query import (
        SAMPLE_ROWS_DEFAULT_LIMIT,
        buildSampleRowsSql,
    )

    checked: list[str] = []
    original = agent_tools_nl2sql.assertMetadataTableAllowed

    def spy(sql: str) -> None:
        checked.append(sql)
        return original(sql)

    monkeypatch.setattr(agent_tools_nl2sql, "assertMetadataTableAllowed", spy)
    _seedClass(dbSession, "menu_config")
    await dbSession.commit()

    result = await dispatch_tool_call(
        ToolCall(
            id="limit-1",
            name="sample_rows",
            args={"table_name": "menu_config", "limit": "5; DROP TABLE x"},
        ),
        session=dbSession,
    )
    assert not result.is_error, result.content
    # 归一后的 SQL：limit 回落默认值，且**只有这一份**被校验
    assert checked == [buildSampleRowsSql("menu_config", SAMPLE_ROWS_DEFAULT_LIMIT)]
    assert "DROP" not in checked[0].upper()
    body = json.loads(result.content)
    assert body["limit"] == SAMPLE_ROWS_DEFAULT_LIMIT


# ---------------------------------------------------------------------------
# 9. 身份缺失 ⇒ 拒绝一切（F3）
# ---------------------------------------------------------------------------


async def test_agent_list_tables_denies_all_when_identity_missing(
    dbSession: AsyncSession,
) -> None:
    """数据源开了表 ACL 但调用方身份缺失 ⇒ 拒绝一切表（fail-closed）。

    旧实现回落成「不过滤」⇒ stub 匿名请求能拿到全量本体表名（复审 I3）。
    """
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    _seedClass(dbSession, "ORDER_HEADER")
    await dbSession.commit()

    result = await dispatch_tool_call(
        ToolCall(id="no-id-1", name="list_tables", args={}),
        session=dbSession,
        userId=None,
        roles=(),
        datasourceId=ds.id,
    )
    assert not result.is_error
    assert json.loads(result.content)["tables"] == []


async def test_agent_list_tables_unfiltered_when_identity_missing_and_acl_off(
    dbSession: AsyncSession,
) -> None:
    """``table_acl_enabled=false`` ⇒ 不过滤（与上线前一致），身份缺失不改变这点。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=False)
    _seedClass(dbSession, "ORDER_HEADER")
    await dbSession.commit()

    result = await dispatch_tool_call(
        ToolCall(id="no-id-2", name="list_tables", args={}),
        session=dbSession,
        userId=None,
        roles=(),
        datasourceId=ds.id,
    )
    tables = json.loads(result.content)["tables"]
    assert "ORDER_HEADER" in tables


# ---------------------------------------------------------------------------
# 10. 活路径归属：execute_sql 走业务 adapter，不是元数据库边界（复审 I1）
# ---------------------------------------------------------------------------


async def test_live_execute_sql_path_uses_business_adapter(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """活路径（``_dispatchSingleTool`` → ``execute_sql``）走**业务 adapter**。

    复审 I1 查明：``dispatch_tool_call`` 里的元数据库边界在生产**不可达** ——
    ``_dispatchSingleTool`` 先拦截 ``execute_sql`` 改走业务 adapter。⇒ 活路径上
    的表级边界是 **Task 3 的执行层守卫**（``business_db_pool.execute_read_only``
    首行的 ``_assertTableAccessPreflight``），不是元数据库白名单。

    本用例把这条归属钉死：业务 SQL **不得**经过元数据库边界。
    """
    executed: list[str] = []

    class _FakeExecutor:
        async def execute_read_only(self, sql: str, **_kwargs: Any) -> list[dict]:
            executed.append(sql)
            return [{"a": 1}]

    async def _mustNotReachMetadataBoundary(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("活路径不应进入 dispatch_tool_call（那是元数据库 API 面）")

    monkeypatch.setattr(
        agent_runtime_service, "dispatch_tool_call", _mustNotReachMetadataBoundary
    )

    message = await _dispatchSingleTool(
        tc=ToolCall(
            id="live-1",
            name="execute_sql",
            args={"sql": "SELECT * FROM PORDER"},
        ),
        session=dbSession,
        executor=_FakeExecutor(),
        datasourceId=1,
    )

    assert executed == ["SELECT * FROM PORDER"]
    assert not getattr(message, "is_error", False)


async def test_live_business_adapter_carries_the_run_datasource_id(
    dbSession: AsyncSession,
) -> None:
    """业务 adapter 必须自持 run 的 datasourceId —— 执行层守卫据此判定授权集。

    守卫在 adapter 上按 ``adapter.datasourceId`` 取授权集（Task 3）⇒ 传错 id
    等于查错源的授权集（计划陷阱 4）。这里钉住 ``get_adapter`` 的绑定关系。
    """
    from app.infrastructure.business_db_pool import get_adapter

    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    adapter = get_adapter(ds.id, ds)
    try:
        assert adapter.datasourceId == ds.id
    finally:
        from app.infrastructure.business_db_pool import dispose_adapter

        await dispose_adapter(ds.id)
