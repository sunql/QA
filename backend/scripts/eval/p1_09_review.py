"""A04 采购评测题审核与评分器 —— CLI 入口（离线；不连 DB、不调模型）。

用法（从 ``backend/``）::

    .venv/bin/python -m scripts.eval.p1_09_review associate --out ../Harness/changes/<date>-v13-a04-p1-09/case-association.csv
    .venv/bin/python -m scripts.eval.p1_09_review precheck  --out ../Harness/changes/<date>-v13-a04-p1-09/approval-gap.csv
    .venv/bin/python -m scripts.eval.p1_09_review manifest  --out ../Harness/changes/<date>-v13-a04-p1-09/approved-manifest.json
    .venv/bin/python -m scripts.eval.p1_09_review checklist --out ../Harness/changes/<date>-v13-a04-p1-09/four-mode-checklist.csv
    .venv/bin/python -m scripts.eval.p1_09_review score --results runs.jsonl --out score-report.json

退出码：

- ``0`` 通过；
- ``1`` 校验失败（结构缺陷 / 评分不达标）；
- ``2`` 输入文件不可读；
- ``3`` **业务批准为空**（正式集合阻塞；候选预检仍可跑）。

⚠️ 本 CLI **不代签**：``review_status`` / ``reviewer_ref`` 是唯一签核来源。
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.eval.fusion.approval import (
    buildApprovedManifest,
    fileSha256,
    gapRowsForCases,
    gapRowsForRoster,
    precheckCases,
)
from scripts.eval.fusion.association import associationRows
from scripts.eval.fusion.schema import loadCasesFile
from scripts.eval.fusion.scoring import buildChecklist, scoreRun

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_UNREADABLE = 2
EXIT_NO_APPROVAL = 3

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "fusion"
_DEFAULT_CASES = str(_FIXTURE_DIR / "cases.jsonl")
_DEFAULT_ROSTER = str(_FIXTURE_DIR / "roster.jsonl")
_DEFAULT_PLANS = str(_FIXTURE_DIR / "plans.jsonl")


def _readJsonl(path: str) -> tuple[list[Any], list[str]]:
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"文件不存在：{target}")
    return loadCasesFile(target)


def _writeCsv(path: str, rows: list[dict[str, Any]], headers: list[str]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in headers})


def _repoRelative(path: str) -> str:
    """路径转仓库相对（``backend/`` 之下）—— 交付物要可跨工作区搬运。"""
    target = Path(path).resolve()
    backendRoot = Path(__file__).resolve().parents[2]  # backend/
    try:
        return str(target.relative_to(backendRoot))
    except ValueError:
        return str(target)


def _loadCasesOrExit(path: str) -> list[Any] | None:
    """读题库；不可读 ⇒ 打印错误并返回 ``None``（由调用方回退出码 2）。"""
    try:
        cases, _ = _readJsonl(path)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return None
    return cases


def _commandAssociate(args: argparse.Namespace) -> int:
    cases = _loadCasesOrExit(args.cases)
    if cases is None:
        return EXIT_UNREADABLE
    rows = associationRows([c for c in cases if isinstance(c, dict)])
    _writeCsv(args.out, rows, list(rows[0].keys()) if rows else ["case_id"])
    print(f"逐题关联行数：{len(rows)}；输出：{args.out}")
    return EXIT_OK


def _commandPrecheck(args: argparse.Namespace) -> int:
    cases = _loadCasesOrExit(args.cases)
    if cases is None:
        return EXIT_UNREADABLE
    report = precheckCases([c for c in cases if isinstance(c, dict)])

    rows = gapRowsForCases([c for c in cases if isinstance(c, dict)])
    roster: list[Any] = []
    if Path(args.roster).is_file():
        roster, _ = _readJsonl(args.roster)
        rows.extend(gapRowsForRoster([r for r in roster if isinstance(r, dict)]))
    headers = list(rows[0].keys()) if rows else ["case_id", "gap_code"]
    _writeCsv(args.out, rows, headers)

    print(f"题目总数：{report.total}；结构有效：{report.validCount}")
    print(f"按审核状态：{report.byStatus}")
    print(f"业务已批准：{report.approvedCount}（候选 {report.candidateCount} / 驳回 {report.rejectedCount}）")
    print(f"缺件条数：{len(rows)}；按原因码：{report.byGapCode}")
    print(f"结构缺陷：{len(report.structuralIssues)}")
    for issue in report.structuralIssues[:20]:
        print(f"  [行 {issue['line']}] {issue['code']} {issue['caseId']}: {issue['detail']}")
    print(f"缺件表：{args.out}")

    if not report.structurallyOk:
        print("结论：结构预检不通过（存在结构缺陷）")
        return EXIT_INVALID
    if args.require_approved and not report.hasApproved:
        print("结论：业务批准为空 ⇒ 正式集合阻塞（候选预检结果已出）")
        return EXIT_NO_APPROVAL
    print("结论：结构预检通过；业务缺件已登记（见缺件表）")
    return EXIT_OK


def _commandManifest(args: argparse.Namespace) -> int:
    loaded = _loadCasesOrExit(args.cases)
    if loaded is None:
        return EXIT_UNREADABLE
    cases = [c for c in loaded if isinstance(c, dict)]
    roster: list[Any] = []
    if Path(args.roster).is_file():
        roster, _ = _readJsonl(args.roster)
    sourceFiles: dict[str, str] = {}
    for key, path in (
        ("cases", args.cases),
        ("roster", args.roster),
        ("plans", args.plans),
    ):
        if Path(path).is_file():
            sourceFiles[key] = {"path": _repoRelative(path), "sha256": fileSha256(path)}
    manifest = buildApprovedManifest(
        cases,
        roster=[r for r in roster if isinstance(r, dict)],
        sourceFiles=sourceFiles,
        generatedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"业务已批准题数：{manifest['approvedCount']}")
    print(f"已批准集合哈希：{manifest['approvedSetSha256']}")
    print(f"清单哈希：{manifest['manifestSha256']}")
    print(f"待补候选题数：{manifest['candidatesPending']}")
    print(f"输出：{args.out}")
    return EXIT_OK


def _commandChecklist(args: argparse.Namespace) -> int:
    loaded = _loadCasesOrExit(args.cases)
    if loaded is None:
        return EXIT_UNREADABLE
    cases = [c for c in loaded if isinstance(c, dict)]
    rows = buildChecklist(cases)
    _writeCsv(args.out, rows, list(rows[0].keys()) if rows else ["case_id", "mode"])
    print(f"四模式清单行数：{len(rows)}（题数 × 4）；输出：{args.out}")
    return EXIT_OK


def _commandScore(args: argparse.Namespace) -> int:
    loaded = _loadCasesOrExit(args.cases)
    if loaded is None:
        return EXIT_UNREADABLE
    cases = [c for c in loaded if isinstance(c, dict)]
    try:
        results, _ = _readJsonl(args.results)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_UNREADABLE
    report = scoreRun(cases, [r for r in results if isinstance(r, dict)])
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(report.toDict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"题目数：{report.evaluatedCases}；主记录：{report.mainRecords}")
    print(f"通过 {report.passed} / 失败 {report.failed} / 安全失败 {report.securityFailures} / 缺记录 {report.missing}")
    print(f"正确率：{report.accuracy}；引用准确率：{report.citationAccuracy}")
    print(f"阻塞问题：{len(report.blockingIssues)}；安全问题：{len(report.securityIssues)}")
    print(f"门禁：{'通过' if report.gate else '不通过'}；输出：{args.out}")
    return EXIT_OK if report.gate else EXIT_INVALID


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="A04 采购评测题审核与评分器（离线）")
    parser.add_argument("--cases", default=_DEFAULT_CASES, help="题库 jsonl")
    parser.add_argument("--roster", default=_DEFAULT_ROSTER, help="名册 jsonl")
    parser.add_argument("--plans", default=_DEFAULT_PLANS, help="四模式计划 jsonl")
    sub = parser.add_subparsers(dest="command", required=True)

    assoc = sub.add_parser("associate", help="A04.01 逐题关联（含争议标注）")
    assoc.add_argument("--out", required=True)
    assoc.set_defaults(func=_commandAssociate)

    pre = sub.add_parser("precheck", help="A04.02 候选预检 + 缺件表")
    pre.add_argument("--out", required=True)
    pre.add_argument(
        "--require-approved",
        action="store_true",
        help="无业务批准题时退出码 3（正式集合阻塞）",
    )
    pre.set_defaults(func=_commandPrecheck)

    man = sub.add_parser("manifest", help="A04.04 带哈希的批准题快照")
    man.add_argument("--out", required=True)
    man.set_defaults(func=_commandManifest)

    chk = sub.add_parser("checklist", help="A04.03 四模式可校验清单")
    chk.add_argument("--out", required=True)
    chk.set_defaults(func=_commandChecklist)

    sc = sub.add_parser("score", help="A04.03 评分（含负例拦截）")
    sc.add_argument("--results", required=True, help="运行结果 jsonl")
    sc.add_argument("--out", required=True)
    sc.set_defaults(func=_commandScore)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
