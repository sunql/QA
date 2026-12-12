"""0206：结构化资产授权表 + 待认领台账（P0-01 统一数据权限）。

背景（P0-01 §T04）：表级 ACL 的授权身份是**裸大写表名**（``data_permission_grant.
table_name``）⇒ 同一数据源内 ``PURCHASE.ORDER_DETAIL`` 与 ``FINANCE.ORDER_DETAIL``
归一后都是 ``ORDER_DETAIL`` ⇒ 「只授权 PURCHASE 的 ORDER_DETAIL」会**连带放行
FINANCE 的同名表**（越权）。同时旧口径把 owner/schema 抹掉 ⇒ 无法表达
「同一数据源内不同 owner 的同名表」。

本迁移**纯新增**两张表，不动 ``data_permission_grant``：

1. ``data_permission_asset_grant`` —— 结构化授权（主体 × 数据源 × **资产键**）。
   资产键 = ``v1:对象类型:库:owner:对象名``（规范串，见
   ``app/services/data_asset_key.canonicalAssetKey``）。``asset_key IS NULL``
   ⇒ 该主体对该数据源**全表**授权（与旧表 ``table_name IS NULL`` 同语义）。

   唯一性用**部分唯一索引**（对齐旧表的两个约束）：
   - ``uq_data_permission_asset_scope_null``：(主体, 数据源) WHERE asset_key IS NULL
     —— 同一作用域只能有一行全表授权（PG 普通 UNIQUE 把 NULL 视为互不相等，
     故必须部分索引）；
   - ``uq_data_permission_asset_scope``：(主体, 数据源, asset_key) WHERE
     asset_key IS NOT NULL —— 同一资产不重复授权。

2. ``data_permission_asset_claim`` —— **待认领台账**。旧裸名授权行迁移时：
   **唯一匹配** ⇒ 写入 ``data_permission_asset_grant``；**零匹配或多匹配**
   ⇒ 写入本表（``reason`` = ``zero_match`` / ``multi_match``，``candidates``
   记录候选 owner），**不写入授权表** ⇒ 该授权在新口径下**不放行**（歧义不
   扩权、未映射受限对象拒绝）。责任人认领后再显式授权。

3. 行级谓词 / 列级策略随授权行落库（``row_predicate`` / ``allowed_columns`` /
   ``masked_columns``）—— 授权即策略，避免「表能读但行不可见」的分叉口径。

⚠️ **迁移不含数据回填**：回填需要读 ``schema_cache``（运行时数据）并逐条消歧，
属**可演练、可回退**的脚本操作（``scripts/p0_01_backfill_asset_grants.py``，
默认 dry-run）。迁移本身只建结构 ⇒ **纯新增、可逆**（downgrade 删表）。

Revision ID: 0206；down_revision: "0205"（`alembic heads` 实测 = 0205）。

Create Date: 2026-12-12
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0206"
down_revision = "0205"
branch_labels = None
depends_on = None

_ASSET_GRANT = "data_permission_asset_grant"
_ASSET_CLAIM = "data_permission_asset_claim"


def upgrade() -> None:
    # 判权口径开关（按源灰度）：legacy（默认，存量行为逐字不变）/ asset（结构化）。
    # 用 IF NOT EXISTS ⇒ 幂等（重跑不报错，与 0042 的做法一致）。
    op.execute(
        "ALTER TABLE data_source "
        "ADD COLUMN IF NOT EXISTS table_acl_asset_mode VARCHAR(16) "
        "NOT NULL DEFAULT 'legacy'"
    )
    op.create_table(
        _ASSET_GRANT,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("subject_type", sa.String(length=16), nullable=False),
        sa.Column("subject_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "datasource_id",
            sa.BigInteger(),
            sa.ForeignKey("data_source.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # 规范资产键 v1:类型:库:owner:对象名；NULL ⇒ 全表授权。
        sa.Column("asset_key", sa.String(length=320), nullable=True),
        # 冗余的结构化分片（便于按 owner/对象名直接查询与审计；权威值是 asset_key）。
        sa.Column("object_type", sa.String(length=16), nullable=False, server_default="UNKNOWN"),
        sa.Column("owner_name", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("object_name", sa.String(length=128), nullable=False, server_default=""),
        # 行级谓词：{"column": "...", "operator": "EQ"|"IN"|"NE", "values": [...],
        #             "source": "SELF"|"LITERAL"}（source=SELF 时值取当前主体的
        #             用户名/员工号）。只允许列名 + 绑定值，不允许自由 SQL 片段。
        sa.Column(
            "row_predicate",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        # 列级策略：允许输出的列名列表（NULL ⇒ 不限制）；脱敏列规则列表。
        sa.Column(
            "allowed_columns",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "masked_columns",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "subject_type IN ('USER', 'ROLE', 'ORGANIZATION')",
            name="ck_data_permission_asset_subject_type",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_data_permission_asset_grant"),
    )
    op.create_index(
        "ix_data_permission_asset_ds",
        _ASSET_GRANT,
        ["datasource_id"],
    )
    op.create_index(
        "uq_data_permission_asset_scope",
        _ASSET_GRANT,
        ["subject_type", "subject_id", "datasource_id", "asset_key"],
        unique=True,
        postgresql_where=sa.text("asset_key IS NOT NULL"),
    )
    op.create_index(
        "uq_data_permission_asset_scope_null",
        _ASSET_GRANT,
        ["subject_type", "subject_id", "datasource_id"],
        unique=True,
        postgresql_where=sa.text("asset_key IS NULL"),
    )

    op.create_table(
        _ASSET_CLAIM,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("subject_type", sa.String(length=16), nullable=False),
        sa.Column("subject_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "datasource_id",
            sa.BigInteger(),
            sa.ForeignKey("data_source.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # 迁移前的旧裸名（待认领对象）。
        sa.Column("legacy_name", sa.String(length=128), nullable=False),
        sa.Column(
            "reason",
            sa.String(length=32),
            nullable=False,
            server_default="unknown",
        ),
        # 候选 owner 列表（多匹配时记录，供责任人挑选）。
        sa.Column(
            "candidates",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "subject_type IN ('USER', 'ROLE', 'ORGANIZATION')",
            name="ck_data_permission_asset_claim_subject_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'claimed', 'dropped')",
            name="ck_data_permission_asset_claim_status",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_data_permission_asset_claim"),
    )
    op.create_index(
        "ix_data_permission_asset_claim_scope",
        _ASSET_CLAIM,
        ["datasource_id", "subject_type", "subject_id"],
    )
    op.create_index(
        "uq_data_permission_asset_claim",
        _ASSET_CLAIM,
        ["subject_type", "subject_id", "datasource_id", "legacy_name"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_data_permission_asset_claim", table_name=_ASSET_CLAIM)
    op.drop_index("ix_data_permission_asset_claim_scope", table_name=_ASSET_CLAIM)
    op.drop_table(_ASSET_CLAIM)

    op.drop_index("uq_data_permission_asset_scope_null", table_name=_ASSET_GRANT)
    op.drop_index("uq_data_permission_asset_scope", table_name=_ASSET_GRANT)
    op.drop_index("ix_data_permission_asset_ds", table_name=_ASSET_GRANT)
    op.drop_table(_ASSET_GRANT)

    op.execute(
        "ALTER TABLE data_source DROP COLUMN IF EXISTS table_acl_asset_mode"
    )
