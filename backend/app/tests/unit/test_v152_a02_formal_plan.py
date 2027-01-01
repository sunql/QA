"""V1.5.2 A02 · 正式 28×4 计划闸门单测（有效分母 28 题 = 40 − 12 道驳回题）。

覆盖 A02 任务书 §3「验收与反例」的五类阻断：

- **未批准** ⇒ 退出码 3（``EXIT_NO_APPROVAL``；正式分母为空）；
- **重复**（题号 / 计划键）⇒ 退出码 2（``EXIT_REFUSED``）；
- **缺身份** ⇒ 退出码 2；
- **空规则集** ⇒ 退出码 3（业务尚未批准发布规则）；
- **缺锚点** ⇒ 引用为空 ⇒ 退出码 2；锚点不可核 ⇒ 退出码 3。

另覆盖：112 唯一键干跑（28 有效题 × 4 组；题库 40 题含 12 道 D-11/D-17 驳回题
不进正式分母）、三类口径**分别出目录**、统一语义开关冻结、
输出目录**不得覆盖既有证据**、**不代签**（不写回 ``review_status``）。

（纯离线：不连 DB、不调模型、不写业务数据。）
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.eval.fusion.schema import loadCasesFile
from scripts.eval.fusion.signing import sampleFingerprint
from scripts.eval.fusion.v15_exit import EXIT_NO_APPROVAL, EXIT_OK, EXIT_REFUSED
from scripts.eval.fusion.v152_formal_plan import (
    FORMAL_CASE_COUNT,
    FORMAL_KEY_COUNT,
    PROFILES,
    buildFormalPlan,
    checkRunDir,
    diagnosticCases,
    loadPlanRows,
)
from scripts.eval.fusion.v152_formal_plan_checks import checkApproval
from scripts.eval.fusion.v152_formal_plan_cmd import commandFormalPlan, resolveProfile

_FIXTURES = (
    Path(__file__).resolve().parents[3] / "scripts" / "eval" / "fixtures" / "fusion"
)
_CASES = _FIXTURES / "cases.jsonl"
_PLANS = _FIXTURES / "plans.jsonl"
_APPROVED_RULES = (
    Path(__file__).resolve().parents[4]
    / "Harness"
    / "changes"
    / "2026-12-27-v152-r13"
    / "approved-rules.json"
)


def _cases() -> list[dict]:
    loaded, errors = loadCasesFile(_CASES)
    assert not errors, errors
    return [case for case in loaded if isinstance(case, dict)]


def _effective(cases: list[dict]) -> list[dict]:
    """有效题集：剔除书面驳回题（D-11/D-17 共 12 题）⇒ 28 题。"""
    return [case for case in cases if case.get("review_status") != "rejected"]


def _rejectedIds(cases: list[dict]) -> set[str]:
    return {
        str(case.get("case_id") or "")
        for case in cases
        if case.get("review_status") == "rejected"
    }


def _approved(cases: list[dict]) -> list[dict]:
    """把传入题集标成**业务已批准**（模拟业务签认后的题库；仅测试用）。"""
    return [{**case, "review_status": "approved", "reviewer_ref": "qa-test"} for case in cases]


def _formal(cases: list[dict], **overrides) -> object:
    """跑一次正式计划构建（默认参数与命令一致）。"""
    params = {
        "profile": PROFILES["formal40"],
        "approvedRulesPath": str(_APPROVED_RULES),
        "candidateVersion": "test-sha",
        "modelRef": "test-model",
    }
    params.update(overrides)
    return buildFormalPlan(cases, **params)


def _codes(plan) -> set[str]:
    return {item.code for item in plan.blockers}


def _planArgs(outDir: Path, **overrides):
    """构造 ``plan`` 子命令的参数命名空间。"""
    args = {
        "out_dir": str(outDir),
        "profile": "formal40",
        "cases": str(_CASES),
        "plans": str(_PLANS),
        "approved_rules": str(_APPROVED_RULES),
        "candidate_version": "test-sha",
        "model_ref": "test-model",
        "unified": "0",
        "experiment_note": "",
        "today": "2026-12-29",
        "sample_fingerprint": "",
        "resume": False,
    }
    args.update(overrides)
    return type("Args", (), args)()


# =============================================================================
# 干跑：160 唯一键
# =============================================================================


class TestFormalPlanDryRun:
    def test_produces_112_unique_plan_keys(self) -> None:
        plan = _formal(_cases())

        assert FORMAL_CASE_COUNT == 28
        assert plan.profile.expectedCaseCount == FORMAL_CASE_COUNT
        assert plan.profile.expectedKeyCount == FORMAL_KEY_COUNT == 112
        assert len(plan.rows) == 112
        assert len(plan.uniqueKeys) == 112
        assert len(set(plan.keys)) == 112
        assert plan.planIntegrityOk is True

    def test_plan_keys_cover_twenty_eight_effective_cases_times_four_modes(self) -> None:
        plan = _formal(_cases())

        caseIds = {row["case_id"] for row in plan.rows}
        assert len(caseIds) == 28
        assert {row["mode"] for row in plan.rows} == {"00", "10", "01", "11"}
        for caseId in caseIds:
            modes = {row["mode"] for row in plan.rows if row["case_id"] == caseId}
            assert modes == {"00", "10", "01", "11"}

    def test_rejected_cases_are_excluded_from_formal_plan(self) -> None:
        """D-11/D-17 驳回的 12 题不进正式计划键（题库文件仍是 40 题 / 160 键）。"""
        cases = _cases()
        rejected = _rejectedIds(cases)
        assert len(cases) == 40
        assert len(rejected) == 12

        plan = _formal(cases)

        planCaseIds = {row["case_id"] for row in plan.rows}
        keyCaseIds = {key.split("#", 1)[0] for key in plan.keys}
        assert planCaseIds == keyCaseIds
        assert rejected.isdisjoint(planCaseIds)
        assert planCaseIds == {case["case_id"] for case in _effective(cases)}

    def test_plan_fixture_keys_match_derived_keys(self) -> None:
        """plans.jsonl 仍是题库级 40 题 × 4 = 160 行；按有效题号过滤后逐键一致。"""
        rows, errors = loadPlanRows(_PLANS)

        assert not errors, errors
        assert len(rows) == 160
        plan = _formal(_cases(), planFixtureRows=rows, planFixtureErrors=errors)
        assert "PLAN_FIXTURE_MISMATCH" not in _codes(plan)

    def test_stale_plan_fixture_key_is_blocked(self) -> None:
        rows, errors = loadPlanRows(_PLANS)

        plan = _formal(
            _cases(),
            planFixtureRows=[*rows, {"case_id": "FUSION-999", "mode": "00"}],
            planFixtureErrors=errors,
        )
        assert "PLAN_FIXTURE_MISMATCH" in _codes(plan)
        assert plan.planIntegrityOk is False


# =============================================================================
# 反例一：未批准
# =============================================================================


class TestUnapprovedBlocked:
    def test_no_approval_blocks_with_no_approval_exit_code(self) -> None:
        cases = _cases()
        cases[0] = {**cases[0], "review_status": "candidate", "reviewer_ref": ""}

        plan = _formal(cases)

        assert "APPROVAL_INCOMPLETE" in _codes(plan)
        assert plan.refuseBlockers == []
        assert plan.blockBlockers

    def test_current_bank_passes_approval_gate(self) -> None:
        """当前题库 28 题全 approved ⇒ APPROVAL_INCOMPLETE 消失（正式分母 = 28）。"""
        cases = _cases()
        effective = _effective(cases)
        assert len(effective) == 28
        assert all(case["review_status"] == "approved" for case in effective)

        plan = _formal(cases)

        assert "APPROVAL_INCOMPLETE" not in _codes(plan)
        assert checkApproval(effective, PROFILES["formal40"]) == []
        rejected = _rejectedIds(cases)
        assert len(rejected) == 12
        assert rejected.isdisjoint({row["case_id"] for row in plan.rows})
        assert rejected.isdisjoint({key.split("#", 1)[0] for key in plan.keys})

    def test_approval_does_not_silently_pass_other_gates(self, tmp_path: Path) -> None:
        """批准通过不意味着其它闸门自动开（用**空规则表夹具**验证：获准规则为空仍阻断）。"""
        emptyRules = tmp_path / "empty-approved-rules.json"
        emptyRules.write_text(
            json.dumps({"schemaVersion": "v152-r13/1.0", "rules": []}), encoding="utf-8"
        )
        plan = _formal(
            _approved(_effective(_cases())), approvedRulesPath=str(emptyRules)
        )

        codes = _codes(plan)
        assert "APPROVAL_INCOMPLETE" not in codes
        assert "APPROVED_RULES_EMPTY" in codes
        assert "DISPUTE_OPEN" not in codes, "2027-01-01 裁定后不再有未决争议"
        assert not plan.refuseBlockers

    def test_truth_placeholder_and_unverifiable_anchor_still_block(self) -> None:
        """真值占位 / 锚点不可核仍是业务阻断（用有效题集构造，驳回题已不进分母）。"""
        cases = _approved(_effective(_cases()))
        cases[0] = {
            **cases[0],
            "case_id": "FUSION-016",
            "evidence_refs": ["DOC-EVAL-002#clause-3"],
        }

        plan = _formal(cases)

        codes = _codes(plan)
        assert "TRUTH_PLACEHOLDER" in codes
        assert "ANCHOR_NOT_VERIFIABLE" in codes

    def test_command_returns_no_approval_exit_code(self, tmp_path: Path) -> None:
        code = commandFormalPlan(_planArgs(tmp_path / "formal40"))

        assert code == EXIT_NO_APPROVAL

    def test_command_writes_plan_keys_even_when_blocked(self, tmp_path: Path) -> None:
        """业务未签认时，计划本体仍成立 ⇒ 键文件照出（技术准备证据）。"""
        outDir = tmp_path / "formal40"
        commandFormalPlan(_planArgs(outDir))

        keys = [
            json.loads(line)["key"]
            for line in (outDir / "plan-keys.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        assert len(keys) == 112
        assert len(set(keys)) == 112


# =============================================================================
# 反例二：重复
# =============================================================================


class TestDuplicateBlocked:
    def test_duplicate_case_id_blocks(self) -> None:
        cases = _cases()
        duplicated = [*cases, cases[0]]

        plan = _formal(duplicated)

        assert "DUPLICATE_CASE_ID" in _codes(plan)
        assert plan.planIntegrityOk is False

    def test_duplicate_plan_key_blocks(self) -> None:
        cases = _cases()
        # 同题号出现两次 ⇒ 同一 (题号, 模式) 键重复。
        duplicated = [*cases, {**cases[0], "question": "另一个问题"}]

        plan = _formal(duplicated)

        assert "DUPLICATE_PLAN_KEY" in _codes(plan)

    def test_wrong_case_count_blocks(self) -> None:
        plan = _formal(_cases()[:39])

        assert "CASE_COUNT_MISMATCH" in _codes(plan)
        assert "KEY_COUNT_MISMATCH" in _codes(plan)


# =============================================================================
# 反例三：缺身份
# =============================================================================


class TestMissingIdentityBlocked:
    def test_missing_identity_ref_blocks(self) -> None:
        cases = _cases()
        cases[0] = {**cases[0], "identity_ref": ""}

        plan = _formal(cases)

        assert "MISSING_IDENTITY" in _codes(plan)
        assert plan.planIntegrityOk is False

    def test_identity_without_org_blocks(self) -> None:
        cases = _cases()
        cases[0] = {**cases[0], "identity_ref": "role=purchaser"}

        plan = _formal(cases)

        assert "INVALID_IDENTITY" in _codes(plan)

    def test_missing_snapshot_blocks(self) -> None:
        cases = _cases()
        cases[0] = {**cases[0], "snapshot": ""}

        plan = _formal(cases)

        assert "MISSING_SNAPSHOT" in _codes(plan)
        assert plan.planIntegrityOk is False


# =============================================================================
# 反例三b：版本声明缺失（候选版本 / 模型版本）
# =============================================================================


class TestMissingVersionBlocked:
    def test_missing_candidate_version_refuses(self) -> None:
        plan = _formal(_cases(), candidateVersion="")

        assert "VERSION_UNDECLARED" in _codes(plan)
        assert "VERSION_UNDECLARED" in {item.code for item in plan.refuseBlockers}

    def test_missing_model_ref_refuses(self) -> None:
        plan = _formal(_cases(), modelRef="")

        assert "MODEL_REF_UNDECLARED" in _codes(plan)
        assert "MODEL_REF_UNDECLARED" in {item.code for item in plan.refuseBlockers}


# =============================================================================
# 反例四：空规则集
# =============================================================================


class TestEmptyApprovedRulesBlocked:
    def test_missing_rules_path_refuses(self) -> None:
        plan = _formal(_cases(), approvedRulesPath="")

        assert "APPROVED_RULES_PATH_MISSING" in _codes(plan)
        assert plan.refuseBlockers

    def test_rules_file_not_found_refuses(self, tmp_path: Path) -> None:
        plan = _formal(_cases(), approvedRulesPath=str(tmp_path / "absent.json"))

        assert "APPROVED_RULES_PATH_MISSING" in _codes(plan)

    def test_empty_rules_table_blocks_as_business_gap(self, tmp_path: Path) -> None:
        """R13 形状但 ``rules[]`` 为空 ⇒ 业务未批准 ⇒ 仍阻断（APPROVED_RULES_EMPTY）。

        2027-01-01 首批业务规则批准后，仓库里的 ``approved-rules.json`` 已回填 1 条 ⇒
        本用例改用**空规则表夹具**（tmp）保持原意，不依赖仓库文件的当前内容。
        """
        emptyRules = tmp_path / "empty-approved-rules.json"
        emptyRules.write_text(
            json.dumps({"schemaVersion": "v152-r13/1.0", "rules": []}), encoding="utf-8"
        )
        plan = _formal(_cases(), approvedRulesPath=str(emptyRules))

        assert "APPROVED_RULES_EMPTY" in _codes(plan)
        assert "APPROVED_RULES_EMPTY" not in {
            item.code for item in plan.refuseBlockers
        }

    def test_populated_rules_table_clears_the_blocker(self, tmp_path: Path) -> None:
        rulesFile = tmp_path / "approved-rules.json"
        rulesFile.write_text(
            json.dumps(
                {
                    "schemaVersion": "v152-r13/1.0",
                    "rules": [
                        {
                            "ruleCode": "RULE-001",
                            "formalVersion": "1",
                            "effectiveFromUtc": "2026-12-01",
                            "effectiveToUtc": "2028-01-01",
                            "approvedBy": "test-owner",
                            "source": "test",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        plan = _formal(_cases(), approvedRulesPath=str(rulesFile))

        assert "APPROVED_RULES_EMPTY" not in _codes(plan)


# =============================================================================
# 反例五：缺锚点
# =============================================================================


class TestMissingAnchorBlocked:
    def test_answer_case_without_evidence_ref_blocks(self) -> None:
        cases = _cases()
        cases[0] = {**cases[0], "evidence_refs": []}

        plan = _formal(cases)

        assert "MISSING_ANCHOR_REF" in _codes(plan)
        assert plan.planIntegrityOk is False

    def test_unverifiable_anchor_blocks_as_business_gap(self) -> None:
        """``DOC-EVAL-002`` 的 ``#clause-N`` 锚点不可核 ⇒ 业务侧待办（退出码 3）。"""
        cases = _cases()
        cases[0] = {**cases[0], "evidence_refs": ["DOC-EVAL-002#clause-3"]}

        plan = _formal(cases)

        assert "ANCHOR_NOT_VERIFIABLE" in _codes(plan)
        assert "ANCHOR_NOT_VERIFIABLE" not in {
            item.code for item in plan.refuseBlockers
        }

    def test_untraceable_source_ref_blocks_as_business_gap(self) -> None:
        """证据引用无登记来源（如虚构锚点）⇒ ``SOURCE_UNTRACEABLE``（业务阻断）。"""
        cases = _cases()
        cases[0] = {**cases[0], "evidence_refs": ["NO-SUCH-ANCHOR"]}

        plan = _formal(cases)

        assert "SOURCE_UNTRACEABLE" in _codes(plan)
        assert "SOURCE_UNTRACEABLE" not in {
            item.code for item in plan.refuseBlockers
        }


