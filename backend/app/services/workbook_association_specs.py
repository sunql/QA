"""模板识别 + 逐版式关联提取（批 2b-iii-b Task 3）——纯函数核心。

本模块**无 I/O**：输入是批 2b-ii 的网格块（``table`` / ``table_row`` 块形状）
与批 2b-iii-a 的绘图证据（可选），输出是 Task 4 可直接落表的字典。

设计裁决（Task 3 报告详述）：

1. **网格输入契约**：以批 2b-ii ``table`` 块为规范输入（``table_data`` 的
   ``header``/``rows``/``mergedRegions`` + ``locator`` 的 ``sheet``/
   ``cellRange``/``rowStart``/``rowEnd``/``visible``）。``table_row`` 块在
   缺 ``table`` 块的降级路径下按行文本重建（无合并区，仅兜底）。
2. **``column_map`` 运行时结构**（``version=1``）::

       {
         "version": 1,
         "fields": {                  # process_step 语义字段 → 表头别名列表
             "stepText": [...], "controlPoint": [...], "pictureNote": [...],
             "equipment": [...], "material": [...], "parameter": [...],
             "warning": [...], "defect": [...], "processPhoto": [...],
             "prevProcess": [...], "nextProcess": [...]
         },
         "inspectionFields": {        # inspection_item 字段 → 表头别名列表
             "item": [...], "characteristic": [...], "method": [...],
             "sampleSize": [...], "frequency": [...], "responsibleRole": [...],
             "reactionPlan": [...], "recordRequirement": [...]
         },
         "requiredInspectionFields": ["item"],
         "inspectionScope": "section" | "band" | "none",
         "conflictLabels": [...], "figureTextConflict": bool,
         "auxiliarySheetPatterns": [{"kind": ..., "pattern": ...}],
         "changeHistoryHeaderLabels": [...]
       }

   模板行的 ``column_map`` 若仍是 ``{"version": 1}`` 占位（或缺少
   ``fields``/``inspectionFields``），按 ``template_key`` 回退到本模块内置
   三版式默认值；配置了结构化 ``fields`` 时按键浅合并覆盖默认值
   （新车间版式 = 加配置不改代码）。``step_band_rule`` 同理（键：
   ``stepAnchorColumn`` / ``stepNumberPattern`` / ``bandEndRule`` /
   ``stepStartRequiresFigure`` / ``inspectionScope``）。
3. **引用契约**（Task 4 解析为 DB id）：
   - ``steps`` / ``inspections`` 的 ``source`` = ``{sheet, row_start, row_end,
     step_number, figure_nos}``；Task 4 用 ``(sheet, row_start)`` 匹配批
     2b-ii 落下的 ``table_row`` 块（其 locator 含同口径 ``rowStart``）。
   - ``relations`` 用 ``graphic_index``（入参顺序）+ ``graphic_ref``
     （``{sheet_name, cell_range, object_id}``）双键引用证据；``step_index``
     引用 ``steps`` 下标；``step_block_ref`` 同 ``source`` 形状。
   - ``issues`` 的 ``block_ref`` 同形状，可为 ``None``（run 级问题）。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

MIN_TEMPLATE_SCORE = 0.6
MATCHED = "MATCHED"
AMBIGUOUS = "AMBIGUOUS"
UNKNOWN = "UNKNOWN"

REVIEW_CANDIDATE = "CANDIDATE"
ISSUE_OPEN = "OPEN"

ISSUE_MISSING_FIELD = "MISSING_FIELD"
ISSUE_IMAGE_MISMATCH = "IMAGE_MISMATCH"
ISSUE_PARAM_CONFLICT = "PARAM_CONFLICT"
ISSUE_POSSIBLE_MISSING_PAGE = "POSSIBLE_MISSING_PAGE"
ISSUE_DUPLICATE_PAGE = "DUPLICATE_PAGE"

DEFAULT_FIGURE_PATTERN = r"图\d+"

#: 同一步骤最多保留的空间候选图数（防止整页照片全挂同一步）。
MAX_SPATIAL_CANDIDATES_PER_STEP = 6
#: 辅助证据（变更履历等）文本上限。
MAX_AUXILIARY_TEXT_CHARS = 4000
#: 元数据标签右侧查找列数。
METADATA_LOOKAHEAD_COLS = 5
#: 纵向标签（标签在上、值在下）向下查找行数。
VERTICAL_LOOKAHEAD_ROWS = 4

_STEP_NUMBER_PATTERN = r"^\s*\d+(?:\.\d+)?\s*[、．.。)]?"
_PAGE_PATTERN = re.compile(r"第\s*(\d+)\s*页")
_NG_PATTERN = re.compile(r"NG", re.IGNORECASE)
_WS_PATTERN = re.compile(r"\s+")
_CELL_RANGE_PATTERN = re.compile(r"^([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?$")

_WARNING_PREFIXES = ("注意", "警告", "警示", "严禁", "禁止")

# ---------------------------------------------------------------------------
# 三版式默认规格（column_map / step_band_rule）
# ---------------------------------------------------------------------------

DEFAULT_COLUMN_MAPS: dict[str, dict] = {
    "stamping": {
        "version": 1,
        "fields": {
            "stepText": ["作业顺序"],
            "controlPoint": ["控制重点"],
            "pictureNote": ["图片说明"],
            "equipment": ["模具名称"],
            "material": [],
            "parameter": ["闭模高度", "设备气压（进气）", "模具编号", "机台编号"],
            "warning": [],
            "defect": [],
            "processPhoto": ["实物对比照片"],
            "prevProcess": ["上工序"],
            "nextProcess": ["下工序"],
        },
        "inspectionFields": {
            "item": ["检验项目"],
            "characteristic": ["特殊分类"],
            "method": ["评价/测量方法", "评价测量方法"],
            "sampleSize": ["样本容量"],
            "frequency": ["检验频率"],
            "responsibleRole": ["负责人"],
            "reactionPlan": ["反应计划"],
            "recordRequirement": ["质量记录"],
        },
        "requiredInspectionFields": ["item"],
        "inspectionScope": "section",
        "conflictLabels": ["版本号", "闭模高度", "设备气压（进气）"],
        "figureTextConflict": False,
        "auxiliarySheetPatterns": [],
        "changeHistoryHeaderLabels": [],
    },
    "injection": {
        "version": 1,
        "fields": {
            "stepText": ["操作步骤"],
            "controlPoint": [],
            "pictureNote": [],
            "equipment": ["设备"],
            "material": [],
            "parameter": [],
            "warning": [],
            "defect": ["制品常见缺陷"],
            "processPhoto": [],
            "prevProcess": [],
            "nextProcess": [],
        },
        "inspectionFields": {},
        "requiredInspectionFields": [],
        "inspectionScope": "none",
        "conflictLabels": [
            "版本号",
            "产品/零(部)名称",
            "干燥温度",
            "干燥时间",
            "回料比例",
            "模具号",
            "型腔数",
        ],
        "figureTextConflict": True,
        "auxiliarySheetPatterns": [],
        "changeHistoryHeaderLabels": ["更改版本号"],
    },
    "assembly_packaging": {
        "version": 1,
        "fields": {
            "stepText": ["工步内容"],
            "controlPoint": [],
            "pictureNote": [],
            "equipment": ["设备名称", "设备编号", "设备/工装"],
            "material": [],
            "parameter": ["参数"],
            "warning": [],
            "defect": [],
            "processPhoto": [],
            "prevProcess": ["上工序"],
            "nextProcess": ["下工序"],
        },
        "inspectionFields": {
            "item": ["工序特性规范"],
            "characteristic": ["特殊特性"],
            "method": ["评价测量技术", "评价测 量技术"],
            "sampleSize": ["容量", "样本"],
            "frequency": ["频次"],
            "responsibleRole": [],
            "reactionPlan": ["反应计划"],
            "recordRequirement": ["质量记录"],
        },
        "requiredInspectionFields": ["item"],
        "inspectionScope": "band",
        "conflictLabels": [],
        "figureTextConflict": False,
        "auxiliarySheetPatterns": [
            {"kind": "change_history", "pattern": "变更履历"},
        ],
        "changeHistoryHeaderLabels": [],
    },
}

DEFAULT_STEP_BAND_RULES: dict[str, dict] = {
    "stamping": {
        "version": 1,
        "stepAnchorColumn": "作业顺序",
        "stepNumberPattern": _STEP_NUMBER_PATTERN,
        "bandEndRule": "merge",
    },
    "injection": {
        "version": 1,
        "stepAnchorColumn": "操作步骤",
        "stepNumberPattern": None,
        "stepStartRequiresFigure": True,
        "bandEndRule": "merge",
    },
    "assembly_packaging": {
        "version": 1,
        "stepAnchorColumn": "序号",
        "stepNumberPattern": _STEP_NUMBER_PATTERN,
        "bandEndRule": "merge",
    },
}

# ---------------------------------------------------------------------------
# 结果类型
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TemplateSpec:
    """模板规格的纯函数视图（与 ``WorkbookTemplate`` ORM 行解耦）。"""

    template_key: str
    template_name: str
    locate_phrases: tuple[str, ...]
    column_map: dict | None = None
    step_band_rule: dict | None = None
    figure_pattern: str | None = None
    enabled: bool = True
    raw: Any = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class AssociationResult:
    template: Any | None
    score: float
    candidates: list[tuple[str, float]]
    status: str


@dataclass(frozen=True)
class AssociationExtract:
    template_key: str
    steps: list[dict]
    inspections: list[dict]
    relations: list[dict]
    issues: list[dict]
    auxiliary: list[dict]


@dataclass(frozen=True)
class GraphicRef:
    index: int
    sheet_name: str
    cell_range: str
    object_id: str | None
    extracted_text: str
    media_key: str | None
    media_sha256: str | None
    rows: tuple[int, int] | None
    cols: tuple[int, int] | None
    figure_nos: tuple[str, ...]


@dataclass(frozen=True)
class SheetGrid:
    sheet_name: str
    visible: bool
    top_row: int
    left_col: int
    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    merged: tuple[tuple[int, int, int, int, str], ...]
    width: int

    @property
    def max_row(self) -> int:
        return self.top_row + len(self.rows)

    @property
    def column_range(self) -> range:
        return range(self.left_col, self.left_col + self.width)

    def _values_for_row(self, rowNo: int) -> tuple[str, ...] | None:
        if rowNo == self.top_row:
            return self.header
        offset = rowNo - self.top_row - 1
        if 0 <= offset < len(self.rows):
            return self.rows[offset]
        return None

    def raw_cell(self, rowNo: int, col: int) -> str:
        values = self._values_for_row(rowNo)
        if values is None:
            return ""
        offset = col - self.left_col
        if not 0 <= offset < len(values):
            return ""
        return values[offset] or ""

    def merged_at(self, rowNo: int, col: int) -> tuple[int, int, int, int, str] | None:
        for item in self.merged:
            if item[0] <= rowNo <= item[2] and item[1] <= col <= item[3]:
                return item
        return None

    def merged_starting_at(
        self, rowNo: int, col: int
    ) -> tuple[int, int, int, int, str] | None:
        item = self.merged_at(rowNo, col)
        if item is not None and item[0] == rowNo and item[1] == col:
            return item
        return None

    def cell(self, rowNo: int, col: int) -> str:
        """显示语义：合并区非左上角单元格回填左上角值。"""
        item = self.merged_at(rowNo, col)
        if item is not None and item[4]:
            return item[4]
        return self.raw_cell(rowNo, col)

    def iter_cells(self):
        for rowNo in range(self.top_row, self.max_row + 1):
            values = self._values_for_row(rowNo)
            for offset, value in enumerate(values or ()):
                if value:
                    yield rowNo, self.left_col + offset, value

    def normalized_text(self) -> str:
        return _normalize("".join(value for _, _, value in self.iter_cells()))


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def _normalize(value: object) -> str:
    """去所有空白：``操 作 步 骤`` → ``操作步骤``（真实样本表头带空格）。"""
    return _WS_PATTERN.sub("", str(value or ""))


def _collapse(value: object) -> str:
    return _WS_PATTERN.sub(" ", str(value or "")).strip()


def _get(obj: object, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(obj, Mapping):
            if name in obj:
                return obj[name]
        elif hasattr(obj, name):
            return getattr(obj, name)
    return default


def _column_number(letters: str) -> int:
    value = 0
    for char in letters:
        value = value * 26 + (ord(char) - ord("A") + 1)
    return value


def _column_letter(number: int) -> str:
    letters = ""
    while number > 0:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def _parse_cell_range(text: str | None) -> tuple[int, int, int, int] | None:
    if not text:
        return None
    match = _CELL_RANGE_PATTERN.match(text.strip())
    if not match:
        return None
    c0 = _column_number(match.group(1))
    r0 = int(match.group(2))
    if match.group(3):
        c1 = _column_number(match.group(3))
        r1 = int(match.group(4))
    else:
        c1, r1 = c0, r0
    return r0, c0, r1, c1


def _cell_range_text(r0: int, c0: int, r1: int, c1: int) -> str:
    return f"{_column_letter(c0)}{r0}:{_column_letter(c1)}{r1}"


def templateSpecFromRow(row: object) -> TemplateSpec:
    """``WorkbookTemplate`` 行 / dict / TemplateSpec → TemplateSpec。"""
    if isinstance(row, TemplateSpec):
        return row
    phrases = _get(row, "locate_phrases", "locatePhrases", default=()) or ()
    return TemplateSpec(
        template_key=str(_get(row, "template_key", "templateKey", default="")),
        template_name=str(_get(row, "template_name", "templateName", default="")),
        locate_phrases=tuple(str(p) for p in phrases),
        column_map=_get(row, "column_map", "columnMap"),
        step_band_rule=_get(row, "step_band_rule", "stepBandRule"),
        figure_pattern=_get(row, "figure_pattern", "figurePattern"),
        enabled=bool(_get(row, "enabled", default=True)),
        raw=row,
    )


# ---------------------------------------------------------------------------
# 网格块 → SheetGrid
# ---------------------------------------------------------------------------


def _grid_from_table(locator: Mapping, tableData: Mapping) -> SheetGrid:
    sheetName = str(locator.get("sheet") or "")
    parsedRange = _parse_cell_range(locator.get("cellRange"))
    topRow = int(locator.get("rowStart") or (parsedRange[0] if parsedRange else 1))
    leftCol = parsedRange[1] if parsedRange else 1
    header = tuple(str(value or "") for value in (tableData.get("header") or ()))
    rows = tuple(
        tuple(str(cell or "") for cell in row)
        for row in (tableData.get("rows") or ())
    )
    width = max(
        [len(header), 1] + [len(row) for row in rows],
    )
    merged: list[tuple[int, int, int, int, str]] = []
    for item in tableData.get("mergedRegions") or ():
        if isinstance(item, Mapping):
            parsed = _parse_cell_range(str(item.get("range") or ""))
            topLeftValue = str(item.get("topLeftValue") or "")
        else:
            parsed = _parse_cell_range(str(item or ""))
            topLeftValue = ""
        if parsed:
            merged.append((*parsed, topLeftValue))
    return SheetGrid(
        sheet_name=sheetName,
        visible=bool(locator.get("visible", True)),
        top_row=topRow,
        left_col=leftCol,
        header=header,
        rows=rows,
        merged=tuple(merged),
        width=width,
    )


def _parse_row_pairs(text: str) -> list[tuple[str, str]]:
    parts = str(text or "").split(" | ")
    pairs: list[tuple[str, str]] = []
    for part in parts[1:]:
        label, separator, value = part.partition(":")
        if separator:
            pairs.append((label.strip(), value.strip()))
    return pairs


def _grid_from_table_rows(sheetName: str, rowsInfo: list[dict]) -> SheetGrid:
    """降级路径：仅有 table_row 块时按 ``列名: 值`` 文本重建（无合并区）。"""
    labels: list[str] = []
    byRow: dict[int, dict[str, str]] = {}
    topRow = min(int(info["rowStart"]) for info in rowsInfo) - 1
    maxRow = max(int(info["rowStart"]) for info in rowsInfo)
    visible = bool(rowsInfo[0].get("visible", True))
    for info in rowsInfo:
        pairs = _parse_row_pairs(info.get("text", ""))
        byRow[int(info["rowStart"])] = dict(pairs)
        for label, _ in pairs:
            if label not in labels:
                labels.append(label)
    rows = []
    for rowNo in range(topRow + 1, maxRow + 1):
        values = byRow.get(rowNo, {})
        rows.append(tuple(values.get(label, "") for label in labels))
    return SheetGrid(
        sheet_name=sheetName,
        visible=visible,
        top_row=topRow,
        left_col=1,
        header=tuple(labels),
        rows=tuple(rows),
        merged=(),
        width=max(len(labels), 1),
    )


def sheetGridsFromBlocks(gridBlocks: Sequence[object]) -> list[SheetGrid]:
    """网格块列表 → 每 sheet 的单元格矩阵（纯函数，无 I/O）。"""
    grids: list[SheetGrid] = []
    tableRows: dict[str, list[dict]] = {}
    for block in gridBlocks or ():
        blockType = str(_get(block, "block_type", "blockType", default="") or "")
        locator = _get(block, "locator", default={}) or {}
        tableData = _get(block, "table_data", "tableData")
        if blockType == "table" and isinstance(tableData, Mapping) and locator.get("sheet"):
            grids.append(_grid_from_table(locator, tableData))
        elif blockType == "table_row" and locator.get("sheet"):
            tableRows.setdefault(str(locator["sheet"]), []).append(
                {
                    "rowStart": locator.get("rowStart"),
                    "visible": locator.get("visible", True),
                    "text": _get(block, "text", default="") or "",
                }
            )
    existing = {grid.sheet_name for grid in grids}
    for sheetName, info in tableRows.items():
        if sheetName not in existing:
            grids.append(_grid_from_table_rows(sheetName, info))
    return grids


# ---------------------------------------------------------------------------
# 规格解析
# ---------------------------------------------------------------------------


def _structuredColumnMap(provided: object) -> dict | None:
    if not isinstance(provided, Mapping):
        return None
    if "fields" not in provided and "inspectionFields" not in provided:
        return None  # {"version": 1} 占位
    return {
        "version": int(provided.get("version") or 1),
        "fields": dict(provided.get("fields") or {}),
        "inspectionFields": dict(provided.get("inspectionFields") or {}),
        "requiredInspectionFields": list(
            provided.get("requiredInspectionFields") or ["item"]
        ),
        "inspectionScope": str(provided.get("inspectionScope") or "none"),
        "conflictLabels": list(provided.get("conflictLabels") or []),
        "figureTextConflict": bool(provided.get("figureTextConflict") or False),
        "auxiliarySheetPatterns": list(
            provided.get("auxiliarySheetPatterns") or []
        ),
        "changeHistoryHeaderLabels": list(
            provided.get("changeHistoryHeaderLabels") or []
        ),
    }


def _resolveColumnMap(spec: TemplateSpec) -> dict:
    default = DEFAULT_COLUMN_MAPS.get(spec.template_key)
    provided = _structuredColumnMap(spec.column_map)
    if default is None and provided is None:
        raise ValueError(
            f"模板 {spec.template_key!r} 无内置 column_map 且未提供结构化配置；"
            "新车间版式必须在 workbook_template.column_map 声明 fields。"
        )
    if provided is None:
        assert default is not None
        return {**default, "fields": dict(default["fields"]),
                "inspectionFields": dict(default["inspectionFields"])}
    base = default or {"fields": {}, "inspectionFields": {},
                       "requiredInspectionFields": ["item"]}
    merged = {**base}
    merged["fields"] = {**base.get("fields", {}), **provided["fields"]}
    merged["inspectionFields"] = {
        **base.get("inspectionFields", {}), **provided["inspectionFields"]
    }
    for key in (
        "requiredInspectionFields", "inspectionScope", "conflictLabels",
        "figureTextConflict", "auxiliarySheetPatterns",
        "changeHistoryHeaderLabels",
    ):
        merged[key] = provided[key]
    return merged


def _resolveStepBandRule(spec: TemplateSpec) -> dict:
    default = dict(DEFAULT_STEP_BAND_RULES.get(spec.template_key, {}))
    provided = spec.step_band_rule
    if isinstance(provided, Mapping) and set(provided) - {"version"}:
        default.update(provided)
    if not default:
        raise ValueError(
            f"模板 {spec.template_key!r} 无内置 step_band_rule 且未提供配置。"
        )
    return default


def _figure_pattern(spec: TemplateSpec) -> str:
    return spec.figure_pattern or DEFAULT_FIGURE_PATTERN



def _row_normalized(grid: SheetGrid, rowNo: int) -> str:
    values = grid._values_for_row(rowNo)
    return _normalize("".join(values or ()))
