"""数据表权限解析：用户 × 数据源的有效授权表集合。

语义与菜单权限（``permission_service``）**完全同构**：三主体对同一
(数据源, 表) 取**并集** —— 用户直接授权 ∪ 其角色授权 ∪ 其组织授权。
``admin`` 角色旁路（全表）。

**关键口径：``data_permission_grant.subject_id`` 是主体表 PK（int）**，不是
角色 code。因此必须自行 join 出 ``user_roles.role_id`` /
``user_organizations.organization_id`` 再按 ``subject_type`` 查授权行；拿
``CurrentUser.roles``（code 字符串）直接当 subject_id 会命中**别人的**授权
（越权）。

缓存：进程内 ``(user_id, datasource_id)`` → 结果，TTL 60s（spec §7.3）。
授权变更在多进程下最坏延迟 60s（设计接受，见 spec §18 挂账）；单进程可用
``clearCache()`` 立即失效。时钟可注入，单测据此钉住过期边界。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.models import (
    DataPermissionGrant,
    Role,
    UserOrganization,
    UserRole,
)
from app.models.rbac import ADMIN_ROLE_CODE
from app.services.data_table_keys import normalizeGrantSet

#: 授权解析缓存 TTL（秒）。spec §7.3：进程内 60s，写后主动清本进程缓存。
DEFAULT_CACHE_TTL_SECONDS: float = 60.0


@dataclass(frozen=True)
class EffectiveTableAccess:
    """某用户在某数据源上的有效表权限（三主体并集归一后的结果）。"""

    user_id: int
    datasource_id: int
    #: True ⇒ 全表（任主体有 ``table_name IS NULL`` 授权，或 admin 旁路）
    fullAccess: bool
    #: 归一后的大写裸表名集合；``fullAccess=True`` 时恒为空集
    tables: frozenset[str]


@dataclass(frozen=True)
class _CacheEntry:
    access: EffectiveTableAccess
    expiresAt: float


class DataPermissionService:
    """授权解析 + 进程内 TTL 缓存。无状态（除缓存）；每次调用传入 session。"""

    def __init__(
        self,
        *,
        ttlSeconds: float = DEFAULT_CACHE_TTL_SECONDS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._ttlSeconds = ttlSeconds
        self._clock = clock or time.monotonic
        self._cache: dict[tuple[int, int], _CacheEntry] = {}

    def clearCache(self) -> None:
        """清空本进程缓存（授权写路径 / 测试用）。"""
        self._cache.clear()

    async def resolveEffective(
        self, session: AsyncSession, *, user_id: int, datasource_id: int
    ) -> EffectiveTableAccess:
        """返回用户在该数据源上的有效表权限（带 TTL 缓存）。"""
        now = self._clock()
        key = (user_id, datasource_id)
        cached = self._cache.get(key)
        if cached is not None and cached.expiresAt > now:
            return cached.access

        access = await self._loadEffective(
            session, user_id=user_id, datasource_id=datasource_id
        )
        self._cache[key] = _CacheEntry(access=access, expiresAt=now + self._ttlSeconds)
        return access

    async def _loadEffective(
        self, session: AsyncSession, *, user_id: int, datasource_id: int
    ) -> EffectiveTableAccess:
        roleRows = (
            await session.execute(
                select(UserRole.role_id, Role.code)
                .join(Role, Role.id == UserRole.role_id)
                .where(UserRole.user_id == user_id)
            )
        ).all()
        roleIds = [roleId for roleId, _ in roleRows]
        isAdmin = any(code == ADMIN_ROLE_CODE for _, code in roleRows)
        if isAdmin:
            # admin 旁路：与菜单权限一致，无需读授权行。
            return EffectiveTableAccess(
                user_id=user_id,
                datasource_id=datasource_id,
                fullAccess=True,
                tables=frozenset(),
            )

        orgIds = list(
            (
                await session.execute(
                    select(UserOrganization.organization_id).where(
                        UserOrganization.user_id == user_id
                    )
                )
            )
            .scalars()
            .all()
        )

        conditions = [
            and_(
                DataPermissionGrant.subject_type == GrantSubjectType.USER.value,
                DataPermissionGrant.subject_id == user_id,
            )
        ]
        if roleIds:
            conditions.append(
                and_(
                    DataPermissionGrant.subject_type == GrantSubjectType.ROLE.value,
                    DataPermissionGrant.subject_id.in_(roleIds),
                )
            )
        if orgIds:
            conditions.append(
                and_(
                    DataPermissionGrant.subject_type
                    == GrantSubjectType.ORGANIZATION.value,
                    DataPermissionGrant.subject_id.in_(orgIds),
                )
            )

        tableNames = list(
            (
                await session.execute(
                    select(DataPermissionGrant.table_name).where(
                        DataPermissionGrant.datasource_id == datasource_id,
                        or_(*conditions),
                    )
                )
            )
            .scalars()
            .all()
        )
        tables, fullAccess = normalizeGrantSet(tableNames)
        return EffectiveTableAccess(
            user_id=user_id,
            datasource_id=datasource_id,
            fullAccess=fullAccess,
            tables=tables,
        )


_defaultService = DataPermissionService()


def getDataPermissionService() -> DataPermissionService:
    """返回进程内单例（守卫与 API 共用同一份 60s 缓存）。"""
    return _defaultService
