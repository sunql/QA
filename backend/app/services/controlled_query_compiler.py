"""C4 受控查询纯编译器（P1-04 · V1.4）。

职责：把一次结构化 C4 请求 + 一份**已发布语义快照 manifest**
（``semantic_compiler`` 产出的那份）编译成规范化的查询计划 +
**语义版本标识**，并给出稳定原因码。

模块拆分（文件规模治理）：
- `controlled_query_manifest.py`：manifest 解析 / 源绑定 / 维度 / 条件校验；
- `controlled_query_validation.py`：指标 / 粒度 / 时间窗 / 分页 / 实例键 / 哈希；
- 本文件：编译入口 `compileControlledQueryPlan` + 结果对象组装。

设计原则
--------
1. **纯函数、零 IO**：manifest 是唯一语义事实源（不再回查治理表）；调用方
   （``runtime_semantic_compiler``）负责取快照与执行授权判定。
2. **fail-closed**：非法关联（类 / 属性 / 指标不匹配）、越权组织、未绑定
   属性、无法稳定分页、无法唯一确定实例键 ⇒ 抛稳定原因码（``c4_*``），
   **不返回猜测结果**。
3. **确定性**：同一输入 + 同一快照 + 同一 ``today`` ⇒ 同一输出与同一
   ``queryHash``（规范化 JSON 的 SHA-256）。
4. **不泄露**：输出只含语义字段，不含 SQL 文本、物理列清单、凭据或连接地址。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.domain.controlled_query_schemas import (
    C4_CONTRACT_VERSION,
    C4_REASON_PAGINATION_INVALID,
    C4_REASON_RELEASE_DOMAIN_MISMATCH,
    C4_REASON_RELEASE_INACTIVE,
    ActorScope,
    ControlledInstanceKeyContract,
    ControlledMetricRead,
    ControlledQueryConflictError,
    ControlledQueryInvalidError,
    ControlledQueryPlanRead,
    ControlledQueryRequest,
)
from app.domain.semantic_version import SemanticVersionRef
from app.services.controlled_query_manifest import (
    ManifestView,
    assertConditionsWithinLimit,
    bindingKeyProperties,
    normalizeCondition,
    requireObject,
    resolveBinding,
    resolveOrgProperty,
    resolveOrgScope,
    validateDimensions,
)
from app.services.controlled_query_validation import (
    canonicalHash,
    referencedProperties,
    validateGrain,
    validateInstanceRef,
    validateMetrics,
    validatePagination,
    validateTimeWindow,
)


@dataclass(frozen=True, slots=True)
class CompiledControlledQuery:
    """编译结果（内部数据类）：响应 + 服务端内部需要的物理列清单。"""

    plan: ControlledQueryPlanRead
    schemaName: str
    sourceTable: str
    headerSourceTable: str
    physicalColumns: tuple[str, ...]
    #: (物理列大写, 语义属性名) —— 把脱敏结果列映射回语义属性名。
    columnToProperty: tuple[tuple[str, str], ...] = ()

    def withMaskedProperties(
        self, maskedProperties: Iterable[str]
    ) -> CompiledControlledQuery:
        """返回带结果层脱敏属性清单的新实例（不可变）。"""
        merged = tuple(sorted(set(maskedProperties)))
        if merged == tuple(self.plan.masked_properties):
            return self
        return CompiledControlledQuery(
            plan=self.plan.model_copy(update={"masked_properties": list(merged)}),
            schemaName=self.schemaName,
            sourceTable=self.sourceTable,
            headerSourceTable=self.headerSourceTable,
            physicalColumns=self.physicalColumns,
            columnToProperty=self.columnToProperty,
        )

    def propertyNamesForMaskedColumns(
        self, maskedColumns: Iterable[str]
    ) -> tuple[str, ...]:
        """物理结果列名（大小写不敏感）→ 语义属性名（未映射则跳过）。"""
        byUpper = {physical.upper(): prop for physical, prop in self.columnToProperty}
        found = {
            byUpper[column.upper()]
            for column in maskedColumns
            if column.upper() in byUpper
        }
        return tuple(sorted(found))


@dataclass(frozen=True, slots=True)
class _PlanParts:
    dimensions: list[str]
    filters: list[dict[str, Any]]
    metrics: list[ControlledMetricRead]
    unit: str | None
    grainUnit: str
    grainProperty: str | None
    timeWindow: dict[str, str] | None
    limit: int
    offset: int
    orderBy: list[str]
    instanceRef: dict[str, Any] | None
    keyContract: ControlledInstanceKeyContract
    referenced: list[str]


def _assertReleaseUsableFor(
    bo: Mapping[str, Any], release: SemanticVersionRef
) -> None:
    if release.status != "ACTIVE":
        raise ControlledQueryConflictError(
            C4_REASON_RELEASE_INACTIVE,
            "未发布 / 已失效的语义版本不进入运行态编译",
        )
    if release.domainCode is None:
        return
    domains = {
        bo.get("primaryDomainCode"),
        *[
            code
            for code in (bo.get("attachedDomainCodes") or [])
            if isinstance(code, str)
        ],
    }
    if release.domainCode not in domains:
        raise ControlledQueryConflictError(
            C4_REASON_RELEASE_DOMAIN_MISMATCH,
            "语义发布域与业务对象归属域不一致",
        )


def _semanticInputs(
    request: ControlledQueryRequest,
    *,
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
) -> tuple[list[str], list[dict[str, Any]]]:
    dimensions = validateDimensions(
        request.dimensions, properties=properties, columns=columns
    )
    assertConditionsWithinLimit(request)
    filters = [
        normalizeCondition(
            condition,
            index=index,
            properties=properties,
            columns=columns,
        )
        for index, condition in enumerate(request.conditions)
    ]
    return dimensions, filters


def _compileQueryShape(
    request: ControlledQueryRequest,
    *,
    view: ManifestView,
    headerClassName: str,
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
    today: date,
) -> tuple[
    list[str], list[dict[str, Any]], list[ControlledMetricRead], str | None,
    str, str | None, dict[str, str] | None,
]:
    dimensions, filters = _semanticInputs(
        request, properties=properties, columns=columns
    )
    metrics, unit = validateMetrics(
        request.metrics,
        reachable=view.reachableClasses(headerClassName),
        view=view,
    )
    grainUnit, grainProperty = validateGrain(
        request, properties=properties, columns=columns
    )
    timeWindow = validateTimeWindow(
        request,
        grainTimeProperty=grainProperty,
        properties=properties,
        columns=columns,
        today=today,
    )
    return (
        dimensions,
        filters,
        metrics,
        unit,
        grainUnit,
        grainProperty,
        timeWindow,
    )


def _compileInstanceShape(
    request: ControlledQueryRequest,
    *,
    dimensions: list[str],
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
    sourceKey: str,
    effectiveOrgCodes: tuple[str, ...] | None,
) -> tuple[
    int, int, list[str], dict[str, Any] | None, ControlledInstanceKeyContract
]:
    orgProperty = resolveOrgProperty(columns)
    keyProperties = bindingKeyProperties(columns, properties)
    orderBy = _validateOrderProperties(
        dimensions=dimensions,
        keyProperties=keyProperties,
        orgProperty=orgProperty,
        columns=columns,
    )
    limit, offset, orderBy = validatePagination(
        request,
        orderProperties=orderBy,
        hasInstanceRef=request.instance_ref is not None,
    )
    instanceRef, keyContract = validateInstanceRef(
        request,
        effectiveOrgCodes=effectiveOrgCodes,
        sourceKey=sourceKey,
        properties=properties,
        columns=columns,
        keyProperties=keyProperties,
        orgProperty=orgProperty,
    )
    return limit, offset, orderBy, instanceRef, keyContract


def _makePlanParts(shape: tuple[Any, ...], instance: tuple[Any, ...], referenced: list[str]) -> _PlanParts:
    (
        dimensions,
        filters,
        metrics,
        unit,
        grainUnit,
        grainProperty,
        timeWindow,
    ) = shape
    limit, offset, orderBy, instanceRef, keyContract = instance
    return _PlanParts(
        dimensions=dimensions,
        filters=filters,
        metrics=metrics,
        unit=unit,
        grainUnit=grainUnit,
        grainProperty=grainProperty,
        timeWindow=timeWindow,
        limit=limit,
        offset=offset,
        orderBy=orderBy,
        instanceRef=instanceRef,
        keyContract=keyContract,
        referenced=referenced,
    )


def _compilePlanParts(
    request: ControlledQueryRequest,
    *,
    view: ManifestView,
    headerClassName: str,
    properties: dict[str, dict[str, Any]],
    columns: dict[str, dict[str, Any]],
    sourceKey: str,
    effectiveOrgCodes: tuple[str, ...] | None,
    today: date,
) -> _PlanParts:
    shape = _compileQueryShape(
        request,
        view=view,
        headerClassName=headerClassName,
        properties=properties,
        columns=columns,
        today=today,
    )
    dimensions = shape[0]
    filters, grainProperty, timeWindow = shape[1], shape[5], shape[6]
    instance = _compileInstanceShape(
        request,
        dimensions=dimensions,
        properties=properties,
        columns=columns,
        sourceKey=sourceKey,
        effectiveOrgCodes=effectiveOrgCodes,
    )
    referenced = referencedProperties(
        dimensions=dimensions,
        filters=filters,
        grainProperty=grainProperty,
        timeWindow=timeWindow,
        instanceRef=instance[3],
        orderBy=instance[2],
    )
    return _makePlanParts(shape, instance, referenced)


def _hashView(body: Mapping[str, Any]) -> dict[str, Any]:
    """queryHash 输入：语义字段（不含结果行 / 脱敏策略 / 自身）。"""
    return {
        key: body[key]
        for key in (
            "contractVersion",
            "objectCode",
            "headerClassName",
            "semanticVersion",
            "semanticReleaseId",
            "semanticManifestHash",
            "semanticSchemaVersion",
            "source",
            "dimensions",
            "metrics",
            "filters",
            "effectiveOrgCodes",
            "grain",
            "timeWindow",
            "pagination",
            "instanceRef",
            "instanceKeyContract",
            "unit",
            "queryHashInputs",
        )
    }


def _planBody(
    *,
    parts: _PlanParts,
    release: SemanticVersionRef,
    bo: Mapping[str, Any],
    headerClassName: str,
    binding: Mapping[str, Any],
    sourceKey: str,
    effectiveOrgCodes: tuple[str, ...] | None,
) -> dict[str, Any]:
    return {
        "contractVersion": C4_CONTRACT_VERSION,
        "objectCode": str(bo["code"]),
        "objectName": bo.get("name"),
        "headerClassName": headerClassName,
        "semanticVersion": release.version,
        "semanticReleaseId": release.releaseId,
        "semanticManifestHash": release.manifestHash,
        "semanticSchemaVersion": release.schemaVersion,
        "semanticReleaseDomain": release.domainCode,
        "semanticReleaseStatus": release.status,
        "semanticBaseReleaseId": release.baseReleaseId,
        "source": {
            "sourceKey": sourceKey,
            "datasourceName": str(binding["_datasourceName"]),
            "bindingRole": str(binding.get("bindingRole") or "BASE"),
        },
        "dimensions": parts.dimensions,
        "metrics": [item.model_dump() for item in parts.metrics],
        "filters": parts.filters,
        "effectiveOrgCodes": (
            list(effectiveOrgCodes) if effectiveOrgCodes is not None else None
        ),
        "grain": {
            "timeUnit": parts.grainUnit,
            "timeProperty": parts.grainProperty,
        },
        "timeWindow": parts.timeWindow,
        "pagination": {
            "limit": parts.limit,
            "offset": parts.offset,
            "nextOffset": parts.offset + parts.limit,
            "orderBy": parts.orderBy,
        },
        "instanceRef": parts.instanceRef,
        "instanceKeyContract": parts.keyContract.model_dump(),
        "unit": parts.unit,
        "queryHashInputs": parts.referenced,
    }


def _assemblePlan(
    *,
    parts: _PlanParts,
    release: SemanticVersionRef,
    bo: Mapping[str, Any],
    headerClassName: str,
    binding: dict[str, Any],
    sourceKey: str,
    view: ManifestView,
    columns: dict[str, dict[str, Any]],
    effectiveOrgCodes: tuple[str, ...] | None,
) -> CompiledControlledQuery:
    body = _planBody(
        parts=parts,
        release=release,
        bo=bo,
        headerClassName=headerClassName,
        binding=binding,
        sourceKey=sourceKey,
        effectiveOrgCodes=effectiveOrgCodes,
    )
    queryHash = canonicalHash(_hashView(body))
    planBody = {k: v for k, v in body.items() if k != "queryHashInputs"}
    plan = ControlledQueryPlanRead.model_validate(
        {**planBody, "queryHash": queryHash, "rows": [], "total": None}
    )
    physicalColumns = tuple(
        sorted({columns[name]["sourceColumn"] for name in parts.referenced})
    )
    return CompiledControlledQuery(
        plan=plan,
        schemaName=str(binding["_schemaName"]),
        sourceTable=str(binding["_sourceTable"]),
        headerSourceTable=str(view.classes[headerClassName]["sourceTable"]),
        physicalColumns=physicalColumns,
        columnToProperty=tuple(
            sorted(
                (entry["sourceColumn"].upper(), name)
                for name, entry in columns.items()
            )
        ),
    )


def compileControlledQueryPlan(
    request: ControlledQueryRequest,
    manifest: Mapping[str, Any],
    *,
    release: SemanticVersionRef,
    actor: ActorScope,
    today: date,
) -> CompiledControlledQuery:
    """C4 纯编译：请求 + 发布快照 + 服务端作用域 → 规范化计划。

    Raises:
        ControlledQueryInvalidError: 语义输入 / 关联非法（422）。
        ControlledQueryForbiddenError: 主体 / 组织越权（403）。
        ControlledQueryConflictError: 语义版本未激活 / 域不匹配（409）。
    """
    view = ManifestView(manifest)
    bo, headerClassName = requireObject(request, view)
    _assertReleaseUsableFor(bo, release)
    binding, sourceKey, columns = resolveBinding(request, headerClassName, view)
    properties = view.propertiesOf(headerClassName)
    effectiveOrgCodes = resolveOrgScope(request.org_codes, actor)
    parts = _compilePlanParts(
        request,
        view=view,
        headerClassName=headerClassName,
        properties=properties,
        columns=columns,
        sourceKey=sourceKey,
        effectiveOrgCodes=effectiveOrgCodes,
        today=today,
    )
    return _assemblePlan(
        parts=parts,
        release=release,
        bo=bo,
        headerClassName=headerClassName,
        binding=binding,
        sourceKey=sourceKey,
        view=view,
        columns=columns,
        effectiveOrgCodes=effectiveOrgCodes,
    )


def _validateOrderProperties(
    *,
    dimensions: list[str],
    keyProperties: list[str],
    orgProperty: str | None,
    columns: dict[str, dict[str, Any]],
) -> list[str]:
    orderProperties = [*dimensions, *keyProperties]
    if orgProperty and orgProperty not in orderProperties:
        orderProperties.append(orgProperty)
    for name in orderProperties:
        if name not in columns:
            raise ControlledQueryInvalidError(
                C4_REASON_PAGINATION_INVALID,
                "排序键缺少物理绑定，无法保证稳定分页",
                field="pagination",
            )
    return orderProperties
