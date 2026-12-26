"""ONT-04 · 对象指标解释（T04）。

**语义层消费 C4（P1-04 受控查询）**：C4 已交付后，指标解释的
**语义版本 / 粒度 / 单位 / 受控过滤 / 时间窗 / 生效组织 / 脱敏列**改为消费
C4 的编译结果（接线层见 ``object_metric_c4``；版本一律来自 ONT-03
``semantic_release``，不建第二套版本体系）。

**开关**：`ENABLE_SEMANTIC_QUERY`（默认关）。开关关闭 ⇒ **不调用 C4**，
响应与接线前逐字段一致（``c4.available=false``、``reason="C4_NOT_DELIVERED"``、
``semanticVersion=null``、legacy 只读汇总）。

**legacy 只读口径**（采购未交 / 逾期 / 异常行）仍由 ``object_instance_service``
的受控 SQL 构形提供 —— C4 不表达采购域业务语义；两者在响应里各归其位
（``c4.*`` = 语义层，``summary`` / ``excludedRows`` = legacy 汇总层）。
"""

from __future__ import annotations

from datetime import datetime
from urllib.parse import quote

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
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
from app.services import object_instance_service as _instanceService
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
    _Unavailable,
)
from app.services.object_metric_c4 import MetricC4Plan, consumeMetricC4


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


