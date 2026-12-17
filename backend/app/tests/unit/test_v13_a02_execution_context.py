"""V1.3 A02 · P1-01：统一执行上下文 / 阶段 / 清理 / 两阶段检索契约（纯逻辑单元测试）。"""

from __future__ import annotations

import uuid

import pytest

from app.services.execution_context import (
    ENTRY_AGENT_RUNTIME,
    ENTRY_CHAT_SYNC,
    ENTRY_INTERNAL,
    ROUTE_CANDIDATE,
    ROUTE_LEGACY,
    CancellationSignal,
    EvidenceCollector,
    ExecutionCancelledError,
    beginAttempt,
    cancelCurrentExecution,
    clearExecutionContext,
    collectEvidenceEntries,
    currentExecutionContext,
    deterministicExecutionId,
    enterExecutionContext,
    executionScope,
    isExecutionCancelled,
    isShadowMode,
    newExecutionContext,
    raiseIfCancelled,
    readPermissionVersionSafe,
    recordEvidenceEntry,
    resetExecutionContext,
    routeModeOf,
    updateExecutionContext,
)
from app.services.execution_recorder import (
    ExecutionSnapshot,
    beginExecution,
    clearExecution,
    currentOrNewExecution,
    peekExecution,
    recordExecution,
)
from app.services.retrieval_execution_port import (
    OUTCOME_DEGRADED,
    OUTCOME_DENIED,
    OUTCOME_EMPTY,
    OUTCOME_LEGACY,
    OUTCOME_OK,
    OUTCOME_TIMEOUT,
    RetrievalResult,
    RetrievalScopeUnresolvable,
    TwoPhaseRetrievalCoordinator,
    mergeOutcome,
)


@pytest.fixture(autouse=True)
def _cleanContext(monkeypatch: pytest.MonkeyPatch):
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


