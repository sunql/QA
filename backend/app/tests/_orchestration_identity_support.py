"""编排集成测试的**执行身份**助手（2026-12-11，数据表权限批次后）。

**为什么需要**：编排 runner 从 run 的 ``created_by`` 还原发起人身份
（``buildCurrentUserForUserId``），**还原不出 ⇒ 暂停 run**
（``PauseCode.IDENTITY_UNRESTORABLE``，迁移 0202 起）——这是刻意的 fail-closed
设计（宁可停跑，不在无授权身份下访问数据）。

集成测试造的 run 用 ``created_by="tester"`` / ``"acceptance-owner"`` 等**桩身份**
（库里没有对应 users 行）⇒ 身份还原必然失败 ⇒ runner 一开始就暂停，
业务断言（AMBIGUOUS / 工具失败 / 重放…）根本走不到。

修法**不动生产语义**：在测试库里补一个真实、enabled 的 users 行，让身份**可还原**
⇒ runner 以 user 作用域正常推进，既覆盖了新语义（身份可还原 ⇒ 正常执行），
又保住原有业务断言。

用 ``ensureUsers(session, names)``：按需建（已存在则跳过），返回用户名列表。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import Organization, Role, User, UserOrganization, UserRole

__all__ = ["ensureUser", "ensureUsers"]


async def ensureUser(
    session: AsyncSession,
    username: str,
    *,
    roleCodes: tuple[str, ...] = (),
    departmentCodes: tuple[str, ...] = (),
) -> None:
    """确保给定用户名的 users 行存在、enabled，且带指定角色。

    **角色必须一起补**：桩认证（``getCurrentUser``）在**请求头命中 DB 用户**时
    会**改用 DB 里的角色**覆盖请求头的 roles ⇒ 只建用户不建角色，会把
    "admin" 降级成无角色 ⇒ admin 接口 403（实测：编排 acceptance 的
    「仅 admin 可访问审计 API」403）。
    """
    # 组织归属（部门）同样要补：桩认证命中 DB 用户后，**部门也改由 DB 加载**
    # （请求头 departments 被丢弃）⇒ owner ACL（"仅 owner 部门成员或 admin 可
    # 操作"）会判不过。实测：编排 acceptance 的 profile 创建 403。
    departmentIds: list[int] = []
    for code in departmentCodes:
        org = (
            await session.execute(select(Organization).where(Organization.code == code))
        ).scalar_one_or_none()
        if org is None:
            org = Organization(code=code, name=code)
            session.add(org)
            await session.flush()
        departmentIds.append(org.id)

    roleIds: list[int] = []
    for code in roleCodes:
        role = (
            await session.execute(select(Role).where(Role.code == code))
        ).scalar_one_or_none()
        if role is None:
            role = Role(code=code, name=code)
            session.add(role)
            await session.flush()
        roleIds.append(role.id)

    user = (
        await session.execute(select(User).where(User.username == username))
    ).scalar_one_or_none()
    if user is None:
        user = User(username=username, display_name=username, enabled=True)
        session.add(user)
        await session.flush()
    elif not user.enabled:
        user.enabled = True
    for roleId in roleIds:
        link = (
            await session.execute(
                select(UserRole).where(
                    UserRole.user_id == user.id, UserRole.role_id == roleId
                )
            )
        ).scalar_one_or_none()
        if link is None:
            session.add(UserRole(user_id=user.id, role_id=roleId))
    for orgId in departmentIds:
        link = (
            await session.execute(
                select(UserOrganization).where(
                    UserOrganization.user_id == user.id,
                    UserOrganization.organization_id == orgId,
                )
            )
        ).scalar_one_or_none()
        if link is None:
            session.add(UserOrganization(user_id=user.id, organization_id=orgId))
    await session.commit()


async def ensureUsers(
    session: AsyncSession,
    names: tuple[str, ...],
    *,
    roleCodes: tuple[str, ...] = (),
    departmentCodes: tuple[str, ...] = (),
) -> None:
    """批量版 :func:`ensureUser`（同组角色/部门）。"""
    for name in names:
        await ensureUser(
            session,
            name,
            roleCodes=roleCodes,
            departmentCodes=departmentCodes,
        )
