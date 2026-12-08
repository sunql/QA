"""自动关联抽取：抽取→分流→复核转正 集成链（真实 PG + 假 LLM）。"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.domain.document_pipeline_models import (
    DocumentBlock,
    DocumentEntityRelationCandidate,
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.models import (
    DocumentCatalog,
    DocumentEntityRelation,
    OntologyClass,
    OntologyMetric,
)

AUTH = {"X-User-Id": "admin", "X-User-Roles": "admin"}


class _FakeClient:
    """假 LLM：返回固定抽取结果（一条高置信 + 一条低置信）。"""

    async def complete(
        self, messages, *, model=None, temperature=None, maxTokens=None, **kwargs
    ):
        from app.infrastructure.llm.base_client import LlmResponse

        return LlmResponse(
            content='{"relations": ['
            '{"entityType": "ONTOLOGY_CLASS", "entityKey": "DIM_SUPPLIER", '
            '"relationType": "CONTRACT", "confidence": 0.95, "reason": "围绕供应商"}, '
            '{"entityType": "ONTOLOGY_METRIC", "entityKey": "到货及时率", '
            '"relationType": "SOP", "confidence": 0.60, "reason": "提到口径"}]}',
            modelName="fake",
            promptTokens=10,
            completionTokens=20,
            totalTokens=30,
        )


@pytest.fixture(autouse=True)
def fakeLlm(monkeypatch: pytest.MonkeyPatch) -> None:
    """端点/服务不得连真实 LLM：把服务模块的 createClient 换成假客户端。"""
    import app.services.document_relation_extraction_service as serviceModule

    monkeypatch.setattr(
        serviceModule, "createClient", lambda *args, **kwargs: _FakeClient()
    )


async def _seedPublishedCatalog(
    dbSession, *, catalogId: int = 1, documentId: str | None = None
) -> DocumentCatalog:
    """种一篇「已发布 + 有块 + AI 开启」的文档，并种本体白名单。"""
    documentId = documentId or f"DOC-T{catalogId}"
    catalog = DocumentCatalog(
        id=catalogId,
        document_id=documentId,
        document_name="测试合同",
        document_type="CONTRACT",
        status="ACTIVE",
        security_level="L1",
        ai_context_enabled=True,
    )
    dbSession.add(catalog)
    await dbSession.flush()

    version = DocumentVersion(
        catalog_id=catalogId,
        version_no=1,
        version_label="v1.0",
        source_key="s3://test-bucket/doc.pdf",
        status="PUBLISHED",
    )
    dbSession.add(version)
    await dbSession.flush()
    catalog.published_version_id = version.id

    parseRun = DocumentParseRun(
        version_id=version.id,
        run_no=1,
        parser_name="test-parser",
        parser_config_hash="cfg-hash",
        quality_status="READY",
    )
    dbSession.add(parseRun)
    await dbSession.flush()
    dbSession.add(
        DocumentBlock(
            parse_run_id=parseRun.id,
            block_no=1,
            block_id="b_1_0001",
            block_type="text",
            text="本文件围绕 DIM_SUPPLIER 与到货及时率口径。",
            original_text="本文件围绕 DIM_SUPPLIER 与到货及时率口径。",
        )
    )

    # 白名单：抽取结果必须命中真实本体名称（否则 service 逐条丢弃）。
    dbSession.add(OntologyClass(class_name="DIM_SUPPLIER"))
    dbSession.add(
        OntologyMetric(
            metric_name="到货及时率",
            formula="SUM(x)",
            agg_function="SUM",
        )
    )
    await dbSession.commit()
    return catalog


async def test_extraction_routes_by_confidence(client: AsyncClient, dbSession) -> None:
    """高置信自动转正；低置信进待复核。"""
    await _seedPublishedCatalog(dbSession, catalogId=1)
    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=1",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["auto"] == 1      # 0.95 ≥ 0.85 ⇒ 自动
    assert body["pending"] == 1   # 0.60 < 0.85 ⇒ 待复核

    rels = (await dbSession.execute(select(DocumentEntityRelation))).scalars().all()
    assert len(rels) == 1
    assert rels[0].entity_key == "DIM_SUPPLIER"

    candidates = (
        await dbSession.execute(
            select(DocumentEntityRelationCandidate).where(
                DocumentEntityRelationCandidate.status == "PENDING"
            )
        )
    ).scalars().all()
    assert len(candidates) == 1


async def test_accept_promotes_candidate(client: AsyncClient, dbSession) -> None:
    await _seedPublishedCatalog(dbSession, catalogId=2)
    await client.post(
        "/api/v1/document-relations-review/extract?catalogId=2",
        headers=AUTH,
        json={},
    )
    listed = await client.get(
        "/api/v1/document-relations-review?status=PENDING", headers=AUTH
    )
    assert listed.status_code == 200, listed.text
    candidateId = listed.json()[0]["id"]
    resp = await client.post(
        f"/api/v1/document-relations-review/{candidateId}/review",
        headers=AUTH,
        json={"accept": True},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "ACCEPTED"

    rels = (
        await dbSession.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == "DOC-T2"
            )
        )
    ).scalars().all()
    assert len(rels) == 2  # 自动转正 1 条 + 复核转正 1 条
    assert {r.entity_key for r in rels} == {"DIM_SUPPLIER", "到货及时率"}


async def test_extraction_skips_when_already_related(
    client: AsyncClient, dbSession
) -> None:
    """幂等：已有同键生效关联 / 已有 PENDING 候选 ⇒ skipped。"""
    await _seedPublishedCatalog(dbSession, catalogId=3)
    # 先跑一次（产出 1 自动 + 1 待复核）
    first = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=3",
        headers=AUTH,
        json={},
    )
    assert first.status_code == 200, first.text
    # 再跑一次 ⇒ 自动那条被幂等跳过；待复核那条也不得重复插入（部分唯一索引）
    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=3",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["skipped"] >= 1


async def test_reject_marks_terminal_and_blocks_rereview(
    client: AsyncClient, dbSession
) -> None:
    """否决只更状态、不写生效关联；终态不可逆 ⇒ 再复核 409。"""
    await _seedPublishedCatalog(dbSession, catalogId=5)
    await client.post(
        "/api/v1/document-relations-review/extract?catalogId=5",
        headers=AUTH,
        json={},
    )
    listed = await client.get(
        "/api/v1/document-relations-review?status=PENDING", headers=AUTH
    )
    candidateId = listed.json()[0]["id"]

    rejected = await client.post(
        f"/api/v1/document-relations-review/{candidateId}/review",
        headers=AUTH,
        json={"accept": False},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "REJECTED"

    pendingRelations = (
        await dbSession.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == "DOC-T5"
            )
        )
    ).scalars().all()
    # 只有自动转正的 DIM_SUPPLIER；被否决的指标不写生效关联。
    assert {r.entity_key for r in pendingRelations} == {"DIM_SUPPLIER"}

    again = await client.post(
        f"/api/v1/document-relations-review/{candidateId}/review",
        headers=AUTH,
        json={"accept": True},
    )
    assert again.status_code == 409, again.text


async def test_extraction_skips_unpublished_catalog(
    client: AsyncClient, dbSession
) -> None:
    """未发布文档：不调 LLM、不写关联（发布指针是前置守卫）。"""
    await _seedPublishedCatalog(dbSession, catalogId=4)
    catalog = await dbSession.get(DocumentCatalog, 4)
    catalog.published_version_id = None
    await dbSession.commit()

    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=4",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"auto": 0, "pending": 0, "skipped": 0}

    assert (
        await dbSession.execute(select(DocumentEntityRelation))
    ).scalars().all() == []
    assert (
        await dbSession.execute(select(DocumentEntityRelationCandidate))
    ).scalars().all() == []
