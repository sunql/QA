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
