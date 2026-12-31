"""A04 采购评测题审核与评分器 —— CLI 入口（离线；不连 DB、不调模型）。

用法（从 ``backend/``）::

    .venv/bin/python -m scripts.eval.p1_09_review associate --out <case-association.csv>
    .venv/bin/python -m scripts.eval.p1_09_review precheck  --out <approval-gap.csv> [--allow-unapproved]
    .venv/bin/python -m scripts.eval.p1_09_review manifest  --out <approved-manifest.json> [--batch <id>]
    .venv/bin/python -m scripts.eval.p1_09_review checklist --out <four-mode-checklist.csv>
    .venv/bin/python -m scripts.eval.p1_09_review actions   --out <action-replacements.csv>
    .venv/bin/python -m scripts.eval.p1_09_review sets \
        --prerun-out <prerun-set.csv> --official-out <official-set.json>
    .venv/bin/python -m scripts.eval.p1_09_review score     --results <runs.jsonl> --out <score.json>

全局选项（放在子命令**之前**）：

- ``--today YYYY-MM-DD``：签核凭据有效期的判定基准日（缺省 = UTC 当天）；
- ``--sample-fingerprint <sha256>``：当前样本指纹（缺省 = 夹具文件内容 SHA-256）。

退出码：

- ``0`` 通过（结构/门禁均过）；
- ``1`` 不通过（结构缺陷、门禁不过、有安全失败）；
- ``2`` 输入文件不可读；
- ``3`` **业务批准为空**（正式集合阻塞；候选预检结果照出）。

⚠️ 本 CLI **不代签**：``review_status`` / ``reviewer_ref`` 是唯一签核来源。
⚠️ ``score`` **只评业务已签核题**；候选集永远不会被评成「通过」。
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scripts.eval.fusion.action_scope import (
    actionReplacementRows,
    classifyCase,
    replacementRecord,
)
from scripts.eval.fusion.approval import gapRowsForCases, gapRowsForRoster, precheckCases
from scripts.eval.fusion.association import associationRows
from scripts.eval.fusion.disputes import DISPUTES
from scripts.eval.fusion.hashing import fileSha256
from scripts.eval.fusion.manifest import buildApprovedManifest, buildBatchIdentity
from scripts.eval.fusion.schema import loadCasesFile
from scripts.eval.fusion.scoring import SCORER_VERSION, buildChecklist, scoreRun
from scripts.eval.fusion.sets import buildOfficialSet, buildPrerunSet
from scripts.eval.fusion.signing import sampleFingerprint

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_UNREADABLE = 2
EXIT_NO_APPROVAL = 3

_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "fusion"
_DEFAULT_CASES = str(_FIXTURE_DIR / "cases.jsonl")
_DEFAULT_ROSTER = str(_FIXTURE_DIR / "roster.jsonl")
_DEFAULT_PLANS = str(_FIXTURE_DIR / "plans.jsonl")
_DEFAULT_BATCH_ID = "v14-a04-batch-01"


def _readJsonl(path: str) -> tuple[list[Any], list[str]]:
    """读 jsonl ⇒ (行, 读文件错误)；文件不存在 ⇒ 抛 ``FileNotFoundError``。"""
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"文件不存在：{target}")
    return loadCasesFile(target)


def _writeCsv(path: str, rows: list[dict[str, Any]], headers: list[str]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        # lineterminator="\n"：默认 CRLF 会被 git diff --check 记成行尾空白
        writer = csv.DictWriter(handle, fieldnames=headers, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in headers})


def _writeJson(path: str, payload: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _repoRelative(path: str) -> str:
    """路径转仓库相对（``backend/`` 之下）—— 交付物要可跨工作区搬运。"""
    target = Path(path).resolve()
    backendRoot = Path(__file__).resolve().parents[2]  # backend/
    try:
        return str(target.relative_to(backendRoot))
    except ValueError:
        return str(target)


def _loadCasesOrExit(path: str) -> tuple[list[Any], list[str]] | None:
    """读题库；不可读 ⇒ 打印错误并返回 ``None``（调用方回退出码 2）。"""
    try:
        return _readJsonl(path)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return None


def _today(args: argparse.Namespace) -> str:
    """判定基准日（``--today`` 优先；缺省 = UTC 当天）。"""
    explicit = str(getattr(args, "today", "") or "").strip()
    if explicit:
        return explicit
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _fingerprint(args: argparse.Namespace) -> str:
    """当前样本指纹（``--sample-fingerprint`` 优先；缺省 = 夹具内容哈希）。"""
    explicit = str(getattr(args, "sample_fingerprint", "") or "").strip()
    if explicit:
        return explicit
    try:
        return sampleFingerprint()
    except OSError as exc:  # 夹具文件不可读 ⇒ unknown（不当「一致」）
        print(f"取不到样本指纹（unknown）：{exc}", file=sys.stderr)
        return ""


def _commandAssociate(args: argparse.Namespace) -> int:
    loaded = _loadCasesOrExit(args.cases)
    if loaded is None:
        return EXIT_UNREADABLE
    cases, errors = loaded
    if errors:
        print(f"读文件错误 {len(errors)} 行：{errors[0]}")
        return EXIT_INVALID
    rows = associationRows(
        [c for c in cases if isinstance(c, dict)],
        today=_today(args),
        sampleFingerprint=_fingerprint(args),
    )
    _writeCsv(args.out, rows, list(rows[0].keys()) if rows else ["case_id"])
    print(f"逐题关联行数：{len(rows)}；输出：{args.out}")
    unbound = sum(1 for row in rows if row["model_binding"] == "unbound")
    print(f"模型维度：已绑定 {len(rows) - unbound} / 未绑定 {unbound}")
    return EXIT_OK


def _commandPrecheck(args: argparse.Namespace) -> int:
    loaded = _loadCasesOrExit(args.cases)
    if loaded is None:
        return EXIT_UNREADABLE
    cases, readErrors = loaded
    today = _today(args)
    fingerprint = _fingerprint(args)
    report = precheckCases(
        [c for c in cases if isinstance(c, dict)],
        readErrors=readErrors,
        today=today,
        sampleFingerprint=fingerprint,
    )
    rows = gapRowsForCases(
        [c for c in cases if isinstance(c, dict)],
        today=today,
        sampleFingerprint=fingerprint,
    )
    if Path(args.roster).is_file():
        roster, _ = _readJsonl(args.roster)
        rows.extend(gapRowsForRoster([r for r in roster if isinstance(r, dict)]))
    headers = list(rows[0].keys()) if rows else ["case_id", "gap_code"]
    _writeCsv(args.out, rows, headers)

    print(f"题目总数：{report.total}；结构有效：{report.validCount}")
    print(f"按审核状态：{report.byStatus}")
    print(f"业务已批准：{report.approvedCount}（候选 {report.candidateCount} / 驳回 {report.rejectedCount}）")
    print(f"口径争议登记：{len(DISPUTES)} 项（Q1～Q{len(DISPUTES)}）")
    print(f"缺件条数：{len(rows)}；按原因码：{report.byGapCode}")
    print(f"结构缺陷：{len(report.structuralIssues)}")
    for issue in report.structuralIssues[:20]:
        print(f"  [行 {issue['line']}] {issue['code']} {issue['caseId']}: {issue['detail']}")
    print(f"缺件表：{args.out}")

    if not report.structurallyOk:
        print("结论：结构预检不通过（存在结构缺陷）")
        return EXIT_INVALID
    if not report.hasApproved:
        print("结论：结构预检通过；**业务批准为空 ⇒ 正式集合阻塞**（缺件表已出）")
        if not args.allow_unapproved:
            return EXIT_NO_APPROVAL
        print("（--allow-unapproved：仅作候选预检，不构成正式结论）")
    return EXIT_OK


def _commandManifest(args: argparse.Namespace) -> int:
    loaded = _loadCasesOrExit(args.cases)
    if loaded is None:
        return EXIT_UNREADABLE
    cases, readErrors = loaded
    if readErrors:
        print(f"读文件错误 {len(readErrors)} 行：{readErrors[0]}")
        return EXIT_INVALID
    roster: list[Any] = []
    if Path(args.roster).is_file():
        roster, _ = _readJsonl(args.roster)
    sourceFiles: dict[str, Any] = {}
    for key, path in (
        ("cases", args.cases),
        ("roster", args.roster),
        ("plans", args.plans),
    ):
        if Path(path).is_file():
            sourceFiles[key] = {"path": _repoRelative(path), "sha256": fileSha256(path)}
    formalCases = [c for c in cases if isinstance(c, dict)]
    today = _today(args)
    fingerprint = _fingerprint(args)
    batch = buildBatchIdentity(
        batchId=args.batch,
        cases=formalCases,
        modelRefs=tuple(args.model_ref or ()),
        modelVersions=tuple(args.model_version or ()),
        scorerVersion=SCORER_VERSION,
        sampleFingerprint=fingerprint,
        caseFileSha256=str(sourceFiles.get("cases", {}).get("sha256") or ""),
    )
    prerun = buildPrerunSet(formalCases).toDict()
    official = buildOfficialSet(
        formalCases,
        today=today,
        fingerprint=fingerprint,
        batchModelRefs=tuple(args.model_ref or ()),
    ).toDict()
    manifest = buildApprovedManifest(
        formalCases,
        roster=[r for r in roster if isinstance(r, dict)],
        sourceFiles=sourceFiles,
        generatedAt=datetime.now(UTC).isoformat(timespec="seconds"),
        batch=batch,
        prerunSet=prerun,
        officialSet=official,
        today=today,
        sampleFingerprint=fingerprint,
    )
    _writeJson(args.out, manifest)
    print(f"业务已批准题数：{manifest['approvedCount']}")
    print(f"已批准集合哈希：{manifest['approvedSetSha256']}")
    print(f"清单哈希：{manifest['manifestSha256']}")
    print(f"待补候选题数：{manifest['candidatesPending']}")
    print(f"已批准但仍带缺件：{manifest['gapSummary']['approvedWithOpenGaps']}")
    print(f"批次号：{batch['batch_id']}；评分器版本：{batch['scorer_version']}")
    print(f"预跑集：{prerun['count']} 题（official=false）；正式计分集：{official['count']} 题")
    print(f"输出：{args.out}")
    return EXIT_OK


def _commandChecklist(args: argparse.Namespace) -> int:
    loaded = _loadCasesOrExit(args.cases)
    if loaded is None:
        return EXIT_UNREADABLE
    cases, _ = loaded
    rows = buildChecklist([c for c in cases if isinstance(c, dict)])
    _writeCsv(args.out, rows, list(rows[0].keys()) if rows else ["case_id", "mode"])
    print(f"四模式清单行数：{len(rows)}（题数 × 4）；输出：{args.out}")
    return EXIT_OK


def _commandActions(args: argparse.Namespace) -> int:
    """A04.02：动作执行题判定 + 等价只读替代（**不代签**）。"""
    loaded = _loadCasesOrExit(args.cases)
    if loaded is None:
        return EXIT_UNREADABLE
    cases, errors = loaded
    if errors:
        print(f"读文件错误 {len(errors)} 行：{errors[0]}")
        return EXIT_INVALID
    formalCases = [c for c in cases if isinstance(c, dict)]
    rows = actionReplacementRows(formalCases)
    headers = list(rows[0].keys()) if rows else ["case_id", "execution_kind"]
    _writeCsv(args.out, rows, headers)
    byKind: dict[str, int] = {}
    for row in rows:
        byKind[row["execution_kind"]] = byKind.get(row["execution_kind"], 0) + 1
    replacements = [
        replacementRecord(case)
        for case in formalCases
        if classifyCase(case).kind == "action_execution"
    ]
    if args.replacements_out:
        target = Path(args.replacements_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as handle:
            for record in replacements:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"逐题执行形态行数：{len(rows)}；分布：{byKind}")
    print(f"动作执行题：{len(replacements)}（须用等价只读题替换并重新送审）")
    print(f"处置表：{args.out}")
    if args.replacements_out:
        print(f"待送审只读替代题：{args.replacements_out}（{len(replacements)} 条）")
    return EXIT_OK


def row_kind(case: dict[str, Any]) -> str:
    """题目的执行形态（CLI 内部小助手）。"""
    return classifyCase(case).kind


def _commandSets(args: argparse.Namespace) -> int:
    """A04.03：预跑集 / 正式计分集**分开**产出。"""
    loaded = _loadCasesOrExit(args.cases)
    if loaded is None:
        return EXIT_UNREADABLE
    cases, errors = loaded
    if errors:
        print(f"读文件错误 {len(errors)} 行：{errors[0]}")
        return EXIT_INVALID
    formalCases = [c for c in cases if isinstance(c, dict)]
    today = _today(args)
    fingerprint = _fingerprint(args)
    prerun = buildPrerunSet(formalCases)
    official = buildOfficialSet(
        formalCases,
        today=today,
        fingerprint=fingerprint,
        batchModelRefs=tuple(args.model_ref or ()),
    )
    prerunRows = [entry.toDict() for entry in prerun.entries]
    _writeCsv(
        args.prerun_out,
        prerunRows,
        list(prerunRows[0].keys()) if prerunRows else ["case_id"],
    )
    _writeJson(args.official_out, official.toDict())
    print(f"预跑集：{len(prerun.entries)} 题（official=false）；输出：{args.prerun_out}")
    print(f"正式计分集：{len(official.entries)} 题；排除 {len(official.excluded)} 题")
    reasons: dict[str, int] = {}
    for entry in official.excluded:
        reasons[entry.reason] = reasons.get(entry.reason, 0) + 1
    print(f"排除原因分布：{reasons}")
    print(f"正式集输出：{args.official_out}")
    return EXIT_OK


def _commandScore(args: argparse.Namespace) -> int:
    loaded = _loadCasesOrExit(args.cases)
    if loaded is None:
        return EXIT_UNREADABLE
    cases, _ = loaded
    try:
        results, _ = _readJsonl(args.results)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_UNREADABLE
    report = scoreRun(
        [c for c in cases if isinstance(c, dict)],
        [r for r in results if isinstance(r, dict)],
        onlyApproved=not args.allow_unapproved,
    )
    _writeJson(args.out, report.toDict())
    print(f"官方集合：{report.official}；题目数：{report.evaluatedCases}；主记录：{report.mainRecords}")
    print(f"通过 {report.passed} / 失败 {report.failed} / 安全失败 {report.securityFailures} / 缺记录 {report.missing}")
    print(f"正确率：{report.accuracy}；引用准确率：{report.citationAccuracy}")
    print(f"阻塞问题：{len(report.blockingIssues)}；安全问题：{len(report.securityIssues)}")
    print(f"门禁：{'通过' if report.gate else '不通过'}；输出：{args.out}")
    if not report.official:
        print("结论：非正式集合（候选预检）⇒ **不得作为正式评分结论**")
        return EXIT_NO_APPROVAL
    if report.evaluatedCases == 0:
        print("结论：无业务已签核题目（分母为空）⇒ 正式集合阻塞")
        return EXIT_NO_APPROVAL
    return EXIT_OK if report.gate else EXIT_INVALID


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="A04 采购评测题审核与评分器（离线）")
    parser.add_argument("--cases", default=_DEFAULT_CASES, help="题库 jsonl")
    parser.add_argument("--roster", default=_DEFAULT_ROSTER, help="名册 jsonl")
    parser.add_argument("--plans", default=_DEFAULT_PLANS, help="四模式计划 jsonl")
    parser.add_argument(
        "--today", default="", help="签核凭据有效期判定基准日（YYYY-MM-DD；缺省=UTC 当天）"
    )
    parser.add_argument(
        "--sample-fingerprint",
        default="",
        help="当前样本指纹（sha256；缺省=夹具文件内容哈希）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    assoc = sub.add_parser("associate", help="A04.01 逐题关联（含争议标注）")
    assoc.add_argument("--out", required=True)
    assoc.set_defaults(func=_commandAssociate)

    pre = sub.add_parser("precheck", help="A04.02 候选预检 + 缺件表")
    pre.add_argument("--out", required=True)
    pre.add_argument(
        "--allow-unapproved",
        action="store_true",
        help="允许在无业务批准时返回 0（仅候选预检，不构成正式结论）",
    )
    pre.set_defaults(func=_commandPrecheck)

    man = sub.add_parser("manifest", help="A04.04 带哈希的批准题快照")
    man.add_argument("--out", required=True)
    man.add_argument("--batch", default=_DEFAULT_BATCH_ID, help="批次号")
    man.add_argument(
        "--model-ref", action="append", help="本批次使用的模型引用（可重复）"
    )
    man.add_argument(
        "--model-version", action="append", help="本批次使用的模型版本（可重复）"
    )
    man.set_defaults(func=_commandManifest)

    chk = sub.add_parser("checklist", help="A04.03 四模式可校验清单")
    chk.add_argument("--out", required=True)
    chk.set_defaults(func=_commandChecklist)

    act = sub.add_parser("actions", help="A04.02 动作执行题 + 等价只读替代")
    act.add_argument("--out", required=True)
    act.add_argument(
        "--replacements-out",
        default="",
        help="待送审只读替代题 jsonl（仅动作执行题）",
    )
    act.set_defaults(func=_commandActions)

    sets = sub.add_parser("sets", help="A04.03 预跑集 / 正式计分集")
    sets.add_argument("--prerun-out", required=True)
    sets.add_argument("--official-out", required=True)
    sets.add_argument(
        "--model-ref", action="append", help="本批次使用的模型引用（可重复）"
    )
    sets.set_defaults(func=_commandSets)

    sc = sub.add_parser("score", help="A04.03 评分（只评业务已签核题）")
    sc.add_argument("--results", required=True, help="运行结果 jsonl")
    sc.add_argument("--out", required=True)
    sc.add_argument(
        "--allow-unapproved",
        action="store_true",
        help="允许对未签核候选集预跑（结果 official=false，不得作为正式结论）",
    )
    sc.set_defaults(func=_commandScore)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _buildParser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
