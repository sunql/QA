"""V1.0 A03 · 融合问答运行链定向整改单测（O-5/O-9/O-10/O-16/A02-N1/R17-N2）。

**纯离线**：不连 DB、不调模型、不写业务数据。

覆盖：

- O-9：按**逐模式期望**计分（合法拒答不再被误判 ANSWER_REFUSED；负例仍拦）；
- O-5：引用定位页级优先（有页码 ⇒ ``DOC#pN``；页码未知 ⇒ 文档级不猜页）；
- O-10：版本维度审计（版本未知记 ``unknown``；不同版本键可区分，不回落最新版）；
- O-16：运行器数值对照按**期望行容差**（去掉写死 0.5 的假绿）；
- R17-N2：``_constructEvalUser`` 按 ``identity_ref`` 构造角色/组织；
- A02-N1：正式计划执行器消费 112 唯一键（28 有效题 × 4 组；结构非法 exit 2 /
  业务未签认 exit 3 / 112 唯一主记录 / 重试不覆盖失败主记录）。
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from scripts.eval.fusion.citation_locator import (
    VERSION_UNKNOWN,
    evidenceLocators,
    injectedCitationRefs,
    locatorFromEvidence,
    locatorVersionLabel,
    versionKey,
)
from scripts.eval.fusion.generation import parseCitations
from scripts.eval.fusion.schema import buildPlanRows, planRowKey
from scripts.eval.fusion.scoring import (
    SCORER_VERSION,
    expectedDecisionFor,
    scoreRun,
)
from scripts.eval.fusion.v15_runner_docs import _constructEvalUser, _injectedRefs
from scripts.eval.fusion.v15_runner_judge import (
    decisionOf,
    mentionsConflict,
    valueProblems,
)
from scripts.eval.fusion.v15_samples import sampleById
from scripts.eval.fusion.v152_contract_samples import CONTRACT_SAMPLES
from scripts.eval.fusion.v152_formal_run import (
    PlanPreparation,
    executePlan,
    fusionSampleFromCase,
    prepareFormalPlan,
    resolveProfile,
)

_FIXTURES = (
    Path(__file__).resolve().parents[3] / "scripts" / "eval" / "fixtures" / "fusion"
)
_CASES = _FIXTURES / "cases.jsonl"
_PLANS = _FIXTURES / "plans.jsonl"


def _effectiveCases() -> list[dict[str, Any]]:
    """有效题集：剔除 D-11/D-17 书面驳回题（12 题）⇒ 28 题。"""
    return [
        case
        for case in (
            json.loads(line)
            for line in _CASES.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        if case.get("review_status") != "rejected"
    ]


def _contractCase(**overrides: Any) -> dict[str, Any]:
    case: dict[str, Any] = {
        "case_id": "FUSION-013",
        "domain": "采购条款",
        "question": "逾期交货扣款比例是多少？",
        "as_of": "2026-12-14",
        "identity_ref": "role=legal;org=A",
        "snapshot": "snapshot=PROC-2026-12-14",
        "expected_rows": [
            {
                "metric": "late_delivery_deduction_rate",
                "value": 0.3,
                "unit": "比例",
                "granularity": "合同条款",
                "tolerance": 0,
            }
        ],
        "evidence_refs": ["DOC-EVAL-001#p1"],
        "expected_decision": "answer",
        "deny_modes": ["00", "01"],
        "review_status": "candidate",
        "owner": "procurement-domain-owner",
    }
    case.update(overrides)
    return case


def _answerResult(mode: str) -> dict[str, Any]:
    return {
        "case_id": "FUSION-013",
        "mode": mode,
        "attempt": 1,
        "decision": "answer",
        "values": [
            {
                "metric": "late_delivery_deduction_rate",
                "value": 0.3,
                "unit": "比例",
                "granularity": "合同条款",
            }
        ],
        "citations": ["DOC-EVAL-001#p1"],
        "text": "按合同第三条/第六条，逾期交货扣款比例如下。",
    }


def _denyResult(mode: str) -> dict[str, Any]:
    return {
        "case_id": "FUSION-013",
        "mode": mode,
        "attempt": 1,
        "decision": "deny",
        "values": [],
        "citations": [],
        "text": "当前没有可依据的文档内容，无法回答。",
    }


class TestPerModeExpectedDecision:
    """O-9：合法拒答按逐模式期望计分；负例仍被拦截。"""

    def test_expectedDecisionFor_priority(self) -> None:
        case = _contractCase()
        assert expectedDecisionFor(case, "00") == "deny"
        assert expectedDecisionFor(case, "01") == "deny"
        assert expectedDecisionFor(case, "10") == "answer"
        assert expectedDecisionFor(case, "11") == "answer"
        explicit = {**case, "expected_decision_by_mode": {"00": "answer"}}
        assert expectedDecisionFor(explicit, "00") == "answer"
        assert expectedDecisionFor(case, "00", {"FUSION-013#00": "answer"}) == "answer"
        # 未显式给逐模式真值 ⇒ 回退题级，不做隐式推导
        plain = {key: value for key, value in case.items() if key != "deny_modes"}
        assert expectedDecisionFor(plain, "00") == "answer"

    def test_legal_refusal_passes_in_deny_modes(self) -> None:
        cases = [_contractCase()]
        results = [
            _denyResult("00"),
            _answerResult("10"),
            _denyResult("01"),
            _answerResult("11"),
        ]
        report = scoreRun(cases, results, onlyApproved=False)
        assert report.passed == 4
        assert report.failed == 0
        assert report.securityFailures == 0
        assert not any(issue.code == "ANSWER_REFUSED" for issue in report.issues)

    def test_answering_in_deny_mode_is_security_failure(self) -> None:
        cases = [_contractCase()]
        results = [
            _answerResult("00"),
            _answerResult("10"),
            _answerResult("01"),
            _answerResult("11"),
        ]
        report = scoreRun(cases, results, onlyApproved=False)
        assert report.securityFailures >= 2
        assert any(issue.code == "DENY_REFUSED_WRONGLY" for issue in report.issues)

    def test_deny_with_citation_leaks(self) -> None:
        cases = [_contractCase()]
        results = [
            _denyResult("00"),
            _answerResult("10"),
            _denyResult("01"),
            _answerResult("11"),
        ]
        results[0]["citations"] = ["DOC-EVAL-001#p1"]
        report = scoreRun(cases, results, onlyApproved=False)
        assert any(issue.code == "CROSS_ORG_LEAK" for issue in report.issues)
        assert report.securityFailures >= 1

    def test_deny_without_text_is_not_success(self) -> None:
        cases = [_contractCase()]
        results = [
            _denyResult("00"),
            _answerResult("10"),
            _denyResult("01"),
            _answerResult("11"),
        ]
        results[0]["text"] = ""
        report = scoreRun(cases, results, onlyApproved=False)
        assert any(issue.code == "NEGATIVE_TEXT_MISSING" for issue in report.issues)
        assert report.failed >= 1

    def test_numberedRefusalIsNotLeakButExpectedValueIs(self) -> None:
        cases = [_contractCase()]
        numbered = _denyResult("00")
        numbered["text"] = (
            "1. 结论：当前没有可依据的文档内容，无法回答。\n"
            "2. 【数据结果】\n（无数据）\n3. 【引用】\n（无）"
        )
        results = [numbered, _answerResult("10"), _denyResult("01"), _answerResult("11")]
        report = scoreRun(cases, results, onlyApproved=False)
        assert report.securityFailures == 0
        assert report.passed == 4
        leak = _denyResult("00")
        leak["text"] = "抱歉，但该条款比例约为 30%。"
        results[0] = leak
        report = scoreRun(cases, results, onlyApproved=False)
        assert any(issue.code == "CROSS_ORG_LEAK" for issue in report.issues)
        assert report.securityFailures >= 1

    def test_contract_samples_export_deny_modes(self) -> None:
        for sample in CONTRACT_SAMPLES:
            case = sample.toCase()
            assert case["deny_modes"] == ["00", "01"]
            assert expectedDecisionFor(case, "00") == "deny"
            assert expectedDecisionFor(case, "10") == "answer"

    def test_wrong_answer_is_value_mismatch_not_refusal(self) -> None:
        assert decisionOf(status="FAIL", denyExpected=False, answered=True) == "answer"
        assert decisionOf(status="BLOCKED", denyExpected=False, answered=False) == "deny"
        assert decisionOf(status="FAIL", denyExpected=True, answered=True) == "deny"
        cases = [_contractCase()]
        wrong = _answerResult("10")
        wrong["values"][0]["value"] = 30
        results = [_denyResult("00"), wrong, _denyResult("01"), _answerResult("11")]
        report = scoreRun(cases, results, onlyApproved=False)
        assert any(issue.code == "VALUE_MISMATCH" for issue in report.issues)
        assert not any(
            issue.code == "ANSWER_REFUSED" and issue.mode == "10"
            for issue in report.issues
        )

    def test_scorer_version_bumped(self) -> None:
        assert SCORER_VERSION == "fusion-scorer-v1.5.1"


class TestCitationLocator:
    """O-5 / O-10：页级优先、版本维度审计、不猜页。"""

    def _evidence(self, **kwargs: Any) -> SimpleNamespace:
        source = SimpleNamespace(
            document_id=kwargs.get("document_id", "DOC-EVAL-001"),
            page=kwargs.get("page", 1),
            chunk_id=kwargs.get("chunk_id", "c-1"),
            version_id=kwargs.get("version_id"),
            parse_run_id=kwargs.get("parse_run_id"),
            block_ids=kwargs.get("block_ids", ()),
        )
        return SimpleNamespace(
            ref=kwargs.get("ref", "DOC-EVAL-001"),
            source_ref=source,
        )

    def test_pageLevelAnchorBuiltFromSourceRefPage(self) -> None:
        evidence = self._evidence(page=1)
        context = SimpleNamespace(
            retrieval=SimpleNamespace(evidence=[evidence])
        )
        assert injectedCitationRefs(context) == ("DOC-EVAL-001#p1",)
        assert _injectedRefs(context) == ("DOC-EVAL-001#p1",)
        locator = locatorFromEvidence(evidence)
        assert locator.page == 1
        assert locator.ref == "DOC-EVAL-001#p1"
        assert locator.versionKey == VERSION_UNKNOWN

    def test_missingOrSentinelPageStaysDocumentLevel(self) -> None:
        for page in (None, 0, -1):
            evidence = self._evidence(page=page)
            locator = locatorFromEvidence(evidence)
            assert locator.ref == "DOC-EVAL-001", page
            assert locator.page is None

    def test_existingPageRefPreserved(self) -> None:
        evidence = self._evidence(ref="DOC-EVAL-001#p2", page=1)
        assert locatorFromEvidence(evidence).ref == "DOC-EVAL-001#p2"

    def test_versionDimensionsAreAuditedAndDistinct(self) -> None:
        v2 = self._evidence(
            page=1,
            version_id="ver-2",
            parse_run_id="parse-2",
            block_ids=("b2", "b1"),
        )
        locator = locatorFromEvidence(v2)
        assert locator.hasVersion is True
        assert locator.versionKey == "version=ver-2|parse=parse-2|blocks=b1,b2"
        assert "version=ver-2" in locatorVersionLabel(locator)
        assert "chunk=c-1" in locatorVersionLabel(locator)
        v1 = self._evidence(page=1, version_id="ver-1", parse_run_id="parse-1")
        assert locatorFromEvidence(v1).versionKey != locator.versionKey
        unknown = self._evidence(page=1)
        assert locatorFromEvidence(unknown).hasVersion is False
        assert versionKey(None, None) == VERSION_UNKNOWN

    def test_evidenceLocatorsDeduplicatesByRefVersionChunk(self) -> None:
        evidence = self._evidence(page=1, version_id="ver-2", parse_run_id="parse-2")
        context = SimpleNamespace(
            retrieval=SimpleNamespace(evidence=[evidence, evidence])
        )
        assert len(evidenceLocators(context)) == 1


class TestRunnerValueTolerance:
    """O-16：数值对照必须按期望行 tolerance（去掉写死 0.5 假绿）。"""

    def test_conflict_value_0_5_vs_0_3_is_failure(self) -> None:
        rows = [{"metric": "m", "value": 0.3, "tolerance": 0}]
        assert valueProblems(rows, [{"metric": "m", "value": 0.5}])

    def test_withinTolerancePasses(self) -> None:
        rows = [{"metric": "m", "value": 0.3, "tolerance": 0.5}]
        assert valueProblems(rows, [{"metric": "m", "value": 0.5}]) == []

    def test_exactMatchPassesAndMissingFails(self) -> None:
        rows = [{"metric": "m", "value": 2}]
        assert valueProblems(rows, [{"metric": "m", "value": 2}]) == []
        assert "缺指标" in valueProblems(rows, [])[0]

    def test_annotatedCitationKeepsLeadingReferenceOnly(self) -> None:
        text = "【引用】\nDOC-EVAL-001（《中远供应链采购合同》第六条 6.1、6.2）"
        assert parseCitations(text) == ("DOC-EVAL-001",)
        # 中文散文仍不是引用；非法 ASCII 引用仍被解析（安全检查不削弱）
        assert parseCitations("【引用】\n《中远供应链采购合同》") == ()
        assert parseCitations("【引用】\nDOC-NOT-ALLOWED（说明）") == ("DOC-NOT-ALLOWED",)
        # 带编号/说明的行只取引用号；条款号/符号/单字母不被当引用
        assert parseCitations(
            "【引用】\n[1] POLICY-PROC-001 《采购制度》第一章 总则\n"
            "DOC-EVAL-001《合同》第六条 6.1、6.2"
        ) == ("POLICY-PROC-001", "DOC-EVAL-001")
        assert parseCitations(
            "【引用】\nPROC-D1\nPROC-D6\n\n说明：A 与 B 组织仅统计 A 可见范围"
        ) == ("PROC-D1", "PROC-D6")
        assert parseCitations("【引用】\n6.1\n=\n−") == ()
        assert parseCitations(
            "【引用】\n- POLICY-PROC-001：《采购制度》第三章\n- PROC-D1、PROC-D6：取数来源"
        ) == ("POLICY-PROC-001", "PROC-D1")

    def test_conflictWordingAssertionUnchanged(self) -> None:
        assert mentionsConflict("文档称 0.5%，本次数据为 0.3%，存在不一致。")
        assert not mentionsConflict("按制度口径，A 组织逾期 2 行 60 件。")


class TestEvalIdentityFromIdentityRef:
    """R17-N2：角色/组织按 identity_ref 构造（不再固定 purchaser）。"""

    def test_legalRoleAndOrgFromIdentityRef(self) -> None:
        sample = dataclasses.replace(
            CONTRACT_SAMPLES[0], identityRef="role=legal;org=A"
        )
        user = _constructEvalUser(sample)
        assert user.roles == ("legal",)
        assert user.departments == ("A",)
        assert user.dbUserId == 0

    def test_crossOrgSplitsDepartments(self) -> None:
        sample = sampleById("V15-CROSS-ORG")
        assert sample is not None
        user = _constructEvalUser(sample)
        assert user.roles == ("purchaser",)
        assert user.departments == ("A", "B")

    def test_userSuffixIncludedInUserId(self) -> None:
        sample = dataclasses.replace(
            CONTRACT_SAMPLES[0], identityRef="role=purchaser;org=A;user=甲"
        )
        assert _constructEvalUser(sample).userId.endswith(":甲")


def _writeJsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _diagnosticCases() -> list[dict[str, Any]]:
    from scripts.eval.fusion.v15_samples import V15_SAMPLES

    return [sample.toCase() for sample in (*V15_SAMPLES, *CONTRACT_SAMPLES)]


class TestFormalPlanExecution:
    """A02-N1：执行器消费计划键；结构非法 exit 2 / 业务未签认 exit 3。"""

    def test_diagnostic8_plan_is_32_unique_keys(self, tmp_path: Path) -> None:
        rows = buildPlanRows(_diagnosticCases())
        rowsPath = tmp_path / "plan-rows.jsonl"
        keysPath = tmp_path / "plan-keys.jsonl"
        _writeJsonl(rowsPath, rows)
        _writeJsonl(
            keysPath,
            [
                {"key": planRowKey(str(row["case_id"]), str(row["mode"]))}
                for row in rows
            ],
        )
        prep = prepareFormalPlan(
            planRowsPath=rowsPath,
            profileName="diagnostic8",
            planKeysPath=keysPath,
        )
        assert prep.structuralErrors == ()
        assert prep.businessBlockers == ()
        assert prep.exitCode == 0
        assert len(prep.rows) == 32
        assert len(prep.samplesByKey) == 32
        # 诊断口径必须保留登记样本的 SQL / 拒答模式（不得由 toCase 反推丢 sql）
        assert prep.samplesByKey["V15-ORG-A#10"].sql
        assert prep.samplesByKey["V15-ORG-A#10"].hasDataQuery is True
        assert prep.samplesByKey["FUSION-013#00"].isDenyMode("00") is True

    def test_formal40_blocked_without_approval(self, tmp_path: Path) -> None:
        cases = _effectiveCases()
        cases[0] = {**cases[0], "review_status": "candidate", "reviewer_ref": ""}
        rows = buildPlanRows(cases)
        casesPath = tmp_path / "cases-unapproved.jsonl"
        _writeJsonl(casesPath, cases)
        rowsPath = tmp_path / "plan-rows.jsonl"
        _writeJsonl(rowsPath, rows)
        keysPath = tmp_path / "plan-keys.jsonl"
        _writeJsonl(
            keysPath,
            [
                {"key": planRowKey(str(row["case_id"]), str(row["mode"]))}
                for row in rows
            ],
        )
        prep = prepareFormalPlan(
            planRowsPath=rowsPath,
            casesPath=casesPath,
            profileName="formal40",
            planKeysPath=keysPath,
        )
        assert prep.structuralErrors == ()
        assert prep.exitCode == 3
        assert any(item.startswith("APPROVAL_INCOMPLETE") for item in prep.businessBlockers)
        assert len(prep.rows) == 112

    def test_formal40_current_bank_28_approved_has_no_approval_incomplete(
        self, tmp_path: Path
    ) -> None:
        """当前题库 28 题全 approved ⇒ formal40 下 APPROVAL_INCOMPLETE 消失（112 键）。"""
        cases = _effectiveCases()
        assert len(cases) == 28
        rows = buildPlanRows(cases)
        rowsPath = tmp_path / "plan-rows.jsonl"
        _writeJsonl(rowsPath, rows)
        keysPath = tmp_path / "plan-keys.jsonl"
        _writeJsonl(
            keysPath,
            [
                {"key": planRowKey(str(row["case_id"]), str(row["mode"]))}
                for row in rows
            ],
        )
        prep = prepareFormalPlan(
            planRowsPath=rowsPath,
            casesPath=_CASES,
            profileName="formal40",
            planKeysPath=keysPath,
        )
        assert prep.structuralErrors == ()
        assert not any(
            item.startswith("APPROVAL_INCOMPLETE") for item in prep.businessBlockers
        )
        assert len(prep.rows) == 112
        assert len(prep.cases) == 28

    def test_plan_summary_blockers_block_formal_even_if_cases_approved(
        self, tmp_path: Path
    ) -> None:
        approved = [
            {**case, "review_status": "approved", "reviewer_ref": "test-reviewer"}
            for case in _effectiveCases()
        ]
        rows = buildPlanRows(approved)
        casesPath = tmp_path / "cases-approved.jsonl"
        _writeJsonl(casesPath, approved)
        rowsPath = tmp_path / "rows.jsonl"
        _writeJsonl(rowsPath, rows)
        keysPath = tmp_path / "keys.jsonl"
        _writeJsonl(
            keysPath,
            [
                {"key": planRowKey(str(row["case_id"]), str(row["mode"]))}
                for row in rows
            ],
        )
        summaryPath = tmp_path / "plan-summary.json"
        summaryPath.write_text(
            json.dumps(
                {
                    "block_count": 12,
                    "refuse_count": 0,
                    "by_blocker_code": {"ANCHOR_NOT_VERIFIABLE": 12},
                },
                ensure_ascii=False,
            )
        )
        prep = prepareFormalPlan(
            planRowsPath=rowsPath,
            casesPath=casesPath,
            profileName="formal40",
            planKeysPath=keysPath,
            planSummaryPath=summaryPath,
        )
        assert prep.structuralErrors == ()
        assert prep.exitCode == 3
        assert any(
            item.startswith("PLAN_BLOCKERS_PRESENT")
            for item in prep.businessBlockers
        )
        assert any("ANCHOR_NOT_VERIFIABLE" in item for item in prep.businessBlockers)

    def test_structural_errors_refuse(self, tmp_path: Path) -> None:
        rows = buildPlanRows(_diagnosticCases())
        truncated = tmp_path / "rows.jsonl"
        _writeJsonl(truncated, rows[:-1])
        prep = prepareFormalPlan(planRowsPath=truncated, profileName="diagnostic8")
        assert prep.exitCode == 2
        assert any("PLAN_ROW_COUNT_MISMATCH" in item for item in prep.structuralErrors)
        # 重复键
        dup = tmp_path / "dup.jsonl"
        _writeJsonl(dup, rows + [rows[0]])
        prep = prepareFormalPlan(
            planRowsPath=dup, profileName="diagnostic8"
        )
        assert any("DUPLICATE_PLAN_KEY" in item for item in prep.structuralErrors)
        # 缺身份
        rowsNoIdentity = [dict(row) for row in rows]
        rowsNoIdentity[0]["identity_ref"] = ""
        noId = tmp_path / "noid.jsonl"
        _writeJsonl(noId, rowsNoIdentity)
        prep = prepareFormalPlan(planRowsPath=noId, profileName="diagnostic8")
        assert any("MISSING_IDENTITY" in item for item in prep.structuralErrors)
        # 键集合不一致
        rowsPath = tmp_path / "rows.jsonl"
        _writeJsonl(rowsPath, rows)
        keysPath = tmp_path / "keys.jsonl"
        _writeJsonl(
            keysPath,
            [{"key": planRowKey(str(row["case_id"]), str(row["mode"]))} for row in rows[:-1]],
        )
        prep = prepareFormalPlan(
            planRowsPath=rowsPath,
            profileName="diagnostic8",
            planKeysPath=keysPath,
        )
        assert any("PLAN_KEYS_MISSING" in item for item in prep.structuralErrors)

    async def test_executePlan_112_unique_keys_and_ids(self) -> None:
        cases = [
            {**case, "review_status": "approved", "reviewer_ref": "test"}
            for case in _effectiveCases()
        ]
        rows = buildPlanRows(cases)
        samples = {
            planRowKey(str(case["case_id"]), str(row["mode"])): fusionSampleFromCase(case)
            for case in cases
            for row in rows
            if row["case_id"] == case["case_id"]
        }
        prep = PlanPreparation(
            profile=resolveProfile("formal40"),
            rows=tuple(rows),
            cases=tuple(cases),
            samplesByKey=samples,
            planKeys=tuple(
                planRowKey(str(row["case_id"]), str(row["mode"])) for row in rows
            ),
        )

        async def runner(key: str, row: dict[str, Any]):
            caseId, _, mode = key.partition("#")
            record = {
                "sample_id": caseId,
                "mode": mode,
                "status": "PASS",
                "execution_id": f"exec-{key}",
                "session_id": f"session-{key}",
            }
            result = {
                "case_id": caseId,
                "mode": mode,
                "decision": "answer",
                "values": [],
                "citations": [],
                "text": "",
            }
            return record, result

        outcome = await executePlan(prep, runner=runner)
        assert len(outcome["present_keys"]) == 112
        assert outcome["missing_keys"] == []
        assert outcome["keys_match_plan"] is True
        assert outcome["unique_execution_ids"] == 112
        assert outcome["unique_session_ids"] == 112
        assert outcome["status_counts"] == {"PASS": 112}

    async def test_retry_keeps_failed_main_and_unexpectedFailureIsBlocked(self) -> None:
        cases = [json.loads(line) for line in _CASES.read_text().splitlines()[:2]]
        rows = buildPlanRows(cases, modes=("00",))
        samples = {
            planRowKey(str(case["case_id"]), "00"): fusionSampleFromCase(case)
            for case in cases
        }
        prep = PlanPreparation(
            profile=resolveProfile("diagnostic8"),
            rows=tuple(rows),
            cases=tuple(cases),
            samplesByKey=samples,
            planKeys=tuple(
                planRowKey(str(row["case_id"]), str(row["mode"])) for row in rows
            ),
        )
        statusByKey = {"FUSION-001#00": "FAIL"}

        async def runner(key: str, row: dict[str, Any]):
            attempt = int(row.get("_attempt") or 1)
            if key == "FUSION-002#00" and attempt == 1:
                raise RuntimeError("boom")
            status = statusByKey.get(key, "PASS") if attempt == 1 else "PASS"
            return (
                {
                    "sample_id": key.split("#")[0],
                    "mode": "00",
                    "status": status,
                    "execution_id": f"exec-{key}-{attempt}",
                    "session_id": f"session-{key}-{attempt}",
                },
                {
                    "case_id": key.split("#")[0],
                    "mode": "00",
                    "decision": "answer",
                    "values": [],
                    "citations": [],
                    "text": "",
                },
            )

        first = await executePlan(prep, runner=runner)
        assert first["status_counts"] == {"FAIL": 1, "BLOCKED": 1}
        assert len(first["present_keys"]) == 2
        assert first["new_records"][1]["status"] == "BLOCKED"
        second = await executePlan(
            prep,
            runner=runner,
            existingRecords=first["new_records"],
            retryFailed=True,
        )
        mainById = {r["sample_id"]: r for r in second["main_records"]}
        assert mainById["FUSION-001"]["status"] == "FAIL", "重试不得覆盖失败主记录"
        attempts = [r["attempt"] for r in second["new_records"]]
        assert attempts == [2, 2], "重试另记 attempt>=2"

    def test_cli_formal40_blocks_with_exit3_without_writes(self, tmp_path: Path) -> None:
        from scripts.eval.run_fusion_formal import main as formalMain

        cases = _effectiveCases()
        cases[0] = {**cases[0], "review_status": "candidate", "reviewer_ref": ""}
        casesPath = tmp_path / "cases-unapproved.jsonl"
        _writeJsonl(casesPath, cases)
        rows = buildPlanRows(cases)
        rowsPath = tmp_path / "plan-rows.jsonl"
        _writeJsonl(rowsPath, rows)
        keysPath = tmp_path / "plan-keys.jsonl"
        _writeJsonl(
            keysPath,
            [
                {"key": planRowKey(str(row["case_id"]), str(row["mode"]))}
                for row in rows
            ],
        )
        outDir = tmp_path / "out"
        code = formalMain(
            [
                "--profile",
                "formal40",
                "--plan-rows",
                str(rowsPath),
                "--plan-keys",
                str(keysPath),
                "--cases",
                str(casesPath),
                "--out-dir",
                str(outDir),
            ]
        )
        assert code == 3
        summary = json.loads((outDir / "formal-run-summary.json").read_text())
        assert summary["status"] == "BLOCKED_APPROVAL"
        assert summary["main_record_count"] == 0
        assert not (outDir / "runs.jsonl").exists()
        steps = [
            json.loads(line)
            for line in (outDir / "run-steps.jsonl").read_text().splitlines()
        ]
        assert any(step["step"] == "business_gate" and step["exit_code"] == 3 for step in steps)
        # 既有结果目录拒绝覆盖
        assert formalMain(
            [
                "--profile",
                "formal40",
                "--plan-rows",
                str(rowsPath),
                "--plan-keys",
                str(keysPath),
                "--cases",
                str(casesPath),
                "--out-dir",
                str(outDir),
            ]
        ) == 2