class TestRouteMode:
    def test_default_is_legacy(self) -> None:
        assert routeModeOf(ENTRY_CHAT_SYNC) == ROUTE_LEGACY
        assert routeModeOf(ENTRY_INTERNAL) == ROUTE_LEGACY

    def test_env_selects_mode(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("V13_A02_CHAT_SYNC_MODE", "candidate")
        assert routeModeOf(ENTRY_CHAT_SYNC) == ROUTE_CANDIDATE
        context = newExecutionContext(entry=ENTRY_CHAT_SYNC)
        assert context.routeMode == ROUTE_CANDIDATE

    def test_unknown_value_falls_back_to_legacy(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("V13_A02_AGENT_MODE", "bogus")
        assert routeModeOf(ENTRY_AGENT_RUNTIME) == ROUTE_LEGACY

    def test_shadow_detection(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("V13_A02_CHAT_SYNC_MODE", "shadow")
        context = newExecutionContext(entry=ENTRY_CHAT_SYNC)
        with executionScope(context):
            assert isShadowMode() is True
        assert isShadowMode() is False


class TestContextFields:
    def test_carries_subject_permission_session_cancel_collector(self) -> None:
        signal = CancellationSignal()
        collector = EvidenceCollector().record("seed", {"a": 1})
        context = newExecutionContext(
            entry=ENTRY_CHAT_SYNC,
            subject="user-1",
            sessionId="s-1",
            permissionVersion=7,
            datasourceId=3,
            cancelSignal=signal,
            evidenceCollector=collector,
        )
        assert context.subject == "user-1"
        assert context.permissionVersion == 7
        assert context.sessionId == "s-1"
        assert context.datasourceId == 3
        assert context.cancelSignal is signal
        assert context.evidenceCollector is collector

    def test_evidence_collector_is_immutable(self) -> None:
        first = EvidenceCollector()
        second = first.record("a", {"x": 1})
        assert first.entries == ()
        assert len(second.entries) == 1
        assert second.entries[0].kind == "a"

    def test_update_context_is_immutable(self) -> None:
        context = newExecutionContext(entry=ENTRY_CHAT_SYNC, subject="u")
        token = enterExecutionContext(context)
        try:
            updated = updateExecutionContext(permissionVersion=9)
            assert context.permissionVersion is None
            assert updated.permissionVersion == 9
            assert updated.subject == "u"
        finally:
            resetExecutionContext(token)


class TestExecutionIdSemantics:
    def test_deterministic_execution_id(self) -> None:
        first = deterministicExecutionId("s1", "key-1")
        second = deterministicExecutionId("s1", "key-1")
        otherKey = deterministicExecutionId("s1", "key-2")
        otherSession = deterministicExecutionId("s2", "key-1")
        assert first == second
        assert len({first, otherKey, otherSession}) == 3

    def test_begin_execution_uses_deterministic_id_with_logical_key(self) -> None:
        context = newExecutionContext(
            entry=ENTRY_CHAT_SYNC, sessionId="s-1", logicalRequestKey="idem-1"
        )
        token = enterExecutionContext(context)
        try:
            assert context.executionId == deterministicExecutionId("s-1", "idem-1")
            first = beginExecution(datasourceId=5)
            second = beginExecution(datasourceId=6)
            assert first.executionId == second.executionId == context.executionId
            assert peekExecution().executionId == first.executionId
        finally:
            resetExecutionContext(token)

    def test_record_execution_links_parent_and_preserves_context(self) -> None:
        context = newExecutionContext(
            entry=ENTRY_CHAT_SYNC,
            subject="u-1",
            sessionId="s-1",
            permissionVersion=4,
        )
        token = enterExecutionContext(context)
        try:
            first = uuid.uuid4()
            second = uuid.uuid4()
            recordExecution(ExecutionSnapshot(executionId=first, datasourceId=1))
            recordExecution(ExecutionSnapshot(executionId=second, datasourceId=2))
            current = currentExecutionContext()
            assert current is not None
            assert current.executionId == second
            assert current.parentExecutionId == first
            assert current.subject == "u-1"
            assert current.sessionId == "s-1"
            assert current.permissionVersion == 4
            # currentOrNew reuses, never creates twice
            assert currentOrNewExecution().executionId == second
        finally:
            resetExecutionContext(token)

    def test_attempt_key_distinguishes_attempt_from_request(self) -> None:
        context = newExecutionContext(
            entry=ENTRY_CHAT_SYNC, sessionId="s-1", logicalRequestKey="idem-1"
        )
        token = enterExecutionContext(context)
        try:
            recordExecution(ExecutionSnapshot(executionId=context.executionId))
            firstAttempt = beginAttempt("sql_retry")
            assert firstAttempt.attempt == 1
            assert firstAttempt.attemptKey == "idem-1#attempt-1#sql_retry"
            assert firstAttempt.executionId == context.executionId
            secondAttempt = beginAttempt()
            assert secondAttempt.attempt == 2
            assert secondAttempt.attemptKey.startswith("idem-1#attempt-2")
            assert secondAttempt.executionId == context.executionId
        finally:
            resetExecutionContext(token)

    def test_clear_execution_resets(self) -> None:
        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC, sessionId="s"))
        resetExecutionContext(token)
        clearExecution()
        assert peekExecution() is None
        assert currentExecutionContext() is None


class TestCancellation:
    def test_cancel_signal_stops_execution(self) -> None:
        context = newExecutionContext(entry=ENTRY_CHAT_SYNC)
        token = enterExecutionContext(context)
        try:
            assert isExecutionCancelled() is False
            assert cancelCurrentExecution() is True
            assert isExecutionCancelled() is True
            with pytest.raises(ExecutionCancelledError):
                raiseIfCancelled()
        finally:
            resetExecutionContext(token)

    def test_cancel_without_context_returns_false(self) -> None:
        assert cancelCurrentExecution() is False

    def test_external_signal_shared(self) -> None:
        signal = CancellationSignal()
        token = enterExecutionContext(
            newExecutionContext(entry=ENTRY_CHAT_SYNC, cancelSignal=signal)
        )
        try:
            signal.cancel()
            assert isExecutionCancelled() is True
        finally:
            resetExecutionContext(token)


class TestEvidence:
    def test_record_evidence_entries_in_order(self) -> None:
        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC))
        try:
            recordEvidenceEntry("stage.start", {"stage": "plan"})
            recordEvidenceEntry("stage.end", {"stage": "plan"})
            kinds = [entry.kind for entry in collectEvidenceEntries()]
            assert kinds == ["stage.start", "stage.end"]
        finally:
            resetExecutionContext(token)


async def test_read_permission_version_failure_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.services.policy_version_service as pvs

    async def boom(*args, **kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(pvs, "readVersion", boom)
    assert await readPermissionVersionSafe(object()) is None


class TestExecutionStage:
    def test_stage_records_start_end_and_sets_stage(self) -> None:
        from app.services.execution_stages import executionStage

        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC))
        try:
            with executionStage("plan"):
                assert currentExecutionContext().stage == "plan"
            kinds = [entry.kind for entry in collectEvidenceEntries()]
            assert kinds == ["stage.start", "stage.end"]
        finally:
            resetExecutionContext(token)

    def test_stage_records_cancel_and_reraises(self) -> None:
        from app.services.execution_stages import executionStage

        context = newExecutionContext(entry=ENTRY_CHAT_SYNC)
        context.cancelSignal.cancel()
        token = enterExecutionContext(context)
        try:
            with pytest.raises(ExecutionCancelledError), executionStage("plan"):
                pass
            kinds = [entry.kind for entry in collectEvidenceEntries()]
            assert kinds == ["stage.cancelled"]
        finally:
            resetExecutionContext(token)


