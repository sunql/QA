"""催货单编号体系（0174）：业务单号 + 批次号。

- `chase_no`：年月日 + 4 位日内流水（0001–9999）—— **UNIQUE**（见下）
- `request_no`：P + 年月日 + 时分秒 + 3 位秒内流水（001–999）
- 纯加列 DDL，**零回填**（存量行两列 NULL ⇒ 展示回落 UUID 前 8 位）
- `downgrade` drop 两列与索引（催货单数据本身仍保留）

⚠️ **`ix_chase_draft_no` 必须是 UNIQUE**（不是普通索引）：
取号逻辑（`services/procurement_chase_numbering`）靠「同前缀最大号 + 1」分配，
若并发/事务边界出偏差会算出**重复号** ⇒ DB 层用唯一索引兜底 ⇒ 落库时抛
``IntegrityError``（**响亮失败**），而不是静默写进两条一模一样的单号。
存量行该列为 NULL ⇒ PG 的 UNIQUE 允许多个 NULL ⇒ 不冲突、不回填。

⚠️ `request_no` **不建**唯一索引：一次创建按供应商出多张单 ⇒ 它们**共享**
同一个批次号 ⇒ 加唯一索引会直接让第二批创建失败。

Revision ID: 0174；down_revision: 0173（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0174"
down_revision = "0173"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "procurement_chase_draft",
        sa.Column("chase_no", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "procurement_chase_draft",
        sa.Column("request_no", sa.String(length=32), nullable=True),
    )
    op.create_index(
        "ix_chase_draft_no",
        "procurement_chase_draft",
        ["chase_no"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_chase_draft_no", table_name="procurement_chase_draft")
    op.drop_column("procurement_chase_draft", "request_no")
    op.drop_column("procurement_chase_draft", "chase_no")
