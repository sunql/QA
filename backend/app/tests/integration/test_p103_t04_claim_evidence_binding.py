"""P1-03.T04 第二批：结论 ↔ 证据 多对多绑定 + 伪造/未知引用不可绑定。

任务书完成判据：

> 一个结论可多证据，一条证据可供多个结论，伪造或未知引用不可绑定。

真实 PostgreSQL（迁移 0211）。
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.wiki_models import (
    ClaimEvidence,
    Evidence,
    KnowledgeClaim,
    WikiPage,
)
from app.services.claim_evidence_service import (
    BINDING_ROLE_DERIVED_FROM,
    BINDING_ROLE_QUANTIFIES,
    BINDING_ROLE_SUPPORTS,
    ClaimEvidenceBindingError,
    bindClaimEvidence,
    listClaimsForEvidence,
    listEvidencesForClaim,
)

pytestmark = pytest.mark.asyncio


async def _makePage(
    dbSession: AsyncSession, *, pageId: str = "page-1"
) -> str:
    """建一个 wiki 页（``knowledge_claim.page_id`` 有 FK 指向它）；已存在则复用。"""
    existing = (
        await dbSession.execute(
            select(WikiPage).where(WikiPage.page_id == pageId)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return pageId
    page = WikiPage(
        page_id=pageId,
        title=f"页 {pageId}",
        content="供应商 Y 的 Q3 交量为 1200",
        content_hash=f"hash-page-{pageId}",
    )
    dbSession.add(page)
    await dbSession.commit()
    return pageId


async def _makeClaim(
    dbSession: AsyncSession, *, pageId: str = "page-1", text: str = "供应商 Y 的 Q3 交量为 1200"
) -> KnowledgeClaim:
    await _makePage(dbSession, pageId=pageId)
    claim = KnowledgeClaim(
        page_id=pageId,
        claim_text=text,
        claim_type="FACT",
        subject_id="S1",
        predicate="QTY",
        object_value="1200",
        object_type="NUMBER",
        confidence=0.9,
    )
    dbSession.add(claim)
    await dbSession.commit()
    await dbSession.refresh(claim)
    return claim


async def _makeEvidence(
    dbSession: AsyncSession,
    *,
    sourceType: str = "WIKI_PAGE",
    sourceId: str | None = "page-1",
    contentHash: str | None = "hash-abc",
    claimId: int | None = None,
) -> Evidence:
    evidence = Evidence(
        claim_id=claimId,
        source_type=sourceType,
        source_id=sourceId,
        content="供应商 Y 的 Q3 交量为 1200",
        content_hash=contentHash,
    )
    dbSession.add(evidence)
    await dbSession.commit()
    await dbSession.refresh(evidence)
    return evidence


class TestMultiToMany:
    """一个结论可多证据；一条证据可供多个结论。"""

    async def test_one_claim_can_have_many_evidences(
        self, dbSession: AsyncSession
    ) -> None:
        claim = await _makeClaim(dbSession)
        first = await _makeEvidence(dbSession, contentHash="hash-1")
        # 数值角色只能绑数值型来源（守卫会拒 WIKI_PAGE —— 见伪造用例）。
        second = await _makeEvidence(
            dbSession, sourceType="SQL_QUERY", sourceId=None, contentHash=None
        )

        await bindClaimEvidence(
            dbSession,
            claimId=claim.id,
            evidenceId=first.id,
            role=BINDING_ROLE_SUPPORTS,
        )
        await bindClaimEvidence(
            dbSession,
            claimId=claim.id,
            evidenceId=second.id,
            role=BINDING_ROLE_QUANTIFIES,
        )

        bound = await listEvidencesForClaim(dbSession, claimId=claim.id)
        assert len(bound) == 2
        assert {item["evidenceId"] for item in bound} == {first.id, second.id}

    async def test_one_evidence_can_serve_many_claims(
        self, dbSession: AsyncSession
    ) -> None:
        evidence = await _makeEvidence(dbSession, contentHash="hash-shared")
        claimA = await _makeClaim(dbSession, text="结论 A")
        claimB = await _makeClaim(dbSession, text="结论 B")

        await bindClaimEvidence(
            dbSession,
            claimId=claimA.id,
            evidenceId=evidence.id,
            role=BINDING_ROLE_SUPPORTS,
        )
        await bindClaimEvidence(
            dbSession,
            claimId=claimB.id,
            evidenceId=evidence.id,
            role=BINDING_ROLE_SUPPORTS,
        )

        claims = await listClaimsForEvidence(dbSession, evidenceId=evidence.id)
        assert len(claims) == 2
        assert {item["claimId"] for item in claims} == {claimA.id, claimB.id}

    async def test_binding_is_idempotent(self, dbSession: AsyncSession) -> None:
        """同一对重复绑定 ⇒ 不重复写（幂等）。"""
        claim = await _makeClaim(dbSession)
        evidence = await _makeEvidence(dbSession)

        first = await bindClaimEvidence(
            dbSession,
            claimId=claim.id,
            evidenceId=evidence.id,
            role=BINDING_ROLE_SUPPORTS,
        )
        second = await bindClaimEvidence(
            dbSession,
            claimId=claim.id,
            evidenceId=evidence.id,
            role=BINDING_ROLE_SUPPORTS,
        )

        assert first.created is True
        assert second.created is False
        assert second.binding.id == first.binding.id
        rows = (
            (
                await dbSession.execute(
                    select(ClaimEvidence).where(
                        ClaimEvidence.claim_id == claim.id,
                        ClaimEvidence.evidence_id == evidence.id,
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 1


class TestUnknownReferencesRejected:
    """未知引用不可绑定。"""

    async def test_unknown_claim_rejected(self, dbSession: AsyncSession) -> None:
        evidence = await _makeEvidence(dbSession)
        with pytest.raises(ClaimEvidenceBindingError) as excinfo:
            await bindClaimEvidence(
                dbSession,
                claimId=999999,
                evidenceId=evidence.id,
                role=BINDING_ROLE_SUPPORTS,
            )
        assert excinfo.value.reason == "CLAIM_NOT_FOUND"

    async def test_unknown_evidence_rejected(self, dbSession: AsyncSession) -> None:
        claim = await _makeClaim(dbSession)
        with pytest.raises(ClaimEvidenceBindingError) as excinfo:
            await bindClaimEvidence(
                dbSession,
                claimId=claim.id,
                evidenceId=999999,
                role=BINDING_ROLE_SUPPORTS,
            )
        assert excinfo.value.reason == "EVIDENCE_NOT_FOUND"

    async def test_unknown_role_rejected(self, dbSession: AsyncSession) -> None:
        claim = await _makeClaim(dbSession)
        evidence = await _makeEvidence(dbSession)
        with pytest.raises(ClaimEvidenceBindingError) as excinfo:
            await bindClaimEvidence(
                dbSession,
                claimId=claim.id,
                evidenceId=evidence.id,
                role="随便写",
            )
        assert excinfo.value.reason == "UNKNOWN_ROLE"


class TestForgedReferencesRejected:
    """伪造引用不可绑定。"""

    async def test_role_source_incompatible_rejected(
        self, dbSession: AsyncSession
    ) -> None:
        """数值角色不能绑文档出处证据（来源类型不相容）。"""
        claim = await _makeClaim(dbSession)
        evidence = await _makeEvidence(
            dbSession, sourceType="WIKI_PAGE", sourceId="page-1"
        )
        with pytest.raises(ClaimEvidenceBindingError) as excinfo:
            await bindClaimEvidence(
                dbSession,
                claimId=claim.id,
                evidenceId=evidence.id,
                role=BINDING_ROLE_QUANTIFIES,
            )
        assert excinfo.value.reason == "ROLE_SOURCE_INCOMPATIBLE"

    async def test_cross_page_origin_rejected(
        self, dbSession: AsyncSession
    ) -> None:
        """跨页出处 = 伪造：证据来自别的页，不能当成本结论的原文出处。"""
        claim = await _makeClaim(dbSession, pageId="page-1")
        await _makePage(dbSession, pageId="page-OTHER")
        evidence = await _makeEvidence(
            dbSession, sourceType="WIKI_PAGE", sourceId="page-OTHER"
        )
        with pytest.raises(ClaimEvidenceBindingError) as excinfo:
            await bindClaimEvidence(
                dbSession,
                claimId=claim.id,
                evidenceId=evidence.id,
                role=BINDING_ROLE_DERIVED_FROM,
            )
        assert excinfo.value.reason == "CROSS_PAGE_REFERENCE"

    async def test_origin_without_hash_rejected(
        self, dbSession: AsyncSession
    ) -> None:
        """出处证据没有内容哈希 ⇒ 无法校验原文 ⇒ 拒。"""
        claim = await _makeClaim(dbSession, pageId="page-1")
        evidence = await _makeEvidence(
            dbSession,
            sourceType="WIKI_PAGE",
            sourceId="page-1",
            contentHash=None,
        )
        with pytest.raises(ClaimEvidenceBindingError) as excinfo:
            await bindClaimEvidence(
                dbSession,
                claimId=claim.id,
                evidenceId=evidence.id,
                role=BINDING_ROLE_DERIVED_FROM,
            )
        assert excinfo.value.reason == "UNVERIFIABLE_ORIGIN"

    async def test_valid_bindings_are_accepted(
        self, dbSession: AsyncSession
    ) -> None:
        """对照组：三类角色各有一条合法绑定（防止守卫把真的也拒了）。"""
        claim = await _makeClaim(dbSession, pageId="page-1")
        origin = await _makeEvidence(
            dbSession,
            sourceType="WIKI_PAGE",
            sourceId="page-1",
            contentHash="hash-ok",
        )
        number = await _makeEvidence(
            dbSession,
            sourceType="SQL_QUERY",
            sourceId=None,
            contentHash=None,
        )

        assert (
            await bindClaimEvidence(
                dbSession,
                claimId=claim.id,
                evidenceId=origin.id,
                role=BINDING_ROLE_DERIVED_FROM,
            )
        ).created
        assert (
            await bindClaimEvidence(
                dbSession,
                claimId=claim.id,
                evidenceId=number.id,
                role=BINDING_ROLE_QUANTIFIES,
            )
        ).created
        assert (
            await bindClaimEvidence(
                dbSession,
                claimId=claim.id,
                evidenceId=number.id,
                role=BINDING_ROLE_QUANTIFIES,
            )
        ).created is False, "同一对 + 同一角色 ⇒ 幂等"
        # 同一对换角色 ⇒ 冲突（不静默改写已有关系）
        with pytest.raises(ClaimEvidenceBindingError) as excinfo:
            await bindClaimEvidence(
                dbSession,
                claimId=claim.id,
                evidenceId=number.id,
                role=BINDING_ROLE_SUPPORTS,
            )
        assert excinfo.value.reason == "ROLE_CONFLICT"
