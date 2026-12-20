"""C07 · Agent 运行历史重验的纯函数部分（无 DB / 无外部服务）。

覆盖：
- runner 记录依赖快照的整理（仅在本次执行产生含 SQL 的新判定时才记）；
- 对外步骤读模型剥离内部策略依赖（不回显 SQL / 指纹）；
- 依赖形状校验 fail-closed（缺 SQL/指纹/数据源 ⇒ 无法核验）；
- 不可见时的隔离只生成新对象（不改入参）。
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.domain.agent_orchestration_schemas import AgentRunRead, AgentRunStepRead
from app.services import agent_run_visibility as visibility
from app.services.agent_orchestration_runner import _policyDependencyOf
from app.services.history_visibility import ISOLATED_HISTORY_CONTENT
from app.services.policy_decision_recorder import PolicyDecisionSnapshot


class TestDependencyRecording:
    def test_only_records_new_snapshot_with_sql(self) -> None:
        snapshot = PolicyDecisionSnapshot(
            datasourceId=1,
            fingerprint="abc123",
            assets=frozenset({"v1:UNKNOWN:THBI:THBI:ORDER"}),
            sql="SELECT PO_NO FROM THBI.ORDER",
        )
        payload = _policyDependencyOf(snapshot, None)
        assert payload == {
            "datasourceId": 1,
            "fingerprint": "abc123",
            "sql": "SELECT PO_NO FROM THBI.ORDER",
            "assets": ["v1:UNKNOWN:THBI:THBI:ORDER"],
        }
        assert _policyDependencyOf(snapshot, snapshot) is None, "未产生新判定不重复记"
        assert _policyDependencyOf(None, None) is None
        noSql = PolicyDecisionSnapshot(datasourceId=1, fingerprint="abc")
        assert _policyDependencyOf(noSql, None) is None


class TestStepOutputPublic:
    def test_strips_policy_dependency_without_mutating_input(self) -> None:
        raw = {
            "text": "observation",
            "truncated": False,
            "policyDependency": {
                "datasourceId": 1,
                "fingerprint": "fp",
                "sql": "SELECT 1",
            },
        }
        public = visibility.publicStepOutput(raw)
        assert "policyDependency" not in public
        assert public["text"] == "observation"
        assert "policyDependency" in raw, "不原地修改入参"
        assert visibility.publicStepOutput({"text": "x"}) == {"text": "x"}


class TestDependencyValidation:
    def test_malformed_or_missing_fields_fail_closed(self) -> None:
        assert visibility._validDependency(  # noqa: SLF001
            {"datasourceId": 1, "fingerprint": "fp", "sql": "SELECT 1"}
        ) == (1, "SELECT 1", "fp")
        for bad in (
            None,
            {},
            {"datasourceId": 1, "fingerprint": "fp"},
            {"datasourceId": 1, "fingerprint": "fp", "sql": "   "},
            {"datasourceId": 1, "sql": "SELECT 1"},
            {"datasourceId": 0, "fingerprint": "fp", "sql": "SELECT 1"},
            {"datasourceId": "x", "fingerprint": "fp", "sql": "SELECT 1"},
        ):
            assert visibility._validDependency(bad) is None  # noqa: SLF001


class TestIsolation:
    def _run(self, answer: str | None) -> AgentRunRead:
        now = datetime.now(UTC)
        return AgentRunRead(
            run_id="run-1",
            agent_code="PROCUREMENT_TEST",
            question="q",
            created_by="u",
            model_config_id=1,
            status="SUCCEEDED",
            instructions_snapshot="",
            tool_bindings_snapshot=[],
            max_iterations=1,
            max_tool_calls=1,
            max_cost_usd=1.0,
            timeout_seconds=60,
            iteration_count=1,
            tool_call_count=1,
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            cost=0.0,
            cost_source="UNKNOWN",
            cost_complete=False,
            final_answer=answer,
            created_time=now,
            updated_time=now,
            queued_at=now,
            revision=1,
        )

    def test_isolate_run_read_replaces_only_when_invisible(self) -> None:
        read = self._run("含旧组织 B 数据")
        assert visibility.isolateRunRead(read, visible=True) is read
        isolated = visibility.isolateRunRead(read, visible=False)
        assert isolated.final_answer == ISOLATED_HISTORY_CONTENT
        assert read.final_answer == "含旧组织 B 数据", "不原地修改"

    def test_isolate_step_reads_replaces_answer_and_output(self) -> None:
        step = AgentRunStepRead(
            step_no=1,
            iteration_no=1,
            kind="TOOL",
            status="SUCCEEDED",
            tool_name="pending_delivery_query",
            output_json={"text": "旧观测", "truncated": False, "original_chars": 3},
            answer="旧答案",
            prompt_tokens=0,
            completion_tokens=0,
            cost=0.0,
            started_at=datetime.now(UTC),
        )
        assert visibility.isolateStepReads([step], visible=True) == [step]
        isolated = visibility.isolateStepReads([step], visible=False)[0]
        assert isolated.answer == ISOLATED_HISTORY_CONTENT
        assert isolated.output_json == {
            "text": ISOLATED_HISTORY_CONTENT,
            "truncated": False,
            "original_chars": len(ISOLATED_HISTORY_CONTENT),
        }
        assert step.answer == "旧答案", "不原地修改"
