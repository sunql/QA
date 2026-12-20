"""C4 运行态语义编译入口（P1-04 · V1.4）。

``controlled_query_compiler`` 是纯编译核心（无 IO）；本模块是**薄加载 + 授权
接线层**：

1. 从服务端身份（``CurrentUser``）构造 ``ActorScope``（**不信任请求体**里
   的角色 / 组织 / 数据源）；
2. 经 ``semantic_version_ref.resolveSemanticRelease`` 取当前 ACTIVE 或钉住的
   **已激活**发布快照（未发布 / 非 ACTIVE fail-closed，不直读治理表）；
3. 调纯编译核心；
4. 执行层授权：对象头表可查询性（复用 ``resolveObjectTableAccess``）+
   请求引用的物理列经 ``data_access_guard.assertTablesAllowed``（唯一安全
   边界：legacy / asset 口径、行谓词、列允许集与脱敏均在此判定）；
5. 把「被脱敏列」映射成语义属性名回填到契约（``maskedProperties``）。

⚠️ 授权判定依赖 ``data_access_guard`` 的当前 ``RequestScope``：
HTTP 入口由路由依赖 ``getDataAccessScope`` 写入；无作用域时守卫 fail-closed
（503），**不推断 system**。
"""

from __future__ import annotations

import logging
from datetime import date
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.controlled_query_schemas import (
    C4_REASON_ACL_UNAVAILABLE,
    C4_REASON_COLUMN_FORBIDDEN,
    C4_REASON_OBJECT_FORBIDDEN,
    C4_REASON_SOURCE_FORBIDDEN,
    C4_REASON_SOURCE_UNAVAILABLE,
    C4_REASON_SUBJECT_UNRESOLVED,
    ActorScope,
    ControlledQueryForbiddenError,
    ControlledQueryPlanRead,
    ControlledQueryRequest,
    ControlledQueryUnavailableError,
)
from app.domain.exceptions import (
    PermissionDeniedError,
    TableAccessDenied,
    TableAclUnavailable,
)
from app.domain.models import DataSource
from app.services.controlled_query_compiler import (
    CompiledControlledQuery,
    compileControlledQueryPlan,
)
from app.services.data_access_guard import assertTablesAllowed
from app.services.object_workbench_access import resolveObjectTableAccess
from app.services.semantic_version_ref import resolveSemanticRelease

logger = logging.getLogger(__name__)


def actorScopeFromUser(user: CurrentUser) -> ActorScope:
    """把服务端 ``CurrentUser`` 投影成不可变 ``ActorScope``。

    请求体里的任何 ``roles`` / ``userId`` 字段都不会进入这里
    （C4 请求 DTO ``extra="forbid"``，多传即拒）。
    """
    roleCodes = tuple(sorted({str(role) for role in (user.roles or ()) if role}))
    departments = tuple(
        sorted({str(code) for code in (user.departments or ()) if code})
    )
    return ActorScope(
        subject=str(user.userId or ""),
        userId=user.dbUserId,
        roleCodes=roleCodes,
        departmentCodes=departments,
        isAdmin="admin" in roleCodes,
    )


async def _resolveDatasource(
    session: AsyncSession, datasourceName: str
) -> DataSource:
    rows = (
        await session.execute(
            select(DataSource)
            .where(DataSource.name == datasourceName)
            .order_by(DataSource.id)
        )
    ).scalars().all()
    if not rows:
        raise ControlledQueryUnavailableError(
            C4_REASON_SOURCE_UNAVAILABLE,
            "发布绑定的数据源在当前环境不存在",
        )
    active = next((row for row in rows if row.is_active), None)
    if active is None:
        raise ControlledQueryUnavailableError(
            C4_REASON_SOURCE_UNAVAILABLE,
            "发布绑定的数据源已停用",
        )
    return active


def _syntheticSql(compiled: CompiledControlledQuery) -> str:
    """构造仅用于**授权判定**的只读投影 SQL（不执行、不外发）。"""
    table = (
        f"{compiled.schemaName}.{compiled.sourceTable}"
        if compiled.schemaName
        else compiled.sourceTable
    )
    columns = ", ".join(compiled.physicalColumns) if compiled.physicalColumns else "1"
    return f"SELECT {columns} FROM {table}"


async def _assertObjectAccess(
    session: AsyncSession, compiled: CompiledControlledQuery, actor: ActorScope
) -> None:
    decision = await resolveObjectTableAccess(
        session,
        headerClass=SimpleNamespace(source_table=compiled.headerSourceTable),
        userId=actor.userId,
    )
    if not decision.allowed:
        raise ControlledQueryForbiddenError(
            C4_REASON_OBJECT_FORBIDDEN,
            "当前主体无权查询该业务对象",
        )


async def _applyColumnPolicy(
    session: AsyncSession,
    compiled: CompiledControlledQuery,
    datasource: DataSource,
) -> CompiledControlledQuery:
    """执行层列/表权限判定；返回带脱敏属性清单的新编译结果。"""
    try:
        authorized = await assertTablesAllowed(
            session=session,
            datasourceId=datasource.id,
            sql=_syntheticSql(compiled),
        )
    except TableAccessDenied as exc:
        message = str(exc)
        code = (
            C4_REASON_COLUMN_FORBIDDEN
            if ("未授权列" in message or "脱敏列" in message)
            else C4_REASON_OBJECT_FORBIDDEN
        )
        # 不把受限列名 / 表名回显给调用方（稳定原因码即可）。
        raise ControlledQueryForbiddenError(
            code, "当前主体无权访问所请求的对象或字段"
        ) from exc
    except TableAclUnavailable as exc:
        raise ControlledQueryUnavailableError(
            C4_REASON_ACL_UNAVAILABLE,
            "数据权限判定不可用，拒绝受控查询",
        ) from exc
    except PermissionDeniedError as exc:
        raise ControlledQueryForbiddenError(
            C4_REASON_SOURCE_FORBIDDEN,
            "当前主体无权访问该数据源",
        ) from exc
    if authorized.maskedColumns:
        props = compiled.propertyNamesForMaskedColumns(authorized.maskedColumns)
        return compiled.withMaskedProperties(props)
    return compiled


async def compileRuntimeControlledQuery(
    session: AsyncSession,
    request: ControlledQueryRequest,
    *,
    user: CurrentUser,
    today: date | None = None,
    registry: Any = None,
) -> ControlledQueryPlanRead:
    """C4 运行态编译（HTTP 入口 / 服务调用的唯一入口）。"""
    actor = actorScopeFromUser(user)
    if actor.userId is None:
        raise ControlledQueryForbiddenError(
            C4_REASON_SUBJECT_UNRESOLVED,
            "主体不可解析，拒绝受控查询",
        )
    snapshot, releaseRef = await resolveSemanticRelease(
        session,
        releaseId=request.release_id,
        version=request.semantic_version,
        objectCode=(request.object_code or "").strip() or None,
        allowDomainFallback=True,
        registry=registry,
    )
    effectiveToday = today if today is not None else date.today()
    compiled = compileControlledQueryPlan(
        request,
        snapshot.manifest,
        release=releaseRef,
        actor=actor,
        today=effectiveToday,
    )
    await _assertObjectAccess(session, compiled, actor)
    datasource = await _resolveDatasource(
        session, compiled.plan.source.datasource_name
    )
    compiled = await _applyColumnPolicy(session, compiled, datasource)
    return compiled.plan


__all__ = [
    "actorScopeFromUser",
    "compileRuntimeControlledQuery",
]
