"""反馈闭环端点（OPS-01 · V1.5.1 D 线）。

端点（**全部 admin-only**）：

- ``POST /api/v1/ops-feedback/ingest``            导入反馈成闭环案件（幂等）；
- ``GET  /api/v1/ops-feedback/cases``             案件列表；
- ``GET  /api/v1/ops-feedback/cases/{caseId}``    案件详情（含事件历史）；
- ``POST /api/v1/ops-feedback/cases/{caseId}/attribution``   归因；
- ``POST /api/v1/ops-feedback/cases/{caseId}/arbitration``   争议裁定；
- ``POST /api/v1/ops-feedback/cases/{caseId}/approval``      题目审批（批准 / 驳回）；
- ``POST /api/v1/ops-feedback/cases/{caseId}/replay``        修复重放登记；
- ``POST /api/v1/ops-feedback/cases/{caseId}/close``         关闭；
- ``GET  /api/v1/ops-feedback/cases/{caseId}/comparison``    同题目版本对比；
- ``GET  /api/v1/ops-feedback/cases/{caseId}/trace``          反馈追踪标识（供 B4 回链）；
- ``GET  /api/v1/ops-feedback/official-samples``             正式评分分母。

⚠️ **admin-only 的理由**：闭环涉及跨组织的归因裁定与题目审批，且案件可追溯到
他人的提问 ⇒ 不应给普通登录用户。

⚠️ **开关**：``ENABLE_OPS_METRICS`` 默认关 ⇒ 关闭时整组端点 404；**原调用明细
与审批历史保留在库里**（回退 = 关开关，不删数据）。
"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getDb, requireAdmin
from app.domain.exceptions import NotFoundError
from app.domain.ops_feedback_models import (
    OpsFeedbackCase,
)
from app.domain.schemas import CamelModel
from app.services.ops_feedback.comparison import compareExecutions
from app.services.ops_feedback.service import (
    CASE_PAGE_MAX,
    INGEST_BATCH_MAX,
    approveCase,
    arbitrateCase,
    attributeCase,
    closeCase,
    ingestFeedback,
    listCases,
    listEvents,
    officialSampleStats,
    registerReplay,
    rejectCase,
)
from app.services.ops_feedback.trace import buildCaseTrace
from app.services.ops_metrics.service import OpsScope, loadFacts

router = APIRouter(prefix="/ops-feedback", tags=["ops-feedback"])

#: 运营端点的开关名（默认关 ⇒ 404）。
OPS_FEEDBACK_SWITCH = "ENABLE_OPS_METRICS"


def opsFeedbackEnabled() -> bool:
    """开关读取（**每次都读**）。"""
    from app.config import getSettings

    return bool(getSettings().enableOpsMetrics)


def _requireEnabled() -> None:
    if not opsFeedbackEnabled():
        raise HTTPException(status_code=404, detail="AI 运营反馈闭环未启用")


def _actorOf(user: CurrentUser) -> str:
    return str(getattr(user, "userId", "") or "")[:100]


# ===== 请求体 =====


class IngestRequest(CamelModel):
    model_config = {"extra": "forbid"}

    limit: int = Field(default=INGEST_BATCH_MAX, ge=1, le=INGEST_BATCH_MAX)


class AttributionRequest(CamelModel):
    model_config = {"extra": "forbid"}

    attribution: str = Field(..., description="归因类别")
    note: str | None = Field(default=None, max_length=1000)
    owner_package: str | None = Field(default=None, max_length=64)
    first_failure_note: str | None = Field(default=None, max_length=1000)


class ArbitrationRequest(CamelModel):
    model_config = {"extra": "forbid"}

    arbitration: str = Field(..., description="裁定结果")
    note: str | None = Field(default=None, max_length=1000)


class ApprovalRequest(CamelModel):
    model_config = {"extra": "forbid"}

    approved: bool = Field(..., description="true = 批准（进正式评分）；false = 驳回")
    note: str | None = Field(default=None, max_length=1000)


class ReplayRequest(CamelModel):
    model_config = {"extra": "forbid"}

    execution_id: str = Field(..., min_length=1, max_length=64)
    note: str | None = Field(default=None, max_length=1000)


class CloseRequest(CamelModel):
    model_config = {"extra": "forbid"}

    note: str | None = Field(default=None, max_length=1000)


# ===== 端点 =====


@router.post("/ingest")
async def ingestOpsFeedback(
    body: IngestRequest,
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> dict[str, Any]:
    """导入反馈成闭环案件（**幂等**：重复导入不重复建案）。"""
    _requireEnabled()
    result = await ingestFeedback(session, _actorOf(_admin), limit=body.limit)
    return result.toDict()


@router.get("/cases")
async def listOpsFeedbackCases(
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    state: Annotated[str | None, Query()] = None,
    sampleKey: Annotated[str | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=CASE_PAGE_MAX)] = 50,
) -> dict[str, Any]:
    """闭环案件列表（分页）。"""
    _requireEnabled()
    total, rows = await listCases(
        session, state=state, sampleKey=sampleKey, offset=offset, limit=limit
    )
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "rows": [row.toDict() for row in rows],
    }


@router.get("/cases/{caseId}")
async def readOpsFeedbackCase(
    caseId: int,
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> dict[str, Any]:
    """案件详情（含事件历史：审批与重跑历史）。"""
    _requireEnabled()
    case = await session.get(OpsFeedbackCase, caseId)
    if case is None:
        raise NotFoundError("反馈闭环案件不存在")
    events = await listEvents(session, caseId)
    return {
        "case": case.toDict(),
        "events": [event.toDict() for event in events],
    }


@router.post("/cases/{caseId}/attribution")
async def attributeOpsFeedbackCase(
    caseId: int,
    body: AttributionRequest,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> dict[str, Any]:
    """归因（记责任包与首个失败）。"""
    _requireEnabled()
    case = await attributeCase(
        session,
        caseId,
        _actorOf(admin),
        attribution=body.attribution,
        note=body.note,
        ownerPackage=body.owner_package,
        firstFailureNote=body.first_failure_note,
    )
    return case.toDict()


@router.post("/cases/{caseId}/arbitration")
async def arbitrateOpsFeedbackCase(
    caseId: int,
    body: ArbitrationRequest,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> dict[str, Any]:
    """争议裁定。"""
    _requireEnabled()
    case = await arbitrateCase(
        session,
        caseId,
        _actorOf(admin),
        arbitration=body.arbitration,
        note=body.note,
    )
    return case.toDict()


@router.post("/cases/{caseId}/approval")
async def approveOpsFeedbackCase(
    caseId: int,
    body: ApprovalRequest,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> dict[str, Any]:
    """题目审批（批准 ⇒ 进正式评分分母；驳回 ⇒ 不进）。"""
    _requireEnabled()
    if body.approved:
        case = await approveCase(
            session, caseId, _actorOf(admin), note=body.note
        )
    else:
        case = await rejectCase(
            session, caseId, _actorOf(admin), note=body.note
        )
    return case.toDict()


@router.post("/cases/{caseId}/replay")
async def replayOpsFeedbackCase(
    caseId: int,
    body: ReplayRequest,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> dict[str, Any]:
    """登记修复重放 ⇒ **新案件**（同一个题目键 ⇒ 不重复入题）。"""
    _requireEnabled()
    original = await session.get(OpsFeedbackCase, caseId)
    if original is None:
        raise NotFoundError("反馈闭环案件不存在")
    await _assertExecutionExists(session, body.execution_id)
    replay = await registerReplay(
        session,
        caseId,
        _actorOf(admin),
        executionId=body.execution_id,
        note=body.note,
    )
    return {
        "original": original.toDict(),
        "replay": replay.toDict(),
    }


@router.post("/cases/{caseId}/close")
async def closeOpsFeedbackCase(
    caseId: int,
    body: CloseRequest,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> dict[str, Any]:
    """关闭闭环。"""
    _requireEnabled()
    case = await closeCase(session, caseId, _actorOf(admin), note=body.note)
    return case.toDict()


@router.get("/cases/{caseId}/comparison")
async def compareOpsFeedbackCase(
    caseId: int,
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    againstCaseId: Annotated[int | None, Query()] = None,
) -> dict[str, Any]:
    """同一题目的版本对比（重放前后）。

    ``againstCaseId`` 缺省 ⇒ 与原案件登记的重放执行对比。
    """
    _requireEnabled()
    case = await session.get(OpsFeedbackCase, caseId)
    if case is None:
        raise NotFoundError("反馈闭环案件不存在")
    other = await _resolveCounterpart(session, case, againstCaseId)
    facts = await loadFacts(session, OpsScope(is_admin=True))
    byExecution = {fact.execution_id: fact for fact in facts}
    before = byExecution.get(case.execution_id)
    after = byExecution.get(other.execution_id)
    if before is None or after is None:
        raise NotFoundError("对比所需的执行记录不存在")
    payload = compareExecutions(before, after)
    payload["sampleKey"] = case.sample_key
    payload["beforeCaseId"] = case.id
    payload["afterCaseId"] = other.id
    return payload


@router.get("/cases/{caseId}/trace")
async def traceOpsFeedbackCase(
    caseId: int,
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> dict[str, Any]:
    """反馈追踪标识（反馈 → 问题 → 原题；供 B4 回链）。

    返回脱敏关联键（题目键 / 执行号 / 运行号 / ``answer:<executionId>`` 对象键）
    与按对象键命中的质量问题号；**不含正文 / 备注原文**。
    """
    _requireEnabled()
    case = await session.get(OpsFeedbackCase, caseId)
    if case is None:
        raise NotFoundError("反馈闭环案件不存在")
    return await buildCaseTrace(session, case)


@router.get("/official-samples")
async def readOpsOfficialSamples(
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> dict[str, Any]:
    """正式评分分母（**唯一题数**；未批准样本不进，重放不重复入题）。"""
    _requireEnabled()
    return await officialSampleStats(session)


# ===== 内部工具 =====


async def _assertExecutionExists(session: AsyncSession, executionId: str) -> None:
    """重放登记前校验执行**真实存在**（不编造执行号）。"""
    facts = await loadFacts(session, OpsScope(is_admin=True))
    known = {fact.execution_id for fact in facts}
    if executionId.strip() not in known:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "EXECUTION_NOT_FOUND",
                "message": "重放执行号不存在（不得登记不存在的执行）",
            },
        )


async def _resolveCounterpart(
    session: AsyncSession,
    case: OpsFeedbackCase,
    againstCaseId: int | None,
) -> OpsFeedbackCase:
    """确定对比的另一端（缺省 = 已登记的重放案件）。"""
    if againstCaseId is not None:
        other = await session.get(OpsFeedbackCase, againstCaseId)
        if other is None:
            raise NotFoundError("对比案件不存在")
        return other
    if case.replay_of_case_id is not None:
        other = await session.get(OpsFeedbackCase, case.replay_of_case_id)
        if other is not None:
            return other
    if case.replay_execution_id:
        other = (
            await session.execute(
                select(OpsFeedbackCase).where(
                    OpsFeedbackCase.execution_id == case.replay_execution_id
                )
            )
        ).scalar_one_or_none()
        if other is not None:
            return other
    raise NotFoundError("该案件没有可对比的重放记录")
