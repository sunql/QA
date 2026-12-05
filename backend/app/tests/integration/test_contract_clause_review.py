"""合同条款候选复核 API + 事实入图（批 4a Task 5 / 批 5a Task 3）。

真实 PG + 真实测试 Neo4j。钉住六件事：

1. **列表**：admin 可见（camelCase 字段/分页/filter），viewer 403；
2. **确认 ⇒ 入图**：status=ACCEPTED + Fact 节点（业务事实属性）+ Contract 锚点
   + ``Contract-[EVIDENCED_BY]->Fact`` 证据边（文档维度锚点）；
3. **拒绝 ⇒ 不入图**：status=REJECTED，图内零 Fact / 零证据边；
4. **四眼**：reviewer == extracted_by 或 extracted_by 为 NULL ⇒ 拒绝，DB 不变、图不写；
5. **幂等 / 终态**：连续 ACCEPT 两次 ⇒ 事实/证据边各 1；REJECTED 后再 ACCEPT ⇒ 409；
6. **非法 decision** ⇒ 422（pydantic Literal）。

⚠️ 本文件不联网调 LLM；候选行全部 ORM 直插。
"""

from __future__ import annotations

import hashlib
from types import SimpleNamespace
from typing import Any

import pytest

import app.services.contract_clause_service as clauseServiceModule
import app.services.contract_graph_service as clauseGraphModule
from app.domain.contract_clause_models import ContractClauseCandidate
from app.domain.document_pipeline_models import DocumentVersion
from app.domain.exceptions import InternalInvariantError
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule
from app.infrastructure import neo4j_client as neo4j
from app.services.contract_graph_service import FactGraphWriteResult
from app.services.knowledge.clause_evidence import buildClauseEvidence

_BASE = "/api/v1/contract-clauses"
ADMIN = {"X-User-Id": "cc-review-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "cc-review-viewer", "X-User-Roles": "viewer"}
_EXTRACTOR = "cc-review-extractor"
_COUNTERPARTY = "测试供应商"

#: Fact 节点不在 BusinessEntity 主 label 下 ⇒ deleteBusinessGraph 清不到。
_CLEAR_FACTS_CQL = "MATCH (f:Fact) DETACH DELETE f"


# ---------------------------------------------------------------------------
# 造数 / 图断言辅助
# ---------------------------------------------------------------------------


async def _seedDocument(
    factory: Any, *, documentId: str = "DOC-CLAUSE-REVIEW"
) -> SimpleNamespace:
    """直插 catalog + PUBLISHED 版本（真实 PG）。"""
    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=documentId,
            document_name=f"{documentId}.pdf",
            document_type="CONTRACT",
        )
        session.add(catalog)
        await session.flush()

        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label="v1.0",
            source_key=f"s3://qa-knowledge-sources/{documentId}.pdf",
            status="PUBLISHED",
        )
        session.add(version)
        await session.flush()
        await session.commit()
        return SimpleNamespace(
            catalogId=catalog.id,
            versionId=version.id,
            documentId=documentId,
            documentName=catalog.document_name,
        )


async def _seedCandidate(
    factory: Any,
    doc: SimpleNamespace,
    *,
    clauseNo: str | None = "5.2",
    status: str = "CANDIDATE",
    extractedBy: str | None = _EXTRACTOR,
    title: str = "付款条款",
    content: str = "买方应在验收后 30 日内支付货款。",
    amount: str = "人民币 100 万元",
    contractNo: str | None = None,
) -> SimpleNamespace:
    """直插一行候选（证据非空 / 锚点齐全）。

    缺合同编号 ⇒ 事实键退化为文档私有（终审裁决 I2：不再按 counterparty
    跨文档共享，防同供应商多份独立合同误并）。
    """
    contentHash = hashlib.sha256(f"{clauseNo or ''}\n{content}\n{status}".encode()).hexdigest()
    async with factory() as session:
        candidate = ContractClauseCandidate(
            catalog_id=doc.catalogId,
            version_id=doc.versionId,
            status=status,
            clause_no=clauseNo,
            clause_type="payment",
            title=title,
            content=content,
            content_hash=contentHash,
            amount=amount,
            effective_date="2026-01-01",
            counterparty=_COUNTERPARTY,
            contract_no=contractNo,
            page_number=3,
            block_ids=["b_3_0007"],
            confidence=0.9,
            llm_model="contract-fake-model",
            evidence_refs=[
                {
                    "documentId": doc.documentId,
                    "versionId": doc.versionId,
                    "parseRunId": 1,
                    "pageNumber": 3,
                    "blockIds": ["b_3_0007"],
                }
            ],
            extracted_by=extractedBy,
        )
        session.add(candidate)
        await session.commit()
        return SimpleNamespace(id=candidate.id, contentHash=contentHash)


