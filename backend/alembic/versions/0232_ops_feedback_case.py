"""0232：反馈闭环案件与事件表（OPS-01 · V1.5.1 D 线）。

背景
----
CHAT-01 落了 ``answer_feedback``（用户对一次执行的评价），但**没有**承接
「归因 → 争议裁定 → 题目审批 → 版本对比 → 修复重放 → 关闭」的状态 ⇒ 本迁移
加两张表：

- ``ops_feedback_case``：一条题目样本的当前闭环状态；
- ``ops_feedback_event``：只增不改的事件流水（保留审批与重跑历史）。

关键约束
--------
- ``(sample_key, execution_id)`` 唯一 ⇒ **重复导入同一反馈不重复建案**；
- ``sample_key`` = 题目键，**修复重放沿用同一个键** ⇒ 正式评分分母按
  ``DISTINCT sample_key`` 计 ⇒ **重放不重复入题**。

⚠️ **存量行零改写**：本迁移只建表，不 UPDATE / DELETE 任何既有行。

⚠️ **迁移号编排**：本分支当前 head 为 ``0229``（V1.5.1 D 线 OPS-02），
ONT-08（0230）与 GOV-01（0231）尚未合入主线 ⇒ 本迁移取号 **0232**（避免与
它们撞号），``down_revision = "0231"``。
⚠️ **2026-12-23 已按主控要求把 ``down_revision`` 改为 "0231"**（ONT-08 0230 与
GOV-01 0231 已入主线）⇒ 链 ``0232 → 0231 → 0230 → 0229 → …`` 单 head。

downgrade
---------
删两张表。⚠️ **不静默删数据**：闭环状态与审批历史会一并删除 ⇒ 回退前须先导出。
Revision ID: 0232；down_revision: "0231"

Create Date: 2026-12-24
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0232"
down_revision = "0231"
branch_labels = None
depends_on = None

_CASE_TABLE = "ops_feedback_case"
_EVENT_TABLE = "ops_feedback_event"

_STATE_CHECK = (
    "state IN ('OPEN','ATTRIBUTED','ARBITRATED','APPROVED','REJECTED',"
    "'CLOSED')"
)
_ATTRIBUTION_CHECK = (
    "attribution IS NULL OR attribution IN "
    "('RETRIEVAL','SQL_MAPPING','PERMISSION','STALE_VERSION',"
    "'DATA_QUALITY','MODEL_ANSWER','OTHER')"
)
_ARBITRATION_CHECK = (
    "arbitration IS NULL OR arbitration IN "
    "('UPHELD','PARTIAL','DISMISSED','DEFERRED')"
)
_EVENT_CHECK = (
    "event_type IN ('INGESTED','ATTRIBUTED','ARBITRATED','APPROVED',"
    "'REJECTED','REPLAY_REGISTERED','CLOSED')"
)


def upgrade() -> None:
    op.create_table(
        _CASE_TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("sample_key", sa.String(length=64), nullable=False),
        sa.Column("execution_id", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=True),
        sa.Column("feedback_id", sa.BigInteger(), nullable=True),
        sa.Column("rating", sa.String(length=8), nullable=False),
        sa.Column("reason_code", sa.String(length=32), nullable=True),
        sa.Column("state", sa.String(length=24), nullable=False),
        sa.Column("attribution", sa.String(length=32), nullable=True),
        sa.Column("attribution_note", sa.Text(), nullable=True),
        sa.Column("arbitration", sa.String(length=32), nullable=True),
        sa.Column("arbitration_note", sa.Text(), nullable=True),
        sa.Column("owner_package", sa.String(length=64), nullable=True),
        sa.Column("first_failure_note", sa.Text(), nullable=True),
        sa.Column("replay_of_case_id", sa.BigInteger(), nullable=True),
        sa.Column("replay_execution_id", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actor", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ops_feedback_case"),
        sa.UniqueConstraint(
            "sample_key",
            "execution_id",
            name="uq_ops_feedback_case_sample_execution",
        ),
        sa.CheckConstraint(_STATE_CHECK, name="ck_ops_feedback_case_state"),
        sa.CheckConstraint(
            _ATTRIBUTION_CHECK, name="ck_ops_feedback_case_attribution"
        ),
        sa.CheckConstraint(
            _ARBITRATION_CHECK, name="ck_ops_feedback_case_arbitration"
        ),
    )
    op.create_index(
        "ix_ops_feedback_case_sample",
        _CASE_TABLE,
        ["sample_key", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_ops_feedback_case_state",
        _CASE_TABLE,
        ["state", "created_at"],
        unique=False,
    )

    op.create_table(
        _EVENT_TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("case_id", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("actor", sa.String(length=100), nullable=False),
        sa.Column(
            "payload",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ops_feedback_event"),
        sa.CheckConstraint(_EVENT_CHECK, name="ck_ops_feedback_event_type"),
    )
    op.create_index(
        "ix_ops_feedback_event_case",
        _EVENT_TABLE,
        ["case_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    # ⚠️ **不静默删数据**：闭环状态与审批历史会随表删除 ⇒ 回退前须先导出。
    op.drop_index("ix_ops_feedback_event_case", table_name=_EVENT_TABLE)
    op.drop_table(_EVENT_TABLE)
    op.drop_index("ix_ops_feedback_case_state", table_name=_CASE_TABLE)
    op.drop_index("ix_ops_feedback_case_sample", table_name=_CASE_TABLE)
    op.drop_table(_CASE_TABLE)
