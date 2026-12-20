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
from collections.abc import AsyncIterator, Iterator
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
    _persistParseRun,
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


@pytest.fixture(autouse=True)
def _resetPromotionThrottle() -> Iterator[None]:
    """模块级节流状态跨用例共享 ⇒ 前后复位（断言失败也不泄漏到后续用例）。"""
    from app.services.document_version_promotion_service import resetPromotionThrottle

    resetPromotionThrottle()
    yield
    resetPromotionThrottle()


def _sha(data: bytes) -> str:
    """字节 SHA-256（与 Worker 的原件字节回验同口径）。"""
    import hashlib

    return hashlib.sha256(data).hexdigest()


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
    firstStartedAt: datetime | None = None,
    attemptStartedAt: datetime | None = None,
    finishedAt: datetime | None = None,
) -> tuple[int, int]:
    """建一个 catalog + 一个 job，返回 ``(jobId, catalogId)``。

    三个时间戳（批 5c / 0197）可预置 ⇒ 便于构造「已跑过一轮」的历史行。
    """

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
            first_started_at=firstStartedAt,
            attempt_started_at=attemptStartedAt,
            finished_at=finishedAt,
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

        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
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
    monkeypatch: pytest.MonkeyPatch,
    readCalls: list[str],
    blocks: list[Any] | None = None,
) -> None:
    """打桩解析 / embedding / Milvus，保留 ``readSourceBytes`` 入参可观测。

    读源函数被替换为「记录 URL + 返回固定字节」——本组用例只验**读的是哪个
    原件**（活动版本的 ``source_key``），不验 MinIO 往返（另有 upload-async 覆盖）。
    ``blocks`` 非空 ⇒ 用调用方给的解析产物（落盘用例需要定位符/多块）。
    """

    import app.infrastructure.milvus_client as milvusModule
    import app.services.document_index_publish_service as publishModule
    import app.services.rag_service as ragModule
    from app.services.document_parser import TextBlock

    async def fakeReadSource(storageUrl: str | None) -> bytes:
        readCalls.append(storageUrl or "")
        return b"hello world"

    async def fakeParse(content: bytes, mime: str, filename: str) -> list[TextBlock]:
        if blocks is not None:
            return blocks
        return [
            TextBlock(
                text="hello world",
                page_number=1,
                section_name=None,
                paragraph_no=1,
            )
        ]

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1, 0.2]

    monkeypatch.setattr(
        "app.services.document_source_service.readSourceBytes", fakeReadSource
    )
    monkeypatch.setattr("app.services.document_parser.parse_document", fakeParse)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda documentId: None)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda records: None)
    # 批 3a：v2 影子写也是外部世界（打桩防真实 Milvus 连接；断言不在此改）
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunksV2", lambda records: len(records)
    )
    # 批 3b Task 3：发布链对账（queryDocumentChunksV2）也是外部世界——替身无
    # v2 记录可查 ⇒ 对账不齐 ⇒ 批次停 WRITTEN（发布链不阻塞 job 结果断言）；
    # 重试退避关闭（替身无 Bounded 快照窗口，重试只拖慢测试）。
    monkeypatch.setattr(
        milvusModule, "queryDocumentChunksV2", lambda expr, **kwargs: []
    )
    monkeypatch.setattr(publishModule, "RECONCILE_ATTEMPTS", 1)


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
        sha256=_sha(b"hello world"),
    )
    await _setPublishedPointer(sessionFactory, catalogId, publishedId)
    pendingId = await _seedVersion(
        sessionFactory,
        catalogId,
        versionNo=2,
        label="v2.0",
        sourceKey=newSource,
        status=VERSION_STATUS_PENDING,
        sha256=_sha(b"hello world"),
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

    # 无版本行 ⇒ 无处挂 run（批 1 的 legacy 回落语义）⇒ 落盘整体跳过
    from app.domain.document_pipeline_models import DocumentParseRun

    async with sessionFactory() as session:
        runs = (await session.execute(select(DocumentParseRun))).scalars().all()
    assert runs == [], "version_id 为 NULL 的存量目录不得产生 parse_run 行"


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
        sha256=_sha(b"hello world"),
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



# ---------------------------------------------------------------------------
# 批 2a：解析产物落盘（run 行 + 分批块行 + supersedes 审计链）
# ---------------------------------------------------------------------------


async def _seedVersionedCatalog(
    sessionFactory: async_sessionmaker[AsyncSession],
    *,
    sourceUrl: str = "s3://qa-knowledge-sources/sources/persist.docx",
    sha256: str | None = None,
) -> tuple[int, int]:
    """建「目录 + PUBLISHED 版本 + 发布指针」，返回 ``(catalogId, versionId)``。

    活动版本非空是批 2a 落盘的前提（``version_id`` 为 NULL 的存量目录跳过落盘）。
    """

    from app.domain.document_pipeline_models import VERSION_STATUS_PUBLISHED

    catalogId = await _seedCatalog(
        sessionFactory, storageUrl=sourceUrl, contentHash=sha256
    )
    versionId = await _seedVersion(
        sessionFactory,
        catalogId,
        versionNo=1,
        label="v1.0",
        sourceKey=sourceUrl,
        status=VERSION_STATUS_PUBLISHED,
        sha256=sha256,
    )
    await _setPublishedPointer(sessionFactory, catalogId, versionId)
    return catalogId, versionId


async def _loadRuns(
    sessionFactory: async_sessionmaker[AsyncSession], versionId: int
) -> list[Any]:
    from app.domain.document_pipeline_models import DocumentParseRun

    async with sessionFactory() as session:
        return list(
            (
                await session.execute(
                    select(DocumentParseRun)
                    .where(DocumentParseRun.version_id == versionId)
                    .order_by(DocumentParseRun.run_no.asc())
                    .execution_options(populate_existing=True)
                )
            ).scalars().all()
        )


async def _loadBlocks(
    sessionFactory: async_sessionmaker[AsyncSession], parseRunId: int
) -> list[Any]:
    from app.domain.document_pipeline_models import DocumentBlock

    async with sessionFactory() as session:
        return list(
            (
                await session.execute(
                    select(DocumentBlock)
                    .where(DocumentBlock.parse_run_id == parseRunId)
                    .order_by(DocumentBlock.block_no.asc())
                    .execution_options(populate_existing=True)
                )
            ).scalars().all()
        )


async def test_pipeline_persists_parse_run_and_blocks(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """成功解析 ⇒ run 行 READY + 块行（定位符 / block_id / 初始状态）完整落库。"""

    from app.domain.document_pipeline_models import (
        BLOCK_TYPE_TEXT,
        PARSE_STATUS_READY,
        REVIEW_STATUS_AUTO,
    )
    from app.services.document_parser import TextBlock

    catalogId, versionId = await _seedVersionedCatalog(sessionFactory)
    jobId = await _addJob(sessionFactory, catalogId)

    blocks = [
        TextBlock("第一章 总则", 1, "第一章 总则", 1),
        TextBlock("第一条 目的", 1, "第一章 总则", 2),
        TextBlock("第二条 范围", 2, "第二章 适用范围", 1),
        TextBlock("无章节段落", 2, None, 2),
    ]
    readCalls: list[str] = []
    _stubPipelineDeps(monkeypatch, readCalls, blocks=blocks)

    result = await runOnce(sessionFactory, workerId="worker-persist")
    assert result == "succeeded"

    runs = await _loadRuns(sessionFactory, versionId)
    assert len(runs) == 1
    run = runs[0]
    assert run.version_id == versionId
    assert run.run_no == 1
    assert run.parser_name == "text-blocks"
    assert len(run.parser_config_hash) == 64
    assert run.schema_version == 1
    assert run.quality_status == PARSE_STATUS_READY
    assert run.supersedes_id is None
    assert run.error_code is None and run.error_message is None

    rows = await _loadBlocks(sessionFactory, run.id)
    assert run.block_count == len(blocks) == len(rows)
    assert run.page_count == 2, "page_count 取解析块的最大页码"

    assert [b.block_no for b in rows] == [1, 2, 3, 4]
    assert [b.block_id for b in rows] == [
        "b_1_0001",
        "b_1_0002",
        "b_1_0003",
        "b_1_0004",
    ]
    for row, sourceBlock in zip(rows, blocks, strict=True):
        assert row.block_type == BLOCK_TYPE_TEXT
        assert row.text == sourceBlock.text
        assert row.original_text == sourceBlock.text, "初始识别文本不可变"
        assert row.revision == 0
        assert row.review_status == REVIEW_STATUS_AUTO
        assert row.locator == {
            "page": sourceBlock.page_number,
            "paragraphNo": sourceBlock.paragraph_no,
            "sectionName": sourceBlock.section_name,
        }
    assert rows[0].section_path == ["第一章 总则"]
    assert rows[2].section_path == ["第二章 适用范围"]
    assert rows[3].section_path is None, "section_name 为空 ⇒ section_path 为空"

    assert (await _loadJob(sessionFactory, jobId)).state == "SUCCEEDED"


async def test_persist_section_path_passthrough_from_adapter(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """批 2b-ii：适配器给出多级 ``section_path`` 时原样落 JSONB 列。

    无 ``section_path`` 的块仍按批 2a 的单级语义回落（见上一条用例）。
    """

    from app.services.document_parser import TextBlock

    _catalogId, versionId = await _seedVersionedCatalog(sessionFactory)
    blocks = [
        TextBlock(
            "1.1 交付",
            1,
            "1.1 交付",
            1,
            section_path=["第一章", "1.1 交付"],
        ),
    ]
    run = await _persistParseRun(
        sessionFactory,
        versionId=versionId,
        blocks=blocks,
        pageCount=None,
        parserConfigHash="0" * 64,
    )
    rows = await _loadBlocks(sessionFactory, run.id)
    assert len(rows) == 1
    assert rows[0].section_path == ["第一章", "1.1 交付"]


async def test_pipeline_persists_xlsx_row_locator_without_double_expansion(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """批 2b-ii：XLSX 适配器块经真实管线落库 —— 单元格 locator 并入 JSONB。

    同时守住「不二次展开」：适配器已产出带 ``cellRange`` 的 ``table_row``
    块（``table_data.rowsExpanded=True``），Worker ``expandTableRows`` 若再按
    ``tableData.rows`` 展开 ⇒ 同源行落两份向量。
    """

    import io

    from openpyxl import Workbook

    from app.services.document_parser import parse_document

    wb = Workbook()
    ws = wb.active
    ws.title = "报价"
    ws.append(["品名", "单价"])
    ws.append(["螺栓", "0.5"])
    ws.append(["垫片", "0.2"])
    buf = io.BytesIO()
    wb.save(buf)

    catalogId, versionId = await _seedVersionedCatalog(sessionFactory)
    await _addJob(sessionFactory, catalogId)
    sourceBlocks = await parse_document(
        buf.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "t.xlsx",
    )
    assert len(sourceBlocks) == 3, "1 table + 2 table_row"
    _stubPipelineDeps(monkeypatch, [], blocks=sourceBlocks)

    assert await runOnce(sessionFactory, workerId="worker-xlsx") == "succeeded"
    runs = await _loadRuns(sessionFactory, versionId)
    rows = await _loadBlocks(sessionFactory, runs[0].id)

    # Worker 未二次展开：落库行数与适配器块数一致
    assert len(rows) == len(sourceBlocks) == 3
    assert runs[0].block_count == 3

    tableRow = rows[0]
    assert tableRow.block_type == "table"
    assert tableRow.locator["sheet"] == "报价"
    assert tableRow.locator["cellRange"] == "A1:B3"
    assert tableRow.locator["visible"] is True

    rowBlocks = [row for row in rows if row.block_type == "table_row"]
    assert [row.locator["cellRange"] for row in rowBlocks] == ["A2:B2", "A3:B3"]


async def test_persist_failure_marks_run_failed_and_retry_creates_new_run(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """块行写失败 ⇒ run 终态 FAILED + job 回队退避；重试成功 ⇒ 新 run 递增、FAILED 保留。

    失败发生在 run 行已 commit（PENDING）之后 ⇒ 异常路径必须把该 run 置 FAILED，
    且因为落盘在 ``advanceJobStage`` 之前，job 仍停在 PARSE（而非 INDEX）。
    """

    from app.domain import document_pipeline_models as pipelineModels
    from app.domain.document_pipeline_models import (
        PARSE_STATUS_FAILED,
        PARSE_STATUS_READY,
    )
    from app.services.document_parser import TextBlock

    catalogId, versionId = await _seedVersionedCatalog(sessionFactory)
    jobId = await _addJob(sessionFactory, catalogId)
    _stubPipelineDeps(
        monkeypatch, [], blocks=[TextBlock("正文", 1, "第一章", 1)]
    )

    explode = {"on": True}
    realInit = pipelineModels.DocumentBlock.__init__

    def explodingInit(self: Any, *args: Any, **kwargs: Any) -> None:
        if explode["on"]:
            raise RuntimeError("块行写入失败")
        realInit(self, *args, **kwargs)

    monkeypatch.setattr(
        pipelineModels.DocumentBlock, "__init__", explodingInit
    )

    assert await runOnce(sessionFactory, workerId="worker-persist-fail") == "failed"

    job = await _loadJob(sessionFactory, jobId)
    assert job.state == "QUEUED", "批 0 退避：未到上限回 QUEUED"
    assert job.attempt == 1
    assert job.stage == "PARSE", "落盘在阶段推进之前 ⇒ 失败时仍停在 PARSE"
    assert job.error_code == "DOCUMENT_PIPELINE_FAILED"
    assert "块行写入失败" in (job.error_message or "")
    assert job.next_run_at > _utcnow(), "失败必须推退避时间"

    runs = await _loadRuns(sessionFactory, versionId)
    assert len(runs) == 1
    failedRun = runs[0]
    assert failedRun.run_no == 1
    assert failedRun.quality_status == PARSE_STATUS_FAILED
    assert failedRun.error_code == "PARSE_PERSIST_FAILED"
    assert "块行写入失败" in (failedRun.error_message or "")
    assert await _loadBlocks(sessionFactory, failedRun.id) == [], "失败 run 不留块行"

    # 模拟退避到期后再执行（RETRY 语义）：成功 ⇒ 新 run，FAILED run 保留在链上
    explode["on"] = False
    async with sessionFactory() as session:
        row = await session.get(DocumentProcessingJob, jobId)
        assert row is not None
        row.next_run_at = _utcnow()
        await session.commit()

    assert (
        await runOnce(sessionFactory, workerId="worker-persist-retry") == "succeeded"
    )

    runs = await _loadRuns(sessionFactory, versionId)
    assert [r.run_no for r in runs] == [1, 2]
    assert runs[0].quality_status == PARSE_STATUS_FAILED, "FAILED run 必须保留"
    assert runs[1].quality_status == PARSE_STATUS_READY
    assert runs[1].supersedes_id == runs[0].id, "新 run 接上审计链（含 FAILED 前驱）"
    assert len(await _loadBlocks(sessionFactory, runs[0].id)) == 0
    assert len(await _loadBlocks(sessionFactory, runs[1].id)) == 1
    assert (await _loadJob(sessionFactory, jobId)).state == "SUCCEEDED"


async def test_ambiguous_commit_keeps_ready_run_and_blocks(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """模糊提交守卫：READY 事务已在服务端落地、客户端 commit 才抛错 ⇒ 保持 READY。

    直接打桩 ``AsyncSession.commit``：第 2 次 commit（READY 事务）**真实提交后**
    再抛错，模拟「服务端成功、客户端报错」。异常路径重查到 READY + 已提交块行 ⇒
    不得降级成 FAILED（否则违反「FAILED run 无块行」不变式）。
    """

    from app.domain.document_pipeline_models import PARSE_STATUS_READY
    from app.services.document_parser import TextBlock

    _, versionId = await _seedVersionedCatalog(sessionFactory)
    blocks = [TextBlock("正文", 1, "第一章", 1)]

    realCommit = AsyncSession.commit
    commitCount = {"n": 0}

    async def commitThenBoom(self: AsyncSession) -> None:
        await realCommit(self)
        commitCount["n"] += 1
        if commitCount["n"] == 2:
            raise RuntimeError("READY 提交后客户端崩溃")

    monkeypatch.setattr(AsyncSession, "commit", commitThenBoom)

    with pytest.raises(RuntimeError, match="READY 提交后客户端崩溃"):
        await _persistParseRun(
            sessionFactory,
            versionId=versionId,
            blocks=blocks,
            pageCount=1,
            parserConfigHash="f" * 64,
        )

    runs = await _loadRuns(sessionFactory, versionId)
    assert len(runs) == 1
    assert runs[0].quality_status == PARSE_STATUS_READY, "模糊提交不得降级 FAILED"
    assert runs[0].error_code is None
    assert runs[0].block_count == len(blocks)
    rows = await _loadBlocks(sessionFactory, runs[0].id)
    assert len(rows) == len(blocks), "READY 的块行必须保留"


async def test_empty_parse_still_raises_and_writes_no_run(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """空解析 ⇒ 现状 ValueError 语义不变（不产 run 行）。"""

    from app.domain.document_pipeline_models import DocumentParseRun
    from app.services.document_parser import TextBlock  # noqa: F401 —— 保持返回类型契约

    catalogId, versionId = await _seedVersionedCatalog(sessionFactory)
    jobId = await _addJob(sessionFactory, catalogId)
    _stubPipelineDeps(monkeypatch, [], blocks=[])

    assert await runOnce(sessionFactory, workerId="worker-empty") == "failed"

    job = await _loadJob(sessionFactory, jobId)
    assert job.state == "QUEUED"
    assert "文档解析结果为空" in (job.error_message or "")
    async with sessionFactory() as session:
        runs = (await session.execute(select(DocumentParseRun))).scalars().all()
    assert runs == [], "空解析不得产生 run 行"


# ---------------------------------------------------------------------------
# 批 2b-i（Task 3）：run.engine 三态写入
# ---------------------------------------------------------------------------


async def test_parse_run_engine_is_null_on_legacy_path(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PARSE_ENGINE_URL 空 ⇒ 走 parse_document，run.engine 必须为 NULL。"""

    from app.config import getSettings

    monkeypatch.delenv("PARSE_ENGINE_URL", raising=False)
    getSettings.cache_clear()

    catalogId, versionId = await _seedVersionedCatalog(sessionFactory)
    await _addJob(sessionFactory, catalogId)
    _stubPipelineDeps(monkeypatch, [])

    assert await runOnce(sessionFactory, workerId="worker-engine-null") == "succeeded"
    runs = await _loadRuns(sessionFactory, versionId)
    assert len(runs) == 1
    assert runs[0].engine is None
    assert runs[0].per_page_summary is None, "现状路径无逐页证据 ⇒ SQL NULL"


async def test_parse_run_engine_records_routed_engine(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """URL 非空且路由成功 ⇒ run.engine = PARSE_ENGINE_NAME。"""

    from app.services.document_parser import RoutedParseResult, TextBlock

    catalogId, versionId = await _seedVersionedCatalog(sessionFactory)
    await _addJob(sessionFactory, catalogId)
    _stubPipelineDeps(monkeypatch, [])

    perPage = [{"page": 1, "sourceMethod": "engine_ocr", "chars": 5, "ms": 10}]

    async def fakeRouted(content: bytes, mime: str, filename: str) -> RoutedParseResult:
        return RoutedParseResult(
            blocks=[TextBlock("引擎页文字", 1, None, 1)],
            perPage=perPage,
            engineUsed="paddle",
            fallbackUsed=False,
        )

    monkeypatch.setattr(
        "app.services.document_parser.parsePdfRouted", fakeRouted
    )

    assert await runOnce(sessionFactory, workerId="worker-engine-routed") == "succeeded"
    runs = await _loadRuns(sessionFactory, versionId)
    assert len(runs) == 1
    assert runs[0].engine == "paddle"
    assert runs[0].per_page_summary == perPage, "perPage 证据必须落 run 行"


async def test_parse_run_engine_records_tesseract_fallback(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """sidecar 不可达 ⇒ run.engine = tesseract_fallback（明示降级，不冒充引擎）。"""

    from app.services.document_parser import RoutedParseResult, TextBlock

    catalogId, versionId = await _seedVersionedCatalog(sessionFactory)
    await _addJob(sessionFactory, catalogId)
    _stubPipelineDeps(monkeypatch, [])

    async def fakeRouted(content: bytes, mime: str, filename: str) -> RoutedParseResult:
        return RoutedParseResult(
            blocks=[TextBlock("OCR 兜底", 1, None, 1)],
            perPage=[{"page": 1, "sourceMethod": "tesseract_fallback", "chars": 4, "ms": 0}],
            engineUsed="tesseract_fallback",
            fallbackUsed=True,
        )

    monkeypatch.setattr(
        "app.services.document_parser.parsePdfRouted", fakeRouted
    )

    assert await runOnce(sessionFactory, workerId="worker-engine-fallback") == "succeeded"
    runs = await _loadRuns(sessionFactory, versionId)
    assert len(runs) == 1
    assert runs[0].engine == "tesseract_fallback"


# ---------------------------------------------------------------------------
# 批 2b-i（Task 4）：B3 打标 + B2 表格双表征落块
# ---------------------------------------------------------------------------


async def test_pipeline_persists_boilerplate_and_table_dual_representation(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """端到端落盘：B3 标记 + B2 parent table + 行级化块 + pdfRegion + 逐页证据。

    Worker 在落块前对合并块跑 B3/B2；本用例从 ``parsePdfRouted`` 注入**原始**
    引擎块（未经打标），断言落库形态就是最终形态。
    """

    from app.domain.document_pipeline_models import (
        BLOCK_TYPE_TABLE,
        BLOCK_TYPE_TABLE_ROW,
        BLOCK_TYPE_TEXT,
        PARSE_STATUS_READY,
    )
    from app.services.document_parser import RoutedParseResult, TextBlock

    catalogId, versionId = await _seedVersionedCatalog(sessionFactory)
    await _addJob(sessionFactory, catalogId)
    _stubPipelineDeps(monkeypatch, [])

    def _header(page: int) -> TextBlock:
        return TextBlock("公司机密", page, None, 1)

    tableBlock = TextBlock(
        text="表",
        page_number=2,
        section_name=None,
        paragraph_no=2,
        block_type=BLOCK_TYPE_TABLE,
        table_data={"header": ["组", "值"], "rows": [["甲", "1"], ["乙", "2"]]},
        bbox=(0.1, 0.3, 0.9, 0.5),
    )
    rawBlocks = [
        _header(1),
        TextBlock("正文一", 1, None, 2),
        _header(2),
        tableBlock,
        TextBlock("正文二", 2, None, 3),
        _header(3),
        TextBlock("正文三", 3, None, 2),
    ]
    perPage = [
        {"page": 1, "sourceMethod": "text_layer", "chars": 10, "ms": 0},
        {"page": 2, "sourceMethod": "engine_ocr", "chars": 20, "ms": 150},
        {"page": 3, "sourceMethod": "text_layer", "chars": 10, "ms": 0},
    ]

    async def fakeRouted(content: bytes, mime: str, filename: str) -> RoutedParseResult:
        return RoutedParseResult(
            blocks=rawBlocks,
            perPage=perPage,
            engineUsed="docling",
            fallbackUsed=False,
        )

    monkeypatch.setattr(
        "app.services.document_parser.parsePdfRouted", fakeRouted
    )

    assert await runOnce(sessionFactory, workerId="worker-b3-b2") == "succeeded"

    runs = await _loadRuns(sessionFactory, versionId)
    assert len(runs) == 1
    run = runs[0]
    assert run.engine == "docling"
    assert run.quality_status == PARSE_STATUS_READY
    assert run.per_page_summary == perPage

    rows = await _loadBlocks(sessionFactory, run.id)
    # 7 原始块 + 2 个展开行块 = 9（block_no 连续）
    assert len(rows) == 9
    assert [b.block_no for b in rows] == list(range(1, 10))
    assert run.block_count == 9
    assert run.page_count == 3

    # B3：3/3 页首重复 ⇒ 三个页眉块打标；正文不标
    headerRows = [row for row in rows if row.text == "公司机密"]
    assert len(headerRows) == 3
    assert all(row.is_boilerplate is True for row in headerRows)
    assert all(
        row.is_boilerplate is False for row in rows if row.text != "公司机密"
    )

    # B2：parent table 保留结构与 bbox → locator.pdfRegion
    tableRow = rows[3]
    assert tableRow.block_type == BLOCK_TYPE_TABLE
    assert tableRow.table_data == tableBlock.table_data
    assert tableRow.text == "表"
    assert tableRow.locator == {
        "page": 2,
        "paragraphNo": 2,
        "sectionName": None,
        "pdfRegion": [0.1, 0.3, 0.9, 0.5],
    }

    # B2：行级化块紧接 parent，继承页码，block_no 连续
    rowBlocks = [row for row in rows if row.block_type == BLOCK_TYPE_TABLE_ROW]
    assert len(rowBlocks) == 2
    assert [row.block_no for row in rowBlocks] == [5, 6]
    assert rowBlocks[0].text == "表头: 组 | 值\n组: 甲 | 值: 1"
    assert rowBlocks[1].text == "表头: 组 | 值\n组: 乙 | 值: 2"
    for row in rowBlocks:
        assert row.locator["page"] == 2
        assert row.table_data is None
        assert row.is_boilerplate is False

    # 非表格文字块仍是 text，且 locator 无 pdfRegion（保持批 2a 形状）
    bodyRows = [row for row in rows if row.text == "正文一"]
    assert bodyRows[0].block_type == BLOCK_TYPE_TEXT
    assert "pdfRegion" not in bodyRows[0].locator


# ---------------------------------------------------------------------------
# 批 4b（Task 5）：图片管线接入 Worker（失败不阻塞主流程）
# ---------------------------------------------------------------------------


async def test_worker_image_pipeline_failure_does_not_fail_document(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """图片管线炸了 ⇒ 文档仍 SUCCEEDED（不阻塞主流程）。

    同时断言 ``collectImages`` 确实被调用一次：否则「管线根本未接入」也会
    让本用例误绿（测试没有驱动到被测代码）。
    """

    from app.services import image_evidence_service as imageModule

    catalogId, _versionId = await _seedVersionedCatalog(sessionFactory)
    jobId = await _addJob(sessionFactory, catalogId)
    _stubPipelineDeps(monkeypatch, [])

    calls = {"n": 0}

    def _boom(**_kwargs):
        calls["n"] += 1
        raise RuntimeError("image pipeline exploded")

    monkeypatch.setattr(imageModule, "collectImages", _boom)
    result = await runOnce(sessionFactory, workerId="worker-image-down")

    assert result == "succeeded"
    assert calls["n"] == 1, "Worker 必须驱动图片管线（否则本用例是假绿）"
    assert (await _loadJob(sessionFactory, jobId)).state == "SUCCEEDED"


async def test_worker_image_pipeline_merges_block_and_persists_row(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """成功路径：图片块并入 blocks 且 ``document_image_object`` 行回填 block_id。

    删除「块并入」或「persistImageObjects」任一处都会让本用例变红
    （与上一条失败不阻塞用例互补）。
    """

    import io

    from PIL import Image

    from app.config import getSettings
    from app.domain.document_image_models import DocumentImageObject
    from app.services import image_evidence_service as imageModule
    from app.services.document_parser import TextBlock

    monkeypatch.setenv("PARSE_ENGINE_URL", "http://parse-engine:8100")
    getSettings.cache_clear()
    try:
        catalogId, versionId = await _seedVersionedCatalog(sessionFactory)
        await _addJob(sessionFactory, catalogId)
        _stubPipelineDeps(monkeypatch, [], blocks=[TextBlock("正文", 1, None, 1)])

        buffer = io.BytesIO()
        Image.new("RGB", (120, 80), (1, 2, 3)).save(buffer, format="PNG")
        imageObject = imageModule.ImageObject(
            1, 1, None, buffer.getvalue(), "image/png", "image_doc"
        )
        monkeypatch.setattr(
            imageModule, "collectImages", lambda **_kwargs: [imageObject]
        )

        async def _fakeOcr(imageBytes, **_kwargs):
            return "图片文字"

        monkeypatch.setattr(imageModule, "ocrImage", _fakeOcr)
        monkeypatch.setattr(
            imageModule, "putSourceObject", lambda key, data, mime: key
        )

        assert await runOnce(sessionFactory, workerId="worker-image-ok") == "succeeded"

        runs = await _loadRuns(sessionFactory, versionId)
        rows = await _loadBlocks(sessionFactory, runs[0].id)
        imageRows = [row for row in rows if row.block_type == "image"]
        assert len(imageRows) == 1
        assert "图片文字" in imageRows[0].text

        async with sessionFactory() as session:
            images = (
                await session.execute(select(DocumentImageObject))
            ).scalars().all()
        assert len(images) == 1
        assert images[0].block_id == imageRows[0].block_id
    finally:
        getSettings.cache_clear()




# ---------------------------------------------------------------------------
# 生效时间闸门（交付 3 缺项）：未到期版本不写 v1、不切指针
# ---------------------------------------------------------------------------


def _stubV2Reconciled(monkeypatch: pytest.MonkeyPatch) -> None:
    """让 v2 对账通过：query 返回**实际写入过**的那些行（计数与集合都对得上）。

    ⚠️ 片段集合比对（P0-02 T04 / C03）：发布链除计数外还逐条比对 ``chunk_id``
    集合 ⇒ 替身必须返回**真实写入过**的行（带生产同形的 chunk_id），否则会被判
    「集合不符」而拒绝发布。这里把 insert 记录下来、query 原样吐回 —— 与生产
    「写进去什么就查得到什么」同形。
    """
    import re as _re

    import app.infrastructure.milvus_client as milvusModule

    written: dict[int, list[dict]] = {}

    def _insert(records):
        for record in records:
            written.setdefault(record["index_run_id"], []).append(dict(record))
        return len(records)

    def _rows(expr, *, outputFields=None, limit=10, **kwargs):
        match = _re.search(r"index_run_id == (\d+)", expr)
        runId = int(match.group(1)) if match else -1
        return [dict(r) for r in written.get(runId, [])][: int(limit)]

    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", _insert)
    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", _rows)


def _stubClauseExtraction(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """记录条款抽取调用（catalogId 列表）；调用点在函数内惰性 import。"""
    import app.services.contract_clause_service as clauseModule

    calls: list[int] = []

    async def _fake(sessionFactory, *, catalogId, **kwargs):
        calls.append(catalogId)
        return None

    monkeypatch.setattr(clauseModule, "runContractClauseExtractionGuarded", _fake)
    return calls


async def _seedDeferredCatalog(
    sessionFactory: async_sessionmaker[AsyncSession], *, effectiveAt
) -> tuple[int, int, int]:
    """catalog + PUBLISHED v1（指针已设）+ PENDING v2（effectiveAt 指定）+ QUEUED job。"""
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
    )

    catalogId = await _seedCatalog(
        sessionFactory, storageUrl="s3://qa-knowledge-sources/a.txt", contentHash="a" * 64
    )
    oldVersionId = await _seedVersion(
        sessionFactory, catalogId, versionNo=1, label="v1.0",
        sourceKey="s3://qa-knowledge-sources/a.txt",
        status=VERSION_STATUS_PUBLISHED, sha256=_sha(b"hello world"),
    )
    await _setPublishedPointer(sessionFactory, catalogId, oldVersionId)
    newVersionId = await _seedVersion(
        sessionFactory, catalogId, versionNo=2, label="v2.0",
        sourceKey="s3://qa-knowledge-sources/b.txt",
        status=VERSION_STATUS_PENDING, sha256=_sha(b"hello world"), effectiveAt=effectiveAt,
    )
    await _addJob(sessionFactory, catalogId)
    return catalogId, oldVersionId, newVersionId


async def _seedIndexOnlyCatalog(
    sessionFactory: async_sessionmaker[AsyncSession], *, effectiveAt
) -> tuple[int, int, int]:
    """catalog + PUBLISHED v1（指针已设）+ PENDING v2（effectiveAt）+ READY
    parse_run + QUEUED ``INDEX_ONLY`` job（到期补发布路径的块源）。"""
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
    )
    from app.services.document_parser import TextBlock

    catalogId = await _seedCatalog(
        sessionFactory, storageUrl="s3://qa-knowledge-sources/a.txt", contentHash="a" * 64
    )
    oldVersionId = await _seedVersion(
        sessionFactory, catalogId, versionNo=1, label="v1.0",
        sourceKey="s3://qa-knowledge-sources/a.txt",
        status=VERSION_STATUS_PUBLISHED, sha256=_sha(b"hello world"),
    )
    await _setPublishedPointer(sessionFactory, catalogId, oldVersionId)
    newVersionId = await _seedVersion(
        sessionFactory, catalogId, versionNo=2, label="v2.0",
        sourceKey="s3://qa-knowledge-sources/b.txt",
        status=VERSION_STATUS_PENDING, sha256=_sha(b"hello world"),
        effectiveAt=effectiveAt,
    )
    await _persistParseRun(
        sessionFactory,
        versionId=newVersionId,
        blocks=[TextBlock("供应商公告", 1, None, 1)],
        pageCount=1,
        parserConfigHash="x" * 64,
    )
    async with sessionFactory() as session:
        session.add(
            DocumentProcessingJob(
                catalog_id=catalogId,
                stage="INDEX",
                kind="INDEX_ONLY",
                state="QUEUED",
                attempt=0,
                priority=0,
                next_run_at=_utcnow(),
            )
        )
        await session.commit()
    return catalogId, oldVersionId, newVersionId


async def test_future_effective_version_defers_publish(
    sessionFactory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """未到期：job SUCCEEDED、v1 未写、run VERIFIED、两个指针都不动、版本仍 PENDING。"""
    from datetime import date, timedelta

    import app.infrastructure.milvus_client as milvusModule
    from app.domain.document_index_models import DocumentIndexRun
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        DocumentVersion,
    )

    catalogId, oldVersionId, newVersionId = await _seedDeferredCatalog(
        sessionFactory, effectiveAt=date.today() + timedelta(days=10)
    )
    v1Writes: list[int] = []
    _stubPipelineDeps(monkeypatch, [])
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: v1Writes.append(len(records))
    )
    _stubV2Reconciled(monkeypatch)
    clauseCalls = _stubClauseExtraction(monkeypatch)

    assert await runOnce(sessionFactory, workerId="worker-defer") == "succeeded"

    assert v1Writes == [], "未到期版本不得写 v1（旧版必须继续服务）"
    assert clauseCalls == [], "延后发布不得提前触发条款抽取（只是浪费 LLM 调用）"
    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.published_version_id == oldVersionId
    assert catalog.published_index_run_id is None, "v2 指针不得提前切换"
    async with sessionFactory() as session:
        newVersion = await session.get(DocumentVersion, newVersionId)
        assert newVersion is not None and newVersion.status == VERSION_STATUS_PENDING
        run = (
            await session.execute(
                select(DocumentIndexRun).where(DocumentIndexRun.version_id == newVersionId)
            )
        ).scalars().one()
        assert run.state == "VERIFIED", "索引仍应完成并验证"


async def test_past_effective_version_publishes_as_before(
    sessionFactory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """到期/过去/空：与现状逐字一致（v1 写 + 版本切换 + 指针前进）。"""
    from datetime import date, timedelta

    import app.infrastructure.milvus_client as milvusModule
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PUBLISHED,
        DocumentVersion,
    )

    catalogId, _oldVersionId, newVersionId = await _seedDeferredCatalog(
        sessionFactory, effectiveAt=date.today() - timedelta(days=1)
    )
    v1Writes: list[int] = []
    _stubPipelineDeps(monkeypatch, [])
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: v1Writes.append(len(records))
    )
    _stubV2Reconciled(monkeypatch)
    clauseCalls = _stubClauseExtraction(monkeypatch)

    assert await runOnce(sessionFactory, workerId="worker-due") == "succeeded"

    assert len(v1Writes) == 1
    assert clauseCalls == [catalogId], "到期发布后应触发一次条款抽取"
    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.published_version_id == newVersionId
    assert catalog.published_index_run_id is not None
    async with sessionFactory() as session:
        newVersion = await session.get(DocumentVersion, newVersionId)
        assert newVersion is not None and newVersion.status == VERSION_STATUS_PUBLISHED


async def test_future_effective_index_only_defers_publish(
    sessionFactory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """延后 INDEX_ONLY（Task 2 消费路径）：未到期 ⇒ v1 不写、指针/版本不动。"""
    from datetime import date, timedelta

    import app.infrastructure.milvus_client as milvusModule
    from app.domain.document_index_models import DocumentIndexRun
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        DocumentVersion,
    )

    catalogId, oldVersionId, newVersionId = await _seedIndexOnlyCatalog(
        sessionFactory, effectiveAt=date.today() + timedelta(days=10)
    )

    v1Writes: list[int] = []
    _stubPipelineDeps(monkeypatch, [])
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: v1Writes.append(len(records))
    )
    _stubV2Reconciled(monkeypatch)
    clauseCalls = _stubClauseExtraction(monkeypatch)

    assert await runOnce(sessionFactory, workerId="worker-index-only-defer") == "succeeded"

    assert v1Writes == [], "未到期版本不得写 v1"
    assert clauseCalls == [], "INDEX_ONLY 延后时同样不得触发条款抽取"
    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.published_version_id == oldVersionId
    assert catalog.published_index_run_id is None
    async with sessionFactory() as session:
        newVersion = await session.get(DocumentVersion, newVersionId)
        assert newVersion is not None and newVersion.status == VERSION_STATUS_PENDING
        run = (
            await session.execute(
                select(DocumentIndexRun).where(DocumentIndexRun.version_id == newVersionId)
            )
        ).scalars().one()
        assert run.state == "VERIFIED", "索引仍应完成并验证"


async def test_due_index_only_runs_clause_extraction(
    sessionFactory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """INDEX_ONLY 真正发布（publishDue=True）⇒ 发布后补一次条款抽取。

    这是延后版本到期的主路径：全量管线第一次延后时抽取被跳过，到期由
    INDEX_ONLY 补发布 ⇒ 必须在这里补抽，否则合同条款候选恒为 0。
    """
    import app.infrastructure.milvus_client as milvusModule
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PUBLISHED,
        DocumentVersion,
    )

    todayUtc = datetime.now(UTC).date()
    catalogId, _oldVersionId, newVersionId = await _seedIndexOnlyCatalog(
        sessionFactory, effectiveAt=todayUtc
    )
    v1Writes: list[int] = []
    _stubPipelineDeps(monkeypatch, [])
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: v1Writes.append(len(records))
    )
    _stubV2Reconciled(monkeypatch)
    clauseCalls = _stubClauseExtraction(monkeypatch)

    assert await runOnce(sessionFactory, workerId="worker-index-only-due") == "succeeded"

    assert len(v1Writes) == 1, "到期 INDEX_ONLY 必须补写 v1"
    assert clauseCalls == [catalogId], "到期补发布后应触发一次条款抽取"
    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.published_version_id == newVersionId
    async with sessionFactory() as session:
        version = await session.get(DocumentVersion, newVersionId)
        assert version is not None and version.status == VERSION_STATUS_PUBLISHED


async def test_published_future_effective_version_still_publishes(
    sessionFactory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """PUBLISHED + 未来 effective_at（legacy/ARCHIVE_ONLY 可达）⇒ 不延后。

    闸门只针对 PENDING 待生效版本；否则该版本被 REINDEX 时会永久停在
    「v1 不写、指针不切」（promote 只认 PENDING）。版本本身非 PENDING ⇒
    finishJob 不切版本（``PipelineResult.publish is None``），但 v1 与 v2 指针照常前进。
    """
    from datetime import timedelta

    import app.infrastructure.milvus_client as milvusModule
    from app.domain.document_index_models import DocumentIndexRun
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PUBLISHED,
        DocumentVersion,
    )

    future = datetime.now(UTC).date() + timedelta(days=10)
    catalogId = await _seedCatalog(
        sessionFactory, storageUrl="s3://qa-knowledge-sources/a.txt", contentHash="a" * 64
    )
    versionId = await _seedVersion(
        sessionFactory, catalogId, versionNo=1, label="v1.0",
        sourceKey="s3://qa-knowledge-sources/a.txt",
        status=VERSION_STATUS_PUBLISHED, sha256=_sha(b"hello world"),
        effectiveAt=future,
    )
    await _addJob(sessionFactory, catalogId)
    claimed = await _claimOnce(sessionFactory, _utcnow())
    assert claimed is not None

    v1Writes: list[int] = []
    _stubPipelineDeps(monkeypatch, [])
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: v1Writes.append(len(records))
    )
    _stubV2Reconciled(monkeypatch)

    result = await document_worker._executePipeline(
        sessionFactory,
        catalogId=catalogId,
        jobId=claimed["id"],
        leaseToken=claimed["lease_token"],
    )

    assert v1Writes == [1], "PUBLISHED 版本即使 effective_at 在未来也必须写 v1"
    assert result.publish is None, "非 PENDING 版本不做版本切换"
    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.published_index_run_id is not None, "v2 指针照常前进"
    async with sessionFactory() as session:
        version = await session.get(DocumentVersion, versionId)
        assert version is not None and version.status == VERSION_STATUS_PUBLISHED
        run = (
            await session.execute(
                select(DocumentIndexRun).where(DocumentIndexRun.version_id == versionId)
            )
        ).scalars().one()
        assert run.state == "VERIFIED"


async def test_due_version_promoted_then_published_by_index_only_job(
    sessionFactory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    """延后 → 改期到今天 → 促进登记 INDEX_ONLY → runOnce 消费 → 版本/指针切换 + v1 补写。"""
    from datetime import timedelta

    import app.infrastructure.milvus_client as milvusModule
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PUBLISHED,
        VERSION_STATUS_SUPERSEDED,
        DocumentVersion,
    )
    from app.services.document_version_promotion_service import promoteDueVersions

    # 与生产/促进服务同一时钟口径（UTC），避免本地日期漂移。
    todayUtc = datetime.now(UTC).date()
    catalogId, oldVersionId, newVersionId = await _seedDeferredCatalog(
        sessionFactory, effectiveAt=todayUtc + timedelta(days=10)
    )
    v1Writes: list[int] = []
    _stubPipelineDeps(monkeypatch, [])
    monkeypatch.setattr(
        milvusModule, "insertDocumentChunks", lambda records: v1Writes.append(len(records))
    )
    _stubV2Reconciled(monkeypatch)

    assert await runOnce(sessionFactory, workerId="worker-e2e-1") == "succeeded"
    assert v1Writes == []

    # 到期：把 effective_at 改成今天（模拟时间流逝）
    async with sessionFactory() as session:
        version = await session.get(DocumentVersion, newVersionId)
        assert version is not None
        version.effective_at = todayUtc
        await session.commit()

    jobIds = await promoteDueVersions(sessionFactory, now=_utcnow())
    assert len(jobIds) == 1

    assert await runOnce(sessionFactory, workerId="worker-e2e-2") == "succeeded"
    assert len(v1Writes) == 1, "到期后 INDEX_ONLY 补写 v1"

    catalog = await _loadCatalog(sessionFactory, catalogId)
    assert catalog.published_version_id == newVersionId
    assert catalog.published_index_run_id is not None
    async with sessionFactory() as session:
        newVersion = await session.get(DocumentVersion, newVersionId)
        oldVersion = await session.get(DocumentVersion, oldVersionId)
        assert newVersion is not None and newVersion.status == VERSION_STATUS_PUBLISHED
        assert oldVersion is not None and oldVersion.status == VERSION_STATUS_SUPERSEDED


async def test_idle_run_once_promotes_due_version(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """空闲轮（生产唯一接线点）：到期 PENDING 版本被登记为 INDEX_ONLY 任务。"""
    from app.services.document_parser import TextBlock

    catalogId = await _seedCatalog(
        sessionFactory, storageUrl="s3://qa-knowledge-sources/a.txt"
    )
    versionId = await _seedVersion(
        sessionFactory, catalogId, versionNo=1, label="v1.0",
        sourceKey="s3://qa-knowledge-sources/a.txt",
        status="PENDING", sha256=_sha(b"hello world"),
        effectiveAt=datetime.now(UTC).date(),
    )
    await _persistParseRun(
        sessionFactory, versionId=versionId,
        blocks=[TextBlock("正文", 1, None, 1)], pageCount=1,
        parserConfigHash="x" * 64,
    )

    assert await runOnce(sessionFactory, workerId="worker-promote") == "idle"

    async with sessionFactory() as session:
        jobs = (
            await session.execute(
                select(DocumentProcessingJob).where(
                    DocumentProcessingJob.catalog_id == catalogId
                )
            )
        ).scalars().all()
    assert len(jobs) == 1
    assert jobs[0].kind == "INDEX_ONLY"
    assert jobs[0].state == "QUEUED"


# ---------------------------------------------------------------------------
# 批 5c（0197）：看板观测时间戳的写入方
# ---------------------------------------------------------------------------


async def test_claim_stamps_first_and_attempt_started_at(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """领取 ⇒ ``first_started_at`` 与 ``attempt_started_at`` 落时间戳。

    看板的两项观测全靠这两列：**首次**领取时间算队列等待，当前 attempt
    的开始时间算阶段耗时。缺任一列 ⇒ 看板窗口恒空。
    """

    jobId, _ = await _seedJob(sessionFactory)
    now = _utcnow()

    claimed = await _claimOnce(sessionFactory, now)
    assert claimed is not None

    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.state == "LEASED"
    assert persisted.first_started_at is not None, "领取必须落 first_started_at"
    assert persisted.attempt_started_at is not None, "领取必须落 attempt_started_at"
    assert persisted.finished_at is None, "领取阶段无终态时间"


async def test_claim_preserves_first_started_at_and_refreshes_attempt_started_at(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """再次领取（重试轮）⇒ ``first_started_at`` 保留、``attempt_started_at`` 刷新。

    语义：**首次**领取时间跨重试保留（看板算「累计等待」），
    **当前** attempt 的开始时间每次领取刷新（看板算「本轮阶段耗时」）。
    """

    firstAt = _utcnow() - timedelta(minutes=10)
    jobId, _ = await _seedJob(sessionFactory, firstStartedAt=firstAt)
    now = _utcnow()

    claimed = await _claimOnce(sessionFactory, now)
    assert claimed is not None

    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.first_started_at is not None
    assert persisted.first_started_at == firstAt, (
        "首次领取时间必须跨重试保留（COALESCE），不得被后续领取覆盖"
    )
    assert persisted.attempt_started_at is not None
    assert persisted.attempt_started_at != firstAt, (
        "当前 attempt 的开始时间必须刷新为本次领取时刻"
    )


async def test_success_stamps_finished_at_and_keeps_attempt_started_at(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """成功 ⇒ ``finished_at`` 落终态时间，``attempt_started_at`` 保留。"""

    jobId, _ = await _seedJob(sessionFactory)
    now = _utcnow()
    claimed = await _claimOnce(sessionFactory, now)
    assert claimed is not None
    token = claimed["lease_token"]

    finishedNow = _utcnow()
    async with sessionFactory() as session:
        accepted = await finishJob(
            session,
            jobId=jobId,
            leaseToken=token,
            ok=True,
            now=finishedNow,
            pageCount=2,
            durationMs=12,
        )
    assert accepted is True

    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.state == "SUCCEEDED"
    assert persisted.finished_at is not None, "成功必须落 finished_at（看板窗口锚点）"
    assert persisted.attempt_started_at is not None, "终态不得抹掉 attempt_started_at"
    assert persisted.first_started_at is not None


async def test_failure_below_limit_keeps_finished_at_empty(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """失败回队（未达上限）⇒ ``finished_at`` **保持空**（未终态）。

    看板窗口按 ``finished_at`` 落窗 ⇒ 回队的任务**不算**终态事件，
    若这里落时间会把「还在排队」的任务误计成已完成。
    """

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
            now=_utcnow(),
            errorCode="DOCUMENT_PIPELINE_FAILED",
            errorMessage="boom",
        )
    assert accepted is True

    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.state == "QUEUED", "未达上限 ⇒ 回队"
    assert persisted.finished_at is None, (
        "未终态 ⇒ finished_at 必须为空（看板窗口只认终态事件）"
    )
    assert persisted.attempt_started_at is not None, (
        "attempt_started_at 必须保留（下次领取刷新，而非清空）"
    )


async def test_failure_at_limit_stamps_finished_at(
    sessionFactory: async_sessionmaker[AsyncSession],
) -> None:
    """失败达上限（FAILED 终态）⇒ ``finished_at`` 非空。"""

    jobId, _ = await _seedJob(sessionFactory, attempt=2)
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
            now=_utcnow(),
            errorCode="DOCUMENT_PIPELINE_FAILED",
            errorMessage="boom",
        )
    assert accepted is True

    persisted = await _loadJob(sessionFactory, jobId)
    assert persisted.state == "FAILED", "attempt=2 再失败 ⇒ 达上限终态"
    assert persisted.finished_at is not None, "终态 FAILED 必须落 finished_at"
