"""批 6：迁移 0199 + 收藏表 ORM + visible_roles 字段（单测）。

⚠️ **覆盖度说明（别误读）**：本文件断言的是 **ORM 侧**的声明 —— 表名、约束名、
索引名、列类型/长度/可空性、DTO 字段是否存在，以及两个纯函数的行为。
**不**直接读迁移文件、**不**连库比对。

迁移侧的对称性由另外两处守住：
- `alembic check`（ORM ⇄ 真实库，含 0199 建出的表与列）；
- `app/tests/unit/test_orm_schema_ssot.py` —— 把 `ix_user_menu_favorite_user`
  与 `uq_user_menu_favorite` 登记进仓内 SSOT 清单，逐条与**真实库**比对列序。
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


def test_datasource_read_normalizes_orm_comma_string() -> None:
    """读路径：ORM 列是逗号串 ⇒ DTO 必须归一成数组（否则 pydantic 报 list_type ⇒ 500）。"""
    ds = DataSource(
        id=1,
        name="x",
        type="postgresql",
        host="h",
        port=5432,
        database_name="d",
        username="u",
        password_encrypted="p",
        is_active=True,
        is_default=False,
        visible_roles="admin,user",
    )
    read = DataSourceRead.model_validate(ds)
    assert read.visible_roles == ["admin", "user"]
    assert read.model_dump(by_alias=True)["visibleRoles"] == ["admin", "user"]


def test_datasource_read_keeps_none_as_none() -> None:
    """NULL（= 全员可见）必须原样保留为 None。"""
    ds = DataSource(
        id=2,
        name="y",
        type="postgresql",
        host="h",
        port=5432,
        database_name="d",
        username="u",
        password_encrypted="p",
        is_active=True,
        is_default=False,
        visible_roles=None,
    )
    assert DataSourceRead.model_validate(ds).visible_roles is None


def test_datasource_create_accepts_camel_case_array() -> None:
    """写路径：JSON 进来的是 camelCase 数组 ⇒ 直接落成 list，不做拆分。"""
    dto = DataSourceCreate.model_validate(
        {
            "name": "z",
            "type": "postgresql",
            "host": "h",
            "port": 5432,
            "databaseName": "d",
            "username": "u",
            "password": "p",
            "visibleRoles": ["admin", "user"],
        }
    )
    assert dto.visible_roles == ["admin", "user"]


def test_parse_role_codes_splits_and_trims() -> None:
    assert parse_role_codes("admin, user ,") == ["admin", "user"]
    assert parse_role_codes("") == []
    assert parse_role_codes(None) == []


def test_parse_role_codes_drops_blank_segments() -> None:
    """只有空段/空白 ⇒ []（不是 ['']）。"""
    assert parse_role_codes(" , , ") == []
    assert parse_role_codes("   ") == []


def test_join_role_codes_returns_none_for_empty() -> None:
    assert join_role_codes([]) is None
    assert join_role_codes(None) is None
    assert join_role_codes(["admin", "user"]) == "admin,user"


def test_join_role_codes_treats_blank_items_as_empty() -> None:
    """全是空白项 ⇒ None（即「全员可见」，落库 NULL）。"""
    assert join_role_codes(["", "  "]) is None


def test_join_role_codes_keeps_duplicates() -> None:
    """不去重（当前语义：照调用方原样落库，不悄悄改语义）。"""
    assert join_role_codes(["a", "a"]) == "a,a"
