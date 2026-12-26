"""ONT-08 · AI 辅助本体建模的 REST 端点。

路由（挂载前缀 ``/api/v1/ontology-modeling``）
--------------------------------------------
- ``POST /runs``                发起一次建模提取（**按授权选表和文档**）
- ``GET  /runs``                列建模运行
- ``GET  /runs/{runId}``        运行详情
- ``GET  /candidates``          列候选（含**四件套溯源**）
- ``GET  /candidates/{id}``     候选详情 + 处置流水
- ``POST /candidates/{id}/accept``  接受（**只生成草稿**）
- ``POST /candidates/{id}/modify``  修改后接受（仍只生成草稿）
- ``POST /candidates/{id}/merge``   合并到另一个目标键
- ``POST /candidates/{id}/reject``  驳回（保留历史）
- ``POST /candidates/void``         按批作废未发布候选（已决跳过）
- ``GET  /baseline``              效果基线（候选 vs **固定真值** ⇒ 数字可复算）

门禁分层
--------
- **写**（发起 / 接受 / 修改 / 合并 / 驳回）：``requireAdmin``
  ⇒ 治理写动作（候选 ⇒ 草稿 ⇒ 未来发布）。
- **读**：``getCurrentUser``；但**候选含未确认内容** ⇒ 与「发现候选」同档
  **限 admin**（普通用户看到候选会当成结论）。

红线
----
**接受只生成草稿**（INT-02 单一写入口）⇒ **生效版一个字都不变**；
绝不直接发布、绝不执行生成脚本。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.exceptions import NotFoundError
from app.domain.ontology_modeling_models import ModelingRun
from app.schemas.ontology_modeling import (
    BaselineMetricsRead,
    BaselineTypeMetricsRead,
    CandidateAcceptRequest,
    CandidateMergeRequest,
    CandidateModifyRequest,
    CandidateRejectRequest,
    CandidateReviewRead,
    CandidateVoidRead,
    CandidateVoidRequest,
    ModelingCandidateEventRead,
    ModelingCandidateRead,
    ModelingRunCreate,
    ModelingRunRead,
)
from app.services.ontology_modeling.modeling_baseline import buildBaseline
from app.services.ontology_modeling.modeling_review import OntologyModelingReviewService
from app.services.ontology_modeling.modeling_scope import resolveScope
from app.services.ontology_modeling.modeling_service import OntologyModelingService

router = APIRouter(
    prefix="/ontology-modeling",
    tags=["ontology-modeling"],
    dependencies=[Depends(getCurrentUser)],
)

_modelingService = OntologyModelingService()
_reviewService = OntologyModelingReviewService()

#: 列表分页上限。
_MAX_LIMIT = 200


@router.post("/runs", response_model=ModelingRunRead, status_code=201)
async def createModelingRun(
    payload: ModelingRunCreate,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> ModelingRunRead:
    """发起一次建模提取（授权范围 ⇒ 调模型 ⇒ 落候选）。

    ⚠️ **只产出候选**：绝不写生效表、绝不发布。
    """
    scope = await resolveScope(
        session,
        actor=user,
        sourceId=payload.source_id,
        tableNames=payload.table_names,
        documentIds=payload.document_ids,
    )
    result = await _modelingService.extractCandidates(
        session,
        scope=scope,
        actor=user.userId,
        modelId=payload.model_id,
    )
    run = await session.get(ModelingRun, result.run_id)
    return ModelingRunRead.model_validate(_runPayload(run))


@router.get("/runs", response_model=list[ModelingRunRead])
async def listModelingRuns(
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
    limit: int = Query(default=50, ge=1, le=_MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> list[ModelingRunRead]:
    """列建模运行（**含未确认候选** ⇒ 限 admin）。"""
    from sqlalchemy import select

    rows = (
        (
            await session.execute(
                select(ModelingRun)
                .order_by(ModelingRun.id.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return [ModelingRunRead.model_validate(_runPayload(row)) for row in rows]


@router.get("/runs/{runId}", response_model=ModelingRunRead)
async def getModelingRun(
    runId: int,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> ModelingRunRead:
    """运行详情。"""
    run = await session.get(ModelingRun, runId)
    if run is None:
        raise NotFoundError(f"建模运行 {runId} 不存在")
    return ModelingRunRead.model_validate(_runPayload(run))


@router.get("/candidates", response_model=list[ModelingCandidateRead])
async def listModelingCandidates(
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
    scopeKey: str | None = Query(default=None, description="按版本口径键过滤"),
    candidateType: str | None = Query(default=None, description="按候选类型过滤"),
    status: str | None = Query(default=None, description="按候选状态过滤"),
    limit: int = Query(default=50, ge=1, le=_MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> list[ModelingCandidateRead]:
    """列候选（每条带**来源 / 理由 / 冲突 / 相似对象**）。"""
    rows = await _modelingService.listCandidates(
        session,
        scopeKey=scopeKey,
        candidateType=candidateType,
        status=status,
        limit=limit,
        offset=offset,
        actor=user,
    )
    return [ModelingCandidateRead.model_validate(_candidatePayload(row)) for row in rows]


@router.get("/candidates/{candidateId}", response_model=ModelingCandidateRead)
async def getModelingCandidate(
    candidateId: int,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> ModelingCandidateRead:
    """候选详情（**按当前授权**过滤：撤权后不可见）。"""
    candidate = await _requireVisibleCandidate(
        session, candidateId=candidateId, user=user
    )
    return ModelingCandidateRead.model_validate(_candidatePayload(candidate))


@router.get(
    "/candidates/{candidateId}/events", response_model=list[ModelingCandidateEventRead]
)
async def listModelingCandidateEvents(
    candidateId: int,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> list[ModelingCandidateEventRead]:
    """候选的**处置流水**（驳回历史可查；候选不可见 ⇒ 404）。"""
    await _requireVisibleCandidate(session, candidateId=candidateId, user=user)
    rows = await _modelingService.listEvents(session, candidateId=candidateId)
    return [
        ModelingCandidateEventRead.model_validate(
            {
                "id": row.id,
                "candidateId": row.candidate_id,
                "action": row.action,
                "actor": row.actor,
                "note": row.note,
                "draftRef": row.draft_ref,
                "snapshot": dict(row.snapshot or {}),
                "createdTime": row.created_time,
            }
        )
        for row in rows
    ]


@router.post("/candidates/{candidateId}/accept", response_model=CandidateReviewRead)
async def acceptModelingCandidate(
    candidateId: int,
    payload: CandidateAcceptRequest,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> CandidateReviewRead:
    """接受一条候选 ⇒ **只生成草稿**（生效版不变；撤权候选 ⇒ 404）。"""
    await _requireVisibleCandidate(session, candidateId=candidateId, user=user)
    outcome = await _reviewService.acceptCandidate(
        session,
        candidateId=candidateId,
        actor=user.userId,
        note=payload.note,
    )
    return CandidateReviewRead.model_validate(
        {
            "candidateId": outcome.candidate_id,
            "status": outcome.status,
            "draftRef": outcome.draft_ref,
            "note": outcome.note,
        }
    )


@router.post("/candidates/{candidateId}/modify", response_model=CandidateReviewRead)
async def modifyModelingCandidate(
    candidateId: int,
    payload: CandidateModifyRequest,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> CandidateReviewRead:
    """修改候选载荷后接受（仍**只生成草稿**；撤权候选 ⇒ 404）。"""
    await _requireVisibleCandidate(session, candidateId=candidateId, user=user)
    outcome = await _reviewService.modifyCandidate(
        session,
        candidateId=candidateId,
        actor=user.userId,
        payloadPatch=payload.payload_patch,
        note=payload.note,
    )
    return CandidateReviewRead.model_validate(
        {
            "candidateId": outcome.candidate_id,
            "status": outcome.status,
            "draftRef": outcome.draft_ref,
            "note": outcome.note,
        }
    )


@router.post("/candidates/{candidateId}/merge", response_model=CandidateReviewRead)
async def mergeModelingCandidate(
    candidateId: int,
    payload: CandidateMergeRequest,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> CandidateReviewRead:
    """把候选**合并**到另一个目标键（重复对象 ⇒ 合并，不新增；撤权候选 ⇒ 404）。"""
    await _requireVisibleCandidate(session, candidateId=candidateId, user=user)
    outcome = await _reviewService.mergeCandidate(
        session,
        candidateId=candidateId,
        actor=user.userId,
        mergedIntoKey=payload.merged_into_key,
        note=payload.note,
    )
    return CandidateReviewRead.model_validate(
        {
            "candidateId": outcome.candidate_id,
            "status": outcome.status,
            "draftRef": outcome.draft_ref,
            "note": outcome.note,
        }
    )


@router.post("/candidates/{candidateId}/reject", response_model=CandidateReviewRead)
async def rejectModelingCandidate(
    candidateId: int,
    payload: CandidateRejectRequest,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> CandidateReviewRead:
    """驳回一条候选（**保留历史**；撤权候选 ⇒ 404）。"""
    await _requireVisibleCandidate(session, candidateId=candidateId, user=user)
    outcome = await _reviewService.rejectCandidate(
        session,
        candidateId=candidateId,
        actor=user.userId,
        note=payload.note,
    )
    return CandidateReviewRead.model_validate(
        {
            "candidateId": outcome.candidate_id,
            "status": outcome.status,
            "draftRef": outcome.draft_ref,
            "note": outcome.note,
        }
    )


@router.post("/candidates/void", response_model=CandidateVoidRead)
async def voidModelingCandidates(
    payload: CandidateVoidRequest,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> CandidateVoidRead:
    """**按批作废**未发布候选（已决候选跳过 ⇒ 保留人工决定与审计）。"""
    outcome = await _reviewService.voidCandidates(
        session,
        candidateIds=payload.candidate_ids,
        actor=user.userId,
        note=payload.note,
    )
    return CandidateVoidRead.model_validate(
        {
            "voidedIds": list(outcome.voided_ids),
            "skippedIds": list(outcome.skipped_ids),
        }
    )


@router.get("/baseline", response_model=BaselineMetricsRead)
async def getModelingBaseline(
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
    scopeKey: str | None = Query(default=None, description="范围键（省略 ⇒ 最近一次运行）"),
) -> BaselineMetricsRead:
    """效果基线（**候选 vs 固定真值** ⇒ 推荐 / 正确 / 遗漏 / 误判 / 采纳率 / 耗时）。

    ⚠️ **数字不虚设**：候选为空 ⇒ 数字全 0、采纳率 ``null``（= 未知，
    不是「全被拒」）。真值版本随响应一起返回 ⇒ 跨版数字不可比。
    """
    metrics = await buildBaseline(session, scopeKey=scopeKey)
    return BaselineMetricsRead.model_validate(
        {
            "truthVersion": metrics.truth_version,
            "scopeNote": metrics.scope_note,
            "byType": [
                BaselineTypeMetricsRead.model_validate(item.asDict())
                for item in metrics.by_type
            ],
            "totalRecommended": metrics.total_recommended,
            "totalCorrect": metrics.total_correct,
            "totalMissed": metrics.total_missed,
            "totalFalsePositive": metrics.total_false_positive,
            "decided": metrics.decided,
            "adopted": metrics.adopted,
            "adoptionRate": metrics.adoption_rate,
            "elapsedMs": metrics.elapsed_ms,
        }
    )


async def _requireVisibleCandidate(
    session: AsyncSession, *, candidateId: int, user: CurrentUser
) -> Any:
    """按**当前授权**取候选；不可见（已撤权 / 不存在）⇒ 404（不泄露存在性）。"""
    candidate = await _modelingService.getCandidate(
        session, candidateId, actor=user
    )
    if candidate is None:
        raise NotFoundError(f"建模候选 {candidateId} 不存在")
    return candidate


def _runPayload(run: Any) -> dict[str, Any]:
    """运行读模型（ORM ⇒ 契约）。"""
    return {
        "id": run.id,
        "scopeKey": run.scope_key,
        "status": run.status,
        "sourceIds": list(run.source_ids or []),
        "tableNames": list(run.table_names or []),
        "documentIds": list(run.document_ids or []),
        "modelVersion": run.model_version,
        "promptVersion": run.prompt_version,
        "promptTokens": int(run.prompt_tokens or 0),
        "completionTokens": int(run.completion_tokens or 0),
        "cost": float(run.cost or 0),
        "elapsedMs": int(run.elapsed_ms or 0),
        "errorDetail": run.error_detail,
        "createdBy": run.created_by,
        "createdTime": run.created_time,
    }


def _candidatePayload(candidate: Any) -> dict[str, Any]:
    """候选读模型（ORM ⇒ 契约；**只带坐标，不带原文**）。"""
    return {
        "id": candidate.id,
        "runId": candidate.run_id,
        "scopeKey": candidate.scope_key,
        "candidateType": candidate.candidate_type,
        "targetKey": candidate.target_key,
        "payload": dict(candidate.payload or {}),
        "reason": candidate.reason,
        "sourceRefs": list(candidate.source_refs or []),
        "conflicts": list(candidate.conflicts or []),
        "similarObjects": list(candidate.similar_objects or []),
        "confidence": (
            float(candidate.confidence)
            if candidate.confidence is not None
            else None
        ),
        "status": candidate.status,
        "invalidReason": candidate.invalid_reason,
        "decisionNote": candidate.decision_note,
        "decidedBy": candidate.decided_by,
        "decidedTime": candidate.decided_time,
        "draftRef": candidate.draft_ref,
        "mergedInto": candidate.merged_into,
        "revisionCount": int(candidate.revision_count or 1),
    }


__all__ = ["router"]
