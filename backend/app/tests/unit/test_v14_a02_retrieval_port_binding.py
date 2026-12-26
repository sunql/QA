"""V1.4 A02.01：四入口检索接进 A02 的 ``RetrievalPort`` 契约（接线 + 阶段计数）。

覆盖：
- 开关**默认关** ⇒ 旧路径参数与调用点逐字不变（行为不变）；
- 开关打开 ⇒ 走 ``TwoPhaseRetrievalCoordinator``（A01 的入口检索实现不变）；
- **计划检索与回答检索分开计数**（两者问题文本/对象键不同 ⇒ 两次检索）；
- 检索痕迹带**执行号**（⇒ 执行号可贯通检索 / 证据 / 用量）；
- 端口路径**不丢** ``documentTypes`` / ``effectiveAt``（合同检索与时点口径）。

纯单元（不连库）：用替身替换唯一检索实现 ``retrieveEntryEvidence``。
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest

from app.services import retrieval_port_binding as binding
from app.services.execution_context import (
    ENTRY_CHAT_STREAM,
    ENTRY_CHAT_SYNC,
    collectEvidenceEntries,
    currentExecutionIdString,
    enterExecutionContext,
    newExecutionContext,
    resetExecutionContext,
)
from app.services.knowledge.entry_adapter import (
    OUTCOME_EMPTY,
    OUTCOME_OK,
    PATH_LEGACY,
    PATH_UNIFIED,
    EntryRetrieval,
)


class _Recorder:
    """检索替身：记录调用参数，返回可控结果。"""

    def __init__(self, outcome: str = OUTCOME_OK) -> None:
        self.calls: list[dict[str, Any]] = []
        self.outcome = outcome

    async def __call__(self, session, user, **kwargs: Any) -> EntryRetrieval:
        self.calls.append(dict(kwargs))
        return EntryRetrieval(
            path=PATH_LEGACY,
            outcome=self.outcome,
            evidence=(),
            incomplete=False,
        )

    @property
    def count(self) -> int:
        return len(self.calls)


@pytest.fixture(autouse=True)
def _cleanEnv(monkeypatch: pytest.MonkeyPatch):
    for name in (
        binding.FLAG_GLOBAL,
        *binding.ROUTE_FLAG_ENV.values(),
    ):
        monkeypatch.delenv(name, raising=False)
    yield


@pytest.fixture
def _context():
    token = enterExecutionContext(
        newExecutionContext(entry=ENTRY_CHAT_SYNC, sessionId="s-1")
    )
    try:
        yield
    finally:
        resetExecutionContext(token)


class TestSwitchAndShape:
    async def test_switch_off_keeps_legacy_call_shape(
        self, monkeypatch: pytest.MonkeyPatch, _context: None
    ) -> None:
        recorder = _Recorder()
        monkeypatch.setattr(binding, "retrieveEntryEvidence", recorder)
        await binding.retrieveForPhase(
            object(),
            object(),
            entry="chat",
            routeEntry=binding.ROUTE_CHAT_SYNC,
            question="违约金怎么算",
            topK=3,
            entityKeys=[],
            documentTypes=[],
            effectiveAt=None,
            forSql=False,
        )
        assert recorder.count == 1
        call = recorder.calls[0]
        assert call["entry"] == "chat"
        assert call["question"] == "违约金怎么算"
        assert call["topK"] == 3
        # ⚠️ 空列表与 None **不归一**（过滤语义不同）
        assert call["entityKeys"] == []
        assert call["documentTypes"] == []
        assert call["forSql"] is False

    async def test_switch_on_uses_port_contract(
        self, monkeypatch: pytest.MonkeyPatch, _context: None
    ) -> None:
        monkeypatch.setenv(binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_SYNC], "1")
        recorder = _Recorder()
        monkeypatch.setattr(binding, "retrieveEntryEvidence", recorder)
        await binding.retrieveForPhase(
            object(),
            object(),
            entry="chat",
            routeEntry=binding.ROUTE_CHAT_SYNC,
            question="违约金怎么算",
            topK=3,
        )
        assert recorder.count == 1
        kinds = [entry.kind for entry in collectEvidenceEntries()]
        assert "retrieval.phase" in kinds, "开关打开 ⇒ 必须经协调器（两阶段取证）"
        assert "retrieval.result" in kinds
        assert "retrieval.call" in kinds

    async def test_global_switch_off_overrides_entry_switch(
        self, monkeypatch: pytest.MonkeyPatch, _context: None
    ) -> None:
        monkeypatch.setenv(binding.FLAG_GLOBAL, "0")
        monkeypatch.setenv(binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_SYNC], "1")
        assert binding.retrievalPortEnabled(binding.ROUTE_CHAT_SYNC) is False

    async def test_unknown_route_entry_has_no_switch(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        assert binding.retrievalPortEnabled("nonexistent") is False


class TestPhaseCounts:
    async def test_plan_and_answer_counted_separately(
        self, monkeypatch: pytest.MonkeyPatch, _context: None
    ) -> None:
        recorder = _Recorder()
        monkeypatch.setattr(binding, "retrieveEntryEvidence", recorder)
        await binding.retrieveForPhase(
            object(), object(), entry="chat", routeEntry=binding.ROUTE_CHAT_SYNC,
            question="子问题", topK=3, forSql=True,
        )
        await binding.retrieveForPhase(
            object(), object(), entry="chat", routeEntry=binding.ROUTE_CHAT_SYNC,
            question="原问题", topK=3, forSql=False,
        )
        counts = binding.currentRetrievalCounts()
        assert counts == {"chat_sync:plan": 1, "chat_sync:answer": 1}
        assert recorder.count == 2, "计划与回答是**两次**检索（问题文本不同）"

    async def test_counts_are_scoped_to_execution_context(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(binding, "retrieveEntryEvidence", _Recorder())
        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC))
        try:
            await binding.retrieveForPhase(
                object(), object(), entry="chat",
                routeEntry=binding.ROUTE_CHAT_SYNC, question="q", topK=3,
            )
            assert binding.currentRetrievalCounts() == {"chat_sync:answer": 1}
        finally:
            resetExecutionContext(token)
        assert binding.currentRetrievalCounts() == {}

    async def test_chat_route_entry_follows_execution_context(self) -> None:
        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_STREAM))
        try:
            assert binding.chatRouteEntry() == binding.ROUTE_CHAT_STREAM
        finally:
            resetExecutionContext(token)
        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC))
        try:
            assert binding.chatRouteEntry() == binding.ROUTE_CHAT_SYNC
        finally:
            resetExecutionContext(token)


class TestExecutionIdBinding:
    async def test_retrieval_trace_carries_execution_id(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import uuid

        monkeypatch.setattr(binding, "retrieveEntryEvidence", _Recorder())
        executionId = uuid.uuid4()
        token = enterExecutionContext(
            newExecutionContext(entry=ENTRY_CHAT_SYNC, executionId=executionId)
        )
        try:
            await binding.retrieveForPhase(
                object(), object(), entry="chat",
                routeEntry=binding.ROUTE_CHAT_SYNC, question="q", topK=3,
            )
            assert currentExecutionIdString() == str(executionId)
            calls = [
                entry for entry in collectEvidenceEntries()
                if entry.kind == "retrieval.call"
            ]
            assert len(calls) == 1
            assert calls[0].payload["executionId"] == str(executionId)
            assert calls[0].payload["phase"] == binding.PHASE_ANSWER
        finally:
            resetExecutionContext(token)


class TestPortParameterFidelity:
    async def test_port_path_preserves_document_types_and_effective_at(
        self, monkeypatch: pytest.MonkeyPatch, _context: None
    ) -> None:
        monkeypatch.setenv(binding.ROUTE_FLAG_ENV[binding.ROUTE_AGENT], "1")
        recorder = _Recorder()
        monkeypatch.setattr(binding, "retrieveEntryEvidence", recorder)
        effectiveAt = date(2026, 1, 31)
        await binding.retrieveForPhase(
            object(), object(), entry="agent", routeEntry=binding.ROUTE_AGENT,
            question="合同条款", topK=5,
            documentTypes=["CONTRACT"], effectiveAt=effectiveAt, budget=42,
        )
        assert recorder.count == 1
        call = recorder.calls[0]
        assert call["documentTypes"] == ["CONTRACT"]
        assert call["effectiveAt"] == effectiveAt
        assert call["budget"] == 42
        assert call["entry"] == "agent"

    def test_result_mapping_round_trip(self) -> None:
        from app.services.retrieval_execution_port import RetrievalResult

        result = RetrievalResult(
            path=PATH_UNIFIED,
            outcome=OUTCOME_EMPTY,
            evidence=(),
            incomplete=True,
            incompleteReason="timeout",
            message="检索结果可能不完整。",
            degradedReason="boom",
        )
        entry = binding.toEntryRetrieval(result)
        assert entry.path == PATH_UNIFIED
        assert entry.outcome == OUTCOME_EMPTY
        assert entry.incomplete is True
        assert entry.incompleteReason == "timeout"
        assert entry.degradedReason == "boom"


class TestValidityTimeContract:
    """V1.5.2 INT-01：业务时点经检索端口下传 + 两阶段缓存按时点隔离。"""

    async def test_port_path_forwards_validity_at_and_cache_is_timed_isolated(
        self, monkeypatch: pytest.MonkeyPatch, _context: None
    ) -> None:
        monkeypatch.setenv(binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_SYNC], "1")
        recorder = _Recorder()
        monkeypatch.setattr(binding, "retrieveEntryEvidence", recorder)
        t1 = datetime(2026, 12, 14, 4, 0, tzinfo=UTC)
        t2 = datetime(2026, 12, 14, 5, 0, tzinfo=UTC)
        await binding.retrieveForPhase(
            object(), object(), entry="chat",
            routeEntry=binding.ROUTE_CHAT_SYNC, question="同一问题", topK=3,
            validityAt=t1,
        )
        await binding.retrieveForPhase(
            object(), object(), entry="chat",
            routeEntry=binding.ROUTE_CHAT_SYNC, question="同一问题", topK=3,
            validityAt=t1,
        )
        assert recorder.count == 1, "同一时点同一问题 ⇒ 两阶段缓存命中"
        await binding.retrieveForPhase(
            object(), object(), entry="chat",
            routeEntry=binding.ROUTE_CHAT_SYNC, question="同一问题", topK=3,
            validityAt=t2,
        )
        assert recorder.count == 2, "业务时点不同 ⇒ 不得复用旧缓存"
        assert recorder.calls[0]["validityAt"] == t1
        assert recorder.calls[1]["validityAt"] == t2
        calls = [
            entry for entry in collectEvidenceEntries()
            if entry.kind == "retrieval.call"
        ]
        assert calls[0].payload["validityAt"] == t1.isoformat()
        assert calls[-1].payload["validityAt"] == t2.isoformat()

    async def test_legacy_path_forwards_validity_at_only_when_present(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("KNOWLEDGE_RELATION_VALIDITY_ENTRIES", raising=False)
        recorder = _Recorder()
        monkeypatch.setattr(binding, "retrieveEntryEvidence", recorder)
        await binding.retrieveForPhase(
            object(), object(), entry="chat",
            routeEntry=binding.ROUTE_CHAT_SYNC, question="q", topK=3,
        )
        assert "validityAt" not in recorder.calls[0], "未启用时点 ⇒ 旧调用形态不变"
        moment = datetime(2026, 12, 14, 4, 0, tzinfo=UTC)
        await binding.retrieveForPhase(
            object(), object(), entry="chat",
            routeEntry=binding.ROUTE_CHAT_SYNC, question="q", topK=3,
            validityAt=moment,
        )
        assert recorder.calls[1]["validityAt"] == moment

    async def test_switch_default_fixes_validity_at_per_entry(
        self, monkeypatch: pytest.MonkeyPatch, _context: None
    ) -> None:
        monkeypatch.setenv("KNOWLEDGE_RELATION_VALIDITY_ENTRIES", "chat")
        recorder = _Recorder()
        monkeypatch.setattr(binding, "retrieveEntryEvidence", recorder)
        await binding.retrieveForPhase(
            object(), object(), entry="chat",
            routeEntry=binding.ROUTE_CHAT_SYNC, question="q-chat", topK=3,
        )
        assert recorder.calls[0]["validityAt"] is not None
        await binding.retrieveForPhase(
            object(), object(), entry="agent",
            routeEntry=binding.ROUTE_AGENT, question="q-agent", topK=3,
        )
        assert "validityAt" not in recorder.calls[1], "未列入口保持旧行为"
