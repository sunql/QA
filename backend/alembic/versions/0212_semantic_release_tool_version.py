"""0212：本体发布号 + 工具调用版本（P1-03.T04 第四批）。

任务书（P1-03 T04）：*本体和工具记录发布号或调用版本，不记录明文密钥或原始敏感结果。*

背景：
- **本体发布号**（语义发布 id）：``session_query_state.semantic_release_id`` 已有，
  但那是**会话级钉住**（「下一轮要钉住的版本」，每轮覆写）——不是**逐条回答**的
  快照。契约夹具 ``dependency-v1.json`` 已预留 ``semanticReleaseId`` 字段
  （T01）⇒ 在 ``session_message`` 上加可空列，与 ``policy_fingerprint`` /
  ``execution_id`` 同属一条回答的依赖快照。
- **工具调用版本**：工具调用的执行记录是 ``agent_orchestration_step``
  （``kind=TOOL``，已有 ``tool_name`` / ``input_json`` / ``output_json``），
  没有版本列。``AgentToolConfig.version``（乐观锁计数，每次 UPDATE +1）是现成的
  版本 ⇒ 在 TOOL 步骤创建时快照进 ``tool_version``。

纯加列、可空、**零回填**（存量行 / 没走快照 / 降级直读 ⇒ NULL = 未知，不猜）。

Revision ID: 0212；down_revision: "0211"。

Create Date: 2026-12-14
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0212"
down_revision = "0211"
branch_labels = None
depends_on = None

_MESSAGE_TABLE = "session_message"
_STEP_TABLE = "agent_orchestration_step"


def upgrade() -> None:
    # 本体发布号（语义发布 id）：该回答的 schema / 本体文本实际用到的发布。
    op.add_column(
        _MESSAGE_TABLE,
        sa.Column("semantic_release_id", sa.BigInteger(), nullable=True),
    )
    # 工具调用版本：TOOL 步骤创建时的 AgentToolConfig.version 快照。
    op.add_column(
        _STEP_TABLE,
        sa.Column("tool_version", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column(_STEP_TABLE, "tool_version")
    op.drop_column(_MESSAGE_TABLE, "semantic_release_id")
