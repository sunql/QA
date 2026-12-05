"""到期促进：到期 PENDING 版本 → 登记 INDEX_ONLY 任务（真实 PG）。"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import (
    PARSE_STATUS_READY,
    VERSION_STATUS_PENDING,
    VERSION_STATUS_PUBLISHED,
    DocumentParseRun,
    DocumentProcessingJob,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.services.document_version_promotion_service import (
    promoteDueVersions,
    promoteDueVersionsThrottled,
    resetPromotionThrottle,
)
from app.tests import _pg_support

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _resetThrottle() -> Iterator[None]:
    """模块级节流状态跨用例共享 ⇒ 每例前后复位（防顺序依赖）。"""
    resetPromotionThrottle()
    yield
    resetPromotionThrottle()


@pytest.fixture()
async def sessionFactory(pg_engine) -> async_sessionmaker[AsyncSession]:
    """真实 PG 会话工厂（与 test_document_worker.py 同款；进出 TRUNCATE 全库）。"""
    await _pg_support._truncateAll(pg_engine)
    factory = async_sessionmaker(
        pg_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    yield factory
    await _pg_support._truncateAll(pg_engine)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _todayUtc() -> date:
    """与生产时钟口径一致（``datetime.now(UTC).date()``），避免本地日期漂移。"""
    return _utcnow().date()


async def _seed(
    factory: async_sessionmaker[AsyncSession],
    *,
    effectiveAt: date | None,
    status: str = VERSION_STATUS_PENDING,
    withReadyRun: bool = True,
    withActiveJob: bool = False,
) -> tuple[int, int]:
    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
            document_name="x.txt", document_type="OTHER", status="ACTIVE",
            security_level="L1",
        )
        session.add(catalog)
        await session.flush()
        version = DocumentVersion(
            catalog_id=catalog.id, version_no=1, version_label="v1.0",
            source_key="s3://x", sha256="a" * 64, mime_type="text/plain",
            file_size=1, effective_at=effectiveAt, status=status,
        )
        session.add(version)
        await session.flush()
        if withReadyRun:
            session.add(DocumentParseRun(
                version_id=version.id, run_no=1, parser_name="text-blocks",
                parser_config_hash="h", schema_version=1,
                quality_status=PARSE_STATUS_READY,
            ))
        if withActiveJob:
            session.add(DocumentProcessingJob(
                catalog_id=catalog.id, kind="FULL", stage="PARSE",
                state="QUEUED", next_run_at=_utcnow(),
            ))
        await session.commit()
        return catalog.id, version.id


async def _loadJobs(factory, catalogId: int) -> list[DocumentProcessingJob]:
    async with factory() as session:
        return list(
            (await session.execute(
                select(DocumentProcessingJob).where(
                    DocumentProcessingJob.catalog_id == catalogId
                )
            )).scalars().all()
        )


async def _addJob(
    factory, catalogId: int, *, state: str, kind: str = "INDEX_ONLY", stage: str = "INDEX"
) -> int:
    """直接种一条任务行（指定终态/活动态）。"""
    async with factory() as session:
        job = DocumentProcessingJob(
            catalog_id=catalogId, kind=kind, stage=stage, state=state,
            next_run_at=_utcnow(),
        )
        session.add(job)
        await session.commit()
        await session.refresh(job)
        return job.id


async def test_due_pending_version_gets_index_only_job(sessionFactory):
    catalogId, _ = await _seed(sessionFactory, effectiveAt=_todayUtc())
    jobIds = await promoteDueVersions(sessionFactory, now=_utcnow())
    assert len(jobIds) == 1
    jobs = await _loadJobs(sessionFactory, catalogId)
    assert len(jobs) == 1
    assert jobs[0].kind == "INDEX_ONLY"
    assert jobs[0].stage == "INDEX"
    assert jobs[0].state == "QUEUED"


async def test_promotion_is_idempotent_while_job_active(sessionFactory):
    await _seed(sessionFactory, effectiveAt=_todayUtc())
    assert len(await promoteDueVersions(sessionFactory, now=_utcnow())) == 1
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_future_version_not_promoted(sessionFactory):
    await _seed(sessionFactory, effectiveAt=_todayUtc() + timedelta(days=7))
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_null_effective_version_not_promoted(sessionFactory):
    await _seed(sessionFactory, effectiveAt=None)
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_published_version_not_promoted(sessionFactory):
    await _seed(
        sessionFactory, effectiveAt=_todayUtc(), status=VERSION_STATUS_PUBLISHED
    )
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_no_ready_parse_run_not_promoted(sessionFactory):
    await _seed(sessionFactory, effectiveAt=_todayUtc(), withReadyRun=False)
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_existing_active_job_blocks_promotion(sessionFactory):
    await _seed(sessionFactory, effectiveAt=_todayUtc(), withActiveJob=True)
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_superseded_older_pending_version_not_promoted(sessionFactory):
    """同 catalog 存在更新的版本行时，旧 PENDING 不促进。

    注：DB 部分唯一索引 ``uq_document_version_active_catalog`` 禁止同 catalog
    两行 PENDING，因此「更新的版本行」用 PUBLISHED 表示（谓词只约束 PENDING）。
    这仍精确覆盖「只有最新版本才可促进」的相关子查询。
    """
    catalogId, _oldVersionId = await _seed(sessionFactory, effectiveAt=_todayUtc())
    async with sessionFactory() as session:
        session.add(DocumentVersion(
            catalog_id=catalogId, version_no=2, version_label="v2.0",
            source_key="s3://y", sha256="b" * 64, mime_type="text/plain",
            file_size=1, effective_at=_todayUtc() + timedelta(days=30),
            status=VERSION_STATUS_PUBLISHED,
        ))
        await session.commit()
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_throttled_scan_skips_within_interval_and_resumes_after_reset(
    sessionFactory,
):
    """节流窗口内不再扫描；``resetPromotionThrottle`` 后恢复（Worker 空闲轮语义）。"""
    await _seed(sessionFactory, effectiveAt=_todayUtc())
    assert len(
        await promoteDueVersionsThrottled(sessionFactory, now=_utcnow())
    ) == 1
    # 窗口内新增候选也不可见（未扫描）。
    await _seed(sessionFactory, effectiveAt=_todayUtc())
    assert await promoteDueVersionsThrottled(sessionFactory, now=_utcnow()) == []
    resetPromotionThrottle()
    assert len(
        await promoteDueVersionsThrottled(sessionFactory, now=_utcnow())
    ) == 1


async def test_promote_caps_candidates_per_round(sessionFactory, monkeypatch):
    """单轮最多登记 ``PROMOTE_BATCH_LIMIT`` 个候选（剩余下一轮继续）。"""
    from app.services import document_version_promotion_service as promotion

    monkeypatch.setattr(promotion, "PROMOTE_BATCH_LIMIT", 2)
    for _ in range(3):
        await _seed(sessionFactory, effectiveAt=_todayUtc())

    jobIds = await promoteDueVersions(sessionFactory, now=_utcnow())

    assert len(jobIds) == 2


async def test_promote_never_raises_when_session_factory_fails():
    """会话工厂故障 ⇒ warning 后返回空表，绝不向 Worker 主循环抛。"""

    def brokenFactory():
        raise RuntimeError("db down")

    assert await promoteDueVersions(brokenFactory, now=_utcnow()) == []


@pytest.mark.parametrize(
    ("kind", "stage"), [("INDEX_ONLY", "INDEX"), ("FULL", "PARSE")]
)
async def test_latest_failed_job_blocks_promotion(sessionFactory, kind, stage):
    """最新任务 FAILED（任意 kind）⇒ 停止自动促进，等人工 RETRY/REINDEX。"""
    catalogId, _ = await _seed(sessionFactory, effectiveAt=_todayUtc())
    await _addJob(sessionFactory, catalogId, state="FAILED", kind=kind, stage=stage)
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_retried_active_job_blocks_promotion(sessionFactory):
    """用户已 RETRY（该行变 QUEUED/活动）⇒ 活动条件继续阻断，不重复登记。"""
    catalogId, _ = await _seed(sessionFactory, effectiveAt=_todayUtc())
    await _addJob(sessionFactory, catalogId, state="QUEUED")
    assert await promoteDueVersions(sessionFactory, now=_utcnow()) == []


async def test_latest_succeeded_job_does_not_block_promotion(sessionFactory):
    """最新任务 SUCCEEDED（上次仅延后未发布）⇒ 正常续期路径仍应促进。"""
    catalogId, _ = await _seed(sessionFactory, effectiveAt=_todayUtc())
    await _addJob(sessionFactory, catalogId, state="SUCCEEDED")
    jobIds = await promoteDueVersions(sessionFactory, now=_utcnow())
    assert len(jobIds) == 1
    jobs = await _loadJobs(sessionFactory, catalogId)
    assert [job.kind for job in jobs if job.state == "QUEUED"] == ["INDEX_ONLY"]


async def test_newest_version_is_scoped_per_catalog_not_global_max(sessionFactory):
    """「最新版本」必须是**同 catalog** 最新，而非全局最大 id（aliased 相关性）。

    变异检测：若子查询退化为同表自引用（相关条件恒真 ⇒ 全局 max），
    catalog B（未来生效、id 更大）会成为全局最新 ⇒ 到期 A 不被促进（返回 0）。
    """
    catalogA, _versionA = await _seed(sessionFactory, effectiveAt=_todayUtc())
    catalogB, versionB = await _seed(
        sessionFactory, effectiveAt=_todayUtc() + timedelta(days=30)
    )
    # 前提：B 的行 id 更大（成为全局最大）；TRUNCATE RESTART IDENTITY 保证。
    async with sessionFactory() as session:
        versions = (
            await session.execute(
                select(DocumentVersion.catalog_id, DocumentVersion.id).order_by(
                    DocumentVersion.id
                )
            )
        ).all()
    assert versions[-1] == (catalogB, versionB)

    jobIds = await promoteDueVersions(sessionFactory, now=_utcnow())
    assert len(jobIds) == 1, "只应促进到期的 catalog A"
    jobsA = await _loadJobs(sessionFactory, catalogA)
    assert len(jobsA) == 1
    assert jobsA[0].catalog_id == catalogA
    assert jobsA[0].kind == "INDEX_ONLY"
    assert await _loadJobs(sessionFactory, catalogB) == []


def test_active_job_states_matches_api_constant():
    """漂移守卫：服务层复制的活动态常量必须与 API 层逐字同值（仅测试比较）。"""
    from app.api.v1 import document_jobs
    from app.services import document_version_promotion_service as promotion

    assert promotion.ACTIVE_JOB_STATES == document_jobs.ACTIVE_JOB_STATES
