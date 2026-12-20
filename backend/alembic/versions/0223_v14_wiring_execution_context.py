"""0223：V1.4 接线消费线 —— ONT-05 执行上下文投影（P1-06 / A02）。

⚠️ **迁移号编排**：``0222`` 归 **P1-08**（PR #270 的
``0222_ai_applications.py``，先合入 main）。本包让号到 ``0223``，
``down_revision = "0222"`` ⇒ 合并后链为 **0223 → 0222 → 0221（单 head）**。

⚠️ **本地基线上没有 0222**（#270 未合入 main）⇒ 此刻 ``alembic upgrade head``
会因「找不到 0222」而失败 —— 这是**编排顺序**问题，不是本包缺陷；
复跑条件：#270 合入 main 后 rebase 本分支再跑全套（见归档 verification.md）。

在 ONT-05 的**既有隔离沙箱表**上补两列（**不新建表、不改权威表**）：

- ``ont05_intent.step_id`` / ``ont05_intent.attempt``
- ``ont05_run.step_id`` / ``ont05_run.attempt``

语义：把 P1-06 契约 §2.1 的执行上下文（``executionId`` / ``stepId`` /
``attempt``）**落到账本上**，使 ONT-05 的意图与运行能与 Agent 编排 / Chat
多步的运行记录对齐（``execution_id`` 列接线前已存在，本次只补步骤号与尝试号）。

⚠️ 列值全部**服务端派生**（A02 ``ExecutionContext``），**不接受客户端入参**；
``step_id`` 可空（无执行上下文的独立调用），``attempt`` 恒为整数（默认 0）。

零数据写入、可逆（downgrade 只删列）。Revision ID: 0223；down_revision: "0222"。

Create Date: 2026-12-20
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0223"
down_revision = "0222"
branch_labels = None
depends_on = None

_TABLES = ("ont05_intent", "ont05_run")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(
            table,
            sa.Column("step_id", sa.String(length=64), nullable=True),
        )
        op.add_column(
            table,
            sa.Column(
                "attempt",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
        )


def downgrade() -> None:
    for table in _TABLES:
        op.drop_column(table, "attempt")
        op.drop_column(table, "step_id")
