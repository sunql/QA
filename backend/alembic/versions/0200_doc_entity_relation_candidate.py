"""0200：文档↔本体自动关联的待复核队列（低置信分流）。

自动抽取的「文档讲哪些本体对象」：高置信自动写 document_entity_relation，
低置信进本表待人工确认。纯新增表，零数据回填 ⇒ downgrade = drop 表。

Revision ID: 0200；down_revision: "0199"（`alembic heads` 已核实 = 0199 head）。

Create Date: 2026-12-08
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0200"
down_revision = "0199"
branch_labels = None
depends_on = None

_TABLE = "document_entity_relation_candidate"
_STATUS_CHECK = "status IN ('PENDING','ACCEPTED','REJECTED')"
_CONFIDENCE_CHECK = "confidence >= 0 AND confidence <= 1"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("document_id", sa.String(length=50), nullable=False),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("entity_key", sa.String(length=100), nullable=False),
        sa.Column("relation_type", sa.String(length=30), nullable=False, server_default="OTHER"),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("extracted_by", sa.String(length=64), nullable=True),
        sa.Column("reviewed_by", sa.String(length=64), nullable=True),
        sa.Column("reviewed_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(_STATUS_CHECK, name="ck_doc_rel_candidate_status"),
        sa.CheckConstraint(_CONFIDENCE_CHECK, name="ck_doc_rel_candidate_confidence"),
    )
    op.create_index(
        "uq_doc_rel_candidate_pending",
        _TABLE,
        ["document_id", "entity_type", "entity_key"],
        unique=True,
        postgresql_where=sa.text("status = 'PENDING'"),
    )
    op.create_index(
        "ix_doc_rel_candidate_status",
        _TABLE,
        ["status"],
    )


def downgrade() -> None:
    op.drop_index("ix_doc_rel_candidate_status", table_name=_TABLE)
    op.drop_index("uq_doc_rel_candidate_pending", table_name=_TABLE)
    op.drop_table(_TABLE)
