"""P1-08 · 应用运行期：统一解析、会话/运行快照、恢复重验、证据、工具只读守卫。

- 入口解析授权应用与命中版本（灰度受众优先）；
- 会话与运行固定 app/version/digest 快照；运行记录关联 executionId + 证据定位；
- 每次读取/恢复重验当前权限与资源可用性；旧会话无可靠归属时不自动绑定（404）；
- 缓存键含组织/应用/版本/摘要/有效角色/过滤参数 ⇒ 跨应用/换版/失权不复用；
- 工具调用只做执行前只读守卫（不执行 handler、零业务写入）。
"""

from __future__ import annotations

import copy
import logging
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.ai_application_models import (
    AiApplicationDatasetRow,
    AiApplicationGrayHit,
    AiApplicationRun,
    AiApplicationSession,
    AiApplicationVersion,
)
from app.domain.ai_application_schemas import (
    AiApplicationQueryRequest,
    AiApplicationToolGuardRequest,
    CitationRead,
    EvidenceRead,
    ResolveRead,
    RunRead,
    SessionCreateRead,
    ToolGuardRead,
)
from app.domain.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from app.domain.models import AgentToolConfig
from app.services.agent_orchestration_validation import READ_ONLY_HANDLER_REFS
from app.services.ai_application_answer import generateApplicationAnswer
from app.services.ai_application_manifest import (
    _isWriteLikeToolName,
    manifestReferenceSummary,
)
from app.services.ai_application_query import (
    buildEvidenceLocator,
    evaluateApplicationQuery,
    loadSnapshotCitations,
)
from app.services.ai_application_resolution import (
    ResolvedApplication,
    authorizePinnedVersion,
    buildCacheKey,
    resolveApplication,
    resolveIdentity,
)
from app.services.ai_application_result_adapter import (
    QUERY_SOURCE_APP_DIRECT,
    QUERY_SOURCE_UNIFIED,
    RUN_CONTRACT_KEY,
    buildRunContract,
    metricOf,
    objectCodeOf,
    withRunContract,
)
from app.services.ai_application_rule_execution import applyApplicationRules
from app.services.ai_application_unified_adapter import ApplicationDatasetQuery
from app.services.unified_semantic_query import (
    UnifiedQueryRequest,
    runUnifiedQuery,
    unifiedQueryEnabled,
)

MSG_RESOURCE_NOT_VISIBLE = "资源不存在或无权访问"

logger = logging.getLogger(__name__)

#: 结果缓存：key → (appKey, result)。仅在两处都通过授权与资源检查后读写。
_RESULT_CACHE: dict[str, tuple[str, dict[str, Any]]] = {}


def _applicationBusinessDate(
    config: dict[str, Any], parameters: dict[str, Any]
) -> date:
    """应用查询的业务日（asOfDate → 日期；缺省取当天，仅用于统一查询 hash/today）。"""
    raw = parameters.get("asOfDate") or config.get("defaultAsOfDate")
    if isinstance(raw, str) and raw:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    return date.today()


def _applicationValidityAt(
    config: dict[str, Any], parameters: dict[str, Any]
) -> datetime | None:
    """业务时点（asOfDate ⇒ naive datetime；按 B1 契约由 parseValidityAt 解释为业务时区）。"""
    raw = parameters.get("asOfDate") or config.get("defaultAsOfDate")
    if isinstance(raw, str) and raw:
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            return None
    return None


def _buildApplicationUnifiedRequest(
    resolved: ResolvedApplication,
    filters: dict[str, Any],
    parameters: dict[str, Any],
) -> UnifiedQueryRequest:
    """构造统一语义查询请求（携带当前授权 / 业务时点 / 指标版本 / 语义发布号）。"""
    rawConfig = resolved.manifest.get("query")
    config = dict(rawConfig) if isinstance(rawConfig, dict) else {}
    metricCode, metricVersion = metricOf(resolved.manifest)
    return UnifiedQueryRequest(
        objectCode=objectCodeOf(resolved.manifest) or "AI_APPLICATION",
        metricCode=metricCode,
        orgCodes=tuple(resolved.authorizedOrganizations),
        semanticVersion=resolved.semanticReleaseVersion,
        validityAt=_applicationValidityAt(config, parameters),
        application=ApplicationDatasetQuery(
            datasetKey=str(config.get("dataset") or ""),
            kind=str(config.get("kind") or ""),
            config=copy.deepcopy(config),
            filters=copy.deepcopy(filters),
            parameters=copy.deepcopy(parameters),
            authorizedOrganizations=tuple(resolved.authorizedOrganizations),
            metricCode=metricCode,
            metricVersion=metricVersion,
            appKey=resolved.app.app_key,
            versionNo=resolved.version.version_no,
            manifestDigest=resolved.manifestDigest,
            citationSnapshotIds=tuple(resolved.citationSnapshotIds),
        ),
    )


