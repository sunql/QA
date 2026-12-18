"""业务对象 REST 端点 (Phase 4.4)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.exceptions import PermissionDeniedError
from app.domain.models import BusinessObject
from app.domain.schemas import (
    BusinessObjectCodeType,
    BusinessObjectCreate,
    BusinessObjectRead,
    BusinessObjectUpdate,
)
from app.services.business_object_scope import (
    hasMaintenanceGrant,
    resolveObjectDirectoryScope,
)
from app.services.business_object_service import BusinessObjectService
from app.services.messages_zh import (
    MSG_BUSINESS_OBJECT_ACCESS_DENIED,
    MSG_BUSINESS_OBJECT_MAINTAIN_DENIED,
)

router = APIRouter(
    prefix="/business-objects",
    tags=["business-object"],
    dependencies=[Depends(getCurrentUser)],
)


def getBusinessObjectService() -> BusinessObjectService:
    return BusinessObjectService()


async def requireMaintenanceGrant(
    user: CurrentUser = Depends(getCurrentUser),
) -> CurrentUser:
    """**新建**的维护闸门：调用方须有维护权（admin 且身份可核验）。

    D02 · V1.4：业务对象的**写**（新建/改/删）此前只挂 ``getCurrentUser``
    ⇒ 任何登录用户都能新建/改/删业务对象（含改主域与附域）。V1.3 的
    ``6505765a`` 只覆盖**读**范围 ⇒ 写侧是已知缺口。

    复用既有权限服务（``business_object_scope.hasMaintenanceGrant``，与目录读
    范围同一 admin 判定口径）⇒ **不新造权限表、不新造角色**。
    """

    if not hasMaintenanceGrant(user):
        raise PermissionDeniedError(MSG_BUSINESS_OBJECT_MAINTAIN_DENIED)
    return user


async def requireObjectMaintenance(
    code: str = Path(...),
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(getCurrentUser),
) -> None:
    """**改/删**的维护闸门：目标对象须在调用方的**维护范围**内。

    复用既有目录范围服务的 ``maintenanceCodes``（可读 ≠ 可维护：analyst 能
    看见 PO，但不可改它）。维护范围为空（无可维护对象 / 身份不可解析）⇒ 拒绝。

    拒绝文案**不带**对象 code / 名称 / 域 ⇒ 403 响应不回传受限元数据
    （防枚举侧信道，与读侧同口径）。
    """

    objects = list(
        (await session.execute(select(BusinessObject))).scalars().all()
    )
    scope = await resolveObjectDirectoryScope(session, user=user, objects=objects)
    if code not in scope.maintenanceCodes:
        raise PermissionDeniedError(MSG_BUSINESS_OBJECT_MAINTAIN_DENIED)


@router.get("", response_model=list[BusinessObjectRead])
async def listBusinessObjects(
    response: Response,
    session: AsyncSession = Depends(getDb),
    service: BusinessObjectService = Depends(getBusinessObjectService),
    user: CurrentUser = Depends(getCurrentUser),
) -> list[BusinessObjectRead]:
    response.headers["Cache-Control"] = "no-store"
    # ONT-01.T05：批量装配（1 条对象 + 1 条附域），不再逐行 buildRead（N+1）。
    # D02：先按 P0-01 对象授权契约解析可见 code 集，再装配响应
    #（过滤发生在搜索/统计/排序/分页之前，隐藏对象不露名称与计数）。
    rows = await service.listObjects(session)
    scope = await resolveObjectDirectoryScope(session, user=user, objects=rows)
    visibleRows = [row for row in rows if row.code in scope.visibleCodes]
    return await service.listObjectReads(session, rows=visibleRows)


@router.get("/{code}", response_model=BusinessObjectRead)
async def getBusinessObject(
    response: Response,
    code: BusinessObjectCodeType = Path(...),
    session: AsyncSession = Depends(getDb),
    service: BusinessObjectService = Depends(getBusinessObjectService),
    user: CurrentUser = Depends(getCurrentUser),
) -> BusinessObjectRead:
    response.headers["Cache-Control"] = "no-store"
    row = await service.getObject(session, code)
    scope = await resolveObjectDirectoryScope(session, user=user, objects=[row])
    if row.code not in scope.visibleCodes:
        # 拒绝且不返回受限元数据（不暴露名称/域/类/描述）
        raise PermissionDeniedError(MSG_BUSINESS_OBJECT_ACCESS_DENIED)
    return await service.buildRead(session, row)


@router.post(
    "", response_model=BusinessObjectRead, status_code=status.HTTP_201_CREATED
)
async def createBusinessObject(
    payload: BusinessObjectCreate,
    session: AsyncSession = Depends(getDb),
    service: BusinessObjectService = Depends(getBusinessObjectService),
    user: CurrentUser = Depends(requireMaintenanceGrant),
) -> BusinessObjectRead:
    row = await service.createObject(session, payload, actor=user.userId)
    return await service.buildRead(session, row)


@router.put("/{code}", response_model=BusinessObjectRead)
async def updateBusinessObject(
    payload: BusinessObjectUpdate,
    code: BusinessObjectCodeType = Path(...),
    session: AsyncSession = Depends(getDb),
    service: BusinessObjectService = Depends(getBusinessObjectService),
    _maintenance: None = Depends(requireObjectMaintenance),
) -> BusinessObjectRead:
    row = await service.updateObject(session, code, payload)
    return await service.buildRead(session, row)


@router.delete("/{code}", status_code=status.HTTP_204_NO_CONTENT)
async def deleteBusinessObject(
    code: BusinessObjectCodeType = Path(...),
    session: AsyncSession = Depends(getDb),
    service: BusinessObjectService = Depends(getBusinessObjectService),
    _maintenance: None = Depends(requireObjectMaintenance),
) -> None:
    await service.deleteObject(session, code)
