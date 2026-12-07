"""批 5c T1：看板观测时间戳在**真实 PG** 上的落地校验（迁移 0197）。

为什么不能只在 unit 层断言：ORM 元数据里有列 ≠ 迁移已把列建到 DB。
unit 层（`app/tests/unit/test_document_pipeline_models.py`）守的是「ORM 声明了什么」，
本文件守的是「**DB 里真有什么**」——用 SQLAlchemy inspector 读真实库
（表结构由 `alembic upgrade head` 产生，与生产同路径，禁止 sqlite）。

三件事：
1. 三个时间戳列存在且**可空**（历史行没有取值 ⇒ 落空，不是默认 0）；
2. 六个看板索引在 DB 上真实存在；
3. ORM 声明的列集合 ⇄ DB 实际列集合**逐字相等**（拼写错误在这里暴露）。

只读元数据，不写业务数据。
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa

from app.domain.document_pipeline_models import DocumentProcessingJob
from app.infrastructure import database as dbModule

#: 批 5c 新增的三个观测时间戳列（均 timestamptz 可空）
_TIME_COLUMNS = ("first_started_at", "attempt_started_at", "finished_at")

#: `document_processing_job` 的**精确**列集合（fail-fast：列名拼写错误在这里暴露）。
#: 与迁移 0197 同步：0197 只加了三列 + 六个索引，既有列一个都没动。
_EXPECTED_COLUMNS = {
    "id", "catalog_id", "stage", "kind", "state", "attempt", "priority",
    "next_run_at", "lease_until", "lease_token",
    "error_code", "error_message", "page_count", "duration_ms",
    "first_started_at", "attempt_started_at", "finished_at",
    "created_time", "updated_time",
}

#: 批 5c 新增的六个看板索引（名 ⇄ 列序）
_INDEX_COLUMNS: dict[str, tuple[str, ...]] = {
    "ix_document_job_finished_at": ("finished_at",),
    "ix_document_job_first_started_at": ("first_started_at",),
    "ix_document_job_attempt_started_at": ("attempt_started_at",),
    "ix_document_job_state_stage": ("state", "stage"),
    "ix_document_job_kind_stage": ("kind", "stage"),
    "ix_document_job_created_at": ("created_time",),
}

_TABLE = "document_processing_job"


async def _inspectJobTable() -> tuple[list[dict], list[dict]]:
    """读真实 PG 上 `document_processing_job` 的列 / 索引元数据。

    反射查询会发 IO ⇒ 必须整体落在 `run_sync` 的 greenlet 里（否则
    MissingGreenlet）。
    """

    def _read(syncSession) -> tuple[list[dict], list[dict]]:
        inspector = sa.inspect(syncSession.connection())
        return inspector.get_columns(_TABLE), inspector.get_indexes(_TABLE)

    async with dbModule.getSessionFactory()() as session:
        return await session.run_sync(_read)


async def test_job_time_columns_nullable_and_indexed(client) -> None:
    """三个时间列可空 + 六个看板索引在 DB 上真实存在。"""
    columns, indexes = await _inspectJobTable()
    colsByName = {c["name"]: c for c in columns}
    for name in _TIME_COLUMNS:
        assert name in colsByName, f"DB 缺列 {name}（迁移 0197 未生效？）"
        assert colsByName[name]["nullable"] is True, f"{name} 必须可空"

    indexByName = {i["name"]: i for i in indexes}
    missing = sorted(set(_INDEX_COLUMNS) - set(indexByName))
    assert missing == [], f"DB 缺看板索引：{missing}"
    for name, expectedColumns in _INDEX_COLUMNS.items():
        assert tuple(indexByName[name]["column_names"]) == expectedColumns, (
            f"{name} 列序与契约不一致：{indexByName[name]['column_names']}"
        )


async def test_job_orm_columns_match_db(client) -> None:
    """ORM 声明的列集合 ⇄ DB 实际列集合**逐字相等**（防拼写错误 / 漏同步）。"""
    columns, _ = await _inspectJobTable()
    dbColumns = {c["name"] for c in columns}
    ormColumns = set(DocumentProcessingJob.__table__.columns.keys())
    assert ormColumns == dbColumns, (
        f"ORM ⇄ DB 列集合不一致（ORM 多：{sorted(ormColumns - dbColumns)}；"
        f"DB 多：{sorted(dbColumns - ormColumns)}）"
    )
    assert dbColumns == _EXPECTED_COLUMNS, (
        f"DB 列集合与契约不一致（多：{sorted(dbColumns - _EXPECTED_COLUMNS)}；"
        f"少：{sorted(_EXPECTED_COLUMNS - dbColumns)}）"
    )


async def _queryIndexDefs() -> dict[tuple[str, str], str]:
    """读真实 PG 的 ``pg_indexes.indexdef``（索引的**完整** DDL 文本）。

    ``inspector.get_indexes`` 的 ``dialect_options`` 在不同 SQLAlchemy 版本里
    对部分索引谓词的暴露不稳定；``pg_indexes`` 是权威文本，直接查它。
    只看本任务涉及的三张表（静态白名单，不拼用户输入）。
    """
    async with dbModule.getSessionFactory()() as session:
        rows = (
            await session.execute(
                sa.text(
                    "SELECT tablename, indexname, indexdef FROM pg_indexes "
                    "WHERE schemaname = 'public' AND tablename IN "
                    "('document_processing_job', 'document_parse_run', "
                    "'document_index_run')"
                )
            )
        ).all()
    return {(row[0], row[1]): row[2] for row in rows}


async def test_job_finished_at_index_is_partial_and_time_columns_have_no_default(
    client,
) -> None:
    """0198：`ix_document_job_finished_at` 是**部分索引**；三个时间列无 server_default。

    部分索引只覆盖 `finished_at IS NOT NULL` 的终态行（看板窗口只会查这些行），
    比全表索引小得多。历史行动态回填后索引仍被维护（索引定义与数据无关）。
    新列必须**没有** DB 侧默认值（否则历史行会被冒充成 0/now，看板口径失真）。
    """
    columns, _ = await _inspectJobTable()
    colsByName = {c["name"]: c for c in columns}
    for name in _TIME_COLUMNS:
        assert colsByName[name].get("default") is None, (
            f"{name} 不允许有 server_default（历史行必须保持 NULL）"
        )

    defs = await _queryIndexDefs()
    indexdef = defs[("document_processing_job", "ix_document_job_finished_at")]
    assert "WHERE" in indexdef.upper(), (
        f"ix_document_job_finished_at 必须是部分索引（0198）；实际：{indexdef}"
    )
    assert "finished_at IS NOT NULL" in indexdef, (
        f"部分索引谓词必须是 finished_at IS NOT NULL；实际：{indexdef}"
    )


async def test_dashboard_run_tables_have_created_at_indexes(client) -> None:
    """0198：两条跨表 `created_time` 索引存在（parse/index 耗时查询要扫这两表）。"""
    defs = await _queryIndexDefs()
    expected = {
        ("document_parse_run", "ix_document_parse_run_created_at"),
        ("document_index_run", "ix_document_index_run_created_at"),
    }
    missing = sorted(expected - set(defs))
    assert missing == [], f"DB 缺跨表 created_time 索引：{missing}"


async def test_backfill_job_timestamps_is_idempotent(client, dbSession) -> None:
    """回填脚本：历史终态行 ``finished_at = updated_time``；重复执行行数归零。"""
    from app.domain.models import DocumentCatalog
    from scripts.backfill_job_timestamps import backfillJobTimestamps

    now = datetime.now(UTC)
    catalog = DocumentCatalog(
        document_id="DOC-BACKFILL-5C-T3",
        document_name="批 5c T3 回填测试",
        document_type="SOP",
    )
    dbSession.add(catalog)
    await dbSession.flush()
    job = DocumentProcessingJob(
        catalog_id=catalog.id,
        stage="PARSE",
        kind="FULL",
        state="SUCCEEDED",
        attempt=0,
        priority=0,
        next_run_at=now,
    )
    dbSession.add(job)
    await dbSession.commit()
    jobId = job.id

    async def _readTimes() -> tuple[datetime | None, datetime]:
        row = (
            await dbSession.execute(
                sa.select(
                    DocumentProcessingJob.finished_at,
                    DocumentProcessingJob.updated_time,
                ).where(DocumentProcessingJob.id == jobId)
            )
        ).one()
        return row[0], row[1]

    # --dry-run 只统计不写
    assert await backfillJobTimestamps(dbSession, dry_run=True) == 1
    finishBefore, _ = await _readTimes()
    assert finishBefore is None, "dry-run 不允许写库"

    # 首次落库：finished_at == updated_time
    assert await backfillJobTimestamps(dbSession, dry_run=False) == 1
    finishAfter, updatedAfter = await _readTimes()
    assert finishAfter == updatedAfter, (
        f"回填值必须等于 updated_time：finished_at={finishAfter} "
        f"updated_time={updatedAfter}"
    )

    # 幂等：再跑行数归零，值不变
    assert await backfillJobTimestamps(dbSession, dry_run=False) == 0
    finishAgain, _ = await _readTimes()
    assert finishAgain == finishAfter, "重复执行不得改写既有 finished_at"
