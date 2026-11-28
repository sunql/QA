"""文档目录 API 路由（Phase 5.1+5.2）。

挂在 /api/v1/documents：
  GET    /api/v1/documents                          列表（过滤：type / security_level / status）
  GET    /api/v1/documents/{id}                    详情
  GET    /api/v1/documents/{id}/processing         处理进度（阶段/页数/诊断）
  POST   /api/v1/documents/{id}/jobs               处理任务操作（RETRY/REINDEX）
  POST   /api/v1/documents                         创建（201）
  PUT    /api/v1/documents/{id}                   更新
  DELETE /api/v1/documents/{id}                    删除（204）

挂在 /api/v1/documents/relations：
  GET    /api/v1/documents/relations               关联列表
  GET    /api/v1/documents/relations/{id}         关联详情
  POST   /api/v1/documents/relations               创建关联（201）
  DELETE /api/v1/documents/relations/{id}          删除关联（204）
"""

from __future__ import annotations

import hashlib
import logging
import zipfile
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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
    BusinessObjectCodeType,
    DocEntityRelationCreate,
    DocEntityRelationRead,
    DocEntityRelationUpdate,
    DocQaRequest,
    DocumentCreate,
    DocumentJobCreate,
    DocumentRead,
    DocumentUpdate,
)
from app.infrastructure.rate_limit import limiter, rateLimitValue
from app.services.document_service import DocumentService
from app.services.messages_zh import (
    MSG_DOCUMENT_SOURCE_NOT_FOUND,
    MSG_DOCUMENT_SOURCE_STORE_FAILED,
    MSG_DOCUMENT_SOURCE_UNAVAILABLE,
)

logger = logging.getLogger(__name__)

# 上传字节上限：统一 50 MB（同步入口与后续异步入口共用本常量）。
#
# 为什么不是「完全无限制」：上传路径是「**全量读进内存**再解析」
# （``await file.read()`` ⇒ ``b"".join(chunks)``）⇒ 真无限制等于留一扇
# 「单个登录用户就能把后端容器 OOM 掉」的门（影响**所有**用户，不只是他）。
# 50 MB 对采购制度/合同/指标文档绰绰有余（实测最大样本 3.9 MB）。
#
# 历史注记（2026-11-28）：此前模块级默认 1024 MB，而 /upload 的 413 文案
# 写死「50 MB」—— 边界与文案不一致；现统一为 50 MB。
MAX_UPLOAD_BYTES = 50 * 1024 * 1024

# --- upload-async：魔数 / zip 预算 / 幂等 -------------------------------

#: Office Open XML 家族的 MIME（docx/xlsx/xlsm/pptx 均为 zip 容器）。
_DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)
_XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "spreadsheetml.sheet"
)
_PPTX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "presentationml.presentation"
)
_XLSM_MIME = "application/vnd.ms-excel.sheet.macroEnabled.12"

#: 魔数白名单：mime → 文件头必须匹配的前缀字节。
#: txt/md 等纯文本没有魔数，不在表内 ⇒ 跳过校验。
_MAGIC_BYTES: dict[str, bytes] = {
    "application/pdf": b"%PDF-",
    _DOCX_MIME: b"PK\x03\x04",
    _XLSX_MIME: b"PK\x03\x04",
    _XLSM_MIME: b"PK\x03\x04",
    _PPTX_MIME: b"PK\x03\x04",
}

#: 需要做「解压预算」校验的 zip 容器类型（与上面 PK 魔数同源）。
_ZIP_MIMES = frozenset({_DOCX_MIME, _XLSX_MIME, _XLSM_MIME, _PPTX_MIME})
_ZIP_MAX_ENTRIES = 500
_ZIP_MAX_TOTAL_UNCOMPRESSED = 200 * 1024 * 1024
_MAGIC_HEAD_BYTES = 8



def _assertMagicBytes(head: bytes, mime: str) -> None:
    """校验文件头与声明的 MIME 一致（伪造后缀 ⇒ 400）。"""
    expected = _MAGIC_BYTES.get(mime)
    if expected is None:
        return  # 纯文本等无魔数类型跳过
    if not head.startswith(expected):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"文件内容与声明的格式不符（疑似伪造后缀，mime={mime}）",
        )


def _assertZipBudget(stream: Any, mime: str) -> None:
    """docx/xlsx/xlsm/pptx 是 zip ⇒ 打开校验条目数与总解压大小（zip 炸弹拦截）。

    ``stream`` 必须可 seek；只读中央目录，不把压缩包解压进内存。
    """
    if mime not in _ZIP_MIMES:
        return
    try:
        with zipfile.ZipFile(stream) as zf:
            infos = zf.infolist()
            entries = len(infos)
            total = sum(i.file_size for i in infos)
    except zipfile.BadZipFile as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"容器文件损坏：{e}",
        ) from e
    if entries > _ZIP_MAX_ENTRIES or total > _ZIP_MAX_TOTAL_UNCOMPRESSED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="压缩容器超出解压预算（疑似 zip 炸弹）",
        )


