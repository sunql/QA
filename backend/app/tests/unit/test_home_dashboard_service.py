"""批 6 T3：首页聚合 service 纯逻辑 + C1–C6 carry-over 收口（单测）。

覆盖：
- ``isDatasourceVisible``（brief 骨架 4 例逐字保留 + 补充）；
- ``sanitizeSchemaData``（裁决 1：脏值过滤）；
- C1 写路径 DTO 只收 list；C2 ``join_role_codes`` 拒绝 str；
  C3 ``menu_config_service`` 收敛到 ``parse_role_codes``；
  C4 审计快照 ``visibleRoles`` 存 list；
  C5 ``withConnectOverride`` 复制 ``visible_roles``；
  C6 ``recall_datasource_filter._tableKeys`` 收敛到共享索引。

⚠️ 本仓 unit/ 作用域**统一走真实 PostgreSQL**（``app/tests/unit/conftest.py``），
本文件虽然只测纯函数，仍会经过该夹具链（TRUNCATE + seed）。
"""

from __future__ import annotations

import pytest

from app.domain.models import DataSource
from app.domain.role_codes import join_role_codes, parse_role_codes
from app.domain.schemas import DataSourceCreate, DataSourceRead, DataSourceUpdate
from app.models.home_favorite import (
    join_role_codes as joinRoleCodesViaModel,
)
from app.services.datasource_service import _datasourceToDict
from app.services.discovery_snapshot_service import ConnectOverride, withConnectOverride
from app.services.home_dashboard_service import isDatasourceVisible
from app.services.recall_datasource_filter import _tableKeys
from app.services.schema_data_sanitize import sanitizeSchemaData
from app.services.schema_table_index import buildSchemaTableIndex


# ---------------------------------------------------------------------------
# 可见数据源判定（brief 骨架逐字保留）
# ---------------------------------------------------------------------------


def test_empty_visible_roles_means_visible_to_everyone() -> None:
    assert isDatasourceVisible(None, roleCodes=["user"], isAdmin=False) is True
    assert isDatasourceVisible("", roleCodes=["user"], isAdmin=False) is True


def test_admin_always_sees_every_datasource() -> None:
    assert isDatasourceVisible("other_role", roleCodes=["admin"], isAdmin=True) is True


def test_role_match_makes_datasource_visible() -> None:
    assert isDatasourceVisible("buyer,admin", roleCodes=["buyer"], isAdmin=False) is True


def test_no_role_match_hides_datasource() -> None:
    assert isDatasourceVisible("buyer", roleCodes=["viewer"], isAdmin=False) is False


def test_visible_roles_whitespace_only_means_visible_to_everyone() -> None:
    """只有空段 / 空白 ⇒ 解析后为空 ⇒ 全员可见（与 parse_role_codes 同口径）。"""
    assert isDatasourceVisible(" , , ", roleCodes=["user"], isAdmin=False) is True


def test_role_match_is_case_sensitive() -> None:
    """角色码大小写敏感（``Buyer`` ≠ ``buyer``）—— 不做隐式归一。"""
    assert isDatasourceVisible("buyer", roleCodes=["Buyer"], isAdmin=False) is False


# ---------------------------------------------------------------------------
# 裁决 1：脏值过滤（schema_data 是无类型 JSONB）
# ---------------------------------------------------------------------------


def test_sanitize_skips_non_dict_table_entries() -> None:
    clean = sanitizeSchemaData(["not-a-dict", 42, None, {"table_name": "T1"}])
    assert [row["table_name"] for row in clean] == ["T1"]


def test_sanitize_skips_non_dict_column_entries() -> None:
    clean = sanitizeSchemaData(
        [{"table_name": "T1", "columns": ["oops", 7, {"column_name": "C1"}]}]
    )
    assert clean[0]["columns"] == [{"column_name": "C1"}]


