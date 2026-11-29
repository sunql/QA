"""文档处理 Worker 集成测试（真实 PostgreSQL，真事务 / 真行锁）。

覆盖会咬人的失败模式：

1. **SKIP LOCKED 不重复领取**：双 session 并发 claim 同一队列 ⇒ 各自拿到不同的 job；
2. **租约过期可重领**：崩溃执行者留下的 ``LEASED``（``lease_until`` 已过）被重新领取；
3. **过期 token 产物拒绝**：被接管后的旧执行者带旧 ``lease_token`` 提交 ⇒ 返回 False，
   且 job 状态 / catalog ``vectorized_at`` 均不变；
4. **失败退避与终态**：``attempt + 1``、``next_run_at`` 按 ``60s × 2^attempt`` 推进、
   ``attempt >= 3`` 落 FAILED；
5. **成功落终态**：SUCCEEDED + catalog ``vectorized_at`` 回填（执行管线打桩，避免
   真实 Oracle / Milvus / embedding 依赖）。

并发用例照 ``test_agent_orchestration_worker_claim.py`` 的双 session 模式（每个
``claimNextJob`` 用自己的连接 + 立即 commit，与 ``runOnce`` 的租约语义一致）。
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import DocumentProcessingJob
from app.domain.models import DocumentCatalog
from app.tests import _pg_support
from app.workers import document_worker
from app.workers.document_worker import (
    advanceJobStage,
    claimNextJob,
    finishJob,
    runOnce,
)


@pytest.fixture()
async def sessionFactory(
    pg_engine: Any,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """真实 PG 会话工厂；进出都 TRUNCATE 全库（与其它 integration 用例隔离）。"""

    await _pg_support._truncateAll(pg_engine)
    factory = async_sessionmaker(
        pg_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    yield factory
    await _pg_support._truncateAll(pg_engine)


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def _seedJob(
    factory: async_sessionmaker[AsyncSession],
    *,
    state: str = "QUEUED",
    attempt: int = 0,
    leaseToken: str | None = None,
    leaseUntil: datetime | None = None,
    nextRunAt: datetime | None = None,
    priority: int = 0,
) -> tuple[int, int]:
    """建一个 catalog + 一个 job，返回 ``(jobId, catalogId)``。"""

    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
            document_name="sample.txt",
            document_type="OTHER",
            status="ACTIVE",
            security_level="L1",
        )
        session.add(catalog)
        await session.flush()
        catalogId = catalog.id
        job = DocumentProcessingJob(
            catalog_id=catalogId,
            stage="PARSE",
            state=state,
            attempt=attempt,
            priority=priority,
            next_run_at=nextRunAt or _utcnow(),
            lease_token=leaseToken,
            lease_until=leaseUntil,
        )
        session.add(job)
        await session.commit()
        await session.refresh(job)
        return job.id, catalogId


async def _seedCatalog(
    factory: async_sessionmaker[AsyncSession],
    *,
    storageUrl: str | None = None,
    contentHash: str | None = None,
    version: str = "v1.0",
) -> int:
    """建一张目录行（版本测试用：可指定 storage_url / content_hash）。"""

    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
            document_name="sample.txt",
            document_type="OTHER",
            version=version,
            status="ACTIVE",
            security_level="L1",
            storage_url=storageUrl,
            content_hash=contentHash,
        )
        session.add(catalog)
        await session.commit()
        await session.refresh(catalog)
        return catalog.id


async def _seedVersion(
    factory: async_sessionmaker[AsyncSession],
    catalogId: int,
    *,
    versionNo: int,
    label: str,
    sourceKey: str,
    status: str,
    sha256: str | None = None,
    mimeType: str | None = None,
    fileSize: int | None = None,
    effectiveAt: Any = None,
) -> int:
    """直接种一行版本（状态机三态均可）。"""

    from app.domain.document_pipeline_models import DocumentVersion

    async with factory() as session:
        version = DocumentVersion(
            catalog_id=catalogId,
            version_no=versionNo,
            version_label=label,
            source_key=sourceKey,
            sha256=sha256,
            mime_type=mimeType,
            file_size=fileSize,
            effective_at=effectiveAt,
            status=status,
        )
        session.add(version)
        await session.commit()
        await session.refresh(version)
        return version.id


async def _addJob(
    factory: async_sessionmaker[AsyncSession],
    catalogId: int,
    *,
    state: str = "QUEUED",
) -> int:
    async with factory() as session:
        job = DocumentProcessingJob(
            catalog_id=catalogId,
            stage="PARSE",
            state=state,
            attempt=0,
            priority=0,
            next_run_at=_utcnow(),
        )
        session.add(job)
        await session.commit()
        await session.refresh(job)
        return job.id


async def _setPublishedPointer(
    factory: async_sessionmaker[AsyncSession], catalogId: int, versionId: int
) -> None:
    async with factory() as session:
        catalog = await session.get(DocumentCatalog, catalogId)
        assert catalog is not None
        catalog.published_version_id = versionId
        await session.commit()


async def _claimOnce(
    factory: async_sessionmaker[AsyncSession], now: datetime
) -> dict | None:
    """独立会话领取 + 立即 commit（与 ``runOnce`` 的租约语义一致）。"""

    async with factory() as session:
        claimed = await claimNextJob(session, now=now)
        await session.commit()
        return claimed


async def _loadJob(
    factory: async_sessionmaker[AsyncSession], jobId: int
) -> DocumentProcessingJob:
    async with factory() as session:
        job = await session.get(DocumentProcessingJob, jobId)
        assert job is not None
        return job


async def _loadCatalog(
    factory: async_sessionmaker[AsyncSession], catalogId: int
) -> DocumentCatalog:
    async with factory() as session:
        catalog = await session.get(DocumentCatalog, catalogId)
        assert catalog is not None
        return catalog


async def test_two_workers_never_claim_same_job(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """双 worker 并发领取同一队列 ⇒ 各自拿到不同 job（SKIP LOCKED 生效）。"""

    jobA, _ = await _seedJob(sessionFactory)
    jobB, _ = await _seedJob(sessionFactory)
    now = _utcnow()

    claims = await asyncio.gather(
        _claimOnce(sessionFactory, now),
        _claimOnce(sessionFactory, now),
    )

    ids = []
    for claim in claims:
        assert claim is not None
        ids.append(claim["id"])
        assert claim["lease_token"] is not None
    assert sorted(ids) == sorted([jobA, jobB]), "两个 worker 必须各领到一个不同 job"

    for jobId in ids:
        persisted = await _loadJob(sessionFactory, jobId)
        assert persisted.state == "LEASED"
        assert persisted.lease_token is not None


async def test_live_lease_is_not_reclaimable(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """租约仍在有效期内 ⇒ 另一个 worker 不得抢。"""

    now = _utcnow()
    jobId, _ = await _seedJob(
        sessionFactory,
        state="LEASED",
        leaseToken="alive-token",
        leaseUntil=now + timedelta(seconds=30),
        nextRunAt=now - timedelta(seconds=60),
    )

    claimed = await _claimOnce(sessionFactory, now)

    assert claimed is None
    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.lease_token == "alive-token"


async def test_lease_expiry_allows_reclaim(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """崩溃执行者留的过期租约 ⇒ 可被重新领取（换新 token / 新窗口）。"""

    now = _utcnow()
    jobId, _ = await _seedJob(
        sessionFactory,
        state="LEASED",
        leaseToken="dead-token",
        leaseUntil=now - timedelta(seconds=5),
        nextRunAt=now - timedelta(seconds=120),
    )

    claimed = await _claimOnce(sessionFactory, now)

    assert claimed is not None
    assert claimed["id"] == jobId
    assert claimed["lease_token"] != "dead-token"
    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.state == "LEASED"
    assert persisted.lease_token == claimed["lease_token"]
    assert persisted.lease_until == now + timedelta(
        seconds=document_worker.LEASE_SECONDS
    )


async def test_stale_token_result_rejected(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """旧执行者（tokenA）被接管后提交成功 ⇒ finishJob False，job 与 catalog 均不变。"""

    jobId, catalogId = await _seedJob(sessionFactory)
    now = _utcnow()

    # worker A 领取 → 拿到 tokenA
    claimedA = await _claimOnce(sessionFactory, now)
    assert claimedA is not None
    tokenA = claimedA["lease_token"]

    # 模拟 A 卡死：租约过期 → worker B 接管（换 tokenB）
    async with sessionFactory() as session:
        row = await session.get(DocumentProcessingJob, jobId)
        assert row is not None
        row.lease_until = now - timedelta(seconds=5)
        await session.commit()
    claimedB = await _claimOnce(sessionFactory, now)
    assert claimedB is not None
    tokenB = claimedB["lease_token"]
    assert tokenB != tokenA

    # A 带着旧 token 提交成功 → 必须被拒绝
    async with sessionFactory() as session:
        accepted = await finishJob(
            session,
            jobId=jobId,
            leaseToken=tokenA,
            ok=True,
            now=_utcnow(),
            pageCount=3,
            durationMs=100,
        )
    assert accepted is False

    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.state == "LEASED"
    assert persisted.lease_token == tokenB
    assert persisted.page_count is None
    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.vectorized_at is None


async def test_failure_backoff_and_terminal_state(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """失败：attempt 递增 + 指数退避；attempt >= 3 ⇒ FAILED 终态。"""

    # 首次失败：attempt 0 → 1，回 QUEUED，next_run_at ≈ now + 60s × 2^1
    jobId, _ = await _seedJob(sessionFactory, attempt=0)
    now = _utcnow()
    claimed = await _claimOnce(sessionFactory, now)
    assert claimed is not None
    token = claimed["lease_token"]

    async with sessionFactory() as session:
        accepted = await finishJob(
            session,
            jobId=jobId,
            leaseToken=token,
            ok=False,
            now=now,
            errorCode="DOCUMENT_PIPELINE_FAILED",
            errorMessage="boom",
        )
    assert accepted is True

    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.attempt == 1
    assert persisted.state == "QUEUED"
    assert persisted.lease_token is None
    assert persisted.error_code == "DOCUMENT_PIPELINE_FAILED"
    # 2^1 × 60 = 120s（留宽边界避免时钟抖动）
    assert now + timedelta(seconds=100) <= persisted.next_run_at <= now + timedelta(
        seconds=200
    )

    # 第三次失败（attempt 2 → 3）⇒ FAILED 终态，不再回队
    jobId2, _ = await _seedJob(sessionFactory, attempt=2)
    now2 = _utcnow()
    claimed2 = await _claimOnce(sessionFactory, now2)
    assert claimed2 is not None
    token2 = claimed2["lease_token"]

    async with sessionFactory() as session:
        accepted2 = await finishJob(
            session,
            jobId=jobId2,
            leaseToken=token2,
            ok=False,
            now=now2,
            errorCode="DOCUMENT_PIPELINE_FAILED",
            errorMessage="boom",
        )
    assert accepted2 is True

    persisted2 = await _loadJob(sessionFactory, jobId2)
    assert persisted2.attempt == 3
    assert persisted2.state == "FAILED"
    assert persisted2.lease_token is None


async def test_stage_advance_guarded_by_lease(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """阶段推进须携带当前 ``lease_token``；过期 token 推进失败。"""

    jobId, _ = await _seedJob(sessionFactory)
    now = _utcnow()
    claimed = await _claimOnce(sessionFactory, now)
    assert claimed is not None
    token = claimed["lease_token"]

    async with sessionFactory() as session:
        okAdvance = await advanceJobStage(
            session, jobId=jobId, leaseToken=token, stage="INDEX"
        )
    assert okAdvance is True
    assert (await _loadJob(sessionFactory, jobId)).stage == "INDEX"

    async with sessionFactory() as session:
        staleAdvance = await advanceJobStage(
            session, jobId=jobId, leaseToken="stale-token", stage="INDEX"
        )
    assert staleAdvance is False


async def test_success_sets_succeeded_and_fills_vectorized_at(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """runOnce 成功：job SUCCEEDED + catalog.vectorized_at 回填（执行管线打桩）。

    打桩 ``_executePipeline`` 避免真实 Oracle / MinIO / embedding / Milvus 依赖 ——
    本用例只验租约/终态/catalog 回填的编排，不验解析算法。
    """

    async def fakePipeline(
        factory: async_sessionmaker[AsyncSession],
        *,
        catalogId: int,
        jobId: int,
        leaseToken: str,
    ) -> document_worker.PipelineResult:
        return document_worker.PipelineResult(pageCount=3, publish=None)

    monkeypatch.setattr(document_worker, "_executePipeline", fakePipeline)

    jobId, catalogId = await _seedJob(sessionFactory)

    result = await runOnce(sessionFactory, workerId="worker-a")
    assert result == "succeeded"

    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.state == "SUCCEEDED"
    assert persisted.stage == "INDEX"
    assert persisted.page_count == 3
    assert persisted.duration_ms is not None
    assert persisted.lease_token is None

    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.vectorized_at is not None


async def test_run_once_on_empty_queue_is_idle(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    assert await runOnce(sessionFactory, workerId="worker-a") == "idle"


async def test_old_executor_failure_does_not_requeue_new_owner(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """旧执行者带旧 token 提交**失败** ⇒ 不得把新人任务回队 / 加 attempt。"""

    jobId, _ = await _seedJob(sessionFactory, attempt=0)
    now = _utcnow()
    claimedA = await _claimOnce(sessionFactory, now)
    assert claimedA is not None
    tokenA = claimedA["lease_token"]

    # A 卡死 → 租约过期 → B 接管
    async with sessionFactory() as session:
        row = await session.get(DocumentProcessingJob, jobId)
        assert row is not None
        row.lease_until = now - timedelta(seconds=5)
        await session.commit()
    claimedB = await _claimOnce(sessionFactory, now)
    assert claimedB is not None
    tokenB = claimedB["lease_token"]
    assert tokenB != tokenA

    async with sessionFactory() as session:
        accepted = await finishJob(
            session,
            jobId=jobId,
            leaseToken=tokenA,
            ok=False,
            now=_utcnow(),
            errorCode="DOCUMENT_PIPELINE_FAILED",
            errorMessage="stale boom",
        )
    assert accepted is False

    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.state == "LEASED"
    assert persisted.lease_token == tokenB
    assert persisted.attempt == 0, "旧执行者的失败不得给新人任务加 attempt"
    assert persisted.error_code is None


async def test_worker_consumes_when_async_flag_disabled(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``documentAsyncEnabled=false`` 时 worker 仍消费已受理任务（开关只拦入口）。"""

    async def fakePipeline(
        factory: async_sessionmaker[AsyncSession],
        *,
        catalogId: int,
        jobId: int,
        leaseToken: str,
    ) -> document_worker.PipelineResult:
        return document_worker.PipelineResult(pageCount=1, publish=None)

    monkeypatch.setattr(document_worker, "_executePipeline", fakePipeline)

    # runOnce 若在内部读开关（getSettings）就会在这里炸 ⇒ 用它证明 worker 不检查开关。
    def _forbiddenSettings() -> None:
        raise AssertionError("document worker 不得检查 documentAsyncEnabled")

    monkeypatch.setattr(document_worker, "getSettings", _forbiddenSettings)

    jobId, catalogId = await _seedJob(sessionFactory)
    result = await runOnce(sessionFactory, workerId="worker-a")
    assert result == "succeeded"

    assert (await _loadJob(sessionFactory, jobId)).state == "SUCCEEDED"
    assert (await _loadCatalog(sessionFactory, catalogId)).vectorized_at is not None


