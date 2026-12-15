"""对象工作台 REST 端点（ONT-02）。

- ``GET  /object-workbench/{code}``                对象上下文（主类/关联类/字段/指标/Join/语义关系/能力位）
- ``PUT  /object-workbench/{code}/fields/{propId}`` 字段写入（乐观并发；共享类禁写）
- ``GET  /object-workbench/modeling-check``         建模向导「查重」

权限口径：
- 读：登录即可（与既有 ``GET /business-objects/{code}`` 同级）。
- 写：**admin**（本体治理写面惯例；非 admin 走受控原入口 ``/ontology``）。
  对象级目录过滤（P0-01 契约项 3）尚未接线 ⇒ 维护能力按 admin 口径保守执行。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.schemas.object_workbench import (
    ObjectFieldUpdate,
    ObjectFieldUpdateResult,
    ObjectModelingCheck,
    ObjectWorkbenchKpiAttach,
    ObjectWorkbenchKpiOption,
    ObjectWorkbenchRead,
)
from app.services.object_workbench_service import ObjectWorkbenchService

router = APIRouter(
    prefix="/object-workbench",
    tags=["object-workbench"],
    dependencies=[Depends(getCurrentUser)],
)


def getObjectWorkbenchService() -> ObjectWorkbenchService:
    return ObjectWorkbenchService()


@router.get("/modeling-check", response_model=ObjectModelingCheck)
async def checkObjectModeling(
    code: str | None = Query(default=None, max_length=20),
    className: str | None = Query(default=None, max_length=100),
    session: AsyncSession = Depends(getDb),
    service: ObjectWorkbenchService = Depends(getObjectWorkbenchService),
) -> ObjectModelingCheck:
    """建模向导「查重」：对象 code / 本体类名是否已被占用。

    ⚠️ 必须声明在 ``/{code}`` **之前**：FastAPI 按声明顺序匹配，否则
    ``/modeling-check`` 会被 ``/{code}`` 吞掉。
    """
    return await service.checkModelingDuplicates(
        session, code=code, className=className
    )


@router.get("/{code}", response_model=ObjectWorkbenchRead)
async def getObjectWorkbench(
    code: str = Path(..., max_length=20),
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(getCurrentUser),
    service: ObjectWorkbenchService = Depends(getObjectWorkbenchService),
) -> ObjectWorkbenchRead:
    """对象工作台上下文（一次装配，前端不做二次拼装）。"""
    canMaintain = "admin" in (user.roles or ())
    return await service.buildWorkbench(
        session, code, userId=user.dbUserId, canMaintain=canMaintain
    )


@router.put("/{code}/fields/{propertyId}", response_model=ObjectFieldUpdateResult)
async def updateObjectWorkbenchField(
    code: str,
    propertyId: int,
    payload: ObjectFieldUpdate,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
    service: ObjectWorkbenchService = Depends(getObjectWorkbenchService),
) -> ObjectFieldUpdateResult:
    """字段写入。

    - 版本不匹配 ⇒ 409（``details.code = REVISION_CONFLICT``，回传服务端当前值）。
    - 共享类 ⇒ 409（``details.code = SHARED_FIELD_BLOCKED``，回传受影响对象）。
    """
    return await service.updateField(
        session, code, propertyId, payload, actor=user.userId
    )


# ── 业务能力：指标挂载（ONT-02）────────────────────────────────────────
# 指标本体口径不动（ontology_metric 仍是 SSOT）；这里只记「对象 ↔ 指标」的
# **显式挂载**（business_object_metric）。写面 = admin（与字段写入口径一致）。


@router.get("/{code}/kpis/attachable", response_model=list[ObjectWorkbenchKpiOption])
async def listAttachableKpis(
    code: str = Path(..., max_length=20),
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(getCurrentUser),
    service: ObjectWorkbenchService = Depends(getObjectWorkbenchService),
) -> list[ObjectWorkbenchKpiOption]:
    """可关联的**业务指标**清单（KPI 目录口径 + 是否已关联到本对象）。"""
    return await service.listKpiOptions(session, code)


@router.post("/{code}/kpis", response_model=list[int])
async def attachObjectWorkbenchKpis(
    code: str,
    payload: ObjectWorkbenchKpiAttach,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
    service: ObjectWorkbenchService = Depends(getObjectWorkbenchService),
) -> list[int]:
    """关联业务指标到业务对象（幂等：已关联的跳过；返回本次新增的 kpi id）。"""
    return await service.attachKpis(
        session, code=code, kpiIds=payload.kpi_ids, actor=user.userId
    )


@router.delete("/{code}/kpis/{kpiId}", status_code=status.HTTP_204_NO_CONTENT)
async def detachObjectWorkbenchKpi(
    code: str,
    kpiId: int,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
    service: ObjectWorkbenchService = Depends(getObjectWorkbenchService),
) -> Response:
    """取消关联（未关联 ⇒ 404）。"""
    await service.detachKpi(session, code=code, kpiId=kpiId)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
