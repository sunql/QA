"""引擎对决维度（批 2b-i Task 5）：`retrieval_eval_run.engine`。

- `retrieval_eval_run.engine`：一次评测所用解析引擎（``docling``/``paddle``），
  A5 原 golden 回归（现状解析路径）写 NULL。纯加列、零回填。
- ORM（`app/domain/document_pipeline_models.py` 的 `RetrievalEvalRun`）与迁移
  必须双向一致（本仓 schema drift 已知坑）。

Revision ID: 0181；down_revision: 0180。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0181"
down_revision = "0180"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "retrieval_eval_run",
        sa.Column("engine", sa.String(32), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("retrieval_eval_run", "engine")
