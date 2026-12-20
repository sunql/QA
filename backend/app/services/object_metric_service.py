"""ONT-04 · 对象指标解释（T04）。

**C4（P1-04 受控查询）尚未交付**：本模块消费既有指标定义 + legacy 只读口径
（与实例列表同一套受控 SQL 构形），并在响应里如实标记 ``c4.available=false``、
``semanticVersion=null`` 与缺口字段清单；C4 交付后替换 ``_executeControlled``
的接入即可（契约见 ``Harness/changes/2026-12-20-v14-ont04/deliverables/C4-C5-map.md``）。
"""

from __future__ import annotations

from datetime import datetime
from urllib.parse import quote

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import NotFoundError
from app.domain.models import BusinessObjectKpi, KpiCatalog
from app.schemas.object_knowledge import (
    METRIC_STATE_READY,
    METRIC_STATE_UNAVAILABLE,
    C4Availability,
    MetricDefinitionRead,
    MetricExplanationRead,
    MetricTimeWindow,
)
from app.services.object_instance_service import (
    _INSTANCE_CACHE,
    C4_NOT_DELIVERED_REASON,
    C4_REQUIRED_CONTRACT,
    InstanceQueryParams,
    _bindingSignature,
    _buildControlledFilters,
    _cacheKey,
    _cacheTtl,
    _ensureQueryable,
    _executeControlled,
    _filtersState,
    _loadObject,
    _mapExcluded,
    _mapSummary,
    _normalizeParams,
    _policyVersionOf,
    _resolveSource,
    _today,
    _Unavailable,
)


async def _findAttachedMetric(
    session: AsyncSession, code: str, metricCode: str
) -> tuple[BusinessObjectKpi, KpiCatalog] | None:
    stmt = (
        select(BusinessObjectKpi, KpiCatalog)
        .join(KpiCatalog, KpiCatalog.id == BusinessObjectKpi.kpi_id)
        .where(BusinessObjectKpi.bo_code == code)
    )
    if metricCode.isdigit():
        stmt = stmt.where(
            or_(
                KpiCatalog.kpi_code == metricCode,
                KpiCatalog.id == int(metricCode),
            )
        )
    else:
        stmt = stmt.where(KpiCatalog.kpi_code == metricCode)
    row = (await session.execute(stmt)).first()
    return (row[0], row[1]) if row is not None else None


def _metricRead(kpi: KpiCatalog) -> MetricDefinitionRead:
    return MetricDefinitionRead(
        id=kpi.id,
        kpi_code=kpi.kpi_code,
        kpi_name=kpi.kpi_name,
        business_definition=kpi.business_definition,
        formula=kpi.formula,
        numerator=kpi.numerator,
        denominator=kpi.denominator,
        grain=kpi.grain,
        unit=kpi.unit,
        data_source=kpi.data_source,
        status=kpi.status,
        owner=kpi.owner,
    )


def _drilldownPath(
    code: str, normalized: InstanceQueryParams, *, overdueOnly: bool
) -> str:
    query = [
        f"monthsBack={normalized.monthsBack}",
        f"limit={normalized.limit}",
        "offset=0",
    ]
    if overdueOnly:
        query.append("overdueOnly=true")
    if normalized.orgCodes:
        query.append("orgCodes=" + quote(",".join(normalized.orgCodes), safe=""))
    if normalized.supplierKeys:
        query.append(
            "supplierKeys=" + quote(",".join(normalized.supplierKeys), safe="")
        )
    if normalized.materialKeys:
        query.append(
            "materialKeys=" + quote(",".join(normalized.materialKeys), safe="")
        )
    if normalized.dateFrom and normalized.dateTo:
        query.append(f"dateFrom={normalized.dateFrom}")
        query.append(f"dateTo={normalized.dateTo}")
    return (
        f"/api/v1/object-knowledge/workbench/{quote(code, safe='')}/instances?"
        + "&".join(query)
    )


