"""ONT-09 模板 Excel 读写（xlsx，openpyxl）。

工作簿结构（与版本化 JSON 一一对应）：
- ``Meta``：key/value 两列（schemaVersion / templateCode / templateName /
  templateVersion / description）
- ``Classes`` / ``Properties`` / ``Joins`` / ``Relations``：首行表头 + 数据行

导入时逐行解析并产出**文件 / sheet / 行 / 列 / 字段 / 修复提示**可定位的问题；
语义校验复用 ``ontology_template_validation.finalizeTemplate``（与 JSON 同一校验器）。
"""

from __future__ import annotations

from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook

from app.schemas.ontology_template import OntologyTemplate, TemplateIssue
from app.services.ontology_template_common import (
    RawEntity,
    RawTemplate,
    SourceLocation,
    makeIssue,
)
from app.services.ontology_template_validation import ParsedTemplate, finalizeTemplate

META_SHEET = "Meta"
CLASS_SHEET = "Classes"
PROPERTY_SHEET = "Properties"
JOIN_SHEET = "Joins"
RELATION_SHEET = "Relations"

META_HEADERS = ("key", "value")
CLASS_HEADERS = (
    "code", "alias", "description", "sourceTable", "objectType", "parentCode",
    "responsibleDepartment", "responsibleUser",
)
PROPERTY_HEADERS = (
    "classCode", "code", "alias", "description", "dataType", "isPrimaryKey",
    "isForeignKey", "refClassCode", "sourceColumn", "unit", "businessAliases",
    "notNull", "minValue", "maxValue", "regexPattern", "allowedValues",
)
JOIN_HEADERS = (
    "code", "sourceClassCode", "sourceColumns", "targetClassCode",
    "targetColumns", "joinType", "relationType", "description",
)
RELATION_HEADERS = (
    "code", "sourceClassCode", "targetClassCode", "relationType", "description",
)

#: 必填表头（缺列 → MISSING_REQUIRED_COLUMN，sheet 级阻断不逐行刷错）
REQUIRED_HEADERS: dict[str, tuple[str, ...]] = {
    CLASS_SHEET: ("code",),
    PROPERTY_SHEET: ("classCode", "code", "dataType"),
    JOIN_SHEET: ("sourceClassCode", "sourceColumns", "targetClassCode", "targetColumns"),
    RELATION_SHEET: ("sourceClassCode", "targetClassCode", "relationType"),
}

META_REQUIRED_KEYS = ("schemaVersion", "templateCode", "templateVersion")

_TRUTHY = frozenset({"true", "1", "yes", "y", "是"})
_FALSY = frozenset({"false", "0", "no", "n", "否"})


# ---------------------------------------------------------------------------
# 写出（导出）
# ---------------------------------------------------------------------------


def _boolCell(value: bool | None) -> str:
    if value is None:
        return ""
    return "true" if value else "false"


def _listCell(value: list[str] | None) -> str:
    return ";".join(value) if value else ""


def buildTemplateWorkbook(template: OntologyTemplate) -> bytes:
    """模板/导出对象 → xlsx 字节（确定性：按传入顺序写行）。"""
    wb = Workbook()
    wb.remove(wb.active)

    metaWs = wb.create_sheet(META_SHEET)
    metaWs.append(list(META_HEADERS))
    for key, value in (
        ("schemaVersion", template.schema_version),
        ("templateCode", template.template_code),
        ("templateName", template.template_name),
        ("templateVersion", template.template_version),
        ("description", template.description),
    ):
        metaWs.append([key, value or ""])

    classWs = wb.create_sheet(CLASS_SHEET)
    classWs.append(list(CLASS_HEADERS))
    for c in template.classes:
        classWs.append([
            c.code, c.alias or "", c.description or "", c.source_table or "",
            c.object_type or "", c.parent_code or "",
            c.responsible_department or "", c.responsible_user or "",
        ])

    propertyWs = wb.create_sheet(PROPERTY_SHEET)
    propertyWs.append(list(PROPERTY_HEADERS))
    for p in template.properties:
        constraints = p.constraints
        propertyWs.append([
            p.class_code, p.code, p.alias or "", p.description or "", p.data_type,
            _boolCell(p.is_primary_key), _boolCell(p.is_foreign_key),
            p.ref_class_code or "", p.source_column or "", p.unit or "",
            _listCell(p.business_aliases),
            _boolCell(constraints.not_null if constraints else None),
            (constraints.min if constraints and constraints.min else None) or "",
            (constraints.max if constraints and constraints.max else None) or "",
            (constraints.pattern if constraints and constraints.pattern else None) or "",
            _listCell(constraints.allowed_values if constraints else None),
        ])

    joinWs = wb.create_sheet(JOIN_SHEET)
    joinWs.append(list(JOIN_HEADERS))
    for j in template.joins:
        joinWs.append([
            j.code or "", j.source_class_code, _listCell(j.source_columns),
            j.target_class_code, _listCell(j.target_columns), j.join_type,
            j.relation_type, j.description or "",
        ])

    relationWs = wb.create_sheet(RELATION_SHEET)
    relationWs.append(list(RELATION_HEADERS))
    for r in template.relations:
        relationWs.append([
            r.code or "", r.source_class_code, r.target_class_code,
            r.relation_type, r.description or "",
        ])

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# 读取（预检）
# ---------------------------------------------------------------------------