def _metricRead(
    kpi: KpiCatalog, *, unitOverride: str | None = None
) -> MetricDefinitionRead:
    return MetricDefinitionRead(
        id=kpi.id,
        kpi_code=kpi.kpi_code,
        kpi_name=kpi.kpi_name,
        business_definition=kpi.business_definition,
        formula=kpi.formula,
        numerator=kpi.numerator,
        denominator=kpi.denominator,
        grain=kpi.grain,
        unit=unitOverride or kpi.unit,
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


def _c4Availability(plan: MetricC4Plan | None) -> C4Availability:
    """把 C4 语义层投影成 ``C4Availability``（不可用时如实标记，不伪造版本）。"""
    if plan is None:
        return C4Availability(
            available=False,
            provider="P1-04",
            reason=C4_NOT_DELIVERED_REASON,
            required_contract=list(C4_REQUIRED_CONTRACT),
        )
    if not plan.available:
        return C4Availability(
            available=False,
            provider="P1-04",
            reason=plan.reason or C4_NOT_DELIVERED_REASON,
            required_contract=list(C4_REQUIRED_CONTRACT),
        )
    return C4Availability(
        available=True,
        provider="P1-04",
        reason=None,
        required_contract=list(C4_REQUIRED_CONTRACT),
        contract_version=plan.contractVersion,
        semantic_release_id=plan.semanticReleaseId,
        semantic_manifest_hash=plan.semanticManifestHash,
        semantic_schema_version=plan.semanticSchemaVersion,
        semantic_release_domain=plan.semanticReleaseDomain,
        semantic_release_status=plan.semanticReleaseStatus,
        semantic_base_release_id=plan.semanticBaseReleaseId,
        source=plan.source,
        grain=plan.grain,
        unit=plan.unit,
        metrics=list(plan.metrics),
        filters=list(plan.filters),
        time_window=plan.timeWindow,
        effective_org_codes=plan.effectiveOrgCodes,
        masked_properties=list(plan.maskedProperties),
        query_hash=plan.queryHash,
        instance_key_contract=plan.instanceKeyContract,
        unmapped_legacy_filters=list(plan.unmappedLegacyFilters),
    )


def _warningsOf(plan: MetricC4Plan | None) -> list[str]:
    """指标解释的口径说明（开关关时保持接线前文案逐字一致）。"""
    if plan is None:
        return [
            "C4（P1-04 受控查询）尚未交付：semanticVersion 未知，以下为 legacy 只读口径汇总",
        ]
    if not plan.available:
        return [
            f"C4（P1-04 受控查询）不可用（{plan.reason}）："
            "semanticVersion 未知，以下为 legacy 只读口径汇总",
        ]
    warnings = [
        "指标语义口径来自 C4 受控查询（P1-04）的已激活语义发布；"
        "汇总口径仍为 legacy 只读口径（采购未交 / 逾期 / 异常行）",
    ]
    if plan.unmappedLegacyFilters:
        warnings.append(
            "以下 legacy 过滤无法用 C4 语义表达（本次语义计划未包含）："
            + "、".join(plan.unmappedLegacyFilters)
        )
    return warnings


def _metricUnitOf(plan: MetricC4Plan | None) -> str | None:
    """C4 指标单位（无指标 / 单位不一致 ⇒ ``None``，**不编造**）。"""
    if plan is None or not plan.available:
        return None
    for metric in plan.metrics:
        if metric.unit:
            return metric.unit
    return plan.unit


async def _explainMetricUnified(
    session: AsyncSession,
    *,
    obj,
    kpi: KpiCatalog,
    user: CurrentUser,
    normalized: InstanceQueryParams,
    today,
    c4,
    c4Plan: MetricC4Plan | None,
    metricUnit: str | None,
    timeWindow: MetricTimeWindow,
    warnings: list[str],
    filtersState,
) -> MetricExplanationRead:
    """统一语义查询路径（``UNIFIED_SEMANTIC_QUERY_ENTRIES`` 含 workbench_summary）。"""
    from app.services.unified_semantic_query import (
        UnifiedQueryRequest,
        runUnifiedQuery,
    )

    pinnedVersion = normalized.semanticVersion or (
        c4Plan.semanticVersion if c4Plan is not None and c4Plan.available else None
    )
    pinnedRelease = normalized.releaseId or (
        c4Plan.semanticReleaseId if c4Plan is not None and c4Plan.available else None
    )
    request = UnifiedQueryRequest(
        objectCode=obj.code,
        metricCode=kpi.kpi_code,
        orgCodes=normalized.orgCodes,
        supplierKeys=normalized.supplierKeys,
        materialKeys=normalized.materialKeys,
        dateFrom=normalized.dateFrom,
        dateTo=normalized.dateTo,
        monthsBack=normalized.monthsBack,
        minOverdueDays=normalized.minOverdueDays,
        overdueOnly=normalized.overdueOnly,
        offset=normalized.offset,
        limit=normalized.limit,
        semanticVersion=pinnedVersion,
        releaseId=pinnedRelease,
        validityAt=normalized.validityAt,
    )
    outcome = await runUnifiedQuery(
        session,
        request,
        user=user,
        today=today,
        withLines=False,
        kind="metric",
    )
    if outcome.state == "UNAVAILABLE":
        combined = list(warnings)
        if outcome.detail and outcome.detail not in combined:
            combined.append(outcome.detail)
        combined.extend(outcome.warnings)
        return MetricExplanationRead(
            code=obj.code,
            metric_code=kpi.kpi_code,
            state=METRIC_STATE_UNAVAILABLE,
            metric=_metricRead(kpi, unitOverride=metricUnit),
            c4=c4,
            source="UNIFIED_SEMANTIC_QUERY",
            semantic_version=outcome.semanticVersion,
            filters=filtersState,
            time=timeWindow,
            reason=outcome.reason,
            warnings=combined,
        )
    finalUnit = outcome.unit or metricUnit
    metric = _metricRead(kpi, unitOverride=finalUnit)
    combined = [*warnings, *outcome.warnings]
    return MetricExplanationRead(
        code=obj.code,
        metric_code=kpi.kpi_code,
        state=METRIC_STATE_READY,
        metric=metric,
        c4=c4,
        source="UNIFIED_SEMANTIC_QUERY",
        semantic_version=outcome.semanticVersion,
        filters=filtersState,
        time=timeWindow,
        summary=_mapSummary(outcome.summaryRows or []),
        excluded_rows=_mapExcluded(outcome.excludedRows or []),
        drilldown_path=_drilldownPath(obj.code, normalized, overdueOnly=True),
        warnings=combined,
    )


async def explainMetric(
    session: AsyncSession,
    code: str,
    metricCode: str,
    *,
    user: CurrentUser,
    params: InstanceQueryParams,
) -> MetricExplanationRead:
    """指标解释：消费 C4 语义层（开关开）+ legacy 只读汇总（不伪造版本）。"""
    obj, headerClass = await _loadObject(session, code)
    metricRow = await _findAttachedMetric(session, code, metricCode)
    if metricRow is None:
        raise NotFoundError(f"业务对象 {code} 未关联指标 {metricCode}")
    _link, kpi = metricRow
    normalized = _normalizeParams(params)
    today = _instanceService._businessToday(normalized)
    semanticQueryEnabled = bool(getSettings().enableSemanticQuery)
    c4Plan: MetricC4Plan | None = None
    if headerClass is None:
        noBindingWarnings = (
            ["对象未绑定主类，无法计算实例指标；C4 尚未交付（P1-04）"]
            if not semanticQueryEnabled
            else ["对象未绑定主类，无法计算实例指标（C4 语义层同样要求头类已绑定）"]
        )
        return MetricExplanationRead(
            code=obj.code,
            metric_code=kpi.kpi_code,
            state=METRIC_STATE_UNAVAILABLE,
            metric=_metricRead(kpi),
            c4=_c4Availability(None),
            source="LEGACY_PENDING_DELIVERY_QUERY",
            semantic_version=None,
            filters=_filtersState(normalized),
            time=MetricTimeWindow(
                today=today.isoformat(),
                date_from=normalized.dateFrom,
                date_to=normalized.dateTo,
                months_back=normalized.monthsBack,
            ),
            reason="NO_BINDING",
            warnings=noBindingWarnings,
        )
    await _ensureQueryable(session, headerClass, user)
    if semanticQueryEnabled:
        c4Plan = await consumeMetricC4(
            session,
            objectCode=code,
            kpiCode=kpi.kpi_code,
            params=normalized,
            user=user,
            today=today,
        )
    c4 = _c4Availability(c4Plan)
    semanticVersion = c4Plan.semanticVersion if c4Plan and c4Plan.available else None
    metricUnit = _metricUnitOf(c4Plan)
    metric = _metricRead(kpi, unitOverride=metricUnit)
    timeWindow = MetricTimeWindow(
        today=today.isoformat(),
        date_from=normalized.dateFrom,
        date_to=normalized.dateTo,
        months_back=normalized.monthsBack,
    )
    if c4Plan is not None and c4Plan.available and c4Plan.timeWindow is not None:
        timeWindow = MetricTimeWindow(
            today=today.isoformat(),
            date_from=c4Plan.timeWindow.date_from,
            date_to=c4Plan.timeWindow.date_to,
            months_back=normalized.monthsBack,
        )
    warnings = _warningsOf(c4Plan)
    from app.services.unified_semantic_query import unifiedQueryEnabled

    if unifiedQueryEnabled("workbench_summary"):
        return await _explainMetricUnified(
            session,
            obj=obj,
            kpi=kpi,
            user=user,
            normalized=normalized,
            today=today,
            c4=c4,
            c4Plan=c4Plan,
            metricUnit=metricUnit,
            timeWindow=timeWindow,
            warnings=warnings,
            filtersState=_filtersState(normalized),
        )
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
            metric=metric,
            c4=c4,
            source="LEGACY_PENDING_DELIVERY_QUERY",
            semantic_version=semanticVersion,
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
            semanticVersion=semanticVersion,
            releaseId=normalized.releaseId,
            validityAt=normalized.validityAt,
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
            metric=metric,
            c4=c4,
            source="LEGACY_PENDING_DELIVERY_QUERY",
            semantic_version=semanticVersion,
            filters=_filtersState(normalized),
            time=timeWindow,
            reason=exc.reason,
            warnings=[*warnings, exc.detail],
        )
    result = MetricExplanationRead(
        code=obj.code,
        metric_code=kpi.kpi_code,
        state=METRIC_STATE_READY,
        metric=metric,
        c4=c4,
        source="LEGACY_PENDING_DELIVERY_QUERY",
        semantic_version=semanticVersion,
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