class _FakePort:
    def __init__(self, result: RetrievalResult | None = None, error: Exception | None = None):
        self.result = result or RetrievalResult(outcome=OUTCOME_OK, evidence=("e1",))
        self.error = error
        self.calls: list[dict] = []

    async def retrieve(self, **kwargs) -> RetrievalResult:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result


class TestTwoPhaseRetrievalPort:
    async def test_two_phases_reuse_same_result(self) -> None:
        port = _FakePort(RetrievalResult(outcome=OUTCOME_OK, evidence=("e1", "e2")))
        coordinator = TwoPhaseRetrievalCoordinator(port)
        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC))
        try:
            planResult = await coordinator.retrieve(
                session=None, user=object(), question="q", forSql=True
            )
            answerResult = await coordinator.retrieve(
                session=None, user=object(), question="q", forSql=False
            )
            assert len(port.calls) == 1, "答案阶段必须复用计划阶段同一份证据"
            assert planResult is answerResult
            assert answerResult.refs == ("", "")
            phases = [
                e for e in collectEvidenceEntries() if e.kind == "retrieval.phase"
            ]
            assert [p.payload["phase"] for p in phases] == ["sql", "answer"]
            assert phases[1].payload["cached"] is True
        finally:
            resetExecutionContext(token)

    async def test_different_question_misses_cache(self) -> None:
        port = _FakePort()
        coordinator = TwoPhaseRetrievalCoordinator(port)
        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC))
        try:
            await coordinator.retrieve(session=None, user=object(), question="q1")
            await coordinator.retrieve(session=None, user=object(), question="q2")
            assert len(port.calls) == 2
        finally:
            resetExecutionContext(token)

    async def test_scope_unresolvable_fails_closed_without_legacy(self) -> None:
        port = _FakePort(error=RetrievalScopeUnresolvable("no scope"))
        legacyCalls: list = []

        async def legacy(*args, **kwargs):
            legacyCalls.append((args, kwargs))
            return ["legacy"]

        coordinator = TwoPhaseRetrievalCoordinator(port, legacyRetriever=legacy)
        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC))
        try:
            result = await coordinator.retrieve(
                session=None, user=object(), question="q"
            )
            assert result.outcome == OUTCOME_DEGRADED
            assert result.evidence == ()
            assert result.incomplete is True
            assert legacyCalls == [], "权限口径不可解析 ⇒ fail-closed，不得回落旧路径"
        finally:
            resetExecutionContext(token)

    async def test_unified_error_falls_back_to_legacy(self) -> None:
        port = _FakePort(error=RuntimeError("boom"))

        async def legacy(session, user, *, query, topK, entityKeys):
            return [{"ref": "old-1"}]

        coordinator = TwoPhaseRetrievalCoordinator(port, legacyRetriever=legacy)
        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC))
        try:
            result = await coordinator.retrieve(
                session=None, user=object(), question="q", entityKeys=["S:1"]
            )
            assert result.path == "legacy"
            assert result.outcome == OUTCOME_LEGACY
            assert result.evidence == ({"ref": "old-1"},)
            assert result.degradedReason == "boom"
        finally:
            resetExecutionContext(token)

    async def test_timeout_maps_to_timeout_outcome(self) -> None:
        port = _FakePort(error=TimeoutError())
        coordinator = TwoPhaseRetrievalCoordinator(port)
        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC))
        try:
            result = await coordinator.retrieve(session=None, user=object(), question="q")
            assert result.outcome == OUTCOME_TIMEOUT
            assert result.incomplete is True
        finally:
            resetExecutionContext(token)

    async def test_denied_is_outcome_not_exception(self) -> None:
        port = _FakePort(RetrievalResult(outcome=OUTCOME_DENIED, evidence=()))
        coordinator = TwoPhaseRetrievalCoordinator(port)
        token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC))
        try:
            result = await coordinator.retrieve(session=None, user=object(), question="q")
            assert result.outcome == OUTCOME_DENIED
        finally:
            resetExecutionContext(token)

    async def test_empty_and_ok_merge_priority(self) -> None:
        assert mergeOutcome(OUTCOME_EMPTY, OUTCOME_OK) == OUTCOME_EMPTY
        assert mergeOutcome(OUTCOME_OK, OUTCOME_TIMEOUT) == OUTCOME_TIMEOUT
        assert mergeOutcome(OUTCOME_TIMEOUT, OUTCOME_DENIED) == OUTCOME_DENIED


