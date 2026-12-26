"""ONT-04 · 对象实例列表与指标解释（V1.4）。

职责：
- T02 权限边界：对象可查询性复用 ``resolveObjectTableAccess``（对象头表资产授权，
  fail-closed）；执行层仍走 ``business_db_pool`` 守卫（行/列策略由它施加）。
- T03 实例列表：按对象能力加载、稳定分页、行键含组织、合计独立于当前页；
  无绑定 / 无权 / 无结果 / 服务不可用四种状态分开。
- T04 指标解释：**C4 尚未交付（P1-04）** ⇒ 契约字段如实标 ``c4.available=false``、
  ``semanticVersion=null``，先用 legacy 只读口径（同一套 SQL 构形）给出普通未交、
  逾期、缺日期与异常行，并在 ``warnings`` 明示未消费 C4。

缓存：进程内 TTL=60s；键包含 **身份（user/roles/orgs）+ 过滤范围 + 权限版本 +
语义版本 + 知识版本 + 绑定签名 + 日期/分页**（T02：切用户或缩权不复用更宽缓存）。
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import (
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionDeniedError,
    TableAccessDenied,
    TableAclUnavailable,
    ValidationError,
)
from app.domain.models import BusinessObject, OntologyClass
from app.infrastructure.request_scope import currentScope
from app.schemas.object_knowledge import (
    INSTANCE_STATE_EMPTY,
    INSTANCE_STATE_NO_BINDING,
    INSTANCE_STATE_READY,
    INSTANCE_STATE_UNAVAILABLE,
    ExcludedRowRead,
    InstanceFilterState,
    InstanceListRead,
    InstanceResumePosition,
    InstanceRow,
    InstanceSummary,
    InstanceUnitBucket,
)
from app.services.messages_zh import MSG_BUSINESS_OBJECT_NOT_FOUND
from app.services.object_instance_query import (
    MAX_INSTANCE_PAGE_SIZE,
    ControlledInstanceFilters,
    InstanceBindingCapabilities,
    InstanceQueryUnavailable,
    buildControlledCountSql,
    buildControlledExcludedSql,
    buildControlledLinesSql,
    buildControlledSummarySql,
    resolveInstanceBindingCapabilities,
)
from app.services.object_workbench_access import resolveObjectTableAccess
from app.services.ontology_binding_resolver import ResolvedBinding
from app.services.pending_delivery_query import (
    enrichPendingLineRows,
    resolveMaterialKeys,
    resolvePendingDeliveryBindings,
)
from app.services.procurement_datasource import (
    adapterFor as _adapterFor,
)
from app.services.procurement_datasource import (
    loadActiveDatasource as _loadActiveDatasource,
)
from app.services.procurement_query_utils import (
    MAX_LIMIT,
    SqlDialect,
    colValue,
)

logger = logging.getLogger(__name__)

#: C4 契约要求字段（用于如实对外声明「C4 尚未交付」时的缺口清单）。
C4_REQUIRED_CONTRACT = (
    "objectCode",
    "orgCodes",
    "conditions",
    "grain",
    "timeWindow",
    "pagination",
    "instanceRef",
    "semanticVersion",
)
C4_NOT_DELIVERED_REASON = "C4_NOT_DELIVERED"

#: 缓存 TTL（秒）与版本占位（C4 / 知识版本未接入时显式标记，不伪造）。
_CACHE_TTL_SECONDS = 60
_SEMANTIC_VERSION_UNSET = "UNSET"
_KNOWLEDGE_VERSION_UNSET = "UNSET"

#: 实例查询缓存：key → (过期时间戳, payload)。清空入口见 clearObjectInstanceCache。
_INSTANCE_CACHE: dict[str, tuple[float, Any]] = {}


def clearObjectInstanceCache() -> None:
    """清空对象实例 / 指标缓存（回退与身份切换时调用）。"""
    _INSTANCE_CACHE.clear()


@dataclass(frozen=True)
class InstanceQueryParams:
    """受控实例查询入参（服务端校验后的不可变快照）。"""

    orgCodes: tuple[str, ...] = ()
    supplierKeys: tuple[str, ...] = ()
    materialKeys: tuple[str, ...] = ()
    dateFrom: str | None = None
    dateTo: str | None = None
    monthsBack: int = 12
    minOverdueDays: int | None = None
    overdueOnly: bool = False
    offset: int = 0
    limit: int = 20
    #: 语义发布钉住（统一语义查询路径消费；旧路径忽略）。
    semanticVersion: str | None = None
    releaseId: int | None = None
    #: 请求业务时点（V1.5.2 INT-01；给出 ⇒ 「今天」取该时点的业务日并进入缓存隔离）。
    validityAt: datetime | None = None


def _today() -> date:
    """服务端当日日期（测试可 monkeypatch 固定时钟，禁止改生产时钟）。"""
    return date.today()


def _businessToday(params: InstanceQueryParams) -> date:
    """本次查询的「工厂当地日期」：有业务时点 ⇒ 该时点的业务日，否则 ``_today()``。"""
    if params.validityAt is None:
        return _today()
    from app.services.knowledge.validity_time import businessDateOf

    return businessDateOf(params.validityAt)


def _asFloat(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _asInt(value: Any) -> int:
    if value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _identityKey(user: CurrentUser | None) -> str:
    scope = currentScope()
    if scope is not None and scope.scope_kind == "user":
        return "scope:" + json.dumps(
            {
                "userId": scope.user_id,
                "username": scope.username,
                "roles": sorted(scope.role_codes),
                "orgs": sorted(scope.organization_ids),
            },
            sort_keys=True,
            ensure_ascii=False,
        )
    actor = getattr(user, "userId", None) or ""
    roles = sorted(getattr(user, "roles", ()) or ())
    return f"user:{actor}:{','.join(roles)}"


def _bindingSignature(
    orderBinding: ResolvedBinding, receiptBinding: ResolvedBinding
) -> str:
    parts = []
    for binding in (orderBinding, receiptBinding):
        columns = ",".join(
            f"{key}={value}" for key, value in sorted(binding.columns.items())
        )
        parts.append(f"{binding.qualifiedTable()}[{columns}]")
    return "|".join(parts)


async def _policyVersionOf(session: AsyncSession, datasourceId: int) -> int | None:
    from app.services.policy_version_service import readVersion

    try:
        return int(await readVersion(session, datasourceId=datasourceId))
    except Exception:  # noqa: BLE001 - 版本读不到 ⇒ 不读也不写缓存（执行守卫仍逐次判权）
        logger.warning("对象实例：读取权限版本失败 ds=%s", datasourceId, exc_info=True)
        return None


def _cacheKey(
    *,
    kind: str,
    code: str,
    user: CurrentUser | None,
    params: InstanceQueryParams,
    today: date,
    policyVersion: int | None,
    bindingSignature: str,
    metricCode: str | None = None,
    semanticVersion: str | None = None,
    releaseId: int | None = None,
    validityAt: datetime | None = None,
) -> str:
    payload = {
        "kind": kind,
        "code": code,
        "identity": _identityKey(user),
        "orgCodes": sorted(params.orgCodes),
        "suppliers": sorted(params.supplierKeys),
        "materials": sorted(params.materialKeys),
        "dateFrom": params.dateFrom,
        "dateTo": params.dateTo,
        "monthsBack": params.monthsBack,
        "minOverdueDays": params.minOverdueDays,
        "overdueOnly": params.overdueOnly,
        "offset": params.offset,
        "limit": params.limit,
        "today": today.isoformat(),
        "policyVersion": policyVersion,
        # 语义版本进入缓存键：C4 消费后语义版本变化 ⇒ 旧缓存不得复用。
        "semanticVersion": semanticVersion or _SEMANTIC_VERSION_UNSET,
        # 发布号 / 业务时点进入缓存键（任务书 T03：版本、时点、授权范围、数据戳隔离）。
        "releaseId": releaseId,
        "validityAt": validityAt.isoformat() if validityAt is not None else _SEMANTIC_VERSION_UNSET,
        "knowledgeVersion": _KNOWLEDGE_VERSION_UNSET,
        "binding": bindingSignature,
        "metric": metricCode,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _cacheTtl(now: datetime) -> float:
    midnight = datetime.combine(now.date() + timedelta(days=1), time.min)
    return max(60.0, (midnight - now).total_seconds())


class _Unavailable(Exception):
    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


def _normalizeTableName(sourceTable: str | None) -> str:
    if not sourceTable:
        return ""
    return sourceTable.split(".")[-1].strip().strip('"`[]').upper()


async def _loadObject(
    session: AsyncSession, code: str
) -> tuple[BusinessObject, OntologyClass | None]:
    obj = await session.get(BusinessObject, code)
    if obj is None:
        raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
    headerClass = None
    if obj.header_class_id is not None:
        headerClass = (
            await session.execute(
                select(OntologyClass).where(
                    OntologyClass.id == obj.header_class_id,
                    OntologyClass.valid_to.is_(None),
                )
            )
        ).scalar_one_or_none()
    return obj, headerClass


async def _ensureQueryable(
    session: AsyncSession, headerClass: OntologyClass | None, user: CurrentUser
) -> None:
    access = await resolveObjectTableAccess(
        session, headerClass=headerClass, userId=user.dbUserId
    )
    if not access.allowed:
        raise PermissionDeniedError(
            "无权查询该对象实例",
            details={
                "code": "OBJECT_INSTANCE_FORBIDDEN",
                "state": "FORBIDDEN",
                "reason": access.reason,
            },
        )


def _filtersState(params: InstanceQueryParams) -> InstanceFilterState:
    return InstanceFilterState(
        org_codes=list(params.orgCodes),
        supplier_keys=list(params.supplierKeys),
        material_keys=list(params.materialKeys),
        date_from=params.dateFrom,
        date_to=params.dateTo,
        months_back=params.monthsBack,
        min_overdue_days=params.minOverdueDays,
        overdue_only=params.overdueOnly,
    )


async def _buildControlledFilters(
    session: AsyncSession,
    *,
    orderBinding: ResolvedBinding,
    receiptBinding: ResolvedBinding,
    capabilities: InstanceBindingCapabilities,
    params: InstanceQueryParams,
) -> ControlledInstanceFilters:
    materialKeys = await resolveMaterialKeys(session, params.materialKeys)
    return ControlledInstanceFilters(
        orderBinding=orderBinding,
        receiptBinding=receiptBinding,
        capabilities=capabilities,
        orgCodes=tuple(params.orgCodes),
        supplierKeys=tuple(params.supplierKeys),
        materialKeys=materialKeys,
        dateFrom=params.dateFrom,
        dateTo=params.dateTo,
        monthsBack=params.monthsBack,
        minOverdueDays=params.minOverdueDays,
        overdueOnly=params.overdueOnly,
    )


@dataclass(frozen=True)
class _ResolvedSource:
    orderBinding: ResolvedBinding
    receiptBinding: ResolvedBinding
    capabilities: InstanceBindingCapabilities


async def _resolveSource(
    session: AsyncSession, headerClass: OntologyClass | None
) -> _ResolvedSource:
    if headerClass is None:
        raise _Unavailable("NO_BINDING", "对象未绑定主类")
    try:
        orderBinding, receiptBinding = await resolvePendingDeliveryBindings(session)
        capabilities = resolveInstanceBindingCapabilities(
            orderBinding, receiptBinding
        )
    except InstanceQueryUnavailable as exc:
        raise _Unavailable(exc.reason, exc.message) from exc
    except DomainError as exc:
        raise _Unavailable("BINDING_UNAVAILABLE", str(exc)) from exc
    expectedTable = _normalizeTableName(orderBinding.sourceTable)
    if _normalizeTableName(headerClass.source_table) != expectedTable:
        raise _Unavailable(
            "OBJECT_SOURCE_NOT_SUPPORTED",
            "该对象尚未接入受控实例查询（头表与采购只读服务绑定不一致）",
        )
    return _ResolvedSource(orderBinding, receiptBinding, capabilities)


async def _executeControlled(
    session: AsyncSession,
    source: _ResolvedSource,
    filters: ControlledInstanceFilters,
    *,
    today: date,
    withLines: bool,
    offset: int,
    limit: int,
) -> dict[str, Any]:
    """跑受控只读 SQL；权限/ACL 错误原样上抛，数据源执行失败转 UNAVAILABLE。"""
    try:
        ds = await _loadActiveDatasource(session, source.orderBinding.datasourceId)
    except ConflictError as exc:
        raise _Unavailable("DATASOURCE_UNAVAILABLE", str(exc)) from exc
    adapter = _adapterFor(source.orderBinding.datasourceId, ds)
    dialect = SqlDialect.fromAdapter(adapter).name
    summarySql = buildControlledSummarySql(filters, today=today, dialect=dialect)
    excludedSql = buildControlledExcludedSql(filters, today=today, dialect=dialect)
    try:
        summaryRows = await adapter.execute_read_only(summarySql)
        excludedRows = await adapter.execute_read_only(excludedSql)
        countRows = None
        lineRows = None
        if withLines:
            countRows = await adapter.execute_read_only(
                buildControlledCountSql(filters, today=today, dialect=dialect)
            )
            lineRows = await adapter.execute_read_only(
                buildControlledLinesSql(
                    filters,
                    today=today,
                    dialect=dialect,
                    limit=limit,
                    offset=offset,
                )
            )
    except (PermissionDeniedError, TableAccessDenied, TableAclUnavailable):
        raise
    except DomainError as exc:
        logger.warning("对象实例查询失败：%s", exc, exc_info=True)
        raise _Unavailable("SOURCE_QUERY_FAILED", "数据源执行查询失败") from exc
    except Exception as exc:  # noqa: BLE001 - 不把内部/连接细节带进响应
        logger.warning("对象实例查询异常：%s", exc, exc_info=True)
        raise _Unavailable("SOURCE_QUERY_FAILED", "数据源执行查询失败") from exc
    return {
        "summaryRows": summaryRows,
        "excludedRows": excludedRows,
        "countRows": countRows,
        "lineRows": lineRows,
    }


def _summaryBucket(row: dict[str, Any]) -> InstanceUnitBucket:
    """一行汇总 → 一个单位桶。"""
    return InstanceUnitBucket(
        unit=colValue(row, "UNIT"),
        open_lines=_asInt(colValue(row, "OPEN_LINES")),
        open_qty=_asFloat(colValue(row, "OPEN_QTY")),
        overdue_lines=_asInt(colValue(row, "OVERDUE_LINES")),
        overdue_qty=_asFloat(colValue(row, "OVERDUE_QTY")),
        normal_open_lines=_asInt(colValue(row, "NORMAL_OPEN_LINES")),
        normal_open_qty=_asFloat(colValue(row, "NORMAL_OPEN_QTY")),
        missing_date_lines=_asInt(colValue(row, "MISSING_DATE_LINES")),
        excluded_rows=_asInt(colValue(row, "EXCLUDED_ROWS")),
    )


def _mapSummary(rows: list[dict[str, Any]]) -> InstanceSummary:
    """汇总行（**一行一个单位**）→ 实例汇总（不跨单位加总）。

    - 计数（行数 / 异常行数）与单位无关 ⇒ 直接合计；
    - 数量只有**单一单位贡献**时才给合计值；多个单位各有量 ⇒ 数量字段为
      ``None`` + ``mixed_units=True``（分单位明细见 ``by_unit``）。
    """
    buckets = [_summaryBucket(row) for row in rows]
    if not buckets:
        return InstanceSummary()
    counts = InstanceSummary(
        open_lines=sum(bucket.open_lines for bucket in buckets),
        normal_open_lines=sum(bucket.normal_open_lines for bucket in buckets),
        overdue_lines=sum(bucket.overdue_lines for bucket in buckets),
        missing_date_lines=sum(bucket.missing_date_lines for bucket in buckets),
        excluded_rows=sum(bucket.excluded_rows for bucket in buckets),
    )
    contributing = [
        bucket
        for bucket in buckets
        if (bucket.open_qty or 0) > 0
        or (bucket.overdue_qty or 0) > 0
        or (bucket.normal_open_qty or 0) > 0
    ]
    if len(contributing) == 1:
        only = contributing[0]
        return counts.model_copy(
            update={
                "open_qty": only.open_qty,
                "overdue_qty": only.overdue_qty,
                "normal_open_qty": only.normal_open_qty,
                "unit": only.unit,
                "mixed_units": False,
                "by_unit": buckets,
            }
        )
    if not contributing:
        return counts.model_copy(
            update={
                "open_qty": 0.0,
                "overdue_qty": 0.0,
                "normal_open_qty": 0.0,
                "unit": buckets[0].unit if len(buckets) == 1 else None,
                "mixed_units": False,
                "by_unit": buckets,
            }
        )
    return counts.model_copy(
        update={
            "open_qty": None,
            "overdue_qty": None,
            "normal_open_qty": None,
            "unit": None,
            "mixed_units": True,
            "by_unit": buckets,
        }
    )


def _rowKey(orgCode: Any, poNo: Any, poLine: Any) -> str:
    return f"{orgCode or ''}:{poNo or ''}:{poLine or ''}"


def _mapExcluded(rows: list[dict[str, Any]]) -> list[ExcludedRowRead]:
    return [
        ExcludedRowRead(
            row_key=_rowKey(
                colValue(row, "ORG_CODE"),
                colValue(row, "PO_NO"),
                colValue(row, "PO_LINE_NO"),
            ),
            org_code=colValue(row, "ORG_CODE"),
            po_no=colValue(row, "PO_NO"),
            po_line=str(colValue(row, "PO_LINE_NO"))
            if colValue(row, "PO_LINE_NO") is not None
            else None,
            ordered_qty=_asFloat(colValue(row, "ORDERED_QTY")),
            open_qty=_asFloat(colValue(row, "OPEN_QTY")),
        )
        for row in rows
    ]


def _mapLineRow(row: dict[str, Any]) -> InstanceRow:
    orgCode = colValue(row, "ORG_CODE")
    poNo = colValue(row, "PO_NO")
    poLine = colValue(row, "PO_LINE_NO")
    expected = colValue(row, "EXPECTED_DATE")
    overdueDays = colValue(row, "OVERDUE_DAYS")
    supplierCode = colValue(row, "SUPPLIER_CODE")
    supplierHref = (
        f"/procurement/pending-delivery?supplierKeys={quote(str(supplierCode), safe='')}"
        if supplierCode
        else None
    )
    return InstanceRow(
        row_key=_rowKey(orgCode, poNo, poLine),
        org_code=orgCode,
        po_no=poNo,
        po_line=str(poLine) if poLine is not None else None,
        material_code=colValue(row, "ITEM_CODE"),
        material_desc=colValue(row, "MATERIAL_DESC"),
        supplier_code=supplierCode,
        supplier_name=colValue(row, "SUPPLIER_NAME"),
        unit=colValue(row, "UNIT"),
        ordered_qty=_asFloat(colValue(row, "ORDERED_QTY")),
        received_qty=_asFloat(colValue(row, "RECEIVED_QTY")),
        open_qty=_asFloat(colValue(row, "OPEN_QTY")),
        expected_date=str(expected) if expected is not None else None,
        overdue_days=_asInt(overdueDays) if overdueDays is not None else None,
        is_overdue=bool(overdueDays is not None and _asInt(overdueDays) > 0),
        date_missing=expected is None,
        line_status=colValue(row, "LINE_STATUS"),
        amount=_asFloat(colValue(row, "ORDER_AMT")),
        supplier_href=supplierHref,
    )


def _normalizeParams(params: InstanceQueryParams) -> InstanceQueryParams:
    limit = max(1, min(int(params.limit), MAX_INSTANCE_PAGE_SIZE, MAX_LIMIT * 4))
    offset = max(0, int(params.offset))
    validityAt = params.validityAt
    if validityAt is None:
        from app.services.knowledge.validity_time import requestValidityAt

        # 逐入口开关（行内默认关）：未显式给出时仅当 workbench 在名单内才固定当前时刻。
        validityAt = requestValidityAt("workbench")
    if validityAt is not None:
        from app.services.knowledge.validity_time import parseValidityAt

        validityAt = parseValidityAt(validityAt)
    return InstanceQueryParams(
        orgCodes=tuple(p.strip() for p in params.orgCodes if str(p).strip()),
        supplierKeys=tuple(p.strip() for p in params.supplierKeys if str(p).strip()),
        materialKeys=tuple(p.strip() for p in params.materialKeys if str(p).strip()),
        dateFrom=params.dateFrom,
        dateTo=params.dateTo,
        monthsBack=params.monthsBack,
        minOverdueDays=params.minOverdueDays,
        overdueOnly=bool(params.overdueOnly),
        offset=offset,
        limit=limit,
        semanticVersion=params.semanticVersion,
        releaseId=params.releaseId,
        validityAt=validityAt,
    )


async def _listInstancesUnified(
    session: AsyncSession,
    obj: BusinessObject,
    *,
    user: CurrentUser,
    normalized: InstanceQueryParams,
    filtersState: InstanceFilterState,
) -> InstanceListRead:
    """统一语义查询路径（``UNIFIED_SEMANTIC_QUERY_ENTRIES`` 含 workbench_drilldown）。"""
    from app.services.unified_semantic_query import (
        UnifiedQueryRequest,
        runUnifiedQuery,
    )

    request = UnifiedQueryRequest(
        objectCode=obj.code,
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
        semanticVersion=normalized.semanticVersion,
        releaseId=normalized.releaseId,
        validityAt=normalized.validityAt,
    )
    outcome = await runUnifiedQuery(
        session,
        request,
        user=user,
        today=_businessToday(normalized),
        withLines=True,
        kind="instances",
    )
    if outcome.state == "UNAVAILABLE":
        warnings = list(outcome.warnings)
        if outcome.detail and outcome.detail not in warnings:
            warnings.append(outcome.detail)
        return InstanceListRead(
            code=obj.code,
            state=INSTANCE_STATE_UNAVAILABLE,
            reason=outcome.reason,
            detail=outcome.detail,
            filters=filtersState,
            limit=normalized.limit,
            offset=normalized.offset,
            warnings=warnings,
            query_hash=outcome.queryHash,
        )
    total = outcome.total or 0
    enriched = await enrichPendingLineRows(session, outcome.lineRows or [])
    rows = [_mapLineRow(row) for row in enriched]
    nextOffset = (
        normalized.offset + len(rows)
        if normalized.offset + len(rows) < total
        else None
    )
    return InstanceListRead(
        code=obj.code,
        state=INSTANCE_STATE_EMPTY if total == 0 else INSTANCE_STATE_READY,
        total=total,
        offset=normalized.offset,
        limit=normalized.limit,
        rows=rows,
        summary=_mapSummary(outcome.summaryRows or []),
        excluded_rows=_mapExcluded(outcome.excludedRows or []),
        filters=filtersState,
        resume=InstanceResumePosition(
            offset=normalized.offset,
            limit=normalized.limit,
            next_offset=nextOffset,
            total=total,
        ),
        warnings=list(outcome.warnings),
        semantic_version=outcome.semanticVersion,
        semantic_release_id=outcome.semanticReleaseId,
        query_hash=outcome.queryHash,
    )


async def listInstances(
    session: AsyncSession,
    code: str,
    *,
    user: CurrentUser,
    params: InstanceQueryParams,
) -> InstanceListRead:
    """对象实例列表（状态可区分；过滤与计数在服务端权限范围内）。"""
    obj, headerClass = await _loadObject(session, code)
    normalized = _normalizeParams(params)
    filtersState = _filtersState(normalized)
    if headerClass is None:
        return InstanceListRead(
            code=obj.code,
            state=INSTANCE_STATE_NO_BINDING,
            reason="对象未绑定主类",
            filters=filtersState,
            limit=normalized.limit,
            offset=normalized.offset,
        )
    from app.services.unified_semantic_query import unifiedQueryEnabled

    if unifiedQueryEnabled("workbench_drilldown"):
        return await _listInstancesUnified(
            session,
            obj,
            user=user,
            normalized=normalized,
            filtersState=filtersState,
        )
    await _ensureQueryable(session, headerClass, user)
    today = _businessToday(normalized)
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
        return InstanceListRead(
            code=obj.code,
            state=INSTANCE_STATE_UNAVAILABLE,
            reason=exc.reason,
            detail=exc.detail,
            filters=filtersState,
            limit=normalized.limit,
            offset=normalized.offset,
            warnings=[exc.detail],
        )
    except ValidationError:
        raise

    policyVersion = await _policyVersionOf(session, source.orderBinding.datasourceId)
    signature = _bindingSignature(source.orderBinding, source.receiptBinding)
    cacheKey = None
    if policyVersion is not None:
        cacheKey = _cacheKey(
            kind="instances",
            code=obj.code,
            user=user,
            params=normalized,
            today=today,
            policyVersion=policyVersion,
            bindingSignature=signature,
            releaseId=normalized.releaseId,
            validityAt=normalized.validityAt,
        )
        hit = _INSTANCE_CACHE.get(cacheKey)
        nowTs = datetime.now().timestamp()
        if hit is not None and hit[0] > nowTs:
            return hit[1]

    try:
        raw = await _executeControlled(
            session,
            source,
            filters,
            today=today,
            withLines=True,
            offset=normalized.offset,
            limit=normalized.limit,
        )
    except _Unavailable as exc:
        return InstanceListRead(
            code=obj.code,
            state=INSTANCE_STATE_UNAVAILABLE,
            reason=exc.reason,
            detail=exc.detail,
            filters=filtersState,
            limit=normalized.limit,
            offset=normalized.offset,
            warnings=[exc.detail],
        )

    summary = _mapSummary(raw["summaryRows"] or [])
    total = (
        _asInt(colValue(raw["countRows"][0], "TOTAL_ROWS"))
        if raw["countRows"]
        else 0
    )
    enriched = await enrichPendingLineRows(session, raw["lineRows"] or [])
    rows = [_mapLineRow(row) for row in enriched]
    state = INSTANCE_STATE_EMPTY if total == 0 else INSTANCE_STATE_READY
    nextOffset = (
        normalized.offset + len(rows)
        if normalized.offset + len(rows) < total
        else None
    )
    result = InstanceListRead(
        code=obj.code,
        state=state,
        total=total,
        offset=normalized.offset,
        limit=normalized.limit,
        rows=rows,
        summary=summary,
        excluded_rows=_mapExcluded(raw["excludedRows"] or []),
        filters=filtersState,
        resume=InstanceResumePosition(
            offset=normalized.offset,
            limit=normalized.limit,
            next_offset=nextOffset,
            total=total,
        ),
    )
    if cacheKey is not None:
        _INSTANCE_CACHE[cacheKey] = (
            datetime.now().timestamp() + _cacheTtl(datetime.now()),
            result,
        )
    return result
