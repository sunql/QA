"""批 5c（0198）：看板索引补强 —— 部分索引 + 两条跨表 `created_time` 索引。

三处变更（纯索引，**零列语义改动、零数据迁移**）：

1. ``ix_document_job_finished_at`` 由普通索引改为**部分索引**
   ``WHERE finished_at IS NOT NULL``：看板窗口只查有终态时间的行，部分索引
   体积小、写入更轻。先 drop 旧索引再建新索引（同名字符串不允许原地改写）。
2. ``ix_document_parse_run_created_at``：看板 parse 耗时查询按
   ``document_parse_run.created_time`` 扫时间窗。
3. ``ix_document_index_run_created_at``：看板 index 耗时查询按
   ``document_index_run.created_time`` 扫时间窗。

ORM 与迁移**逐条对称**（本仓 schema drift 已知坑：单侧漏声明 ⇒ drift 误报 /
autogenerate 提议 DROP）：

- ``DocumentProcessingJob.__table_args__``（``document_pipeline_models.py``）
  的部分索引带 ``postgresql_where=sa.text("finished_at IS NOT NULL")``；
- ``DocumentParseRun.__table_args__`` 补 ``ix_document_parse_run_created_at``；
- ``DocumentIndexRun.__table_args__``（``document_index_models.py``）补
  ``ix_document_index_run_created_at``。

``downgrade()``：删两条跨表索引 → 删部分索引 → 还原普通索引（顺序与
``upgrade()`` 相反）。

Revision ID: 0198；down_revision: "0197"（批 5c T1；实施时以 `alembic heads` 为准）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0198"
down_revision = "0197"
branch_labels = None
depends_on = None

_JOB_TABLE = "document_processing_job"
_JOB_FINISHED_INDEX = "ix_document_job_finished_at"
_PARTIAL_WHERE = "finished_at IS NOT NULL"

#: 跨表索引名 → (表名, 列名)
_CROSS_TABLE_INDEXES: dict[str, tuple[str, str]] = {
    "ix_document_parse_run_created_at": ("document_parse_run", "created_time"),
    "ix_document_index_run_created_at": ("document_index_run", "created_time"),
}


def upgrade() -> None:
    # 1) 普通索引 → 部分索引（同名，必须先 drop）
    op.drop_index(_JOB_FINISHED_INDEX, table_name=_JOB_TABLE)
    op.create_index(
        _JOB_FINISHED_INDEX,
        _JOB_TABLE,
        ["finished_at"],
        postgresql_where=sa.text(_PARTIAL_WHERE),
    )

    # 2) 两条跨表 created_time 索引
    for name, (table, column) in _CROSS_TABLE_INDEXES.items():
        op.create_index(name, table, [column])


def downgrade() -> None:
    for name, (table, _column) in reversed(list(_CROSS_TABLE_INDEXES.items())):
        op.drop_index(name, table_name=table)

    # 部分索引 → 还原普通索引
    op.drop_index(_JOB_FINISHED_INDEX, table_name=_JOB_TABLE)
    op.create_index(_JOB_FINISHED_INDEX, _JOB_TABLE, ["finished_at"])
