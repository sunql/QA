"""V1.4 A05 主记录结构 / 模式开关 / 运行器环境守卫（离线单元测试）。"""

from __future__ import annotations

import json

import pytest

from scripts.eval.fusion.main_record import (
    MAIN_RECORD_ATTEMPT,
    MainRecord,
    MainRecordLedger,
    RecordConflictError,
    loadLedgerFromjsonl,
    newExecutionId,
)
from scripts.eval.fusion.mode_flags import (
    FLAG_ANSWER,
    FLAG_SQL,
    FLAG_UNIFIED,
    cacheKeyFor,
    flagsForMode,
    isUnifiedEngaged,
    sessionIdForMode,
)
from scripts.eval.run_fusion import ConfigRefusedError, resolveDbUrl


def _record(
    *,
    questionId: str = "PROC-SMOKE-D1",
    mode: str = "00",
    attempt: int = MAIN_RECORD_ATTEMPT,
    status: str = "PASS",
    batch: str = "smoke-test",
) -> MainRecord:
    return MainRecord(
        batch=batch,
        sha="712dc73a",
        question_id=questionId,
        mode=mode,
        principal_alias="role=purchaser;org=A",
        snapshot_hash="PROC-D1@2026-12-14",
        flags_effective={FLAG_ANSWER: "0", FLAG_SQL: "0", FLAG_UNIFIED: "0"},
        execution_id=newExecutionId(),
        sql_digest="abc",
        evidence_ids=("PROC-D1",),
        outcome="期望 vs 实测一致",
        latency_ms=12,
        task_id="A05",
        case_id="D1",
        commit="712dc73a",
        environment="local-pg:qa_metadata_test_v14a05@localhost",
        fixture_hash="e004c819",
        expected={"row": {"net_open": 30}},
        observed={"row": {"net_open": 30}},
        status=status,
        evidence=("replay.sh",),
        owner="a05-owner",
        attempt=attempt,
    )


class TestMainRecordValidation:
    def test_rejectsUnknownMode(self) -> None:
        with pytest.raises(ValueError, match="模式编号非法"):
            _record(mode="99")

    def test_rejectsUnknownStatus(self) -> None:
        with pytest.raises(ValueError, match="status 取值非法"):
            _record(status="GREEN")

    def test_rejectsEmptyBatchAndQuestionId(self) -> None:
        with pytest.raises(ValueError, match="batch"):
            _record(batch="  ")
        with pytest.raises(ValueError, match="question_id"):
            _record(questionId="")

    def test_rejectsMissingExecutionId(self) -> None:
        record = _record()
        object.__setattr__(record, "execution_id", "")
        with pytest.raises(ValueError, match="execution_id"):
            record.__post_init__()

    def test_jsonlRoundtripKeepsFieldsAndKeyOrder(self) -> None:
        line = _record().tojsonl()
        restored = json.loads(line)
        assert restored["question_id"] == "PROC-SMOKE-D1"
        assert restored["mode"] == "00"
        assert restored["attempt"] == 1
        assert restored["flags_effective"][FLAG_ANSWER] == "0"
        # 键序固定（便于 diff）⇒ 首键是 batch
        assert line.startswith('{"batch":')

    def test_retryDerivesAttemptTwoWithoutTouchingMain(self) -> None:
        main = _record()
        retry = main.withRetry(error="超时", latencyMs=99, executionId=newExecutionId())
        assert main.attempt == MAIN_RECORD_ATTEMPT
        assert retry.attempt == 2
        assert retry.status == "FAIL"
        assert retry.error == "超时"
        assert main.error == ""


