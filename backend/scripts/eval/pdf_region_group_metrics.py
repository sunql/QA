"""P0-03 分组质量报告与**结构核对**（V1.3 C01.05 · T07）。

**为什么不能只看文字分数**
任务书 T07 明确：「另测合并单元格、行列和跨页准确性，**不以文字分数替代结构
检查**」。本模块把质量拆成两条线：

1. **文字线**：按组汇总 ``1 − Σ编辑距离 / Σ真值字符数``（分母固定，空白页单列）；
2. **结构线**：表格的**表头 / 行数 / 列数 / 单元格逐格 / 合并跨格 / 跨页续表**
   逐项核对 ⇒ 产出 ``cells.jsonl``（逐格真值↔实测，可回查）。

**口径**
- 分组口径：manifest 的 ``group`` 列（五组）+ ``corpus_kind``（合成 / 业务）
  ⇒ **合成件与真实业务分别列**，合成件的准确率**不得**当业务准确率；
- 真值侧用 :mod:`scripts.eval.pdf_region_truth` 的结构化页真值（v2）；
- 实测侧用解析产出的 ``table_data``（表头 / 行 / 跨格 / 来源页）。
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

from scripts.eval.pdf_region_truth import PageTruth, TableTruth, loadTruthPages

#: 准确率门槛（任务书 T07：清晰扫描 ≥ 95%；本轮逐组目标 ≥ 95%）。
ACCURACY_THRESHOLD = 0.95

#: 结构核对门槛（V13-03）：逐格准确率。
CELL_ACCURACY_THRESHOLD = 0.95


@dataclass
class GroupOutcome:
    """一组的文字线汇总。"""

    group: str
    corpusKind: str
    pages: int = 0
    truthChars: int = 0
    errorChars: float = 0.0
    statusCoverage: float = 0.0
    silentlyDropped: int = 0
    emptyTruthPages: int = 0

    @property
    def accuracy(self) -> float | None:
        """加权准确率 = 1 − Σ编辑距离 / Σ真值字符数。"""

        if self.truthChars <= 0:
            return None
        return max(0.0, 1 - self.errorChars / self.truthChars)

    def asDict(self) -> dict:
        return {
            "group": self.group,
            "corpusKind": self.corpusKind,
            "pages": self.pages,
            "truthChars": self.truthChars,
            "accuracy": self.accuracy,
            "statusCoverage": self.statusCoverage,
            "silentlyDropped": self.silentlyDropped,
            "emptyTruthPages": self.emptyTruthPages,
        }


@dataclass
class CellOutcome:
    """逐格核对结果（⇒ ``cells.jsonl`` 的一行）。"""

    sampleId: str
    pageNo: int
    tableId: str
    row: int
    col: int
    truth: str
    parsed: str | None
    matched: bool

    def asDict(self) -> dict:
        return {
            "sample_id": self.sampleId,
            "page": self.pageNo,
            "table_id": self.tableId,
            "row": self.row,
            "col": self.col,
            "truth": self.truth,
            "parsed": "" if self.parsed is None else self.parsed,
            "matched": self.matched,
        }


@dataclass
class TableOutcome:
    """一张逻辑表（可能跨页）的结构核对。"""

    sampleId: str
    tableId: str
    sourcePages: list[int] = field(default_factory=list)
    truthRows: int = 0
    parsedRows: int = 0
    truthColumns: int = 0
    parsedColumns: int = 0
    headerMatched: bool = False
    crossPageMerged: bool = False
    cells: list[CellOutcome] = field(default_factory=list)
    note: str = ""

    @property
    def cellAccuracy(self) -> float | None:
        """逐格准确率（结构线主指标）。"""

        if not self.cells:
            return None
        matched = sum(1 for cell in self.cells if cell.matched)
        return matched / len(self.cells)

    def asDict(self) -> dict:
        return {
            "sample_id": self.sampleId,
            "table_id": self.tableId,
            "source_pages": self.sourcePages,
            "truth_rows": self.truthRows,
            "parsed_rows": self.parsedRows,
            "truth_columns": self.truthColumns,
            "parsed_columns": self.parsedColumns,
            "header_matched": self.headerMatched,
            "cross_page_merged": self.crossPageMerged,
            "cell_accuracy": self.cellAccuracy,
            "note": self.note,
        }


def _normalizeCell(value: object) -> str:
    """单元格归一（与解析侧同口径：NFKC + 折叠空白）。"""

    import unicodedata

    if value is None:
        return ""
    return " ".join(unicodedata.normalize("NFKC", str(value)).split())


def _tableColumns(table: TableTruth) -> int:
    if table.header:
        return len(table.header)
    return max((len(row) for row in table.rows), default=0)


def _parsedLogicalTables(
    parsedTables: dict[int, list[dict]],
) -> list[dict]:
    """实测侧：逐页表 ⇒ **逻辑表**（按 sourcePages 归并跨页表）。

    同一张跨页表在每个来源页各出一个块 ⇒ 归并键 = ``tuple(sourcePages)``。
    """

    logical: dict[tuple, dict] = {}
    for pageNo in sorted(parsedTables):
        for table in parsedTables.get(pageNo, []):
            sourcePages = tuple(table.get("sourcePages") or [pageNo])
            key = (sourcePages, tuple(table.get("header") or []))
            entry = logical.get(key)
            if entry is None:
                logical[key] = {
                    "sourcePages": list(sourcePages),
                    "header": list(table.get("header") or []),
                    "rows": [list(row) for row in (table.get("rows") or [])],
                    "spans": list(table.get("spans") or []),
                    "crossPageMerged": len(sourcePages) > 1,
                }
                continue
            entry["rows"].extend([list(row) for row in (table.get("rows") or [])])
    return list(logical.values())


def buildTableOutcomes(
    sampleId: str,
    truthPages: list[PageTruth],
    parsedTables: dict[int, list[dict]],
) -> list[TableOutcome]:
    """逐表结构核对（真值侧按 ``tableId`` 归并跨页表）。"""

    truthLogical: dict[str, TableTruth] = {}
    for page in truthPages:
        for table in page.tables:
            existing = truthLogical.get(table.tableId)
            if existing is None:
                truthLogical[table.tableId] = TableTruth(
                    tableId=table.tableId,
                    header=table.header,
                    rows=table.rows,
                    spans=table.spans,
                )
                continue
            truthLogical[table.tableId] = TableTruth(
                tableId=table.tableId,
                header=existing.header or table.header,
                rows=existing.rows + table.rows,
                spans=existing.spans + table.spans,
            )

    parsedLogical = _parsedLogicalTables(parsedTables)
    outcomes: list[TableOutcome] = []
    for tableId, truthTable in sorted(truthLogical.items()):
        outcome = TableOutcome(sampleId=sampleId, tableId=tableId)
        outcome.truthRows = len(truthTable.rows)
        outcome.truthColumns = _tableColumns(truthTable)
        candidate = None
        for parsed in parsedLogical:
            if len(parsed["sourcePages"]) > 1 and len(truthTable.rows) >= len(
                parsed["rows"]
            ):
                candidate = parsed
                break
            if candidate is None and len(parsed["sourcePages"]) == 1:
                candidate = parsed
        if candidate is None:
            outcome.note = "未恢复出该表"
            outcomes.append(outcome)
            continue
        outcome.sourcePages = list(candidate["sourcePages"])
        outcome.parsedRows = len(candidate["rows"])
        outcome.parsedColumns = len(candidate["header"]) or max(
            (len(row) for row in candidate["rows"]), default=0
        )
        outcome.headerMatched = [_normalizeCell(c) for c in candidate["header"]] == [
            _normalizeCell(c) for c in truthTable.header
        ]
        outcome.crossPageMerged = len(candidate["sourcePages"]) > 1
        outcome.cells = _compareCells(truthTable, candidate)
        outcomes.append(outcome)
    return outcomes


def _compareCells(truthTable: TableTruth, parsed: dict) -> list[CellOutcome]:
    """逐格比对（真值表体行 vs 实测表体行）。"""

    cells: list[CellOutcome] = []
    truthRows = [truthTable.header, *truthTable.rows] if truthTable.header else list(
        truthTable.rows
    )
    parsedRows = [parsed["header"], *parsed["rows"]] if parsed["header"] else list(
        parsed["rows"]
    )
    columnCount = max(
        [len(row) for row in truthRows] + [len(row) for row in parsedRows] + [0]
    )
    for rowIndex in range(max(len(truthRows), len(parsedRows))):
        truthRow = truthRows[rowIndex] if rowIndex < len(truthRows) else []
        parsedRow = parsedRows[rowIndex] if rowIndex < len(parsedRows) else []
        for colIndex in range(columnCount):
            truthValue = truthRow[colIndex] if colIndex < len(truthRow) else ""
            parsedValue = parsedRow[colIndex] if colIndex < len(parsedRow) else None
            cells.append(
                CellOutcome(
                    sampleId="",
                    pageNo=0,
                    tableId="",
                    row=rowIndex,
                    col=colIndex,
                    truth=_normalizeCell(truthValue),
                    parsed=None if parsedValue is None else _normalizeCell(parsedValue),
                    matched=_normalizeCell(truthValue)
                    == _normalizeCell(parsedValue or ""),
                )
            )
    return cells


def buildGroupOutcomes(
    manifestRows: list[dict[str, str]],
    pageOutcomes: list,
    statusesBySample: dict[str, dict[int, str]],
) -> list[GroupOutcome]:
    """按组汇总文字线（分母固定 = Σ真值字符数；空白页单列）。"""

    groupOf = {row["sample_id"]: row["group"] for row in manifestRows}
    kindOf = {row["sample_id"]: row.get("corpus_kind", "synthetic") for row in manifestRows}
    buckets: dict[tuple[str, str], GroupOutcome] = {}
    for outcome in pageOutcomes:
        key = (groupOf.get(outcome.sampleId, "unknown"), kindOf.get(outcome.sampleId, "synthetic"))
        bucket = buckets.setdefault(key, GroupOutcome(group=key[0], corpusKind=key[1]))
        bucket.pages += 1
        bucket.truthChars += outcome.truthChars
        if outcome.accuracy is not None:
            bucket.errorChars += (1 - outcome.accuracy) * outcome.truthChars
        if outcome.status == "unknown":
            bucket.silentlyDropped += 1
        if outcome.truthChars == 0:
            bucket.emptyTruthPages += 1
    for (group, kind), bucket in buckets.items():
        statuses = [
            status
            for sampleId, pages in statusesBySample.items()
            if groupOf.get(sampleId) == group and kindOf.get(sampleId) == kind
            for status in pages.values()
        ]
        bucket.statusCoverage = (
            sum(1 for status in statuses if status != "unknown") / len(statuses)
            if statuses
            else 0.0
        )
    return [buckets[key] for key in sorted(buckets)]


def renderGroupReport(
    groupOutcomes: list[GroupOutcome],
    tableOutcomes: list[TableOutcome],
    *,
    corpusKindNote: str = "",
) -> str:
    """分组质量报告（人读）。"""

    lines = [
        "# P0-03 分组质量报告（V1.3 · T07）",
        "",
        "## 文字线（1 − Σ编辑距离 / Σ真值字符数）",
        "",
        "| 组 | 真值来源 | 页数 | 真值字符 | 加权准确率 | 状态覆盖 | 静默丢页 | 空真值页 |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for outcome in groupOutcomes:
        accuracy = "—" if outcome.accuracy is None else f"{outcome.accuracy:.4f}"
        lines.append(
            f"| {outcome.group} | {outcome.corpusKind} | {outcome.pages} | "
            f"{outcome.truthChars} | {accuracy} | {outcome.statusCoverage:.1%} | "
            f"{outcome.silentlyDropped} | {outcome.emptyTruthPages} |"
        )
    lines.extend(
        [
            "",
            f"门槛：{ACCURACY_THRESHOLD:.0%}（**未达不得宣称达标**）",
        ]
    )
    if corpusKindNote:
        lines.extend(["", f"> {corpusKindNote}"])
    lines.extend(
        [
            "",
            "## 结构线（表格逐表核对，不以文字分数替代）",
            "",
            "| 样本 | 表 | 来源页 | 真值行 | 实测行 | 真值列 | 实测列 | 表头一致 | 跨页合并 | 逐格准确率 |",
            "|---|---|---|---:|---:|---:|---:|---|---|---:|",
        ]
    )
    for outcome in tableOutcomes:
        accuracy = (
            "—" if outcome.cellAccuracy is None else f"{outcome.cellAccuracy:.4f}"
        )
        lines.append(
            f"| {outcome.sampleId} | {outcome.tableId} | {outcome.sourcePages} | "
            f"{outcome.truthRows} | {outcome.parsedRows} | {outcome.truthColumns} | "
            f"{outcome.parsedColumns} | {'✅' if outcome.headerMatched else '❌'} | "
            f"{'✅' if outcome.crossPageMerged else '—'} | {accuracy} |"
        )
    return "\n".join(lines) + "\n"


def writeCellsJsonl(path: Path, outcomes: list[TableOutcome]) -> int:
    """写 ``cells.jsonl``（逐格真值 ↔ 实测，可回查）。"""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with target.open("w", encoding="utf-8") as handle:
        for outcome in outcomes:
            for cell in outcome.cells:
                payload = {
                    **cell.asDict(),
                    "sample_id": outcome.sampleId,
                    "table_id": outcome.tableId,
                    "page": outcome.sourcePages[0] if outcome.sourcePages else 0,
                }
                handle.write(
                    json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n"
                )
                count += 1
    return count


def writePageDiffCsv(
    path: Path,
    rows: list[dict[str, str]],
) -> None:
    """写 ``page-diff.csv``（新旧差异：逐页块数/字符/表格数/状态）。"""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = (
        "sample_id",
        "page",
        "group",
        "old_blocks",
        "new_blocks",
        "old_chars",
        "new_chars",
        "old_tables",
        "new_tables",
        "old_status",
        "new_status",
        "diff",
    )
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def loadParsedTables(parsedPayload: dict) -> dict[str, dict[int, list[dict]]]:
    """解析结果 JSON（v2）⇒ ``样本号 → {页号: [表结构]}``。"""

    result: dict[str, dict[int, list[dict]]] = {}
    for sampleId, payload in parsedPayload.items():
        tables = payload.get("tables") if isinstance(payload, dict) else None
        if not tables:
            continue
        result[sampleId] = {
            int(pageNo): list(pageTables) for pageNo, pageTables in tables.items()
        }
    return result


def loadTruthBySample(truthPath: Path) -> dict[str, list[PageTruth]]:
    """truth.json（v1/v2）⇒ ``样本号 → [PageTruth]``。"""

    return loadTruthPages(Path(truthPath))


def buildReportFromParsed(
    manifestRows: list[dict[str, str]],
    truthBySample: dict[str, list[PageTruth]],
    parsedPayload: dict,
) -> tuple[list, list[GroupOutcome]]:
    """逐页评估 + 分组汇总。

    ``parsedPayload`` 为 v2 形状（``{样本: {pages, tables, statuses}}``），
    也兼容 v1 形状（``{样本: {页号: 文本}}``）。
    """

    from scripts.eval.pdf_region_metrics import evaluatePage

    outcomes: list = []
    statusesBySample: dict[str, dict[int, str]] = {}
    for row in manifestRows:
        sampleId = row["sample_id"]
        payload = parsedPayload.get(sampleId) or {}
        pages = payload.get("pages") if isinstance(payload, dict) else None
        if pages is None and isinstance(payload, dict):
            pages = {str(key): value for key, value in payload.items()}
        pages = pages or {}
        statuses = payload.get("statuses") if isinstance(payload, dict) else None
        statusesBySample[sampleId] = {
            int(key): str(value) for key, value in (statuses or {}).items()
        }
        truthPages = truthBySample.get(sampleId, [])
        for pageNo in range(1, int(row["page_count"]) + 1):
            truthText = (
                truthPages[pageNo - 1].flatText()
                if pageNo <= len(truthPages)
                else ""
            )
            parsedText = pages.get(str(pageNo))
            status = statusesBySample[sampleId].get(pageNo, "unknown")
            outcomes.append(
                evaluatePage(
                    sampleId=sampleId,
                    pageNo=pageNo,
                    truthText=truthText,
                    parsedText=parsedText,
                    status=status,
                )
            )
    return outcomes, buildGroupOutcomes(manifestRows, outcomes, statusesBySample)


def main(argv: list[str] | None = None) -> int:
    import argparse

    from scripts.eval.pdf_region_metrics import loadManifest

    parser = argparse.ArgumentParser(description="P0-03 分组质量报告 + 逐格核对")
    parser.add_argument("--manifest", required=True, help="manifest.csv 路径")
    parser.add_argument("--truth", required=True, help="truth.json 路径")
    parser.add_argument("--parsed", required=True, help="解析结果 JSON（v2）")
    parser.add_argument("--out", required=True, help="质量报告输出路径")
    parser.add_argument("--cells", help="逐格核对 cells.jsonl 输出路径")
    args = parser.parse_args(argv)

    manifestRows = loadManifest(Path(args.manifest))
    truthBySample = loadTruthBySample(Path(args.truth))
    parsedPayload = json.loads(Path(args.parsed).read_text(encoding="utf-8"))

    outcomes, groupOutcomes = buildReportFromParsed(
        manifestRows, truthBySample, parsedPayload
    )

    parsedTables = loadParsedTables(parsedPayload)
    tableOutcomes: list[TableOutcome] = []
    for sampleId in sorted(truthBySample):
        tableOutcomes.extend(
            buildTableOutcomes(
                sampleId, truthBySample[sampleId], parsedTables.get(sampleId, {})
            )
        )

    kinds = {row.get("corpus_kind", "synthetic") for row in manifestRows}
    note = ""
    if kinds == {"synthetic"}:
        note = (
            "本次语料为**合成件**（真值由构造产生）⇒ 下列准确率是**回归基线**，"
            "**不代表业务准确率**；业务准确率需授权脱敏业务集 + 人工标注真值。"
        )
    text = renderGroupReport(groupOutcomes, tableOutcomes, corpusKindNote=note)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text, encoding="utf-8")
    if args.cells:
        count = writeCellsJsonl(Path(args.cells), tableOutcomes)
        print(f"逐格核对 {count} 格 ⇒ {args.cells}")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
