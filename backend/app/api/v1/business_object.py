"""业务对象 REST 端点 (Phase 4.4)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.exceptions import PermissionDeniedError
from app.domain.schemas import (
    BusinessObjectCodeType,
    BusinessObjectCreate,
    BusinessObjectRead,
    BusinessObjectUpdate,
)
from app.services.business_object_scope import resolveObjectDirectoryScope
from app.services.business_object_service import BusinessObjectService
from app.services.messages_zh import MSG_BUSINESS_OBJECT_ACCESS_DENIED

router = APIRouter(
    prefix="/business-objects",
    tags=["business-object"],
    dependencies=[Depends(getCurrentUser)],
)


def getBusinessObjectService() -> BusinessObjectService:
    return BusinessObjectService()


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
    user: CurrentUser = Depends(getCurrentUser),
) -> BusinessObjectRead:
    row = await service.createObject(session, payload, actor=user.userId)
    return await service.buildRead(session, row)


@router.put("/{code}", response_model=BusinessObjectRead)
async def updateBusinessObject(
    payload: BusinessObjectUpdate,
    code: BusinessObjectCodeType = Path(...),
    session: AsyncSession = Depends(getDb),
    service: BusinessObjectService = Depends(getBusinessObjectService),
) -> BusinessObjectRead:
    row = await service.updateObject(session, code, payload)
    return await service.buildRead(session, row)


@router.delete("/{code}", status_code=status.HTTP_204_NO_CONTENT)
async def deleteBusinessObject(
    code: BusinessObjectCodeType = Path(...),
    session: AsyncSession = Depends(getDb),
    service: BusinessObjectService = Depends(getBusinessObjectService),
) -> None:
    await service.deleteObject(session, code)