router = APIRouter()

#: 活动任务状态：受部分唯一索引约束，同 catalog 至多一条
#: （迁移 0175 的 ``uq_document_job_active_catalog``）。
ACTIVE_JOB_STATES: tuple[str, ...] = ("QUEUED", "LEASED", "RUNNING")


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


@router.get(
    "/{documentKey}/source",
    summary="文档源文件（原文阅览 / 下载；documentKey 可为自增 id 或业务编号 DOC-xxx）",
    response_class=Response,
)
async def downloadDocumentSource(
    documentKey: str,
    request: Request,
    disposition: str = Query(default="inline", pattern="^(inline|attachment)$"),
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
    """
    from app.infrastructure.object_storage import ObjectStorageError
    from app.services.document_source_service import (
        contentDisposition,
        loadSourceFile,
    )

    catalog = await _resolveDocument(session, documentKey, service, _user)
    try:
        source = await loadSourceFile(session, catalog)
    except ObjectStorageError as exc:
        logger.exception("文档源文件读取失败: document_key=%s", documentKey)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=MSG_DOCUMENT_SOURCE_UNAVAILABLE,
        ) from exc
    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=MSG_DOCUMENT_SOURCE_NOT_FOUND.format(id=documentKey),
        )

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
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> Response:
    """把文档渲染成**一段自包含 HTML**（前端 iframe 直接打开）。

    分派规则见 ``services/document_preview_renderer``：TEXT / MARKDOWN /
    HTML / OFFICE 服务端渲染；**PDF 与图片走原件直出**（浏览器原生查看器，
    保真 100%、零服务端成本）—— 故这两种返回 302 指到 ``/source``。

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
    from app.services.document_source_service import (
        contentDisposition,
        loadSourceFile,
    )

    catalog = await _resolveDocument(session, documentKey, service, _user)
    try:
        source = await loadSourceFile(session, catalog)
    except ObjectStorageError as exc:
        logger.exception("文档预览读取失败: document_key=%s", documentKey)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=MSG_DOCUMENT_SOURCE_UNAVAILABLE,
        ) from exc
    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=MSG_DOCUMENT_SOURCE_NOT_FOUND.format(id=documentKey),
        )

    if source.previewKind in (KIND_PDF, KIND_IMAGE):
        # 原件直出：浏览器原生 PDF 查看器 / 图片查看器（保真最好）
        return RedirectResponse(
            url=f"/api/v1/documents/{documentKey}/source",
            status_code=status.HTTP_302_FOUND,
        )

    if source.previewKind == KIND_OFFICE:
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
    doc = await service.updateDocument(session, documentId, payload, actor=_user)
    return DocumentRead.model_validate(doc)


