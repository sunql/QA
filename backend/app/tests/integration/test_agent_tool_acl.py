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
