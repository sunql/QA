"""引用锚点 ↔ 图谱桥接 + 删文档撤证据（批 4a Task 6 / 批 5a T4·T5）。

真实 PG + 真实测试 Neo4j。钉住五件事：

1. **条款事实进入 GRAPH 路**：``listFacts`` 读得到事实节点及其**证据列表**，
   ``buildClauseEvidence`` 产出 ``kind="CLAUSE"`` / ``source=LIVE`` 的证据，
   ``sourceRef`` 的 documentId/page **取自证据边**（不再是 Clause 节点属性）；
2. **多证据聚合**：同一事实的多条证据（不同文档）⇒ 取**可访问**的那条作为
   引用锚点；一条不可访问（密级/开关）不影响另一条；全部不可访问 ⇒ 整条
   事实不产出（fail-closed，绝不回落到「第一条证据」）；
3. **ACL fail-closed**：文档密级高于本次口径 ⇒ 该证据丢弃；catalog 缺失/
   密级未知同样丢弃（不编、不放行）；
4. **删文档撤证据（批 5a T4）**：删文档先撤回该文档的 ``EVIDENCED_BY``
   证据边、再删 Contract 锚点；证据步骤失败 ⇒ 仍 204，审计带
   ``_graphDeleteFailed``；
5. **Neo4j 不可用**：路由 / 删文档均不失败（warning 后跳过），其余行为不变。

⚠️ ``Fact`` 节点不在 ``BusinessEntity`` 主 label 下 ⇒ 清场必须单独
DETACH DELETE，否则事实跨用例残留（evidenceCount 虚高）。
"""

from __future__ import annotations

import logging
from typing import Any

import pytest
from sqlalchemy import select

from app.domain.knowledge_schemas import (
    KNOWLEDGE_ROUTE_EMPTY,
    KNOWLEDGE_SOURCE_LIVE,
)
from app.domain.models import AuditLog, DocumentCatalog
from app.infrastructure import database as dbModule
from app.infrastructure import neo4j_client as neo4j
from app.services.knowledge.clause_evidence import buildClauseEvidence
from app.services.knowledge.graph_route import runGraphRoute
from app.services.knowledge.permission import KnowledgeScope
from app.services.knowledge.release_context import ResolvedRelease
from app.services.knowledge.route_input import RouteInput
from app.tests._knowledge_manifest import sampleManifest

_DOC_TYPE = "CONTRACT"
_CLAUSE_QUESTION = "付款条款"
_FACT_KEY = "ht-bridge-main#5.2"

#: Fact 不是 BusinessEntity 子节点 ⇒ 清场必须单独 DETACH DELETE。
_CLEAR_FACTS_CQL = "MATCH (f:Fact) DETACH DELETE f"


# ---------------------------------------------------------------------------
# 造数 / 图断言辅助
# ---------------------------------------------------------------------------


async def _seedCatalog(
    factory: Any,
    *,
    documentId: str,
    securityLevel: str = "L1",
    aiContextEnabled: bool = True,
) -> int:
    """直插一条 document_catalog 行（真实 PG），返回 catalog 自增 id。"""
    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=documentId,
            document_name=f"{documentId}.pdf",
            document_type=_DOC_TYPE,
            security_level=securityLevel,
            ai_context_enabled=aiContextEnabled,
        )
        session.add(catalog)
        await session.commit()
        return catalog.id


def _seedFact(
    factKey: str,
    *,
    name: str = "付款条款",
    factType: str = "clause",
    clauseType: str = "payment",
    amount: str = "人民币 100 万元",
    counterparty: str = "测试供应商",
    evidences: list[tuple[str, int, int, list[str]]],
    evidenceAttrs: dict[str, dict[str, Any]] | None = None,
) -> str:
    """造事实节点 + 各文档证据边。

    Args:
        evidences: ``(documentId, versionId, pageNumber, blockIds)`` 列表
            （按给定顺序写入证据边）。
        evidenceAttrs: ``{documentId: 文档维度属性}``，如 ``title/clauseType``。
    """
    neo4j.upsertFactNode(
        factKey,
        name=name,
        factType=factType,
        properties={
            "clauseType": clauseType,
            "amount": amount,
            "counterparty": counterparty,
        },
    )
    for documentId, versionId, pageNumber, blockIds in evidences:
        extra = (evidenceAttrs or {}).get(documentId, {})
        neo4j.linkFactEvidence(
            factKey,
            documentId=documentId,
            documentLabel="Contract",
            documentKey=documentId,
            evidence={
                "documentId": documentId,
                "versionId": versionId,
                "pageNumber": pageNumber,
                "blockIds": blockIds,
                "evidenceHash": "a" * 64,
                **extra,
            },
        )
    return factKey


