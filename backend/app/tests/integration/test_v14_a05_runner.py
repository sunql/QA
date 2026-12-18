"""V1.4 A05 四模式运行器集成测试（真实 PG · 专用测试库）。

覆盖：

- 夹具播种（D1–D7 进 ``v14a05_proc.proc_order_line``，幂等）；
- 00 模式冒烟检查逐项通过（真实只读链路：只读守卫 + ``SET TRANSACTION READ ONLY``）；
- A05-C01 数据面：组织 A 逾期 2 行 60 件；D4 单列；**D5 在 A 组织谓词下 0 行**；
- 主记录唯一性（batch + question_id + mode，attempt==1）与 7×N 主记录产出；
- ``diff`` 子命令对 10 vs 00 数值一致（A05-C02 数据面）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import text

from app.tests._pg_support import resolveTestDatabaseUrl
from scripts.eval.fusion.procurement_db_fixture import (
    FIXTURE_TABLE,
    SAMPLE_CHECKS,
    dropProcurementFixture,
    seedProcurementFixture,
)
from scripts.eval.fusion.procurement_fixture import aggregateOverdue
from scripts.eval.run_fusion import main as runFusionMain

pytestmark = pytest.mark.integration


@pytest.fixture
def testDbUrl() -> str:
    return resolveTestDatabaseUrl()


@pytest.fixture
async def seededDb(testDbUrl: str):
    rows = await seedProcurementFixture(testDbUrl)
    yield rows
    await dropProcurementFixture(testDbUrl)


class TestFixtureSeeding:
    async def test_seedsSevenRowsIdempotently(self, testDbUrl: str) -> None:
        first = await seedProcurementFixture(testDbUrl)
        second = await seedProcurementFixture(testDbUrl)
        assert first == 7 and second == 7

    async def test_seededRowsMatchFixtureTruth(self, seededDb, testDbUrl: str) -> None:
        from urllib.parse import urlparse

        from app.infrastructure.business_db_pool import build_adapter

        parsed = urlparse(testDbUrl)
        adapter = build_adapter(
            "postgresql",
            parsed.hostname or "localhost",
            parsed.port or 5433,
            (parsed.path or "").lstrip("/"),
            parsed.username or "",
            parsed.password or "",
        )
        try:
            rows = await adapter.execute_read_only(
                f"SELECT sample_id, org_code, closed FROM {FIXTURE_TABLE} ORDER BY sample_id"
            )
        finally:
            await adapter.dispose()
        assert [row["sample_id"] for row in rows] == ["D1", "D2", "D3", "D4", "D5", "D6", "D7"]
        byId = {row["sample_id"]: row for row in rows}
        assert byId["D5"]["org_code"] == "B"
        assert byId["D7"]["closed"] is True


class TestFixtureTruthAnchors:
    """期望值锚点（与夹具聚合同源，防检查定义漂移）。"""

    def test_orgAExpectationIsTwoRowsSixtyUnits(self) -> None:
        assert aggregateOverdue(orgCode="A")["rowCount"] == 2
        assert aggregateOverdue(orgCode="A")["openUnits"] == 60

    def test_crossOrgExpectationIsThreeRows140Units(self) -> None:
        assert aggregateOverdue()["rowCount"] == 3
        assert aggregateOverdue()["openUnits"] == 140


class TestSmokeChecksAgainstRealPg:
    async def test_allSampleChecksPass(self, seededDb, testDbUrl: str) -> None:
        from scripts.eval.run_fusion import _executeCheck

        for check in SAMPLE_CHECKS:
            ok, observed, detail = await _executeCheck(testDbUrl, check)
            assert ok, f"{check.checkId} 未通过：{detail}；观测={observed}"

    async def test_d5InvisibleUnderOrgAPredicate(self, seededDb, testDbUrl: str) -> None:
        from scripts.eval.run_fusion import _executeCheck

        check = next(c for c in SAMPLE_CHECKS if c.sampleId == "D5")
        ok, observed, detail = await _executeCheck(testDbUrl, check)
        assert ok, detail
        assert observed["d5_under_org_a"]["matched_rows"] == 0  # ★ A 不可见
        assert observed["org_a_aggregate"] == {"overdue_rows": 2, "overdue_units": 60}
        assert observed["cross_org_aggregate"] == {"overdue_rows": 3, "overdue_units": 140}
        assert observed["d5_row_unfiltered"]["net_open"] == 80  # 仅跨组织口径可见

    async def test_d4ListedAsAnomalyNotOverdue(self, seededDb, testDbUrl: str) -> None:
        from scripts.eval.run_fusion import _executeCheck

        check = next(c for c in SAMPLE_CHECKS if c.sampleId == "D4")
        ok, observed, detail = await _executeCheck(testDbUrl, check)
        assert ok, detail
        assert observed["anomaly"]["anomaly_rows"] == 1
        assert observed["row"]["is_overdue"] is False


class TestRunnerCli:
    def test_smokeProducesUniqueMainRecords(self, testDbUrl: str, tmp_path: Path) -> None:
        outDir = tmp_path / "fusion-run"
        exitCode = runFusionMain(
            [
                "smoke",
                "--db-url",
                testDbUrl,
                "--modes",
                "00",
                "--samples",
                "D1,D2,D3,D4,D5,D6,D7",
                "--batch",
                "smoke-itest",
                "--out-dir",
                str(outDir),
            ]
        )
        assert exitCode == 0
        lines = [
            json.loads(line)
            for line in (outDir / "runs.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(lines) == 7
        keys = {(row["batch"], row["question_id"], row["mode"]) for row in lines}
        assert len(keys) == 7  # 唯一主记录键
        assert all(row["attempt"] == 1 for row in lines)
        assert all(row["status"] == "PASS" for row in lines)
        assert all(row["flags_effective"]["CHAT_DOC_CONTEXT"] == "0" for row in lines)
        assert all(row["flags_effective"]["CHAT_DOC_CONTEXT_SQL"] == "0" for row in lines)
        assert all(row["unified_adapter_engaged"] is False for row in lines)
        # 每条执行号独立（严禁跨模式/跨记录复用）
        assert len({row["execution_id"] for row in lines}) == 7

    def test_resumeSkipsExistingMainRecords(self, testDbUrl: str, tmp_path: Path) -> None:
        outDir = tmp_path / "fusion-run"
        common = [
            "smoke",
            "--db-url",
            testDbUrl,
            "--modes",
            "00",
            "--batch",
            "smoke-resume",
            "--out-dir",
            str(outDir),
        ]
        assert runFusionMain([*common, "--samples", "D1,D2"]) == 0
        assert runFusionMain([*common, "--samples", "D1,D2,D3", "--resume"]) == 0
        lines = [
            json.loads(line)
            for line in (outDir / "runs.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(lines) == 3  # D1/D2 续跑跳过，只新增 D3
        assert {row["question_id"] for row in lines} == {"PROC-SMOKE-D1", "PROC-SMOKE-D2", "PROC-SMOKE-D3"}

    def test_nonResumeRefusesOverwrite(self, testDbUrl: str, tmp_path: Path) -> None:
        outDir = tmp_path / "fusion-run"
        common = ["smoke", "--db-url", testDbUrl, "--modes", "00", "--samples", "D1",
                  "--batch", "smoke-once", "--out-dir", str(outDir)]
        assert runFusionMain(common) == 0
        assert runFusionMain(common) == 2  # 已有结果且未 --resume ⇒ 拒绝覆盖失败现场

    def test_refusesNonTestDatabase(self, tmp_path: Path) -> None:
        exitCode = runFusionMain(
            [
                "smoke",
                "--db-url",
                "postgresql+asyncpg://qa_user:pw@localhost:5433/qa_metadata",
                "--modes",
                "00",
                "--samples",
                "D1",
                "--out-dir",
                str(tmp_path / "refused"),
            ]
        )
        assert exitCode == 2

    def test_modeTenKeepsValuesSameAsZero(self, testDbUrl: str, tmp_path: Path) -> None:
        """A05-C02 数据面：10 模式（仅答案增强开关）不改数值。"""
        outDir = tmp_path / "fusion-run"
        exitCode = runFusionMain(
            [
                "smoke",
                "--db-url",
                testDbUrl,
                "--modes",
                "00,10",
                "--samples",
                "D1",
                "--batch",
                "smoke-modediff",
                "--out-dir",
                str(outDir),
            ]
        )
        assert exitCode == 0
        diffExit = runFusionMain(
            [
                "diff",
                "--runs",
                str(outDir / "runs.jsonl"),
                "--out",
                str(outDir / "mode-diff.csv"),
            ]
        )
        assert diffExit == 0
        csvText = (outDir / "mode-diff.csv").read_text(encoding="utf-8")
        assert "PROC-SMOKE-D1,10_vs_00,SAME" in csvText
        lines = [
            json.loads(line)
            for line in (outDir / "runs.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        flagsByMode = {row["mode"]: row["flags_effective"] for row in lines}
        assert flagsByMode["00"]["CHAT_DOC_CONTEXT"] == "0"
        assert flagsByMode["10"]["CHAT_DOC_CONTEXT"] == "1"
        assert flagsByMode["10"]["CHAT_DOC_CONTEXT_SQL"] == "0"

    def test_checkDefinitionsArchiveIsStableJson(self, tmp_path: Path) -> None:
        from scripts.eval.fusion.procurement_db_fixture import checksToJsonl

        payload = json.loads(checksToJsonl())
        assert len(payload) == 7
        assert {item["sample_id"] for item in payload} == {"D1", "D2", "D3", "D4", "D5", "D6", "D7"}


class TestPlanCommand:
    def test_planEmits160Slots(self, tmp_path: Path) -> None:
        out = tmp_path / "slots.csv"
        exitCode = runFusionMain(["plan", "--out", str(out), "--batch", "formal-40x4"])
        assert exitCode == 0
        lines = out.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 161  # 表头 + 160 槽位（40 题 × 4 模式）
        body = lines[1:]
        keys = {tuple(line.split(",")[i] for i in (0, 2, 3)) for line in body}
        assert len(keys) == 160  # batch, question_id, mode 唯一


@pytest.fixture(scope="module", autouse=True)
def _guardAgainstProdLikeDatabases() -> None:
    url = resolveTestDatabaseUrl()
    assert "qa_metadata_test" in url, "集成测试必须指向专用可销毁测试库"
    # 冒烟只跑只读 SELECT；此处仅再确认夹具表可被安全重建
    _ = text("SELECT 1")