def _unifiedTrace(
    outcome: Any, request: UnifiedQueryRequest, result: dict[str, Any]
) -> dict[str, Any]:
    application = request.application
    return {
        "contractVersion": outcome.contractVersion,
        "source": QUERY_SOURCE_UNIFIED,
        "datasetKey": getattr(application, "datasetKey", None),
        "kind": getattr(application, "kind", None),
        "queryHash": outcome.queryHash,
        "semanticVersion": outcome.semanticVersion,
        "semanticReason": outcome.semanticReason,
        "semanticReleaseId": outcome.semanticReleaseId,
        "dataStamp": outcome.dataStamp,
        "validityAt": (
            outcome.validityAt.isoformat() if outcome.validityAt is not None else None
        ),
        "metricCode": getattr(application, "metricCode", None),
        "metricVersion": getattr(application, "metricVersion", None),
        "authorizedOrganizations": list(
            getattr(application, "authorizedOrganizations", ()) or ()
        ),
        "businessTime": {
            "asOfDate": result.get("asOfDate"),
            "period": result.get("period"),
        },
        "warnings": list(getattr(outcome, "warnings", ()) or ()),
    }


async def _evaluateApplicationViaUnified(
    session: AsyncSession,
    *,
    user: CurrentUser,
    resolved: ResolvedApplication,
    filters: dict[str, Any],
    parameters: dict[str, Any],
) -> dict[str, Any] | None:
    """经 B1 统一语义查询执行应用数据集查询。

    - 成功（实际调用返回 ``applicationResult``）⇒ 返回结果（带 ``unifiedQuery`` 追溯）；
    - 能力缺失（``UNAVAILABLE`` / 无结果）⇒ 返回 ``None``，由调用方按既有策略回落
      旧直查并保留 ``UNIFIED_QUERY_NOT_BOUND`` 降级标记；
    - 权限错误 / 校验错误 / 资源冲突由统一服务原样抛出（**不**回落更宽路径直查）。
    """
    request = _buildApplicationUnifiedRequest(resolved, filters, parameters)
    rawConfig = resolved.manifest.get("query")
    config = dict(rawConfig) if isinstance(rawConfig, dict) else {}
    outcome = await runUnifiedQuery(
        session,
        request,
        user=user,
        today=_applicationBusinessDate(config, parameters),
        withLines=False,
    )
    if outcome.applicationResult is None or outcome.state == "UNAVAILABLE":
        logger.info(
            "统一查询不可用，回落旧直查 app=%s reason=%s",
            resolved.app.app_key,
            outcome.reason,
        )
        return None
    result = copy.deepcopy(outcome.applicationResult)
    result["unifiedQuery"] = _unifiedTrace(outcome, request, result)
    return result


def clearApplicationResultCache() -> None:
    _RESULT_CACHE.clear()


def invalidateApplicationCache(appKey: str) -> int:
    """按应用失效缓存（撤灰/切换/停用/回退时调用）。"""
    keys = [key for key, (owner, _) in _RESULT_CACHE.items() if owner == appKey]
    for key in keys:
        _RESULT_CACHE.pop(key, None)
    return len(keys)


def invalidateDatasetCache(datasetKey: str) -> int:
    """按数据集失效缓存（源刷新后调用；不触碰其他数据集/应用）。"""
    keys = [
        key
        for key, (_, result) in _RESULT_CACHE.items()
        if result.get("dataset") == datasetKey
    ]
    for key in keys:
        _RESULT_CACHE.pop(key, None)
    return len(keys)


