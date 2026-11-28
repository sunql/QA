"""文档处理 Worker（批 0）：领取 → 提交租约 → 事务外执行 → 按令牌落终态。

与 ``workflow_worker`` 的差别（设计稿 §6.2）：

- 领取后**立即 commit 租约**（长耗时解析 / embedding / Milvus 写入不占事务与行锁）；
- 阶段推进与终态更新都按 ``lease_token`` + ``LEASED`` 条件 ⇒ 过期执行者的产物
  （SUCCEEDED 终态、``document_catalog.vectorized_at``）不会被采纳；
- 失败 ``attempt + 1``：未到上限回 QUEUED 并按 ``60s × 2^attempt`` 退避；到上限 FAILED。

**执行管线为何不直接调 ``RagService.ingestDocument``**（先核对真实代码后的偏离）：

``ingestDocument`` 是「上传即入库」的一体化入口 —— 它先 ``findByContentHash`` 去重、
再**新建** ``document_catalog``。而本批 ``upload-async``（Task 3）在受理时就已**同事务**
建好 catalog 行（``vectorized_at=None`` 待 Worker 回填），同一份文件的内容哈希必然命中
那行 ⇒ ``ingestDocument`` 一开始就抛 ``ConflictError``，管线根本走不到 Milvus。
因此 Worker 执行的是「对**已存在** catalog 的原文做 parse → chunk → embed → Milvus 写入」，
即设计稿「处理管线（批 0 = 现有逻辑搬运）」中 ``catalog 更新`` 那一段，
复用与 ``vectorize_document_service`` 相同的底层原子步骤（``parse_document`` /
``split_by_paragraphs`` / ``_getEmbeddingService`` / Milvus 删旧插新）。
``vectorized_at`` 的回填放在 ``finishJob`` 的租约守卫事务里（而不是执行阶段直接 commit），
这样「过期执行者产物拒绝」对 catalog 状态同样成立。

**降级**：Worker **不检查** ``documentAsyncEnabled`` —— 开关只拦新入口，已受理的任务必须消费。

独立进程启动（``main.py`` 启动链**不含** Worker）：

    python -m app.workers.document_worker
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import getSettings

logger = logging.getLogger(__name__)

#: 租约时长（秒）：10 分钟内未完成视为执行者死亡，任务可被重新领取。
LEASE_SECONDS = 600
#: 重试上限：``attempt >= MAX_ATTEMPTS`` ⇒ FAILED 终态（仅经 RETRY 接口重置）。
MAX_ATTEMPTS = 3
#: 退避基数（秒）：``next_run_at = now + RETRY_BASE_SECONDS × 2^attempt``。
RETRY_BASE_SECONDS = 60
#: 失败码（终态/回队统一落库，服务端排障用）。
ERROR_CODE_PIPELINE = "DOCUMENT_PIPELINE_FAILED"

# ---------------------------------------------------------------------------
# 领取
# ---------------------------------------------------------------------------

_CLAIM_SQL = text(
    """
UPDATE document_processing_job
SET state = 'LEASED', lease_token = :token, lease_until = :until
WHERE id = (
  SELECT id FROM document_processing_job
  WHERE (state = 'QUEUED' AND next_run_at <= :now)
     OR (state = 'LEASED' AND lease_until IS NOT NULL AND lease_until < :now)
  ORDER BY priority DESC, next_run_at
  LIMIT 1
  FOR UPDATE SKIP LOCKED
)
RETURNING id, catalog_id, stage, attempt, lease_token
"""
)


async def claimNextJob(session: AsyncSession, *, now: datetime) -> dict | None:
    """原子领取一个到期任务（``FOR UPDATE SKIP LOCKED``）；空队列返回 ``None``。

    可领取 = ``QUEUED`` 且已到 ``next_run_at`` **或** ``LEASED`` 但租约已过期
    （后者支撑崩溃/超时的任务回收）。返回领取快照（含新 ``lease_token``）；
    **调用方负责立即 commit** —— 租约落库后长耗时执行在事务外进行。

    注：job 表无 owner 列（迁移 0175 未建），`workerId` 不落库 —— 领取快照里
    有 ``lease_token`` 已足以按令牌守卫；worker 身份只用于进程日志上下文。
    """

    until = now + timedelta(seconds=LEASE_SECONDS)
    row = (
        await session.execute(
            _CLAIM_SQL,
            {"token": uuid.uuid4().hex, "until": until, "now": now},
        )
    ).mappings().first()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# 阶段推进
# -------------------------------------------------------------------

_ADVANCE_STAGE_SQL = text(
    """
