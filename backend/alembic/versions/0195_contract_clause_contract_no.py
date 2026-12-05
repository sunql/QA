"""合同条款候选加合同编号列（批 5a T2）：事实键的跨文档稳定标识。

Revision ID: 0195；down_revision: 0194（批 4b 图片索引）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0195"
down_revision = "0194"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "contract_clause_candidate",
        sa.Column("contract_no", sa.String(64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("contract_clause_candidate", "contract_no")
