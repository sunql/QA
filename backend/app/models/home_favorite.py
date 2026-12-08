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
函数本体在 ``app/domain/role_codes.py``（DTO 层 / service 层也要用，放这里会
形成 ``app.domain.schemas`` ↔ ``app.models.*`` 的环）⇒ 这里 re-export 保持
``app.models.home_favorite.parse_role_codes`` 的引用路径可用。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntPk, TimestampMixin
from app.domain.role_codes import join_role_codes, parse_role_codes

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
