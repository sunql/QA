"""批 5d T4 端到端验收：页内高亮锚点 + REGRAPH 证据恢复（真实 PG + 真实测试 Neo4j）。

把 T1/T3 的链路串成一条用户可见的路径，钉住四件事：

1. **Office 锚点链路**：docx 源件 → 预览 HTML 含 ``blk-*`` 锚点 →
   ``GET /preview/anchor`` 把块 id 映射到同一 ``anchorId``（未知 id 忽略）；
2. **REGRAPH 写入**：2 条 ACCEPTED 候选 ⇒ 2 Fact + 2 EVIDENCED_BY 边；
3. **清空图后恢复且幂等**：``deleteBusinessGraph`` 清空事实/锚点后重建，
   事实与边回来、重复重建计数不翻倍；
4. **删文档撤回证据**：删 catalog ⇒ 该文档的证据边撤回、事实归零后删除。

Graph 路检索（``buildClauseEvidence``）作为可选断言：重建后条款证据可命中。

Neo4j 未配置/不可达即 skip（与 ``test_contract_graph_rebuild.py`` 同口径）。
"""

from __future__ import annotations

import io
import os
from unittest.mock import patch

import pytest
from httpx import AsyncClient

from app.infrastructure import neo4j_client as neo4j
from app.tests.integration.test_document_source_api import (
    _createDocument,
    _FakeMinio,
    _seedVersionRunBlocks,
)

pytestmark = pytest.mark.integration

ADMIN = {"X-User-Id": "accept-admin", "X-User-Roles": "admin"}
_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_CLEAR_FACTS_CQL = "MATCH (f:Fact) DETACH DELETE f"
_OBJECT_STORAGE_CLIENT = "app.infrastructure.object_storage._getClient"


@pytest.fixture(autouse=True)
def fakeMinio() -> _FakeMinio:
    """替换 MinIO 客户端（删除路径会碰对象存储；实际断言不依赖对象字节）。"""
    fake = _FakeMinio()
    with patch(_OBJECT_STORAGE_CLIENT, return_value=fake):
        yield fake


@pytest.fixture(autouse=True)
def requireNeo4jAndCleanGraph() -> None:
    """未配置/不可达即 skip；用例前后清空业务图与事实（测试隔离）。"""
    if not os.environ.get("TEST_NEO4J_URI"):
        pytest.skip("TEST_NEO4J_URI 未配置，跳过批 5d 端到端验收")
    if not neo4j.isNeo4jAvailable():
        pytest.skip("Neo4j 不可达，跳过批 5d 端到端验收")
    neo4j.deleteBusinessGraph()
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)
    yield
    neo4j.deleteBusinessGraph()
    with neo4j.getDriver().session() as session:
        session.run(_CLEAR_FACTS_CQL)


def _docxBytes() -> bytes:
    """造一份含标题 + 正文的 docx（两个解析块 ⇒ 两个 ``blk-*`` 锚点）。"""
    from docx import Document

    document = Document()
    document.add_heading("第一章 付款", level=1)
    document.add_paragraph("验收后 30 日内支付。")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


async def _seedOfficeDocument(client: AsyncClient, dbSession, fakeMinio: _FakeMinio):
    """造「catalog + MinIO 对象 + 发布版本 + READY parse_run + 解析块」。"""
    from app.domain.models import DocumentCatalog

    content = _docxBytes()
    filename = "验收合同.docx"
    created = await _createDocument(
        client,
        dbSession,
        fakeMinio,
        content=content,
        filename=filename,
        mime=_DOCX_MIME,
    )
    catalog = await dbSession.get(DocumentCatalog, created["id"])
    version = await _seedVersionRunBlocks(
        dbSession, catalog, content, filename=filename, mime=catalog.mime_type
    )
    return catalog, version


async def _seedAcceptedCandidates(dbSession, catalog, version) -> None:
    """直插 2 条当前发布版本的 ACCEPTED 候选（REGRAPH 的事实来源）。"""
    from app.domain.contract_clause_models import ContractClauseCandidate

    for index, clauseNo in enumerate(("5.1", "5.2"), start=1):
        dbSession.add(
            ContractClauseCandidate(
                catalog_id=catalog.id,
                version_id=version.id,
                status="ACCEPTED",
                clause_no=clauseNo,
                clause_type="payment",
                title=f"付款条款 {clauseNo}",
                content="验收后 30 日内支付。",
                counterparty="苏州精密部件有限公司",
                contract_no="HT-ACCEPT-001",
                page_number=1,
                block_ids=["b_1_0002"],
                llm_model="test-llm",
                evidence_refs=[{"versionId": version.id, "blockId": "b_1_0002"}],
                content_hash=str(index) * 64,
            )
        )
    await dbSession.commit()


