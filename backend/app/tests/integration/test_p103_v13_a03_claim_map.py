"""P1-03.V1.3 A03.01：逐结论 ↔ 证据按 **executionId / stepId** 关联。

任务书 A03.01 完成判据：

> T04 按 executionId、stepId 关联数字与规则结论，保留一条结论多来源及同一
> 来源多结论。验证多步互不覆盖。

覆盖：

1. **数字结论 + 规则结论**在同一次执行里按 (executionId, stepId) 对齐；
2. **一条结论多来源** ⇒ 映射里逐条可见（不折叠成一对多）；
3. **同一来源多结论** ⇒ 映射里逐条可见；
4. **多步互不覆盖**：第二步绑定后，第一步的绑定仍在、各自带自己的 stepId；
5. **幂等**：同一对 (结论, 证据) 重复绑定 ⇒ 只一行；
6. **别的执行号的绑定不进本执行**（分母口径）。

打桩形态：真实 PostgreSQL（迁移 0218）。
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.wiki_models import ClaimEvidence, Evidence
from app.services.claim_evidence_service import (
    BINDING_ROLE_QUANTIFIES,
    BINDING_ROLE_SUPPORTS,
    bindClaimEvidence,
    buildClaimMap,
)
from app.tests._p103_v13_a03_support import seedClaim

pytestmark = pytest.mark.asyncio


async def _sqlEvidence(
    dbSession: AsyncSession,
    *,
    executionId: uuid.UUID,
    stepId: str | None = None,
    resultHash: str = "h1",
) -> Evidence:
    """一条数字型证据（SQL_QUERY），带执行号与步骤号。"""
    evidence = Evidence(
        claim_id=None,
        source_type="SQL_QUERY",
        payload={
            "sql": "select sum(net_open) from po_line",
            "params": {},
            "result_hash": resultHash,
            "row_count": 1,
            "execution_time_ms": 3,
            "datasource_id": 1,
        },
        execution_id=executionId,
        step_id=stepId,
    )
    dbSession.add(evidence)
    await dbSession.commit()
    await dbSession.refresh(evidence)
    return evidence


async def _clauseEvidence(
    dbSession: AsyncSession,
    *,
    executionId: uuid.UUID,
    stepId: str | None = None,
    contentHash: str = "clause1",
) -> Evidence:
    """一条规则型证据（WIKI_PAGE 条款出处）。"""
    evidence = Evidence(
        claim_id=None,
        source_type="WIKI_PAGE",
        source_id="page-a03-1",
        section_name="付款条件",
        content="付款条件条款正文",
        content_hash=contentHash,
        execution_id=executionId,
        step_id=stepId,
    )
    dbSession.add(evidence)
    await dbSession.commit()
    await dbSession.refresh(evidence)
    return evidence


async def test_claim_map_aligns_numeric_and_rule_conclusions_by_execution_and_step(
    dbSession: AsyncSession,
) -> None:
    """数字结论与规则结论在同一次执行、同一步骤内逐条对应。"""
    executionId = uuid.uuid4()
    claim = await seedClaim(dbSession)
    numeric = await _sqlEvidence(
        dbSession, executionId=executionId, stepId="step-1"
    )
    clause = await _clauseEvidence(
        dbSession, executionId=executionId, stepId="step-1"
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=numeric.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
        stepId="step-1",
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=clause.id,
        role=BINDING_ROLE_SUPPORTS,
        executionId=executionId,
        stepId="step-1",
    )

    rows = await buildClaimMap(dbSession, executionId=executionId)

    assert len(rows) == 2
    assert {row["role"] for row in rows} == {
        BINDING_ROLE_QUANTIFIES,
        BINDING_ROLE_SUPPORTS,
    }
    assert {row["sourceType"] for row in rows} == {"SQL_QUERY", "WIKI_PAGE"}
    assert all(row["executionId"] == str(executionId) for row in rows)
    assert all(row["stepId"] == "step-1" for row in rows)
    # 两侧执行号一致 ⇒ 可核对；不一致时并列呈现（不在此处发生）
    assert all(row["evidenceExecutionId"] == str(executionId) for row in rows)


async def test_claim_map_keeps_one_claim_with_multiple_sources(
    dbSession: AsyncSession,
) -> None:
    """一条结论多来源 ⇒ 映射里**逐条可见**（不折叠）。"""
    executionId = uuid.uuid4()
    claim = await seedClaim(dbSession)
    first = await _sqlEvidence(
        dbSession, executionId=executionId, resultHash="h1"
    )
    second = await _clauseEvidence(
        dbSession, executionId=executionId, contentHash="clause1"
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=first.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=second.id,
        role=BINDING_ROLE_SUPPORTS,
        executionId=executionId,
    )

    rows = await buildClaimMap(dbSession, executionId=executionId)

    assert len(rows) == 2
    assert {row["claimId"] for row in rows} == {claim.id}
    assert len({row["evidenceId"] for row in rows}) == 2


async def test_claim_map_keeps_one_source_serving_multiple_conclusions(
    dbSession: AsyncSession,
) -> None:
    """同一来源多结论 ⇒ 映射里**逐条可见**（不折叠）。"""
    executionId = uuid.uuid4()
    claimA = await seedClaim(
        dbSession, pageId="page-a03-2", claimText="组织 A 逾期 2 行"
    )
    claimB = await seedClaim(
        dbSession, pageId="page-a03-3", claimText="组织 A 逾期 60 件"
    )
    shared = await _sqlEvidence(
        dbSession, executionId=executionId, resultHash="shared"
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claimA.id,
        evidenceId=shared.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claimB.id,
        evidenceId=shared.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
    )

    rows = await buildClaimMap(dbSession, executionId=executionId)

    assert len(rows) == 2
    assert {row["claimId"] for row in rows} == {claimA.id, claimB.id}
    assert {row["evidenceId"] for row in rows} == {shared.id}


async def test_multi_step_bindings_do_not_overwrite_each_other(
    dbSession: AsyncSession,
) -> None:
    """多步互不覆盖：第二步绑定后第一步的绑定仍在，各自带自己的 stepId。"""
    executionId = uuid.uuid4()
    claim = await seedClaim(dbSession)
    step1Evidence = await _sqlEvidence(
        dbSession, executionId=executionId, stepId="step-1", resultHash="h1"
    )
    step2Evidence = await _sqlEvidence(
        dbSession, executionId=executionId, stepId="step-2", resultHash="h2"
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=step1Evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
        stepId="step-1",
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=step2Evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
        stepId="step-2",
    )

    rows = await buildClaimMap(dbSession, executionId=executionId)
    stepRows = {row["stepId"] for row in rows}
    assert stepRows == {"step-1", "step-2"}

    # 按步骤收窄 ⇒ 各自只剩一行（互不覆盖 ⇒ 两条都在库里）
    onlyStep1 = await buildClaimMap(
        dbSession, executionId=executionId, stepId="step-1"
    )
    onlyStep2 = await buildClaimMap(
        dbSession, executionId=executionId, stepId="step-2"
    )
    assert [row["evidenceId"] for row in onlyStep1] == [step1Evidence.id]
    assert [row["evidenceId"] for row in onlyStep2] == [step2Evidence.id]

    # 绑定行本身也按步骤分行（不是被覆盖的一行）
    bindings = (
        (
            await dbSession.execute(
                select(ClaimEvidence).where(
                    ClaimEvidence.execution_id == executionId
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(bindings) == 2
    assert {row.step_id for row in bindings} == {"step-1", "step-2"}


async def test_rebinding_same_pair_is_idempotent(
    dbSession: AsyncSession,
) -> None:
    """同一对 (结论, 证据) 重复绑定 ⇒ **只一行**（不重复写）。"""
    executionId = uuid.uuid4()
    claim = await seedClaim(dbSession)
    evidence = await _sqlEvidence(dbSession, executionId=executionId)

    first = await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
        stepId="step-1",
    )
    second = await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
        stepId="step-1",
    )

    assert first.created is True
    assert second.created is False
    assert second.binding.id == first.binding.id
    rows = await buildClaimMap(dbSession, executionId=executionId)
    assert len(rows) == 1


async def test_claim_map_excludes_other_executions(
    dbSession: AsyncSession,
) -> None:
    """别的执行号的绑定**不进**本执行的映射（分母口径）。"""
    executionId = uuid.uuid4()
    otherExecutionId = uuid.uuid4()
    claim = await seedClaim(dbSession)
    mine = await _sqlEvidence(dbSession, executionId=executionId)
    theirs = await _sqlEvidence(
        dbSession, executionId=otherExecutionId, resultHash="other"
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=mine.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=theirs.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=otherExecutionId,
    )

    rows = await buildClaimMap(dbSession, executionId=executionId)

    assert [row["evidenceId"] for row in rows] == [mine.id]
