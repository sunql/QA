"""C4 受控查询契约的只读 REST 端点（P1-04 · V1.4）。

- ``POST /api/v1/semantic/query/plan``：把结构化 C4 请求编译成规范化查询
  计划 + 语义版本标识（**不执行**业务查询；执行由授权查询服务按同一 DTO
  回填 rows / total / instanceRef，沿用 ``business_db_pool`` 只读守卫）。

门禁分层（与 ``semantic/knowledge`` 同构）：
- 登录即可（``getCurrentUser``）；路由级 ``mustChangePasswordGuard`` /
  ``rateLimitDep`` / ``getDataAccessScope`` 由 ``main.py`` / ``_testapp.py``
  在 ``include_router`` 时统一挂载；
- 授权口径由服务端从 ``CurrentUser`` 推导（不信任请求体里的角色 / 组织 /
  数据源；请求 DTO ``extra="forbid"`` ⇒ 任意 SQL / 数据源覆盖字段直接 422）；
- 响应一律 ``Cache-Control: no-store``（含语义版本标识与过滤条件）。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.controlled_query_schemas import (
    ControlledQueryPlanRead,
    ControlledQueryRequest,
)
from app.infrastructure.rate_limit import enforceRouteLimit
from app.services.runtime_semantic_compiler import compileRuntimeControlledQuery

#: 端点级限流桶（领域:动作 常量，不用 URL 路径）。
SEMANTIC_QUERY_LIMIT = "60/minute"
SEMANTIC_QUERY_LIMIT_SCOPE = "semantic:query"

router = APIRouter(tags=["semantic-query"])


@router.post("/plan", response_model=ControlledQueryPlanRead)
async def compileQueryPlan(
    request: Request,
    body: ControlledQueryRequest,
    response: Response,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> ControlledQueryPlanRead:
    """把 C4 结构化请求编译为受控查询计划（含语义版本标识）。"""
    enforceRouteLimit(request, SEMANTIC_QUERY_LIMIT, SEMANTIC_QUERY_LIMIT_SCOPE)
    response.headers["Cache-Control"] = "no-store"
    return await compileRuntimeControlledQuery(session, body, user=user)
