"""V1.4 A02.01：**四条入口**的 ``RetrievalPort`` 接线实测。

| 入口 | 入口路径 | 检索阶段 | 断言 |
|---|---|---|---|
| Chat 同步 | ``POST /api/v1/chat`` | plan（子问题+对象键） / answer（原问题） | 两次检索、分别计数、回答阶段挂执行号 |
| Chat 流式 | ``POST /api/v1/chat/stream`` | plan / answer | 同上（路由入口 = ``chat_stream``） |
| Agent 直调 | ``POST /api/v1/agents/{code}/run`` | answer | 工具检索走端口、计数 ``agent:answer`` |
| 直接 API | ``POST /api/v1/procurement/knowledge/documents/search`` | answer | 检索走端口、计数 ``api:answer`` |

全部走**真实 PostgreSQL + 完整 API 链路**（HTTP → 路由 → 依赖 → service → 真实 PG）；
只有**检索实现**与 **LLM** 用替身（不连 Milvus / 不连外部模型）。

⚠️ **执行号的时点**（本轮实测结论）：
计划阶段的检索发生在 ``beginExecution`` **之前**（取号在 EXECUTE 阶段）⇒
**计划检索没有执行号**；回答阶段检索发生在取号之后 ⇒ 挂上本轮执行号。
本文件把这条口径**钉成断言**（不是文档里的表格）。
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from httpx import AsyncClient

from app.services import retrieval_port_binding as binding
from app.services.execution_context import (
    currentExecutionContext,
    currentExecutionIdString,
)
from app.services.knowledge.entry_adapter import (
    OUTCOME_EMPTY,
    PATH_LEGACY,
    EntryRetrieval,
)
from app.tests.integration._chat_pipeline_fakes import (
    chatPayload,
    installChatFakes,
    seedChatFixture,
)

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------
# 通用观测装置
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _cleanFlags(monkeypatch: pytest.MonkeyPatch):
    for name in (
        binding.FLAG_GLOBAL,
        *binding.ROUTE_FLAG_ENV.values(),
        "CHAT_DOC_CONTEXT",
        "CHAT_DOC_CONTEXT_SQL",
    ):
        monkeypatch.delenv(name, raising=False)
    yield


def _installRetrievalSpy(monkeypatch: pytest.MonkeyPatch, module: Any) -> list[dict]:
    """替换**唯一检索实现**（不连 Milvus）并记录每次调用的入口/阶段/执行号。"""
    calls: list[dict] = []

    async def _fake(session: Any, user: Any, **kwargs: Any) -> EntryRetrieval:
        context = currentExecutionContext()
        calls.append(
            {
                "entry": kwargs.get("entry"),
                "forSql": bool(kwargs.get("forSql")),
                "question": kwargs.get("question"),
                "documentTypes": kwargs.get("documentTypes"),
                "effectiveAt": kwargs.get("effectiveAt"),
                "executionId": currentExecutionIdString(),
                "contextEntry": context.entry if context is not None else None,
            }
        )
        return EntryRetrieval(
            path=PATH_LEGACY,
            outcome=OUTCOME_EMPTY,
            evidence=(),
            incomplete=False,
        )

    monkeypatch.setattr(module, "retrieveEntryEvidence", _fake)
    return calls


def _installCountSpy(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """记录每次阶段计数（计数落库前后的快照 + 当时执行号）。"""
    observed: list[dict] = []
    original = binding._recordPhase

    def _spy(**kwargs: Any) -> None:
        original(**kwargs)
        observed.append(
            {
                "routeEntry": kwargs["routeEntry"],
                "phase": kwargs["phase"],
                "viaPort": kwargs["viaPort"],
                "counts": dict(binding.currentRetrievalCounts()),
                "executionId": currentExecutionIdString(),
            }
        )

    monkeypatch.setattr(binding, "_recordPhase", _spy)
    return observed


def _parseSse(text: str) -> list[tuple[str, dict[str, Any]]]:
    frames: list[tuple[str, dict[str, Any]]] = []
    for chunk in text.split("\n\n"):
        if not chunk.strip():
            continue
        event = ""
        data = ""
        for line in chunk.splitlines():
            if line.startswith("event:"):
                event = line[len("event:"):].strip()
            elif line.startswith("data:"):
                data += line[len("data:"):].strip()
        if not event:
            continue
        try:
            payload = json.loads(data) if data else {}
        except json.JSONDecodeError:
            payload = {"_raw": data[:120]}
        frames.append((event, payload))
    return frames


# ---------------------------------------------------------------------------
# Chat 同步
# ---------------------------------------------------------------------------


class TestChatSyncEntry:
    async def test_plan_and_answer_retrieval_are_counted_separately(
        self, client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.services import chat_document_context as chatDoc

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT_SQL", "1")
        monkeypatch.setenv(
            binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_SYNC], "1"
        )
        calls = _installRetrievalSpy(monkeypatch, chatDoc)
        counts = _installCountSpy(monkeypatch)

        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-sync"),
        )
        assert resp.status_code == 200, resp.text
        executionId = resp.json().get("executionId")
        assert executionId and uuid.UUID(str(executionId))

        # 计划阶段（forSql=True）+ 回答阶段（forSql=False）**各一次**
        phases = [call["forSql"] for call in calls]
        assert phases.count(True) == 1, f"计划检索次数异常：{phases}"
        assert phases.count(False) == 1, f"回答检索次数异常：{phases}"

        # 计数按「路由入口:阶段」分开
        assert counts, "必须有阶段计数记录"
        assert counts[-1]["counts"] == {"chat_sync:plan": 1, "chat_sync:answer": 1}
        assert all(item["viaPort"] for item in counts), "开关打开 ⇒ 必须走端口契约"

        # 计划阶段在取号之前 ⇒ 无执行号；回答阶段在取号之后 ⇒ 挂本轮执行号
        planCall = next(c for c in calls if c["forSql"] is True)
        answerCall = next(c for c in calls if c["forSql"] is False)
        assert planCall["executionId"] is None, (
            "计划检索发生在 beginExecution 之前 ⇒ 不应有执行号"
        )
        assert answerCall["executionId"] == str(executionId), (
            "回答检索必须挂本轮执行号（执行号贯通检索）"
        )
        assert answerCall["contextEntry"] == "chat_sync"

    async def test_switch_off_keeps_legacy_path(
        self, client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """开关默认关 ⇒ 旧路径（旧参数形状、无端口痕迹）。"""
        from app.services import chat_document_context as chatDoc

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT_SQL", "1")
        calls = _installRetrievalSpy(monkeypatch, chatDoc)
        counts = _installCountSpy(monkeypatch)

        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-sync-off"),
        )
        assert resp.status_code == 200, resp.text
        assert calls, "旧路径同样会检索"
        assert all(item["viaPort"] is False for item in counts), (
            "开关关闭 ⇒ 不得走端口契约"
        )
        assert counts[-1]["counts"] == {"chat_sync:plan": 1, "chat_sync:answer": 1}


# ---------------------------------------------------------------------------
# Chat 流式
# ---------------------------------------------------------------------------


class TestChatStreamEntry:
    async def test_stream_retrieval_is_counted_under_stream_route(
        self, client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.services import chat_document_context as chatDoc

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT_SQL", "1")
        monkeypatch.setenv(
            binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_STREAM], "1"
        )
        calls = _installRetrievalSpy(monkeypatch, chatDoc)
        counts = _installCountSpy(monkeypatch)

        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-stream"),
        ) as stream:
            text = "".join([chunk async for chunk in stream.aiter_text()])
        frames = _parseSse(text)
        done = [data for name, data in frames if name == "done"]
        assert done, "流式应有 done 事件"
        executionId = done[-1].get("executionId")

        assert calls, "流式必须有检索"
        assert all(call["contextEntry"] == "chat_stream" for call in calls)
        assert counts[-1]["counts"]["chat_stream:answer"] == 1
        answerCall = next(c for c in calls if c["forSql"] is False)
        assert answerCall["executionId"] == str(executionId)


# ---------------------------------------------------------------------------
# Agent 直调
# ---------------------------------------------------------------------------


class TestAgentEntry:
    async def test_agent_tool_retrieval_goes_through_port(
        self, client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.services import agent_tools_procurement as agentTools
        from app.services.agent_tool_config_service import AgentToolConfigService
        from app.services.agent_registry_service import AgentRegistryService
        from app.domain.schemas import (
            AgentAccessPolicyCreate,
            AgentDefinitionCreate,
            AgentStatus,
            AgentTriggerType,
        )
        from app.dependencies import CurrentUser

        monkeypatch.setenv(
            binding.ROUTE_FLAG_ENV[binding.ROUTE_AGENT], "1"
        )
        calls = _installRetrievalSpy(monkeypatch, agentTools)
        counts = _installCountSpy(monkeypatch)

        service = AgentToolConfigService()
        await service.upsertSeed(
            dbSession,
            "procurement_policy_search",
            {
                "name": "procurement_policy_search",
                "description": "采购制度检索",
                "data_object": "DOCUMENT",
                "data_layers": ["FEATURE"],
                "handler_kind": "BUILTIN",
                "handler_ref": "procurement_policy_search",
                "arg_extractor_kind": "procurement_policy_search",
                "input_schema": {
                    "type": "object",
                    "properties": {"question": {"type": "string"}},
                    "required": ["question"],
                    "additionalProperties": False,
                },
                "enabled": True,
            },
        )
        await dbSession.commit()
        from app.services.agent_binding_cache import agent_binding_cache
        from app.services.agent_tool_config_registry import agent_tool_config_registry

        agent_binding_cache.invalidate()
        await agent_binding_cache.warmUp(dbSession)
        agent_tool_config_registry.invalidate()
        await agent_tool_config_registry.warmUp(dbSession)

        registry = AgentRegistryService()
        # ⚠️ Agent REST 直调**不传** ``user=`` ⇒ 工具侧的密级闸靠 ``ctx.actor``
        # 回查 ``users.username``（``buildCurrentUserForUserId``）⇒ 查不到就
        # fail-closed（**不检索**）。这里种一个真实用户行，让身份可还原。
        from app.models.rbac import User

        dbSession.add(
            User(username="test-admin", display_name="集成测试管理员", enabled=True)
        )
        await dbSession.commit()
        await registry.createAgent(
            dbSession,
            AgentDefinitionCreate(
                agent_code="POLICY_SEARCH_AGENT",
                agent_name="制度检索集成测试",
                description="V1.4 A02.01 接线实测",
                trigger_type=AgentTriggerType.USER_QUESTION,
                data_domains=["PROCUREMENT"],
                data_layers=["FEATURE"],
                status=AgentStatus.ACTIVE,
                version="v1.0",
                tool_name="procurement_policy_search",
                policies=[
                    AgentAccessPolicyCreate(
                        data_object="DOCUMENT",
                        data_layer="FEATURE",
                        permission="read",
                    )
                ],
            ),
            CurrentUser(userId="test-admin", roles=("admin",)),
        )
        await dbSession.commit()
        agent_binding_cache.invalidate()
        await agent_binding_cache.warmUp(dbSession)

        resp = await client.post(
            "/api/v1/agents/POLICY_SEARCH_AGENT/run",
            headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
            json={"input": "交付违约金怎么算"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        executionId = body.get("executionId")
        assert executionId and uuid.UUID(str(executionId))

        assert calls, "Agent 工具必须触发检索"
        assert calls[0]["entry"] == "agent"
        assert calls[0]["forSql"] is False
        assert counts[-1]["counts"] == {"agent:answer": 1}
        assert counts[-1]["viaPort"] is True
        assert calls[0]["executionId"] == str(executionId), (
            "Agent 直调的工具检索必须挂同一执行号"
        )
        agent_binding_cache.invalidate()
        agent_tool_config_registry.invalidate()


# ---------------------------------------------------------------------------
# 直接 API（采购文档检索）
# ---------------------------------------------------------------------------


@pytest.fixture()
async def knowledgeApiClient(client: AsyncClient) -> AsyncClient:
    """只挂**采购文档检索** router 的测试 app（生产里它由 Facade 开关控制注册）。

    ⚠️ 生产注册在 ``main.py`` 的 ``ENABLE_KNOWLEDGE_FACADE`` 分支里 ⇒ 测试 app
    默认**没有**这条路由 ⇒ 本夹具显式挂载（依赖 ``getDb`` 仍走真实 PG 会话工厂）。
    """
    from fastapi import FastAPI
    from httpx import ASGITransport

    from app.api.v1 import procurement_knowledge_documents as apiMod

    app = FastAPI()
    app.include_router(apiMod.router, prefix="/api/v1/procurement/knowledge")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


class TestApiEntry:
    async def test_api_retrieval_goes_through_port(
        self,
        knowledgeApiClient: AsyncClient,
        client: AsyncClient,
        dbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.api.v1 import procurement_knowledge_documents as apiMod

        monkeypatch.setenv(binding.ROUTE_FLAG_ENV[binding.ROUTE_API], "1")
        calls = _installRetrievalSpy(monkeypatch, apiMod)
        counts = _installCountSpy(monkeypatch)

        resp = await knowledgeApiClient.post(
            "/api/v1/procurement/knowledge/documents/search",
            json={"question": "交付违约金怎么算", "topK": 3},
        )
        assert resp.status_code == 200, resp.text
        assert resp.headers.get("X-Retrieval-Status"), "对外状态头必须存在"

        assert calls, "API 入口必须触发检索"
        assert calls[0]["entry"] == "api"
        assert counts[-1]["counts"] == {"api:answer": 1}
        assert counts[-1]["viaPort"] is True

    async def test_api_switch_off_keeps_response_shape(
        self,
        knowledgeApiClient: AsyncClient,
        client: AsyncClient,
        dbSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.api.v1 import procurement_knowledge_documents as apiMod

        _installRetrievalSpy(monkeypatch, apiMod)
        resp = await knowledgeApiClient.post(
            "/api/v1/procurement/knowledge/documents/search",
            json={"question": "交付违约金怎么算", "topK": 3},
        )
        assert resp.status_code == 200, resp.text
        assert isinstance(resp.json(), list)