# =============================================================================
# 三类口径分别出目录 / 统一开关冻结
# =============================================================================


class TestProfiles:
    def test_diagnostic8_profile_is_32_keys(self) -> None:
        plan = buildFormalPlan(
            diagnosticCases(), profile=PROFILES["diagnostic8"]
        )

        assert len(plan.rows) == 32
        assert len(plan.uniqueKeys) == 32
        assert plan.profile.official is False
        assert plan.profile.requireApproval is False

    def test_explore_profile_is_not_official(self) -> None:
        plan = buildFormalPlan(
            _cases(),
            profile=PROFILES["explore"],
            experimentNote="统一语义开关 1 的新参数探索",
        )

        assert plan.profile.official is False
        assert len(plan.uniqueKeys) == 112

    def test_explore_requires_experiment_note(self) -> None:
        plan = buildFormalPlan(_cases(), profile=PROFILES["explore"])

        assert "EXPERIMENT_NOTE_MISSING" in _codes(plan)

    def test_unified_switch_must_be_frozen_for_formal(self) -> None:
        plan = _formal(_cases(), unified="1")

        assert "UNIFIED_SWITCH_NOT_FROZEN" in _codes(plan)
        assert plan.refuseBlockers

    def test_unified_switch_may_be_on_for_explore(self) -> None:
        plan = buildFormalPlan(
            _cases(),
            profile=PROFILES["explore"],
            unified="1",
            experimentNote="新参数实验",
        )

        assert "UNIFIED_SWITCH_NOT_FROZEN" not in _codes(plan)

    def test_unknown_profile_rejected(self) -> None:
        with pytest.raises(KeyError):
            resolveProfile("no-such-profile")


