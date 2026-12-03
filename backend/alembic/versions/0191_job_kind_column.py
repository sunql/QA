"""处理任务 kind 列（批 3b Task 5）：FULL / INDEX_ONLY 两种消费形态。

- `document_processing_job.kind`：任务类型。``FULL`` = 完整管线
  （PARSE → INDEX，现状语义，存量行 server_default 回填）；``INDEX_ONLY`` =
  **只跑 INDEX 段**——沿用目标 parse_run 的 DB blocks 重建向量（不重新解析、
  不新建 parse_run），随后走与首次索引一致的发布链（批 3b 设计 §REINDEX）。
- CHECK `kind IN ('FULL','INDEX_ONLY')` 钉住枚举，与 ORM
  `app/domain/document_pipeline_models.py` 的 `DocumentProcessingJob`
  **逐字对称**（0188/0190 两处同步已知坑）。

downgrade：先摘 CHECK 再摘列（列上的 server_default 随列一起删除；
存量 kind 值只可能是两枚举之一，无需数据清理）。

Revision ID: 0191；down_revision: 0190（发布批次指针，经 `alembic heads` 核实）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0191"
down_revision = "0190"
branch_labels = None
depends_on = None

# ⚠️ 与 ORM DocumentProcessingJob 的 kind CHECK 逐字对称（勿改一字）
_KIND_CHECK = "kind IN ('FULL','INDEX_ONLY')"
_CHECK_NAME = "ck_document_job_kind"


def upgrade() -> None:
    # 存量行全部是完整管线语义 ⇒ server_default 'FULL' 回填
    op.add_column(
        "document_processing_job",
        sa.Column("kind", sa.String(16), nullable=False, server_default="FULL"),
    )
    op.create_check_constraint(_CHECK_NAME, "document_processing_job", _KIND_CHECK)


def downgrade() -> None:
    op.drop_constraint(_CHECK_NAME, "document_processing_job", type_="check")
    op.drop_column("document_processing_job", "kind")
