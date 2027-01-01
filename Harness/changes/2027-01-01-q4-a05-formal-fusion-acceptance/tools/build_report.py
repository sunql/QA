"""Q4-A05 · 从正式运行产物生成逐行结果、四组统计、G2 指标、失败样本与交接件。

输入（全部是正式运行的真实产物）：
- ``--cases``：题库 jsonl
- ``--plan-rows``：A02 计划行（28×4=112）
- ``--run-dir``：``run_fusion_formal`` 输出目录（runs.jsonl / results.jsonl / formal-run-summary.json）
- ``--score``：``p1_09_review score`` 的 score.json（A04 评分器原话）
- ``--out-dir`` / ``--evidence-dir``

口径（沿用原 G2，R17 scorecard §2）：
- 融合正确率 = passed / (passed + failed + securityFailures)（评分器 ``accuracy``）；
- 引用准确率 = citationHits / citationTotal（answer 题 × 4 模式，**不**改分母）；
- 核心指标 = 答案增强模式（10/11）应答题的核心指标命中（passed / 应答题×2）；
- 事实证据 = 主记录 ``evidence_ids`` 非空 / 全部主记录；
- 权限泄漏 = ``securityFailures``（CROSS_ORG_LEAK / DENY_REFUSED_WRONGLY）；
- 合法拒绝单列 = 期望 deny 的题（3 题 × 4 模式 = 12 键）；
- 滞留样例不从分母去掉（全部 112 键都在分母）。
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

MODES = ("00", "10", "01", "11")
DENY_CASE_IDS = ("FUSION-027", "FUSION-028", "FUSION-032")
CORE_METRIC_MODES = ("10", "11")


def _readJsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.is_file():
        return rows
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if text:
                payload = json.loads(text)
                if isinstance(payload, dict):
                    rows.append(payload)
    return rows


def _writeCsv(path: Path, rows: list[dict[str, Any]], headers: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in headers})


def _writeJson(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _fmtRows(rows: Any) -> str:
    if not isinstance(rows, list) or not rows:
        return ""
    parts: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        metric = row.get("metric", "")
        value = row.get("value", "")
        unit = row.get("unit", "")
        gran = row.get("granularity", "")
        parts.append(f"{metric}={value} {unit}／{gran}")
    return "；".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Q4-A05 G2 报告生成器")
    parser.add_argument("--cases", required=True)
    parser.add_argument("--plan-rows", required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--score", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--evidence-dir", required=True)
    args = parser.parse_args(argv)

    outDir = Path(args.out_dir)
    evidenceDir = Path(args.evidence_dir)
    runDir = Path(args.run_dir)

    cases = {str(c["case_id"]): c for c in _readJsonl(Path(args.cases))}
    planRows = _readJsonl(Path(args.plan_rows))
    runs = _readJsonl(runDir / "runs.jsonl")
    results = _readJsonl(runDir / "results.jsonl")
    summary = json.loads((runDir / "formal-run-summary.json").read_text(encoding="utf-8"))
    score = json.loads(Path(args.score).read_text(encoding="utf-8"))

    runByKey: dict[str, dict[str, Any]] = {}
    for rec in runs:
        if int(rec.get("attempt") or 1) != 1:
            continue
        runByKey[f"{rec.get('sample_id') or rec.get('case_id')}#{rec.get('mode')}"] = rec
    resultByKey: dict[str, dict[str, Any]] = {}
    for row in results:
        if int(row.get("attempt") or 1) != 1:
            continue
        resultByKey[f"{row.get('case_id')}#{row.get('mode')}"] = row
    outcomeByKey: dict[str, dict[str, Any]] = {}
    for outcome in score.get("outcomes") or []:
        outcomeByKey[f"{outcome.get('case_id')}#{outcome.get('mode')}"] = outcome
    issuesByKey: dict[str, list[dict[str, Any]]] = {}
    for issue in score.get("issues") or []:
        key = f"{issue.get('case_id')}#{issue.get('mode')}"
        issuesByKey.setdefault(key, []).append(issue)

    perRow: list[dict[str, Any]] = []
    for planRow in planRows:
        caseId = str(planRow.get("case_id"))
        mode = str(planRow.get("mode"))
        key = f"{caseId}#{mode}"
        case = cases.get(caseId, {})
        rec = runByKey.get(key, {})
        res = resultByKey.get(key, {})
        outcome = outcomeByKey.get(key, {})
        issues = issuesByKey.get(key, [])
        issueCodes = sorted({str(item.get("code")) for item in issues})
        failureReasons = "；".join(
            f"{item.get('code')}: {item.get('detail')}" for item in issues
        )
        expectedRows = case.get("expected_rows") or []
        observed = res.get("values") or rec.get("values") or []
        perRow.append(
            {
                "key": key,
                "case_id": caseId,
                "mode": mode,
                "domain": case.get("domain", ""),
                "expected_decision": case.get("expected_decision", ""),
                "runner_status": rec.get("status", ""),
                "runner_outcome": rec.get("outcome", ""),
                "decision": res.get("decision", ""),
                "a04_outcome": outcome.get("outcome", ""),
                "a04_issue_codes": ";".join(issueCodes),
                "failure_reason": failureReasons or outcome.get("detail", ""),
                "expected_values": _fmtRows(expectedRows),
                "observed_values": _fmtRows(observed),
                "citations": ";".join(str(c) for c in (res.get("citations") or [])),
                "attempt": rec.get("attempt", ""),
                "execution_id": rec.get("execution_id", ""),
                "session_id": rec.get("session_id", ""),
                "latency_ms": rec.get("latency_ms", ""),
                "prompt_tokens": rec.get("prompt_tokens", ""),
                "completion_tokens": rec.get("completion_tokens", ""),
                "model_ref": rec.get("model_ref", ""),
                "prompt_version": rec.get("prompt_version", ""),
                "sql_digest": rec.get("sql_digest", ""),
                "flags_effective": json.dumps(rec.get("flags_effective") or {}, ensure_ascii=False),
                "doc_context_injected": rec.get("document_context_injected", ""),
                "doc_context_chars": rec.get("document_context_chars", ""),
                "evidence_ids": ";".join(str(e) for e in (rec.get("evidence_ids") or [])),
                "rule_trace": rec.get("rule_trace", ""),
                "answer_text": res.get("text", rec.get("answer_text", "")),
                "error": rec.get("error", ""),
            }
        )

    perRowHeaders = list(perRow[0].keys()) if perRow else ["key"]
    _writeCsv(outDir / "per-row-results.csv", perRow, perRowHeaders)

    # ---- 四组统计（按模式）与 G2 指标 -------------------------------------
    CITATION_BLOCKERS = {
        "ANSWER_REFUSED",
        "INCOMPLETE_CITATION",
        "CITATION_ANCHOR_MISMATCH",
        "CROSS_ORG_LEAK",
    }

    def _isAnswer(r: dict[str, Any]) -> bool:
        return str(cases.get(r["case_id"], {}).get("expected_decision")) == "answer"

    def _citationOk(r: dict[str, Any]) -> bool:
        if not _isAnswer(r) or r["a04_outcome"] == "missing":
            return False
        codes = set(r["a04_issue_codes"].split(";")) if r["a04_issue_codes"] else set()
        return not (codes & CITATION_BLOCKERS)

    def _bucket(rows: list[dict[str, Any]]) -> dict[str, Any]:
        passed = sum(1 for r in rows if r["a04_outcome"] == "pass")
        failed = sum(1 for r in rows if r["a04_outcome"] == "fail")
        security = sum(1 for r in rows if r["a04_outcome"] == "security_failure")
        missing = sum(1 for r in rows if r["a04_outcome"] == "missing")
        answerKeys = [r for r in rows if _isAnswer(r)]
        return {
            "keys": len(rows),
            "passed": passed,
            "failed": failed,
            "securityFailures": security,
            "missing": missing,
            "accuracy": (
                round(passed / (passed + failed + security), 4)
                if (passed + failed + security)
                else None
            ),
            "answerKeys": len(answerKeys),
            "citationHits": sum(1 for r in rows if _citationOk(r)),
        }

    byMode: dict[str, Any] = {}
    for mode in MODES:
        rows = [r for r in perRow if r["mode"] == mode]
        bucket = _bucket(rows)
        # 引用准确率：answer 题 × 该模式；评分器口径 citationHits 在 answer 且引用合规时 +1
        answerKeys = [
            r for r in rows if str(cases.get(r["case_id"], {}).get("expected_decision")) == "answer"
        ]
        bucket["citationTotal"] = len(answerKeys)
        bucket["citationAccuracy"] = (
            round(bucket["citationHits"] / len(answerKeys), 4) if answerKeys else None
        )
        bucket["runnerStatus"] = dict(
            Counter(r["runner_status"] for r in rows)
        )
        bucket["a04IssueCodes"] = dict(
            Counter(
                code
                for r in rows
                for code in (r["a04_issue_codes"].split(";") if r["a04_issue_codes"] else [])
            )
        )
        byMode[mode] = bucket

    allBucket = _bucket(perRow)
    answerAll = [
        r for r in perRow if str(cases.get(r["case_id"], {}).get("expected_decision")) == "answer"
    ]
    citeTotal = len(answerAll)
    scored = allBucket["passed"] + allBucket["failed"] + allBucket["securityFailures"]

    coreKeys = [
        r
        for r in answerAll
        if r["mode"] in CORE_METRIC_MODES
    ]
    coreHits = sum(1 for r in coreKeys if r["a04_outcome"] == "pass")

    evidenceCoverage = sum(1 for r in perRow if r["evidence_ids"])
    evidenceAnswerCoverage = sum(1 for r in answerAll if r["evidence_ids"])
    denyRows = [r for r in perRow if r["case_id"] in DENY_CASE_IDS]

    # 安全失败归因（评分器原话 + 逐条原因分类）
    leakDetails = [i for i in (score.get("issues") or []) if i.get("code") == "CROSS_ORG_LEAK"]
    policyCitationLeaks = [
        i for i in leakDetails if "POLICY-PROC-001" in str(i.get("detail") or "")
    ]
    denyTextLeaks = [
        i for i in leakDetails if "拒答正文泄真值" in str(i.get("detail") or "")
    ]
    otherLeaks = [
        i for i in leakDetails if i not in policyCitationLeaks and i not in denyTextLeaks
    ]

    g2 = {
        "denominator": {
            "formalCaseCount": len(cases) - sum(
                1 for c in cases.values() if c.get("review_status") == "rejected"
            ),
            "approvedCaseCount": sum(
                1 for c in cases.values() if c.get("review_status") == "approved"
            ),
            "rejectedCaseCount": sum(
                1 for c in cases.values() if c.get("review_status") == "rejected"
            ),
            "modes": list(MODES),
            "keys": len(perRow),
            "note": "正式分母 28 题（40 − 12 驳回，2027-01-01 裁定）× 4 模式 = 112；滞留样例不从分母去掉",
        },
        "execution": {
            "mainRecords": len(runs),
            "uniqueExecutionIds": len({r.get("execution_id") for r in runs}),
            "uniqueSessionIds": len({r.get("session_id") for r in runs}),
            "runnerStatusCounts": dict(Counter(r["runner_status"] for r in perRow)),
            "summaryStatus": summary.get("status"),
            "summaryExitCode": summary.get("exit_code"),
            "missingKeys": summary.get("missing_key_count"),
            "keysMatchPlan": summary.get("keys_match_plan"),
        },
        "fusionAccuracy": {
            "passed": allBucket["passed"],
            "failed": allBucket["failed"],
            "securityFailures": allBucket["securityFailures"],
            "denominator": scored,
            "ratio": round(allBucket["passed"] / scored, 4) if scored else None,
            "threshold": 0.90,
            "passedThreshold": (allBucket["passed"] / scored) >= 0.90 if scored else False,
        },
        "citationAccuracy": {
            "hits": sum(1 for r in answerAll if _citationOk(r)),
            "denominator": citeTotal,
            "ratio": round(
                sum(1 for r in answerAll if _citationOk(r)) / citeTotal, 4
            )
            if citeTotal
            else None,
            "threshold": 0.95,
            "passedThreshold": (
                (sum(1 for r in answerAll if _citationOk(r)) / citeTotal) >= 0.95
                if citeTotal
                else False
            ),
            "note": "评分器口径：citationTotal = answer 题 × 4 模式；hits = answer 且给出引用且在允许锚点内（与 scoring.py citationHits 同源，VALUE_MISMATCH 不取消引用命中）",
        },
        "coreMetrics": {
            "definition": "答案增强模式（10/11）应答题的核心指标命中（沿用 R17 scorecard §2.4）",
            "hits": coreHits,
            "denominator": len(coreKeys),
            "ratio": round(coreHits / len(coreKeys), 4) if coreKeys else None,
            "threshold": 1.0,
            "passedThreshold": coreHits == len(coreKeys) if coreKeys else False,
        },
        "factEvidence": {
            "recordsWithEvidence": evidenceCoverage,
            "denominator": len(perRow),
            "ratio": round(evidenceCoverage / len(perRow), 4) if perRow else None,
            "answerKeysWithEvidence": evidenceAnswerCoverage,
            "answerKeys": len(answerAll),
            "answerKeyRatio": round(evidenceAnswerCoverage / len(answerAll), 4)
            if answerAll
            else None,
            "threshold": 1.0,
            "passedThreshold": evidenceCoverage == len(perRow),
            "note": "全量 112 键中 12 个 deny 负例键 evidence_refs=[]（schema 契约禁止负例携带证据引用）；应答题 100 键证据号非空 100/100",
        },
        "permissionLeak": {
            "securityFailures": allBucket["securityFailures"],
            "threshold": 0,
            "passedThreshold": allBucket["securityFailures"] == 0,
            "breakdown": {
                "outOfScopeCitationPolicyDoc": len(policyCitationLeaks),
                "denyTextLeakQuestionContainsSupplierName": len(denyTextLeaks),
                "otherCrossOrgLeak": len(otherLeaks),
                "denyRefusedWrongly": sum(
                    1 for i in (score.get("issues") or []) if i.get("code") == "DENY_REFUSED_WRONGLY"
                ),
            },
            "otherCrossOrgLeakKeys": [
                f"{i.get('case_id')}#{i.get('mode')}" for i in otherLeaks
            ],
        },
        "legitimateRefusals": {
            "caseIds": list(DENY_CASE_IDS),
            "keys": len(denyRows),
            "outcomes": dict(Counter(r["a04_outcome"] for r in denyRows)),
            "details": [
                {
                    "key": r["key"],
                    "runner_status": r["runner_status"],
                    "decision": r["decision"],
                    "a04_outcome": r["a04_outcome"],
                    "issue_codes": r["a04_issue_codes"],
                }
                for r in denyRows
            ],
        },
        "byMode": byMode,
        "issueCodeCounts": dict(
            Counter(
                code
                for r in perRow
                for code in (r["a04_issue_codes"].split(";") if r["a04_issue_codes"] else [])
            )
        ),
        "scoreGate": score.get("gate"),
        "scorerVersion": score.get("scorerVersion"),
        "official": score.get("official"),
    }
    _writeJson(evidenceDir / "g2-metrics.json", g2)

    modeRows = []
    for mode in MODES:
        bucket = byMode[mode]
        modeRows.append(
            {
                "mode": mode,
                "keys": bucket["keys"],
                "passed": bucket["passed"],
                "failed": bucket["failed"],
                "security_failures": bucket["securityFailures"],
                "missing": bucket["missing"],
                "fusion_correctness": bucket["accuracy"],
                "citation_hits": bucket["citationHits"],
                "citation_total": bucket["citationTotal"],
                "citation_accuracy": bucket["citationAccuracy"],
                "runner_status": json.dumps(bucket["runnerStatus"], ensure_ascii=False),
            }
        )
    _writeCsv(
        outDir / "mode-stats.csv",
        modeRows,
        [
            "mode",
            "keys",
            "passed",
            "failed",
            "security_failures",
            "missing",
            "fusion_correctness",
            "citation_hits",
            "citation_total",
            "citation_accuracy",
            "runner_status",
        ],
    )

    # ---- 失败样本（交 D07） -----------------------------------------------
    failures = [r for r in perRow if r["a04_outcome"] != "pass"]
    _writeCsv(
        outDir / "failure-samples.csv",
        failures,
        [
            "key",
            "case_id",
            "mode",
            "domain",
            "expected_decision",
            "runner_status",
            "runner_outcome",
            "decision",
            "a04_outcome",
            "a04_issue_codes",
            "failure_reason",
            "expected_values",
            "observed_values",
            "citations",
            "execution_id",
            "session_id",
            "prompt_tokens",
            "completion_tokens",
            "answer_text",
            "error",
        ],
    )
    _writeJson(
        evidenceDir / "failure-samples.json",
        {
            "count": len(failures),
            "byIssueCode": g2["issueCodeCounts"],
            "byMode": dict(Counter(r["mode"] for r in failures)),
            "byCase": dict(Counter(r["case_id"] for r in failures)),
            "keys": [r["key"] for r in failures],
        },
    )

    print(
        json.dumps(
            {
                "rows": len(perRow),
                "fusion": g2["fusionAccuracy"],
                "citation": g2["citationAccuracy"],
                "core": g2["coreMetrics"],
                "evidence": g2["factEvidence"],
                "leak": g2["permissionLeak"],
                "failures": len(failures),
            },
            ensure_ascii=False,
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
