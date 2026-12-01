"""逐版式关联提取辅助（批 2b-iii-b Task 3）。

拆自 ``workbook_association``（保持单文件 ≤800 行治理上限）。本模块只做
纯函数：表头别名、步骤行带、检验项、辅助证据、绘图候选与问题代码。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from app.services.workbook_association_specs import (
    _PAGE_PATTERN,
    _STEP_NUMBER_PATTERN,
    _WARNING_PREFIXES,
    ISSUE_DUPLICATE_PAGE,
    ISSUE_MISSING_FIELD,
    ISSUE_OPEN,
    ISSUE_PARAM_CONFLICT,
    ISSUE_POSSIBLE_MISSING_PAGE,
    MAX_AUXILIARY_TEXT_CHARS,
    METADATA_LOOKAHEAD_COLS,
    REVIEW_CANDIDATE,
    VERTICAL_LOOKAHEAD_ROWS,
    GraphicRef,
    SheetGrid,
    _cell_range_text,
    _collapse,
    _get,
    _normalize,
    _parse_cell_range,
    _row_normalized,
)

# ---------------------------------------------------------------------------
# 表头别名 / 元数据
# ---------------------------------------------------------------------------


def _alias_columns(
    grid: SheetGrid, rowNos: Sequence[int], aliases: Sequence[str]
) -> dict[str, int]:
    result: dict[str, int] = {}
    for alias in aliases:
        target = _normalize(alias)
        for rowNo in rowNos:
            for col in grid.column_range:
                if _normalize(grid.raw_cell(rowNo, col)) == target:
                    result[alias] = col
                    break
            if alias in result:
                break
    for alias in aliases:
        if alias in result:
            continue
        target = _normalize(alias)
        for rowNo in rowNos:
            for col in grid.column_range:
                cellText = _normalize(grid.raw_cell(rowNo, col))
                if target and target in cellText:
                    result[alias] = col
                    break
            if alias in result:
                break
    return result


def _metadata_value(grid: SheetGrid, labels: Sequence[str]) -> str | None:
    for label in labels:
        target = _normalize(label)
        for rowNo, col, value in grid.iter_cells():
            if _normalize(value) != target:
                continue
            for offset in range(1, METADATA_LOOKAHEAD_COLS + 1):
                candidate = grid.raw_cell(rowNo, col + offset).strip()
                if candidate and _normalize(candidate) != target:
                    return candidate
    return None


def _process_name(grid: SheetGrid) -> str:
    return (
        _metadata_value(grid, ["工序名称"])
        or _metadata_value(grid, ["工序号", "工序编号"])
        or grid.sheet_name
    )


# ---------------------------------------------------------------------------
# 步骤行带
# ---------------------------------------------------------------------------


def _step_anchor_col(
    grid: SheetGrid, headerRow: int, rule: Mapping, columnMap: Mapping
) -> int | None:
    anchorAlias = str(rule.get("stepAnchorColumn") or "")
    if not anchorAlias:
        aliases = columnMap["fields"].get("stepText") or []
        anchorAlias = str(aliases[0]) if aliases else ""
    if not anchorAlias:
        return None
    return _alias_columns(grid, [headerRow, headerRow + 1], [anchorAlias]).get(
        anchorAlias
    )


def _step_starts(
    grid: SheetGrid,
    anchorCol: int,
    rule: Mapping,
    headerRow: int,
    figurePattern: str,
) -> list[int]:
    pattern = rule.get("stepNumberPattern")
    if rule.get("stepStartRequiresFigure"):
        pattern = figurePattern
    compiled = re.compile(str(pattern)) if pattern else None
    starts: list[int] = []
    for rowNo in range(headerRow + 1, grid.max_row + 1):
        raw = grid.raw_cell(rowNo, anchorCol).strip()
        if not raw:
            continue
        if compiled is not None and not compiled.search(raw):
            continue
        starts.append(rowNo)
    return starts


def _step_band_range(
    grid: SheetGrid,
    startRow: int,
    anchorCol: int,
    nextStartRow: int | None,
    sectionHeaderRow: int | None,
) -> tuple[int, int]:
    merged = grid.merged_starting_at(startRow, anchorCol)
    if merged is not None:
        endRow = merged[2]
    elif nextStartRow is not None:
        endRow = nextStartRow - 1
    else:
        endRow = startRow
    endRow = min(endRow, grid.max_row)
    if nextStartRow is not None and endRow >= nextStartRow:
        endRow = nextStartRow - 1
    if sectionHeaderRow is not None and endRow >= sectionHeaderRow:
        endRow = sectionHeaderRow - 1
    return startRow, max(startRow, endRow)


def _first_value_in_band(
    grid: SheetGrid,
    aliases: Sequence[str],
    aliasCols: Mapping[str, int],
    startRow: int,
    endRow: int,
    *,
    excludeAliases: bool = True,
) -> str:
    for alias in aliases:
        col = aliasCols.get(alias)
        if col is None:
            continue
        for rowNo in range(startRow, endRow + 1):
            value = grid.raw_cell(rowNo, col).strip()
            if not value:
                continue
            if excludeAliases and _normalize(value) == _normalize(alias):
                continue
            return value
    return ""


def _vertical_value(
    grid: SheetGrid,
    alias: str,
    startRow: int,
    endRow: int,
) -> str | None:
    target = _normalize(alias)
    rows = range(startRow, endRow + 1)
    for rowNo, col, value in grid.iter_cells():
        if rowNo not in rows or _normalize(value) != target:
            continue
        for offset in range(1, VERTICAL_LOOKAHEAD_ROWS + 1):
            candidate = grid.raw_cell(rowNo + offset, col).strip()
            if candidate and _normalize(candidate) != target:
                return candidate
    return None


def _field_value(
    grid: SheetGrid,
    aliases: Sequence[str],
    aliasCols: Mapping[str, int],
    startRow: int,
    endRow: int,
) -> str:
    for alias in aliases:
        vertical = _vertical_value(grid, alias, startRow, endRow)
        if vertical:
            return vertical
    return _first_value_in_band(grid, aliases, aliasCols, startRow, endRow)


def _warning_in_band(grid: SheetGrid, startRow: int, endRow: int) -> str:
    for rowNo in range(startRow, endRow + 1):
        for col in grid.column_range:
            value = grid.cell(rowNo, col).strip()
            if value and _normalize(value).startswith(_WARNING_PREFIXES):
                return value
    return ""


def _strip_step_number(text: str) -> str:
    stripped = re.sub(_STEP_NUMBER_PATTERN, "", text, count=1)
    return _collapse(stripped)


def _figure_numbers(text: str, pattern: str) -> list[str]:
    if not text:
        return []
    return [_normalize(match) for match in re.findall(pattern, text)]


# ---------------------------------------------------------------------------
# 检验项
# ---------------------------------------------------------------------------


def _inspection_alias_columns(
    grid: SheetGrid, headerRow: int, columnMap: Mapping
) -> dict[str, int]:
    allAliases: list[str] = []
    for aliases in columnMap["inspectionFields"].values():
        allAliases.extend(aliases)
    return _alias_columns(grid, [headerRow, headerRow + 1], allAliases)


def _inspection_alias_hits(
    grid: SheetGrid, rowNo: int, columnMap: Mapping
) -> int:
    aliases: list[str] = []
    for names in columnMap["inspectionFields"].values():
        aliases.extend(names)
    rowText = _row_normalized(grid, rowNo)
    return sum(1 for alias in aliases if _normalize(alias) in rowText)


def _inspection_section_header(
    grid: SheetGrid, startRow: int, columnMap: Mapping
) -> int | None:
    aliasCount = sum(
        len(names) for names in columnMap["inspectionFields"].values()
    )
    threshold = min(2, aliasCount)
    for rowNo in range(startRow, grid.max_row + 1):
        if _inspection_alias_hits(grid, rowNo, columnMap) >= threshold:
            return rowNo
    return None


def _inspection_value(
    grid: SheetGrid, alias: str, aliasCols: Mapping[str, int], rowNo: int
) -> str:
    col = aliasCols.get(alias)
    if col is None:
        return ""
    value = grid.cell(rowNo, col).strip()
    if _normalize(value) == _normalize(alias):
        return ""
    return value


def _inspection_item(
    grid: SheetGrid,
    rowNo: int,
    aliasCols: Mapping[str, int],
    columnMap: Mapping,
    parentStepIndex: int | None,
) -> dict:
    fields = columnMap["inspectionFields"]

    def first(keys: Sequence[str]) -> str:
        for key in keys:
            for alias in fields.get(key) or []:
                value = _inspection_value(grid, alias, aliasCols, rowNo)
                if value:
                    return value
        return ""

    itemName = first(["item"])
    return {
        "item_name": itemName,
        "characteristic_symbol": first(["characteristic"]),
        "method": first(["method"]),
        "sample_size": first(["sampleSize"]),
        "frequency": first(["frequency"]),
        "responsible_role": first(["responsibleRole"]),
        "reaction_plan": first(["reactionPlan"]),
        "record_requirement": first(["recordRequirement"]),
        "parent_step_index": parentStepIndex,
        "source": _source_ref(grid, rowNo, rowNo),
    }


def _row_has_inspection_data(
    grid: SheetGrid, rowNo: int, aliasCols: Mapping[str, int]
) -> bool:
    return any(
        grid.cell(rowNo, col).strip() for col in aliasCols.values()
    )


def _is_merged_continuation(grid: SheetGrid, rowNo: int, col: int) -> bool:
    """单元格在纵向合并区内但非左上角 ⇒ 同一条目的续行（不是缺字段）。"""
    merged = grid.merged_at(rowNo, col)
    return merged is not None and not (merged[0] == rowNo and merged[1] == col)


def _missing_field_issue(
    grid: SheetGrid, rowNo: int, fieldName: str
) -> dict:
    return {
        "issue_code": ISSUE_MISSING_FIELD,
        "detail": {
            "field": fieldName,
            "sheet": grid.sheet_name,
            "row": rowNo,
        },
        "block_ref": _source_ref(grid, rowNo, rowNo),
        "review_status": ISSUE_OPEN,
    }


def _source_ref(
    grid: SheetGrid, startRow: int, endRow: int, *, stepNumber: str = "",
    figureNos: Sequence[str] = (),
) -> dict:
    return {
        "sheet": grid.sheet_name,
        "row_start": startRow,
        "row_end": endRow,
        "step_number": stepNumber,
        "figure_nos": list(figureNos),
    }


# ---------------------------------------------------------------------------
# 辅助证据（变更履历 / 包装版本）
# ---------------------------------------------------------------------------


def _auxiliary_entry(
    grid: SheetGrid, kind: str, startRow: int, endRow: int
) -> dict:
    text = " | ".join(
        value
        for rowNo in range(startRow, endRow + 1)
        for value in (grid._values_for_row(rowNo) or ())
        if value
    )
    return {
        "kind": kind,
        "sheet": grid.sheet_name,
        "row_start": startRow,
        "row_end": endRow,
        "cell_range": _cell_range_text(
            startRow, grid.left_col, endRow, grid.left_col + grid.width - 1
        ),
        "text": text[:MAX_AUXILIARY_TEXT_CHARS],
    }


def _auxiliary_kind(grid: SheetGrid, columnMap: Mapping) -> str | None:
    for item in columnMap.get("auxiliarySheetPatterns") or []:
        pattern = item.get("pattern") if isinstance(item, Mapping) else item
        kind = item.get("kind") if isinstance(item, Mapping) else "auxiliary"
        if pattern and re.search(str(pattern), grid.sheet_name):
            return str(kind)
    return None


def _in_sheet_change_history_start(
    grid: SheetGrid, headerRow: int, columnMap: Mapping
) -> int | None:
    labels = columnMap.get("changeHistoryHeaderLabels") or []
    if not labels:
        return None
    for rowNo in range(headerRow + 1, grid.max_row + 1):
        for col in grid.column_range:
            if _normalize(grid.raw_cell(rowNo, col)) in {
                _normalize(label) for label in labels
            }:
                return rowNo
    return None


# ---------------------------------------------------------------------------
# 绘图证据
# ---------------------------------------------------------------------------


def _graphic_refs(graphics: Sequence[object]) -> list[GraphicRef]:
    refs: list[GraphicRef] = []
    for index, graphic in enumerate(graphics or ()):
        sheetName = str(
            _get(graphic, "sheet_name", "sheetName", default="") or ""
        )
        cellRange = str(
            _get(graphic, "cell_range", "cellRange", default="") or ""
        )
        objectId = _get(graphic, "object_id", "objectId")
        extracted = _get(graphic, "extracted_text", "extractedText")
        if extracted is None:
            fragments = _get(graphic, "text_fragments", "textFragments") or ()
            extracted = "\n".join(str(part) for part in fragments if part)
        parsed = _parse_cell_range(cellRange) if cellRange else None
        rows = (parsed[0], parsed[2]) if parsed else None
        cols = (parsed[1], parsed[3]) if parsed else None
        refs.append(
            GraphicRef(
                index=index,
                sheet_name=sheetName,
                cell_range=cellRange,
                object_id=str(objectId) if objectId is not None else None,
                extracted_text=str(extracted or ""),
                media_key=_get(graphic, "media_key", "mediaKey"),
                media_sha256=_get(
                    graphic, "media_sha256", "mediaSha256", default=None
                ),
                rows=rows,
                cols=cols,
                figure_nos=tuple(),
            )
        )
    return refs


def _with_figure_numbers(ref: GraphicRef, pattern: str) -> GraphicRef:
    return GraphicRef(
        **{**ref.__dict__, "figure_nos": tuple(_figure_numbers(ref.extracted_text, pattern))}
    )


def _graphic_overlaps_rows(
    graphic: GraphicRef, startRow: int, endRow: int
) -> bool:
    if graphic.rows is None:
        return False
    return graphic.rows[0] <= endRow and graphic.rows[1] >= startRow


def _graphic_relation(
    stepIndex: int | None,
    graphic: GraphicRef,
    *,
    figureNo: str | None,
    role: str,
    matchBasis: str,
    stepBlockRef: dict | None,
) -> dict:
    return {
        "step_index": stepIndex,
        "figure_no": figureNo,
        "graphic_index": graphic.index,
        "graphic_ref": {
            "sheet_name": graphic.sheet_name,
            "cell_range": graphic.cell_range,
            "object_id": graphic.object_id,
            "media_key": graphic.media_key,
            "media_sha256": graphic.media_sha256,
        },
        "role": role,
        "match_basis": matchBasis,
        "review_status": REVIEW_CANDIDATE,
        "step_block_ref": stepBlockRef,
    }


def _graphic_span(
    grid: SheetGrid, headerRow: int, aliasCols: Mapping[str, int], alias: str
) -> tuple[int, int] | None:
    col = aliasCols.get(alias)
    if col is None:
        return None
    merged = grid.merged_starting_at(headerRow, col)
    if merged is not None:
        return merged[1], merged[3]
    cellMerged = grid.merged_at(headerRow, col)
    if cellMerged is not None:
        return cellMerged[1], cellMerged[3]
    return col, col


def _graphic_inside_span(graphic: GraphicRef, span: tuple[int, int]) -> bool:
    return graphic.cols is not None and graphic.cols[0] <= span[1] and graphic.cols[1] >= span[0]


# ---------------------------------------------------------------------------
# 问题代码
# ---------------------------------------------------------------------------


def _label_value_conflicts(
    grids: Sequence[SheetGrid], columnMap: Mapping
) -> list[dict]:
    labels = columnMap.get("conflictLabels") or []
    observations: dict[str, list[tuple[str, str]]] = {}
    for grid in grids:
        if not grid.visible:
            continue
        for rowNo, col, value in grid.iter_cells():
            target = _normalize(value)
            matchedLabel = next(
                (label for label in labels if target == _normalize(label)), None
            )
            if matchedLabel is None:
                continue
            for offset in range(1, METADATA_LOOKAHEAD_COLS + 1):
                candidate = grid.raw_cell(rowNo, col + offset).strip()
                if candidate and _normalize(candidate) != target:
                    observations.setdefault(matchedLabel, []).append(
                        (grid.sheet_name, candidate)
                    )
                    break
    issues: list[dict] = []
    for label, values in observations.items():
        distinct = sorted({value for _, value in values})
        if len(distinct) <= 1:
            continue
        issues.append(
            {
                "issue_code": ISSUE_PARAM_CONFLICT,
                "detail": {
                    "kind": "label_value",
                    "label": label,
                    "values": [
                        {"sheet": sheet, "value": value}
                        for sheet, value in values
                    ],
                },
                "block_ref": None,
                "review_status": ISSUE_OPEN,
            }
        )
    return issues


def _figure_text_conflicts(
    steps: Sequence[dict], columnMap: Mapping, figurePattern: str
) -> list[dict]:
    if not columnMap.get("figureTextConflict"):
        return []
    groups: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for step in steps:
        processName = step["process_name"]
        for figureNo in step["source"]["figure_nos"]:
            groups.setdefault((processName, figureNo), []).append(
                (step["source"]["sheet"], step["step_text_normalized"])
            )
    issues: list[dict] = []
    for (processName, figureNo), entries in groups.items():
        sheets = sorted({sheet for sheet, _ in entries})
        if len(sheets) <= 1:
            continue
        distinct = sorted({text for _, text in entries if text})
        if len(distinct) <= 1:
            continue
        issues.append(
            {
                "issue_code": ISSUE_PARAM_CONFLICT,
                "detail": {
                    "kind": "figure_text",
                    "process_name": processName,
                    "figure_no": figureNo,
                    "sheets": sheets,
                    "values": [
                        {"sheet": sheet, "value": text}
                        for sheet, text in entries
                    ],
                },
                "block_ref": None,
                "review_status": ISSUE_OPEN,
            }
        )
    return issues


def _page_number(grid: SheetGrid) -> int | None:
    for _, _, value in grid.iter_cells():
        match = _PAGE_PATTERN.search(str(value))
        if match:
            return int(match.group(1))
    return None


def _page_issues(grids: Sequence[SheetGrid]) -> list[dict]:
    visiblePages: dict[int, list[str]] = {}
    for grid in grids:
        if not grid.visible:
            continue
        pageNo = _page_number(grid)
        if pageNo is not None:
            visiblePages.setdefault(pageNo, []).append(grid.sheet_name)
    issues: list[dict] = []
    for pageNo, sheets in sorted(visiblePages.items()):
        if len(sheets) > 1:
            issues.append(
                {
                    "issue_code": ISSUE_DUPLICATE_PAGE,
                    "detail": {"page_no": pageNo, "sheets": sheets},
                    "block_ref": None,
                    "review_status": ISSUE_OPEN,
                }
            )
    allPages = sorted(
        {
            pageNo
            for grid in grids
            if (pageNo := _page_number(grid)) is not None
        }
    )
    if allPages:
        found = set(allPages)
        for missing in range(allPages[0], allPages[-1] + 1):
            if missing in found:
                continue
            issues.append(
                {
                    "issue_code": ISSUE_POSSIBLE_MISSING_PAGE,
                    "detail": {
                        "page_no": missing,
                        "found_pages": allPages,
                    },
                    "block_ref": None,
                    "review_status": ISSUE_OPEN,
                }
            )
    return issues