def test_sanitize_skips_non_str_table_and_column_names() -> None:
    """非 str 的名字**跳过**，绝不 ``str()`` 归一（否则凭空造出可冒名命中的表名）。"""
    clean = sanitizeSchemaData(
        [
            {"table_name": 123, "columns": []},
            {"table_name": "T1", "columns": [{"column_name": 456}]},
            {"table_name": "T2", "columns": [{"column_name": "C2"}]},
        ]
    )
    # 表名非 str ⇒ 整条跳过；列名非 str ⇒ 只丢那一列（表条目保留）。
    assert [row["table_name"] for row in clean] == ["T1", "T2"]
    assert clean[0]["columns"] == []
    assert clean[1]["columns"] == [{"column_name": "C2"}]


def test_sanitize_never_fabricates_the_none_table_name() -> None:
    """``str(None) == 'NONE'`` ⇒ 归一会凭空造出 'NONE' 表名；跳过才是对的。"""
    clean = sanitizeSchemaData([{"table_name": None, "owner": "X"}])
    assert clean == []


def test_sanitize_does_not_mutate_input() -> None:
    raw = [{"table_name": "T1", "owner": "X", "columns": [{"column_name": "C1"}]}]
    sanitizeSchemaData(raw)
    assert raw == [{"table_name": "T1", "owner": "X", "columns": [{"column_name": "C1"}]}]


def test_sanitize_keeps_owner_only_when_str() -> None:
    clean = sanitizeSchemaData([{"table_name": "T1", "owner": 7}])
    assert clean[0]["owner"] is None


def test_sanitize_output_is_accepted_by_shared_index() -> None:
    """过滤后的结果能安全喂给 buildSchemaTableIndex（不再抛 AttributeError）。"""
    index = buildSchemaTableIndex(
        sanitizeSchemaData(
            [
                "bad",
                {"table_name": "T1", "owner": "OWNER", "columns": [{"column_name": "C1"}]},
                {"table_name": 5, "columns": []},
            ]
        )
    )
    assert index.matches("t1") is True
    assert index.matches("OWNER.T1") is True


# ---------------------------------------------------------------------------
# C1：写路径 DTO 只收 list（str 归一只留在读路径）
# ---------------------------------------------------------------------------


def _createPayload() -> dict:
    return {
        "name": "ds",
        "type": "postgresql",
        "host": "h",
        "port": 5432,
        "databaseName": "d",
        "username": "u",
        "password": "p",
    }


def test_write_dto_rejects_comma_string_visible_roles() -> None:
    """``visibleRoles: "admin,user"`` 违反 OpenAPI 的 array 声明 ⇒ 必须 422。"""
    with pytest.raises(ValueError):
        DataSourceCreate.model_validate({**_createPayload(), "visibleRoles": "admin,user"})
    with pytest.raises(ValueError):
        DataSourceUpdate.model_validate({"visibleRoles": "admin,user"})


def test_write_dto_rejects_empty_string_visible_roles() -> None:
    """``""`` 归一会变成 [] ⇒ 落 NULL = 全员可见（静默放大权限）⇒ 必须拒。"""
    with pytest.raises(ValueError):
        DataSourceCreate.model_validate({**_createPayload(), "visibleRoles": ""})


def test_write_dto_still_accepts_list() -> None:
    dto = DataSourceCreate.model_validate(
        {**_createPayload(), "visibleRoles": ["admin", "user"]}
    )
    assert dto.visible_roles == ["admin", "user"]


def test_write_dto_allows_none() -> None:
    dto = DataSourceCreate.model_validate({**_createPayload(), "visibleRoles": None})
    assert dto.visible_roles is None


def test_read_dto_still_normalizes_comma_string() -> None:
    """读路径仍必须把 ORM 的逗号串归一成数组（否则列表接口 500）。"""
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
    assert DataSourceRead.model_validate(ds).visible_roles == ["admin", "user"]


# ---------------------------------------------------------------------------
# C2：join_role_codes 拒绝 str
# ---------------------------------------------------------------------------


def test_join_role_codes_rejects_string() -> None:
    """``join_role_codes("admin")`` 曾返回 ``"a,d,m,i,n"`` ⇒ 现在必须 fail-fast。"""
    with pytest.raises(TypeError):
        join_role_codes("admin")  # type: ignore[arg-type]


