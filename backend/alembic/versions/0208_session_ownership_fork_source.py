"""0208：会话归属来源新增 ``fork``（P0-09 T03 公共副本写隔离）。

背景：T03 收紧「公共示例只读」——写 / 删 / 续问一律拒绝，想接着问必须先
复制为**个人副本**（``POST /api/v1/sessions/{sessionId}/fork``）。副本的归属
登记需要与 claim / backfill / public 区分开（便于审计「哪些会话是复制来的」，
并保证回填批次不会把副本当成存量历史处理），但 0205 的检查约束把 ``source``
钉死为 ``('claim','backfill','public')`` ⇒ 插入 ``fork`` 直接 23514。

本迁移只**放宽**检查约束，不改数据、不加列：

- upgrade：``source IN ('claim','backfill','public','fork')``
- downgrade：先把 ``fork`` 行改标为 ``claim``（仅丢「复制」这一来源标签，
  不影响归属与内容），再恢复 0205 的窄约束。选择改标签而不是删行 —— 归属
  登记与消息正文都是用户数据，回退迁移不得删除。

Revision ID: 0208；down_revision: "0207"。

Create Date: 2026-12-13
"""

from __future__ import annotations

from alembic import op

revision = "0208"
down_revision = "0207"
branch_labels = None
depends_on = None

_TABLE = "session_ownership"
_CONSTRAINT = "ck_session_ownership_source"

_NARROW = "source IN ('claim','backfill','public')"
_WIDE = "source IN ('claim','backfill','public','fork')"


def upgrade() -> None:
    op.drop_constraint(_CONSTRAINT, _TABLE, type_="check")
    op.create_check_constraint(_CONSTRAINT, _TABLE, _WIDE)


def downgrade() -> None:
    # 窄约束不允许 'fork' ⇒ 先把这些行的来源标签降级为等价的 claim，
    # 再恢复约束（否则 ADD CONSTRAINT 在已有行上直接失败）。
    op.execute(f"UPDATE {_TABLE} SET source = 'claim' WHERE source = 'fork'")
    op.drop_constraint(_CONSTRAINT, _TABLE, type_="check")
    op.create_check_constraint(_CONSTRAINT, _TABLE, _NARROW)
