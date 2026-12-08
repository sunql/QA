"""默认首页端点（批 6 T4）。

鉴权：登录即可（非 admin-only —— 这是每个人的工作台）。
"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.dependencies import CurrentUser, getCurrentUser
from app.domain.home_schemas import HomeOverview
from app.infrastructure.database import getSessionFactory
from app.services.home_dashboard_service import collectHomeOverview

router = APIRouter(prefix="/home", tags=["home"])


@router.get("/overview", response_model=HomeOverview)
async def readHomeOverview(
    _user: CurrentUser = Depends(getCurrentUser),
) -> HomeOverview:
    """首页汇总（六块：问候 / 指标 / 待办 / 近期提问 / 本体资产 / 收藏）。

    事务契约：只读快照的 ``SET TRANSACTION ... READ ONLY`` 必须是**会话首句**
    ⇒ service 内部**新建** session factory 会话，**不**复用 ``Depends(getDb)``
    的请求级会话（后者已开隐式事务 ⇒ 快照失效）。

    降级：待办块单独失败时降级为「不可用」（``approvals.available=false``），
    其余五块照常返回；整页失败 ⇒ 5xx（前端整页错误态，设计稿 §5）。
    """
    overview = await collectHomeOverview(getSessionFactory(), user=_user)
    return HomeOverview.model_validate(overview)
