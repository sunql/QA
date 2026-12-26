"""APP-02 · 普通用户应用入口 API（挂载 /api/v1/me/ai-applications）。

与 ``/api/v1/ai-applications/{appKey}`` 分前缀：避开动态 ``{appKey}`` 路由，
避免 ``me`` 被当成应用稳定键；沿用 ``ENABLE_AI_APPLICATIONS`` 整组注册 +
``getCurrentUser``（登录即可，权限由服务端按 DB 身份批量预筛）。
"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.ai_application_schemas import MyAiApplicationListRead
from app.services.me_ai_applications import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    listMyApplications,
)

router = APIRouter(prefix="/me/ai-applications", tags=["me-ai-applications"])


@router.get(
    "",
    response_model=MyAiApplicationListRead,
    summary="我的已发布应用目录（按当前身份批量预筛，分页/总数只含获准结果）",
)
async def listMyAiApplications(
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> MyAiApplicationListRead:
    return await listMyApplications(session, currentUser, limit=limit, offset=offset)