async def test_pipeline_skips_milvus_write_when_lease_usurped_during_embedding(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """embedding 期间被接管 ⇒ 写 Milvus 前复检失败 ⇒ 跳过 delete/insert（无重复 chunk）。"""

    import app.infrastructure.milvus_client as milvusModule
    import app.services.rag_service as ragModule
    from app.services.document_parser import TextBlock

    jobId, catalogId = await _seedJob(sessionFactory)
    now = _utcnow()
    claimed = await _claimOnce(sessionFactory, now)
    assert claimed is not None
    tokenA = claimed["lease_token"]

    async def fakeReadSource(storageUrl: str | None) -> bytes:
        return b"hello world"

    async def fakeParse(content: bytes, mime: str, filename: str) -> list[TextBlock]:
        return [
            TextBlock(
                text="hello world",
                page_number=1,
                section_name=None,
                paragraph_no=1,
            )
        ]

    monkeypatch.setattr(
        "app.services.document_source_service.readSourceBytes", fakeReadSource
    )
    monkeypatch.setattr(
        "app.services.document_parser.parse_document", fakeParse
    )

    calls = {"query": 0, "delete": 0, "insert": 0}

    def spyQuery(documentId: str) -> list:
        calls["query"] += 1
        return []

    def spyDelete(documentId: str) -> None:
        calls["delete"] += 1

    def spyInsert(records: list) -> None:
        calls["insert"] += 1

    monkeypatch.setattr(milvusModule, "queryDocumentChunks", spyQuery)
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", spyDelete)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", spyInsert)

    class _UsurpingEmbedding:
        """首次 embedding 调用时，另一执行者在独立会话里接管租约（换 token）。"""

        def __init__(self) -> None:
            self._usurped = False

        async def generateEmbedding(self, text: str) -> list[float]:
            if not self._usurped:
                self._usurped = True
                async with sessionFactory() as session:
                    row = await session.get(DocumentProcessingJob, jobId)
                    assert row is not None
                    row.lease_token = "usurper-token"
                    row.lease_until = _utcnow() + timedelta(seconds=600)
                    await session.commit()
            return [0.1, 0.2]

    monkeypatch.setattr(
        ragModule, "_getEmbeddingService", lambda: _UsurpingEmbedding()
    )

    with pytest.raises(document_worker.JobLeaseLost):
        await document_worker._executePipeline(
            sessionFactory, catalogId=catalogId, jobId=jobId, leaseToken=tokenA
        )

    # 写 Milvus 前就中止 ⇒ 三个写入函数都未被调用（不会产生重复 chunk）
    assert calls == {"query": 0, "delete": 0, "insert": 0}
    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.lease_token == "usurper-token"