_FOLLOW_UP_CUES = ("只看", "再", "其中", "继续", "接着", "筛选", "并且", "还有")
_FILTER_LIST_KEYS = ("organizationCodes", "supplierKeys")
_FILTER_SCALAR_KEYS = ("period", "siteCode", "unit")


def _filtersAreEmpty(filters: dict[str, Any]) -> bool:
    if any(filters.get(key) for key in _FILTER_LIST_KEYS):
        return False
    return all(filters.get(key) in (None, "") for key in _FILTER_SCALAR_KEYS)


def _emptyFilters() -> dict[str, Any]:
    return {
        "organizationCodes": [],
        "supplierKeys": [],
        "period": None,
        "siteCode": None,
        "unit": None,
    }


async def _inferFollowUpFilters(
    session: AsyncSession,
    sessionId: str,
    resolved: ResolvedApplication,
    question: str,
) -> dict[str, Any]:
    """会话追问的筛选收敛：从上一轮运行继承，并用问题中的真实维度值收窄。

    只在请求未显式给出任何筛选时启用；不扩权（organizationCodes 不会超出
    上一轮已授权范围），也不解释写动作。
    """
    priorRun = (
        await session.execute(
            select(AiApplicationRun)
            .where(AiApplicationRun.session_id == sessionId)
            .order_by(AiApplicationRun.id.desc())
            .limit(1)
        )
    ).scalars().first()
    priorFilters = _emptyFilters()
    priorResult: dict[str, Any] = {}
    if priorRun is not None:
        rawFilters = (priorRun.parameters or {}).get("filters") or {}
        for key in _FILTER_LIST_KEYS:
            priorFilters[key] = list(rawFilters.get(key) or [])
        for key in _FILTER_SCALAR_KEYS:
            priorFilters[key] = rawFilters.get(key)
        priorResult = priorRun.result or {}

    queryConfig = resolved.manifest.get("query") or {}
    kind = queryConfig.get("kind")
    effective = copy.deepcopy(priorFilters)
    hasCue = any(cue in (question or "") for cue in _FOLLOW_UP_CUES)
    if kind == "OVERDUE_OPEN_LINES":
        dataset = str(queryConfig.get("dataset") or "")
        rows = (
            await session.execute(
                select(AiApplicationDatasetRow).where(
                    AiApplicationDatasetRow.dataset_key == dataset,
                    AiApplicationDatasetRow.org_code.in_(
                        list(resolved.authorizedOrganizations)
                    ),
                )
            )
        ).scalars().all()
        suppliers: set[str] = {
            str((row.payload or {}).get("supplierCode"))
            for row in rows
            if (row.payload or {}).get("supplierCode")
        }
        for key in ("rows", "settled", "anomaliesNoDate", "excludedClosed"):
            for entry in priorResult.get(key) or []:
                if isinstance(entry, dict) and entry.get("supplierCode"):
                    suppliers.add(str(entry["supplierCode"]))
        matched = sorted(
            (value for value in suppliers if value and value in question),
            key=len,
            reverse=True,
        )
        if matched:
            effective["supplierKeys"] = [matched[0]]
            return effective
        if not hasCue:
            return _emptyFilters()
        return effective
    if kind == "RATIO_AGGREGATE":
        matchedDimension = False
        for key in _FILTER_SCALAR_KEYS:
            value = priorFilters.get(key)
            if value and str(value) in question:
                matchedDimension = True
        if not matchedDimension and not hasCue:
            return _emptyFilters()
        return effective
    return _emptyFilters()


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _resolvedToRead(resolved: ResolvedApplication) -> ResolveRead:
    summary = manifestReferenceSummary(resolved.manifest)
    return ResolveRead(
        app_key=resolved.app.app_key,
        app_name=resolved.app.name,
        version_no=resolved.version.version_no,
        manifest_digest=resolved.manifestDigest,
        hit_type=resolved.hitType,
        status=resolved.app.status,
        effective_roles=list(resolved.effectiveRoles),
        authorized_organizations=list(resolved.authorizedOrganizations),
        semantic_release_version=resolved.semanticReleaseVersion,
        tool_names=list(summary["toolNames"]),
        citation_ids=[],
        evaluation_report_id=resolved.evaluationReportId,
    )


