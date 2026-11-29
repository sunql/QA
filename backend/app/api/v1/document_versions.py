"""文档业务版本 API（批 1）：换版端点 + 版本历史。

挂在 ``/api/v1/documents``（与 ``documents`` / ``document_jobs`` **同 prefix /
同 tags / 同依赖**，且注册顺序在 ``documents`` 之前——``{catalogId:int}``
比 ``{documentKey}`` 更精确）：

  POST /api/v1/documents/{catalogId:int}/versions   换版（admin-only）
  GET  /api/v1/documents/{catalogId:int}/versions   版本历史（有密级权限即可）

换版只做「登记」：写一行 PENDING 版本 + 一个 QUEUED 处理任务 + 一条
COMMITTED 意图，**不切发布指针、不动 catalog 投影**；Worker 成功后在同一
事务里完成切换（Task 5）。

**活动行语义**：迁移 0176 的部分唯一索引
``uq_document_version_active_catalog`` 谓词是 ``status = 'PENDING'`` ——
每 catalog 至多**一个待发布版本**。PUBLISHED 不在谓词内 ⇒ 换版期间旧
PUBLISHED 与新 PENDING **并存**（检索在 Worker 原子切换前继续命旧版本）。
登记只让位**残留 PENDING**（失败任务后残留在库里的那一行）→ SUPERSEDED；
**绝不**翻转现行 PUBLISHED。「换版进行中不能再换」由活动 **job** 检查承担
（队列中的 job ⇒ 409 dedup），不由版本索引承担。

**幂等 / 补偿**：``Idempotency-Key`` 在 ``(actor_scope, key)`` 作用域内唯一，
``actor_scope`` 用 ``"version:{userId}"``（与 upload-async 的 ``{userId}``
隔离键命名空间）。接收是内容寻址写 MinIO；任何登记前拒绝（幂等冲突 /
同字节 / 活动任务）与提交失败都只删**本请求新建**的对象
（``created_object=False`` 时保守不删，避免误删他人文档的源文件）。
"""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, date, datetime

from fastapi import (
    APIRouter,
    Depends,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.document_jobs import _findActiveJob
from app.api.v1.documents import getDocumentService
from app.config import getSettings
from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.document_pipeline_models import (
    VERSION_STATUS_PENDING,
    VERSION_STATUS_SUPERSEDED,
    DocumentProcessingJob,
    DocumentUploadIntent,
    DocumentVersion,
)
from app.domain.exceptions import ConflictError
from app.infrastructure.object_storage import (
    ObjectStorageError,
    deleteSourceObject,
)
from app.services.document_receive import ReceivedSource, receiveUploadedSource
from app.services.document_service import DocumentService
from app.services.messages_zh import MSG_DOCUMENT_SOURCE_STORE_FAILED

logger = logging.getLogger(__name__)

router = APIRouter()

_MSG_ASYNC_DISABLED = "异步上传暂未启用，请使用 POST /documents/upload"
_MSG_ACTIVE_JOB = "已有处理中的任务，请等待当前版本处理完成"
_IDEM_KEY_MAX_LEN = 64
_ACTOR_SCOPE_MAX_LEN = 64
_VERSION_LABEL_MAX_LEN = 20


def _fingerprint(catalogId: int, received: ReceivedSource) -> str:
    """请求指纹：catalogId + 内容哈希 + MIME。

    upload-async 用 ``contentHash + mime + documentType``；换版没有
    ``documentType``，但**必须**带上 ``catalogId``——意图键是
    ``(actor_scope, key)`` 全局唯一，同一 admin 拿同一键打到不同 catalog
    时必须判为「同键不同内容」，不能让第二次请求重放**别的目录**的回执。
    """
    raw = f"{catalogId}\n{received.content_hash}\n{received.mime_type}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _discardReceivedObject(received: ReceivedSource) -> None:
    """登记前被拒绝/提交失败时，删除本请求新建的源对象（best-effort）。

    内容寻址键含文件名 ⇒ 同内容改文件名会写到**不同**对象名；不清理会永久
    泄漏源文件。``created_object=False``（对象本就存在）时**不删**——它可能
    正是已提交目录/并发赢家引用的源文件。删除失败只记日志，不掩盖原异常。
    """
    if not received.created_object:
        return
    try:
        deleteSourceObject(received.object_name)
    except Exception:
        logger.exception(
            "补偿删除源对象失败（换版登记）: objectName=%s",
            received.object_name,
        )


async def _receive(
    file: UploadFile, *, filename: str, mime: str
) -> ReceivedSource:
    """接收源文件；MinIO 基础设施故障映射为 503（与 upload-async 同口径）。"""
    try:
        return await receiveUploadedSource(
            file=file, mime=mime, filename=filename
        )
    except ObjectStorageError as exc:
        logger.exception("换版源文件留存失败: filename=%s", filename)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=MSG_DOCUMENT_SOURCE_STORE_FAILED,
        ) from exc