UPDATE document_processing_job
SET stage = :stage
WHERE id = :id AND lease_token = :token AND state = 'LEASED'
RETURNING id
"""
)


async def advanceJobStage(
    session: AsyncSession, *, jobId: int, leaseToken: str, stage: str
) -> bool:
    """按租约令牌推进阶段（PARSE → INDEX 等）；租约已失效 ⇒ ``False``。"""

    row = (
        await session.execute(
            _ADVANCE_STAGE_SQL,
            {"stage": stage, "id": jobId, "token": leaseToken},
        )
    ).scalar_one_or_none()
    await session.commit()
    return row is not None


# ---------------------------------------------------------------------------
# 落终态 / 回队
# ---------------------------------------------------------------------------

_SUCCEED_SQL = text(
    """
UPDATE document_processing_job
SET state = 'SUCCEEDED', stage = 'INDEX', lease_token = NULL, lease_until = NULL,
    page_count = :pages, duration_ms = :duration, error_code = NULL, error_message = NULL
WHERE id = :id AND lease_token = :token AND state = 'LEASED'
RETURNING catalog_id
"""
)

_FAIL_SQL = text(
    """
UPDATE document_processing_job
SET attempt = attempt + 1,
    state = CASE WHEN attempt + 1 >= :max_attempts THEN 'FAILED' ELSE 'QUEUED' END,
    next_run_at = CASE
        WHEN attempt + 1 >= :max_attempts THEN next_run_at
        ELSE CAST(:now AS timestamptz) + make_interval(
            secs => (:retry_base * power(2, attempt + 1))::double precision
        )
    END,
    error_code = :code, error_message = :message,
    lease_token = NULL, lease_until = NULL
WHERE id = :id AND lease_token = :token AND state = 'LEASED'
RETURNING id
"""
)

_MARK_VECTORIZED_SQL = text(
    """
