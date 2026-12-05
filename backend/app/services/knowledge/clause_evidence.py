"""GRAPH 路的**条款事实证据**（批 4a Task 6 → 批 5a Task 5：事实 + 证据聚合）。

背景
----
批 5a 把业务事实建模为**跨文档共享**的 ``Fact`` 节点，多份文档各挂一条
``EVIDENCED_BY`` 证据边（边属性承载 documentId/versionId/pageNumber/blockIds/
evidenceHash）。本模块把「事实 + 证据列表」转成 ``KnowledgeEvidenceRead``：

- ``kind="CLAUSE"``、``source=LIVE``（图侧事实**不是**发布面读，不挂
  releaseId / releaseVersion —— 不编版本号）；
- ``sourceRef`` 回填图侧定位（object=Fact / recordKey=事实键 /
  documentId+page **取自证据边**）⇒ 引用可反查事实节点并定位到具体文档页码；
- **ACL fail-closed、按证据逐条判定**：一个事实可能有多条证据（不同文档、
  不同密级）。只有**满足访问条件**的证据才能作为引用锚点；全部不可访问 ⇒
  整条事实不产出（绝不回落到「第一条证据」）。
- 同一事实的多条可访问证据 ⇒ 按 ``(documentId, versionId 数值)`` 取最小者
  作锚点（确定性）。**title/snippet 等文档属性也从这条被选中的证据边取**
  ⇒ 引用内容与锚点同源，不跨密级泄漏首个发布文档的内容。

  **回落规则（安全关键）**：只有整条边**没有任何文档内容属性**
  （title/clauseType/amount/date/counterparty 全缺，即批 5a 之前写入的真
  legacy 边）时才回落事实节点；只要边带有任一内容属性（T3 起会写 title/
  clauseType），逐字段缺失即视为「该文档没有此信息」⇒ 取 None，**绝不**用
  可能来自其他密级文档的事实属性补位。snippet「证据 N 份」按**去重后的
  可访问文档数**计。

``buildClauseEvidence`` 是**纯函数**（事实与 catalog 行都由调用方传入）⇒
可直接单测，不依赖 DB / Neo4j。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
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

#: 事实类型：只有条款事实才产出 CLAUSE 证据（其他事实类型不进此路）。
FACT_TYPE_CLAUSE = "clause"

#: sourceRef.object 固定值（**事实**节点的真实 label）。
SOURCE_OBJECT_FACT = "Fact"
#: 兼容旧常量名（调用方/测试可继续引用；值已改为真实 label）。
SOURCE_OBJECT_CLAUSE = SOURCE_OBJECT_FACT

#: 证据边上承载的**文档维度内容属性**。整条边这些属性全缺 ⇒ 视为 T3 之前
#: 写入的真 legacy 边，读取时才允许回落事实节点；只要有一个存在，逐字段
#: 缺失就返回 None（防跨密级回落泄漏）。
_DOCUMENT_CONTENT_FIELDS = (
    "title",
    "clauseType",
    "amount",
    "date",
    "counterparty",
)


@dataclass(frozen=True, slots=True)
class _ClauseCandidate:
    """一条待产出证据：事实 + 选中的（可访问）证据边。"""

    fact: Mapping[str, Any]
    key: str
    evidence: Mapping[str, Any]
    documentId: str
    level: str
    matchedTexts: tuple[str, ...]
    accessibleDocumentCount: int


def _accessByDocument(
    catalogRows: Sequence[Sequence[Any]],
) -> dict[str, str]:
    """catalog 行 -> {documentId: 密级}（ACL + AI 上下文双闸，fail-closed）。

    以下任一情况不入表（= 该文档的证据不可见）：

    - catalog 行缺失；
    - 密级为空 / 未知（不在 ``L1``-``L3``）；
    - ``ai_context_enabled`` **不是显式 True**（NULL / 缺失与关闭同义）——
      与既有文档检索路径（``document_search``）丢弃运营关闭 AI 上下文的文档
      同一口径。

    Args:
        catalogRows: ``(document_id, security_level, ai_context_enabled)`` 行。

    Returns:
        documentId -> 密级（仅通过双闸的文档）。
    """
    access: dict[str, str] = {}
    for row in catalogRows:
        documentId = row[0] if len(row) > 0 else None
        level = row[1] if len(row) > 1 else None
        aiEnabled = row[2] if len(row) > 2 else None
        if documentId is None or level not in KNOWLEDGE_SECURITY_LEVELS:
            continue
        if aiEnabled is not True:
            continue
        access[str(documentId)] = level
    return access


def _versionOrder(value: Any) -> int:
    """版本号排序键（数值比较；非数值兜底 0 ⇒ 排序仍确定）。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _accessibleEvidence(
    fact: Mapping[str, Any],
    access: Mapping[str, str],
    maxLevel: str,
) -> list[tuple[Mapping[str, Any], str, str]]:
    """事实的证据中通过 ACL 的那些：``(证据边, documentId, 密级)``（确定性排序）。"""
    evidences = fact.get("evidences")
    if not isinstance(evidences, Sequence) or isinstance(evidences, (str, bytes)):
        return []
    accessible: list[tuple[Mapping[str, Any], str, str]] = []
    for evidence in evidences:
        if not isinstance(evidence, Mapping):
            continue
        documentId = textOrNone(evidence.get("documentId"))
        if not documentId:
            continue
        level = access.get(documentId)
        if level is None:
            continue
        if narrowSecurityLevel(level, maxLevel) != level:
            continue
        accessible.append((evidence, documentId, level))
    accessible.sort(
        key=lambda item: (item[1], _versionOrder(item[0].get("versionId")))
    )
    return accessible


