"""图谱事实原语（批 5a T1）：白名单 + Cypher 形状 + 计数语义（不打真实图）。"""
from __future__ import annotations

import inspect

from app.domain import graph_allowlist
from app.infrastructure import neo4j_client as neo4j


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
