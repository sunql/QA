"""C4 受控查询的指标 / 粒度 / 时间 / 分页 / 实例键校验（P1-04 · V1.4）。

拆自 ``controlled_query_compiler``（文件规模治理）：纯函数、零 IO；
时间窗「左闭右开 + 近 N 月」复用 ``procurement_query_utils.monthsBackWindow``。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any
from urllib.parse import quote

from app.domain.controlled_query_schemas import (
    C4_GRAIN_UNITS,
    C4_MAX_METRICS,
    C4_MAX_OFFSET,
    C4_MAX_PAGE_SIZE,
    C4_REASON_GRAIN_PROPERTY_INVALID,
    C4_REASON_GRAIN_UNSUPPORTED,
    C4_REASON_INSTANCE_KEY_AMBIGUOUS,
    C4_REASON_INSTANCE_KEY_INCOMPLETE,
    C4_REASON_INVALID_REQUEST,
    C4_REASON_METRIC_CLASS_MISMATCH,
    C4_REASON_METRIC_NOT_FOUND,
    C4_REASON_ORG_FORBIDDEN,
    C4_REASON_PAGINATION_INVALID,
    C4_REASON_PROPERTY_NOT_BOUND,
    C4_REASON_PROPERTY_NOT_IN_CLASS,
    C4_REASON_TIME_PROPERTY_INVALID,
    C4_REASON_TIME_WINDOW_INVALID,
    C4_TIME_BOUNDARY,
    C4_TIME_MONTHS_MAX,
    C4_TIME_MONTHS_MIN,
    ControlledInstanceKeyContract,
    ControlledMetricRead,
    ControlledQueryForbiddenError,
    ControlledQueryInvalidError,
    ControlledQueryRequest,
    isTemporalDataType,
)
from app.services.controlled_query_manifest import (
    ManifestView,
    listOfDicts,
    validatePropertyRef,
    validateScalarAgainstProperty,
)
from app.services.procurement_query_utils import (
    MONTHS_BACK_MAX,
    MONTHS_BACK_MIN,
    monthsBackWindow,
)

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def validateMetrics(
    names: Sequence[str],
    *,
    reachable: set[str],
    view: ManifestView,
) -> tuple[list[ControlledMetricRead], str | None]:
    if len(names) > C4_MAX_METRICS:
        raise ControlledQueryInvalidError(
            C4_REASON_INVALID_REQUEST,
            f"metrics 数量不得超过 {C4_MAX_METRICS}",
            field="metrics",
        )
    if len(set(names)) != len(names):
        raise ControlledQueryInvalidError(
            C4_REASON_INVALID_REQUEST,
            "metrics 不允许重复",
            field="metrics",
        )
    result: list[ControlledMetricRead] = []
    units: set[str] = set()
    for name in names:
        metricName = str(name).strip()
        item = _compileMetricRead(
            metricName, reachable=reachable, view=view
        )
        if item.unit:
            units.add(item.unit)
        result.append(item)
    commonUnit = next(iter(units)) if len(units) == 1 else None
    return result, commonUnit


def _compileMetricRead(
    metricName: str, *, reachable: set[str], view: ManifestView
) -> ControlledMetricRead:
    metric = view.metrics.get(metricName)
    if metric is None:
        raise ControlledQueryInvalidError(
            C4_REASON_METRIC_NOT_FOUND,
            f"指标 {metricName!r} 不在语义发布快照中",
            field="metrics",
        )
    anchors = metricAnchors(metric)
    if not anchors or any(anchor not in reachable for anchor in anchors):
        raise ControlledQueryInvalidError(
            C4_REASON_METRIC_CLASS_MISMATCH,
            f"指标 {metricName!r} 与对象头类无合法关联",
            field="metrics",
        )
    return ControlledMetricRead(
        metric_name=metricName,
        metric_alias=metric.get("metricAlias"),
        metric_type=metric.get("metricType"),
        agg_function=metric.get("aggFunction"),
        unit=metricUnit(metricName, view.kpis),
        grain_keys=[
            str(item)
            for item in (metric.get("grainKeys") or [])
            if isinstance(item, str)
        ],
        kpi_codes=[
            str(item)
            for item in (metric.get("kpiCodes") or [])
            if isinstance(item, str)
        ],
    )


def metricAnchors(metric: Mapping[str, Any]) -> set[str]:
    anchors: set[str] = set()
    target = metric.get("targetClassName")
    if isinstance(target, str) and target:
        anchors.add(target)
    for key in ("numeratorMeasure", "denominatorMeasure"):
        measure = metric.get(key)
        if isinstance(measure, Mapping):
            className = measure.get("className")
            if isinstance(className, str) and className:
                anchors.add(className)
    for source in listOfDicts(metric.get("sources")):
        className = source.get("className")
        if isinstance(className, str) and className:
            anchors.add(className)
    return anchors


def metricUnit(metricName: str, kpis: Sequence[Mapping[str, Any]]) -> str | None:
    units = {
        str(kpi.get("unit"))
        for kpi in kpis
        if kpi.get("metricName") == metricName and kpi.get("unit")
    }
    return next(iter(units)) if len(units) == 1 else None


def validateGrain(
    request: ControlledQueryRequest,
    *,
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
) -> tuple[str, str | None]:
    unit = str(request.grain.time_unit or "").strip().upper()
    if unit not in C4_GRAIN_UNITS:
        raise ControlledQueryInvalidError(
            C4_REASON_GRAIN_UNSUPPORTED,
            f"不支持的时间粒度 {request.grain.time_unit!r}",
            field="grain.timeUnit",
        )
    timeProperty = request.grain.time_property
    if unit == "NONE":
        if timeProperty:
            raise ControlledQueryInvalidError(
                C4_REASON_GRAIN_UNSUPPORTED,
                "timeUnit=NONE 时不得指定 timeProperty",
                field="grain.timeProperty",
            )
        return unit, None
    name = (timeProperty or "").strip()
    if not name or name not in properties:
        raise ControlledQueryInvalidError(
            C4_REASON_GRAIN_PROPERTY_INVALID,
            "时间粒度需要存在于对象头类的时间属性",
            field="grain.timeProperty",
        )
    if name not in columns:
        raise ControlledQueryInvalidError(
            C4_REASON_PROPERTY_NOT_BOUND,
            f"属性 {name!r} 在发布绑定里没有物理列",
            field="grain.timeProperty",
        )
    if not isTemporalDataType(properties[name].get("dataType")):
        raise ControlledQueryInvalidError(
            C4_REASON_GRAIN_PROPERTY_INVALID,
            "粒度的 timeProperty 不是时间类型",
            field="grain.timeProperty",
        )
    return unit, name


def _parseDateStrict(value: str, fieldName: str) -> date:
    text = str(value).strip()
    if not _DATE_RE.match(text):
        raise ControlledQueryInvalidError(
            C4_REASON_TIME_WINDOW_INVALID,
            f"{fieldName} 必须为 YYYY-MM-DD",
            field=fieldName,
        )
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ControlledQueryInvalidError(
            C4_REASON_TIME_WINDOW_INVALID,
            f"{fieldName} 不是有效日期",
            field=fieldName,
        ) from exc


def validateTimeWindow(
    request: ControlledQueryRequest,
    *,
    grainTimeProperty: str | None,
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
    today: date,
) -> dict[str, str] | None:
    window = request.time_window
    if window is None:
        return None
    dateFrom, dateTo = _resolveWindowBounds(window, today)
    propName = (window.property or grainTimeProperty or "").strip()
    if not propName:
        raise ControlledQueryInvalidError(
            C4_REASON_TIME_PROPERTY_INVALID,
            "时间窗需要时间属性（timeWindow.property 或 grain.timeProperty）",
            field="timeWindow.property",
        )
    if propName not in properties:
        raise ControlledQueryInvalidError(
            C4_REASON_TIME_PROPERTY_INVALID,
            "时间窗属性不属于对象头类",
            field="timeWindow.property",
        )
    if propName not in columns:
        raise ControlledQueryInvalidError(
            C4_REASON_PROPERTY_NOT_BOUND,
            f"属性 {propName!r} 在发布绑定里没有物理列",
            field="timeWindow.property",
        )
    if not isTemporalDataType(properties[propName].get("dataType")):
        raise ControlledQueryInvalidError(
            C4_REASON_TIME_PROPERTY_INVALID,
            "时间窗属性不是时间类型",
            field="timeWindow.property",
        )
    return {
        "property": propName,
        "dateFrom": dateFrom,
        "dateTo": dateTo,
        "boundary": C4_TIME_BOUNDARY,
    }


def _resolveWindowBounds(window: Any, today: date) -> tuple[str, str]:
    hasDates = window.date_from is not None or window.date_to is not None
    if window.months_back is not None and hasDates:
        raise ControlledQueryInvalidError(
            C4_REASON_TIME_WINDOW_INVALID,
            "monthsBack 与 dateFrom/dateTo 不能同时提供",
            field="timeWindow",
        )
    if window.months_back is None and not hasDates:
        raise ControlledQueryInvalidError(
            C4_REASON_TIME_WINDOW_INVALID,
            "timeWindow 需要 monthsBack 或 dateFrom/dateTo",
            field="timeWindow",
        )
    if window.months_back is not None:
        months = window.months_back
        if (
            isinstance(months, bool)
            or not isinstance(months, int)
            or months < max(C4_TIME_MONTHS_MIN, MONTHS_BACK_MIN)
            or months > min(C4_TIME_MONTHS_MAX, MONTHS_BACK_MAX)
        ):
            raise ControlledQueryInvalidError(
                C4_REASON_TIME_WINDOW_INVALID,
                f"monthsBack 必须在 {C4_TIME_MONTHS_MIN}~{C4_TIME_MONTHS_MAX}",
                field="timeWindow.monthsBack",
            )
        start, end = monthsBackWindow(today, months)
        return start.isoformat(), end.isoformat()
    if window.date_from is None or window.date_to is None:
        raise ControlledQueryInvalidError(
            C4_REASON_TIME_WINDOW_INVALID,
            "显式时间窗必须同时提供 dateFrom 与 dateTo",
            field="timeWindow",
        )
    startDate = _parseDateStrict(window.date_from, "timeWindow.dateFrom")
    endDate = _parseDateStrict(window.date_to, "timeWindow.dateTo")
    if startDate >= endDate:
        raise ControlledQueryInvalidError(
            C4_REASON_TIME_WINDOW_INVALID,
            "时间窗必须满足 dateFrom < dateTo（左闭右开）",
            field="timeWindow",
        )
    return startDate.isoformat(), endDate.isoformat()


def validatePagination(
    request: ControlledQueryRequest,
    *,
    orderProperties: Sequence[str],
    hasInstanceRef: bool,
) -> tuple[int, int, list[str]]:
    limit = request.pagination.limit
    offset = request.pagination.offset
    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or limit < 1
        or limit > C4_MAX_PAGE_SIZE
    ):
        raise ControlledQueryInvalidError(
            C4_REASON_PAGINATION_INVALID,
            f"分页 limit 必须在 1~{C4_MAX_PAGE_SIZE}",
            field="pagination.limit",
        )
    if (
        isinstance(offset, bool)
        or not isinstance(offset, int)
        or offset < 0
        or offset > C4_MAX_OFFSET
    ):
        raise ControlledQueryInvalidError(
            C4_REASON_PAGINATION_INVALID,
            f"分页 offset 必须在 0~{C4_MAX_OFFSET}",
            field="pagination.offset",
        )
    orderBy = list(dict.fromkeys(orderProperties))
    if not orderBy and not hasInstanceRef:
        raise ControlledQueryInvalidError(
            C4_REASON_PAGINATION_INVALID,
            "无法构造稳定排序键（缺少维度与主键），拒绝分页查询",
            field="pagination",
        )
    return limit, offset, orderBy


def validateInstanceRef(
    request: ControlledQueryRequest,
    *,
    effectiveOrgCodes: tuple[str, ...] | None,
    sourceKey: str,
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
    keyProperties: Sequence[str],
    orgProperty: str | None,
) -> tuple[dict[str, Any] | None, ControlledInstanceKeyContract]:
    contract = ControlledInstanceKeyContract(
        org_property=orgProperty,
        key_properties=list(keyProperties),
    )
    instanceRef = request.instance_ref
    if instanceRef is None:
        return None, contract
    if orgProperty is None or not keyProperties:
        raise ControlledQueryInvalidError(
            C4_REASON_INSTANCE_KEY_AMBIGUOUS,
            "源绑定缺少组织键或实例键定义，无法区分跨组织同号行",
        )
    orgCode = _instanceOrgCode(instanceRef.org_code, effectiveOrgCodes)
    normalizedKey = _instanceNormalizedKey(
        instanceRef,
        orgCode=orgCode,
        orgProperty=orgProperty,
        keyProperties=keyProperties,
        properties=properties,
        columns=columns,
    )
    orderedKey = {name: normalizedKey[name] for name in sorted(normalizedKey)}
    return (
        {
            "sourceKey": sourceKey,
            "orgCode": orgCode,
            "key": orderedKey,
            "rowKey": _rowKey(
                sourceKey=sourceKey,
                orgCode=orgCode,
                orgProperty=orgProperty,
                keyProperties=keyProperties,
                normalizedKey=normalizedKey,
            ),
        },
        contract,
    )


def _instanceOrgCode(
    rawOrgCode: str, effectiveOrgCodes: tuple[str, ...] | None
) -> str:
    orgCode = str(rawOrgCode or "").strip()
    if not orgCode:
        raise ControlledQueryInvalidError(
            C4_REASON_INSTANCE_KEY_INCOMPLETE,
            "instanceRef 缺少 orgCode（实例键必须包含组织）",
            field="instanceRef.orgCode",
        )
    if effectiveOrgCodes is not None and orgCode not in set(effectiveOrgCodes):
        raise ControlledQueryForbiddenError(
            C4_REASON_ORG_FORBIDDEN,
            "实例引用的组织超出当前主体可见组织范围",
        )
    return orgCode


def _instanceNormalizedKey(
    instanceRef: Any,
    *,
    orgCode: str,
    orgProperty: str,
    keyProperties: Sequence[str],
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    rawKey = instanceRef.key if isinstance(instanceRef.key, dict) else {}
    if not rawKey:
        raise ControlledQueryInvalidError(
            C4_REASON_INSTANCE_KEY_INCOMPLETE,
            "instanceRef 缺少业务键",
            field="instanceRef.key",
        )
    normalizedKey = _normalizeInstanceKey(
        rawKey, properties=properties, columns=columns
    )
    if orgProperty in normalizedKey and str(normalizedKey[orgProperty]) != orgCode:
        raise ControlledQueryInvalidError(
            C4_REASON_INSTANCE_KEY_INCOMPLETE,
            "instanceRef.key 中的组织键与 orgCode 不一致",
            field="instanceRef.key",
        )
    normalizedKey[orgProperty] = orgCode
    required = list(dict.fromkeys([*keyProperties, orgProperty]))
    if any(name not in normalizedKey for name in required):
        raise ControlledQueryInvalidError(
            C4_REASON_INSTANCE_KEY_INCOMPLETE,
            "instanceRef 缺少绑定要求的主键属性",
            field="instanceRef.key",
        )
    return normalizedKey


def _normalizeInstanceKey(
    rawKey: Mapping[str, Any],
    *,
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    normalized: dict[str, Any] = {}
    for rawName, rawValue in rawKey.items():
        propName = str(rawName).strip()
        if not propName:
            raise ControlledQueryInvalidError(
                C4_REASON_INSTANCE_KEY_INCOMPLETE,
                "instanceRef.key 存在空属性名",
            )
        if propName not in properties:
            raise ControlledQueryInvalidError(
                C4_REASON_PROPERTY_NOT_IN_CLASS,
                f"属性 {propName!r} 不属于对象头类",
                field="instanceRef.key",
            )
        validatePropertyRef(
            propName,
            properties=properties,
            columns=columns,
            field="instanceRef.key",
        )
        validateScalarAgainstProperty(propName, properties[propName], rawValue)
        normalized[propName] = rawValue
    return normalized


def _rowKey(
    *,
    sourceKey: str,
    orgCode: str,
    orgProperty: str,
    keyProperties: Sequence[str],
    normalizedKey: Mapping[str, Any],
) -> str:
    parts = [sourceKey, f"org={quote(orgCode, safe='')}"]
    for name in keyProperties:
        if name == orgProperty:
            continue
        parts.append(f"{name}={quote(str(normalizedKey[name]), safe='')}")
    return "|".join(parts)


def referencedProperties(
    *,
    dimensions: Sequence[str],
    filters: Sequence[Mapping[str, Any]],
    grainProperty: str | None,
    timeWindow: Mapping[str, Any] | None,
    instanceRef: Mapping[str, Any] | None,
    orderBy: Sequence[str],
) -> list[str]:
    names: list[str] = list(dimensions)
    names.extend(str(item["property"]) for item in filters)
    if grainProperty:
        names.append(grainProperty)
    if timeWindow:
        names.append(str(timeWindow["property"]))
    if instanceRef:
        names.extend(str(key) for key in instanceRef["key"])
    names.extend(orderBy)
    return sorted({name for name in names if name})


def canonicalHash(payload: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
