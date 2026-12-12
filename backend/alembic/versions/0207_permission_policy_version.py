"""0207：统一权限策略版本（P0-07 权限撤销与缓存）。

背景：P0-01 冻结的 ``PermissionDecision.policyVersion`` 是**判定输入的指纹**
（纯函数重算），没有持久化计数器 ⇒ 跨进程**无法比较新旧**（旧缓存不能判定
「是否已经过期」），也无法做单调的失效传播。P0-07 需要一个**单调递增**的
权威版本：授权写事务内原子 +1，提交后经 PG NOTIFY 广播，监听进程清本地缓存。

设计（与 P0-01 共用结构，不新增第二套版本表）：

- ``permission_policy_version(scope_key PK, version BIGINT, updated_time)``
  - ``scope_key = 'global'`` —— **统一权限版本**（本批采用；分域优化另行评审）。
  - ``scope_key = 'datasource:<id>'`` —— 冗余的按源版本行（为后续分域优化预留；
    当前所有变更都同时递增 global，读侧取 max）。
- 版本递增必须发生在**调用方事务内**（``INSERT .. ON CONFLICT DO UPDATE ..
  RETURNING``）：事务回滚 ⇒ 版本不推进；``pg_notify`` 同为事务性 ⇒ 回滚不广播。

纯新增一张表 + 一行种子（``global=0``），无数据回填 ⇒ downgrade = 删表。
测试夹具会 TRUNCATE 本表（种子丢失）⇒ 运行时代码把「无行」视为版本 0，
并在下一次递增时 ``INSERT .. ON CONFLICT`` 自愈。

Revision ID: 0207；down_revision: "0206"（`alembic heads` 实测 = 0206）。

Create Date: 2026-12-12
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0207"
down_revision = "0206"
branch_labels = None
depends_on = None

_TABLE = "permission_policy_version"
_GLOBAL_SCOPE_KEY = "global"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("scope_key", sa.String(length=64), nullable=False),
        # 单调递增计数；BIGINT 足够（每秒百万次变更也要跑 29 万年）。
        sa.Column(
            "version",
            sa.BigInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("scope_key", name="pk_permission_policy_version"),
    )
    # 种子：统一版本行。ON CONFLICT 保证重跑幂等（不发版时的修复脚本也安全）。
    op.execute(
        f"INSERT INTO {_TABLE} (scope_key, version) "
        f"VALUES ('{_GLOBAL_SCOPE_KEY}', 0) ON CONFLICT (scope_key) DO NOTHING"
    )


def downgrade() -> None:
    op.drop_table(_TABLE)