def _release() -> ResolvedRelease:
    return ResolvedRelease(
        manifest=sampleManifest(),
        release_id=7,
        version="2026.11.16-1",
        manifest_hash="a" * 64,
        degraded=False,
        reason=None,
    )


def _routeInput(
    session: Any,
    *,
    question: str = _CLAUSE_QUESTION,
    maxLevel: str = "L1",
    entityFilter: tuple[str, ...] | None = None,
) -> RouteInput:
    return RouteInput(
        question=question,
        domain_code="PROCUREMENT",
        release=_release(),
        scope=KnowledgeScope(
            domain_codes=("PROCUREMENT",),
            org_codes=("PROCUREMENT_ORG",),
            entity_types=("SUPPLIER",),
            max_security_level=maxLevel,
            is_admin=False,
        ),
        top_k=8,
        session=session,
        entity_filter=entityFilter,
    )


@pytest.fixture(autouse=True)
def _cleanGraph() -> Any:
    """每用例前后清空事实节点与业务子图（只碰 BusinessEntity/Fact，不动本体图）。"""
    _clearFactGraph()
    yield
    _clearFactGraph()


def _clearFactGraph() -> None:
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)
    neo4j.deleteBusinessGraph()


@pytest.fixture
def factory(client: Any) -> Any:
    """真实 PG 会话工厂（client 夹具负责 TRUNCATE + 引擎替换）。"""
    return dbModule.getSessionFactory()


@pytest.fixture(autouse=True)
def _stubMilvus(monkeypatch: pytest.MonkeyPatch) -> None:
    """Milvus 打桩成 no-op：本文件只测图桥接与删除，不测向量。"""
    import app.infrastructure.milvus_client as milvusModule

    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda _docId: None)
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda _docId: [])
    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", lambda *_a, **_k: [])
    monkeypatch.setattr(
        milvusModule, "deleteDocumentChunksV2ByRun", lambda _runId: None
    )


# ---------------------------------------------------------------------------
# 1. 事实证据 + sourceRef（锚点取自证据边）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_listFacts_and_buildClauseEvidence_carry_evidence_source_ref(
    client: Any, factory: Any
) -> None:
    """图里有事实+证据 ⇒ 证据带证据边的 documentId/page（object=Fact / recordKey）。"""
    documentId = "DOC-BRIDGE-MAIN"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L1")
    key = _seedFact(
        _FACT_KEY, evidences=[(documentId, 7, 3, ["b_3_0007"])]
    )

    facts = neo4j.listFacts()
    assert [fact["key"] for fact in facts] == [key]
    assert facts[0]["evidences"][0]["pageNumber"] == 3

    [evidence] = buildClauseEvidence(
        facts,
        catalogRows=[(documentId, "L1", True)],
        question=_CLAUSE_QUESTION,
        maxLevel="L1",
        topK=8,
    )
    assert evidence.kind == "CLAUSE"
    assert evidence.ref == key
    assert evidence.title == "付款条款"
    assert evidence.source == KNOWLEDGE_SOURCE_LIVE
    assert evidence.release_id is None, "图侧事实不是发布面读，不许挂发布版本"
    assert evidence.release_version is None
    assert evidence.security is not None
    assert evidence.security.level == "L1"
    assert "payment" in (evidence.snippet or "")

    sourceRef = evidence.source_ref
    assert sourceRef is not None
    assert sourceRef.object == "Fact"
    assert sourceRef.record_key == key
    assert sourceRef.document_id == documentId
    assert sourceRef.page == 3


