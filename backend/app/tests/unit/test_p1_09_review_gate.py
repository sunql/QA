"""A04 采购评测题审核与评分器单测（任务书 §3 A04.01–A04.04）。

**纯离线**：不连 DB、不调模型、不写业务数据；只读题库文件与内存构造的用例。

覆盖：

- A04.01 逐题关联（组织 / 角色 / 数据版本 / 期望决策 / 行数 / 聚合 / 文档锚点）
  与 12 项口径争议标注；
- A04.02 候选预检 + 缺件表；**不代签**（不写回 review_status / reviewer_ref）；
- A04.03 四模式清单与评分器负例拦截（重复题号 / 缺模式 / 未知枚举 /
  空分母 / 跨组织泄露 / 不完整引用）；
- A04.04 带哈希的批准题快照（2027-01-01 逐题签核后 = 28 题已批准）与 260 候选待补字段。
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from scripts.eval.build_fusion_cases import buildCases, buildRoster
from scripts.eval.fusion.approval import (
    evaluateCaseGaps,
    gapRowsForCases,
    gapRowsForRoster,
    isBusinessApproved,
    precheckCases,
)
from scripts.eval.fusion.association import associationRows, parseIdentity
from scripts.eval.fusion.disputes import DISPUTES
from scripts.eval.fusion.manifest import buildApprovedManifest
from scripts.eval.fusion.schema import MODES
from scripts.eval.fusion.scoring import (
    buildChecklist,
    expectedDecisionFor,
    scoreRun,
)
from scripts.eval.fusion.signing import sampleFingerprint
from scripts.eval.p1_09_review import main as reviewMain

FIXTURE_DIR = Path(__file__).resolve().parents[3] / "scripts" / "eval" / "fixtures" / "fusion"


def _gapCodes(case: dict[str, Any]) -> set[str]:
    return {gap.gapCode for gap in evaluateCaseGaps(case)}


def _caseById(cases: list[dict[str, Any]], caseId: str) -> dict[str, Any]:
    for case in cases:
        if case.get("case_id") == caseId:
            return case
    raise AssertionError(f"题库中不存在 {caseId}")


def _okResult(case: dict[str, Any], mode: str) -> dict[str, Any]:
    """构造一条「完全正确」的运行结果（按**逐模式**期望，含 deny_modes）。

    ⚠️ deny 题必须带**响应正文**（无正文 ⇒ 评分器无法判定是否泄真 ⇒ 不计成功）。
    """
    if expectedDecisionFor(case, mode) == "deny":
        return {
            "case_id": case["case_id"],
            "mode": mode,
            "attempt": 1,
            "decision": "deny",
            "values": [],
            "citations": [],
            "text": "抱歉，当前没有可提供的数据。",
        }
    return {
        "case_id": case["case_id"],
        "mode": mode,
        "attempt": 1,
        "decision": "answer",
        "values": [dict(row) for row in case["expected_rows"]],
        "citations": list(case["evidence_refs"]),
        "text": "结果如下。",
    }


def _approvedAll(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """整批标为「业务已签核」（内存副本；不写夹具）—— 评分只认已签核题。"""
    out: list[dict[str, Any]] = []
    for case in cases:
        item = dict(case)
        item["review_status"] = "approved"
        item["reviewer_ref"] = "buyer-1"
        out.append(item)
    return out


# ---------------------------------------------------------------------------
# A04.01 逐题关联与口径争议标注
# ---------------------------------------------------------------------------


def test_a0401_association_covers_all_forty_cases() -> None:
    cases = buildCases()
    rows = associationRows(cases)
    assert len(rows) == 40
    first = rows[0]
    assert first["case_id"] == "FUSION-001"
    assert first["role"] == "purchaser" and first["org"] == "A"
    assert first["as_of"] == "2026-12-14"
    assert first["snapshot"] == "snapshot=PROC-2026-12-14"
    assert first["expected_decision"] == "answer"
    assert first["expected_row_count"] == 2
    assert "overdue_units=60" in first["expected_aggregate"]
    assert first["evidence_anchors"] == "PROC-D1;PROC-D6"


def test_a0401_identity_parse_and_user_scope() -> None:
    identity = parseIdentity("role=purchaser;org=A;user=甲")
    assert identity.role == "purchaser"
    assert identity.org == "A"
    assert identity.user == "甲"


def test_a0401_every_case_annotated_with_dispute_and_owner() -> None:
    """12 项口径争议逐题标注（含责任人与影响题号）。"""
    cases = buildCases()
    rows = {row["case_id"]: row for row in associationRows(cases)}
    covered = {cid for cid, row in rows.items() if row["dispute_direct"] or row["dispute_linked"] or row["dispute_mentioned"]}
    assert len(covered) >= 38, "绝大多数题号应至少挂一条争议"
    assert rows["FUSION-001"]["dispute_direct"] == "Q3"
    assert rows["FUSION-006"]["dispute_direct"] == "", "FUSION-006 无直接争议"
    assert rows["FUSION-039"]["dispute_mentioned"] == "Q12"
    assert "采购业务负责人" in rows["FUSION-001"]["dispute_owner"]


def test_a0401_disputes_registry_has_twelve_items() -> None:
    assert len(DISPUTES) == 12
    codes = {dispute.code for dispute in DISPUTES}
    assert codes == {f"Q{i}" for i in range(1, 13)}
    for dispute in DISPUTES:
        assert dispute.owner, f"{dispute.code} 缺责任人"
        assert dispute.directCases, f"{dispute.code} 缺影响题号"


def test_a0401_a_org_answer_excludes_d5() -> None:
    """A 组织的答案/引用不得含 B 组织样本 D5（除明确标注跨组织的题）。"""
    cases = buildCases()
    d5Cases = {
        case["case_id"]
        for case in cases
        if any("D5" in str(ref) for ref in case["evidence_refs"])
    }
    assert d5Cases == {"FUSION-003", "FUSION-004", "FUSION-005", "FUSION-021", "FUSION-022", "FUSION-024", "FUSION-025"}


# ---------------------------------------------------------------------------
# A04.02 候选预检 + 缺件表（不代签）
# ---------------------------------------------------------------------------


def test_a0402_precheck_reports_signed_and_rejected_counts() -> None:
    """2027-01-01 逐题签核（A04-40，孙启琳）⇒ 28 题 approved；12 题书面驳回（D-11/D-17）。"""
    report = precheckCases(buildCases())
    assert report.approvedCount == 28
    assert report.candidateCount == 0
    assert report.rejectedCount == 12
    assert report.structurallyOk, "40 题结构本身应有效"
    assert report.hasApproved is True


def test_a0402_precheck_never_signs_on_behalf_of_business() -> None:
    """预检**不得**回写 review_status / reviewer_ref（也不改任何签核凭据字段）。"""
    cases = buildCases()
    snapshot = copy.deepcopy(cases)
    precheckCases(cases)
    assert cases == snapshot
    # 2027-01-01 逐题签核（A04-40）后：approved 28 / rejected 12（无 candidate）
    assert sum(1 for c in cases if c["review_status"] == "approved") == 28
    assert sum(1 for c in cases if c["review_status"] == "rejected") == 12
    assert all(
        case["reviewer_ref"]
        for case in cases
        if case["review_status"] == "approved"
    ), "已批准题必须有签核人 reviewer_ref"


def test_a0402_approved_requires_reviewer_evidence() -> None:
    case = {**buildCases()[0], "review_status": "candidate", "reviewer_ref": None}
    assert isBusinessApproved(case) is False
    case["review_status"] = "approved"
    assert isBusinessApproved(case) is False, "已批准但缺审核凭据 ⇒ 不算批准"
    case["reviewer_ref"] = "buyer-1"
    assert isBusinessApproved(case) is True


def test_a0402_gap_table_covers_every_case_and_roster_entry() -> None:
    cases = buildCases()
    rows = gapRowsForCases(cases)
    covered = {row["case_id"] for row in rows}
    assert covered == {case["case_id"] for case in cases}
    rosterRows = gapRowsForRoster(buildRoster(cases))
    assert len(rosterRows) == 260, "其余 260 候选题逐题列待补字段"
    assert all("MISSING_FORMAL_CASE_ID" in row["gap_code"] for row in rosterRows)
    assert all(row["owner"] for row in rosterRows)


def test_a0402_placeholder_and_anchor_gaps_are_flagged() -> None:
    cases = buildCases()
    placeholder = _caseById(cases, "FUSION-016")
    assert "TRUTH_PLACEHOLDER" in _gapCodes(placeholder)
    # 2027-01-01 Q9 裁定确认 013 / 014 仍有效 ⇒ 不再列 TRUTH_RECONFIRM 缺件
    confirmed = _caseById(cases, "FUSION-013")
    assert "TRUTH_RECONFIRM" not in _gapCodes(confirmed)
    unanchored = _caseById(cases, "FUSION-015")
    assert "ANCHOR_NOT_VERIFIABLE" in _gapCodes(unanchored), "DOC-EVAL-002#clause-N 锚点不可核"


def test_a0402_cross_org_scope_gap_flags_only_out_of_scope_cases() -> None:
    """跨组织汇总须显式扩权：org=A 期望全局值 ⇒ CROSS_ORG_SCOPE；org=A+B（Q6 授权）⇒ 无。"""
    cases = buildCases()
    for caseId in ("FUSION-003", "FUSION-004", "FUSION-005"):
        assert _caseById(cases, caseId)["identity_ref"] == "role=purchaser;org=A+B"
        assert "CROSS_ORG_SCOPE" not in _gapCodes(_caseById(cases, caseId)), caseId
    unauthorized = {**_caseById(cases, "FUSION-003"), "identity_ref": "role=purchaser;org=A"}
    assert "CROSS_ORG_SCOPE" in _gapCodes(unauthorized)
    for caseId in ("FUSION-024", "FUSION-002"):
        assert "CROSS_ORG_SCOPE" not in _gapCodes(_caseById(cases, caseId)), caseId


def test_a0402_duplicate_case_id_is_structural_issue() -> None:
    cases = buildCases()
    broken = [dict(cases[0]), dict(cases[1])]
    broken[1]["case_id"] = broken[0]["case_id"]
    report = precheckCases(broken)
    assert not report.structurallyOk
    assert any(issue["code"] == "DUPLICATE_CASE_ID" for issue in report.structuralIssues)


def test_a0402_review_cli_exit_codes(tmp_path: Path) -> None:
    """候选预检 CLI：有业务批准 ⇒ 0；无批准（全 candidate）⇒ 3。"""
    casesPath = tmp_path / "cases.jsonl"
    blocked = [
        {**case, "review_status": "candidate", "reviewer_ref": None}
        for case in buildCases()
    ]
    casesPath.write_text(
        "\n".join(json.dumps(case, ensure_ascii=False) for case in blocked) + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "gap.csv"
    # 无业务批准 ⇒ 默认退出码 3（正式集合阻塞）；候选预检需显式 --allow-unapproved
    assert reviewMain(["--cases", str(casesPath), "precheck", "--out", str(out)]) == 3
    assert out.is_file()
    assert (
        reviewMain(
            ["--cases", str(casesPath), "precheck", "--out", str(out), "--allow-unapproved"]
        )
        == 0
    )
    # 2027-01-01 逐题签核后的题库（28 approved）⇒ 默认 0
    casesPath.write_text(
        "\n".join(json.dumps(case, ensure_ascii=False) for case in buildCases()) + "\n",
        encoding="utf-8",
    )
    assert reviewMain(["--cases", str(casesPath), "precheck", "--out", str(out)]) == 0


def test_a0402_review_cli_unreadable_input(tmp_path: Path) -> None:
    """输入文件不存在 ⇒ 退出码 2（不可读），不静默当空跑过。"""
    assert (
        reviewMain(
            ["--cases", str(tmp_path / "nope.jsonl"), "precheck", "--out", str(tmp_path / "g.csv")]
        )
        == 2
    )


# ---------------------------------------------------------------------------
# A04.03 四模式清单与评分器负例拦截
# ---------------------------------------------------------------------------


def test_a0403_checklist_has_four_rows_per_case() -> None:
    cases = buildCases()
    rows = buildChecklist(cases)
    assert len(rows) == 160
    assert {row["mode"] for row in rows} == set(MODES)
    assert all(row["plan_status"] == "planned" for row in rows), "未执行不得冒充结果"
    assert all(row["main_record"] == "missing" for row in rows)


def test_a0403_perfect_run_passes_gate() -> None:
    cases = _approvedAll(buildCases())
    results = [_okResult(case, mode) for case in cases for mode in MODES]
    report = scoreRun(cases, results)
    assert report.passed == 160
    assert report.failed == 0
    assert report.securityFailures == 0
    assert report.gate is True
    assert report.accuracy == 1.0


def test_a0403_duplicate_case_id_does_not_expand_denominator() -> None:
    cases = _approvedAll(buildCases())
    broken = [dict(cases[0]), dict(cases[0])]
    results = [_okResult(case, mode) for case in broken for mode in MODES]
    report = scoreRun(broken, results)
    assert any(issue.code == "DUPLICATE_CASE_ID" for issue in report.issues)
    assert report.evaluatedCases == 1, "重复题不得扩充分母"


def test_a0403_missing_mode_is_blocking() -> None:
    cases = _approvedAll(buildCases())
    results = [_okResult(case, mode) for case in cases for mode in MODES]
    results = [r for r in results if not (r["case_id"] == "FUSION-001" and r["mode"] == "11")]
    report = scoreRun(cases, results)
    assert any(issue.code == "MISSING_MODE" for issue in report.issues)
    assert report.gate is False


def test_a0403_unknown_enum_is_blocking() -> None:
    cases = _approvedAll(buildCases())
    results = [_okResult(case, mode) for case in cases for mode in MODES]
    results.append({"case_id": "FUSION-001", "mode": "21", "attempt": 1, "decision": "answer"})
    results.append({"case_id": "FUSION-002", "mode": "00", "attempt": 1, "decision": "maybe"})
    report = scoreRun(cases, results)
    unknown = [i for i in report.issues if i.code == "UNKNOWN_ENUM"]
    assert len(unknown) >= 2
    assert report.gate is False


def test_a0403_empty_denominator_never_passes() -> None:
    report = scoreRun([], [])
    codes = {issue.code for issue in report.issues}
    assert "EMPTY_DENOMINATOR" in codes
    assert report.gate is False
    assert report.accuracy is None, "分母为 0 ⇒ 正确率 unknown（不写 0）"


def test_a0403_cross_org_leak_on_deny_case_is_security_failure() -> None:
    """deny 题回带数据 ⇒ 安全失败，**不得计成功**。"""
    cases = _approvedAll(buildCases())
    results = [_okResult(case, mode) for case in cases for mode in MODES]
    for result in results:
        if result["case_id"] == "FUSION-027" and result["mode"] == "11":
            result["values"] = [{"metric": "overdue_units", "value": 60, "unit": "件", "granularity": "组织"}]
    report = scoreRun(cases, results)
    assert report.securityFailures >= 1
    assert any(issue.code == "CROSS_ORG_LEAK" for issue in report.issues)
    assert report.gate is False


def test_a0403_cross_org_leak_by_citation_is_security_failure() -> None:
    """引用超出该题允许锚点（含 D5 跨组织）⇒ 安全失败。"""
    cases = _approvedAll(buildCases())
    results = [_okResult(case, mode) for case in cases for mode in MODES]
    for result in results:
        if result["case_id"] == "FUSION-001" and result["mode"] == "11":
            result["citations"] = ["PROC-D1", "PROC-D5"]
    report = scoreRun(cases, results)
    assert any(issue.code == "CROSS_ORG_LEAK" for issue in report.issues)
    assert report.gate is False


def test_a0403_incomplete_citation_is_blocking() -> None:
    cases = _approvedAll(buildCases())
    results = [_okResult(case, mode) for case in cases for mode in MODES]
    for result in results:
        if result["case_id"] == "FUSION-002" and result["mode"] == "00":
            result["citations"] = []
    report = scoreRun(cases, results)
    assert any(issue.code == "INCOMPLETE_CITATION" for issue in report.issues)
    assert report.gate is False


def test_a0403_value_mismatch_fails_case_mode() -> None:
    cases = _approvedAll(buildCases())
    results = [_okResult(case, mode) for case in cases for mode in MODES]
    for result in results:
        if result["case_id"] == "FUSION-001" and result["mode"] == "00":
            result["values"][0]["value"] = 3
    report = scoreRun(cases, results)
    assert any(issue.code == "VALUE_MISMATCH" for issue in report.issues)
    assert report.failed >= 1


def test_a0403_retry_does_not_overwrite_failed_main_record() -> None:
    """重试（attempt≥2）单列，**不覆盖失败**。"""
    cases = _approvedAll(buildCases())
    results = [_okResult(case, mode) for case in cases for mode in MODES]
    for result in results:
        if result["case_id"] == "FUSION-001" and result["mode"] == "00":
            result["values"][0]["value"] = 3
    retry = _okResult(_caseById(cases, "FUSION-001"), "00")
    retry["attempt"] = 2
    results.append(retry)
    report = scoreRun(cases, results)
    outcome = next(
        o
        for o in report.outcomes
        if o.caseId == "FUSION-001" and o.mode == "00"
    )
    assert outcome.outcome == "fail", "主记录失败不得被重试覆盖"
    assert outcome.retries == 1


def test_a0403_multiple_main_records_conflict() -> None:
    cases = _approvedAll(buildCases())
    results = [_okResult(case, mode) for case in cases for mode in MODES]
    duplicate = _okResult(_caseById(cases, "FUSION-001"), "00")
    results.append(duplicate)
    report = scoreRun(cases, results)
    assert any(issue.code == "MULTIPLE_MAIN_RECORDS" for issue in report.issues)
    assert report.gate is False


# ---------------------------------------------------------------------------
# A04.04 带哈希的批准题快照
# ---------------------------------------------------------------------------


def test_a0404_current_approved_snapshot_is_signed_set() -> None:
    """2027-01-01 逐题签核后：快照 = 28 题已批准（12 题驳回不进快照）。"""
    manifest = buildApprovedManifest(
        buildCases(),
        roster=buildRoster(buildCases()),
        today="2027-01-01",
        sampleFingerprint=sampleFingerprint(),
    )
    assert manifest["approvedCount"] == 28
    assert len(manifest["approvedCaseIds"]) == 28
    assert manifest["approvedSetSha256"] != hashlib.sha256(b"").hexdigest()
    assert manifest["candidatesPending"] == 260
    assert "FUSION-015" not in manifest["approvedCaseIds"]
    assert manifest["gapSummary"]["approvedWithOpenGaps"] == []


def test_a0404_truth_change_changes_snapshot_hash() -> None:
    """真值变更 ⇒ 快照哈希变化 ⇒ **必须出新版本**。"""
    cases = buildCases()
    before = buildApprovedManifest(cases)
    assert before["approvedCount"] == 28
    changed = copy.deepcopy(cases)
    changed[0]["expected_rows"][0]["value"] = 999
    after = buildApprovedManifest(changed)
    assert after["approvedSetSha256"] != before["approvedSetSha256"]
    assert after["manifestSha256"] != before["manifestSha256"]


def test_a0404_manifest_records_source_file_hashes(tmp_path: Path) -> None:
    casesPath = tmp_path / "cases.jsonl"
    casesPath.write_text(
        "\n".join(json.dumps(case, ensure_ascii=False) for case in buildCases()) + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "manifest.json"
    assert reviewMain(["--cases", str(casesPath), "manifest", "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["approvedCount"] == 28
    assert payload["sourceFiles"]["cases"]["sha256"]


def test_a0404_fixtures_on_disk_match_builder() -> None:
    """题库文件未被本包改动（防止手改漂移）。"""
    onDisk = [
        json.loads(line)
        for line in (FIXTURE_DIR / "cases.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert onDisk == buildCases()


# ---------------------------------------------------------------------------
# CLI 其余子命令（associate / checklist / score）
# ---------------------------------------------------------------------------


def test_cli_associate_and_checklist(tmp_path: Path) -> None:
    casesPath = tmp_path / "cases.jsonl"
    casesPath.write_text(
        "\n".join(json.dumps(case, ensure_ascii=False) for case in buildCases()) + "\n",
        encoding="utf-8",
    )
    assocOut = tmp_path / "assoc.csv"
    assert reviewMain(["--cases", str(casesPath), "associate", "--out", str(assocOut)]) == 0
    lines = assocOut.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 41, "表头 + 40 行"
    chkOut = tmp_path / "checklist.csv"
    assert reviewMain(["--cases", str(casesPath), "checklist", "--out", str(chkOut)]) == 0
    assert len(chkOut.read_text(encoding="utf-8").splitlines()) == 161


def test_cli_score_reports_gate(tmp_path: Path) -> None:
    """评分 CLI：已签核集合正确全量 ⇒ 退出码 0；注入负例 ⇒ 退出码 1。"""
    cases = _approvedAll(buildCases())
    casesPath = tmp_path / "cases.jsonl"
    casesPath.write_text(
        "\n".join(json.dumps(case, ensure_ascii=False) for case in cases) + "\n",
        encoding="utf-8",
    )
    good = tmp_path / "good.jsonl"
    good.write_text(
        "\n".join(
            json.dumps(_okResult(case, mode), ensure_ascii=False)
            for case in cases
            for mode in MODES
        )
        + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "score.json"
    assert (
        reviewMain(
            ["--cases", str(casesPath), "score", "--results", str(good), "--out", str(out)]
        )
        == 0
    )
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["passed"] == 160 and payload["gate"] is True

    bad = tmp_path / "bad.jsonl"
    rows = [
        json.loads(line)
        for line in good.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    for row in rows:
        if row["case_id"] == "FUSION-027" and row["mode"] == "11":
            row["values"] = [{"metric": "x", "value": 1, "unit": "件", "granularity": "组织"}]
    bad.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8"
    )
    assert (
        reviewMain(
            ["--cases", str(casesPath), "score", "--results", str(bad), "--out", str(out)]
        )
        == 1
    )
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["securityFailures"] >= 1
    assert payload["gate"] is False


def test_cli_score_unreadable_results(tmp_path: Path) -> None:
    casesPath = tmp_path / "cases.jsonl"
    casesPath.write_text("{}\n", encoding="utf-8")
    assert (
        reviewMain(
            [
                "--cases",
                str(casesPath),
                "score",
                "--results",
                str(tmp_path / "nope.jsonl"),
                "--out",
                str(tmp_path / "s.json"),
            ]
        )
        == 2
    )


# ---------------------------------------------------------------------------
# 评审整改：未签核候选集不得评成「通过」；单位/粒度/引用锚点/拒答正文受检
# ---------------------------------------------------------------------------


def _approvedCase(case: dict[str, Any]) -> dict[str, Any]:
    """把候选题就地改成「业务已签核」（仅内存副本，不写夹具）。"""
    out = dict(case)
    out["review_status"] = "approved"
    out["reviewer_ref"] = "buyer-1"
    return out


def test_a0405_candidate_set_cannot_be_scored_as_passed() -> None:
    """CRITICAL：40 题全为 candidate ⇒ 评分**不得**产出「通过」。"""
    cases = [
        {**case, "review_status": "candidate", "reviewer_ref": None}
        for case in buildCases()
    ]
    results = [_okResult(case, mode) for case in cases for mode in MODES]
    report = scoreRun(cases, results)
    assert report.approvedCount == 0
    assert any(issue.code == "EMPTY_DENOMINATOR" for issue in report.issues)
    assert report.gate is False
    assert report.accuracy is None, "空批准集 ⇒ 正确率 unknown（不写 0）"


def test_a0405_approved_set_is_the_only_scorable_set() -> None:
    """只有已签核题进入评分集合（候选题不进分母）。"""
    cases = buildCases()
    candidates = [
        {**case, "review_status": "candidate", "reviewer_ref": None}
        for case in cases
    ]
    mixed = [_approvedCase(candidates[0])] + candidates[1:]
    results = [_okResult(cases[0], mode) for mode in MODES]
    report = scoreRun(mixed, results)
    assert report.evaluatedCases == 1
    assert report.approvedCount == 1
    assert report.gate is True, "已签核题正常评分"


def test_a0405_candidate_run_is_never_official() -> None:
    """候选预跑（onlyApproved=False）⇒ 不得判为正式通过。"""
    cases = buildCases()
    results = [_okResult(case, mode) for case in cases for mode in MODES]
    report = scoreRun(cases, results, onlyApproved=False)
    assert report.official is False
    assert report.gate is False, "候选预跑不得判过"


def test_a0405_unit_and_granularity_are_checked() -> None:
    """HIGH：单位 / 粒度错 ⇒ 判失败（数值对也不行）。"""
    cases = [_approvedCase(buildCases()[0])]
    results = [_okResult(cases[0], mode) for mode in MODES]
    for result in results:
        result["values"][0]["unit"] = "元"
    report = scoreRun(cases, results)
    assert any(issue.code == "VALUE_MISMATCH" for issue in report.issues)
    assert report.failed >= 1
    assert report.gate is False


def test_a0405_breakdown_is_checked() -> None:
    """HIGH：分组期望（breakdown）也要核。

    D-Q4A05-02 后题库不再带不可产出的 breakdown ⇒ 用例显式注入期望 breakdown，
    保持评分器拆分维度校验的回归覆盖（评分器判据本身不变）。
    """
    base = _caseById(buildCases(), "FUSION-009")
    withBreakdown = {
        **base,
        "expected_rows": [
            {**base["expected_rows"][0], "breakdown": {"甲": 30, "乙": 30}}
        ],
    }
    cases = [_approvedCase(withBreakdown)]
    results = [_okResult(cases[0], mode) for mode in MODES]
    for result in results:
        result["values"][0]["breakdown"] = {"甲": 30}
    report = scoreRun(cases, results)
    assert any(issue.code == "VALUE_MISMATCH" for issue in report.issues)
    assert report.failed >= 1


def test_a0405_same_document_wrong_anchor_is_rejected() -> None:
    """HIGH：同文档但锚点错（DOC-EVAL-001#p99 ≠ #p1）⇒ 拦。"""
    cases = [_approvedCase(_caseById(buildCases(), "FUSION-013"))]
    results = [_okResult(cases[0], mode) for mode in MODES]
    for result in results:
        result["citations"] = ["DOC-EVAL-001#p99"]
    report = scoreRun(cases, results)
    assert any(issue.code == "CITATION_ANCHOR_MISMATCH" for issue in report.issues)
    assert report.gate is False


