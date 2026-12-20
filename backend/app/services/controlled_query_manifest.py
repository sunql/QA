"""C4 受控查询的 manifest 解析 / 条件校验（P1-04 · V1.4）。

拆自 ``controlled_query_compiler``（文件规模治理）：只做**只读解析与校验**
（纯函数，零 IO），不组装最终 DTO。核心口径：

- 语义事实只来自**已发布快照 manifest**（类 / 属性 / JOIN / 指标 / 业务对象 /
  源绑定 / 域），不回查治理表；
- 非法关联 / 非法值一律 fail-closed（``c4_*`` 稳定原因码）；
- 组织作用域由服务端 ``ActorScope`` 推导，请求 ``orgCodes`` 只能收窄。
"""

from __future__ import annotations

import re
from collections import deque
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

from app.domain.controlled_query_schemas import (
    C4_MAX_CONDITIONS,
    C4_MAX_DIMENSIONS,
    C4_MAX_KEY_PROPERTIES,
    C4_OPERATORS,
    C4_ORG_PROPERTY_CANDIDATES,
    C4_REASON_CONDITION_INVALID,
    C4_REASON_CONDITION_VALUE_INVALID,
    C4_REASON_DIMENSION_INVALID,
    C4_REASON_INVALID_REQUEST,
    C4_REASON_OBJECT_NOT_FOUND,
    C4_REASON_OBJECT_NOT_QUERYABLE,
    C4_REASON_ORG_FORBIDDEN,
    C4_REASON_PROPERTY_NOT_BOUND,
    C4_REASON_PROPERTY_NOT_IN_CLASS,
    C4_REASON_SOURCE_AMBIGUOUS,
    C4_REASON_SOURCE_NOT_ALLOWED,
    C4_REASON_SOURCE_NOT_BOUND,
    C4_REASON_SUBJECT_UNRESOLVED,
    ActorScope,
    ControlledCondition,
    ControlledQueryForbiddenError,
    ControlledQueryInvalidError,
    ControlledQueryRequest,
    isNumericDataType,
)

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_$#]*$")


