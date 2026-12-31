"""V1.5 INT-03.T02 名册校验单测（逐题绑定 / 未绑定项 / 12 项争议处置）。

覆盖：

- 七个绑定维度的判定（时点 / 角色 / 批准人 / 预期行 / 证据 / 模型 / 配置版本）；
- **INT-03.C01**：把候选题混入正式集 ⇒ 预检**拦截**，并报告缺项与争议责任人；
- 12 项口径争议逐条处置（2027-01-01 已全部裁定）。

（纯离线：不连 DB、不调模型。）
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.eval.fusion.approval import evaluateCaseGaps, isBusinessApproved
from scripts.eval.fusion.disputes import DISPUTES
from scripts.eval.fusion.roster_check import (
    BINDING_BOUND,
    BINDING_DIMENSIONS,
    bindingRows,
    disputeDispositionRows,
    rosterCheckSummary,
    unboundRows,
)
from scripts.eval.fusion.schema import loadCasesFile
from scripts.eval.fusion.sets import buildOfficialSet
from scripts.eval.fusion.signing import sampleFingerprint
from scripts.eval.fusion.v152_roster import (
    ROSTER_COLUMNS,
    approvedRosterRows,
    approvedRosterSummary,
    rosterDedupKey,
)

_CASES = (
    Path(__file__).resolve().parents[3]
    / "scripts"
    / "eval"
    / "fixtures"
    / "fusion"
    / "cases.jsonl"
)


def _cases() -> list[dict]:
    loaded, errors = loadCasesFile(_CASES)
    assert not errors, errors
    return [case for case in loaded if isinstance(case, dict)]


def _cleanApprovedCase() -> dict:
    """合成一道**全部闸门齐备**的已签核题（测试构造，非业务签核）。

    用合成题号 ⇒ 不落在 12 项争议的影响面内 ⇒ 可用于断言「正式集准入」。
    """
    return {
        "case_id": "FUSION-901",
        "contract": "fusion-case-v1",
        "domain": "采购数据",
        "question": "截至 2026-12-14，A 组织逾期欠交多少件？",
        "as_of": "2026-12-14",
        "identity_ref": "role=purchaser;org=A",
        "snapshot": "snapshot=PROC-2026-12-14",
        "expected_rows": [
            {
                "metric": "overdue_units",
                "value": 60,
                "unit": "件",
                "granularity": "组织",
                "tolerance": 0,
            }
        ],
        "evidence_refs": ["PROC-D1"],
        "expected_decision": "answer",
        "review_status": "approved",
        "reviewer_ref": "test-reviewer",
        "model_ref": "test-model",
        "reviewer_signed_at": "2026-12-20",
        "review_valid_until": "2027-12-31",
        "signed_fixture_sha256": sampleFingerprint(),
        "owner": "procurement-domain-owner",
    }


def _approvedCase(case: dict) -> dict:
    """把候选题改成「已签核且凭据齐备」（**测试构造**，非业务签核）。"""
    return {
        **case,
        "review_status": "approved",
        "reviewer_ref": "test-reviewer",
        "model_ref": "test-model",
        "reviewer_signed_at": "2026-12-20",
        "review_valid_until": "2027-12-31",
        "signed_fixture_sha256": sampleFingerprint(),
    }


class TestBindingDimensions:
    def test_allSevenDimensionsAreRegistered(self) -> None:
        assert BINDING_DIMENSIONS == (
            "as_of",
            "role",
            "approver",
            "expected_rows",
            "evidence",
            "model",
            "config_version",
        )

    def test_candidateCaseIsPartialNotBound(self) -> None:
        """2027-01-01 逐题签核后：28 题七维度齐备（bound）；驳回 12 题仍未绑定。"""
        rows = bindingRows(_cases(), today="2026-12-22", sampleFingerprint=sampleFingerprint())
        assert len(rows) == 40
        bound = [row for row in rows if row.bindingStatus == BINDING_BOUND]
        assert len(bound) == 28, "逐题签核 ⇒ 28 题绑定齐备"
        rejected = [row for row in rows if row.bindingStatus != BINDING_BOUND]
        assert len(rejected) == 12, "12 题书面驳回（未签核）"
        # 驳回题：未签核 + 未绑模型 + 样本未绑定 ⇒ 这三个维度必然 unbound
        first = rejected[0]
        assert "approver" in first.unboundDimensions
        assert "model" in first.unboundDimensions
        assert "config_version" in first.unboundDimensions
        # 时点 / 角色 / 预期行 / 证据 是登记齐备的
        for dimension in ("as_of", "role", "expected_rows", "evidence"):
            assert dimension in first.boundDimensions

    def test_fullyApprovedCaseIsBound(self) -> None:
        case = _approvedCase(_cases()[0])
        rows = bindingRows([case], today="2026-12-22", sampleFingerprint=sampleFingerprint())
        assert rows[0].bindingStatus == BINDING_BOUND
        assert rows[0].unboundDimensions == ()

    def test_expiredCredentialLeavesConfigVersionUnbound(self) -> None:
        case = {**_approvedCase(_cases()[0]), "review_valid_until": "2026-01-01"}
        rows = bindingRows([case], today="2026-12-22", sampleFingerprint=sampleFingerprint())
        assert "config_version" in rows[0].unboundDimensions
        assert rows[0].bindingStatus != BINDING_BOUND

    def test_changedSampleInvalidatesConfigVersion(self) -> None:
        case = {**_approvedCase(_cases()[0]), "signed_fixture_sha256": "0" * 64}
        rows = bindingRows([case], today="2026-12-22", sampleFingerprint=sampleFingerprint())
        assert "config_version" in rows[0].unboundDimensions

    def test_unregisteredEvidenceReferenceIsUnbound(self) -> None:
        case = _approvedCase({**_cases()[0], "evidence_refs": ["NO-SUCH-SOURCE-001"]})
        rows = bindingRows([case], today="2026-12-22", sampleFingerprint=sampleFingerprint())
        assert "evidence" in rows[0].unboundDimensions

    def test_denyCaseNeedsNoEvidence(self) -> None:
        deny = {
            "case_id": "FUSION-027",
            "contract": "fusion-case-v1",
            "domain": "权限撤权",
            "question": "撤权后是否还能取到旧结果？",
            "as_of": "2026-12-14",
            "identity_ref": "role=purchaser;org=A",
            "snapshot": "snapshot=PROC-2026-12-14",
            "expected_rows": [],
            "evidence_refs": [],
            "expected_decision": "deny",
            "review_status": "approved",
            "reviewer_ref": "test-reviewer",
            "model_ref": "test-model",
            "reviewer_signed_at": "2026-12-20",
            "review_valid_until": "2027-12-31",
            "signed_fixture_sha256": sampleFingerprint(),
            "owner": "security-owner",
        }
        rows = bindingRows([deny], today="2026-12-22", sampleFingerprint=sampleFingerprint())
        assert "evidence" in rows[0].boundDimensions
        assert "expected_rows" in rows[0].boundDimensions


class TestCandidateMixedIntoOfficialSet:
    """INT-03.C01：把候选题混入正式集 ⇒ 预检拦截 + 报告缺项与争议责任人。"""

    def test_candidateIsExcludedFromOfficialSet(self) -> None:
        """候选题混入正式集 ⇒ **不进正式集**（且不扩充分母）。"""
        cases = _cases()
        approved = _cleanApprovedCase()
        mixed = {**cases[1], "review_status": "candidate", "reviewer_ref": None}
        official = buildOfficialSet(
            [approved, mixed], today="2026-12-22", fingerprint=sampleFingerprint()
        )
        excluded = {entry.caseId: entry.reason for entry in official.excluded}
        assert excluded[mixed["case_id"]] == "not_approved"
        # 已签核但仍有未决缺件（这里：来源不可追溯）⇒ 同样不进正式集（open_gaps）
        withGap = {**approved, "evidence_refs": ["NO-SUCH-SOURCE-001"]}
        official2 = buildOfficialSet(
            [withGap, mixed], today="2026-12-22", fingerprint=sampleFingerprint()
        )
        excluded2 = {entry.caseId: entry.reason for entry in official2.excluded}
        assert excluded2[withGap["case_id"]] == "open_gaps"
        assert official2.caseIds == []

    def test_everyRegisteredSourceHasPendingTruth(self) -> None:
        """2027-01-01 业务签认（孙启琳：Q2～Q5 / Q7 / Q9 / Q10 / Q11 / Q12 裁定）后
        来源真值均已确认 ⇒ truthPending 全为 False（TRUTH_PENDING 不再阻断）。"""
        from scripts.eval.fusion.sources import EVIDENCE_SOURCES

        assert all(source.truthPending is False for source in EVIDENCE_SOURCES)

    def test_corpusCaseWithOpenDisputeStaysOutOfOfficialSet(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """带未决争议的题即使签核齐备也**不进正式集**（open_gaps）。

        12 项争议已于 2027-01-01 全部裁定；此处把「已裁定」判定临时关掉以验证闸门本身。
        """
        import scripts.eval.fusion.approval as approval

        monkeypatch.setattr(approval, "isDisputeResolved", lambda _code: False)
        cases = _cases()
        approved = _approvedCase(cases[0])
        official = buildOfficialSet(
            [approved], today="2026-12-22", fingerprint=sampleFingerprint()
        )
        assert official.caseIds == []
        assert official.excluded[0].reason == "open_gaps"

    def test_approvedWithoutReviewerEvidenceIsStillRejected(self) -> None:
        cases = _cases()
        forged = {**cases[0], "review_status": "approved", "reviewer_ref": None}
        assert isBusinessApproved(forged) is False
        official = buildOfficialSet(
            [forged], today="2026-12-22", fingerprint=sampleFingerprint()
        )
        assert official.caseIds == []
        assert official.excluded[0].reason == "not_approved"

    def test_gapTableReportsMissingItemAndDisputeOwner(self) -> None:
        cases = _cases()
        mixed = {**cases[1], "review_status": "candidate", "reviewer_ref": None}
        gaps = evaluateCaseGaps(
            mixed, today="2026-12-22", sampleFingerprint=sampleFingerprint()
        )
        codes = {gap.gapCode for gap in gaps}
        assert "NO_BUSINESS_APPROVAL" in codes
        # 12 项争议已裁定（2027-01-01）⇒ 不再产生 DISPUTE_* 缺件；
        # 争议责任人仍逐题带出（disputeOwner 来自争议登记，不随裁定消失）
        assert not any(code.startswith("DISPUTE_") for code in codes)
        owners = {gap.disputeOwner for gap in gaps if gap.disputeOwner}
        assert owners, "缺件必须带争议责任人"

    def test_mixedCandidateDoesNotExpandScoreDenominator(self) -> None:
        from scripts.eval.fusion.scoring import scoreRun

        cases = _cases()
        approved = _cleanApprovedCase()
        mixed = {**cases[1], "review_status": "candidate", "reviewer_ref": None}
        result = {
            "case_id": approved["case_id"],
            "mode": "00",
            "attempt": 1,
            "decision": "answer",
            "values": [
                {
                    "metric": row["metric"],
                    "value": row["value"],
                    "unit": row["unit"],
                    "granularity": row["granularity"],
                }
                for row in approved["expected_rows"]
            ],
            "citations": list(approved["evidence_refs"]),
            "text": "回答正文",
        }
        report = scoreRun([approved, mixed], [result], onlyApproved=True)
        assert report.evaluatedCases == 1
        assert report.approvedCount == 1


class TestDisputeDisposition:
    def test_twelveDisputesAreRegistered(self) -> None:
        assert len(DISPUTES) == 12
        rows = disputeDispositionRows(_cases())
        assert len(rows) == 12
        assert [row.code for row in rows] == [d.code for d in DISPUTES]

    def test_everyDisputeHasOwnerAndClosingCondition(self) -> None:
        for row in disputeDispositionRows(_cases()):
            assert row.owner
            assert row.requiredToClose
            # 2027-01-01 孙启琳裁定 12 项 ⇒ 状态 = 已裁定 + 裁定结论非空
            assert row.status == "已裁定"
            assert row.ruling, "已裁定必须带裁定结论"

    def test_blockedCaseCountCountsCurrentCorpus(self) -> None:
        rows = disputeDispositionRows(_cases())
        byCode = {row.code: row for row in rows}
        assert byCode["Q2"].blockedCaseCount > 0
        assert byCode["Q1"].blockedCaseCount > 0

    def test_summaryReportsBoundDimensions(self) -> None:
        rows = bindingRows(_cases(), today="2026-12-22", sampleFingerprint=sampleFingerprint())
        summary = rosterCheckSummary(rows, disputeDispositionRows(_cases()))
        assert summary["total"] == 40
        assert summary["officialReady"] == 28
        assert summary["disputeOpenCount"] == 0
        assert summary["unboundByDimension"]["approver"] == 12

    def test_unboundRowsAreSubsetOfBindingRows(self) -> None:
        rows = bindingRows(_cases(), today="2026-12-22", sampleFingerprint=sampleFingerprint())
        unbound = unboundRows(rows)
        assert len(unbound) == 12, "只有驳回 12 题仍未绑定"
        assert all(row.bindingStatus != BINDING_BOUND for row in unbound)
        assert all(row.requiredToClose for row in unbound)


class TestRosterCli:
    def test_cliProducesFourArtifacts(self, tmp_path: Path) -> None:
        from scripts.eval.run_fusion_v15 import main as runMain

        exitCode = runMain(
            [
                "--today",
                "2026-12-22",
                "--sample-fingerprint",
                sampleFingerprint(),
                "roster",
                "--out-dir",
                str(tmp_path),
            ]
        )
        assert exitCode == 0  # 2027-01-01 逐题签核后已有业务批准
        for name in (
            "roster-binding.csv",
            "roster-unbound.csv",
            "roster-disputes.csv",
            "roster-summary.json",
        ):
            assert (tmp_path / name).is_file(), name
        summary = json.loads((tmp_path / "roster-summary.json").read_text(encoding="utf-8"))
        assert summary["officialReady"] == 28
        assert summary["disputeCount"] == 12
        assert summary["disputeOpenCount"] == 0


class TestApprovedRoster:
    """V1.5.2 INT-03 实际名册（approved-roster.csv）的口径。"""

    def _rows(self, **kwargs):
        loaded = loadCasesFile(str(_CASES))
        cases = [case for case in loaded[0] if isinstance(case, dict)]
        return approvedRosterRows(cases, **kwargs)

    def test_everyCaseIsListed(self) -> None:
        rows = self._rows()
        assert len(rows) == 40
        assert [row["case_id"] for row in rows] == [
            f"FUSION-{index:03d}" for index in range(1, 41)
        ]

    def test_signedCasesAreBusinessApproved(self) -> None:
        """2027-01-01 逐题签核（A04-40，孙启琳）：28 题 approved / 12 题 rejected。"""
        rows = self._rows()
        approved = [row for row in rows if row["approval_state"] == "approved"]
        assert len(approved) == 28
        summary = approvedRosterSummary(rows)
        assert summary["approved"] == 28
        assert summary["byApprovalState"].get("rejected") == 12
        assert "可签" in summary["g2Status"]

    def test_rosterColumnsAreStable(self) -> None:
        rows = self._rows()
        assert list(rows[0].keys()) == list(ROSTER_COLUMNS)

    def test_contractClauseAnchorIsVerifiableButTruthPending(self) -> None:
        """013 / 014：锚点可核（DOC-EVAL-001#p1）⇒ 不得记成锚点不可核。"""
        rows = {row["case_id"]: row for row in self._rows()}
        for caseId in ("FUSION-013", "FUSION-014"):
            row = rows[caseId]
            assert row["answerability"] != "anchor_not_verifiable"
            assert "ANCHOR_NOT_VERIFIABLE" not in row["g2_blockers"]

    def test_anchorNotVerifiableQuestionsAreFlagged(self) -> None:
        """015～020：``DOC-EVAL-002#clause-N`` 在登记产物里不可核。"""
        rows = {row["case_id"]: row for row in self._rows()}
        for caseId in ("FUSION-015", "FUSION-016", "FUSION-020"):
            assert rows[caseId]["answerability"] == "anchor_not_verifiable"

    def test_placeholderQuestionsAreFlagged(self) -> None:
        """016～021、025、029～031、033：占位值不得签署。"""
        rows = {row["case_id"]: row for row in self._rows()}
        for caseId in ("FUSION-016", "FUSION-021", "FUSION-025", "FUSION-033"):
            assert "TRUTH_PLACEHOLDER" in rows[caseId]["gap_codes"]

    def test_unmeasuredQuestionsAreNotCountedAsAnswerable(self) -> None:
        rows = {row["case_id"]: row for row in self._rows()}
        assert rows["FUSION-001"]["answerability"] == "not_measured"
        assert rows["FUSION-001"]["measured_modes"] == ""

    def test_measuredColumnsAreFilledFromRuns(self) -> None:
        runs = [
            {
                "sample_id": "FUSION-013",
                "mode": "10",
                "status": "PASS",
                "values": [
                    {
                        "metric": "late_delivery_deduction_rate",
                        "value": 0.3,
                        "unit": "%",
                        "granularity": "合同条款",
                    }
                ],
                "citations": ["DOC-EVAL-001"],
            }
        ]
        rows = {row["case_id"]: row for row in self._rows(runs=runs)}
        row = rows["FUSION-013"]
        assert row["answerability"] == "measured_answerable"
        assert row["value_match"] == "yes"
        assert row["measured_modes"] == "10"
        assert row["citation_state"] == "document_level"

    def test_valueConflictIsReportedAsMeasuredConflict(self) -> None:
        runs = [
            {
                "sample_id": "FUSION-014",
                "mode": "10",
                "status": "FAIL",
                "values": [
                    {
                        "metric": "prepayment_rate",
                        "value": 30,
                        "unit": "%",
                        "granularity": "合同条款",
                    }
                ],
                "citations": ["DOC-EVAL-001"],
            }
        ]
        rows = {row["case_id"]: row for row in self._rows(runs=runs)}
        assert rows["FUSION-014"]["answerability"] == "measured_value_conflict"
        assert "ANSWERABILITY_MEASURED_VALUE_CONFLICT" in (
            rows["FUSION-014"]["g2_blockers"]
        )


