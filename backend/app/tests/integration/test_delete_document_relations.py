"""deleteDocument 清「文档-实体关联行」+「Neo4j 业务图孤儿」（批 4a Task 1）。

背景（既有缺陷）：``deleteDocument`` 原本只清 Milvus 向量 + 解析产物 +
版本/catalog 行，**漏清两处**：

1. ``document_entity_relation`` —— 该表 0164 已去 entity_type 外键、**无 FK
   级联** ⇒ 删 catalog 不会带走关联行 ⇒ 文档删了、关联行还在（后续证据节点
   按关联行反查文档 ⇒ 指向不存在的文档）；
2. Neo4j 业务子图 —— 该文档的 Contract 节点（key=document_id）与其 SIGNED
   边成孤儿（检索/推理会引用到已不存在的合同）。

**不变量**：

1. 删文档 ⇒ 该文档的 ``document_entity_relation`` 行数 0；
2. 删文档 ⇒ 该文档的 Contract 节点与 SIGNED 边 0；
3. **不误删他人**：另一文档的同类行/节点/边不受影响；
4. Neo4j 不可用 ⇒ 删除仍成功（warning）+ DB 行照常清（影子侧失败不毁主流程）。

⚠️ 键位坑（本任务的核心陷阱）：``document_entity_relation.document_id`` 存的是
**业务编号**（DOC-xxx，String(50)），**不是** ``document_catalog.id``（自增 PK）；
Neo4j Contract 节点的 ``key`` 同为业务编号 ⇒ 两处都必须用业务编号比。
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import func, select

from app.domain.enums import DocEntityRelationType
from app.domain.models import DocumentCatalog, DocumentEntityRelation
from app.infrastructure import database as dbModule
from app.infrastructure import neo4j_client as neo4j
from app.services.contract_graph_service import (
    buildFactGraphPayload,
    publishFactToGraph,
)

_DOC_TYPE = "CONTRACT"


async def _seedCatalog(factory: Any, *, documentId: str) -> int:
    """直插一条 document_catalog 行（真实 PG），返回 catalog 自增 id。

    直插而非走 API：删除路径要覆盖的是「catalog 行 + 其关联行」的级联，
    建档走 API 会多套一层字典/类型校验，与本用例断言无关。
    """
    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=documentId,
            document_name=f"{documentId}.txt",
            document_type=_DOC_TYPE,
        )
        session.add(catalog)
        await session.commit()
        return catalog.id


async def _seedRelation(
    factory: Any, *, documentId: str, entityKey: str
) -> None:
    """直插一条 document_entity_relation（SUPPLIER / CONTRACT 关联）。"""
    async with factory() as session:
        session.add(
            DocumentEntityRelation(
                document_id=documentId,
                entity_type="SUPPLIER",
                entity_key=entityKey,
                relation_type=DocEntityRelationType.CONTRACT,
            )
        )
        await session.commit()


def _seedGraphContract(documentId: str, *, supplierKey: str) -> None:
    """在 Neo4j 业务子图建 Contract 节点（key=业务编号）+ Supplier-SIGNED->Contract 边。

    走既有写路径（``upsertBusinessEntityNode`` / ``linkBusinessRelation``）——
    与 ``GraphRelationService.seedGraphRelations`` 的文档目录分支同款语义。
    """
    neo4j.upsertBusinessEntityNode(
        label="Contract",
        key=documentId,
        code=documentId,
        name=documentId,
        source="document_catalog",
    )
    neo4j.upsertBusinessEntityNode(
        label="Supplier",
        key=supplierKey,
        code=supplierKey,
        name=supplierKey,
        source="entity_mapping",
    )
    neo4j.linkBusinessRelation(
        relType="SIGNED",
        fromLabel="Supplier",
        fromKey=supplierKey,
        toLabel="Contract",
        toKey=documentId,
        properties={"source": "document_entity_relation"},
    )


async def _publishSharedFact(documentId: str) -> None:
    """经真实事实入图路径发布一条「同合同号 + 同条款」的条款事实。

    两份文档的候选快照相同（除文档编号）⇒ ``buildFactKey`` 产出**同一个**
    fact_key ⇒ 图里 1 个 Fact 节点、每条文档各 1 条证据边。
    """
    candidate = SimpleNamespace(
        id=1,
        version_id=10,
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
    payload = buildFactGraphPayload(
        candidate,
        documentId=documentId,
        documentName=f"{documentId}.pdf",
        documentType=_DOC_TYPE,
    )
    await publishFactToGraph(payload)


def _contractNodeKeys() -> set[str]:
    """图里当前全部 Contract 节点的 key 集合。"""
    return {
        node["key"]
        for node in neo4j.getBusinessGraphSnapshot()["nodes"]
        if node["entityType"] == "Contract"
    }


def _signedEdgeTargets() -> set[str]:
    """图里当前全部 SIGNED 边的目标 key 集合（= 被签合同的文档编号）。"""
    return {
        edge["toKey"]
        for edge in neo4j.getBusinessGraphSnapshot()["edges"]
        if edge["relType"] == "SIGNED"
    }


def _clearFactGraph() -> None:
    """Fact 不在 ``BusinessEntity`` 主 label 下 ⇒ 清场须单独 DETACH DELETE。"""
    with neo4j.getDriver().session() as session:
        session.run("MATCH (f:Fact) DETACH DELETE f")
    neo4j.deleteBusinessGraph()


@pytest.fixture(autouse=True)
async def _cleanBusinessGraph() -> Any:
    """每用例前后清空业务子图 + 事实节点（不动本体图）。"""
    _clearFactGraph()
    yield
    _clearFactGraph()


@pytest.fixture
def factory(client: Any) -> Any:
    """真实 PG 会话工厂（client 夹具负责 TRUNCATE + 引擎替换）。"""
    return dbModule.getSessionFactory()


@pytest.fixture(autouse=True)
def _stubMilvus(monkeypatch: pytest.MonkeyPatch) -> None:
    """Milvus 打桩成 no-op：本用例只关心关联行 + 图孤儿，不测向量。

    打桩的是 ``app.infrastructure.milvus_client`` 的**模块属性**——删除链在
    函数体内 ``from ... import`` 取函数，运行时才解析 ⇒ 打桩生效。
    """
    import app.infrastructure.milvus_client as milvusModule

    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda _docId: None)
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda _docId: [])
    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", lambda *_a, **_k: [])
    monkeypatch.setattr(
        milvusModule, "deleteDocumentChunksV2ByRun", lambda _runId: None
    )


@pytest.mark.integration
async def test_delete_document_clears_entity_relation_rows(
    client: Any, factory: Any
) -> None:
    """删文档 ⇒ 该文档的 document_entity_relation 行数 0（既有缺陷修复）。"""
    documentId = "DOC-DEL-REL-ROWS"
    catalogId = await _seedCatalog(factory, documentId=documentId)
    await _seedRelation(factory, documentId=documentId, entityKey="100001")
    await _seedRelation(factory, documentId=documentId, entityKey="100002")

    async with factory() as session:
        before = (
            await session.execute(
                select(func.count())
                .select_from(DocumentEntityRelation)
                .where(DocumentEntityRelation.document_id == documentId)
            )
        ).scalar_one()
    assert before == 2

    resp = await client.delete(f"/api/v1/documents/{catalogId}")
    assert resp.status_code == 204, resp.text

    async with factory() as session:
        after = (
            await session.execute(
                select(func.count())
                .select_from(DocumentEntityRelation)
                .where(DocumentEntityRelation.document_id == documentId)
            )
        ).scalar_one()
    assert after == 0, "文档已删 ⇒ 其文档-实体关联行必须一并清（否则成孤儿）"


@pytest.mark.integration
async def test_delete_document_clears_neo4j_contract_node_and_signed_edge(
    client: Any, factory: Any
) -> None:
    """删文档 ⇒ 该文档的 Contract 节点与 SIGNED 边 0（图孤儿清理）。"""
    documentId = "DOC-DEL-GRAPH-ORPHAN"
    catalogId = await _seedCatalog(factory, documentId=documentId)
    _seedGraphContract(documentId, supplierKey="100001")

    assert documentId in _contractNodeKeys()
    assert documentId in _signedEdgeTargets()

    resp = await client.delete(f"/api/v1/documents/{catalogId}")
    assert resp.status_code == 204, resp.text

    assert documentId not in _contractNodeKeys(), "Contract 节点成孤儿"
    assert documentId not in _signedEdgeTargets(), "SIGNED 边成孤儿"
    # 供应商节点不属于该文档 ⇒ 不得被连带删除
    assert "100001" in {
        node["key"] for node in neo4j.getBusinessGraphSnapshot()["nodes"]
    }


@pytest.mark.integration
async def test_delete_document_does_not_touch_other_documents(
    client: Any, factory: Any
) -> None:
    """**不误删他人**：另一文档的关联行 / Contract 节点 / SIGNED 边不受影响。"""
    keptDocId = "DOC-DEL-KEEP-OTHER"
    deletedDocId = "DOC-DEL-TARGET"
    keptCatalogId = await _seedCatalog(factory, documentId=keptDocId)
    deletedCatalogId = await _seedCatalog(factory, documentId=deletedDocId)

    await _seedRelation(factory, documentId=keptDocId, entityKey="200001")
    await _seedRelation(factory, documentId=deletedDocId, entityKey="200002")
    _seedGraphContract(keptDocId, supplierKey="100001")
    _seedGraphContract(deletedDocId, supplierKey="100002")

    resp = await client.delete(f"/api/v1/documents/{deletedCatalogId}")
    assert resp.status_code == 204, resp.text

    async with factory() as session:
        keptRows = (
            await session.execute(
                select(func.count())
                .select_from(DocumentEntityRelation)
                .where(DocumentEntityRelation.document_id == keptDocId)
            )
        ).scalar_one()
        deletedRows = (
            await session.execute(
                select(func.count())
                .select_from(DocumentEntityRelation)
                .where(DocumentEntityRelation.document_id == deletedDocId)
            )
        ).scalar_one()
    assert keptRows == 1, "他人文档的关联行不得被误删"
    assert deletedRows == 0

    contractKeys = _contractNodeKeys()
    assert keptDocId in contractKeys, "他人文档的 Contract 节点不得被误删"
    assert deletedDocId not in contractKeys

    signedTargets = _signedEdgeTargets()
    assert keptDocId in signedTargets, "他人文档的 SIGNED 边不得被误删"
    assert deletedDocId not in signedTargets

    # 被删文档的 catalog 行确实没了（对照：删除确实生效）
    async with factory() as session:
        assert await session.get(DocumentCatalog, deletedCatalogId) is None
        assert await session.get(DocumentCatalog, keptCatalogId) is not None


@pytest.mark.integration
async def test_delete_document_withdraws_only_its_fact_evidence(
    client: Any, factory: Any
) -> None:
    """删 A ⇒ 只撤 A 的证据（事实计数 −1、事实与 B 证据保留）；删 B ⇒ 事实消失。

    **顺序红线**：删除路径必须先 ``deleteEvidenceByDocument`` 再删 Contract
    锚点（DETACH DELETE）。顺序错时 Contract 节点先消失 ⇒ 证据边被连带删除
    而计数不回减 ⇒ 删 A 后 ``evidenceCount`` 仍为 2，本用例在此处失败。
    """
    docA = "DOC-DEL-FACT-A"
    docB = "DOC-DEL-FACT-B"
    catalogA = await _seedCatalog(factory, documentId=docA)
    catalogB = await _seedCatalog(factory, documentId=docB)
    await _publishSharedFact(docA)
    await _publishSharedFact(docB)

    facts = neo4j.listFacts()
    assert len(facts) == 1, "两文档同事实 ⇒ 图里只应有 1 个 Fact 节点"
    assert facts[0]["evidenceCount"] == 2

    resp = await client.delete(f"/api/v1/documents/{catalogA}")
    assert resp.status_code == 204, resp.text

    facts = neo4j.listFacts()
    assert len(facts) == 1, "B 仍证明该事实 ⇒ 删 A 后事实必须存活"
    assert facts[0]["evidenceCount"] == 1, (
        "A 的证据边必须让计数 −1（顺序错则边被 DETACH 连带删掉、计数仍是 2）"
    )
    assert {ev["documentId"] for ev in facts[0]["evidences"]} == {docB}

    resp = await client.delete(f"/api/v1/documents/{catalogB}")
    assert resp.status_code == 204, resp.text

    assert neo4j.listFacts() == [], "最后一份证据被撤 ⇒ 事实节点须删除"


@pytest.mark.integration
async def test_delete_document_survives_neo4j_unavailable(
    client: Any,
    factory: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Neo4j 不可用 ⇒ 删除仍成功（warning）+ DB 行照常清。

    影子侧失败不毁主流程：元数据是权威，图可重放重建 ⇒ 不抛 500。

    ⚠️ 用 ``pytest.MonkeyPatch.context()``（**独立**实例）而不是共享的
    ``monkeypatch`` 夹具：共享夹具被本作用域的 ``enableGraphCleanup``
    autouse 夹具复用（同一函数级实例）⇒ 在这里 undo 会连带把那个夹具的
    setenv 一起撤掉。独立 context 只影响本用例、且退出即还原 ⇒ 夹具
    teardown 仍能正常清图。
    """
    documentId = "DOC-DEL-NEO4J-DOWN"
    catalogId = await _seedCatalog(factory, documentId=documentId)
    await _seedRelation(factory, documentId=documentId, entityKey="100001")

    def brokenDriver() -> Any:
        raise RuntimeError("neo4j down")

    with pytest.MonkeyPatch.context() as scopedPatch:
        scopedPatch.setattr(neo4j, "getDriver", brokenDriver)
        with caplog.at_level(logging.WARNING, logger="app.services.document_service"):
            resp = await client.delete(f"/api/v1/documents/{catalogId}")

    assert resp.status_code == 204, resp.text
    assert any(
        "Neo4j" in record.message for record in caplog.records
    ), "图侧失败必须记 warning（可观测），而不是静默吞掉"

    async with factory() as session:
        assert await session.get(DocumentCatalog, catalogId) is None
        assert (
            await session.execute(
                select(func.count())
                .select_from(DocumentEntityRelation)
                .where(DocumentEntityRelation.document_id == documentId)
            )
        ).scalar_one() == 0


