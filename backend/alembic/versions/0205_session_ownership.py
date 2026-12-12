"""0205：会话归属登记表 + 归属回填批次台账（P0-08 历史会话隔离）。

背景（P0-08）：会话归属此前以 ``session_message.user_id`` 为唯一事实源，且
「有记录但无归属」的历史行按 fail-open 放行。本迁移引入**显式归属登记表**
``session_ownership``：

- 新会话由合法创建路径（chat / doc_qa / wiki_qa 写入口）以
  ``INSERT .. ON CONFLICT (session_id) DO NOTHING`` **原子认领**，并发只产生
  一个归属；
- 存量历史行经回填批次台账（``session_ownership_backfill_batch`` /
  ``session_ownership_backfill_item``）逐会话登记，支持按批次回退；
- ``is_public`` 标记公共示例副本（独立 sessionId + 脱敏内容），不共享原件。

三张表均为纯新增；``audit_log.action`` CHECK 仅**放宽**（新增
``SESSION_ACCESS``，用于记录管理员跨用户访问），不改变既有取值。

Revision ID: 0205；down_revision: "0204"（`alembic heads` 实测 = 0204）。
Create Date: 2026-12-12
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0205"
down_revision = "0204"
branch_labels = None
depends_on = None

_OWNERSHIP = "session_ownership"
_BATCH = "session_ownership_backfill_batch"
_ITEM = "session_ownership_backfill_item"

_AUDIT_ACTIONS_NEW = (
    "action IN ('CREATE','UPDATE','DELETE','RESTORE','REUSE',"
    "'auth.login','auth.login_failed','auth.logout',"
    "'auth.password_changed','user.password_reset',"
    "'APPROVE','REJECT','COMPENSATE','WORKFLOW_SUBMIT',"
    "'WORKFLOW_APPROVAL_REQUESTED','WORKFLOW_TIMEOUT',"
    "'WORKFLOW_CANCEL','SESSION_ACCESS')"
)
_AUDIT_ACTIONS_OLD = (
    "action IN ('CREATE','UPDATE','DELETE','RESTORE','REUSE',"
    "'auth.login','auth.login_failed','auth.logout',"
    "'auth.password_changed','user.password_reset',"
    "'APPROVE','REJECT','COMPENSATE','WORKFLOW_SUBMIT',"
    "'WORKFLOW_APPROVAL_REQUESTED','WORKFLOW_TIMEOUT',"
    "'WORKFLOW_CANCEL')"
)


def upgrade() -> None:
    op.create_table(
        _OWNERSHIP,
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column(
            "source", sa.String(length=16), nullable=False, server_default="claim"
        ),
        sa.Column(
            "is_public", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "change_version", sa.BigInteger(), nullable=False, server_default="1"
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
        sa.PrimaryKeyConstraint("session_id"),
        sa.CheckConstraint(
            "source IN ('claim','backfill','public')",
            name="ck_session_ownership_source",
        ),
    )
    op.create_index("ix_session_ownership_user", _OWNERSHIP, ["user_id"])

    op.create_table(
        _BATCH,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("batch_id", sa.String(length=36), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("operator", sa.String(length=100), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "counts",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("batch_id", name="uq_session_ownership_backfill_batch"),
        sa.CheckConstraint(
            "mode IN ('dry_run','apply','rollback')",
            name="ck_session_ownership_backfill_mode",
        ),
    )

    op.create_table(
        _ITEM,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("batch_id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("classification", sa.String(length=16), nullable=False),
        sa.Column("previous_user_id", sa.String(length=64), nullable=True),
        sa.Column("assigned_user_id", sa.String(length=64), nullable=True),
        sa.Column("audit_reference", sa.String(length=128), nullable=True),
        sa.Column("change_version_before", sa.BigInteger(), nullable=True),
        sa.Column("change_version_after", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "batch_id", "session_id",
            name="uq_session_ownership_backfill_item_batch_session",
        ),
        sa.CheckConstraint(
            "classification IN ('personal','organization','public','unknown','conflict')",
            name="ck_session_ownership_backfill_classification",
        ),
    )
    op.create_index(
        "ix_session_ownership_backfill_item_batch", _ITEM, ["batch_id"]
    )
    op.create_index(
        "ix_session_ownership_backfill_item_session", _ITEM, ["session_id"]
    )

    op.drop_constraint("ck_audit_log_action", "audit_log", type_="check")
    op.create_check_constraint(
        "ck_audit_log_action", "audit_log", _AUDIT_ACTIONS_NEW
    )


def downgrade() -> None:
    op.drop_constraint("ck_audit_log_action", "audit_log", type_="check")
    op.create_check_constraint(
        "ck_audit_log_action", "audit_log", _AUDIT_ACTIONS_OLD
    )
    op.drop_table(_ITEM)
    op.drop_table(_BATCH)
    op.drop_table(_OWNERSHIP)