# =============================================================================
# 输出目录：不得覆盖既有证据
# =============================================================================


class TestRunDirGuard:
    def test_existing_evidence_blocks_overwrite(self, tmp_path: Path) -> None:
        outDir = tmp_path / "formal40"
        outDir.mkdir()
        (outDir / "plan-summary.json").write_text(
            json.dumps({"profile": {"name": "formal40"}}), encoding="utf-8"
        )

        blockers = checkRunDir(outDir, PROFILES["formal40"], resume=False)

        assert {item.code for item in blockers} == {"RUN_DIR_NOT_EMPTY"}

    def test_different_profile_cannot_share_directory(self, tmp_path: Path) -> None:
        outDir = tmp_path / "shared"
        outDir.mkdir()
        (outDir / "plan-summary.json").write_text(
            json.dumps({"profile": {"name": "formal40"}}), encoding="utf-8"
        )

        blockers = checkRunDir(outDir, PROFILES["explore"], resume=False)

        assert {item.code for item in blockers} == {
            "RUN_DIR_NOT_EMPTY",
            "PROFILE_DIR_MISMATCH",
        }

    def test_resume_allows_append(self, tmp_path: Path) -> None:
        outDir = tmp_path / "formal40"
        outDir.mkdir()
        (outDir / "plan-summary.json").write_text(
            json.dumps({"profile": {"name": "formal40"}}), encoding="utf-8"
        )

        assert checkRunDir(outDir, PROFILES["formal40"], resume=True) == []

    def test_command_refuses_and_leaves_evidence_untouched(self, tmp_path: Path) -> None:
        outDir = tmp_path / "formal40"
        outDir.mkdir()
        summary = outDir / "plan-summary.json"
        summary.write_text(
            json.dumps({"profile": {"name": "formal40"}}), encoding="utf-8"
        )
        before = summary.read_text(encoding="utf-8")

        code = commandFormalPlan(_planArgs(outDir))

        assert code == EXIT_REFUSED
        assert summary.read_text(encoding="utf-8") == before