@router.delete("/{documentId:int}", status_code=status.HTTP_204_NO_CONTENT)
async def deleteDocument(
    documentId: int,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> None:
    await service.deleteDocument(session, documentId, actor=_user)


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
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> list[DocEntityRelationRead]:
    rels = await service.listRelations(
        session,
        document_id=document_id,
        entity_type=entity_type,
        entity_key=entity_key,
        limit=limit,
        offset=offset,
    )
    return [DocEntityRelationRead.model_validate(r) for r in rels]


@router.get("/relations/{relationId:int}", response_model=DocEntityRelationRead)
async def getRelation(
    relationId: int,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocEntityRelationRead:
    rel = await service.getRelation(session, relationId)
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

    if entityType not in KNOWLEDGE_ENTITY_TYPES and not businessObjectRegistry.isValid(
        entityType
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"不支持的关联类型：{entityType}",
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
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocEntityRelationRead:
    """部分更新；改成已存在的组合 ⇒ 409。"""
    entity = await service.updateRelation(session, relationId, payload, actor=_user)
    return DocEntityRelationRead.model_validate(entity)


@router.post("/relations", response_model=DocEntityRelationRead, status_code=status.HTTP_201_CREATED)
async def createRelation(
    payload: DocEntityRelationCreate,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> DocEntityRelationRead:
    rel = await service.createRelation(session, payload)
    return DocEntityRelationRead.model_validate(rel)


@router.delete("/relations/{relationId:int}", status_code=status.HTTP_204_NO_CONTENT)
async def deleteRelation(
    relationId: int,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> None:
    await service.deleteRelation(session, relationId)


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
            document_type=document_type or "OTHER",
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
        DocumentProcessingJob,
        DocumentUploadIntent,
    )
    from app.domain.enums import DocumentSecurityLevel, DocumentType
    from app.domain.exceptions import ConflictError
    from app.domain.models import DocumentCatalog
    from app.infrastructure.object_storage import (
        DEFAULT_BUCKET,
        ObjectStorageError,
        buildSourceObjectName,
        deleteSourceObject,
        hashStream,
        putSourceObjectStream,
        sourceObjectExists,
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
    # 枚举校验与同步链路（DocumentCreate 的 DocumentType / DocumentSecurityLevel
    # 字段）同口径：非法值 ⇒ 400、绝不落库。否则共享列表端点 /documents 做
    # model_validate 时会被坏值打成 500（影响所有用户，不只是这一个文档）。
    try:
        docType = DocumentType((document_type or "OTHER").strip().upper())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"documentType 非法：{document_type}",
        ) from exc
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

    # 3) 流式校验：魔数 + zip 预算 + 哈希/计数（均从可 seek 的临时文件按块读）
    filename = file.filename or "upload"
    mime = file.content_type or "application/octet-stream"
    stream = file.file
    try:
        stream.seek(0)
    except (AttributeError, OSError) as exc:
        logger.exception("上传流不可回绕: filename=%s", filename)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="上传流不可回绕，请重试",
        ) from exc

    head = stream.read(_MAGIC_HEAD_BYTES)
    stream.seek(0)
    _assertMagicBytes(head, mime)
    _assertZipBudget(stream, mime)
    stream.seek(0)

    try:
        contentHash, fileSize = hashStream(stream)
    except Exception as exc:
        logger.exception("上传流读取失败: filename=%s", filename)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="上传内容读取失败",
        ) from exc
    if fileSize == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="文件为空"
        )
    if fileSize > MAX_UPLOAD_BYTES:
        # 文案引用常量而非写死数字（避免调大/调小上限后文案与真实边界腐化）。
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=(
                f"文件超过 {MAX_UPLOAD_BYTES // (1024 * 1024)} MB 上传边界"
            ),
        )

    # 4) 幂等：同键同指纹重放回执；同键不同指纹 409
    fingerprint = hashlib.sha256(
        (contentHash + mime + (document_type or "")).encode("utf-8")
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
                response.status_code = status.HTTP_200_OK
                return existingIntent.response_ref
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="同幂等键的请求仍在处理中，请稍后重试",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="同幂等键但内容不同（幂等冲突）",
        )

    # 5) 内容去重预检（同一文件已入库 ⇒ 409；在写 MinIO 之前拦下，避免孤儿对象）
    existingDoc = await service.findByContentHash(session, contentHash)
    if existingDoc is not None:
        raise ConflictError(
            MSG_DOCUMENT_CONTENT_EXISTS.format(
                document_id=existingDoc.document_id
            )
        )

    objectName = buildSourceObjectName(contentHash, filename)
    docId = document_id or f"DOC-{uuid.uuid4().hex[:12].upper()}"
    docName = filename[:255]
    createdObject = False

    try:
        # 6) 流式写 MinIO（内容寻址；已存在则跳过，避免重复写与误删）
        if sourceObjectExists(objectName):
            storageUrl = f"s3://{DEFAULT_BUCKET}/{objectName}"
        else:
            storageUrl = putSourceObjectStream(
                objectName, stream, mime, length=fileSize
            )
            createdObject = True

        # 7) 同事务：intent → catalog → job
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

        receipt = {
            "id": catalogId,
            "documentId": docId,
            "jobId": jobId,
            "sourceStatus": "STORED",
            "processingStatus": "QUEUED" if jobId is not None else "ARCHIVED",
            "searchStatus": "NOT_PUBLISHED",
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
    except ObjectStorageError as exc:
        await session.rollback()
        logger.exception("异步上传源文件留存失败: filename=%s", filename)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=MSG_DOCUMENT_SOURCE_STORE_FAILED,
        ) from exc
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


# ---------------------------------------------------------------------------
# 文档处理任务（批 0：进度查询 + RETRY / REINDEX）
# ---------------------------------------------------------------------------


async def _findActiveJob(session: AsyncSession, catalogId: int) -> Any:
    """取该 catalog 的活动任务（QUEUED/LEASED/RUNNING），至多一条。"""
    from sqlalchemy import select

    from app.domain.document_pipeline_models import DocumentProcessingJob

    return (
        await session.execute(
            select(DocumentProcessingJob)
            .where(
                DocumentProcessingJob.catalog_id == catalogId,
                DocumentProcessingJob.state.in_(ACTIVE_JOB_STATES),
            )
            .limit(1)
        )
    ).scalars().first()


