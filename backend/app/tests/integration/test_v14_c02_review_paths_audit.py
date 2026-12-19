"""C02 · V1.4 两种关联审核路径复核（C02.03）。

任务书：复核**文档关联审核**（document-relations-review）与**合同条款审核**
（contract-clauses）的终态、操作者、审计、重复抽取、MERGED 分母和拒绝记录。

本文件补的缺口（其余终态/CAS/四眼已由既有套件钉住）：
1. 路径 A（文档关联）：**成功链路零审计**现状固化（对照路径 B 有 audit_log）；
2. 路径 A：REJECTED 三元组在下次抽取时**重新进队**（C02-C04「无痕复活」取证，
   旧行保留可追溯 ⇒ 非无痕，但拒绝不阻断重进队）；
3. 路径 B（合同条款）：成功 ACCEPT/REJECT 都写 audit_log（actor + decisionNote）
   —— 既有套件只钉了「审计失败不入图」，没人钉「成功时审计行存在」。

MERGED 分母（死状态占 acceptanceRate 分母）见归档 review-audit.csv —— 属
ops_dashboard 归属，不在本文件断言。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentEntityRelationCandidate
from app.domain.models import AuditLog, DocumentEntityRelation
from app.tests.integration.test_contract_clause_review import (
    ADMIN as CLAUSE_ADMIN,
    _clearFactGraph,
    _seedCandidate,
    _seedDocument,
)
from app.tests.integration.test_document_relation_extraction import (
    AUTH,
    _FakeClient,
    _seedPublishedCatalog,
)

pytestmark = pytest.mark.asyncio

_REL_BASE = "/api/v1/document-relations-review"
_CLAUSE_BASE = "/api/v1/contract-clauses"

#: 路径 A 的审核动作没有任何 entity_type 登记（对照路径 B 的
#: CONTRACT_CLAUSE_CANDIDATE）——零值断言即现状固化。
_REL_AUDIT_ENTITY_TYPES = (
    "document_entity_relation_candidate",
    "DOCUMENT_ENTITY_RELATION_CANDIDATE",
)


async def _relationAuditCount(dbSession: AsyncSession) -> int:
    rows = (
        await dbSession.execute(
            select(AuditLog).where(
                AuditLog.entity_type.in_(_REL_AUDIT_ENTITY_TYPES)
            )
        )
    ).scalars().all()
    return len(rows)


async def _seedRelationCandidate(
    dbSession: AsyncSession,
    *,
    documentId: str = "DOC-C02-REL",
    status: str = "PENDING",
    extractedBy: str | None = "document-worker",
) -> int:
    candidate = DocumentEntityRelationCandidate(
        document_id=documentId,
        entity_type="ONTOLOGY_CLASS",
        entity_key="DIM_SUPPLIER",
        relation_type="CONTRACT",
        confidence=0.60,
        reason="低置信待复核",
        status=status,
        extracted_by=extractedBy,
    )
    dbSession.add(candidate)
    await dbSession.commit()
    return candidate.id


# ---------------------------------------------------------------------------
# 路径 A：文档关联审核
# ---------------------------------------------------------------------------


async def test_relation_reject_records_operator_but_no_audit_row(
    client: Any, dbSession: AsyncSession
) -> None:
    """拒绝：终态 REJECTED + 操作者落列，但**审计零行**（现状固化）。

    对照：路径 B 同一语义写 audit_log（REJECT + note）。该不对称即
    V20 缺口证据；修复需给路径 A 接 AuditService（建议单列，未批准不实现）。
    """
    candidateId = await _seedRelationCandidate(dbSession)
    assert await _relationAuditCount(dbSession) == 0

    resp = await client.post(
        f"{_REL_BASE}/{candidateId}/review",
        json={"accept": False},
        headers=AUTH,
    )
    assert resp.status_code == 200, resp.text
    row = resp.json()
    assert row["status"] == "REJECTED", "拒绝即终态"
    assert row["reviewedBy"] == AUTH["X-User-Id"], "操作者必须落列"
    assert row["reviewedTime"] is not None

    assert await _relationAuditCount(dbSession) == 0, (
        "现状固化：路径 A 复核决策不产生任何 audit_log 行"
    )

    again = await client.post(
        f"{_REL_BASE}/{candidateId}/review",
        json={"accept": True},
        headers=AUTH,
    )
    assert again.status_code == 409, "终态后不得再复核"


async def test_relation_accept_promotes_and_records_operator(
    client: Any, dbSession: AsyncSession
) -> None:
    """接受：转正写生效关联 + 操作者落列；三元组在生效表去重。"""
    candidateId = await _seedRelationCandidate(dbSession)

    resp = await client.post(
        f"{_REL_BASE}/{candidateId}/review",
        json={"accept": True},
        headers=AUTH,
    )
    assert resp.status_code == 200, resp.text
    row = resp.json()
    assert row["status"] == "ACCEPTED"
    assert row["reviewedBy"] == AUTH["X-User-Id"]

    live = (
        await dbSession.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == "DOC-C02-REL",
                DocumentEntityRelation.entity_key == "DIM_SUPPLIER",
            )
        )
    ).scalars().all()
    assert len(live) == 1, "ACCEPT 转正恰好写一行生效关联"


async def test_rejected_triple_is_requeued_by_next_extraction(
    client: Any, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C02-C04 取证：拒绝后的三元组再次抽取 ⇒ 重新进队（新 PENDING 行）。

    现状规则：dedupe 集只含生效关联 + PENDING 候选 ⇒ REJECTED 不阻断。
    追溯性：旧行保留 REJECTED + reviewedBy（非无痕）；但新旧行之间
    **没有关联键**（新行不知道自己曾被拒绝）⇒ 记异常明细，修复方向
    （dedupe 纳入 REJECTED 或挂 orig_candidate_id）走建议单，未批准不实现。
    """
    import app.services.document_relation_extraction_service as serviceModule

    monkeypatch.setattr(
        serviceModule, "createClient", lambda *args, **kwargs: _FakeClient()
    )
    await _seedPublishedCatalog(dbSession, catalogId=301)

    first = await client.post(
        f"{_REL_BASE}/extract?catalogId=301", headers=AUTH
    )
    assert first.status_code == 200, first.text

    pending = (
        await dbSession.execute(
            select(DocumentEntityRelationCandidate).where(
                DocumentEntityRelationCandidate.document_id
                == "DOC-T301",
                DocumentEntityRelationCandidate.status == "PENDING",
            )
        )
    ).scalars().all()
    assert pending, "低置信抽取应产出 PENDING 候选"
    target = pending[0]

    reject = await client.post(
        f"{_REL_BASE}/{target.id}/review", json={"accept": False}, headers=AUTH
    )
    assert reject.status_code == 200

    second = await client.post(
        f"{_REL_BASE}/extract?catalogId=301", headers=AUTH
    )
    assert second.status_code == 200, second.text

    # ⚠️ API 走独立会话提交；本会话 identity map 里 target 仍是加载时的
    # PENDING 属性 ⇒ 先 expire 再读，避免读到陈旧状态（假绿/假红双向雷）。
    # 先把标量取出（expire 后访问属性会触发同步懒加载 ⇒ MissingGreenlet）。
    targetKey = target.entity_key
    dbSession.expire_all()

    rows = (
        await dbSession.execute(
            select(DocumentEntityRelationCandidate)
            .where(
                DocumentEntityRelationCandidate.document_id == "DOC-T301",
                DocumentEntityRelationCandidate.entity_key == targetKey,
            )
            .order_by(DocumentEntityRelationCandidate.id)
        )
    ).scalars().all()
    statuses = [r.status for r in rows]
    assert "REJECTED" in statuses, f"旧行保留拒绝记录（可追溯）；statuses={statuses}"
    assert "PENDING" in statuses, f"再次抽取后同三元组重新进队；statuses={statuses}"
    assert len(rows) >= 2, "新 PENDING 是新行，与旧行无关联键"