@pytest.mark.integration
async def test_clause_evidence_exposes_evidence_list(client: Any) -> None:
    """事实证据：证据里的 documentId/pageNumber 来自证据边（不再是节点属性）。"""
    neo4j.deleteBusinessGraph()
    try:
        neo4j.upsertBusinessEntityNode(
            label="Contract", key="DOC-F1", code="DOC-F1", name="f1.pdf",
            source="document_catalog",
        )
        neo4j.upsertFactNode(
            "legacy-fixed-key#2.3", name="逾期违约金", factType="clause",
            properties={"clauseType": "penalty", "counterparty": "苏州精密"},
        )
        neo4j.linkFactEvidence(
            "legacy-fixed-key#2.3", documentId="DOC-F1", documentLabel="Contract",
            documentKey="DOC-F1",
            evidence={"documentId": "DOC-F1", "versionId": 7, "pageNumber": 3,
                      "blockIds": ["b_1_0002"], "evidenceHash": "a" * 64},
        )
        facts = neo4j.listFacts()
        rows = buildClauseEvidence(
            facts,
            catalogRows=[("DOC-F1", "L1", True)],
            question="逾期违约金", maxLevel="L1", topK=5,
        )
        assert rows and rows[0].source_ref is not None
        assert rows[0].source_ref.record_key == "legacy-fixed-key#2.3"
        assert rows[0].source_ref.document_id == "DOC-F1"
        assert rows[0].source_ref.page == 3
    finally:
        neo4j.deleteBusinessGraph()


@pytest.mark.integration
async def test_clause_evidence_picks_accessible_evidence_even_when_restricted_sorts_first(
    client: Any, factory: Any
) -> None:
    """变异敏感：受限文档字典序在前且先插入 ⇒ 仍必须越过它取可访问证据。

    如果实现退化为「取排序后的第一条、不按证据 ACL 过滤」，这里会选中
    ``DOC-ASECRET`` 并把它写进引用/响应（红）。
    """
    # 受限 DOC-ASECRET 字典序在前，且**先插入**；可访问 DOC-ZOPEN 在后。
    await _seedCatalog(factory, documentId="DOC-ASECRET", securityLevel="L3")
    await _seedCatalog(factory, documentId="DOC-ZOPEN", securityLevel="L1")
    key = _seedFact(
        _FACT_KEY,
        evidences=[
            ("DOC-ASECRET", 8, 9, ["b_9_0001"]),
            ("DOC-ZOPEN", 7, 3, ["b_3_0007"]),
        ],
    )

    facts = neo4j.listFacts()
    rows = buildClauseEvidence(
        facts,
        catalogRows=[
            ("DOC-ASECRET", "L3", True),
            ("DOC-ZOPEN", "L1", True),
        ],
        question=_CLAUSE_QUESTION,
        maxLevel="L1",
        topK=8,
    )

    assert len(rows) == 1
    assert rows[0].ref == key
    assert rows[0].source_ref is not None
    assert rows[0].source_ref.document_id == "DOC-ZOPEN"
    assert rows[0].source_ref.page == 3, "page 必须取自可访问证据，不能是受限证据的 9"
    assert "DOC-ASECRET" not in rows[0].model_dump_json(), (
        "受限文档的任何标识都不得出现在响应里"
    )


@pytest.mark.integration
async def test_clause_evidence_dropped_when_no_evidence_is_accessible(
    client: Any, factory: Any
) -> None:
    """事实全部证据都不可访问 ⇒ 整条事实不产出（绝不回落到第一条证据）。"""
    await _seedCatalog(factory, documentId="DOC-BRIDGE-SECRET", securityLevel="L3")
    _seedFact(
        _FACT_KEY, evidences=[("DOC-BRIDGE-SECRET", 7, 9, ["b_9_0001"])]
    )

    facts = neo4j.listFacts()
    rows = buildClauseEvidence(
        facts,
        catalogRows=[("DOC-BRIDGE-SECRET", "L3", True)],
        question=_CLAUSE_QUESTION,
        maxLevel="L1",
        topK=8,
    )

    assert rows == ()


@pytest.mark.integration
async def test_clause_evidence_dropped_when_all_evidence_documents_lack_catalog_rows(
    client: Any, factory: Any
) -> None:
    """证据文档均无 catalog 行 ⇒ fail-closed（密级无从判定）。"""
    _seedFact(
        _FACT_KEY, evidences=[("DOC-BRIDGE-NO-CATALOG", 7, 1, ["b_1_0001"])]
    )

    facts = neo4j.listFacts()
    rows = buildClauseEvidence(
        facts,
        catalogRows=[],
        question=_CLAUSE_QUESTION,
        maxLevel="L1",
        topK=8,
    )

    assert rows == ()


