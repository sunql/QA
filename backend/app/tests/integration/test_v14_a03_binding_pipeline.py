"""V1.4 A03.01：结论 ↔ 证据 绑定在**生产**上接通（带开关）。

任务书 A03.01 完成判据：

> 把一条数值和一条合同解释分别绑定执行步骤、SQL 结果引用、资产与文档版本，
> 检查页面渲染链。

V1.3 交付的整套机制在生产链路上**一环都没接上**（绑定链地图第 7 节）⇒ 本
文件覆盖「接线」本身：

1. **三档开关**：``legacy``（默认）不写 / ``shadow`` 只记意图 / ``candidate``
   真写 ⇒ **默认态上线等价旧行为**；
2. **wiki 结论**绑定：结论 ↔ 证据（角色 / 执行号 / 步骤号）；
3. **问答结论**绑定：``claim_id`` 为 NULL，由会话 + 执行号 + 步骤号定位
   （数值结论 ↔ SQL 结果引用）；
4. **执行上下文缺省**：不在执行上下文里 ⇒ 执行号/步骤号落 NULL = 未知；
5. **伪造/未知引用照样被拒**（角色不合法 / 证据不存在 / 角色与来源类型不相容
   / 同一对换角色）；
6. **多步互不覆盖**：两步 ⇒ 两行，各带自己的步骤号；
7. **映射可查**：``buildClaimMap`` 能同时吐出 wiki 结论行与问答结论行。

打桩形态：真实 PostgreSQL（迁移 0220）。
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
from app.services.evidence_binding_pipeline import (
    BINDING_MODE_CANDIDATE,
    BINDING_MODE_SHADOW,
    BINDING_SCOPE_CHAT,
    BINDING_SCOPE_DOC_QA,
    BINDING_SCOPE_WIKI,
    bindConclusionEvidence,
    bindingModeOf,
)
from app.services.execution_context import (
    ExecutionContext,
    clearExecutionContext,
    collectEvidenceEntries,
    enterExecutionContext,
    resetExecutionContext,
)
from app.tests._p103_v13_a03_support import seedClaim

pytestmark = pytest.mark.asyncio


async def _sqlEvidence(
    dbSession: AsyncSession,
    *,
    executionId: uuid.UUID | None = None,
    stepId: str | None = None,
) -> Evidence:
    """一条**数值**证据（SQL_QUERY 结果引用）。"""
    evidence = Evidence(
        claim_id=None,
        source_type="SQL_QUERY",
        payload={
            "sql": "select sum(net_open) from po_line",
            "params": {},
            "result_hash": "h-a03",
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
    executionId: uuid.UUID | None = None,
    stepId: str | None = None,
) -> Evidence:
    """一条**合同解释**证据（WIKI_PAGE 条款出处）。"""
    evidence = Evidence(
        claim_id=None,
        source_type="WIKI_PAGE",
        source_id="page-a03-1",
        section_name="付款条件",
        content="付款条件条款正文",
        content_hash="clause-a03",
        execution_id=executionId,
        step_id=stepId,
    )
    dbSession.add(evidence)
    await dbSession.commit()
    await dbSession.refresh(evidence)
    return evidence


@pytest.fixture(autouse=True)
def _resetContext() -> None:
    """每个用例前后清执行上下文（ContextVar 跨用例残留会串味）。"""
    clearExecutionContext()
    yield
    clearExecutionContext()


# ---------------------------------------------------------------------------
# 开关
# ---------------------------------------------------------------------------


async def test_legacy_mode_is_the_default_and_writes_nothing(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """默认 ``legacy`` ⇒ 不写绑定行（上线等价旧行为）。"""
    monkeypatch.delenv("V14_A03_BINDING_MODE", raising=False)
    monkeypatch.delenv("V14_A03_BINDING_MODE_CHAT", raising=False)
    assert bindingModeOf(BINDING_SCOPE_CHAT) == "legacy"

    claim = await seedClaim(dbSession)
    evidence = await _sqlEvidence(dbSession)
    outcome = await bindConclusionEvidence(
        dbSession,
        evidenceId=evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        scope=BINDING_SCOPE_CHAT,
        claimId=claim.id,
    )
    assert outcome.applied is False
    assert outcome.reason == "legacy_mode"
    rows = (await dbSession.execute(select(ClaimEvidence))).scalars().all()
    assert rows == []


async def test_shadow_mode_records_intent_without_writing(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``shadow`` ⇒ 记意图到证据收集器，**不写库**。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_SHADOW)
    claim = await seedClaim(dbSession)
    evidence = await _sqlEvidence(dbSession)

    token = enterExecutionContext(
        ExecutionContext(executionId=uuid.uuid4(), entry="chat_sync")
    )
    try:
        outcome = await bindConclusionEvidence(
            dbSession,
            evidenceId=evidence.id,
            role=BINDING_ROLE_QUANTIFIES,
            scope=BINDING_SCOPE_CHAT,
            claimId=claim.id,
        )
        kinds = [entry.kind for entry in collectEvidenceEntries()]
    finally:
        resetExecutionContext(token)

    assert outcome.applied is False
    assert outcome.reason == "shadow_mode"
    assert "v14_a03.binding.shadow" in kinds
    rows = (await dbSession.execute(select(ClaimEvidence))).scalars().all()
    assert rows == []


async def test_scope_flag_overrides_global_mode(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """逐入口开关优先于总闸（灰度口径）。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    monkeypatch.setenv("V14_A03_BINDING_MODE_DOC_QA", BINDING_MODE_SHADOW)
    assert bindingModeOf(BINDING_SCOPE_DOC_QA) == BINDING_MODE_SHADOW
    assert bindingModeOf(BINDING_SCOPE_WIKI) == BINDING_MODE_CANDIDATE