@pytest.mark.integration
async def test_delete_document_uses_business_document_id_not_catalog_pk(
    client: Any, factory: Any
) -> None:
    """键位回归：清理按**业务编号**而非 catalog 自增 id。

    危险方向：若实现误用 ``catalog.id`` 去比 ``document_entity_relation
    .document_id``，那么「业务编号恰好等于另一文档 catalog.id」的文档，其
    关联行会被**别的**文档删除连带清掉（误删他人）。本用例构造该碰撞：
    文档 A 的 catalog.id = N ⇒ 造一个业务编号恰为 "N" 的文档 B，B 的关联行
    必须在删 A 后仍然存在。
    """
    targetDocId = "DOC-KEY-COLLISION-TARGET"
    targetCatalogId = await _seedCatalog(factory, documentId=targetDocId)

    # 业务编号 = 目标文档的 catalog 自增 id（数值型业务编号合法：varchar(50)）
    collidedDocId = str(targetCatalogId)
    await _seedCatalog(factory, documentId=collidedDocId)
    await _seedRelation(factory, documentId=targetDocId, entityKey="100001")
    await _seedRelation(factory, documentId=collidedDocId, entityKey="100002")

    resp = await client.delete(f"/api/v1/documents/{targetCatalogId}")
    assert resp.status_code == 204, resp.text

    async with factory() as session:
        targetRows = (
            await session.execute(
                select(func.count())
                .select_from(DocumentEntityRelation)
                .where(DocumentEntityRelation.document_id == targetDocId)
            )
        ).scalar_one()
        collidedRows = (
            await session.execute(
                select(func.count())
                .select_from(DocumentEntityRelation)
                .where(DocumentEntityRelation.document_id == collidedDocId)
            )
        ).scalar_one()
    assert targetRows == 0, "目标文档的关联行必须清掉"
    assert collidedRows == 1, "不得按 catalog.id 误删他人（业务编号撞 id）的关联行"
