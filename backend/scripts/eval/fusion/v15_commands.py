"""V1.5 INT-03 四模式融合评测的**命令实现**（CLI 壳见 ``scripts.eval.run_fusion_v15``）。

拆分的理由：本包命令多（roster / generate / revoke / degrade / diff / score / samples），
单文件超过仓库「≤ 800 行」的约定 ⇒ 命令实现与 CLI 壳分离。

职责边界：

- 本模块**只跑、只记录**，**不代签**、**不裁定**口径争议；
- 模型调用走**生产网关**（``llm/factory.createClient``）并过**受控数据名单闸**
  （``model_gateway/sensitivity``）；
- 文档依据走**生产接缝**（``chat_document_context.buildDocumentContextResult``），
  只替换「向量召回」这一步；
- 业务查询**只读**（``business_db_pool`` 只读守卫 + 库侧只读）。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from scripts.eval.fusion.approval import isBusinessApproved
from scripts.eval.fusion.degradation import (
    buildDegradationCases,
    judgeDegradations,
    reportDigest,
)
from scripts.eval.fusion.roster_check import (
    bindingRows,
    disputeDispositionRows,
    rosterCheckSummary,
    unboundRows,
)
from scripts.eval.fusion.schema import loadCasesFile
from scripts.eval.fusion.scoring import scoreRun
from scripts.eval.fusion.v15_exit import (
    EXIT_FAIL,
    EXIT_NO_APPROVAL,
    EXIT_OK,
)
from scripts.eval.fusion.v15_io import writeCsv, writeJson
from scripts.eval.fusion.v15_samples import V15_SAMPLES

__all__ = [
    "commandRoster",
    "commandSamples",
    "commandDegrade",
    "commandDiff",
    "commandScore",
]

# =============================================================================
# 通用工具
# =============================================================================


def commandRoster(args: argparse.Namespace) -> int:
    """T02：逐题绑定 + 未绑定项清理 + 12 项争议处置。"""
    loaded = loadCasesFile(args.cases)
    cases = [case for case in loaded[0] if isinstance(case, dict)]
    errors = loaded[1]
    rows = bindingRows(
        cases, today=args.today, sampleFingerprint=args.sample_fingerprint or None
    )
    disputes = disputeDispositionRows(cases)
    unbound = unboundRows(rows)
    outDir = Path(args.out_dir)
    writeCsv(
        outDir / "roster-binding.csv",
        [row.toDict() for row in rows],
        list(rows[0].toDict().keys()) if rows else ["case_id"],
    )
    writeCsv(
        outDir / "roster-unbound.csv",
        [row.toDict() for row in unbound],
        list(rows[0].toDict().keys()) if rows else ["case_id"],
    )
    writeCsv(
        outDir / "roster-disputes.csv",
        [row.toDict() for row in disputes],
        list(disputes[0].toDict().keys()) if disputes else ["dispute_code"],
    )
    summary = rosterCheckSummary(rows, disputes)
    summary["readErrors"] = errors
    summary["casesFile"] = args.cases
    writeJson(outDir / "roster-summary.json", summary)

    print(f"题目总数：{summary['total']}；结构有效：{len(rows) - len(errors)}")
    print(
        f"绑定状态：bound {summary['bound']} / partial {summary['partial']} "
        f"/ unbound {summary['unbound']}"
    )
    print(f"未绑定维度分布：{summary['unboundByDimension']}")
    print(f"口径争议登记：{summary['disputeCount']} 项（未裁定 {summary['disputeOpenCount']} 项）")
    print(f"正式可计分题（绑定齐备）：{summary['officialReady']}")
    print(f"输出目录：{outDir}")

    if errors:
        print("结论：题库存在坏行 ⇒ 结构预检不通过")
        return EXIT_FAIL
    approved = sum(1 for case in cases if isBusinessApproved(case))
    if approved == 0:
        print("结论：结构预检通过；**业务批准为空 ⇒ 正式集合阻塞**（缺件与争议已出）")
        return EXIT_NO_APPROVAL
    return EXIT_OK
def commandSamples(args: argparse.Namespace) -> int:
    """导出 V1.5 运行样本（``fusion-case-v1`` 形状的 jsonl）⇒ 供评分器消费。"""
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for sample in V15_SAMPLES:
            handle.write(json.dumps(sample.toCase(), ensure_ascii=False) + "\n")
    print(f"运行样本：{len(V15_SAMPLES)} 题；输出：{target}")
    return EXIT_OK


def commandDegrade(args: argparse.Namespace) -> int:
    """T07：注入三类退化，验证能识别并阻断；原报告不被覆盖。"""
    results = loadCasesFile(args.results)
    rows = [row for row in results[0] if isinstance(row, dict)]
    baselineDigest = reportDigest(rows)
    cases = {sample.sampleId: sample.toCase() for sample in V15_SAMPLES}
    verdicts: list[dict[str, Any]] = []
    for row in rows:
        caseId = str(row.get("case_id") or "")
        case = cases.get(caseId)
        if case is None:
            continue
        degradations = buildDegradationCases(case, row)
        for verdict in judgeDegradations(case, row, degradations):
            verdicts.append({"case_id": caseId, **verdict.toDict()})
    afterDigest = reportDigest(rows)
    headers = [
        "case_id", "kind", "label", "expected_code", "detected", "blocked",
        "issue_codes", "detail", "passed",
    ]
    writeCsv(args.out, verdicts, headers)
    summary = {
        "checked": len(verdicts),
        "passed": len([row for row in verdicts if row["passed"]]),
        "baselineDigest": baselineDigest,
        "baselineUnchanged": baselineDigest == afterDigest,
    }
    writeJson(Path(args.out).with_suffix(".summary.json"), summary)
    print(f"退化判定：{summary['passed']}/{summary['checked']} 通过")
    print(f"原报告未被覆盖：{summary['baselineUnchanged']}（digest {baselineDigest[:16]}…）")
    print(f"输出：{args.out}")
    if not summary["baselineUnchanged"]:
        return EXIT_FAIL
    return EXIT_OK if summary["passed"] == summary["checked"] else EXIT_FAIL
def commandDiff(args: argparse.Namespace) -> int:
    """模式对照（**10 不得改数值**；**01 的变化须能追溯到获准规则**）。

    ⚠️ 本包**不提供**获准规则登记册（规则由 B 线 RULE-01 负责）⇒ 01 模式
    若出现 SQL 差异，一律记 ``UNTRACEABLE``（**不可追溯**），**不判通过**。
    """
    loaded = loadCasesFile(args.runs)
    rows = [row for row in loaded[0] if isinstance(row, dict)]
    bySample: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        bySample.setdefault(str(row.get("sample_id") or ""), {})[
            str(row.get("mode") or "")
        ] = row
    approvedRules = _loadApprovedRules(args.approved_rules)
    out: list[dict[str, Any]] = []
    for sampleId, byMode in sorted(bySample.items()):
        base = byMode.get("00")
        for other in ("10", "01", "11"):
            record = byMode.get(other)
            if base is None or record is None:
                out.append(
                    {
                        "sample_id": sampleId,
                        "comparison": f"{other}_vs_00",
                        "verdict": "NA",
                        "detail": "缺该模式主记录（不得判同/判异）",
                        "values_equal": "",
                        "sql_same": "",
                        "rule_trace": "",
                    }
                )
                continue
            valuesEqual = _valuesOf(base) == _valuesOf(record)
            sqlSame = base.get("sql_digest") == record.get("sql_digest")
            if other == "10":
                verdict = "SAME" if valuesEqual else "DIFF"
                detail = (
                    "数值一致（10 只增强答案，不得改数值）"
                    if valuesEqual
                    else "数值差异（10 模式不得改数值）"
                )
            elif other == "01":
                if sqlSame:
                    verdict = "SAME"
                    detail = "SQL 一致（无获准规则 ⇒ 计划不应改变）"
                elif approvedRules:
                    verdict = "SAME" if approvedRules else "DIFF"
                    detail = "SQL 变化（须核对生效批准规则）"
                else:
                    verdict = "UNTRACEABLE"
                    detail = (
                        "SQL 变化但**无获准规则登记册**可追溯 ⇒ 不可判定，不判通过"
                        "（获准规则由 B 线 RULE-01 提供）"
                    )
            else:
                verdict = "SAME" if (valuesEqual and sqlSame) else "DIFF"
                detail = "与 00 一致" if verdict == "SAME" else "与 00 存在差异"
            out.append(
                {
                    "sample_id": sampleId,
                    "comparison": f"{other}_vs_00",
                    "verdict": verdict,
                    "detail": detail,
                    "values_equal": valuesEqual,
                    "sql_same": sqlSame,
                    "rule_trace": ";".join(approvedRules),
                }
            )
    headers = [
        "sample_id", "comparison", "verdict", "detail", "values_equal",
        "sql_same", "rule_trace",
    ]
    writeCsv(args.out, out, headers)
    verdicts: dict[str, int] = {}
    for row in out:
        verdicts[row["verdict"]] = verdicts.get(row["verdict"], 0) + 1
    print(f"模式对照行数：{len(out)}；判定分布：{verdicts}")
    print(f"输出：{args.out}")
    if verdicts.get("DIFF", 0) or verdicts.get("UNTRACEABLE", 0):
        return EXIT_FAIL
    return EXIT_OK


def _valuesOf(record: dict[str, Any]) -> list[tuple[str, Any]]:
    """主记录里的数值（按指标排序；缺指标即不等）。"""
    values = record.get("values") or []
    pairs = [
        (str(value.get("metric")), value.get("value"))
        for value in values
        if isinstance(value, dict)
    ]
    return sorted(pairs)


def _loadApprovedRules(path: str) -> list[str]:
    """获准规则清单（**可选**；缺省为空 ⇒ 01 的差异不可追溯）。"""
    if not path:
        return []
    target = Path(path)
    if not target.is_file():
        return []
    payload = json.loads(target.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return [str(item) for item in payload]
    return [str(item) for item in (payload.get("rules") or [])]
def commandScore(args: argparse.Namespace) -> int:
    """评分（**只评业务已签核题**；候选集永远评不成通过）。"""
    loaded = loadCasesFile(args.cases)
    cases = [case for case in loaded[0] if isinstance(case, dict)]
    results = loadCasesFile(args.results)
    report = scoreRun(
        cases,
        [row for row in results[0] if isinstance(row, dict)],
        onlyApproved=not args.allow_unapproved,
    )
    writeJson(args.out, report.toDict())
    print(
        f"官方集合：{report.official}；题目数：{report.evaluatedCases}；"
        f"主记录：{report.mainRecords}"
    )
    print(
        f"通过 {report.passed} / 失败 {report.failed} / 安全失败 {report.securityFailures} "
        f"/ 缺记录 {report.missing}"
    )
    print(f"正确率：{report.accuracy}；引用准确率：{report.citationAccuracy}")
    print(f"门禁：{'通过' if report.gate else '不通过'}；输出：{args.out}")
    if not report.official:
        print("结论：非正式集合（候选预检）⇒ **不得作为正式评分结论**")
        return EXIT_NO_APPROVAL
    if report.evaluatedCases == 0:
        print("结论：无业务已签核题目（分母为空）⇒ 正式集合阻塞")
        return EXIT_NO_APPROVAL
    return EXIT_OK if report.gate else EXIT_FAIL



