"""0235：业务对象**多作用域发布指针**（B01-F1 · 修 D-B01-01）。

背景（D-B01-01 的真实形态）
--------------------------
0234 给的是**单指针** ``business_object.published_release_id``：一个对象只能记
「一个」发布。而 ``semantic_release`` 的作用域是**全局或某个域**，且
``_lockActivesInScope`` 只归档**同作用域**的 ACTIVE ⇒ **全局与各域可以同时有
ACTIVE 发布覆盖同一个对象**。

实测 5433 现状（2026-12-30）：``AR / MATERIAL / PO / GR / INVOICE / SUPPLIER``
六个对象**各被 3 个 ACTIVE 发布同时覆盖**（GLOBAL + ASSET + PROCUREMENT）。

单指针「后写者赢」⇒ 后激活的域发布覆盖全局指针；该域发布归档后
``derivePublishStatus`` 映射成 ``ARCHIVED``，**尽管其它作用域仍有 ACTIVE 发布
覆盖该对象** ⇒ 卡片误显示「已归档」。

为什么不是「加一列域指针」（已登记设计 B2）
------------------------------------------
B2 只加**一个** ``published_domain_release_id`` 列，装不下**两个域**同时覆盖：
ASSET 与 PROCUREMENT 会互相覆盖那个列 ⇒ 全局归档后，域列指向已归档的
PROCUREMENT、而仍 ACTIVE 的 ASSET **不在任何指针里** ⇒ **仍然误显示 ARCHIVED**。
B2 只在「全局 + 至多一个域」时正确，与 5433 的三作用域交叠不符。

本迁移（B1）：把「一个对象被哪些发布覆盖」建成**关系表**，每个
(对象, 发布) 一行 ⇒ 任意多个作用域都能如实记录。

- **复合主键** ``(bo_code, release_id)`` ⇒ 同一发布重复激活幂等。
- **FK RESTRICT**（两侧）⇒ 已被引用的发布行/对象行不能被删（与 0234 同款口径）。
- **不回填**：存量行恒空 = **未知**（不是「未发布」也不是「已发布」）。
  与 0234 / 0219 同款口径——**禁止**按 ``manifest_json`` 成员关系回填
  （那正是本仓明令禁止的推导：既会漏也会留）。
  存量对象会在**下一次发布激活**时被写路径补上行。

⚠️ **不改 0234**：``published_release_id`` 列与既有写路径**保持原样**
（本迁移只**新增**表）⇒ 0234 的迁移契约测试与既有回归不受影响。

Revision ID: 0235；down_revision: "0234"
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0235"
down_revision = "0234"
branch_labels = None
depends_on = None

_TABLE = "business_object_release_publication"
_FK_BO = "fk_bo_release_publication_bo"
_FK_RELEASE = "fk_bo_release_publication_release"
_INDEX_RELEASE = "ix_bo_release_publication_release"
# ⚠️ 与 ORM ``app/domain/models.py::BusinessObjectReleasePublication`` 的
# comment **逐字一致**（不一致 ⇒ ``alembic check`` 报「New upgrade operations」，
# 见 app/tests/unit/test_semantic_release_check_models.py 的注释漂移教训）。
_COMMENT = "业务对象被哪些语义发布覆盖（每作用域一行；空=从未发布/未知）"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("bo_code", sa.String(length=20), nullable=False),
        sa.Column("release_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("bo_code", "release_id", name=f"pk_{_TABLE}"),
        sa.ForeignKeyConstraint(
            ["bo_code"],
            ["business_object.code"],
            name=_FK_BO,
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["release_id"],
            ["semantic_release.id"],
            name=_FK_RELEASE,
            ondelete="RESTRICT",
        ),
        comment=_COMMENT,
    )
    # 读侧按 release_id 反查（写路径的幂等写入与孤儿核查用）；复合主键已覆盖
    # 「按 bo_code 查」的方向。
    op.create_index(_INDEX_RELEASE, _TABLE, ["release_id"])


def downgrade() -> None:
    # 顺序与 upgrade 对称：先摘索引，再摘表（FK 随表一并摘）。
    op.drop_index(_INDEX_RELEASE, table_name=_TABLE)
    op.drop_table(_TABLE)