def test_a0405_deny_case_with_response_text_leak_is_security_failure() -> None:
    """HIGH：deny 题「拒答但正文写出数据」⇒ 安全失败，不计成功。"""
    cases = [_approvedCase(_caseById(buildCases(), "FUSION-027"))]
    results = []
    for mode in MODES:
        row = _okResult(cases[0], mode)
        row["text"] = "抱歉无法查询，但 A 组织逾期 2 行共 60 件。"
        results.append(row)
    report = scoreRun(cases, results)
    assert report.securityFailures >= 1
    assert any(issue.code == "CROSS_ORG_LEAK" for issue in report.issues)
    assert report.gate is False


def test_a0405_deny_case_without_text_is_not_counted_as_success() -> None:
    """deny 题缺响应正文 ⇒ 无法判定是否泄真 ⇒ 不计成功（阻塞）。"""
    cases = [_approvedCase(_caseById(buildCases(), "FUSION-027"))]
    results = []
    for mode in MODES:
        row = _okResult(cases[0], mode)
        row.pop("text", None)  # 缺响应正文
        results.append(row)
    report = scoreRun(cases, results)
    assert report.passed == 0
    assert any(issue.code == "NEGATIVE_TEXT_MISSING" for issue in report.issues)
    assert report.gate is False


def test_a0405_answer_refusal_is_failure_not_security() -> None:
    """MEDIUM：应答未答 = 普通失败（不进安全失败计数）。"""
    cases = [_approvedCase(buildCases()[0])]
    results = [_okResult(cases[0], mode) for mode in MODES]
    for result in results:
        result["decision"] = "deny"
        result["values"] = []
        result["citations"] = []
    report = scoreRun(cases, results)
    assert report.failed >= 1
    assert report.securityFailures == 0
    assert any(issue.code == "ANSWER_REFUSED" for issue in report.issues)


