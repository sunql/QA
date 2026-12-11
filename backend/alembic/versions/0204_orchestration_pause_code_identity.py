"""0204：编排 run 的 pause_code 约束补 IDENTITY_UNRESTORABLE。

**为什么需要**（2026-12-11 P0-06 T1 失败面普查发现，真实生产级 bug）：
数据表权限批次（0202）给 ``PauseCode`` 增加了 ``IDENTITY_UNRESTORABLE``
（编排 runner 的发起人身份不可还原 ⇒ 暂停 run 而不是回落 system 作用域），
**但没有同步进 ``agent_orchestration_run.pause_code`` 的 CHECK 约束** ⇒
runner 写暂停态时触发

    asyncpg.exceptions.CheckViolationError: new row for relation
    "agent_orchestration_run" violates check constraint
    "ck_agent_orchestration_run_pause_code"

⇒ runner 抛异常 ⇒ run 永远卡在 RUNNING ⇒ 租约过期后被新 worker 领起 ⇒
再崩 ⇒ **无限重试循环**（编排功能对「发起人已删/已停用」的 run 完全失效）。

**修法**：放宽 CHECK 约束，加入新码。0202 已上生产 ⇒ 只能新增迁移（不能改 0202）。
ORM 侧同步（``app/domain/agent_orchestration_models.py``）⇒ 保持模型与库一致。

downgrade = 恢复旧约束（⚠️ 若库中已有 IDENTITY_UNRESTORABLE 的行，回退会失败
——先清这些行）。

Revision ID: 0204；down_revision: "0203"。

Create Date: 2026-12-11
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0204"
down_revision = "0203"
branch_labels = None
depends_on = None

_CONSTRAINT = "ck_agent_orchestration_run_pause_code"
_TABLE = "agent_orchestration_run"

#: 含新码的完整取值域（与 ORM CheckConstraint 逐字一致）
_WITH_IDENTITY = (
    "pause_code IN ('NEEDS_INPUT','AMBIGUOUS','PERMISSION_DENIED',"
    "'BUDGET_EXHAUSTED','TOOL_FAILED','PLANNER_OUTPUT_INVALID',"
    "'AGENT_UNAVAILABLE','INFRASTRUCTURE_ERROR','IDENTITY_UNRESTORABLE')"
)
#: 旧取值域（downgrade 复原）
_OLD = (
    "pause_code IN ('NEEDS_INPUT','AMBIGUOUS','PERMISSION_DENIED',"
    "'BUDGET_EXHAUSTED','TOOL_FAILED','PLANNER_OUTPUT_INVALID',"
    "'AGENT_UNAVAILABLE','INFRASTRUCTURE_ERROR')"
)


def upgrade() -> None:
    op.drop_constraint(_CONSTRAINT, _TABLE, type_="check")
    op.create_check_constraint(_CONSTRAINT, _TABLE, sa.text(_WITH_IDENTITY))


def downgrade() -> None:
    # ⚠️ 库中若已有 IDENTITY_UNRESTORABLE 的行，回退会失败 ⇒ 先清：
    #   DELETE FROM agent_orchestration_run WHERE pause_code = 'IDENTITY_UNRESTORABLE';
    op.execute(
        "DELETE FROM agent_orchestration_run WHERE pause_code = 'IDENTITY_UNRESTORABLE'"
    )
    op.drop_constraint(_CONSTRAINT, _TABLE, type_="check")
    op.create_check_constraint(_CONSTRAINT, _TABLE, sa.text(_OLD))
