"""到期促进：已到 ``effective_at`` 仍 PENDING 的版本 → 登记 ``INDEX_ONLY`` 任务。

不新造发布事务：到期后的 v1 补写 + v2 发布 + 版本切换全部由既有 INDEX_ONLY
管线完成（唯一写路径）。本模块只负责「什么时候登记任务」，且**绝不抛**。
"""

from __future__ import annotations

import logging
import time
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from app.domain.document_pipeline_models import (
    PARSE_STATUS_READY,
    VERSION_STATUS_PENDING,
    DocumentParseRun,
    DocumentProcessingJob,
    DocumentVersion,
)
from app.services.document_reindex_service import JOB_KIND_INDEX_ONLY

logger = logging.getLogger(__name__)

#: 活动任务状态（与 app/api/v1/document_jobs.py 的 ACTIVE_JOB_STATES 同值；
#: 此处不 import API 模块以免服务层依赖路由层）。
ACTIVE_JOB_STATES: tuple[str, ...] = ("QUEUED", "LEASED", "RUNNING")

#: 空闲轮促进的最小间隔（秒）。
PROMOTE_INTERVAL_SECONDS = 60.0

#: 单轮最多登记的候选数：候选量大时避免长时间占用空闲轮（剩余候选下一轮
#: 继续；两轮之间隔 ``PROMOTE_INTERVAL_SECONDS``）。
PROMOTE_BATCH_LIMIT = 50

_lastPromoteAt: float = 0.0


def resetPromotionThrottle() -> None:
    """测试用：清节流状态。"""
    global _lastPromoteAt
    _lastPromoteAt = 0.0


def _dueCandidatesStmt(today: date):
    """到期候选：PENDING + effective_at ≤ today + 该 catalog 的最新版本行。

    最多取 :data:`PROMOTE_BATCH_LIMIT` 行，剩余由下一轮空闲轮继续。
    """
    newest = aliased(DocumentVersion)
    return (
        select(DocumentVersion.id, DocumentVersion.catalog_id)
        .where(
            DocumentVersion.status == VERSION_STATUS_PENDING,
            DocumentVersion.effective_at.is_not(None),
            DocumentVersion.effective_at <= today,
            DocumentVersion.id == (
                select(newest.id)
                .where(newest.catalog_id == DocumentVersion.catalog_id)
                .order_by(newest.id.desc())
                .limit(1)
                .scalar_subquery()
            ),
        )
        .limit(PROMOTE_BATCH_LIMIT)
    )


async def promoteDueVersions(
    session_factory: async_sessionmaker[AsyncSession], *, now: datetime
) -> list[int]:
    """为到期候选登记 ``INDEX_ONLY`` 任务，返回新登记的 job id。绝不抛。"""
    created: list[int] = []
    try:
        async with session_factory() as session:
            candidates = (
                await session.execute(_dueCandidatesStmt(now.date()))
            ).all()
        for versionId, catalogId in candidates:
            jobId = await _enqueueIfEligible(session_factory, versionId, catalogId, now)
            if jobId is not None:
                created.append(jobId)
    except Exception as exc:  # noqa: BLE001 —— 促进失败不影响 Worker 主循环
        logger.warning("到期促进扫描失败（下一轮重试）：%r", exc)
    return created


async def _isStillDue(
    session: AsyncSession, versionId: int, catalogId: int, today: date
) -> bool:
    """事务内复核候选条件（防扫描后版本被删除/取代/被更新版本顶替）。"""
    newest = aliased(DocumentVersion)
    row = (
        await session.execute(
            select(DocumentVersion.id).where(
                DocumentVersion.id == versionId,
                DocumentVersion.catalog_id == catalogId,
                DocumentVersion.status == VERSION_STATUS_PENDING,
                DocumentVersion.effective_at.is_not(None),
                DocumentVersion.effective_at <= today,
                DocumentVersion.id == (
                    select(newest.id)
                    .where(newest.catalog_id == DocumentVersion.catalog_id)
                    .order_by(newest.id.desc())
                    .limit(1)
                    .scalar_subquery()
                ),
            )
        )
    ).first()
    return row is not None


