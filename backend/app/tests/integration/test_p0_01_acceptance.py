"""P0-01 统一数据权限验收（任务书 §5 的 C01–C06）。

覆盖的 6 个必测场景：

======  ==========================================  ====================================
编号    场景                                          本文件用例
======  ==========================================  ====================================
C01     仅授权 PURCHASE.ORDER_DETAIL → FINANCE      ``test_c01_same_name_other_owner_denied``
        同名表拒绝
C02     计划源 A、执行源 B → 不触发数据库调用      ``test_c02_plan_source_mismatch_denies``
C03     同一供应商两名采购员 → 仅汇总本人可见订单    ``test_c03_row_predicate_scopes_buyer``
C04     授权表再关联未授权表 → 拒绝整条查询         ``test_c04_join_with_unauthorized_denied``
C05     缺失调度身份 → 不执行且产生告警             ``test_c05_schedule_without_identity_skips``
C06     权威元数据不可用 → 受控失败，无数据         ``test_c06_metadata_unavailable_fails_closed``
======  ==========================================  ====================================

## 测试纪律

- 真实 PostgreSQL（``TEST_DATABASE_URL``）+ 真实 ``execute_read_only`` 漏斗；
- **每个用例独立跑**（本仓硬规则：多文件同批跑会互相干扰）；
- 计数类断言相对基线（integration conftest 每用例 TRUNCATE 全库）。
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.exceptions import TableAccessDenied, TableAclUnavailable
from app.domain.models import (
    AgentDefinition,
    AgentSchedule,
    DataPermissionAssetGrant,
    DataPermissionGrant,
    DataSource,
    Organization,
    Role,
    SchemaCache,
    User,
    UserOrganization,
    UserRole,
)
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.services.data_asset_key import canonicalAssetKey, foldIdentifier
from app.services.data_permission_asset_service import resolveEffectiveAssets
from app.services.data_permission_contract import AccessRequest, SubjectRef
from app.services.data_permission_resolver import resolveAssetDecision

pytestmark = pytest.mark.asyncio


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


async def _mkDatasource(
    session: AsyncSession,
    *,
    name: str,
    dsType: DataSourceType = DataSourceType.POSTGRESQL,
    database: str = "SALES",
    username: str = "APPUSER",
    tableAclEnabled: bool = True,
    assetMode: str = "asset",
    visibleRoles: str | None = None,
) -> DataSource:
    """建一个数据源（不建连接 —— 本文件只验证判定层，不连真实业务库）。"""
    ds = DataSource(
        name=name,
        type=dsType,
        host="unused.invalid",
        port=1521,
        database_name=database,
        username=username,
        password_encrypted="encrypted-placeholder",
        is_active=True,
        table_acl_enabled=tableAclEnabled,
        table_acl_asset_mode=assetMode,
        visible_roles=visibleRoles,
    )
    session.add(ds)
    await session.commit()
    await session.refresh(ds)
    return ds


async def _seedCatalog(
    session: AsyncSession,
    *,
    datasourceId: int,
    rows: list[tuple[str, str, list[str]]],
) -> None:
    """写 ``schema_cache``（权威目录）。

    Args:
        rows: ``(schema_name, owner, [表名, ...])`` 列表；每个 owner 一行。
    """
    for schemaName, owner, tables in rows:
        session.add(
            SchemaCache(
                datasource_id=datasourceId,
                schema_name=schemaName,
                schema_data=[
                    {
                        "table_name": table,
                        "owner": owner,
                        "columns": [{"column_name": "ID"}],
                    }
                    for table in tables
                ],
                schema_version="v-test",
            )
        )
    await session.commit()


async def _mkUser(
    session: AsyncSession,
    *,
    roleCode: str | None = None,
    orgCode: str | None = None,
    username: str | None = None,
) -> tuple[User, Role | None, Organization | None]:
    user = User(
        username=username or _unique("p001-user"),
        display_name="p001 user",
    )
    session.add(user)
    await session.flush()
    role = None
    org = None
    if roleCode is not None:
        role = Role(code=roleCode, name=roleCode)
        session.add(role)
        await session.flush()
        session.add(UserRole(user_id=user.id, role_id=role.id))
    if orgCode is not None:
        org = Organization(code=orgCode, name=orgCode)
        session.add(org)
        await session.flush()
        session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    await session.commit()
    await session.refresh(user)
    return user, role, org


def _assetKey(
    *,
    datasourceId: int,
    owner: str,
    name: str,
    database: str = "SALES",
    objectType: str = "UNKNOWN",
) -> str:
    """构造资产键规范串（与 ``data_asset_key.canonicalAssetKey`` 同口径）。"""
    from app.services.data_asset_key import AssetKey

    return canonicalAssetKey(
        AssetKey(
            datasourceId=datasourceId,
            database=database,
            owner=owner,
            objectType=objectType,
            name=name,
        )
    )


async def _grantAsset(
    session: AsyncSession,
    *,
    datasourceId: int,
    subjectType: str,
    subjectId: int,
    owner: str,
    name: str,
    database: str = "SALES",
    objectType: str = "UNKNOWN",
    rowPredicate: dict[str, Any] | None = None,
    allowedColumns: list[str] | None = None,
) -> None:
    """写一条结构化资产授权。"""
    session.add(
        DataPermissionAssetGrant(
            subject_type=subjectType,
            subject_id=subjectId,
            datasource_id=datasourceId,
            asset_key=_assetKey(
                datasourceId=datasourceId,
                owner=owner,
                name=name,
                database=database,
                objectType=objectType,
            ),
            object_type=objectType,
            owner_name=owner,
            object_name=name,
            row_predicate=rowPredicate,
            allowed_columns=allowedColumns,
        )
    )
    await session.commit()


@contextmanager
def _userScope(
    *,
    userId: int | None,
    roleCodes: tuple[str, ...] = (),
    roleIds: tuple[int, ...] = (),
    organizationIds: tuple[int, ...] = (),
    datasourceId: int | None = None,
    application: str = "chat",
    username: str = "",
) -> Iterator[None]:
    """模拟 HTTP 依赖写入的 user 作用域。"""
    token = setScope(
        RequestScope(
            scope_kind="user",
            user_id=userId,
            role_codes=roleCodes,
            role_ids=roleIds,
            organization_ids=organizationIds,
            datasource_id=datasourceId,
            application=application,
            username=username,
        )
    )
    try:
        yield
    finally:
        resetScope(token)


def _subjectOf(
    user: User,
    *,
    roleIds: tuple[int, ...] = (),
    organizationIds: tuple[int, ...] = (),
    roleCodes: tuple[str, ...] = (),
) -> SubjectRef:
    return SubjectRef(
        userId=user.id,
        roleCodes=frozenset(roleCodes),
        roleIds=frozenset(roleIds),
        organizationIds=frozenset(organizationIds),
    )


# ---------------------------------------------------------------------------
# C01：仅授权 PURCHASE.ORDER_DETAIL → FINANCE 同名表拒绝
# ---------------------------------------------------------------------------


async def test_c01_same_name_other_owner_denied(dbSession: AsyncSession) -> None:
    """C01：授权 PURCHASE.ORDER_DETAIL 后，引用 FINANCE.ORDER_DETAIL 必须被拒。

    **旧裸名口径下这是漏权**：``normalizeTableName`` 抹掉 owner ⇒ 两个引用都
    归一成 ``ORDER_DETAIL`` ⇒ FINANCE 表被连带放行。结构化资产键按 owner 区分
    ⇒ 只放行被授权的那个 owner。

    用 Oracle 方言（owner 与未加引号标识符均大写 ⇒ 与 ``schema_cache`` 的
    字面拼写一致）。
    """
    ds = await _mkDatasource(
        dbSession,
        name=_unique("c01-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
    )
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[
            ("PURCHASE", "PURCHASE", ["ORDER_DETAIL"]),
            ("FINANCE", "FINANCE", ["ORDER_DETAIL"]),
        ],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("c01-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="PURCHASE",
        name="ORDER_DETAIL",
        database="THBI",
    )

    subject = _subjectOf(user, roleIds=(role.id,), roleCodes=(role.code,))
    request = AccessRequest(
        subject=subject,
        application="chat",
        plannedDatasourceId=ds.id,
        executionDatasourceId=ds.id,
    )

    allowed = await resolveAssetDecision(
        dbSession,
        request=request,
        datasource=ds,
        sql="SELECT ID FROM PURCHASE.ORDER_DETAIL",
        subject=subject,
    )
    assert allowed.decision.allowed, allowed.decision.reasonDetail
    assert len(allowed.referencedAssets) == 1

    denied = await resolveAssetDecision(
        dbSession,
        request=request,
        datasource=ds,
        sql="SELECT ID FROM FINANCE.ORDER_DETAIL",
        subject=subject,
    )
    assert denied.decision.allowed is False
    assert denied.decision.reasonCode == "DENIED_TABLE"


async def test_c01_unqualified_reference_resolves_to_granted_owner(
    dbSession: AsyncSession,
) -> None:
    """C01 补充：未加引号（无 owner）的引用按连接身份所在 owner 解析。

    Oracle 未加引号的标识符解析到**当前用户**的 schema ⇒ 授权 PURCHASE 时
    未限定引用命中 PURCHASE.ORDER_DETAIL。
    """
    ds = await _mkDatasource(
        dbSession,
        name=_unique("c01b-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="PURCHASE",
    )
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[
            ("PURCHASE", "PURCHASE", ["ORDER_DETAIL"]),
            ("FINANCE", "FINANCE", ["ORDER_DETAIL"]),
        ],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("c01b-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="PURCHASE",
        name="ORDER_DETAIL",
        database="THBI",
    )
    subject = _subjectOf(user, roleIds=(role.id,), roleCodes=(role.code,))
    request = AccessRequest(
        subject=subject,
        application="chat",
        plannedDatasourceId=ds.id,
        executionDatasourceId=ds.id,
    )
    outcome = await resolveAssetDecision(
        dbSession,
        request=request,
        datasource=ds,
        sql="SELECT ID FROM ORDER_DETAIL",
        subject=subject,
    )
    assert outcome.decision.allowed, outcome.decision.reasonDetail


async def test_c01_ambiguous_reference_is_rejected_not_expanded(
    dbSession: AsyncSession,
) -> None:
    """C01 补充：无法唯一解析的引用 ⇒ 拒绝（**不**随便挑一个 owner 放行）。"""
    ds = await _mkDatasource(
        dbSession,
        name=_unique("c01c-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="UNKNOWN_USER",
    )
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[
            ("PURCHASE", "PURCHASE", ["ORDER_DETAIL"]),
            ("FINANCE", "FINANCE", ["ORDER_DETAIL"]),
        ],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("c01c-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="PURCHASE",
        name="ORDER_DETAIL",
        database="THBI",
    )
    subject = _subjectOf(user, roleIds=(role.id,), roleCodes=(role.code,))
    request = AccessRequest(
        subject=subject,
        application="chat",
        plannedDatasourceId=ds.id,
        executionDatasourceId=ds.id,
    )
    outcome = await resolveAssetDecision(
        dbSession,
        request=request,
        datasource=ds,
        sql="SELECT ID FROM ORDER_DETAIL",
        subject=subject,
    )
    assert outcome.decision.allowed is False
    assert outcome.decision.reasonCode == "DENIED_TABLE"
    assert outcome.unresolved == ("ORDER_DETAIL",)


# ---------------------------------------------------------------------------
# C02：计划源 A、执行源 B → 不触发数据库调用
# ---------------------------------------------------------------------------


async def test_c02_plan_source_mismatch_denies(dbSession: AsyncSession) -> None:
    """C02：计划源 ≠ 执行源 ⇒ 拒绝，且**不**执行任何业务查询。"""
    ds = await _mkDatasource(dbSession, name=_unique("c02-ds"))
    user, _, _ = await _mkUser(dbSession)
    subject = _subjectOf(user)

    outcome = await resolveAssetDecision(
        dbSession,
        request=AccessRequest(
            subject=subject,
            application="chat",
            plannedDatasourceId=ds.id + 999,  # 计划源 A
            executionDatasourceId=ds.id,  # 执行源 B
        ),
        datasource=ds,
        sql="SELECT ID FROM ORDER_DETAIL",
        subject=subject,
    )
    assert outcome.decision.allowed is False
    assert outcome.decision.reasonCode == "DENIED_PLAN_SOURCE_MISMATCH"
    # 判定在读取授权前就短路 ⇒ 无授权读取、无业务查询。
    assert outcome.referencedAssets == frozenset()


async def test_c02_missing_plan_source_denies(dbSession: AsyncSession) -> None:
    """C02 补充：计划源缺失 ⇒ 拒绝（无法确定目标源）。"""
    ds = await _mkDatasource(dbSession, name=_unique("c02b-ds"))
    user, _, _ = await _mkUser(dbSession)
    subject = _subjectOf(user)

    outcome = await resolveAssetDecision(
        dbSession,
        request=AccessRequest(
            subject=subject,
            application="chat",
            plannedDatasourceId=None,
            executionDatasourceId=ds.id,
        ),
        datasource=ds,
        sql="SELECT ID FROM ORDER_DETAIL",
        subject=subject,
    )
    assert outcome.decision.allowed is False
    assert outcome.decision.reasonCode == "DENIED_PLAN_SOURCE_MISMATCH"


async def test_c02_guard_blocks_mismatched_execution_source(
    dbSession: AsyncSession,
) -> None:
    """C02 补充：执行层守卫在 ``scope.datasource_id`` 与执行源不一致时 fail-closed。

    这是「底层查询调用 0 次」的直接证据：守卫在**连接业务库之前**抛错。
    """
    from app.services.data_access_guard import assertTablesAllowed

    ds = await _mkDatasource(dbSession, name=_unique("c02c-ds"))
    user, _, _ = await _mkUser(dbSession)
    otherDs = await _mkDatasource(dbSession, name=_unique("c02c-other"))

    with _userScope(userId=user.id, datasourceId=ds.id):
        with pytest.raises(TableAclUnavailable):
            await assertTablesAllowed(
                session=dbSession,
                datasourceId=otherDs.id,
                sql="SELECT 1",
            )


# ---------------------------------------------------------------------------
# C03：同一供应商两名采购员 → 仅汇总本人可见订单
# ---------------------------------------------------------------------------


async def test_c03_row_predicate_scopes_buyer(dbSession: AsyncSession) -> None:
    """C03：行级谓词把两个采购员的数据集隔开，各自只汇总本人可见订单。

    - 两个采购员同属一个供应商，但订单不同；
    - 授权带 ``row_predicate``（``source=SELF`` ⇒ 值取当前主体的用户名）；
    - 断言：各自的有效授权都带自己的谓词值，且**互不重叠**。
    """
    ds = await _mkDatasource(
        dbSession,
        name=_unique("c03-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
    )
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("THBI", "THBI", ["PURCHASE_ORDER", "PURCHASE_ORDER_LINES"])],
    )
    buyerA, _, _ = await _mkUser(dbSession, username="BUYER_A")
    buyerB, _, _ = await _mkUser(dbSession, username="BUYER_B")

    # 授权挂在**各自的用户**主体上（行谓词按人绑定 ⇒ 两条授权行各自独立）。
    for buyer in (buyerA, buyerB):
        for table in ("PURCHASE_ORDER", "PURCHASE_ORDER_LINES"):
            await _grantAsset(
                dbSession,
                datasourceId=ds.id,
                subjectType=GrantSubjectType.USER.value,
                subjectId=buyer.id,
                owner="THBI",
                name=table,
                database="THBI",
                rowPredicate={
                    "column": "BUYER_CODE",
                    "operator": "EQ",
                    "values": [buyer.username],
                    "source": "SELF",
                },
            )

    accessA = await resolveEffectiveAssets(
        dbSession,
        user_id=buyerA.id,
        datasource_id=ds.id,
        username=buyerA.username,
    )
    accessB = await resolveEffectiveAssets(
        dbSession,
        user_id=buyerB.id,
        datasource_id=ds.id,
        username=buyerB.username,
    )

    key = _assetKey(
        datasourceId=ds.id, owner="THBI", name="PURCHASE_ORDER", database="THBI"
    )
    predicatesA = accessA.rowPredicates.get(key, ())
    predicatesB = accessB.rowPredicates.get(key, ())
    assert len(predicatesA) == 1 and len(predicatesB) == 1
    assert predicatesA[0].column == "BUYER_CODE"
    assert predicatesA[0].values == ("BUYER_A",)
    assert predicatesB[0].values == ("BUYER_B",)
    # 两个采购员看到的行集合不重叠（谓词值不同）。
    assert not set(predicatesA[0].values) & set(predicatesB[0].values)


async def test_c03_row_predicate_rejects_free_sql_fragment(
    dbSession: AsyncSession,
) -> None:
    """C03 补充：行谓词只接受「列名 + 绑定值」；自由 SQL 片段被丢弃。

    自由片段会被拼进用户可控的查询 ⇒ 等于开 SQL 注入面 ⇒ 契约层拒绝。
    """
    ds = await _mkDatasource(
        dbSession,
        name=_unique("c03b-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("c03b-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="PURCHASE",
        name="ORDER_DETAIL",
        database="THBI",
        rowPredicate={
            "column": "1=1 OR 1=1",
            "operator": "EQ",
            "values": ["x"],
        },
    )
    access = await resolveEffectiveAssets(
        dbSession,
        user_id=user.id,
        datasource_id=ds.id,
        username=user.username,
    )
    key = _assetKey(
        datasourceId=ds.id, owner="PURCHASE", name="ORDER_DETAIL", database="THBI"
    )
    assert access.rowPredicates.get(key, ()) == ()


async def test_c03_unbindable_row_predicate_denies_asset(
    dbSession: AsyncSession,
) -> None:
    """C03 补充：**谓词声明了却绑不上** ⇒ 整条授权不生效（fail-closed）。

    典型场景：授权行的 ``row_predicate`` 是 ``source=SELF``（值应取当前主体
    用户名），但解析时拿不到 ``username``（例如调度 run 的作用域只带了
    user_id + role_codes）。

    ⚠️ 此前实现是「丢弃谓词、保留授权」⇒ 用户**能看到整张表**而不是只看本人行
    —— 这是 fail-open，比直接拒绝危险得多。任务书原则「歧义不扩权」：
    绑不上就不授权（2026-12-12 复审发现并修）。
    """
    ds = await _mkDatasource(
        dbSession,
        name=_unique("c03c-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("c03c-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="PURCHASE",
        name="ORDER_DETAIL",
        database="THBI",
        rowPredicate={
            "column": "BUYER_CODE",
            "operator": "EQ",
            "values": ["BUYER_A"],
            "source": "SELF",
        },
    )
    key = _assetKey(
        datasourceId=ds.id, owner="PURCHASE", name="ORDER_DETAIL", database="THBI"
    )

    # ① 缺 username（调度作用域）⇒ 该资产**不授权**
    unresolved = await resolveEffectiveAssets(
        dbSession,
        user_id=user.id,
        datasource_id=ds.id,
        username="",
    )
    assert key not in unresolved.assets, (
        "谓词绑不上时必须拒绝该资产 —— 否则退化成「无行限制的全表读」"
    )

    # ② 有 username ⇒ 正常授权且带谓词（对照组，证明不是把所有授权都砍掉）
    resolved = await resolveEffectiveAssets(
        dbSession,
        user_id=user.id,
        datasource_id=ds.id,
        username="BUYER_A",
    )
    assert key in resolved.assets
    assert [p.values for p in resolved.rowPredicates.get(key, ())] == [("BUYER_A",)]


# ---------------------------------------------------------------------------
# C04：授权表再关联未授权表 → 拒绝整条查询
# ---------------------------------------------------------------------------


async def test_c04_join_with_unauthorized_denied(dbSession: AsyncSession) -> None:
    """C04：SQL 关联了未授权表 ⇒ **整条**查询被拒（不是只滤掉那一列）。"""
    ds = await _mkDatasource(
        dbSession,
        name=_unique("c04-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
    )
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("PURCHASE", "PURCHASE", ["ORDER_DETAIL", "SUPPLIER"])],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("c04-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="PURCHASE",
        name="ORDER_DETAIL",
        database="THBI",
    )
    subject = _subjectOf(user, roleIds=(role.id,), roleCodes=(role.code,))
    request = AccessRequest(
        subject=subject,
        application="chat",
        plannedDatasourceId=ds.id,
        executionDatasourceId=ds.id,
    )

    outcome = await resolveAssetDecision(
        dbSession,
        request=request,
        datasource=ds,
        sql=(
            "SELECT o.ID FROM ORDER_DETAIL o "
            "JOIN SUPPLIER s ON s.ID = o.SUPPLIER_ID"
        ),
        subject=subject,
    )
    assert outcome.decision.allowed is False
    assert outcome.decision.reasonCode == "DENIED_TABLE"
    # 两个表都被解析出来（⇒ 拒绝针对整条查询，不是漏解析）。
    assert len(outcome.referencedAssets) == 2


async def test_c04_union_branch_unauthorized_denied(
    dbSession: AsyncSession,
) -> None:
    """C04 补充：UNION 各分支都要核对（一个分支未授权 ⇒ 整条拒绝）。"""
    ds = await _mkDatasource(
        dbSession,
        name=_unique("c04b-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
    )
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("PURCHASE", "PURCHASE", ["ORDER_DETAIL", "ORDER_AUDIT"])],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("c04b-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="PURCHASE",
        name="ORDER_DETAIL",
        database="THBI",
    )
    subject = _subjectOf(user, roleIds=(role.id,), roleCodes=(role.code,))
    request = AccessRequest(
        subject=subject,
        application="chat",
        plannedDatasourceId=ds.id,
        executionDatasourceId=ds.id,
    )
    outcome = await resolveAssetDecision(
        dbSession,
        request=request,
        datasource=ds,
        sql="SELECT ID FROM ORDER_DETAIL UNION ALL SELECT ID FROM ORDER_AUDIT",
        subject=subject,
    )
    assert outcome.decision.allowed is False
    assert len(outcome.referencedAssets) == 2


# ---------------------------------------------------------------------------
# C05：缺失调度身份 → 不执行且产生告警
# ---------------------------------------------------------------------------


async def test_c05_schedule_without_identity_skips(
    dbSession: AsyncSession,
) -> None:
    """C05：调度缺执行身份 ⇒ **不执行**且留下可查的错误运行记录（告警）。"""
    from app.domain.enums import (
        AgentResponseLatency,
        AgentStatus,
        AgentTriggerType,
    )
    from app.services.agent_scheduler_service import AgentSchedulerService

    agent = AgentDefinition(
        agent_code=_unique("C05_AGENT"),
        agent_name="C05 调度身份缺失",
        trigger_type=AgentTriggerType.SCHEDULED,
        response_latency=AgentResponseLatency.BATCH,
        data_domains=["PROCUREMENT"],
        data_layers=["FEATURE"],
        status=AgentStatus.ACTIVE,
        version="v1.0",
        owner="someone",
    )
    dbSession.add(agent)
    await dbSession.flush()
    schedule = AgentSchedule(
        agent_id=agent.id,
        cron_expression="0 9 * * *",
        params={"input": "x"},
        is_active=True,
        next_run_at=_now() - timedelta(minutes=1),
        user_id=None,  # ⚠️ 缺执行身份
    )
    dbSession.add(schedule)
    await dbSession.commit()
    await dbSession.refresh(schedule)

    runtime = _RecordingRuntime()
    service = AgentSchedulerService(runtime=runtime)  # type: ignore[arg-type]
    log = await service.runSchedule(dbSession, schedule, _now())

    assert runtime.calls == [], "缺执行身份时不得执行 Agent"
    assert log is not None
    assert log.status == "error"
    assert "身份" in (log.error or "")


class _RecordingRuntime:
    """假运行时：记录调用（断言「未执行」用）。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def run(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append({"args": args, "kwargs": kwargs})
        return Any_Result()


class Any_Result:
    """最小运行结果替身。"""

    answer = "ok"
    tokens_used = 0
    cost = Decimal("0")


def _now() -> datetime:
    """固定「现在」（C05 用例的调度时钟）。"""
    return datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


# ---------------------------------------------------------------------------
# C06：权威元数据不可用 → 受控失败，无数据
# ---------------------------------------------------------------------------


async def test_c06_metadata_unavailable_fails_closed(
    dbSession: AsyncSession,
) -> None:
    """C06：无权威目录（schema_cache 缺失）⇒ 受控失败，**不是**放行。

    「目录缺失」意味着无法判断 SQL 引用的是哪张表 ⇒ 无法可靠施加策略 ⇒ 拒绝。
    """
    ds = await _mkDatasource(
        dbSession,
        name=_unique("c06-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("c06-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="PURCHASE",
        name="ORDER_DETAIL",
        database="THBI",
    )
    subject = _subjectOf(user, roleIds=(role.id,), roleCodes=(role.code,))
    request = AccessRequest(
        subject=subject,
        application="chat",
        plannedDatasourceId=ds.id,
        executionDatasourceId=ds.id,
    )
    outcome = await resolveAssetDecision(
        dbSession,
        request=request,
        datasource=ds,
        sql="SELECT ID FROM ORDER_DETAIL",
        subject=subject,
    )
    assert outcome.decision.allowed is False
    assert outcome.decision.reasonCode == "ERROR_METADATA_UNAVAILABLE"
    assert outcome.catalogMissing is True


async def test_c06_guard_raises_controlled_error_not_403(
    dbSession: AsyncSession,
) -> None:
    """C06 补充：守卫把「元数据不可用」映射成 503（``TableAclUnavailable``）。

    系统故障必须与「无权限」区分开 ⇒ 否则运维会把它误当成用户问题。
    """
    from app.services.data_access_guard import assertTablesAllowed

    ds = await _mkDatasource(
        dbSession,
        name=_unique("c06b-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("c06b-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="PURCHASE",
        name="ORDER_DETAIL",
        database="THBI",
    )
    with _userScope(userId=user.id, roleIds=(role.id,), roleCodes=(role.code,)):
        with pytest.raises(TableAclUnavailable):
            await assertTablesAllowed(
                session=dbSession,
                datasourceId=ds.id,
                sql="SELECT ID FROM ORDER_DETAIL",
            )


# ---------------------------------------------------------------------------
# 补充：折叠口径（引号敏感）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fold_identifier_respects_quoting_and_dialect() -> None:
    """引用侧折叠：PG 未加引号→小写；Oracle→大写；加引号⇒原样。"""
    assert foldIdentifier("MyTable", quoted=False, dialect="postgres") == "mytable"
    assert foldIdentifier("MyTable", quoted=True, dialect="postgres") == "MyTable"
    assert foldIdentifier("MyTable", quoted=False, dialect="oracle") == "MYTABLE"
    assert foldIdentifier("MyTable", quoted=True, dialect="oracle") == "MyTable"


# ---------------------------------------------------------------------------
# T04：迁移落库的资产键必须与判定核心同口径（database 段）
# ---------------------------------------------------------------------------


async def test_t04_backfill_apply_key_matches_resolver_database(
    dbSession: AsyncSession,
) -> None:
    """旧裸名 apply 落库的资产键必须带数据源 database 段，否则新口径永不命中。

    ``resolveAssetDecision`` 用 ``datasource.database_name`` 构造完整键；
    迁移 CLI 若写 ``database=""`` ⇒ resolved 的授权落库后仍被判定拒绝。
    """
    from scripts.p0_01_asset_key_backfill import _applyPlan, _buildPlan

    ds = await _mkDatasource(
        dbSession,
        name=_unique("t04-db-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
    )
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("PURCHASE", "PURCHASE", ["ORDER_DETAIL"])],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("t04-db-role"))
    assert role is not None
    dbSession.add(
        DataPermissionGrant(
            subject_type=GrantSubjectType.ROLE.value,
            subject_id=role.id,
            datasource_id=ds.id,
            table_name="ORDER_DETAIL",
        )
    )
    await dbSession.commit()

    plan = await _buildPlan(dbSession, datasourceId=ds.id)
    assert plan.resolvedCount == 1
    counts = await _applyPlan(dbSession, plan)
    assert counts["grants"] == 1

    subject = _subjectOf(user, roleIds=(role.id,), roleCodes=(role.code,))
    request = AccessRequest(
        subject=subject,
        application="chat",
        plannedDatasourceId=ds.id,
        executionDatasourceId=ds.id,
    )
    outcome = await resolveAssetDecision(
        dbSession,
        request=request,
        datasource=ds,
        sql="SELECT ID FROM PURCHASE.ORDER_DETAIL",
        subject=subject,
    )
    assert outcome.decision.allowed, outcome.decision.reasonDetail


# ---------------------------------------------------------------------------
# T05：三个方言 × 合法 CTE / 嵌套 / 同名真实表 / 无效语法 / 未解析视图
# ---------------------------------------------------------------------------

_T05_DIALECTS = [
    pytest.param(
        DataSourceType.ORACLE, "PURCHASE", "ORDER_DETAIL", "FINANCE", "V_ORDER_DETAIL",
        "THBI", "APPUSER", id="oracle",
    ),
    pytest.param(
        DataSourceType.POSTGRESQL, "purchase", "order_detail", "finance", "v_order_detail",
        "SALES", "appuser", id="postgresql",
    ),
    pytest.param(
        DataSourceType.MYSQL, "purchasedb", "order_detail", "financedb", "v_order_detail",
        "SALES", "appuser", id="mysql",
    ),
]


@pytest.mark.parametrize(
    ("dsType", "owner", "table", "otherOwner", "viewName", "database", "username"),
    _T05_DIALECTS,
)
async def test_t05_dialect_sql_shapes_and_unresolved_view(
    dbSession: AsyncSession,
    dsType: DataSourceType,
    owner: str,
    table: str,
    otherOwner: str,
    viewName: str,
    database: str,
    username: str,
) -> None:
    """T05：三种方言下合法 CTE/嵌套放行、同名真实表/无效语法/未解析视图拒绝。"""
    ds = await _mkDatasource(
        dbSession,
        name=_unique(f"t05-{dsType.value}"),
        dsType=dsType,
        database=database,
        username=username,
    )
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[
            (owner, owner, [table]),
            (otherOwner, otherOwner, [table]),
        ],
    )
    dbSession.add(
        SchemaCache(
            datasource_id=ds.id,
            schema_name="VIEWS",
            schema_data=[
                {
                    "table_name": viewName,
                    "owner": owner,
                    "object_type": "VIEW",
                    "columns": [{"column_name": "ID"}],
                }
            ],
            schema_version="v-test",
        )
    )
    await dbSession.commit()

    user, role, _ = await _mkUser(dbSession, roleCode=_unique(f"t05-{dsType.value}-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner=owner,
        name=table,
        database=database,
    )
    # 视图已授权但其基表依赖未被解析 ⇒ 仍必须拒绝（未解析视图 fail-closed）
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner=owner,
        name=viewName,
        database=database,
        objectType="VIEW",
    )
    subject = _subjectOf(user, roleIds=(role.id,), roleCodes=(role.code,))
    request = AccessRequest(
        subject=subject,
        application="chat",
        plannedDatasourceId=ds.id,
        executionDatasourceId=ds.id,
    )

    async def _decide(sql: str):
        return await resolveAssetDecision(
            dbSession,
            request=request,
            datasource=ds,
            sql=sql,
            subject=subject,
        )

    cte = await _decide(
        f"WITH t AS (SELECT ID FROM {owner}.{table}) SELECT ID FROM t"
    )
    assert cte.decision.allowed, cte.decision.reasonDetail

    nested = await _decide(
        f"SELECT * FROM (SELECT ID FROM {owner}.{table}) AS sub"
    )
    assert nested.decision.allowed, nested.decision.reasonDetail

    sameNameOtherOwner = await _decide(f"SELECT ID FROM {otherOwner}.{table}")
    assert sameNameOtherOwner.decision.allowed is False
    assert sameNameOtherOwner.decision.reasonCode == "DENIED_TABLE"

    unresolvedView = await _decide(f"SELECT ID FROM {owner}.{viewName}")
    assert unresolvedView.decision.allowed is False
    assert unresolvedView.decision.reasonCode == "DENIED_TABLE"

    with pytest.raises(TableAclUnavailable):
        await _decide("SELECT FROM WHERE (")


# ---------------------------------------------------------------------------
# T02：按启用状态统计调度身份（有效 / 缺失 / 停用 / 来源冲突）
# ---------------------------------------------------------------------------


async def test_t02_schedule_identity_audit_breakdown_and_source_conflict(
    dbSession: AsyncSession,
) -> None:
    """T02：审计按启用状态拆分，并识别「来源冲突」（user_id 与 agent.owner 指向不同启用用户）。"""
    from app.domain.enums import AgentResponseLatency, AgentStatus, AgentTriggerType
    from scripts.p0_01_schedule_identity_audit import _audit

    ownerB = User(username=_unique("OWNER_B"), display_name="OWNER_B")
    ownerA = User(username=_unique("OWNER_A"), display_name="OWNER_A")
    disabled = User(username=_unique("DISABLED"), display_name="DISABLED", enabled=False)
    dbSession.add_all([ownerB, ownerA, disabled])
    await dbSession.flush()

    agent = AgentDefinition(
        agent_code=_unique("T02_AGENT"),
        agent_name="T02 来源冲突",
        trigger_type=AgentTriggerType.SCHEDULED,
        response_latency=AgentResponseLatency.BATCH,
        data_domains=["PROCUREMENT"],
        data_layers=["FEATURE"],
        status=AgentStatus.ACTIVE,
        version="v1.0",
        owner=ownerB.username,  # agent.owner 是另一个启用用户名
    )
    dbSession.add(agent)
    await dbSession.flush()
    dbSession.add_all(
        [
            AgentSchedule(
                agent_id=agent.id, cron_expression="0 9 * * *", params={},
                is_active=True, user_id=ownerB.id,  # ok
            ),
            AgentSchedule(
                agent_id=agent.id, cron_expression="0 10 * * *", params={},
                is_active=True, user_id=ownerA.id,  # 来源冲突
            ),
            AgentSchedule(
                agent_id=agent.id, cron_expression="0 11 * * *", params={},
                is_active=True, user_id=None,  # 缺失
            ),
            AgentSchedule(
                agent_id=agent.id, cron_expression="0 12 * * *", params={},
                is_active=True, user_id=disabled.id,  # 停用
            ),
            AgentSchedule(
                agent_id=agent.id, cron_expression="0 13 * * *", params={},
                is_active=False, user_id=None,  # 停用调度 + 缺失身份
            ),
        ]
    )
    await dbSession.commit()

    report = await _audit(dbSession)
    assert report.okCount == 1
    assert report.conflictCount == 1
    assert report.nullCount == 2
    assert report.invalidCount == 1
    assert report.pendingCount == 3
    byActive = report.countsByActive()
    assert byActive["active"] == {
        "total": 4,
        "ok": 1,
        "nullIdentity": 1,
        "invalidUser": 1,
        "sourceConflict": 1,
        "pending": 2,
    }
    assert byActive["inactive"] == {
        "total": 1,
        "ok": 0,
        "nullIdentity": 1,
        "invalidUser": 0,
        "sourceConflict": 0,
        "pending": 1,
    }