@pytest.mark.integration
async def test_clause_evidence_counts_only_accessible_evidences(
    client: Any, factory: Any
) -> None:
    """snippet 的「证据 N 份」只计**可访问**证据（不泄露隐藏文档存在）。"""
    await _seedCatalog(factory, documentId="DOC-BRIDGE-A", securityLevel="L1")
    await _seedCatalog(factory, documentId="DOC-BRIDGE-B", securityLevel="L1")
    await _seedCatalog(factory, documentId="DOC-BRIDGE-HIDDEN", securityLevel="L3")
    _seedFact(
        _FACT_KEY,
        evidences=[
            ("DOC-BRIDGE-A", 7, 2, ["b_2_0001"]),
            ("DOC-BRIDGE-B", 7, 4, ["b_4_0001"]),
            ("DOC-BRIDGE-HIDDEN", 7, 8, ["b_8_0001"]),
        ],
    )

    facts = neo4j.listFacts()
    [row] = buildClauseEvidence(
        facts,
        catalogRows=[
            ("DOC-BRIDGE-A", "L1", True),
            ("DOC-BRIDGE-B", "L1", True),
            ("DOC-BRIDGE-HIDDEN", "L3", True),
        ],
        question=_CLAUSE_QUESTION,
        maxLevel="L1",
        topK=8,
    )

    assert "证据 2 份" in (row.snippet or ""), "只计可访问证据，不能泄露隐藏证据"
    assert row.source_ref is not None
    assert row.source_ref.document_id == "DOC-BRIDGE-A", "同分取 documentId 最小者（确定）"


@pytest.mark.integration
async def test_clause_evidence_count_dedupes_documents_across_versions(
    client: Any, factory: Any
) -> None:
    """同文档多版本 ⇒ 「证据 N 份」按**去重文档数**计（不虚增）。"""
    await _seedCatalog(factory, documentId="DOC-BRIDGE-M", securityLevel="L1")
    await _seedCatalog(factory, documentId="DOC-BRIDGE-N", securityLevel="L1")
    _seedFact(
        _FACT_KEY,
        evidences=[
            ("DOC-BRIDGE-M", 7, 2, ["b_2_0001"]),
            ("DOC-BRIDGE-M", 8, 4, ["b_4_0001"]),
            ("DOC-BRIDGE-N", 7, 3, ["b_3_0001"]),
        ],
    )

    facts = neo4j.listFacts()
    [row] = buildClauseEvidence(
        facts,
        catalogRows=[
            ("DOC-BRIDGE-M", "L1", True),
            ("DOC-BRIDGE-N", "L1", True),
        ],
        question=_CLAUSE_QUESTION,
        maxLevel="L1",
        topK=8,
    )

    assert "证据 2 份" in (row.snippet or ""), "3 条边但只有 2 份文档 ⇒ 2 份"


@pytest.mark.integration
async def test_clause_evidence_skips_non_clause_facts(
    client: Any, factory: Any
) -> None:
    """非 clause 事实（如合同级）不产出 CLAUSE 证据。"""
    documentId = "DOC-BRIDGE-NON-CLAUSE"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L1")
    _seedFact(
        _FACT_KEY,
        factType="contract",
        evidences=[(documentId, 7, 1, ["b_1_0001"])],
    )

    facts = neo4j.listFacts()
    rows = buildClauseEvidence(
        facts,
        catalogRows=[(documentId, "L1", True)],
        question=_CLAUSE_QUESTION,
        maxLevel="L1",
        topK=8,
    )

    assert rows == ()


@pytest.mark.integration
async def test_clause_evidence_truncates_at_top_k(
    client: Any, factory: Any
) -> None:
    """> topK 个命中事实 ⇒ 只返回 topK 条。"""
    documentId = "DOC-BRIDGE-TOPK"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L1")
    for factKey in ("ht-a#1", "ht-b#1", "ht-c#1"):
        _seedFact(
            factKey,
            name="付款条款",
            evidences=[(documentId, 7, 1, ["b_1_0001"])],
        )

    facts = neo4j.listFacts()
    rows = buildClauseEvidence(
        facts,
        catalogRows=[(documentId, "L1", True)],
        question=_CLAUSE_QUESTION,
        maxLevel="L1",
        topK=2,
    )

    assert len(rows) == 2


