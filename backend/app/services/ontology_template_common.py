"""ONT-09/ONT-07 共享模板校验的公共常量、定位类型与问题构造（无 IO）。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.domain.enums import ClassRelationType
from app.schemas.ontology_template import TemplateIssue

#: 当前支持的模板 JSON 版本（未知版本一律拒绝）
TEMPLATE_SCHEMA_VERSION = "ont-template/v1"
SUPPORTED_TEMPLATE_VERSIONS: frozenset[str] = frozenset({TEMPLATE_SCHEMA_VERSION})

DATA_TYPES: frozenset[str] = frozenset({"STRING", "INT", "DECIMAL", "DATETIME", "BOOLEAN"})
OBJECT_TYPES: frozenset[str] = frozenset({"Master", "Transaction", "Reference", "Event"})
RELATION_TYPES: frozenset[str] = frozenset(rel.value for rel in ClassRelationType)

#: 稳定编码：字母/下划线开头，仅字母数字下划线（不含空白，便于跨环境锚定）
CODE_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

#: 字段 → Excel 列头（约束字段嵌套在 constraints 下，Excel 是平铺列）
_FIELD_TO_COLUMN: dict[str, str] = {
    "constraints.notNull": "notNull",
    "constraints.min": "minValue",
    "constraints.max": "maxValue",
    "constraints.pattern": "regexPattern",
    "constraints.allowedValues": "allowedValues",
}


@dataclass(frozen=True)
class SourceLocation:
    """原文件定位：Excel 用 sheet/row/column；JSON 用 path（如 classes[0]）。"""

    sheet: str | None = None
    row: int | None = None
    column: str | None = None
    path: str | None = None

    @property
    def isJson(self) -> bool:
        return self.path is not None


@dataclass(frozen=True)
class RawEntity:
    data: dict[str, Any]
    loc: SourceLocation


@dataclass(frozen=True)
class RawTemplate:
    meta: dict[str, Any]
    meta_locs: dict[str, SourceLocation]
    classes: list[RawEntity]
    properties: list[RawEntity]
    joins: list[RawEntity]
    relations: list[RawEntity]
    issues: list[TemplateIssue] = field(default_factory=list)


@dataclass(frozen=True)
class ParsedTemplate:
    """校验结果：合法模板（可能带 warning）+ 全部问题 + 实体定位 + 父先序。"""

    template: OntologyTemplate | None
    issues: list[TemplateIssue]
    meta: dict[str, Any]
    class_locs: list[SourceLocation]
    property_locs: list[SourceLocation]
    join_locs: list[SourceLocation]
    relation_locs: list[SourceLocation]
    resolved_order: list[str]

    @property
    def hasErrors(self) -> bool:
        return any(i.severity == "error" for i in self.issues)

    @property
    def errorCount(self) -> int:
        return sum(1 for i in self.issues if i.severity == "error")

    @property
    def warningCount(self) -> int:
        return sum(1 for i in self.issues if i.severity == "warning")


# ---------------------------------------------------------------------------
# Issue 构造
# ---------------------------------------------------------------------------


def _fieldColumn(fieldName: str | None) -> str | None:
    if not fieldName:
        return None
    return _FIELD_TO_COLUMN.get(fieldName, fieldName.split(".")[-1])


def makeIssue(
    code: str,
    message: str,
    *,
    loc: SourceLocation | None = None,
    file: str | None = None,
    severity: str = "error",
    field: str | None = None,
    value: Any | None = None,
    fixHint: str | None = None,
) -> TemplateIssue:
    """构造行列/路径可定位的问题项。"""
    sheet = None
    row = None
    column = None
    path = None
    if loc is not None:
        sheet = loc.sheet
        row = loc.row
        if loc.isJson:
            base = loc.path or ""
            if field and base:
                path = (
                    base
                    if base == field or base.endswith("." + field)
                    else f"{base}.{field}"
                )
            else:
                path = base or field
        else:
            column = loc.column or _fieldColumn(field)
    return TemplateIssue(
        severity=severity,  # type: ignore[arg-type]
        code=code,
        message=message,
        fix_hint=fixHint,
        file=file,
        sheet=sheet,
        row=row,
        column=column,
        field=field,
        path=path,
        value=None if value is None else str(value),
    )