def listOfDicts(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


class ManifestView:
    """一份发布快照 manifest 的只读索引。"""

    def __init__(self, manifest: Mapping[str, Any]) -> None:
        self.manifest = manifest
        self.classes = {
            cls["className"]: cls
            for cls in listOfDicts(manifest.get("classes"))
            if isinstance(cls.get("className"), str)
        }
        self.metrics = {
            metric["metricName"]: metric
            for metric in listOfDicts(manifest.get("metrics"))
            if isinstance(metric.get("metricName"), str)
        }
        self.kpis = listOfDicts(manifest.get("kpis"))
        self.businessObjects = {
            bo["code"]: bo
            for bo in listOfDicts(manifest.get("businessObjects"))
            if isinstance(bo.get("code"), str)
        }
        self.domains = {
            domain["code"]: domain
            for domain in listOfDicts(manifest.get("domains"))
            if isinstance(domain.get("code"), str)
        }
        self._propertyCache: dict[str, dict[str, dict[str, Any]]] = {}

    def propertiesOf(self, className: str) -> dict[str, dict[str, Any]]:
        """类属性表（含父类继承；子类同名属性覆盖父类）。"""
        cached = self._propertyCache.get(className)
        if cached is not None:
            return cached
        result: dict[str, dict[str, Any]] = {}
        seen: set[str] = set()
        current: str | None = className
        while current and current in self.classes and current not in seen:
            seen.add(current)
            for prop in listOfDicts(self.classes[current].get("properties")):
                propName = prop.get("propertyName")
                if isinstance(propName, str) and propName not in result:
                    result[propName] = prop
            parent = self.classes[current].get("parentClassName")
            current = parent if isinstance(parent, str) else None
        self._propertyCache[className] = result
        return result

    def reachableClasses(self, className: str) -> set[str]:
        """对象类 + 祖先 + 沿 JOIN 双向可达的类集合。"""
        roots = _ancestorChain(className, self.classes)
        adjacency: dict[str, set[str]] = {}
        for join in listOfDicts(self.manifest.get("joins")):
            source = join.get("sourceClassName")
            target = join.get("targetClassName")
            if isinstance(source, str) and isinstance(target, str):
                adjacency.setdefault(source, set()).add(target)
                adjacency.setdefault(target, set()).add(source)
        reachable = set(roots)
        queue = deque(roots)
        while queue:
            node = queue.popleft()
            for neighbour in adjacency.get(node, ()):
                if neighbour in self.classes and neighbour not in reachable:
                    reachable.add(neighbour)
                    queue.append(neighbour)
        return reachable


def _ancestorChain(
    className: str, classes: Mapping[str, Mapping[str, Any]]
) -> set[str]:
    roots: set[str] = set()
    current: str | None = className
    while current and current in classes and current not in roots:
        roots.add(current)
        parent = classes[current].get("parentClassName")
        current = parent if isinstance(parent, str) else None
    return roots


def requireObject(
    request: ControlledQueryRequest, view: ManifestView
) -> tuple[dict[str, Any], str]:
    """解析业务对象 → (对象条目, 头类名)；未绑定 / 主域停用 ⇒ 不可查询。"""
    objectCode = (request.object_code or "").strip()
    if not objectCode:
        raise ControlledQueryInvalidError(
            C4_REASON_OBJECT_NOT_FOUND,
            "objectCode 不能为空",
            field="objectCode",
        )
    bo = view.businessObjects.get(objectCode)
    if bo is None:
        raise ControlledQueryInvalidError(
            C4_REASON_OBJECT_NOT_FOUND,
            f"语义发布快照中不存在业务对象 {objectCode!r}",
            field="objectCode",
        )
    headerClassName = bo.get("headerClassName")
    if not isinstance(headerClassName, str) or headerClassName not in view.classes:
        raise ControlledQueryInvalidError(
            C4_REASON_OBJECT_NOT_QUERYABLE,
            "业务对象未绑定有效头类，不可进入运行态编译",
        )
    headerClass = view.classes[headerClassName]
    sourceTable = headerClass.get("sourceTable")
    if not isinstance(sourceTable, str) or not sourceTable.strip():
        raise ControlledQueryInvalidError(
            C4_REASON_OBJECT_NOT_QUERYABLE,
            "业务对象头类未绑定源表，不可查询",
        )
    primaryDomain = bo.get("primaryDomainCode")
    domain = view.domains.get(primaryDomain) if isinstance(primaryDomain, str) else None
    if domain is None or not bool(domain.get("enabled")):
        raise ControlledQueryInvalidError(
            C4_REASON_OBJECT_NOT_QUERYABLE,
            "业务对象主域不存在或未启用，不可查询",
        )
    return bo, headerClassName


def isSafeTableName(value: str) -> bool:
    return all(_IDENTIFIER_RE.fullmatch(segment) for segment in value.split("."))


def sourceKeyOf(datasourceName: str, schemaName: str, sourceTable: str) -> str:
    table = f"{schemaName}.{sourceTable}" if schemaName else sourceTable
    return f"{datasourceName}:{table}"


def _selectBaseBinding(headerClassName: str, view: ManifestView) -> dict[str, Any]:
    bindings = [
        binding
        for binding in listOfDicts(view.manifest.get("sourceBindings"))
        if binding.get("className") == headerClassName
    ]
    base = [
        binding
        for binding in bindings
        if str(binding.get("bindingRole") or "").upper() == "BASE"
    ]
    candidates = base or bindings
    if not candidates:
        raise ControlledQueryInvalidError(
            C4_REASON_SOURCE_NOT_BOUND,
            "对象头类没有已确认生效的源绑定，无法生成受控查询",
        )
    if len(candidates) > 1:
        raise ControlledQueryInvalidError(
            C4_REASON_SOURCE_AMBIGUOUS,
            "对象头类存在多条生效源绑定，口径不唯一",
        )
    return candidates[0]


def _assertRequestedSource(
    requested: str | None,
    *,
    datasourceName: str,
    schemaName: str,
    sourceTable: str,
    sourceKey: str,
) -> None:
    if requested is None:
        return
    allowedSources = {
        datasourceName,
        sourceTable,
        f"{schemaName}.{sourceTable}" if schemaName else sourceTable,
        sourceKey,
    }
    if str(requested).strip() not in allowedSources:
        raise ControlledQueryInvalidError(
            C4_REASON_SOURCE_NOT_ALLOWED,
            "请求声明的来源不是服务端解析出的允许来源",
            field="source",
        )


def resolveBinding(
    request: ControlledQueryRequest,
    headerClassName: str,
    view: ManifestView,
) -> tuple[dict[str, Any], str, dict[str, dict[str, Any]]]:
    """解析服务端确定的源绑定 + 属性绑定映射（不信任请求声明的来源）。"""
    binding = _selectBaseBinding(headerClassName, view)
    datasourceName = binding.get("datasourceName")
    sourceTable = binding.get("sourceTable")
    schemaName = str(binding.get("schemaName") or "")
    if (
        not isinstance(datasourceName, str)
        or not datasourceName.strip()
        or not isinstance(sourceTable, str)
        or not sourceTable.strip()
        or not isSafeTableName(sourceTable)
        or (schemaName and not isSafeTableName(schemaName))
    ):
        raise ControlledQueryInvalidError(
            C4_REASON_SOURCE_NOT_BOUND,
            "源绑定缺少合法的数据源 / 表名",
        )
    sourceKey = sourceKeyOf(str(datasourceName), schemaName, sourceTable)
    _assertRequestedSource(
        request.source,
        datasourceName=str(datasourceName),
        schemaName=schemaName,
        sourceTable=sourceTable,
        sourceKey=sourceKey,
    )
    columns = _bindingColumns(binding)
    enriched = dict(binding)
    enriched["_sourceKey"] = sourceKey
    enriched["_schemaName"] = schemaName
    enriched["_sourceTable"] = sourceTable
    enriched["_datasourceName"] = str(datasourceName)
    return enriched, sourceKey, columns


def _bindingColumns(binding: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    columns: dict[str, dict[str, Any]] = {}
    for prop in listOfDicts(binding.get("properties")):
        propName = prop.get("propertyName")
        sourceColumn = prop.get("sourceColumn")
        if not isinstance(propName, str) or not propName:
            continue
        if not isinstance(sourceColumn, str) or not _IDENTIFIER_RE.fullmatch(sourceColumn):
            raise ControlledQueryInvalidError(
                C4_REASON_SOURCE_NOT_BOUND,
                "源绑定的列映射非法",
            )
        if propName in columns:
            raise ControlledQueryInvalidError(
                C4_REASON_SOURCE_AMBIGUOUS,
                "源绑定存在重复的属性映射",
            )
        columns[propName] = {
            "sourceColumn": sourceColumn,
            "keyOrdinal": prop.get("keyOrdinal"),
        }
    return columns


def resolveOrgScope(
    requested: Sequence[str], actor: ActorScope
) -> tuple[str, ...] | None:
    """服务端组织作用域（请求里的 orgCodes 只能收窄）。"""
    if actor.userId is None:
        raise ControlledQueryForbiddenError(
            C4_REASON_SUBJECT_UNRESOLVED, "主体不可解析，拒绝受控查询"
        )
    cleaned: list[str] = []
    for raw in requested:
        code = str(raw).strip()
        if not code:
            raise ControlledQueryInvalidError(
                C4_REASON_INVALID_REQUEST,
                "orgCodes 不允许空项",
                field="orgCodes",
            )
        cleaned.append(code)
    requestedSet = sorted(set(cleaned))
    if actor.isAdmin:
        return tuple(requestedSet) if requestedSet else None
    allowed = tuple(
        sorted({str(code).strip() for code in actor.departmentCodes if str(code).strip()})
    )
    if not allowed:
        raise ControlledQueryForbiddenError(
            C4_REASON_ORG_FORBIDDEN,
            "当前主体没有可用组织，拒绝受控查询",
        )
    if requestedSet:
        allowedSet = set(allowed)
        if any(code not in allowedSet for code in requestedSet):
            raise ControlledQueryForbiddenError(
                C4_REASON_ORG_FORBIDDEN,
                "请求组织超出当前主体可见组织范围",
            )
        return tuple(requestedSet)
    return allowed


def validatePropertyRef(
    name: str,
    *,
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
    field: str,
) -> dict[str, Any]:
    propName = (name or "").strip()
    if not propName or propName not in properties:
        raise ControlledQueryInvalidError(
            C4_REASON_PROPERTY_NOT_IN_CLASS,
            f"属性 {propName!r} 不属于对象头类",
            field=field,
        )
    if propName not in columns:
        raise ControlledQueryInvalidError(
            C4_REASON_PROPERTY_NOT_BOUND,
            f"属性 {propName!r} 在发布绑定里没有物理列",
            field=field,
        )
    return properties[propName]


def validateDimensions(
    names: Sequence[str],
    *,
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
) -> list[str]:
    if len(names) > C4_MAX_DIMENSIONS:
        raise ControlledQueryInvalidError(
            C4_REASON_DIMENSION_INVALID,
            f"dimensions 数量不得超过 {C4_MAX_DIMENSIONS}",
            field="dimensions",
        )
    cleaned: list[str] = []
    for raw in names:
        name = str(raw).strip()
        if not name:
            raise ControlledQueryInvalidError(
                C4_REASON_DIMENSION_INVALID,
                "dimensions 不允许空项",
                field="dimensions",
            )
        validatePropertyRef(
            name, properties=properties, columns=columns, field="dimensions"
        )
        if name in cleaned:
            raise ControlledQueryInvalidError(
                C4_REASON_DIMENSION_INVALID,
                "dimensions 不允许重复",
                field="dimensions",
            )
        cleaned.append(name)
    return cleaned


def assertConditionsWithinLimit(request: ControlledQueryRequest) -> None:
    if len(request.conditions) > C4_MAX_CONDITIONS:
        raise ControlledQueryInvalidError(
            C4_REASON_INVALID_REQUEST,
            f"conditions 数量不得超过 {C4_MAX_CONDITIONS}",
            field="conditions",
        )


def _isScalar(value: Any) -> bool:
    return isinstance(value, (str, int, float, bool))


def _parseDecimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def validateScalarAgainstProperty(
    propName: str, prop: dict[str, Any], value: Any
) -> None:
    if not _isScalar(value):
        raise ControlledQueryInvalidError(
            C4_REASON_CONDITION_VALUE_INVALID,
            f"属性 {propName!r} 的条件值必须为标量",
        )
    if isNumericDataType(prop.get("dataType")):
        _checkNumericBounds(propName, prop, value)
    allowedValues = prop.get("allowedValues")
    if (
        isinstance(allowedValues, list)
        and allowedValues
        and str(value) not in {str(item) for item in allowedValues}
    ):
        raise ControlledQueryInvalidError(
            C4_REASON_CONDITION_VALUE_INVALID,
            f"属性 {propName!r} 的条件值不在值域内",
        )
    pattern = prop.get("regexPattern")
    if isinstance(pattern, str) and pattern:
        try:
            matched = re.fullmatch(pattern, str(value)) is not None
        except re.error:
            matched = False
        if not matched:
            raise ControlledQueryInvalidError(
                C4_REASON_CONDITION_VALUE_INVALID,
                f"属性 {propName!r} 的条件值不满足正则约束",
            )


def _checkNumericBounds(
    propName: str, prop: dict[str, Any], value: Any
) -> None:
    parsed = _parseDecimal(value)
    if parsed is None:
        raise ControlledQueryInvalidError(
            C4_REASON_CONDITION_VALUE_INVALID,
            f"属性 {propName!r} 的条件值不是合法数值",
        )
    minValue = prop.get("minValue")
    maxValue = prop.get("maxValue")
    if minValue is not None:
        bound = _parseDecimal(minValue)
        if bound is not None and parsed < bound:
            raise ControlledQueryInvalidError(
                C4_REASON_CONDITION_VALUE_INVALID,
                f"属性 {propName!r} 的条件值低于下界",
            )
    if maxValue is not None:
        bound = _parseDecimal(maxValue)
        if bound is not None and parsed > bound:
            raise ControlledQueryInvalidError(
                C4_REASON_CONDITION_VALUE_INVALID,
                f"属性 {propName!r} 的条件值高于上界",
            )


def normalizeCondition(
    condition: ControlledCondition,
    *,
    index: int,
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    operator = str(condition.operator or "").strip().upper()
    if operator not in C4_OPERATORS:
        raise ControlledQueryInvalidError(
            C4_REASON_CONDITION_INVALID,
            f"conditions[{index}] 的算子不受支持",
            field=f"conditions[{index}].operator",
        )
    propName = str(condition.property).strip()
    prop = validatePropertyRef(
        propName,
        properties=properties,
        columns=columns,
        field=f"conditions[{index}].property",
    )
    value = condition.value
    values = list(condition.values or [])
    if operator in ("IS_NULL", "IS_NOT_NULL"):
        if value is not None or values:
            raise ControlledQueryInvalidError(
                C4_REASON_CONDITION_INVALID,
                f"conditions[{index}] 的 {operator} 不接受取值",
            )
        return {"property": propName, "operator": operator, "value": None, "values": []}
    if operator in ("IN", "NOT_IN"):
        return _normalizeListCondition(
            index, propName, operator, prop, value, values
        )
    if operator == "BETWEEN":
        return _normalizeBetweenCondition(index, propName, prop, value, values)
    return _normalizeScalarCondition(
        index, propName, operator, prop, value, values
    )


def _normalizeScalarCondition(
    index: int,
    propName: str,
    operator: str,
    prop: dict[str, Any],
    value: Any,
    values: list[Any],
) -> dict[str, Any]:
    if value is None or values:
        raise ControlledQueryInvalidError(
            C4_REASON_CONDITION_INVALID,
            f"conditions[{index}] 的 {operator} 需要单一 value",
        )
    if operator in ("LIKE", "CONTAINS") and not isinstance(value, str):
        raise ControlledQueryInvalidError(
            C4_REASON_CONDITION_VALUE_INVALID,
            f"conditions[{index}] 的 {operator} 取值必须为字符串",
        )
    validateScalarAgainstProperty(propName, prop, value)
    return {
        "property": propName,
        "operator": operator,
        "value": value,
        "values": [],
    }


def _normalizeListCondition(
    index: int,
    propName: str,
    operator: str,
    prop: dict[str, Any],
    value: Any,
    values: list[Any],
) -> dict[str, Any]:
    if not values or value is not None:
        raise ControlledQueryInvalidError(
            C4_REASON_CONDITION_INVALID,
            f"conditions[{index}] 的 {operator} 需要非空 values",
        )
    for item in values:
        validateScalarAgainstProperty(propName, prop, item)
    return {
        "property": propName,
        "operator": operator,
        "value": None,
        "values": values,
    }


def _normalizeBetweenCondition(
    index: int,
    propName: str,
    prop: dict[str, Any],
    value: Any,
    values: list[Any],
) -> dict[str, Any]:
    if len(values) != 2 or value is not None:
        raise ControlledQueryInvalidError(
            C4_REASON_CONDITION_INVALID,
            f"conditions[{index}] 的 BETWEEN 需要恰好两个 values",
        )
    for item in values:
        validateScalarAgainstProperty(propName, prop, item)
    if isNumericDataType(prop.get("dataType")):
        low, high = _parseDecimal(values[0]), _parseDecimal(values[1])
        if low is None or high is None or low > high:
            raise ControlledQueryInvalidError(
                C4_REASON_CONDITION_VALUE_INVALID,
                f"conditions[{index}] 的 BETWEEN 上下界非法",
            )
    return {
        "property": propName,
        "operator": "BETWEEN",
        "value": None,
        "values": values,
    }


def resolveOrgProperty(columns: dict[str, dict[str, Any]]) -> str | None:
    upperToName = {name.upper(): name for name in columns}
    for candidate in C4_ORG_PROPERTY_CANDIDATES:
        if candidate in upperToName:
            return upperToName[candidate]
    return None


def bindingKeyProperties(
    columns: dict[str, dict[str, Any]],
    properties: dict[str, dict[str, Any]],
) -> list[str]:
    ordered: list[tuple[int, str]] = []
    for name, entry in columns.items():
        ordinal = entry.get("keyOrdinal")
        if isinstance(ordinal, int) and not isinstance(ordinal, bool):
            ordered.append((ordinal, name))
    if ordered:
        ordered.sort()
        return [name for _ordinal, name in ordered][:C4_MAX_KEY_PROPERTIES]
    fallback = sorted(
        name
        for name, prop in properties.items()
        if bool(prop.get("isPrimaryKey")) and name in columns
    )
    return fallback[:C4_MAX_KEY_PROPERTIES]
