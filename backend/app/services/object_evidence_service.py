"""ONT-04 T06 · 工作台证据定位（复用 A03 claim map / locator）。

口径：
- **按来源版本定位**：证据的 ``asset_id`` / ``version_id`` / ``locator`` 全部
  来自证据行自身（A03 ``resolveEvidenceTarget``）⇒ 换版后仍指旧版；
- **取原件 / 缩略图 / 副本前重验权限**：每次调用都重查文档密级 + AI 上下文
  开关 + 版本归属；失权 / 定位失效时**丢弃定位符与路径**（不跳新版同坐标）；
- **对象关联与会话证据分开**：带 ``session_id`` 的证据先过会话归属与数据权限
  复核（C10：对象有权也不得读他人会话证据）；无会话走对象授权路径；
- **不暴露直接存储地址 / 凭据 / 敏感正文**：不返回 ``original_pointer``，
  只给站内相对回查路径（仍逐次鉴权）。
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.document_pipeline_models import DocumentVersion
from app.domain.exceptions import NotFoundError, PermissionDeniedError
from app.domain.models import BusinessObject, DocumentCatalog
from app.domain.wiki_models import Evidence, KnowledgeClaim
from app.schemas.object_knowledge import (
    EVIDENCE_NO_VERSION,
    EVIDENCE_RESOLVED,
    EVIDENCE_UNKNOWN_VERSION,
    EvidenceLocatorRead,
    WorkbenchEvidenceRead,
)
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
from app.services.messages_zh import MSG_BUSINESS_OBJECT_NOT_FOUND

_SAFE_LOCATOR_KEYS = (
    "kind",
    "page",
    "bbox",
    "coordSystem",
    "sectionName",
    "paragraphNo",
    "sheet",
    "cellRange",
    "rowStart",
    "rowEnd",
    "colStart",
    "colEnd",
    "imageSha256",
    "imageOrdinal",
    "blockIds",
)
_SAFE_GRAPHIC_KEYS = ("kind", "sheet", "cellRange", "mediaSha256")
_SAFE_ANCHOR_KEYS = ("objectId", "anchorType", "pageCoords", "cellRange")


def _safeAnchor(anchor: Any) -> dict[str, Any]:
    if not isinstance(anchor, dict):
        return {}
    return {key: anchor[key] for key in _SAFE_ANCHOR_KEYS if key in anchor}


def _safeGraphics(graphics: Any) -> list[dict[str, Any]]:
    if not isinstance(graphics, list):
        return []
    result: list[dict[str, Any]] = []
    for item in graphics:
        if not isinstance(item, dict):
            continue
        cleaned = {key: item[key] for key in _SAFE_GRAPHIC_KEYS if key in item}
        if "anchor" in item:
            cleaned["anchor"] = _safeAnchor(item["anchor"])
        result.append(cleaned)
    return result


def sanitizeEvidenceLocator(locator: dict[str, Any] | None) -> EvidenceLocatorRead | None:
    """定位符白名单化（丢弃任何非白名单字段 / 地址类字段）。"""
    if not isinstance(locator, dict):
        return None
    raw = {key: locator[key] for key in _SAFE_LOCATOR_KEYS if key in locator}
    return EvidenceLocatorRead(
        kind=raw.get("kind"),
        page=raw.get("page"),
        bbox=raw.get("bbox"),
        coord_system=raw.get("coordSystem"),
        section_name=raw.get("sectionName"),
        paragraph_no=raw.get("paragraphNo"),
        sheet=raw.get("sheet"),
        cell_range=raw.get("cellRange"),
        row_start=raw.get("rowStart"),
        row_end=raw.get("rowEnd"),
        col_start=raw.get("colStart"),
        col_end=raw.get("colEnd"),
        image_sha256=raw.get("imageSha256"),
        image_ordinal=raw.get("imageOrdinal"),
        block_ids=list(raw.get("blockIds") or []),
        graphics=_safeGraphics(locator.get("graphics")),
    )


async def _assertEvidenceAccess(
    session: AsyncSession, evidence: Evidence, user: CurrentUser
) -> None:
    """会话证据：归属 + 数据权限复核；对象证据：不伪造会话。"""
    if evidence.session_id is not None:
        from app.api.v1.session_guard import assertSessionOwnership
        from app.services.messages_zh import MSG_EVIDENCE_SESSION_NOT_OWNED
        from app.services.session_access_revalidation import (
            revalidateSessionReadAccess,
        )

        await assertSessionOwnership(
            session,
            evidence.session_id,
            user,
            detail=MSG_EVIDENCE_SESSION_NOT_OWNED,
        )
        await revalidateSessionReadAccess(
            session, sessionId=evidence.session_id, userId=user.dbUserId
        )
        return
    # 对象授权证据：若挂了 claim，必须仍存在（不悬空）；不借用聊天会话。
    if evidence.claim_id is not None:
        claim = await session.get(KnowledgeClaim, evidence.claim_id)
        if claim is None:
            raise NotFoundError("证据关联的结论不存在（悬空引用）")


async def buildWorkbenchEvidence(
    session: AsyncSession,
    code: str,
    evidenceId: int,
    *,
    user: CurrentUser,
) -> WorkbenchEvidenceRead:
    """工作台证据回查（每取一次都重验权限与版本归属）。"""
    from app.services.document_service import DocumentService

    obj = await session.get(BusinessObject, code)
    if obj is None:
        raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
    evidence = await session.get(Evidence, evidenceId)
    if evidence is None:
        raise NotFoundError(f"证据不存在：id={evidenceId}")
    await _assertEvidenceAccess(session, evidence, user)

    if evidence.source_type != SOURCE_TYPE_DOCUMENT:
        raise NotFoundError(
            "该证据不是文档型证据，无原件回查目标"
            f"（reason={TARGET_REASON_NOT_DOCUMENT_EVIDENCE}）"
        )
    target = await resolveEvidenceTarget(session, evidence)
    if not target.assetId:
        raise NotFoundError(
            f"证据未绑定资产，无法回查原件（reason={TARGET_REASON_NO_ASSET}）"
        )

    # 密级闸（与 /documents/{key}/source 同口径）+ AI 上下文撤权复核。
    try:
        catalog = await DocumentService().getDocumentByCode(
            session, target.assetId, user=user
        )
    except NotFoundError:
        raise NotFoundError("证据绑定的文档不存在或已删除") from None
    if getattr(catalog, "ai_context_enabled", True) is not True:
        raise PermissionDeniedError(
            "该制度文档已撤权，证据不可读",
            details={"code": "EVIDENCE_DOCUMENT_REVOKED"},
        )

    if target.versionId is None:
        return WorkbenchEvidenceRead(
            evidence_id=int(evidence.id),
            object_code=obj.code,
            source_type=evidence.source_type,
            status=EVIDENCE_NO_VERSION,
            reason=TARGET_REASON_NO_VERSION_DIMENSION,
            document_key=target.assetId,
            segment_id=target.segmentId,
            locator=None,
            content_hash=None,
            source_path=None,
            preview_path=None,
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
        raise NotFoundError(
            "证据绑定的版本不存在或已清理，无法回查原件"
            f"（reason={TARGET_REASON_VERSION_ROW_MISSING}）"
        )
    locator = sanitizeEvidenceLocator(target.locator)
    if not target.originalPointer:
        return WorkbenchEvidenceRead(
            evidence_id=int(evidence.id),
            object_code=obj.code,
            source_type=evidence.source_type,
            status=EVIDENCE_UNKNOWN_VERSION,
            reason=TARGET_REASON_ORIGINAL_POINTER_MISSING,
            document_key=target.assetId,
            version_id=int(target.versionId),
            segment_id=target.segmentId,
            locator=locator,
            content_hash=target.contentHash,
            source_path=None,
            preview_path=None,
        )
    keyPath = quote(str(target.assetId), safe="")
    return WorkbenchEvidenceRead(
        evidence_id=int(evidence.id),
        object_code=obj.code,
        source_type=evidence.source_type,
        status=EVIDENCE_RESOLVED,
        reason=TARGET_REASON_RESOLVED,
        document_key=target.assetId,
        version_id=int(target.versionId),
        segment_id=target.segmentId,
        locator=locator,
        content_hash=target.contentHash,
        source_path=f"/api/v1/documents/{keyPath}/source?versionId={int(target.versionId)}",
        preview_path=(
            f"/api/v1/documents/{keyPath}/preview?versionId={int(target.versionId)}&html=1"
        ),
    )
