"""document_image_object 索引 + object_ordinal 注释（批 4b 终审 M2/M4）。

Revision ID: 0194；down_revision: 0193（图片对象表）。

- ``ix_document_image_version_block``：块链查询（``version_id + block_id``）；
- ``ix_document_image_parse_run``：按 run 清理 / 最新 run 子查询；
- ``object_ordinal`` 注释：PDF 为文档级全局序号、PPTX 为页内序号，
  位置键恒为 ``(page_number, object_ordinal)``。
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0194"
down_revision = "0193"
branch_labels = None
depends_on = None

_ORDINAL_COMMENT = (
    "PDF 为文档级全局序号、PPTX 为页内序号；位置键 =(page, ordinal)"
)


def upgrade() -> None:
    op.create_index(
        "ix_document_image_version_block",
        "document_image_object",
        ["version_id", "block_id"],
    )
    op.create_index(
        "ix_document_image_parse_run",
        "document_image_object",
        ["parse_run_id"],
    )
    op.alter_column(
        "document_image_object",
        "object_ordinal",
        existing_type=sa.Integer(),
        comment=_ORDINAL_COMMENT,
    )


def downgrade() -> None:
    op.alter_column(
        "document_image_object",
        "object_ordinal",
        existing_type=sa.Integer(),
        comment=None,
    )
    op.drop_index(
        "ix_document_image_parse_run", table_name="document_image_object"
    )
    op.drop_index(
        "ix_document_image_version_block", table_name="document_image_object"
    )