def _isLegacyEvidence(evidence: Mapping[str, Any]) -> bool:
    """整条边没有任何文档内容属性 ⇒ T3 之前写入的真 legacy 边。

    这类边的文档属性只存在于事实节点（首建文档），回落是唯一可用的读法；
    只要边上有任一内容属性（T3 起写 title/clauseType），就说明这是新边，
    逐字段缺失应视为「该文档没有此信息」，不得回落事实节点。
    """
    return all(
        textOrNone(evidence.get(field)) is None
        for field in _DOCUMENT_CONTENT_FIELDS
    )


def _documentField(
    fact: Mapping[str, Any], evidence: Mapping[str, Any], field: str
) -> str | None:
    """文档维度字段：取选中证据边；仅真 legacy 边（全缺内容属性）回落事实。"""
    value = textOrNone(evidence.get(field))
    if value is not None:
        return value
    if _isLegacyEvidence(evidence):
        return textOrNone(fact.get(field))
    return None


def _clauseTerms(fact: Mapping[str, Any]) -> tuple[TermSpec, ...]:
    """可匹配词项：name（必选）+ clauseType / counterparty（非空才加）。"""
    terms: list[TermSpec] = []
    name = textOrNone(fact.get("name"))
    if name:
        terms.append(TermSpec(name, WEIGHT_NAME))
    clauseType = textOrNone(fact.get("clauseType"))
    if clauseType:
        terms.append(TermSpec(clauseType, WEIGHT_ALIAS))
    counterparty = textOrNone(fact.get("counterparty"))
    if counterparty:
        terms.append(TermSpec(counterparty, WEIGHT_ALIAS))
    return tuple(terms)


def _clauseSnippet(
    fact: Mapping[str, Any],
    evidence: Mapping[str, Any],
    matchedTexts: tuple[str, ...],
    accessibleDocumentCount: int,
) -> str | None:
    """短摘要：优先**选中证据边**的文档属性（类型/金额/相对方），否则命中词。

    文档属性随证据边走（与锚点同源）⇒ 跨密级时摘要不会泄漏首个发布文档的
    内容。逐字段缺失 ⇒ 不显示；只有真 legacy 边（全缺内容属性）才回落事实。

    ``accessibleDocumentCount > 1`` 时追加「证据 N 份」——按**去重后的可访问
    文档数**计（同文档多版本不虚增），且不泄露不可访问文档的存在。
    """
    parts: list[str] = []
    clauseType = _documentField(fact, evidence, "clauseType")
    if clauseType:
        parts.append(f"条款类型 {clauseType}")
    amount = _documentField(fact, evidence, "amount")
    if amount:
        parts.append(f"金额 {amount}")
    counterparty = _documentField(fact, evidence, "counterparty")
    if counterparty:
        parts.append(f"相对方 {counterparty}")
    if parts:
        snippet = " / ".join(parts)
    elif matchedTexts:
        snippet = "命中：" + "、".join(matchedTexts)
    else:
        snippet = ""
    if accessibleDocumentCount > 1:
        suffix = f"证据 {accessibleDocumentCount} 份"
        snippet = f"{snippet} / {suffix}" if snippet else suffix
    return clipText(snippet) if snippet else None


