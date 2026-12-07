"""processing 查询 + jobs RETRY/REINDEX（真实 PostgreSQL + 完整 HTTP 链路）。

覆盖会咬人的失败模式：

1. **进度查询**：最新 job 的阶段/状态/attempt/页数/耗时原样返回；
2. **无 job ⇒ 404**：仅归档（``ARCHIVE_ONLY``）或旧同步上传没有处理任务行；
3. **ACL 403**：密级不足 ⇒ 403（与「目录不存在 ⇒ 404」区分开）；
4. **诊断字段仅 admin 可见**：普通读者的 ``errorCode``/``errorMessage`` 恒为 null；
5. **RETRY 语义**：FAILED → QUEUED 且 **attempt 归零**（重获完整退避阶梯），
   诊断与租约残留清空；无可重试任务 ⇒ 404；
6. **活动任务去重（先于 kind 分派）**：已有 QUEUED/LEASED/RUNNING ⇒ 202 +
   ``deduplicated=true`` + 既有 jobId，**不**新建第二行，**不动** FAILED 行；
7. **REINDEX**：无活动任务 ⇒ 新建 QUEUED job；目录不存在 ⇒ 404；
   目录已有 SUCCEEDED（历史归档）⇒ 也允许重建；
8. **并发唯一索引冲突**：两个 REINDEX 抢同一 catalog ⇒ 败者走 IntegrityError
   分支返回 202 deduplicated（**不是 500**）；
9. **权限**：POST 走 ``requireAdmin``（非 admin ⇒ 403）。

夹具**现场造数**：一张目录行 + 处理任务行；不碰任何既有账号。
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentProcessingJob
from app.domain.models import DocumentCatalog

#: stub 认证头（dev/test 便利；生产由 JWT/反向代理剥离 X-User-*）
ADMIN = {"X-User-Id": "doc-job-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "doc-job-viewer", "X-User-Roles": "viewer"}


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def _seedCatalog(db: AsyncSession, securityLevel: str = "L1") -> int:
    """建一张目录行（admin 缺省密级可见）。"""
    catalog = DocumentCatalog(
        document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
        document_name="job-sample.txt",
        document_type="OTHER",
        version="v1.0",
        status="ACTIVE",
        security_level=securityLevel,
    )
    db.add(catalog)
    await db.commit()
    await db.refresh(catalog)
    return catalog.id


async def _seedJob(
    db: AsyncSession,
    catalogId: int,
    *,
    state: str = "QUEUED",
    attempt: int = 0,
    pageCount: int | None = None,
    durationMs: int | None = None,
    errorCode: str | None = None,
    errorMessage: str | None = None,
    firstStartedAt: datetime | None = None,
    attemptStartedAt: datetime | None = None,
    finishedAt: datetime | None = None,
) -> int:
    job = DocumentProcessingJob(
        catalog_id=catalogId,
        stage="PARSE",
        state=state,
        attempt=attempt,
        priority=0,
        next_run_at=_utcnow(),
        page_count=pageCount,
        duration_ms=durationMs,
        error_code=errorCode,
        error_message=errorMessage,
        first_started_at=firstStartedAt,
        attempt_started_at=attemptStartedAt,
        finished_at=finishedAt,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    return job.id


async def _loadJob(db: AsyncSession, jobId: int) -> DocumentProcessingJob:
    """强制从 DB 读最新行（端点用另一会话提交，绕过本会话身份图缓存）。"""
    return (
        await db.execute(
            select(DocumentProcessingJob)
            .where(DocumentProcessingJob.id == jobId)
            .execution_options(populate_existing=True)
        )
    ).scalars().one()


async def _countJobs(db: AsyncSession, catalogId: int) -> int:
    return len(
        (
            await db.execute(
                select(DocumentProcessingJob).where(
                    DocumentProcessingJob.catalog_id == catalogId
                )
            )
        ).scalars().all()
    )


@pytest.fixture()
async def catalogId(dbSession: AsyncSession) -> int:
    return await _seedCatalog(dbSession)


async def test_processing_returns_stage_and_state(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """进度查询返回阶段/状态/attempt/页数/耗时/诊断。"""
    jobId = await _seedJob(
        dbSession,
        catalogId,
        state="SUCCEEDED",
        attempt=1,
        pageCount=3,
        durationMs=1200,
    )

    resp = await client.get(
        f"/api/v1/documents/{catalogId}/processing", headers=ADMIN
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    for key in ("stage", "state", "attempt"):
        assert key in body
    assert body["catalogId"] == catalogId
    assert body["jobId"] == jobId
    assert body["stage"] == "PARSE"
    assert body["state"] == "SUCCEEDED"
    assert body["attempt"] == 1
    assert body["pageCount"] == 3
    assert body["durationMs"] == 1200


async def test_processing_without_job_404(
    client: AsyncClient, catalogId: int
) -> None:
    """目录存在但没有任务行（仅归档 / 旧上传）⇒ 404。"""
    resp = await client.get(
        f"/api/v1/documents/{catalogId}/processing", headers=ADMIN
    )

    assert resp.status_code == 404, resp.text
    assert "没有处理任务" in resp.text


async def test_processing_unknown_catalog_404(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """目录不存在 ⇒ 404（ACL 先行，不泄露是否存在任务）。"""
    resp = await client.get("/api/v1/documents/987654/processing", headers=ADMIN)

    assert resp.status_code == 404, resp.text


async def test_processing_acl_403_without_clearance(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """密级不足 ⇒ 403（与「不存在 ⇒ 404」区分：403 说明目录**存在**）。"""
    l3CatalogId = await _seedCatalog(dbSession, securityLevel="L3")
    await _seedJob(dbSession, l3CatalogId, state="FAILED", attempt=3)

    resp = await client.get(
        f"/api/v1/documents/{l3CatalogId}/processing", headers=VIEWER
    )

    assert resp.status_code == 403, resp.text
    assert resp.status_code != 404, "密级不足必须是 403，不是 404"


async def test_processing_hides_diagnostics_from_non_admin(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """诊断字段仅 admin 可见：普通读者拿到 null（字段仍在 ⇒ 结构稳定）。"""
    await _seedJob(
        dbSession,
        catalogId,
        state="FAILED",
        attempt=3,
        errorCode="DOCUMENT_PIPELINE_FAILED",
        errorMessage="MinIO bucket s3://qa-internal/... traceback ...",
    )

    resp = await client.get(
        f"/api/v1/documents/{catalogId}/processing", headers=VIEWER
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "errorCode" in body, "字段必须保留（前端响应结构稳定）"
    assert "errorMessage" in body
    assert body["errorCode"] is None
    assert body["errorMessage"] is None
    assert body["state"] == "FAILED", "非 admin 仍可看到状态"
    assert body["attempt"] == 3


async def test_processing_shows_diagnostics_to_admin(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """admin 看得见诊断（服务端排障需要）。"""
    await _seedJob(
        dbSession,
        catalogId,
        state="FAILED",
        attempt=3,
        errorCode="DOCUMENT_PIPELINE_FAILED",
        errorMessage="boom",
    )

    resp = await client.get(
        f"/api/v1/documents/{catalogId}/processing", headers=ADMIN
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["errorCode"] == "DOCUMENT_PIPELINE_FAILED"
    assert body["errorMessage"] == "boom"


async def test_retry_resets_failed_job(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """RETRY：FAILED → QUEUED，**attempt 归零**，error/租约清空。

    attempt 必须归零：FAILED 行必然 attempt >= 3，保留计数会让「退避阶梯」
    永久失效（重试后只剩一次执行机会）。
    """
    jobId = await _seedJob(
        dbSession,
        catalogId,
        state="FAILED",
        attempt=3,
        errorCode="DOCUMENT_PIPELINE_FAILED",
        errorMessage="parse boom",
    )

    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "RETRY", "idempotencyKey": "r-1"},
    )

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["jobId"] == jobId
    assert body["deduplicated"] is False
    assert body["state"] == "QUEUED"

    job = await _loadJob(dbSession, jobId)
    assert job.state == "QUEUED"
    assert job.attempt == 0, "attempt 必须归零（否则退避阶梯失效）"
    assert job.error_code is None
    assert job.error_message is None
    assert job.lease_token is None
    assert job.lease_until is None
    assert job.next_run_at <= _utcnow()


async def test_retry_without_failed_job_404(
    client: AsyncClient, catalogId: int
) -> None:
    """没有 FAILED 任务 ⇒ 404（无任务可重试）。"""
    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "RETRY", "idempotencyKey": "r-none"},
    )

    assert resp.status_code == 404, resp.text


async def test_retry_restores_backoff_ladder(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """RETRY 后退避阶梯真的复活：下一次 Worker 失败回 QUEUED（不是终态 FAILED）。

    用**真实 Worker 语义**（``claimNextJob`` + ``finishJob(ok=False)``）验证：
    attempt 归零 ⇒ ``attempt + 1 = 1 < 3`` ⇒ 回 QUEUED 并推 ``next_run_at``。
    若 RETRY 保留 attempt=3，Worker 会直接判 FAILED 终态（退避阶梯永久失效）。
    """
    from app.infrastructure import database as dbModule
    from app.workers.document_worker import MAX_ATTEMPTS, claimNextJob, finishJob

    jobId = await _seedJob(dbSession, catalogId, state="FAILED", attempt=3)

    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "RETRY", "idempotencyKey": "r-ladder"},
    )
    assert resp.status_code == 202, resp.text

    factory = dbModule.getSessionFactory()
    async with factory() as session:
        claimed = await claimNextJob(session, now=_utcnow())
        await session.commit()
    assert claimed is not None and claimed["id"] == jobId

    async with factory() as session:
        landed = await finishJob(
            session,
            jobId=jobId,
            leaseToken=claimed["lease_token"],
            ok=False,
            now=_utcnow(),
            errorCode="DOCUMENT_PIPELINE_FAILED",
            errorMessage="boom",
        )
    assert landed is True

    job = await _loadJob(dbSession, jobId)
    assert job.attempt == 1
    assert job.state == "QUEUED", (
        f"attempt 归零后失败仍应回 QUEUED（退避阶梯），"
        f"不该直接落 FAILED 终态（MAX_ATTEMPTS={MAX_ATTEMPTS}）"
    )
    assert job.next_run_at > _utcnow(), "回 QUEUED 必须带退避（next_run_at 推后）"


async def test_retry_with_active_job_does_not_reset_failed_row(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """已有活动任务时 RETRY ⇒ 幂等返回活动任务，且**不动** FAILED 行。

    去重检查先于 kind 分派 ⇒ RETRY 也不会把 FAILED 行重置。
    """
    activeJobId = await _seedJob(dbSession, catalogId, state="RUNNING")
    failedJobId = await _seedJob(
        dbSession,
        catalogId,
        state="FAILED",
        attempt=3,
        errorCode="DOCUMENT_PIPELINE_FAILED",
        errorMessage="boom",
    )

    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "RETRY", "idempotencyKey": "r-dedup"},
    )

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["deduplicated"] is True
    assert body["jobId"] == activeJobId, "必须返回**活动**任务，不是 FAILED 行"

    failed = await _loadJob(dbSession, failedJobId)
    assert failed.state == "FAILED", "FAILED 行不得被 RETRY 重置"
    assert failed.attempt == 3


async def test_reindex_dedupes_active_job(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """已有活动任务 ⇒ 复用（deduplicated=true），不新建第二行。"""
    activeJobId = await _seedJob(dbSession, catalogId, state="QUEUED")

    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "REINDEX", "idempotencyKey": "r-2"},
    )

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["deduplicated"] is True
    assert body["jobId"] == activeJobId
    assert body["state"] == "QUEUED"
    assert await _countJobs(dbSession, catalogId) == 1


async def test_reindex_creates_new_job_when_idle(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """无活动任务 ⇒ 新登记 QUEUED job（既有 FAILED 行不被复用）。"""
    failedJobId = await _seedJob(dbSession, catalogId, state="FAILED", attempt=3)

    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "REINDEX", "idempotencyKey": "r-3"},
    )

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["deduplicated"] is False
    assert body["state"] == "QUEUED"
    assert body["jobId"] != failedJobId

    newJob = await _loadJob(dbSession, body["jobId"])
    assert newJob.catalog_id == catalogId
    assert newJob.stage == "PARSE"
    assert newJob.state == "QUEUED"
    assert newJob.attempt == 0

    failed = await _loadJob(dbSession, failedJobId)
    assert failed.state == "FAILED", "REINDEX 不动既有失败行"


async def test_reindex_on_succeeded_catalog_creates_job(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """目录已有 SUCCEEDED（历史归档）⇒ REINDEX 仍登记新的 QUEUED job。

    SUCCEEDED 不是活动态 ⇒ 不触发去重；这正是 REINDEX 的用途（重建索引）。
    """
    succeededJobId = await _seedJob(dbSession, catalogId, state="SUCCEEDED")

    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "REINDEX", "idempotencyKey": "r-succeeded"},
    )

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["deduplicated"] is False
    assert body["state"] == "QUEUED"
    assert body["jobId"] != succeededJobId

    old = await _loadJob(dbSession, succeededJobId)
    assert old.state == "SUCCEEDED", "既有终态行不得被改动"


async def test_reindex_without_any_job_creates_job(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """目录完全没有任务行（ARCHIVE_ONLY 归档）⇒ REINDEX 登记新 job。"""
    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "REINDEX", "idempotencyKey": "r-archived"},
    )

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["deduplicated"] is False
    assert body["state"] == "QUEUED"
    assert await _countJobs(dbSession, catalogId) == 1


async def test_reindex_unknown_catalog_404(client: AsyncClient) -> None:
    """REINDEX 的 catalog 不存在 ⇒ 404。"""
    resp = await client.post(
        "/api/v1/documents/987654/jobs",
        headers=ADMIN,
        json={"kind": "REINDEX", "idempotencyKey": "r-4"},
    )

    assert resp.status_code == 404, resp.text


async def test_concurrent_reindex_conflict_returns_deduplicated(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """并发 REINDEX 抢同一 catalog ⇒ 败者撞部分唯一索引，**不得** 500。

    机制（真实 PG 语义，非 mock）：
    1. ``holder`` 会话插入一条活动 job 行但**不提交** ⇒ 端点的前置
       「查活动任务」看不到它（未提交行对别的会话不可见）⇒ 端点继续往下走；
    2. 端点 INSERT 同一 catalog ⇒ 撞 holder 未提交行的唯一索引 ⇒ **阻塞**
       在 ``transactionid`` 锁上（PG 的 speculative insertion 语义）；
    3. ``holder`` 提交 ⇒ 端点的 INSERT 拿到 ``unique_violation`` ⇒
       IntegrityError ⇒ 端点必须捕获它并返回 202 deduplicated（复用赢家）。

    修复前这个分支在 ``flush()`` 处抛出未捕获的 IntegrityError ⇒ 500。
    """
    from app.infrastructure import database as dbModule

    factory = dbModule.getSessionFactory()

    async with factory() as holder:
        winnerId = (
            await holder.execute(
                insert(DocumentProcessingJob)
                .values(
                    catalog_id=catalogId,
                    stage="PARSE",
                    state="QUEUED",
                    attempt=0,
                    priority=0,
                    next_run_at=_utcnow(),
                    created_time=_utcnow(),
                    updated_time=_utcnow(),
                )
                .returning(DocumentProcessingJob.id)
            )
        ).scalar_one()

        async def releaseWinner() -> None:
            """等端点的 INSERT 真的阻塞在唯一索引上，再提交 holder。

            直接 sleep 不可靠（可能还没发出 INSERT）；改用
            ``pg_stat_activity`` 观测 ``wait_event_type='Lock'``。
            """
            async with factory() as probe:
                for _ in range(200):
                    await asyncio.sleep(0.02)
                    blocked = (
                        await probe.execute(
                            text(
                                "SELECT count(*) FROM pg_stat_activity "
                                "WHERE datname = current_database() "
                                "AND wait_event_type = 'Lock' "
                                "AND query ILIKE '%INSERT INTO document_processing_job%'"
                            )
                        )
                    ).scalar_one()
                    if blocked:
                        break
            await holder.commit()

        async def fireReindex() -> Response:
            return await client.post(
                f"/api/v1/documents/{catalogId}/jobs",
                headers=ADMIN,
                json={"kind": "REINDEX", "idempotencyKey": "r-race"},
            )

        _, resp = await asyncio.gather(releaseWinner(), fireReindex())

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["deduplicated"] is True, "唯一索引冲突后必须复用赢家，不得 500"
    assert body["jobId"] == winnerId
    assert await _countJobs(dbSession, catalogId) == 1


async def test_concurrent_reindex_without_winner_returns_409(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """冲突后**查不到赢家** ⇒ 409（可重试语义），不得 500。

    机制（真实 PG 语义）：``holder`` 会话**未提交地删掉**目录行 ⇒
    端点的 ``getDocument`` 仍看得见它（未提交删除对别的会话不可见）⇒ 端点
    继续 INSERT job ⇒ 外键校验要读目录行 ⇒ **阻塞**在 holder 的行锁上；
    holder 提交后目录行已消失 ⇒ 外键违例 ⇒ IntegrityError ⇒ 端点回滚后
    查不到任何活动任务 ⇒ 必须返回 **409**（不是裸抛异常变 500）。

    修复前：裸 ``raise`` ⇒ 500。
    """
    from app.infrastructure import database as dbModule

    factory = dbModule.getSessionFactory()

    async with factory() as holder:
        await holder.execute(
            text("DELETE FROM document_catalog WHERE id = :id"), {"id": catalogId}
        )

        async def releaseHolder() -> None:
            """等端点的 INSERT 真的阻塞在外键校验上，再提交 holder。

            直接 sleep 不可靠（可能还没发出 INSERT）；改用
            ``pg_stat_activity`` 观测 ``wait_event_type='Lock'``。
            """
            async with factory() as probe:
                for _ in range(200):
                    await asyncio.sleep(0.02)
                    blocked = (
                        await probe.execute(
                            text(
                                "SELECT count(*) FROM pg_stat_activity "
                                "WHERE datname = current_database() "
                                "AND wait_event_type = 'Lock' "
                                "AND query ILIKE '%document_catalog%'"
                            )
                        )
                    ).scalar_one()
                    if blocked:
                        break
            await holder.commit()

        async def fireReindex() -> Response:
            return await client.post(
                f"/api/v1/documents/{catalogId}/jobs",
                headers=ADMIN,
                json={"kind": "REINDEX", "idempotencyKey": "r-nowinner"},
            )

        _, resp = await asyncio.gather(releaseHolder(), fireReindex())

    assert resp.status_code == 409, resp.text
    assert "并发冲突" in resp.text


async def test_jobs_requires_admin(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """POST jobs 走 requireAdmin：普通用户 ⇒ 403（不可对外触发重处理）。"""
    await _seedJob(dbSession, catalogId, state="FAILED", attempt=1)

    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=VIEWER,
        json={"kind": "RETRY", "idempotencyKey": "r-5"},
    )

    assert resp.status_code == 403, resp.text


async def test_invalid_kind_rejected(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """kind 只支持 RETRY / REINDEX（Literal 校验）。"""
    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "CANCEL", "idempotencyKey": "r-6"},
    )

    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------------------
# 批 1（Task 5）：processing 透出活动版本号
# ---------------------------------------------------------------------------


async def _seedVersionRow(
    db: AsyncSession,
    catalogId: int,
    *,
    versionNo: int,
    label: str,
    status: str,
) -> int:
    from app.domain.document_pipeline_models import DocumentVersion

    row = DocumentVersion(
        catalog_id=catalogId,
        version_no=versionNo,
        version_label=label,
        source_key=f"s3://qa-knowledge-sources/sources/proc-{versionNo}.docx",
        sha256=f"{versionNo}" * 32,
        status=status,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row.id


async def test_processing_returns_active_version_fields(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """换版进行中 ⇒ ``versionNo`` / ``versionLabel`` 取 **PENDING** 行（优先）。"""
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
    )

    await _seedVersionRow(
        dbSession, catalogId, versionNo=1, label="v1.0",
        status=VERSION_STATUS_PUBLISHED,
    )
    await _seedVersionRow(
        dbSession, catalogId, versionNo=2, label="v2.0",
        status=VERSION_STATUS_PENDING,
    )
    await _seedJob(dbSession, catalogId, state="LEASED")

    resp = await client.get(
        f"/api/v1/documents/{catalogId}/processing", headers=ADMIN
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["versionNo"] == 2, "PENDING 是正在索引的版本，必须优先"
    assert body["versionLabel"] == "v2.0"


async def test_processing_version_fields_are_null_without_version_row(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """无版本行的存量目录 ⇒ 两键恒在且为 null（响应结构稳定）。"""
    catalogId = await _seedCatalog(dbSession)
    await _seedJob(dbSession, catalogId, state="QUEUED")

    resp = await client.get(
        f"/api/v1/documents/{catalogId}/processing", headers=ADMIN
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "versionNo" in body and "versionLabel" in body
    assert body["versionNo"] is None
    assert body["versionLabel"] is None


async def test_retry_resets_job_timestamps_for_new_round(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """RETRY ⇒ 新一轮 attempt：``finished_at`` / ``attempt_started_at`` 清空，
    ``first_started_at`` 保留。

    - ``finished_at``：上一轮已终态 ⇒ 清空，否则看板会把「新一轮排队中」的
      任务算进上一轮的终态窗口（双重计数）。
    - ``attempt_started_at``：当前 attempt 的起点 ⇒ 清空，由**下一次领取**
      重新落（新一轮从零算，不沿用上一轮的起点）。
    - ``first_started_at``：首次领取时间 ⇒ **保留**（看板要的是「累计首次
      等待」，人工重试不应抹掉历史起点）。
    """

    firstAt = _utcnow() - timedelta(minutes=30)
    jobId = await _seedJob(
        dbSession,
        catalogId,
        state="FAILED",
        attempt=3,
        errorCode="DOCUMENT_PIPELINE_FAILED",
        errorMessage="parse boom",
        firstStartedAt=firstAt,
        attemptStartedAt=_utcnow() - timedelta(minutes=5),
        finishedAt=_utcnow() - timedelta(minutes=1),
    )

    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "RETRY", "idempotencyKey": "r-times"},
    )
    assert resp.status_code == 202, resp.text

    job = await _loadJob(dbSession, jobId)
    assert job.state == "QUEUED"
    assert job.attempt == 0, "attempt 必须归零（新一轮 attempt 从零算）"
    assert job.finished_at is None, "RETRY 必须清空 finished_at（新一轮未终态）"
    assert job.attempt_started_at is None, (
        "RETRY 必须清空 attempt_started_at（下一轮领取重新落）"
    )
    assert job.first_started_at == firstAt, (
        "RETRY 不得抹掉 first_started_at（累计首次等待）"
    )