async def explainMetric(
    session: AsyncSession,
    code: str,
    metricCode: str,
    *,
    user: CurrentUser,
    params: InstanceQueryParams,
) -> MetricExplanationRead:
    """指标解释：C4 未交付 ⇒ 契约如实标记 + legacy 只读汇总（不伪造版本）。"""
    obj, headerClass = await _loadObject(session, code)
    metricRow = await _findAttachedMetric(session, code, metricCode)
    if metricRow is None:
        raise NotFoundError(f"业务对象 {code} 未关联指标 {metricCode}")
    _link, kpi = metricRow
    normalized = _normalizeParams(params)
    today = _today()
    c4 = C4Availability(
        available=False,
        provider="P1-04",
        reason=C4_NOT_DELIVERED_REASON,
        required_contract=list(C4_REQUIRED_CONTRACT),
    )
    timeWindow = MetricTimeWindow(
        today=today.isoformat(),
        date_from=normalized.dateFrom,
        date_to=normalized.dateTo,
        months_back=normalized.monthsBack,
    )
    if headerClass is None:
        return MetricExplanationRead(
            code=obj.code,
            metric_code=kpi.kpi_code,
            state=METRIC_STATE_UNAVAILABLE,
            metric=_metricRead(kpi),
            c4=c4,
            source="LEGACY_PENDING_DELIVERY_QUERY",
            semantic_version=None,
            filters=_filtersState(normalized),
            time=timeWindow,
            reason="NO_BINDING",
            warnings=["对象未绑定主类，无法计算实例指标；C4 尚未交付（P1-04）"],
        )
    await _ensureQueryable(session, headerClass, user)
    warnings = [
        "C4（P1-04 受控查询）尚未交付：semanticVersion 未知，以下为 legacy 只读口径汇总",
    ]
    try:
        source = await _resolveSource(session, headerClass)
        filters = await _buildControlledFilters(
            session,
            orderBinding=source.orderBinding,
            receiptBinding=source.receiptBinding,
            capabilities=source.capabilities,
            params=normalized,
        )
    except _Unavailable as exc:
        return MetricExplanationRead(
            code=obj.code,
            metric_code=kpi.kpi_code,
            state=METRIC_STATE_UNAVAILABLE,
            metric=_metricRead(kpi),
            c4=c4,
            source="LEGACY_PENDING_DELIVERY_QUERY",
            semantic_version=None,
            filters=_filtersState(normalized),
            time=timeWindow,
            reason=exc.reason,
            warnings=[*warnings, exc.detail],
        )

    policyVersion = await _policyVersionOf(session, source.orderBinding.datasourceId)
    signature = _bindingSignature(source.orderBinding, source.receiptBinding)
    cacheKey = None
    if policyVersion is not None:
        cacheKey = _cacheKey(
            kind="metric",
            code=obj.code,
            user=user,
            params=normalized,
            today=today,
            policyVersion=policyVersion,
            bindingSignature=signature,
            metricCode=kpi.kpi_code,
        )
        hit = _INSTANCE_CACHE.get(cacheKey)
        if hit is not None and hit[0] > datetime.now().timestamp():
            return hit[1]

    try:
        raw = await _executeControlled(
            session,
            source,
            filters,
            today=today,
            withLines=False,
            offset=0,
            limit=1,
        )
    except _Unavailable as exc:
        return MetricExplanationRead(
            code=obj.code,
            metric_code=kpi.kpi_code,
            state=METRIC_STATE_UNAVAILABLE,
            metric=_metricRead(kpi),
            c4=c4,
            source="LEGACY_PENDING_DELIVERY_QUERY",
            semantic_version=None,
            filters=_filtersState(normalized),
            time=timeWindow,
            reason=exc.reason,
            warnings=[*warnings, exc.detail],
        )
    result = MetricExplanationRead(
        code=obj.code,
        metric_code=kpi.kpi_code,
        state=METRIC_STATE_READY,
        metric=_metricRead(kpi),
        c4=c4,
        source="LEGACY_PENDING_DELIVERY_QUERY",
        semantic_version=None,
        filters=_filtersState(normalized),
        time=timeWindow,
        summary=_mapSummary(raw["summaryRows"] or []),
        excluded_rows=_mapExcluded(raw["excludedRows"] or []),
        drilldown_path=_drilldownPath(obj.code, normalized, overdueOnly=True),
        warnings=warnings,
    )
    if cacheKey is not None:
        _INSTANCE_CACHE[cacheKey] = (
            datetime.now().timestamp() + _cacheTtl(datetime.now()),
            result,
        )
    return result