async def _loadPublishedVersion(
    session: AsyncSession, catalog
) -> DocumentVersion | None:
    """按发布指针取现行 PUBLISHED 版本（指针 NULL ⇒ None，跳过同字节守卫）。

    只认 ``catalog.published_version_id``：换版期间新 PENDING 行不是「当前
    发布版本」，拿它做同字节判断会把「与待发布内容同字节的合法重试」误拒。
    """
    if catalog.published_version_id is None:
        return None
    return await session.get(DocumentVersion, catalog.published_version_id)


def _parseEffectiveDate(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="effectiveDate 须为 YYYY-MM-DD",
        ) from exc


def _versionToDict(version: DocumentVersion) -> dict:
    """版本行 → camelCase 响应（snake_case DB 列；nulls 原样保留）。"""
    return {
        "id": version.id,
        "versionNo": version.version_no,
        "versionLabel": version.version_label,
        "status": version.status,
        "sha256": version.sha256,
        "mimeType": version.mime_type,
        "fileSize": version.file_size,
        "effectiveAt": (
            version.effective_at.isoformat() if version.effective_at else None
        ),
        "createdBy": version.created_by,
        "createdAt": (
            version.created_time.isoformat() if version.created_time else None
        ),
    }


@router.get(
    "/{catalogId:int}/versions",
    summary="文档版本历史（version_no 降序）",
)
async def listDocumentVersions(
    catalogId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> list[dict]:
    """返回该目录全部版本行（含历史 SUPERSEDED），version_no 降序。

    ACL 先行（与详情端点同口径）：目录不存在 ⇒ 404；无密级权限 ⇒ 403。
    """
    await service.getDocument(session, catalogId, user=user)
    rows = (
        await session.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .order_by(DocumentVersion.version_no.desc())
        )
    ).scalars().all()
    return [_versionToDict(row) for row in rows]