def _sessionToRead(
    row: AiApplicationSession, resolved: ResolvedApplication
) -> SessionCreateRead:
    return SessionCreateRead(
        session_id=row.session_id,
        app_key=row.app_key,
        version_no=row.version_no,
        manifest_digest=row.manifest_digest,
        hit_type=row.hit_type,
        principal=row.principal,
        roles=list(resolved.effectiveRoles),
        organizations=list(resolved.authorizedOrganizations),
        status=row.status,
        created_time=_iso(row.created_time) or "",
    )


def _runSnapshotOrganizations(run: AiApplicationRun) -> frozenset[str]:
    """运行快照涉及的组织（结果声明组织 + 逐行组织；无结果组织 ⇒ 回退运行组织范围）。"""
    result = run.result if isinstance(run.result, dict) else {}
    orgs: set[str] = set()
    declared = result.get("organizationCodes")
    if isinstance(declared, list):
        orgs.update(str(value) for value in declared if str(value).strip())
    for key in ("rows", "anomaliesNoDate", "excludedClosed", "settled"):
        entries = result.get(key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict) and entry.get("orgCode"):
                orgs.add(str(entry["orgCode"]))
    if not orgs and isinstance(run.org_scope, list):
        orgs.update(str(value) for value in run.org_scope if str(value).strip())
    return frozenset(orgs)


def _assertRunSnapshotOrgScope(
    run: AiApplicationRun, resolved: ResolvedApplication
) -> None:
    """历史运行快照按**现行授权组织**重鉴权（D-Q4D06-01）。

    快照含当前授权范围外组织（如撤组织 B 后旧 A+B 运行含 B 行）⇒ fail-closed
    拒绝（403 ``RUN_SNAPSHOT_OUT_OF_SCOPE``），不返回旧 140、也不静默漏掉旧行。
    """
    allowed = set(resolved.authorizedOrganizations)
    outside = sorted(
        org for org in _runSnapshotOrganizations(run) if org not in allowed
    )
    if outside:
        raise PermissionDeniedError(
            "历史运行快照超出当前授权组织范围",
            details={
                "code": "RUN_SNAPSHOT_OUT_OF_SCOPE",
                "organizations": outside,
            },
        )


def _runToRead(row: AiApplicationRun, *, resumed: bool = False) -> RunRead:
    return RunRead(
        run_id=row.run_id,
        execution_id=row.execution_id,
        session_id=row.session_id,
        app_key=row.app_key,
        version_no=row.version_no,
        manifest_digest=row.manifest_digest,
        status=row.status,
        question=row.question,
        result=withRunContract(copy.deepcopy(row.result)),
        evidence_locator=copy.deepcopy(row.evidence_locator),
        error_code=row.error_code,
        error_message=row.error_message,
        created_time=_iso(row.created_time) or "",
        finished_time=_iso(row.finished_time),
        resumed=resumed,
    )


def _recordGrayHit(
    session: AsyncSession,
    resolved: ResolvedApplication,
    route: str,
    sessionId: str | None = None,
) -> bool:
    if resolved.hitType != "GRAY":
        return False
    session.add(
        AiApplicationGrayHit(
            application_id=resolved.app.id,
            version_id=resolved.version.id,
            principal=resolved.identity.userId,
            route=route,
            session_id=sessionId,
            hit_time=datetime.now(UTC),
        )
    )
    return True


async def _loadSessionOwned(
    session: AsyncSession, user: CurrentUser, appKey: str, sessionId: str
) -> AiApplicationSession:
    identity = await resolveIdentity(session, user)
    row = (
        await session.execute(
            select(AiApplicationSession).where(AiApplicationSession.session_id == sessionId)
        )
    ).scalars().first()
    if (
        row is None
        or row.app_key != appKey
        or row.principal != identity.userId
    ):
        # 跨应用/跨用户/旧会话无可靠归属 ⇒ 不泄露存在性、不自动绑定
        raise NotFoundError(MSG_RESOURCE_NOT_VISIBLE)
    return row


