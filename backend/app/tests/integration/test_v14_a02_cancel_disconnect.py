"""V1.4 A02.03：旧事件基线对照 + **断连 / 取消后迟到响应 / 重复请求** + 业务写入核对。

| 用例 | 断言 |
|---|---|
| `test_disconnect_watcher_sets_cancel_signal` | 断连探测（真实 ``watchDisconnectForCancellation``）⇒ 取消信号置位 |
| `test_connected_client_keeps_signal_clear` | 未断连 ⇒ 信号**不**置位（不误杀） |
| `test_cancel_during_sql_stops_later_model_calls_and_writes_nothing` | 执行期取消 ⇒ **不再发起后续模型调用**、无 done、**无业务写入** |
| `test_late_chunk_after_cancel_is_dropped` | **取消后迟到响应**（取消置位后模型才返回）⇒ 迟到片段被丢弃、无 done |
| `test_event_order_matches_legacy_baseline_with_port_switch` | 开关开/关**事件序都与旧基线逐字一致**（检索接线不改事件形状） |
| `test_persist_counts_identical_with_and_without_port_switch` | 开关开/关**落库次数一致**（无双写） |

⚠️ **断连的实测边界**：`httpx.ASGITransport` 只在**响应结束后**才发
``http.disconnect`` ⇒ **无法**在响应中途模拟客户端断连。
⇒ 断连**探测**用真实 watcher + 假 request 覆盖；断连**后果**用「取消信号置位」
的等价路径覆盖（生产上断连 watcher 置位的就是这个信号）。
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select

from app.domain.models import SessionMessage, SessionQueryState
from app.domain.schemas import ChatRequest
from app.domain.wiki_models import Evidence
from app.services.execution_context import (
    ENTRY_CHAT_STREAM,
    CancellationSignal,
    newExecutionContext,
)
from app.services.stream_events import EVENT_DONE
from app.tests.integration._chat_pipeline_fakes import (
    ROWS,
    chatPayload,
    installChatFakes,
    seedChatFixture,
)

pytestmark = pytest.mark.integration

_REPO_ROOT = Path(__file__).resolve().parents[4]
_BASELINE_PATH = _REPO_ROOT / "docs" / "1211" / "1214" / "P1-01" / "chat-event-baseline.json"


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


class _CancelOnQueryAdapter:
    """**聚合查询**执行时置位取消信号（等价于客户端在此刻断连）。"""

    def __init__(self, signal: CancellationSignal) -> None:
        self._signal = signal
        self.calls = 0

    async def execute_read_only(self, sql: str) -> list[dict]:
        if "SUM(QTY)" in sql:
            self.calls += 1
            self._signal.cancel()
        return ROWS


class _FakeDisconnectRequest:
    """最小 ASGI request 替身（只提供 ``is_disconnected``）。"""

    def __init__(self, disconnected: bool) -> None:
        self._disconnected = disconnected

    async def is_disconnected(self) -> bool:
        return self._disconnected


class TestDisconnectWatcher:
    async def test_disconnect_watcher_sets_cancel_signal(self) -> None:
        from app.services.execution_context import watchDisconnectForCancellation

        signal = CancellationSignal()
        await asyncio.wait_for(
            watchDisconnectForCancellation(_FakeDisconnectRequest(True), signal),
            timeout=5,
        )
        assert signal.isCancelled() is True

    async def test_connected_client_keeps_signal_clear(self) -> None:
        from app.services.execution_context import watchDisconnectForCancellation

        signal = CancellationSignal()
        task = asyncio.create_task(
            watchDisconnectForCancellation(_FakeDisconnectRequest(False), signal)
        )
        await asyncio.sleep(0.2)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert signal.isCancelled() is False, "未断连不得误置取消信号"


class TestCancelStopsWork:
    async def test_cancel_during_sql_stops_later_model_calls_and_writes_nothing(
        self, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import app.api.v1.chat as chatModule

        config, ds = await seedChatFixture(dbSession)
        llm = installChatFakes(monkeypatch, config)
        signal = CancellationSignal()
        adapter = _CancelOnQueryAdapter(signal)
        monkeypatch.setattr(
            chatModule._service, "_adapterProvider", lambda dsId, ds: adapter
        )

        ctx = newExecutionContext(
            entry=ENTRY_CHAT_STREAM,
            sessionId="v14-a02-cancel",
            datasourceId=ds.id,
            cancelSignal=signal,
        )
        dto = ChatRequest(
            sessionId="v14-a02-cancel",
            question="各供应商的收货数量是多少？",
            datasourceId=ds.id,
        )
        events = [
            event
            async for event in chatModule._service.processMessageStream(
                dto, dbSession, executionContext=ctx
            )
        ]
        names = [event.event for event in events]
        assert EVENT_DONE not in names, "取消后不得追加 done 成功事件"
        assert adapter.calls == 1, "取消前只应执行一次聚合查询"
        # 计划 + SQL 两次模型调用；图表 / 回答**不得**再发起
        assert len(llm.calls) == 2, f"取消后不得再调模型（实测 {len(llm.calls)} 次）"

        messageCount = int(
            (
                await dbSession.execute(
                    select(func.count())
                    .select_from(SessionMessage)
                    .where(SessionMessage.session_id == "v14-a02-cancel")
                )
            ).scalar_one()
        )
        assert messageCount == 0, "取消后不得写成功消息"
        stateCount = int(
            (
                await dbSession.execute(
                    select(func.count())
                    .select_from(SessionQueryState)
                    .where(SessionQueryState.session_id == "v14-a02-cancel")
                )
            ).scalar_one()
        )
        assert stateCount == 0, "取消后不得写查询状态"
        evidenceCount = int(
            (await dbSession.execute(select(func.count()).select_from(Evidence))).scalar_one()
        )
        assert evidenceCount == 0, "取消后不得落证据"

    async def test_late_chunk_after_cancel_is_dropped(
        self, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """**取消后迟到响应**：取消置位之后模型才吐出的片段必须被丢弃。"""
        import app.api.v1.chat as chatModule
        from app.infrastructure.llm.base_client import StreamChunk

        config, ds = await seedChatFixture(dbSession)
        llm = installChatFakes(monkeypatch, config)
        signal = CancellationSignal()

        class _CancellingStreamLlm(type(llm)):
            def __init__(self):
                super().__init__()
                self._signal = signal

            async def completeStream(self, messages, *, model=None, **kwargs):
                yield StreamChunk(
                    content="第一段", isDone=False,
                    promptTokens=10, completionTokens=3, modelName="test-model",
                )
                # 取消置位**之后**才吐第二段 ⇒ 迟到响应
                self._signal.cancel()
                yield StreamChunk(
                    content="迟到段", isDone=False,
                    promptTokens=10, completionTokens=5, modelName="test-model",
                )
                yield StreamChunk(
                    content="", isDone=True,
                    promptTokens=10, completionTokens=5, modelName="test-model",
                )

        cancelling = _CancellingStreamLlm()
        monkeypatch.setattr(chatModule._service, "_llmFactory", lambda c: cancelling)

        ctx = newExecutionContext(
            entry=ENTRY_CHAT_STREAM,
            sessionId="v14-a02-late",
            datasourceId=ds.id,
            cancelSignal=signal,
        )
        dto = ChatRequest(
            sessionId="v14-a02-late",
            question="各供应商的收货数量是多少？",
            datasourceId=ds.id,
        )
        events = [
            event
            async for event in chatModule._service.processMessageStream(
                dto, dbSession, executionContext=ctx
            )
        ]
        names = [event.event for event in events]
        assert EVENT_DONE not in names, "取消后不得追加 done 成功事件"
        tokens = [e for e in events if e.event == "token"]
        contents = "".join(str(e.data.get("content") or "") for e in tokens)
        assert "迟到段" not in contents, "取消后迟到的片段必须被丢弃"


class TestBaselineAlignment:
    async def test_event_order_matches_legacy_baseline_with_port_switch(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """检索端口开关开/关 ⇒ **事件序都与旧基线逐字一致**。"""
        from app.services import chat_document_context as chatDoc
        from app.services import retrieval_port_binding as binding

        baseline = json.loads(_BASELINE_PATH.read_text(encoding="utf-8"))
        expectedOrder = baseline["recorded"]["stream"]["eventOrder"]

        async def _fakeRetrieve(session: Any, user: Any, **kwargs: Any):
            from app.services.knowledge.entry_adapter import (
                OUTCOME_EMPTY,
                PATH_LEGACY,
                EntryRetrieval,
            )

            return EntryRetrieval(
                path=PATH_LEGACY, outcome=OUTCOME_EMPTY, evidence=(), incomplete=False
            )

        monkeypatch.setattr(chatDoc, "retrieveEntryEvidence", _fakeRetrieve)
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT_SQL", "1")

        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        for flag, sid in (
            ("0", "v14-a02-base-off"),
            ("1", "v14-a02-base-on"),
        ):
            monkeypatch.setenv(binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_STREAM], flag)
            async with client.stream(
                "POST",
                "/api/v1/chat/stream",
                json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
            ) as stream:
                text = "".join([chunk async for chunk in stream.aiter_text()])
            frames = _parseSse(text)
            assert [n for n, _ in frames] == expectedOrder, (
                f"开关={flag} 事件序偏离旧基线"
            )

    async def test_persist_counts_identical_with_and_without_port_switch(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """检索端口开关开/关 ⇒ **落库次数一致**（新旧路径不得双写）。"""
        from app.services import chat_document_context as chatDoc
        from app.services import retrieval_port_binding as binding

        async def _fakeRetrieve(session: Any, user: Any, **kwargs: Any):
            from app.services.knowledge.entry_adapter import (
                OUTCOME_EMPTY,
                PATH_LEGACY,
                EntryRetrieval,
            )

            return EntryRetrieval(
                path=PATH_LEGACY, outcome=OUTCOME_EMPTY, evidence=(), incomplete=False
            )

        monkeypatch.setattr(chatDoc, "retrieveEntryEvidence", _fakeRetrieve)
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT_SQL", "1")

        counts: dict[str, tuple[int, int, int]] = {}
        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        for flag, sid in (
            ("0", "v14-a02-persist-off"),
            ("1", "v14-a02-persist-on"),
        ):
            monkeypatch.setenv(binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_SYNC], flag)
            resp = await client.post(
                "/api/v1/chat",
                json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
            )
            assert resp.status_code == 200, resp.text
            messages = int(
                (
                    await dbSession.execute(
                        select(func.count())
                        .select_from(SessionMessage)
                        .where(SessionMessage.session_id == sid)
                    )
                ).scalar_one()
            )
            states = int(
                (
                    await dbSession.execute(
                        select(func.count())
                        .select_from(SessionQueryState)
                        .where(SessionQueryState.session_id == sid)
                    )
                ).scalar_one()
            )
            evidences = int(
                (
                    await dbSession.execute(
                        select(func.count())
                        .select_from(Evidence)
                        .where(Evidence.session_id == sid)
                    )
                ).scalar_one()
            )
            counts[flag] = (messages, states, evidences)

        assert counts["0"] == counts["1"], (
            f"开关开/关落库次数必须一致（不得双写）：{counts}"
        )