# =============================================================================
# 纪律：不代签 / 不改题库
# =============================================================================


class TestNoSigning:
    def test_plan_never_writes_back_review_status(self, tmp_path: Path) -> None:
        cases = _cases()
        before = json.dumps(cases, ensure_ascii=False, sort_keys=True)

        commandFormalPlan(_planArgs(tmp_path / "formal40"))

        after = json.dumps(_cases(), ensure_ascii=False, sort_keys=True)
        assert before == after

    def test_case_bank_fixture_is_unchanged(self) -> None:
        before = _CASES.read_bytes()

        buildFormalPlan(_cases(), profile=PROFILES["formal40"])

        assert _CASES.read_bytes() == before


# =============================================================================
# 产物形态
# =============================================================================


class TestArtifacts:
    def test_blockers_csv_and_summary_written(self, tmp_path: Path) -> None:
        outDir = tmp_path / "formal40"

        commandFormalPlan(_planArgs(outDir))

        blockersCsv = outDir / "plan-blockers.csv"
        summaryJson = outDir / "plan-summary.json"
        assert blockersCsv.is_file()
        assert summaryJson.is_file()
        payload = json.loads(summaryJson.read_text(encoding="utf-8"))
        assert payload["unique_key_count"] == 112
        assert payload["official"] is True
        assert payload["mode_flags"]["00"]["CHAT_DOC_CONTEXT_UNIFIED"] == "0"

    def test_summary_records_frozen_switch_map(self, tmp_path: Path) -> None:
        outDir = tmp_path / "formal40"

        commandFormalPlan(_planArgs(outDir))

        payload = json.loads(
            (outDir / "plan-summary.json").read_text(encoding="utf-8")
        )
        assert payload["mode_flags"] == {
            "00": {
                "CHAT_DOC_CONTEXT": "0",
                "CHAT_DOC_CONTEXT_SQL": "0",
                "CHAT_DOC_CONTEXT_UNIFIED": "0",
            },
            "10": {
                "CHAT_DOC_CONTEXT": "1",
                "CHAT_DOC_CONTEXT_SQL": "0",
                "CHAT_DOC_CONTEXT_UNIFIED": "0",
            },
            "01": {
                "CHAT_DOC_CONTEXT": "0",
                "CHAT_DOC_CONTEXT_SQL": "1",
                "CHAT_DOC_CONTEXT_UNIFIED": "0",
            },
            "11": {
                "CHAT_DOC_CONTEXT": "1",
                "CHAT_DOC_CONTEXT_SQL": "1",
                "CHAT_DOC_CONTEXT_UNIFIED": "0",
            },
        }

    def test_diagnostic_profile_has_its_own_directory_and_stats(
        self, tmp_path: Path
    ) -> None:
        outDir = tmp_path / "diagnostic8"

        commandFormalPlan(
            _planArgs(outDir, profile="diagnostic8", plans="", approved_rules="")
        )

        payload = json.loads(
            (outDir / "plan-summary.json").read_text(encoding="utf-8")
        )
        assert payload["profile"]["name"] == "diagnostic8"
        assert payload["unique_key_count"] == 32
        assert payload["official"] is False

    def test_formal_profile_dir_is_rejected_for_diagnostic_profile(
        self, tmp_path: Path
    ) -> None:
        outDir = tmp_path / "formal40"
        commandFormalPlan(_planArgs(outDir))

        code = commandFormalPlan(
            _planArgs(outDir, profile="diagnostic8", plans="", approved_rules="")
        )

        assert code == EXIT_REFUSED