def _cellStr(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return str(value).strip() or None


def _parseBoolCell(
    raw: str | None,
    *,
    sheet: str,
    row: int,
    column: str,
    fieldName: str,
    file: str,
    issues: list[TemplateIssue],
) -> bool | None:
    if raw is None:
        return None
    lowered = raw.strip().lower()
    if lowered in _TRUTHY:
        return True
    if lowered in _FALSY:
        return False
    issues.append(
        makeIssue(
            "INVALID_FIELD", f"字段 {column} 不是合法布尔值：{raw!r}",
            loc=SourceLocation(sheet=sheet, row=row, column=column),
            file=file, field=fieldName, value=raw,
            fixHint="填 true / false（或留空）",
        )
    )
    return None


def _splitList(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    return [part.strip() for part in raw.split(";") if part.strip()]


def _readSheetRows(ws) -> list[tuple[Any, ...]]:
    return [tuple(row) for row in ws.iter_rows(values_only=True)]


def _sheetHeaderIndex(rows: list[tuple[Any, ...]]) -> dict[str, int]:
    if not rows:
        return {}
    headerMap: dict[str, int] = {}
    for index, cell in enumerate(rows[0]):
        name = _cellStr(cell)
        if name and name not in headerMap:
            headerMap[name] = index
    return headerMap


class _RowAccessor:
    """按表头列名读取一行单元格（越界/缺列返回 None）。"""

    def __init__(self, row: tuple[Any, ...], headerMap: dict[str, int]) -> None:
        self._row = row
        self._map = headerMap

    def get(self, header: str) -> Any:
        index = self._map.get(header)
        if index is None or index >= len(self._row):
            return None
        return self._row[index]

    def str(self, header: str) -> str | None:
        return _cellStr(self.get(header))


def _splitMeta(rows, file: str, issues: list[TemplateIssue]) -> tuple[dict, dict]:
    meta: dict[str, Any] = {}
    metaLocs: dict[str, SourceLocation] = {}
    headerMap = _sheetHeaderIndex(rows)
    if rows:
        for required in META_HEADERS:
            if required not in headerMap:
                issues.append(
                    makeIssue(
                        "MISSING_REQUIRED_COLUMN", f"Meta 表缺少必填列 {required}",
                        loc=SourceLocation(sheet=META_SHEET, row=1, column=required),
                        file=file, field=required,
                        fixHint="Meta 表首行需为 key,value 两列",
                    )
                )
    for rowIndex, row in enumerate(rows[1:], start=2):
        accessor = _RowAccessor(row, headerMap)
        key = accessor.str("key")
        if not key:
            continue
        meta[key] = accessor.str("value")
        metaLocs[key] = SourceLocation(sheet=META_SHEET, row=rowIndex, column="value")
    for required in META_REQUIRED_KEYS:
        if required not in meta or not meta.get(required):
            loc = metaLocs.get(required) or SourceLocation(
                sheet=META_SHEET, row=1, column="key"
            )
            issues.append(
                makeIssue(
                    "MISSING_REQUIRED_FIELD", f"Meta 表缺少必填项 {required}",
                    loc=loc, file=file, field=required,
                    fixHint=f"在 Meta 表补充 key={required} 的行",
                )
            )
    return meta, metaLocs


def _parseClassRows(
    rows, headerMap: dict[str, int], file: str, issues: list[TemplateIssue]
) -> list[RawEntity]:
    entities: list[RawEntity] = []
    for rowIndex, row in enumerate(rows[1:], start=2):
        if all(_cellStr(cell) is None for cell in row):
            continue
        accessor = _RowAccessor(row, headerMap)
        loc = SourceLocation(sheet=CLASS_SHEET, row=rowIndex)
        entities.append(
            RawEntity(
                {
                    "code": accessor.str("code"),
                    "alias": accessor.str("alias"),
                    "description": accessor.str("description"),
                    "sourceTable": accessor.str("sourceTable"),
                    "objectType": accessor.str("objectType"),
                    "parentCode": accessor.str("parentCode"),
                    "responsibleDepartment": accessor.str("responsibleDepartment"),
                    "responsibleUser": accessor.str("responsibleUser"),
                },
                loc,
            )
        )
    return entities


def _parsePropertyRows(
    rows, headerMap: dict[str, int], file: str, issues: list[TemplateIssue]
) -> list[RawEntity]:
    entities: list[RawEntity] = []
    for rowIndex, row in enumerate(rows[1:], start=2):
        if all(_cellStr(cell) is None for cell in row):
            continue
        accessor = _RowAccessor(row, headerMap)
        loc = SourceLocation(sheet=PROPERTY_SHEET, row=rowIndex)
        constraintsPresent = any(
            accessor.str(header) is not None
            for header in ("notNull", "minValue", "maxValue", "regexPattern", "allowedValues")
        )
        constraints = None
        if constraintsPresent:
            constraints = {
                "notNull": _parseBoolCell(
                    accessor.str("notNull"), sheet=PROPERTY_SHEET, row=rowIndex,
                    column="notNull", fieldName="constraints.notNull",
                    file=file, issues=issues,
                ),
                "min": accessor.str("minValue"),
                "max": accessor.str("maxValue"),
                "pattern": accessor.str("regexPattern"),
                "allowedValues": _splitList(accessor.str("allowedValues")),
            }
        entities.append(
            RawEntity(
                {
                    "classCode": accessor.str("classCode"),
                    "code": accessor.str("code"),
                    "alias": accessor.str("alias"),
                    "description": accessor.str("description"),
                    "dataType": accessor.str("dataType"),
                    "isPrimaryKey": _parseBoolCell(
                        accessor.str("isPrimaryKey"), sheet=PROPERTY_SHEET,
                        row=rowIndex, column="isPrimaryKey",
                        fieldName="isPrimaryKey", file=file, issues=issues,
                    ),
                    "isForeignKey": _parseBoolCell(
                        accessor.str("isForeignKey"), sheet=PROPERTY_SHEET,
                        row=rowIndex, column="isForeignKey",
                        fieldName="isForeignKey", file=file, issues=issues,
                    ),
                    "refClassCode": accessor.str("refClassCode"),
                    "sourceColumn": accessor.str("sourceColumn"),
                    "unit": accessor.str("unit"),
                    "businessAliases": _splitList(accessor.str("businessAliases")),
                    "constraints": constraints,
                },
                loc,
            )
        )
    return entities


def _parseJoinRows(
    rows, headerMap: dict[str, int], file: str, issues: list[TemplateIssue]
) -> list[RawEntity]:
    entities: list[RawEntity] = []
    for rowIndex, row in enumerate(rows[1:], start=2):
        if all(_cellStr(cell) is None for cell in row):
            continue
        accessor = _RowAccessor(row, headerMap)
        loc = SourceLocation(sheet=JOIN_SHEET, row=rowIndex)
        entities.append(
            RawEntity(
                {
                    "code": accessor.str("code"),
                    "sourceClassCode": accessor.str("sourceClassCode"),
                    "sourceColumns": _splitList(accessor.str("sourceColumns")),
                    "targetClassCode": accessor.str("targetClassCode"),
                    "targetColumns": _splitList(accessor.str("targetColumns")),
                    "joinType": accessor.str("joinType"),
                    "relationType": accessor.str("relationType"),
                    "description": accessor.str("description"),
                },
                loc,
            )
        )
    return entities


def _parseRelationRows(
    rows, headerMap: dict[str, int], file: str, issues: list[TemplateIssue]
) -> list[RawEntity]:
    entities: list[RawEntity] = []
    for rowIndex, row in enumerate(rows[1:], start=2):
        if all(_cellStr(cell) is None for cell in row):
            continue
        accessor = _RowAccessor(row, headerMap)
        loc = SourceLocation(sheet=RELATION_SHEET, row=rowIndex)
        entities.append(
            RawEntity(
                {
                    "code": accessor.str("code"),
                    "sourceClassCode": accessor.str("sourceClassCode"),
                    "targetClassCode": accessor.str("targetClassCode"),
                    "relationType": accessor.str("relationType"),
                    "description": accessor.str("description"),
                },
                loc,
            )
        )
    return entities


def parseExcelTemplate(
    data: bytes,
    *,
    file_name: str = "template.xlsx",
    existing_class_names: set[str] | None = None,
    existing_parent_by_code: dict[str, str | None] | None = None,
) -> ParsedTemplate:
    """解析并校验 xlsx 模板（按 sheet/row/column 定位问题）。"""
    issues: list[TemplateIssue] = []
    try:
        wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - 坏文件转结构化问题
        issues.append(
            makeIssue(
                "EXCEL_INVALID", f"无法读取 Excel 文件：{exc}",
                file=file_name,
                fixHint="请上传 .xlsx（可用模板导出功能生成或按字段说明填写）",
            )
        )
        return ParsedTemplate(None, issues, {}, [], [], [], [], [])
    try:
        sheetNames = set(wb.sheetnames)
        rowsBySheet: dict[str, list[tuple[Any, ...]]] = {}
        requiredSheets = (META_SHEET, CLASS_SHEET)
        optionalSheets = (PROPERTY_SHEET, JOIN_SHEET, RELATION_SHEET)
        for name in requiredSheets + optionalSheets:
            if name not in sheetNames:
                if name in requiredSheets:
                    issues.append(
                        makeIssue(
                            "MISSING_SHEET", f"工作簿缺少 {name} 工作表",
                            loc=SourceLocation(sheet=name),
                            file=file_name,
                            fixHint=f"补回 {name} 工作表（首行为表头）",
                        )
                    )
                rowsBySheet[name] = []
                continue
            rowsBySheet[name] = _readSheetRows(wb[name])

        meta, metaLocs = (
            _splitMeta(rowsBySheet[META_SHEET], file_name, issues)
            if META_SHEET in sheetNames else ({}, {})
        )

        def _prepare(name: str) -> tuple[list[tuple[Any, ...]], dict[str, int], bool]:
            if name not in sheetNames:
                return [], {}, False
            rows = rowsBySheet[name]
            headerMap = _sheetHeaderIndex(rows)
            missing = False
            for header in REQUIRED_HEADERS[name]:
                if header not in headerMap:
                    missing = True
                    issues.append(
                        makeIssue(
                            "MISSING_REQUIRED_COLUMN",
                            f"{name} 表缺少必填列 {header}",
                            loc=SourceLocation(sheet=name, row=1, column=header),
                            file=file_name, field=header,
                            fixHint=f"在 {name} 表首行补回必填列 {header}",
                        )
                    )
            return rows, headerMap, missing

        classRows, classHeader, classMissing = _prepare(CLASS_SHEET)
        propRows, propHeader, propMissing = _prepare(PROPERTY_SHEET)
        joinRows, joinHeader, joinMissing = _prepare(JOIN_SHEET)
        relationRows, relationHeader, relationMissing = _prepare(RELATION_SHEET)

        raw = RawTemplate(
            meta=meta,
            meta_locs=metaLocs,
            classes=(
                [] if classMissing
                else _parseClassRows(classRows, classHeader, file_name, issues)
            ),
            properties=(
                [] if propMissing
                else _parsePropertyRows(propRows, propHeader, file_name, issues)
            ),
            joins=(
                [] if joinMissing
                else _parseJoinRows(joinRows, joinHeader, file_name, issues)
            ),
            relations=(
                [] if relationMissing
                else _parseRelationRows(relationRows, relationHeader, file_name, issues)
            ),
            issues=issues,
        )
    finally:
        wb.close()
    return finalizeTemplate(
        raw,
        file_name=file_name,
        existing_class_names=existing_class_names,
        existing_parent_by_code=existing_parent_by_code,
    )
