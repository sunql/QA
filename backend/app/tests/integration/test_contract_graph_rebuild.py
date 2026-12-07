"""批 5d T3：REGRAPH 从当前发布版本 ACCEPTED 候选重放图谱证据（真实 PG + Neo4j）。

钉住六件事：

1. 只重建**当前发布版本**的 ACCEPTED 候选（REJECTED 不入图）；
2. 复用批 5a 入图路径 ⇒ 每条款一个 Fact + 一条证据边；
3. 幂等：同文档同版本重复重建计数不变、图内不翻倍；
4. 非 admin ⇒ 403，图不写；
5. 无发布版本 ⇒ 404；无 ACCEPTED ⇒ 全零 200（不报错）；
6. Neo4j 不可达 ⇒ 503 且 DB 不变；单条写入失败 ⇒ 跳过并计入 skipped。

Neo4j 夹具照 ``test_contract_fact_graph.py`` 形态：未配置/不可达即 skip。
"""

from __future__ import annotations

import os
import uuid

import pytest
from httpx import AsyncClient

from app.infrastructure import neo4j_client as neo4j

pytestmark = pytest.mark.integration

ADMIN = {"X-User-Id": "graph-admin", "X-User-Roles": "admin"}
NON_ADMIN = {"X-User-Id": "graph-viewer", "X-User-Roles": "user"}
_CLEAR_FACTS_CQL = "MATCH (f:Fact) DETACH DELETE f"


def _candidate(
    catalogId: int, versionId: int, *, clauseNo: str, status: str, h: str
):
    from app.domain.contract_clause_models import ContractClauseCandidate

    return ContractClauseCandidate(
        catalog_id=catalogId,
        version_id=versionId,
        status=status,
        clause_no=clauseNo,
        clause_type="penalty",
        title=f"条款 {clauseNo}",
        content=f"条款正文 {clauseNo}",
        amount="1000",
        effective_date="2026-01-01",
        counterparty="苏州精密部件有限公司",
        contract_no="HT-2026-1206-001",
        page_number=1,
        block_ids=["b_1_0001"],
        confidence=0.9,
        llm_model="test-llm",
        evidence_refs=[{"versionId": versionId, "blockId": "b_1_0001"}],
        content_hash=h,
    )


async def _seed(dbSession, *, withPublishedVersion: bool = True):
    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import DocumentCatalog

    catalog = DocumentCatalog(
        document_id=f"DOC-REGRAPH-{uuid.uuid4().hex[:8]}",
        document_name="合同.docx",
        document_type="CONTRACT",
        security_level="L1",
        status="ACTIVE",
        version="v1.0",
    )
    dbSession.add(catalog)
    await dbSession.flush()
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key=f"s3://qa-knowledge-sources/sources/{uuid.uuid4().hex}.docx",
        sha256="a" * 64,
        mime_type=(
            "application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document"
        ),
        file_size=10,
        created_by="seed",
        status="PUBLISHED",
    )
    dbSession.add(version)
    await dbSession.flush()
    if withPublishedVersion:
        catalog.published_version_id = version.id
    dbSession.add(
        _candidate(catalog.id, version.id, clauseNo="5.1", status="ACCEPTED", h="1" * 64)
    )
    dbSession.add(
        _candidate(catalog.id, version.id, clauseNo="5.2", status="ACCEPTED", h="2" * 64)
    )
    dbSession.add(
        _candidate(catalog.id, version.id, clauseNo="5.3", status="REJECTED", h="3" * 64)
    )
    await dbSession.commit()
    await dbSession.refresh(catalog)
    return catalog, version


@pytest.fixture(autouse=True)
def requireNeo4jAndCleanGraph():
    if not os.environ.get("TEST_NEO4J_URI"):
        pytest.skip("TEST_NEO4J_URI 未配置，跳过 REGRAPH 集成测试")
    if not neo4j.isNeo4jAvailable():
        pytest.skip("Neo4j 不可达，跳过 REGRAPH 集成测试")
    neo4j.deleteBusinessGraph()
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)
    yield
    neo4j.deleteBusinessGraph()
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)


async def test_rebuild_writes_only_accepted_candidates(
    client: AsyncClient, dbSession
) -> None:
    catalog, _version = await _seed(dbSession)

    resp = await client.post(
        f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=ADMIN
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"rebuiltFacts": 2, "rebuiltEdges": 2, "skipped": 0}

    facts = neo4j.listFacts()
    assert len(facts) == 2
    assert all(fact["evidenceCount"] == 1 for fact in facts)
    assert all(
        evidence["documentId"] == catalog.document_id
        for fact in facts
        for evidence in fact["evidences"]
    )


