"""用户菜单收藏表（批 6 默认首页）。

收藏项 = ``menu_config.code``。唯一约束 (user_id, menu_code) 幂等去重；
写入前由 service 层校验该菜单码对当前用户可见（防越权收藏不可见菜单）。

约束名 / 索引名与迁移 0199 **逐字一致**（本仓 schema drift 已知坑：ORM 侧名字
对不上 ⇒ drift 报 extra_index / autogenerate 提议 DROP）：

- ``uq_user_menu_favorite``（user_id + menu_code 唯一）
- ``ix_user_menu_favorite_user``（user_id 索引）

本模块被 ``app/domain/models.py`` re-export —— Schema drift 校验与
alembic autogenerate 都靠 ``Base.metadata`` 看见这张表，漏 import ⇒ 被误报成
``extra_table``（drift）或被 autogenerate 提议 DROP。

另附 ``parse_role_codes`` / ``join_role_codes`` 两个纯函数：逗号串 ↔ 列表互转，
供 ``data_source.visible_roles``（同 ``menu_config.roles`` 的存储口径）使用。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntPk, TimestampMixin

__all__ = [
    "UserMenuFavorite",
    "join_role_codes",
    "parse_role_codes",
]


class UserMenuFavorite(Base, TimestampMixin):
    """用户收藏的菜单项。"""

    __tablename__ = "user_menu_favorite"

    __table_args__ = (
        sa.UniqueConstraint("user_id", "menu_code", name="uq_user_menu_favorite"),
        sa.Index("ix_user_menu_favorite_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    menu_code: Mapped[str] = mapped_column(sa.String(64), nullable=False)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<UserMenuFavorite user_id={self.user_id!r} menu_code={self.menu_code!r}>"


def parse_role_codes(value: str | None) -> list[str]:
    """逗号分隔角色码 → 去空白列表（空 ⇒ []）。"""
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def join_role_codes(codes: Sequence[str] | None) -> str | None:
    """角色码列表 → 逗号分隔串（空/None ⇒ None，即「全员可见」）。"""
    if not codes:
        return None
    parts = [code.strip() for code in codes if code and code.strip()]
    if not parts:
        return None
    return ",".join(parts)