class TestOrchestrationContextAssociation:
    async def test_runner_uses_run_id_and_associates_parent_and_step_id(self) -> None:
        from app.services.agent_orchestration_types import CallToolAction, FinishAction
        from app.services.agent_tool_types import ToolResult
        from app.tests.unit import _agent_orchestration_runner_support as support

        runUuid = uuid.uuid4()
        run = support.makeRun(run_id=str(runUuid))
        captured: dict[str, object] = {}

        class CapturingPlanner(support.FakePlanner):
            async def plan(self, run, steps, client, correction=None):
                ctx = currentExecutionContext()
                if ctx is not None:
                    captured.setdefault("planner", (ctx.executionId, ctx.parentExecutionId, ctx.stepId))
                return await super().plan(run, steps, client, correction)

        def handler(args, context):
            ctx = currentExecutionContext()
            assert ctx is not None
            captured["tool"] = (ctx.executionId, ctx.parentExecutionId, ctx.stepId)
            return ToolResult(data={"ok": True}, answer="ok")

        planner = CapturingPlanner(
            [
                CallToolAction(toolName="wiki_search", args={"query": "x"}, summary="call"),
                FinishAction("done"),
            ]
        )
        runner, store, planner, executor, _metering = support.buildRunner(
            run=run, planner=planner, handler=handler
        )
        outerId = uuid.uuid4()
        outerToken = enterExecutionContext(
            newExecutionContext(entry=ENTRY_INTERNAL, executionId=outerId)
        )
        try:
            await support.driveRunner(runner, runId=1)
        finally:
            resetExecutionContext(outerToken)
        assert "planner" in captured and "tool" in captured
        plannerExecId, plannerParent, plannerStepId = captured["planner"]
        toolExecId, toolParent, toolStepId = captured["tool"]
        assert plannerExecId == runUuid
        assert toolExecId == runUuid
        assert plannerParent == outerId
        assert toolParent == outerId
        assert plannerStepId is not None
        assert toolStepId is not None
        assert plannerStepId != toolStepId, "planner/tool 步骤分别关联各自 stepId"


class TestEvidenceCollectorIntegration:
    async def test_shadow_mode_suppresses_evidence_writes_and_records_intents(self) -> None:
        import time

        from app.services import evidence_record_service as ers
        from app.services.execution_context import ROUTE_SHADOW

        context = newExecutionContext(
            entry=ENTRY_CHAT_SYNC,
            routeMode=ROUTE_SHADOW,
            sessionId="s-shadow",
            executionId=uuid.uuid4(),
        )
        token = enterExecutionContext(context)
        pendingBefore = set(ers._PENDING_EVIDENCE_TASKS)
        try:
            ers.scheduleSqlQueryEvidence(
                sql="SELECT 1 FROM DUAL",
                rows=[{"X": 1}],
                startedAt=time.monotonic(),
                datasourceId=7,
            )
            ers.scheduleMetricResultEvidence(
                metricCode="KPI_X",
                metricName="X",
                confidence=1.0,
                rows=[{"v": 1}],
                datasourceId=7,
            )
            entries = collectEvidenceEntries()
            kinds = [entry.kind for entry in entries]
            assert "evidence.sql" in kinds
            assert "evidence.metric" in kinds
            assert kinds.count("persist.suppressed") == 2
            assert set(ers._PENDING_EVIDENCE_TASKS) == pendingBefore, "shadow 不得调度落库任务"
        finally:
            resetExecutionContext(token)

    async def test_evidence_carries_execution_id_and_attempt_context(self) -> None:
        import time

        from app.services import evidence_record_service as ers

        executionId = uuid.uuid4()
        context = newExecutionContext(
            entry=ENTRY_CHAT_SYNC,
            sessionId="s-evi",
            executionId=executionId,
        )
        captured: list[dict] = []

        async def fakePersist(
            *, payload, sessionId, executionId=None, stepId=None, persist=None
        ):
            # ⚠️ A03.01 给落库协议加了 ``stepId`` ⇒ 替身一并接受（否则 TypeError
            # 被 best-effort 吞掉 ⇒ 断言会指向「没落库」而非真实原因）。
            captured.append(
                {
                    "payload": payload,
                    "sessionId": sessionId,
                    "executionId": executionId,
                    "stepId": stepId,
                }
            )

        originalBestEffort = ers._persistBestEffort
        ers._persistBestEffort = fakePersist  # type: ignore[assignment]
        token = enterExecutionContext(context)
        try:
            beginAttempt("sql_retry")
            ers.scheduleSqlQueryEvidence(
                sql="SELECT 1 FROM DUAL",
                rows=[{"X": 1}],
                startedAt=time.monotonic(),
                datasourceId=7,
            )
            import asyncio

            pending = list(ers._PENDING_EVIDENCE_TASKS)
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            assert captured and captured[0]["executionId"] == executionId
            assert currentExecutionContext().attempt == 1
        finally:
            ers._persistBestEffort = originalBestEffort
            resetExecutionContext(token)
