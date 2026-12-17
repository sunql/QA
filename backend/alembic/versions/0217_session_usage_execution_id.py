"""0217：计量流水挂执行号（P1-07 · D04.04 用量对账）。

背景：D04.04 要求「**按 executionId 对照实际请求及 TokenUsageService**」。
此前 ``session_token_usage`` 只有 ``session_id``，**没有执行号** ⇒ 一轮对话
（一次执行）产生的多条计量行（plan / sql / chart / answer / 降级 / 失败留痕）
无法归并到「哪一次执行」，对账只能靠时间窗猜。

本迁移加一列（纯结构、零数据语义变更、可逆）：

- ``session_token_usage.execution_id``（UUID，可空）—— 与
  ``session_message.execution_id`` / ``evidence.execution_id`` **同族同型**
  （迁移 0210 建的 UUID 连接键）。可空 ⇒ 存量行保持 NULL（"该次调用发生在
  执行号建立之前或不在执行上下文中"），不做回填（回填需要重放历史，无法
  可靠还原）。

为什么可空是对的：计量行在**计划阶段**就可能先于执行号落库（执行号在
「本轮真正要跑查询的那一处」建立，见 ``execution_recorder.beginExecution``
的说明）⇒ 那些行本来就**没有**执行号可挂。写 NULL 比编一个号更诚实。

回退（downgrade）：drop 列 + drop 索引。**数据可逆性**——``execution_id``
是**只增的观测字段**，删列即丢弃观测值（不影响任何业务判定：读取侧把 NULL
视为"未归属执行"）。

⚠️ 迁移编号协调：本包基于 ``0216``（head）。同批次其它线若也占 ``0217``，
按批次合并顺序顺延即可（结构与编号无关）。

Revision ID: 0217；down_revision: "0216"。

Create Date: 2026-12-17
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0217"
down_revision = "0216"
branch_labels = None
depends_on = None

_SESSION_TOKEN_USAGE = "session_token_usage"
_INDEX_NAME = "idx_session_usage_execution"


def upgrade() -> None:
    op.add_column(
        _SESSION_TOKEN_USAGE,
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.create_index(
        _INDEX_NAME,
        _SESSION_TOKEN_USAGE,
        ["execution_id"],
    )


def downgrade() -> None:
    op.drop_index(_INDEX_NAME, table_name=_SESSION_TOKEN_USAGE)
    op.drop_column(_SESSION_TOKEN_USAGE, "execution_id")
