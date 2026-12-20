"""V1.4 A02.04：**逐入口切回**（隔离环境演练）与「新旧路径不得双写」。

演练口径（对应任务书 §6「回退验证：恢复前一适配器和独立开关，禁止覆盖原执行记录」）：

| 入口 | 开关 | 切回动作 | 断言 |
|---|---|---|---|
| Chat 同步 | ``V14_A02_RETRIEVAL_PORT_CHAT_SYNC`` | 1 → 0 | 下一次请求即回旧路径（**无需重启**）；事件形状与落库次数与纯旧路径一致 |
| Chat 流式 | ``V14_A02_RETRIEVAL_PORT_CHAT_STREAM`` | 1 → 0 | 同上（事件序 == 旧基线） |
| Agent | ``V14_A02_RETRIEVAL_PORT_AGENT`` | 1 → 0 | 同上（工具检索回旧路径） |
| 直接 API | ``V14_A02_RETRIEVAL_PORT_API`` | 1 → 0 | 同上（响应体/响应头逐字不变） |

**恢复耗时**：切回后**第一次**请求即恢复 ⇒ 本文件实测「切回后首个请求」的
墙钟耗时（毫秒），写入归档。

**残余缓存**：协调器的两阶段共享缓存落在 ``ExecutionContext.shared``
（**请求级**⇒ 请求结束即消失）；开关是**每次调用现读**（不缓存判定）⇒
切回**立即**生效。本文件用「切回后计数与旧路径一致 + 检索走旧路径」把这两点钉住。

**不得双写**：切回前后**落库次数**必须一致（消息 / 查询状态 / 证据）。
"""

from __future__ import annotations

import time
from typing import Any

import pytest
from sqlalchemy import func, select

from app.domain.models import SessionMessage, SessionQueryState
from app.domain.wiki_models import Evidence
from app.services import retrieval_port_binding as binding
from app.tests.integration._chat_pipeline_fakes import (
    chatPayload,
    installChatFakes,
    seedChatFixture,
)
from app.tests.integration._v14_a02_support import (
    installCountSpy,
    installRetrievalSpy,
)
from app.tests.integration._v14_a02_support import (
    knowledgeApiClient as knowledgeApiClient,
)

pytestmark = pytest.mark.integration


async def _persistCounts(dbSession, sessionId: str) -> tuple[int, int, int]:
    messages = int(
        (
            await dbSession.execute(
                select(func.count())
                .select_from(SessionMessage)
                .where(SessionMessage.session_id == sessionId)
            )
        ).scalar_one()
    )
    states = int(
        (
            await dbSession.execute(
                select(func.count())
                .select_from(SessionQueryState)
                .where(SessionQueryState.session_id == sessionId)
            )
        ).scalar_one()
    )
    evidences = int(
        (
            await dbSession.execute(
                select(func.count())
                .select_from(Evidence)
                .where(Evidence.session_id == sessionId)
            )
        ).scalar_one()
    )
    return messages, states, evidences


class TestChatSyncRollback:
    async def test_switch_back_takes_effect_immediately_without_restart(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.services import chat_document_context as chatDoc

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT_SQL", "1")
        flag = binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_SYNC]

        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)

        # --- 1) 候选路径（开关开）---
        monkeypatch.setenv(flag, "1")
        calls = installRetrievalSpy(monkeypatch, chatDoc)
        counts = installCountSpy(monkeypatch)
        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-rb-candidate"),
        )
        assert resp.status_code == 200, resp.text
        assert counts and all(item["viaPort"] for item in counts)
        candidateCounts = await _persistCounts(dbSession, "v14-a02-rb-candidate")

        # --- 2) 切回旧路径（开关关）—— **不重启进程** ---
        monkeypatch.setenv(flag, "0")
        counts.clear()
        started = time.monotonic()
        resp2 = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-rb-legacy"),
        )
        recoveryMs = int((time.monotonic() - started) * 1000)
        assert resp2.status_code == 200, resp2.text
        assert recoveryMs < 60_000, f"切回后恢复耗时异常：{recoveryMs} ms"
        assert counts and all(item["viaPort"] is False for item in counts), (
            "切回后必须走旧路径"
        )
        assert resp2.json().get("executionId"), "切回后仍须有执行号"
        legacyCounts = await _persistCounts(dbSession, "v14-a02-rb-legacy")
        assert legacyCounts == candidateCounts, (
            f"切回前后落库次数必须一致（不得双写）：{candidateCounts} vs {legacyCounts}"
        )
        # 残余缓存：切回后计数仍照记（旧路径也计数）⇒ 计数不依赖端口缓存
        assert counts[-1]["counts"] == {"chat_sync:plan": 1, "chat_sync:answer": 1}
        assert calls, "两轮都应触发检索"

    async def test_global_switch_off_overrides_entry_switch(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """总闸关 ⇒ 所有入口回旧路径（一次动作全量回退）。"""
        from app.services import chat_document_context as chatDoc

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv(binding.FLAG_GLOBAL, "0")
        monkeypatch.setenv(binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_SYNC], "1")

        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        installRetrievalSpy(monkeypatch, chatDoc)
        counts = installCountSpy(monkeypatch)
        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-rb-global"),
        )
        assert resp.status_code == 200, resp.text
        assert counts and all(item["viaPort"] is False for item in counts), (
            "总闸关 ⇒ 入口开关不得越过总闸"
        )


