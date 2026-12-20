"""ONT-05 规则函数与动作绑定 REST 端点（隔离沙箱）。

路由只在 ``ENABLE_ONTOLOGY_ACTIONS=true`` 时注册（见 ``main.py`` / ``_testapp.py``）。
**默认关闭**；即使误开，非沙箱环境也会在服务入口被拒绝。

- 配置面（admin）：注册能力 / 保存绑定 / 禁用能力
- 执行面（登录 + 服务端角色/组织）：试算 / 授权 / 批准 / 拒绝 / 撤销 / 执行 / 恢复 / 运行追踪

本组端点**只**写隔离沙箱账本与隔离审计，不触碰真实业务表、工作流、outbox、
队列或任何外部系统。
"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.schemas.ontology_actions import (
    ActionDecisionRead,
    ActionDryRunRequest,
    ActionExecuteRequest,
    BindingRead,
    BindingUpsertRequest,
    CapabilitiesView,
    CapabilityCreateRequest,
    CapabilityDisableRequest,
    CapabilityRead,
    GrantCreateRequest,
    GrantDecisionRequest,
    GrantRead,
    RunDetailRead,
)
from app.services.ont05_dry_run_service import Ont05DryRunService
from app.services.ont05_execution_service import Ont05ExecutionService
from app.services.ont05_grant_service import Ont05GrantService
from app.services.ont05_registry_service import Ont05RegistryService
from app.services.ont05_run_service import Ont05RunService

router = APIRouter(
    prefix="/ontology-actions",
    tags=["ontology-actions"],
    dependencies=[Depends(getCurrentUser)],
)


def _noStore(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def getOnt05RegistryService() -> Ont05RegistryService:
    return Ont05RegistryService()


def getOnt05DryRunService() -> Ont05DryRunService:
    return Ont05DryRunService()


def getOnt05GrantService() -> Ont05GrantService:
    return Ont05GrantService()


def getOnt05ExecutionService() -> Ont05ExecutionService:
    return Ont05ExecutionService()


def getOnt05RunService() -> Ont05RunService:
    return Ont05RunService()


@router.get("/capabilities", response_model=CapabilitiesView)
async def listCapabilities(
    response: Response,
    objectCode: str | None = Query(default=None, max_length=20),
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: Ont05RegistryService = Depends(getOnt05RegistryService),
) -> CapabilitiesView:
    """能力与对象绑定清单（含状态 / 禁用原因 / 可用性；历史版本保留）。"""
    _noStore(response)
    return await service.listView(session, objectCode=objectCode)


@router.post("/capabilities", response_model=CapabilityRead)
async def registerCapability(
    response: Response,
    payload: CapabilityCreateRequest,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: Ont05RegistryService = Depends(getOnt05RegistryService),
) -> CapabilityRead:
    """注册规则 / 只读函数 / 受控动作（仅内置白名单 handler）。"""
    _noStore(response)
    return await service.registerCapability(
        session, payload, actor=admin.userId
    )


@router.post(
    "/capabilities/{capabilityId}/disable", response_model=CapabilityRead
)
async def disableCapability(
    response: Response,
    capabilityId: int,
    payload: CapabilityDisableRequest,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: Ont05RegistryService = Depends(getOnt05RegistryService),
) -> CapabilityRead:
    """禁用能力（最终执行点会重新直读 DB 复查，旧缓存不得绕过）。"""
    _noStore(response)
    return await service.disableCapability(
        session, capabilityId, payload, actor=admin.userId
    )


@router.put("/bindings", response_model=BindingRead)
async def upsertBinding(
    response: Response,
    payload: BindingUpsertRequest,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: Ont05RegistryService = Depends(getOnt05RegistryService),
) -> BindingRead:
    """保存对象 ↔ 能力绑定（乐观并发 revision；仅注册且启用的能力）。"""
    _noStore(response)
    return await service.upsertBinding(session, payload, actor=admin.userId)


@router.post("/dry-run", response_model=ActionDecisionRead)
async def dryRunAction(
    response: Response,
    payload: ActionDryRunRequest,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: Ont05DryRunService = Depends(getOnt05DryRunService),
) -> ActionDecisionRead:
    """只读试算：无授权、无模拟登记、无真实副作用。"""
    _noStore(response)
    return await service.dryRun(session, payload, user)


@router.post("/grants", response_model=GrantRead)
async def createGrant(
    response: Response,
    payload: GrantCreateRequest,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: Ont05GrantService = Depends(getOnt05GrantService),
) -> GrantRead:
    """为有效预览申请沙箱授权（独立授权员审批）。"""
    _noStore(response)
    return await service.createGrant(session, payload, user)


@router.post("/grants/{grantId}/approve", response_model=GrantRead)
async def approveGrant(
    response: Response,
    grantId: str,
    payload: GrantDecisionRequest,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: Ont05GrantService = Depends(getOnt05GrantService),
) -> GrantRead:
    """独立授权员批准（禁止自批；过期/漂移拒绝）。"""
    _noStore(response)
    return await service.approveGrant(session, grantId, payload, user)


@router.post("/grants/{grantId}/reject", response_model=GrantRead)
async def rejectGrant(
    response: Response,
    grantId: str,
    payload: GrantDecisionRequest,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: Ont05GrantService = Depends(getOnt05GrantService),
) -> GrantRead:
    """独立授权员驳回。"""
    _noStore(response)
    return await service.rejectGrant(session, grantId, payload, user)


@router.post("/grants/{grantId}/revoke", response_model=GrantRead)
async def revokeGrant(
    response: Response,
    grantId: str,
    payload: GrantDecisionRequest,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: Ont05GrantService = Depends(getOnt05GrantService),
) -> GrantRead:
    """独立授权员撤销已批准的授权凭据。"""
    _noStore(response)
    return await service.revokeGrant(session, grantId, payload, user)


@router.post("/execute", response_model=ActionDecisionRead)
async def executeAction(
    response: Response,
    payload: ActionExecuteRequest,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: Ont05ExecutionService = Depends(getOnt05ExecutionService),
) -> ActionDecisionRead:
    """执行沙箱动作（原子抢占 → 执行点重验 → 模拟登记 → 关联运行）。"""
    _noStore(response)
    return await service.execute(session, payload, user)


@router.get("/intents/{intentId}/execution", response_model=ActionDecisionRead)
async def getIntentExecution(
    response: Response,
    intentId: str,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: Ont05ExecutionService = Depends(getOnt05ExecutionService),
) -> ActionDecisionRead:
    """按服务端逻辑意图查询执行状态（丢响应 / 未知状态先查账）。"""
    _noStore(response)
    return await service.getExecution(session, intentId, user)


@router.get("/runs/{runId}", response_model=RunDetailRead)
async def getRunDetail(
    response: Response,
    runId: str,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: Ont05RunService = Depends(getOnt05RunService),
) -> RunDetailRead:
    """运行详情与脱敏时间线（仅同组织可见）。"""
    _noStore(response)
    return await service.getRunDetail(session, runId, user)


@router.post("/runs/{runId}/recover", response_model=RunDetailRead)
async def recoverRun(
    response: Response,
    runId: str,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: Ont05RunService = Depends(getOnt05RunService),
) -> RunDetailRead:
    """中断恢复：重新核验授权与禁用状态；无法证明状态则冻结待核查。"""
    _noStore(response)
    return await service.recover(session, runId, user)