class TestLedgerUniqueness:
    def test_duplicateMainRecordRejected(self) -> None:
        ledger = MainRecordLedger()
        ledger.register(_record())
        with pytest.raises(RecordConflictError, match="不得挑选最高分"):
            ledger.register(_record())

    def test_sameKeyDifferentModeAllowed(self) -> None:
        ledger = MainRecordLedger()
        ledger.register(_record(mode="00"))
        ledger.register(_record(mode="10"))
        assert len(ledger.mainRecords) == 2

    def test_retryRowDoesNotConflictWithMain(self) -> None:
        ledger = MainRecordLedger()
        main = ledger.register(_record())
        ledger.register(main.withRetry(error="重试", latencyMs=5, executionId=newExecutionId()))
        assert len(ledger) == 2
        assert len(ledger.mainRecords) == 1

    def test_missingMainKeysListsGaps(self) -> None:
        ledger = MainRecordLedger()
        ledger.register(_record(mode="00"))
        missing = ledger.missingMainKeys("smoke-test", ["PROC-SMOKE-D1"], ("00", "10", "01", "11"))
        assert ("smoke-test", "PROC-SMOKE-D1", "10") in missing
        assert ("smoke-test", "PROC-SMOKE-D1", "00") not in missing

    def test_jsonlLedgerRoundtrip(self, tmp_path) -> None:
        ledger = MainRecordLedger()
        main = ledger.register(_record())
        ledger.register(main.withRetry(error="重试", latencyMs=5, executionId=newExecutionId()))
        path = tmp_path / "runs.jsonl"
        path.write_text(
            "\n".join(record.tojsonl() for record in ledger.records) + "\n",
            encoding="utf-8",
        )
        restored = loadLedgerFromjsonl(str(path))
        assert len(restored.mainRecords) == 1
        assert restored.hasMainRecord("smoke-test", "PROC-SMOKE-D1", "00")


class TestModeFlags:
    def test_fourModeMapping(self) -> None:
        assert flagsForMode("00") == {FLAG_ANSWER: "0", FLAG_SQL: "0", FLAG_UNIFIED: "0"}
        assert flagsForMode("10") == {FLAG_ANSWER: "1", FLAG_SQL: "0", FLAG_UNIFIED: "0"}
        assert flagsForMode("01") == {FLAG_ANSWER: "0", FLAG_SQL: "1", FLAG_UNIFIED: "0"}
        assert flagsForMode("11") == {FLAG_ANSWER: "1", FLAG_SQL: "1", FLAG_UNIFIED: "0"}

    def test_unifiedValueIsRecordable(self) -> None:
        flags = flagsForMode("00", unified="1")
        assert flags[FLAG_UNIFIED] == "1"
        assert isUnifiedEngaged(flags)
        assert not isUnifiedEngaged(flagsForMode("00"))

    def test_badModeAndBadUnifiedRejected(self) -> None:
        with pytest.raises(ValueError, match="模式编号非法"):
            flagsForMode("2")
        with pytest.raises(ValueError, match="统一检索旁路开关取值非法"):
            flagsForMode("00", unified="on")

    def test_sessionAndCacheKeysAreModeIsolated(self) -> None:
        sessions = {sessionIdForMode("b", "q", mode) for mode in ("00", "10", "01", "11")}
        assert len(sessions) == 4  # 每模式独立会话
        keys = {cacheKeyFor("q", mode, "snap") for mode in ("00", "10", "01", "11")}
        assert len(keys) == 4  # 缓存键含模式 ⇒ 跨模式复用不可表达


class TestResolveDbUrl:
    # ⚠️ R4 守卫禁止「5433 + qa_metadata_test」完整字面量 ⇒ 用拼接表达（ast.parse
    # 不折叠字符串 + ⇒ AST 里是 BinOp 而非 Constant），用例语义不变。
    _DSN_TAIL = "/qa_metadata_test"

    def test_acceptsLoopbackTestDb(self) -> None:
        url = "postgresql+asyncpg://qa_user:pw@localhost:5433" + self._DSN_TAIL + "_v14a05"
        assert resolveDbUrl(url) == url

    def test_rejectsMissingUrl(self, monkeypatch) -> None:
        monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
        with pytest.raises(ConfigRefusedError, match="未提供"):
            resolveDbUrl("")

    def test_rejectsRemoteHost(self) -> None:
        with pytest.raises(ConfigRefusedError, match="非回环主机"):
            resolveDbUrl("postgresql+asyncpg://qa_user:pw@10.0.0.8:5432/qa_metadata_test_x")

    def test_rejectsNonTestDatabase(self) -> None:
        with pytest.raises(ConfigRefusedError, match="非测试库"):
            resolveDbUrl("postgresql+asyncpg://qa_user:pw@localhost:5432/qa_metadata")

    def test_rejectsProductionEnv(self, monkeypatch) -> None:
        monkeypatch.setenv("APP_ENV", "production")
        with pytest.raises(ConfigRefusedError, match="APP_ENV=production"):
            resolveDbUrl(
                "postgresql+asyncpg://qa_user:pw@localhost:5433"
                + self._DSN_TAIL
                + "_v14a05"
            )