def _pageOrNone(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _buildEvidence(candidate: _ClauseCandidate) -> KnowledgeEvidenceRead:
    # 证据边的 title 优先（与锚点同源）；仅真 legacy 边才回落事实节点 name。
    title = textOrNone(candidate.evidence.get("title"))
    if title is None and _isLegacyEvidence(candidate.evidence):
        title = textOrNone(candidate.fact.get("name"))
    title = title or candidate.key
    return KnowledgeEvidenceRead(
        channel=KNOWLEDGE_CHANNEL_GRAPH,
        kind=EVIDENCE_KIND_CLAUSE,
        ref=candidate.key,
        title=title,
        snippet=_clauseSnippet(
            candidate.fact,
            candidate.evidence,
            candidate.matchedTexts,
            candidate.accessibleDocumentCount,
        ),
        release_id=None,
        release_version=None,
        source=KNOWLEDGE_SOURCE_LIVE,
        security=KnowledgeEvidenceSecurity(level=candidate.level),
        source_ref=KnowledgeEvidenceSourceRef(
            object=SOURCE_OBJECT_FACT,
            record_key=candidate.key,
            document_id=candidate.documentId,
            page=_pageOrNone(candidate.evidence.get("pageNumber")),
        ),
    )


def buildClauseEvidence(
    facts: Sequence[Mapping[str, Any]],
    *,
    catalogRows: Sequence[Sequence[Any]],
    question: str,
    maxLevel: str,
    topK: int,
) -> tuple[KnowledgeEvidenceRead, ...]:
    """把「事实 + 证据列表」转成 GRAPH 证据（含逐证据 ACL 与打分排序）。

    Args:
        facts: ``neo4j_client.listFacts`` 的返回行（每行含 ``evidences`` 列表）。
        catalogRows: ``(document_id, security_level, ai_context_enabled)`` 行
            （密级 + AI 上下文双闸依据）。
        question: 用户问题（原文）。
        maxLevel: 本次权限口径的最高密级。
        topK: 本条路剩余证据预算（≤ 0 ⇒ 不产出）。

    Returns:
        证据元组；无命中/所有事实都没有可访问证据 ⇒ 空元组。
    """
    remaining = max(0, int(topK))
    if remaining == 0:
        return ()
    access = _accessByDocument(catalogRows)
    scored: list[tuple[int, str, _ClauseCandidate]] = []
    for fact in facts:
        if not isinstance(fact, Mapping):
            continue
        if textOrNone(fact.get("factType")) != FACT_TYPE_CLAUSE:
            continue
        key = textOrNone(fact.get("key"))
        if not key:
            continue
        accessible = _accessibleEvidence(fact, access, maxLevel)
        if not accessible:
            continue
        matched = matchTerms(question, _clauseTerms(fact))
        if not matched:
            continue
        evidence, documentId, level = accessible[0]
        scored.append(
            (
                sum(item.weight for item in matched),
                key,
                _ClauseCandidate(
                    fact=fact,
                    key=key,
                    evidence=evidence,
                    documentId=documentId,
                    level=level,
                    matchedTexts=tuple(item.text for item in matched),
                    accessibleDocumentCount=len(
                        {item[1] for item in accessible}
                    ),
                ),
            )
        )

    evidenceRows: list[KnowledgeEvidenceRead] = []
    for _score, _key, candidate in sortScored(scored):
        if len(evidenceRows) >= remaining:
            break
        evidenceRows.append(_buildEvidence(candidate))
    return tuple(evidenceRows)


__all__ = [
    "EVIDENCE_KIND_CLAUSE",
    "FACT_TYPE_CLAUSE",
    "SOURCE_OBJECT_CLAUSE",
    "SOURCE_OBJECT_FACT",
    "buildClauseEvidence",
]
