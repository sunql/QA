"""``DataPermissionService.resolveEffective``：三主体并集 / admin 旁路 / 全表 / TTL。

真实 PostgreSQL（强制规则）。关键不变量：
- ``subject_id`` 是**主体表 PK**（User.id / Role.id / Organization.id），必须
  自行 join 出 role_id / organization_id 后按 subject_type 查授权行；拿 roles
  code 当 subject_id 是错的（会命中别人的授权）。
- 三主体取**并集**（不是 USER 覆盖 ROLE）：任一维度授权即可访问。
- ``table_name IS NULL`` ⇒ fullAccess。
- 无授权行且非 admin ⇒ 空集 + fullAccess=False（``table_acl_enabled=true`` 的
  fail-closed 起点，**不是**全开）。
- 进程内缓存 ``(user_id, datasource_id)`` **绑定策略版本** + 短 TTL（P0-07）：
  版本不变时 TTL 内命中；直接写库不会推进版本（写路径才推进），因此本文件用
  注入时钟钉住 TTL 边界；生产默认 TTL 远小于 5s。
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType
from app.domain.models import (
    DataPermissionGrant,
    DataSource,
    Organization,
    Role,
    User,
    UserOrganization,
    UserRole,
)
from app.infrastructure.security.crypto import encryptApiKey
from app.models.rbac import ADMIN_ROLE_CODE
from app.services.data_permission_service import (
    DataPermissionService,
    EffectiveTableAccess,
)


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


async def _mkDataSource(session: AsyncSession) -> DataSource:
    ds = DataSource(
        name=_unique("acl-ds"),
        type=DataSourceType.POSTGRESQL,
        host="localhost",
        port=5432,
        database_name="qa_metadata_test",
        username="tester",
        password_encrypted=encryptApiKey("secret"),
    )
    session.add(ds)
    await session.flush()
    return ds


async def _mkUser(
    session: AsyncSession,
    *,
    role_code: str | None = None,
    org_code: str | None = None,
) -> tuple[User, Role | None, Organization | None]:
    user = User(username=_unique("acl-user"), display_name="acl user")
    session.add(user)
    await session.flush()
    role = None
    org = None
    if role_code is not None:
        role = (
            await session.execute(select(Role).where(Role.code == role_code))
        ).scalar_one_or_none()
        if role is None:
            role = Role(code=role_code, name=role_code)
            session.add(role)
            await session.flush()
        session.add(UserRole(user_id=user.id, role_id=role.id))
    if org_code is not None:
        org = Organization(code=_unique(org_code), name=org_code)
        session.add(org)
        await session.flush()
        session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    await session.flush()
    return user, role, org


def _grant(
    ds: DataSource,
    *,
    subject_type: str,
    subject_id: int,
    table_name: str | None,
) -> DataPermissionGrant:
    return DataPermissionGrant(
        subject_type=subject_type,
        subject_id=subject_id,
        datasource_id=ds.id,
        table_name=table_name,
    )


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


async def test_resolve_effective_unions_three_subjects(db_session: AsyncSession) -> None:
    ds = await _mkDataSource(db_session)
    user, role, org = await _mkUser(
        db_session, role_code=_unique("acl-role"), org_code=_unique("acl-org")
    )
    assert role is not None and org is not None
    # 三主体各授不同表 ⇒ 并集
    db_session.add(_grant(ds, subject_type="USER", subject_id=user.id, table_name="T1"))
    db_session.add(_grant(ds, subject_type="ROLE", subject_id=role.id, table_name="T2"))
    db_session.add(
        _grant(ds, subject_type="ORGANIZATION", subject_id=org.id, table_name="T3")
    )
    # 用户**未持有**的主体授权不得并入（防数据错位越权）
    otherRole = Role(code=_unique("acl-other-role"), name="other")
    db_session.add(otherRole)
    otherUser = User(username=_unique("acl-other-user"), display_name="other")
    db_session.add(otherUser)
    await db_session.flush()
    db_session.add(
        _grant(ds, subject_type="USER", subject_id=otherUser.id, table_name="T9")
    )
    db_session.add(
        _grant(ds, subject_type="ROLE", subject_id=otherRole.id, table_name="T8")
    )
    db_session.add(
        _grant(ds, subject_type="ORGANIZATION", subject_id=999999, table_name="T7")
    )
    await db_session.commit()

    service = DataPermissionService()
    effective = await service.resolveEffective(
        db_session, user_id=user.id, datasource_id=ds.id
    )

    assert effective.fullAccess is False
    assert effective.tables == frozenset({"T1", "T2", "T3"})


async def test_resolve_effective_admin_bypasses_without_grants(
    db_session: AsyncSession,
) -> None:
    ds = await _mkDataSource(db_session)
    user, role, _ = await _mkUser(db_session, role_code=ADMIN_ROLE_CODE)
    assert role is not None
    await db_session.commit()

    service = DataPermissionService()
    effective = await service.resolveEffective(
        db_session, user_id=user.id, datasource_id=ds.id
    )
    assert effective.fullAccess is True
    assert effective.tables == frozenset()


async def test_resolve_effective_null_table_means_full_access(
    db_session: AsyncSession,
) -> None:
    ds = await _mkDataSource(db_session)
    user, role, _ = await _mkUser(db_session, role_code=_unique("acl-role"))
    assert role is not None
    db_session.add(
        _grant(ds, subject_type="ROLE", subject_id=role.id, table_name=None)
    )
    await db_session.commit()

    service = DataPermissionService()
    effective = await service.resolveEffective(
        db_session, user_id=user.id, datasource_id=ds.id
    )
    assert effective.fullAccess is True
    assert effective.tables == frozenset()


async def test_resolve_effective_no_grants_is_empty_not_full(
    db_session: AsyncSession,
) -> None:
    ds = await _mkDataSource(db_session)
    user, _, _ = await _mkUser(db_session, role_code=_unique("acl-role"))
    await db_session.commit()

    service = DataPermissionService()
    effective = await service.resolveEffective(
        db_session, user_id=user.id, datasource_id=ds.id
    )
    assert effective == EffectiveTableAccess(
        user_id=user.id,
        datasource_id=ds.id,
        fullAccess=False,
        tables=frozenset(),
    )


async def test_resolve_effective_ttl_cache_and_expiry(db_session: AsyncSession) -> None:
    """版本不变时 TTL 内命中缓存；过期后重新读库看到新增授权。

    直接写库（绕过授权写面）不会推进策略版本 ⇒ 本用例可以只验证 TTL 边界；
    版本驱动的立即失效见 ``test_p0_07_acceptance``。
    """
    ds = await _mkDataSource(db_session)
    user, role, _ = await _mkUser(db_session, role_code=_unique("acl-role"))
    assert role is not None
    db_session.add(
        _grant(ds, subject_type="ROLE", subject_id=role.id, table_name="BPSUPPLIER")
    )
    await db_session.commit()

    clock = _Clock()
    service = DataPermissionService(ttlSeconds=2.0, clock=clock)

    first = await service.resolveEffective(
        db_session, user_id=user.id, datasource_id=ds.id
    )
    assert first.tables == frozenset({"BPSUPPLIER"})
    assert first.fullAccess is False

    # 新增授权但未过 TTL ⇒ 仍返回缓存结果（且不再读库）
    db_session.add(
        _grant(ds, subject_type="ROLE", subject_id=role.id, table_name="PORDER")
    )
    await db_session.commit()
    cached = await service.resolveEffective(
        db_session, user_id=user.id, datasource_id=ds.id
    )
    assert cached == first

    # 越过 TTL ⇒ 重新解析，看到新增表
    clock.advance(3.0)
    refreshed = await service.resolveEffective(
        db_session, user_id=user.id, datasource_id=ds.id
    )
    assert refreshed.tables == frozenset({"BPSUPPLIER", "PORDER"})


async def test_resolve_effective_clear_cache_forces_refetch(
    db_session: AsyncSession,
) -> None:
    ds = await _mkDataSource(db_session)
    user, role, _ = await _mkUser(db_session, role_code=_unique("acl-role"))
    assert role is not None
    db_session.add(_grant(ds, subject_type="ROLE", subject_id=role.id, table_name="T1"))
    await db_session.commit()

    service = DataPermissionService()
    await service.resolveEffective(db_session, user_id=user.id, datasource_id=ds.id)

    db_session.add(_grant(ds, subject_type="ROLE", subject_id=role.id, table_name="T2"))
    await db_session.commit()
    service.clearCache()
    refreshed = await service.resolveEffective(
        db_session, user_id=user.id, datasource_id=ds.id
    )
    assert refreshed.tables == frozenset({"T1", "T2"})


@pytest.mark.parametrize("table_name", ["porder", " MAIN_DATA.PORDER ", '"POrder"'])
async def test_resolve_effective_normalizes_grant_tables(
    db_session: AsyncSession, table_name: str
) -> None:
    ds = await _mkDataSource(db_session)
    user, role, _ = await _mkUser(db_session, role_code=_unique("acl-role"))
    assert role is not None
    db_session.add(
        _grant(ds, subject_type="ROLE", subject_id=role.id, table_name=table_name)
    )
    await db_session.commit()

    service = DataPermissionService()
    effective = await service.resolveEffective(
        db_session, user_id=user.id, datasource_id=ds.id
    )
    assert effective.tables == frozenset({"PORDER"})