async def test_unknown_mode_falls_back_to_legacy(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """未知取值 ⇒ ``legacy``（安全默认）。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", "whatever")
    assert bindingModeOf(BINDING_SCOPE_CHAT) == "legacy"


# ---------------------------------------------------------------------------
# 候选态：两类结论真的绑上
# ---------------------------------------------------------------------------


async def test_candidate_mode_binds_wiki_conclusion_with_execution_and_step(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """wiki 结论 ↔ 条款证据：角色 / 执行号 / 步骤号全部落库。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    claim = await seedClaim(dbSession)
    executionId = uuid.uuid4()
    evidence = await _clauseEvidence(
        dbSession, executionId=executionId, stepId="step-1"
    )

    outcome = await bindConclusionEvidence(
        dbSession,
        evidenceId=evidence.id,
        role=BINDING_ROLE_SUPPORTS,
        scope=BINDING_SCOPE_WIKI,
        claimId=claim.id,
        executionId=executionId,
        stepId="step-1",
    )
    assert outcome.applied is True
    assert outcome.reason == "applied"
    assert outcome.created is True

    row = (
        await dbSession.execute(select(ClaimEvidence))
    ).scalar_one()
    assert row.claim_id == claim.id
    assert row.role == BINDING_ROLE_SUPPORTS
    assert row.execution_id == executionId
    assert row.step_id == "step-1"
    assert row.session_id is None


async def test_candidate_mode_binds_answer_conclusion_without_wiki_claim(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """问答结论 ↔ 数值证据：``claim_id`` 为 NULL，会话 + 执行号 + 步骤号定位。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    executionId = uuid.uuid4()
    evidence = await _sqlEvidence(
        dbSession, executionId=executionId, stepId="step-2"
    )

    outcome = await bindConclusionEvidence(
        dbSession,
        evidenceId=evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        scope=BINDING_SCOPE_CHAT,
        sessionId="sess-a03",
        executionId=executionId,
        stepId="step-2",
    )
    assert outcome.applied is True

    row = (
        await dbSession.execute(select(ClaimEvidence))
    ).scalar_one()
    assert row.claim_id is None
    assert row.session_id == "sess-a03"
    assert row.execution_id == executionId
    assert row.step_id == "step-2"


async def test_binding_picks_execution_context_when_ids_not_given(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """不在执行上下文里 ⇒ 执行号 / 步骤号落 NULL = **未知**（不猜）。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    claim = await seedClaim(dbSession)
    evidence = await _sqlEvidence(dbSession)

    outcome = await bindConclusionEvidence(
        dbSession,
        evidenceId=evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        scope=BINDING_SCOPE_CHAT,
        claimId=claim.id,
    )
    assert outcome.applied is True
    row = (
        await dbSession.execute(select(ClaimEvidence))
    ).scalar_one()
    assert row.execution_id is None
    assert row.step_id is None


async def test_binding_inherits_execution_context_ids(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """在执行上下文里 ⇒ 绑定自动继承该上下文的执行号与步骤号。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    claim = await seedClaim(dbSession)
    evidence = await _sqlEvidence(dbSession)
    executionId = uuid.uuid4()

    token = enterExecutionContext(
        ExecutionContext(
            executionId=executionId, stepId="step-ctx", entry="chat_sync"
        )
    )
    try:
        outcome = await bindConclusionEvidence(
            dbSession,
            evidenceId=evidence.id,
            role=BINDING_ROLE_QUANTIFIES,
            scope=BINDING_SCOPE_CHAT,
            claimId=claim.id,
        )
    finally:
        resetExecutionContext(token)

    assert outcome.applied is True
    row = (
        await dbSession.execute(select(ClaimEvidence))
    ).scalar_one()
    assert row.execution_id == executionId
    assert row.step_id == "step-ctx"


# ---------------------------------------------------------------------------
# 拒绝口径（伪造 / 未知引用）与幂等
# ---------------------------------------------------------------------------


async def test_unknown_evidence_is_rejected(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未知引用不可绑定（不抛异常，只是不写）。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    claim = await seedClaim(dbSession)
    outcome = await bindConclusionEvidence(
        dbSession,
        evidenceId=987654,
        role=BINDING_ROLE_QUANTIFIES,
        scope=BINDING_SCOPE_CHAT,
        claimId=claim.id,
    )
    assert outcome.applied is False
    assert outcome.reason == "EVIDENCE_NOT_FOUND"


async def test_incompatible_role_is_rejected(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """角色与来源类型不相容 ⇒ 拒（条款证据不能「给出数值」）。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    claim = await seedClaim(dbSession)
    evidence = await _clauseEvidence(dbSession)
    outcome = await bindConclusionEvidence(
        dbSession,
        evidenceId=evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        scope=BINDING_SCOPE_CHAT,
        claimId=claim.id,
    )
    assert outcome.applied is False
    assert outcome.reason == "ROLE_SOURCE_INCOMPATIBLE"


async def test_unknown_role_is_rejected(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未定义角色 ⇒ 拒。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    claim = await seedClaim(dbSession)
    evidence = await _sqlEvidence(dbSession)
    outcome = await bindConclusionEvidence(
        dbSession,
        evidenceId=evidence.id,
        role="WHATEVER",
        scope=BINDING_SCOPE_CHAT,
        claimId=claim.id,
    )
    assert outcome.applied is False
    assert outcome.reason == "rejected"


async def test_same_pair_with_different_role_is_a_conflict(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """同一对换角色 ⇒ 冲突（不静默返回旧角色）。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    claim = await seedClaim(dbSession)
    evidence = await _sqlEvidence(dbSession)
    await bindConclusionEvidence(
        dbSession,
        evidenceId=evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        scope=BINDING_SCOPE_CHAT,
        claimId=claim.id,
    )
    outcome = await bindConclusionEvidence(
        dbSession,
        evidenceId=evidence.id,
        role=BINDING_ROLE_SUPPORTS,
        scope=BINDING_SCOPE_CHAT,
        claimId=claim.id,
    )
    assert outcome.applied is False
    assert outcome.reason == "ROLE_CONFLICT"


async def test_rebinding_same_pair_is_idempotent(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """同一对重复绑定 ⇒ 只一行。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    claim = await seedClaim(dbSession)
    evidence = await _sqlEvidence(dbSession)
    first = await bindConclusionEvidence(
        dbSession,
        evidenceId=evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        scope=BINDING_SCOPE_CHAT,
        claimId=claim.id,
    )
    second = await bindConclusionEvidence(
        dbSession,
        evidenceId=evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        scope=BINDING_SCOPE_CHAT,
        claimId=claim.id,
    )
    assert first.applied is True and first.created is True
    assert second.applied is True and second.created is False
    rows = (await dbSession.execute(select(ClaimEvidence))).scalars().all()
    assert len(rows) == 1


# ---------------------------------------------------------------------------
# 多步互不覆盖 + 映射可查
# ---------------------------------------------------------------------------


async def test_multi_step_bindings_do_not_overwrite_each_other(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """两步 ⇒ 两行，各带自己的步骤号（不互相顶替）。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    executionId = uuid.uuid4()
    first = await _sqlEvidence(
        dbSession, executionId=executionId, stepId="step-1"
    )
    second = await _sqlEvidence(
        dbSession, executionId=executionId, stepId="step-2"
    )
    for evidence, stepId in ((first, "step-1"), (second, "step-2")):
        outcome = await bindConclusionEvidence(
            dbSession,
            evidenceId=evidence.id,
            role=BINDING_ROLE_QUANTIFIES,
            scope=BINDING_SCOPE_CHAT,
            sessionId="sess-a03",
            executionId=executionId,
            stepId=stepId,
        )
        assert outcome.applied is True

    rows = (await dbSession.execute(select(ClaimEvidence))).scalars().all()
    assert len(rows) == 2
    assert {row.step_id for row in rows} == {"step-1", "step-2"}

    onlyFirst = await buildClaimMap(
        dbSession, executionId=executionId, stepId="step-1"
    )
    assert [row["stepId"] for row in onlyFirst] == ["step-1"]


async def test_claim_map_contains_both_conclusion_kinds(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """映射同时吐出 wiki 结论行与问答结论行（外连接，不丢行）。"""
    monkeypatch.setenv("V14_A03_BINDING_MODE", BINDING_MODE_CANDIDATE)
    executionId = uuid.uuid4()
    claim = await seedClaim(dbSession)
    clause = await _clauseEvidence(
        dbSession, executionId=executionId, stepId="step-1"
    )
    numeric = await _sqlEvidence(
        dbSession, executionId=executionId, stepId="step-1"
    )
    await bindConclusionEvidence(
        dbSession,
        evidenceId=clause.id,
        role=BINDING_ROLE_SUPPORTS,
        scope=BINDING_SCOPE_WIKI,
        claimId=claim.id,
        executionId=executionId,
        stepId="step-1",
    )
    await bindConclusionEvidence(
        dbSession,
        evidenceId=numeric.id,
        role=BINDING_ROLE_QUANTIFIES,
        scope=BINDING_SCOPE_CHAT,
        sessionId="sess-a03",
        executionId=executionId,
        stepId="step-1",
    )

    rows = await buildClaimMap(dbSession, executionId=executionId)
    kinds = {row["claimKind"] for row in rows}
    assert kinds == {"wiki", "answer"}
    wikiRow = next(row for row in rows if row["claimKind"] == "wiki")
    assert wikiRow["claimId"] == claim.id
    assert wikiRow["claimText"]
    answerRow = next(row for row in rows if row["claimKind"] == "answer")
    assert answerRow["claimId"] is None
    assert answerRow["sessionId"] == "sess-a03"
    # 两条引用**各自独立**：数值侧无版本维，条款侧有版本维（本例未绑版本 ⇒ 同为 None）
    assert answerRow["role"] == BINDING_ROLE_QUANTIFIES
    assert wikiRow["role"] == BINDING_ROLE_SUPPORTS


async def test_bind_claim_evidence_keeps_wiki_semantics(
    dbSession: AsyncSession,
) -> None:
    """``bindClaimEvidence`` 本身行为不变（wiki 结论 × 证据）。"""
    claim = await seedClaim(dbSession)
    evidence = await _clauseEvidence(dbSession)
    result = await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=evidence.id,
        role=BINDING_ROLE_SUPPORTS,
    )
    assert result.created is True
    assert result.binding.claim_id == claim.id
    assert result.binding.session_id is None