def _factKey(
    doc: SimpleNamespace,
    candidateId: int,
    clauseNo: str = "5.2",
    contractNo: str | None = None,
) -> str:
    """按候选实际输入重算事实键（T2 buildFactKey 的同一口径）。"""
    return clauseServiceModule.buildFactKey(
        contractNo=contractNo,
        counterparty=_COUNTERPARTY,
        documentType="CONTRACT",
        documentId=doc.documentId,
        clauseNo=clauseNo,
        clauseOrdinal=candidateId,
    )


def _facts() -> list[dict[str, Any]]:
    """读事实节点 + 证据聚合（真实 Neo4j）。"""
    return neo4j.listFacts()


def _evidenceEdge(documentId: str, versionId: int) -> dict[str, Any]:
    """构造一条完整证据边（补偿/兄弟证据用例用）。"""
    return {
        "documentId": documentId,
        "versionId": versionId,
        "pageNumber": 1,
        "blockIds": [f"b_{documentId}"],
        "evidenceHash": f"hash-{documentId}-{versionId}",
    }


def _clearFactGraph() -> None:
    """清空 Fact 节点（连证据边）与 BusinessEntity 业务子图。"""
    neo4j.deleteBusinessGraph()
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)


@pytest.fixture(autouse=True)
def _cleanBusinessGraph() -> Any:
    """每用例前后清空事实与业务子图（只碰测试实例）。"""
    _clearFactGraph()
    yield
    _clearFactGraph()


@pytest.fixture
def factory(client: Any) -> Any:
    """真实 PG 会话工厂（client 夹具负责 TRUNCATE + 引擎替换）。"""
    return dbModule.getSessionFactory()