@router.get(
    "/{catalogId:int}/processing",
    summary="文档处理进度（阶段/页数/诊断）",
)
async def getDocumentProcessing(
    catalogId: int,
    _user=Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """返回该文档**最新**处理任务的阶段/状态/页数/诊断。

    ACL 先行（与详情端点同口径）：目录不存在 ⇒ 404；无密级权限 ⇒ 403。
    目录存在但无任务 ⇒ 404（仅归档 ``ARCHIVE_ONLY`` 或旧同步上传）。
    """
    from sqlalchemy import select

    from app.domain.document_pipeline_models import DocumentProcessingJob

    await service.getDocument(session, catalogId, user=_user)
    job = (
        await session.execute(
            select(DocumentProcessingJob)
            .where(DocumentProcessingJob.catalog_id == catalogId)
            .order_by(DocumentProcessingJob.id.desc())
            .limit(1)
        )
    ).scalars().first()
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="该文档没有处理任务（可能为仅归档或旧上传）",
        )
    return {
        "catalogId": catalogId,
        "jobId": job.id,
        "stage": job.stage,
        "state": job.state,
        "attempt": job.attempt,
        "pageCount": job.page_count,
        "durationMs": job.duration_ms,
        "errorCode": job.error_code,
        "errorMessage": job.error_message,
    }


@router.post(
    "/{catalogId:int}/jobs",
    status_code=status.HTTP_202_ACCEPTED,
    summary="处理任务操作（RETRY 重试失败 / REINDEX 重建索引）",
)
async def createDocumentJob(
    catalogId: int,
    payload: DocumentJobCreate,
    admin=Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """RETRY：最新 FAILED ⇒ QUEUED（``attempt`` 保留）；REINDEX：重新登记完整任务。

    同 catalog 已有活动任务（QUEUED/LEASED/RUNNING）⇒ 幂等返回既有任务
    （``deduplicated=True``）；部分唯一索引在并发下兜底同一语义。
    """
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    from app.domain.document_pipeline_models import DocumentProcessingJob

    active = await _findActiveJob(session, catalogId)
    if active is not None:
        return {
            "jobId": active.id,
            "deduplicated": True,
            "state": active.state,
        }

    if payload.kind == "RETRY":
        failed = (
            await session.execute(
                select(DocumentProcessingJob)
                .where(
                    DocumentProcessingJob.catalog_id == catalogId,
                    DocumentProcessingJob.state == "FAILED",
                )
                .order_by(DocumentProcessingJob.id.desc())
                .limit(1)
            )
        ).scalars().first()
        if failed is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="没有可重试的失败任务",
            )
        # FAILED → QUEUED：attempt 保留（由 Worker 继续计数），清诊断与租约残留
        failed.state = "QUEUED"
        failed.next_run_at = datetime.now(UTC)
        failed.error_code = None
        failed.error_message = None
        failed.lease_token = None
        failed.lease_until = None
        jobId = failed.id
        await session.commit()
        return {"jobId": jobId, "deduplicated": False, "state": "QUEUED"}

    # REINDEX：目录必须存在（不存在 ⇒ NotFoundError 404）
    await service.getDocument(session, catalogId, user=admin)
    job = DocumentProcessingJob(
        catalog_id=catalogId,
        stage="PARSE",
        state="QUEUED",
        next_run_at=datetime.now(UTC),
    )
    session.add(job)
    await session.flush()
    jobId = job.id
    try:
        await session.commit()
    except IntegrityError:
        # 并发重建：另一请求已登记活动任务 ⇒ 复用赢家（部分唯一索引兜底）
        await session.rollback()
        winner = await _findActiveJob(session, catalogId)
        if winner is not None:
            return {
                "jobId": winner.id,
                "deduplicated": True,
                "state": winner.state,
            }
        raise
    return {"jobId": jobId, "deduplicated": False, "state": "QUEUED"}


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
    from sqlalchemy import select

    from app.domain.models import SessionMessage
    from app.services.messages_zh import MSG_SESSION_NOT_OWNED
    from app.services.rag_qa_service import RagQaService
    from app.services.rag_service import RagError
    from app.services.stream_events import EVENT_ERROR, StreamEvent

    # ownership 守卫：session 不属于当前用户 → 422
    # 新 sessions 允许（count==0 → 无已有行）；已有行但 user_id 不匹配 → 拒绝
    if dto.session_id:
        stmt = (
            select(SessionMessage.user_id)
            .where(
                SessionMessage.session_id == dto.session_id,
                SessionMessage.channel == "doc_qa",
            )
            .limit(1)
        )
        result = await session.execute(stmt)
        existing_user_id = result.scalar()
        if existing_user_id is not None and existing_user_id != _user.userId:
            raise HTTPException(status_code=422, detail=MSG_SESSION_NOT_OWNED)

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
