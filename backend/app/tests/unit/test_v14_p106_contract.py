"""P1-06 · V1.4 统一工具协议与执行上下文契约测试（C01/C02/C09 + T02 冻结）。

纯逻辑 + 内存替身（不触数据库）。真实 PostgreSQL 的租约 / 恢复 / 取消 /
越权 / MCP 证据见：
- ``app/tests/integration/test_agent_orchestration_worker_claim.py``（C05/C06）
- ``app/tests/integration/test_agent_orchestration_runner_recovery*.py``（C07）
- ``app/tests/integration/test_agent_runtime_api.py``（C03/C09）
- ``app/tests/integration/test_mcp_server.py`` / ``test_mcp_auth.py``（C08）
- ``app/tests/unit/test_agent_orchestration_validation.py``（C02）
- ``app/tests/unit/test_agent_orchestration_tool_executor.py``（C03/C04）
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import FrozenInstanceError
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.domain.enums import AgentPermission, AgentStatus
from app.domain.exceptions import ConflictError, ValidationError
from app.domain.models import AgentAccessPolicy, AgentDefinition
from app.services.agent_orchestration_validation import (
    MAX_TOOL_ARGUMENT_STRING_CHARS,
    MAX_TOOL_ARGUMENTS_CHARS,
    validateToolArguments,
)
from app.services.agent_runtime_service import (
    AgentRuntimeService,
    _dispatchSingleTool,
)
from app.services.agent_tool_config_registry import AgentToolConfigRegistry
from app.services.agent_tool_types import (
    AgentTool,
    AgentToolContext,
    ToolDefinition,
    ToolErrorCode,
    ToolResult,
    toolDefinitionOf,
)
from app.services.agent_tools import AgentToolAssembly


async def _handler(session, args, ctx):  # noqa: ARG001
    return ToolResult(data={"ok": True}, answer="ok")


def _tool(**overrides) -> AgentTool:
    values: dict = {
        "name": "wiki_search",
        "description": "search wiki",
        "data_object": "WIKI_PAGE",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "additionalProperties": False,
        },
        "arg_extractor": lambda raw: {"query": raw},
        "handler": _handler,
    }
    values.update(overrides)
    return AgentTool(**values)


# ---------------------------------------------------------------------------
# C01 · 统一 ToolDefinition / Result 协议字段
# ---------------------------------------------------------------------------


def test_agentTool_protocol_defaults_are_read_only_and_backward_compatible() -> None:
    """既有构造点（不传新字段）保持只读默认 + 新字段有安全默认值。"""
    tool = _tool()

    assert tool.read_only is True
    assert tool.timeout_seconds is None
    assert tool.max_cost_usd is None
    assert tool.version is None


def test_agentTool_protocol_fields_accept_version_readonly_timeout_budget() -> None:
    tool = _tool(
        version=7,
        read_only=True,
        timeout_seconds=2.5,
        max_cost_usd=0.25,
    )

    assert tool.name == "wiki_search"
    assert tool.version == 7
    assert tool.read_only is True
    assert tool.timeout_seconds == 2.5
    assert tool.max_cost_usd == 0.25
    assert tool.input_schema["type"] == "object"


def test_toolResult_carries_error_code_without_breaking_old_shapes() -> None:
    ok = ToolResult(data={"a": 1}, answer="ok")
    failed = ToolResult(
        data={}, answer="timed out", error_code=ToolErrorCode.TIMEOUT.value
    )

    assert ok.error_code is None
    assert failed.error_code == "TIMEOUT"
    # 旧构造 / 旧读取路径保持可用
    assert ok.data == {"a": 1}
    assert ok.answer == "ok"
    assert ok.tokens_used == 0 and ok.cost == 0.0


def test_toolDefinitionOf_exposes_unified_protocol_fields() -> None:
    tool = _tool(version=3, timeout_seconds=4.0, max_cost_usd=0.5)

    definition = toolDefinitionOf(tool)

    assert isinstance(definition, ToolDefinition)
    assert definition.name == "wiki_search"
    assert definition.version == 3
    assert definition.read_only is True
    assert definition.timeout_seconds == 4.0
    assert definition.max_cost_usd == 0.5
    assert definition.input_schema == tool.input_schema
    assert definition.input_schema is not tool.input_schema
    assert set(definition.error_codes) == {code.value for code in ToolErrorCode}
    # 派生视图不是第二份权威表：修改副本不污染工具本体
    definition.input_schema["properties"] = {}
    assert "query" in tool.input_schema["properties"]


def test_assembly_derives_read_only_from_whitelist_and_fails_closed_for_nl2sql() -> None:
    """只读标记从唯一只读白名单派生：BUILTIN 命中 ⇒ True；NL2SQL/未审 ⇒ False。"""
    builtinRow = SimpleNamespace(
        name="wiki_search",
        description="search wiki",
        data_object="WIKI_PAGE",
        data_layers=["DIM"],
        input_schema={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "additionalProperties": False,
        },
        handler_kind="BUILTIN",
        handler_ref="wiki_search",
        arg_extractor_kind="wiki_text",
        enabled=True,
        version=2,
    )
    nl2sqlRow = SimpleNamespace(
        name="nl2sql_q",
        description="nl2sql",
        data_object="ORDER",
        data_layers=["DIM"],
        input_schema={},
        handler_kind="NL2SQL",
        handler_ref="nl2sql_default",
        arg_extractor_kind="supplier_key",
        enabled=True,
        version=None,
    )

    assert AgentToolAssembly.assemble(builtinRow).read_only is True
    assert AgentToolAssembly.assemble(nl2sqlRow).read_only is False


def test_assembly_produces_unified_protocol_fields() -> None:
    row = SimpleNamespace(
        name="wiki_search",
        description="search wiki",
        data_object="wiki_page",
        data_layers=["dim"],
        input_schema={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "additionalProperties": False,
        },
        handler_kind="BUILTIN",
        handler_ref="wiki_search",
        arg_extractor_kind="wiki_text",
        enabled=True,
        version=4,
    )

    tool = AgentToolAssembly.assemble(row)
    definition = toolDefinitionOf(tool)

    assert tool.read_only is True
    assert tool.version == 4
    assert tool.timeout_seconds is None
    assert tool.max_cost_usd is None
    assert definition.version == 4
    assert definition.read_only is True
    assert definition.data_object == "WIKI_PAGE"
    assert definition.data_layers == ("DIM",)


# ---------------------------------------------------------------------------
# C02 · 参数超长（全局边界；值与路径不回声）
# ---------------------------------------------------------------------------


def test_oversized_argument_value_is_rejected_without_echoing_values() -> None:
    schema = {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "additionalProperties": False,
    }
    secret = "z" * (MAX_TOOL_ARGUMENT_STRING_CHARS + 1)

    with pytest.raises(ValidationError) as excInfo:
        validateToolArguments(schema, {"query": secret})

    rendered = f"{excInfo.value.message} {excInfo.value.detail or ''}"
    assert "query" in rendered or "limit" in rendered.lower()
    assert secret[:64] not in rendered


def test_oversized_total_arguments_are_rejected() -> None:
    fields = ["a", "b", "c", "d", "e"]
    schema = {
        "type": "object",
        "properties": {name: {"type": "string"} for name in fields},
        "additionalProperties": False,
    }
    perValue = min(MAX_TOOL_ARGUMENT_STRING_CHARS - 100, 7000)
    args = {name: "x" * perValue for name in fields}
    assert len(json.dumps(args, separators=(",", ":"))) > MAX_TOOL_ARGUMENTS_CHARS

    with pytest.raises(ValidationError) as excInfo:
        validateToolArguments(schema, args)

    rendered = f"{excInfo.value.message} {excInfo.value.detail or ''}"
    assert "size" in rendered.lower() or "limit" in rendered.lower()
    assert "xxxx" not in rendered


def test_arguments_at_the_bound_are_accepted() -> None:
    schema = {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "additionalProperties": False,
    }
    value = "x" * MAX_TOOL_ARGUMENT_STRING_CHARS
    assert validateToolArguments(schema, {"query": value}) == {"query": value}


# ---------------------------------------------------------------------------
# 执行上下文契约（A02 执行号 + 编排 step/run 映射）
# ---------------------------------------------------------------------------


def test_agentToolContext_carries_frozen_execution_identity() -> None:
    context = AgentToolContext(
        actor="alice",
        execution_id="exec-1",
        run_id="run-1",
        step_id="step-9",
        attempt=2,
        organization="procurement",
    )

    assert context.execution_id == "exec-1"
    assert context.run_id == "run-1"
    assert context.step_id == "step-9"
    assert context.attempt == 2
    assert context.organization == "procurement"
    with pytest.raises(FrozenInstanceError):
        context.attempt = 3  # type: ignore[misc]

    defaults = AgentToolContext()
    assert defaults.execution_id is None
    assert defaults.run_id is None
    assert defaults.step_id is None
    assert defaults.attempt == 0
    assert defaults.organization is None


class _FakeAgentService:
    def __init__(self, entity: AgentDefinition) -> None:
        self._entity = entity

    async def getAgent(self, session, agent_code):  # noqa: ARG002
        return self._entity


class _FakeBindingCache:
    def getToolName(self, agent_code):  # noqa: ARG002
        return "wiki_search"


def _directEntity() -> AgentDefinition:
    entity = AgentDefinition(
        agent_code="DIRECT_AGENT",
        agent_name="direct",
        description="unit",
        trigger_type="user_question",
        response_latency="realtime",
        data_domains=["PROCUREMENT"],
        data_layers=["DIM"],
        status=AgentStatus.ACTIVE.value,
        owner="采购部",
        version="v1.0",
    )
    entity.policies = [
        AgentAccessPolicy(
            data_object="WIKI_PAGE",
            permission=AgentPermission.READ.value,
            data_layer=None,
            notes=None,
        )
    ]
    return entity


def test_runtime_direct_rejects_non_readonly_tool_before_handler() -> None:
    calls = 0

    async def handler(session, args, ctx):  # noqa: ARG001
        nonlocal calls
        calls += 1
        return ToolResult(data={"ok": True}, answer="ok")

    registry = AgentToolConfigRegistry()
    registry._loaded = True
    registry._tools = {"wiki_search": _tool(handler=handler, read_only=False)}
    registry.reload_one = AsyncMock()
    service = AgentRuntimeService(
        registry=registry,
        agentService=_FakeAgentService(_directEntity()),
        bindingCache=_FakeBindingCache(),
    )

    with pytest.raises(ConflictError):
        asyncio.run(
            service.run(
                session=object(),
                agent_code="DIRECT_AGENT",
                input_text="供应商 100001",
                actor="alice",
            )
        )
    assert calls == 0


def test_runtime_direct_tool_context_carries_execution_id() -> None:
    captured: dict = {}

    async def handler(session, args, ctx):  # noqa: ARG001
        captured["ctx"] = ctx
        return ToolResult(data={"ok": True}, answer="ok")

    entity = AgentDefinition(
        agent_code="DIRECT_AGENT",
        agent_name="direct",
        description="unit",
        trigger_type="user_question",
        response_latency="realtime",
        data_domains=["PROCUREMENT"],
        data_layers=["DIM"],
        status=AgentStatus.ACTIVE.value,
        owner="采购部",
        version="v1.0",
    )
    entity.policies = [
        AgentAccessPolicy(
            data_object="WIKI_PAGE",
            permission=AgentPermission.READ.value,
            data_layer=None,
            notes=None,
        )
    ]
    registry = AgentToolConfigRegistry()
    registry._loaded = True
    registry._tools = {"wiki_search": _tool(handler=handler)}
    registry.reload_one = AsyncMock()
    service = AgentRuntimeService(
        registry=registry,
        agentService=_FakeAgentService(entity),
        bindingCache=_FakeBindingCache(),
    )

    result = asyncio.run(
        service.run(
            session=object(),
            agent_code="DIRECT_AGENT",
            input_text="供应商 100001",
            actor="alice",
            organization="procurement",
        )
    )

    ctx = captured["ctx"]
    assert result.execution_id is not None
    assert ctx.execution_id == result.execution_id
    assert ctx.actor == "alice"
    assert ctx.step_id is None
    assert ctx.attempt == 0
    assert ctx.organization == "procurement"


# ---------------------------------------------------------------------------
# C09 · L4 工具派发写 SQL 在执行前拒绝（业务写入 0）
# ---------------------------------------------------------------------------


def test_dispatch_single_tool_rejects_write_sql_before_executor() -> None:
    tc = SimpleNamespace(
        id="call_write",
        name="execute_sql",
        args={"sql": "DELETE FROM users"},
    )
    executor = SimpleNamespace(execute_read_only=AsyncMock(return_value=[]))

    result = asyncio.run(
        _dispatchSingleTool(tc=tc, session=None, executor=executor)
    )

    assert executor.execute_read_only.await_count == 0
    content = result.get("content") if isinstance(result, dict) else result.content
    assert content.startswith("<agent_tool_result>")
    inner = content[len("<agent_tool_result>"): -len("</agent_tool_result>")]
    payload = json.loads(inner)
    assert payload.get("error") == "SqlSafetyError"