# ---------------------------------------------------------------------------
# 批 1（Task 5）：版本感知读源 + 原子发布切换
# ---------------------------------------------------------------------------


def _stubPipelineDeps(
    monkeypatch: pytest.MonkeyPatch, readCalls: list[str]
) -> None:
    """打桩解析 / embedding / Milvus，保留 ``readSourceBytes`` 入参可观测。

    读源函数被替换为「记录 URL + 返回固定字节」——本组用例只验**读的是哪个
    原件**（活动版本的 ``source_key``），不验 MinIO 往返（另有 upload-async 覆盖）。
    """

    import app.infrastructure.milvus_client as milvusModule
    import app.services.rag_service as ragModule
    from app.services.document_parser import TextBlock

    async def fakeReadSource(storageUrl: str | None) -> bytes:
        readCalls.append(storageUrl or "")
        return b"hello world"

    async def fakeParse(content: bytes, mime: str, filename: str) -> list[TextBlock]:
        return [
            TextBlock(
                text="hello world",
                page_number=1,
                section_name=None,
                paragraph_no=1,
            )
        ]

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str) -> list[float]:
            return [0.1, 0.2]

    monkeypatch.setattr(
        "app.services.document_source_service.readSourceBytes", fakeReadSource
    )
    monkeypatch.setattr("app.services.document_parser.parse_document", fakeParse)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda documentId: None)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda records: None)