@pytest.mark.integration
async def test_clause_evidence_title_and_snippet_come_from_selected_evidence(
    client: Any, factory: Any
) -> None:
    """跨密级：L3 先建事实，L1 证据的引用标题/摘要必须取 L1 证据边，不泄漏 L3。"""
    await _seedCatalog(factory, documentId="DOC-EL3", securityLevel="L3")
    await _seedCatalog(factory, documentId="DOC-EL1", securityLevel="L1")
    # 问题命中事实节点名（= L3 首个发布文档的标题）；L1 证据标题不同。
    question = "付款条款（L3 原件）"
    _seedFact(
        _FACT_KEY,
        name="付款条款（L3 原件）",
        evidences=[
            ("DOC-EL3", 7, 9, ["b_9_0001"]),
            ("DOC-EL1", 7, 3, ["b_3_0007"]),
        ],
        evidenceAttrs={
            "DOC-EL3": {
                "title": "付款条款（L3 原件）",
                "clauseType": "penalty",
                "amount": "L3 金额",
                "counterparty": "L3 对方",
            },
            "DOC-EL1": {
                "title": "付款条款（L1 副本）",
                "clauseType": "payment",
                "amount": "L1 金额",
                "counterparty": "L1 对方",
            },
        },
    )

    facts = neo4j.listFacts()
    [row] = buildClauseEvidence(
        facts,
        catalogRows=[("DOC-EL3", "L3", True), ("DOC-EL1", "L1", True)],
        question=question,
        maxLevel="L1",
        topK=8,
    )

    assert row.title == "付款条款（L1 副本）", "标题必须与锚点同源（L1 证据边）"
    assert "L1 金额" in (row.snippet or "")
    assert "L3 金额" not in (row.snippet or "")
    serialized = row.model_dump_json()
    assert "L3 原件" not in serialized, "不得泄漏首个发布（L3）文档的标题"
    assert "L3 金额" not in serialized
    assert row.source_ref is not None
    assert row.source_ref.document_id == "DOC-EL1"


@pytest.mark.integration
async def test_field_missing_on_new_evidence_never_falls_back_to_hidden_fact(
    client: Any, factory: Any
) -> None:
    """C1：L3 首建事实带金额/对方，L1 证据边**缺 amount** ⇒ 引用不得回落事实。

    T3 写边时抽取字段为 None 会丢属性 ⇒ 边缺字段。若逐字段回落事实节点，
    L1 引用摘要里会出现 L3 首建文档的金额/对方（跨密级泄漏）。
    """
    await _seedCatalog(factory, documentId="DOC-C1-L3", securityLevel="L3")
    await _seedCatalog(factory, documentId="DOC-C1-L1", securityLevel="L1")
    _seedFact(
        _FACT_KEY,
        name="付款条款",
        amount="L3 金额",
        counterparty="L3 对方",
        evidences=[
            ("DOC-C1-L3", 7, 9, ["b_9_0001"]),
            ("DOC-C1-L1", 7, 3, ["b_3_0007"]),
        ],
        # L1 新边：有 title/clauseType（证明不是 legacy 边），但缺 amount/对方。
        evidenceAttrs={
            "DOC-C1-L1": {"title": "付款条款（L1 副本）", "clauseType": "payment"}
        },
    )

    facts = neo4j.listFacts()
    [row] = buildClauseEvidence(
        facts,
        catalogRows=[("DOC-C1-L3", "L3", True), ("DOC-C1-L1", "L1", True)],
        question=_CLAUSE_QUESTION,
        maxLevel="L1",
        topK=8,
    )

    snippet = row.snippet or ""
    assert "payment" in snippet, "边上的 clauseType 仍应展示"
    assert "L3 金额" not in snippet, "边缺 amount ⇒ 显示为无，不回落隐藏文档"
    assert "L3 对方" not in snippet, "边缺 counterparty ⇒ 同样不得回落"
    serialized = row.model_dump_json()
    assert "L3 金额" not in serialized
    assert "L3 对方" not in serialized
    assert row.title == "付款条款（L1 副本）"


