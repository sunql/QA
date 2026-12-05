"""GRAPH 路的**条款事实证据**（批 4a Task 6：引用锚点 ↔ 图谱桥接）。

背景
----
Task 5 把人工确认的条款发布成 ``Clause`` 节点（锚点属性
``documentId/versionId/pageNumber/blockIds/...``）。但它此前只存在图里，
GRAPH 召回路只读**发布快照**的本体条目 ⇒ 条款事实进不了检索结果。

本模块把 Clause 节点转成 ``KnowledgeEvidenceRead``：

- ``kind="CLAUSE"``、``source=LIVE``（图侧事实**不是**发布面读，不挂
  releaseId / releaseVersion —— 不编版本号）；
- ``sourceRef`` 回填图侧定位（object=Clause / recordKey / documentId / page）
  ⇒ 引用可反查图节点，图上属性直达页码/块锚点；
- **ACL fail-closed**：catalog 行缺失 / 密级未知 / 高于本次口径 ⇒ 丢弃该条
  （宁可不给，也不放行）。

``buildClauseEvidence`` 是**纯函数**（节点与 catalog 行都由调用方传入）⇒
可直接单测，不依赖 DB / Neo4j。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.domain.knowledge_schemas import (
    KNOWLEDGE_CHANNEL_GRAPH,
    KNOWLEDGE_SECURITY_LEVELS,
    KNOWLEDGE_SOURCE_LIVE,
    KnowledgeEvidenceRead,
    KnowledgeEvidenceSecurity,
    KnowledgeEvidenceSourceRef,
)
from app.services.knowledge.matching import (
    WEIGHT_ALIAS,
    WEIGHT_NAME,
    TermSpec,
    clipText,
    matchTerms,
    sortScored,
    textOrNone,
)
from app.services.knowledge.permission import narrowSecurityLevel

#: 证据种类（GRAPH 路条款事实）。
EVIDENCE_KIND_CLAUSE = "CLAUSE"

#: sourceRef.object 固定值（图节点 label）。
SOURCE_OBJECT_CLAUSE = "Clause"


def _levelByDocument(
    catalogRows: Sequence[Sequence[Any]],
) -> dict[str, str]:
    """catalog 行 -> {documentId: 密级}（未知/空密级一律不入表 = fail-closed）。"""
    return {
        str(row[0]): row[1]
        for row in catalogRows
        if row[0] is not None and row[1] in KNOWLEDGE_SECURITY_LEVELS
    }


def _clauseTerms(node: Mapping[str, Any]) -> tuple[TermSpec, ...]:
    """可匹配词项：name（必选）+ clauseType / counterparty（非空才加）。"""
    terms: list[TermSpec] = []
    name = textOrNone(node.get("name"))
    if name:
        terms.append(TermSpec(name, WEIGHT_NAME))
    clauseType = textOrNone(node.get("clauseType"))
    if clauseType:
        terms.append(TermSpec(clauseType, WEIGHT_ALIAS))
    counterparty = textOrNone(node.get("counterparty"))
    if counterparty:
        terms.append(TermSpec(counterparty, WEIGHT_ALIAS))
    return tuple(terms)


def _clauseSnippet(
    node: Mapping[str, Any], matchedTexts: tuple[str, ...]
) -> str | None:
    """短摘要：优先锚点属性（类型/金额/相对方），否则回落到命中词。"""
    parts: list[str] = []
    clauseType = textOrNone(node.get("clauseType"))
    if clauseType:
        parts.append(f"条款类型 {clauseType}")
    amount = textOrNone(node.get("amount"))
    if amount:
        parts.append(f"金额 {amount}")
    counterparty = textOrNone(node.get("counterparty"))
    if counterparty:
        parts.append(f"相对方 {counterparty}")
    if parts:
        return clipText(" / ".join(parts))
    if matchedTexts:
        return clipText("命中：" + "、".join(matchedTexts))
    return None


def _pageOrNone(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _buildEvidence(
    node: Mapping[str, Any],
    *,
    key: str,
    documentId: str,
    level: str,
    matchedTexts: tuple[str, ...],
) -> KnowledgeEvidenceRead:
    return KnowledgeEvidenceRead(
        channel=KNOWLEDGE_CHANNEL_GRAPH,
        kind=EVIDENCE_KIND_CLAUSE,
        ref=key,
        title=textOrNone(node.get("name")) or key,
        snippet=_clauseSnippet(node, matchedTexts),
        release_id=None,
        release_version=None,
        source=KNOWLEDGE_SOURCE_LIVE,
        security=KnowledgeEvidenceSecurity(level=level),
        source_ref=KnowledgeEvidenceSourceRef(
            object=SOURCE_OBJECT_CLAUSE,
            record_key=key,
            document_id=documentId,
            page=_pageOrNone(node.get("pageNumber")),
        ),
    )


def buildClauseEvidence(
    nodes: Sequence[Mapping[str, Any]],
    catalogRows: Sequence[Sequence[Any]],
    question: str,
    maxLevel: str,
    topK: int,
) -> tuple[KnowledgeEvidenceRead, ...]:
    """把 Clause 节点转成 GRAPH 证据（含 ACL 过滤与打分排序）。

    Args:
        nodes: ``neo4j_client.listClauseNodes`` 的返回行。
        catalogRows: ``(document_id, security_level)`` 行（ACL 依据）。
        question: 用户问题（原文）。
        maxLevel: 本次权限口径的最高密级。
        topK: 本条路剩余证据预算（≤ 0 ⇒ 不产出）。

    Returns:
        证据元组；无命中/全部被 ACL 丢弃 ⇒ 空元组。
    """
    remaining = max(0, int(topK))
    if remaining == 0:
        return ()
    levels = _levelByDocument(catalogRows)
    scored: list[tuple[int, str, tuple[Mapping[str, Any], str, tuple[str, ...]]]] = []
    for node in nodes:
        if not isinstance(node, Mapping):
            continue
        key = textOrNone(node.get("key"))
        documentId = textOrNone(node.get("documentId"))
        if not key or not documentId:
            continue
        level = levels.get(documentId)
        if level is None:
            continue
        if narrowSecurityLevel(level, maxLevel) != level:
            continue
        matched = matchTerms(question, _clauseTerms(node))
        if not matched:
            continue
        score = sum(item.weight for item in matched)
        matchedTexts = tuple(item.text for item in matched)
        scored.append((score, key, (node, level, matchedTexts)))

    evidence: list[KnowledgeEvidenceRead] = []
    for _score, key, (node, level, matchedTexts) in sortScored(scored):
        if len(evidence) >= remaining:
            break
        evidence.append(
            _buildEvidence(
                node,
                key=key,
                documentId=str(node.get("documentId")),
                level=level,
                matchedTexts=matchedTexts,
            )
        )
    return tuple(evidence)


__all__ = [
    "EVIDENCE_KIND_CLAUSE",
    "SOURCE_OBJECT_CLAUSE",
    "buildClauseEvidence",
]