# ---------------------------------------------------------------------------
# 路径 B：合同条款审核
# ---------------------------------------------------------------------------


@pytest.fixture
def clauseFactory(client: Any) -> Any:
    from app.infrastructure import database as dbModule

    return dbModule.getSessionFactory()


async def _auditRows(dbSession: AsyncSession, entityId: int) -> list[AuditLog]:
    rows = (
        await dbSession.execute(
            select(AuditLog)
            .where(
                AuditLog.entity_type == "CONTRACT_CLAUSE_CANDIDATE",
                AuditLog.entity_id == entityId,
            )
            .order_by(AuditLog.id)
        )
    ).scalars().all()
    return rows


async def test_clause_reject_writes_audit_row_with_note_and_actor(
    client: Any, dbSession: AsyncSession, clauseFactory: Any
) -> None:
    """拒绝：audit_log 写 REJECT 行（actor + decisionNote）——补成功链路审计断言。"""
    doc = await _seedDocument(clauseFactory, documentId="DOC-C02-CLAUSE-R")
    candidate = await _seedCandidate(clauseFactory, doc)

    resp = await client.post(
        f"{_CLAUSE_BASE}/{candidate.id}/review",
        json={"decision": "REJECT", "note": "与主合同付款条款冲突"},
        headers=CLAUSE_ADMIN,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "REJECTED"

    rows = await _auditRows(dbSession, candidate.id)
    assert len(rows) == 1, "拒绝必须留审计行"
    audit = rows[0]
    assert audit.action == "REJECT"
    assert audit.actor == CLAUSE_ADMIN["X-User-Id"]
    note = (audit.after_json or {}).get("decisionNote")
    assert note == "与主合同付款条款冲突", "拒绝备注应落在审计 after_json"
    assert (audit.after_json or {}).get("status") == "REJECTED"


async def test_clause_accept_writes_approve_audit_and_publishes_fact(
    client: Any, dbSession: AsyncSession, clauseFactory: Any
) -> None:
    """接受：audit_log 写 APPROVE 行 + 事实入图；图在用例末清理。"""
    doc = await _seedDocument(clauseFactory, documentId="DOC-C02-CLAUSE-A")
    candidate = await _seedCandidate(clauseFactory, doc)

    resp = await client.post(
        f"{_CLAUSE_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT", "note": "条款与合同一致"},
        headers=CLAUSE_ADMIN,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "ACCEPTED"

    rows = await _auditRows(dbSession, candidate.id)
    assert len(rows) == 1
    assert rows[0].action == "APPROVE", "ACCEPT 在审计白名单里映射为 APPROVE"
    assert rows[0].actor == CLAUSE_ADMIN["X-User-Id"]
    assert (rows[0].after_json or {}).get("decisionNote") == "条款与合同一致"

    try:
        from app.infrastructure import neo4j_client as neo4j

        facts = neo4j.listFacts()
        assert facts, "ACCEPT 应发布事实节点"
    finally:
        _clearFactGraph()
