"""0216：本体类新增「责任部门 / 责任人」（V1.2 计划 §3.1 类卡片视图）。

背景：V1.2 计划 §3.1 要求本体管理「类」页提供卡片视图，并按
**责任部门 / 责任人**分组，同时对未填项标「待维护」。

⚠️ **不能复用 ``object_owner``**：该列是 **ACL 归属字段** —— 服务端在创建时
从 ``actor.departments[0]`` 派生（DTO 不接受客户端传入），并被
``AclService.assertCanModify`` 用作「owner ∈ user.departments ⇒ 可改」的判定依据
（见 ``app/services/acl_service.py`` 与 ``ontology_service.py``）。
把「维护元数据」和「权限归属」混在一个字段 ⇒ 改一次责任人就会改权限。

本迁移新增两个**可空**列，存**稳定标识**（组织 code / 用户名），显示名由服务端
解析（``organizations.name`` / ``users.display_name``）：

- ``responsible_department`` VARCHAR(100) NULL —— 组织 code；
- ``responsible_user`` VARCHAR(100) NULL —— 用户名（``users.username``）。

**存量零回填**：既有类这两项为空 ⇒ 按计划口径「存量未确认数据保持待维护」
（空值/空白字符串/标识解析不到（未建立关联）都判为未填）。
纯结构变更、零数据写入、可逆（downgrade 直接删列）。

Revision ID: 0216；down_revision: "0215"。

Create Date: 2026-12-16
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0216"
down_revision = "0215"
branch_labels = None
depends_on = None

_TABLE = "ontology_class"


def upgrade() -> None:
    op.add_column(
        _TABLE,
        sa.Column(
            "responsible_department",
            sa.String(length=100),
            nullable=True,
            # 注释与 ORM 声明**逐字一致**（``alembic check`` 会比对 comment ⇒
            # 不一致就是一条新 drift）
            comment="责任部门（organizations.code）",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "responsible_user",
            sa.String(length=100),
            nullable=True,
            comment="责任人（users.username）",
        ),
    )
    # object_owner 的旧注释（「责任部门/人」）是**误导** —— 它其实是 ACL 归属字段
    # （见 0216 文件头）。顺手纠正注释（仅注释，无结构/数据变化）。
    op.alter_column(
        _TABLE,
        "object_owner",
        existing_type=sa.String(length=100),
        nullable=True,
        comment="ACL 归属（创建者部门），非维护元数据",
    )


def downgrade() -> None:
    op.drop_column(_TABLE, "responsible_user")
    op.drop_column(_TABLE, "responsible_department")
    # 还原 object_owner 的旧注释（downgrade 要回到 0216 之前的样子）
    op.alter_column(
        _TABLE,
        "object_owner",
        existing_type=sa.String(length=100),
        nullable=True,
        comment="责任部门/人",
    )
