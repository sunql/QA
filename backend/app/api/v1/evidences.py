"""evidences API — v3.1 M1'.

GET /api/v1/evidences                       # 列表 + 过滤
GET /api/v1/evidences/by-session/{sid}      # 必须先于 /{evidence_id} 注册
GET /api/v1/evidences/{evidence_id}          # 详情

仅只读；写入路径（B2 业务 SQL 自动落库）不在本路由范围。

R2 归属守卫（security H2）：任意认证用户此前可枚举他人 session 的 SQL 原文
+ result_hash。现收敛为——session 维度定点校验（_assertSessionOwnership，
归属事实源 = session_message.user_id，admin 放行，存量无标记行 fail-open
与 wiki.py wiki_qa / documents.py docQa 同语义）；无 session 过滤的列表在
service 层按 viewer 收敛（evidence_query_service.listEvidences）。
"""
from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.session_guard import assertSessionOwnership
from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.wiki_schemas import (
    EvidenceListOut,
    EvidenceQuery,
    EvidenceRead,
    EvidenceTargetRead,
)
from app.services.evidence_query_service import (
    getEvidenceById,
    listEvidences,
    listEvidencesBySession,
)
from app.services.history_visibility import filterVisibleEvidences
from app.services.messages_zh import MSG_EVIDENCE_SESSION_NOT_OWNED

router = APIRouter(prefix="/evidences", tags=["evidences"])


async def _evidencesSession() -> AsyncIterator[AsyncSession]:
    async for s in getDb():
        yield s


async def _assertSessionOwnership(
    session: AsyncSession, sessionId: str, user: CurrentUser
) -> None:
    """session 归属定点校验（R2 H2，P0-08 统一到 session_guard）。

    - admin 放行（getAdminOnlyActor 同判据："admin" in user.roles）
    - 历史无主 / 归属冲突 / 他人 → 403（detail 不回显归属者）
    - 全新会话（无任何记录）→ 放行（不存在即空结果）
    - actor 由服务端 getCurrentUser 派生，不读任何客户端自报字段
    """
    await assertSessionOwnership(
        session,
        sessionId,
        user,
        detail=MSG_EVIDENCE_SESSION_NOT_OWNED,
    )
    # P0-08 C05：证据（SQL 原文 / 结果哈希）派生自数据 ⇒ 撤权后不可再取。
    # 失权 ⇒ 403（TableAccessDenied）；权威库不可用 ⇒ 503（TableAclUnavailable）。
    from app.services.session_access_revalidation import revalidateSessionReadAccess

    await revalidateSessionReadAccess(
        session, sessionId=sessionId, userId=user.dbUserId
    )


# ⚠️ 路由顺序：by-session 必须先于 /{evidence_id}（wiki search endpoint 教训）


@router.get(
    "/by-session/{sid}",
    response_model=EvidenceListOut,
    summary="按 chat session 列出证据",
)
async def listBySession(
    _user: CurrentUser = Depends(getCurrentUser),
    sid: str = Path(..., min_length=1, max_length=64),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(_evidencesSession),
) -> EvidenceListOut:
    await _assertSessionOwnership(session, sid, _user)
    items, total = await listEvidencesBySession(session, sid, limit, offset)
    # P0-09 T02：部分撤权时逐条复核 SQL 证据（asset 模式）；total 扣掉本页
    # 被隐藏的条数（跨页总量可能略高估 —— 会话级证据量级很小）。
    visible = await filterVisibleEvidences(session, list(items), user=_user)
    return EvidenceListOut(
        items=[EvidenceRead.model_validate(e) for e in visible],
        total=max(0, int(total) - (len(items) - len(visible))),
    )


@router.get(
    "",
    response_model=EvidenceListOut,
    summary="列出 evidence（按 session_id / claim_id / source_type 过滤）",
)
async def listEvidence(
    _user: CurrentUser = Depends(getCurrentUser),
    q: EvidenceQuery = Depends(),
    session: AsyncSession = Depends(_evidencesSession),
) -> EvidenceListOut:
    if q.session_id is not None:
        await _assertSessionOwnership(session, q.session_id, _user)
    items, total = await listEvidences(
        session,
        q,
        viewerUserId=_user.userId,
        viewerIsAdmin="admin" in (_user.roles or []),
    )
    # P0-09 T02：同 by-session（批量枚举面同样不得回显失权证据）。
    visible = await filterVisibleEvidences(session, list(items), user=_user)
    return EvidenceListOut(
        items=[EvidenceRead.model_validate(e) for e in visible],
        total=max(0, int(total) - (len(items) - len(visible))),
    )


