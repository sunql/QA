"""模型配置 CRUD 路由。

GET    /api/v1/models                 列出
POST   /api/v1/models                 创建
GET    /api/v1/models/{configId}      获取
PUT    /api/v1/models/{configId}      更新
DELETE /api/v1/models/{configId}      停用（软删除）

X1 防御纵深（QA-1012-01 #1）：POST/PUT/DELETE 在路由层
``Depends(requireAdmin)`` 之外，**显式**把 ``user`` 作为 ``actor=`` 传入
``ModelConfigService``。即使未来某次 refactor 误删路由层 admin 守卫，
service 层 ``_requireAdminActor`` 仍会兜底拒绝非 admin。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, requireAdmin
from app.domain.error_messages import MSG_PARAM_ACTIVE_ONLY_MODELS
from app.domain.schemas import (
    LlmConfigCreate,
    LlmConfigDefaults,
    LlmConfigRead,
    LlmConfigUpdate,
    llmConfigDefaults,
)
from app.infrastructure.database import getDb
from app.services.model_config_service import ModelConfigService

router = APIRouter(dependencies=[Depends(getCurrentUser)])


@router.get("", response_model=list[LlmConfigRead])
async def listModels(
    activeOnly: bool = Query(default=False, description=MSG_PARAM_ACTIVE_ONLY_MODELS),
    session: AsyncSession = Depends(getDb),
) -> list[LlmConfigRead]:
    svc = ModelConfigService()
    configs = await svc.list(session, activeOnly=activeOnly)
    return [LlmConfigRead.model_validate(c) for c in configs]


@router.post("", response_model=LlmConfigRead, status_code=201)
async def createModel(
    dto: LlmConfigCreate,
    user: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> LlmConfigRead:
    svc = ModelConfigService()
    config = await svc.create(session, dto, actor=user)
    return LlmConfigRead.model_validate(config)


@router.get("/defaults", response_model=LlmConfigDefaults)
async def getModelDefaults() -> LlmConfigDefaults:
    """新建模型配置的默认值（V1.4 D04.03：前端新建页唯一来源）。

    声明在 ``/{configId}`` 之前，避免字面量段被路径参数吞掉。
    """
    return llmConfigDefaults()


@router.get("/{configId}", response_model=LlmConfigRead)
async def getModel(configId: int, session: AsyncSession = Depends(getDb)) -> LlmConfigRead:
    svc = ModelConfigService()
    config = await svc.get(session, configId)
    return LlmConfigRead.model_validate(config)


@router.put("/{configId}", response_model=LlmConfigRead)
async def updateModel(
    configId: int,
    dto: LlmConfigUpdate,
    user: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> LlmConfigRead:
    svc = ModelConfigService()
    config = await svc.update(session, configId, dto, actor=user)
    return LlmConfigRead.model_validate(config)


@router.delete("/{configId}", status_code=204)
async def deleteModel(
    configId: int,
    user: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> None:
    svc = ModelConfigService()
    await svc.deactivate(session, configId, actor=user)
