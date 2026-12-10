"""0202：Agent 调度补执行身份（数据表权限的调度侧闭环）。

背景（数据表权限分支 复审 I2）：
``agent_schedule`` 表**没有 user_id 列** ⇒ 定时作业由 worker 以
``scope_kind="system"`` 执行 ⇒ ``assertTablesAllowed`` **立即返回**
⇒ L0（数据源可见性）与 L1（表级 ACL）**全部跳过**；而调度作业没有身份，
``agent_tools_procurement._resolveBusinessDatasource`` 会回退到**默认活跃业务源**
去查数据 ⇒ 定时任务对业务库的读完全不受表 ACL 约束（与编排 runner 的
「身份不可还原 ⇒ 暂停」是同一类洞）。

本迁移：
- ``agent_schedule.user_id``：BigInt，FK→``users.id`` ON DELETE SET NULL
  （用户被删 ⇒ 置 NULL ⇒ 该调度**不再**执行，见调度器侧「身份不可还原 ⇒ 跳过」）；
- **存量回填**：能按 ``agent_definition.owner``（username）解析到启用用户时，
  填入该用户 id；解析不到的保持 NULL ⇒ 首次执行会被跳过并留告警
  （宁可停跑也不在无授权身份下读业务数据）。

downgrade = 删列。

Revision ID: 0202；down_revision: "0201"。

Create Date: 2026-12-10
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0202"
down_revision = "0201"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agent_schedule",
        sa.Column("user_id", sa.BigInteger(), nullable=True),
    )
    op.create_foreign_key(
        "fk_agent_schedule_user",
        "agent_schedule",
        "users",
        ["user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    # 存量回填：owner（username）能解析到启用用户 ⇒ 填该用户 id。
    # 解析不到的保持 NULL ⇒ 该调度首次执行会被跳过并告警（不放行）。
    op.execute(
        """
        UPDATE agent_schedule s
        SET user_id = u.id
        FROM agent_definition a
        JOIN users u ON u.username = a.owner
        WHERE s.agent_id = a.id
          AND a.owner IS NOT NULL
          AND u.enabled
        """
    )


def downgrade() -> None:
    op.drop_constraint("fk_agent_schedule_user", "agent_schedule", type_="foreignkey")
    op.drop_column("agent_schedule", "user_id")