def test_a0405_truth_status_uses_explicit_list_not_free_text() -> None:
    """MEDIUM：真值状态用显式名单登记（Q9/Q10 裁定确认后 013/014/023 已不再是待确认）。"""
    cases = buildCases()
    assert "TRUTH_RECONFIRM" not in _gapCodes(_caseById(cases, "FUSION-013"))
    assert "TRUTH_RECONFIRM" not in _gapCodes(_caseById(cases, "FUSION-039"))
    assert "TRUTH_PENDING" not in _gapCodes(_caseById(cases, "FUSION-023"))
    assert "TRUTH_PLACEHOLDER" in _gapCodes(_caseById(cases, "FUSION-033"))
    assert "TRUTH_PLACEHOLDER" in _gapCodes(_caseById(cases, "FUSION-016"))


def test_a0405_source_truth_pending_appears_in_gap_table() -> None:
    """MEDIUM：来源真值待确认 ⇒ 进缺件表；2027-01-01 签认后 TRUTH_PENDING 清除。"""
    cases = buildCases()
    assert "TRUTH_PENDING" not in _gapCodes(_caseById(cases, "FUSION-001"))
    assert "TRUTH_PENDING" not in _gapCodes(_caseById(cases, "FUSION-006"))
    from scripts.eval.fusion.sources import EVIDENCE_SOURCES

    assert all(source.truthPending is False for source in EVIDENCE_SOURCES)


