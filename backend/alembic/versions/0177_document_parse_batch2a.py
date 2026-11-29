"""文档解析产物落盘（批 2a，0177）：`document_parse_run` + `document_block`。

- `document_parse_run`：一行 = 一次解析运行。同一版本可多次解析（REINDEX 产生
  新 run），`uq_document_parse_run_no` 保证 `(version_id, run_no)` 唯一；
  `supersedes_id` **自引用**指向被它取代的上一 run（**任意状态，含 FAILED**），
  审计链因此不断；`quality_status` 状态机 PENDING → READY / FAILED。
- `document_block`：一行 = 统一解析 JSON 的一个块（DB 形态，复核修订的本体）。
  `text` 为当前文本、`original_text` 为初始识别文本（不可变）；
  `(parse_run_id, block_no)` 与 `(parse_run_id, block_id)` 各自唯一；
  `ix_document_block_review` 支撑复核列表扫描；`block_type` / `review_status`
  进 CHECK 钉住枚举。
  ORM（`app/domain/document_pipeline_models.py` 的 `DocumentParseRun` /
  `DocumentBlock`）与迁移必须双向一致（本仓 schema drift 已知坑）。
- **纯新建，零回填**：解析产物由 Worker 在本次发布后写入，迁移只建结构。
- `downgrade()` 对称：先 drop 块表（子），再 drop 运行表（父，含自引用 FK）。

Revision ID: 0177；down_revision: 0176（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0177"
down_revision = "0176"
branch_labels = None
depends_on = None

_RUN_STATUS_CHECK = "quality_status IN ('PENDING','READY','FAILED')"
_BLOCK_TYPE_CHECK = "block_type IN ('text')"
_BLOCK_REVIEW_CHECK = "review_status IN ('AUTO','CONFIRMED','CORRECTED')"


def upgrade() -> None:
    op.create_table(
        "document_parse_run",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.BigInteger, nullable=False),
        sa.Column("run_no", sa.Integer, nullable=False),
        sa.Column("parser_name", sa.String(64), nullable=False),
        sa.Column("parser_config_hash", sa.String(64), nullable=False),
        sa.Column("schema_version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("block_count", sa.Integer, nullable=True),
        sa.Column("page_count", sa.Integer, nullable=True),
        sa.Column(
            "quality_status", sa.String(16), nullable=False, server_default="PENDING",
        ),
        sa.Column("supersedes_id", sa.BigInteger, nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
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
            name="fk_document_parse_run_version",
        ),
        # 自引用 FK：被取代的上一 run（任意状态，含 FAILED）
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["document_parse_run.id"],
            name="fk_document_parse_run_supersedes",
        ),
        sa.CheckConstraint(_RUN_STATUS_CHECK, name="ck_document_parse_run_status"),
    )
    op.create_index(
        "uq_document_parse_run_no", "document_parse_run",
        ["version_id", "run_no"], unique=True,
    )

    op.create_table(
        "document_block",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("parse_run_id", sa.BigInteger, nullable=False),
        sa.Column("block_no", sa.Integer, nullable=False),
        sa.Column("block_id", sa.String(32), nullable=False),
        sa.Column("block_type", sa.String(16), nullable=False, server_default="text"),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("original_text", sa.Text, nullable=False),
        sa.Column("locator", JSONB, nullable=True),
        sa.Column("section_path", JSONB, nullable=True),
        sa.Column("revision", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "review_status", sa.String(16), nullable=False, server_default="AUTO",
        ),
        sa.Column("reviewed_by", sa.String(64), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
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
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_document_block_run",
        ),
        sa.CheckConstraint(_BLOCK_TYPE_CHECK, name="ck_document_block_type"),
        sa.CheckConstraint(_BLOCK_REVIEW_CHECK, name="ck_document_block_review_status"),
    )
    op.create_index(
        "uq_document_block_no", "document_block",
        ["parse_run_id", "block_no"], unique=True,
    )
    op.create_index(
        "uq_document_block_block_id", "document_block",
        ["parse_run_id", "block_id"], unique=True,
    )
    op.create_index(
        "ix_document_block_review", "document_block",
        ["parse_run_id", "review_status"],
    )


def downgrade() -> None:
    # 先 drop 子表（块），再 drop 父表（运行；自引用 FK 随表一起消失）
    op.drop_index("ix_document_block_review", table_name="document_block")
    op.drop_index("uq_document_block_block_id", table_name="document_block")
    op.drop_index("uq_document_block_no", table_name="document_block")
    op.drop_table("document_block")
    op.drop_index("uq_document_parse_run_no", table_name="document_parse_run")
    op.drop_table("document_parse_run")