@pytest.mark.integration
async def test_legacy_evidence_without_any_document_attributes_falls_back_to_fact(
    client: Any, factory: Any
) -> None:
    """真 legacy 边（整条边无任何文档内容属性）仍回落事实节点（兼容旧数据）。"""
    documentId = "DOC-C1-LEGACY"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L1")
    _seedFact(
        _FACT_KEY,
        name="付款条款",
        clauseType="payment",
        amount="历史金额",
        counterparty="历史对方",
        evidences=[(documentId, 7, 2, ["b_2_0001"])],
        # 不传 evidenceAttrs ⇒ 边无任何文档内容属性 = legacy 边。
    )

    facts = neo4j.listFacts()
    [row] = buildClauseEvidence(
        facts,
        catalogRows=[(documentId, "L1", True)],
        question=_CLAUSE_QUESTION,
        maxLevel="L1",
        topK=8,
    )

    assert row.title == "付款条款", "legacy 边无 title ⇒ 回落事实 name"
    assert "历史金额" in (row.snippet or "")
    assert "历史对方" in (row.snippet or "")


@pytest.mark.integration
async def test_graph_route_emits_clause_evidence_end_to_end(
    client: Any, factory: Any
) -> None:
    """``runGraphRoute``（真 session）⇒ GRAPH 路真的带回事实证据。"""
    documentId = "DOC-BRIDGE-ROUTE"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L1")
    key = _seedFact(_FACT_KEY, evidences=[(documentId, 7, 3, ["b_3_0007"])])

    async with factory() as session:
        outcome = await runGraphRoute(_routeInput(session))

    clauseEvidence = [item for item in outcome.evidence if item.kind == "CLAUSE"]
    assert [item.ref for item in clauseEvidence] == [key]
    assert clauseEvidence[0].source_ref is not None
    assert clauseEvidence[0].source_ref.record_key == key
    assert clauseEvidence[0].source_ref.document_id == documentId


@pytest.mark.integration
async def test_graph_route_without_session_never_reads_graph(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """纯函数路径（session=None）**确实不调用** Neo4j 读函数（输出空不足以证明）。"""
    documentId = "DOC-BRIDGE-NOSESSION"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L1")
    _seedFact(_FACT_KEY, evidences=[(documentId, 7, 3, ["b_3_0007"])])

    calls: list[int] = []

    def spyListFacts(limit: int = 500) -> list[dict[str, Any]]:
        calls.append(limit)
        return []

    monkeypatch.setattr(neo4j, "listFacts", spyListFacts)

    outcome = await runGraphRoute(_routeInput(None))

    assert calls == [], "session=None 的纯函数路径不得触发任何图读取"
    assert outcome.evidence == ()
    assert outcome.status == KNOWLEDGE_ROUTE_EMPTY


# ---------------------------------------------------------------------------
# 2. ACL（fail-closed，按证据的 documentId 逐条判定）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_clause_evidence_drops_document_above_scope(
    client: Any, factory: Any
) -> None:
    """L3 文档的证据在 maxSecurityLevel=L1 下不返回。"""
    documentId = "DOC-BRIDGE-SECRET"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L3")
    _seedFact(_FACT_KEY, evidences=[(documentId, 7, 9, ["b_9_0001"])])

    async with factory() as session:
        outcome = await runGraphRoute(_routeInput(session, maxLevel="L1"))

    assert [item for item in outcome.evidence if item.kind == "CLAUSE"] == []


@pytest.mark.integration
async def test_clause_evidence_kept_for_document_within_scope(
    client: Any, factory: Any
) -> None:
    """同一 L3 文档在 maxSecurityLevel=L3 下返回（对照：不是永远丢掉）。"""
    documentId = "DOC-BRIDGE-SECRET-OK"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L3")
    key = _seedFact(_FACT_KEY, evidences=[(documentId, 7, 9, ["b_9_0001"])])

    async with factory() as session:
        outcome = await runGraphRoute(_routeInput(session, maxLevel="L3"))

    assert [item.ref for item in outcome.evidence if item.kind == "CLAUSE"] == [key]