# ---------------------------------------------------------------------------
# 1. 列表
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_list_candidates_admin_only_and_filterable(
    client: Any, factory: Any
) -> None:
    """admin 200 + camelCase 字段 + filter；viewer 403。"""
    doc = await _seedDocument(factory)
    first = await _seedCandidate(factory, doc, clauseNo="5.2")
    await _seedCandidate(factory, doc, clauseNo="6.1", status="NEEDS_EVIDENCE")

    response = await client.get(_BASE, headers=ADMIN)
    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 2
    assert len(page["rows"]) == 2
    row = next(item for item in page["rows"] if item["id"] == first.id)
    assert row["clauseNo"] == "5.2"
    assert row["clauseType"] == "payment"
    assert row["versionId"] == doc.versionId
    assert row["blockIds"] == ["b_3_0007"]
    assert row["pageNumber"] == 3
    assert row["extractedBy"] == _EXTRACTOR
    assert row["status"] == "CANDIDATE"

    filtered = await client.get(
        _BASE, params={"status": "NEEDS_EVIDENCE", "catalogId": doc.catalogId}, headers=ADMIN
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["rows"][0]["clauseNo"] == "6.1"

    forbidden = await client.get(_BASE, headers=VIEWER)
    assert forbidden.status_code == 403

    invalidStatus = await client.get(_BASE, params={"status": "NOT_A_STATUS"}, headers=ADMIN)
    assert invalidStatus.status_code == 422, "非五态 status ⇒ 422，不得静默空页"


# ---------------------------------------------------------------------------
# 2. 确认 ⇒ 入图
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_accept_publishes_fact_node_with_evidence_edge(
    client: Any, factory: Any
) -> None:
    """ACCEPT ⇒ ACCEPTED + Fact 节点（业务属性）+ Contract 锚点 + 证据边（文档锚点）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT", "note": "条款与合同一致"},
        headers=ADMIN,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ACCEPTED"
    assert body["reviewedBy"] == ADMIN["X-User-Id"]
    assert body["reviewedTime"] is not None

    facts = _facts()
    assert len(facts) == 1, "ACCEPTED 必须入图"
    fact = facts[0]
    assert fact["key"] == _factKey(doc, candidate.id)
    assert fact["name"] == "付款条款"
    assert fact["factType"] == "clause"
    assert fact["clauseType"] == "payment"
    assert fact["amount"] == "人民币 100 万元"
    assert fact["date"] == "2026-01-01"
    assert fact["counterparty"] == _COUNTERPARTY
    assert fact["evidenceCount"] == 1

    [evidence] = fact["evidences"]
    assert evidence["documentId"] == doc.documentId
    assert evidence["versionId"] == doc.versionId
    assert evidence["pageNumber"] == 3
    assert evidence["blockIds"] == ["b_3_0007"]
    assert evidence["evidenceHash"] == candidate.contentHash
    # I3：T3 写边 → T5 读路径的边属性契约（文档维度内容属性必须落边）。
    assert evidence["title"] == "付款条款"
    assert evidence["clauseType"] == "payment"
    assert evidence["amount"] == "人民币 100 万元"
    assert evidence["date"] == "2026-01-01"
    assert evidence["counterparty"] == _COUNTERPARTY

    # I3：listFacts → buildClauseEvidence 组合断言（真实图写 + 真实读路径）。
    [row] = buildClauseEvidence(
        facts,
        catalogRows=[(doc.documentId, "L1", True)],
        question="付款条款",
        maxLevel="L1",
        topK=8,
    )
    assert row.title == "付款条款"
    assert "人民币 100 万元" in (row.snippet or ""), "边上的 amount 必须进入摘要"
    assert row.source_ref is not None
    assert row.source_ref.document_id == doc.documentId
    assert row.source_ref.page == 3

    contract = neo4j.getBusinessEntityNode("Contract", doc.documentId)
    assert contract is not None, "入图前必须先 upsert Contract 锚点"


# ---------------------------------------------------------------------------
# 3. 拒绝 ⇒ 不入图
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_reject_updates_db_but_never_publishes(
    client: Any, factory: Any
) -> None:
    """REJECT ⇒ REJECTED，图内零 Fact / 零证据边 / 零 Contract。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "REJECT", "note": "与主合同不一致"},
        headers=ADMIN,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "REJECTED"

    assert _facts() == []
    assert neo4j.getBusinessEntityNode("Contract", doc.documentId) is None


# ---------------------------------------------------------------------------
# 4. 四眼
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_four_eyes_blocks_self_review(client: Any, factory: Any) -> None:
    """reviewer == extracted_by ⇒ 422，DB 状态不变、图零写入。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc, extractedBy=ADMIN["X-User-Id"])

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert response.status_code == 422

    async with factory() as session:
        row = await session.get(ContractClauseCandidate, candidate.id)
        assert row is not None
        assert row.status == "CANDIDATE"
        assert row.reviewed_by is None
    assert _facts() == []


@pytest.mark.integration
async def test_four_eyes_blocks_null_extractor(client: Any, factory: Any) -> None:
    """extracted_by 为 NULL ⇒ 一律拒绝复核（NULL 会让四眼比较失效）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc, extractedBy=None)

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert response.status_code == 422
    assert _facts() == []


