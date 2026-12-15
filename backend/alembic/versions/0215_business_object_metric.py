"""0215：业务对象 ↔ 指标 关联表（ONT-02 业务能力区显式挂载指标）。

背景
----
工作台「业务能力」区此前**只能看**指标：指标来自 ``ontology_metric``，
与业务对象的关联是**推导**出来的（``target_class_id`` 或 ``ontology_metric_source``
落在对象作用域内）。用户诉求是「**把已有指标关联到这个业务对象**」⇒ 需要
一层**显式挂载**。

设计
----
- 新表 ``business_object_metric``：``(bo_code, metric_id)`` 复合主键 + UNIQUE；
- 双 FK CASCADE：业务对象或指标删除时联动清理；
- **纯关联表**：不改动指标本体口径（``ontology_metric`` / ``ontology_metric_source``
  完全不动），也不影响「推导」口径 —— 工作台展示的指标 = 推导 ∪ 显式挂载；
- 零数据写入（升级后为空表）；可逆（downgrade 直接 drop 表）。

Revision ID: 0215；down_revision: "0214"。

Create Date: 2026-12-16
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0215"
down_revision = "0214"
branch_labels = None
depends_on = None

_TABLE = "business_object_metric"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column(
            "bo_code",
            sa.String(length=20),
            nullable=False,
        ),
        sa.Column("metric_id", sa.BigInteger(), nullable=False),
        sa.Column("created_by", sa.String(length=50), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("bo_code", "metric_id"),
        sa.ForeignKeyConstraint(
            ["bo_code"],
            ["business_object.code"],
            name="fk_business_object_metric_bo",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["metric_id"],
            ["ontology_metric.id"],
            name="fk_business_object_metric_metric",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("bo_code", "metric_id", name="uq_business_object_metric"),
    )
    op.create_index(
        "ix_business_object_metric_metric",
        _TABLE,
        ["metric_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_business_object_metric_metric", table_name=_TABLE)
    op.drop_table(_TABLE)
