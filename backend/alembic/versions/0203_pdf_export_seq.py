"""0203：PDF 导出文件名的每日流水计数表。

用户需求（2026-12-10）：导出文件名 = 年月日-4 位流水，每天从 0001 起。
流水必须是**跨请求持久**且**并发安全**的 ⇒ 专用小表 + UPSERT 原子递增
（``INSERT .. ON CONFLICT DO UPDATE .. RETURNING``，PG 侧单语句原子）。

``system_config`` 不能当这个计数器：key 必须先存在（NotFoundError）、每次写
都会进审计（admin 操作留痕语义，导出流水不是 admin 操作）、且 admin 配置页
``listAll`` 会把所有键展示出来 ⇒ KV 表污染。

纯新增表，downgrade = 删表。

Revision ID: 0203；down_revision: "0202"。

Create Date: 2026-12-10
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0203"
down_revision = "0202"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pdf_export_seq",
        sa.Column("seq_date", sa.Date(), nullable=False),
        sa.Column("last_seq", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.PrimaryKeyConstraint("seq_date"),
    )


def downgrade() -> None:
    op.drop_table("pdf_export_seq")
