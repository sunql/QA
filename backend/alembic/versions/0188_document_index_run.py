"""版本化向量数据底座（批 3a，0188）：`document_index_run` 单表。

- `document_index_run`：一行 = 版本内一次向量索引批次（v2 影子写的记账头）。
  `run_no` 版本内序号（`(version_id, run_no)` UNIQUE——幂等重跑的 DB 层兜底）；
  `model_id`/`chunk_profile` 记本批次嵌入模型与切分配置标识；`expected_count`/
  `written_count` 写后对账；`state` CHECK 钉 PENDING/WRITING/WRITTEN/FAILED
  （3b 扩 VERIFIED/RETIRED）；`error_code` 终态 FAILED 时落。
- **RESTRICT FK**（批 2a/2b-iii 删除序红线）：挂 `document_version` /
  `document_parse_run`。删除序：`document_index_run` → `document_parse_run` →
  `document_version`——`document_service.deleteDocument` 级联序已在
  parse_run 之前补 index_run 跳。
- 本表**无种子**（ unlike 0185 模板表）：批次行由 Worker/回填脚本运行时落。
- ORM（`app/domain/document_pipeline_models.py` 的 `DocumentIndexRun`）与
  迁移必须双向一致（本仓 schema drift 已知坑）。

Revision ID: 0188；down_revision: 0187（字典批，迁移号串行占号不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0188"
down_revision = "0187"
branch_labels = None
depends_on = None

_STATE_CHECK = "state IN ('PENDING','WRITING','WRITTEN','FAILED')"


def upgrade() -> None:
    op.create_table(
        "document_index_run",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.BigInteger, nullable=False),
        sa.Column("parse_run_id", sa.BigInteger, nullable=False),
        sa.Column("run_no", sa.Integer, nullable=False),
        sa.Column("model_id", sa.String(128), nullable=False),
        sa.Column("chunk_profile", sa.String(128), nullable=False),
        sa.Column("expected_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("written_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "state", sa.String(16), nullable=False, server_default="PENDING",
        ),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column(
            "created_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_document_index_run_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_document_index_run_parse_run",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(_STATE_CHECK, name="ck_document_index_run_state"),
        sa.Index("uq_document_index_run_no", "version_id", "run_no", unique=True),
    )


def downgrade() -> None:
    # 子先于父（index_run 引用 version/parse_run；本表无再下层子表）
    op.drop_table("document_index_run")