async def _loadRunOwned(
    session: AsyncSession, user: CurrentUser, appKey: str, runId: str
) -> AiApplicationRun:
    identity = await resolveIdentity(session, user)
    row = (
        await session.execute(
            select(AiApplicationRun).where(AiApplicationRun.run_id == runId)
        )
    ).scalars().first()
    if (
        row is None
        or row.app_key != appKey
        or row.principal != identity.userId
    ):
        raise NotFoundError(MSG_RESOURCE_NOT_VISIBLE)
    return row


class AiApplicationRuntimeService:
    """应用运行期服务（登录用户即可，权限由服务端解析）。"""

    async def resolve(
        self, session: AsyncSession, user: CurrentUser, appKey: str
    ) -> ResolveRead:
        resolved = await resolveApplication(session, user, appKey)
        added = _recordGrayHit(session, resolved, "RESOLVE")
        if added:
            await session.commit()
        read = _resolvedToRead(resolved)
        rows = await loadSnapshotCitations(session, resolved.citationSnapshotIds)
        read.citation_ids = [row.item_key for row in rows]
        return read

    async def createSession(
        self, session: AsyncSession, user: CurrentUser, appKey: str
    ) -> SessionCreateRead:
        resolved = await resolveApplication(session, user, appKey)
        row = AiApplicationSession(
            session_id=str(uuid.uuid4()),
            application_id=resolved.app.id,
            app_key=resolved.app.app_key,
            version_id=resolved.version.id,
            version_no=resolved.version.version_no,
            manifest_digest=resolved.manifestDigest,
            principal=resolved.identity.userId,
            roles_snapshot=list(resolved.effectiveRoles),
            org_scope=list(resolved.authorizedOrganizations),
            hit_type=resolved.hitType,
            status="ACTIVE",
            created_time=datetime.now(UTC),
        )
        session.add(row)
        await session.flush()
        _recordGrayHit(session, resolved, "SESSION", row.session_id)
        await session.commit()
        return _sessionToRead(row, resolved)

    async def getSession(
        self, session: AsyncSession, user: CurrentUser, appKey: str, sessionId: str
    ) -> SessionCreateRead:
        row = await _loadSessionOwned(session, user, appKey, sessionId)
        version = await session.get(AiApplicationVersion, row.version_id)
        if version is None:
            raise NotFoundError(MSG_RESOURCE_NOT_VISIBLE)
        resolved = await authorizePinnedVersion(session, user, appKey, version)
        return _sessionToRead(row, resolved)

    async def resumeSession(
        self, session: AsyncSession, user: CurrentUser, appKey: str, sessionId: str
    ) -> SessionCreateRead:
        return await self.getSession(session, user, appKey, sessionId)

    async def runQuery(
        self,
        session: AsyncSession,
        user: CurrentUser,
        appKey: str,
        dto: AiApplicationQueryRequest,
    ) -> RunRead:
        sessionRow: AiApplicationSession | None = None
        if dto.session_id:
            sessionRow = await _loadSessionOwned(session, user, appKey, dto.session_id)
            version = await session.get(AiApplicationVersion, sessionRow.version_id)
            if version is None:
                raise NotFoundError(MSG_RESOURCE_NOT_VISIBLE)
            resolved = await authorizePinnedVersion(session, user, appKey, version)
        else:
            resolved = await resolveApplication(session, user, appKey)
            sessionRow = AiApplicationSession(
                session_id=str(uuid.uuid4()),
                application_id=resolved.app.id,
                app_key=resolved.app.app_key,
                version_id=resolved.version.id,
                version_no=resolved.version.version_no,
                manifest_digest=resolved.manifestDigest,
                principal=resolved.identity.userId,
                roles_snapshot=list(resolved.effectiveRoles),
                org_scope=list(resolved.authorizedOrganizations),
                hit_type=resolved.hitType,
                status="ACTIVE",
                created_time=datetime.now(UTC),
            )
            session.add(sessionRow)
            await session.flush()

        filters = dto.filters.model_dump(by_alias=True)
        if dto.session_id and _filtersAreEmpty(filters) and dto.question:
            filters = await _inferFollowUpFilters(
                session, sessionRow.session_id, resolved, dto.question
            )
        parameters = copy.deepcopy(dto.parameters or {})
        result: dict[str, Any] | None = None
        if unifiedQueryEnabled("ai_application"):
            result = await _evaluateApplicationViaUnified(
                session,
                user=user,
                resolved=resolved,
                filters=filters,
                parameters=parameters,
            )
        if result is None:
            cacheKey = buildCacheKey(resolved, filters, parameters)
            cached = _RESULT_CACHE.get(cacheKey)
            if cached is not None and cached[0] == resolved.app.app_key:
                result = copy.deepcopy(cached[1])
            else:
                result = await evaluateApplicationQuery(
                    session, resolved, filters, parameters
                )
                _RESULT_CACHE[cacheKey] = (resolved.app.app_key, copy.deepcopy(result))
        # 规则在基础结果之后统一执行（缓存命中同样复验/求值，不绕过 fail closed）
        result = await applyApplicationRules(
            session, resolved, result, filters=filters
        )
        querySource = (
            QUERY_SOURCE_UNIFIED
            if isinstance(result.get("unifiedQuery"), dict)
            else QUERY_SOURCE_APP_DIRECT
        )

        citationRows = await loadSnapshotCitations(session, resolved.citationSnapshotIds)
        answer = await generateApplicationAnswer(
            session,
            sessionId=sessionRow.session_id,
            resolved=resolved,
            question=dto.question,
            result=result,
            citationRows=citationRows,
        )
        result["answer"] = answer
        result["toolCalls"] = []
        result["writeToolCalls"] = 0
        result[RUN_CONTRACT_KEY] = buildRunContract(
            resolved=resolved,
            result=result,
            citationRows=citationRows,
            querySource=querySource,
        )

        now = datetime.now(UTC)
        runId = str(uuid.uuid4())
        executionId = str(uuid.uuid4())
        run = AiApplicationRun(
            run_id=runId,
            execution_id=executionId,
            session_id=sessionRow.session_id,
            application_id=resolved.app.id,
            app_key=resolved.app.app_key,
            version_id=resolved.version.id,
            version_no=resolved.version.version_no,
            manifest_digest=resolved.manifestDigest,
            principal=resolved.identity.userId,
            roles_snapshot=list(resolved.effectiveRoles),
            org_scope=list(resolved.authorizedOrganizations),
            question=dto.question,
            parameters={"filters": filters, "parameters": parameters},
            status="SUCCEEDED",
            result=result,
            evidence_locator=buildEvidenceLocator(result, runId),
            created_time=now,
            finished_time=now,
        )
        session.add(run)
        await session.flush()
        _recordGrayHit(session, resolved, "QUERY", sessionRow.session_id)
        await session.commit()
        return _runToRead(run)

    async def getRun(
        self, session: AsyncSession, user: CurrentUser, appKey: str, runId: str
    ) -> RunRead:
        run = await _loadRunOwned(session, user, appKey, runId)
        version = await session.get(AiApplicationVersion, run.version_id)
        if version is None:
            raise NotFoundError(MSG_RESOURCE_NOT_VISIBLE)
        resolved = await authorizePinnedVersion(session, user, appKey, version)
        _assertRunSnapshotOrgScope(run, resolved)
        return _runToRead(run)

    async def resumeRun(
        self, session: AsyncSession, user: CurrentUser, appKey: str, runId: str
    ) -> RunRead:
        run = await _loadRunOwned(session, user, appKey, runId)
        if run.status == "CANCELLED":
            raise ConflictError("已取消的运行不可恢复", details={"code": "RUN_CANCELLED"})
        version = await session.get(AiApplicationVersion, run.version_id)
        if version is None:
            raise NotFoundError(MSG_RESOURCE_NOT_VISIBLE)
        resolved = await authorizePinnedVersion(session, user, appKey, version)
        _assertRunSnapshotOrgScope(run, resolved)
        return _runToRead(run, resumed=True)

    async def getRunEvidence(
        self, session: AsyncSession, user: CurrentUser, appKey: str, runId: str
    ) -> EvidenceRead:
        run = await _loadRunOwned(session, user, appKey, runId)
        version = await session.get(AiApplicationVersion, run.version_id)
        if version is None:
            raise NotFoundError(MSG_RESOURCE_NOT_VISIBLE)
        resolved = await authorizePinnedVersion(session, user, appKey, version)
        rows = await loadSnapshotCitations(session, resolved.citationSnapshotIds)
        citations = [
            CitationRead(
                citation_id=row.item_key,
                snapshot_id=row.snapshot_id,
                document_id=row.document_id,
                version_id=row.version_id,
                locator=row.locator,
                text=row.text,
            )
            for row in rows
        ]
        return EvidenceRead(
            run_id=run.run_id,
            execution_id=run.execution_id,
            app_key=run.app_key,
            version_no=run.version_no,
            manifest_digest=run.manifest_digest,
            evidence_locator=copy.deepcopy(run.evidence_locator or {}),
            citations=citations,
        )

    async def resolveCitation(
        self,
        session: AsyncSession,
        user: CurrentUser,
        appKey: str,
        citationId: str,
        *,
        versionNo: int | None = None,
    ) -> CitationRead:
        if versionNo is not None:
            from sqlalchemy import select as _select

            from app.domain.ai_application_models import AiApplication as _App

            app = (
                await session.execute(_select(_App).where(_App.app_key == appKey))
            ).scalars().first()
            if app is None:
                raise PermissionDeniedError("应用不存在或无权访问", details={"code": "APPLICATION_NOT_AUTHORIZED"})
            version = (
                await session.execute(
                    _select(AiApplicationVersion).where(
                        AiApplicationVersion.application_id == app.id,
                        AiApplicationVersion.version_no == versionNo,
                    )
                )
            ).scalars().first()
            if version is None:
                raise NotFoundError(MSG_RESOURCE_NOT_VISIBLE)
            resolved = await authorizePinnedVersion(session, user, appKey, version)
        else:
            resolved = await resolveApplication(session, user, appKey)
        rows = await loadSnapshotCitations(session, resolved.citationSnapshotIds)
        for row in rows:
            if row.item_key == citationId:
                return CitationRead(
                    citation_id=row.item_key,
                    snapshot_id=row.snapshot_id,
                    document_id=row.document_id,
                    version_id=row.version_id,
                    locator=row.locator,
                    text=row.text,
                )
        raise NotFoundError(MSG_RESOURCE_NOT_VISIBLE)

    async def guardToolCall(
        self,
        session: AsyncSession,
        user: CurrentUser,
        appKey: str,
        dto: AiApplicationToolGuardRequest,
    ) -> ToolGuardRead:
        resolved = await resolveApplication(session, user, appKey)
        toolName = dto.tool_name.strip()
        if _isWriteLikeToolName(toolName):
            raise PermissionDeniedError(
                "写/审批/催交/询价/发送类工具被应用只读边界拒绝",
                details={"code": "TOOL_WRITE_CATEGORY", "toolName": toolName},
            )
        items = resolved.manifest.get("tools", {}).get("items", [])
        item = next(
            (
                entry
                for entry in items
                if isinstance(entry, dict) and entry.get("name") == toolName
            ),
            None,
        )
        if item is None:
            raise PermissionDeniedError(
                "工具未在当前应用清单中授权",
                details={"code": "TOOL_NOT_IN_MANIFEST", "toolName": toolName},
            )
        row = (
            await session.execute(select(AgentToolConfig).where(AgentToolConfig.name == toolName))
        ).scalars().first()
        if row is None or not row.enabled:
            raise PermissionDeniedError(
                "工具当前不可用",
                details={"code": "TOOL_DISABLED", "toolName": toolName},
            )
        if row.handler_kind != "BUILTIN" or row.handler_ref not in READ_ONLY_HANDLER_REFS:
            raise PermissionDeniedError(
                "工具不在只读白名单内",
                details={"code": "TOOL_NOT_READONLY", "toolName": toolName},
            )
        declared = item.get("version")
        if not isinstance(declared, int) or int(row.version) != declared:
            raise PermissionDeniedError(
                "工具版本与清单不一致",
                details={"code": "TOOL_VERSION_MISMATCH", "toolName": toolName},
            )
        return ToolGuardRead(
            decision="ALLOW",
            tool_name=toolName,
            tool_version=declared,
            reason_code=None,
        )