async def test_pipeline_reads_pending_version_source_over_published(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """换版进行中（旧 PUBLISHED + 新 PENDING 并存）⇒ 读 **PENDING** 的 source_key。

    部分唯一索引只约束 PENDING ⇒ 两行可并存；快照查询必须优先 PENDING
    （那是本次索引的行），否则会把旧版本原件重新向量化且发布指针不切。
    """

    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
    )

    oldSource = "s3://qa-knowledge-sources/sources/old-v1.docx"
    newSource = "s3://qa-knowledge-sources/sources/new-v2.docx"
    catalogId = await _seedCatalog(
        sessionFactory, storageUrl=oldSource, contentHash="a" * 64
    )
    publishedId = await _seedVersion(
        sessionFactory,
        catalogId,
        versionNo=1,
        label="v1.0",
        sourceKey=oldSource,
        status=VERSION_STATUS_PUBLISHED,
        sha256="a" * 64,
    )
    await _setPublishedPointer(sessionFactory, catalogId, publishedId)
    pendingId = await _seedVersion(
        sessionFactory,
        catalogId,
        versionNo=2,
        label="v2.0",
        sourceKey=newSource,
        status=VERSION_STATUS_PENDING,
        sha256="b" * 64,
    )
    jobId = await _addJob(sessionFactory, catalogId)
    claimed = await _claimOnce(sessionFactory, _utcnow())
    assert claimed is not None

    readCalls: list[str] = []
    _stubPipelineDeps(monkeypatch, readCalls)

    result = await document_worker._executePipeline(
        sessionFactory,
        catalogId=catalogId,
        jobId=jobId,
        leaseToken=claimed["lease_token"],
    )

    assert readCalls == [newSource], "必须读活动 PENDING 版本的原件（不是旧 storage_url）"
    assert result.pageCount == 1
    assert result.publish is not None
    assert result.publish["version_id"] == pendingId
    assert result.publish["source_url"] == newSource


