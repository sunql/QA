"""0210：执行号与续问指纹（P1-03.T03 统一证据链 · 存储设计）。

背景：P1-03.T02 复现旧链路时确认了三处「引用在执行与交付之间断链」的缺口：

1. **证据 ↔ 回答**：``evidence`` 行在**执行时**落库（``business_db_pool`` 的
   成功后钩子），assistant 消息行在**轮次末**落库 ⇒ 执行那一刻拿不到
   ``message_id`` ⇒ 只能用**执行号**做连接键（这正是 T01 契约夹具里
   ``executionId`` 预留的位置，多步复用 ``multi_step_run.id``）。
2. **续问路径判不了收窄**：``session_query_state`` 上没有执行时指纹 ⇒
   ``stateForPrompt`` 的 ``last_sql`` 兜底分支与 ``recent_rounds`` 分支
   构造 ``MessageVisibilityInput`` 时拿不到指纹 ⇒ 收窄判定被跳过。
3. **重复投递幂等**无落点：同一执行重复落库需要唯一键拦。

设计（``Harness/changes/2026-12-14-p103-t03-storage-design/summary.md``）：

- **一律扩展现有表，不建关联表**（同一事实只存一处 ⇒ 不漂移）。
- 新增 **4 个可空列**：
  - ``session_message.execution_id``（UUID）：该回答对应的执行号；
  - ``evidence.execution_id``（UUID）：证据 ↔ 执行 ↔ 回答的连接键；
  - ``session_query_state.policy_fingerprint``：最后一轮的执行时指纹；
  - ``session_query_state.last_execution_id``：最后一轮的执行号。
- 索引 / 唯一键：
  - UNIQUE ``(session_id, execution_id)`` on ``session_message``
    （**PG 把 NULL 视为互不相等** ⇒ 存量行不受约束影响 ⇒ 加键不会炸存量）；
  - INDEX ``(execution_id)`` on ``evidence``；
  - INDEX ``(last_execution_id)`` on ``session_query_state``。

**纯加列 + 建索引，无回填**：回填「按当前策略算出的指纹」= 把当前规则伪装成
当时的指纹（P1-03 判据 A 明令禁止）⇒ 存量行永远是 unknown（不可证），
只能**标记**而非补写。

**可逆**：downgrade = 删索引与列。

Revision ID: 0210；down_revision: "0209"。

Create Date: 2026-12-14
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0210"
down_revision = "0209"
branch_labels = None
depends_on = None

_MESSAGE_TABLE = "session_message"
_EVIDENCE_TABLE = "evidence"
_QUERY_STATE_TABLE = "session_query_state"


def upgrade() -> None:
    # ── ① 执行号：消息行 ↔ 证据行 ────────────────────────────────
    op.add_column(
        _MESSAGE_TABLE,
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True).with_variant(sa.String(36), "sqlite"),
            nullable=True,
        ),
    )
    op.add_column(
        _EVIDENCE_TABLE,
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True).with_variant(sa.String(36), "sqlite"),
            nullable=True,
        ),
    )
    # 同一执行只落一条 assistant 行 ⇒ 重复投递幂等。
    # ⚠️ PG 的 UNIQUE 把 NULL 视为互不相等 ⇒ 存量行（NULL）不受约束影响。
    op.create_unique_constraint(
        "uq_session_message_session_execution",
        _MESSAGE_TABLE,
        ["session_id", "execution_id"],
    )
    op.create_index(
        "ix_evidence_execution_id",
        _EVIDENCE_TABLE,
        ["execution_id"],
    )

    # ── ② 续问路径：最后一轮的执行时指纹与执行号 ──────────────────
    op.add_column(
        _QUERY_STATE_TABLE,
        sa.Column("policy_fingerprint", sa.String(length=64), nullable=True),
    )
    op.add_column(
        _QUERY_STATE_TABLE,
        sa.Column(
            "last_execution_id",
            postgresql.UUID(as_uuid=True).with_variant(sa.String(36), "sqlite"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_session_query_state_last_execution_id",
        _QUERY_STATE_TABLE,
        ["last_execution_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_session_query_state_last_execution_id",
        table_name=_QUERY_STATE_TABLE,
    )
    op.drop_column(_QUERY_STATE_TABLE, "last_execution_id")
    op.drop_column(_QUERY_STATE_TABLE, "policy_fingerprint")

    op.drop_index("ix_evidence_execution_id", table_name=_EVIDENCE_TABLE)
    op.drop_constraint(
        "uq_session_message_session_execution",
        _MESSAGE_TABLE,
        type_="unique",
    )
    op.drop_column(_EVIDENCE_TABLE, "execution_id")
    op.drop_column(_MESSAGE_TABLE, "execution_id")
