"""运行看板只读端点（批 5c）。"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.dependencies import CurrentUser, requireAdmin
from app.domain.ops_dashboard_schemas import OpsDashboardSummaryRead
from app.infrastructure.database import getSessionFactory
from app.services.ops_dashboard_service import getDashboardSummary

router = APIRouter(prefix="/ops-dashboard", tags=["ops-dashboard"])


@router.get("/summary", response_model=OpsDashboardSummaryRead)
async def readOpsDashboardSummary(
    windowHours: Annotated[int, Query(ge=1, le=720)] = 24,
    recallEngine: Annotated[Literal["baseline", "paddle", "docling"], Query()] = "baseline",
    _admin: CurrentUser = Depends(requireAdmin),
) -> OpsDashboardSummaryRead:
    """看板汇总（admin-only；30s 缓存）。

    `windowHours` ∈ [1, 720]；超出返回 422。`recallEngine` 只允许
    `baseline|paddle|docling`，未知值返回 422。

    事务契约：`getDashboardSummary` 内的 `SET TRANSACTION ... READ ONLY`
    必须是会话首句，因此这里**新建** session factory 会话，不复用
    `Depends(getDb)` 的请求级会话（后者已开隐式事务）。

    口径注记：`timing.index` 的耗时样本按 index run 的 **`created_time`**
    落窗（T4 实现口径），与设计稿「终态落窗」措辞暂时不一致，待控制者
    回写设计稿；端点沿用 service，不做二次过滤。
    """
    summary = await getDashboardSummary(
        getSessionFactory(),
        windowHours=windowHours,
        recallEngine=recallEngine,
    )
    return OpsDashboardSummaryRead.model_validate(summary)