async def test_pipeline_falls_back_to_storage_url_without_version_row(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """无版本行的存量目录（指针 NULL）⇒ 回落 ``catalog.storage_url`` 照常工作。"""

    legacySource = "s3://qa-knowledge-sources/sources/legacy.docx"
    catalogId = await _seedCatalog(sessionFactory, storageUrl=legacySource)
    jobId = await _addJob(sessionFactory, catalogId)
    claimed = await _claimOnce(sessionFactory, _utcnow())
    assert claimed is not None

    readCalls: list[str] = []
    _stubPipelineDeps(monkeypatch, readCalls)

    result = await document_worker._executePipeline(
        sessionFactory,
        catalogId=catalogId,
        jobId=jobId,
        leaseToken=claimed["lease_token"],
    )

    assert readCalls == [legacySource]
    assert result.publish is None, "无版本行 ⇒ 不做发布切换"


async def test_finish_job_publish_cas_is_noop_for_already_published_version(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """REINDEX 已 PUBLISHED 版本 ⇒ 发布 CAS 0 行：投影/指针不动，vectorized_at 刷新。

    即使有人（或旧快照）误把「已发布版本」当待发布提交，SQL 的
    ``WHERE status='PENDING'`` 也必须让切换整体空转（不得把别行置 SUPERSEDED）。
    """

    from app.domain.document_pipeline_models import VERSION_STATUS_PUBLISHED

    oldProjection = "s3://qa-knowledge-sources/sources/old-projection.docx"
    versionSource = "s3://qa-knowledge-sources/sources/already-published.docx"
    catalogId = await _seedCatalog(
        sessionFactory,
        storageUrl=oldProjection,
        contentHash="c" * 64,
        version="v0-old",
    )
    versionId = await _seedVersion(
        sessionFactory,
        catalogId,
        versionNo=1,
        label="v2.0",
        sourceKey=versionSource,
        status=VERSION_STATUS_PUBLISHED,
        sha256="d" * 64,
        mimeType="text/plain",
        fileSize=999,
    )
    await _setPublishedPointer(sessionFactory, catalogId, versionId)
    jobId = await _addJob(sessionFactory, catalogId)
    claimed = await _claimOnce(sessionFactory, _utcnow())
    assert claimed is not None

    versionPublish = {
        "version_id": versionId,
        "version_label": "v2.0",
        "source_url": versionSource,
        "sha256": "d" * 64,
        "effective_at": None,
        "mime_type": "text/plain",
        "file_size": 999,
    }
    async with sessionFactory() as session:
        accepted = await finishJob(
            session,
            jobId=jobId,
            leaseToken=claimed["lease_token"],
            ok=True,
            now=_utcnow(),
            pageCount=1,
            durationMs=10,
            versionPublish=versionPublish,
        )
    assert accepted is True

    from app.domain.document_pipeline_models import DocumentVersion

    async with sessionFactory() as session:
        rows = (
            await session.execute(
                select(DocumentVersion).where(
                    DocumentVersion.catalog_id == catalogId
                )
            )
        ).scalars().all()
    assert [row.status for row in rows] == [VERSION_STATUS_PUBLISHED]
    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.published_version_id == versionId, "指针不得被重写"
    assert catalog.version == "v0-old", "CAS 0 行 ⇒ catalog 投影不得刷新"
    assert catalog.storage_url == oldProjection
    assert catalog.content_hash == "c" * 64
    assert catalog.vectorized_at is not None, "REINDEX 仍须刷新 vectorized_at"

