"""ONT-09/ONT-07 共享模板的 JSON 解析（逐项容错 → RawTemplate → 校验）。"""

from __future__ import annotations

from typing import Any

from app.schemas.ontology_template import TemplateIssue
from app.services.ontology_template_common import (
    RawEntity,
    RawTemplate,
    SourceLocation,
    makeIssue,
)
from app.services.ontology_template_validation import finalizeTemplate

# ---------------------------------------------------------------------------
# JSON 解析（逐项容错，产出 RawTemplate + 解析期 issues）
# ---------------------------------------------------------------------------


def _jsonStr(
    obj: dict, key: str, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> str | None:
    value = obj.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        issues.append(
            makeIssue(
                "INVALID_FIELD",
                f"字段 {key} 必须是字符串",
                loc=loc, file=file, field=key, value=value,
                fixHint="改为字符串值",
            )
        )
        return None
    stripped = value.strip()
    return stripped or None


def _jsonBool(
    obj: dict, key: str, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> bool | None:
    value = obj.get(key)
    if value is None:
        return None
    if not isinstance(value, bool):
        issues.append(
            makeIssue(
                "INVALID_FIELD",
                f"字段 {key} 必须是布尔值 true/false",
                loc=loc, file=file, field=key, value=value,
                fixHint="改为 true 或 false",
            )
        )
        return None
    return value


def _jsonStrList(
    obj: dict, key: str, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> list[str] | None:
    value = obj.get(key)
    if value is None:
        return None
    if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
        issues.append(
            makeIssue(
                "INVALID_FIELD",
                f"字段 {key} 必须是字符串数组",
                loc=loc, file=file, field=key, value=value,
                fixHint="改为字符串数组，如 [\"A\", \"B\"]",
            )
        )
        return None
    return [x.strip() for x in value if x.strip()]


def _jsonConstraints(
    obj: dict, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> dict[str, Any] | None:
    raw = obj.get("constraints")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        issues.append(
            makeIssue(
                "INVALID_FIELD",
                "constraints 必须是对象",
                loc=loc, file=file, field="constraints", value=raw,
                fixHint='改为 {"notNull": true, "min": "0", ...}',
            )
        )
        return None
    out: dict[str, Any] = {}
    for key in ("min", "max", "pattern"):
        value = raw.get(key)
        if value is None:
            out[key] = None
        elif isinstance(value, str):
            out[key] = value.strip() or None
        else:
            issues.append(
                makeIssue(
                    "INVALID_FIELD",
                    f"constraints.{key} 必须是字符串",
                    loc=loc, file=file, field=f"constraints.{key}", value=value,
                    fixHint="改为字符串",
                )
            )
            out[key] = None
    out["notNull"] = _jsonBool(
        raw, "notNull",
        SourceLocation(path=f"{loc.path}.constraints" if loc.path else None),
        issues, file,
    )
    rawAllowed = raw.get("allowedValues")
    if rawAllowed is None:
        out["allowedValues"] = None
    elif isinstance(rawAllowed, list) and all(isinstance(x, str) for x in rawAllowed):
        out["allowedValues"] = [x.strip() for x in rawAllowed if x.strip()]
    else:
        issues.append(
            makeIssue(
                "INVALID_FIELD",
                "constraints.allowedValues 必须是字符串数组",
                loc=loc, file=file, field="constraints.allowedValues",
                value=rawAllowed, fixHint="改为字符串数组",
            )
        )
        out["allowedValues"] = None
    return out


def _normalizeJsonClass(
    item: dict, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> dict[str, Any]:
    return {
        "code": _jsonStr(item, "code", loc, issues, file),
        "alias": _jsonStr(item, "alias", loc, issues, file),
        "description": _jsonStr(item, "description", loc, issues, file),
        "sourceTable": _jsonStr(item, "sourceTable", loc, issues, file),
        "objectType": _jsonStr(item, "objectType", loc, issues, file),
        "parentCode": _jsonStr(item, "parentCode", loc, issues, file),
        "responsibleDepartment": _jsonStr(item, "responsibleDepartment", loc, issues, file),
        "responsibleUser": _jsonStr(item, "responsibleUser", loc, issues, file),
    }


def _normalizeJsonProperty(
    item: dict, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> dict[str, Any]:
    return {
        "classCode": _jsonStr(item, "classCode", loc, issues, file),
        "code": _jsonStr(item, "code", loc, issues, file),
        "alias": _jsonStr(item, "alias", loc, issues, file),
        "description": _jsonStr(item, "description", loc, issues, file),
        "dataType": _jsonStr(item, "dataType", loc, issues, file),
        "isPrimaryKey": _jsonBool(item, "isPrimaryKey", loc, issues, file),
        "isForeignKey": _jsonBool(item, "isForeignKey", loc, issues, file),
        "refClassCode": _jsonStr(item, "refClassCode", loc, issues, file),
        "sourceColumn": _jsonStr(item, "sourceColumn", loc, issues, file),
        "unit": _jsonStr(item, "unit", loc, issues, file),
        "businessAliases": _jsonStrList(item, "businessAliases", loc, issues, file),
        "constraints": _jsonConstraints(item, loc, issues, file),
    }


def _normalizeJsonJoin(
    item: dict, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> dict[str, Any]:
    return {
        "code": _jsonStr(item, "code", loc, issues, file),
        "sourceClassCode": _jsonStr(item, "sourceClassCode", loc, issues, file),
        "sourceColumns": _jsonStrList(item, "sourceColumns", loc, issues, file),
        "targetClassCode": _jsonStr(item, "targetClassCode", loc, issues, file),
        "targetColumns": _jsonStrList(item, "targetColumns", loc, issues, file),
        "joinType": _jsonStr(item, "joinType", loc, issues, file),
        "relationType": _jsonStr(item, "relationType", loc, issues, file),
        "description": _jsonStr(item, "description", loc, issues, file),
    }


def _normalizeJsonRelation(
    item: dict, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> dict[str, Any]:
    return {
        "code": _jsonStr(item, "code", loc, issues, file),
        "sourceClassCode": _jsonStr(item, "sourceClassCode", loc, issues, file),
        "targetClassCode": _jsonStr(item, "targetClassCode", loc, issues, file),
        "relationType": _jsonStr(item, "relationType", loc, issues, file),
        "description": _jsonStr(item, "description", loc, issues, file),
    }


_META_KEYS = ("schemaVersion", "templateCode", "templateName", "templateVersion", "description")


def parseJsonTemplate(
    payload: Any,
    *,
    file_name: str = "template.json",
    existing_class_names: set[str] | None = None,
    existing_parent_by_code: dict[str, str | None] | None = None,
) -> ParsedTemplate:
    """解析并校验 JSON 模板；任何结构问题都转成可定位的 TemplateIssue。"""
    issues: list[TemplateIssue] = []
    if not isinstance(payload, dict):
        issues.append(
            makeIssue(
                "INVALID_STRUCTURE", "模板 JSON 顶层必须是对象",
                file=file_name, fixHint='顶层改为 {"schemaVersion": "ont-template/v1", ...}',
            )
        )
        return ParsedTemplate(None, issues, {}, [], [], [], [], [])

    meta: dict[str, Any] = {}
    metaLocs: dict[str, SourceLocation] = {}
    for key in _META_KEYS:
        loc = SourceLocation(path=key)
        metaLocs[key] = loc
        value = payload.get(key)
        if value is None:
            meta[key] = None
        elif isinstance(value, str):
            meta[key] = value.strip() or None
        else:
            issues.append(
                makeIssue(
                    "INVALID_FIELD", f"字段 {key} 必须是字符串",
                    loc=loc, file=file_name, field=key, value=value,
                    fixHint="改为字符串",
                )
            )
            meta[key] = None

    buckets: dict[str, list[RawEntity]] = {
        "classes": [], "properties": [], "joins": [], "relations": [],
    }
    normalizers = {
        "classes": _normalizeJsonClass,
        "properties": _normalizeJsonProperty,
        "joins": _normalizeJsonJoin,
        "relations": _normalizeJsonRelation,
    }
    for key in ("classes", "properties", "joins", "relations"):
        rawList = payload.get(key)
        if rawList is None:
            continue
        if not isinstance(rawList, list):
            issues.append(
                makeIssue(
                    "INVALID_STRUCTURE", f"{key} 必须是数组",
                    loc=SourceLocation(path=key), file=file_name, field=key, value=rawList,
                    fixHint=f"把 {key} 改为对象数组",
                )
            )
            continue
        for index, item in enumerate(rawList):
            loc = SourceLocation(path=f"{key}[{index}]")
            if not isinstance(item, dict):
                issues.append(
                    makeIssue(
                        "INVALID_STRUCTURE", f"{key}[{index}] 必须是对象",
                        loc=loc, file=file_name, value=item,
                        fixHint="改为对象",
                    )
                )
                continue
            normalizer = normalizers[key]
            buckets[key].append(RawEntity(normalizer(item, loc, issues, file_name), loc))

    raw = RawTemplate(
        meta=meta, meta_locs=metaLocs,
        classes=buckets["classes"], properties=buckets["properties"],
        joins=buckets["joins"], relations=buckets["relations"],
        issues=issues,
    )
    return finalizeTemplate(
        raw,
        file_name=file_name,
        existing_class_names=existing_class_names,
        existing_parent_by_code=existing_parent_by_code,
    )
