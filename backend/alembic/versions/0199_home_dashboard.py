"""批 6（0199）：默认首页 —— 收藏表 + 数据源可见角色列。

两处变更：

1. 新表 ``user_menu_favorite``：用户收藏的菜单项（唯一约束
   ``uq_user_menu_favorite(user_id, menu_code)`` + ``ix_user_menu_favorite_user``）。
   ORM 见 ``app/models/home_favorite.py``（逐字对称：名 + 列序 + 约束名）。
2. ``data_source.visible_roles``：逗号分隔角色码；**NULL = 全员可见**
   （存量行零改动，向后兼容）。admin 恒看全部（应用层短路，不受本列限制）。

``downgrade()``：drop 表 → drop 列（顺序与 upgrade 相反）。

⚠️ **时间戳 NOT NULL**：`TimestampMixin` 侧 ``created_time`` / ``updated_time``
是 ``nullable=False``（DDL 侧另加 ``server_default now()``，照 0192 惯例）。
若这里写 ``nullable=True`` ⇒ ``alembic check`` 会报
``modify_nullable(user_menu_favorite.created_time)``（ORM⇄迁移不对称 ⇒ drift）。

Revision ID: 0199；down_revision: "0198"（`alembic heads` 已核实 = 0198 head）。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import text as sa_text

from alembic import op

revision = "0199"
down_revision = "0198"
branch_labels = None
depends_on = None

_FAVORITE_TABLE = "user_menu_favorite"
_DATASOURCE_TABLE = "data_source"


def upgrade() -> None:
    op.create_table(
        _FAVORITE_TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("menu_code", sa.String(length=64), nullable=False),
        # 与 TimestampMixin 对称（ORM 侧 NOT NULL + Python 默认，DDL 侧 now()；
        # alembic 未开 compare_server_default ⇒ 不产生漂移）。
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa_text("now()"),
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa_text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_menu_favorite"),
        sa.UniqueConstraint("user_id", "menu_code", name="uq_user_menu_favorite"),
    )
    op.create_index(
        "ix_user_menu_favorite_user", _FAVORITE_TABLE, ["user_id"], unique=False
    )
    op.add_column(
        _DATASOURCE_TABLE,
        sa.Column("visible_roles", sa.String(length=512), nullable=True),
    )


def downgrade() -> None:
    op.drop_column(_DATASOURCE_TABLE, "visible_roles")
    op.drop_index("ix_user_menu_favorite_user", table_name=_FAVORITE_TABLE)
    op.drop_table(_FAVORITE_TABLE)
