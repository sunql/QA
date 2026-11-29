"""检索评估运行快照（A5，0178）：`retrieval_eval_run`。

- `retrieval_eval_run`：一行 = 一次 `run_eval` 的结果。golden 集与合成语料是
  仓内 JSON/文件（**SSOT 在仓内，不入库**），本表只存快照与门槛判定（`metrics`
  为四项指标的 JSONB 快照、`failures` 为未达标明细），供只读页展示与两次运行
  对比。`run_at` 为 timestamptz 运行开始时间，`git_sha` 可空（无 git 环境）。
  ORM（`app/domain/document_pipeline_models.py` 的 `RetrievalEvalRun`）与迁移
  必须双向一致（本仓 schema drift 已知坑）。
- **纯新建，零回填**：评估由 Task 4 的 `run_eval` 脚本在本次发布后写入，迁移只建结构。
- `downgrade()` 对称：drop 表（无子表/无外键）。

Revision ID: 0178；down_revision: 0177（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0178"
down_revision = "0177"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "retrieval_eval_run",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("golden_version", sa.Integer, nullable=False),
        sa.Column("git_sha", sa.String(40), nullable=True),
        sa.Column("case_count", sa.Integer, nullable=False),
        sa.Column("corpus_doc_count", sa.Integer, nullable=False),
        sa.Column("metrics", JSONB, nullable=False),
        sa.Column("passed", sa.Boolean, nullable=False),
        sa.Column("failures", JSONB, nullable=True),
        sa.Column("duration_ms", sa.Integer, nullable=False),
        sa.Column(
            "created_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    # 无子表/无外键：直接 drop（对称迁移）
    op.drop_table("retrieval_eval_run")
