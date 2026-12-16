"""V1.3 A02 · P1-01：Chat 编排与执行号贯通 —— 契约 / 取消 / 幂等 / 回退测试。

覆盖验收矩阵：
- P1-01.V13-01：同步 / 流式 / Agent / API 直调各自对外执行号与持久化记录一致；
- P1-01.V13-02：断流取消无后续模型/工具调用、不追加成功事件；重复逻辑请求无重复
  消息与业务写入；
- P1-01.V13-03：旧客户端可忽略新增字段（其余权限复核沿用既有 P0-07/P0-08 套件）；
- P1-01.V13-04：开关关闭（默认 legacy）回到旧事件顺序，保留计量与权限检查。

全部走真实 PostgreSQL + 完整 API 链路（允许 LLM / 检索替身）。
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import (
    AuditLog,
    SessionMessage,
    SessionQueryState,
    SessionTokenUsage,
)
from app.domain.schemas import ChatRequest, DocQaRequest
from app.domain.wiki_schemas import WikiChatRequest
from app.services.agent_runtime_service import AgentRuntimeService
from app.services.execution_context import (
    ENTRY_CHAT_STREAM,
    ExecutionCancelledError,
    clearExecutionContext,
    currentExecutionContext,
    enterExecutionContext,
    newExecutionContext,
    resetExecutionContext,
)
from app.services.rag_qa_service import RagQaService
from app.services.stream_events import (
    EVENT_DONE,
    EVENT_QA_META,
)
from app.services.wiki_qa_service import WikiQaService
from app.tests.integration._chat_pipeline_fakes import (
    chatPayload,
    installChatFakes,
    seedChatFixture,
)

pytestmark = pytest.mark.integration

_REPO_ROOT = Path(__file__).resolve().parents[4]
_ARTIFACT_DIR = _REPO_ROOT / "Harness" / "changes" / "2026-12-16-v13-a02-p1-01"
_BASELINE_PATH = _REPO_ROOT / "docs" / "1211" / "1214" / "P1-01" / "chat-event-baseline.json"


@pytest.fixture(autouse=True)
def _resetContext(monkeypatch: pytest.MonkeyPatch):
    for envName in (
        "V13_A02_CHAT_SYNC_MODE",
        "V13_A02_CHAT_STREAM_MODE",
        "V13_A02_AGENT_MODE",
        "V13_A02_API_MODE",
        "V13_A02_INTERNAL_MODE",
    ):
        monkeypatch.delenv(envName, raising=False)
    clearExecutionContext()
    yield
    clearExecutionContext()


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


async def _assistantRow(
    dbSession: AsyncSession, *, sessionId: str, channel: str = "chat"
) -> SessionMessage | None:
    return (
        await dbSession.execute(
            select(SessionMessage)
            .where(
                SessionMessage.session_id == sessionId,
                SessionMessage.role == "assistant",
                SessionMessage.channel == channel,
            )
            .order_by(SessionMessage.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _messageCount(dbSession: AsyncSession, sessionId: str) -> int:
    return int(
        (
            await dbSession.execute(
                select(func.count())
                .select_from(SessionMessage)
                .where(SessionMessage.session_id == sessionId)
            )
        ).scalar_one()
    )


class _EmptyRagService:
    async def searchDocuments(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return []


class _EmptyWikiVectorService:
    async def searchSemantic(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return []


class TestV1301ExecutionIdConsistency:
    async def test_chat_sync_execution_id_matches_persisted_message(
        self, client, dbSession, monkeypatch
    ) -> None:
        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v13-sync-1"),
        )
        assert resp.status_code == 200, resp.text
        executionId = resp.json().get("executionId")
        assert executionId and uuid.UUID(str(executionId))
        row = await _assistantRow(dbSession, sessionId="v13-sync-1")
        assert row is not None
        assert str(row.execution_id) == str(executionId)

    async def test_chat_stream_done_execution_id_matches_persisted_message(
        self, client, dbSession, monkeypatch
    ) -> None:
        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v13-stream-1"),
        ) as stream:
            text = "".join([chunk async for chunk in stream.aiter_text()])
        frames = _parseSse(text)
        done = [data for name, data in frames if name == EVENT_DONE]
        assert done, "流式应有 done 事件"
        executionId = done[-1].get("executionId")
        assert executionId and uuid.UUID(str(executionId))
        row = await _assistantRow(dbSession, sessionId="v13-stream-1")
        assert row is not None
        assert str(row.execution_id) == str(executionId)

    async def test_doc_qa_execution_id_matches_persisted_message(
        self, dbSession: AsyncSession
    ) -> None:
        service = RagQaService(rag_service=_EmptyRagService())  # type: ignore[arg-type]
        dto = DocQaRequest(sessionId="v13-doc-1", question="准入条件是什么？")
        actor = CurrentUser(userId="v13-user", roles=("user",), dbUserId=None)
        events = [
            event async for event in service.answer_stream(
                dbSession, dto, actor=actor, configs=[]
            )
        ]
        meta = next(e for e in events if e.event == EVENT_QA_META)
        executionId = meta.data.get("executionId")
        assert executionId and uuid.UUID(str(executionId))
        row = await _assistantRow(dbSession, sessionId="v13-doc-1", channel="doc_qa")
        assert row is not None
        assert str(row.execution_id) == str(executionId)

    async def test_wiki_qa_execution_id_matches_persisted_message(
        self, dbSession: AsyncSession
    ) -> None:
        service = WikiQaService(wikiVectorService=_EmptyWikiVectorService())  # type: ignore[arg-type]
        dto = WikiChatRequest(session_id="v13-wiki-1", question="制度页面在哪？")
        actor = CurrentUser(userId="v13-user", roles=("user",), dbUserId=None)
        events = [
            event async for event in service.answer_stream(
                dbSession, dto, actor=actor, configs=[]
            )
        ]
        meta = next(e for e in events if e.event == EVENT_QA_META)
        executionId = meta.data.get("executionId")
        assert executionId and uuid.UUID(str(executionId))
        row = await _assistantRow(dbSession, sessionId="v13-wiki-1", channel="wiki_qa")
        assert row is not None
        assert str(row.execution_id) == str(executionId)

    async def test_agent_runtime_execution_id_matches_audit_record(
        self, client, dbSession: AsyncSession
    ) -> None:
        from app.services.agent_binding_cache import agent_binding_cache
        from app.services.agent_tool_config_registry import agent_tool_config_registry
        from app.services.agent_tool_config_service import AgentToolConfigService
        from app.tests.integration.test_agent_runtime_api import (
            _TOOL_SEEDS,
            AUTH_HEADERS,
            _seedAgent,
            _seedSupplier,
        )

        service = AgentToolConfigService()
        for seed in _TOOL_SEEDS:
            await service.upsertSeed(dbSession, seed["name"], seed)
        await dbSession.commit()
        agent_binding_cache.invalidate()
        await agent_binding_cache.warmUp(dbSession)
        agent_tool_config_registry.invalidate()
        await agent_tool_config_registry.warmUp(dbSession)
        try:
            await _seedAgent(dbSession, "SUPPLIER_360_AGENT")
            await _seedSupplier(dbSession, 100001, "SUP000001")
            resp = await client.post(
                "/api/v1/agents/SUPPLIER_360_AGENT/run",
                headers=AUTH_HEADERS,
                json={"input": "供应商 100001 的 360° 视图"},
            )
            assert resp.status_code == 200, resp.text
            body = resp.json()
            executionId = body.get("executionId")
            assert executionId and uuid.UUID(str(executionId))
            auditRow = (
                await dbSession.execute(
                    select(AuditLog)
                    .where(
                        AuditLog.entity_type == "agent_run_log",
                        AuditLog.action == "CREATE",
                    )
                    .order_by(AuditLog.id.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            assert auditRow is not None
            assert auditRow.after_json.get("executionId") == executionId
        finally:
            agent_binding_cache.invalidate()
            agent_tool_config_registry.invalidate()

    async def test_agent_runtime_standalone_generates_execution_id_once(
        self, dbSession: AsyncSession, monkeypatch
    ) -> None:
        """无父上下文的独立直调：整个调用只生成一把执行号（工具执行期间可见同一把）。"""
        # 通过 run_agent_loop 的工具执行期间检查上下文执行号不变（同一把）
        seen: list[str | None] = []

        class _Llm:
            def __init__(self):
                self.calls = 0

            async def complete_with_tools(self, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    return SimpleNamespace(
                        content="",
                        tool_calls=[
                            SimpleNamespace(
                                id="c1", name="execute_sql", args={"sql": "SELECT 1"}
                            )
                        ],
                        usage={"prompt_tokens": 1, "completion_tokens": 1},
                    )
                return SimpleNamespace(
                    content="done", tool_calls=[], usage={"prompt_tokens": 1, "completion_tokens": 1}
                )

        class _Executor:
            async def execute_read_only(self, sql: str):
                execSnap = currentExecutionContext()
                seen.append(str(execSnap.executionId) if execSnap and execSnap.executionId else None)
                return [{"X": 1}]

        from app.services.execution_recorder import currentOrNewExecution

        ctxToken = enterExecutionContext(newExecutionContext(entry="agent_runtime"))
        try:
            from app.services.agent_runtime_service import run_agent_loop
            # 先按 L4 口径取一次号（对应 chat_l4 的 currentOrNewExecution）
            expected = str(currentOrNewExecution().executionId)
            loop_result = await run_agent_loop(
                AgentRuntimeService(),
                session=dbSession,
                user_id=1,
                question="为什么？",
                llm_client=_Llm(),
                executor=_Executor(),
                ontology=None,
                max_iterations=3,
                cost_per_1k_input=0.001,
                cost_per_1k_output=0.002,
            )
            assert seen == [expected]
            assert loop_result.terminated_reason == "answered"
            # 工具执行期间的执行号与当前上下文一致（只生成一次）
            after = currentExecutionContext()
            assert after is not None and str(after.executionId) == expected
        finally:
            resetExecutionContext(ctxToken)


class TestV1302CancelAndIdempotency:
    async def test_cancel_stops_l4_model_and_tools(
        self, dbSession: AsyncSession
    ) -> None:
        from app.services.agent_runtime_service import run_agent_loop

        context = newExecutionContext(entry="agent_runtime")
        token = enterExecutionContext(context)
        calls: list[str] = []

        class _Llm:
            async def complete_with_tools(self, **kwargs):
                calls.append("llm")
                return SimpleNamespace(
                    content="",
                    tool_calls=[
                        SimpleNamespace(
                            id="c1", name="execute_sql", args={"sql": "SELECT 1"}
                        )
                    ],
                    usage={"prompt_tokens": 1, "completion_tokens": 1},
                )

        class _Executor:
            async def execute_read_only(self, sql: str):
                calls.append("tool")
                context.cancelSignal.cancel()
                return [{"X": 1}]

        try:
            with pytest.raises(ExecutionCancelledError):
                await run_agent_loop(
                    AgentRuntimeService(),
                    session=dbSession,
                    user_id=1,
                    question="为什么？",
                    llm_client=_Llm(),
                    executor=_Executor(),
                    ontology=None,
                    max_iterations=5,
                    cost_per_1k_input=0.001,
                    cost_per_1k_output=0.002,
                )
            assert calls == ["llm", "tool"], "取消后不得再发起模型或工具调用"
        finally:
            resetExecutionContext(token)

    async def test_stream_cancel_stops_model_and_appends_no_done(
        self, dbSession: AsyncSession, monkeypatch
    ) -> None:
        import app.api.v1.chat as chatModule

        config, ds = await seedChatFixture(dbSession)
        llm = installChatFakes(monkeypatch, config)

        class _CancellingLlm(type(llm)):
            def __init__(self, signal):
                super().__init__()
                self._signal = signal

            async def complete(self, messages, **kwargs):
                result = await super().complete(messages, **kwargs)
                self._signal.cancel()
                return result

        signal = contextSignal = None
        from app.services.execution_context import CancellationSignal

        signal = CancellationSignal()
        service = chatModule._service
        original = service._llmFactory
        cancelling = _CancellingLlm(signal)
        monkeypatch.setattr(service, "_llmFactory", lambda c: cancelling)
        _ = original
        ctx = newExecutionContext(
            entry=ENTRY_CHAT_STREAM,
            sessionId="v13-cancel-stream",
            datasourceId=ds.id,
            cancelSignal=signal,
        )
        dto = ChatRequest(
            sessionId="v13-cancel-stream",
            question="各供应商的收货数量是多少？",
            datasourceId=ds.id,
        )
        events = [
            event
            async for event in service.processMessageStream(
                dto, dbSession, executionContext=ctx
            )
        ]
        eventNames = [event.event for event in events]
        assert EVENT_DONE not in eventNames, "取消后不得追加 done 成功事件"
        assert len(cancelling.calls) == 1, "取消后不再发起后续模型调用"
        assert await _messageCount(dbSession, "v13-cancel-stream") == 0
        _ = contextSignal

    async def test_idempotent_sync_request_does_not_duplicate_messages_or_model_calls(
        self, client, dbSession, monkeypatch
    ) -> None:
        config, _ds = await seedChatFixture(dbSession)
        llm = installChatFakes(monkeypatch, config)
        sid = "v13-idem-sync"
        headers = {"Idempotency-Key": "idem-key-1"}
        first = await client.post(
            "/api/v1/chat",
            headers=headers,
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        )
        assert first.status_code == 200, first.text
        firstBody = first.json()
        callsAfterFirst = len(llm.calls)
        assert callsAfterFirst > 0

        second = await client.post(
            "/api/v1/chat",
            headers=headers,
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        )
        assert second.status_code == 200, second.text
        secondBody = second.json()
        assert secondBody["executionId"] == firstBody["executionId"]
        assert secondBody["answer"] == firstBody["answer"]
        assert secondBody["sql"] == firstBody["sql"]
        assert len(llm.calls) == callsAfterFirst, "幂等回放不得再调模型"
        assert await _messageCount(dbSession, sid) == 2, "重复请求不得写重复消息"
        state = (
            await dbSession.execute(
                select(SessionQueryState).where(SessionQueryState.session_id == sid)
            )
        ).scalar_one_or_none()
        assert state is not None and state.turn_count == 1

    async def test_idempotent_stream_request_replays_without_duplicate_writes(
        self, client, dbSession, monkeypatch
    ) -> None:
        config, _ds = await seedChatFixture(dbSession)
        llm = installChatFakes(monkeypatch, config)
        sid = "v13-idem-stream"
        headers = {"Idempotency-Key": "idem-stream-1"}
        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            headers=headers,
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        ) as stream:
            firstText = "".join([chunk async for chunk in stream.aiter_text()])
        firstFrames = _parseSse(firstText)
        firstDone = [d for n, d in firstFrames if n == EVENT_DONE][-1]
        callsAfterFirst = len(llm.calls)
        assert callsAfterFirst > 0
        assert await _messageCount(dbSession, sid) == 2

        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            headers=headers,
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        ) as stream:
            secondText = "".join([chunk async for chunk in stream.aiter_text()])
        secondFrames = _parseSse(secondText)
        secondDone = [d for n, d in secondFrames if n == EVENT_DONE][-1]
        assert secondDone["executionId"] == firstDone["executionId"]
        assert len(llm.calls) == callsAfterFirst
        assert await _messageCount(dbSession, sid) == 2
        tokens = [
            d["content"] for n, d in secondFrames if n == "token"
        ]
        assert "".join(tokens), "幂等回放应有 token 事件"

    async def test_different_idempotency_key_creates_new_turn(
        self, client, dbSession, monkeypatch
    ) -> None:
        config, _ds = await seedChatFixture(dbSession)
        llm = installChatFakes(monkeypatch, config)
        sid = "v13-idem-diff"
        first = await client.post(
            "/api/v1/chat",
            headers={"Idempotency-Key": "key-a"},
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        )
        assert first.status_code == 200, first.text
        callsAfterFirst = len(llm.calls)
        second = await client.post(
            "/api/v1/chat",
            headers={"Idempotency-Key": "key-b"},
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        )
        assert second.status_code == 200, second.text
        assert second.json()["executionId"] != first.json()["executionId"]
        assert len(llm.calls) > callsAfterFirst
        assert await _messageCount(dbSession, sid) == 4

    async def test_retry_without_idempotency_key_keeps_legacy_semantics(
        self, client, dbSession, monkeypatch
    ) -> None:
        """基线口径：不带幂等键的重复提问 = 新一轮（新执行号 + 新消息）。"""
        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        sid = "v13-retry-legacy"
        first = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        )
        second = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        )
        assert first.status_code == second.status_code == 200
        assert second.json()["executionId"] != first.json()["executionId"]
        assert await _messageCount(dbSession, sid) == 4


class TestV1303OldClientCompatibility:
    async def test_response_additive_execution_id_is_ignorable_by_old_client(
        self, client, dbSession, monkeypatch
    ) -> None:
        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v13-old-client"),
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert "executionId" in body and body["executionId"]
        # 旧客户端只认既有字段（忽略新增字段）仍能解析核心字段
        legacyKeys = ("answer", "intent", "sql", "chartType", "chartOption", "data")
        assert all(k in body for k in legacyKeys)
        # 请求体没有任何新增必填字段（旧客户端请求原样可发）
        legacyPayload = {
            "sessionId": "v13-old-client-2",
            "question": "各供应商的收货数量是多少？",
            "datasourceId": 1,
        }
        resp2 = await client.post("/api/v1/chat", json=legacyPayload)
        assert resp2.status_code == 200, resp2.text


class TestV1304LegacySwitchOff:
    async def test_switch_off_matches_baseline_event_order_and_keeps_metering(
        self, client, dbSession, monkeypatch
    ) -> None:
        config, _ds = await seedChatFixture(dbSession)
        llm = installChatFakes(monkeypatch, config)
        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v13-legacy-off"),
        ) as stream:
            text = "".join([chunk async for chunk in stream.aiter_text()])
        frames = _parseSse(text)
        baseline = json.loads(_BASELINE_PATH.read_text(encoding="utf-8"))
        expectedOrder = baseline["recorded"]["stream"]["eventOrder"]
        assert [name for name, _ in frames] == expectedOrder
        assert llm.calls, "开关关闭必须保留 LLM 计量调用"
        usageRows = int(
            (
                await dbSession.execute(
                    select(func.count())
                    .select_from(SessionTokenUsage)
                    .where(SessionTokenUsage.session_id == "v13-legacy-off")
                )
            ).scalar_one()
        )
        assert usageRows > 0, "开关关闭必须保留 Token 计量落账"

    async def test_switch_off_keeps_permission_recheck(
        self, client, dbSession, monkeypatch
    ) -> None:
        import app.services.session_access_revalidation as revalModule

        calls: list[str] = []
        original = revalModule.revalidateSessionReadAccess

        async def spy(*args, **kwargs):
            calls.append(str(kwargs.get("sessionId")))
            return await original(*args, **kwargs)

        monkeypatch.setattr(revalModule, "revalidateSessionReadAccess", spy)
        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v13-perm-off"),
        )
        assert resp.status_code == 200, resp.text
        assert calls == ["v13-perm-off"], "开关关闭仍必须执行续问权限复核"


class TestV1306RollbackDrillByEntry:
    async def test_rollback_drill_chat_sync_stream_agent_api(
        self, client, dbSession, monkeypatch
    ) -> None:
        """逐入口候选 → 切回旧适配器：对外契约、持久化执行号与幂等重试均保持。"""
        config, ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)

        # ---- 1. Chat 同步：candidate → legacy（保留已写执行号 + 幂等重试）----
        monkeypatch.setenv("V13_A02_CHAT_SYNC_MODE", "candidate")
        first = await client.post(
            "/api/v1/chat",
            headers={"Idempotency-Key": "rollback-chat-1"},
            json=chatPayload("各供应商的收货数量是多少？", sessionId="rb-chat-sync"),
        )
        assert first.status_code == 200, first.text
        firstExec = first.json()["executionId"]
        assert firstExec and uuid.UUID(str(firstExec))
        rowBefore = await _assistantRow(dbSession, sessionId="rb-chat-sync")
        assert rowBefore is not None and str(rowBefore.execution_id) == firstExec

        monkeypatch.setenv("V13_A02_CHAT_SYNC_MODE", "legacy")
        # 幂等重试跨模式仍回放同一执行号（不重复写）
        replay = await client.post(
            "/api/v1/chat",
            headers={"Idempotency-Key": "rollback-chat-1"},
            json=chatPayload("各供应商的收货数量是多少？", sessionId="rb-chat-sync"),
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["executionId"] == firstExec
        assert await _messageCount(dbSession, "rb-chat-sync") == 2
        # 切回旧适配器的新请求正常（新执行号，旧执行号仍保留在库）
        after = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="rb-chat-sync"),
        )
        assert after.status_code == 200, after.text
        assert after.json()["executionId"] != firstExec
        latest = await _assistantRow(dbSession, sessionId="rb-chat-sync")
        assert latest is not None and str(latest.execution_id) == after.json()["executionId"]
        oldRow = (
            await dbSession.execute(
                select(SessionMessage).where(
                    SessionMessage.session_id == "rb-chat-sync",
                    SessionMessage.role == "assistant",
                    SessionMessage.execution_id == uuid.UUID(firstExec),
                )
            )
        ).scalar_one_or_none()
        assert oldRow is not None, "回退不得清除已写执行号"

        # ---- 2. Chat 流式：candidate 事件序 == 基线；legacy 同样可用 ----
        baseline = json.loads(_BASELINE_PATH.read_text(encoding="utf-8"))
        expectedOrder = baseline["recorded"]["stream"]["eventOrder"]
        for mode, sid in (("candidate", "rb-chat-stream-c"), ("legacy", "rb-chat-stream-l")):
            monkeypatch.setenv("V13_A02_CHAT_STREAM_MODE", mode)
            async with client.stream(
                "POST",
                "/api/v1/chat/stream",
                json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
            ) as stream:
                text = "".join([chunk async for chunk in stream.aiter_text()])
            frames = _parseSse(text)
            assert [n for n, _ in frames] == expectedOrder, f"{mode} 事件序偏离基线"
            done = [d for n, d in frames if n == EVENT_DONE][-1]
            assert done.get("executionId")
            row = await _assistantRow(dbSession, sessionId=sid)
            assert row is not None and str(row.execution_id) == str(done["executionId"])

        # ---- 3. API 直调（doc_qa / wiki_qa）：candidate → legacy ----
        for mode in ("candidate", "legacy"):
            monkeypatch.setenv("V13_A02_API_MODE", mode)
            actor = CurrentUser(userId="rb-user", roles=("user",), dbUserId=None)
            docSvc = RagQaService(rag_service=_EmptyRagService())  # type: ignore[arg-type]
            docEvents = [
                ev
                async for ev in docSvc.answer_stream(
                    dbSession,
                    DocQaRequest(sessionId=f"rb-doc-{mode}", question="准入条件是什么？"),
                    actor=actor,
                    configs=[],
                )
            ]
            docExec = next(e for e in docEvents if e.event == EVENT_QA_META).data["executionId"]
            docRow = await _assistantRow(
                dbSession, sessionId=f"rb-doc-{mode}", channel="doc_qa"
            )
            assert docRow is not None and str(docRow.execution_id) == str(docExec)

            wikiSvc = WikiQaService(wikiVectorService=_EmptyWikiVectorService())  # type: ignore[arg-type]
            wikiEvents = [
                ev
                async for ev in wikiSvc.answer_stream(
                    dbSession,
                    WikiChatRequest(session_id=f"rb-wiki-{mode}", question="制度页面在哪？"),
                    actor=actor,
                    configs=[],
                )
            ]
            wikiExec = next(e for e in wikiEvents if e.event == EVENT_QA_META).data["executionId"]
            wikiRow = await _assistantRow(
                dbSession, sessionId=f"rb-wiki-{mode}", channel="wiki_qa"
            )
            assert wikiRow is not None and str(wikiRow.execution_id) == str(wikiExec)

        # ---- 4. Agent 直调：candidate → legacy（审计执行号一致）----
        from app.services.agent_binding_cache import agent_binding_cache
        from app.services.agent_tool_config_registry import agent_tool_config_registry
        from app.services.agent_tool_config_service import AgentToolConfigService
        from app.tests.integration.test_agent_runtime_api import (
            _TOOL_SEEDS,
            AUTH_HEADERS,
            _seedAgent,
            _seedSupplier,
        )

        toolSvc = AgentToolConfigService()
        for seed in _TOOL_SEEDS:
            await toolSvc.upsertSeed(dbSession, seed["name"], seed)
        await dbSession.commit()
        agent_binding_cache.invalidate()
        await agent_binding_cache.warmUp(dbSession)
        agent_tool_config_registry.invalidate()
        await agent_tool_config_registry.warmUp(dbSession)
        try:
            await _seedAgent(dbSession, "SUPPLIER_360_AGENT")
            await _seedSupplier(dbSession, 100001, "SUP000001")
            for mode in ("candidate", "legacy"):
                monkeypatch.setenv("V13_A02_AGENT_MODE", mode)
                resp = await client.post(
                    "/api/v1/agents/SUPPLIER_360_AGENT/run",
                    headers=AUTH_HEADERS,
                    json={"input": "供应商 100001 的 360° 视图"},
                )
                assert resp.status_code == 200, resp.text
                execId = resp.json().get("executionId")
                assert execId and uuid.UUID(str(execId))
                auditRow = (
                    await dbSession.execute(
                        select(AuditLog)
                        .where(AuditLog.entity_type == "agent_run_log")
                        .order_by(AuditLog.id.desc())
                        .limit(1)
                    )
                ).scalar_one_or_none()
                assert auditRow is not None
                assert auditRow.after_json.get("executionId") == execId
        finally:
            agent_binding_cache.invalidate()
            agent_tool_config_registry.invalidate()
