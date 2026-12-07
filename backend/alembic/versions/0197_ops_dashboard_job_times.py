"""批 5c（0197）：`document_processing_job` 看板观测时间戳 + 看板索引。

- `first_started_at` TIMESTAMPTZ NULL：首次被 Worker 领取的时间；看板用它算
  **队列等待**（`first_started_at - created_time`）。历史行没有该值 ⇒ 留空，
  看板以 `dataNotes` 计数，**不猜、不用 0 冒充**。
- `attempt_started_at` TIMESTAMPTZ NULL：当前 attempt 的开始时间；看板用它算
  **阶段耗时**基准（`阶段结束 - attempt_started_at`）。
- `finished_at` TIMESTAMPTZ NULL：终态（`SUCCEEDED` / 终态 `FAILED`）时间；
  看板的**统计窗口按它落**（半开区间 `[since, until)`）。

六个看板索引（名 ⇄ 列序必须与 ORM `__table_args__` **逐条对称**，本仓
schema drift 已知坑：单侧漏声明 ⇒ drift 误报 / autogenerate 提议 DROP）：

| 索引 | 列 | 支撑的看板查询 |
|---|---|---|
| `ix_document_job_finished_at` | `finished_at` | 窗口过滤（终态事件） |
| `ix_document_job_first_started_at` | `first_started_at` | 队列等待样本 |
| `ix_document_job_attempt_started_at` | `attempt_started_at` | 阶段耗时基准 |
| `ix_document_job_state_stage` | `state, stage` | 按阶段分组（队列/失败率） |
| `ix_document_job_kind_stage` | `kind, stage` | 按任务类型分组 |
| `ix_document_job_created_at` | `created_time` | 最老排队时长扫描 |

- 纯加列 + 加索引，**零回填**（历史行的时间戳由后续 Worker 写入逻辑产生；
  本迁移不改任何既有列语义）。
- `downgrade()` 先 drop 六个索引，再 drop 三列（顺序与 `upgrade()` 相反）。

Revision ID: 0197；down_revision: "0196"（批 5b；实施时以 `alembic heads` 为准）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0197"
down_revision = "0196"
branch_labels = None
depends_on = None

_TABLE = "document_processing_job"

#: 索引名 → 列序（与 ORM `DocumentProcessingJob.__table_args__` 逐条对称）
_INDEX_COLUMNS: dict[str, tuple[str, ...]] = {
    "ix_document_job_finished_at": ("finished_at",),
    "ix_document_job_first_started_at": ("first_started_at",),
    "ix_document_job_attempt_started_at": ("attempt_started_at",),
    "ix_document_job_state_stage": ("state", "stage"),
    "ix_document_job_kind_stage": ("kind", "stage"),
    "ix_document_job_created_at": ("created_time",),
}

#: 新增的三列（列名 → 类型）
_TIME_COLUMNS = (
    "first_started_at",
    "attempt_started_at",
    "finished_at",
)


def upgrade() -> None:
    for name in _TIME_COLUMNS:
        op.add_column(_TABLE, sa.Column(name, sa.DateTime(timezone=True), nullable=True))
    for indexName, columns in _INDEX_COLUMNS.items():
        op.create_index(indexName, _TABLE, list(columns))


def downgrade() -> None:
    for indexName in reversed(list(_INDEX_COLUMNS)):
        op.drop_index(indexName, table_name=_TABLE)
    for name in reversed(_TIME_COLUMNS):
        op.drop_column(_TABLE, name)
