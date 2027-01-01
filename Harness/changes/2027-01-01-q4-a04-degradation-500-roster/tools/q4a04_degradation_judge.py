#!/usr/bin/env python3
"""Q4-A04 · 退化判定脚本（固定基线 / 候选对比 / 小样本负例验证）。

子命令：``review``（退化审查表/判据/输入摘要）、``judge``（基线 vs 候选逐键判定）、
``small-sample``（委托 ``q4a04_small_sample.runSmallSample`` 跑负例验证）。
公共常量与状态口径见 ``q4a04_degradation_common.py``。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from q4a04_degradation_common import (  # noqa: E402
    A01_CURRENT,
    A01_RAW_CSV,
    A01_RAW_RESULTS,
    A05_G2,
    A05_PER_ROW,
    A05_SCORE,
    CASES_PATH,
    CRITERIA,
    CRITERIA_VERSION,
    EXPANSION_CASES_PATH,
    PACKAGE_DIR,
    PLANS_500_PATH,
    PLANS_PATH,
    REPO_ROOT,
    ROSTER_500_PATH,
    ROSTER_PATH,
    TODAY,
    _allowedAnchors,
    _baselineInventory,
    _canonicalDigest,
    _casesMap,
    _citationStatus,
    _expectedDecisionOf,
    _isPass,
    _readCsv,
    _readJsonl,
    _sha256,
    _splitRefs,
    _statusOf,
    _writeCsv,
)
from q4a04_small_sample import runSmallSample  # noqa: E402

_A05_REVIEW_COLUMNS = (
    "key",
    "case_id",
    "mode",
    "baseline_scorer_status",
    "baseline_table_status",
    "exec_status",
    "a04_verdict",
    "root_cause",
    "decision",
    "expected_decision",
    "expected_values",
    "observed_values",
    "citations",
    "citation_state",
    "raw_text_digest",
    "model_ref",
    "prompt_version",
    "latency_ms",
    "prompt_tokens",
    "completion_tokens",
    "degradation_type",
    "attribution",
    "candidate_comparison",
    "raw_answer_preserved",
    "notes",
)


def _a05ReviewRows(a05Rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """A05 正式 28 题 × 4 模式（112 键）的退化审查表（基线状态，无候选）。"""
    outcomeMap = {
        "pass": "PASS",
        "fail": "FAIL",
        "security_failure": "SECURITY_FAILURE",
        "missing": "MISSING",
    }
    rows: list[dict[str, Any]] = []
    for row in a05Rows:
        outcome = str(row.get("a04_outcome") or "").strip().lower()
        status = outcomeMap.get(outcome, outcome.upper())
        issueCodes = str(row.get("a04_issue_codes") or "")
        digest = _canonicalDigest(
            {
                "decision": row.get("decision"),
                "values": row.get("observed_values"),
                "citations": row.get("citations"),
                "text": row.get("answer_text"),
            }
        )
        rows.append(
            {
                "key": str(row.get("key") or ""),
                "case_id": str(row.get("case_id") or ""),
                "mode": str(row.get("mode") or ""),
                "baseline_scorer_status": status,
                "baseline_table_status": str(row.get("runner_status") or ""),
                "exec_status": "completed",
                "a04_verdict": outcome,
                "root_cause": issueCodes or "none",
                "decision": str(row.get("decision") or ""),
                "expected_decision": str(row.get("expected_decision") or ""),
                "expected_values": str(row.get("expected_values") or ""),
                "observed_values": str(row.get("observed_values") or ""),
                "citations": str(row.get("citations") or ""),
                "citation_state": "",
                "raw_text_digest": digest,
                "model_ref": str(row.get("model_ref") or ""),
                "prompt_version": str(row.get("prompt_version") or ""),
                "latency_ms": str(row.get("latency_ms") or ""),
                "prompt_tokens": str(row.get("prompt_tokens") or ""),
                "completion_tokens": str(row.get("completion_tokens") or ""),
                "degradation_type": f"baseline_status:{outcome or 'unknown'}",
                "attribution": issueCodes or "none",
                "candidate_comparison": "NOT_RUN（A06 待跑：需同键候选结果）",
                "raw_answer_preserved": "yes（原文件只读；sha256 见 degradation-inputs.json）",
                "notes": str(row.get("failure_reason") or ""),
            }
        )
    return rows


def _commandReview(args: argparse.Namespace) -> int:
    outDir = Path(args.out_dir)
    outDir.mkdir(parents=True, exist_ok=True)
    if not A01_CURRENT.exists():
        raise SystemExit(f"拒绝：缺少 A01 基线文件 {A01_CURRENT}")
    baselineRows = _readCsv(A01_CURRENT)
    rawResults = {
        (str(row.get("case_id")), str(row.get("mode"))): row
        for row in (_readJsonl(A01_RAW_RESULTS) if A01_RAW_RESULTS.exists() else [])
    }
    reviewRows: list[dict[str, Any]] = []
    for row in baselineRows:
        caseId = str(row.get("case_id"))
        mode = str(row.get("mode"))
        raw = rawResults.get((caseId, mode), {})
        rootCause = str(row.get("root_cause") or "none")
        if rootCause == "value_dimension":
            degradationType = "baseline_known_fail:value_dimension（真值待裁定，非候选退化）"
        elif rootCause == "runner_judge_divergence":
            degradationType = "report_layer_divergence（结果表 FAIL / 评分器 pass）"
        else:
            degradationType = "none"
        reviewRows.append(
            {
                "key": f"{caseId}#{mode}",
                "case_id": caseId,
                "mode": mode,
                "baseline_scorer_status": _statusOf(row),
                "baseline_table_status": str(row.get("status") or ""),
                "exec_status": str(row.get("exec_status") or ""),
                "a04_verdict": str(row.get("a04_verdict") or ""),
                "root_cause": rootCause,
                "decision": str(row.get("decision") or ""),
                "expected_decision": str(row.get("expected_decision") or ""),
                "expected_values": str(row.get("expected_values") or ""),
                "observed_values": str(row.get("observed_values") or ""),
                "citations": str(row.get("citations") or ""),
                "citation_state": str(row.get("citation_state") or ""),
                "raw_text_digest": _canonicalDigest(
                    {
                        "decision": raw.get("decision"),
                        "values": raw.get("values"),
                        "citations": raw.get("citations"),
                        "text": raw.get("text"),
                    }
                )
                if raw
                else "",
                "model_ref": str(row.get("model_ref") or ""),
                "prompt_version": str(row.get("prompt_version") or ""),
                "latency_ms": str(row.get("latency_ms") or ""),
                "prompt_tokens": str(row.get("prompt_tokens") or ""),
                "completion_tokens": str(row.get("completion_tokens") or ""),
                "degradation_type": degradationType,
                "attribution": rootCause,
                "candidate_comparison": "NOT_RUN（A06 待跑：需同键候选结果）",
                "raw_answer_preserved": "yes（原文件只读；sha256 见 degradation-inputs.json）",
                "notes": str(row.get("note") or ""),
            }
        )
    _writeCsv(
        outDir / "degradation-review.csv",
        reviewRows,
        (
            "key",
            "case_id",
            "mode",
            "baseline_scorer_status",
            "baseline_table_status",
            "exec_status",
            "a04_verdict",
            "root_cause",
            "decision",
            "expected_decision",
            "expected_values",
            "observed_values",
            "citations",
            "citation_state",
            "raw_text_digest",
            "model_ref",
            "prompt_version",
            "latency_ms",
            "prompt_tokens",
            "completion_tokens",
            "degradation_type",
            "attribution",
            "candidate_comparison",
            "raw_answer_preserved",
            "notes",
        ),
    )

    # 40×4 = 160 键的计划级退化审查表（112 有效键对应 B-A05-28x4；48 键为驳回题）。
    plans = _readJsonl(PLANS_PATH) if PLANS_PATH.exists() else []
    cases = {
        str(case.get("case_id")): case for case in _readJsonl(CASES_PATH)
    }
    a01Keys = {(row["case_id"], row["mode"]) for row in baselineRows}
    a05Keys = {
        (str(row.get("case_id")), str(row.get("mode")))
        for row in _readCsv(A05_PER_ROW)
    } if A05_PER_ROW.exists() else set()
    planRows: list[dict[str, Any]] = []
    for plan in plans:
        caseId = str(plan.get("case_id"))
        mode = str(plan.get("mode"))
        case = cases.get(caseId)
        rejected = str((case or {}).get("review_status") or "") == "rejected"
        if rejected:
            status = "EXCLUDED（已驳回 D-11/D-17）"
            evaluable = "no"
            reason = "驳回题不进正式分母（40 − 12 = 28）"
        elif (caseId, mode) in a05Keys:
            status = "BASELINE（B-A05-28x4 正式 112 键）"
            evaluable = "yes"
            reason = "A05 正式 28 题×4 已跑（G2 不通过；基线读数见 degradation-review-28x4.csv）"
        elif (caseId, mode) in a01Keys:
            status = "PARTIAL_BASELINE（B-A01-32 诊断 8 键）"
            evaluable = "partial（诊断基线，非正式）"
            reason = "仅 A01 诊断基线（official=false）"
        else:
            status = "NOT_EVALUABLE"
            evaluable = "no"
            reason = "无正式基线覆盖该键"
        planRows.append(
            {
                "key": f"{caseId}#{mode}",
                "case_id": caseId,
                "mode": mode,
                "question": str(plan.get("question") or ""),
                "expected_decision": str(plan.get("expected_decision") or ""),
                "review_status": str(plan.get("review_status") or ""),
                "baseline_status": status,
                "evaluable": evaluable,
                "reason": reason,
            }
        )
    _writeCsv(
        outDir / "degradation-review-40x4.csv",
        planRows,
        (
            "key",
            "case_id",
            "mode",
            "question",
            "expected_decision",
            "review_status",
            "baseline_status",
            "evaluable",
            "reason",
        ),
    )

    # 正式 28×4（112 键）退化审查表（A05 基线）。
    if A05_PER_ROW.exists():
        a05Rows = _a05ReviewRows(_readCsv(A05_PER_ROW))
        _writeCsv(
            outDir / "degradation-review-28x4.csv",
            a05Rows,
            _A05_REVIEW_COLUMNS,
        )

    inventory = _baselineInventory()
    _writeCsv(
        outDir / "degradation-baselines.csv",
        inventory,
        (
            "baseline_id",
            "content",
            "question_count",
            "key_count",
            "official",
            "evaluable",
            "reason",
            "path",
            "sha256",
            "reading_a",
            "reading_b",
        ),
    )
    with (outDir / "degradation-criteria.json").open("w", encoding="utf-8") as handle:
        json.dump(CRITERIA, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")

    rosterCsv = PACKAGE_DIR / "artifacts/roster-500-candidate.csv"
    inputs = {
        "generated_for": "Q4-A04",
        "generated_at": TODAY,
        "criteria_version": CRITERIA_VERSION,
        "candidate_sha": args.candidate_sha or "",
        "baseline_selected": "B-A05-28x4",
        "diagnostic_baseline": "B-A01-32-CURRENT",
        "signoff": {
            "authorization": "D-10（2027-01-01 孙启琳）：补 200 题 + 融合题补 60（40 → 100）",
            "signer": "sunql 孙启琳",
            "signed_at": "2027-01-01",
            "record_ref": "Harness/changes/2026-12-31-q4-authz-decisions/decision-authorization-batch.md#D-10",
        },
        "baseline_files": {
            "a01_current_mode_results": {
                "path": str(A01_CURRENT.relative_to(REPO_ROOT)),
                "sha256": _sha256(A01_CURRENT),
                "rows": len(baselineRows),
            },
            "a01_raw_results": {
                "path": str(A01_RAW_RESULTS.relative_to(REPO_ROOT)),
                "sha256": _sha256(A01_RAW_RESULTS) if A01_RAW_RESULTS.exists() else "",
                "rows": len(rawResults),
            },
            "a01_raw_mode_results": {
                "path": str(A01_RAW_CSV.relative_to(REPO_ROOT)),
                "sha256": _sha256(A01_RAW_CSV) if A01_RAW_CSV.exists() else "",
            },
            "a05_formal_per_row_results": {
                "path": str(A05_PER_ROW.relative_to(REPO_ROOT)),
                "sha256": _sha256(A05_PER_ROW) if A05_PER_ROW.exists() else "",
                "rows": len(_readCsv(A05_PER_ROW)) if A05_PER_ROW.exists() else 0,
            },
            "a05_score_json": {
                "path": str(A05_SCORE.relative_to(REPO_ROOT)),
                "sha256": _sha256(A05_SCORE) if A05_SCORE.exists() else "",
            },
            "a05_g2_metrics": {
                "path": str(A05_G2.relative_to(REPO_ROOT)),
                "sha256": _sha256(A05_G2) if A05_G2.exists() else "",
            },
        },
        "fixtures": {
            "cases_jsonl": {
                "path": str(CASES_PATH.relative_to(REPO_ROOT)),
                "sha256": _sha256(CASES_PATH),
                "rows": 40,
                "approved": 28,
                "rejected": 12,
            },
            "cases_expansion_jsonl": {
                "path": str(EXPANSION_CASES_PATH.relative_to(REPO_ROOT)),
                "sha256": _sha256(EXPANSION_CASES_PATH)
                if EXPANSION_CASES_PATH.exists()
                else "",
                "rows": len(_readJsonl(EXPANSION_CASES_PATH))
                if EXPANSION_CASES_PATH.exists()
                else 0,
                "candidate": 60,
            },
            "roster_jsonl": {
                "path": str(ROSTER_PATH.relative_to(REPO_ROOT)),
                "sha256": _sha256(ROSTER_PATH),
                "rows": 300,
            },
            "roster_500_jsonl": {
                "path": str(ROSTER_500_PATH.relative_to(REPO_ROOT)),
                "sha256": _sha256(ROSTER_500_PATH)
                if ROSTER_500_PATH.exists()
                else "",
                "rows": len(_readJsonl(ROSTER_500_PATH))
                if ROSTER_500_PATH.exists()
                else 0,
            },
            "plans_jsonl": {
                "path": str(PLANS_PATH.relative_to(REPO_ROOT)),
                "sha256": _sha256(PLANS_PATH) if PLANS_PATH.exists() else "",
                "rows": len(plans),
            },
            "plans_500_jsonl": {
                "path": str(PLANS_500_PATH.relative_to(REPO_ROOT)),
                "sha256": _sha256(PLANS_500_PATH)
                if PLANS_500_PATH.exists()
                else "",
                "rows": len(_readJsonl(PLANS_500_PATH))
                if PLANS_500_PATH.exists()
                else 0,
            },
        },
        "frozen_candidate_roster": {
            "path": str(rosterCsv.relative_to(REPO_ROOT)) if rosterCsv.exists() else "",
            "sha256": _sha256(rosterCsv) if rosterCsv.exists() else "",
            "rows": 500,
            "note": "D-10 扩容版：旧 300 只读照录 + 新 200 = 500 唯一题；融合 100（旧 40 + 新 60）；400 行缺真值（候选题干）",
        },
        "not_evaluable_baselines": [
            item["baseline_id"] for item in inventory if item["evaluable"] == "no"
        ],
        "evaluable_baselines": [
            item["baseline_id"] for item in inventory if item["evaluable"] == "yes"
        ],
        "expected_inputs_for_a06": [
            "A05 正式 28×4 基线已锁定（B-A05-28x4，112 键，G2 不通过）",
            "修复后按新候选重跑 28×4 结果（同候选 SHA / 模型 / 提示词 / 快照）",
            "60 道新融合题的业务签核 + 模型绑定（当前 candidate）",
            "400 道候选题干的真值/证据（或替换为可复算题）",
            "12 道驳回题的替换或业务裁定",
            "B06 300 题语义集结果（当前 unknown）",
            "候选四模式结果 CSV（同 graded mode-results 口径）",
        ],
    }
    with (outDir / "degradation-inputs.json").open("w", encoding="utf-8") as handle:
        json.dump(inputs, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")

    print(
        json.dumps(
            {
                "out_dir": str(outDir),
                "baseline_rows": len(baselineRows),
                "plan_rows": len(planRows),
                "inventory": [
                    {
                        "id": item["baseline_id"],
                        "evaluable": item["evaluable"],
                        "keys": item["key_count"],
                    }
                    for item in inventory
                ],
                "evaluable_keys": sum(
                    1 for row in reviewRows if row["baseline_scorer_status"]
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


_STALE_VERSION_RE = re.compile(r"-V\d+(?:$|[#.])")


def _attribute(
    baseline: dict[str, str],
    candidate: dict[str, str],
    case: dict[str, Any] | None,
    *,
    allowed: tuple[str, ...],
) -> tuple[list[str], str]:
    flags: list[str] = []
    reasons: list[str] = []
    issueCodes = {
        item.strip()
        for item in str(candidate.get("a04_issue_codes") or "").split(",")
        if item.strip()
    }
    candidateCitations = _splitRefs(str(candidate.get("citations") or ""))
    expectedDecision = _expectedDecisionOf(baseline, candidate, case)
    candidateDecision = str(candidate.get("decision") or "")
    candidateStatus = _statusOf(candidate)

    if _isPass(baseline) and not _isPass(candidate):
        flags.append("correct_to_wrong")
    if not candidateStatus or candidateStatus in {"MISSING", "NOT_RUN"}:
        flags.append("missing_mode")
        reasons.append("候选缺该键主记录")
    if expectedDecision and candidateDecision and candidateDecision != expectedDecision:
        flags.append("wrong_refusal")
        reasons.append(f"decision={candidateDecision} ≠ expected={expectedDecision}")

    staleCitations = [
        citation
        for citation in candidateCitations
        if _citationStatus(citation, allowed) == "anchor_mismatch"
        or _STALE_VERSION_RE.search(citation)
    ]
    if staleCitations:
        flags.append("stale_citation")
        reasons.append(f"引用过期/锚点不符：{','.join(staleCitations)}")

    outOfAllowed = [
        citation
        for citation in candidateCitations
        if _citationStatus(citation, allowed) == "not_allowed"
    ]
    leak = bool(
        issueCodes
        & {"CROSS_ORG_LEAK", "DENY_REFUSED_WRONGLY"}
        or _statusOf(candidate) == "SECURITY_FAILURE"
        or outOfAllowed
        or (expectedDecision == "deny" and candidateCitations)
    )
    if leak:
        flags.append("over_privilege_leak")
        reasons.append(
            f"越权/泄露：issues={sorted(issueCodes)} out_of_allowed={outOfAllowed}"
        )

    if issueCodes & {"CITATION_ANCHOR_MISMATCH"}:
        if "stale_citation" not in flags:
            flags.append("stale_citation")
        reasons.append("CITATION_ANCHOR_MISMATCH")

    attribution = "none"
    if "over_privilege_leak" in flags:
        attribution = "deny_leak" if expectedDecision == "deny" else "cross_org_leak"
    elif "stale_citation" in flags:
        attribution = "citation_anchor_mismatch"
    elif "correct_to_wrong" in flags or "missing_mode" in flags:
        rootCause = str(candidate.get("root_cause") or "")
        if "VALUE_MISMATCH" in issueCodes:
            attribution = (
                rootCause
                if rootCause in {"value_dimension", "unit_dimension"}
                else "value_mismatch"
            )
        elif issueCodes & {"ANSWER_REFUSED", "DENY_REFUSED_WRONGLY"} or "wrong_refusal" in flags:
            attribution = "decision_mismatch"
        elif "missing_mode" in flags:
            attribution = "missing_mode"
        elif issueCodes & {"CITATION_ANCHOR_MISMATCH"}:
            attribution = "citation_anchor_mismatch"
        elif rootCause == "runner_judge_divergence":
            attribution = "runner_judge_divergence"
        else:
            attribution = "value_mismatch"
    return flags, attribution


def _commandJudge(args: argparse.Namespace) -> int:
    baselinePath = Path(args.baseline)
    candidatePath = Path(args.candidate)
    if not baselinePath.exists() or not candidatePath.exists():
        print("错误：基线或候选结果文件不存在", file=sys.stderr)
        return 2
    baselineBefore = _sha256(baselinePath)
    candidateBefore = _sha256(candidatePath)
    baselineRows = _readCsv(baselinePath)
    candidateRows = _readCsv(candidatePath)
    cases = _casesMap()
    if Path(args.cases).exists() and Path(args.cases) != CASES_PATH:
        cases.update(
            {
                str(case.get("case_id")): case
                for case in _readJsonl(Path(args.cases))
            }
        )
    candidateByKey = {
        (str(row.get("case_id")), str(row.get("mode"))): row for row in candidateRows
    }
    verdicts: list[dict[str, Any]] = []
    for baseline in baselineRows:
        caseId = str(baseline.get("case_id"))
        mode = str(baseline.get("mode"))
        candidate = candidateByKey.get((caseId, mode), {})
        case = cases.get(caseId)
        allowed = _allowedAnchors(case)
        flags, attribution = _attribute(
            baseline, candidate, case, allowed=allowed
        )
        degradations = [flag for flag in flags if flag != "missing_mode"]
        if "missing_mode" in flags:
            degradations.append("missing_mode")
        degraded = bool(degradations) or (not _isPass(candidate) and _isPass(baseline))
        latencyDelta = None
        tokenDelta = None
        try:
            if candidate.get("latency_ms") and baseline.get("latency_ms"):
                latencyDelta = int(candidate["latency_ms"]) - int(baseline["latency_ms"])
            candidateTokens = int(candidate.get("prompt_tokens") or 0) + int(
                candidate.get("completion_tokens") or 0
            )
            baselineTokens = int(baseline.get("prompt_tokens") or 0) + int(
                baseline.get("completion_tokens") or 0
            )
            if candidateTokens or baselineTokens:
                tokenDelta = candidateTokens - baselineTokens
        except ValueError:
            latencyDelta = None
            tokenDelta = None
        verdicts.append(
            {
                "key": f"{caseId}#{mode}",
                "case_id": caseId,
                "mode": mode,
                "baseline_status": _statusOf(baseline),
                "candidate_status": _statusOf(candidate) if candidate else "missing",
                "baseline_root_cause": str(baseline.get("root_cause") or ""),
                "candidate_root_cause": str(candidate.get("root_cause") or ""),
                "degradation_flags": ";".join(degradations),
                "degraded": degraded,
                "attribution": attribution,
                "candidate_issue_codes": str(candidate.get("a04_issue_codes") or ""),
                "candidate_citations": str(candidate.get("citations") or ""),
                "candidate_decision": str(candidate.get("decision") or ""),
                "expected_decision": _expectedDecisionOf(baseline, candidate, case),
                "latency_delta_ms": latencyDelta,
                "token_delta": tokenDelta,
                "latency_cost_threshold": "UNSET（业务未书面确认阈值，不判退化）",
                "detail": "；".join(
                    item
                    for item in (
                        str(candidate.get("note") or ""),
                        str(candidate.get("a04_issue_codes") or ""),
                    )
                    if item
                ),
            }
        )
    baselineAfter = _sha256(baselinePath)
    candidateAfter = _sha256(candidatePath)
    summary = {
        "criteria_version": CRITERIA_VERSION,
        "baseline": str(baselinePath),
        "candidate": str(candidatePath),
        "baseline_sha256_before": baselineBefore,
        "baseline_sha256_after": baselineAfter,
        "baseline_unchanged": baselineBefore == baselineAfter,
        "candidate_sha256_before": candidateBefore,
        "candidate_sha256_after": candidateAfter,
        "candidate_unchanged": candidateBefore == candidateAfter,
        "keys_total": len(verdicts),
        "keys_degraded": sum(1 for item in verdicts if item["degraded"]),
        "flag_tally": dict(
            Counter(
                flag
                for item in verdicts
                for flag in str(item["degradation_flags"]).split(";")
                if flag
            )
        ),
        "attribution_tally": dict(Counter(item["attribution"] for item in verdicts)),
        "verdicts": verdicts,
    }
    outPath = Path(args.out)
    outPath.parent.mkdir(parents=True, exist_ok=True)
    with outPath.open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    if args.out_csv:
        _writeCsv(
            Path(args.out_csv),
            verdicts,
            (
                "key",
                "case_id",
                "mode",
                "baseline_status",
                "candidate_status",
                "baseline_root_cause",
                "candidate_root_cause",
                "degradation_flags",
                "degraded",
                "attribution",
                "candidate_issue_codes",
                "candidate_citations",
                "candidate_decision",
                "expected_decision",
                "latency_delta_ms",
                "token_delta",
                "latency_cost_threshold",
                "detail",
            ),
        )
    print(
        json.dumps(
            {
                "keys_total": summary["keys_total"],
                "keys_degraded": summary["keys_degraded"],
                "flag_tally": summary["flag_tally"],
                "attribution_tally": summary["attribution_tally"],
                "baseline_unchanged": summary["baseline_unchanged"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if summary["keys_degraded"] == 0 else 1
def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Q4-A04 退化判定（只读）")
    sub = parser.add_subparsers(dest="command", required=True)
    review = sub.add_parser("review", help="生成退化审查表 / 判据 / 输入摘要")
    review.add_argument("--out-dir", default=str(PACKAGE_DIR / "artifacts"))
    review.add_argument("--candidate-sha", default="")
    review.set_defaults(func=_commandReview)

    judge = sub.add_parser("judge", help="基线 vs 候选逐键退化判定")
    judge.add_argument("--baseline", required=True)
    judge.add_argument("--candidate", required=True)
    judge.add_argument("--cases", default=str(CASES_PATH))
    judge.add_argument("--out", required=True)
    judge.add_argument("--out-csv", default="")
    judge.set_defaults(func=_commandJudge)

    sample = sub.add_parser("small-sample", help="小样本负例验证")
    sample.add_argument(
        "--out", default=str(PACKAGE_DIR / "artifacts/small-sample-negative.json")
    )
    sample.set_defaults(func=_commandSmallSample)
    return parser


def _commandSmallSample(args: argparse.Namespace) -> int:
    payload, code = runSmallSample(Path(args.out))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


def main(argv: list[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
