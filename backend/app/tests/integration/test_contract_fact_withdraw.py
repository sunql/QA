"""批 5a T4：撤回一份文档只移除其证据；事实与其他证据保留（真实 Neo4j）。

不变量（spec §撤回语义）：

1. 撤回一份文档 ⇒ 删除该文档**全部版本**的 ``EVIDENCED_BY`` 边，逐边把事实
   ``evidenceCount`` −1；
2. 事实仍有其他文档证据 ⇒ 事实节点**保留**（不产生空事实）；
3. 计数归零 ⇒ 删除事实节点；
4. 幂等：重复撤回同一文档 ⇒ 无副作用、计数不为负；
5. ``GraphRelationService.deleteEvidenceByDocument`` 是 ``document_service``
   删文档路径的入口（本文件同时锁定这层委托）。

每用例前后同时清空 ``Fact`` 节点与 ``BusinessEntity`` 业务图：``Fact`` 不在
``BusinessEntity`` 主 label 下，只清业务图会让事实跨用例残留（evidenceCount
虚高 ⇒ 用例互相污染）。

连接目标由 ``integration/conftest.py`` 的 ``isolateNeo4jEnv`` 钉到
``TEST_NEO4J_URI`` 测试实例；未配置或不可达时整文件跳过。
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from types import SimpleNamespace

import pytest

from app.infrastructure import neo4j_client as neo4j
from app.services.contract_graph_service import (
    buildFactGraphPayload,
    publishFactToGraph,
)
from app.services.graph_relation_service import GraphRelationService

pytestmark = pytest.mark.integration

#: Fact 不是 BusinessEntity 子节点 ⇒ 清场必须单独 DETACH DELETE。
_CLEAR_FACTS_CQL = "MATCH (f:Fact) DETACH DELETE f"


def _clearFactGraph() -> None:
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)
    neo4j.deleteBusinessGraph()


@pytest.fixture(scope="module", autouse=True)
def requireNeo4j() -> None:
    """未配置测试实例或不可达时跳过整个文件（不阻断其他分片）。"""
    if not os.environ.get("TEST_NEO4J_URI"):
        pytest.skip("TEST_NEO4J_URI 未配置，跳过事实撤回集成测试")
    if not neo4j.isNeo4jAvailable():
        pytest.skip("Neo4j 不可达，跳过事实撤回集成测试")


@pytest.fixture(autouse=True)
def _cleanGraph(requireNeo4j) -> Iterator[None]:
    _clearFactGraph()
    yield
    _clearFactGraph()


def _candidate(*, versionId: int = 10) -> SimpleNamespace:
    """同合同号/同条款的候选快照 ⇒ 跨文档算出同一个事实键。"""
    return SimpleNamespace(
        id=1,
        version_id=versionId,
        clause_no="2.3",
        clause_type="penalty",
        title="违约金",
        content="逾期违约金 0.5%",
        amount=None,
        effective_date=None,
        counterparty="苏州精密部件有限公司",
        page_number=1,
        block_ids=["b_1_0001"],
        content_hash="a" * 64,
        contract_no="HT-2026-1205-001",
    )


def _publish(documentId: str, *, versionId: int = 10):
    return buildFactGraphPayload(
        _candidate(versionId=versionId),
        documentId=documentId,
        documentName=f"{documentId}.pdf",
        documentType="CONTRACT",
    )


async def test_withdraw_one_document_keeps_fact_and_other_evidence():
    await publishFactToGraph(_publish("DOC-A"))
    await publishFactToGraph(_publish("DOC-B"))
    assert len(neo4j.listFacts()) == 1

    neo4j.deleteEvidenceByDocument("DOC-A")

    facts = neo4j.listFacts()
    assert len(facts) == 1, "B 仍证明该事实 ⇒ 事实节点必须保留"
    assert facts[0]["evidenceCount"] == 1
    assert {e["documentId"] for e in facts[0]["evidences"]} == {"DOC-B"}


async def test_withdraw_last_evidence_removes_fact():
    await publishFactToGraph(_publish("DOC-A"))

    neo4j.deleteEvidenceByDocument("DOC-A")

    assert neo4j.listFacts() == [], "最后一份证据被撤 ⇒ 不得留下空事实"


async def test_withdraw_is_idempotent():
    await publishFactToGraph(_publish("DOC-A"))

    neo4j.deleteEvidenceByDocument("DOC-A")
    neo4j.deleteEvidenceByDocument("DOC-A")

    assert neo4j.listFacts() == []


async def test_withdraw_document_removes_all_its_version_edges():
    """同文档多版本证据：撤文档删除**全部版本**的边，只留其他文档证据。"""
    await publishFactToGraph(_publish("DOC-A", versionId=10))
    await publishFactToGraph(_publish("DOC-A", versionId=11))
    await publishFactToGraph(_publish("DOC-B"))
    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 3

    neo4j.deleteEvidenceByDocument("DOC-A")

    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 1
    assert {e["documentId"] for e in facts[0]["evidences"]} == {"DOC-B"}
    assert {e["versionId"] for e in facts[0]["evidences"]} == {10}


async def test_graph_relation_service_withdraw_delegates_to_neo4j():
    """document_service 的删文档路径经服务层入口撤回证据（接口契约）。"""
    await publishFactToGraph(_publish("DOC-A"))
    await publishFactToGraph(_publish("DOC-B"))

    deleted = GraphRelationService().deleteEvidenceByDocument("DOC-A")

    assert deleted == 0, "事实仍有 B 证据 ⇒ 返回删除的事实数 0"
    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 1
    assert {e["documentId"] for e in facts[0]["evidences"]} == {"DOC-B"}