@router.post(
    "/{catalogId:int}/versions",
    status_code=status.HTTP_202_ACCEPTED,
    summary="换版：登记 PENDING 版本 + QUEUED 处理任务（admin）",
)
async def createDocumentVersion(
    catalogId: int,
    request: Request,
    file: UploadFile,
    version_label: str = Form(default="", alias="versionLabel"),
    effective_date: str | None = Form(default=None, alias="effectiveDate"),
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """换版登记：202 回执，解析/索引由 Worker 执行。

    - 开关 ``DOCUMENT_ASYNC_ENABLED`` 关闭 ⇒ 409，提示改用旧接口。
    - ``Idempotency-Key`` 必填：同键同指纹 ⇒ 200 重放首次回执；同键不同指纹
      ⇒ 409。缺少 ⇒ 400。
    - 同活动任务（QUEUED/LEASED/RUNNING）⇒ 409 + ``deduplicated=true`` +
      既有 ``jobId``（不新建版本行，也不落对象）。
    - 同字节（与**当前发布版本** sha256 相同，按 ``catalog.published_version_id``；
      指针 NULL ⇒ 跳过）⇒ 409（detail 含当前 versionLabel）。
    - ``versionLabel`` 缺省为 ``v{versionNo}.0``（与 upload-async 的 v1.0 口径一致）。

    登记只把**残留 PENDING** 置 SUPERSEDED；旧 PUBLISHED 保持不动，
    与新 PENDING 并存直到 Worker 原子切换（Task 5）。
    """
    # 1) ACL：admin + 密级（404/403 由 getDocument 抛）
    catalog = await service.getDocument(session, catalogId, user=admin)

    # 2) 降级开关（与 upload-async 同文案）
    if not getSettings().documentAsyncEnabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_MSG_ASYNC_DISABLED,
        )

    # 3) 参数校验（流式读之前先挡非法元数据）
    idemKey = (request.headers.get("Idempotency-Key") or "").strip()
    if not idemKey:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="缺少 Idempotency-Key header",
        )
    if len(idemKey) > _IDEM_KEY_MAX_LEN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Idempotency-Key 过长（≤{_IDEM_KEY_MAX_LEN} 字符）",
        )
    actorScope = f"version:{admin.userId}"
    if len(actorScope) > _ACTOR_SCOPE_MAX_LEN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="调用方作用域标识过长（≤64 字符）",
        )
    label = version_label.strip()
    if len(label) > _VERSION_LABEL_MAX_LEN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"versionLabel 过长（≤{_VERSION_LABEL_MAX_LEN} 字符）",
        )
    effDate = _parseEffectiveDate(effective_date)

    filename = file.filename or "upload"
    mime = file.content_type or "application/octet-stream"

    intentStmt = select(DocumentUploadIntent).where(
        DocumentUploadIntent.actor_scope == actorScope,
        DocumentUploadIntent.idempotency_key == idemKey,
    )

    # 4) 幂等：键已存在 ⇒ 必须先接收才能比较指纹（同键同内容 ⇒ 200 重放）。
    existingIntent = (
        (await session.execute(intentStmt)).scalars().first()
    )
    if existingIntent is not None:
        received = await _receive(file, filename=filename, mime=mime)
        fingerprint = _fingerprint(catalogId, received)
        if existingIntent.request_fingerprint == fingerprint:
            if existingIntent.response_ref:
                # 重放：本次若因改名写了新对象，它不会被任何版本行引用。
                _discardReceivedObject(received)
                return JSONResponse(
                    content=existingIntent.response_ref,
                    status_code=status.HTTP_200_OK,
                )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="同幂等键的请求仍在处理中，请稍后重试",
            )
        _discardReceivedObject(received)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="同幂等键但内容不同（幂等冲突）",
        )

    # 5) 活动任务去重（在接收之前：命中即拒绝，不落对象）。
    activeJob = await _findActiveJob(session, catalogId)
    if activeJob is not None:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "detail": _MSG_ACTIVE_JOB,
                "deduplicated": True,
                "jobId": activeJob.id,
                "state": activeJob.state,
            },
        )

    # 6) 接收源文件（413/400/503 由管线抛出）
    received = await _receive(file, filename=filename, mime=mime)
    fingerprint = _fingerprint(catalogId, received)

    try:
        # 7) 同字节守卫：与**当前发布版本**同内容 ⇒ 409（指针 NULL ⇒ 跳过）
        publishedVersion = await _loadPublishedVersion(session, catalog)
        if (
            publishedVersion is not None
            and publishedVersion.sha256 == received.content_hash
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "与当前发布版本内容相同："
                    f"{publishedVersion.version_label}，请上传不同内容的文件"
                ),
            )

        # 8) 同事务：让位旧活动行 → 算 version_no → PENDING 行 → intent → job
        intent = DocumentUploadIntent(
            actor_scope=actorScope,
            idempotency_key=idemKey,
            request_fingerprint=fingerprint,
            object_key=received.object_name,
            state="RECEIVED",
        )
        session.add(intent)

        # 0176 部分唯一索引每 catalog 至多一个 PENDING ⇒ 残留 PENDING（如
        # 失败任务从未发布过的那行）必须在本事务内让位。**PUBLISHED 不动**：
        # 旧版本保持现行，直到 Worker 原子切换（Task 5）。
        await session.execute(
            update(DocumentVersion)
            .where(
                DocumentVersion.catalog_id == catalogId,
                DocumentVersion.status == VERSION_STATUS_PENDING,
            )
            .values(status=VERSION_STATUS_SUPERSEDED)
            .execution_options(synchronize_session=False)
        )

        maxNo = (
            await session.execute(
                select(
                    func.coalesce(func.max(DocumentVersion.version_no), 0)
                ).where(DocumentVersion.catalog_id == catalogId)
            )
        ).scalar_one()
        versionNo = int(maxNo) + 1
        versionLabel = label or f"v{versionNo}.0"

        version = DocumentVersion(
            catalog_id=catalogId,
            version_no=versionNo,
            version_label=versionLabel,
            source_key=received.object_url,
            sha256=received.content_hash,
            mime_type=received.mime_type,
            file_size=received.file_size,
            effective_at=effDate,
            created_by=admin.userId,
            status=VERSION_STATUS_PENDING,
        )
        session.add(version)
        await session.flush()  # autoflush=False ⇒ 显式 flush 拿 version.id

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
            "catalogId": catalogId,
            "versionId": version.id,
            "versionNo": versionNo,
            "versionLabel": versionLabel,
            "jobId": jobId,
            "sourceStatus": "STORED",
            "processingStatus": "QUEUED",
            "publishedStatus": "PENDING",
        }
        intent.state = "COMMITTED"
        intent.response_ref = receipt
        await session.commit()
    except IntegrityError as exc:
        # 9) 并发冲突：先回滚再收敛——能重放赢家就重放，否则 409（不是 500）。
        await session.rollback()
        winner = (
            (await session.execute(intentStmt)).scalars().first()
        )
        if (
            winner is not None
            and winner.request_fingerprint == fingerprint
            and winner.response_ref
        ):
            # 重放赢家回执；**不删**本请求对象（内容寻址下同一 key 可能正是
            # 赢家那份，删了会打断已提交版本行的源文件）。
            return JSONResponse(
                content=winner.response_ref,
                status_code=status.HTTP_200_OK,
            )
        concurrentJob = await _findActiveJob(session, catalogId)
        if concurrentJob is not None:
            _discardReceivedObject(received)
            return JSONResponse(
                status_code=status.HTTP_409_CONFLICT,
                content={
                    "detail": _MSG_ACTIVE_JOB,
                    "deduplicated": True,
                    "jobId": concurrentJob.id,
                    "state": concurrentJob.state,
                },
            )
        _discardReceivedObject(received)
        raise ConflictError("并发换版冲突，请稍后重试") from exc
    except HTTPException:
        # 同字节守卫等预检拒绝：本请求新建的对象必须清理（原异常不掩盖）。
        await session.rollback()
        _discardReceivedObject(received)
        raise
    except Exception:
        await session.rollback()
        _discardReceivedObject(received)
        raise

    return receipt
