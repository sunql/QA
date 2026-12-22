"""文档目录 API 路由（Phase 5.1+5.2）。

挂在 /api/v1/documents：
  GET    /api/v1/documents                          列表（过滤：type / security_level / status）
  GET    /api/v1/documents/{id}                    详情
  POST   /api/v1/documents                         创建（201）
  PUT    /api/v1/documents/{id}                   更新
  DELETE /api/v1/documents/{id}                    删除（204）

挂在 /api/v1/documents/relations：
  GET    /api/v1/documents/relations               关联列表
  GET    /api/v1/documents/relations/{id}         关联详情
  POST   /api/v1/documents/relations               创建关联（201）
  DELETE /api/v1/documents/relations/{id}          删除关联（204）

处理任务端点（``{id}/processing`` / ``{id}/jobs``）在
``app/api/v1/document_jobs.py``（同 prefix / 同 tags / 同依赖）。

幂等指纹变更（批 2b-ii）：``upload-async`` 的请求指纹纳入 ``parseProfile``。
部署前生成的旧 intent 指纹不再匹配 ⇒ 跨部署重试会 409。**按裁决接受**：
幂等键是逐次请求的、兼容窗口只有一个部署期，为旧公式加回退比对会让复杂度
翻倍而当前没有需要复用的历史 intent。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator
from datetime import UTC
from pathlib import Path
from typing import Any, Literal

from fastapi import (
    APIRouter,
    Depends,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import getCurrentUser, getDb, requireAdmin
from app.domain.enums import DocumentStatus
from app.domain.exceptions import DomainError
from app.domain.schemas import (
    DOCUMENT_ID_RE,
    BusinessObjectCodeType,
    DocEntityRelationCreate,
    DocEntityRelationRead,
    DocEntityRelationUpdate,
    DocQaRequest,
    DocumentCreate,
    DocumentGraphRebuildRead,
    DocumentImageListRead,
    DocumentImageObjectRead,
    DocumentPreviewAnchorRead,
    DocumentRead,
    DocumentUpdate,
)
from app.infrastructure.rate_limit import limiter, rateLimitValue
from app.services.dictionary_service import ensureDocumentTypeInDictionary
from app.services.document_receive import MAX_UPLOAD_BYTES, receiveUploadedSource
from app.services.document_service import DocumentService
from app.services.messages_zh import (
    MSG_DOCUMENT_SOURCE_NOT_FOUND,
    MSG_DOCUMENT_SOURCE_STORE_FAILED,
    MSG_DOCUMENT_SOURCE_UNAVAILABLE,
    MSG_DOCUMENT_SOURCE_VERSION_NOT_FOUND,
)

logger = logging.getLogger(__name__)


router = APIRouter()


def getDocumentService() -> DocumentService:
    return DocumentService()


# ---------------------------------------------------------------------------
# Document Catalog
# ---------------------------------------------------------------------------


@router.get("", response_model=list[DocumentRead])
async def listDocuments(
    document_type: str | None = Query(default=None, alias="documentType"),
    security_level: str | None = Query(default=None, alias="securityLevel"),
    doc_status: DocumentStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> list[DocumentRead]:
    docs = await service.listDocuments(
        session,
        user=_user,
        document_type=document_type,
        security_level=security_level,
        status=doc_status,
        limit=limit,
        offset=offset,
    )
    return [DocumentRead.model_validate(d) for d in docs]


@router.get("/{documentId:int}", response_model=DocumentRead)
async def getDocument(
    documentId: int,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocumentRead:
    doc = await service.getDocument(session, documentId, user=_user)
    return DocumentRead.model_validate(doc)


async def _officePdf(
    catalog: Any, content: bytes, filename: str
) -> bytes | None:
    """Office → PDF（带内容寻址缓存）；不可用 ⇒ None（调用方退回 HTML）。"""
    from app.services import document_office_pdf as officePdf
    from app.services.document_preview_cache import (
        readCachedPreview,
        writeCachedPreview,
    )

    if not officePdf.officePdfEnabled():
        return None
    contentHash = catalog.content_hash or ""
    if contentHash:
        cached = readCachedPreview(contentHash, officePdf.CONVERTER_VERSION)
        if cached is not None:
            return cached
    pdf = await officePdf.convertToPdfAsync(content, filename)
    if pdf is not None and contentHash:
        writeCachedPreview(contentHash, officePdf.CONVERTER_VERSION, pdf)
    return pdf


async def _resolveDocument(
    session: AsyncSession,
    documentKey: str,
    service: DocumentService,
    user: Any,
) -> Any:
    """``documentKey`` ⇒ catalog 行。

    支持两种写法：**自增 id**（列表主键）与**业务编号**（DOC-xxx）。
    采购知识检索的证据里存的是业务编号（可读、可引用）⇒ 回溯原件时用它更方便。
    """
    if documentKey.isdigit():
        return await service.getDocument(session, int(documentKey), user=user)
    return await service.getDocumentByCode(session, documentKey, user=user)


async def _loadSourceByVersion(
    session: AsyncSession,
    catalog: Any,
    versionId: int | None,
) -> Any:
    """按 ``versionId`` 取源件；``versionId`` 为空 ⇒ 现状行为（当前版）。

    版本解析**强制带 catalog 归属约束**（``id`` + ``catalog_id``）：拿别的
    文档的 versionId 来读本端点 ⇒ 查不到 ⇒ 404（不区分「不存在」与
    「属于他人」⇒ 不泄露他人版本的存在性）。

    返回 ``None`` ⇒ 没有可阅览的源件（版本不属于本文档 / 版本行缺
    source_key / 对象已被删）⇒ 404。
    """
    from app.services.document_source_service import (
        loadSourceFile,
        loadVersionSourceFile,
        resolveVersionForCatalog,
    )

    if versionId is None:
        return await loadSourceFile(session, catalog)
    version = await resolveVersionForCatalog(session, catalog.id, versionId)
    if version is None:
        return None
    return await loadVersionSourceFile(catalog, version)


@router.get(
    "/{documentKey}/source",
    summary="文档源文件（原文阅览 / 下载；documentKey 可为自增 id 或业务编号 DOC-xxx）",
    response_class=Response,
)
async def downloadDocumentSource(
    documentKey: str,
    request: Request,
    disposition: str = Query(default="inline", pattern="^(inline|attachment)$"),
    versionId: int | None = Query(default=None, alias="versionId"),
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> Response:
    """返回文档**原件字节**。

    ACL 先行：``service.getDocument`` 已做密级闸（无权限 ⇒ 403）；
    **不许**在这里自己查库绕过——原文是整份文件，比检索片段敏感得多。

    错误语义（三档，处置动作不同）：
    - 403：无密级权限
    - 404：文档不存在，或该文档没有源文件（storage_url 空 / 对象已被删）
    - 503：对象存储不可用（基础设施故障，**不是**「文件没了」）

    **按当时版本取**（历史引用锁定版本 + 位置）：可选 ``versionId``
    （``document_version.id``）——不传 = 现状行为（当前版）；传了 = 取
    **该版本**自己的原件。详见 :func:`_loadSourceByVersion`。
    """
    from app.infrastructure.object_storage import ObjectStorageError

    catalog = await _resolveDocument(session, documentKey, service, _user)
    try:
        source = await _loadSourceByVersion(session, catalog, versionId)
    except ObjectStorageError as exc:
        logger.exception(
            "文档源文件读取失败: document_key=%s version_id=%s",
            documentKey,
            versionId,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=MSG_DOCUMENT_SOURCE_UNAVAILABLE,
        ) from exc
    if source is None:
        detail = (
            MSG_DOCUMENT_SOURCE_VERSION_NOT_FOUND.format(id=documentKey)
            if versionId is not None
            else MSG_DOCUMENT_SOURCE_NOT_FOUND.format(id=documentKey)
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
        )

    return _sourceFileResponse(source, disposition)


def _sourceFileResponse(source: Any, disposition: str) -> Response:
    """源文件 ⇒ HTTP 响应（inline / attachment + 安全响应头）。"""
    from app.services.document_source_service import contentDisposition

    inline = disposition == "inline" and source.inline
    return Response(
        content=source.content,
        media_type=source.contentType,
        headers={
            "Content-Disposition": contentDisposition(
                source.filename, inline=inline
            ),
            "Content-Length": str(source.size),
            # 文档不是用户自己的站外资源 ⇒ 禁止被当成可执行内容
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.get(
    "/{documentKey}/preview",
    summary="文档通用预览（统一 HTML；documentKey 可为自增 id 或业务编号 DOC-xxx）",
    response_class=Response,
)
async def previewDocument(
    documentKey: str,
    versionId: int | None = Query(default=None, alias="versionId"),
    htmlOnly: bool = Query(default=False, alias="html"),
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> Response:
    """把文档渲染成**一段自包含 HTML**（前端 iframe 直接打开）。

    分派规则见 ``services/document_preview_renderer``：TEXT / MARKDOWN /
    HTML / OFFICE 服务端渲染；**PDF 与图片走原件直出**（浏览器原生查看器，
    保真 100%、零服务端成本）—— 故这两种返回 302 指到 ``/source``。

    ``versionId``：缺省 = 当前版；显式 = 取该版本原件（归属强制，跨文档 404）。
    ``html=1``：强制 OFFICE 跳过 LibreOffice→PDF 分支，直接服务端 HTML
    （页内高亮需要 HTML 内的 ``blk-*`` 锚点，PDF 没有）。

    安全：ACL 先行（复用 getDocument 的密级闸）；用户 HTML 经消毒 +
    iframe sandbox；响应带 CSP + nosniff。
    """
    from app.infrastructure.object_storage import ObjectStorageError
    from app.services.document_preview_kinds import (
        KIND_IMAGE,
        KIND_OFFICE,
        KIND_PDF,
    )
    from app.services.document_preview_renderer import renderPreview
    from app.services.document_source_service import contentDisposition

    catalog = await _resolveDocument(session, documentKey, service, _user)
    try:
        source = await _loadSourceByVersion(session, catalog, versionId)
    except ObjectStorageError as exc:
        logger.exception("文档预览读取失败: document_key=%s version_id=%s", documentKey, versionId)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=MSG_DOCUMENT_SOURCE_UNAVAILABLE,
        ) from exc
    if source is None:
        detail = (
            MSG_DOCUMENT_SOURCE_VERSION_NOT_FOUND.format(id=documentKey)
            if versionId is not None
            else MSG_DOCUMENT_SOURCE_NOT_FOUND.format(id=documentKey)
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
        )

    if source.previewKind in (KIND_PDF, KIND_IMAGE):
        # 原件直出：浏览器原生 PDF 查看器 / 图片查看器（保真最好）
        target = f"/api/v1/documents/{documentKey}/source"
        if versionId is not None:
            target += f"?versionId={versionId}"
        return RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)

    if source.previewKind == KIND_OFFICE and not htmlOnly:
        # Office 先尝试**转 PDF**（保真：列宽/合并/配色/条件格式都不丢）；
        # 转换不可用（未装 LibreOffice / 超时 / 坏文件）⇒ 退回 HTML 渲染。
        pdf = await _officePdf(catalog, source.content, source.filename)
        if pdf is not None:
            return Response(
                content=pdf,
                media_type="application/pdf",
                headers={
                    "Content-Disposition": contentDisposition(
                        f"{Path(source.filename).stem}.pdf", inline=True
                    ),
                    # PDF 由我们生成 ⇒ 允许浏览器内置查看器渲染；禁脚本
                    "Content-Security-Policy": "sandbox allow-popups; default-src 'none'; object-src 'none'",
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "private, no-store",
                },
            )

    rendered = renderPreview(
        source.content,
        previewKind=source.previewKind,
        filename=source.filename,
    )
    return Response(
        content=rendered.html,
        media_type="text/html; charset=utf-8",
        headers={
            # 用户内容渲染成的页面：**禁脚本、禁外部资源**（预览页不需要联网）
            "Content-Security-Policy": (
                "default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
                "frame-src 'self' data:; sandbox allow-popups"
            ),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


_MAX_ANCHOR_TEXT_EXCERPT = 80
_MAX_ANCHOR_BLOCK_IDS = 50


def _anchorRead(block: Any, anchorId: str) -> DocumentPreviewAnchorRead:
    locator = block.locator or {}
    text = block.text or ""
    excerpt = text[:_MAX_ANCHOR_TEXT_EXCERPT] + ("…" if len(text) > _MAX_ANCHOR_TEXT_EXCERPT else "")
    # V1.4 A03.02：块级定位符（Excel 页签 + 单元格范围 / 文本页章节段）。
    # **加性字段**：取不到就是空 dict（不猜、不回落）。
    try:
        from app.services.document_evidence_service import buildBlockLocator

        blockLocator = buildBlockLocator(block)
    except Exception:  # noqa: BLE001 - 定位符是加性信息，失败不阻断锚点返回
        blockLocator = {}
    return DocumentPreviewAnchorRead(
        block_id=block.block_id,
        anchor_id=anchorId,
        page=locator.get("page"),
        section_name=locator.get("sectionName"),
        paragraph_no=locator.get("paragraphNo") if locator.get("paragraphNo") is not None else block.block_no,
        text_excerpt=excerpt,
        locator=blockLocator or None,
    )


@router.get(
    "/{documentKey}/preview/anchor",
    response_model=list[DocumentPreviewAnchorRead],
    summary="引用锚点：blockId → 渲染 HTML 的 blk-*（PDF/图片/HTML 返回空数组）",
)
async def getPreviewAnchors(
    documentKey: str,
    versionId: int | None = Query(default=None, alias="versionId"),
    blockIds: str = Query(default="", alias="blockIds", max_length=2000),
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> list[DocumentPreviewAnchorRead]:
    """ACL 与 ``/source`` 同口径；未知 blockIds 直接忽略（不泄露他人块存在性）。

    只对服务端渲染**并带 ``blk-*`` 锚点**的类别返回锚点：TEXT / MARKDOWN /
    OFFICE 有锚点；PDF / IMAGE 走原件直出、HTML 是消毒后原样嵌入（渲染器都
    不加 ``blk-*``）⇒ 一律空数组，前端据此降级为「打开原件 + 页号提示」。

    ⚠️ 与 ``/preview`` 的 200/404 差异：无发布版本时 ``/preview`` 仍可读
    ``catalog.storage_url`` 的当前版（200），而本端点按版本定位
    （``_resolveImageVersion``）⇒ 无发布版本直接 404 —— 两者语义不同，
    不是 bug。
    """
    from sqlalchemy import select

    from app.domain.document_pipeline_models import (
        PARSE_STATUS_READY,
        DocumentBlock,
        DocumentParseRun,
    )
    from app.services.document_preview_kinds import (
        KIND_HTML,
        KIND_IMAGE,
        KIND_PDF,
        kindFor,
    )
    from app.services.document_preview_renderer import anchorIdForBlock
    from app.services.document_source_service import filenameFromSourceKey

    catalog = await _resolveDocument(session, documentKey, service, _user)
    version = await _resolveImageVersion(session, catalog, versionId)
    filename = filenameFromSourceKey(version.source_key, catalog.document_name)
    kind = kindFor(version.mime_type or catalog.mime_type, filename)
    if kind in (KIND_PDF, KIND_IMAGE, KIND_HTML):
        return []

    wanted = [blockId for blockId in blockIds.split(",") if blockId]
    if not wanted:
        return []
    if len(wanted) > _MAX_ANCHOR_BLOCK_IDS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"blockIds 最多 {_MAX_ANCHOR_BLOCK_IDS} 个",
        )

    run = (
        await session.execute(
            select(DocumentParseRun)
            .where(
                DocumentParseRun.version_id == version.id,
                DocumentParseRun.quality_status == PARSE_STATUS_READY,
            )
            .order_by(DocumentParseRun.run_no.desc())
            .limit(1)
        )
    ).scalars().first()
    if run is None:
        return []

    rows = (
        await session.execute(
            select(DocumentBlock)
            .where(
                DocumentBlock.parse_run_id == run.id,
                DocumentBlock.block_id.in_(wanted),
            )
            .order_by(DocumentBlock.block_no.asc())
        )
    ).scalars().all()
    return [_anchorRead(block, anchorIdForBlock(block.block_no)) for block in rows]


@router.post(
    "/{catalogId:int}/graph/rebuild",
    response_model=DocumentGraphRebuildRead,
    summary="REGRAPH：按当前发布版本 ACCEPTED 条款候选重建图谱证据（admin）",
)
async def rebuildDocumentGraph(
    catalogId: int,
    admin=Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocumentGraphRebuildRead:
    """幂等管理动作：Contract 锚点 + Fact + EVIDENCED_BY 证据边。

    - **admin-only**（``requireAdmin`` ⇒ 403）；
    - ACL 同 ``/source``（``_resolveDocument`` 密级闸 ⇒ 403 / 404）；
    - 只重建该文档当前发布版本的 ACCEPTED 候选，不动其它文档/本体图/业务实体图；
    - Neo4j 不可达 ⇒ 503，且**不写任何图**（预检在任何写之前）；
    - 单条失败由服务层跳过并计入 ``skipped``，其余继续。
    """
    from app.infrastructure import neo4j_client as neo4j
    from app.services.contract_regraph_service import rebuildDocumentFacts

    catalog = await _resolveDocument(session, str(catalogId), service, admin)
    if not await asyncio.to_thread(neo4j.isNeo4jAvailable):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="图谱服务不可用，未执行重建",
        )
    result = await rebuildDocumentFacts(session, catalog)
    return DocumentGraphRebuildRead(
        rebuilt_facts=result.rebuilt_facts,
        rebuilt_edges=result.rebuilt_edges,
        skipped=result.skipped,
    )


@router.get(
    "/{documentKey}/images",
    response_model=DocumentImageListRead,
    summary="文档图片对象（引用卡片「含图」；documentKey 可为自增 id 或业务编号 DOC-xxx）",
)
async def listDocumentImages(
    documentKey: str,
    versionId: int | None = Query(default=None, alias="versionId"),
    parseRunId: int | None = Query(default=None, alias="parseRunId"),
    blockIds: str | None = Query(default=None, alias="blockIds"),
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocumentImageListRead:
    """按版本（+ 可选块链）取图片对象。

    ACL 与 ``/source`` 完全同口径（``_resolveDocument`` 已做密级闸）：
    图片原图可能含未脱敏信息，**不允许**绕开目录权限直查本表。

    - ``versionId`` 缺省 ⇒ 目录当前发布版本（无发布版本 ⇒ 404）；
    - ``versionId`` 显式给出 ⇒ 强制 ``catalog_id`` 归属（跨文档 ⇒ 404）；
    - ``parseRunId`` 缺省 ⇒ 该版本**最新** parse_run（重解析后旧行不串入）；
      显式给出 ⇒ 只看指定 run（历史引用/排障用）；
    - ``blockIds`` 逗号分隔，只返回块链命中的行（未命中 ⇒ 空数组）；
      缺省 ⇒ 该版本（最新 run）全部图片对象。
    """
    from sqlalchemy import func, select

    from app.domain.document_image_models import DocumentImageObject

    catalog = await _resolveDocument(session, documentKey, service, _user)
    version = await _resolveImageVersion(session, catalog, versionId)
    stmt = select(DocumentImageObject).where(
        DocumentImageObject.version_id == version.id
    )
    if parseRunId is not None:
        stmt = stmt.where(DocumentImageObject.parse_run_id == parseRunId)
    else:
        # 同一版本可被重解析多次：默认只取最新 run 的行，避免旧图残留。
        latestRunId = (
            select(func.max(DocumentImageObject.parse_run_id))
            .where(DocumentImageObject.version_id == version.id)
            .scalar_subquery()
        )
        stmt = stmt.where(DocumentImageObject.parse_run_id == latestRunId)
    if blockIds is not None:
        # 显式传空串（blockIds=）⇒ 明确要求过滤 ⇒ 空数组；缺省才返回全部
        wanted = [block for block in blockIds.split(",") if block]
        if not wanted:
            return DocumentImageListRead(images=[])
        stmt = stmt.where(DocumentImageObject.block_id.in_(wanted))
    rows = (
        (await session.execute(stmt.order_by(DocumentImageObject.id)))
        .scalars()
        .all()
    )
    return DocumentImageListRead(
        images=[_imageObjectRead(row, documentKey) for row in rows]
    )


def _imageObjectRead(row: Any, documentKey: str) -> DocumentImageObjectRead:
    """图片对象行 ⇒ DTO（``media_url`` 仅在字节指针非空时给出）。"""
    return DocumentImageObjectRead(
        id=row.id,
        page_number=row.page_number,
        source_kind=row.source_kind,
        bbox=row.bbox,
        ocr_text=row.ocr_text,
        media_url=(
            f"/api/v1/documents/{documentKey}/images/{row.id}/file"
            if row.media_key
            else None
        ),
    )


async def _resolveImageVersion(
    session: AsyncSession, catalog: Any, versionId: int | None
) -> Any:
    """图片对象所属版本：缺省 ⇒ 目录发布指针；显式 ⇒ 强制 catalog 归属。

    与 ``_loadSourceByVersion`` 同口径：``versionId`` 即使存在，只要不属于
    ``catalog`` 就当作不存在（404）——不泄露他人版本行。
    """
    from sqlalchemy import select

    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.exceptions import NotFoundError

    if versionId is None:
        if catalog.published_version_id is None:
            raise NotFoundError(f"文档 {catalog.document_id} 没有发布版本")
        version = await session.get(DocumentVersion, catalog.published_version_id)
    else:
        version = (
            (
                await session.execute(
                    select(DocumentVersion).where(
                        DocumentVersion.id == versionId,
                        DocumentVersion.catalog_id == catalog.id,
                    )
                )
            )
            .scalars()
            .first()
        )
    if version is None:
        raise NotFoundError(f"版本 {versionId} 不属于该文档或不存在")
    return version


@router.get(
    "/{documentKey}/images/{imageId}/file",
    summary="图片对象原图（Bearer 保护；前端 fetch→blob 打开）",
    response_class=Response,
)
async def downloadDocumentImage(
    documentKey: str,
    imageId: int,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> Response:
    """返回图片对象原图字节。

    ACL 先行（同 ``/source``），并**双重校验**图片行属于本文档的版本：
    仅靠自增 ``imageId`` 可枚举他人图片 ⇒ 必须再按 ``catalog_id`` 归属解析版本。

    错误语义：403 无密级权限；404 图片行不存在 / 不属于该文档 / 无字节指针；
    503 对象存储不可用。
    """
    from app.domain.document_image_models import DocumentImageObject
    from app.domain.exceptions import NotFoundError
    from app.infrastructure.object_storage import ObjectStorageError, getSourceObject

    catalog = await _resolveDocument(session, documentKey, service, _user)
    row = await session.get(DocumentImageObject, imageId)
    if row is None:
        raise NotFoundError(f"图片对象 {imageId} 不存在")
    # 传 row.version_id ⇒ 解析同时校验 catalog 归属（跨文档版本 ⇒ 404）
    await _resolveImageVersion(session, catalog, row.version_id)
    if row.media_key is None:
        raise NotFoundError(f"图片对象 {imageId} 不存在")
    try:
        content = getSourceObject(row.media_key)
    except ObjectStorageError as exc:
        logger.exception(
            "图片对象读取失败: document_key=%s image_id=%s", documentKey, imageId
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="图片存储不可用",
        ) from exc
    return Response(
        content=content,
        media_type=_imageMediaType(row.media_mime),
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _imageMediaType(mediaMime: str | None) -> str:
    """只信 ``image/*``；其余一律 ``application/octet-stream``（防内容嗅探执行）。"""
    if mediaMime and mediaMime.lower().startswith("image/"):
        return mediaMime
    return "application/octet-stream"


@router.post(
    "/{documentId:int}/vectorize",
    summary="把已入库文档向量化（进 document_embeddings，采购知识检索可见）",
    status_code=status.HTTP_200_OK,
)
@limiter.limit(rateLimitValue)
async def vectorizeDocument(
    request: Request,
    documentId: int,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """读回**已存的源文件** → 切块 → embedding → 写 document_embeddings。

    不重新上传、不重新解析用户文件；幂等（先删旧向量再写）。
    写 ACL：只有 owner 部门成员 / admin 能触发（**消耗 embedding 额度**）。
    """
    from app.services.document_vectorize_service import vectorizeDocument as _run

    catalog = await service.getDocument(session, documentId, user=_user)
    result = await _run(
        session,
        catalog,
        actor=_user,
        isAdmin="admin" in (_user.roles or ()),
    )
    return {
        "documentId": result.documentId,
        "chunks": result.chunks,
        "replaced": result.replaced,
        "status": "vectorized",
    }


@router.post("", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
async def createDocument(
    payload: DocumentCreate,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocumentRead:
    # 门返回规范化值——持久化也用大写（upload 路径同款），否则 catalog 里
    # 混入小写类型会让检索过滤（upper 比较）漏配。
    normalizedType = await ensureDocumentTypeInDictionary(
        session, payload.document_type
    )
    payload = payload.model_copy(update={"document_type": normalizedType})
    doc = await service.createDocument(session, payload, actor=_user)
    return DocumentRead.model_validate(doc)


@router.put("/{documentId:int}", response_model=DocumentRead)
async def updateDocument(
    documentId: int,
    payload: DocumentUpdate,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocumentRead:
    # 字典门（终审 I3）：显式设置 document_type 时，**先取库中现有类型比较——
    # 相等则跳过校验**（改名字等其他字段、类型没变，不该被「类型已禁用」卡住）；
    # 类型确实变化时才查门（新类型须在启用字典中）。
    if "document_type" in payload.model_fields_set:
        existing = await service.getDocument(session, documentId)
        target = (payload.document_type or "").strip().upper()
        if existing.document_type != target:
            # 类型确实变化：查门（返回规范化值）
            target = await ensureDocumentTypeInDictionary(
                session, payload.document_type
            )
        # 未变也统一规范化后持久化，避免 catalog 混入小写类型
        payload = payload.model_copy(update={"document_type": target})
    doc = await service.updateDocument(session, documentId, payload, actor=_user)
    return DocumentRead.model_validate(doc)


@router.delete("/{documentId:int}", status_code=status.HTTP_204_NO_CONTENT)
async def deleteDocument(
    documentId: int,
    admin=Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> None:
    """删除文档（**admin-only** + 密级闸 + 服务层兜底；B6 / V37）。

    删除是不可逆的影子侧清理链（Milvus v1/v2、Neo4j、解析产物）⇒ 仅 admin；
    服务层仍以 ``actor`` 过 ``getDocument(..., user=actor)`` 密级闸。
    """
    await service.deleteDocument(session, documentId, actor=admin)


# ---------------------------------------------------------------------------
# Document-Entity Relations
# ---------------------------------------------------------------------------


@router.get("/relations", response_model=list[DocEntityRelationRead])
async def listRelations(
    document_id: str | None = Query(default=None, alias="documentId"),
    entity_type: BusinessObjectCodeType | None = Query(default=None, alias="entityType"),
    entity_key: str | None = Query(default=None, alias="entityKey", min_length=1, max_length=100),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> list[DocEntityRelationRead]:
    """关联列表（**按调用方权限收窄**：对象权限 ∩ 文档权限）。

    ⚠️ P1-05 T07：此前该接口**只要求登录**，任何用户都能枚举任意文档的
    关联（含跨文档的对象名）⇒ 现按当前身份收窄：文档密级 / AI 上下文双闸
    + 可见业务对象码。过滤发生在分页之前 ⇒ 受限用户看不到隐藏名称与数量。
    """
    from app.services.knowledge.relation_access import deriveRelationAccessScope

    scope = await deriveRelationAccessScope(session, user)
    rels = await service.listRelations(
        session,
        document_id=document_id,
        entity_type=entity_type,
        entity_key=entity_key,
        limit=limit,
        offset=offset,
        scope=scope,
    )
    return [DocEntityRelationRead.model_validate(r) for r in rels]


@router.get("/relations/{relationId:int}", response_model=DocEntityRelationRead)
async def getRelation(
    relationId: int,
    user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocEntityRelationRead:
    """关联详情（**按调用方权限收窄**）。

    ⚠️ 不在授权范围内 ⇒ **404**（不是 403）⇒ 不确认该行是否存在
    （否则 `for id in 1..N` 就能枚举出全部关联）。
    """
    from app.services.knowledge.relation_access import deriveRelationAccessScope

    scope = await deriveRelationAccessScope(session, user)
    rel = await service.getRelation(session, relationId, scope=scope)
    return DocEntityRelationRead.model_validate(rel)


@router.get(
    "/relations/targets",
    summary="文档关联的目标候选（新建关联时的可搜索下拉）",
)
async def listRelationTargets(
    entityType: str = Query(..., max_length=32, description="业务对象码或 ONTOLOGY_*"),
    q: str = Query(default="", max_length=100, description="关键词（可空 ⇒ 返回前 N 个）"),
    limit: int = Query(default=20, ge=1, le=50),
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> list[dict]:
    """按关联类型返回候选：业务对象（编码/名称）、本体类、指标、属性。

    ``q`` 为空时返回该类型前 N 个 —— 用户可以先浏览再选，不必先想关键词。
    """
    from app.services.business_object_registry import businessObjectRegistry
    from app.services.document_relation_targets import (
        KNOWLEDGE_ENTITY_TYPES,
        searchRelationTargets,
    )
    from app.services.knowledge.relation_access import deriveRelationAccessScope

    if entityType not in KNOWLEDGE_ENTITY_TYPES and not businessObjectRegistry.isValid(
        entityType
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"不支持的关联类型：{entityType}",
        )
    # ⚠️ 目标候选 = **主数据**（供应商 / 物料 / 发票的编码与**名称**）⇒
    # 未经收窄的话，任何登录用户都能翻遍主数据（安全评审 M5）
    # ⇒ 非 admin 只能查**自己可见**的业务对象码。
    scope = await deriveRelationAccessScope(session, _user)
    if not scope.isAdmin and not scope.allowsEntityType(entityType):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"该关联类型对当前身份不可见：{entityType}",
        )
    return await searchRelationTargets(session, entityType, q, limit)


@router.put(
    "/relations/{relationId:int}",
    response_model=DocEntityRelationRead,
    summary="更新文档关联（改关联对象或关联类型）",
)
async def updateRelation(
    relationId: int,
    payload: DocEntityRelationUpdate,
    user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocEntityRelationRead:
    """部分更新；改成已存在的组合 ⇒ 409。

    ⚠️ 目标文档必须对调用方**可见**（否则任何登录用户都能改别人文档的关联）。
    """
    from app.services.knowledge.relation_access import deriveRelationAccessScope

    scope = await deriveRelationAccessScope(session, user)
    entity = await service.updateRelation(
        session, relationId, payload, actor=user, scope=scope
    )
    return DocEntityRelationRead.model_validate(entity)


@router.post("/relations", response_model=DocEntityRelationRead, status_code=status.HTTP_201_CREATED)
async def createRelation(
    payload: DocEntityRelationCreate,
    user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocEntityRelationRead:
    """创建关联。

    ⚠️ 目标文档必须对调用方**可见**（否则任何登录用户都能对看不见的文档
    建关联）；且同三元组仍有**未决候选** ⇒ 409（未审项不得直接生效）。

    **有效期窗口**（可选）：``validFrom`` / ``validTo`` ⇒ 关联自身的期限
    约束；不传 ⇒ 无期限约束 = 恒有效（= 既有行为）。
    """
    from app.services.knowledge.relation_access import deriveRelationAccessScope

    scope = await deriveRelationAccessScope(session, user)
    rel = await service.createRelation(session, payload, scope=scope, actor=user)
    return DocEntityRelationRead.model_validate(rel)


@router.delete("/relations/{relationId:int}", status_code=status.HTTP_204_NO_CONTENT)
async def deleteRelation(
    relationId: int,
    user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> None:
    """删除关联（目标文档必须对调用方**可见**）。"""
    from app.services.knowledge.relation_access import deriveRelationAccessScope

    scope = await deriveRelationAccessScope(session, user)
    await service.deleteRelation(session, relationId, scope=scope)


# ---------------------------------------------------------------------------
# RAG: Upload & Search
# ---------------------------------------------------------------------------


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def uploadDocument(
    file: UploadFile,
    document_type: str | None = Query(default=None, alias="documentType"),
    version: str = Query(default="v1.0"),
    owner: str = Query(default=""),
    effective_date: str | None = Query(default=None, alias="effectiveDate"),
    security_level: str = Query(default="L1", alias="securityLevel"),
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> dict:
    """上传文档并触发 RAG 向量化入库。

    文件类型支持：PDF、DOCX、TXT、MD。
    """
    from app.services.rag_service import RagError, RagService, RagSourceStoreError

    documentType = await ensureDocumentTypeInDictionary(session, document_type)

    # audit-fx-3.2: stream in 64 KB chunks so the process heap never grows
    # unbounded regardless of file size.  Raise 413 before memory damage occurs.
    chunks = []
    total = 0
    while chunk := await file.read(64 * 1024):
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="文件超过 50 MB",
            )
        chunks.append(chunk)
    content = b"".join(chunks)
    mime = file.content_type or "application/octet-stream"
    fname = file.filename or "unknown"

    svc = RagService()
    try:
        result = await svc.ingestDocument(
            session,
            content=content,
            filename=fname,
            mime_type=mime,
            document_type=documentType,
            version=version,
            owner=owner,
            effective_date=effective_date,
            security_level=security_level,
            actor=_user,
        )
        return result
    except RagSourceStoreError:
        # 源文件留存是基础设施故障，处置动作是「稍后重试」，不是换文件/换格式。
        # 底层原因（MinIO 端点/凭据）进日志，响应只给可行动提示。
        logger.exception("文档上传源文件留存失败: filename=%s", fname)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=MSG_DOCUMENT_SOURCE_STORE_FAILED,
        ) from None
    except RagError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post(
    "/upload-async",
    status_code=status.HTTP_202_ACCEPTED,
    summary="异步上传：归档原件并登记后台处理任务",
)
async def uploadDocumentAsync(
    request: Request,
    response: Response,
    file: UploadFile,
    document_type: str | None = Form(default=None, alias="documentType"),
    document_id: str | None = Form(default=None, alias="documentId"),
    version: str = Form(default="v1.0"),
    owner: str = Form(default=""),
    effective_date: str | None = Form(default=None, alias="effectiveDate"),
    security_level: str = Form(default="L1", alias="securityLevel"),
    processing_mode: str = Form(default="INDEX", alias="processingMode"),
    # 批 2b-ii：解析档位。AUTO = 通用行级化；WORK_INSTRUCTION = 作业指导书模板
    # 管线（2b-iii 实现）。本批**只落库记录**，Worker 忽略该值。
    parse_profile: Literal["AUTO", "WORK_INSTRUCTION"] = Form(
        default="AUTO", alias="parseProfile"
    ),
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """异步上传：归档原件 + 登记处理任务，立即返回回执（解析由 Worker 执行）。

    - 降级开关 ``DOCUMENT_ASYNC_ENABLED`` 关闭 ⇒ 409，提示改用 ``POST /documents/upload``。
    - 幂等：``Idempotency-Key`` 在 ``(actor_scope, key)`` 作用域内唯一；
      同键同指纹重放首次回执（200），同键不同指纹 409。
    - 流式接收：按块哈希/计数（不整文件进内存），超 ``MAX_UPLOAD_BYTES`` ⇒ 413。
    - 魔数校验：PDF / OOXML（docx/xlsx/xlsm/pptx）伪造后缀 ⇒ 400；
      zip 容器条目数 ≤500 且总解压 ≤200MB ⇒ 否则 400。
    - ``INDEX`` ⇒ 202 + QUEUED job；``ARCHIVE_ONLY`` ⇒ 201，仅归档不排队。

    intent / catalog / job 在**同一事务**落库；提交失败时补偿删除本次新建的对象
    （内容寻址下若对象本就存在则不动，避免误删他人文档的源文件）。
    """
    import uuid
    from datetime import date, datetime

    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    from app.config import getSettings
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
        DocumentProcessingJob,
        DocumentUploadIntent,
        DocumentVersion,
    )
    from app.domain.enums import DocumentSecurityLevel
    from app.domain.exceptions import ConflictError
    from app.domain.models import DocumentCatalog
    from app.infrastructure.object_storage import (
        ObjectStorageError,
        deleteSourceObject,
    )
    from app.services.document_preview_kinds import kindFor
    from app.services.document_service import (
        _UQ_DOCUMENT_CONTENT_HASH,
        _entity_to_dict,
    )
    from app.services.document_service import (
        _audit as documentAudit,
    )
    from app.services.messages_zh import (
        MSG_DOCUMENT_CONTENT_DUPLICATE,
        MSG_DOCUMENT_CONTENT_EXISTS,
    )

    # 1) 降级开关
    if not getSettings().documentAsyncEnabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="异步上传暂未启用，请使用 POST /documents/upload",
        )

    # 2) 参数校验（流式读之前先挡掉非法元数据）
    mode = processing_mode.strip().upper()
    if mode not in {"INDEX", "ARCHIVE_ONLY"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="processingMode 只支持 INDEX | ARCHIVE_ONLY",
        )
    # 字典门（四条写路径共用 helper）：字典外 ⇒ 400 绝不落库（否则共享列表端点 model_validate 500）。
    docType = await ensureDocumentTypeInDictionary(session, document_type)
    try:
        secLevel = DocumentSecurityLevel(security_level.strip().upper())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"securityLevel 非法：{security_level}",
        ) from exc
    if len(version) > 20:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="version 过长（≤20 字符）",
        )
    if len(owner) > 100:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="owner 过长（≤100 字符）",
        )
    if document_id is not None and len(document_id) > 50:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="documentId 过长（≤50 字符）",
        )
    if document_id is not None and not DOCUMENT_ID_RE.fullmatch(document_id):
        # 终审 B1：与 DocumentCreate 的 pattern 同源白名单（SSOT
        # domain.schemas.DOCUMENT_ID_PATTERN）——Form 面绕过 pydantic schema，
        # 必须独立拦截（含引号 id 可注入 Milvus expr）。
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="documentId 非法（仅允许字母/数字/./_/-，≤50 字符）",
        )
    effDate = None
    if effective_date:
        try:
            effDate = date.fromisoformat(effective_date)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="effectiveDate 须为 YYYY-MM-DD",
            ) from exc

    idemKey = (request.headers.get("Idempotency-Key") or "").strip()
    if not idemKey:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="缺少 Idempotency-Key header",
        )
    if len(idemKey) > 64:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Idempotency-Key 过长（≤64 字符）",
        )
    actorScope = str(_user.userId)
    if len(actorScope) > 64:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="调用方作用域标识过长（≤64 字符）",
        )

    # 3) 流式校验与归档：魔数 + zip 预算 + 哈希/计数 + 内容寻址写 MinIO
    #    （与后续换版入口共用同一接收管线，见 app.services.document_receive）
    filename = file.filename or "upload"
    mime = file.content_type or "application/octet-stream"
    try:
        received = await receiveUploadedSource(
            file=file, mime=mime, filename=filename
        )
    except ObjectStorageError as exc:
        # 源文件留存是基础设施故障，处置动作是「稍后重试」，不是换文件/换格式。
        logger.exception("异步上传源文件留存失败: filename=%s", filename)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=MSG_DOCUMENT_SOURCE_STORE_FAILED,
        ) from exc
    contentHash = received.content_hash
    fileSize = received.file_size

    def discardReceivedObject() -> None:
        """事务开始前被拒绝/异常时，删除本请求新建的源对象（best-effort）。

        内容寻址键包含文件名 ⇒ 同内容改文件名重传会写到**不同**对象名；
        若不清理，被内容去重/幂等/重放拒绝的请求会永久泄漏源文件。
        删除失败只记日志，绝不掩盖调用栈上正在传播的原异常。
        """
        if not received.created_object:
            return
        try:
            deleteSourceObject(received.object_name)
        except Exception:
            logger.exception(
                "补偿删除源对象失败（事务前）: objectName=%s",
                received.object_name,
            )

    # 4-5) 幂等 / 内容去重预检。这些检查发生在其后事务 try 的补偿逻辑
    # 之前 ⇒ 任何拒绝或抛错都必须自行清理 step 3 刚写入的对象。
    try:
        # 4) 幂等：同键同指纹重放回执；同键不同指纹 409
        # parseProfile 进指纹：同幂等键 + 同内容但档位不同是**语义冲突**（409），
        # 不能静默重放成另一个档位的回执。
        # 兼容窗口（按裁决接受）：旧公式生成的 intent 指纹不再匹配 ⇒ 跨部署
        # 重试 409。幂等键逐次请求、窗口仅一个部署期，不做旧公式回退比对。
        fingerprint = hashlib.sha256(
            (
                contentHash
                + mime
                + (document_type or "")
                + parse_profile
            ).encode("utf-8")
        ).hexdigest()
        intentStmt = select(DocumentUploadIntent).where(
            DocumentUploadIntent.actor_scope == actorScope,
            DocumentUploadIntent.idempotency_key == idemKey,
        )
        existingIntent = (
            (await session.execute(intentStmt)).scalars().first()
        )
        if existingIntent is not None:
            if existingIntent.request_fingerprint == fingerprint:
                if existingIntent.response_ref:
                    # 重放：回执指向首个请求的对象；本次若因改名在别的
                    # 对象名写了一份新源文件，它不会被任何 catalog 引用。
                    discardReceivedObject()
                    response.status_code = status.HTTP_200_OK
                    return existingIntent.response_ref
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="同幂等键的请求仍在处理中，请稍后重试",
                )
            # 指纹还包含 parseProfile ⇒ 两次请求可能内容完全相同、仅档位不同，
            # 故文案说「请求不同」而不是「内容不同」。
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="同幂等键但请求不同（幂等冲突）",
            )

        # 5) 内容去重预检（同一文件已入库 ⇒ 409）。
        existingDoc = await service.findByContentHash(session, contentHash)
        if existingDoc is not None:
            raise ConflictError(
                MSG_DOCUMENT_CONTENT_EXISTS.format(
                    document_id=existingDoc.document_id
                )
            )

        objectName = received.object_name
        storageUrl = received.object_url
        createdObject = received.created_object
        docId = document_id or f"DOC-{uuid.uuid4().hex[:12].upper()}"
        docName = filename[:255]

        # 5.5) 同名文档提示（**不阻断**）。
        # 文档名**不是**唯一键：不同部门/AI 产出的同名文件是合法的。
        # 但同名几乎总让用户分不清「更新」还是「新建」——用户 2026-11-29 反馈
        # 「上传报错，其实是文档名称重复了」。⇒ 同名时在回执里带上已存在的那份，
        # 前端据此提示「如需更新请用『换版』」。**不返回 409**：阻断会让合法场景
        # （两家供应商各交一份同名协议）彻底传不上去。
        nameConflictDoc = (
            await session.execute(
                select(DocumentCatalog.document_id, DocumentCatalog.document_name)
                .where(
                    DocumentCatalog.document_name == docName,
                    DocumentCatalog.status == DocumentStatus.ACTIVE,
                )
                .order_by(DocumentCatalog.created_time.desc())
                .limit(1)
            )
        ).first()
    except Exception:
        discardReceivedObject()
        raise

    try:
        # 6) 同事务：intent → catalog → job
        intent = DocumentUploadIntent(
            actor_scope=actorScope,
            idempotency_key=idemKey,
            request_fingerprint=fingerprint,
            object_key=objectName,
            state="RECEIVED",
        )
        session.add(intent)
        catalog = DocumentCatalog(
            document_id=docId,
            document_name=docName,
            document_type=docType,
            version=version,
            status=DocumentStatus.ACTIVE,
            owner=owner or None,
            effective_date=effDate,
            security_level=secLevel,
            storage_url=storageUrl,
            content_hash=contentHash,
            mime_type=mime,
            file_size=fileSize,
            preview_kind=kindFor(mime, filename),
            vectorized_at=None,
        )
        session.add(catalog)
        await session.flush()
        catalogId = catalog.id
        # 与 DocumentService.createDocument 同口径：同事务写 CREATE 审计，
        # 保证异步入库文档在审计链里可追溯（与同步 /upload 一致）。
        await documentAudit.record(
            session,
            entity_type="document_catalog",
            entity_id=catalogId,
            action="CREATE",
            actor=_user.userId,
            actor_departments=_user.departments,
            after=_entity_to_dict(catalog),
        )

        jobId: int | None = None
        if mode == "INDEX":
            job = DocumentProcessingJob(
                catalog_id=catalogId,
                stage="PARSE",
                state="QUEUED",
                next_run_at=datetime.now(UTC),
            )
            session.add(job)
            await session.flush()
            jobId = job.id

        # 6.1) 初始版本行（不变量：有原件的目录都有版本行）。与 catalog/job
        #      同一事务 ⇒ 任何冲突回滚都连带撤销本行。INDEX 版本先 PENDING，
        #      等 Worker 发布后才置 PUBLISHED 并设指针（Task 5）；ARCHIVE_ONLY
        #      业务版本即生效 ⇒ 直接 PUBLISHED 并立设 catalog 发布指针。
        versionRow = DocumentVersion(
            catalog_id=catalogId,
            version_no=1,
            version_label=version or "v1.0",
            source_key=received.object_url,
            sha256=received.content_hash,
            mime_type=received.mime_type,
            file_size=received.file_size,
            effective_at=effDate,
            created_by=_user.userId,
            status=(
                VERSION_STATUS_PUBLISHED
                if jobId is None
                else VERSION_STATUS_PENDING
            ),
        )
        session.add(versionRow)
        await session.flush()
        if jobId is None:  # ARCHIVE_ONLY：业务版本即生效，指针立设
            catalog.published_version_id = versionRow.id

        receipt = {
            "id": catalogId,
            "documentId": docId,
            "jobId": jobId,
            "sourceStatus": "STORED",
            "processingStatus": "QUEUED" if jobId is not None else "ARCHIVED",
            "searchStatus": "NOT_PUBLISHED",
            # 批 2b-ii：本次解析档位（零迁移 ⇒ 记录在 intent.response_ref；
            # 回执同时回显，前端/2b-iii 据此确认。Worker 本批忽略。）
            "parseProfile": parse_profile,
            # 同名文档提示（可为 null）：前端据此提示「如需更新已有文档请用『换版』」
            "nameConflict": (
                {
                    "documentId": nameConflictDoc.document_id,
                    "documentName": nameConflictDoc.document_name,
                }
                if nameConflictDoc is not None
                else None
            ),
        }
        intent.state = "COMMITTED"
        intent.response_ref = receipt
        await session.commit()
    except IntegrityError as exc:
        # 并发：同键竞争 / 同内容竞争。先回滚再查一次赢家，能重放就重放。
        await session.rollback()
        origin = str(getattr(exc, "orig", exc))
        winner = (
            (await session.execute(intentStmt)).scalars().first()
        )
        if (
            winner is not None
            and winner.request_fingerprint == fingerprint
            and winner.response_ref
        ):
            # 重放赢家回执；**不删**本请求对象（内容寻址下同一 key 可能正是
            # 赢家那份，删了会打断已提交 catalog 的源文件）。
            response.status_code = status.HTTP_200_OK
            return winner.response_ref
        if _UQ_DOCUMENT_CONTENT_HASH in origin:
            # 内容哈希竞争：对象可能属并发赢家，保守不删。
            raise ConflictError(MSG_DOCUMENT_CONTENT_DUPLICATE) from exc
        # 其余冲突（如 documentId 撞 uq_document_id）：对象确属本请求，正常补偿删除。
        if createdObject:
            try:
                deleteSourceObject(objectName)
            except Exception:
                logger.exception(
                    "补偿删除源对象失败（唯一约束冲突）: objectName=%s", objectName
                )
        raise ConflictError("并发上传冲突，请稍后重试") from exc
    except Exception:
        await session.rollback()
        if createdObject:
            try:
                deleteSourceObject(objectName)
            except Exception:
                logger.exception(
                    "补偿删除源对象失败（DB 提交失败）: objectName=%s", objectName
                )
        raise

    # ARCHIVE_ONLY 仅归档：catalog.status 保持 ACTIVE（目录可见、元数据可检索），
    # 只是不建处理任务 ⇒ 回执 processingStatus=ARCHIVED、jobId=None（201）。
    if mode == "ARCHIVE_ONLY":
        response.status_code = status.HTTP_201_CREATED
    return receipt


@router.post("/search")
async def searchDocuments(
    q: str = Query(..., min_length=1),
    security_level: str | None = Query(default=None, alias="securityLevel"),
    top_k: int = Query(default=5, ge=1, le=50, alias="topK"),
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> list[dict]:
    """语义检索文档 chunks。"""
    from app.services.rag_service import RagError, RagService

    svc = RagService()
    try:
        return await svc.searchDocuments(
            q,
            security_level=security_level,
            user=_user,
            top_k=top_k,
            session=session,
        )
    except RagError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/qa")
@limiter.limit(rateLimitValue)
async def docQa(
    request: Request,
    dto: DocQaRequest,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> StreamingResponse:
    """文档问答 SSE 流式端点。

    流程：ownership 守卫 → 加载 LlmConfigs → RagQaService.answer_stream →
    每个 StreamEvent 走 toSse 序列化。
    """
    from app.api.v1.session_guard import assertSessionOwnership
    from app.services.rag_qa_service import RagQaService
    from app.services.rag_service import RagError
    from app.services.stream_events import EVENT_ERROR, StreamEvent

    # ownership 守卫（P0-08 统一口径）：历史无主 / 冲突 / 他人 → 422；
    # 全新会话由服务端原子认领后才能写入。守卫在加载模型与启动流之前执行。
    await assertSessionOwnership(
        session, dto.session_id, _user, claim=True, statusCode=422
    )
    # P0-08 C05：续问历史会话前复核会话已绑定的数据源权限（失权 ⇒ 422/503）。
    # 文档问答通常无数据源绑定 ⇒ 该调用只做权威版本健康检查；文档引用的撤销
    # 在历史回放时按当前文档状态隔离（见 session_access_revalidation）。
    from app.services.session_access_revalidation import revalidateSessionReadAccess

    await revalidateSessionReadAccess(
        session, sessionId=dto.session_id, userId=_user.dbUserId
    )

    # 加载可用模型
    from app.services.model_config_service import ModelConfigService
    configs = await ModelConfigService().list(session, activeOnly=True)

    svc = RagQaService()

    async def eventSource() -> AsyncIterator[str]:
        try:
            async for event in svc.answer_stream(
                session, dto, actor=_user, configs=configs,
            ):
                yield event.toSse()
        except RagError as exc:
            yield StreamEvent(
                EVENT_ERROR,
                {"error": str(exc), "errorType": "LLM"},
            ).toSse()
        except DomainError as exc:
            yield StreamEvent(
                EVENT_ERROR,
                {"error": exc.message, "errorType": "DOMAIN", "detail": exc.detail},
            ).toSse()

    return StreamingResponse(
        eventSource(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