async def _isPromotionBlocked(session: AsyncSession, catalogId: int) -> bool:
    """有活动任务，或该 catalog **最新**任务为 FAILED ⇒ 阻断自动促进。

    FAILED 表示本版本确定性失败（如 embedding/Milvus 故障）：按设计要求
    停止自动重促，等用户 RETRY/REINDEX（RETRY 后该行变活动态，仍被阻断；
    再次 FAILED ⇒ 又停止），避免每 60s 以 ``attempt=0`` 重启无限重试风暴。
    """
    latestState = (
        await session.execute(
            select(DocumentProcessingJob.state)
            .where(DocumentProcessingJob.catalog_id == catalogId)
            .order_by(DocumentProcessingJob.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if latestState == "FAILED":
        logger.debug(
            "到期促进：最新任务 FAILED，等待人工 RETRY，跳过 catalog=%s", catalogId
        )
        return True
    hasActiveJob = (
        await session.execute(
            select(DocumentProcessingJob.id)
            .where(
                DocumentProcessingJob.catalog_id == catalogId,
                DocumentProcessingJob.state.in_(ACTIVE_JOB_STATES),
            )
            .limit(1)
        )
    ).first()
    return hasActiveJob is not None


async def _enqueueIfEligible(
    session_factory: async_sessionmaker[AsyncSession],
    versionId: int,
    catalogId: int,
    now: datetime,
) -> int | None:
    """单候选复核 + 登记。条件不满足或并发冲突 ⇒ ``None``。"""
    try:
        async with session_factory() as session:
            if not await _isStillDue(session, versionId, catalogId, now.date()):
                return None
            hasReadyRun = (
                await session.execute(
                    select(DocumentParseRun.id)
                    .where(
                        DocumentParseRun.version_id == versionId,
                        DocumentParseRun.quality_status == PARSE_STATUS_READY,
                    )
                    .limit(1)
                )
            ).first()
            if hasReadyRun is None or await _isPromotionBlocked(session, catalogId):
                return None
            job = DocumentProcessingJob(
                catalog_id=catalogId,
                kind=JOB_KIND_INDEX_ONLY,
                stage="INDEX",
                state="QUEUED",
                next_run_at=now,
            )
            session.add(job)
            await session.flush()
            jobId = job.id
            await session.commit()
            logger.info(
                "到期促进：登记 INDEX_ONLY 任务 job=%s catalog=%s version=%s",
                jobId, catalogId, versionId,
            )
            return jobId
    except IntegrityError as exc:
        # 只预期并发撞活动任务唯一索引；其他约束异常也要 warning 而非静默。
        constraint = getattr(exc.orig, "constraint_name", None)
        if constraint == "uq_document_job_active_catalog":
            logger.info("到期促进：并发已有活动任务，跳过 catalog=%s", catalogId)
        else:
            logger.warning(
                "到期促进：非预期 IntegrityError（constraint=%s）catalog=%s err=%r",
                constraint, catalogId, exc,
            )
        return None
    except Exception as exc:  # noqa: BLE001 —— 单候选失败不影响其他
        logger.warning("到期促进登记失败：version=%s err=%r", versionId, exc)
        return None


async def promoteDueVersionsThrottled(
    session_factory: async_sessionmaker[AsyncSession], *, now: datetime
) -> list[int]:
    """Worker 空闲轮调用：``PROMOTE_INTERVAL_SECONDS`` 内只扫一次。绝不抛。"""
    global _lastPromoteAt
    current = time.monotonic()
    if current - _lastPromoteAt < PROMOTE_INTERVAL_SECONDS:
        return []
    _lastPromoteAt = current
    return await promoteDueVersions(session_factory, now=now)
