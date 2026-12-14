"""0213：业务对象 header_class_id 放开可空（ONT-01 T02 样本：质量异常无主类）。

背景：0133 把 ``business_object.header_class_id`` 收紧为 NOT NULL + 唯一索引。
ONT-01 任务书统一约定「headerClassId 可空」，并要求样本里「质量异常（NCR）
无主类」、目录把未绑类对象展示为待完善（A02/C03）。

本迁移只放开 NOT NULL；既有唯一索引 ``uq_business_object_header_class``
保留（PG 的 UNIQUE 把 NULL 视为互不相等 ⇒ 多个 NULL 行不冲突）。

纯结构变更、零数据写入、可逆（downgrade 先把 NULL 行清掉再收紧，与 0133
upgrade 同口径）。

Revision ID: 0213；down_revision: "0212"。

Create Date: 2026-12-15
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0213"
down_revision = "0212"
branch_labels = None
depends_on = None

_TABLE = "business_object"


def upgrade() -> None:
    op.alter_column(
        _TABLE, "header_class_id", existing_type=sa.BigInteger(), nullable=True
    )


def downgrade() -> None:
    # 收紧回 NOT NULL 前须清掉无主类行（0133 upgrade 同款处置）
    op.execute("DELETE FROM business_object WHERE header_class_id IS NULL")
    op.alter_column(
        _TABLE, "header_class_id", existing_type=sa.BigInteger(), nullable=False
    )
