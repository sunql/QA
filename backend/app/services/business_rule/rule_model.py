"""V1.5 B 线 · RULE-01 · 业务规则与决策表 —— **类型、解析与校验**（纯函数，无 IO）。

安全边界（三条硬约束）
----------------------
1. **规则只判定不执行**：条件只有**封闭的运算符白名单**，没有任何表达式求值入口；
   求值器（``rule_evaluator``）只做标量比较，**永不**触碰 IO / 网络 / 外部动作
   （⇒ 规则不能催交、不能发消息、不能写回 ERP）。
2. **无权字段拒绝**：规则只能引用**受控字段目录**（:data:`FIELD_CATALOGS`）登记的
   字段；目录外字段一律拒绝。编辑与直接提交**共用本模块** ⇒ 两条路径行为一致。
3. **脚本表达式拒绝**：条件载荷只接受白名单键 + 标量值；任何 ``lambda`` / ``eval`` /
   函数调用 / SQL 片段 / 模板串形态一律拒绝。

冲突语义
--------
- **重复行**：同表内条件签名完全相同的两行 ⇒ 重复（阻止发布）。
- **同级冲突**：两行 **priority 相同**、结论不同、且**可同时成立**
  ⇒ 冲突（阻止发布）。不同优先级由优先级裁决，不算冲突。
- **区间重叠**：同一 ``code`` 的两个**已发布**版本有效期区间相交（左闭右开）
  ⇒ 重叠（阻止发布）。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dataclassField
from datetime import date
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Any

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

#: 受支持的字段类型。
RULE_FIELD_TYPES: tuple[str, ...] = ("boolean", "date", "number", "string")

#: 受支持的运算符（**封闭集合**；新增必须同时改白名单与类型矩阵）。
RULE_OPERATORS: tuple[str, ...] = (
    "between",
    "eq",
    "eq_field",
    "ge",
    "gt",
    "in",
    "is_not_null",
    "is_null",
    "le",
    "lt",
    "ne",
    "ne_field",
    "not_in",
)

#: **字段对字段**比较的运算符（``value`` 是另一个字段名，不是字面量）。
RULE_FIELD_OPERATORS: frozenset[str] = frozenset({"eq_field", "ne_field"})

#: 空值语义：``skip``（空值 ⇒ 条件不成立，默认）/ ``match``（空值 ⇒ 条件成立）。
RULE_NULL_POLICIES: tuple[str, ...] = ("match", "skip")

#: 规则集状态机。
RULE_SET_STATUSES: tuple[str, ...] = ("APPROVED", "ARCHIVED", "DRAFT", "PUBLISHED")

#: 决策表行的严重度（与既有 ``Severity`` 同名取值，便于展示）。
RULE_SEVERITIES: tuple[str, ...] = ("HIGH", "INFO", "LOW", "MEDIUM")

#: 需要「有序比较」的运算符（只对 number / date 开放）。
_ORDERED_OPERATORS: frozenset[str] = frozenset({"between", "ge", "gt", "le", "lt"})

#: 条件载荷允许的键（**白名单**；其它键一律按「脚本表达式」拒绝）。
CONDITION_KEYS: frozenset[str] = frozenset(
    {"field", "nullPolicy", "operator", "value", "valueTo"}
)

#: 决策表行允许的键。
ROW_KEYS: frozenset[str] = frozenset(
    {"conclusion", "explanation", "priority", "rowId", "severity", "whenAll", "whenAny"}
)

#: 规则集定义允许的键（**有效期区间由发布动作决定**，不在定义里写）。
TABLE_KEYS: frozenset[str] = frozenset(
    {
        "code",
        "defaultConclusion",
        "description",
        "domain",
        "fields",
        "name",
        "rows",
    }
)

#: 字段名必须是普通标识符（拒绝 ``__class__`` 之类）。
_FIELD_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")

#: 疑似脚本 / 表达式的片段（命中即拒绝）。
_SCRIPT_MARKERS: tuple[str, ...] = (
    "->",
    "=>",
    "``",
    "`",
    "()",
    "*/",
    "/*",
    "eval(",
    "exec(",
    "compile(",
    "import ",
    "lambda",
    "os.",
    "popen(",
    "select ",
    "subprocess",
    "system(",
    "while(",
    "with ",
)

#: 一行条件最多允许多少个 ``in`` / ``not_in`` 取值。
MAX_IN_VALUES = 64


# ---------------------------------------------------------------------------
# 受控字段目录（授权字段）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CatalogField:
    """目录字段声明。"""

    name: str
    type: str
    source: str
    nullable: bool = True
    description: str = ""


_PROCUREMENT_FIELDS: tuple[CatalogField, ...] = (
    CatalogField(
        "asOfDate",
        "date",
        "procurement.caliber.asOfDate",
        False,
        "口径基准日（工厂当地日期）",
    ),
    CatalogField(
        "authoritativeOutcome",
        "string",
        "procurement.caliber.classification",
        False,
        "权威口径的分类结论（逾期/未交/缺日期/已关闭/已结清）",
    ),
    CatalogField(
        "expectedDate",
        "date",
        "procurement.order.expectedDate",
        True,
        "承诺到货日",
    ),
    CatalogField(
        "lineStatus",
        "string",
        "procurement.order.lineStatus",
        True,
        "订单行状态",
    ),
    CatalogField(
        "openQty",
        "number",
        "procurement.caliber.openQty",
        True,
        "未交量（订购量 − 净收货，下限 0）",
    ),
    CatalogField(
        "orderQty",
        "number",
        "procurement.caliber.orderQty",
        True,
        "订购量",
    ),
    CatalogField(
        "orgCode",
        "string",
        "procurement.order.orgCode",
        True,
        "组织编码",
    ),
    CatalogField(
        "overdueDays",
        "number",
        "procurement.caliber.overdueDays",
        True,
        "逾期天数（口径给出）",
    ),
    CatalogField(
        "poNo",
        "string",
        "procurement.order.poNo",
        True,
        "订单号",
    ),
    CatalogField(
        "poLine",
        "number",
        "procurement.order.poLine",
        True,
        "订单行号",
    ),
    CatalogField(
        "receivedQty",
        "number",
        "procurement.caliber.netReceivedQty",
        True,
        "净收货量（含冲销扣减）",
    ),
    CatalogField(
        "supplierCode",
        "string",
        "procurement.order.supplierCode",
        True,
        "供应商编码",
    ),
    CatalogField(
        "unit",
        "string",
        "procurement.order.unit",
        True,
        "单位（不同单位不直接相加）",
    ),
)

_GENERIC_FIELDS: tuple[CatalogField, ...] = (
    CatalogField("flag", "boolean", "generic.flag", True, "布尔标记"),
    CatalogField("label", "string", "generic.label", True, "文本标记"),
    CatalogField("outcome", "string", "generic.outcome", False, "上游分类结论"),
    CatalogField("value", "number", "generic.value", True, "数值"),
)

#: **受控字段目录**：按领域分区。规则集声明 ``domain``，只能用本域登记的字段。
FIELD_CATALOGS: Mapping[str, Mapping[str, CatalogField]] = MappingProxyType(
    {
        "generic": MappingProxyType({item.name: item for item in _GENERIC_FIELDS}),
        "procurement": MappingProxyType(
            {item.name: item for item in _PROCUREMENT_FIELDS}
        ),
    }
)


def catalogField(domain: str, name: str) -> CatalogField | None:
    """取目录字段（未登记 ⇒ ``None``）。"""
    return FIELD_CATALOGS.get(domain, {}).get(name)


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RuleCondition:
    """单条条件（字段 + 运算符 + 取值 + 空值语义）。"""

    field: str
    operator: str
    value: Any = None
    valueTo: Any = None
    nullPolicy: str = "skip"

    def signature(self) -> str:
        """规范化签名（用于重复检测）。"""
        return "|".join(
            [
                self.field,
                self.operator,
                _sigValue(self.value),
                _sigValue(self.valueTo),
                self.nullPolicy,
            ]
        )


@dataclass(frozen=True)
class RuleRow:
    """决策表的一行（优先级 + 条件组合 + 结论 + 解释）。"""

    rowId: str
    priority: int
    whenAll: tuple[RuleCondition, ...] = ()
    whenAny: tuple[RuleCondition, ...] = ()
    conclusion: str = ""
    severity: str = "INFO"
    explanation: str = ""

    def branches(self) -> tuple[tuple[RuleCondition, ...], ...]:
        """把该行展开成**合取分支**（``whenAny`` 逐条分支；空 ⇒ 单分支）。"""
        base = tuple(self.whenAll)
        if not self.whenAny:
            return (base,)
        return tuple((*base, item) for item in self.whenAny)


@dataclass(frozen=True)
class RuleTable:
    """一张决策表（规则集的一个版本）。"""

    code: str
    name: str
    domain: str
    version: int
    fields: tuple[str, ...]
    rows: tuple[RuleRow, ...]
    defaultConclusion: str = "NO_MATCH"
    effectiveFrom: date | None = None
    effectiveTo: date | None = None
    description: str = ""


# ---------------------------------------------------------------------------
# 校验报告
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ValidationIssue:
    """一条校验问题。"""

    code: str
    severity: str  # error | conflict | warning
    message: str
    path: str = ""
    rowIds: tuple[str, ...] = ()

    def toDict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "path": self.path,
            "rowIds": list(self.rowIds),
            "severity": self.severity,
        }


@dataclass(frozen=True)
class ValidationReport:
    """校验报告。

    三级严重度
    ----------
    - ``error``：**硬错误**（无权字段 / 脚本表达式 / 类型不合法 / 区间不合法）
      ⇒ 建草稿、编辑、审批、发布**全部**拒绝；
    - ``conflict``：**冲突**（重复行 / 同级冲突）
      ⇒ 建草稿与编辑放行（草稿可以先存着改），但**审批与发布一律拒绝**
      （验收：「同级冲突阻止发布」）；
    - ``warning``：提示（死行 / 未知严重度）⇒ 不阻断。
    """

    issues: tuple[ValidationIssue, ...] = ()

    @property
    def hasBlocking(self) -> bool:
        """是否有**发布阻断**问题（error + conflict）。"""
        return any(issue.severity in ("error", "conflict") for issue in self.issues)

    @property
    def hasHardError(self) -> bool:
        """是否有**硬错误**（草稿 / 编辑 / 审批阶段就拒绝）。"""
        return any(issue.severity == "error" for issue in self.issues)

    @property
    def blockingIssues(self) -> tuple[ValidationIssue, ...]:
        return tuple(
            issue for issue in self.issues if issue.severity in ("error", "conflict")
        )

    def toDict(self) -> dict[str, Any]:
        return {
            "blocking": self.hasBlocking,
            "hasHardError": self.hasHardError,
            "issues": [issue.toDict() for issue in self.issues],
        }


# ---------------------------------------------------------------------------
# 取值规范化
# ---------------------------------------------------------------------------


def _sigValue(value: Any) -> str:
    if isinstance(value, (date, Decimal)):
        return str(value)
    return repr(value)


def _looksLikeScript(value: Any) -> bool:
    """是否疑似脚本 / 表达式（字符串形态）。"""
    if not isinstance(value, str):
        return False
    lowered = value.lower()
    return any(marker in lowered for marker in _SCRIPT_MARKERS)


def coerceValue(value: Any, fieldType: str) -> Any:
    """按字段类型规范化取值（失败抛 :class:`ValueError`）。"""
    if fieldType == "date":
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            try:
                return date.fromisoformat(value.strip())
            except ValueError as exc:
                raise ValueError(f"日期取值不合法：{value!r}") from exc
        raise ValueError(f"日期字段不接受 {type(value).__name__}")
    if fieldType == "number":
        if isinstance(value, bool):
            raise ValueError("数值字段不接受布尔值")
        if isinstance(value, Decimal):
            return value
        if isinstance(value, int):
            return Decimal(value)
        if isinstance(value, float):
            return Decimal(str(value))
        if isinstance(value, str):
            try:
                return Decimal(value.strip())
            except InvalidOperation as exc:
                raise ValueError(f"数值取值不合法：{value!r}") from exc
        raise ValueError(f"数值字段不接受 {type(value).__name__}")
    if fieldType == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise ValueError(f"布尔取值不合法：{value!r}")
    if fieldType == "string":
        if isinstance(value, str):
            return value
        raise ValueError(f"字符串字段不接受 {type(value).__name__}")
    raise ValueError(f"未知字段类型：{fieldType}")


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------


def parseCondition(raw: Any, *, domain: str, path: str) -> tuple[RuleCondition | None, list[ValidationIssue]]:
    """解析单条条件（返回 ``(条件, 问题列表)``）。"""
    issues: list[ValidationIssue] = []
    if not isinstance(raw, Mapping):
        return None, [
            ValidationIssue(
                code="CONDITION_NOT_OBJECT",
                severity="error",
                message="条件必须是对象",
                path=path,
            )
        ]
    unknown = sorted(set(raw) - CONDITION_KEYS)
    if unknown:
        return None, [
            ValidationIssue(
                code="SCRIPT_EXPRESSION_REJECTED",
                severity="error",
                message=(
                    "条件含不允许的键（疑似脚本表达式）：" + "、".join(unknown)
                ),
                path=path,
            )
        ]
    fieldName = raw.get("field")
    if not isinstance(fieldName, str) or not _FIELD_NAME_RE.match(fieldName):
        return None, [
            ValidationIssue(
                code="FIELD_NAME_INVALID",
                severity="error",
                message="条件字段名必须是普通标识符",
                path=path,
            )
        ]
    spec = catalogField(domain, fieldName)
    if spec is None:
        return None, [
            ValidationIssue(
                code="FIELD_NOT_AUTHORIZED",
                severity="error",
                message=f"字段 {fieldName} 不在 {domain} 领域的受控字段目录内",
                path=path,
            )
        ]
    operator = raw.get("operator")
    if operator not in RULE_OPERATORS:
        return None, [
            ValidationIssue(
                code="OPERATOR_NOT_ALLOWED",
                severity="error",
                message=f"运算符 {operator!r} 不在白名单内",
                path=path,
            )
        ]
    nullPolicy = raw.get("nullPolicy", "skip")
    if nullPolicy not in RULE_NULL_POLICIES:
        return None, [
            ValidationIssue(
                code="NULL_POLICY_NOT_ALLOWED",
                severity="error",
                message=f"空值语义 {nullPolicy!r} 不在白名单内",
                path=path,
            )
        ]
    if operator in _ORDERED_OPERATORS and spec.type not in ("date", "number"):
        return None, [
            ValidationIssue(
                code="OPERATOR_TYPE_MISMATCH",
                severity="error",
                message=f"字段 {fieldName}（{spec.type}）不支持有序比较 {operator}",
                path=path,
            )
        ]
    rawValue = raw.get("value")
    rawValueTo = raw.get("valueTo")
    if operator in RULE_FIELD_OPERATORS:
        otherField = rawValue
        otherSpec = (
            catalogField(domain, otherField)
            if isinstance(otherField, str)
            else None
        )
        if otherSpec is None:
            return None, [
                ValidationIssue(
                    code="FIELD_NOT_AUTHORIZED",
                    severity="error",
                    message=f"字段对字段比较引用了未登记字段：{otherField!r}",
                    path=path,
                )
            ]
        if otherSpec.type != spec.type:
            return None, [
                ValidationIssue(
                    code="OPERATOR_TYPE_MISMATCH",
                    severity="error",
                    message=(
                        f"字段对字段比较要求同类型：{fieldName}({spec.type}) "
                        f"≠ {otherField}({otherSpec.type})"
                    ),
                    path=path,
                )
            ]
        return (
            RuleCondition(
                field=fieldName,
                operator=operator,
                value=otherField,
                nullPolicy=nullPolicy,
            ),
            issues,
        )
    if operator in ("in", "not_in"):
        if not isinstance(rawValue, (list, tuple)) or not rawValue:
            return None, [
                ValidationIssue(
                    code="VALUE_SHAPE_INVALID",
                    severity="error",
                    message=f"运算符 {operator} 需要非空取值列表",
                    path=path,
                )
            ]
        if len(rawValue) > MAX_IN_VALUES:
            return None, [
                ValidationIssue(
                    code="VALUE_TOO_MANY",
                    severity="error",
                    message=f"取值列表不得超过 {MAX_IN_VALUES} 项",
                    path=path,
                )
            ]
    elif operator == "between":
        if rawValue is None or rawValueTo is None:
            return None, [
                ValidationIssue(
                    code="VALUE_SHAPE_INVALID",
                    severity="error",
                    message="运算符 between 需要 value 与 valueTo",
                    path=path,
                )
            ]
    elif operator in ("is_null", "is_not_null"):
        rawValue = None
        rawValueTo = None
    elif rawValue is None:
        return None, [
            ValidationIssue(
                code="VALUE_SHAPE_INVALID",
                severity="error",
                message=f"运算符 {operator} 需要 value",
                path=path,
            )
        ]
    if _looksLikeScript(rawValue) or _looksLikeScript(rawValueTo):
        return None, [
            ValidationIssue(
                code="SCRIPT_EXPRESSION_REJECTED",
                severity="error",
                message="条件取值疑似脚本 / 表达式，已拒绝",
                path=path,
            )
        ]
    try:
        value = (
            None
            if rawValue is None
            else _coerceMulti(rawValue, spec.type)
        )
        valueTo = (
            None
            if rawValueTo is None
            else _coerceMulti(rawValueTo, spec.type)
        )
    except ValueError as exc:
        return None, [
            ValidationIssue(
                code="VALUE_TYPE_MISMATCH",
                severity="error",
                message=str(exc),
                path=path,
            )
        ]
    return (
        RuleCondition(
            field=fieldName,
            operator=operator,
            value=value,
            valueTo=valueTo,
            nullPolicy=nullPolicy,
        ),
        issues,
    )


def _coerceMulti(value: Any, fieldType: str) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(coerceValue(item, fieldType) for item in value)
    return coerceValue(value, fieldType)


def parseRow(raw: Any, *, domain: str, path: str) -> tuple[RuleRow | None, list[ValidationIssue]]:
    """解析决策表的一行。"""
    issues: list[ValidationIssue] = []
    if not isinstance(raw, Mapping):
        return None, [
            ValidationIssue(
                code="ROW_NOT_OBJECT",
                severity="error",
                message="决策行必须是对象",
                path=path,
            )
        ]
    unknown = sorted(set(raw) - ROW_KEYS)
    if unknown:
        return None, [
            ValidationIssue(
                code="SCRIPT_EXPRESSION_REJECTED",
                severity="error",
                message="决策行含不允许的键（疑似脚本表达式）：" + "、".join(unknown),
                path=path,
            )
        ]
    rowId = raw.get("rowId")
    if not isinstance(rowId, str) or not rowId.strip():
        return None, [
            ValidationIssue(
                code="ROW_ID_INVALID",
                severity="error",
                message="决策行必须有 rowId",
                path=path,
            )
        ]
    priority = raw.get("priority", 100)
    if not isinstance(priority, int) or isinstance(priority, bool):
        return None, [
            ValidationIssue(
                code="PRIORITY_INVALID",
                severity="error",
                message="priority 必须是整数（数字小者优先）",
                path=f"{path}.{rowId}",
            )
        ]
    conclusion = raw.get("conclusion")
    if not isinstance(conclusion, str) or not conclusion.strip():
        return None, [
            ValidationIssue(
                code="CONCLUSION_INVALID",
                severity="error",
                message="决策行必须给出 conclusion",
                path=f"{path}.{rowId}",
            )
        ]
    severity = raw.get("severity", "INFO")
    if severity not in RULE_SEVERITIES:
        issues.append(
            ValidationIssue(
                code="SEVERITY_UNKNOWN",
                severity="warning",
                message=f"未知严重度 {severity!r}，按 INFO 处理",
                path=f"{path}.{rowId}",
            )
        )
        severity = "INFO"
    whenAll: list[RuleCondition] = []
    whenAny: list[RuleCondition] = []
    for key, bucket in (("whenAll", whenAll), ("whenAny", whenAny)):
        rawConditions = raw.get(key, [])
        if not isinstance(rawConditions, (list, tuple)):
            issues.append(
                ValidationIssue(
                    code="CONDITION_SHAPE_INVALID",
                    severity="error",
                    message=f"{key} 必须是数组",
                    path=f"{path}.{rowId}",
                )
            )
            continue
        for index, rawCondition in enumerate(rawConditions):
            condition, conditionIssues = parseCondition(
                rawCondition, domain=domain, path=f"{path}.{rowId}.{key}[{index}]"
            )
            issues.extend(conditionIssues)
            if condition is not None:
                bucket.append(condition)
    explanation = raw.get("explanation", "")
    if not isinstance(explanation, str):
        issues.append(
            ValidationIssue(
                code="EXPLANATION_INVALID",
                severity="error",
                message="explanation 必须是字符串",
                path=f"{path}.{rowId}",
            )
        )
        explanation = ""
    return (
        RuleRow(
            rowId=rowId,
            priority=priority,
            whenAll=tuple(whenAll),
            whenAny=tuple(whenAny),
            conclusion=conclusion.strip(),
            severity=severity,
            explanation=explanation,
        ),
        issues,
    )


def parseTable(
    raw: Any,
    *,
    version: int = 1,
    effectiveFrom: date | None = None,
    effectiveTo: date | None = None,
) -> tuple[RuleTable | None, ValidationReport]:
    """解析规则集定义（JSONB 载荷 ⇒ :class:`RuleTable` + 校验报告）。"""
    issues: list[ValidationIssue] = []
    if not isinstance(raw, Mapping):
        return None, ValidationReport(
            issues=(
                ValidationIssue(
                    code="TABLE_NOT_OBJECT",
                    severity="error",
                    message="规则集定义必须是对象",
                ),
            )
        )
    unknown = sorted(set(raw) - TABLE_KEYS)
    if unknown:
        return None, ValidationReport(
            issues=(
                ValidationIssue(
                    code="SCRIPT_EXPRESSION_REJECTED",
                    severity="error",
                    message="规则集含不允许的键（疑似脚本表达式）：" + "、".join(unknown),
                ),
            )
        )
    code = raw.get("code")
    if not isinstance(code, str) or not code.strip():
        issues.append(
            ValidationIssue(
                code="TABLE_CODE_INVALID", severity="error", message="规则集必须有 code"
            )
        )
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        issues.append(
            ValidationIssue(
                code="TABLE_NAME_INVALID", severity="error", message="规则集必须有 name"
            )
        )
    domain = raw.get("domain")
    if not isinstance(domain, str) or domain not in FIELD_CATALOGS:
        issues.append(
            ValidationIssue(
                code="TABLE_DOMAIN_INVALID",
                severity="error",
                message=f"规则集领域必须是 {sorted(FIELD_CATALOGS)} 之一",
            )
        )
    fieldsRaw = raw.get("fields", [])
    if not isinstance(fieldsRaw, (list, tuple)):
        issues.append(
            ValidationIssue(
                code="TABLE_FIELDS_INVALID",
                severity="error",
                message="fields 必须是数组",
            )
        )
        fieldsRaw = []
    fields: list[str] = []
    for name_ in fieldsRaw:
        if not isinstance(name_, str):
            issues.append(
                ValidationIssue(
                    code="TABLE_FIELDS_INVALID",
                    severity="error",
                    message="fields 只能包含字符串",
                )
            )
            continue
        fields.append(name_)
    rowsRaw = raw.get("rows", [])
    if not isinstance(rowsRaw, (list, tuple)):
        issues.append(
            ValidationIssue(
                code="TABLE_ROWS_INVALID", severity="error", message="rows 必须是数组"
            )
        )
        rowsRaw = []
    rows: list[RuleRow] = []
    for index, rawRow in enumerate(rowsRaw):
        row, rowIssues = parseRow(
            rawRow, domain=str(domain), path=f"rows[{index}]"
        )
        issues.extend(rowIssues)
        if row is not None:
            rows.append(row)
    defaultConclusion = raw.get("defaultConclusion", "NO_MATCH")
    if not isinstance(defaultConclusion, str) or not defaultConclusion.strip():
        issues.append(
            ValidationIssue(
                code="TABLE_DEFAULT_INVALID",
                severity="error",
                message="defaultConclusion 必须是非空字符串",
            )
        )
        defaultConclusion = "NO_MATCH"
    description = raw.get("description", "")
    if not isinstance(description, str):
        description = ""
    table = RuleTable(
        code=str(code or "").strip(),
        name=str(name or "").strip(),
        domain=str(domain),
        version=version,
        fields=tuple(fields),
        rows=tuple(rows),
        defaultConclusion=str(defaultConclusion).strip(),
        effectiveFrom=effectiveFrom,
        effectiveTo=effectiveTo,
        description=description,
    )
    issues.extend(validateTable(table).issues)
    return table, ValidationReport(issues=tuple(issues))


# ---------------------------------------------------------------------------
# 校验：字段授权 / 重复 / 同级冲突 / 区间
# ---------------------------------------------------------------------------


def validateTable(table: RuleTable) -> ValidationReport:
    """校验规则集（授权字段、字段声明、重复行、同级冲突）。"""
    issues: list[ValidationIssue] = []
    catalog = FIELD_CATALOGS.get(table.domain, {})
    for fieldName in table.fields:
        if fieldName not in catalog:
            issues.append(
                ValidationIssue(
                    code="FIELD_NOT_AUTHORIZED",
                    severity="error",
                    message=f"字段 {fieldName} 不在 {table.domain} 领域的受控字段目录内",
                    path="fields",
                )
            )
    seenRowIds: set[str] = set()
    for row in table.rows:
        if row.rowId in seenRowIds:
            issues.append(
                ValidationIssue(
                    code="ROW_ID_DUPLICATED",
                    severity="error",
                    message=f"决策行 rowId 重复：{row.rowId}",
                    path="rows",
                    rowIds=(row.rowId,),
                )
            )
        seenRowIds.add(row.rowId)
    issues.extend(_duplicateIssues(table))
    issues.extend(_priorityConflictIssues(table))
    if (
        table.effectiveFrom is not None
        and table.effectiveTo is not None
        and table.effectiveTo <= table.effectiveFrom
    ):
        issues.append(
            ValidationIssue(
                code="VALIDITY_RANGE_INVALID",
                severity="error",
                message="有效期终点必须晚于起点（左闭右开）",
                path="effectiveTo",
            )
        )
    return ValidationReport(issues=tuple(issues))


def _rowSignature(row: RuleRow) -> str:
    parts = sorted(item.signature() for item in row.whenAll)
    anyParts = sorted(item.signature() for item in row.whenAny)
    return "ALL[" + ";".join(parts) + "]|ANY[" + ";".join(anyParts) + "]"


def _duplicateIssues(table: RuleTable) -> list[ValidationIssue]:
    """重复检测：条件完全相同 ⇒ 冗余（error）；条件相同但结论不同 ⇒ 死行（warning）。"""
    buckets: dict[str, list[RuleRow]] = {}
    for row in table.rows:
        buckets.setdefault(_rowSignature(row), []).append(row)
    issues: list[ValidationIssue] = []
    for rows in buckets.values():
        if len(rows) < 2:
            continue
        rowIds = tuple(sorted(row.rowId for row in rows))
        conclusions = {row.conclusion for row in rows}
        if len(conclusions) == 1:
            issues.append(
                ValidationIssue(
                    code="ROW_DUPLICATED",
                    severity="conflict",
                    message="条件与结论完全相同的决策行重复：" + "、".join(rowIds),
                    path="rows",
                    rowIds=rowIds,
                )
            )
        else:
            issues.append(
                ValidationIssue(
                    code="ROW_SHADOWED",
                    severity="warning",
                    message=(
                        "条件相同但结论不同的决策行（高优先级者生效，低优先级者永不命中）："
                        + "、".join(rowIds)
                    ),
                    path="rows",
                    rowIds=rowIds,
                )
            )
    return issues


def _priorityConflictIssues(table: RuleTable) -> list[ValidationIssue]:
    """同级冲突：同 priority、结论不同、且**可同时成立**。"""
    issues: list[ValidationIssue] = []
    byPriority: dict[int, list[RuleRow]] = {}
    for row in table.rows:
        byPriority.setdefault(row.priority, []).append(row)
    for priority, rows in sorted(byPriority.items()):
        for index, left in enumerate(rows):
            for right in rows[index + 1 :]:
                if left.conclusion == right.conclusion:
                    continue
                if not rowsCanCoOccur(left, right):
                    continue
                issues.append(
                    ValidationIssue(
                        code="PRIORITY_CONFLICT",
                        severity="conflict",
                        message=(
                            f"同优先级 {priority} 的两条决策行结论相反"
                            f"（{left.rowId}={left.conclusion} / "
                            f"{right.rowId}={right.conclusion}）且可同时成立"
                        ),
                        path="rows",
                        rowIds=(left.rowId, right.rowId),
                    )
                )
    return issues


# ---------------------------------------------------------------------------
# 冲突求解（可同时成立判定）
# ---------------------------------------------------------------------------


@dataclass
class _Bounds:
    """单字段的取值约束（用于判定两条条件能否同时成立）。"""

    mustBeNull: bool = False
    mustNotBeNull: bool = False
    points: set[Any] | None = None
    excluded: set[Any] = dataclassField(default_factory=set)
    lower: Any = None
    lowerInclusive: bool = False
    upper: Any = None
    upperInclusive: bool = False
    bounded: bool = False

    def hasValueRequirement(self) -> bool:
        return self.points is not None or self.bounded or bool(self.excluded)


def _boundsOf(condition: RuleCondition) -> _Bounds:
    bounds = _Bounds()
    operator = condition.operator
    if operator in RULE_FIELD_OPERATORS:
        # 字段对字段比较跨字段 ⇒ 单字段约束无法表达 ⇒ 不参与矛盾推导
        # （保守：宁可多报冲突，也不漏报）。
        return bounds
    if operator == "is_null":
        bounds.mustBeNull = True
        return bounds
    if operator == "is_not_null":
        bounds.mustNotBeNull = True
        return bounds
    if operator == "eq":
        bounds.points = {condition.value}
    elif operator == "ne":
        bounds.excluded = {condition.value}
    elif operator == "in":
        bounds.points = set(condition.value or ())
    elif operator == "not_in":
        bounds.excluded = set(condition.value or ())
    elif operator == "lt":
        bounds.lower, bounds.lowerInclusive, bounds.bounded = condition.value, False, True
    elif operator == "le":
        bounds.lower, bounds.lowerInclusive, bounds.bounded = condition.value, True, True
    elif operator == "gt":
        bounds.upper, bounds.upperInclusive, bounds.bounded = condition.value, False, True
    elif operator == "ge":
        bounds.upper, bounds.upperInclusive, bounds.bounded = condition.value, True, True
    elif operator == "between":
        bounds.lower, bounds.lowerInclusive, bounds.bounded = condition.value, True, True
        bounds.upper, bounds.upperInclusive = condition.valueTo, True
    return bounds


def _mergeBounds(left: _Bounds, right: _Bounds) -> bool:
    """合并两个约束；返回 ``False`` ⇒ 矛盾（不可能同时成立）。"""
    if left.mustBeNull and right.mustNotBeNull:
        return False
    if right.mustBeNull and left.mustNotBeNull:
        return False
    if left.mustBeNull and right.hasValueRequirement():
        return False
    if right.mustBeNull and left.hasValueRequirement():
        return False
    if left.mustNotBeNull and right.mustNotBeNull:
        pass
    merged = _Bounds(
        mustBeNull=left.mustBeNull or right.mustBeNull,
        mustNotBeNull=left.mustNotBeNull or right.mustNotBeNull,
        excluded=left.excluded | right.excluded,
    )
    if left.points is not None and right.points is not None:
        merged.points = left.points & right.points
        if not merged.points:
            return False
    elif left.points is not None:
        merged.points = set(left.points)
    elif right.points is not None:
        merged.points = set(right.points)
    merged.lower, merged.lowerInclusive = _maxLower(left, right)
    merged.upper, merged.upperInclusive = _minUpper(left, right)
    merged.bounded = left.bounded or right.bounded
    if merged.bounded and merged.lower is not None and merged.upper is not None:
        if merged.lower > merged.upper:
            return False
        if merged.lower == merged.upper and not (
            merged.lowerInclusive and merged.upperInclusive
        ):
            return False
    if merged.points is not None and merged.excluded:
        merged.points = merged.points - merged.excluded
        if not merged.points:
            return False
    if merged.points is not None and merged.bounded:
        feasible = [
            point
            for point in merged.points
            if _withinBounds(point, merged)
        ]
        if not feasible:
            return False
    return True


def _maxLower(
    left: _Bounds, right: _Bounds
) -> tuple[Any, bool]:
    if left.lower is None:
        return right.lower, right.lowerInclusive
    if right.lower is None:
        return left.lower, left.lowerInclusive
    if left.lower > right.lower:
        return left.lower, left.lowerInclusive
    if right.lower > left.lower:
        return right.lower, right.lowerInclusive
    return left.lower, left.lowerInclusive and right.lowerInclusive


def _minUpper(left: _Bounds, right: _Bounds) -> tuple[Any, bool]:
    if left.upper is None:
        return right.upper, right.upperInclusive
    if right.upper is None:
        return left.upper, left.upperInclusive
    if left.upper < right.upper:
        return left.upper, left.upperInclusive
    if right.upper < left.upper:
        return right.upper, right.upperInclusive
    return left.upper, left.upperInclusive and right.upperInclusive


def _withinBounds(point: Any, bounds: _Bounds) -> bool:
    if bounds.lower is not None:
        if bounds.lowerInclusive:
            if point < bounds.lower:
                return False
        elif point <= bounds.lower:
            return False
    if bounds.upper is not None:
        if bounds.upperInclusive:
            if point > bounds.upper:
                return False
        elif point >= bounds.upper:
            return False
    return True


def _branchCompatible(
    left: Sequence[RuleCondition], right: Sequence[RuleCondition]
) -> bool:
    """两个合取分支能否同时成立（按字段合并约束）。"""
    perField: dict[str, _Bounds] = {}
    for condition in (*left, *right):
        bounds = _boundsOf(condition)
        current = perField.get(condition.field)
        if current is None:
            perField[condition.field] = bounds
            continue
        merged = _mergeBounds(current, bounds)
        if not merged:
            return False
        perField[condition.field] = merged
    return True


def rowsCanCoOccur(left: RuleRow, right: RuleRow) -> bool:
    """两行是否可能在同一事实上同时成立。"""
    for leftBranch in left.branches():
        for rightBranch in right.branches():
            if _branchCompatible(leftBranch, rightBranch):
                return True
    return False


# ---------------------------------------------------------------------------
# 有效期区间
# ---------------------------------------------------------------------------


def validityOverlaps(
    leftFrom: date | None,
    leftTo: date | None,
    rightFrom: date | None,
    rightTo: date | None,
) -> bool:
    """两个有效期区间是否相交（左闭右开；空端点 = 无限）。"""
    leftEnd = leftTo or date.max
    rightEnd = rightTo or date.max
    leftStart = leftFrom or date.min
    rightStart = rightFrom or date.min
    return leftStart < rightEnd and rightStart < leftEnd


def containsInstant(
    start: date | None, end: date | None, moment: date
) -> bool:
    """时刻是否落在区间内（左闭右开；空端点 = 无限）。"""
    if start is not None and moment < start:
        return False
    return not (end is not None and moment >= end)
