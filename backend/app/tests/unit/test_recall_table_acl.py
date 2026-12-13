"""召回层按授权表过滤（纵深第二层）+ 三态披露 —— 真实 PostgreSQL。

⚠️ **本层不是安全边界**：越权执行由执行层守卫
（``data_access_guard.assertTablesAllowed``）兜底。这里只提前把用户无权访问的
**表名**从候选集收敛掉（不泄漏给 LLM / 召回诊断）。「过滤后未被滤掉」不等于
「已授权」—— 本文件最后一条用例专门钉住这条。

纯过滤函数用 ``SimpleNamespace`` 类替身（无 DB）；三态披露与「非安全边界」
用例走 ``dbSession`` 真实库（unit/conftest 强制真实 PostgreSQL）。
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.exceptions import TableAccessDenied
from app.domain.models import (
    DataPermissionAssetGrant,
    DataPermissionGrant,
    DataSource,
    Role,
    User,
    UserRole,
)
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.infrastructure.security.crypto import encryptApiKey
from app.services.data_access_guard import assertTablesAllowed
from app.services.data_asset_key import AssetKey, canonicalAssetKey
from app.services.data_permission_service import getDataPermissionService
from app.services.recall_datasource_filter import (
    applyTableAclRecallFilter,
    filterClassesByAssetKeys,
    filterClassesByAuthorizedTables,
)


def _cls(name: str, table: str | None) -> SimpleNamespace:
    return SimpleNamespace(class_name=name, source_table=table)


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


@contextmanager
def _scope(scope: RequestScope | None) -> Iterator[None]:
    token = setScope(scope)
    try:
        yield
    finally:
        resetScope(token)


@pytest.fixture(autouse=True)
def _clearPermissionCache() -> Iterator[None]:
    """授权解析缓存是进程内单例；每用例清空，避免跨用例授权串味。"""
    getDataPermissionService().clearCache()
    yield
    getDataPermissionService().clearCache()


async def _mkDataSource(
    session: AsyncSession,
    *,
    tableAclEnabled: bool,
    assetMode: str = "legacy",
) -> DataSource:
    ds = DataSource(
        name=_unique("acl-ds"),
        type=DataSourceType.POSTGRESQL,
        host="localhost",
        port=5432,
        database_name="qa_metadata_test",
        username="tester",
        password_encrypted=encryptApiKey("secret"),
        table_acl_enabled=tableAclEnabled,
        table_acl_asset_mode=assetMode,
    )
    session.add(ds)
    await session.commit()
    await session.refresh(ds)
    return ds


async def _mkUser(
    session: AsyncSession, *, roleCode: str
) -> tuple[User, Role]:
    user = User(username=_unique("acl-user"), display_name="acl user")
    session.add(user)
    await session.flush()
    role = (
        await session.execute(select(Role).where(Role.code == roleCode))
    ).scalar_one_or_none()
    if role is None:
        role = Role(code=roleCode, name=roleCode)
        session.add(role)
        await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))
    await session.commit()
    await session.refresh(user)
    return user, role


async def _grantTables(
    session: AsyncSession,
    ds: DataSource,
    *,
    role: Role,
    tables: list[str | None],
) -> None:
    for table in tables:
        session.add(
            DataPermissionGrant(
                subject_type="ROLE",
                subject_id=role.id,
                datasource_id=ds.id,
                table_name=table,
            )
        )
    await session.commit()


# ---------------------------------------------------------------------------
# 纯函数：过滤规则
# ---------------------------------------------------------------------------


def test_keeps_only_authorized_table_and_counts_dropped() -> None:
    classes = [
        _cls("A", "A_TABLE"),
        _cls("B", "B_TABLE"),
        _cls("C", "THBI.C_TABLE"),  # owner 前缀，归一后 C_TABLE
    ]
    kept, dropped = filterClassesByAuthorizedTables(
        classes, frozenset({"A_TABLE", "C_TABLE"}), fullAccess=False,
    )
    assert [c.class_name for c in kept] == ["A", "C"]
    assert dropped == ["B_TABLE"]  # 原文（带 owner 前缀的类命中则不入 dropped）


def test_full_access_keeps_everything() -> None:
    classes = [_cls("A", "A_TABLE"), _cls("B", "B_TABLE")]
    kept, dropped = filterClassesByAuthorizedTables(
        classes, frozenset(), fullAccess=True,
    )
    assert [c.class_name for c in kept] == ["A", "B"]
    assert dropped == []


def test_empty_source_table_is_kept_not_mis_killed() -> None:
    classes = [_cls("D", None), _cls("E", "")]
    kept, dropped = filterClassesByAuthorizedTables(
        classes, frozenset({"A_TABLE"}), fullAccess=False,
    )
    assert [c.class_name for c in kept] == ["D", "E"]
    assert dropped == []


def test_owner_prefix_source_table_matches_bare_grant() -> None:
    """``THBI.PO_HEADER`` 归一后是 ``PO_HEADER``，命中裸名授权。"""
    classes = [_cls("PO", "THBI.PO_HEADER"), _cls("NOPE", "THBI.OTHER")]
    kept, dropped = filterClassesByAuthorizedTables(
        classes, frozenset({"PO_HEADER"}), fullAccess=False,
    )
    assert [c.class_name for c in kept] == ["PO"]
    assert dropped == ["THBI.OTHER"]


def test_unavailable_access_set_fails_open_without_filtering() -> None:
    """``allowedTables=None`` ⇒ 无法判定 ⇒ 不静默误杀（披露责任在调用方）。"""
    classes = [_cls("A", "A_TABLE")]
    kept, dropped = filterClassesByAuthorizedTables(
        classes, None, fullAccess=False,
    )
    assert [c.class_name for c in kept] == ["A"]
    assert dropped == []


def test_returns_new_list_without_mutation() -> None:
    classes = [_cls("A", "A_TABLE"), _cls("B", "B_TABLE")]
    kept, _ = filterClassesByAuthorizedTables(
        classes, frozenset({"A_TABLE"}), fullAccess=False,
    )
    assert [c.class_name for c in kept] == ["A"]
    assert [c.class_name for c in classes] == ["A", "B"]  # 入参不变


# ---------------------------------------------------------------------------
# 异步入口：三态披露（真实 PG）
# ---------------------------------------------------------------------------


async def test_no_datasource_skips_with_no_datasource(dbSession: AsyncSession) -> None:
    classes = [_cls("A", "ANY_TABLE")]
    kept, disclosure = await applyTableAclRecallFilter(
        dbSession, classes, datasourceId=None, userId=None,
    )
    assert [c.class_name for c in kept] == ["A"]
    assert disclosure == {"tableAclFiltered": 0, "tableAclSkipped": "no_datasource"}


async def test_acl_disabled_skips_with_acl_disabled(dbSession: AsyncSession) -> None:
    ds = await _mkDataSource(dbSession, tableAclEnabled=False)
    user, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    classes = [_cls("A", "ANY_TABLE")]
    kept, disclosure = await applyTableAclRecallFilter(
        dbSession, classes, datasourceId=ds.id, userId=user.id,
    )
    assert [c.class_name for c in kept] == ["A"]  # 与上线前一致：不过滤
    assert disclosure == {"tableAclFiltered": 0, "tableAclSkipped": "acl_disabled"}


async def test_datasource_missing_discloses_acl_unavailable(
    dbSession: AsyncSession,
) -> None:
    user, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    classes = [_cls("A", "ANY_TABLE")]
    kept, disclosure = await applyTableAclRecallFilter(
        dbSession, classes, datasourceId=987654, userId=user.id,
    )
    assert [c.class_name for c in kept] == ["A"]  # fail-open ...
    assert disclosure["tableAclSkipped"] == "acl_unavailable"  # ... 但必须披露


async def test_identity_missing_with_switch_on_discloses_acl_unavailable(
    dbSession: AsyncSession,
) -> None:
    """开关打开 + 身份缺失 ⇒ acl_unavailable（不是 acl_disabled）。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    classes = [_cls("A", "ANY_TABLE")]
    kept, disclosure = await applyTableAclRecallFilter(
        dbSession, classes, datasourceId=ds.id, userId=None,
    )
    assert [c.class_name for c in kept] == ["A"]
    assert disclosure["tableAclSkipped"] == "acl_unavailable"


