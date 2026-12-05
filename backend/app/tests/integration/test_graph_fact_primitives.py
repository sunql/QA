"""事实图原语集成测试（批 5a T1）：真实 Neo4j 语义验收。

覆盖：
- 同文档重复发布 ⇒ evidenceCount 只 +1（ON CREATE 不重复计数）；
- 两文档同 fact ⇒ 1 个 Fact 节点 + 2 条证据；
- 撤回一份文档 ⇒ 只删该文档证据，事实与 sibling 证据保留；
- 撤回最后一份 ⇒ 事实节点删除；
- 重复撤回同一文档 ⇒ 幂等、计数不为负、不抛；
- 非法 documentLabel ⇒ 白名单 ValueError；
- 无证据事实 ⇒ listFacts **跳过**（不返回零证据幽灵事实）；L1 只读检索口径；
- ensureFactKeyConstraint 幂等且不抛。

连接目标由 integration/conftest.py 的 `isolateNeo4jEnv` 钉到 `TEST_NEO4J_URI`
测试实例；未配置或不可达时整文件跳过（不让图库问题阻断其他分片）。
每用例前后清空 Fact 节点与 BusinessEntity 业务图，不污染测试实例。
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

from app.infrastructure import neo4j_client as neo4j

pytestmark = pytest.mark.integration

#: 每用例前后需要清空的图范围；Fact 不在 BusinessEntity 主 label 下。
_CLEAR_FACTS_CQL = "MATCH (f:Fact) DETACH DELETE f"


def _evidence(documentId: str, versionId: str | None = None) -> dict:
    """构造一条完整证据（含全部必填文档维度锚点）。"""
    resolvedVersion = versionId or f"{documentId}-v1"
    return {
        "documentId": documentId,
        "versionId": resolvedVersion,
        "pageNumber": 1,
        "blockIds": [f"{documentId}-block-1"],
        "evidenceHash": f"{documentId}-hash-{resolvedVersion}",
    }


def _clearFactGraph() -> None:
    driver = neo4j.getDriver()
    with driver.session() as session:
        session.run(_CLEAR_FACTS_CQL)
    neo4j.deleteBusinessGraph()


@pytest.fixture(scope="module", autouse=True)
def requireNeo4j() -> None:
    """未配置测试实例或不可达时跳过整个文件。"""
    if not os.environ.get("TEST_NEO4J_URI"):
        pytest.skip("TEST_NEO4J_URI 未配置，跳过事实图集成测试")
    if not neo4j.isNeo4jAvailable():
        pytest.skip("Neo4j 不可达，跳过事实图集成测试")


@pytest.fixture(autouse=True)
def cleanFactGraph(requireNeo4j) -> Iterator[None]:
    """每用例前后清空 Fact 与 BusinessEntity（测试实例内）。"""
    _clearFactGraph()
    yield
    _clearFactGraph()


def _seedSharedFact(factKey: str = "fact:shared") -> None:
    neo4j.upsertFactNode(
        factKey, name="共享事实", factType="CLAUSE",
        properties={"clauseType": "payment", "amount": 100},
    )
    for documentId in ("doc-a", "doc-b"):
        neo4j.linkFactEvidence(
            factKey,
            documentId=documentId,
            documentLabel="Contract",
            documentKey=documentId,
            evidence=_evidence(documentId),
        )


def test_same_document_published_twice_counts_once() -> None:
    neo4j.upsertFactNode("fact:repeat", name="重复发布", factType="CLAUSE")
    evidence = _evidence("doc-repeat")
    for _ in range(2):
        neo4j.linkFactEvidence(
            "fact:repeat",
            documentId="doc-repeat",
            documentLabel="Contract",
            documentKey="doc-repeat",
            evidence=evidence,
        )

    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 1
    assert len(facts[0]["evidences"]) == 1


def test_same_document_different_versions_get_separate_evidence() -> None:
    """证据边按 (documentId, versionId) 唯一：同文档多版本各自一条、count 各 +1。"""
    factKey = "fact:versions"
    neo4j.upsertFactNode(factKey, name="多版本事实", factType="CLAUSE")
    for versionId in ("v1", "v2"):
        neo4j.linkFactEvidence(
            factKey,
            documentId="doc-v",
            documentLabel="Contract",
            documentKey="doc-v",
            evidence=_evidence("doc-v", versionId=versionId),
        )

    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 2
    assert {ev["versionId"] for ev in facts[0]["evidences"]} == {"v1", "v2"}


def test_v2_first_then_v1_keeps_both_anchors() -> None:
    """顺序无关：v2 先确认、v1 后确认不得把 v2 锚点回写成 v1。"""
    factKey = "fact:version-order"
    neo4j.upsertFactNode(factKey, name="顺序事实", factType="CLAUSE")
    for versionId in ("v2", "v1"):
        neo4j.linkFactEvidence(
            factKey,
            documentId="doc-order",
            documentLabel="Contract",
            documentKey="doc-order",
            evidence=_evidence("doc-order", versionId=versionId),
        )

    facts = neo4j.listFacts()
    assert facts[0]["evidenceCount"] == 2
    assert {ev["versionId"] for ev in facts[0]["evidences"]} == {"v2", "v1"}
    v2Evidence = neo4j.getFactEvidence(
        factKey, documentId="doc-order", versionId="v2"
    )
    assert v2Evidence is not None
    assert v2Evidence["versionId"] == "v2"


def test_get_fact_evidence_returns_edge_or_none() -> None:
    factKey = "fact:probe"
    neo4j.upsertFactNode(factKey, name="探测事实", factType="CLAUSE")
    neo4j.linkFactEvidence(
        factKey,
        documentId="doc-probe",
        documentLabel="Contract",
        documentKey="doc-probe",
        evidence=_evidence("doc-probe", versionId="v1"),
    )

    found = neo4j.getFactEvidence(factKey, documentId="doc-probe", versionId="v1")
    assert found is not None
    assert found["documentId"] == "doc-probe"
    assert found["evidenceHash"] == "doc-probe-hash-v1"
    assert (
        neo4j.getFactEvidence(factKey, documentId="doc-probe", versionId="v2")
        is None
    )


def test_delete_fact_evidence_keeps_sibling_then_deletes_fact_when_empty() -> None:
    _seedSharedFact()

    assert (
        neo4j.deleteFactEvidence(
            "fact:shared", documentId="doc-a", versionId="doc-a-v1"
        )
        == 0
    )
    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 1
    assert {ev["documentId"] for ev in facts[0]["evidences"]} == {"doc-b"}

    assert (
        neo4j.deleteFactEvidence(
            "fact:shared", documentId="doc-b", versionId="doc-b-v1"
        )
        == 1
    )
    assert neo4j.getFactNode("fact:shared") is None


def test_delete_fact_evidence_is_idempotent() -> None:
    _seedSharedFact()

    neo4j.deleteFactEvidence("fact:shared", documentId="doc-a", versionId="doc-a-v1")
    # 第二次删同一条边：无副作用、不抛、计数不变负
    assert (
        neo4j.deleteFactEvidence(
            "fact:shared", documentId="doc-a", versionId="doc-a-v1"
        )
        == 0
    )
    facts = neo4j.listFacts()
    assert facts[0]["evidenceCount"] == 1


def test_upsert_fact_node_does_not_overwrite_existing_properties() -> None:
    """后续候选不得改写既有事实的 name/属性（ON CREATE SET）。"""
    neo4j.upsertFactNode(
        "fact:stable", name="原名", factType="CLAUSE", properties={"amount": "100"}
    )
    neo4j.upsertFactNode(
        "fact:stable", name="新名", factType="CLAUSE", properties={"amount": "200"}
    )

    node = neo4j.getFactNode("fact:stable")
    assert node is not None
    assert node["name"] == "原名"
    assert node["amount"] == "100"


def test_two_documents_same_fact_share_one_node() -> None:
    _seedSharedFact()

    facts = neo4j.listFacts()
    assert len(facts) == 1
    fact = facts[0]
    assert fact["key"] == "fact:shared"
    assert fact["evidenceCount"] == 2
    assert {ev["documentId"] for ev in fact["evidences"]} == {"doc-a", "doc-b"}

    node = neo4j.getFactNode("fact:shared")
    assert node is not None
    assert node["evidenceCount"] == 2


def test_withdraw_one_document_keeps_fact_and_sibling_evidence() -> None:
    _seedSharedFact()

    deleted = neo4j.deleteEvidenceByDocument("doc-a")

    assert deleted == 0  # 事实未删，仅证据边移除
    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 1
    assert {ev["documentId"] for ev in facts[0]["evidences"]} == {"doc-b"}


def test_withdraw_last_document_deletes_fact() -> None:
    _seedSharedFact()
    neo4j.deleteEvidenceByDocument("doc-a")

    deleted = neo4j.deleteEvidenceByDocument("doc-b")

    assert deleted == 1
    assert neo4j.getFactNode("fact:shared") is None
    assert neo4j.listFacts() == []


def test_repeated_withdraw_is_idempotent_and_never_negative() -> None:
    _seedSharedFact()

    neo4j.deleteEvidenceByDocument("doc-a")
    # 第二次撤同一文档：无匹配边 ⇒ 无副作用、不抛、计数不变负
    assert neo4j.deleteEvidenceByDocument("doc-a") == 0

    facts = neo4j.listFacts()
    assert len(facts) == 1
    assert facts[0]["evidenceCount"] == 1


def test_illegal_document_label_is_rejected_before_driver() -> None:
    neo4j.upsertFactNode("fact:evil", name=None, factType="CLAUSE")

    with pytest.raises(ValueError, match="Invalid business entity label"):
        neo4j.linkFactEvidence(
            "fact:evil",
            documentId="doc-evil",
            documentLabel="Evil",
            documentKey="doc-evil",
            evidence=_evidence("doc-evil"),
        )

    # 节点仍在图里，但没有证据 ⇒ listFacts 不返回幽灵事实。
    assert neo4j.getFactNode("fact:evil") is not None
    assert neo4j.listFacts() == []


def test_list_facts_skips_fact_without_edges() -> None:
    neo4j.upsertFactNode("fact:solo", name="孤立事实", factType="CLAUSE")

    assert neo4j.listFacts() == [], "零证据事实不得进入检索"
    assert neo4j.getFactNode("fact:solo") is not None, "跳过 ≠ 删除"


def test_ensure_fact_key_constraint_is_idempotent() -> None:
    neo4j.ensureFactKeyConstraint()
    neo4j.ensureFactKeyConstraint()  # 重复调用不抛

    driver = neo4j.getDriver()
    with driver.session() as session:
        names = {
            record["name"]
            for record in session.run("SHOW CONSTRAINTS YIELD name RETURN name")
        }
    assert "fact_key_unique" in names
