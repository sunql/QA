#!/usr/bin/env python3
"""Q4-A04 · 小样本负例验证：重复键 / 空集 / 未批准数据是否会被识别。

用真实函数（``scripts.eval.fusion.*``，非 mock）在真实 40 题夹具上验证。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from q4a04_degradation_common import (  # noqa: E402
    CASES_PATH,
    MODES,
    PACKAGE_DIR,
    TODAY,
)


def runSmallSample(outPath: Path) -> tuple[dict[str, Any], int]:
    import copy

    from scripts.eval.fusion.dedupe import AttemptLedger, AttemptRecord
    from scripts.eval.fusion.schema import loadCasesFile, validateCases
    from scripts.eval.fusion.scoring import scoreRun
    from scripts.eval.fusion.sets import buildOfficialSet, buildPrerunSet
    from scripts.eval.fusion.signing import sampleFingerprint

    cases, errors = loadCasesFile(CASES_PATH)
    if errors:
        raise SystemExit(f"拒绝：cases.jsonl 读取错误：{errors}")
    cases = [case for case in cases if isinstance(case, dict)]
    checks: list[dict[str, Any]] = []

    def add(name: str, expected: str, observed: Any, passed: bool, detail: str) -> None:
        checks.append(
            {
                "check": name,
                "expected": expected,
                "observed": observed,
                "passed": bool(passed),
                "detail": detail,
            }
        )

    # 1) 重复键：同 case_id（validateCases）
    duplicatedCase = copy.deepcopy(cases[0])
    report = validateCases([cases[0], duplicatedCase])
    codes = [issue.code for issue in report.issues]
    add(
        "duplicate_case_id_validateCases",
        "DUPLICATE_CASE_ID",
        codes,
        "DUPLICATE_CASE_ID" in codes,
        "同题号重复行必须报冲突且不扩充分母",
    )

    # 2) 重复键：同域同问题文本、换名复制（validateCases）
    renamed = {**copy.deepcopy(cases[0]), "case_id": "FUSION-999"}
    report = validateCases([cases[0], renamed])
    codes = [issue.code for issue in report.issues]
    add(
        "duplicate_question_validateCases",
        "DUPLICATE_QUESTION",
        codes,
        "DUPLICATE_QUESTION" in codes,
        "同域规范化问题重复 ⇒ 拒绝换名复制",
    )

    # 3) 重复键：scoreRun 对重复题号报 DUPLICATE_CASE_ID
    report = scoreRun(
        [cases[0], copy.deepcopy(cases[0])], [], onlyApproved=False
    )
    codes = [issue.code for issue in report.issues]
    add(
        "duplicate_case_id_scoreRun",
        "DUPLICATE_CASE_ID",
        codes,
        "DUPLICATE_CASE_ID" in codes,
        "评分器去重：重复题号不计入分母",
    )

    # 4) 重复键：同一题×模式多条 attempt=1 主记录
    synthetic = {
        "case_id": "FUSION-901",
        "contract": "fusion-case-v1",
        "domain": "采购数据",
        "question": "合成小样本：重复主记录检测",
        "as_of": "2026-12-14",
        "identity_ref": "role=purchaser;org=A",
        "snapshot": "snapshot=PROC-2026-12-14",
        "expected_rows": [
            {
                "metric": "overdue_rows",
                "value": 2,
                "unit": "行",
                "granularity": "组织",
                "tolerance": 0,
            }
        ],
        "evidence_refs": ["PROC-D1"],
        "expected_decision": "answer",
        "review_status": "candidate",
        "owner": "synthetic",
    }
    result = {
        "case_id": "FUSION-901",
        "mode": "00",
        "attempt": 1,
        "decision": "answer",
        "values": [
            {"metric": "overdue_rows", "value": 2, "unit": "行", "granularity": "组织"}
        ],
        "citations": ["PROC-D1"],
        "text": "合成小样本答案",
    }
    report = scoreRun(
        [synthetic],
        [result, {**result}],
        onlyApproved=False,
    )
    codes = [issue.code for issue in report.issues]
    add(
        "duplicate_main_record_scoreRun",
        "MULTIPLE_MAIN_RECORDS",
        codes,
        "MULTIPLE_MAIN_RECORDS" in codes,
        "同题×模式两条 attempt=1 主记录 ⇒ 结构冲突",
    )

    # 5) 重复键：AttemptLedger 同键同 attempt 重复登记 ⇒ ValueError
    ledger = AttemptLedger()
    record = AttemptRecord(
        sampleId="FUSION-901",
        mode="00",
        candidateVersion="q4a04-small",
        attempt=1,
        status="PASS",
    )
    ledger.register(record)
    raised = False
    try:
        ledger.register(record)
    except ValueError:
        raised = True
    add(
        "duplicate_attempt_ledger_rejects",
        "ValueError",
        "ValueError" if raised else "NO_ERROR",
        raised,
        "同 (sample_id, mode, candidate_version, attempt) 重复登记必须拒绝而非覆盖",
    )

    # 6) 空集：scoreRun([], [], onlyApproved=True)
    report = scoreRun([], [], onlyApproved=True)
    codes = [issue.code for issue in report.issues]
    add(
        "empty_set_scoreRun",
        "EMPTY_DENOMINATOR + accuracy=None + gate=False",
        {"codes": codes, "accuracy": report.accuracy, "gate": report.gate},
        "EMPTY_DENOMINATOR" in codes and report.accuracy is None and report.gate is False,
        "空分母 ⇒ unknown（不写 0）且门禁必不过",
    )

    # 7) 未批准数据：全 candidate 副本只评已批准集 ⇒ 空分母
    candidateCopy = [
        {**copy.deepcopy(case), "review_status": "candidate", "reviewer_ref": None}
        for case in cases
    ]
    report = scoreRun(candidateCopy, [], onlyApproved=True)
    codes = [issue.code for issue in report.issues]
    add(
        "unapproved_40_excluded_from_official",
        "evaluatedCases=0 / approvedCount=0 / EMPTY_DENOMINATOR / gate=False",
        {
            "evaluatedCases": report.evaluatedCases,
            "approvedCount": report.approvedCount,
            "codes": codes,
            "gate": report.gate,
        },
        report.evaluatedCases == 0
        and report.approvedCount == 0
        and "EMPTY_DENOMINATOR" in codes
        and report.gate is False,
        "review_status=candidate 的题目不得进入正式分母",
    )

    # 8) 未批准数据：全 candidate 副本正式集 0 / 预跑集 40（原因 not_approved）
    official = buildOfficialSet(
        candidateCopy, today=TODAY, fingerprint=sampleFingerprint()
    )
    prerun = buildPrerunSet(candidateCopy)
    reasons = Counter(entry.reason for entry in official.excluded)
    add(
        "unapproved_official_set_empty",
        "official=0 / excluded=40 reason not_approved / prerun=40",
        {
            "official": len(official.entries),
            "excluded": len(official.excluded),
            "reasons": dict(reasons),
            "prerun": len(prerun.entries),
        },
        len(official.entries) == 0
        and len(official.excluded) == 40
        and reasons.get("not_approved") == 40
        and len(prerun.entries) == 40,
        "未批准数据只进预跑集（official=false），不得进正式计分集",
    )

    # 9) 候选集不得评成「通过」：onlyApproved=False 即使四模式全 pass，gate 仍 False
    matching = [
        {
            "case_id": "FUSION-001",
            "mode": mode,
            "attempt": 1,
            "decision": "answer",
            "values": [
                {"metric": "overdue_rows", "value": 2, "unit": "行", "granularity": "组织"},
                {"metric": "overdue_units", "value": 60, "unit": "件", "granularity": "组织"},
            ],
            "citations": ["PROC-D1", "PROC-D6"],
            "text": "合成小样本候选答案",
        }
        for mode in MODES
    ]
    report = scoreRun([cases[0]], matching, onlyApproved=False)
    add(
        "candidate_prerun_never_gate_pass",
        "outcomes all pass but official=False and gate=False",
        {
            "official": report.official,
            "passed": report.passed,
            "gate": report.gate,
        },
        report.official is False
        and report.passed == len(MODES)
        and report.gate is False,
        "候选预跑即使全部命中，official=false ⇒ 不得作为正式通过",
    )

    # 10) 扩容 60 道 candidate 融合题：不得进入正式集（正式集仍只含 28 已批）
    from scripts.eval.build_fusion_expansion import buildExpansionCases

    expansion = buildExpansionCases()
    combined = list(cases) + expansion
    officialAll = buildOfficialSet(
        combined, today=TODAY, fingerprint=sampleFingerprint()
    )
    add(
        "expansion_candidates_not_in_official_set",
        "official=28（仅已批）/ candidate 60 被排除（not_approved）",
        {
            "official": len(officialAll.entries),
            "excluded": len(officialAll.excluded),
            "new_excluded": sum(
                1
                for entry in officialAll.excluded
                if entry.caseId.startswith("FUSION-")
                and int(entry.caseId.split("-")[1]) >= 41
            ),
        },
        len(officialAll.entries) == 28
        and sum(
            1
            for entry in officialAll.excluded
            if entry.caseId.startswith("FUSION-")
            and int(entry.caseId.split("-")[1]) >= 41
        ) == 60,
        "扩容 60 道新融合题全部为 candidate ⇒ 不进正式集（不代签）",
    )

    # 11) 扩容题重复问题文本必须被 validateCases 识别
    dupExp = {**copy.deepcopy(expansion[0]), "case_id": "FUSION-999"}
    report = validateCases([expansion[0], dupExp])
    codes = [issue.code for issue in report.issues]
    add(
        "expansion_duplicate_question_detected",
        "DUPLICATE_QUESTION",
        codes,
        "DUPLICATE_QUESTION" in codes,
        "扩容题同域规范化问题重复 ⇒ 拒绝换名复制",
    )

    allPassed = all(item["passed"] for item in checks)
    payload = {
        "generated_for": "Q4-A04",
        "generated_at": TODAY,
        "tool": "scripts.eval.fusion.*（真实函数，非 mock）",
        "all_passed": allPassed,
        "checks": checks,
    }
    outPath.parent.mkdir(parents=True, exist_ok=True)
    with outPath.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    return payload, 0 if allPassed else 1


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Q4-A04 小样本负例验证（只读）")
    parser.add_argument(
        "--out", default=str(PACKAGE_DIR / "artifacts/small-sample-negative.json")
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    payload, code = runSmallSample(Path(args.out))
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