# =============================================================================
# 装载辅助
# =============================================================================


class TestLoaders:
    def test_load_plan_rows_reports_missing_file(self, tmp_path: Path) -> None:
        rows, errors = loadPlanRows(tmp_path / "absent.jsonl")

        assert rows == []
        assert errors

    def test_load_plan_rows_reports_bad_line(self, tmp_path: Path) -> None:
        target = tmp_path / "plans.jsonl"
        target.write_text('{"case_id": "FUSION-001", "mode": "00"}\n{bad\n', encoding="utf-8")

        rows, errors = loadPlanRows(target)

        assert len(rows) == 1
        assert errors

    def test_diagnostic_cases_are_eight(self) -> None:
        cases = diagnosticCases()

        assert len(cases) == 8
        assert len({case["case_id"] for case in cases}) == 8


# =============================================================================
# 全部通过的可达性（闸门全开 ⇒ 退出码 0）
# =============================================================================


class TestAllGatesOpen:
    def test_command_returns_ok_when_every_gate_is_open(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """闸门全开 ⇒ 退出码 0（证明「正式可跑」这条路径**存在**且可复现）。

        构造：有效题集 28 道 **deny 负例**（负例按契约不带真值 / 不带证据引用 ⇒
        不触发锚点闸门）、逐题签核凭据齐备、争议登记与真值状态登记表**按测试口径**
        清空、获准规则表非空。
        """
        monkeypatch.setattr(
            "scripts.eval.fusion.approval.disputesForCase", lambda _caseId: ()
        )
        monkeypatch.setattr(
            "scripts.eval.fusion.approval.truthStatusOf", lambda _caseId: None
        )
        fingerprint = sampleFingerprint()
        cases = _approved(_effective(_cases()))
        for case in cases:
            case.update(
                {
                    "expected_decision": "deny",
                    "expected_rows": [],
                    "evidence_refs": [],
                    "model_ref": "test-model",
                    "reviewer_signed_at": "2026-12-20",
                    "review_valid_until": "2027-12-31",
                    "signed_fixture_sha256": fingerprint,
                }
            )
        bank = tmp_path / "cases.jsonl"
        bank.write_text(
            "\n".join(json.dumps(case, ensure_ascii=False) for case in cases),
            encoding="utf-8",
        )
        plans = tmp_path / "plans.jsonl"
        plans.write_text(
            "\n".join(
                json.dumps(
                    {"case_id": case["case_id"], "mode": mode}, ensure_ascii=False
                )
                for case in cases
                for mode in ("00", "10", "01", "11")
            ),
            encoding="utf-8",
        )
        rules = tmp_path / "approved-rules.json"
        rules.write_text(
            json.dumps(
                {
                    "schemaVersion": "v152-r13/1.0",
                    "rules": [
                        {
                            "ruleCode": "RULE-001",
                            "formalVersion": "1",
                            "effectiveFromUtc": "2026-12-01",
                            "effectiveToUtc": "2028-01-01",
                            "approvedBy": "test-owner",
                            "source": "test",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        code = commandFormalPlan(
            _planArgs(
                tmp_path / "formal40",
                cases=str(bank),
                plans=str(plans),
                approved_rules=str(rules),
                sample_fingerprint=fingerprint,
            )
        )

        assert code == EXIT_OK
        keys = (tmp_path / "formal40" / "plan-keys.jsonl").read_text(
            encoding="utf-8"
        )
        assert len(keys.splitlines()) == 112
