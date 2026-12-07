"""批 6：迁移 0199 + 收藏表 ORM + visible_roles 字段（单测）。

对称性守卫：ORM 侧声明的约束名 / 索引名 / 列类型必须与迁移 0199 **逐字一致**
（本仓 schema drift 已知坑：单侧漏声明 ⇒ drift 误报 / autogenerate 提议 DROP）。
"""

from __future__ import annotations

from app.domain.models import DataSource
from app.domain.schemas import DataSourceCreate, DataSourceRead, DataSourceUpdate
from app.models.home_favorite import UserMenuFavorite, join_role_codes, parse_role_codes


def test_user_menu_favorite_has_unique_constraint_and_index() -> None:
    """收藏表必须声明 (user_id, menu_code) 唯一约束 + user_id 索引（ORM⇄迁移对称）。"""
    constraints = {
        tuple(sorted(c.name for c in constraint.columns))
        for constraint in UserMenuFavorite.__table__.constraints
        if constraint.name
    }
    assert ("menu_code", "user_id") in constraints
    index_names = {index.name for index in UserMenuFavorite.__table__.indexes}
    assert "ix_user_menu_favorite_user" in index_names


def test_user_menu_favorite_unique_constraint_name_matches_migration() -> None:
    """唯一约束名必须是 uq_user_menu_favorite（与迁移 0199 逐字一致）。"""
    names = {
        constraint.name
        for constraint in UserMenuFavorite.__table__.constraints
        if constraint.name
    }
    assert "uq_user_menu_favorite" in names


def test_user_menu_favorite_columns_match_migration() -> None:
    """列名/类型/可空性与迁移 0199 对称（id/user_id/menu_code + 两个时间戳）。"""
    columns = UserMenuFavorite.__table__.columns
    assert columns["user_id"].type.length == 64
    assert columns["user_id"].nullable is False
    assert columns["menu_code"].type.length == 64
    assert columns["menu_code"].nullable is False
    # TimestampMixin ⇒ 时间戳 NOT NULL（与迁移 0199 的 server_default now() 对称）
    assert columns["created_time"].nullable is False
    assert columns["updated_time"].nullable is False


def test_data_source_declares_visible_roles_column() -> None:
    """data_source.visible_roles 必须是 VARCHAR(512) NULL（存量行零改动）。"""
    column = DataSource.__table__.columns["visible_roles"]
    assert column.type.length == 512
    assert column.nullable is True


def test_datasource_dtos_expose_visible_roles() -> None:
    """三个 DTO 都要有 visible_roles 字段（CamelModel 输出 camelCase）。"""
    for dto in (DataSourceCreate, DataSourceUpdate, DataSourceRead):
        assert "visible_roles" in dto.model_fields, dto.__name__


def test_parse_role_codes_splits_and_trims() -> None:
    assert parse_role_codes("admin, user ,") == ["admin", "user"]
    assert parse_role_codes("") == []
    assert parse_role_codes(None) == []


def test_join_role_codes_returns_none_for_empty() -> None:
    assert join_role_codes([]) is None
    assert join_role_codes(None) is None
    assert join_role_codes(["admin", "user"]) == "admin,user"
