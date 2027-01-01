"""CHAT-02 分析面 REST 端点（V1.5.1 A 线：明细下钻 / 收藏 / 分析报告）。

端点（挂载前缀 ``/api/v1/chat-analysis``）
------------------------------------------
- ``POST /drilldown``：指标 ⇒ 授权明细行（**保留原筛选**）；
- ``POST /favorites`` / ``GET /favorites`` / ``POST /favorites/{id}/open``
  / ``DELETE /favorites/{id}``：收藏**只存查询定义**，重开按当前权限重查；
- ``POST /exports`` / ``GET /exports`` / ``GET /exports/{id}``
  / ``GET /exports/{id}/download`` / ``POST /exports/{id}/share``
  / ``GET /exports/share/{token}`` / ``POST /exports/{id}/copy``
  / ``POST /exports/{id}/revoke``：分析件。

判权口径
--------
**生成、下载、复制、分享、历史回看每一处都重新判权**：

- 生成 / 复制：按当前权限跑一次查询，无权 ⇒ 403，口径不可用 ⇒ 拒绝；
- 下载 / 分享解析：**按定义重新取数并重新生成字节** ⇒ 撤权后旧链接拿不到
  旧的汇总与明细（要么按新范围重建，要么明确拒绝）；
- 分享链接**不是**公开地址：接收人仍须带自己的身份，系统按**接收人**的权限
  重新取数（分享的是「查询定义」，不是数据快照）。

⚠️ 已交付到用户本地的副本**不承诺远程撤回**（交付即离站）。

开关
----
``ENABLE_CHAT_ANALYSIS``（默认关）⇒ 关闭时整组端点 404（回退 = 关开关，
零数据副作用；已存收藏 / 分析件仍留在库里，可由运维按需清理）。
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.schemas.chat_analysis import (
    ChatDrilldownRead,
    ChatDrilldownRequest,
    ChatExportCreate,
    ChatExportRead,
    ChatExportShareRead,
    ChatExportSnapshot,
    ChatFavoriteCreate,
    ChatFavoriteOpenRead,
    ChatFavoriteRead,
)
from app.services.chat_analysis_audit import auditChatAccess, auditChatAction
from app.services.chat_analysis_export import (
    EXCEL_CONTENT_TYPE,
    REPORT_CONTENT_TYPE,
    buildExcelArtifact,
    buildReportMarkdown,
)
from app.services.chat_analysis_service import (
    chatAnalysisEnabled,
    collectAuthorizedRows,
    exportRequestSignature,
    resolveMetricDefinition,
    runChatDrilldown,
    snapshotFrom,
)
from app.services.chat_analysis_store import (
    createExportRow,
    createFavoriteRow,
    deleteFavoriteRow,
    exportRowToParams,
    exportRowToRead,
    favoriteRowToRead,
    findExportRowByIdempotencyKey,
    listExportRows,
    listFavoriteRows,
    loadExportRow,
    loadExportRowByShareToken,
    loadFavoriteRow,
    markExportRevoked,
    readFilterDefinition,
    updateExportParams,
)
from app.services.chat_analysis_target import (
    bindAnalysisTarget,
    ensureRunApplicationAuthorized,
)
from app.services.chat_idempotency import normalizeIdempotencyKey

router = APIRouter(tags=["chat-analysis"])

#: 导出件来源标注（统一语义查询 / 旧路径）——快照里如实写明取数服务。
SOURCE_UNIFIED = "UNIFIED_SEMANTIC_QUERY"
SOURCE_LEGACY = "LEGACY_PENDING_DELIVERY_QUERY"


def _requireEnabled() -> None:
    """开关闸门（默认关 ⇒ 404：未开启时这个面**不存在**）。

    **哪些端点受闸门约束**（回退语义，任务书 C08）：

    - **受闸门**（关 ⇒ 404）：下钻、收藏写入、收藏重开、生成、下载、分享、
      分享解析、复制 ⇒ 「关闭新增下载与分享」；
    - **不受闸门**（关时仍可用）：收藏列表 / 删除、分析件列表、失效链接 ⇒
      「历史仍按权读取」+ 回退时仍能**失效**已发放的链接。
    """
    if not chatAnalysisEnabled():
        raise HTTPException(status_code=404, detail="分析面未启用")


def _unavailableResponse(drilldown: ChatDrilldownRead) -> HTTPException:
    """口径不可用 ⇒ 受控拒绝（**不给零值、不给半截数据**）。"""
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "state": drilldown.state,
            "reason": drilldown.reason,
            "detail": drilldown.detail,
            "message": "口径不可用，拒绝交付",
        },
    )


# ── 下钻 ────────────────────────────────────────────────────────────────────


@router.post("/drilldown", response_model=ChatDrilldownRead)
async def drilldown(
    body: ChatDrilldownRequest,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> ChatDrilldownRead:
    """指标钻取到授权订单行 / 生产计划行（**原筛选与分页保留**）。

    V1.5.2：带 ``runId``（或可解析的 ``executionId``）时，服务端**据运行号重建**
    对象 / 指标 / 筛选 / 授权快照；客户端改写目标或筛选 ⇒ 409。
    """
    _requireEnabled()
    bound = await bindAnalysisTarget(
        session,
        user=_user,
        runId=body.run_id,
        executionId=body.execution_id,
        objectCode=body.object_code,
        metricCode=body.metric_code,
        filters=body.filters,
    )
    await resolveMetricDefinition(
        session, objectCode=bound.objectCode, metricCode=bound.metricCode
    )
    read = await runChatDrilldown(
        session,
        user=_user,
        objectCode=bound.objectCode,
        metricCode=bound.metricCode,
        filters=bound.filters,
        offset=body.offset,
        limit=body.limit,
        semanticVersion=bound.semanticVersion or body.semantic_version,
        releaseId=bound.releaseId or body.release_id,
        executionId=body.execution_id,
    )
    return read.model_copy(update={"analysis_target": bound.target})


# ── 收藏 ────────────────────────────────────────────────────────────────────


@router.post(
    "/favorites",
    response_model=ChatFavoriteRead,
    status_code=status.HTTP_201_CREATED,
)
async def createFavorite(
    body: ChatFavoriteCreate,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> ChatFavoriteRead:
    """收藏**只存查询定义**（问题 + 筛选；**不存结果**）。

    V1.5.2：带 ``runId`` 时由服务端快照重建对象 / 指标 / 筛选定义（拒绝客户端改写）。
    """
    _requireEnabled()
    bound = await bindAnalysisTarget(
        session,
        user=user,
        runId=body.run_id,
        executionId=body.execution_id,
        objectCode=body.object_code,
        metricCode=body.metric_code,
        filters=body.filters,
    )
    row = await createFavoriteRow(
        session,
        owner=user.userId,
        title=body.title,
        question=body.question,
        objectCode=bound.objectCode,
        metricCode=bound.metricCode,
        filters=bound.filters,
        runId=body.run_id,
        executionId=body.execution_id,
    )
    await auditChatAction(
        session,
        entityType="chat_query_favorite",
        entityId=int(row.id),
        actor=user.userId,
        after={
            "title": body.title,
            "object_code": bound.objectCode,
            "metric_code": bound.metricCode,
            "run_id": body.run_id,
        },
    )
    return favoriteRowToRead(row)


@router.get("/favorites", response_model=list[ChatFavoriteRead])
async def listFavorites(
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> list[ChatFavoriteRead]:
    """本人收藏列表（**只有定义**，没有任何结果值）。"""
    rows = await listFavoriteRows(session, owner=user.userId)
    return [favoriteRowToRead(row) for row in rows]


@router.post("/favorites/{favoriteId}/open", response_model=ChatFavoriteOpenRead)
async def openFavorite(
    favoriteId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> ChatFavoriteOpenRead:
    """重新打开收藏 ⇒ **按当前权限重新查询**（不是快照）。"""
    _requireEnabled()
    row = await loadFavoriteRow(
        session, favoriteId=favoriteId, owner=user.userId
    )
    if row is None:
        raise HTTPException(status_code=404, detail="收藏不存在")
    params = exportRowToParams(row)
    await ensureRunApplicationAuthorized(
        session, user=user, runId=params.get("run_id")
    )
    drilldown = await runChatDrilldown(
        session,
        user=user,
        objectCode=str(params.get("object_code") or ""),
        metricCode=params.get("metric_code"),
        filters=readFilterDefinition(params),
    )
    return ChatFavoriteOpenRead(
        favorite=favoriteRowToRead(row),
        drilldown=drilldown,
    )


@router.delete("/favorites/{favoriteId}", status_code=status.HTTP_204_NO_CONTENT)
async def deleteFavorite(
    favoriteId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> Response:
    """删除本人收藏（他人 / 不存在 ⇒ 404）。"""
    deleted = await deleteFavoriteRow(
        session, favoriteId=favoriteId, owner=user.userId
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="收藏不存在")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── 分析件 ──────────────────────────────────────────────────────────────────


async def _replayIdempotentExport(
    session: AsyncSession,
    *,
    owner: str,
    key: str | None,
    signature: dict[str, Any],
    response: Response,
) -> ChatExportRead | None:
    """同幂等键重复投递 ⇒ 回放同一件（200）；同键异内容 ⇒ 409。"""
    if not key:
        return None
    existing = await findExportRowByIdempotencyKey(
        session, owner=owner, idempotencyKey=key
    )
    if existing is None:
        return None
    params = exportRowToParams(existing)
    stored = {
        "title": params.get("request_title"),
        "question": params.get("question"),
        "object_code": params.get("object_code"),
        "metric_code": params.get("metric_code"),
        "filters": params.get("filters"),
    }
    if stored != signature:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "IDEMPOTENCY_KEY_REUSED",
                "message": "同一幂等键的请求内容不一致，拒绝复用",
            },
        )
    response.status_code = status.HTTP_200_OK
    return exportRowToRead(existing)


def _reportTextFor(
    *,
    body: ChatExportCreate,
    title: str,
    drilldown: Any,
    snapshot: Any,
) -> str | None:
    if body.format != "report":
        return None
    return buildReportMarkdown(
        title=title,
        question=body.question,
        rows=drilldown.rows,
        summary=drilldown.summary,
        snapshot=snapshot,
        excludedRows=drilldown.excluded_rows,
    )


async def _collectExportData(
    session: AsyncSession, *, user: CurrentUser, body: ChatExportCreate, bound: Any
) -> tuple[Any, Any]:
    """按服务端绑定目标取全量授权行 + 指标口径（口径不可用 ⇒ 409）。"""
    metric = await resolveMetricDefinition(
        session, objectCode=bound.objectCode, metricCode=bound.metricCode
    )
    drilldown = await collectAuthorizedRows(
        session,
        user=user,
        objectCode=bound.objectCode,
        metricCode=bound.metricCode,
        filters=bound.filters,
    )
    if drilldown.state != "READY":
        raise _unavailableResponse(drilldown)
    return metric, drilldown


async def _generateExport(
    session: AsyncSession,
    *,
    user: CurrentUser,
    body: ChatExportCreate,
    bound: Any,
    title: str,
    key: str | None,
) -> ChatExportRead:
    """生成分析件（取数 → 快照 → 报告 → 落库 → 审计）；中断发生在落库之前。"""
    metric, drilldown = await _collectExportData(
        session, user=user, body=body, bound=bound
    )
    snapshot = snapshotFrom(
        drilldown,
        metric=metric,
        exportedRows=len(drilldown.rows),
        truncated=False,
        source=SOURCE_UNIFIED if drilldown.query_hash else SOURCE_LEGACY,
    )
    row = await createExportRow(
        session,
        owner=user.userId,
        title=title,
        question=body.question,
        objectCode=bound.objectCode,
        metricCode=bound.metricCode,
        filters=bound.filters,
        exportFormat=body.format,
        snapshot=snapshot,
        reportText=_reportTextFor(
            body=body, title=title, drilldown=drilldown, snapshot=snapshot
        ),
        runId=body.run_id,
        executionId=body.execution_id,
        idempotencyKey=key,
        requestTitle=title,
    )
    params = row.params if isinstance(row.params, dict) else {}
    await auditChatAction(
        session,
        entityType="chat_analysis_export",
        entityId=int(row.id),
        actor=user.userId,
        after={
            "format": body.format,
            "object_code": bound.objectCode,
            "metric_code": bound.metricCode,
            "run_id": body.run_id,
            "exported_rows": snapshot.exported_rows,
            "operation_key": params.get("operation_key"),
        },
    )
    return exportRowToRead(row)


@router.post(
    "/exports",
    response_model=ChatExportRead,
    status_code=status.HTTP_201_CREATED,
)
async def createExport(
    body: ChatExportCreate,
    response: Response,
    idempotencyKey: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> ChatExportRead:
    """生成分析件（**生成点也判权**：无权 ⇒ 403；口径不可用 ⇒ 拒绝）。

    V1.5.2：
    - 带 ``runId`` 时由服务端快照重建对象 / 指标 / 筛选（拒绝客户端改写）；
    - 带 ``Idempotency-Key`` 时重复投递**回放同一次生成**（不重复发放链接、
      不产生第二件）；键相同但内容不同 ⇒ 409。
    """
    _requireEnabled()
    key = normalizeIdempotencyKey(idempotencyKey)
    bound = await bindAnalysisTarget(
        session,
        user=user,
        runId=body.run_id,
        executionId=body.execution_id,
        objectCode=body.object_code,
        metricCode=body.metric_code,
        filters=body.filters,
    )
    title = body.title or body.question[:60]
    signature = exportRequestSignature(
        title=title,
        question=body.question,
        objectCode=bound.objectCode,
        metricCode=bound.metricCode,
        filters=bound.filters,
    )
    replay = await _replayIdempotentExport(
        session,
        owner=user.userId,
        key=key,
        signature=signature,
        response=response,
    )
    if replay is not None:
        return replay
    return await _generateExport(
        session, user=user, body=body, bound=bound, title=title, key=key
    )


@router.get("/exports", response_model=list[ChatExportRead])
async def listExports(
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> list[ChatExportRead]:
    """本人分析件列表（元信息；**不含字节**）。"""
    rows = await listExportRows(session, owner=user.userId)
    return [exportRowToRead(row) for row in rows]


@router.get("/exports/share/{shareToken}")
async def downloadSharedExport(
    shareToken: str,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> Response:
    """分享链接解析 ⇒ **按接收人自己的权限**重新取数并重新生成。

    分享的是「查询定义」：接收人无权 ⇒ 403；口径不可用 ⇒ 拒绝。
    """
    _requireEnabled()
    row = await loadExportRowByShareToken(session, shareToken=shareToken)
    if row is None:
        raise HTTPException(status_code=404, detail="分享链接不存在")
    params = exportRowToParams(row)
    if params.get("revoked"):
        raise HTTPException(status_code=410, detail="分享链接已失效")
    await ensureRunApplicationAuthorized(
        session,
        user=user,
        runId=params.get("run_id"),
        requireOwner=False,
    )
    drilldown = await collectAuthorizedRows(
        session,
        user=user,
        objectCode=str(params.get("object_code") or ""),
        metricCode=params.get("metric_code"),
        filters=readFilterDefinition(params),
    )
    if drilldown.state != "READY":
        await auditChatAccess(
            session,
            exportId=int(row.id),
            actor=user.userId,
            event="SHARE_RESOLVE",
            decision="DENIED",
            reason=drilldown.reason or drilldown.state,
        )
        raise _unavailableResponse(drilldown)
    snapshot = snapshotFrom(
        drilldown,
        metric=None,
        exportedRows=len(drilldown.rows),
        truncated=False,
        source=SOURCE_UNIFIED if drilldown.query_hash else SOURCE_LEGACY,
    )
    await auditChatAccess(
        session,
        exportId=int(row.id),
        actor=user.userId,
        event="SHARE_RESOLVE",
        decision="ALLOWED",
        reason="按接收人当前权限重建",
    )
    return _artifactResponse(
        exportFormat=str(params.get("format") or "excel"),
        title=row.title,
        question=str(params.get("question") or ""),
        drilldown=drilldown,
        snapshot=snapshot,
    )


@router.get("/exports/{exportId}")
async def getExport(
    exportId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> dict[str, Any]:
    """历史回看（**重新判权**：同时给出当前权限下的实时视图）。"""
    row = await loadExportRow(session, exportId=exportId, owner=user.userId)
    if row is None:
        raise HTTPException(status_code=404, detail="分析件不存在")
    params = exportRowToParams(row)
    await ensureRunApplicationAuthorized(
        session, user=user, runId=params.get("run_id")
    )
    drilldown = await runChatDrilldown(
        session,
        user=user,
        objectCode=str(params.get("object_code") or ""),
        metricCode=params.get("metric_code"),
        filters=readFilterDefinition(params),
    )
    return {
        "export": exportRowToRead(row).model_dump(by_alias=True),
        "current": drilldown.model_dump(by_alias=True),
    }


@router.get("/exports/{exportId}/download")
async def downloadExport(
    exportId: int,
    token: str | None = Query(default=None, description="下载令牌（不可猜）"),
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> Response:
    """下载分析件 ⇒ **重新判权 + 按当前权限重新生成字节**。

    - 链接已失效（撤销）⇒ 410；
    - 令牌不匹配 ⇒ 404；
    - 当前无权 / 口径不可用 ⇒ 拒绝（**不发旧字节**）。
    """
    _requireEnabled()
    row = await loadExportRow(session, exportId=exportId, owner=user.userId)
    if row is None:
        raise HTTPException(status_code=404, detail="分析件不存在")
    params = exportRowToParams(row)
    if params.get("revoked"):
        raise HTTPException(status_code=410, detail="分析件链接已失效")
    if token is not None and token != params.get("token"):
        raise HTTPException(status_code=404, detail="分析件不存在")
    await ensureRunApplicationAuthorized(
        session, user=user, runId=params.get("run_id")
    )
    drilldown = await collectAuthorizedRows(
        session,
        user=user,
        objectCode=str(params.get("object_code") or ""),
        metricCode=params.get("metric_code"),
        filters=readFilterDefinition(params),
    )
    if drilldown.state != "READY":
        await auditChatAccess(
            session,
            exportId=exportId,
            actor=user.userId,
            event="DOWNLOAD",
            decision="DENIED",
            reason=drilldown.reason or drilldown.state,
        )
        raise _unavailableResponse(drilldown)
    snapshot = snapshotFrom(
        drilldown,
        metric=None,
        exportedRows=len(drilldown.rows),
        truncated=False,
        source=SOURCE_UNIFIED if drilldown.query_hash else SOURCE_LEGACY,
    )
    await auditChatAccess(
        session,
        exportId=exportId,
        actor=user.userId,
        event="DOWNLOAD",
        decision="ALLOWED",
        reason="按当前权限重建",
    )
    return _artifactResponse(
        exportFormat=str(params.get("format") or "excel"),
        title=row.title,
        question=str(params.get("question") or ""),
        drilldown=drilldown,
        snapshot=snapshot,
    )


@router.post("/exports/{exportId}/share", response_model=ChatExportShareRead)
async def shareExport(
    exportId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> ChatExportShareRead:
    """生成分享令牌（**重新判权**：当前无权 ⇒ 403，不发令牌）。"""
    _requireEnabled()
    row = await loadExportRow(session, exportId=exportId, owner=user.userId)
    if row is None:
        raise HTTPException(status_code=404, detail="分析件不存在")
    params = exportRowToParams(row)
    if params.get("revoked"):
        raise HTTPException(status_code=410, detail="分析件链接已失效")
    await ensureRunApplicationAuthorized(
        session, user=user, runId=params.get("run_id")
    )
    drilldown = await runChatDrilldown(
        session,
        user=user,
        objectCode=str(params.get("object_code") or ""),
        metricCode=params.get("metric_code"),
        filters=readFilterDefinition(params),
    )
    if drilldown.state != "READY":
        await auditChatAccess(
            session,
            exportId=exportId,
            actor=user.userId,
            event="SHARE",
            decision="DENIED",
            reason=drilldown.reason or drilldown.state,
        )
        raise _unavailableResponse(drilldown)
    shareToken = uuid.uuid4().hex
    params["share_token"] = shareToken
    await updateExportParams(session, row=row, params=params)
    await auditChatAccess(
        session,
        exportId=exportId,
        actor=user.userId,
        event="SHARE",
        decision="ALLOWED",
        reason="按当前权限发放分享令牌",
    )
    return ChatExportShareRead(
        export_id=exportId,
        share_path=f"/api/v1/chat-analysis/exports/share/{shareToken}",
    )


@router.post("/exports/{exportId}/copy", response_model=ChatExportRead)
async def copyExport(
    exportId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> ChatExportRead:
    """复制分析件（**复制点也判权**：当前无权 ⇒ 拒绝，不产生新件）。"""
    _requireEnabled()
    row = await loadExportRow(session, exportId=exportId, owner=user.userId)
    if row is None:
        raise HTTPException(status_code=404, detail="分析件不存在")
    params = exportRowToParams(row)
    await ensureRunApplicationAuthorized(
        session, user=user, runId=params.get("run_id")
    )
    drilldown = await collectAuthorizedRows(
        session,
        user=user,
        objectCode=str(params.get("object_code") or ""),
        metricCode=params.get("metric_code"),
        filters=readFilterDefinition(params),
    )
    if drilldown.state != "READY":
        await auditChatAccess(
            session,
            exportId=exportId,
            actor=user.userId,
            event="COPY",
            decision="DENIED",
            reason=drilldown.reason or drilldown.state,
        )
        raise _unavailableResponse(drilldown)
    snapshot = snapshotFrom(
        drilldown,
        metric=None,
        exportedRows=len(drilldown.rows),
        truncated=False,
        source=SOURCE_UNIFIED if drilldown.query_hash else SOURCE_LEGACY,
    )
    newRow = await createExportRow(
        session,
        owner=user.userId,
        title=row.title,
        question=str(params.get("question") or ""),
        objectCode=str(params.get("object_code") or ""),
        metricCode=params.get("metric_code"),
        filters=readFilterDefinition(params),
        exportFormat=str(params.get("format") or "excel"),
        snapshot=snapshot,
        reportText=None,
    )
    await auditChatAccess(
        session,
        exportId=int(newRow.id),
        actor=user.userId,
        event="COPY",
        decision="ALLOWED",
        reason=f"复制自 {exportId}",
    )
    return exportRowToRead(newRow)


@router.post("/exports/{exportId}/revoke", status_code=status.HTTP_204_NO_CONTENT)
async def revokeExport(
    exportId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> Response:
    """失效本包生成件链接（回退：下载 / 分享一律拒绝）。"""
    revoked = await markExportRevoked(
        session, exportId=exportId, owner=user.userId
    )
    if not revoked:
        raise HTTPException(status_code=404, detail="分析件不存在")
    await auditChatAccess(
        session,
        exportId=exportId,
        actor=user.userId,
        event="REVOKE",
        decision="ALLOWED",
        reason="回退：失效生成件链接",
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _artifactResponse(
    *,
    exportFormat: str,
    title: str,
    question: str,
    drilldown: ChatDrilldownRead,
    snapshot: ChatExportSnapshot,
) -> Response:
    """按当前权限重建的分析件字节（Excel / Markdown 报告）。"""
    if exportFormat == "report":
        text = buildReportMarkdown(
            title=title,
            question=question,
            rows=drilldown.rows,
            summary=drilldown.summary,
            snapshot=snapshot,
            excludedRows=drilldown.excluded_rows,
        )
        return Response(
            content=text.encode("utf-8"),
            media_type=REPORT_CONTENT_TYPE,
            headers={
                "Content-Disposition": 'attachment; filename="chat-analysis-report.md"',
                "Cache-Control": "no-store",
            },
        )
    content = buildExcelArtifact(
        rows=drilldown.rows,
        summary=drilldown.summary,
        snapshot=snapshot,
        excludedRows=drilldown.excluded_rows,
    )
    return Response(
        content=content,
        media_type=EXCEL_CONTENT_TYPE,
        headers={
            "Content-Disposition": 'attachment; filename="chat-analysis-detail.xlsx"',
            "Cache-Control": "no-store",
        },
    )
