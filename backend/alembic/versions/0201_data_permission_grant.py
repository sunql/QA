"""0201：数据权限授予表 + 数据源表级 ACL 开关（P1）。

- 新表 ``data_permission_grant``：主体 → 数据源 → 表，多态主体（无物理 FK 到
  USER/ROLE/ORGANIZATION，与 ``permission_grant`` 同惯例），``datasource_id``
  FK→``data_source.id`` ON DELETE CASCADE；
- ``table_name IS NULL`` = 全表授权。PG 的普通 UNIQUE 把 NULL 当互不相等 ⇒
  另建**部分唯一索引** ``uq_data_permission_scope_null`` 补齐全表授权幂等，
  否则 ``(subject, ds, NULL)`` 可重复插入 N 行；
- ``data_source.table_acl_enabled``：非空、默认 false ⇒ 上线零行为变化（灰度开关）。

纯新增表 + 加列，无数据回填 ⇒ downgrade = 删表 + 删列。

Revision ID: 0201；down_revision: "0200"（`alembic heads` 实测 = 0200）。

Create Date: 2026-12-09
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0201"
down_revision = "0200"
branch_labels = None
depends_on = None

_TABLE = "data_permission_grant"
_SUBJECT_TYPE_CHECK = "subject_type IN ('USER', 'ROLE', 'ORGANIZATION')"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("subject_type", sa.String(length=16), nullable=False),
        sa.Column("subject_id", sa.BigInteger(), nullable=False),
        sa.Column("datasource_id", sa.BigInteger(), nullable=False),
        sa.Column("table_name", sa.String(length=128), nullable=True),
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
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["datasource_id"],
            ["data_source.id"],
            name="fk_data_permission_grant_datasource",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "subject_type", "subject_id", "datasource_id", "table_name",
            name="uq_data_permission_scope",
        ),
        sa.CheckConstraint(
            _SUBJECT_TYPE_CHECK,
            name="ck_data_permission_subject_type",
        ),
    )
    # 普通 UNIQUE 对 NULL 不互斥 ⇒ 全表授权必须由部分唯一索引兜住。
    op.create_index(
        "uq_data_permission_scope_null",
        _TABLE,
        ["subject_type", "subject_id", "datasource_id"],
        unique=True,
        postgresql_where=sa.text("table_name IS NULL"),
    )
    op.create_index("ix_data_permission_ds", _TABLE, ["datasource_id"])

    op.add_column(
        "data_source",
        sa.Column(
            "table_acl_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("data_source", "table_acl_enabled")
    op.drop_index("ix_data_permission_ds", table_name=_TABLE)
    op.drop_index("uq_data_permission_scope_null", table_name=_TABLE)
    op.drop_table(_TABLE)
