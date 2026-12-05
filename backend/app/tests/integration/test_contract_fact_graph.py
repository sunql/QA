"""批 5a T3：两文档同事实 ⇒ 1 个 Fact 节点 + 2 条证据边（真实 Neo4j 测试实例）。"""
from __future__ import annotations

import os

import pytest

from app.infrastructure import neo4j_client as neo4j
from app.services.contract_graph_service import buildFactGraphPayload, publishFactToGraph

pytestmark = pytest.mark.integration

#: Fact 节点不在 BusinessEntity 主 label 下 ⇒ deleteBusinessGraph 清不到，显式补清。
_CLEAR_FACTS_CQL = "MATCH (f:Fact) DETACH DELETE f"


class _Candidate:
    def __init__(self, **kw):
        self.id = kw.get("id", 1)
        self.version_id = kw.get("version_id", 10)
        self.clause_no = kw.get("clause_no", "2.3")
        self.clause_type = kw.get("clause_type", "penalty")
        self.title = kw.get("title", "违约金")
        self.content = kw.get("content", "逾期违约金 0.5%")
        self.amount = kw.get("amount")
        self.effective_date = kw.get("effective_date")
        self.counterparty = kw.get("counterparty", "苏州精密部件有限公司")
        self.page_number = kw.get("page_number", 1)
        self.block_ids = kw.get("block_ids", ["b_1_0001"])
        self.content_hash = kw.get("content_hash", "a" * 64)
        self.contract_no = kw.get("contract_no", "HT-2026-1205-001")


def _clearGraph() -> None:
    """清空业务子图（BusinessEntity + 边）与 Fact 节点（含证据边）。"""
    neo4j.deleteBusinessGraph()
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)


@pytest.fixture(scope="module", autouse=True)
def requireNeo4j():
    """未配置测试实例或不可达时跳过整个文件（照 T1 集成测试形态）。"""
    if not os.environ.get("TEST_NEO4J_URI"):
        pytest.skip("TEST_NEO4J_URI 未配置，跳过事实图集成测试")
    if not neo4j.isNeo4jAvailable():
        pytest.skip("Neo4j 不可达，跳过事实图集成测试")


@pytest.fixture(autouse=True)
def _cleanGraph():
    _clearGraph()
    yield
    _clearGraph()


async def test_two_documents_share_one_fact_node():
    payloadA = buildFactGraphPayload(
        _Candidate(), documentId="DOC-A", documentName="a.pdf", documentType="CONTRACT"
    )
    payloadB = buildFactGraphPayload(
        _Candidate(), documentId="DOC-B", documentName="b.pdf", documentType="CONTRACT"
    )
    assert payloadA.factKey == payloadB.factKey

    await publishFactToGraph(payloadA)
    await publishFactToGraph(payloadB)

    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 2
    assert {e["documentId"] for e in facts[0]["evidences"]} == {"DOC-A", "DOC-B"}


async def test_repeated_publish_same_document_does_not_double_count():
    payload = buildFactGraphPayload(
        _Candidate(), documentId="DOC-A", documentName="a.pdf", documentType="CONTRACT"
    )
    await publishFactToGraph(payload)
    await publishFactToGraph(payload)
    facts = neo4j.listFacts()
    assert len(facts) == 1 and facts[0]["evidenceCount"] == 1


async def test_missing_clause_no_uses_candidate_ordinal():
    """无条款号的同文档两候选 ⇒ 不同 factKey（证明 clauseOrdinal=candidate.id 已传入）。"""
    a = buildFactGraphPayload(
        _Candidate(id=101, clause_no=None), documentId="DOC-A", documentName="a",
        documentType="CONTRACT",
    )
    b = buildFactGraphPayload(
        _Candidate(id=102, clause_no=None), documentId="DOC-A", documentName="a",
        documentType="CONTRACT",
    )
    assert a.factKey != b.factKey
    assert a.factKey.startswith("doc-"), "无条款号 ⇒ 强制文档私有作用域"


async def test_fact_key_differs_across_contracts():
    a = buildFactGraphPayload(
        _Candidate(contract_no="HT-1"), documentId="DOC-A", documentName="a",
        documentType="CONTRACT",
    )
    b = buildFactGraphPayload(
        _Candidate(contract_no="HT-2"), documentId="DOC-B", documentName="b",
        documentType="CONTRACT",
    )
    assert a.factKey != b.factKey