# ---------------------------------------------------------------------------
# 5. 幂等 / 终态
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_repeated_accept_is_idempotent(client: Any, factory: Any) -> None:
    """同一候选连续 ACCEPT 两次 ⇒ Fact 节点 1 个、证据边 1 条（不重复计数）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)

    for _ in range(2):
        response = await client.post(
            f"{_BASE}/{candidate.id}/review",
            json={"decision": "ACCEPT"},
            headers=ADMIN,
        )
        assert response.status_code == 200
        assert response.json()["status"] == "ACCEPTED"

    facts = _facts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 1
    assert len(facts[0]["evidences"]) == 1


@pytest.mark.integration
async def test_terminal_rejected_cannot_be_accepted(
    client: Any, factory: Any
) -> None:
    """REJECTED 后再 ACCEPT ⇒ 409（终态不可逆）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc, status="REJECTED")

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert response.status_code == 409
    assert _facts() == []


@pytest.mark.integration
async def test_needs_evidence_can_be_accepted(client: Any, factory: Any) -> None:
    """NEEDS_EVIDENCE → ACCEPT 成功入图（非终态可决策）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc, status="NEEDS_EVIDENCE")

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "ACCEPTED"
    assert neo4j.getFactNode(_factKey(doc, candidate.id)) is not None


@pytest.mark.integration
async def test_rejected_reject_is_conflict(client: Any, factory: Any) -> None:
    """REJECTED 再 REJECT 同样 409（终态任何决策都不可逆）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc, status="REJECTED")

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "REJECT"},
        headers=ADMIN,
    )
    assert response.status_code == 409


@pytest.mark.integration
async def test_unauthenticated_request_is_401(client: Any, factory: Any) -> None:
    """无 X-User-Id/Roles 头且无效 Bearer ⇒ 401（身份无法确认）。

    ⚠️ 纯无头请求在 stub 模式会兜底成 anonymous(admin，DEFAULT_STUB_ROLES)，
    因此用「无效 Bearer + 无 stub 头」表达真正的匿名请求。
    """
    response = await client.get(_BASE, headers={"Authorization": "Bearer not-a-jwt"})
    assert response.status_code == 401


@pytest.mark.integration
async def test_accepted_cannot_be_rejected(client: Any, factory: Any) -> None:
    """ACCEPTED 后 REJECT ⇒ 409（终态不可逆）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)
    accepted = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert accepted.status_code == 200

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "REJECT"},
        headers=ADMIN,
    )
    assert response.status_code == 409


# ---------------------------------------------------------------------------
# 6. 输入校验
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_invalid_decision_is_422(client: Any, factory: Any) -> None:
    """decision 非 ACCEPT/REJECT ⇒ 422（pydantic Literal）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "MAYBE"},
        headers=ADMIN,
    )
    assert response.status_code == 422


@pytest.mark.integration
async def test_unknown_candidate_is_404(client: Any, factory: Any) -> None:
    """候选不存在 ⇒ 404。"""
    response = await client.post(
        f"{_BASE}/999999/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# 7. commit 失败 ⇒ 图补偿（红线：只有 ACCEPTED 入图）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_commit_failure_compensates_fact_and_can_retry(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """图写成功 + DB commit 失败 ⇒ 删事实（连证据边），DB 保持 CANDIDATE；重试成功。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)
    originalCommit = clauseServiceModule._commitReviewedCandidate
    calls = {"count": 0}

    async def failFirstCommit(session: Any) -> None:
        calls["count"] += 1
        if calls["count"] == 1:
            raise InternalInvariantError("simulated commit failure")
        await originalCommit(session)

    monkeypatch.setattr(
        clauseServiceModule, "_commitReviewedCandidate", failFirstCommit
    )

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert response.status_code == 500, "commit 失败必须显式失败，不得假成功"
    assert calls["count"] == 1

    async with factory() as session:
        row = await session.get(ContractClauseCandidate, candidate.id)
        assert row is not None
        assert row.status == "CANDIDATE", "DB 不得停留在 ACCEPTED"
        assert row.reviewed_by is None
        assert row.reviewed_time is None

    key = _factKey(doc, candidate.id)
    assert neo4j.getFactNode(key) is None, "补偿必须删掉本次新建的 Fact 节点"
    assert _facts() == [], "DETACH DELETE 必须连带删掉证据边"
    assert neo4j.getBusinessEntityNode("Contract", doc.documentId) is not None, (
        "Contract 是文档级锚点，补偿不删"
    )

    # 补偿不破坏幂等：同一候选重试 ACCEPT 仍应成功。
    monkeypatch.undo()
    retry = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert retry.status_code == 200
    assert retry.json()["status"] == "ACCEPTED"
    assert neo4j.getFactNode(key) is not None
    facts = _facts()
    assert len(facts) == 1 and facts[0]["evidenceCount"] == 1