@router.get(
    "/{evidence_id}",
    response_model=EvidenceRead,
    summary="查 evidence 详情",
)
async def getEvidence(
    _user: CurrentUser = Depends(getCurrentUser),
    evidence_id: int = Path(..., ge=1),
    session: AsyncSession = Depends(_evidencesSession),
) -> EvidenceRead:
    e = await getEvidenceById(session, evidence_id)
    if e is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    if e.session_id is not None:
        await _assertSessionOwnership(session, e.session_id, _user)
        # P0-09 T02：详情面与列表面同口径 —— 失权证据按「不存在」处理
        # （404 不回显存在性；会话级复核只挡「全部撤权」）。
        if not await filterVisibleEvidences(session, [e], user=_user):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return EvidenceRead.model_validate(e)


@router.get(
    "/{evidence_id}/target",
    response_model=EvidenceTargetRead,
    summary="证据回查目标（按证据绑定的版本解析；供预览/导出回原件）",
)
async def getEvidenceTarget(
    _user: CurrentUser = Depends(getCurrentUser),
    evidence_id: int = Path(..., ge=1),
    session: AsyncSession = Depends(_evidencesSession),
) -> EvidenceTargetRead:
    """**按证据绑定的版本**解析回查目标（A03.03）。

    语义：

    - 只服务**文档型证据**（``source_type="DOCUMENT"``）—— SQL / 指标证据
      没有「原件文件」；
    - **无权 ⇒ 403**（文档密级闸，与 ``/documents/{key}/source`` 同口径）；
    - **未知版本 ⇒ 404**（版本行已清理 / 不属于该文档 ⇒ 不可追溯；
      与「不存在」同样处置，不泄露存在性）；
    - **没有版本维度 ⇒ 200 + ``status="no_version"``**：如实说「版本未知」，
      **不返回当前版本**（调用方不得用最新版顶替旧引用）。
    """
    from sqlalchemy import select

    from app.domain.document_pipeline_models import DocumentVersion
    from app.services.document_evidence_service import (
        SOURCE_TYPE_DOCUMENT,
        TARGET_REASON_NO_ASSET,
        TARGET_REASON_NO_VERSION_DIMENSION,
        TARGET_REASON_NOT_DOCUMENT_EVIDENCE,
        TARGET_REASON_ORIGINAL_POINTER_MISSING,
        TARGET_REASON_RESOLVED,
        TARGET_REASON_VERSION_ROW_MISSING,
        resolveEvidenceTarget,
    )
    from app.services.document_service import DocumentService

    e = await getEvidenceById(session, evidence_id)
    if e is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    if e.session_id is not None:
        await _assertSessionOwnership(session, e.session_id, _user)
        if not await filterVisibleEvidences(session, [e], user=_user):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    if e.source_type != SOURCE_TYPE_DOCUMENT:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "该证据不是文档型证据，无原件回查目标"
                f"（reason={TARGET_REASON_NOT_DOCUMENT_EVIDENCE}）"
            ),
        )

    target = await resolveEvidenceTarget(session, e)
    if not target.assetId:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"证据未绑定资产，无法回查原件（reason={TARGET_REASON_NO_ASSET}）",
        )

    # 密级闸先行（与源件端点同口径）：无权 ⇒ 403。
    catalog = await DocumentService().getDocumentByCode(
        session, target.assetId, user=_user
    )
    if target.versionId is None:
        return EvidenceTargetRead(
            evidence_id=evidence_id,
            source_type=e.source_type,
            status="no_version",
            reason=TARGET_REASON_NO_VERSION_DIMENSION,
            asset_id=target.assetId,
            document_key=target.assetId,
            segment_id=target.segmentId,
            original_pointer=target.originalPointer,
            locator=target.locator,
            content_hash=target.contentHash,
        )
    version = (
        await session.execute(
            select(DocumentVersion).where(
                DocumentVersion.id == target.versionId,
                DocumentVersion.catalog_id == catalog.id,
            )
        )
    ).scalar_one_or_none()
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "证据绑定的版本不存在或已清理，无法回查原件"
                f"（reason={TARGET_REASON_VERSION_ROW_MISSING}）"
            ),
        )
    if not target.originalPointer:
        # 版本行在，但**原件指针**缺失（证据落库时没存 / 旧行没回填）
        # ⇒ 明确说「原件指针缺失」，不猜指针。
        return EvidenceTargetRead(
            evidence_id=evidence_id,
            source_type=e.source_type,
            status="unknown_version",
            reason=TARGET_REASON_ORIGINAL_POINTER_MISSING,
            asset_id=target.assetId,
            document_key=target.assetId,
            version_id=target.versionId,
            segment_id=target.segmentId,
            locator=target.locator,
            content_hash=target.contentHash,
        )
    return EvidenceTargetRead(
        evidence_id=evidence_id,
        source_type=e.source_type,
        status="resolved",
        reason=TARGET_REASON_RESOLVED,
        asset_id=target.assetId,
        document_key=target.assetId,
        version_id=target.versionId,
        segment_id=target.segmentId,
        original_pointer=target.originalPointer,
        locator=target.locator,
        content_hash=target.contentHash,
    )
