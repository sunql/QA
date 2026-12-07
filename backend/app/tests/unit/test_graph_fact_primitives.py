"""图谱事实原语（批 5a T1）：白名单 + Cypher 形状 + 计数语义（不打真实图）。"""
from __future__ import annotations

import inspect

import pytest

from app.domain import graph_allowlist
from app.infrastructure import neo4j_client as neo4j

_EVIDENCE = {
    "documentId": "doc-1",
    "versionId": "v1",
    "pageNumber": 1,
    "blockIds": ["b1"],
    "evidenceHash": "hash-1",
}


def test_fact_allowlists_are_separate_from_business_entities() -> None:
    assert frozenset({"Fact"}) == graph_allowlist.FACT_LABELS
    assert frozenset({"EVIDENCED_BY"}) == graph_allowlist.FACT_RELATION_TYPES
    # 事实节点**不是**业务实体：两者不得互相污染
    assert "Fact" not in graph_allowlist.BUSINESS_ENTITY_LABELS
    assert "EVIDENCED_BY" not in graph_allowlist.BUSINESS_RELATION_TYPES


def test_fact_primitives_exist_and_are_parameterized() -> None:
    for name in (
        "upsertFactNode", "linkFactEvidence", "deleteEvidenceByDocument",
        "listFacts", "getFactNode", "deleteFactNode",
    ):
        assert hasattr(neo4j, name), name
    # 值必须参数化（不得字符串插值进 CQL）
    src = inspect.getsource(neo4j.deleteEvidenceByDocument)
    assert "$documentId" in src
    assert "MATCH" in src and "DETACH DELETE" in src


def test_list_facts_limit_is_bounded() -> None:
    src = inspect.getsource(neo4j.listFacts)
    assert "LIMIT $limit" in src


def test_list_facts_filters_phantom_evidence() -> None:
    # OPTIONAL MATCH 未命中时 collect 会产出一条全 null map ⇒ 必须过滤掉。
    src = inspect.getsource(neo4j.listFacts)
    assert "WHERE ev.documentId IS NOT NULL" in src


def test_list_facts_skips_zero_evidence_and_orders_deterministically() -> None:
    src = inspect.getsource(neo4j.listFacts)
    assert "WHERE f.evidenceCount > 0" in src, "零证据幽灵事实不得进入检索"
    assert "ORDER BY f.key" in src, "结果必须确定（LIMIT 切片不抖动）"


def test_delete_business_graph_also_clears_fact_nodes() -> None:
    """运维重置/seed 重放必须一并清 Fact，否则留下无锚点幽灵事实。"""
    src = inspect.getsource(neo4j.deleteBusinessGraph)
    assert "MATCH (b:BusinessEntity)" in src
    assert "MATCH (f:{_FACT_LABEL})" in src
    assert "DETACH DELETE f" in src
    # 删除范围仍封闭：不碰本体 label
    for ontologyLabel in ("Class", "Property", "Metric"):
        assert f":{ontologyLabel}" not in src


def test_delete_evidence_counts_distinct_facts() -> None:
    # 一个 documentId 可能挂多个锚点；删除计数按事实去重。
    src = inspect.getsource(neo4j.deleteEvidenceByDocument)
    assert "count(DISTINCT f)" in src


def test_link_fact_evidence_rejects_unknown_document_label() -> None:
    # 白名单断言在访问 driver 之前抛错（防 CQL label 注入）。
    with pytest.raises(ValueError, match="Invalid business entity label"):
        neo4j.linkFactEvidence(
            "fact:1", documentId="doc-1", documentLabel="Evil",
            documentKey="doc-1", evidence=_EVIDENCE,
        )


def test_link_fact_evidence_rejects_missing_anchor_keys() -> None:
    # 缺任一锚点 ⇒ T5 会拿到 null 引用，写前拒绝。
    with pytest.raises(ValueError, match="evidence missing required keys"):
        neo4j.linkFactEvidence(
            "fact:1", documentId="doc-1", documentLabel="Contract",
            documentKey="doc-1", evidence={"documentId": "doc-1"},
        )


def test_ensure_fact_key_constraint_is_idempotent_schema_op() -> None:
    src = inspect.getsource(neo4j.ensureFactKeyConstraint)
    assert "IF NOT EXISTS" in src
    assert "REQUIRE f.key IS UNIQUE" in src


def test_legacy_clause_relation_removed_but_clause_label_kept_for_grf001() -> None:
    """批 5d T6：HAS_CLAUSE 关系可删；Clause label 必须留（GRF-001 校验口径）。"""
    from app.services.semantic_release_design_checks import (
        RESULT_PASS,
        _graphCheck,
    )

    assert "HAS_CLAUSE" not in graph_allowlist.BUSINESS_RELATION_TYPES
    assert "Clause" in graph_allowlist.BUSINESS_ENTITY_LABELS

    check = _graphCheck(
        {
            "classes": [],
            "businessObjects": [
                {"code": "ContractClause", "graphLabel": "Clause"},
            ],
        }
    )
    assert check.code == "GRF-001"
    assert check.result == RESULT_PASS, check.detail


def test_legacy_clause_primitives_are_gone() -> None:
    from app.services.graph_relation_service import GraphRelationService

    assert not hasattr(neo4j, "listClauseNodes")
    assert not hasattr(neo4j, "deleteClauseNodesByDocumentId")
    assert not hasattr(GraphRelationService, "deleteClauseNodes")