async def test_rebuild_is_idempotent(client: AsyncClient, dbSession) -> None:
    catalog, _version = await _seed(dbSession)
    url = f"/api/v1/documents/{catalog.id}/graph/rebuild"

    first = await client.post(url, headers=ADMIN)
    second = await client.post(url, headers=ADMIN)
    assert first.status_code == 200 and second.status_code == 200
    assert first.json() == second.json() == {
        "rebuiltFacts": 2,
        "rebuiltEdges": 2,
        "skipped": 0,
    }

    facts = neo4j.listFacts()
    assert len(facts) == 2
    assert sum(fact["evidenceCount"] for fact in facts) == 2


async def test_rebuild_without_accepted_returns_zero(
    client: AsyncClient, dbSession
) -> None:
    from sqlalchemy import select

    from app.domain.contract_clause_models import (
        CANDIDATE_STATUS_ACCEPTED,
        CANDIDATE_STATUS_CANDIDATE,
        ContractClauseCandidate,
    )

    catalog, _version = await _seed(dbSession)
    rows = (
        await dbSession.execute(
            select(ContractClauseCandidate).where(
                ContractClauseCandidate.catalog_id == catalog.id,
                ContractClauseCandidate.status == CANDIDATE_STATUS_ACCEPTED,
            )
        )
    ).scalars().all()
    for row in rows:
        row.status = CANDIDATE_STATUS_CANDIDATE
    await dbSession.commit()

    resp = await client.post(
        f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=ADMIN
    )
    assert resp.status_code == 200
    assert resp.json() == {"rebuiltFacts": 0, "rebuiltEdges": 0, "skipped": 0}
    assert neo4j.listFacts() == []


async def test_rebuild_requires_admin(client: AsyncClient, dbSession) -> None:
    catalog, _version = await _seed(dbSession)
    resp = await client.post(
        f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=NON_ADMIN
    )
    assert resp.status_code == 403, resp.text
    assert neo4j.listFacts() == []


async def test_rebuild_without_published_version_is_404(
    client: AsyncClient, dbSession
) -> None:
    catalog, _version = await _seed(dbSession, withPublishedVersion=False)
    resp = await client.post(
        f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=ADMIN
    )
    assert resp.status_code == 404, resp.text
    assert neo4j.listFacts() == []


async def test_rebuild_returns_503_when_neo4j_unavailable(
    client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """预检在任何写之前：不可达 ⇒ 503，图不写、候选表不变。"""
    from sqlalchemy import select

    from app.domain.contract_clause_models import ContractClauseCandidate

    catalog, _version = await _seed(dbSession)
    before = (
        await dbSession.execute(
            select(ContractClauseCandidate.id, ContractClauseCandidate.status)
            .where(ContractClauseCandidate.catalog_id == catalog.id)
            .order_by(ContractClauseCandidate.id.asc())
        )
    ).all()

    monkeypatch.setattr(neo4j, "isNeo4jAvailable", lambda: False)

    resp = await client.post(
        f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=ADMIN
    )
    assert resp.status_code == 503, resp.text
    assert neo4j.listFacts() == []

    after = (
        await dbSession.execute(
            select(ContractClauseCandidate.id, ContractClauseCandidate.status)
            .where(ContractClauseCandidate.catalog_id == catalog.id)
            .order_by(ContractClauseCandidate.id.asc())
        )
    ).all()
    assert after == before


async def test_rebuild_skips_single_failure_and_continues(
    client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """单条写图失败 ⇒ skipped+1 + warning，其余候选继续成功。"""
    import app.services.contract_graph_service as graphService

    catalog, _version = await _seed(dbSession)
    realPublish = graphService.publishFactToGraph

    async def flakyPublish(payload):
        if payload.title == "条款 5.2":
            raise RuntimeError("模拟单条入图失败")
        return await realPublish(payload)

    monkeypatch.setattr(graphService, "publishFactToGraph", flakyPublish)

    resp = await client.post(
        f"/api/v1/documents/{catalog.id}/graph/rebuild", headers=ADMIN
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"rebuiltFacts": 1, "rebuiltEdges": 1, "skipped": 1}

    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 1
    assert facts[0]["key"].endswith("#5.1")
