"""R1 · AI 应用数据集查询的统一语义查询适配器（V1.5.2 A3 / 承接 A1 INT-04）。

把 ``ai_application_dataset_row`` 数据集（采购逾期 ``OVERDUE_OPEN_LINES`` /
生产比率 ``RATIO_AGGREGATE``）接入 B1 的 ``unified_semantic_query.runUnifiedQuery``：

- 计算口径**复用** ``ai_application_query._evaluateOverdue/_evaluateRatio``
  （同一套 ``procurement_caliber``：净收货 / 冲销 / 关闭排除 / 单位分组 / 比率合计），
  不另立第二套统计口径；
- 授权沿用**应用运行层已解析的当前授权组织**（``resolved.authorizedOrganizations``），
  与用户请求组织求交（越界 403 ``ORGANIZATION_OUT_OF_SCOPE``）；**不**用更宽范围直查；
- 行级数据摘要进入缓存键（等量换行 ⇒ 摘要变 ⇒ 不复用旧缓存）；
- 能力缺失（未知 kind 等）⇒ ``UNAVAILABLE`` + 稳定原因码，由运行层按既有策略
  回落直查并保留 ``UNIFIED_QUERY_NOT_BOUND`` 降级标记。
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Mapping

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ConflictError
from app.services.answer_scope import intersectRequestedOrganizations
from app.services.unified_semantic_query import (
    _UNIFIED_CACHE,
    MAX_DIGEST_ROWS,
    UnifiedQueryOutcome,
    UnifiedQueryRequest,
    _cacheTtl,
    _identityKey,
    _queryHash,
    resolveSemanticVersion,
)

logger = logging.getLogger(__name__)

__all__ = [
    "APPLICATION_QUERY_UNSUPPORTED",
    "SUPPORTED_DATASET_KINDS",
    "ApplicationDatasetQuery",
    "runApplicationDatasetQuery",
]

#: 统一适配器支持的查询类型（其余类型 ⇒ 能力缺失，回落旧直查并保留降级）。
SUPPORTED_DATASET_KINDS = frozenset({"OVERDUE_OPEN_LINES", "RATIO_AGGREGATE"})
APPLICATION_QUERY_UNSUPPORTED = "APPLICATION_QUERY_UNSUPPORTED"


@dataclass(frozen=True)
class ApplicationDatasetQuery:
    """应用数据集查询入参（服务端已校验：授权组织来自 ``resolveApplication``）。"""

    datasetKey: str
    kind: str
    config: Mapping[str, Any] = field(default_factory=dict)
    filters: Mapping[str, Any] = field(default_factory=dict)
    parameters: Mapping[str, Any] = field(default_factory=dict)
    authorizedOrganizations: tuple[str, ...] = ()
    metricCode: str | None = None
    metricVersion: str | None = None
    appKey: str | None = None
    versionNo: int | None = None
    manifestDigest: str | None = None
    citationSnapshotIds: tuple[str, ...] = ()


def _rowsDigest(rows: list[Any]) -> tuple[str | None, str | None]:
    """行级数据新鲜度戳（含 org / rowKey / payload；等量换行也会改变）。"""
    if len(rows) > MAX_DIGEST_ROWS:
        return None, "DIGEST_ROWS_EXCEEDED"
    entries: list[str] = []
    for row in rows:
        payload = row.payload if isinstance(row.payload, dict) else {}
        entries.append(
            json.dumps(
                [row.org_code, row.row_key, payload],
                sort_keys=True,
                ensure_ascii=False,
                default=str,
            )
        )
    raw = json.dumps(sorted(entries), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32], None


def _applicationCacheKey(
    *,
    request: UnifiedQueryRequest,
    app: ApplicationDatasetQuery,
    user: Any,
    today: date,
    semanticVersion: str | None,
    dataStamp: str,
) -> str:
    payload = {
        "entry": "ai_application",
        "identity": _identityKey(user),
        "dataset": app.datasetKey,
        "kind": app.kind,
        "appKey": app.appKey,
        "versionNo": app.versionNo,
        "manifestDigest": app.manifestDigest,
        "authorizedOrganizations": sorted(app.authorizedOrganizations),
        "filters": dict(app.filters),
        "parameters": dict(app.parameters),
        "metricCode": app.metricCode,
        "metricVersion": app.metricVersion,
        "today": today.isoformat(),
        "semanticVersion": semanticVersion,
        "validityAt": (
            request.validityAt.isoformat() if request.validityAt is not None else None
        ),
        "data": dataStamp,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _evaluate(app: ApplicationDatasetQuery, rows: list[Any], organizations: list[str]) -> dict[str, Any]:
    """调用应用查询引擎的同一套纯口径（不复制统计逻辑）。"""
    from app.services.ai_application_query import _evaluateOverdue, _evaluateRatio

    config = dict(app.config)
    filters = dict(app.filters)
    parameters = dict(app.parameters)
    if app.kind == "OVERDUE_OPEN_LINES":
        return _evaluateOverdue(  # type: ignore[arg-type]
            None, config, rows, filters, parameters, organizations
        )
    return _evaluateRatio(  # type: ignore[arg-type]
        None, config, rows, filters, parameters, organizations
    )


def _unavailable(
    request: UnifiedQueryRequest,
    *,
    reason: str,
    detail: str,
    today: date,
    validityAt: Any,
) -> UnifiedQueryOutcome:
    return UnifiedQueryOutcome(
        state="UNAVAILABLE",
        reason=reason,
        detail=detail,
        metricCode=request.metricCode,
        queryHash=_queryHash(request, today=today, semanticVersion=None, validityAt=validityAt),
        validityAt=validityAt,
    )


async def runApplicationDatasetQuery(
    session: AsyncSession,
    request: UnifiedQueryRequest,
    *,
    user: Any,
    today: date,
    validityAt: Any,
) -> UnifiedQueryOutcome:
    """统一执行应用数据集查询；权限错误 / 口径参数错误原样上抛。"""
    app = request.application
    if not isinstance(app, ApplicationDatasetQuery) or not app.datasetKey:
        return _unavailable(
            request,
            reason=APPLICATION_QUERY_UNSUPPORTED,
            detail="应用查询缺少数据集或适配参数",
            today=today,
            validityAt=validityAt,
        )
    if app.kind not in SUPPORTED_DATASET_KINDS:
        return _unavailable(
            request,
            reason=APPLICATION_QUERY_UNSUPPORTED,
            detail=f"统一查询未适配应用查询类型：{app.kind}",
            today=today,
            validityAt=validityAt,
        )
    organizations = list(
        intersectRequestedOrganizations(
            app.authorizedOrganizations, app.filters.get("organizationCodes") or []
        )
    )
    from app.services.ai_application_dataset_refresh import getLatestRefreshRecord

    provenance = await getLatestRefreshRecord(session, app.datasetKey)
    if app.config.get("requireRefresh") is True and provenance is None:
        raise ConflictError(
            "数据集尚未完成源刷新，拒绝以静态行充当真实接入",
            details={"code": "DATASET_NOT_REFRESHED", "dataset": app.datasetKey},
        )
    from app.services.ai_application_query import (
        _loadDatasetRows,
        citationRefs,
        loadSnapshotCitations,
    )

    rows = await _loadDatasetRows(session, app.datasetKey, organizations)
    dataStamp, digestReason = _rowsDigest(rows)
    ref, semanticReason = await resolveSemanticVersion(
        session,
        objectCode=request.objectCode,
        semanticVersion=request.semanticVersion,
        releaseId=request.releaseId,
    )
    semanticVersion = ref.version if ref is not None else None
    queryHash = _queryHash(
        request, today=today, semanticVersion=semanticVersion, validityAt=validityAt
    )
    cacheKey = None
    if dataStamp is not None:
        cacheKey = _applicationCacheKey(
            request=request,
            app=app,
            user=user,
            today=today,
            semanticVersion=semanticVersion,
            dataStamp=dataStamp,
        )
        hit = _UNIFIED_CACHE.get(cacheKey)
        if hit is not None and hit[0] > datetime.now().timestamp():
            return hit[1]

    result = _evaluate(app, rows, organizations)
    snapshots = await loadSnapshotCitations(session, app.citationSnapshotIds)
    result["citations"] = citationRefs(list(snapshots))
    result["dataset"] = app.datasetKey
    result["datasetProvenance"] = provenance
    if app.kind == "RATIO_AGGREGATE":
        result["metricCode"] = app.config.get("metricCode") or app.metricCode
        result["metricVersion"] = app.metricVersion
    result["appKey"] = app.appKey
    result["versionNo"] = app.versionNo
    result["manifestDigest"] = app.manifestDigest

    warnings: list[str] = []
    if semanticReason is not None:
        warnings.append(
            f"语义版本不可用（{semanticReason}）：semanticVersion 未知，"
            "以下为受控只读口径结果"
        )
    if digestReason is not None:
        warnings.append(f"数据新鲜度戳不可用（{digestReason}）：本次不使用结果缓存")
    noData = app.kind == "RATIO_AGGREGATE" and result.get("status") == "NO_DATA"
    outcome = UnifiedQueryOutcome(
        state="EMPTY" if noData else "READY",
        applicationResult=result,
        metricCode=request.metricCode,
        semanticVersion=semanticVersion,
        semanticReleaseId=ref.releaseId if ref is not None else None,
        semanticManifestHash=ref.manifestHash if ref is not None else None,
        semanticSchemaVersion=ref.schemaVersion if ref is not None else None,
        semanticReason=semanticReason,
        queryHash=queryHash,
        dataStamp=dataStamp,
        validityAt=validityAt,
        warnings=warnings,
    )
    if cacheKey is not None:
        _UNIFIED_CACHE[cacheKey] = (
            datetime.now().timestamp() + _cacheTtl(datetime.now()),
            outcome,
        )
    return outcome
