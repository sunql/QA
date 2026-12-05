"""引用锚点 ↔ 图谱桥接 + 删文档清 Clause（批 4a Task 6）。

真实 PG + 真实测试 Neo4j。钉住四件事：

1. **条款事实进入 GRAPH 路**：``listClauseNodes`` 读得到 Clause 节点，
   ``buildClauseEvidence`` 产出 ``kind="CLAUSE"`` / ``source=LIVE`` 的证据，
   ``sourceRef`` 带图侧键（object/recordKey/documentId/page）；
2. **ACL fail-closed**：文档密级高于本次口径 ⇒ 该文档条款证据丢弃；
   catalog 缺失/密级未知同样丢弃（不编、不放行）；
3. **删文档清 Clause**：该文档 Clause 节点 + HAS_CLAUSE 边零残留，
   另一文档的节点/边不受影响；
4. **Neo4j 不可用**：路由 / 删文档均不失败（warning 后跳过），其余行为不变。

⚠️ 键位：Clause 节点的 ``documentId`` 是**业务编号**（与 catalog.document_id
同源），不是 catalog 自增 id。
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
_KEY_MAIN = "DOC-BRIDGE-MAIN:5.2"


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


def _seedClauseNode(
    documentId: str,
    *,
    key: str | None = None,
    name: str = "付款条款",
    clauseType: str = "payment",
    amount: str = "人民币 100 万元",
    counterparty: str = "测试供应商",
    pageNumber: int = 3,
) -> str:
    """走既有写路径造 Clause 节点（锚点属性与 Task 5 发布口径一致）。"""
    clauseKey = key or f"{documentId}:5.2"
    neo4j.upsertBusinessEntityNode(
        label="Clause",
        key=clauseKey,
        code=clauseKey,
        name=name,
        source="contract_clause_candidate",
        properties={
            "documentId": documentId,
            "versionId": 7,
            "pageNumber": pageNumber,
            "blockIds": ["b_3_0007"],
            "clauseType": clauseType,
            "amount": amount,
            "date": "2026-01-01",
            "counterparty": counterparty,
        },
    )
    return clauseKey


def _seedContractClauseEdge(documentId: str, clauseKey: str) -> None:
    """Contract 节点 + Contract-[HAS_CLAUSE]->Clause 边。"""
    neo4j.upsertBusinessEntityNode(
        label="Contract",
        key=documentId,
        code=documentId,
        name=documentId,
        source="document_catalog",
    )
    neo4j.linkBusinessRelation(
        relType="HAS_CLAUSE",
        fromLabel="Contract",
        fromKey=documentId,
        toLabel="Clause",
        toKey=clauseKey,
        properties={"evidenceHash": "h" * 64, "versionId": 7},
    )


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
def _cleanBusinessGraph() -> Any:
    """每用例前后清空业务子图（只碰 BusinessEntity，不动本体图）。"""
    neo4j.deleteBusinessGraph()
    yield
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
# 1. 条款证据 + sourceRef
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_listClauseNodes_and_buildClauseEvidence_carry_graph_source_ref(
    client: Any, factory: Any
) -> None:
    """图里有 Clause ⇒ 证据带图侧键（object=Clause / recordKey / documentId / page）。"""
    documentId = "DOC-BRIDGE-MAIN"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L1")
    key = _seedClauseNode(documentId, key=_KEY_MAIN)

    nodes = neo4j.listClauseNodes()
    assert [node["key"] for node in nodes] == [key]
    assert nodes[0]["pageNumber"] == 3

    [evidence] = buildClauseEvidence(
        nodes, [(documentId, "L1", True)], _CLAUSE_QUESTION, "L1", 8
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
    assert sourceRef.object == "Clause"
    assert sourceRef.record_key == key
    assert sourceRef.document_id == documentId
    assert sourceRef.page == 3


@pytest.mark.integration
async def test_graph_route_emits_clause_evidence_end_to_end(
    client: Any, factory: Any
) -> None:
    """``runGraphRoute``（真 session）⇒ GRAPH 路真的带回条款证据。"""
    documentId = "DOC-BRIDGE-ROUTE"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L1")
    key = _seedClauseNode(documentId, key=f"{documentId}:5.2")

    async with factory() as session:
        outcome = await runGraphRoute(_routeInput(session))

    clauseEvidence = [item for item in outcome.evidence if item.kind == "CLAUSE"]
    assert [item.ref for item in clauseEvidence] == [key]
    assert clauseEvidence[0].source_ref is not None
    assert clauseEvidence[0].source_ref.record_key == key


@pytest.mark.integration
async def test_graph_route_without_session_never_reads_graph(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """纯函数路径（session=None）**确实不调用** Neo4j 读函数（输出空不足以证明）。"""
    documentId = "DOC-BRIDGE-NOSESSION"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L1")
    _seedClauseNode(documentId, key=f"{documentId}:5.2")

    calls: list[int] = []

    def spyListClauseNodes(limit: int = 500) -> list[dict[str, Any]]:
        calls.append(limit)
        return []

    monkeypatch.setattr(neo4j, "listClauseNodes", spyListClauseNodes)

    outcome = await runGraphRoute(_routeInput(None))

    assert calls == [], "session=None 的纯函数路径不得触发任何图读取"
    assert outcome.evidence == ()
    assert outcome.status == KNOWLEDGE_ROUTE_EMPTY


# ---------------------------------------------------------------------------
# 2. ACL（fail-closed）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_clause_evidence_drops_document_above_scope(
    client: Any, factory: Any
) -> None:
    """L3 文档的条款在 maxSecurityLevel=L1 下不返回。"""
    documentId = "DOC-BRIDGE-SECRET"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L3")
    _seedClauseNode(documentId, key=f"{documentId}:5.2")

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
    key = _seedClauseNode(documentId, key=f"{documentId}:5.2")

    async with factory() as session:
        outcome = await runGraphRoute(_routeInput(session, maxLevel="L3"))

    assert [item.ref for item in outcome.evidence if item.kind == "CLAUSE"] == [key]


@pytest.mark.integration
async def test_clause_evidence_drops_when_catalog_row_missing(
    client: Any, factory: Any
) -> None:
    """图里有 Clause 但 catalog 无行（密级无从判定）⇒ fail-closed 丢弃。"""
    documentId = "DOC-BRIDGE-NO-CATALOG"
    _seedClauseNode(documentId, key=f"{documentId}:5.2")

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
    _seedClauseNode(documentId, key=f"{documentId}:5.2")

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
    key = _seedClauseNode(documentId, key=f"{documentId}:5.2")

    async with factory() as session:
        outcome = await runGraphRoute(_routeInput(session, maxLevel="L1"))

    assert [item.ref for item in outcome.evidence if item.kind == "CLAUSE"] == [key]


@pytest.mark.integration
async def test_clause_evidence_drops_when_level_null_or_unknown(
    client: Any, factory: Any
) -> None:
    """catalog 密级 NULL / 未知值 ⇒ fail-closed 丢弃（构造证据之前）。"""
    documentId = "DOC-BRIDGE-BAD-LEVEL"
    key = _seedClauseNode(documentId, key=f"{documentId}:5.2")
    node = neo4j.getBusinessEntityNode("Clause", key)
    assert node is not None

    assert (
        buildClauseEvidence([node], [(documentId, None, True)], _CLAUSE_QUESTION, "L3", 8)
        == ()
    )
    assert (
        buildClauseEvidence(
            [node], [(documentId, "L9", True)], _CLAUSE_QUESTION, "L3", 8
        )
        == ()
    )


# ---------------------------------------------------------------------------
# 3. 删文档清 Clause
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_delete_document_clears_its_clause_nodes_and_edges(
    client: Any, factory: Any
) -> None:
    """删 A ⇒ A 的 Clause 节点 + HAS_CLAUSE 边零残留；B 的保留。"""
    targetDocId = "DOC-BRIDGE-DEL-TARGET"
    keptDocId = "DOC-BRIDGE-DEL-KEEP"
    targetCatalogId = await _seedCatalog(factory, documentId=targetDocId)
    await _seedCatalog(factory, documentId=keptDocId)

    targetKey = f"{targetDocId}:5.2"
    keptKey = f"{keptDocId}:5.2"
    _seedClauseNode(targetDocId, key=targetKey)
    _seedContractClauseEdge(targetDocId, targetKey)
    _seedClauseNode(keptDocId, key=keptKey)
    _seedContractClauseEdge(keptDocId, keptKey)

    assert {node["key"] for node in _clauseNodes()} == {targetKey, keptKey}

    response = await client.delete(f"/api/v1/documents/{targetCatalogId}")
    assert response.status_code == 204, response.text

    assert {node["key"] for node in _clauseNodes()} == {keptKey}, (
        "目标文档的 Clause 节点必须清，他人文档不得误删"
    )
    assert {edge["toKey"] for edge in _hasClauseEdges()} == {keptKey}, (
        "目标文档的 HAS_CLAUSE 边必须清，他人文档不得误删"
    )


@pytest.mark.integration
async def test_clause_cleanup_failure_is_audited_but_does_not_block_delete(
    client: Any,
    factory: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Contract 清理成功 + Clause 清理抛错 ⇒ 仍 204，审计带 `_graphDeleteFailed`。

    显式区分于「Neo4j 整体不可用」用例（那个在 Contract 步骤就失败）——
    本用例证明**后一步**失败同样被兜住并留痕。
    """
    documentId = "DOC-BRIDGE-CLAUSE-CLEAN-FAIL"
    clauseKey = f"{documentId}:5.2"
    catalogId = await _seedCatalog(factory, documentId=documentId)
    _seedClauseNode(documentId, key=clauseKey)
    _seedContractClauseEdge(documentId, clauseKey)

    def failDeleteClauseNodes(_documentId: str) -> int:
        raise RuntimeError("clause cleanup failed")

    monkeypatch.setattr(
        neo4j, "deleteClauseNodesByDocumentId", failDeleteClauseNodes
    )

    response = await client.delete(f"/api/v1/documents/{catalogId}")
    assert response.status_code == 204, response.text

    # Contract 步骤确实成功了（对照组：不是整条图侧清理没跑）
    assert neo4j.getBusinessEntityNode("Contract", documentId) is None
    # Clause 步骤失败 ⇒ 节点残留（失败被兜住，不是假装成功）
    assert neo4j.getBusinessEntityNode("Clause", clauseKey) is not None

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
        "Clause 清理失败必须落审计标记（可观测）"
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

    Clause 节点没有实体键，无法按 filter 收窄 ⇒ 必须 fail-closed 跳过，
    不得「忽略收窄、返回任意匹配文档的条款」（空交集 fail-open）。
    """
    documentId = "DOC-BRIDGE-FILTERED"
    await _seedCatalog(factory, documentId=documentId, securityLevel="L1")
    _seedClauseNode(documentId, key=f"{documentId}:v7:5.2")

    calls: list[int] = []

    def spyListClauseNodes(limit: int = 500) -> list[dict[str, Any]]:
        calls.append(limit)
        return []

    monkeypatch.setattr(neo4j, "listClauseNodes", spyListClauseNodes)

    async with factory() as session:
        outcome = await runGraphRoute(_routeInput(session, entityFilter=entityFilter))

    assert [item for item in outcome.evidence if item.kind == "CLAUSE"] == []
    assert calls == [], "entity_filter 非 None 时不得触发图读取"
