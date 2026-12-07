"""文档处理任务 API（批 0：处理进度查询 + RETRY / REINDEX）。

挂在 /api/v1/documents（与 ``documents`` 路由**同 prefix / 同 tags / 同依赖**）：
  GET  /api/v1/documents/{catalogId}/processing   处理进度（阶段/页数/诊断）
  POST /api/v1/documents/{catalogId}/jobs          处理任务操作（RETRY/REINDEX）

为什么单独成文件：``documents.py`` 已逼近仓库单文件 800 行上限，
processing/jobs 两个端点连同 ``ACTIVE_JOB_STATES`` 常量迁到这里。

**诊断字段的可见性**：``errorCode`` / ``errorMessage`` 是服务端排障用
（Worker 写入的是原始异常文本，可能含内部路径 / 桶名 / 驱动错误），
故**仅 admin 可见**；普通读者拿到的同名字段恒为 ``null``（字段保留 ⇒
前端响应结构稳定）。判据与 ``app.dependencies.requireAdmin`` 完全同源
（``"admin" in user.roles``），不另造一套。

**去重语义（与 kind 无关）**：活动任务检查发生在 kind 分派**之前** ⇒
``RETRY`` 打到已有活动任务的 catalog 时，返回既有活动任务
（``deduplicated=true``），**不动**任何 FAILED 行。

**kind 双词汇对照（批 3b Task 5 / F5）**：HTTP 请求的 ``kind``
（``RETRY`` / ``REINDEX`` / ``REINDEX_INDEX``）与 DB 行上的 ``job.kind``
（``FULL`` / ``INDEX_ONLY``，迁移 0191）是两套词汇——
``REINDEX`` → ``FULL``（完整管线，重跑解析，批 2a 语义不变）；
``REINDEX_INDEX`` → ``INDEX_ONLY``（只跑 INDEX 段）；``RETRY`` 不落新行
（重置既有 FAILED 行，行上 ``kind`` 原样保留 ⇒ 重试不改变消费形态）。
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import case, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.documents import getDocumentService
from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.document_pipeline_models import (
    ACTIVE_VERSION_STATES,
    VERSION_STATUS_PENDING,
    DocumentProcessingJob,
    DocumentVersion,
)
from app.domain.schemas import DocumentIndexRollbackCreate, DocumentJobCreate
from app.infrastructure.database import getSessionFactory
from app.services.document_index_publish_service import rollbackToVerifiedRun
from app.services.document_reindex_service import (
    JOB_KIND_FULL,
    JOB_KIND_INDEX_ONLY,
)
from app.services.document_service import DocumentService
from app.services.document_version_publish_gate import (
    isVersionPublishDue,
    todayUtc,
)

logger = logging.getLogger(__name__)

router = APIRouter()

#: 活动任务状态（QUEUED/LEASED/RUNNING）：受部分唯一索引
#: ``uq_document_job_active_catalog`` 约束，同 catalog 至多一条
#: （迁移 0175）。**必须与索引谓词逐字一致**（守卫测试见
#: ``app/tests/unit/test_document_pipeline_models.py``）。
ACTIVE_JOB_STATES: tuple[str, ...] = ("QUEUED", "LEASED", "RUNNING")

#: 发布态（processing 响应的加性字段 ``publishState``）：活动版本待生效 /
#: 已生效（含无版本行、已发布、PENDING 但 ``effective_at`` 已到）。
PUBLISH_STATE_PUBLISHED = "PUBLISHED"
PUBLISH_STATE_AWAITING_EFFECTIVE = "AWAITING_EFFECTIVE"


def _derivePublishState(version: DocumentVersion | None) -> str:
    """活动版本 → 发布态。

    仅当活动版本是 PENDING 且 ``effective_at`` 未到 ⇒ ``AWAITING_EFFECTIVE``；
    其余一律 ``PUBLISHED``（无版本行、已发布、到期未处理的 PENDING 都不算
    「待生效」——后者的发布由到期促进任务推进）。
    """
    if (
        version is not None
        and version.status == VERSION_STATUS_PENDING
        and not isVersionPublishDue(version.effective_at, today=todayUtc())
    ):
        return PUBLISH_STATE_AWAITING_EFFECTIVE
    return PUBLISH_STATE_PUBLISHED


async def _findActiveJob(
    session: AsyncSession, catalogId: int
) -> DocumentProcessingJob | None:
    """取该 catalog 的活动任务（QUEUED/LEASED/RUNNING），至多一条。"""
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


async def _resolveActiveConflict(
    session: AsyncSession, catalogId: int
) -> dict:
    """并发写冲突后的收敛：复用赢家 ⇒ 202 deduplicated；无赢家 ⇒ 409。

    为什么可能查不到赢家：赢家的行在冲突被检出后、我们复查之前已被推进到
    终态（不再属于活动态），或赢家事务整体回滚 ⇒ 没有可复用的活动任务。
    此时**明确 409**（语义 = 可重试），而不是把异常抛成 500（500 会让前端
    误判为服务端故障、也无法区分「稍后重试」与「永久失败」）。
    """
    winner = await _findActiveJob(session, catalogId)
    if winner is not None:
        logger.info(
            "文档处理任务并发冲突：复用活动任务 catalogId=%s jobId=%s",
            catalogId,
            winner.id,
        )
        return {"jobId": winner.id, "deduplicated": True, "state": winner.state}
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="并发冲突：该文档的处理任务登记未成功，请稍后重试",
    )


async def _retryFailedJob(session: AsyncSession, catalogId: int) -> dict:
    """RETRY：最新 FAILED ⇒ QUEUED（**attempt 归零**，清诊断与租约残留）。

    单条条件 UPDATE 完成「取最新 FAILED + 改状态」，天然原子（不读-改-写）。

    **attempt 必须归零**：Worker 的失败语义是「``attempt + 1 >= 3`` ⇒ FAILED
    （终态），否则回 QUEUED 并按 ``60s × 2^attempt`` 退避」。FAILED 行必然
    ``attempt >= 3``，若 RETRY 保留计数 ⇒ 重试后只剩**一次**执行机会且失败
    即回 FAILED，退避阶梯（计划的全局约束）永久失效。归零后每一次人工重试
    都重新获得完整的 3 次退避阶梯。

    **看板时间戳（批 5c / 0197）**：新一轮 attempt ⇒ ``finished_at`` 与
    ``attempt_started_at`` 置空（前者是上一轮的终态锚点，留着会把还在排队的
    任务算进上一轮窗口；后者是上一轮 attempt 的起点，由下一次领取重落）；
    ``first_started_at`` **保留**（看板要的是「累计首次等待」，人工重试不该
    抹掉历史起点）。

    无 FAILED 行 ⇒ 404（无任务可重试）。
    """
    latestFailedId = (
        select(DocumentProcessingJob.id)
        .where(
            DocumentProcessingJob.catalog_id == catalogId,
            DocumentProcessingJob.state == "FAILED",
        )
        .order_by(DocumentProcessingJob.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    try:
        row = (
            await session.execute(
                update(DocumentProcessingJob)
                .where(DocumentProcessingJob.id == latestFailedId)
                .values(
                    state="QUEUED",
                    attempt=0,
                    next_run_at=datetime.now(UTC),
                    error_code=None,
                    error_message=None,
                    lease_token=None,
                    lease_until=None,
                    # 批 5c（0197）：新一轮 attempt ⇒ 清掉上一轮的 attempt 起点与
                    # 终态时间（否则看板把「还在排队」的任务算进上一轮终态窗口）；
                    # ``first_started_at`` **保留**（看板要的是累计首次等待）。
                    attempt_started_at=None,
                    finished_at=None,
                )
                .returning(DocumentProcessingJob.id)
                .execution_options(synchronize_session=False)
            )
        ).first()
    except IntegrityError:
        # 并发：同 catalog 冒出了活动任务 ⇒ 本次 RETRY 撞部分唯一索引
        await session.rollback()
        return await _resolveActiveConflict(session, catalogId)
    if row is None:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="没有可重试的失败任务",
        )
    await session.commit()
    return {"jobId": row.id, "deduplicated": False, "state": "QUEUED"}


async def _createReindexJob(
    session: AsyncSession, catalogId: int, *, jobKind: str = JOB_KIND_FULL
) -> dict:
    """REINDEX / REINDEX_INDEX：登记一条新的 QUEUED job（Worker 消费）。

    ``jobKind``（批 3b Task 5，迁移 0191）：``FULL`` = 完整管线（stage 从
    PARSE 起，现状语义）；``INDEX_ONLY`` = 只跑 INDEX 段（stage 从 INDEX 起
    ——无解析段可推进；失败重试经 RETRY 保留 kind，仍是 INDEX_ONLY）。

    ``flush()`` 必须在 try 内：显式 flush 立即发出 INSERT（``autoflush=False``
    不影响显式 flush），部分唯一索引冲突正是在这里抛出 ⇒ 漏出去就是 500。
    """
    job = DocumentProcessingJob(
        catalog_id=catalogId,
        kind=jobKind,
        stage="PARSE" if jobKind == JOB_KIND_FULL else "INDEX",
        state="QUEUED",
        next_run_at=datetime.now(UTC),
    )
    session.add(job)
    try:
        await session.flush()
        jobId = job.id
        await session.commit()
    except IntegrityError:
        # 并发重建：另一请求已登记活动任务 ⇒ 复用赢家（部分唯一索引兜底）
        await session.rollback()
        return await _resolveActiveConflict(session, catalogId)
    return {"jobId": jobId, "deduplicated": False, "state": "QUEUED"}


@router.get(
    "/{catalogId:int}/processing",
    summary="文档处理进度（阶段/页数；失败诊断仅 admin 可见）",
)
async def getDocumentProcessing(
    catalogId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """返回该文档**最新**处理任务的阶段/状态/页数/诊断。

    ACL 先行（与详情端点同口径）：目录不存在 ⇒ 404；无密级权限 ⇒ 403。
    目录存在但无任务 ⇒ 404（仅归档 ``ARCHIVE_ONLY`` 或旧同步上传）。

    ``errorCode`` / ``errorMessage`` 是服务端排障用（原始异常文本），
    非 admin 一律返回 ``null``（字段保留 ⇒ 响应结构稳定）。
    """
    await service.getDocument(session, catalogId, user=user)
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
    # 活动版本（同一快照查询口径：换版期间 PUBLISHED 与 PENDING 并存 ⇒
    # 优先 PENDING，那才是正在处理/待发布的版本）。无版本行的存量目录 ⇒ null。
    version = (
        await session.execute(
            select(DocumentVersion)
            .where(
                DocumentVersion.catalog_id == catalogId,
                DocumentVersion.status.in_(ACTIVE_VERSION_STATES),
            )
            .order_by(
                case((DocumentVersion.status == VERSION_STATUS_PENDING, 0), else_=1)
            )
            .limit(1)
        )
    ).scalars().first()
    canSeeDiagnostics = "admin" in (user.roles or [])
    effectiveAt = version.effective_at if version is not None else None
    return {
        "catalogId": catalogId,
        "jobId": job.id,
        "stage": job.stage,
        "state": job.state,
        "attempt": job.attempt,
        "pageCount": job.page_count,
        "durationMs": job.duration_ms,
        "versionNo": version.version_no if version else None,
        "versionLabel": version.version_label if version else None,
        # 加性字段（旧前端忽略）：活动版本待生效时可观测。
        "publishState": _derivePublishState(version),
        "effectiveAt": effectiveAt.isoformat() if effectiveAt else None,
        "errorCode": job.error_code if canSeeDiagnostics else None,
        "errorMessage": job.error_message if canSeeDiagnostics else None,
    }


@router.post(
    "/{catalogId:int}/jobs",
    status_code=status.HTTP_202_ACCEPTED,
    summary=(
        "处理任务操作（RETRY 重试失败 / REINDEX 重建索引）；"
        "同 catalog 已有活动任务（QUEUED/LEASED/RUNNING）则幂等返回既有任务"
    ),
)
async def createDocumentJob(
    catalogId: int,
    payload: DocumentJobCreate,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """RETRY：最新 FAILED ⇒ QUEUED（**attempt 归零**，重新获得完整退避阶梯）；
    REINDEX：重新登记一个完整处理任务（目录须存在）；
    REINDEX_INDEX（批 3b Task 5）：只跑 INDEX 段（沿用 READY parse_run，
    不重新解析/不新建 parse_run，发布链与首次索引一致）。

    **去重语义（先于 kind 分派）**：同 catalog 存在活动任务
    （QUEUED/LEASED/RUNNING）⇒ 幂等返回既有任务（``deduplicated=True``），
    **无论 kind 是 RETRY / REINDEX / REINDEX_INDEX**，且不改动任何既有行
    （RETRY 打到活动任务上时，那条 FAILED 行保持 FAILED）。
    部分唯一索引在并发下兜底同一语义（冲突 ⇒ 复用赢家 ⇒ deduplicated=true）。
    """
    active = await _findActiveJob(session, catalogId)
    if active is not None:
        return {
            "jobId": active.id,
            "deduplicated": True,
            "state": active.state,
        }

    if payload.kind == "RETRY":
        return await _retryFailedJob(session, catalogId)

    # REINDEX / REINDEX_INDEX：目录必须存在（不存在 ⇒ NotFoundError 404）
    await service.getDocument(session, catalogId, user=admin)
    jobKind = JOB_KIND_INDEX_ONLY if payload.kind == "REINDEX_INDEX" else JOB_KIND_FULL
    return await _createReindexJob(session, catalogId, jobKind=jobKind)


@router.post(
    "/{catalogId:int}/index-runs/rollback",
    summary="回退到上一 VERIFIED 向量批次（v2 检索指针回切；不删新批次）",
)
async def rollbackDocumentIndexRun(
    catalogId: int,
    payload: DocumentIndexRollbackCreate | None = None,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """把 ``published_index_run_id`` 切回上一 VERIFIED 批次（批 3b 设计 T6）。

    ``targetIndexRunId`` 缺省 = 当前指针之外的最近一个 VERIFIED 批次；显式
    指定须为该目录的 VERIFIED 批次（RETIRED 批次 v2 数据已删 ⇒ 409 不可
    复活）。回退不删新批次——原指针批次仍在保留窗口内，可再切回。
    照 reassign-template 的 admin 形态：ACL 先行（目录不存在 ⇒ 404、
    无权限 ⇒ 403），随后领域异常按 ``statusForError`` 统一映射。
    """
    await service.getDocument(session, catalogId, user=admin)
    return await rollbackToVerifiedRun(
        getSessionFactory(),
        catalogId=catalogId,
        targetIndexRunId=payload.target_index_run_id if payload else None,
    )
