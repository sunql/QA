"""P1-09 融合题库**离线校验器**（只读；不导入、不清理、不触发模型调用）。

用法（从 ``backend/``）::

    .venv/bin/python -m scripts.eval.validate_cases \
        --input scripts/eval/fixtures/fusion/cases.jsonl --expected-count 40

退出码：
- ``0`` 校验通过；
- ``1`` 校验失败（报告含**行号**与原因码）；
- ``2`` 输入文件不可读。

只读清单：本模块只 ``open(..., 'r')`` 题库文件；不连 DB、不写表、不调用 LLM。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from scripts.eval.fusion.schema import (
    MODES,
    CaseIssue,
    ValidationReport,
    loadCasesFile,
    planRowKey,
    validateCases,
)

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_UNREADABLE = 2

#: 默认题库路径（与 ``build_fusion_cases`` 的输出目录一致）。
DEFAULT_CASES_PATH = (
    Path(__file__).parent / "fixtures" / "fusion" / "cases.jsonl"
)


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="P1-09 融合题库离线校验器（只读）"
    )
    parser.add_argument(
        "--input",
        default=str(DEFAULT_CASES_PATH),
        help="题库 jsonl 路径",
    )
    parser.add_argument(
        "--expected-count",
        type=int,
        default=None,
        help="期望的有效题目数（缺省不校验）",
    )
    parser.add_argument(
        "--plans",
        default=None,
        help="四模式计划 jsonl（给出时校验计划行唯一性与覆盖）",
    )
    parser.add_argument(
        "--roster",
        default=None,
        help="300 题名册 jsonl（给出时校验题号去重与首批 40 题被包含）",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="以 JSON 输出报告（默认人读文本）",
    )
    return parser


def _validatePlans(
    plans: list[Any], *, caseIds: set[str]
) -> list[dict[str, Any]]:
    """校验四模式计划：题号 × 模式唯一，且不引用未知题号。"""
    issues: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for line, row in enumerate(plans, start=1):
        if not isinstance(row, dict):
            issues.append(
                {"line": line, "code": "PLAN_NOT_OBJECT", "detail": "计划行不是对象"}
            )
            continue
        caseId = str(row.get("case_id") or "")
        mode = str(row.get("mode") or "")
        if mode not in MODES:
            issues.append(
                {
                    "line": line,
                    "caseId": caseId,
                    "code": "PLAN_BAD_MODE",
                    "detail": f"模式编号非法：{mode!r}",
                }
            )
            continue
        if caseId not in caseIds:
            issues.append(
                {
                    "line": line,
                    "caseId": caseId,
                    "code": "PLAN_UNKNOWN_CASE",
                    "detail": "计划行引用了题库中不存在的题号",
                }
            )
            continue
        key = planRowKey(caseId, mode)
        if key in seen:
            issues.append(
                {
                    "line": line,
                    "caseId": caseId,
                    "code": "PLAN_DUPLICATE",
                    "detail": f"计划行重复（首次在行 {seen[key]}）",
                }
            )
            continue
        seen[key] = line
    return issues


def _validateRoster(
    roster: list[Any], *, caseIds: set[str]
) -> list[dict[str, Any]]:
    """校验名册：题号唯一、首批 40 题全部在内、候选不冒充已批准。"""
    issues: list[dict[str, Any]] = []
    seenIds: set[str] = set()
    included: set[str] = set()
    for line, row in enumerate(roster, start=1):
        if not isinstance(row, dict):
            issues.append(
                {"line": line, "code": "ROSTER_NOT_OBJECT", "detail": "名册行不是对象"}
            )
            continue
        caseId = str(row.get("case_id") or "")
        if not caseId:
            issues.append(
                {"line": line, "code": "ROSTER_MISSING_ID", "detail": "名册行缺题号"}
            )
            continue
        if caseId in seenIds:
            issues.append(
                {
                    "line": line,
                    "caseId": caseId,
                    "code": "ROSTER_DUPLICATE_ID",
                    "detail": "名册题号重复（不得累计为 340）",
                }
            )
            continue
        seenIds.add(caseId)
        if caseId in caseIds:
            included.add(caseId)
        status = str(row.get("review_status") or "")
        if status == "approved" and not str(row.get("reviewer_ref") or "").strip():
            issues.append(
                {
                    "line": line,
                    "caseId": caseId,
                    "code": "ROSTER_NO_REVIEW_EVIDENCE",
                    "detail": "名册标为已批准但缺审核凭据",
                }
            )
    missing = sorted(caseIds - included)
    for caseId in missing:
        issues.append(
            {
                "line": 0,
                "caseId": caseId,
                "code": "ROSTER_MISSING_BATCH1",
                "detail": "名册未包含首批题目",
            }
        )
    return issues


def _printText(report: ValidationReport, extra: dict[str, Any]) -> None:
    print(f"题库契约版本：{report.contractVersion}")
    print(f"题目总数：{report.total}；结构有效：{report.validCount}")
    print(f"按审核状态：{report.countsByReviewStatus()}")
    print(f"按域：{report.byDomain}")
    if report.issues:
        print(f"问题数：{len(report.issues)}")
        for issue in report.issues:
            print(
                f"  [line {issue.line}] {issue.code} {issue.caseId}: {issue.detail}"
            )
    for key, issues in extra.items():
        if issues:
            print(f"{key} 问题数：{len(issues)}")
            for issue in issues:
                print(
                    f"  [line {issue.get('line')}] {issue.get('code')} "
                    f"{issue.get('caseId', '')}: {issue.get('detail')}"
                )


def main(argv: list[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    inputPath = Path(args.input)
    if not inputPath.is_file():
        print(f"题库文件不存在：{inputPath}", file=sys.stderr)
        return EXIT_UNREADABLE

    cases, readErrors = loadCasesFile(inputPath)
    report = validateCases(cases)
    extra: dict[str, Any] = {}

    for message in readErrors:
        report.issues.append(
            CaseIssue(
                line=0,
                caseId="<bad-json>",
                code="BAD_JSON_LINE",
                detail=message,
            )
        )

    if args.expected_count is not None and report.validCount != args.expected_count:
        report.issues.append(
            CaseIssue(
                line=0,
                caseId="<count>",
                code="COUNT_MISMATCH",
                detail=(
                    f"期望有效题目 {args.expected_count}，实得 {report.validCount}"
                ),
            )
        )

    caseIds = {
        str(case.get("case_id"))
        for case in cases
        if isinstance(case, dict) and case.get("case_id")
    }
    if args.plans:
        planPath = Path(args.plans)
        if planPath.is_file():
            plans, planReadErrors = loadCasesFile(planPath)
            extra["计划"] = _validatePlans(plans, caseIds=caseIds)
            extra["计划"].extend(
                {
                    "line": 0,
                    "caseId": "<bad-json>",
                    "code": "BAD_JSON_LINE",
                    "detail": message,
                }
                for message in planReadErrors
            )
        else:
            print(f"计划文件不存在：{planPath}", file=sys.stderr)
            return EXIT_UNREADABLE
    if args.roster:
        rosterPath = Path(args.roster)
        if rosterPath.is_file():
            roster, rosterReadErrors = loadCasesFile(rosterPath)
            extra["名册"] = _validateRoster(roster, caseIds=caseIds)
            extra["名册"].extend(
                {
                    "line": 0,
                    "caseId": "<bad-json>",
                    "code": "BAD_JSON_LINE",
                    "detail": message,
                }
                for message in rosterReadErrors
            )
        else:
            print(f"名册文件不存在：{rosterPath}", file=sys.stderr)
            return EXIT_UNREADABLE

    extraIssueCount = sum(len(v) for v in extra.values())
    ok = report.ok and extraIssueCount == 0

    if args.json:
        payload = report.toDict()
        payload["extraIssues"] = extra
        payload["ok"] = ok
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _printText(report, extra)
        print("结论：" + ("通过" if ok else "不通过"))

    return EXIT_OK if ok else EXIT_INVALID


if __name__ == "__main__":
    raise SystemExit(main())