def _rebuildUrl(catalogId: int) -> str:
    return f"/api/v1/documents/{catalogId}/graph/rebuild"


def _assertTwoFacts(documentId: str) -> None:
    facts = neo4j.listFacts()
    assert len(facts) == 2
    assert all(fact["evidenceCount"] == 1 for fact in facts)
    assert all(evidence["documentId"] == documentId for fact in facts for evidence in fact["evidences"])
    assert sum(fact["evidenceCount"] for fact in facts) == 2


async def test_office_preview_anchor_chain(client: AsyncClient, dbSession, fakeMinio: _FakeMinio) -> None:
    """预览 HTML 含块锚点；锚点端点把块 id 映射到同一 ``anchorId``。"""
    catalog, version = await _seedOfficeDocument(client, dbSession, fakeMinio)
    preview = await client.get(
        f"/api/v1/documents/{catalog.id}/preview",
        params={"html": 1, "versionId": version.id},
    )
    assert preview.status_code == 200, preview.text
    assert 'id="blk-0001"' in preview.text
    assert 'id="blk-0002"' in preview.text

    anchors = await client.get(
        f"/api/v1/documents/{catalog.id}/preview/anchor",
        params={"versionId": version.id, "blockIds": "b_1_0001"},
    )
    assert anchors.status_code == 200, anchors.text
    assert anchors.json()[0]["anchorId"] == "blk-0001"

    unknown = await client.get(
        f"/api/v1/documents/{catalog.id}/preview/anchor",
        params={"versionId": version.id, "blockIds": "b_1_0001,b_9_9999"},
    )
    assert [item["anchorId"] for item in unknown.json()] == ["blk-0001"]


async def test_regraph_restores_after_graph_wipe(
    client: AsyncClient, dbSession, fakeMinio: _FakeMinio
) -> None:
    """清空图后重建恢复事实与证据边；重复重建计数不翻倍。"""
    catalog, version = await _seedOfficeDocument(client, dbSession, fakeMinio)
    await _seedAcceptedCandidates(dbSession, catalog, version)

    first = await client.post(_rebuildUrl(catalog.id), headers=ADMIN)
    assert first.status_code == 200, first.text
    assert first.json() == {"rebuiltFacts": 2, "rebuiltEdges": 2, "skipped": 0}
    _assertTwoFacts(catalog.document_id)

    again = await client.post(_rebuildUrl(catalog.id), headers=ADMIN)
    assert again.json() == first.json()
    assert sum(fact["evidenceCount"] for fact in neo4j.listFacts()) == 2

    # 模拟运维事故：业务图（含 Fact）被清空 ⇒ REGRAPH 必须恢复。
    neo4j.deleteBusinessGraph()
    assert neo4j.listFacts() == []

    recovered = await client.post(_rebuildUrl(catalog.id), headers=ADMIN)
    assert recovered.status_code == 200, recovered.text
    assert recovered.json() == first.json()
    _assertTwoFacts(catalog.document_id)

    # 恢复后再次重建仍幂等（不因「刚重建过」而翻倍）。
    rerebuilt = await client.post(_rebuildUrl(catalog.id), headers=ADMIN)
    assert rerebuilt.json() == first.json()
    assert sum(fact["evidenceCount"] for fact in neo4j.listFacts()) == 2

    # 可选：GRAPH 路条款证据按问题命中（事实来自真实图）。
    from app.services.knowledge.clause_evidence import buildClauseEvidence

    rows = [(catalog.document_id, catalog.security_level, catalog.ai_context_enabled)]
    evidence = buildClauseEvidence(
        neo4j.listFacts(),
        catalogRows=rows,
        question="付款条款 5.1 的付款期限",
        maxLevel="L1",
        topK=5,
    )
    assert any(item.source_ref.document_id == catalog.document_id for item in evidence)


async def test_delete_document_withdraws_regraph_evidence(
    client: AsyncClient, dbSession, fakeMinio: _FakeMinio
) -> None:
    """删文档 ⇒ 该文档的证据边撤回、计数归零后事实删除（批 5a 撤回语义）。"""
    catalog, version = await _seedOfficeDocument(client, dbSession, fakeMinio)
    await _seedAcceptedCandidates(dbSession, catalog, version)

    rebuild = await client.post(_rebuildUrl(catalog.id), headers=ADMIN)
    assert rebuild.status_code == 200, rebuild.text
    _assertTwoFacts(catalog.document_id)

    deleted = await client.delete(f"/api/v1/documents/{catalog.id}")
    assert deleted.status_code == 204, deleted.text
    assert neo4j.listFacts() == []
