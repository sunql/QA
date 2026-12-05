"""图片对象表 + document_block.block_type 扩 'image'（批 4b T1）。

Revision ID: 0193；down_revision: 0192（批 4a 候选表，经 `alembic heads` 核实）。
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0193"
down_revision = "0192"
branch_labels = None
depends_on = None

_SOURCE_CHECK = "source_kind IN ('pptx','pdf_page','image_doc')"
_STATUS_CHECK = "ocr_status IN ('DONE','SKIPPED','FAILED')"
_BLOCK_CHECK = "block_type IN ('text','table','table_row','image')"


def upgrade() -> None:
    op.create_table(
        "document_image_object",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.BigInteger(), nullable=False),
        sa.Column("parse_run_id", sa.BigInteger(), nullable=False),
        sa.Column("block_id", sa.String(32), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("object_ordinal", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(16), nullable=False),
        sa.Column("bbox", postgresql.JSONB(), nullable=True),
        sa.Column("media_key", sa.String(512), nullable=True),
        sa.Column("media_sha256", sa.String(64), nullable=False),
        sa.Column("media_size", sa.BigInteger(), nullable=False),
        sa.Column("media_mime", sa.String(64), nullable=False),
        sa.Column("ocr_text", sa.Text(), nullable=True),
        sa.Column("ocr_status", sa.String(16), nullable=False),
        sa.Column("ocr_skip_reason", sa.String(32), nullable=True),
        sa.Column("created_time", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_time", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(_SOURCE_CHECK, name="ck_document_image_source_kind"),
        sa.CheckConstraint(_STATUS_CHECK, name="ck_document_image_ocr_status"),
        sa.UniqueConstraint("parse_run_id", "page_number", "object_ordinal",
                            name="uq_document_image_placement"),
        sa.ForeignKeyConstraint(["version_id"], ["document_version.id"],
                                name="fk_document_image_version", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["parse_run_id"], ["document_parse_run.id"],
                                name="fk_document_image_parse_run", ondelete="RESTRICT"),
    )
    op.drop_constraint("ck_document_block_type", "document_block", type_="check")
    op.create_check_constraint("ck_document_block_type", "document_block", _BLOCK_CHECK)


def downgrade() -> None:
    """回滚。

    ⚠️ 一旦存量 ``document_block`` 已有 ``block_type='image'`` 行，重建三值
    CHECK 会失败；数据破坏性回滚需先清理 image 块（本批 T1 尚无写入方）。
    """
    op.drop_constraint("ck_document_block_type", "document_block", type_="check")
    op.create_check_constraint(
        "ck_document_block_type", "document_block",
        "block_type IN ('text','table','table_row')",
    )
    op.drop_table("document_image_object")
