"""合同条款候选复核 API + 发布入图（批 4a Task 5）。

真实 PG + 真实测试 Neo4j。钉住六件事：

1. **列表**：admin 可见（camelCase 字段/分页/filter），viewer 403；
2. **确认 ⇒ 入图**：status=ACCEPTED + Clause 节点（锚点属性直达）+ Contract 节点
   + ``Contract-[HAS_CLAUSE]->Clause`` 边（evidenceHash/versionId）；
3. **拒绝 ⇒ 不入图**：status=REJECTED，图内零 Clause / 零 HAS_CLAUSE；
4. **四眼**：reviewer == extracted_by 或 extracted_by 为 NULL ⇒ 拒绝，DB 不变、图不写；
5. **幂等 / 终态**：连续 ACCEPT 两次 ⇒ 节点/边各 1；REJECTED 后再 ACCEPT ⇒ 409；
6. **非法 decision** ⇒ 422（pydantic Literal）。

⚠️ 本文件不联网调 LLM；候选行全部 ORM 直插。
"""

from __future__ import annotations

import hashlib
from types import SimpleNamespace
from typing import Any

import pytest

import app.services.contract_clause_service as clauseServiceModule
from app.domain.contract_clause_models import ContractClauseCandidate
from app.domain.document_pipeline_models import DocumentVersion
from app.domain.exceptions import InternalInvariantError
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule
from app.infrastructure import neo4j_client as neo4j

_BASE = "/api/v1/contract-clauses"
ADMIN = {"X-User-Id": "cc-review-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "cc-review-viewer", "X-User-Roles": "viewer"}
_EXTRACTOR = "cc-review-extractor"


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
) -> SimpleNamespace:
    """直插一行候选（证据非空 / 锚点齐全）。"""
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
            amount="人民币 100 万元",
            effective_date="2026-01-01",
            counterparty="测试供应商",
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


def _clauseKey(doc: SimpleNamespace, clauseNo: str = "5.2") -> str:
    """Clause key 契约：``{document_id}:v{version_id}:{clause_no}``（版本区分）。"""
    return f"{doc.documentId}:v{doc.versionId}:{clauseNo}"


def _clauseNodes() -> list[dict[str, Any]]:
    return [
        node
        for node in neo4j.getBusinessGraphSnapshot()["nodes"]
        if node["entityType"] == "Clause"
    ]


def _hasClauseEdges() -> list[dict[str, Any]]:
    return [
        edge
        for edge in neo4j.getBusinessGraphSnapshot()["edges"]
        if edge["relType"] == "HAS_CLAUSE"
    ]


@pytest.fixture(autouse=True)
def _cleanBusinessGraph() -> Any:
    """每用例前后清空业务子图（只碰 BusinessEntity，不动本体图）。"""
    neo4j.deleteBusinessGraph()
    yield
    neo4j.deleteBusinessGraph()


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
async def test_accept_publishes_clause_node_with_anchor_properties(
    client: Any, factory: Any
) -> None:
    """ACCEPT ⇒ ACCEPTED + Clause 节点（锚点属性）+ Contract 节点 + HAS_CLAUSE 边。"""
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

    key = _clauseKey(doc)
    node = neo4j.getBusinessEntityNode("Clause", key)
    assert node is not None, "ACCEPTED 必须入图"
    assert node["entityType"] == "Clause"
    assert node["name"] == "付款条款"
    assert node["code"] == key
    assert node["documentId"] == doc.documentId
    assert node["versionId"] == doc.versionId
    assert node["pageNumber"] == 3
    assert node["blockIds"] == ["b_3_0007"]
    assert node["clauseType"] == "payment"
    assert node["amount"] == "人民币 100 万元"
    assert node["date"] == "2026-01-01"
    assert node["counterparty"] == "测试供应商"

    contract = neo4j.getBusinessEntityNode("Contract", doc.documentId)
    assert contract is not None, "入图前必须先 upsert Contract 节点"

    [edge] = _hasClauseEdges()
    assert edge["fromKey"] == doc.documentId
    assert edge["toKey"] == key
    assert edge["properties"]["evidenceHash"] == candidate.contentHash
    assert edge["properties"]["versionId"] == doc.versionId


