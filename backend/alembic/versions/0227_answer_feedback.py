"""0227：回答反馈表（CHAT-01 · V1.5.1 A 线）。

背景
----
CHAT-01 的建设顺序第 ⑤ 条要求「反馈入口关联 ``executionId`` 交 OPS-01」。
反馈必须挂在**某一次执行**上（否则无法回溯「哪一次问答被判为不对」），而此前
仓库里没有任何承接这条数据的表 ⇒ 本迁移只加一张**只增不改**的表。

``answer_feedback``
-------------------
一行 = 一次执行上的一条用户反馈。

- ``execution_id`` 非空：反馈必须归属一次执行；
- ``rating`` CHECK（``'up' / 'down'``）：评分口径白名单，避免三套口径并存；
- ``reason_code`` CHECK（可空）：结构化原因码，供 OPS-01 分流；
- ``comment`` 是**用户输入**（前端提示不要粘贴敏感内容）⇒ 不落业务原文；
- ``actor`` 由服务端从 ``CurrentUser`` 派生，不接受客户端自报。

⚠️ **存量行零改写**：本迁移只建表，不 UPDATE / DELETE 任何既有行。

⚠️ **迁移号编排**：``0226``（V1.5 INT-02 草稿隔离层）是当前唯一 head ⇒ 本迁移
``down_revision = "0226"`` ⇒ 链为 ``0227 → 0226 → 0225 → …``（单 head）。

downgrade
---------
删表。⚠️ **不静默删数据**：表内已有反馈行时 downgrade 会一并删除 ⇒ **回退前须
先导出反馈**（本迁移不提供自动导出；导出责任在回退执行人）。

Revision ID: 0227；down_revision: "0226"

Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0227"
down_revision = "0226"
branch_labels = None
depends_on = None

_TABLE = "answer_feedback"
_INDEX = "ix_answer_feedback_execution"
_RATING_CHECK = "ck_answer_feedback_rating"
_REASON_CHECK = "ck_answer_feedback_reason_code"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("execution_id", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=True),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.Column("rating", sa.String(length=8), nullable=False),
        sa.Column("reason_code", sa.String(length=32), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("actor", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_answer_feedback"),
        sa.CheckConstraint(
            "rating IN ('up','down')", name=_RATING_CHECK
        ),
        sa.CheckConstraint(
            "reason_code IS NULL OR reason_code IN "
            "('WRONG_METRIC','MISSING_EVIDENCE','SCOPE_MISMATCH',"
            "'STALE_RESULT','OTHER')",
            name=_REASON_CHECK,
        ),
    )
    op.create_index(
        _INDEX,
        _TABLE,
        ["execution_id", "actor", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    # ⚠️ **不静默删数据**：反馈行会随表删除 ⇒ 回退前须先导出反馈。
    op.drop_index(_INDEX, table_name=_TABLE)
    op.drop_table(_TABLE)
