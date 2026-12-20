"""D10 · V29 「Agent 运行链路守卫顺序」回归节点。

**背景（V29）**：``Harness/wiki/agent-runtime.md`` 的路径 A 六步链路写的是
「② status ≠ ACTIVE → 409　③ bindingCache.getToolName → 无绑定 → 409」，
而代码 ``agent_runtime_service.py::_runInContext`` 的实际顺序是
**先查绑定缓存（无绑定先 409），再判 status**。

**本用例钉的是「顺序」而不是「文案」**：两种状态都不可运行时，
**先命中哪一个 409** 就是顺序证据（业务语义：先答「没工具」还是先答
「Agent 不是 ACTIVE」）。文档口径以本用例为准（V29 已确认为**文档漂移**，
不是行为缺陷 ⇒ 不改产品行为，只钉住现状 + 校正文档）。

**依赖**：全部用 fake（agentService / bindingCache / registry），不触数据库。
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.domain.enums import AgentPermission, AgentStatus
from app.domain.exceptions import ConflictError
from app.domain.models import AgentAccessPolicy, AgentDefinition
from app.services.agent_runtime_service import AgentRuntimeService
from app.services.agent_tool_config_registry import AgentToolConfigRegistry


class _FakeAgentService:
    def __init__(self, entity: AgentDefinition | None) -> None:
        self._entity = entity

    async def getAgent(self, session: Any, agentCode: str) -> AgentDefinition:
        if self._entity is not None and self._entity.agent_code == agentCode:
            return self._entity
        raise AssertionError(f"用例前提不成立：fake 未命中 Agent {agentCode}")


class _FakeBindingCache:
    def __init__(self, toolName: str | None) -> None:
        self._toolName = toolName

    def getToolName(self, agentCode: str) -> str | None:  # noqa: ARG002
        return self._toolName


def _agent(status: str) -> AgentDefinition:
    entity = AgentDefinition(
        agent_code="SUPPLIER_RISK_AGENT",
        agent_name="供应商风险",
        description="D10 顺序守卫",
        trigger_type="user_question",
        response_latency="realtime",
        data_domains=["PROCUREMENT"],
        data_layers=["FEATURE"],
        status=status,
        owner="采购部",
        version="v1.0",
    )
    entity.policies = [
        AgentAccessPolicy(
            data_object="SUPPLIER",
            permission=AgentPermission.READ.value,
            data_layer=None,
            notes=None,
        )
    ]
    return entity


def _runtime(entity: AgentDefinition, toolName: str | None) -> AgentRuntimeService:
    registry = AgentToolConfigRegistry()
    registry._loaded = True
    registry._tools = {}
    return AgentRuntimeService(
        registry=registry,
        agentService=_FakeAgentService(entity),
        bindingCache=_FakeBindingCache(toolName),
    )


def _run(coro: Any) -> Any:
    return asyncio.new_event_loop().run_until_complete(coro)


class TestAgentRuntimeGuardOrder:
    def test_binding_cache_is_checked_before_agent_status(self) -> None:
        """Agent 非 ACTIVE 且**无工具绑定** ⇒ 先报「无工具」（绑定检查在前）。"""
        service = _runtime(_agent(AgentStatus.DEPRECATED.value), toolName=None)

        with pytest.raises(ConflictError) as excinfo:
            _run(
                service.run(
                    session=object(),
                    agent_code="SUPPLIER_RISK_AGENT",
                    input_text="评估供应商 100001",
                )
            )

        message = str(excinfo.value)
        assert "未绑定工具" in message, f"期望先命中「无工具绑定」守卫，实际：{message}"
        assert "status=" not in message, (
            f"顺序反了：先报了 status，实际：{message}"
        )

    def test_agent_status_is_checked_after_binding_cache(self) -> None:
        """Agent 非 ACTIVE 但**有工具绑定** ⇒ 报「状态不是 ACTIVE」（状态检查在后）。"""
        service = _runtime(_agent(AgentStatus.DEPRECATED.value), toolName="supplier_risk")

        with pytest.raises(ConflictError) as excinfo:
            _run(
                service.run(
                    session=object(),
                    agent_code="SUPPLIER_RISK_AGENT",
                    input_text="评估供应商 100001",
                )
            )

        message = str(excinfo.value)
        assert "status=" in message and "ACTIVE" in message, (
            f"期望命中「Agent 不是 ACTIVE」守卫，实际：{message}"
        )
        assert "未绑定工具" not in message, (
            f"顺序反了：先报了「无工具」，实际：{message}"
        )