# ---------------------------------------------------------------------------
# 3. 拒绝 ⇒ 不入图
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_reject_updates_db_but_never_publishes(
    client: Any, factory: Any
) -> None:
    """REJECT ⇒ REJECTED，图内零 Clause / 零 HAS_CLAUSE / 零 Contract。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "REJECT", "note": "与主合同不一致"},
        headers=ADMIN,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "REJECTED"

    assert _clauseNodes() == []
    assert _hasClauseEdges() == []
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
    assert _clauseNodes() == []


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
    assert _clauseNodes() == []


# ---------------------------------------------------------------------------
# 5. 幂等 / 终态
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_repeated_accept_is_idempotent(client: Any, factory: Any) -> None:
    """同一候选连续 ACCEPT 两次 ⇒ Clause 节点 / HAS_CLAUSE 边各 1。"""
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

    assert len(_clauseNodes()) == 1
    assert len(_hasClauseEdges()) == 1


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
    assert _clauseNodes() == []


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
    assert neo4j.getBusinessEntityNode("Clause", _clauseKey(doc)) is not None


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
async def test_commit_failure_compensates_clause_and_can_retry(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """图写成功 + DB commit 失败 ⇒ 删 Clause/边，DB 保持 CANDIDATE；重试成功。"""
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

    key = _clauseKey(doc)
    assert neo4j.getBusinessEntityNode("Clause", key) is None, "补偿必须删掉 Clause 节点"
    assert _hasClauseEdges() == [], "DETACH DELETE 必须连带删掉 HAS_CLAUSE 边"
    assert neo4j.getBusinessEntityNode("Contract", doc.documentId) is not None, (
        "Contract 是文档级节点，补偿不删"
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
    assert neo4j.getBusinessEntityNode("Clause", key) is not None
    assert len(_hasClauseEdges()) == 1


@pytest.mark.integration
async def test_commit_failure_never_deletes_preexisting_accepted_clause(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """已 ACCEPTED 再 ACCEPT + commit 失败 ⇒ 既有 Clause/边必须保留（不得误删）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)
    key = _clauseKey(doc)
    first = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert first.status_code == 200
    assert neo4j.getBusinessEntityNode("Clause", key) is not None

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

    assert neo4j.getBusinessEntityNode("Clause", key) is not None, (
        "补偿不得删除写前已存在的 Clause（上次已 ACCEPTED 入图）"
    )
    assert len(_hasClauseEdges()) == 1
    async with factory() as session:
        row = await session.get(ContractClauseCandidate, candidate.id)
        assert row is not None
        assert row.status == "ACCEPTED", "DB 仍是第一次成功确认的状态"


@pytest.mark.integration
async def test_link_failure_compensates_new_clause(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Clause MERGE 后 link 失败 ⇒ 删除本次新建 Clause，DB 保持 CANDIDATE。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)
    key = _clauseKey(doc)

    def failLink(*args: Any, **kwargs: Any) -> None:
        raise InternalInvariantError("simulated link failure")

    monkeypatch.setattr(neo4j, "linkBusinessRelation", failLink)

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert response.status_code == 500
    assert neo4j.getBusinessEntityNode("Clause", key) is None, "中途失败必须回滚刚写的 Clause"
    assert _hasClauseEdges() == []
    async with factory() as session:
        row = await session.get(ContractClauseCandidate, candidate.id)
        assert row is not None
        assert row.status == "CANDIDATE"


@pytest.mark.integration
async def test_link_failure_keeps_preexisting_clause(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """写前已存在 Clause 节点 + link 失败 ⇒ 节点保留（不得误删既有节点）。"""
    doc = await _seedDocument(factory)
    candidate = await _seedCandidate(factory, doc)
    key = _clauseKey(doc)
    neo4j.upsertBusinessEntityNode(
        label="Clause", key=key, code=key, name="既有条款", source="test_seed"
    )

    def failLink(*args: Any, **kwargs: Any) -> None:
        raise InternalInvariantError("simulated link failure")

    monkeypatch.setattr(neo4j, "linkBusinessRelation", failLink)

    response = await client.post(
        f"{_BASE}/{candidate.id}/review",
        json={"decision": "ACCEPT"},
        headers=ADMIN,
    )
    assert response.status_code == 500
    node = neo4j.getBusinessEntityNode("Clause", key)
    assert node is not None, "写前已存在的 Clause 不得被补偿删除"
    async with factory() as session:
        row = await session.get(ContractClauseCandidate, candidate.id)
        assert row is not None
        assert row.status == "CANDIDATE"


# ---------------------------------------------------------------------------
# 8. 终审修复：audit 先于图写 + 版本化 key
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_audit_failure_leaves_no_clause_node(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I-2：audit 抛错 ⇒ API 失败、DB 原状态、图无 Clause/边（audit 在图写之前）。"""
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
    assert neo4j.getBusinessEntityNode("Clause", _clauseKey(doc)) is None
    assert _hasClauseEdges() == []


@pytest.mark.integration
async def test_two_versions_create_independent_clause_nodes(
    client: Any, factory: Any
) -> None:
    """I-3：同文档同条款不同版本 ⇒ 两个独立 Clause 节点（旧版本锚点不被覆盖）。"""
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

    keyV1 = _clauseKey(doc)
    keyV2 = f"{doc.documentId}:v{version2Id}:5.2"
    assert keyV1 != keyV2
    assert neo4j.getBusinessEntityNode("Clause", keyV1) is not None
    assert neo4j.getBusinessEntityNode("Clause", keyV2) is not None
    assert neo4j.getBusinessEntityNode("Clause", f"{doc.documentId}:5.2") is None, (
        "不得再产生无版本段的旧格式 key"
    )
    assert len([node for node in _clauseNodes() if node["entityType"] == "Clause"]) == 2
