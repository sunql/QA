"""P0-01 §T07/T08 跨入口回放与灰度/恢复。

## 覆盖什么

- **T07 跨入口回放**：Chat / 导出 / Agent / MCP / 定时任务在**相同主体与策略
  版本**下，对同一 SQL 得到相同判定与拒绝码；授权主体（用户/角色/组织/组合）
  矩阵；策略服务不可用；执行源改变。
- **T07 关闭表级开关**：数据源 ``table_acl_enabled=false`` ⇒ 原有可见范围
  （L0 可见性）不变，本包**不得**收紧。
- **T08 灰度与恢复**：只在**一个**数据源上启用 asset 口径，另一源行为不变；
  切回 ``legacy`` 即恢复上一策略快照（回滚演练）。

⚠️ 本文件只验证**判定层**（不连真实业务库）：守卫在发起业务查询前抛错，
因此「越权拦截 100%」「底层查询 0 次」由异常点位置保证。
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import (
    AgentResponseLatency,
    AgentStatus,
    AgentTriggerType,
    DataSourceType,
    GrantSubjectType,
)
from app.domain.exceptions import (
    PermissionDeniedError,
    TableAccessDenied,
    TableAclUnavailable,
)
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
from app.services.data_access_guard import assertTablesAllowed
from app.services.data_asset_key import AssetKey, canonicalAssetKey
from app.services.data_permission_contract import AccessRequest, SubjectRef
from app.services.data_permission_resolver import resolveAssetDecision

pytestmark = pytest.mark.asyncio

#: 任务书 §T07 点名的五个入口面。
_ENTRIES: tuple[str, ...] = ("chat", "export", "agent", "mcp", "scheduler")

_DB = "THBI"


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


async def _mkDatasource(
    session: AsyncSession,
    *,
    name: str,
    dsType: DataSourceType = DataSourceType.ORACLE,
    database: str = _DB,
    username: str = "APPUSER",
    tableAclEnabled: bool = True,
    assetMode: str = "asset",
    visibleRoles: str | None = None,
) -> DataSource:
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
    enabled: bool = True,
    username: str | None = None,
) -> tuple[User, Role | None, Organization | None]:
    user = User(
        username=username or _unique("t07-user"),
        display_name="t07 user",
        enabled=enabled,
    )
    session.add(user)
    await session.flush()
    role = org = None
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


def _assetKey(*, datasourceId: int, owner: str, name: str, database: str = _DB) -> str:
    return canonicalAssetKey(
        AssetKey(
            datasourceId=datasourceId,
            database=database,
            owner=owner,
            objectType="UNKNOWN",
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
) -> None:
    session.add(
        DataPermissionAssetGrant(
            subject_type=subjectType,
            subject_id=subjectId,
            datasource_id=datasourceId,
            asset_key=_assetKey(
                datasourceId=datasourceId, owner=owner, name=name
            ),
            object_type="UNKNOWN",
            owner_name=owner,
            object_name=name,
        )
    )
    await session.commit()


async def _grantLegacy(
    session: AsyncSession,
    *,
    datasourceId: int,
    subjectType: str,
    subjectId: int,
    tableName: str | None,
) -> None:
    session.add(
        DataPermissionGrant(
            subject_type=subjectType,
            subject_id=subjectId,
            datasource_id=datasourceId,
            table_name=tableName,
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


async def _decide(
    session: AsyncSession,
    *,
    datasource: DataSource,
    subject: SubjectRef,
    sql: str,
    application: str,
    plannedDatasourceId: int | None,
    executionDatasourceId: int | None,
    username: str = "",
) -> Any:
    return await resolveAssetDecision(
        session,
        request=AccessRequest(
            subject=subject,
            application=application,
            plannedDatasourceId=plannedDatasourceId,
            executionDatasourceId=executionDatasourceId,
        ),
        datasource=datasource,
        sql=sql,
        subject=subject,
        username=username,
    )


# ---------------------------------------------------------------------------
# T07：跨入口判定一致性（相同主体 + 相同策略版本）
# ---------------------------------------------------------------------------


async def test_t07_cross_entry_decision_and_reason_parity(
    dbSession: AsyncSession,
) -> None:
    """五个入口面对同一 SQL 的判定、拒绝码、策略版本必须完全一致。

    同一 ``subject``、同一数据源、同一授权 ⇒ 入口面（``application``）只影响
    审计，不得影响判定结果。策略版本只由「数据源 + 资产 + 策略」算出 ⇒ 也必须
    一致（P0-07 的缓存键据此跨入口复用）。
    """
    ds = await _mkDatasource(dbSession, name=_unique("t07-parity"))
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("THBI", "THBI", ["PURCHASE_ORDER", "SECRET_TABLE"])],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("t07-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="THBI",
        name="PURCHASE_ORDER",
    )
    subject = SubjectRef(
        userId=user.id,
        roleCodes=frozenset({role.code}),
        roleIds=frozenset({role.id}),
    )

    perEntry: dict[str, tuple[str, str, str]] = {}
    for entry in _ENTRIES:
        allowed = await _decide(
            dbSession,
            datasource=ds,
            subject=subject,
            sql="SELECT ID FROM PURCHASE_ORDER",
            application=entry,
            plannedDatasourceId=ds.id,
            executionDatasourceId=ds.id,
            username=user.username,
        )
        denied = await _decide(
            dbSession,
            datasource=ds,
            subject=subject,
            sql="SELECT ID FROM SECRET_TABLE",
            application=entry,
            plannedDatasourceId=ds.id,
            executionDatasourceId=ds.id,
            username=user.username,
        )
        assert allowed.decision.allowed, allowed.decision.reasonDetail
        assert denied.decision.allowed is False
        assert denied.decision.reasonCode == "DENIED_TABLE"
        perEntry[entry] = (
            allowed.decision.reasonCode,
            denied.decision.reasonCode,
            allowed.decision.policyVersion,
        )

    # 所有入口面的三元组必须逐字相等（入口不得改变判定或版本）。
    assert len(set(perEntry.values())) == 1, perEntry


async def test_t07_cross_entry_guard_raises_same_denial(
    dbSession: AsyncSession,
) -> None:
    """执行层守卫在五个入口面都把「未授权表」映射成同一个 403。"""
    ds = await _mkDatasource(dbSession, name=_unique("t07-guard"))
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("THBI", "THBI", ["PURCHASE_ORDER", "SECRET_TABLE"])],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("t07g-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="THBI",
        name="PURCHASE_ORDER",
    )
    for entry in _ENTRIES:
        with _userScope(
            userId=user.id,
            roleCodes=(role.code,),
            roleIds=(role.id,),
            datasourceId=ds.id,
            application=entry,
            username=user.username,
        ):
            await assertTablesAllowed(
                session=dbSession,
                datasourceId=ds.id,
                sql="SELECT ID FROM PURCHASE_ORDER",
            )
            with pytest.raises(TableAccessDenied):
                await assertTablesAllowed(
                    session=dbSession,
                    datasourceId=ds.id,
                    sql="SELECT ID FROM SECRET_TABLE",
                )


async def test_t07_denial_message_excludes_business_values(
    dbSession: AsyncSession,
) -> None:
    """拒绝响应只含结构信息（表/资产键），不得回显 WHERE 里的业务值。"""
    ds = await _mkDatasource(dbSession, name=_unique("t07-nodata"))
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("THBI", "THBI", ["SECRET_TABLE"])],
    )
    user, _, _ = await _mkUser(dbSession)
    marker = "TOP-SECRET-VALUE-8f3a"
    with _userScope(userId=user.id, datasourceId=ds.id):
        with pytest.raises(TableAccessDenied) as excInfo:
            await assertTablesAllowed(
                session=dbSession,
                datasourceId=ds.id,
                sql=f"SELECT ID FROM SECRET_TABLE WHERE NAME = '{marker}'",
            )
    assert marker not in str(excInfo.value)


async def test_t07_grant_subject_matrix(
    dbSession: AsyncSession,
) -> None:
    """用户直授 / 角色授权 / 组织授权 / 组合：并集生效，未授权的无关角色不生效。"""
    ds = await _mkDatasource(dbSession, name=_unique("t07-subject"))
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("THBI", "THBI", ["USER_TABLE", "ROLE_TABLE", "ORG_TABLE", "OTHER_TABLE"])],
    )
    user, role, org = await _mkUser(
        dbSession, roleCode=_unique("t07s-role"), orgCode=_unique("t07s-org")
    )
    assert role is not None and org is not None
    unrelatedRole = Role(code=_unique("t07s-other"), name="unrelated")
    dbSession.add(unrelatedRole)
    await dbSession.flush()

    await _grantAsset(
        dbSession, datasourceId=ds.id, subjectType=GrantSubjectType.USER.value,
        subjectId=user.id, owner="THBI", name="USER_TABLE",
    )
    await _grantAsset(
        dbSession, datasourceId=ds.id, subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id, owner="THBI", name="ROLE_TABLE",
    )
    await _grantAsset(
        dbSession, datasourceId=ds.id, subjectType=GrantSubjectType.ORGANIZATION.value,
        subjectId=org.id, owner="THBI", name="ORG_TABLE",
    )
    await _grantAsset(
        dbSession, datasourceId=ds.id, subjectType=GrantSubjectType.ROLE.value,
        subjectId=unrelatedRole.id, owner="THBI", name="OTHER_TABLE",
    )

    subject = SubjectRef(
        userId=user.id,
        roleCodes=frozenset({role.code}),
        roleIds=frozenset({role.id}),
        organizationIds=frozenset({org.id}),
    )
    expectations = {
        "USER_TABLE": True,
        "ROLE_TABLE": True,
        "ORG_TABLE": True,
        "OTHER_TABLE": False,  # 授权挂在用户不具备的角色上 ⇒ 不生效
    }
    for table, expected in expectations.items():
        outcome = await _decide(
            dbSession,
            datasource=ds,
            subject=subject,
            sql=f"SELECT ID FROM {table}",
            application="chat",
            plannedDatasourceId=ds.id,
            executionDatasourceId=ds.id,
            username=user.username,
        )
        assert outcome.decision.allowed is expected, (table, outcome.decision.reasonDetail)


async def test_t07_policy_service_unavailable_all_entries(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """策略服务/权威目录不可用 ⇒ 五个入口面一律受控失败（503），不是放行。"""
    ds = await _mkDatasource(dbSession, name=_unique("t07-unavail"))
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("t07u-role"))
    assert role is not None
    await _grantAsset(
        dbSession, datasourceId=ds.id, subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id, owner="THBI", name="PURCHASE_ORDER",
    )
    subject = SubjectRef(
        userId=user.id, roleCodes=frozenset({role.code}), roleIds=frozenset({role.id})
    )

    # 目录为空 ⇒ ERROR_METADATA_UNAVAILABLE（策略输入不完整）。
    for entry in _ENTRIES:
        outcome = await _decide(
            dbSession,
            datasource=ds,
            subject=subject,
            sql="SELECT ID FROM PURCHASE_ORDER",
            application=entry,
            plannedDatasourceId=ds.id,
            executionDatasourceId=ds.id,
            username=user.username,
        )
        assert outcome.decision.allowed is False
        assert outcome.decision.reasonCode == "ERROR_METADATA_UNAVAILABLE"

    # 目录读取异常 ⇒ 守卫映射成 503（与「无权限 403」区分开）。
    from app.services import data_permission_resolver as resolverModule

    async def _boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("metadata backend down")

    monkeypatch.setattr(resolverModule, "loadDatasourceAssetCatalog", _boom)
    for entry in _ENTRIES:
        with _userScope(
            userId=user.id,
            roleCodes=(role.code,),
            roleIds=(role.id,),
            datasourceId=ds.id,
            application=entry,
            username=user.username,
        ):
            with pytest.raises(TableAclUnavailable):
                await assertTablesAllowed(
                    session=dbSession,
                    datasourceId=ds.id,
                    sql="SELECT ID FROM PURCHASE_ORDER",
                )


async def test_t07_execution_source_change_all_entries(
    dbSession: AsyncSession,
) -> None:
    """计划源 ≠ 执行源 ⇒ 五个入口面一律拒绝（且不读取授权/不发起查询）。"""
    ds = await _mkDatasource(dbSession, name=_unique("t07-src"))
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("t07x-role"))
    assert role is not None
    subject = SubjectRef(
        userId=user.id, roleCodes=frozenset({role.code}), roleIds=frozenset({role.id})
    )
    for entry in _ENTRIES:
        outcome = await _decide(
            dbSession,
            datasource=ds,
            subject=subject,
            sql="SELECT ID FROM PURCHASE_ORDER",
            application=entry,
            plannedDatasourceId=ds.id + 999,
            executionDatasourceId=ds.id,
            username=user.username,
        )
        assert outcome.decision.allowed is False
        assert outcome.decision.reasonCode == "DENIED_PLAN_SOURCE_MISMATCH"
        assert outcome.referencedAssets == frozenset()

    # 执行层：作用域数据源与执行源不一致 ⇒ 503（在连业务库之前抛错）。
    otherDs = await _mkDatasource(dbSession, name=_unique("t07-src-other"))
    for entry in _ENTRIES:
        with _userScope(
            userId=user.id,
            roleCodes=(role.code,),
            roleIds=(role.id,),
            datasourceId=ds.id,
            application=entry,
        ):
            with pytest.raises(TableAclUnavailable):
                await assertTablesAllowed(
                    session=dbSession,
                    datasourceId=otherDs.id,
                    sql="SELECT 1 FROM PURCHASE_ORDER",
                )


async def test_t07_table_acl_disabled_preserves_visibility(
    dbSession: AsyncSession,
) -> None:
    """关闭表级开关的数据源：不做表校验（不因本包收紧），但 L0 可见性仍生效。"""
    # 关闭表级开关 + asset 口径：表校验不触发（无授权也能查任意表）。
    openDs = await _mkDatasource(
        dbSession, name=_unique("t07-off"), tableAclEnabled=False, assetMode="asset"
    )
    user, _, _ = await _mkUser(dbSession)
    with _userScope(userId=user.id, datasourceId=openDs.id):
        # 目录为空也不应触发 503 —— 开关关闭时根本不进入表级判定。
        await assertTablesAllowed(
            session=dbSession,
            datasourceId=openDs.id,
            sql="SELECT ID FROM NEVER_INTROSPECTED_TABLE",
        )

    # L0 可见性不受本包影响：不可见源仍 403。
    restrictedDs = await _mkDatasource(
        dbSession,
        name=_unique("t07-off-restricted"),
        tableAclEnabled=False,
        visibleRoles="finance",
    )
    with _userScope(
        userId=user.id, roleCodes=("buyer",), datasourceId=restrictedDs.id
    ):
        with pytest.raises(PermissionDeniedError):
            await assertTablesAllowed(
                session=dbSession,
                datasourceId=restrictedDs.id,
                sql="SELECT ID FROM ANY_TABLE",
            )


# ---------------------------------------------------------------------------
# T08：单源灰度 + 恢复上一严格策略快照
# ---------------------------------------------------------------------------


async def test_t08_canary_single_source_then_rollback(
    dbSession: AsyncSession,
) -> None:
    """只在一个源启用 asset 口径；另一源不变；切回 legacy 即恢复。

    用同一份「授权 PURCHASE.ORDER_DETAIL」场景：

    - asset 源：``FINANCE.ORDER_DETAIL`` **拒绝**（同名不同 owner）；
    - legacy 源：裸名 ``ORDER_DETAIL`` 授权 ⇒ ``FINANCE.ORDER_DETAIL`` **放行**
      （存量行为不变）；
    - 把 asset 源切回 legacy（**回滚**，旧 ``data_permission_grant`` 仍在）⇒
      ``FINANCE.ORDER_DETAIL`` 恢复放行。
    """
    # 共用主体：一个带角色 + 一个 legacy 裸名授权 + 一个 asset 结构化授权。
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("t08-role"))
    assert role is not None

    assetDs = await _mkDatasource(dbSession, name=_unique("t08-asset"))
    await _seedCatalog(
        dbSession,
        datasourceId=assetDs.id,
        rows=[
            ("PURCHASE", "PURCHASE", ["ORDER_DETAIL"]),
            ("FINANCE", "FINANCE", ["ORDER_DETAIL"]),
        ],
    )
    # 迁移前后并存的两套授权：asset 只授 PURCHASE，legacy 裸名授 ORDER_DETAIL。
    await _grantAsset(
        dbSession, datasourceId=assetDs.id,
        subjectType=GrantSubjectType.ROLE.value, subjectId=role.id,
        owner="PURCHASE", name="ORDER_DETAIL",
    )
    await _grantLegacy(
        dbSession, datasourceId=assetDs.id,
        subjectType=GrantSubjectType.ROLE.value, subjectId=role.id,
        tableName="ORDER_DETAIL",
    )

    legacyDs = await _mkDatasource(
        dbSession, name=_unique("t08-legacy"), assetMode="legacy"
    )
    await _grantLegacy(
        dbSession, datasourceId=legacyDs.id,
        subjectType=GrantSubjectType.ROLE.value, subjectId=role.id,
        tableName="ORDER_DETAIL",
    )

    def _scopeOf(ds: DataSource) -> Any:
        return _userScope(
            userId=user.id,
            roleCodes=(role.code,),
            roleIds=(role.id,),
            datasourceId=ds.id,
        )

    # ① asset 源：FINANCE 拒绝、PURCHASE 放行。
    with _scopeOf(assetDs):
        await assertTablesAllowed(
            session=dbSession, datasourceId=assetDs.id,
            sql="SELECT ID FROM PURCHASE.ORDER_DETAIL",
        )
        with pytest.raises(TableAccessDenied):
            await assertTablesAllowed(
                session=dbSession, datasourceId=assetDs.id,
                sql="SELECT ID FROM FINANCE.ORDER_DETAIL",
            )

    # ② legacy 源（未参与灰度）：裸名行为不变 ⇒ FINANCE 放行。
    with _scopeOf(legacyDs):
        await assertTablesAllowed(
            session=dbSession, datasourceId=legacyDs.id,
            sql="SELECT ID FROM FINANCE.ORDER_DETAIL",
        )

    # ③ 回滚演练：asset 源切回 legacy ⇒ FINANCE 恢复放行（旧授权仍在）。
    await dbSession.execute(
        update(DataSource)
        .where(DataSource.id == assetDs.id)
        .values(table_acl_asset_mode="legacy")
    )
    await dbSession.commit()
    with _scopeOf(assetDs):
        await assertTablesAllowed(
            session=dbSession, datasourceId=assetDs.id,
            sql="SELECT ID FROM FINANCE.ORDER_DETAIL",
        )

    # ④ 另一源始终无变化（回滚只影响被切的源）。
    with _scopeOf(legacyDs):
        await assertTablesAllowed(
            session=dbSession, datasourceId=legacyDs.id,
            sql="SELECT ID FROM FINANCE.ORDER_DETAIL",
        )


async def test_t08_schedule_identity_audit_gate(
    dbSession: AsyncSession,
) -> None:
    """启用任务未确认身份数 = 空值 + 失效；必须为 0 才能放行。"""
    pytest.importorskip("scripts.p0_01_schedule_identity_audit")
    from scripts.p0_01_schedule_identity_audit import _audit

    agent = AgentDefinition(
        agent_code=_unique("T08_AGENT"),
        agent_name="T08 身份核对",
        trigger_type=AgentTriggerType.SCHEDULED,
        response_latency=AgentResponseLatency.BATCH,
        data_domains=["PROCUREMENT"],
        data_layers=["FEATURE"],
        status=AgentStatus.ACTIVE,
        version="v1.0",
        owner="PROCUREMENT_DEPT",  # 组织 code（不能当用户名）
    )
    dbSession.add(agent)
    await dbSession.flush()

    enabledUser, _, _ = await _mkUser(dbSession)  # ok
    disabledUser, _, _ = await _mkUser(dbSession, enabled=False)  # 失效

    dbSession.add_all(
        [
            AgentSchedule(
                agent_id=agent.id, cron_expression="0 9 * * *", params={},
                is_active=True, user_id=enabledUser.id,
            ),
            AgentSchedule(
                agent_id=agent.id, cron_expression="0 10 * * *", params={},
                is_active=True, user_id=None,  # 空值
            ),
            AgentSchedule(
                agent_id=agent.id, cron_expression="0 11 * * *", params={},
                is_active=True, user_id=disabledUser.id,  # 指向停用用户
            ),
        ]
    )
    await dbSession.commit()

    report = await _audit(dbSession)
    assert report.okCount == 1
    assert report.nullCount == 1
    assert report.invalidCount == 1
    # 放行门槛：未确认身份数必须为 0；当前为 2 ⇒ 阻止放行。
    assert report.pendingCount == 2
    assert report.pendingCount != 0, "存在未确认执行身份的启用任务，不得放行"