@pytest.mark.integration
async def test_commit_failure_never_deletes_preexisting_accepted_fact(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """已 ACCEPTED 再 ACCEPT + commit 失败 ⇒ 既有 Fact/证据边必须保留（不得误删）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)
    key = _factKey(doc, candidate.id)
    first = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert first.status_code == 200
    assert neo4j.getFactNode(key) is not None

    originalCommit = clauseServiceModule._commitReviewedCandidate

    async def failCommit(session: Any) -> None:
        raise InternalInvariantError("simulated commit failure")

    monkeypatch.setattr(clauseServiceModule, "_commitReviewedCandidate", failCommit)

    second = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert second.status_code == 500

    monkeypatch.setattr(clauseServiceModule, "_commitReviewedCandidate", originalCommit)

    assert neo4j.getFactNode(key) is not None, (
        "补偿不得删除写前已存在的 Fact（上次已 ACCEPTED 入图）"
    )
    facts = _facts()
    assert len(facts) == 1 and facts[0]["evidenceCount"] == 1
    async with factory() as session:
        row = await session.get(ContractClauseCandidate, candidate.id)
        assert row is not None
        assert row.status == "ACCEPTED", "DB 仍是第一次成功确认的状态"


@pytest.mark.integration
async def test_commit_failure_after_second_document_rolls_back_only_new_evidence(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I1-a：DOC-A 已入图 → DOC-B 同事实 commit 失败 ⇒ 只撤 B 边，A 边/事实与属性不动。"""
    docA = await _seedDocument(factory, documentId="DOC-CLAUSE-A")
    docB = await _seedDocument(factory, documentId="DOC-CLAUSE-B")
    # 缺合同编号 ⇒ 文档私有键（I2），跨文档共享必须靠同一合同编号。
    contractNo = "HT-REVIEW-SHARED"
    candidateA = await _seedCandidate(factory, docA, contractNo=contractNo)
    candidateB = await _seedCandidate(
        factory,
        docB,
        title="保密条款",
        content="双方对合同内容保密。",
        amount="人民币 200 万元",
        contractNo=contractNo,
    )
    key = _factKey(docA, candidateA.id, contractNo=contractNo)
    assert key == _factKey(docB, candidateB.id, contractNo=contractNo), (
        "同合同编号的两文档必须指向同一事实"
    )

    acceptedA = await client.post(
        f"{_BASE}/{candidateA.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert acceptedA.status_code == 200

    async def failCommit(session: Any) -> None:
        raise InternalInvariantError("simulated commit failure")

    monkeypatch.setattr(clauseServiceModule, "_commitReviewedCandidate", failCommit)

    failedB = await client.post(
        f"{_BASE}/{candidateB.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert failedB.status_code == 500
    monkeypatch.undo()

    facts = _facts()
    assert len(facts) == 1
    fact = facts[0]
    assert fact["key"] == key
    assert fact["evidenceCount"] == 1, "DOC-B 新增证据边必须被精确回滚"
    assert {ev["documentId"] for ev in fact["evidences"]} == {docA.documentId}
    assert fact["name"] == "付款条款", "既有事实属性不得被 DOC-B 改写"
    assert fact["amount"] == "人民币 100 万元"

    async with factory() as session:
        row = await session.get(ContractClauseCandidate, candidateB.id)
        assert row is not None
        assert row.status == "CANDIDATE"


@pytest.mark.integration
async def test_commit_compensation_stale_snapshot_keeps_sibling_evidence(
    client: Any,
) -> None:
    """I1：stale 快照（flags 声称 fact/边均本次新建）但图里已有兄弟边。

    若按 ``wasPreExisting=False`` 无条件删事实，会连带删掉并发提交的兄弟
    证据。补偿后必须：事实仍在、兄弟边仍在、仅本次边消失。
    """
    key = "ht-stale-snapshot#2.3"
    neo4j.upsertFactNode(key, name="共享事实", factType="clause")
    neo4j.linkFactEvidence(
        key, documentId="DOC-SIBLING", documentLabel="Contract",
        documentKey="DOC-SIBLING", evidence=_evidenceEdge("DOC-SIBLING", 7),
    )
    neo4j.linkFactEvidence(
        key, documentId="DOC-THIS", documentLabel="Contract",
        documentKey="DOC-THIS", evidence=_evidenceEdge("DOC-THIS", 7),
    )

    stale = FactGraphWriteResult(
        factKey=key,
        documentId="DOC-THIS",
        versionId=7,
        wasPreExisting=False,
        evidenceWasPreExisting=False,
    )
    await clauseServiceModule._compensatePublishedFact(stale)

    facts = _facts()
    assert len(facts) == 1 and facts[0]["key"] == key
    assert facts[0]["evidenceCount"] == 1, "只删本次边"
    assert {ev["documentId"] for ev in facts[0]["evidences"]} == {"DOC-SIBLING"}, (
        "并发提交的兄弟证据必须保留"
    )


@pytest.mark.integration
async def test_mid_write_compensation_stale_snapshot_keeps_sibling_evidence(
    client: Any,
) -> None:
    """I1：写图中途失败的补偿同样不得按 stale 快照无条件删事实。"""
    key = "ht-stale-midwrite#2.3"
    neo4j.upsertFactNode(key, name="共享事实", factType="clause")
    neo4j.linkFactEvidence(
        key, documentId="DOC-SIBLING", documentLabel="Contract",
        documentKey="DOC-SIBLING", evidence=_evidenceEdge("DOC-SIBLING", 7),
    )
    neo4j.linkFactEvidence(
        key, documentId="DOC-THIS", documentLabel="Contract",
        documentKey="DOC-THIS", evidence=_evidenceEdge("DOC-THIS", 7),
    )

    payload = SimpleNamespace(
        factKey=key, documentId="DOC-THIS", versionId=7
    )
    clauseGraphModule._compensateFailedFactWrite(
        payload, wasPreExisting=False, evidenceWasPreExisting=False
    )

    facts = _facts()
    assert len(facts) == 1 and facts[0]["key"] == key
    assert facts[0]["evidenceCount"] == 1
    assert {ev["documentId"] for ev in facts[0]["evidences"]} == {"DOC-SIBLING"}


@pytest.mark.integration
async def test_link_failure_compensates_new_fact(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fact MERGE 后证据边失败 ⇒ 删除本次新建 Fact，DB 保持 CANDIDATE。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)
    key = _factKey(doc, candidate.id)

    def failLink(*args: Any, **kwargs: Any) -> None:
        raise InternalInvariantError("simulated link failure")

    monkeypatch.setattr(neo4j, "linkFactEvidence", failLink)

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert response.status_code == 500
    assert neo4j.getFactNode(key) is None, "中途失败必须回滚刚写的 Fact"
    assert _facts() == []
    async with factory() as session:
        row = await session.get(ContractClauseCandidate, candidate.id)
        assert row is not None
        assert row.status == "CANDIDATE"


@pytest.mark.integration
async def test_link_failure_keeps_preexisting_fact(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """写前已存在 Fact 节点 + 证据边失败 ⇒ 节点保留（不得误删既有事实）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)
    key = _factKey(doc, candidate.id)
    neo4j.upsertFactNode(
        key, name="既有条款", factType="clause", properties={"amount": "旧金额"}
    )
    neo4j.linkFactEvidence(
        key,
        documentId="DOC-CLAUSE-OTHER",
        documentLabel="Contract",
        documentKey="DOC-CLAUSE-OTHER",
        evidence={
            "documentId": "DOC-CLAUSE-OTHER",
            "versionId": 7,
            "pageNumber": 1,
            "blockIds": ["b_other"],
            "evidenceHash": "other-hash",
        },
    )

    def failLink(*args: Any, **kwargs: Any) -> None:
        raise InternalInvariantError("simulated link failure")

    monkeypatch.setattr(neo4j, "linkFactEvidence", failLink)

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert response.status_code == 500
    node = neo4j.getFactNode(key)
    assert node is not None, "写前已存在的 Fact 不得被补偿删除"
    assert node["factType"] == "clause"
    assert node["name"] == "既有条款", "既有事实属性不得被本次候选改写"
    assert node["amount"] == "旧金额"
    facts = _facts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 1, "既有兄弟证据边必须保留"
    assert [ev["documentId"] for ev in facts[0]["evidences"]] == ["DOC-CLAUSE-OTHER"]
    async with factory() as session:
        row = await session.get(ContractClauseCandidate, candidate.id)
        assert row is not None
        assert row.status == "CANDIDATE"


# ---------------------------------------------------------------------------
# 8. 终审修复：audit 先于图写 + 事实键跨版本共享
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_audit_failure_leaves_no_fact_node(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I-2：audit 抛错 ⇒ API 失败、DB 原状态、图无 Fact/证据边（audit 在图写之前）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)

    async def failAudit(*args: Any, **kwargs: Any) -> None:
        raise InternalInvariantError("simulated audit failure")

    monkeypatch.setattr(clauseServiceModule._audit, "record", failAudit)

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert response.status_code == 500
    async with factory() as session:
        row = await session.get(ContractClauseCandidate, candidate.id)
        assert row is not None
        assert row.status == "CANDIDATE"
        assert row.reviewed_by is None
    assert neo4j.getFactNode(_factKey(doc, candidate.id)) is None
    assert _facts() == []


@pytest.mark.integration
async def test_two_versions_share_one_fact_with_separate_evidence(
    client: Any, factory: Any
) -> None:
    """同文档同条款不同版本 ⇒ 事实跨版本共享，证据边按 (文档, 版本) 各留一条。"""
    doc = await _seedDocument(factory)
    async with factory() as session:
        version2 = DocumentVersion(
            catalog_id=doc.catalogId,
            version_no=2,
            version_label="v2.0",
            source_key=f"s3://qa-knowledge-sources/{doc.documentId}-v2.pdf",
            status="PUBLISHED",
        )
        session.add(version2)
        await session.commit()
        version2Id = version2.id
    docV2 = SimpleNamespace(
        catalogId=doc.catalogId,
        versionId=version2Id,
        documentId=doc.documentId,
        documentName=doc.documentName,
    )
    candidateV1 = await _seedCandidate(factory, doc)
    candidateV2 = await _seedCandidate(
        factory, docV2, content="新版：买方应在验收后 60 日内支付货款。"
    )

    for candidateId in (candidateV1.id, candidateV2.id):
        response = await client.post(
            f"{_BASE}/{candidateId}/review",
            json={"decision": "ACCEPT"},
            headers=ADMIN,
        )
        assert response.status_code == 200

    facts = _facts()
    assert len(facts) == 1, "事实键与版本无关 ⇒ 同文档多版本共享一个 Fact"
    fact = facts[0]
    assert fact["key"] == _factKey(doc, candidateV1.id)
    assert fact["evidenceCount"] == 2, "证据边按 (documentId, versionId) 唯一 ⇒ 两版本各一条"
    assert {ev["versionId"] for ev in fact["evidences"]} == {doc.versionId, version2Id}
    assert {ev["documentId"] for ev in fact["evidences"]} == {doc.documentId}
