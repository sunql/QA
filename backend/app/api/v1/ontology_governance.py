"""本体治理面板 REST 端点（ONT-03 · V1.4）。

路由只在 ``ENABLE_ONTOLOGY_GOVERNANCE=true`` 时注册（见 ``main.py`` / ``_testapp.py``）
⇒ **开关关闭时整组 404**，工作台回落到原页面（任务书 T02「开关关闭可返回原工作台」）。

权限口径
--------
- **读**：登录即可（与 ``GET /object-workbench/{code}`` 同级）⇒ 工作台页签
  对普通用户可见，但**内容按角色收窄**。
- **不给**普通用户的东西（服务端不下发，不是前端隐藏）：
  草稿备注、提交人、内部检查结论；责任人身份只对管理员下发。

⚠️ 本组端点**只读** ⇒ 不引入新的治理写面（治理表的直写问题见
``object_workbench_service`` 的口径：本体表无草稿 / 生效版分离）。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.schemas.ontology_governance import GovernancePanelRead
from app.services.ontology_governance_service import OntologyGovernanceService

router = APIRouter(tags=["ontology-governance"])


def _noStore(response: Response) -> None:
    """治理面板不进浏览器 / 代理缓存（含待办与影响面）。"""
    response.headers["Cache-Control"] = "no-store"


def getOntologyGovernanceService() -> OntologyGovernanceService:
    return OntologyGovernanceService()


@router.get("/workbench/{code}", response_model=GovernancePanelRead)
async def getObjectGovernancePanel(
    response: Response,
    code: str = Path(..., max_length=20),
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(getCurrentUser),
    service: OntologyGovernanceService = Depends(getOntologyGovernanceService),
) -> GovernancePanelRead:
    """对象工作台的治理面板（待办 + 差异 + 影响面，一次装配）。"""
    _noStore(response)
    canMaintain = "admin" in (user.roles or ())
    return await service.buildPanel(
        session, code, userId=user.dbUserId, canMaintain=canMaintain
    )
