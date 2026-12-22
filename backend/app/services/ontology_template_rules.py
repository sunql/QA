"""ONT-09/ONT-07 共享模板的字段级校验（类/属性/join/语义关系/约束）。"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from app.schemas.ontology_template import TemplateIssue
from app.services.ontology_template_common import (
    CODE_PATTERN,
    DATA_TYPES,
    OBJECT_TYPES,
    RELATION_TYPES,
    SourceLocation,
    makeIssue,
)

# ---------------------------------------------------------------------------
# 字段级校验（RawTemplate → 规范化数据，带长度/类型/约束检查）
# ---------------------------------------------------------------------------


def _tooLong(
    out: dict, issues: list[TemplateIssue], loc: SourceLocation, file: str,
    fieldName: str, value: str | None, limit: int,
) -> str | None:
    if value is None:
        return None
    if len(value) > limit:
        issues.append(
            makeIssue(
                "FIELD_TOO_LONG", f"字段 {fieldName} 超过最大长度 {limit}",
                loc=loc, file=file, field=fieldName, value=value,
                fixHint=f"缩短到 {limit} 个字符以内",
            )
        )
        return value[:limit]
    return value


def _validateClassData(
    data: dict, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> dict[str, Any] | None:
    code = data.get("code")
    if not code:
        issues.append(
            makeIssue(
                "MISSING_REQUIRED_FIELD", "类缺少必填字段 code",
                loc=loc, file=file, field="code",
                fixHint="填写类稳定编码（对应 ontology_class.class_name）",
            )
        )
        return None
    if not CODE_PATTERN.match(code) or len(code) > 100:
        issues.append(
            makeIssue(
                "INVALID_CODE", f"非法类编码 {code!r}",
                loc=loc, file=file, field="code", value=code,
                fixHint="编码需以字母/下划线开头，仅含字母数字下划线，最长 100",
            )
        )
        return None
    out: dict[str, Any] = {"code": code}
    for fieldName, limit in (
        ("alias", 100), ("sourceTable", 100),
        ("responsibleDepartment", 100), ("responsibleUser", 100),
    ):
        out[fieldName] = _tooLong(out, issues, loc, file, fieldName, data.get(fieldName), limit)
    out["description"] = data.get("description")
    objectType = data.get("objectType")
    if objectType is not None and objectType not in OBJECT_TYPES:
        issues.append(
            makeIssue(
                "INVALID_FIELD", f"objectType {objectType!r} 不在允许取值内",
                loc=loc, file=file, field="objectType", value=objectType,
                fixHint="取值：Master / Transaction / Reference / Event（或留空）",
            )
        )
        objectType = None
    out["objectType"] = objectType
    out["parentCode"] = data.get("parentCode")
    return out


def _validateConstraints(
    raw: dict[str, Any] | None,
    loc: SourceLocation,
    issues: list[TemplateIssue],
    file: str,
) -> dict[str, Any] | None:
    if raw is None:
        return None
    out: dict[str, Any] = {}
    notNull = raw.get("notNull")
    out["notNull"] = notNull if isinstance(notNull, bool) else None
    for key, limit in (("min", 50), ("max", 50), ("pattern", 255)):
        value = raw.get(key)
        if value is not None and len(str(value)) > limit:
            issues.append(
                makeIssue(
                    "FIELD_TOO_LONG", f"constraints.{key} 超过最大长度 {limit}",
                    loc=loc, file=file, field=f"constraints.{key}", value=value,
                    fixHint=f"缩短到 {limit} 个字符以内",
                )
            )
            value = str(value)[:limit]
        out[key] = value
    pattern = out.get("pattern")
    if pattern:
        try:
            re.compile(pattern)
        except re.error as exc:
            issues.append(
                makeIssue(
                    "INVALID_CONSTRAINT", f"regexPattern 无法编译：{exc}",
                    loc=loc, file=file, field="constraints.pattern", value=pattern,
                    fixHint="提供合法的正则表达式，或清空 regexPattern",
                )
            )
            out["pattern"] = None
    allowed = raw.get("allowedValues")
    if allowed is not None:
        if len(allowed) > 50:
            issues.append(
                makeIssue(
                    "INVALID_CONSTRAINT", "allowedValues 最多 50 项",
                    loc=loc, file=file, field="constraints.allowedValues",
                    value=f"{len(allowed)} 项", fixHint="减少枚举项到 50 项以内",
                )
            )
        if any("'" in item for item in allowed):
            issues.append(
                makeIssue(
                    "INVALID_CONSTRAINT", "allowedValues 不允许包含单引号",
                    loc=loc, file=file, field="constraints.allowedValues",
                    value=str(allowed), fixHint="去掉枚举值里的单引号",
                )
            )
        out["allowedValues"] = [item for item in allowed if "'" not in item][:50]
    else:
        out["allowedValues"] = None
    minValue, maxValue = out.get("min"), out.get("max")
    if minValue is not None and maxValue is not None:
        try:
            if Decimal(str(minValue)) > Decimal(str(maxValue)):
                issues.append(
                    makeIssue(
                        "INVALID_CONSTRAINT",
                        f"constraints.min ({minValue}) 大于 constraints.max ({maxValue})",
                        loc=loc, file=file, field="constraints.min",
                        value=minValue, fixHint="确保 min ≤ max",
                    )
                )
        except (InvalidOperation, ValueError):
            pass  # 非数值上下界（如日期字符串）不做数值比较
    return out


def _validatePropertyData(
    data: dict, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> dict[str, Any] | None:
    classCode = data.get("classCode")
    code = data.get("code")
    dataType = data.get("dataType")
    missing = [
        name for name, value in
        (("classCode", classCode), ("code", code), ("dataType", dataType))
        if not value
    ]
    for name in missing:
        issues.append(
            makeIssue(
                "MISSING_REQUIRED_FIELD", f"属性缺少必填字段 {name}",
                loc=loc, file=file, field=name,
                fixHint=f"补齐属性 {name}（classCode 关联所属类，code 为属性稳定编码）",
            )
        )
    if missing or not CODE_PATTERN.match(code) or len(code) > 100:
        if not missing:
            issues.append(
                makeIssue(
                    "INVALID_CODE", f"非法属性编码 {code!r}",
                    loc=loc, file=file, field="code", value=code,
                    fixHint="编码需以字母/下划线开头，仅含字母数字下划线，最长 100",
                )
            )
        return None
    if not CODE_PATTERN.match(classCode) or len(classCode) > 100:
        issues.append(
            makeIssue(
                "INVALID_CODE", f"非法 classCode {classCode!r}",
                loc=loc, file=file, field="classCode", value=classCode,
                fixHint="classCode 必须是类稳定编码",
            )
        )
        return None
    if dataType not in DATA_TYPES:
        issues.append(
            makeIssue(
                "INVALID_DATA_TYPE", f"非法属性类型 {dataType!r}",
                loc=loc, file=file, field="dataType", value=dataType,
                fixHint="取值：STRING / INT / DECIMAL / DATETIME / BOOLEAN",
            )
        )
        return None
    out: dict[str, Any] = {
        "classCode": classCode,
        "code": code,
        "alias": _tooLong({}, issues, loc, file, "alias", data.get("alias"), 100),
        "description": _tooLong(
            {}, issues, loc, file, "description", data.get("description"), 500
        ),
        "dataType": dataType,
        "isPrimaryKey": data.get("isPrimaryKey"),
        "isForeignKey": data.get("isForeignKey"),
        "refClassCode": data.get("refClassCode"),
        "sourceColumn": _tooLong(
            {}, issues, loc, file, "sourceColumn", data.get("sourceColumn"), 100
        ),
        "unit": _tooLong({}, issues, loc, file, "unit", data.get("unit"), 50),
    }
    aliases = data.get("businessAliases")
    if aliases is not None:
        if len(aliases) > 20 or any(len(a) > 100 for a in aliases):
            issues.append(
                makeIssue(
                    "INVALID_FIELD", "businessAliases 最多 20 项且单项最长 100 字符",
                    loc=loc, file=file, field="businessAliases", value=aliases,
                    fixHint="精简业务别名列表",
                )
            )
            aliases = [a[:100] for a in aliases[:20]]
    out["businessAliases"] = aliases
    constraints = _validateConstraints(data.get("constraints"), loc, issues, file)
    out["constraints"] = constraints
    return out


def _validateJoinData(
    data: dict, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> dict[str, Any] | None:
    required = ("sourceClassCode", "targetClassCode")
    missing = False
    for name in required:
        if not data.get(name):
            issues.append(
                makeIssue(
                    "MISSING_REQUIRED_FIELD", f"join 缺少必填字段 {name}",
                    loc=loc, file=file, field=name,
                    fixHint="填写 join 两端类编码（sourceClassCode / targetClassCode）",
                )
            )
            missing = True
    srcCols = data.get("sourceColumns")
    tgtCols = data.get("targetColumns")
    if not srcCols:
        issues.append(
            makeIssue(
                "MISSING_REQUIRED_FIELD", "join 缺少 sourceColumns",
                loc=loc, file=file, field="sourceColumns",
                fixHint="填写源列（多个列用分号分隔）",
            )
        )
        missing = True
    if not tgtCols:
        issues.append(
            makeIssue(
                "MISSING_REQUIRED_FIELD", "join 缺少 targetColumns",
                loc=loc, file=file, field="targetColumns",
                fixHint="填写目标列（多个列用分号分隔）",
            )
        )
        missing = True
    if missing:
        return None
    if len(srcCols) != len(tgtCols):
        issues.append(
            makeIssue(
                "INVALID_FIELD", "sourceColumns 与 targetColumns 列数不一致",
                loc=loc, file=file, field="targetColumns",
                value=f"{len(srcCols)} vs {len(tgtCols)}",
                fixHint="按顺序一一配对，补/删列使两侧数量一致",
            )
        )
        return None
    joinType = data.get("joinType") or "INNER"
    if len(joinType) > 10:
        issues.append(
            makeIssue(
                "FIELD_TOO_LONG", "joinType 最长 10 字符",
                loc=loc, file=file, field="joinType", value=joinType,
                fixHint="如 INNER / LEFT / RIGHT",
            )
        )
        joinType = joinType[:10]
    relationType = data.get("relationType") or "foreign_key"
    if len(relationType) > 20:
        issues.append(
            makeIssue(
                "FIELD_TOO_LONG", "join relationType 最长 20 字符",
                loc=loc, file=file, field="relationType", value=relationType,
                fixHint="如 foreign_key / business",
            )
        )
        relationType = relationType[:20]
    return {
        "code": data.get("code"),
        "sourceClassCode": data["sourceClassCode"],
        "sourceColumns": list(srcCols),
        "targetClassCode": data["targetClassCode"],
        "targetColumns": list(tgtCols),
        "joinType": joinType,
        "relationType": relationType,
        "description": _tooLong(
            {}, issues, loc, file, "description", data.get("description"), 1000
        ),
    }


def _validateRelationData(
    data: dict, loc: SourceLocation, issues: list[TemplateIssue], file: str
) -> dict[str, Any] | None:
    missing = False
    for name in ("sourceClassCode", "targetClassCode", "relationType"):
        if not data.get(name):
            issues.append(
                makeIssue(
                    "MISSING_REQUIRED_FIELD", f"relation 缺少必填字段 {name}",
                    loc=loc, file=file, field=name,
                    fixHint="填写语义关系两端类编码与 relationType",
                )
            )
            missing = True
    if missing:
        return None
    relationType = data["relationType"]
    if relationType not in RELATION_TYPES:
        issues.append(
            makeIssue(
                "INVALID_RELATION_TYPE", f"非法语义关系类型 {relationType!r}",
                loc=loc, file=file, field="relationType", value=relationType,
                fixHint="取值：" + " / ".join(sorted(RELATION_TYPES)),
            )
        )
        return None
    if data["sourceClassCode"] == data["targetClassCode"]:
        issues.append(
            makeIssue(
                "SELF_RELATION", "不允许自环语义关系（源类与目标类相同）",
                loc=loc, file=file, field="targetClassCode",
                value=data["targetClassCode"],
                fixHint="把一端改为另一个已定义的类",
            )
        )
        return None
    return {
        "code": data.get("code"),
        "sourceClassCode": data["sourceClassCode"],
        "targetClassCode": data["targetClassCode"],
        "relationType": relationType,
        "description": _tooLong(
            {}, issues, loc, file, "description", data.get("description"), 1000
        ),
    }
