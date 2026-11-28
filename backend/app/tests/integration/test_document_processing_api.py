"""processing 查询 + jobs RETRY/REINDEX（真实 PostgreSQL + 完整 HTTP 链路）。

覆盖会咬人的失败模式：

1. **进度查询**：最新 job 的阶段/状态/attempt/页数/耗时/诊断原样返回；
2. **无 job ⇒ 404**：仅归档（``ARCHIVE_ONLY``）或旧同步上传没有处理任务行；
3. **RETRY 语义**：FAILED → QUEUED，``attempt`` 保留，诊断与租约残留清空；
   无可重试任务 ⇒ 404；
4. **活动任务去重**：已有 QUEUED/LEASED/RUNNING ⇒ 202 + ``deduplicated=true``
   + 既有 jobId，**不**新建第二行；
5. **REINDEX**：无活动任务 ⇒ 新建 QUEUED job；目录不存在 ⇒ 404；
6. **权限**：POST 走 ``requireAdmin``（非 admin ⇒ 403）。

夹具**现场造数**：一张 L1 目录行 + 处理任务行；不碰任何既有账号。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentProcessingJob
from app.domain.models import DocumentCatalog

#: stub 认证头（dev/test 便利；生产由 JWT/反向代理剥离 X-User-*）
ADMIN = {"X-User-Id": "doc-job-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "doc-job-viewer", "X-User-Roles": "viewer"}


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def _seedCatalog(db: AsyncSession) -> int:
    """建一张 L1 目录行（admin 缺省密级可见）。"""
    catalog = DocumentCatalog(
        document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
        document_name="job-sample.txt",
        document_type="OTHER",
        version="v1.0",
        status="ACTIVE",
        security_level="L1",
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


async def test_retry_resets_failed_job(
    client: AsyncClient, dbSession: AsyncSession, catalogId: int
) -> None:
    """RETRY：FAILED → QUEUED，attempt 保留，error/租约清空。"""
    jobId = await _seedJob(
        dbSession,
        catalogId,
        state="FAILED",
        attempt=2,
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
    assert job.attempt == 2, "attempt 必须保留（Worker 继续计数）"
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


async def test_reindex_unknown_catalog_404(client: AsyncClient) -> None:
    """REINDEX 的 catalog 不存在 ⇒ 404。"""
    resp = await client.post(
        "/api/v1/documents/987654/jobs",
        headers=ADMIN,
        json={"kind": "REINDEX", "idempotencyKey": "r-4"},
    )

    assert resp.status_code == 404, resp.text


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
