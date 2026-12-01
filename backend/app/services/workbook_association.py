"""模板识别 + 逐版式关联提取（批 2b-iii-b Task 3）——纯函数公共入口。

实现按职责拆分，本模块只保留公共 API 与主流程：
- ``workbook_association_specs``：``TemplateSpec``/``SheetGrid``/``GraphicRef``、
  三版式默认 ``column_map``/``step_band_rule``、网格块 → 单元格矩阵、规格解析。
- ``workbook_association_extract``：表头别名、步骤行带、检验项、辅助证据、
  绘图候选与问题代码辅助。

运行时配置结构、输入契约与引用契约见 ``workbook_association_specs`` 模块
文档字符串（Task 4 消费方以本模块的 ``identifyTemplate`` /
``associateLayout`` 为唯一入口）。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from app.services.workbook_association_extract import (
    _alias_columns,
    _auxiliary_entry,
    _auxiliary_kind,
    _field_value,
    _figure_numbers,
    _figure_text_conflicts,
    _first_value_in_band,
    _graphic_inside_span,
    _graphic_overlaps_rows,
    _graphic_refs,
    _graphic_relation,
    _graphic_span,
    _in_sheet_change_history_start,
    _inspection_alias_columns,
    _inspection_item,
    _inspection_section_header,
    _is_merged_continuation,
    _label_value_conflicts,
    _metadata_value,
    _missing_field_issue,
    _page_issues,
    _process_name,
    _row_has_inspection_data,
    _source_ref,
    _step_anchor_col,
    _step_band_range,
    _step_starts,
    _strip_step_number,
    _warning_in_band,
    _with_figure_numbers,
)
from app.services.workbook_association_specs import (
    _NG_PATTERN,
    _STEP_NUMBER_PATTERN,
    AMBIGUOUS,
    ISSUE_IMAGE_MISMATCH,
    ISSUE_OPEN,
    MATCHED,
    MAX_SPATIAL_CANDIDATES_PER_STEP,
    MIN_TEMPLATE_SCORE,
    UNKNOWN,
    AssociationExtract,
    AssociationResult,
    GraphicRef,
    SheetGrid,
    TemplateSpec,
    _figure_pattern,
    _normalize,
    _resolveColumnMap,
    _resolveStepBandRule,
    _row_normalized,
    sheetGridsFromBlocks,
    templateSpecFromRow,
)

# ---------------------------------------------------------------------------
# 模板识别
# ---------------------------------------------------------------------------


def _header_row(grid: SheetGrid, phrases: Sequence[str]) -> int | None:
    bestRow: int | None = None
    bestHits = -1
    normalizedPhrases = [_normalize(p) for p in phrases if _normalize(p)]
    for rowNo in range(grid.top_row, grid.max_row + 1):
        rowText = _row_normalized(grid, rowNo)
        hits = sum(1 for phrase in normalizedPhrases if phrase in rowText)
        if hits > bestHits:
            bestHits = hits
            bestRow = rowNo
    return bestRow if bestHits > 0 else None


def identifyTemplate(
    gridBlocks: Sequence[object], templates: Sequence[object]
) -> AssociationResult:
    """按 ``locate_phrases`` 命中率识别版式。

    命中率 = 命中的定位词组数 / 词组总数（只看可见 sheet）。
    最高分 ≥ 0.6 且无并列 ⇒ MATCHED；并列 ≥ 0.6 ⇒ AMBIGUOUS（低置信，
    提示人工选模板）；全部 < 0.6 ⇒ UNKNOWN。
    """
    grids = sheetGridsFromBlocks(gridBlocks)
    visibleText = "".join(
        grid.normalized_text() for grid in grids if grid.visible
    )
    specs = [templateSpecFromRow(row) for row in (templates or ())]
    scored: list[tuple[TemplateSpec, float]] = []
    for spec in specs:
        if not spec.enabled or not spec.locate_phrases:
            continue
        hits = sum(
            1 for phrase in spec.locate_phrases
            if _normalize(phrase) and _normalize(phrase) in visibleText
        )
        scored.append((spec, round(hits / len(spec.locate_phrases), 6)))

    candidates = sorted(
        [(spec.template_key, score) for spec, score in scored],
        key=lambda item: (-item[1], item[0]),
    )
    if not candidates or candidates[0][1] < MIN_TEMPLATE_SCORE:
        return AssociationResult(
            template=None,
            score=candidates[0][1] if candidates else 0.0,
            candidates=candidates,
            status=UNKNOWN,
        )

    bestScore = candidates[0][1]
    tied = [item for item in candidates if item[1] == bestScore]
    if len(tied) > 1:
        return AssociationResult(
            template=None,
            score=bestScore,
            candidates=candidates,
            status=AMBIGUOUS,
        )
    winner = next(spec for spec, score in scored if spec.template_key == tied[0][0])
    return AssociationResult(
        template=winner.raw if winner.raw is not None else winner,
        score=bestScore,
        candidates=candidates,
        status=MATCHED,
    )



# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def associateLayout(
    gridBlocks: Sequence[object],
    template: object,
    *,
    graphics: Sequence[object] = (),
) -> AssociationExtract:
    """按版式规格提取 steps / inspections / relations / issues。"""
    spec = templateSpecFromRow(template)
    columnMap = _resolveColumnMap(spec)
    rule = _resolveStepBandRule(spec)
    # 显式 step_band_rule 的 inspectionScope 可覆盖 column_map（默认不覆盖，
    # 避免内置行带规则盖掉声明式 column_map 的 section/band/none 选择）
    providedRule = spec.step_band_rule
    if isinstance(providedRule, Mapping) and "inspectionScope" in providedRule:
        columnMap["inspectionScope"] = str(providedRule["inspectionScope"])
    figurePattern = _figure_pattern(spec)

    grids = sheetGridsFromBlocks(gridBlocks)
    graphicRefs = [
        _with_figure_numbers(ref, figurePattern) for ref in _graphic_refs(graphics)
    ]

    steps: list[dict] = []
    inspections: list[dict] = []
    relations: list[dict] = []
    issues: list[dict] = []
    auxiliary: list[dict] = []

    # 每 grid 的关联元数据（relations 阶段复用）
    gridMeta: dict[str, dict] = {}

    for grid in grids:
        if not grid.visible:
            continue
        auxKind = _auxiliary_kind(grid, columnMap)
        if auxKind:
            auxiliary.append(
                _auxiliary_entry(grid, auxKind, grid.top_row, grid.max_row)
            )
            continue
        headerRow = _header_row(grid, spec.locate_phrases)
        if headerRow is None:
            continue

        fields = columnMap["fields"]
        textAliases = list(fields.get("stepText") or [])
        anchorCol = _step_anchor_col(grid, headerRow, rule, columnMap)
        if anchorCol is None:
            continue
        aliasCols = _alias_columns(
            grid,
            [headerRow, headerRow + 1],
            [
                alias
                for names in fields.values()
                for alias in names
            ],
        )

        processName = _process_name(grid)
        baseStep = {
            "process_name": processName,
            "process_name_raw": processName,
            "prev_process": _metadata_value(grid, fields.get("prevProcess") or []),
            "prev_process_raw": _metadata_value(
                grid, fields.get("prevProcess") or []
            ),
            "next_process": _metadata_value(grid, fields.get("nextProcess") or []),
            "next_process_raw": _metadata_value(
                grid, fields.get("nextProcess") or []
            ),
        }

        # 检验栏独立分段（冲压）：先定位表头，行带不得超过它
        sectionHeaderRow = (
            _inspection_section_header(
                grid,
                headerRow + 1,
                columnMap,
            )
            if columnMap.get("inspectionScope") == "section"
            else None
        )

        starts = _step_starts(
            grid, anchorCol, rule, headerRow, figurePattern
        )
        stepBlocks: list[tuple[int, int, int]] = []
        for position, startRow in enumerate(starts):
            nextStart = starts[position + 1] if position + 1 < len(starts) else None
            start, end = _step_band_range(
                grid, startRow, anchorCol, nextStart, sectionHeaderRow
            )
            stepBlocks.append((start, end, len(steps)))

            stepText = _first_value_in_band(
                grid, textAliases, aliasCols, start, end
            )
            stepFigures = _figure_numbers(stepText, figurePattern)
            equipment = _field_value(
                grid, fields.get("equipment") or [], aliasCols, start, end
            )
            parameter = _field_value(
                grid, fields.get("parameter") or [], aliasCols, start, end
            )
            material = _field_value(
                grid, fields.get("material") or [], aliasCols, start, end
            )
            controlPoint = _field_value(
                grid, fields.get("controlPoint") or [], aliasCols, start, end
            )
            pictureNote = _field_value(
                grid, fields.get("pictureNote") or [], aliasCols, start, end
            )
            warning = _warning_in_band(grid, start, end)
            anchorValue = grid.raw_cell(startRow, anchorCol).strip()
            stepNumberMatch = re.match(_STEP_NUMBER_PATTERN, anchorValue)
            stepNumber = (
                stepNumberMatch.group(0).strip("、．.。)")
                if stepNumberMatch
                else ""
            )
            source = _source_ref(
                grid, start, end, stepNumber=stepNumber, figureNos=stepFigures
            )
            steps.append(
                {
                    **baseStep,
                    "step_text": stepText,
                    "step_text_normalized": _strip_step_number(stepText),
                    "equipment": equipment,
                    "equipment_raw": equipment,
                    "material": material,
                    "material_raw": material,
                    "parameter": parameter,
                    "parameter_raw": parameter,
                    "control_point": controlPoint,
                    "control_point_raw": controlPoint,
                    "warning": warning,
                    "warning_raw": warning,
                    "picture_note": pictureNote,
                    "source": source,
                }
            )
            if not stepText:
                issues.append(
                    _missing_field_issue(grid, start, "step_text")
                )

        gridMeta[grid.sheet_name] = {
            "grid": grid,
            "header_row": headerRow,
            "alias_cols": aliasCols,
        }

        # 检验项：band 内逐行 / 独立分段
        inspectionCols = _inspection_alias_columns(
            grid, headerRow, columnMap
        )
        if columnMap.get("inspectionScope") == "band":
            for start, end, stepIndex in stepBlocks:
                for rowNo in range(start, end + 1):
                    itemCol = _inspection_item_column(
                        columnMap, inspectionCols
                    )
                    itemRaw = (
                        grid.raw_cell(rowNo, itemCol).strip()
                        if itemCol is not None
                        else ""
                    )
                    if itemRaw:
                        inspections.append(
                            _inspection_item(
                                grid, rowNo, inspectionCols, columnMap, stepIndex
                            )
                        )
                    elif itemCol is not None and _is_merged_continuation(
                        grid, rowNo, itemCol
                    ):
                        continue  # 合并区续行 = 同一条目，不是缺字段
                    elif _row_has_inspection_data(
                        grid, rowNo, inspectionCols
                    ):
                        issues.append(
                            _missing_field_issue(grid, rowNo, "item_name")
                        )
        elif sectionHeaderRow is not None:
            sectionCols = _alias_columns(
                grid,
                [sectionHeaderRow, sectionHeaderRow + 1],
                [
                    alias
                    for names in columnMap["inspectionFields"].values()
                    for alias in names
                ],
            )
            itemCol = _inspection_item_column(columnMap, sectionCols)
            for rowNo in range(sectionHeaderRow + 1, grid.max_row + 1):
                itemRaw = (
                    grid.raw_cell(rowNo, itemCol).strip()
                    if itemCol is not None
                    else ""
                )
                if itemRaw:
                    inspections.append(
                        _inspection_item(
                            grid, rowNo, sectionCols, columnMap, None
                        )
                    )
                elif itemCol is not None and _is_merged_continuation(
                    grid, rowNo, itemCol
                ):
                    continue  # 合并区续行 = 同一条目，不是缺字段
                elif _row_has_inspection_data(grid, rowNo, sectionCols):
                    issues.append(
                        _missing_field_issue(grid, rowNo, "item_name")
                    )

        historyStart = _in_sheet_change_history_start(
            grid, headerRow, columnMap
        )
        if historyStart is not None:
            auxiliary.append(
                _auxiliary_entry(
                    grid, "change_history", historyStart, grid.max_row
                )
            )

    # ---- 绘图关联 ----
    relations, relationIssues = _build_relations(
        grids=grids,
        steps=steps,
        graphics=graphicRefs,
        gridMeta=gridMeta,
        columnMap=columnMap,
    )
    issues.extend(relationIssues)

    # ---- 全局问题代码 ----
    issues.extend(_label_value_conflicts(grids, columnMap))
    issues.extend(_figure_text_conflicts(steps, columnMap, figurePattern))
    issues.extend(_page_issues(grids))

    return AssociationExtract(
        template_key=spec.template_key,
        steps=steps,
        inspections=inspections,
        relations=relations,
        issues=issues,
        auxiliary=auxiliary,
    )


def _inspection_item_column(
    columnMap: Mapping, aliasCols: Mapping[str, int]
) -> int | None:
    for alias in columnMap["inspectionFields"].get("item") or []:
        if alias in aliasCols:
            return aliasCols[alias]
    return None


def _build_relations(
    *,
    grids: Sequence[SheetGrid],
    steps: Sequence[dict],
    graphics: Sequence[GraphicRef],
    gridMeta: Mapping[str, dict],
    columnMap: Mapping,
) -> tuple[list[dict], list[dict]]:
    relations: list[dict] = []
    issues: list[dict] = []
    used: set[int] = set()

    # 1) 缺陷区（注塑）/ 工序级图区（冲压上方/冲压前后对照）
    defectSpans: dict[str, tuple[int, int]] = {}
    processSpans: dict[str, tuple[int, int]] = {}
    for sheetName, meta in gridMeta.items():
        grid = meta["grid"]
        headerRow = meta["header_row"]
        aliases = meta["alias_cols"]
        defectAlias = (columnMap["fields"].get("defect") or [None])[0]
        if defectAlias:
            span = _graphic_span(grid, headerRow, aliases, defectAlias)
            if span:
                defectSpans[sheetName] = span
        photoAlias = (columnMap["fields"].get("processPhoto") or [None])[0]
        if photoAlias:
            span = _graphic_span(grid, headerRow, aliases, photoAlias)
            if span:
                processSpans[sheetName] = span

    for graphic in graphics:
        sheetName = graphic.sheet_name
        if sheetName not in gridMeta:
            continue
        meta = gridMeta[sheetName]
        headerRow = meta["header_row"]
        defectSpan = defectSpans.get(sheetName)
        processSpan = processSpans.get(sheetName)
        hasFigureText = bool(graphic.figure_nos)

        if defectSpan and _graphic_inside_span(graphic, defectSpan) and (
            _NG_PATTERN.search(graphic.extracted_text) or not hasFigureText
        ):
            relations.append(
                _graphic_relation(
                    None,
                    graphic,
                    figureNo=graphic.figure_nos[0] if graphic.figure_nos else None,
                    role="defect_evidence",
                    matchBasis=(
                        "defect_label"
                        if _NG_PATTERN.search(graphic.extracted_text)
                        else "defect_region"
                    ),
                    stepBlockRef=_source_ref(
                        meta["grid"], headerRow, headerRow
                    ),
                )
            )
            used.add(graphic.index)
            continue
        if processSpan and _graphic_inside_span(graphic, processSpan):
            relations.append(
                _graphic_relation(
                    None,
                    graphic,
                    figureNo=graphic.figure_nos[0] if graphic.figure_nos else None,
                    role="process_photo",
                    matchBasis="process_region",
                    stepBlockRef=_source_ref(
                        meta["grid"], headerRow, headerRow
                    ),
                )
            )
            used.add(graphic.index)
            continue
        if (
            columnMap["fields"].get("processPhoto") == []
            and graphic.rows is not None
            and graphic.rows[0] < headerRow
        ):
            relations.append(
                _graphic_relation(
                    None,
                    graphic,
                    figureNo=graphic.figure_nos[0] if graphic.figure_nos else None,
                    role="process_photo",
                    matchBasis="above_step_region",
                    stepBlockRef=_source_ref(
                        meta["grid"], headerRow, headerRow
                    ),
                )
            )
            used.add(graphic.index)

    # 2) 步骤 ← 图号 / 空间候选
    coveredFigures: set[tuple[str, str]] = set()
    for stepIndex, step in enumerate(steps):
        source = step["source"]
        sheetName = source["sheet"]
        figures = source["figure_nos"]
        blockRef = source
        sameSheet = [
            graphic
            for graphic in graphics
            if graphic.sheet_name == sheetName and graphic.index not in used
        ]
        for figureNo in figures:
            matched = [
                graphic
                for graphic in sameSheet
                if figureNo in graphic.figure_nos
                and graphic.index not in used
            ]
            if matched:
                for graphic in matched:
                    relations.append(
                        _graphic_relation(
                            stepIndex,
                            graphic,
                            figureNo=figureNo,
                            role="step_photo",
                            matchBasis="figure_no",
                            stepBlockRef=blockRef,
                        )
                    )
                    used.add(graphic.index)
                coveredFigures.add((sheetName, figureNo))
                continue
            spatial = _spatial_candidates(
                sameSheet, source, used
            )
            for graphic in spatial[:MAX_SPATIAL_CANDIDATES_PER_STEP]:
                relations.append(
                    _graphic_relation(
                        stepIndex,
                        graphic,
                        figureNo=figureNo if len(figures) == 1 else None,
                        role="spatial_candidate",
                        matchBasis="spatial",
                        stepBlockRef=blockRef,
                    )
                )
                used.add(graphic.index)
            if spatial:
                coveredFigures.add((sheetName, figureNo))
        if not figures:
            spatial = _spatial_candidates(sameSheet, source, used)
            for graphic in spatial[:MAX_SPATIAL_CANDIDATES_PER_STEP]:
                relations.append(
                    _graphic_relation(
                        stepIndex,
                        graphic,
                        figureNo=None,
                        role="spatial_candidate",
                        matchBasis="spatial",
                        stepBlockRef=blockRef,
                    )
                )
                used.add(graphic.index)

    # 3) IMAGE_MISMATCH：步骤图号无候选
    allStepFigures = {
        (step["source"]["sheet"], figureNo)
        for step in steps
        for figureNo in step["source"]["figure_nos"]
    }
    for sheetName, figureNo in sorted(allStepFigures):
        if (sheetName, figureNo) in coveredFigures:
            continue
        issues.append(
            {
                "issue_code": ISSUE_IMAGE_MISMATCH,
                "detail": {
                    "figure_no": figureNo,
                    "sheet": sheetName,
                    "direction": "step_figure_missing_evidence",
                },
                "block_ref": None,
                "review_status": ISSUE_OPEN,
            }
        )
    # 4) IMAGE_MISMATCH：绘图层图号在步骤中不存在
    for graphic in graphics:
        if graphic.index in used or not graphic.figure_nos:
            continue
        for figureNo in graphic.figure_nos:
            if (graphic.sheet_name, figureNo) in allStepFigures:
                continue
            issues.append(
                {
                    "issue_code": ISSUE_IMAGE_MISMATCH,
                    "detail": {
                        "figure_no": figureNo,
                        "sheet": graphic.sheet_name,
                        "graphic_ref": {
                            "cell_range": graphic.cell_range,
                            "object_id": graphic.object_id,
                        },
                        "direction": "evidence_figure_missing_step",
                    },
                    "block_ref": None,
                    "review_status": ISSUE_OPEN,
                }
            )
    return relations, issues


def _spatial_candidates(
    graphics: Sequence[GraphicRef],
    source: Mapping,
    used: set[int],
) -> list[GraphicRef]:
    startRow = int(source["row_start"])
    endRow = int(source["row_end"])
    candidates: list[GraphicRef] = []
    for graphic in graphics:
        if graphic.index in used:
            continue
        if not _graphic_overlaps_rows(graphic, startRow, endRow):
            continue
        candidates.append(graphic)
    return candidates