class TestRosterDedupKey:
    """V1.5.2 INT-03 L2：正式名册按**业务真值 / 审批人 / 时间 / 题目版本 / 原件定位**去重。"""

    def _case(self, **overrides):
        case = {
            "case_id": "FUSION-001",
            "domain": "采购数据",
            "question": "A 组织的逾期订单行有多少行？",
            "as_of": "2026-12-14",
            "identity_ref": "role=purchaser;org=A",
            "snapshot": "snapshot=PROC-2026-12-14",
            "expected_rows": [{"metric": "overdue_rows", "value": 2}],
            "evidence_refs": ["PROC-D1"],
            "expected_decision": "answer",
            "review_status": "candidate",
            "reviewer_ref": None,
            "owner": "procurement-domain-owner",
        }
        case.update(overrides)
        return case

    def test_sameContentYieldsSameKey(self) -> None:
        assert rosterDedupKey(self._case()) == rosterDedupKey(self._case())

    def test_questionNumberIsNotPartOfTheKey(self) -> None:
        """换题号（同一内容）⇒ 同一键 ⇒ 可识别为重复条目。"""
        assert rosterDedupKey(self._case()) == rosterDedupKey(
            self._case(case_id="FUSION-099")
        )

    def test_differentTruthYieldsDifferentKey(self) -> None:
        assert rosterDedupKey(self._case()) != rosterDedupKey(
            self._case(expected_rows=[{"metric": "overdue_rows", "value": 3}])
        )

    def test_differentApproverYieldsDifferentKey(self) -> None:
        assert rosterDedupKey(self._case()) != rosterDedupKey(
            self._case(reviewer_ref="reviewer-a")
        )

    def test_differentTimeYieldsDifferentKey(self) -> None:
        assert rosterDedupKey(self._case()) != rosterDedupKey(
            self._case(review_valid_until="2026-12-31")
        )

    def test_differentQuestionVersionYieldsDifferentKey(self) -> None:
        assert rosterDedupKey(self._case()) != rosterDedupKey(
            self._case(question="A 组织的逾期订单行共有多少行（改口径）？")
        )

    def test_differentOriginalLocatorYieldsDifferentKey(self) -> None:
        assert rosterDedupKey(self._case()) != rosterDedupKey(
            self._case(evidence_refs=["PROC-D6"])
        )

    def test_duplicateRowsAreMarked(self) -> None:
        loaded = loadCasesFile(str(_CASES))
        cases = [case for case in loaded[0] if isinstance(case, dict)]
        duplicated = [*cases, dict(cases[0], case_id="FUSION-901")]
        rows = approvedRosterRows(duplicated)
        marks = [row for row in rows if row["duplicate_of"]]
        assert len(marks) == 1
        assert marks[0]["case_id"] == "FUSION-901"
        assert marks[0]["duplicate_of"] == "FUSION-001"
        summary = approvedRosterSummary(rows)
        assert summary["uniqueAfterDedup"] == summary["total"] - 1


