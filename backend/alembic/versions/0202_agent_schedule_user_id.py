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
- **存量回填**：按 ``agent_definition.owner`` 解析启用用户后填入其 id。

⚠️ **回填前提的更正（2026-12-10 终审 I1，重要）**：``agent_definition.owner``
实际存的是**组织/部门 code**（创建时取 ``actor.departments[0]``，见
``agent_registry_service``），**不是** username。因此本迁移的回填 SQL
（``JOIN users u ON u.username = a.owner``）在生产**匹配不到行** —— 这是
诚实的现状记录而非缺陷修复：org→user 的映射没有单一事实源（一个部门多人），
无法在迁移里"修好"。实际后果：**存量调度的 ``user_id`` 全部为 NULL ⇒ 部署后
这些定时任务会被跳过**（fail-closed：写 error 运行日志 + 告警，不放行）。
**运维补救**（见 changes 记录 deploy-prod.md）：部署后运行

    SELECT id, agent_id FROM agent_schedule WHERE user_id IS NULL;

对每个需要继续跑的调度，手动指定执行身份：

    UPDATE agent_schedule SET user_id = <users.id> WHERE id = <调度id>;

（或经前端编辑调度重新保存 —— 新建/重存默认落创建者。）新调度无此问题：
``createSchedule`` 默认落创建者（``actor.dbUserId``）。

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
    # 存量回填：按 owner 解析启用用户 ⇒ 填该用户 id。
    # ⚠️ 终审 I1：owner 实为**组织 code**（非 username）⇒ 生产中此 SQL 匹配不到行；
    # 存量调度 user_id 全为 NULL ⇒ 部署后按「跳过」处理，运维须手动补 user_id
    # （见 docstring 的补救步骤）。SQL 保留：本地/测试环境 owner 恰为 username 时仍有效。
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
