"""执行层表级数据权限守卫 —— **唯一安全边界**（spec §7）。

接线位置：``business_db_pool`` 的**两个** ``execute_read_only`` 实现体首行
（``_SqlaAdapter`` / ``_OracleAdapter``）。69 个调用点因此零改动即被覆盖；
适配器自持 ``datasourceId``，守卫从它取源（不信任调用方再传一遍）。

判定顺序（spec §7.2 / §15）：

1. **scope 缺失 ⇒ fail-closed**（``TableAclUnavailable`` / 503）。
   绝不把「没有用户」推断成系统内部 SQL；
2. ``scope_kind == "system"`` ⇒ 直接返回（**仅内部代码显式设置**的豁免）；
3. ``scope_kind == "user"``：
   a. **L0** 数据源可见性（``visible_roles``）⇒ 不可见抛 ``PermissionDeniedError``
      （403 ``DATASOURCE_ACCESS_DENIED``）；
   b. 源 ``table_acl_enabled=false`` ⇒ 只做 L0，不校验表（与上线前一致）；
   c. true ⇒ 解析用户有效授权集（三主体并集）；
      引用的表必须 ⊆ 授权集，否则 ``TableAccessDenied``（403，含表名）；
4. 元数据库读取失败 / SQL 方言解析失败 ⇒ ``TableAclUnavailable``（503），
   **绝不静默放行**。
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import (
    DomainError,
    TableAccessDenied,
    TableAclUnavailable,
)
from app.domain.models import DataSource
from app.infrastructure.database import getSessionFactory
from app.infrastructure.request_scope import RequestScope, currentScope
from app.services.data_permission_service import getDataPermissionService
from app.services.data_table_keys import extractReferencedTables
from app.services.datasource_service import assertDatasourceVisible
from app.services.messages_zh import (
    MSG_TABLE_ACCESS_DENIED,
    MSG_TABLE_ACL_SCOPE_MISSING,
    MSG_TABLE_ACL_UNAVAILABLE,
)

logger = logging.getLogger(__name__)

_SYSTEM_SCOPE = "system"
_USER_SCOPE = "user"


def _scopeUser(scope: RequestScope) -> CurrentUser:
    """把 ``RequestScope`` 适配成 ``CurrentUser``（L0 判定复用 Task 1 的单一来源）。

    只填 ``assertDatasourceVisible`` 需要的字段：``roles`` 与日志用 ``userId``。
    """
    return CurrentUser(
        userId=str(scope.user_id) if scope.user_id is not None else "anonymous",
        roles=scope.role_codes,
        dbUserId=scope.user_id,
    )


def _dialectOf(ds: DataSource) -> str:
    """``DataSource.type``（枚举或原始字符串）→ sqlglot 方言名。"""
    return str(getattr(ds.type, "value", ds.type))


async def assertTablesAllowed(
    *,
    session: AsyncSession | None = None,
    datasourceId: int | None,
    sql: str,
) -> None:
    """执行前校验 SQL 引用的表是否在该用户的有效授权集内。

    Args:
        session: 元数据库会话。``None`` ⇒ 守卫自行用 ``getSessionFactory()``
            开短会话（仅 user 作用域且需要读库时才开；system 直接返回不建连）。
            适配器实现体传 ``None``，集成测试可传既有会话。
        datasourceId: adapter 自持的数据源 id。
        sql: 即将执行的只读 SQL。

    Raises:
        TableAclUnavailable: scope 缺失 / 元数据库读失败 / 方言解析失败
            （503 fail-closed）。
        PermissionDeniedError: 数据源不可见（403 ``DATASOURCE_ACCESS_DENIED``）。
        TableAccessDenied: 引用了未授权表（403 ``TABLE_ACCESS_DENIED``）。
    """
    scope = currentScope()
    if scope is None:
        # ⚠️ 不得推断为 system：没有身份就是不可判定 ⇒ 503 fail-closed。
        raise TableAclUnavailable(MSG_TABLE_ACL_SCOPE_MISSING)
    if scope.scope_kind == _SYSTEM_SCOPE:
        return
    if scope.scope_kind != _USER_SCOPE:  # 防御性：dataclass 已校验，理论上不可达
        raise TableAclUnavailable(MSG_TABLE_ACL_SCOPE_MISSING)

    if datasourceId is None:
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason="未提供 datasourceId")
        )
    if scope.datasource_id is not None and scope.datasource_id != datasourceId:
        # get_adapter 传错 id 会让守卫查错源的授权集（越权）⇒ 显式拒绝。
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(
                reason=(
                    f"作用域数据源 {scope.datasource_id} 与执行数据源 "
                    f"{datasourceId} 不一致"
                )
            )
        )

    if session is None:
        await _assertWithOwnSession(scope, datasourceId=datasourceId, sql=sql)
        return
    await _assertWithSession(
        session, scope, datasourceId=datasourceId, sql=sql
    )


async def _assertWithOwnSession(
    scope: RequestScope, *, datasourceId: int, sql: str
) -> None:
    """守卫自开元数据库短会话；任何建连/读库失败都 fail-closed 成 503。"""
    try:
        factory = getSessionFactory()
        async with factory() as ownSession:
            await _assertWithSession(
                ownSession, scope, datasourceId=datasourceId, sql=sql
            )
    except DomainError:
        # PermissionDenied / TableAccessDenied / TableAclUnavailable 原样上抛
        raise
    except Exception as exc:  # noqa: BLE001 - fail-closed：读不到授权就拒绝
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason="元数据库读取失败")
        ) from exc


async def _assertWithSession(
    session: AsyncSession,
    scope: RequestScope,
    *,
    datasourceId: int,
    sql: str,
) -> None:
    try:
        ds = (
            await session.execute(
                select(DataSource).where(DataSource.id == datasourceId)
            )
        ).scalar_one_or_none()
    except DomainError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason="读取数据源配置失败")
        ) from exc

    if ds is None:
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(
                reason=f"数据源 {datasourceId} 不存在"
            )
        )

    # ① L0：数据源可见性（开关关闭时也做，设计 §8.2 纵深第三层）
    assertDatasourceVisible(ds, _scopeUser(scope))

    # ② 开关关闭 ⇒ 完全现行行为（不校验表）
    if not ds.table_acl_enabled:
        return

    # ③ 开关开启 ⇒ fail-closed：无授权行 = 无表权限
    if scope.user_id is None:
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(
                reason="当前身份无 dbUserId，无法解析表授权"
            )
        )
    try:
        effective = await getDataPermissionService().resolveEffective(
            session, user_id=scope.user_id, datasource_id=datasourceId
        )
    except DomainError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason="读取表授权失败")
        ) from exc

    if effective.fullAccess:
        return

    # 方言解析失败 ⇒ extractReferencedTables 内部抛 TableAclUnavailable（503）
    referenced = extractReferencedTables(sql, _dialectOf(ds))
    denied = referenced - effective.tables
    if not denied:
        return

    deniedTables = sorted(denied)
    logger.warning(
        "event=TABLE_ACCESS_DENIED user=%s ds=%s tables=%s",
        scope.user_id,
        datasourceId,
        ",".join(deniedTables),
    )
    raise TableAccessDenied(
        MSG_TABLE_ACCESS_DENIED.format(
            datasourceId=datasourceId, tables=", ".join(deniedTables)
        ),
        datasourceId=datasourceId,
        tables=deniedTables,
    )
