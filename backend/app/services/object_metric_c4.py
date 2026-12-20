"""ONT-04 · 指标解释消费 C4（P1-04 受控查询契约）的接线适配层。

**为什么单独一层**：ONT-04 的指标解释同时承载两件事——

1. **legacy 只读口径**（采购未交 / 逾期 / 异常行 / 缺日期）：来自受控 SQL 构形，
   属于采购域业务语义，C4 不表达；
2. **C4 语义层**（发布版本 / 粒度 / 单位 / 受控过滤 / 时间窗 / 生效组织 /
   脱敏列）：由 P1-04 编译，唯一权威是 ONT-03 的 ``semantic_release``。

本模块只做**投影**：把 C4 的编译结果整理成 ONT-04 可消费的形状，
**不复制 C4 契约**（直接复用 ``app.domain.controlled_query_schemas`` 的 DTO）、
**不新建第二套语义版本体系**（版本一律来自 ``semantic_release``）。

**开关**：`ENABLE_SEMANTIC_QUERY`（默认关）。关 ⇒ 调用方不得进入本模块，
指标解释响应与接线前逐字段一致（ONT-04 既有降级行为不变）。

**失败一律诚实降级**：C4 抛错 ⇒ 返回「不可用 + C4 稳定原因码」，
不回落成半成品，也**绝不编造语义版本号**。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.controlled_query_schemas import (
    C4_REASON_METRIC_NOT_FOUND,
    C4_REASON_OBJECT_NOT_FOUND,
    ControlledCondition,
    ControlledFilterRead,
    ControlledGrain,
    ControlledGrainRead,
    ControlledInstanceKeyContract,
    ControlledMetricRead,
    ControlledPagination,
    ControlledQueryRequest,
    ControlledSourceRead,
    ControlledTimeWindow,
    ControlledTimeWindowRead,
)
from app.domain.exceptions import DomainError
from app.services.controlled_query_manifest import ManifestView
from app.services.runtime_semantic_compiler import compileRuntimeControlledQuery
from app.services.semantic_version_ref import resolveSemanticRelease

#: C4 契约版本（与 P1-04 冻结值一致；不另立版本号）。
C4_CONTRACT_VERSION = "p1-04/c4/v1"

#: C4 编译过程中出现**非 C4 契约内**的领域错误时的标记（ONT-04 自己的词汇）。
C4_COMPILE_FAILED = "C4_COMPILE_FAILED"

#: legacy 过滤 → C4 语义属性的候选名（**属性名或物理列名**，大小写不敏感）。
#: 与 C4 契约自身的 ``C4_ORG_PROPERTY_CANDIDATES`` 同口径：候选命中即用，
#: 命中不了 ⇒ **不猜**（记入 ``unmappedLegacyFilters``）。
_SUPPLIER_PROPERTY_CANDIDATES: tuple[str, ...] = (
    "supplier_code",
    "SUPPLIER_CODE",
)
_MATERIAL_PROPERTY_CANDIDATES: tuple[str, ...] = (
    "material_code",
    "item_code",
    "MATERIAL_CODE",
    "ITEM_CODE",
)
_TIME_PROPERTY_CANDIDATES: tuple[str, ...] = (
    "expected_date",
    "exp_rcv_date",
    "EXPECTED_DATE",
    "EXP_RCV_DATE",
)

#: legacy 过滤名 → C4 不可表达时的登记名（前端可据此提示「该过滤未进入语义口径」）。
UNMAPPED_ORG_FILTER = "orgCodes"
UNMAPPED_SUPPLIER_FILTER = "supplierKeys"
UNMAPPED_MATERIAL_FILTER = "materialKeys"
UNMAPPED_TIME_FILTER = "timeWindow"
UNMAPPED_OVERDUE_FILTER = "overdueOnly"
UNMAPPED_MIN_OVERDUE_FILTER = "minOverdueDays"


@dataclass(frozen=True)
class MetricC4Plan:
    """指标解释消费到的 C4 语义层（不可变）。"""

    available: bool
    reason: str | None = None
    contractVersion: str | None = None
    semanticVersion: str | None = None
    semanticReleaseId: int | None = None
    semanticManifestHash: str | None = None
    semanticSchemaVersion: str | None = None
    semanticReleaseDomain: str | None = None
    semanticReleaseStatus: str | None = None
    semanticBaseReleaseId: int | None = None
    source: ControlledSourceRead | None = None
    grain: ControlledGrainRead | None = None
    unit: str | None = None
    metrics: list[ControlledMetricRead] = field(default_factory=list)
    filters: list[ControlledFilterRead] = field(default_factory=list)
    timeWindow: ControlledTimeWindowRead | None = None
    effectiveOrgCodes: list[str] | None = None
    maskedProperties: list[str] = field(default_factory=list)
    queryHash: str | None = None
    instanceKeyContract: ControlledInstanceKeyContract | None = None
    unmappedLegacyFilters: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _SemanticIndex:
    """发布快照头类的**已绑定**属性索引（属性名 / 物理列 → 语义属性名）。"""

    headerClassName: str
    byName: dict[str, str]
    byColumn: dict[str, str]
    dataTypes: dict[str, str]

    def resolve(self, candidates: tuple[str, ...]) -> str | None:
        for candidate in candidates:
            key = candidate.upper()
            if key in self.byName:
                return self.byName[key]
            if key in self.byColumn:
                return self.byColumn[key]
        return None

    def isTemporal(self, propertyName: str) -> bool:
        dataType = (self.dataTypes.get(propertyName) or "").upper()
        return dataType.startswith("DATE") or dataType.startswith("TIMESTAMP")


def _baseBinding(
    view: ManifestView, headerClassName: str
) -> dict[str, Any] | None:
    for binding in view.manifest.get("sourceBindings") or []:
        if not isinstance(binding, dict):
            continue
        if binding.get("className") != headerClassName:
            continue
        if str(binding.get("bindingRole") or "").upper() != "BASE":
            continue
        return binding
    return None


def _semanticIndex(view: ManifestView, headerClassName: str) -> _SemanticIndex:
    """头类 **BASE 绑定**上的已绑定属性索引（未绑定属性不进 C4 语义层）。"""
    byName: dict[str, str] = {}
    byColumn: dict[str, str] = {}
    dataTypes: dict[str, str] = {}
    classProps = view.propertiesOf(headerClassName)
    binding = _baseBinding(view, headerClassName)
    boundProps = (
        binding.get("properties") if isinstance(binding, dict) else None
    ) or []
    for item in boundProps:
        if not isinstance(item, dict):
            continue
        propertyName = item.get("propertyName")
        if not isinstance(propertyName, str) or not propertyName:
            continue
        sourceColumn = item.get("sourceColumn")
        byName[propertyName.upper()] = propertyName
        if isinstance(sourceColumn, str) and sourceColumn:
            byColumn[sourceColumn.upper()] = propertyName
        prop = classProps.get(propertyName) or {}
        dataTypes[propertyName] = str(prop.get("dataType") or "")
    return _SemanticIndex(
        headerClassName=headerClassName,
        byName=byName,
        byColumn=byColumn,
        dataTypes=dataTypes,
    )


def _metricNameOfKpi(view: ManifestView, kpiCode: str) -> str | None:
    """KPI 目录码 → 发布快照里的指标名（``kpis[].kpiCode`` ⇄ ``metrics[].kpiCodes``）。"""
    wanted = (kpiCode or "").strip()
    if not wanted:
        return None
    for metricName, metric in view.metrics.items():
        kpiCodes = metric.get("kpiCodes") or []
        if isinstance(kpiCodes, list) and wanted in kpiCodes:
            return str(metricName)
    return None


def _conditionsOf(
    index: _SemanticIndex,
    *,
    supplierKeys: tuple[str, ...],
    materialKeys: tuple[str, ...],
) -> tuple[list[ControlledCondition], list[str]]:
    """把 legacy 的供应商 / 明细过滤翻译成 C4 受控条件。

    翻译不出来 ⇒ **登记为不可表达**（不静默丢弃，也不猜属性名）。
    """
    conditions: list[ControlledCondition] = []
    unmapped: list[str] = []
    if supplierKeys:
        propertyName = index.resolve(_SUPPLIER_PROPERTY_CANDIDATES)
        if propertyName is None:
            unmapped.append(UNMAPPED_SUPPLIER_FILTER)
        else:
            conditions.append(
                ControlledCondition(
                    property=propertyName,
                    operator="IN",
                    values=list(supplierKeys),
                )
            )
    if materialKeys:
        propertyName = index.resolve(_MATERIAL_PROPERTY_CANDIDATES)
        if propertyName is None:
            unmapped.append(UNMAPPED_MATERIAL_FILTER)
        else:
            conditions.append(
                ControlledCondition(
                    property=propertyName,
                    operator="IN",
                    values=list(materialKeys),
                )
            )
    return conditions, unmapped


def _timeWindowOf(
    index: _SemanticIndex,
    *,
    dateFrom: str | None,
    dateTo: str | None,
    monthsBack: int | None,
) -> tuple[ControlledTimeWindow | None, list[str]]:
    """时间窗：显式 ``[dateFrom, dateTo)`` 优先；否则相对 ``monthsBack``。

    时间属性必须**已绑定且是时间类型**，否则不构造时间窗（登记为不可表达）。
    """
    propertyName = index.resolve(_TIME_PROPERTY_CANDIDATES)
    if propertyName is None or not index.isTemporal(propertyName):
        return None, [UNMAPPED_TIME_FILTER]
    if dateFrom and dateTo:
        return (
            ControlledTimeWindow(
                property=propertyName, date_from=dateFrom, date_to=dateTo
            ),
            [],
        )
    if monthsBack is None:
        return None, [UNMAPPED_TIME_FILTER]
    return (
        ControlledTimeWindow(property=propertyName, months_back=monthsBack),
        [],
    )


def _unavailable(reason: str) -> MetricC4Plan:
    return MetricC4Plan(available=False, reason=reason)


def _reasonOf(exc: DomainError) -> str:
    """C4 领域错误 ⇒ **C4 稳定原因码**；其它领域错误 ⇒ ONT-04 自己的失败标记。"""
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code.startswith("c4_"):
        return code
    return C4_COMPILE_FAILED


async def consumeMetricC4(
    session: AsyncSession,
    *,
    objectCode: str,
    kpiCode: str,
    params: Any,
    user: CurrentUser,
    today: date,
) -> MetricC4Plan:
    """消费 C4：编译一次受控查询计划并投影成语义层。

    失败一律返回 ``available=False`` + **C4 稳定原因码**（不编造版本）。
    """
    try:
        snapshot, ref = await resolveSemanticRelease(
            session,
            objectCode=objectCode,
            allowDomainFallback=True,
        )
    except DomainError as exc:
        return _unavailable(_reasonOf(exc))

    view = ManifestView(snapshot.manifest)
    businessObject = view.businessObjects.get(objectCode)
    if businessObject is None:
        return _unavailable(C4_REASON_OBJECT_NOT_FOUND)
    headerClassName = str(businessObject.get("headerClassName") or "")
    if not headerClassName:
        return _unavailable(C4_REASON_OBJECT_NOT_FOUND)

    metricName = _metricNameOfKpi(view, kpiCode)
    if metricName is None:
        return _unavailable(C4_REASON_METRIC_NOT_FOUND)

    index = _semanticIndex(view, headerClassName)
    conditions, unmapped = _conditionsOf(
        index,
        supplierKeys=tuple(getattr(params, "supplierKeys", ()) or ()),
        materialKeys=tuple(getattr(params, "materialKeys", ()) or ()),
    )
    timeWindow, timeUnmapped = _timeWindowOf(
        index,
        dateFrom=getattr(params, "dateFrom", None),
        dateTo=getattr(params, "dateTo", None),
        monthsBack=getattr(params, "monthsBack", None),
    )
    unmapped = [*unmapped, *timeUnmapped]
    if getattr(params, "overdueOnly", False):
        unmapped.append(UNMAPPED_OVERDUE_FILTER)
    if getattr(params, "minOverdueDays", None) is not None:
        unmapped.append(UNMAPPED_MIN_OVERDUE_FILTER)

    request = ControlledQueryRequest(
        object_code=objectCode,
        conditions=conditions,
        metrics=[metricName],
        grain=ControlledGrain(time_unit="NONE"),
        time_window=timeWindow,
        pagination=ControlledPagination(limit=1, offset=0),
        org_codes=list(getattr(params, "orgCodes", ()) or ()),
        # 钉住同一发布：避免二次解析漂移（编译内部会再校验 ACTIVE）。
        semantic_version=ref.version,
    )
    try:
        plan = await compileRuntimeControlledQuery(
            session, request, user=user, today=today
        )
    except DomainError as exc:
        return _unavailable(_reasonOf(exc))

    return MetricC4Plan(
        available=True,
        reason=None,
        contractVersion=plan.contract_version,
        semanticVersion=plan.semantic_version,
        semanticReleaseId=plan.semantic_release_id,
        semanticManifestHash=plan.semantic_manifest_hash,
        semanticSchemaVersion=plan.semantic_schema_version,
        semanticReleaseDomain=plan.semantic_release_domain,
        semanticReleaseStatus=plan.semantic_release_status,
        semanticBaseReleaseId=plan.semantic_base_release_id,
        source=plan.source,
        grain=plan.grain,
        unit=plan.unit,
        metrics=list(plan.metrics),
        filters=list(plan.filters),
        timeWindow=plan.time_window,
        effectiveOrgCodes=plan.effective_org_codes,
        maskedProperties=list(plan.masked_properties),
        queryHash=plan.query_hash,
        instanceKeyContract=plan.instance_key_contract,
        unmappedLegacyFilters=unmapped,
    )


__all__ = [
    "C4_CONTRACT_VERSION",
    "MetricC4Plan",
    "consumeMetricC4",
]