@pytest.mark.integration
async def test_clause_evidence_drops_when_catalog_row_missing(
    client: Any, factory: Any
) -> None:
    """图里有事实+证据但 catalog 无行（密级无从判定）⇒ fail-closed 丢弃。"""
    _seedFact(
        _FACT_KEY, evidences=[("DOC-BRIDGE-NO-CATALOG", 7, 1, ["b_1_0001"])]
    )

    async with factory() as session:
        outcome = await runGraphRoute(_routeInput(session))

    assert [item for item in outcome.evidence if item.kind == "CLAUSE"] == []


@pytest.mark.integration
async def test_clause_evidence_drops_when_ai_context_disabled(
    client: Any, factory: Any
) -> None:
    """运营关掉 AI 上下文的文档（即使 L1）⇒ GRAPH 路也不得漏出条款。"""
    documentId = "DOC-BRIDGE-AI-OFF"
    await _seedCatalog(
        factory, documentId=documentId, securityLevel="L1", aiContextEnabled=False
    )
    _seedFact(_FACT_KEY, evidences=[(documentId, 7, 3, ["b_3_0007"])])

    async with factory() as session:
        outcome = await runGraphRoute(_routeInput(session, maxLevel="L1"))

    assert [item for item in outcome.evidence if item.kind == "CLAUSE"] == []


@pytest.mark.integration
async def test_clause_evidence_kept_when_ai_context_enabled(
    client: Any, factory: Any
) -> None:
    """对照：ai_context_enabled=True 的 L1 文档正常返回。"""
    documentId = "DOC-BRIDGE-AI-ON"
    await _seedCatalog(
        factory, documentId=documentId, securityLevel="L1", aiContextEnabled=True
    )
    key = _seedFact(_FACT_KEY, evidences=[(documentId, 7, 3, ["b_3_0007"])])

    async with factory() as session:
        outcome = await runGraphRoute(_routeInput(session, maxLevel="L1"))

    assert [item.ref for item in outcome.evidence if item.kind == "CLAUSE"] == [key]


@pytest.mark.integration
async def test_clause_evidence_drops_when_level_null_or_unknown(
    client: Any, factory: Any
) -> None:
    """catalog 密级 NULL / 未知值 ⇒ fail-closed 丢弃（构造证据之前）。"""
    documentId = "DOC-BRIDGE-BAD-LEVEL"
    _seedFact(_FACT_KEY, evidences=[(documentId, 7, 3, ["b_3_0007"])])
    facts = neo4j.listFacts()
    assert facts

    assert (
        buildClauseEvidence(
            facts,
            catalogRows=[(documentId, None, True)],
            question=_CLAUSE_QUESTION,
            maxLevel="L3",
            topK=8,
        )
        == ()
    )
    assert (
        buildClauseEvidence(
            facts,
            catalogRows=[(documentId, "L9", True)],
            question=_CLAUSE_QUESTION,
            maxLevel="L3",
            topK=8,
        )
        == ()
    )


# ---------------------------------------------------------------------------
# 3. 删文档撤证据（批 5a T4；文档私有 Clause 清理已移除）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_evidence_withdraw_failure_is_audited_but_does_not_block_delete(
    client: Any,
    factory: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """证据撤回步骤抛错 ⇒ 仍 204，审计带 `_graphDeleteFailed`。

    删文档顺序是「先撤 EVIDENCED_BY 证据边、再删 Contract 锚点」——先撤证据
    才能让事实 ``evidenceCount`` 回减。本用例证明**第一步**失败被兜住并留痕，
    且不会假装成功继续去删锚点。

    （原「删文档清 Clause 节点」用例随批 5a T4 移除：文档私有 Clause 不再
    产生；新语义下的证据撤回正向用例见
    ``test_delete_document_relations.py::test_delete_document_withdraws_only_its_fact_evidence``。）
    """
    documentId = "DOC-BRIDGE-EVIDENCE-WITHDRAW-FAIL"
    catalogId = await _seedCatalog(factory, documentId=documentId)
    neo4j.upsertBusinessEntityNode(
        label="Contract",
        key=documentId,
        code=documentId,
        name=documentId,
        source="document_catalog",
    )

    def failWithdraw(_documentId: str) -> int:
        raise RuntimeError("evidence withdraw failed")

    monkeypatch.setattr(neo4j, "deleteEvidenceByDocument", failWithdraw)

    response = await client.delete(f"/api/v1/documents/{catalogId}")
    assert response.status_code == 204, response.text

    # 第一步就失败 ⇒ Contract 锚点仍在（没有继续往下删，失败不是假装成功）
    assert neo4j.getBusinessEntityNode("Contract", documentId) is not None

    async with factory() as session:
        rows = (
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.entity_type == "document_catalog",
                        AuditLog.entity_id == catalogId,
                        AuditLog.action == "DELETE",
                    )
                )
            )
            .scalars()
            .all()
        )
    assert rows, "删除必须写审计"
    assert rows[-1].before_json is not None
    assert rows[-1].before_json.get("_graphDeleteFailed") is True, (
        "证据撤回失败必须落审计标记（可观测）"
    )