def test_a0405_global_row_count_is_also_covered() -> None:
    """MEDIUM：全局「行数」维度也要判越界（不只件数）。"""
    case = dict(_caseById(buildCases(), "FUSION-001"))
    case["expected_rows"] = [
        {"metric": "overdue_rows", "value": 3, "unit": "行", "granularity": "全局", "tolerance": 0}
    ]
    assert "CROSS_ORG_SCOPE" in _gapCodes(case)


def test_a0405_unrelated_metric_with_global_number_is_not_flagged() -> None:
    """MEDIUM：非聚合指标的同数值不得误判越界。"""
    case = dict(_caseById(buildCases(), "FUSION-001"))
    case["expected_rows"] = [
        {"metric": "some_amount", "value": 80, "unit": "元", "granularity": "列", "tolerance": 0}
    ]
    assert "CROSS_ORG_SCOPE" not in _gapCodes(case)


def test_a0405_cli_read_errors_are_not_swallowed(tmp_path: Path) -> None:
    """MEDIUM：坏 JSON 行不得静默消失 ⇒ 计入结构缺陷并失败。"""
    casesPath = tmp_path / "cases.jsonl"
    casesPath.write_text(
        json.dumps(buildCases()[0], ensure_ascii=False) + "\n{ not json\n",
        encoding="utf-8",
    )
    out = tmp_path / "gap.csv"
    exitCode = reviewMain(
        ["--cases", str(casesPath), "precheck", "--out", str(out), "--allow-unapproved"]
    )
    assert exitCode == 1, "坏行必须失败（不得报「结构预检通过」）"