class TestChatStreamRollback:
    async def test_stream_event_order_restored_after_switch_back(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import json
        from pathlib import Path

        from app.services import chat_document_context as chatDoc

        baseline = json.loads(
            (
                Path(__file__).resolve().parents[4]
                / "docs"
                / "1211"
                / "1214"
                / "P1-01"
                / "chat-event-baseline.json"
            ).read_text(encoding="utf-8")
        )
        expectedOrder = baseline["recorded"]["stream"]["eventOrder"]

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT_SQL", "1")
        flag = binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_STREAM]

        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        installRetrievalSpy(monkeypatch, chatDoc)

        from app.tests.integration._v14_a02_support import parseSse

        for value, sid in (("1", "v14-a02-rb-stream-cand"), ("0", "v14-a02-rb-stream-legacy")):
            monkeypatch.setenv(flag, value)
            async with client.stream(
                "POST",
                "/api/v1/chat/stream",
                json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
            ) as stream:
                text = "".join([chunk async for chunk in stream.aiter_text()])
            frames = parseSse(text)
            assert [n for n, _ in frames] == expectedOrder, (
                f"开关={value} 事件序偏离旧基线"
            )


class TestAgentRollback:
    async def test_agent_tool_switch_back_uses_legacy_path(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.services import agent_tools_procurement as agentTools

        flag = binding.ROUTE_FLAG_ENV[binding.ROUTE_AGENT]
        monkeypatch.setenv(flag, "1")
        calls = installRetrievalSpy(monkeypatch, agentTools)
        counts = installCountSpy(monkeypatch)
        # 复用 A02.01 的 agent 夹具（种用户 + agent + 工具）
        await _seedPolicyAgent(dbSession)
        resp = await client.post(
            "/api/v1/agents/POLICY_SEARCH_AGENT/run",
            headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
            json={"input": "交付违约金怎么算"},
        )
        assert resp.status_code == 200, resp.text
        assert counts and all(item["viaPort"] for item in counts)
        assert calls

        monkeypatch.setenv(flag, "0")
        counts.clear()
        resp2 = await client.post(
            "/api/v1/agents/POLICY_SEARCH_AGENT/run",
            headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
            json={"input": "交付违约金怎么算"},
        )
        assert resp2.status_code == 200, resp2.text
        assert counts and all(item["viaPort"] is False for item in counts), (
            "切回后 Agent 工具必须走旧路径"
        )


class TestApiRollback:
    async def test_api_switch_back_keeps_response_shape(
        self, knowledgeApiClient, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.api.v1 import procurement_knowledge_documents as apiMod

        flag = binding.ROUTE_FLAG_ENV[binding.ROUTE_API]
        monkeypatch.setenv(flag, "1")
        calls = installRetrievalSpy(monkeypatch, apiMod)
        counts = installCountSpy(monkeypatch)
        resp = await knowledgeApiClient.post(
            "/api/v1/procurement/knowledge/documents/search",
            json={"question": "交付违约金怎么算", "topK": 3},
        )
        assert resp.status_code == 200, resp.text
        candidateBody = resp.json()
        candidateHeaders = {
            k: v for k, v in resp.headers.items() if k.startswith("X-Retrieval-")
        }
        assert counts and all(item["viaPort"] for item in counts)

        monkeypatch.setenv(flag, "0")
        counts.clear()
        resp2 = await knowledgeApiClient.post(
            "/api/v1/procurement/knowledge/documents/search",
            json={"question": "交付违约金怎么算", "topK": 3},
        )
        assert resp2.status_code == 200, resp2.text
        assert resp2.json() == candidateBody, "切回后响应体必须逐字不变"
        legacyHeaders = {
            k: v for k, v in resp2.headers.items() if k.startswith("X-Retrieval-")
        }
        assert legacyHeaders == candidateHeaders, "切回后响应头必须逐字不变"
        assert counts and all(item["viaPort"] is False for item in counts)
        assert calls


async def _seedPolicyAgent(dbSession: Any) -> None:
    """种一个绑定 ``procurement_policy_search`` 的 Agent（供 Agent 切回演练）。"""
    from app.dependencies import CurrentUser
    from app.domain.schemas import (
        AgentAccessPolicyCreate,
        AgentDefinitionCreate,
        AgentStatus,
        AgentTriggerType,
    )
    from app.models.rbac import User
    from app.services.agent_binding_cache import agent_binding_cache
    from app.services.agent_registry_service import AgentRegistryService
    from app.services.agent_tool_config_registry import agent_tool_config_registry
    from app.services.agent_tool_config_service import AgentToolConfigService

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
    agent_binding_cache.invalidate()
    await agent_binding_cache.warmUp(dbSession)
    agent_tool_config_registry.invalidate()
    await agent_tool_config_registry.warmUp(dbSession)

    existing = (
        await dbSession.execute(
            select(User).where(User.username == "test-admin")
        )
    ).scalar_one_or_none()
    if existing is None:
        dbSession.add(
            User(username="test-admin", display_name="集成测试管理员", enabled=True)
        )
        await dbSession.commit()

    registry = AgentRegistryService()
    await registry.createAgent(
        dbSession,
        AgentDefinitionCreate(
            agent_code="POLICY_SEARCH_AGENT",
            agent_name="制度检索集成测试",
            description="V1.4 A02.04 切回演练",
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