def test_join_role_codes_accepts_list_and_tuple() -> None:
    assert join_role_codes(["admin", "user"]) == "admin,user"
    assert join_role_codes(("admin", "user")) == "admin,user"


def test_join_role_codes_still_empty_semantics() -> None:
    assert join_role_codes([]) is None
    assert join_role_codes(None) is None
    assert join_role_codes(["", "  "]) is None


def test_model_reexport_keeps_same_guard() -> None:
    """``app.models.home_favorite`` 的 re-export 与 SSOT 同源 ⇒ 守卫一致。"""
    with pytest.raises(TypeError):
        joinRoleCodesViaModel("admin")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# C3：menu_config_service 收敛到 parse_role_codes
# ---------------------------------------------------------------------------


def test_menu_config_service_no_longer_has_own_split_roles() -> None:
    """第三份等价实现已删除 ⇒ 只剩 role_codes.parse_role_codes 一份。"""
    from app.services import menu_config_service

    assert not hasattr(menu_config_service, "_split_roles")


def test_parse_role_codes_matches_legacy_split_behaviour() -> None:
    """旧 ``_split_roles`` 的逐字行为（去空白、丢空段）必须保持不变。"""

    def legacy(raw: str | None) -> list[str]:
        if not raw:
            return []
        return [r.strip() for r in raw.split(",") if r.strip()]

    for raw in (None, "", " ", "admin", "admin,user", "admin, user ,", ",,", "a,,b"):
        assert parse_role_codes(raw) == legacy(raw)


# ---------------------------------------------------------------------------
# C4：审计快照 visibleRoles 存 list
# ---------------------------------------------------------------------------


def test_audit_snapshot_stores_visible_roles_as_list() -> None:
    """同名键跨契约异型（审计 str vs API list）已收口 ⇒ 审计快照存数组。"""
    ds = DataSource(
        id=7,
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
    assert _datasourceToDict(ds)["visibleRoles"] == ["admin", "user"]


def test_audit_snapshot_visible_roles_none_stays_none() -> None:
    ds = DataSource(
        id=8,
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
    assert _datasourceToDict(ds)["visibleRoles"] is None


# ---------------------------------------------------------------------------
# C5：withConnectOverride 复制 visible_roles
# ---------------------------------------------------------------------------


def test_with_connect_override_copies_visible_roles() -> None:
    """漏拷 ⇒ 复制体恒 None = 全员可见（fail-open 方向）⇒ 必须补齐。"""
    ds = DataSource(
        id=9,
        name="z",
        type="postgresql",
        host="h",
        port=5432,
        database_name="d",
        username="u",
        password_encrypted="p",
        is_active=True,
        is_default=False,
        visible_roles="buyer",
    )
    copied = withConnectOverride(ds, ConnectOverride(host="other-host", port=5433))
    assert copied.visible_roles == "buyer"
    assert copied.host == "other-host"
    assert ds.visible_roles == "buyer"


# ---------------------------------------------------------------------------
# C6：recall_datasource_filter 收敛到共享索引
# ---------------------------------------------------------------------------


def test_table_keys_match_shared_index() -> None:
    """收敛后与 buildSchemaTableIndex 的裸名 ∪ 限定名完全一致。"""
    schemaData = [
        {"table_name": "T1", "owner": "OWNER", "columns": [{"column_name": "C1"}]},
        {"table_name": "t2", "owner": "", "columns": []},
    ]
    index = buildSchemaTableIndex(sanitizeSchemaData(schemaData))
    expected = set(index.bareNames) | set(index.qualifiedNames)
    assert _tableKeys(schemaData) == expected
    assert expected == {"T1", "T2", "OWNER.T1"}


def test_table_keys_skips_dirty_entries_instead_of_raising() -> None:
    """脏 JSONB 行不再让召回链炸（此前 ⇒ AttributeError ⇒ 500）。"""
    assert _tableKeys(["bad", 42, {"table_name": 7}, {"table_name": "T1"}]) == {"T1"}