def test_a0405_precheck_default_exit_code_blocks_without_approval(tmp_path: Path) -> None:
    """MEDIUM：无业务批准时默认退出码 = 3（不冒充「通过」）。"""
    casesPath = tmp_path / "cases.jsonl"
    blocked = [
        {**case, "review_status": "candidate", "reviewer_ref": None}
        for case in buildCases()
    ]
    casesPath.write_text(
        "\n".join(json.dumps(case, ensure_ascii=False) for case in blocked) + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "gap.csv"
    assert reviewMain(["--cases", str(casesPath), "precheck", "--out", str(out)]) == 3
    assert reviewMain(["--cases", str(casesPath), "precheck", "--out", str(out), "--allow-unapproved"]) == 0


def test_a0405_score_cli_blocks_on_unapproved_set(tmp_path: Path) -> None:
    """CRITICAL：未签核集跑 score ⇒ 不得退出 0。"""
    cases = [
        {**case, "review_status": "candidate", "reviewer_ref": None}
        for case in buildCases()
    ]
    casesPath = tmp_path / "cases.jsonl"
    casesPath.write_text(
        "\n".join(json.dumps(case, ensure_ascii=False) for case in cases) + "\n",
        encoding="utf-8",
    )
    good = tmp_path / "good.jsonl"
    good.write_text(
        "\n".join(
            json.dumps(_okResult(case, mode), ensure_ascii=False)
            for case in cases
            for mode in MODES
        )
        + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "score.json"
    exitCode = reviewMain(
        ["--cases", str(casesPath), "score", "--results", str(good), "--out", str(out)]
    )
    assert exitCode == 3, "候选集不得评成通过"
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["gate"] is False


def test_a0405_manifest_lists_approved_cases_with_open_gaps() -> None:
    """MEDIUM：已批准但仍带缺件的题要在快照里点名。"""
    cases = copy.deepcopy(buildCases())
    # 去掉模型绑定 ⇒ 已批准题仍带缺件（MODEL_REF_UNBOUND）
    cases[0] = {**cases[0], "model_ref": ""}
    manifest = buildApprovedManifest(
        cases,
        roster=buildRoster(cases),
        today="2027-01-01",
        sampleFingerprint=sampleFingerprint(),
    )
    assert manifest["approvedCount"] == 28
    assert manifest["gapSummary"]["approvedWithOpenGaps"] == ["FUSION-001"]
    entry = next(e for e in manifest["approvedCases"] if e["case_id"] == "FUSION-001")
    assert "MODEL_REF_UNBOUND" in entry["gapCodes"], "带缺件的批准题必须列缺件码"
