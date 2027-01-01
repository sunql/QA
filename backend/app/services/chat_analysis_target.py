"""CHAT-02 V1.5.2 · 分析目标（``analysisTarget``）契约与服务端解析。

协议版本：``chat02-target/v1``。

为什么需要它
------------
V1.5.1 的下钻面板依赖前端消息上的 ``message.analysisTarget``，但真实问答负载
从未提供该字段 ⇒ 面板永远不渲染。V1.5.2 把「可解析的分析目标」收口为**服务端
契约**：

- 消息生成（同步响应）、流结束（SSE ``done``）、历史恢复（``GET /sessions/{id}/messages``）
  三处由**服务端**给出同一形状的 ``analysisTarget``；
- 客户端调用 ``/chat-analysis/*`` 时若带 ``runId``（A1 运行号）或可解析的
  ``executionId``，服务端**据运行号重建**对象 / 指标 / 筛选 / 授权快照；
  客户端自报的 ``objectCode`` / ``metricCode`` / 筛选与快照冲突 ⇒ 409 拒绝
  （``ANALYSIS_TARGET_MISMATCH`` / ``ANALYSIS_TARGET_FILTER_MISMATCH``）；
- 缺目标不猜默认对象：给显式 ``unavailableReason``（可诊断）。

不变量
------
- 只读：本模块不写任何业务表；不新增迁移（复用 ``ai_application_run`` /
  ``session_message`` / ``evidence`` 既有列）；
- 不另立统计口径：解析出的 ``objectCode`` / ``metricCode`` / ``filters`` 交给
  既有 ``chat_analysis_service``（底层走 INT-01 统一语义查询）；
- 运行归属：application run 只认 ``principal == 当前身份``（他人 ⇒ 404，
  不泄露存在性）。
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import ConflictError, NotFoundError
from app.domain.models import BusinessObjectKpi, KpiCatalog, SessionMessage
from app.domain.wiki_models import Evidence
from app.schemas.chat_analysis import ChatFilterDefinition
from app.services.ai_application_resolution import resolveIdentity
from app.services.ai_application_result_adapter import RUN_CONTRACT_KEY
from app.services.answer_scope import resolveAuthorizedOrganizations
from app.services.evidence_record_service import SOURCE_TYPE_METRIC_RESULT

logger = logging.getLogger(__name__)

__all__ = [
    "ANALYSIS_TARGET_PROTOCOL",
    "BoundTarget",
    "TARGET_REASON_LEGACY_MESSAGE",
    "TARGET_REASON_LEGACY_RUN_CONTRACT",
    "TARGET_REASON_METRIC_NOT_MOUNTED",
    "TARGET_REASON_NO_METRIC_EVIDENCE",
    "TARGET_REASON_RUN_NOT_SUCCEEDED",
    "bindAnalysisTarget",
    "buildAnalysisTarget",
    "chatKpiTarget",
    "resolveApplicationRunTarget",
    "targetsForSessionMessages",
    "unavailableTarget",
]

#: 分析目标协议版本（与 A1 ``int04-run-contract-v1`` / A2 ``chat01-card/v2`` 并列）。
ANALYSIS_TARGET_PROTOCOL = "chat02-target/v1"

SOURCE_CHAT_KPI = "CHAT_KPI"
SOURCE_APPLICATION_RUN = "APPLICATION_RUN"
SOURCE_CLIENT_DECLARED = "CLIENT_DECLARED"

TARGET_REASON_LEGACY_MESSAGE = "LEGACY_MESSAGE_NO_EXECUTION"
TARGET_REASON_NO_METRIC_EVIDENCE = "NO_METRIC_EVIDENCE"
TARGET_REASON_METRIC_NOT_MOUNTED = "METRIC_NOT_MOUNTED"
TARGET_REASON_LEGACY_RUN_CONTRACT = "LEGACY_RUN_MISSING_CONTRACT"
TARGET_REASON_RUN_NOT_SUCCEEDED = "RUN_NOT_SUCCEEDED"

TARGET_MISMATCH_CODE = "ANALYSIS_TARGET_MISMATCH"
TARGET_FILTER_MISMATCH_CODE = "ANALYSIS_TARGET_FILTER_MISMATCH"
TARGET_UNAVAILABLE_CODE = "ANALYSIS_TARGET_UNAVAILABLE"
TARGET_NOT_FOUND_CODE = "ANALYSIS_TARGET_NOT_FOUND"

#: 已知 KPI 指标键 ⇒ 默认筛选快照（**显式登记**，不做字符串猜测）。
#: 采购逾期类指标的下钻必须只看逾期行（与 KPI 业务定义一致）。
_METRIC_FILTER_DEFAULTS: dict[str, dict[str, Any]] = {
    "OVERDUE_LINES": {"overdueOnly": True},
    "PROCUREMENT_OVERDUE_LINES": {"overdueOnly": True},
}

#: 需要给出「无目标原因」的 L1 路由层（其它意图本就没有分析目标）。
_L1_ROUTING_LAYERS = frozenset({"L1", "L1C"})


def _filtersDump(filters: ChatFilterDefinition | None) -> dict[str, Any] | None:
    if filters is None:
        return None
    return filters.model_dump(by_alias=True)


def _defaultFiltersForMetric(metricCode: str | None) -> ChatFilterDefinition | None:
    """按显式登记表返回该指标的默认筛选快照；未登记 ⇒ None（不猜）。"""
    if not metricCode:
        return None
    defaults = _METRIC_FILTER_DEFAULTS.get(metricCode)
    if defaults is None:
        return None
    return ChatFilterDefinition(**defaults)


def buildAnalysisTarget(
    *,
    objectCode: str | None,
    metricCode: str | None,
    runId: str | None = None,
    executionId: str | None = None,
    filters: ChatFilterDefinition | None = None,
    authorizationScope: dict[str, Any] | None = None,
    snapshot: dict[str, Any] | None = None,
    source: str = SOURCE_CHAT_KPI,
) -> dict[str, Any]:
    """构造 ``chat02-target/v1`` 目标载荷（camelCase JSON）。"""
    return {
        "protocolVersion": ANALYSIS_TARGET_PROTOCOL,
        "source": source,
        "objectCode": objectCode,
        "metricCode": metricCode,
        "runId": runId,
        "executionId": executionId,
        "filters": _filtersDump(filters),
        "authorizationScope": authorizationScope,
        "snapshot": snapshot,
        "unavailableReason": None,
    }


def unavailableTarget(
    reason: str,
    *,
    metricCode: str | None = None,
    runId: str | None = None,
    executionId: str | None = None,
    source: str = SOURCE_CHAT_KPI,
) -> dict[str, Any]:
    """缺目标时的显式诊断载荷（不猜默认对象）。"""
    target = buildAnalysisTarget(
        objectCode=None,
        metricCode=metricCode,
        runId=runId,
        executionId=executionId,
        source=source,
    )
    return {**target, "unavailableReason": reason}


async def _objectCodeForMetric(
    session: AsyncSession, metricCode: str | None
) -> str | None:
    """指标键 ⇒ 挂载的业务对象码（``business_object_kpi``）；取不到 ⇒ None。"""
    if not metricCode:
        return None
    kpiId = (
        await session.execute(
            select(KpiCatalog.id).where(KpiCatalog.kpi_code == metricCode)
        )
    ).scalar_one_or_none()
    if kpiId is None:
        return None
    boCode = (
        await session.execute(
            select(BusinessObjectKpi.bo_code).where(BusinessObjectKpi.kpi_id == kpiId)
        )
    ).scalars().first()
    return str(boCode) if boCode else None


async def _authorizationScopeForUser(
    session: AsyncSession, user: CurrentUser | None
) -> dict[str, Any] | None:
    """当前身份的授权组织快照（DB 派生；不可信身份 ⇒ None，不阻断主链）。"""
    if user is None:
        return None
    try:
        organizations = await resolveAuthorizedOrganizations(session, user)
    except Exception:  # noqa: BLE001 —— 诊断增强，不阻断 KPI / 历史读取
        logger.warning("分析目标授权范围派生失败（忽略）", exc_info=True)
        return None
    return {
        "organizations": list(organizations),
        "effectiveRoles": list(user.roles or ()),
        "policyFingerprint": None,
        "policyVersion": None,
        "policyAssets": None,
    }


async def chatKpiTarget(
    session: AsyncSession,
    *,
    metricCode: str | None,
    executionId: str | None = None,
    user: CurrentUser | None = None,
    authorizationScope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """聊天 KPI 答案 ⇒ 分析目标（对象由指标键反查，缺则给诊断原因）。"""
    objectCode = await _objectCodeForMetric(session, metricCode)
    if objectCode is None:
        return unavailableTarget(
            TARGET_REASON_METRIC_NOT_MOUNTED,
            metricCode=metricCode,
            executionId=executionId,
            source=SOURCE_CHAT_KPI,
        )
    scope = authorizationScope or await _authorizationScopeForUser(session, user)
    return buildAnalysisTarget(
        objectCode=objectCode,
        metricCode=metricCode,
        executionId=executionId,
        filters=_defaultFiltersForMetric(metricCode),
        authorizationScope=scope,
        source=SOURCE_CHAT_KPI,
    )


# ── 运行号（A1 ai_application_run）解析 ───────────────────────────────────


def _filtersFromRun(
    run: Any, contract: dict[str, Any], result: dict[str, Any]
) -> ChatFilterDefinition:
    """从运行快照重建下钻筛选定义（不采信任何客户端自报筛选）。"""
    params = run.parameters if isinstance(run.parameters, dict) else {}
    raw = params.get("filters")
    if not isinstance(raw, dict):
        raw = result.get("filters") if isinstance(result.get("filters"), dict) else {}
    orgCodes = raw.get("organizationCodes") or raw.get("orgCodes") or []
    supplierKeys = raw.get("supplierKeys") or []
    # 逾期明细类结果语义上就是「只看逾期行」（与 CHAT-02 下钻筛选口径对齐）
    overdueOnly = result.get("kind") == "OVERDUE_OPEN_LINES"
    return ChatFilterDefinition(
        org_codes=[str(v) for v in orgCodes if str(v).strip()],
        supplier_keys=[str(v) for v in supplierKeys if str(v).strip()],
        overdue_only=overdueOnly,
    )


def _authorizationScopeFromRun(run: Any, contract: dict[str, Any]) -> dict[str, Any]:
    raw = contract.get("authorizationScope")
    auth = raw if isinstance(raw, dict) else {}
    orgs = auth.get("organizations")
    if not isinstance(orgs, list) or not orgs:
        orgs = run.org_scope if isinstance(run.org_scope, list) else []
    roles = auth.get("effectiveRoles")
    if not isinstance(roles, list) or not roles:
        roles = run.roles_snapshot if isinstance(run.roles_snapshot, list) else []
    return {
        "organizations": [str(v) for v in orgs],
        "effectiveRoles": [str(v) for v in roles],
        "organizationScope": auth.get("organizationScope"),
        "policyFingerprint": None,
        "policyVersion": None,
        "policyAssets": None,
    }


def _snapshotFromRun(contract: dict[str, Any]) -> dict[str, Any]:
    return {
        "semanticVersion": contract.get("semanticReleaseVersion"),
        "semanticReleaseId": None,
        "metricVersion": contract.get("metricVersion"),
        "businessTime": contract.get("businessTime"),
        "datasetSnapshot": contract.get("datasetSnapshot"),
        "rowKeysDigest": contract.get("rowKeysDigest"),
        "rowCount": contract.get("rowCount"),
        "degradation": contract.get("degradation"),
    }


def _requireRunContract(result: dict[str, Any]) -> dict[str, Any]:
    """历史运行必须带可用运行契约（缺失 / unknown / 缺键 ⇒ 409，不猜对象）。"""
    contractRaw = result.get(RUN_CONTRACT_KEY)
    contract = contractRaw if isinstance(contractRaw, dict) else None
    if (
        contract is None
        or contract.get("unknown") is True
        or not contract.get("objectCode")
        or not contract.get("metricKey")
    ):
        raise ConflictError(
            "历史运行缺少运行契约，无法建立分析目标",
            details={
                "code": TARGET_UNAVAILABLE_CODE,
                "reason": TARGET_REASON_LEGACY_RUN_CONTRACT,
            },
        )
    return contract


async def _loadAuthorizedRun(
    session: AsyncSession,
    *,
    user: CurrentUser,
    runId: str,
    requireOwner: bool = True,
):
    """按运行号取运行 + 归属校验 + **现行应用授权**重鉴权（D-Q4D06-02）。"""
    from app.domain.ai_application_models import AiApplicationRun, AiApplicationVersion
    from app.services.ai_application_resolution import assertApplicationAuthorized

    identity = await resolveIdentity(session, user)
    run = (
        await session.execute(
            select(AiApplicationRun).where(AiApplicationRun.run_id == runId)
        )
    ).scalars().first()
    if run is None or (requireOwner and run.principal != identity.userId):
        raise NotFoundError(
            "分析目标不存在", details={"code": TARGET_NOT_FOUND_CODE}
        )
    version = await session.get(AiApplicationVersion, run.version_id)
    if version is None:
        raise NotFoundError("分析目标不存在", details={"code": TARGET_NOT_FOUND_CODE})
    await assertApplicationAuthorized(session, user, run.app_key, version)
    return run


async def ensureRunApplicationAuthorized(
    session: AsyncSession,
    *,
    user: CurrentUser,
    runId: str | None,
    requireOwner: bool = True,
) -> None:
    """存储行（收藏 / 分析件 / 分享）携带 ``run_id`` 时按现行应用授权重鉴权。

    撤应用授权后，旧链接（下钻 / 收藏重开 / 报告下载 / 复制）即使数据资产权限
    仍在也必须拒绝（403 ``APPLICATION_NOT_AUTHORIZED``），不得按数据权限返回
    受限内容（L1.06 第 21 行）。
    """
    if not (runId or "").strip():
        return
    await _loadAuthorizedRun(
        session, user=user, runId=str(runId), requireOwner=requireOwner
    )


async def resolveApplicationRunTarget(
    session: AsyncSession, *, user: CurrentUser, runId: str
) -> dict[str, Any]:
    """按 A1 运行号恢复服务端快照（归属判定 + 现行应用授权 + 契约校验）。

    - 运行不存在 / 非本人 ⇒ 404 ``ANALYSIS_TARGET_NOT_FOUND``（不泄露存在性）；
    - 现行应用授权缺失（撤授权）⇒ 403 ``APPLICATION_NOT_AUTHORIZED``；
    - 运行未成功 / 契约缺失（历史运行未落契约）⇒ 409 ``ANALYSIS_TARGET_UNAVAILABLE``；
    - 成功 ⇒ 返回 ``chat02-target/v1`` 目标（对象 / 指标 / 筛选 / 授权与数据快照）。
    """
    run = await _loadAuthorizedRun(session, user=user, runId=runId)
    if run.status != "SUCCEEDED":
        raise ConflictError(
            "运行未成功，无法建立分析目标",
            details={
                "code": TARGET_UNAVAILABLE_CODE,
                "reason": TARGET_REASON_RUN_NOT_SUCCEEDED,
                "status": run.status,
            },
        )
    result = run.result if isinstance(run.result, dict) else {}
    contract = _requireRunContract(result)
    filters = _filtersFromRun(run, contract, result)
    return buildAnalysisTarget(
        objectCode=str(contract.get("objectCode")),
        metricCode=str(contract.get("metricKey")),
        runId=run.run_id,
        executionId=run.execution_id,
        filters=filters,
        authorizationScope=_authorizationScopeFromRun(run, contract),
        snapshot=_snapshotFromRun(contract),
        source=SOURCE_APPLICATION_RUN,
    )


# ── 聊天执行号（session_message.execution_id + METRIC_RESULT evidence）解析 ──


async def _metricCodeByExecutionIds(
    session: AsyncSession, executionIds: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """执行号 ⇒ METRIC_RESULT 证据里的指标键（每执行取最新一条）。"""
    if not executionIds:
        return {}
    rows = (
        await session.execute(
            select(Evidence.execution_id, Evidence.payload)
            .where(
                Evidence.execution_id.in_(executionIds),
                Evidence.source_type == SOURCE_TYPE_METRIC_RESULT,
            )
            .order_by(Evidence.id.desc())
        )
    ).all()
    mapping: dict[uuid.UUID, str] = {}
    for executionId, payload in rows:
        if executionId is None or executionId in mapping:
            continue
        metric = payload.get("metric_code") if isinstance(payload, dict) else None
        if isinstance(metric, str) and metric:
            mapping[executionId] = metric
    return mapping


def _parseExecutionId(raw: str | None) -> uuid.UUID | None:
    if not raw:
        return None
    try:
        return uuid.UUID(str(raw))
    except (ValueError, AttributeError, TypeError):
        return None


async def _semanticVersions(
    session: AsyncSession, releaseIds: list[int]
) -> dict[int, str]:
    if not releaseIds:
        return {}
    from app.domain.semantic_release_models import SemanticRelease

    rows = (
        await session.execute(
            select(SemanticRelease.id, SemanticRelease.version).where(
                SemanticRelease.id.in_(releaseIds)
            )
        )
    ).all()
    return {int(rowId): str(version) for rowId, version in rows if version}


def _historyAuthScope(row: Any) -> dict[str, Any]:
    return {
        "organizations": None,
        "effectiveRoles": None,
        "policyFingerprint": getattr(row, "policy_fingerprint", None),
        "policyVersion": getattr(row, "policy_version", None),
        "policyAssets": getattr(row, "policy_assets", None),
    }


def _historySnapshot(row: Any, versions: dict[int, str]) -> dict[str, Any]:
    releaseId = getattr(row, "semantic_release_id", None)
    return {
        "semanticVersion": (
            versions.get(int(releaseId)) if releaseId is not None else None
        ),
        "semanticReleaseId": int(releaseId) if releaseId is not None else None,
    }


def _historyTargetForRow(
    row: Any,
    *,
    metricCode: str | None,
    objectCode: str | None,
    versions: dict[int, str],
) -> dict[str, Any] | None:
    """单条历史 assistant 行 ⇒ analysisTarget（null = 该意图本无对象级目标）。"""
    executionId = getattr(row, "execution_id", None)
    routingLayer = getattr(row, "routing_layer", None)
    scope = _historyAuthScope(row)
    snapshot = _historySnapshot(row, versions)
    if executionId is not None and metricCode:
        if objectCode is None:
            return unavailableTarget(
                TARGET_REASON_METRIC_NOT_MOUNTED,
                metricCode=metricCode,
                executionId=str(executionId),
                source=SOURCE_CHAT_KPI,
            )
        return buildAnalysisTarget(
            objectCode=objectCode,
            metricCode=metricCode,
            executionId=str(executionId),
            filters=_defaultFiltersForMetric(metricCode),
            authorizationScope=scope,
            snapshot=snapshot,
            source=SOURCE_CHAT_KPI,
        )
    if routingLayer in _L1_ROUTING_LAYERS:
        reason = (
            TARGET_REASON_NO_METRIC_EVIDENCE
            if executionId is not None
            else TARGET_REASON_LEGACY_MESSAGE
        )
        return unavailableTarget(
            reason,
            executionId=str(executionId) if executionId is not None else None,
            source=SOURCE_CHAT_KPI,
        )
    return None


async def targetsForSessionMessages(
    session: AsyncSession, rows: list[Any]
) -> dict[int, dict[str, Any] | None]:
    """历史消息 ⇒ ``analysisTarget``（批量解析，避免 N+1）。

    只对 assistant 行解析：
    - 有执行号 + METRIC_RESULT 证据（metric_code）⇒ 重建目标（对象由指标键反查）；
    - 有执行号但缺指标证据且路由层是 L1/L1C ⇒ 显式 ``NO_METRIC_EVIDENCE``；
    - 无执行号的 L1/L1C 存量消息 ⇒ 显式 ``LEGACY_MESSAGE_NO_EXECUTION``；
    - 其它意图（普通 NL2SQL / 闲聊等）⇒ ``None``（本就没有对象级分析目标）。
    """
    assistantRows = [r for r in rows if getattr(r, "role", None) == "assistant"]
    executionIds = list(
        {
            getattr(r, "execution_id", None)
            for r in assistantRows
            if getattr(r, "execution_id", None) is not None
        }
    )
    metricByExecution = await _metricCodeByExecutionIds(session, executionIds)
    objectByMetric = {
        code: await _objectCodeForMetric(session, code)
        for code in sorted(set(metricByExecution.values()))
    }
    releaseIds = sorted(
        {
            int(r.semantic_release_id)
            for r in assistantRows
            if getattr(r, "semantic_release_id", None) is not None
        }
    )
    versions = await _semanticVersions(session, releaseIds)
    result: dict[int, dict[str, Any] | None] = {}
    for row in rows:
        if getattr(row, "role", None) != "assistant":
            result[row.id] = None
            continue
        executionId = getattr(row, "execution_id", None)
        metricCode = metricByExecution.get(executionId) if executionId else None
        result[row.id] = _historyTargetForRow(
            row,
            metricCode=metricCode,
            objectCode=objectByMetric.get(metricCode) if metricCode else None,
            versions=versions,
        )
    return result


# ── 请求绑定（服务端重建目标 + 拒绝客户端改写） ──────────────────────────────


@dataclass(frozen=True)
class BoundTarget:
    """下钻 / 收藏 / 导出请求绑定后的有效目标。"""

    objectCode: str
    metricCode: str | None
    filters: ChatFilterDefinition
    semanticVersion: str | None
    releaseId: int | None
    target: dict[str, Any]
    bound: bool


def _isDefaultFilters(filters: ChatFilterDefinition) -> bool:
    return filters == ChatFilterDefinition()


def _filtersFromTarget(target: dict[str, Any]) -> ChatFilterDefinition:
    raw = target.get("filters")
    if not isinstance(raw, dict):
        return ChatFilterDefinition()
    return ChatFilterDefinition(
        org_codes=list(raw.get("orgCodes") or []),
        supplier_keys=list(raw.get("supplierKeys") or []),
        material_keys=list(raw.get("materialKeys") or []),
        date_from=raw.get("dateFrom"),
        date_to=raw.get("dateTo"),
        months_back=int(raw.get("monthsBack") or 12),
        min_overdue_days=raw.get("minOverdueDays"),
        overdue_only=bool(raw.get("overdueOnly") or False),
    )


def _enforceBinding(
    target: dict[str, Any],
    *,
    objectCode: str | None,
    metricCode: str | None,
    filters: ChatFilterDefinition | None,
) -> None:
    """客户端自报字段与服务器快照冲突 ⇒ 409（拒绝改写目标）。"""
    serverObject = target.get("objectCode")
    if objectCode and serverObject and objectCode != serverObject:
        raise ConflictError(
            "分析目标对象不可由客户端改写",
            details={"code": TARGET_MISMATCH_CODE, "field": "objectCode"},
        )
    serverMetric = target.get("metricCode")
    if metricCode and serverMetric and metricCode != serverMetric:
        raise ConflictError(
            "分析目标指标不可由客户端改写",
            details={"code": TARGET_MISMATCH_CODE, "field": "metricCode"},
        )
    if filters is not None and not _isDefaultFilters(filters):
        snapshotFilters = target.get("filters")
        if isinstance(snapshotFilters, dict) and _filtersDump(filters) != snapshotFilters:
            raise ConflictError(
                "分析目标筛选不可由客户端改写",
                details={"code": TARGET_FILTER_MISMATCH_CODE, "field": "filters"},
            )


async def _executionTarget(
    session: AsyncSession, *, user: CurrentUser, executionId: str
) -> dict[str, Any] | None:
    """执行号 ⇒ 服务端目标（仅当该号确有挂载指标证据）。"""
    parsed = _parseExecutionId(executionId)
    if parsed is None:
        return None
    message = (
        await session.execute(
            select(SessionMessage)
            .where(
                SessionMessage.execution_id == parsed,
                SessionMessage.role == "assistant",
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if message is None:
        return None
    if message.user_id is not None and message.user_id != user.userId:
        raise NotFoundError(
            "分析目标不存在", details={"code": TARGET_NOT_FOUND_CODE}
        )
    metric = (await _metricCodeByExecutionIds(session, [parsed])).get(parsed)
    if not metric:
        return None
    target = await chatKpiTarget(
        session, metricCode=metric, executionId=str(parsed), user=user
    )
    if target.get("objectCode") is None:
        return None
    return {
        **target,
        "authorizationScope": {
            **(target.get("authorizationScope") or {}),
            "policyFingerprint": message.policy_fingerprint,
            "policyVersion": message.policy_version,
            "policyAssets": message.policy_assets,
        },
        "snapshot": {
            "semanticVersion": None,
            "semanticReleaseId": message.semantic_release_id,
        },
    }


def _boundFromSnapshot(
    target: dict[str, Any],
    *,
    objectCode: str | None,
    metricCode: str | None,
    filters: ChatFilterDefinition | None,
) -> BoundTarget:
    """服务端快照绑定（运行号 / 执行号共用）：拒绝改写 + 回显快照目标。

    运行契约的 semanticReleaseVersion 属于应用语义发布目录，与统一语义查询的
    已激活发布号不是同一命名空间 ⇒ 只回显在目标快照里做追溯，不作为统一下钻的
    钉住版本（不猜映射）。
    """
    _enforceBinding(target, objectCode=objectCode, metricCode=metricCode, filters=filters)
    return BoundTarget(
        objectCode=str(target["objectCode"]),
        metricCode=target.get("metricCode"),
        filters=_filtersFromTarget(target),
        semanticVersion=None,
        releaseId=None,
        target=target,
        bound=True,
    )


async def _boundLegacy(
    session: AsyncSession, *, objectCode: str | None, metricCode: str | None,
    executionId: str | None, filters: ChatFilterDefinition | None,
) -> BoundTarget:
    # 旧路径（兼容）：不猜对象；缺对象且指标也无法反查 ⇒ ValidationError（422）
    from app.services.chat_analysis_service import resolveObjectCode

    resolvedObject = await resolveObjectCode(
        session, objectCode=objectCode, metricCode=metricCode
    )
    effectiveFilters = filters or ChatFilterDefinition()
    target = buildAnalysisTarget(
        objectCode=resolvedObject,
        metricCode=metricCode,
        executionId=executionId,
        filters=effectiveFilters,
        source=SOURCE_CLIENT_DECLARED,
    )
    return BoundTarget(
        objectCode=resolvedObject,
        metricCode=metricCode,
        filters=effectiveFilters,
        semanticVersion=None,
        releaseId=None,
        target=target,
        bound=False,
    )


async def bindAnalysisTarget(
    session: AsyncSession,
    *,
    user: CurrentUser,
    runId: str | None = None,
    executionId: str | None = None,
    objectCode: str | None = None,
    metricCode: str | None = None,
    filters: ChatFilterDefinition | None = None,
) -> BoundTarget:
    """把一次 analysis 请求绑定到服务端目标（runId > executionId > 旧路径）。

    - ``runId``：必须能解析（404 / 409），并强制服务端快照字段；
    - ``executionId``：仅在能解析到服务端挂载指标时绑定；解析不到按旧路径
      兼容（存量调用方已带 objectCode/metricCode + 任意 executionId）；
    - 旧路径：沿用既有 ``resolveObjectCode``（不猜对象），目标来源标
      ``CLIENT_DECLARED``，仅作回显/诊断。
    """
    if runId:
        target = await resolveApplicationRunTarget(session, user=user, runId=runId)
        return _boundFromSnapshot(
            target, objectCode=objectCode, metricCode=metricCode, filters=filters
        )
    if executionId:
        boundTarget = await _executionTarget(
            session, user=user, executionId=executionId
        )
        if boundTarget is not None:
            return _boundFromSnapshot(
                boundTarget,
                objectCode=objectCode,
                metricCode=metricCode,
                filters=filters,
            )
    return await _boundLegacy(
        session,
        objectCode=objectCode,
        metricCode=metricCode,
        executionId=executionId,
        filters=filters,
    )
