"""INT-06 · 语义识别率度量 CLI（R19.T03 / INT-06.C06）。

输入：A5 / 业务负责人提供的**确认语义集** CSV（一行一题）：

    questionId,confirmedIntent,independentTruth,approvedBy,approvalStatus[,candidateIntent]

- ``questionId``：唯一题号，独立编号（**不得**以 ``O-`` 开头——那是 R17 的 O 清单）；
- ``confirmedIntent``：确认意图 / 语义类别（系统识别并经确认的类别；留空 = 未识别）；
- ``independentTruth``：独立真值（必填，须为已知语义类别）；
- ``approvedBy``：批准人（``approved`` 行必填）；
- ``approvalStatus``：``approved`` / ``pending`` / ``rejected`` / ``candidate``；
- ``candidateIntent``（可选）：候选意图；只有候选意图、无确认意图的题**不进分母**。

输出：``semantic-accuracy.csv``（``--emit-csv``）：

- 汇总行（``recordType=summary``）：分母、识别题数、正确数、错误数、识别率、
  与 95% 目标差距（百分点）、结论（``pass`` / ``fail`` / ``unknown``）；
- 错误题清单（``recordType=error``）：``mismatch``（识别错误）或 ``unrecognized``（未识别）；
- 排除题（``recordType=excluded``）：``unapproved`` 或 ``candidate_only``（不进分母）。

规则（C02/C03）：

- 分母只计 ``approvalStatus=approved``、有批准人、有独立真值的**唯一题**；
- 空集、未批准或只有候选意图 ⇒ 分母 ``unknown`` 原样记录，**不得**算 0 或算通过；
- 缺必需列 / 缺必填字段 / 重复题号 / 未知类别 / 未知批准状态 ⇒ 整张表拒收（退出码 2），
  不静默跳过。

退出码：``0`` 达标（≥95%）；``1`` 未达标；``2`` 输入/配置错误；``3`` 分母 ``unknown``（待验）。

⚠️ 确认语义集未提供时不得伪造输入；本脚本不生成语义集、不调用语义识别服务。
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any

from app.domain.enums import IntentType

TARGET_ACCURACY_PERCENT = 95.0
TARGET_ACCURACY_RATIO = TARGET_ACCURACY_PERCENT / 100.0

REQUIRED_COLUMNS: tuple[str, ...] = (
    "questionId",
    "confirmedIntent",
    "independentTruth",
    "approvedBy",
    "approvalStatus",
)
CATEGORY_COLUMNS: tuple[str, ...] = (
    "confirmedIntent",
    "candidateIntent",
    "independentTruth",
)
APPROVAL_STATUSES = frozenset({"approved", "pending", "rejected", "candidate"})
KNOWN_CATEGORIES = frozenset(item.value for item in IntentType)
R17_NAMESPACE_PREFIX = "O-"

OUTPUT_FIELDS: tuple[str, ...] = (
    "recordType",
    "metric",
    "value",
    "unit",
    "questionId",
    "confirmedIntent",
    "independentTruth",
    "reason",
    "note",
)

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_CONFIG = 2
EXIT_UNKNOWN = 3


class SemanticSetError(ValueError):
    """语义集输入/配置错误（退出码 2）；带行号与原因，不回显整张表。"""


def _rowError(lineNo: int, reason: str) -> SemanticSetError:
    return SemanticSetError(f"语义集第 {lineNo} 行：{reason}")


def _normalizeRow(raw: dict[str | None, Any]) -> dict[str, str]:
    return {
        key.strip(): (value or "").strip()
        for key, value in raw.items()
        if key is not None
    }


def _validateRow(row: dict[str, str], lineNo: int, seen: set[str]) -> None:
    questionId = row.get("questionId", "")
    if not questionId:
        raise _rowError(lineNo, "缺字段 questionId")
    if questionId in seen:
        raise _rowError(lineNo, f"重复题号 {questionId}")
    if questionId.upper().startswith(R17_NAMESPACE_PREFIX):
        raise _rowError(
            lineNo,
            f"题号 {questionId} 与 R17 的 O 清单冲突"
            f"（不得以 {R17_NAMESPACE_PREFIX} 开头）",
        )
    status = row.get("approvalStatus", "")
    if not status:
        raise _rowError(lineNo, "缺字段 approvalStatus")
    if status not in APPROVAL_STATUSES:
        raise _rowError(
            lineNo,
            f"未知 approvalStatus：{status}"
            f"（允许：{'/'.join(sorted(APPROVAL_STATUSES))}）",
        )
    if not row.get("independentTruth", ""):
        raise _rowError(lineNo, f"题号 {questionId} 缺字段 independentTruth")
    for field in CATEGORY_COLUMNS:
        value = row.get(field, "")
        if value and value not in KNOWN_CATEGORIES:
            raise _rowError(
                lineNo,
                f"未知类别（{field}={value}）；"
                f"允许：{'/'.join(sorted(KNOWN_CATEGORIES))}",
            )
    if status == "approved" and not row.get("approvedBy", ""):
        raise _rowError(lineNo, f"题号 {questionId} 状态 approved 但缺字段 approvedBy")
    seen.add(questionId)


def loadSemanticSet(path: Path) -> list[dict[str, str]]:
    """读取并校验确认语义集 CSV；任一行不合规 ⇒ 整体拒收（不静默跳过）。"""
    if not path.is_file():
        raise SemanticSetError(f"语义集文件不存在：{path}")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise SemanticSetError("语义集为空文件（缺表头）")
        header = {name.strip() for name in reader.fieldnames if name}
        missing = [column for column in REQUIRED_COLUMNS if column not in header]
        if missing:
            raise SemanticSetError(f"语义集缺必需列：{', '.join(missing)}")
        rows: list[dict[str, str]] = []
        seen: set[str] = set()
        for lineNo, raw in enumerate(reader, start=2):
            row = _normalizeRow(raw)
            _validateRow(row, lineNo, seen)
            rows.append(row)
    return rows


def _classifyRow(row: dict[str, str]) -> tuple[str, str]:
    """返回 (归类, 原因)：eligible / excluded。"""
    confirmed = row.get("confirmedIntent", "")
    candidate = row.get("candidateIntent", "")
    status = row.get("approvalStatus", "")
    if not confirmed and candidate:
        return "excluded", "candidate_only"
    if status == "candidate":
        return "excluded", "candidate_only"
    if status != "approved":
        return "excluded", "unapproved"
    return "eligible", ""


def _buildErrors(eligible: list[dict[str, str]]) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    for row in eligible:
        confirmed = row.get("confirmedIntent", "")
        truth = row.get("independentTruth", "")
        if confirmed == truth:
            continue
        errors.append(
            {
                "questionId": row["questionId"],
                "confirmedIntent": confirmed,
                "independentTruth": truth,
                "reason": "mismatch" if confirmed else "unrecognized",
            }
        )
    return errors


def evaluateSemanticSet(rows: list[dict[str, str]]) -> dict[str, Any]:
    """计算分母 / 识别题数 / 错误题清单 / 识别率 / 与 95% 差距（纯函数，返回新对象）。"""
    eligible: list[dict[str, str]] = []
    excluded: list[dict[str, str]] = []
    for row in rows:
        kind, reason = _classifyRow(row)
        if kind == "eligible":
            eligible.append(row)
        else:
            excluded.append(
                {
                    "questionId": row["questionId"],
                    "reason": reason,
                    "approvalStatus": row.get("approvalStatus", ""),
                }
            )
    if not eligible:
        return {
            "denominator": None,
            "recognized": None,
            "correct": None,
            "errorCount": None,
            "accuracy": None,
            "accuracyPercent": None,
            "gapTo95pp": None,
            "result": "unknown",
            "errors": [],
            "excluded": excluded,
        }
    errors = _buildErrors(eligible)
    denominator = len(eligible)
    recognized = sum(1 for row in eligible if row.get("confirmedIntent", ""))
    correct = denominator - len(errors)
    accuracy = correct / denominator
    accuracyPercent = round(accuracy * 100.0, 2)
    gapTo95pp = round(TARGET_ACCURACY_PERCENT - accuracyPercent, 2)
    result = "pass" if accuracy >= TARGET_ACCURACY_RATIO else "fail"
    return {
        "denominator": denominator,
        "recognized": recognized,
        "correct": correct,
        "errorCount": len(errors),
        "accuracy": accuracy,
        "accuracyPercent": accuracyPercent,
        "gapTo95pp": gapTo95pp,
        "result": result,
        "errors": errors,
        "excluded": excluded,
    }


def _summaryRecord(metric: str, value: str, unit: str, note: str) -> dict[str, str]:
    return {
        "recordType": "summary",
        "metric": metric,
        "value": value,
        "unit": unit,
        "note": note,
    }


def _summaryRecords(report: dict[str, Any]) -> list[dict[str, str]]:
    unknown = report["denominator"] is None

    def present(value: Any) -> str:
        return "unknown" if value is None else str(value)

    accuracy = (
        "unknown"
        if unknown
        else f"{report['accuracy']:.4f}"
    )
    percent = (
        "unknown"
        if unknown
        else f"{report['accuracyPercent']:.2f}%"
    )
    gap = "unknown" if unknown else f"{report['gapTo95pp']:.2f}"
    formulaNote = (
        "代入：accuracy = correct / denominator"
        if unknown
        else f"代入：{report['correct']} / {report['denominator']} = {accuracy}"
    )
    return [
        _summaryRecord(
            "denominator",
            present(report["denominator"]),
            "questions",
            "只计 approved、有批准人、有独立真值的唯一题；空集/未批准/仅候选意图不进分母",
        ),
        _summaryRecord("recognized", present(report["recognized"]), "questions", "分母中确认意图非空的题数"),
        _summaryRecord("correct", present(report["correct"]), "questions", "确认意图 == 独立真值"),
        _summaryRecord("errorCount", present(report["errorCount"]), "questions", "错误题清单条数"),
        _summaryRecord("accuracy", accuracy, "ratio", formulaNote),
        _summaryRecord("accuracyPercent", percent, "percent", formulaNote),
        _summaryRecord("targetPercent", f"{TARGET_ACCURACY_PERCENT:.2f}%", "percent", "目标 ≥95%"),
        _summaryRecord("gapTo95pp", gap, "pp", "95.00% − accuracyPercent（正=未达标，负=超出）"),
        _summaryRecord("result", report["result"], "verdict", "pass/fail/unknown；unknown 不得算通过"),
    ]


def _detailRecords(report: dict[str, Any]) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    for error in report["errors"]:
        records.append(
            {
                "recordType": "error",
                "questionId": error["questionId"],
                "confirmedIntent": error["confirmedIntent"],
                "independentTruth": error["independentTruth"],
                "reason": error["reason"],
                "note": "识别错误" if error["reason"] == "mismatch" else "未识别",
            }
        )
    for excluded in report["excluded"]:
        records.append(
            {
                "recordType": "excluded",
                "questionId": excluded["questionId"],
                "reason": excluded["reason"],
                "note": (
                    "只有候选意图，不进分母"
                    if excluded["reason"] == "candidate_only"
                    else f"approvalStatus={excluded['approvalStatus']}，未批准不进分母"
                ),
            }
        )
    return records


def writeAccuracyCsv(path: Path, report: dict[str, Any]) -> None:
    records = _summaryRecords(report) + _detailRecords(report)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS, lineterminator="\n")
        writer.writeheader()
        for record in records:
            writer.writerow({key: record.get(key, "") for key in OUTPUT_FIELDS})


def _printSummary(report: dict[str, Any]) -> None:
    def present(value: Any) -> str:
        return "unknown" if value is None else str(value)

    percent = (
        "unknown"
        if report["accuracyPercent"] is None
        else f"{report['accuracyPercent']:.2f}%"
    )
    gap = "unknown" if report["gapTo95pp"] is None else f"{report['gapTo95pp']:.2f}pp"
    print(
        f"分母={present(report['denominator'])}；识别题数={present(report['recognized'])}；"
        f"错误题数={present(report['errorCount'])}；识别率={percent}；"
        f"与95%差距={gap}；结论={report['result']}"
    )


def _exitCode(report: dict[str, Any]) -> int:
    if report["result"] == "unknown":
        return EXIT_UNKNOWN
    return EXIT_OK if report["result"] == "pass" else EXIT_FAIL


def _buildParser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        description="INT-06 语义识别率度量（确认语义集 → 分母/错误题/识别率/95% 差距）",
        epilog=(
            "退出码：0 达标（≥95%）；1 未达标；2 输入/配置错误；"
            "3 分母 unknown（空集/未批准/仅候选意图，不得算通过）。"
            "输入列：questionId,confirmedIntent,independentTruth,approvedBy,"
            "approvalStatus[,candidateIntent]。"
        ),
    )


def main(argv: list[str] | None = None) -> int:
    parser = _buildParser()
    parser.add_argument(
        "--semantic-set",
        default="",
        help="确认语义集 CSV 路径（A5 / 业务负责人提供；本脚本不生成）",
    )
    parser.add_argument(
        "--emit-csv",
        default="",
        help="semantic-accuracy.csv 输出路径",
    )
    args = parser.parse_args(argv)
    if not args.semantic_set:
        print(
            "缺少 --semantic-set：请提供确认语义集 CSV（A5 / 业务负责人）",
            file=sys.stderr,
        )
        return EXIT_CONFIG
    try:
        rows = loadSemanticSet(Path(args.semantic_set))
    except (SemanticSetError, OSError, csv.Error) as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return EXIT_CONFIG
    report = evaluateSemanticSet(rows)
    if args.emit_csv:
        path = Path(args.emit_csv)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            writeAccuracyCsv(path, report)
        except OSError as exc:
            print(f"写出失败：{exc}", file=sys.stderr)
            return EXIT_CONFIG
        print(f"语义识别率记录表已写出：{path}")
    _printSummary(report)
    return _exitCode(report)


if __name__ == "__main__":
    raise SystemExit(main())
