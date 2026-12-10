"""数据表权限管理 API（表级授权写面 + 有效集查询）。

挂在 /api/v1/data-permissions：
  PUT    /users/{subjectId}           set-replace 用户在该数据源上的表级授权
  PUT    /roles/{roleId}               set-replace 角色 …
  PUT    /organizations/{organizationId}  set-replace 组织 …
  GET    ""?datasourceId=             列出该数据源上的全部授权行（矩阵视图）
  GET    /effective?datasourceId=     当前登录用户的有效授权集（任何登录用户）
  GET    /feature-access?datasourceId= 确定性功能可用性（任何登录用户，返回自己）
  DELETE /{grantId}                   删除单条授权行

## 授权口径

- **写路径**（三个 PUT / DELETE）：**admin**（与菜单权限管理面同口径）。非 admin ⇒ 403。
- **``GET /effective``**：**任何登录用户** ⇒ 返回**自己**的有效授权集
  （USER ∪ ROLE ∪ ORGANIZATION 三主体并集，与执行层守卫同口径）。
  身份不可解析 ⇒ 返回空集（**不放行**）。

## 三主体并集

同一 (数据源, 表) 上三类主体的授权取**并集** ⇒ 用户授权**不会**覆盖角色授权。
set-replace 的作用域是 (主体, 数据源) 三元组，写用户授权不动角色授权。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.enums import GrantSubjectType
from app.domain.exceptions import NotFoundError
from app.domain.models import DataPermissionGrant, DataSource
from app.domain.schemas import CamelModel
from app.schemas.data_permission import (
    DataPermissionGrantRead,
    EffectiveTableAccessRead,
    TableGrantsPayload,
)
from app.services.data_permission_feature_access import (
    FEATURE_REQUIRED_CLASSES,
    computeFeatureAccess,
)
from app.services.data_permission_grant_service import (
    commitGrantWrite,
    deleteGrant,
    listGrants,
    replaceSubjectTableGrants,
)
from app.services.data_permission_service import getDataPermissionService
from app.services.messages_zh import MSG_DATASOURCE_NOT_FOUND

router = APIRouter(prefix="/api/v1/data-permissions", tags=["data-permissions"])


class FeatureAccessItemRead(CamelModel):
    """单个确定性功能的可用性（``missingTables`` 为归一后的大写裸表名）。"""

    code: str
    allowed: bool
    missing_tables: list[str] = Field(default_factory=list)


class FeatureAccessRead(CamelModel):
    """当前用户在该数据源上的确定性功能可用性清单。"""

    features: list[FeatureAccessItemRead]


async def _requireDatasource(session: AsyncSession, datasourceId: int) -> DataSource:
    """数据源存在性校验（查不到 ⇒ 404）。"""
    datasource = await session.get(DataSource, datasourceId)
    if datasource is None:
        raise NotFoundError(MSG_DATASOURCE_NOT_FOUND.format(id=datasourceId))
    return datasource


def _toGrantRead(row: DataPermissionGrant) -> DataPermissionGrantRead:
    """ORM 行 → 读模型（``full_access`` 是派生字段：``table_name IS NULL`` 即全表授权）。"""
    return DataPermissionGrantRead(
        id=row.id,
        subject_type=row.subject_type,
        subject_id=row.subject_id,
        datasource_id=row.datasource_id,
        table_name=row.table_name,
        full_access=row.table_name is None,
    )


@router.put("/users/{subjectId}", status_code=status.HTTP_204_NO_CONTENT)
async def replaceUserTableGrants(
    subjectId: int,
    payload: TableGrantsPayload,
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> Response:
    """set-replace：用户在该数据源上的表级授权（角色/组织授权不受影响）。"""
    await replaceSubjectTableGrants(
        session,
        subjectType=GrantSubjectType.USER.value,
        subjectId=subjectId,
        datasourceId=payload.datasource_id,
        fullAccess=payload.full_access,
        tables=payload.tables,
        actor=_admin.userId,
    )
    await commitGrantWrite(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/roles/{roleId}", status_code=status.HTTP_204_NO_CONTENT)
async def replaceRoleTableGrants(
    roleId: int,
    payload: TableGrantsPayload,
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> Response:
    """set-replace：角色在该数据源上的表级授权。"""
    await replaceSubjectTableGrants(
        session,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=roleId,
        datasourceId=payload.datasource_id,
        fullAccess=payload.full_access,
        tables=payload.tables,
        actor=_admin.userId,
    )
    await commitGrantWrite(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/organizations/{organizationId}", status_code=status.HTTP_204_NO_CONTENT)
async def replaceOrganizationTableGrants(
    organizationId: int,
    payload: TableGrantsPayload,
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> Response:
    """set-replace：组织在该数据源上的表级授权。"""
    await replaceSubjectTableGrants(
        session,
        subjectType=GrantSubjectType.ORGANIZATION.value,
        subjectId=organizationId,
        datasourceId=payload.datasource_id,
        fullAccess=payload.full_access,
        tables=payload.tables,
        actor=_admin.userId,
    )
    await commitGrantWrite(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("", response_model=list[DataPermissionGrantRead])
async def listTableGrants(
    datasourceId: int = Query(..., description="数据源 id"),
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> list[DataPermissionGrantRead]:
    """列出该数据源上的全部表级授权行（授权矩阵视图：admin only）。"""
    await _requireDatasource(session, datasourceId)
    rows = await listGrants(session, datasourceId=datasourceId)
    return [_toGrantRead(row) for row in rows]


@router.get("/effective", response_model=EffectiveTableAccessRead)
async def getEffectiveTableAccess(
    datasourceId: int = Query(..., description="数据源 id"),
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> EffectiveTableAccessRead:
    """当前登录用户在该数据源上的有效授权集（任何登录用户）。

    - 身份不可解析（无 DB 用户）⇒ **空集**（不放行）。
    - 数据源未启用表级权限开关 ⇒ **不过滤**（``fullAccess=true``：开关关闭时
      执行层不做任何表级校验）。
    - 开关开启 ⇒ 三主体并集（与执行层守卫同一份解析）。
    """
    datasource = await _requireDatasource(session, datasourceId)
    if not datasource.table_acl_enabled:
        return EffectiveTableAccessRead(full_access=True, tables=[])
    if currentUser.dbUserId is None:
        # 身份不可解析 ⇒ 无法确定授权集 ⇒ 空集（fail-closed，不放行）。
        return EffectiveTableAccessRead(full_access=False, tables=[])
    access = await getDataPermissionService().resolveEffective(
        session, user_id=currentUser.dbUserId, datasource_id=datasourceId
    )
    return EffectiveTableAccessRead(
        full_access=access.fullAccess,
        tables=sorted(access.tables),
    )


@router.get("/feature-access", response_model=FeatureAccessRead)
async def getFeatureAccess(
    datasourceId: int = Query(..., description="数据源 id"),
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> FeatureAccessRead:
    """当前登录用户在该数据源上的确定性功能可用性（任何登录用户）。

    spec §10/§13：功能入口按「所需表是否在有效授权集内」隐藏，而不是让用户点进
    去收 403。物理表由后端本体绑定解析（前端硬编码必漂移），见
    ``data_permission_feature_access``。

    - 数据源未启用表级权限开关 ⇒ **全 allowed**（与开关上线前一致）；
    - 身份不可解析（无 DB 用户）⇒ 空授权集（fail-closed；类未绑定仍 allowed）；
    - 与 ``GET /effective`` 共用同一份 ``resolveEffective``（口径不漂移）。
    """
    datasource = await _requireDatasource(session, datasourceId)
    if not datasource.table_acl_enabled:
        allAllowed = [
            FeatureAccessItemRead(code=code, allowed=True, missing_tables=[])
            for code in FEATURE_REQUIRED_CLASSES
        ]
        return FeatureAccessRead(features=allAllowed)

    results = await computeFeatureAccess(
        session,
        user_id=currentUser.dbUserId,
        datasource_id=datasourceId,
    )
    return FeatureAccessRead(
        features=[
            FeatureAccessItemRead(
                code=result.code,
                allowed=result.allowed,
                missing_tables=list(result.missingTables),
            )
            for result in results
        ]
    )


@router.delete("/{grantId}", status_code=status.HTTP_204_NO_CONTENT)
async def deleteTableGrant(
    grantId: int,
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> Response:
    """删除单条表级授权（admin only）。"""
    await deleteGrant(session, grantId=grantId, actor=_admin.userId)
    await commitGrantWrite(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
