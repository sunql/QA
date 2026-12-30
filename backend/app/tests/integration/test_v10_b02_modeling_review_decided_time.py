"""V1.0 B02 · O-15 真拒绝：人工处置必须回填 decided_by + decided_time。

真实 PG（隔离测试库）验证 ``OntologyModelingReviewService.rejectCandidate``：
驳回后 ``status=REJECTED``、``decided_by`` 为复核人、``decided_time`` 非空，
并落 ``modeling_candidate_event``（action=REJECTED + snapshot）。
"""
from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ontology_modeling_models import (
    CANDIDATE_STATUS_PROPOSED,
    CANDIDATE_STATUS_REJECTED,
    CANDIDATE_TYPE_OBJECT,
    EVENT_REJECTED,
    ModelingCandidate,
    ModelingCandidateEvent,
    ModelingRun,
)
from app.services.ontology_modeling.modeling_review import (
    OntologyModelingReviewService,
)


@pytest.mark.asyncio
async def test_reject_candidate_sets_decided_time_and_event(
    dbSession: AsyncSession,
) -> None:
    run = ModelingRun(
        scope_key="b02-decided-time-scope",
        status="SUCCEEDED",
        source_ids=[1],
        table_names=[],
        document_ids=[],
        prompt_version="ont08-modeling-v4",
        model_version="test-model",
        prompt_tokens=0,
        completion_tokens=0,
        cost=Decimal("0"),
        elapsed_ms=10,
        created_by="creator",
    )
    dbSession.add(run)
    await dbSession.flush()
    candidate = ModelingCandidate(
        run_id=run.id,
        scope_key=run.scope_key,
        candidate_type=CANDIDATE_TYPE_OBJECT,
        target_key="class:RejectedObject",
        payload={"className": "RejectedObject"},
        reason="for reject test",
        source_refs=[{"kind": "table", "tableId": 1, "tableName": "T_X"}],
        conflicts=[],
        similar_objects=[],
        confidence=Decimal("0.5"),
        status=CANDIDATE_STATUS_PROPOSED,
        revision_count=1,
    )
    dbSession.add(candidate)
    await dbSession.commit()

    outcome = await OntologyModelingReviewService().rejectCandidate(
        dbSession,
        candidateId=candidate.id,
        actor="reviewer_b",
        note="B02 真拒绝",
    )
    assert outcome.status == CANDIDATE_STATUS_REJECTED

    row = (
        await dbSession.execute(
            select(ModelingCandidate).where(ModelingCandidate.id == candidate.id)
        )
    ).scalar_one()
    assert row.status == CANDIDATE_STATUS_REJECTED
    assert row.decided_by == "reviewer_b"
    assert row.decided_time is not None
    assert row.decision_note == "B02 真拒绝"
    events = (
        await dbSession.execute(
            select(ModelingCandidateEvent).where(
                ModelingCandidateEvent.candidate_id == candidate.id
            )
        )
    ).scalars().all()
    assert any(event.action == EVENT_REJECTED for event in events)


async def _seedCandidate(dbSession: AsyncSession, key: str) -> ModelingCandidate:
    run = ModelingRun(
        scope_key=f"b02-{key}-scope",
        status="SUCCEEDED",
        source_ids=[1],
        table_names=[],
        document_ids=[],
        prompt_version="ont08-modeling-v4",
        model_version="test-model",
        prompt_tokens=0,
        completion_tokens=0,
        cost=Decimal("0"),
        elapsed_ms=10,
        created_by="creator",
    )
    dbSession.add(run)
    await dbSession.flush()
    candidate = ModelingCandidate(
        run_id=run.id,
        scope_key=run.scope_key,
        candidate_type=CANDIDATE_TYPE_OBJECT,
        target_key=f"class:{key}",
        payload={"className": key},
        reason="for decided_time test",
        source_refs=[{"kind": "table", "sourceId": 1, "tableName": "T_X"}],
        conflicts=[],
        similar_objects=[],
        confidence=Decimal("0.5"),
        status=CANDIDATE_STATUS_PROPOSED,
        revision_count=1,
    )
    dbSession.add(candidate)
    await dbSession.commit()
    return candidate


@pytest.mark.asyncio
async def test_merge_and_void_set_decided_time(dbSession: AsyncSession) -> None:
    service = OntologyModelingReviewService()
    toMerge = await _seedCandidate(dbSession, "MergeMe")
    await service.mergeCandidate(
        dbSession,
        candidateId=toMerge.id,
        actor="reviewer_b",
        mergedIntoKey="class:Other",
        note="合并",
    )
    await dbSession.refresh(toMerge)
    assert toMerge.status == "MERGED"
    assert toMerge.decided_time is not None

    toVoid = await _seedCandidate(dbSession, "VoidMe")
    await service.voidCandidates(
        dbSession, candidateIds=[toVoid.id], actor="reviewer_b", note="作废"
    )
    await dbSession.refresh(toVoid)
    assert toVoid.status == "VOID"
    assert toVoid.decided_time is not None
