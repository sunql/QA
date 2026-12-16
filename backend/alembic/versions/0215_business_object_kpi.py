"""0215：业务对象 ↔ **业务指标（KPI 目录）** 关联表（ONT-02 业务能力区）。

背景
----
工作台「业务能力」区要把**已有指标**关联到业务对象。口径统一到 **KPI 目录**
（``kpi_catalog``）—— 它才是业务指标的权威源（业务定义 / 分子分母 / 粒度 / 数据来源…），
``ontology_metric`` 只是本体侧的镜像。

设计
----
- 新表 ``business_object_kpi``：``(bo_code, kpi_id)`` 复合主键 + UNIQUE；
- 双 FK CASCADE：业务对象或业务指标删除时联动清理；
- **纯关联表**：不改动 KPI 目录口径，也不影响本体指标；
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

_TABLE = "business_object_kpi"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("bo_code", sa.String(length=20), nullable=False),
        sa.Column("kpi_id", sa.BigInteger(), nullable=False),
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
        sa.PrimaryKeyConstraint("bo_code", "kpi_id"),
        sa.ForeignKeyConstraint(
            ["bo_code"],
            ["business_object.code"],
            name="fk_business_object_kpi_bo",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["kpi_id"],
            ["kpi_catalog.id"],
            name="fk_business_object_kpi_kpi",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("bo_code", "kpi_id", name="uq_business_object_kpi"),
    )
    op.create_index("ix_business_object_kpi_kpi", _TABLE, ["kpi_id"])


def downgrade() -> None:
    op.drop_index("ix_business_object_kpi_kpi", table_name=_TABLE)
    op.drop_table(_TABLE)
