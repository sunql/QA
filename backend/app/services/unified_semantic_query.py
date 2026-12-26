"""统一语义查询服务（V1.5 B 线 · INT-01 · C4 下游贯通）。

**为什么单独一层**
────────────────
C4（``controlled_query_compiler`` / ``runtime_semantic_compiler``）只**编译**受控查询
计划，不执行业务查询；ONT-04 受控实例查询（``object_instance_query``）与采购待到货
（``pending_delivery_sql``）各有一套 SQL 构形与各自的汇总口径。于是同一业务问题
（谁在什么组织范围下欠交多少、逾期多少）**在不同入口算出的行 / 数值 / 单位可能不同**
⇒ 「下游直接消费 C4 结果、禁止另写统计口径」（总控 §8.2）无法落地。

本模块是 **B 线维护的那一份「统一语义查询服务」**：

1. **一个入口**：``runUnifiedQuery`` ⇒ 任何消费者（工作台汇总 / 下钻 / 采购 / 问答 /
   应用 / 外部接口）都经它取数，**不再各写一套统计口径**；
2. **统一对象键、指标编码、组织、时区、单位、业务时点、快照与语义发布号**
   （见 :class:`UnifiedQueryRequest` / :class:`UnifiedQueryOutcome`）；
3. **fail-closed**：绑定缺组织 / 状态 / 来源 / 单位键 ⇒ 「不可用 + 可诊断原因码」，
   **绝不降级成全量查询或零值**（任务书 C01 / C07）；
4. **快照诚实**：语义发布号一律来自 ONT-03 ``semantic_release``（草稿不参与、
   未激活不参与）；取不到 ⇒ 如实标 ``unknown`` + 原因码，**不编造版本号**；
5. **行级新鲜度戳**：缓存键绑定**行级摘要**（不是总量）⇒ 同日补收 / 冲销 /
   跨行等量调整都会让缓存失效（任务书 C04：不能仅凭总量判定缓存有效）。

**与既有路径的关系**
--------------------
- SQL 构形**复用** ``object_instance_query``（#269/#277 的组织键 / 关闭行 / 净收货 /
   冲销 / 单位分组口径），**不改** ``pending_delivery_query`` /
   ``pending_delivery_sql`` / ``object_instance_query``；
- 本模块**新增**的是「统一契约 + 行级数据戳 + 语义版本投影 + 逐入口开关」，
   不另立第二套采购口径。

**逐入口开关**（回退步骤）
--------------------------
``UNIFIED_SEMANTIC_QUERY_ENTRIES``（逗号分隔）列出**已切到统一服务**的入口；
清空 ⇒ 全部入口回到旧路径（逐字段行为不变）。入口 id 见
:data:`UNIFIED_QUERY_ENTRIES`。
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.dependencies import CurrentUser
from app.domain.controlled_query_schemas import C4_CONTRACT_VERSION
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
from app.services.knowledge.validity_time import parseValidityAt
from app.services.object_instance_query import (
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
    resolveMaterialKeys,
    resolvePendingDeliveryBindings,
)
from app.services.procurement_datasource import adapterFor as _adapterFor
from app.services.procurement_datasource import loadActiveDatasource as _loadActiveDatasource
from app.services.procurement_query_utils import (
    SqlDialect,
    colValue,
    receiptAggregate,
)
from app.services.semantic_version_ref import resolveSemanticRelease

logger = logging.getLogger(__name__)

#: 统一服务支持的**入口 id**（逐入口开关用；改口径前先看这张表）。
UNIFIED_QUERY_ENTRIES: tuple[str, ...] = (
    "workbench_summary",       # 工作台 · 指标汇总（ONT-04 指标解释）
    "workbench_drilldown",     # 工作台 · 实例下钻（ONT-04 实例列表）
    "procurement_pending",     # 采购 · 待到货只读面
    "chat",                    # 问答 · 工具取数
    "ai_application",          # AI 应用 · 指标查询
    "external_rest",           # 外部 REST / MCP
)

#: 行级摘要的**行数上限**：超过 ⇒ 不产出数据戳 ⇒ 调用方**绕过缓存**
#: （宁可少命中缓存，也不用可能过期的缓存；**不得**降级成总量戳）。
MAX_DIGEST_ROWS = 20000

#: 缓存 TTL（秒）：沿用 ONT-04 的「距当日午夜」口径（同日复用、跨天自然失效）。
_CACHE_TTL_SECONDS = 60
_SEMANTIC_VERSION_UNSET = "UNSET"
_KNOWLEDGE_VERSION_UNSET = "UNSET"

#: 统一服务的结果缓存：key → (过期时间戳, 结果)。清空入口见 clearUnifiedQueryCache。
_UNIFIED_CACHE: dict[str, tuple[float, Any]] = {}


def clearUnifiedQueryCache() -> None:
    """清空统一服务的查询缓存（回退 / 权限版本变更时调用）。"""
    _UNIFIED_CACHE.clear()


class _Unavailable(Exception):
    """服务不可用（绑定缺口 / 数据源不可用 / 执行失败）⇒ 稳定原因码 + 人读说明。"""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


# ── 统一契约 ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class UnifiedQueryRequest:
    """统一语义查询入参（不可变；**全部**在服务端校验后入参）。

    **统一口径的七个键**（任务书 §2 ②）：

    ==============  ==========================================================
    键              含义
    ==============  ==========================================================
    对象键          ``objectCode``（业务对象 code；头类由绑定解析，不信任请求体）
    指标编码        ``metricCode``（KPI 目录码；``None`` ⇒ 只取实例明细）
    组织            ``orgCodes``（空 ⇒ 服务端按授权范围推导，**不**扩权）
    时区 / 业务时点  ``today``（工厂当地日期；由调用方注入，测试可固定）
    单位            由**绑定逐行单位**决定（不同单位不直接加总）
    快照            ``semanticVersion`` / ``releaseId``（钉住已激活发布）
    语义发布号      由 ONT-03 ``semantic_release`` 解析（不编造）
    ==============  ==========================================================
    """

    objectCode: str
    metricCode: str | None = None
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
    #: 钉住语义发布（两者任一）；``None`` ⇒ 取当前已激活发布。
    semanticVersion: str | None = None
    releaseId: int | None = None
    #: 请求业务时点（V1.5.2 INT-01；UTC 带时区或可解析 ISO 文本）。
    #: 给出 ⇒ 归一后进入 ``queryHash`` / 缓存键（时点隔离）；业务日由调用方取。
    validityAt: datetime | None = None
    #: V1.5.2 R1：AI 应用数据集查询适配（``ApplicationDatasetQuery``；由
    #: ``ai_application_runtime`` 构造 —— 服务端已解析授权组织的当前授权）。
    #: 给出 ⇒ 走应用数据集适配分支（不要求本体绑定）；缺省 ⇒ 原受控实例查询。
    application: Any | None = None


@dataclass(frozen=True)
class UnifiedQueryOutcome:
    """统一语义查询结果（不可变）。

    **状态分离**（禁止把「查不到」与「查不动」混同）：

    - ``READY``：有行且口径可用；
    - ``EMPTY``：口径可用但范围内无行（**不是**零值降级）；
    - ``UNAVAILABLE``：口径不可用（缺键 / 数据源不可用 / 语义版本不可用）
      ⇒ 带 ``reason`` 稳定原因码与 ``detail`` 人读说明，**绝不返回全量或零值**。
    """

    state: str
    reason: str | None = None
    detail: str | None = None
    summaryRows: list[dict[str, Any]] = field(default_factory=list)
    excludedRows: list[dict[str, Any]] = field(default_factory=list)
    countRows: list[dict[str, Any]] = field(default_factory=list)
    lineRows: list[dict[str, Any]] = field(default_factory=list)
    total: int | None = None
    #: 本次唯一贡献数量的单位（多单位 ⇒ ``None`` + ``mixedUnits=True``）。
    unit: str | None = None
    mixedUnits: bool = False
    #: 指标编码（统一契约字段；``None`` ⇒ 仅实例明细口径）。
    metricCode: str | None = None
    #: 语义发布号（来自 ONT-03；取不到 ⇒ ``None`` + ``semanticReason``）。
    semanticVersion: str | None = None
    semanticReleaseId: int | None = None
    semanticManifestHash: str | None = None
    semanticSchemaVersion: str | None = None
    semanticReason: str | None = None
    queryHash: str | None = None
    contractVersion: str = C4_CONTRACT_VERSION
    #: 行级数据新鲜度戳（缓存键的一部分）。
    dataStamp: str | None = None
    #: 本次请求固定的业务时点（UTC 带时区；未给出 ⇒ ``None``）。
    validityAt: datetime | None = None
    warnings: list[str] = field(default_factory=list)
    #: V1.5.2 R1：应用数据集查询结果（仅 ``application`` 分支填充；与旧直查结果同形）。
    applicationResult: dict[str, Any] | None = None


# ── 逐入口开关 ──────────────────────────────────────────────────────────────


def unifiedQueryEntries() -> tuple[str, ...]:
    """当前已切到统一服务的入口 id（``UNIFIED_SEMANTIC_QUERY_ENTRIES``）。"""
    raw = str(getSettings().unifiedSemanticQueryEntries or "")
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def unifiedQueryEnabled(entry: str) -> bool:
    """某入口是否已切到统一服务（**逐入口**可关 ⇒ 回退粒度 = 入口）。"""
    return entry in unifiedQueryEntries()


# ── 低层：绑定 / 能力 / 执行（从 ONT-04 受控实例查询迁入，供两处共用）─────


@dataclass(frozen=True)
class _ResolvedSource:
    orderBinding: ResolvedBinding
    receiptBinding: ResolvedBinding
    capabilities: InstanceBindingCapabilities


def _normalizeTableName(sourceTable: str | None) -> str:
    if not sourceTable:
        return ""
    return sourceTable.split(".")[-1].strip().strip('"`[]').upper()


async def loadObject(
    session: AsyncSession, code: str
) -> tuple[BusinessObject, OntologyClass | None]:
    """业务对象 + 生效头类（头类缺失 ⇒ ``None`` ⇒ 入口报「未绑定主类」）。"""
    obj = await session.get(BusinessObject, code)
    if obj is None:
        raise NotFoundError(f"业务对象 {code} 不存在")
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


async def ensureQueryable(
    session: AsyncSession, headerClass: OntologyClass | None, user: CurrentUser
) -> None:
    """对象可查询性（对象头表资产授权，fail-closed ⇒ 403）。"""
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


async def resolveSource(
    session: AsyncSession, headerClass: OntologyClass | None
) -> _ResolvedSource:
    """解析采购只读绑定 + 能力（缺组织 / 状态 / 来源 / 单位键 ⇒ 不可用 + 原因码）。"""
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


async def buildControlledFilters(
    session: AsyncSession,
    *,
    orderBinding: ResolvedBinding,
    receiptBinding: ResolvedBinding,
    capabilities: InstanceBindingCapabilities,
    params: UnifiedQueryRequest,
) -> ControlledInstanceFilters:
    """受控过滤（物料名经 MDM 解析；解析不到 ⇒ 拒绝，不静默丢过滤条件）。"""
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


async def executeControlled(
    session: AsyncSession,
    source: _ResolvedSource,
    filters: ControlledInstanceFilters,
    *,
    today: date,
    withLines: bool,
    offset: int,
    limit: int,
) -> dict[str, Any]:
    """跑受控只读 SQL；权限 / ACL 错误原样上抛，数据源执行失败 ⇒ 不可用。"""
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
        logger.warning("统一语义查询失败：%s", exc, exc_info=True)
        raise _Unavailable("SOURCE_QUERY_FAILED", "数据源执行查询失败") from exc
    except Exception as exc:  # noqa: BLE001 - 不把内部 / 连接细节带进响应
        logger.warning("统一语义查询异常：%s", exc, exc_info=True)
        raise _Unavailable("SOURCE_QUERY_FAILED", "数据源执行查询失败") from exc
    return {
        "summaryRows": summaryRows,
        "excludedRows": excludedRows,
        "countRows": countRows,
        "lineRows": lineRows,
    }


# ── 行级数据新鲜度戳（缓存键的一部分）────────────────────────────────────


def _digestRowsSql(
    source: _ResolvedSource, filters: ControlledInstanceFilters, *, today: date, dialect: str
) -> str:
    """行级摘要 SQL：窗口内每条订单行 + 其净收货。

    **为什么按行而不是按总量**：任务书 C04 —— 「跨行等量调整」时总量不变但
    **行级结果变了** ⇒ 只看总量的戳会漏判 ⇒ 缓存会返回错误行。
    """
    d = SqlDialect(dialect)
    order = source.orderBinding
    receipt = source.receiptBinding
    caps = source.capabilities
    groupColumns: list[str] = [caps.orgProperty]
    unit = caps.unitCapability
    if unit.hasReceiptUnit and unit.unitProperty in receipt.columns:
        groupColumns.append(unit.unitProperty)
    if caps.sourceProperty and caps.sourceProperty in receipt.columns:
        groupColumns.append(caps.sourceProperty)
    window = filters.windowSql(today, alias="PO")
    poNoSubquery = (
        f"SELECT PO.{order.column('PO_NO')} FROM {order.qualifiedTable()} PO"
        f" WHERE {window}"
    )
    aggregate = receiptAggregate(
        receipt, poNoSubquery=poNoSubquery, groupColumns=tuple(groupColumns)
    )
    join = (
        f" LEFT JOIN {aggregate} R"
        f" ON R.PO_NO = O.{order.column('PO_NO')}"
        f" AND R.PO_LINE_NO = O.{order.column('PO_LINE_NO')}"
        f" AND R.{caps.orgProperty} = O.{order.column(caps.orgProperty)}"
    )
    if unit.hasReceiptUnit and unit.unitProperty in receipt.columns:
        join += f" AND R.{unit.unitProperty} = O.{unit.unitProperty}"
    if caps.sourceProperty and caps.sourceProperty in receipt.columns:
        join += f" AND R.{caps.sourceProperty} = O.{order.column(caps.sourceProperty)}"
    statusCol = order.column(caps.statusProperty)
    selectColumns = ", ".join(
        [
            f"O.{order.column('PO_NO')} AS PO_NO",
            f"O.{order.column('PO_LINE_NO')} AS PO_LINE_NO",
            f"O.{order.column(caps.orgProperty)} AS ORG_CODE",
            f"O.{order.column('PO_QTY')} AS PO_QTY",
            f"O.{order.column('EXP_RCV_DATE')} AS EXP_RCV_DATE",
            f"O.{statusCol} AS LINE_STATUS",
            f"{d.coalesce('R.RECEIVED_QTY', '0')} AS RECEIVED_QTY",
        ]
    )
    return (
        f"SELECT {selectColumns} FROM {order.qualifiedTable()} O{join}"
        f" WHERE {filters.windowSql(today, alias='O')}"
    )


async def readDataStamp(
    session: AsyncSession,
    source: _ResolvedSource,
    filters: ControlledInstanceFilters,
    *,
    today: date,
) -> tuple[str | None, str | None]:
    """行级数据新鲜度戳 ⇒ ``(stamp, reason)``。

    - 成功 ⇒ ``(sha256(行级摘要)[:32], None)``；
    - 行数超上限 ⇒ ``(None, "DIGEST_ROWS_EXCEEDED")`` ⇒ 调用方**绕过缓存**；
    - 执行失败 ⇒ ``(None, 原因码)`` ⇒ 调用方**绕过缓存**（不猜、不静默）。
    """
    try:
        ds = await _loadActiveDatasource(session, source.orderBinding.datasourceId)
        adapter = _adapterFor(source.orderBinding.datasourceId, ds)
        dialect = SqlDialect.fromAdapter(adapter).name
        rows = await adapter.execute_read_only(
            _digestRowsSql(source, filters, today=today, dialect=dialect)
        )
    except (PermissionDeniedError, TableAccessDenied, TableAclUnavailable):
        raise
    except Exception as exc:  # noqa: BLE001 - 戳失败 ⇒ 不用缓存，不影响业务结果
        logger.warning("数据新鲜度戳读取失败：%s", exc, exc_info=True)
        return None, "DIGEST_UNAVAILABLE"
    if len(rows) > MAX_DIGEST_ROWS:
        return None, "DIGEST_ROWS_EXCEEDED"
    payload = sorted(
        "|".join(
            str(colValue(row, name) or "")
            for name in (
                "ORG_CODE",
                "PO_NO",
                "PO_LINE_NO",
                "PO_QTY",
                "EXP_RCV_DATE",
                "LINE_STATUS",
                "RECEIVED_QTY",
            )
        )
        for row in rows
    )
    raw = json.dumps(payload, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32], None


# ── 语义版本投影（发布号来自 ONT-03；草稿 / 未激活不参与）─────────────────


async def resolveSemanticVersion(
    session: AsyncSession,
    *,
    objectCode: str,
    semanticVersion: str | None = None,
    releaseId: int | None = None,
) -> tuple[Any | None, str | None]:
    """语义版本标识 ⇒ ``(SemanticVersionRef | None, reason | None)``。

    取不到 ⇒ ``(None, C4 稳定原因码)`` ⇒ 上层如实标 ``semanticVersion=None`` +
    原因，**不编造版本号**（任务书 C05：版本可追溯，草稿不参与）。
    """
    try:
        _snapshot, ref = await resolveSemanticRelease(
            session,
            releaseId=releaseId,
            version=semanticVersion,
            objectCode=objectCode,
            allowDomainFallback=True,
        )
    except DomainError as exc:
        code = getattr(exc, "code", None)
        return None, (code if isinstance(code, str) and code else "c4_release_unavailable")
    return ref, None


# ── 统一入口 ────────────────────────────────────────────────────────────────


def _identityKey(user: CurrentUser | None) -> str:
    """身份指纹（请求作用域优先）：缓存**不得**跨身份复用。"""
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


def _cacheKey(
    *,
    kind: str,
    request: UnifiedQueryRequest,
    user: CurrentUser | None,
    today: date,
    dataStamp: str,
    semanticVersion: str | None,
    policyVersion: int | None,
    withLines: bool,
    validityAt: datetime | None = None,
    semanticReleaseId: int | None = None,
) -> str:
    payload = {
        "kind": kind,
        "object": request.objectCode,
        "metric": request.metricCode,
        "identity": _identityKey(user),
        "orgCodes": sorted(request.orgCodes),
        "suppliers": sorted(request.supplierKeys),
        "materials": sorted(request.materialKeys),
        "dateFrom": request.dateFrom,
        "dateTo": request.dateTo,
        "monthsBack": request.monthsBack,
        "minOverdueDays": request.minOverdueDays,
        "overdueOnly": request.overdueOnly,
        "offset": request.offset,
        "limit": request.limit,
        "withLines": withLines,
        "today": today.isoformat(),
        "policyVersion": policyVersion,
        "semanticVersion": semanticVersion or _SEMANTIC_VERSION_UNSET,
        "releaseId": request.releaseId,
        # 解析后的发布号 + 请求业务时点（任务书 T03：版本 / 时点 / 组织 / 数据戳隔离）。
        "semanticReleaseId": semanticReleaseId,
        "validityAt": (
            validityAt.isoformat()
            if validityAt is not None
            else _SEMANTIC_VERSION_UNSET
        ),
        "knowledgeVersion": _KNOWLEDGE_VERSION_UNSET,
        # 行级数据戳：补收 / 冲销 / 跨行等量调整 ⇒ 戳变 ⇒ 缓存失效。
        "data": dataStamp,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _queryHash(
    request: UnifiedQueryRequest,
    *,
    today: date,
    semanticVersion: str | None,
    validityAt: datetime | None = None,
) -> str:
    """规范化查询计划摘要（同权同快照同请求 ⇒ 同 hash；跨入口可比）。"""
    effectiveValidityAt = (
        validityAt if validityAt is not None else request.validityAt
    )
    payload: dict[str, Any] = {
        "contractVersion": C4_CONTRACT_VERSION,
        "objectCode": request.objectCode,
        "metricCode": request.metricCode,
        "orgCodes": sorted(request.orgCodes),
        "supplierKeys": sorted(request.supplierKeys),
        "materialKeys": sorted(request.materialKeys),
        "dateFrom": request.dateFrom,
        "dateTo": request.dateTo,
        "monthsBack": request.monthsBack,
        "minOverdueDays": request.minOverdueDays,
        "overdueOnly": request.overdueOnly,
        "today": today.isoformat(),
        "semanticVersion": semanticVersion or _SEMANTIC_VERSION_UNSET,
        "validityAt": (
            effectiveValidityAt.isoformat()
            if effectiveValidityAt is not None
            else _SEMANTIC_VERSION_UNSET
        ),
    }
    application = getattr(request, "application", None)
    if application is not None:
        # 应用数据集分支：数据集 / 类型 / 筛选 / 参数 / 授权组织 / 指标版本进入 hash
        payload["application"] = {
            "datasetKey": getattr(application, "datasetKey", None),
            "kind": getattr(application, "kind", None),
            "filters": getattr(application, "filters", None),
            "parameters": getattr(application, "parameters", None),
            "authorizedOrganizations": sorted(
                getattr(application, "authorizedOrganizations", ()) or ()
            ),
            "metricCode": getattr(application, "metricCode", None),
            "metricVersion": getattr(application, "metricVersion", None),
        }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _cacheTtl(now: datetime) -> float:
    midnight = datetime.combine(now.date() + timedelta(days=1), time.min)
    return max(float(_CACHE_TTL_SECONDS), (midnight - now).total_seconds())


async def _policyVersionOf(session: AsyncSession, datasourceId: int) -> int | None:
    from app.services.policy_version_service import readVersion

    try:
        return int(await readVersion(session, datasourceId=datasourceId))
    except Exception:  # noqa: BLE001 - 版本读不到 ⇒ 不读也不写缓存
        logger.warning("统一语义查询：读取权限版本失败 ds=%s", datasourceId, exc_info=True)
        return None


def _unitOf(summaryRows: list[dict[str, Any]]) -> tuple[str | None, bool]:
    """本次唯一贡献数量的单位（多单位各有量 ⇒ ``(None, True)``，不跨单位加总）。"""
    buckets = [colValue(row, "UNIT") for row in summaryRows]
    contributing = {
        str(colValue(row, "UNIT"))
        for row in summaryRows
        if colValue(row, "UNIT") is not None
        and float(colValue(row, "OPEN_QTY") or 0) > 0
    }
    if len(contributing) == 1:
        return next(iter(contributing)), False
    if not contributing:
        return (str(buckets[0]) if len(buckets) == 1 and buckets[0] else None), False
    return None, True


async def runUnifiedQuery(
    session: AsyncSession,
    request: UnifiedQueryRequest,
    *,
    user: CurrentUser,
    today: date,
    withLines: bool = True,
    kind: str = "instances",
) -> UnifiedQueryOutcome:
    """**统一语义查询的唯一入口**。

    返回 :class:`UnifiedQueryOutcome`；口径不可用 ⇒ ``state="UNAVAILABLE"`` +
    稳定原因码（**不返回全量 / 零值**）。
    """
    normalizedValidityAt = (
        parseValidityAt(request.validityAt)
        if request.validityAt is not None
        else None
    )
    if getattr(request, "application", None) is not None:
        # V1.5.2 R1：应用数据集查询适配（AI 应用运行层按统一服务取数）
        from app.services.ai_application_unified_adapter import (
            runApplicationDatasetQuery,
        )

        return await runApplicationDatasetQuery(
            session,
            request,
            user=user,
            today=today,
            validityAt=normalizedValidityAt,
        )
    obj, headerClass = await loadObject(session, request.objectCode)
    if headerClass is None:
        return UnifiedQueryOutcome(
            state="UNAVAILABLE",
            reason="NO_BINDING",
            detail="对象未绑定主类",
            metricCode=request.metricCode,
            queryHash=_queryHash(
                request,
                today=today,
                semanticVersion=None,
                validityAt=normalizedValidityAt,
            ),
            validityAt=normalizedValidityAt,
        )
    await ensureQueryable(session, headerClass, user)
    try:
        source = await resolveSource(session, headerClass)
        filters = await buildControlledFilters(
            session,
            orderBinding=source.orderBinding,
            receiptBinding=source.receiptBinding,
            capabilities=source.capabilities,
            params=request,
        )
    except _Unavailable as exc:
        return UnifiedQueryOutcome(
            state="UNAVAILABLE",
            reason=exc.reason,
            detail=exc.detail,
            metricCode=request.metricCode,
            queryHash=_queryHash(
                request,
                today=today,
                semanticVersion=None,
                validityAt=normalizedValidityAt,
            ),
            validityAt=normalizedValidityAt,
        )
    except ValidationError:
        raise

    ref, semanticReason = await resolveSemanticVersion(
        session,
        objectCode=request.objectCode,
        semanticVersion=request.semanticVersion,
        releaseId=request.releaseId,
    )
    semanticVersion = ref.version if ref is not None else None
    queryHash = _queryHash(
        request,
        today=today,
        semanticVersion=semanticVersion,
        validityAt=normalizedValidityAt,
    )
    pinned = bool(request.semanticVersion) or request.releaseId is not None
    if pinned and ref is None:
        # 显式钉住的发布不可用（草稿 / 未激活 / 不存在 / 完整性失败）⇒ 拒绝降级：
        # 不得悄悄改用「当前 ACTIVE」继续返回数据（任务书 T06 / C05）。
        return UnifiedQueryOutcome(
            state="UNAVAILABLE",
            reason=semanticReason or "c4_release_unavailable",
            detail="钉住的语义发布不可用（草稿 / 未激活 / 不存在）",
            metricCode=request.metricCode,
            semanticReason=semanticReason,
            queryHash=queryHash,
            validityAt=normalizedValidityAt,
        )

    policyVersion = await _policyVersionOf(session, source.orderBinding.datasourceId)
    dataStamp, stampReason = await readDataStamp(
        session, source, filters, today=today
    )
    warnings: list[str] = []
    if semanticReason is not None:
        warnings.append(
            f"语义版本不可用（{semanticReason}）：semanticVersion 未知，"
            "以下为受控只读口径结果"
        )
    if stampReason is not None:
        warnings.append(
            f"数据新鲜度戳不可用（{stampReason}）：本次不使用结果缓存"
        )

    cacheKey = None
    if dataStamp is not None and policyVersion is not None:
        cacheKey = _cacheKey(
            kind=kind,
            request=request,
            user=user,
            today=today,
            dataStamp=dataStamp,
            semanticVersion=semanticVersion,
            policyVersion=policyVersion,
            withLines=withLines,
            validityAt=normalizedValidityAt,
            semanticReleaseId=ref.releaseId if ref is not None else None,
        )
        hit = _UNIFIED_CACHE.get(cacheKey)
        if hit is not None and hit[0] > datetime.now().timestamp():
            return hit[1]

    try:
        raw = await executeControlled(
            session,
            source,
            filters,
            today=today,
            withLines=withLines,
            offset=request.offset,
            limit=request.limit,
        )
    except _Unavailable as exc:
        return UnifiedQueryOutcome(
            state="UNAVAILABLE",
            reason=exc.reason,
            detail=exc.detail,
            metricCode=request.metricCode,
            semanticVersion=semanticVersion,
            semanticReleaseId=ref.releaseId if ref is not None else None,
            semanticManifestHash=ref.manifestHash if ref is not None else None,
            semanticSchemaVersion=ref.schemaVersion if ref is not None else None,
            semanticReason=semanticReason,
            queryHash=queryHash,
            dataStamp=dataStamp,
            validityAt=normalizedValidityAt,
            warnings=warnings,
        )

    summaryRows = list(raw["summaryRows"] or [])
    unit, mixedUnits = _unitOf(summaryRows)
    total = (
        int(colValue(raw["countRows"][0], "TOTAL_ROWS") or 0)
        if raw["countRows"]
        else None
    )
    outcome = UnifiedQueryOutcome(
        state="EMPTY" if (total == 0 and not summaryRows) else "READY",
        summaryRows=summaryRows,
        excludedRows=list(raw["excludedRows"] or []),
        countRows=list(raw["countRows"] or []),
        lineRows=list(raw["lineRows"] or []),
        total=total,
        unit=unit,
        mixedUnits=mixedUnits,
        metricCode=request.metricCode,
        semanticVersion=semanticVersion,
        semanticReleaseId=ref.releaseId if ref is not None else None,
        semanticManifestHash=ref.manifestHash if ref is not None else None,
        semanticSchemaVersion=ref.schemaVersion if ref is not None else None,
        semanticReason=semanticReason,
        queryHash=queryHash,
        dataStamp=dataStamp,
        validityAt=normalizedValidityAt,
        warnings=warnings,
    )
    if cacheKey is not None:
        _UNIFIED_CACHE[cacheKey] = (
            datetime.now().timestamp() + _cacheTtl(datetime.now()),
            outcome,
        )
    return outcome


__all__ = [
    "MAX_DIGEST_ROWS",
    "UNIFIED_QUERY_ENTRIES",
    "UnifiedQueryOutcome",
    "UnifiedQueryRequest",
    "clearUnifiedQueryCache",
    "runUnifiedQuery",
    "unifiedQueryEnabled",
    "unifiedQueryEntries",
]