async def test_identity_missing_with_switch_off_is_acl_disabled(
    dbSession: AsyncSession,
) -> None:
    """开关关闭优先于身份缺失：身份在开关判定之后才被需要。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=False)
    _, disclosure = await applyTableAclRecallFilter(
        dbSession, [_cls("A", "ANY_TABLE")], datasourceId=ds.id, userId=None,
    )
    assert disclosure["tableAclSkipped"] == "acl_disabled"


async def test_resolved_access_filters_and_counts(dbSession: AsyncSession) -> None:
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    user, role = await _mkUser(dbSession, roleCode=_unique("analyst"))
    await _grantTables(dbSession, ds, role=role, tables=["A_TABLE"])
    classes = [_cls("A", "A_TABLE"), _cls("B", "THBI.B_TABLE")]
    kept, disclosure = await applyTableAclRecallFilter(
        dbSession, classes, datasourceId=ds.id, userId=user.id,
    )
    assert [c.class_name for c in kept] == ["A"]
    assert disclosure == {"tableAclFiltered": 1, "tableAclSkipped": None}


async def test_full_access_grant_skips_table_filtering(dbSession: AsyncSession) -> None:
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    user, role = await _mkUser(dbSession, roleCode=_unique("analyst"))
    await _grantTables(dbSession, ds, role=role, tables=[None])  # 全表
    classes = [_cls("A", "A_TABLE"), _cls("B", "B_TABLE")]
    kept, disclosure = await applyTableAclRecallFilter(
        dbSession, classes, datasourceId=ds.id, userId=user.id,
    )
    assert [c.class_name for c in kept] == ["A", "B"]
    assert disclosure == {"tableAclFiltered": 0, "tableAclSkipped": None}


# ---------------------------------------------------------------------------
# 「未命中不被当作安全边界」—— 本层只是收敛候选集，越权仍由执行层拦
# ---------------------------------------------------------------------------


async def test_recall_filter_is_not_security_boundary_execution_guard_still_blocks(
    dbSession: AsyncSession,
) -> None:
    """召回层保留 ``A`` / 滤掉 ``B``，但**授权语义**不是这里给的：

    即使 ``B`` 以某种方式仍进入执行（例如 ``source_table`` 为空被保留、
    或授权集缓存陈旧），执行层守卫 ``assertTablesAllowed`` 照样 403 拒绝。
    """
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    user, role = await _mkUser(dbSession, roleCode=_unique("analyst"))
    await _grantTables(dbSession, ds, role=role, tables=["A_TABLE"])

    access = await getDataPermissionService().resolveEffective(
        dbSession, user_id=user.id, datasource_id=ds.id,
    )
    kept, dropped = filterClassesByAuthorizedTables(
        [_cls("A", "A_TABLE"), _cls("B", "B_TABLE")],
        access.tables,
        fullAccess=access.fullAccess,
    )
    assert [c.class_name for c in kept] == ["A"]
    assert dropped == ["B_TABLE"]

    # 召回滤掉只是「不在候选集」；执行层对 B 的真实引用仍然拒绝。
    roleCodes = (role.code,)
    with _scope(
        RequestScope(scope_kind="user", user_id=user.id, role_codes=roleCodes)
    ), pytest.raises(TableAccessDenied):
        await assertTablesAllowed(
            session=dbSession, datasourceId=ds.id, sql="SELECT * FROM B_TABLE"
        )
    # 授权表 A 在执行层放行（对照：守卫才是判定授权的地方）。
    with _scope(
        RequestScope(scope_kind="user", user_id=user.id, role_codes=roleCodes)
    ):
        await assertTablesAllowed(
            session=dbSession, datasourceId=ds.id, sql="SELECT * FROM A_TABLE"
        )


# ---------------------------------------------------------------------------
# 披露字段 wire 契约（ClassRecallInfo）
# ---------------------------------------------------------------------------


def test_class_recall_info_table_acl_fields_default_and_serialize() -> None:
    from app.domain.schemas import ClassRecallInfo

    neutral = ClassRecallInfo(mode="recall")
    assert neutral.tableAclFiltered == 0
    assert neutral.tableAclSkipped is None

    payload = ClassRecallInfo(
        mode="expanded", tableAclFiltered=2, tableAclSkipped="acl_unavailable",
    ).model_dump(by_alias=True)
    assert payload["tableAclFiltered"] == 2
    assert payload["tableAclSkipped"] == "acl_unavailable"


async def test_zero_grants_filters_all_table_bearing_classes(
    dbSession: AsyncSession,
) -> None:
    """开关开 + 有身份 + **零授权行** ⇒ 所有带表类被滤光、空 source_table 类保留。

    这是「全滤」与「不启用过滤」最容易混淆的一档：fullAccess=False 且授权集
    为空 ⇒ 候选集只剩无法判定的类（复审 M3 —— 回归时最容易悄悄翻转的边界）。
    """
    ds = await _mkDataSource(dbSession, tableAclEnabled=True)
    user, _ = await _mkUser(dbSession, roleCode=_unique("analyst"))
    classes = [
        _cls("A", "A_TABLE"),
        _cls("B", "THBI.B_TABLE"),
        _cls("NO_TABLE", ""),
    ]
    kept, disclosure = await applyTableAclRecallFilter(
        dbSession, classes, datasourceId=ds.id, userId=user.id,
    )
    assert [c.class_name for c in kept] == ["NO_TABLE"]
    assert disclosure == {"tableAclFiltered": 2, "tableAclSkipped": None}


# ---------------------------------------------------------------------------
# asset 模式（P0-09 T02 修复：旧实现只读 legacy 授权集 ⇒ asset 源上把候选类全滤掉）
# ---------------------------------------------------------------------------


def _assetKeyOf(*, owner: str, name: str, database: str = "qa_metadata_test") -> str:
    return canonicalAssetKey(
        AssetKey(
            datasourceId=0,
            database=database,
            owner=owner,
            objectType="UNKNOWN",
            name=name,
        )
    )


def test_filterClassesByAssetKeys_matches_owner_and_name() -> None:
    classes = [
        _cls("A", "PURCHASE.ORDER_DETAIL"),
        _cls("B", "FINANCE.ORDER_DETAIL"),
        _cls("C", "ORDER_DETAIL"),          # 无 owner ⇒ 按同名放行（召回层收窄）
        _cls("D", None),                    # 无法判定 ⇒ 保留
    ]
    kept, dropped = filterClassesByAssetKeys(
        classes,
        frozenset({_assetKeyOf(owner="PURCHASE", name="ORDER_DETAIL")}),
    )
    assert [c.class_name for c in kept] == ["A", "C", "D"]
    assert dropped == ["FINANCE.ORDER_DETAIL"]


async def test_asset_mode_filters_candidates_by_asset_grants(
    dbSession: AsyncSession,
) -> None:
    """asset 源只授权 PURCHASE.ORDER_DETAIL ⇒ FINANCE 同名类被收敛掉。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=True, assetMode="asset")
    user, role = await _mkUser(dbSession, roleCode=_unique("asset-analyst"))
    dbSession.add(
        DataPermissionAssetGrant(
            subject_type=GrantSubjectType.ROLE.value,
            subject_id=role.id,
            datasource_id=ds.id,
            asset_key=_assetKeyOf(owner="PURCHASE", name="ORDER_DETAIL"),
            object_type="UNKNOWN",
            owner_name="PURCHASE",
            object_name="ORDER_DETAIL",
        )
    )
    await dbSession.commit()

    classes = [
        _cls("A", "PURCHASE.ORDER_DETAIL"),
        _cls("B", "FINANCE.ORDER_DETAIL"),
    ]
    kept, disclosure = await applyTableAclRecallFilter(
        dbSession, classes, datasourceId=ds.id, userId=user.id,
    )

    assert [c.class_name for c in kept] == ["A"]
    assert disclosure["tableAclFiltered"] == 1


async def test_asset_mode_full_access_keeps_all(dbSession: AsyncSession) -> None:
    """asset 全表授权（asset_key IS NULL）⇒ 不收敛候选类。"""
    ds = await _mkDataSource(dbSession, tableAclEnabled=True, assetMode="asset")
    user, role = await _mkUser(dbSession, roleCode=_unique("asset-admin"))
    dbSession.add(
        DataPermissionAssetGrant(
            subject_type=GrantSubjectType.ROLE.value,
            subject_id=role.id,
            datasource_id=ds.id,
            asset_key=None,
            object_type="UNKNOWN",
            owner_name=None,
            object_name=None,
        )
    )
    await dbSession.commit()

    classes = [_cls("A", "PURCHASE.ORDER_DETAIL"), _cls("B", "FINANCE.ORDER_DETAIL")]
    kept, disclosure = await applyTableAclRecallFilter(
        dbSession, classes, datasourceId=ds.id, userId=user.id,
    )

    assert [c.class_name for c in kept] == ["A", "B"]
    assert disclosure["tableAclFiltered"] == 0