UPDATE document_catalog
SET vectorized_at = :now
WHERE id = :catalog_id
"""
)


async def finishJob(
    session: AsyncSession,
    *,
    jobId: int,
    leaseToken: str,
    ok: bool,
    now: datetime,
    errorCode: str | None = None,
    errorMessage: str | None = None,
    pageCount: int | None = None,
    durationMs: int | None = None,
) -> bool:
    """按 ``lease_token`` + ``LEASED`` 条件落终态 / 回队；返回 False ⇒ 租约已过期。

    - ``ok``：job → SUCCEEDED，**同一事务**回填 ``document_catalog.vectorized_at``
      （只在租约守卫命中时才回填 ⇒ 过期执行者的成功产物被丢弃）。
    - 失败：``attempt + 1`` → ``attempt >= MAX_ATTEMPTS`` 置 FAILED，否则回 QUEUED
      并按 ``60s × 2^attempt`` 推 ``next_run_at``。
    """

    if ok:
        row = (
            await session.execute(
                _SUCCEED_SQL,
                {
                    "pages": pageCount,
                    "duration": durationMs,
                    "id": jobId,
                    "token": leaseToken,
                },
            )
        ).first()
        if row is None:
            await session.rollback()
            return False
        catalogId = row.catalog_id
        await session.execute(
            _MARK_VECTORIZED_SQL, {"now": now, "catalog_id": catalogId}
        )
        await session.commit()
        return True

    row = (
        await session.execute(
            _FAIL_SQL,
            {
                "max_attempts": MAX_ATTEMPTS,
                "retry_base": RETRY_BASE_SECONDS,
                "now": now,
                "code": errorCode,
                "message": (errorMessage or "")[:500],
                "id": jobId,
                "token": leaseToken,
            },
        )
    ).first()
    await session.commit()
    return row is not None


# ---------------------------------------------------------------------------
# 执行（事务外）
# ---------------------------------------------------------------------------


class JobLeaseLost(Exception):
    """执行中租约被他人接管（reclaim）：中止本执行者、不落任何终态。"""


_LEASE_CHECK_SQL = text(
    "SELECT state, lease_token FROM document_processing_job WHERE id = :id"
)


async def _assertLeaseHeld(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    jobId: int,
    leaseToken: str,
) -> bool:
    """写入向量前按 ``lease_token + LEASED`` 复检租约。

    embedding 是长耗时步骤：10 分钟租约可能在此期间过期并被接管。若不在此
    复检，旧执行者仍会执行 ``query → delete → insert``；两执行者若都在对方插入前
    query 为空 ⇒ 各自 insert ⇒ ``document_embeddings`` 出现重复 chunk（终态虽被
    finishJob 拒绝，重复向量却留到下次重建）。⇒ 仍持有有效租约才写 Milvus。
    """

    async with session_factory() as session:
        row = (
            await session.execute(_LEASE_CHECK_SQL, {"id": jobId})
        ).mappings().first()
    return (
        row is not None
        and row["state"] == "LEASED"
        and row["lease_token"] == leaseToken
    )


async def _loadCatalogSnapshot(
    session_factory: async_sessionmaker[AsyncSession], catalogId: int
) -> dict[str, Any]:
    """只读加载 catalog 字段快照（会话关闭后仍可用；不原地修改实体）。"""

    from app.domain.models import DocumentCatalog

    async with session_factory() as session:
        catalog = await session.get(DocumentCatalog, catalogId)
        if catalog is None:
            raise ValueError(f"catalog 行不存在：id={catalogId}")
        return {
            "storage_url": catalog.storage_url,
            "document_id": catalog.document_id,
            "document_name": catalog.document_name,
            "mime_type": catalog.mime_type or "application/octet-stream",
            "effective_date": (
                catalog.effective_date.isoformat() if catalog.effective_date else ""
            ),
            "security_level": str(
                getattr(catalog.security_level, "value", catalog.security_level)
            ),
        }


def _buildChunkRecords(
    *,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
) -> list[dict[str, Any]]:
    """chunk + embedding → Milvus 记录（与 ``vectorize_document_service`` 同形状）。"""

    return [
        {
            "document_id": snapshot["document_id"],
            "chunk_id": chunk.chunk_id,
            "chunk_text": chunk.text,
            "chunk_sequence": chunk.sequence,
            "effective_date": snapshot["effective_date"],
            "security_level": snapshot["security_level"],
            "page_number": chunk.metadata.get("page_number"),
            "section_name": chunk.metadata.get("section_name"),
            "paragraph_no": chunk.metadata.get("paragraph_no"),
            "embedding": embedding,
        }
        for chunk, embedding in zip(chunks, embeddings, strict=True)
    ]


async def _executePipeline(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
    jobId: int,
    leaseToken: str,
) -> int | None:
    """对已登记 catalog 的原文执行 parse → chunk → embed → Milvus 写入。

    **不在这里 commit catalog**：``vectorized_at`` 的落地在 ``finishJob`` 的租约
    守卫事务里完成。返回解析出的页数（观测用，取 PDF 最大页码；无页概念格式 ⇒ None）。
    """

    from app.infrastructure.milvus_client import (
        deleteDocumentChunks,
        insertDocumentChunks,
        queryDocumentChunks,
    )
    from app.services.chunk_splitter import split_by_paragraphs
    from app.services.document_parser import parse_document
    from app.services.document_source_service import (
        filenameFromStorageUrl,
        readSourceBytes,
    )
    from app.services.rag_service import _getEmbeddingService

    snapshot = await _loadCatalogSnapshot(session_factory, catalogId)
    content = await readSourceBytes(snapshot["storage_url"])
    if content is None:
        raise ValueError(f"源文件缺失或不可读（catalog_id={catalogId}）")
    filename = filenameFromStorageUrl(
        snapshot["storage_url"] or "", snapshot["document_name"]
    )

    # 1) 解析 + 推进 PARSE → INDEX（租约守卫；失守即中止，不落任何状态）
    blocks = await parse_document(content, snapshot["mime_type"], filename)
    if not blocks:
        raise ValueError(f"文档解析结果为空：{filename}")
    pageCount = max(
        (b.page_number for b in blocks if b.page_number is not None), default=None
    )
    async with session_factory() as session:
        advanced = await advanceJobStage(
            session, jobId=jobId, leaseToken=leaseToken, stage="INDEX"
        )
    if not advanced:
        raise JobLeaseLost(f"job={jobId} 租约已失效，放弃推进")

    # 2) 切块 + embedding（长耗时 ⇒ 之后必须复检租约）
    chunks = split_by_paragraphs(blocks)
    if not chunks:
        raise ValueError(f"分块结果为空：{filename}")
    embeddingService = _getEmbeddingService()
    embeddings = [
        await embeddingService.generateEmbedding(chunk.text) for chunk in chunks
    ]
    if len(embeddings) != len(chunks):
        raise ValueError(
            f"Embedding 数量不匹配：{len(embeddings)} vs {len(chunks)}"
        )

    # 3) 写 Milvus 前复检租约（防 embedding 期间被接管 ⇒ 双写重复 chunk）
    if not await _assertLeaseHeld(
        session_factory, jobId=jobId, leaseToken=leaseToken
    ):
        raise JobLeaseLost(f"job={jobId} embedding 期间租约失效，跳过 Milvus 写入")

    # 4) 幂等：先删旧向量再插（同 document_id），删旧放在最后（失败不半途）
    records = _buildChunkRecords(
        snapshot=snapshot, chunks=chunks, embeddings=embeddings
    )
    if queryDocumentChunks(snapshot["document_id"]):
        deleteDocumentChunks(snapshot["document_id"])
    insertDocumentChunks(records)

    return pageCount


# ---------------------------------------------------------------------------
# 主循环
# ---------------------------------------------------------------------------


async def runOnce(
    session_factory: async_sessionmaker[AsyncSession], *, workerId: str
) -> str:
    """领取 → 提交租约 → 事务外执行 → 按令牌落终态。返回动作摘要。

    返回值：``idle``（空队列）/ ``succeeded`` / ``failed`` / ``lease_lost``。
    """

    now = datetime.now(UTC)
    async with session_factory() as session:
        claimed = await claimNextJob(session, now=now)
        # 立即提交租约：长耗时执行期间不得持有事务与行锁。
        await session.commit()
    if claimed is None:
        return "idle"

    jobId = claimed["id"]
    logger.info("worker %s 领取 document job %s", workerId, jobId)
    leaseToken = claimed["lease_token"]
    started = datetime.now(UTC)
    pageCount: int | None = None
    errorCode: str | None = None
    errorMessage: str | None = None
    ok = False
    try:
        pageCount = await _executePipeline(
            session_factory,
            catalogId=claimed["catalog_id"],
            jobId=jobId,
            leaseToken=leaseToken,
        )
        ok = True
    except JobLeaseLost:
        # 控制流：租约已被他人接管 ⇒ 不落终态（否则会把他人任务回队/判失败）。
        logger.info("document job %s 租约失效，本执行者放弃", jobId)
        return "lease_lost"
    except Exception as exc:  # noqa: BLE001 —— Worker 边界兜住并按令牌落失败
        logger.exception("document job %s 执行失败", jobId)
        errorCode = ERROR_CODE_PIPELINE
        errorMessage = str(exc)[:500]

    durationMs = int((datetime.now(UTC) - started).total_seconds() * 1000)
    async with session_factory() as session:
        accepted = await finishJob(
            session,
            jobId=jobId,
            leaseToken=leaseToken,
            ok=ok,
            now=datetime.now(UTC),
            errorCode=errorCode,
            errorMessage=errorMessage,
            pageCount=pageCount,
            durationMs=durationMs,
        )
    if not accepted:
        logger.warning("document job %s 租约过期，产物丢弃", jobId)
        return "lease_lost"
    return "succeeded" if ok else "failed"


def registerSignalHandlers(requestStop: Any) -> None:
    """注册 SIGTERM / SIGINT -> 优雅停机（仅主线程可用；测试里静默跳过）。"""

    def _handler(signum: int, frame: Any) -> None:
        logging.getLogger(__name__).info("收到信号 %s，准备停机", signum)
        requestStop()

    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(ValueError, OSError):
            signal.signal(sig, _handler)


async def main() -> None:
    """进程入口：``python -m app.workers.document_worker``（独立容器，不随 API 启动）。"""

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    from app.infrastructure.database import getSessionFactory

    settings = getSettings()
    workerId = f"doc-worker-{uuid.uuid4().hex[:8]}"
    factory = getSessionFactory()
    pollSeconds = settings.documentWorkerPollSeconds
    stopEvent = asyncio.Event()
    registerSignalHandlers(stopEvent.set)
    logger.info(
        "document worker 启动 workerId=%s poll=%ss", workerId, pollSeconds
    )
    try:
        while not stopEvent.is_set():
            try:
                result = await runOnce(factory, workerId=workerId)
            except Exception:  # noqa: BLE001 —— 单轮故障隔离，继续下一轮
                logger.exception("document worker 本轮失败，下轮重试")
                result = "error"
            if stopEvent.is_set():
                break
            wait = 0 if result != "idle" else pollSeconds
            # 用 stopEvent 打断 sleep ⇒ SIGTERM 能及时停机（不必等满一个轮询周期）。
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stopEvent.wait(), timeout=wait)
    finally:
        logger.info("document worker 已停止 workerId=%s", workerId)


if __name__ == "__main__":
    asyncio.run(main())
