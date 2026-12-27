"""P1-08 · AI 应用管理 API（挂载 /api/v1/ai-applications，开关 ENABLE_AI_APPLICATIONS）。

管理面（DB 级 admin）：
  应用清单/详情、授权、版本草稿/编辑/校验、灰度/撤灰/发布/回退、停用/恢复/退役、
  版本差异、操作历史、采购旧配置迁移导出/预览/导入。

运行面（登录用户，服务端解析权限）：
  统一解析（授权应用 + 命中版本）、会话快照、只读查询、运行读取/恢复、证据、
  条款引用回查、工具执行前只读守卫。
"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.ai_application_schemas import (
    AiAppDesignerCatalogRead,
    AiAppDesignerDraftRequest,
    AiAppDesignerManifestRead,
    AiAppDesignerPreviewRequest,
    AiAppDesignerSelectionsRead,
    AiApplicationCreate,
    AiApplicationDatasetRefreshRequest,
    AiApplicationDisableRequest,
    AiApplicationExpectedRevision,
    AiApplicationGrantCreate,
    AiApplicationGrayRequest,
    AiApplicationQueryRequest,
    AiApplicationRetireRequest,
    AiApplicationRollbackRequest,
    AiApplicationToolGuardRequest,
    AiApplicationUpdate,
    AiApplicationVersionCreate,
    AiApplicationVersionRetire,
    AiApplicationVersionUpdate,
    ApplicationRead,
    ApplicationSummaryRead,
    AuditEntryRead,
    CitationRead,
    DatasetRefreshRecordRead,
    EvidenceRead,
    ProcurementExportRead,
    ProcurementImportRead,
    ProcurementMigrationImportRequest,
    ProcurementMigrationPreviewRequest,
    ProcurementPreviewRead,
    ResolveRead,
    RunIndexRead,
    RunRead,
    SessionCreateRead,
    SessionIndexRead,
    ToolGuardRead,
    ValidationResultRead,
    VersionDiffRead,
    VersionRead,
)
from app.domain.exceptions import NotFoundError
from app.infrastructure.rate_limit import limiter, rateLimitValue
from app.services.ai_application_dataset_refresh import (
    listRefreshRecords,
    refreshDatasetFromSource,
)
from app.services.ai_application_designer import designerEnabled
from app.services.ai_application_designer_catalog import loadDesignerCatalog
from app.services.ai_application_designer_draft import (
    designerSelectionsForVersion,
    previewDesignerManifest,
    saveDesignerDraft,
)
from app.services.ai_application_procurement_migration import ProcurementMigrationService
from app.services.ai_application_resolution import requireApplicationAdmin
from app.services.ai_application_runtime import AiApplicationRuntimeService
from app.services.ai_application_service import AiApplicationService
from app.services.me_ai_applications import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    listRunsForOwnerSession,
    listSessionsForIdentity,
)

router = APIRouter()


async def requireAdminUser(
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> CurrentUser:
    """DB 级 admin 校验（不以请求头角色为授权依据）。"""
    await requireApplicationAdmin(session, currentUser)
    return currentUser


def getService() -> AiApplicationService:
    return AiApplicationService()


def getMigrationService() -> ProcurementMigrationService:
    return ProcurementMigrationService()


def getRuntimeService() -> AiApplicationRuntimeService:
    return AiApplicationRuntimeService()


# ---------------------------------------------------------------------------
# 设计器（APP-01 · 八步向导）：获准资源目录 / 清单推导 / 草稿保存
# ---------------------------------------------------------------------------


def requireDesignerEnabled() -> None:
    """设计器入口闸门（**默认关**；关闭时对外 404 ⇒ 原管理页与已存草稿不受影响）。"""
    if not designerEnabled():
        raise NotFoundError("应用设计器未启用")


@router.get(
    "/designer/catalog",
    response_model=AiAppDesignerCatalogRead,
    summary="设计器获准资源目录（只列已发布/已启用/只读白名单资源）",
)
async def designerCatalog(
    _admin: CurrentUser = Depends(requireAdminUser),
    _role: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> AiAppDesignerCatalogRead:
    requireDesignerEnabled()
    return AiAppDesignerCatalogRead(**(await loadDesignerCatalog(session)))


@router.post(
    "/designer/preview",
    response_model=AiAppDesignerManifestRead,
    summary="按选择推导清单并校验（不写库，定位失效项）",
)
async def designerPreview(
    payload: AiAppDesignerPreviewRequest,
    _admin: CurrentUser = Depends(requireAdminUser),
    _role: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> AiAppDesignerManifestRead:
    requireDesignerEnabled()
    result = await previewDesignerManifest(session, payload, _admin)
    return AiAppDesignerManifestRead(**result)


@router.post(
    "/designer/drafts",
    response_model=VersionRead,
    status_code=status.HTTP_201_CREATED,
    summary="保存向导草稿（同配置幂等，不重复建版本）",
)
async def designerDraft(
    payload: AiAppDesignerDraftRequest,
    _admin: CurrentUser = Depends(requireAdminUser),
    _role: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> VersionRead:
    requireDesignerEnabled()
    return await saveDesignerDraft(session, payload, _admin)


@router.get(
    "/designer/selections",
    response_model=AiAppDesignerSelectionsRead,
    summary="把既有版本清单反解成向导选择键（复制已发布版/恢复草稿）",
)
async def designerSelections(
    appKey: str = Query(min_length=1, max_length=64),
    versionNo: int = Query(ge=1),
    _admin: CurrentUser = Depends(requireAdminUser),
    _role: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> AiAppDesignerSelectionsRead:
    requireDesignerEnabled()
    selections = await designerSelectionsForVersion(session, appKey, versionNo, _admin)
    return AiAppDesignerSelectionsRead(
        app_key=appKey, version_no=versionNo, selections=selections
    )


# ---------------------------------------------------------------------------
# 管理面：清单 / 授权 / 版本
# ---------------------------------------------------------------------------


@router.post(
    "",
    response_model=ApplicationRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建 AI 应用（稳定键 + 组织范围）",
)
async def createApplication(
    payload: AiApplicationCreate,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.createApplication(session, payload, _admin)


@router.get(
    "",
    response_model=list[ApplicationSummaryRead],
    summary="列出 AI 应用卡片摘要",
)
async def listApplications(
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> list[ApplicationSummaryRead]:
    return await service.listApplications(session, _admin)


@router.post(
    "/procurement-migration/export",
    response_model=ProcurementExportRead,
    summary="导出采购旧配置为只读清单（不含写工具）",
)
async def exportProcurementMigration(
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    migration: ProcurementMigrationService = Depends(getMigrationService),
) -> ProcurementExportRead:
    return await migration.exportManifest(session, _admin)


@router.post(
    "/procurement-migration/preview",
    response_model=ProcurementPreviewRead,
    summary="预览采购/应用清单校验与差异（不写库）",
)
async def previewProcurementMigration(
    payload: ProcurementMigrationPreviewRequest,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    migration: ProcurementMigrationService = Depends(getMigrationService),
) -> ProcurementPreviewRead:
    return await migration.previewManifest(session, payload, _admin)


@router.post(
    "/procurement-migration/import",
    response_model=ProcurementImportRead,
    status_code=status.HTTP_201_CREATED,
    summary="幂等导入只读清单（同摘要不重复建版本）",
)
async def importProcurementMigration(
    payload: ProcurementMigrationImportRequest,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    migration: ProcurementMigrationService = Depends(getMigrationService),
) -> ProcurementImportRead:
    return await migration.importManifest(session, payload, _admin)


@router.post(
    "/datasets/{datasetKey}/refresh",
    response_model=DatasetRefreshRecordRead,
    status_code=status.HTTP_201_CREATED,
    summary="从受控 SELECT 源表刷新应用数据集（只影响该 dataset_key）",
)
async def refreshDataset(
    datasetKey: str,
    payload: AiApplicationDatasetRefreshRequest,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
) -> DatasetRefreshRecordRead:
    return await refreshDatasetFromSource(session, datasetKey, payload, _admin)


@router.get(
    "/datasets/{datasetKey}/refreshes",
    response_model=list[DatasetRefreshRecordRead],
    summary="数据集来源与刷新记录（运行号/源版本/组织/时间）",
)
async def listDatasetRefreshes(
    datasetKey: str,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
) -> list[DatasetRefreshRecordRead]:
    return await listRefreshRecords(session, datasetKey)


@router.get(
    "/{appKey}",
    response_model=ApplicationRead,
    summary="应用详情（版本、校验结果、授权）",
)
async def getApplication(
    appKey: str,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.getApplication(session, appKey, _admin)


@router.put(
    "/{appKey}",
    response_model=ApplicationRead,
    summary="更新应用元信息（负责人 / 组织范围 / 名称 / 描述）",
)
async def updateApplication(
    appKey: str,
    payload: AiApplicationUpdate,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.updateApplication(session, appKey, payload, _admin)


@router.post(
    "/{appKey}/grants",
    response_model=ApplicationRead,
    status_code=status.HTTP_201_CREATED,
    summary="新增应用授权（角色/用户/组织）",
)
async def addGrant(
    appKey: str,
    payload: AiApplicationGrantCreate,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.addGrant(session, appKey, payload, _admin)


@router.delete(
    "/{appKey}/grants/{grantId}",
    response_model=ApplicationRead,
    summary="撤销应用授权",
)
async def removeGrant(
    appKey: str,
    grantId: int,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.removeGrant(session, appKey, grantId, _admin)


@router.post(
    "/{appKey}/versions",
    response_model=VersionRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建草稿版本（或从源版本复制草稿）",
)
async def createVersion(
    appKey: str,
    payload: AiApplicationVersionCreate,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> VersionRead:
    return await service.createVersion(session, appKey, payload, _admin)


@router.put(
    "/{appKey}/versions/{versionNo}",
    response_model=VersionRead,
    summary="编辑草稿/已校验版本（作废旧校验）",
)
async def updateVersion(
    appKey: str,
    versionNo: int,
    payload: AiApplicationVersionUpdate,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> VersionRead:
    return await service.updateVersion(session, appKey, versionNo, payload, _admin)


@router.post(
    "/{appKey}/versions/{versionNo}/validate",
    response_model=ValidationResultRead,
    summary="校验清单引用/状态/只读性/报告摘要",
)
async def validateVersion(
    appKey: str,
    versionNo: int,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ValidationResultRead:
    return await service.validateVersion(session, appKey, versionNo, _admin)


@router.post(
    "/{appKey}/versions/{versionNo}/gray",
    response_model=ApplicationRead,
    summary="按授权人群灰度（期望修订号原子切换）",
)
async def grayVersion(
    appKey: str,
    versionNo: int,
    payload: AiApplicationGrayRequest,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.grayVersion(session, appKey, versionNo, payload, _admin)


@router.post(
    "/{appKey}/gray/withdraw",
    response_model=ApplicationRead,
    summary="撤灰（保留稳定版）",
)
async def withdrawGray(
    appKey: str,
    payload: AiApplicationExpectedRevision,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.withdrawGray(session, appKey, payload, _admin)


@router.post(
    "/{appKey}/versions/{versionNo}/publish",
    response_model=ApplicationRead,
    summary="发布版本（期望修订号原子切换 + 服务端重验）",
)
async def publishVersion(
    appKey: str,
    versionNo: int,
    payload: AiApplicationExpectedRevision,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.publishVersion(session, appKey, versionNo, payload, _admin)


@router.post(
    "/{appKey}/versions/{versionNo}/retire",
    response_model=ApplicationRead,
    summary="退役非活动版本（保留历史）",
)
async def retireVersion(
    appKey: str,
    versionNo: int,
    payload: AiApplicationVersionRetire,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.retireVersion(session, appKey, versionNo, payload, _admin)


@router.post(
    "/{appKey}/disable",
    response_model=ApplicationRead,
    summary="停用应用（阻止新运行）",
)
async def disableApplication(
    appKey: str,
    payload: AiApplicationDisableRequest,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.disableApplication(session, appKey, payload, _admin)


@router.post(
    "/{appKey}/enable",
    response_model=ApplicationRead,
    summary="恢复停用应用（重验活动版本资源）",
)
async def enableApplication(
    appKey: str,
    payload: AiApplicationExpectedRevision,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.enableApplication(session, appKey, payload, _admin)


@router.post(
    "/{appKey}/retire",
    response_model=ApplicationRead,
    summary="退役应用（保留历史与审计）",
)
async def retireApplication(
    appKey: str,
    payload: AiApplicationRetireRequest,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.retireApplication(session, appKey, payload, _admin)


@router.post(
    "/{appKey}/rollback",
    response_model=ApplicationRead,
    summary="回退活动版本（目标失效时保持当前安全版或停用）",
)
async def rollbackApplication(
    appKey: str,
    payload: AiApplicationRollbackRequest,
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> ApplicationRead:
    return await service.rollbackApplication(session, appKey, payload, _admin)


@router.get(
    "/{appKey}/diff",
    response_model=VersionDiffRead,
    summary="版本差异（字段路径 + 前后值）",
)
async def getVersionDiff(
    appKey: str,
    fromVersionNo: int = Query(ge=1),
    toVersionNo: int = Query(ge=1),
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> VersionDiffRead:
    return await service.getVersionDiff(session, appKey, fromVersionNo, toVersionNo, _admin)


@router.get(
    "/{appKey}/history",
    response_model=list[AuditEntryRead],
    summary="应用操作历史（审计 outbox）",
)
async def listHistory(
    appKey: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: CurrentUser = Depends(requireAdminUser),
    session: AsyncSession = Depends(getDb),
    service: AiApplicationService = Depends(getService),
) -> list[AuditEntryRead]:
    return await service.listHistory(session, appKey, _admin, limit=limit, offset=offset)


# ---------------------------------------------------------------------------
# 运行面：统一解析 / 会话 / 运行 / 证据 / 工具守卫
# ---------------------------------------------------------------------------


@router.get(
    "/{appKey}/resolve",
    response_model=ResolveRead,
    summary="入口解析授权应用与命中版本",
)
async def resolveApplication(
    appKey: str,
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    runtime: AiApplicationRuntimeService = Depends(getRuntimeService),
) -> ResolveRead:
    return await runtime.resolve(session, currentUser, appKey)


@router.post(
    "/{appKey}/sessions",
    response_model=SessionCreateRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建会话（固定 app/version/digest 快照）",
)
@limiter.limit(rateLimitValue)
async def createSession(
    request: Request,
    appKey: str,
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    runtime: AiApplicationRuntimeService = Depends(getRuntimeService),
) -> SessionCreateRead:
    return await runtime.createSession(session, currentUser, appKey)


@router.get(
    "/{appKey}/sessions",
    response_model=SessionIndexRead,
    summary="本人当前应用范围内的会话分页索引（APP-02 · R9）",
)
async def listSessions(
    appKey: str,
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> SessionIndexRead:
    return await listSessionsForIdentity(
        session, currentUser, appKey, limit=limit, offset=offset
    )


@router.get(
    "/{appKey}/sessions/{sessionId}/runs",
    response_model=RunIndexRead,
    summary="本人会话内的运行分页索引（APP-02 · R9，仅标识与时间）",
)
async def listSessionRuns(
    appKey: str,
    sessionId: str,
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> RunIndexRead:
    return await listRunsForOwnerSession(
        session,
        currentUser,
        appKey,
        sessionId,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{appKey}/sessions/{sessionId}",
    response_model=SessionCreateRead,
    summary="读取会话（重验当前权限与资源）",
)
async def getSession(
    appKey: str,
    sessionId: str,
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    runtime: AiApplicationRuntimeService = Depends(getRuntimeService),
) -> SessionCreateRead:
    return await runtime.getSession(session, currentUser, appKey, sessionId)


@router.post(
    "/{appKey}/sessions/{sessionId}/resume",
    response_model=SessionCreateRead,
    summary="恢复会话（重验当前权限与资源，不自动绑定旧会话）",
)
async def resumeSession(
    appKey: str,
    sessionId: str,
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    runtime: AiApplicationRuntimeService = Depends(getRuntimeService),
) -> SessionCreateRead:
    return await runtime.resumeSession(session, currentUser, appKey, sessionId)


@router.post(
    "/{appKey}/query",
    response_model=RunRead,
    summary="只读应用查询（固定版本快照、按清单隔离缓存与证据）",
)
@limiter.limit(rateLimitValue)
async def queryApplication(
    request: Request,
    appKey: str,
    payload: AiApplicationQueryRequest,
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    runtime: AiApplicationRuntimeService = Depends(getRuntimeService),
) -> RunRead:
    return await runtime.runQuery(session, currentUser, appKey, payload)


@router.get(
    "/{appKey}/runs/{runId}",
    response_model=RunRead,
    summary="读取运行快照（重验当前权限与资源）",
)
async def getRun(
    appKey: str,
    runId: str,
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    runtime: AiApplicationRuntimeService = Depends(getRuntimeService),
) -> RunRead:
    return await runtime.getRun(session, currentUser, appKey, runId)


@router.post(
    "/{appKey}/runs/{runId}/resume",
    response_model=RunRead,
    summary="恢复运行（版本快照不混版、重验权限与资源）",
)
async def resumeRun(
    appKey: str,
    runId: str,
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    runtime: AiApplicationRuntimeService = Depends(getRuntimeService),
) -> RunRead:
    return await runtime.resumeRun(session, currentUser, appKey, runId)


@router.get(
    "/{appKey}/runs/{runId}/evidence",
    response_model=EvidenceRead,
    summary="运行证据与引用定位（重验权限）",
)
async def getRunEvidence(
    appKey: str,
    runId: str,
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    runtime: AiApplicationRuntimeService = Depends(getRuntimeService),
) -> EvidenceRead:
    return await runtime.getRunEvidence(session, currentUser, appKey, runId)


@router.get(
    "/{appKey}/citations/{citationId}",
    response_model=CitationRead,
    summary="条款引用回查（仅当前/指定版本清单内快照）",
)
async def resolveCitation(
    appKey: str,
    citationId: str,
    versionNo: int | None = Query(default=None, ge=1),
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    runtime: AiApplicationRuntimeService = Depends(getRuntimeService),
) -> CitationRead:
    return await runtime.resolveCitation(
        session, currentUser, appKey, citationId, versionNo=versionNo
    )


@router.post(
    "/{appKey}/tools/guard",
    response_model=ToolGuardRead,
    summary="工具执行前只读守卫（拒绝写/催交/询价/审批/发送工具）",
)
@limiter.limit(rateLimitValue)
async def guardToolCall(
    request: Request,
    appKey: str,
    payload: AiApplicationToolGuardRequest,
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    runtime: AiApplicationRuntimeService = Depends(getRuntimeService),
) -> ToolGuardRead:
    return await runtime.guardToolCall(session, currentUser, appKey, payload)