class TestApprovedRulesSource:
    """V1.5.2 R17.T05：``--approved-rules`` 只认 R13 交付的已批准规则来源。

    口径（R17.T05 增补条文）：

    - 必须取 R13 交付的 ``approved-rules.json``（规则号、正式版、生效起止 UTC、
      批准人、来源）；
    - 无批准来源（空表 / 缺失 / 草稿或候选 / 缺字段 / 非法有效期）时，
      规则相关变化一律记 ``UNTRACEABLE``，**不得**用候选预跑或草稿规则充当已批准。
    """

    _VALID_RULE = {
        "ruleCode": "RULE-001",
        "formalVersion": "1",
        "effectiveFromUtc": "2026-12-01",
        "effectiveToUtc": "2099-01-01",
        "approvedBy": "procurement-owner",
        "source": "candidate-17/v152-rule01/1.0",
    }

    def _write(self, tmp_path: Path, payload: object) -> str:
        target = tmp_path / "approved-rules.json"
        target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return str(target)

    def _r13(self, rules: list[object]) -> dict[str, object]:
        return {"schemaVersion": "v152-r13/1.0", "rules": rules, "pending": []}

    def test_emptyR13FileHasNoApprovedSource(self, tmp_path: Path) -> None:
        from scripts.eval.fusion.approved_rules import (
            approvedRuleTrace,
            loadApprovedRules,
        )

        path = self._write(tmp_path, self._r13([]))
        assert loadApprovedRules(path) == ()
        assert approvedRuleTrace(path) == ""

    def test_plainStringListIsNotApprovedSource(self, tmp_path: Path) -> None:
        from scripts.eval.fusion.approved_rules import (
            approvedRuleTrace,
            loadApprovedRules,
        )

        path = self._write(tmp_path, {"rules": ["RULE-DRAFT-001"]})
        assert loadApprovedRules(path) == ()
        assert approvedRuleTrace(path) == ""

    def test_ruleMissingApprovalFieldsIsRejected(self, tmp_path: Path) -> None:
        from scripts.eval.fusion.approved_rules import loadApprovedRules

        partial = {
            key: value
            for key, value in self._VALID_RULE.items()
            if key not in ("approvedBy", "source")
        }
        path = self._write(tmp_path, self._r13([partial]))
        assert loadApprovedRules(path) == ()

    def test_ruleWithInvalidWindowIsRejected(self, tmp_path: Path) -> None:
        from scripts.eval.fusion.approved_rules import loadApprovedRules

        reversedWindow = dict(
            self._VALID_RULE,
            effectiveFromUtc="2027-01-01",
            effectiveToUtc="2026-12-01",
        )
        path = self._write(tmp_path, self._r13([reversedWindow]))
        assert loadApprovedRules(path) == ()
        nonUtc = dict(
            self._VALID_RULE, effectiveFromUtc="2026-12-01T00:00:00+08:00"
        )
        path2 = self._write(tmp_path, self._r13([nonUtc]))
        assert loadApprovedRules(path2) == ()

    def test_validR13RuleIsAcceptedWithTrace(self, tmp_path: Path) -> None:
        from scripts.eval.fusion.approved_rules import (
            approvedRuleTrace,
            loadApprovedRules,
        )

        path = self._write(tmp_path, self._r13([self._VALID_RULE]))
        rules = loadApprovedRules(path)
        assert len(rules) == 1
        assert rules[0].ruleCode == "RULE-001"
        trace = approvedRuleTrace(path)
        assert "RULE-001@1" in trace
        assert "2026-12-01" in trace
        assert "procurement-owner" in trace
        assert "candidate-17" in trace

    def _runs(self, tmp_path: Path) -> str:
        rows = [
            {
                "sample_id": "V15-ORG-A",
                "mode": "00",
                "sql_digest": "aaa",
                "values": [
                    {"metric": "overdue_rows", "value": 2},
                    {"metric": "overdue_units", "value": 60},
                ],
            },
            {
                "sample_id": "V15-ORG-A",
                "mode": "01",
                "sql_digest": "bbb",
                "values": [
                    {"metric": "overdue_rows", "value": 2},
                    {"metric": "overdue_units", "value": 60},
                ],
            },
        ]
        target = tmp_path / "runs.jsonl"
        target.write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8"
        )
        return str(target)

    def _diff(self, tmp_path: Path, runs: str, rulesPath: str | None) -> tuple[int, str]:
        from scripts.eval.run_fusion_v15 import main as runMain

        out = tmp_path / "mode-diff.csv"
        argv = ["diff", "--runs", runs, "--out", str(out)]
        if rulesPath is not None:
            argv += ["--approved-rules", rulesPath]
        exitCode = runMain(argv)
        return exitCode, out.read_text(encoding="utf-8")

    def test_sqlChangeWithoutApprovedSourceIsUntraceable(self, tmp_path: Path) -> None:
        runs = self._runs(tmp_path)
        exitCode, csvText = self._diff(tmp_path, runs, None)
        assert exitCode == 1
        assert "01_vs_00,UNTRACEABLE" in csvText

    def test_sqlChangeWithR13EmptyFileIsUntraceable(self, tmp_path: Path) -> None:
        runs = self._runs(tmp_path)
        path = self._write(tmp_path, self._r13([]))
        exitCode, csvText = self._diff(tmp_path, runs, path)
        assert exitCode == 1
        assert "01_vs_00,UNTRACEABLE" in csvText

    def test_sqlChangeWithDraftRuleFileIsUntraceable(self, tmp_path: Path) -> None:
        runs = self._runs(tmp_path)
        path = self._write(tmp_path, {"rules": ["RULE-DRAFT-001"]})
        exitCode, csvText = self._diff(tmp_path, runs, path)
        assert exitCode == 1
        assert "01_vs_00,UNTRACEABLE" in csvText

    def test_sqlChangeWithApprovedRuleIsTraceable(self, tmp_path: Path) -> None:
        runs = self._runs(tmp_path)
        path = self._write(tmp_path, self._r13([self._VALID_RULE]))
        exitCode, csvText = self._diff(tmp_path, runs, path)
        assert exitCode == 0
        assert "01_vs_00,SAME" in csvText
        assert "RULE-001@1" in csvText

    def test_runnerRuleTraceReadsR13Format(self, tmp_path: Path) -> None:
        from scripts.eval.fusion.v15_runner_docs import ruleTraceOf

        empty = self._write(tmp_path, self._r13([]))
        assert ruleTraceOf(empty) == ""
        draft = self._write(tmp_path, {"rules": ["RULE-DRAFT-001"]})
        assert ruleTraceOf(draft) == ""
        valid = self._write(tmp_path, self._r13([self._VALID_RULE]))
        assert "RULE-001@1" in ruleTraceOf(valid)