# ---------------------------------------------------------------------------
# 4. Neo4j 不可用 ⇒ 不失败
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_graph_route_survives_neo4j_unavailable(
    client: Any,
    factory: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Neo4j 抛错 ⇒ 条款证据跳过 + warning，路由仍正常返回。"""
    await _seedCatalog(factory, documentId="DOC-BRIDGE-DOWN")

    def brokenDriver() -> Any:
        raise RuntimeError("neo4j down")

    async with factory() as session:
        with pytest.MonkeyPatch.context() as scopedPatch:
            scopedPatch.setattr(neo4j, "getDriver", brokenDriver)
            with caplog.at_level(
                logging.WARNING, logger="app.services.knowledge.graph_route"
            ):
                outcome = await runGraphRoute(
                    _routeInput(session, question="今天天气怎么样")
                )

    assert outcome.status == KNOWLEDGE_ROUTE_EMPTY
    assert [item for item in outcome.evidence if item.kind == "CLAUSE"] == []
    assert any(
        "条款" in record.getMessage() for record in caplog.records
    ), "图侧失败必须记 warning（可观测），而不是静默吞掉"


@pytest.mark.integration
async def test_delete_document_survives_neo4j_unavailable(
    client: Any,
    factory: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """删文档时 Neo4j 抛错 ⇒ 仍 204 + warning（主流程不被图库拖垮）。"""
    documentId = "DOC-BRIDGE-DEL-DOWN"
    catalogId = await _seedCatalog(factory, documentId=documentId)

    def brokenDriver() -> Any:
        raise RuntimeError("neo4j down")

    with pytest.MonkeyPatch.context() as scopedPatch:
        scopedPatch.setattr(neo4j, "getDriver", brokenDriver)
        with caplog.at_level(logging.WARNING, logger="app.services.document_service"):
            response = await client.delete(f"/api/v1/documents/{catalogId}")

    assert response.status_code == 204, response.text
    assert any(
        "Neo4j" in record.getMessage() for record in caplog.records
    ), "图侧失败必须记 warning（可观测）"

    async with factory() as session:
        assert await session.get(DocumentCatalog, catalogId) is None


# ---------------------------------------------------------------------------
# C-1：entity_filter 收窄 ⇒ 条款证据 fail-closed
# ---------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.parametrize("entityFilter", [(), ("SUPPLIER",)])
async def test_entity_filter_skips_clause_evidence_and_graph_read(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch, entityFilter: tuple[str, ...]
) -> None:
    """I-C1：entity_filter 非 None（含空元组）⇒ 不读图、不返回条款证据。

    事实节点没有实体键，无法按 filter 收窄 ⇒ 必须 fail-closed 跳过，
    不得「忽略收窄、返回任意匹配文档的条款」（空交集 fail-open）。
    """
    documentId = "DOC-BRIDGE-FILTERED"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L1")
    _seedFact(_FACT_KEY, evidences=[(documentId, 7, 3, ["b_3_0007"])])

    calls: list[int] = []

    def spyListFacts(limit: int = 500) -> list[dict[str, Any]]:
        calls.append(limit)
        return []

    monkeypatch.setattr(neo4j, "listFacts", spyListFacts)

    async with factory() as session:
        outcome = await runGraphRoute(_routeInput(session, entityFilter=entityFilter))

    assert [item for item in outcome.evidence if item.kind == "CLAUSE"] == []
    assert calls == [], "entity_filter 非 None 时不得触发图读取"
