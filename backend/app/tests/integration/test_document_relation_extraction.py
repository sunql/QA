"""自动关联抽取：抽取→分流→复核转正 集成链（真实 PG + 假 LLM）。"""

from __future__ import annotations

import asyncio

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select

from app.domain.document_index_models import DocumentIndexRun
from app.domain.document_pipeline_models import (
    DocumentBlock,
    DocumentEntityRelationCandidate,
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.exceptions import ConflictError, LlmClientError
from app.domain.models import (
    DocumentCatalog,
    DocumentEntityRelation,
    LlmConfig,
    OntologyClass,
    OntologyMetric,
    OntologyProperty,
    SessionTokenUsage,
)
from app.models.system_config import SystemConfig

AUTH = {"X-User-Id": "admin", "X-User-Roles": "admin"}


_DEFAULT_CONTENT = (
    '{"relations": ['
    '{"entityType": "ONTOLOGY_CLASS", "entityKey": "DIM_SUPPLIER", '
    '"relationType": "CONTRACT", "confidence": 0.95, "reason": "围绕供应商"}, '
    '{"entityType": "ONTOLOGY_METRIC", "entityKey": "到货及时率", '
    '"relationType": "SOP", "confidence": 0.60, "reason": "提到口径"}]}'
)


class _FakeClient:
    """假 LLM：默认返回一条高置信 + 一条低置信；可注入自定义回复。"""

    def __init__(self, content: str = _DEFAULT_CONTENT) -> None:
        self._content = content
        self.calls = []

    async def complete(
        self, messages, *, model=None, temperature=None, maxTokens=None, **kwargs
    ):
        from app.infrastructure.llm.base_client import LlmResponse

        self.calls.append(messages)
        return LlmResponse(
            content=self._content,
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

    # 待复核行也不得被重复插入（部分唯一索引 uq_doc_rel_candidate_pending）。
    candidates = (
        await dbSession.execute(
            select(DocumentEntityRelationCandidate).where(
                DocumentEntityRelationCandidate.document_id == "DOC-T3"
            )
        )
    ).scalars().all()
    assert len(candidates) == 1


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


async def test_non_whitelisted_key_is_dropped(
    client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """白名单负例：LLM 编造的类名即使高置信也不得落库（auto/pending 均为 0）。"""
    import app.services.document_relation_extraction_service as serviceModule

    monkeypatch.setattr(
        serviceModule,
        "createClient",
        lambda *args, **kwargs: _FakeClient(
            '{"relations": [{"entityType": "ONTOLOGY_CLASS", '
            '"entityKey": "NOT_A_CLASS", "relationType": "CONTRACT", '
            '"confidence": 0.99, "reason": "编造"}]}'
        ),
    )
    await _seedPublishedCatalog(dbSession, catalogId=6)

    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=6",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"auto": 0, "pending": 0, "skipped": 0}

    assert (
        await dbSession.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == "DOC-T6"
            )
        )
    ).scalars().all() == []
    assert (
        await dbSession.execute(
            select(DocumentEntityRelationCandidate).where(
                DocumentEntityRelationCandidate.document_id == "DOC-T6"
            )
        )
    ).scalars().all() == []


async def test_resolves_client_from_active_db_model_config(
    client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I1：凭据在 DB LlmConfig（生产常规部署）时也必须能解析出客户端。"""
    import app.services.document_relation_extraction_service as serviceModule

    seenConfigs: list[object] = []

    def fakeCreate(config=None, **kwargs):
        seenConfigs.append(config)
        return _FakeClient()

    monkeypatch.setattr(serviceModule, "createClient", fakeCreate)
    await _seedPublishedCatalog(dbSession, catalogId=9)
    dbSession.add(
        LlmConfig(
            model_name="relation-test-model",
            provider="OPENAI",
            api_key_encrypted="encrypted-key",
            is_active=True,
        )
    )
    await dbSession.commit()

    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=9",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text
    # 首个 createClient 调用必须拿的是 DB 行，而不是 None（环境变量兜底）。
    assert seenConfigs and seenConfigs[0] is not None
    assert getattr(seenConfigs[0], "model_name", None) == "relation-test-model"


async def test_blocks_come_from_latest_ready_parse_run(
    client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """同一 version 有多个 READY run ⇒ 只喂**最新 run** 的块，不跨 run 混块。"""
    import app.services.document_relation_extraction_service as serviceModule

    fake = _FakeClient()
    monkeypatch.setattr(
        serviceModule, "createClient", lambda *args, **kwargs: fake
    )
    await _seedPublishedCatalog(dbSession, catalogId=8)

    # 追加一次重试 run（run_no=2），块文本与首个 run 完全不同。
    versionId = (
        await dbSession.execute(
            select(DocumentParseRun.version_id).where(DocumentParseRun.run_no == 1)
        )
    ).scalar_one()
    retryRun = DocumentParseRun(
        version_id=versionId,
        run_no=2,
        parser_name="test-parser",
        parser_config_hash="cfg-hash-2",
        quality_status="READY",
    )
    dbSession.add(retryRun)
    await dbSession.flush()
    dbSession.add(
        DocumentBlock(
            parse_run_id=retryRun.id,
            block_no=1,
            block_id="b_2_0001",
            block_type="text",
            text="NEWEST-RUN-ONLY-TEXT",
            original_text="NEWEST-RUN-ONLY-TEXT",
        )
    )
    await dbSession.commit()

    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=8",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text

    joined = "\n".join(message.content for message in fake.calls[0])
    assert "NEWEST-RUN-ONLY-TEXT" in joined
    assert "本文件围绕 DIM_SUPPLIER" not in joined  # 旧 run 的块不得混入


async def test_extraction_skips_ai_context_disabled(
    client: AsyncClient, dbSession
) -> None:
    """AI 上下文关闭 ⇒ 抽取跳过（数据出境闸）。"""
    await _seedPublishedCatalog(dbSession, catalogId=7)
    catalog = await dbSession.get(DocumentCatalog, 7)
    catalog.ai_context_enabled = False
    await dbSession.commit()

    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=7",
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


# ---------------------------------------------------------------------------
# C1：别名映射（中文合同 → 规范名）
# ---------------------------------------------------------------------------


async def test_alias_is_mapped_back_to_canonical_names(
    client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """LLM 输出 class_alias / property_alias ⇒ 落库必须是规范名。"""
    import app.services.document_relation_extraction_service as serviceModule

    fake = _FakeClient(
        '{"relations": ['
        '{"entityType": "ONTOLOGY_CLASS", "entityKey": "供应商", '
        '"relationType": "CONTRACT", "confidence": 0.95, "reason": "围绕供应商"}, '
        '{"entityType": "ONTOLOGY_PROPERTY", "entityKey": "供应商.交付天数", '
        '"relationType": "SPEC", "confidence": 0.95, "reason": "约定交付天数"}]}'
    )
    monkeypatch.setattr(
        serviceModule, "createClient", lambda *args, **kwargs: fake
    )
    await _seedPublishedCatalog(dbSession, catalogId=10)
    # autouse 夹具已种 header 类 Supplier ⇒ 复用并补别名（不能重复 INSERT）。
    supplier = (
        await dbSession.execute(
            select(OntologyClass).where(OntologyClass.class_name == "Supplier")
        )
    ).scalar_one()
    supplier.class_alias = "供应商"
    dbSession.add(
        OntologyProperty(
            class_id=supplier.id,
            property_name="delivery_days",
            property_alias="交付天数",
            data_type="int",
        )
    )
    await dbSession.commit()

    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=10",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["auto"] == 2

    rels = (
        await dbSession.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == "DOC-T10"
            )
        )
    ).scalars().all()
    assert {r.entity_key for r in rels} == {
        "Supplier", "Supplier.delivery_days",
    }

    # prompt 必须带词表（证明模型有依据选择别名）。
    joined = "\n".join(message.content for message in fake.calls[0])
    assert "Supplier（供应商）" in joined


async def test_unknown_alias_like_token_is_dropped(
    client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """别名也不是万能通行证：词表外的「像别名」的词同样丢弃。"""
    import app.services.document_relation_extraction_service as serviceModule

    monkeypatch.setattr(
        serviceModule,
        "createClient",
        lambda *args, **kwargs: _FakeClient(
            '{"relations": [{"entityType": "ONTOLOGY_CLASS", '
            '"entityKey": "供应商伙伴", "relationType": "CONTRACT", '
            '"confidence": 0.99, "reason": "编造"}]}'
        ),
    )
    await _seedPublishedCatalog(dbSession, catalogId=11)
    supplier = (
        await dbSession.execute(
            select(OntologyClass).where(OntologyClass.class_name == "Supplier")
        )
    ).scalar_one()
    supplier.class_alias = "供应商"
    await dbSession.commit()

    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=11",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"auto": 0, "pending": 0, "skipped": 0}
    assert (
        await dbSession.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == "DOC-T11"
            )
        )
    ).scalars().all() == []


# ---------------------------------------------------------------------------
# C2：总开关 + Token 计量
# ---------------------------------------------------------------------------


async def test_switch_off_skips_llm_entirely(
    client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """总开关关闭 ⇒ 不调 LLM、零计数。"""
    import app.services.document_relation_extraction_service as serviceModule

    fake = _FakeClient()
    monkeypatch.setattr(
        serviceModule, "createClient", lambda *args, **kwargs: fake
    )
    await _seedPublishedCatalog(dbSession, catalogId=12)
    dbSession.add(
        SystemConfig(key="DOCUMENT_RELATION_EXTRACT_ENABLED", value="false")
    )
    await dbSession.commit()

    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=12",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"auto": 0, "pending": 0, "skipped": 0}
    assert fake.calls == []


async def test_extraction_records_token_usage(
    client: AsyncClient, dbSession
) -> None:
    """每次 LLM 调用必须落 session_token_usage（核心约束 #3）。"""
    await _seedPublishedCatalog(dbSession, catalogId=13)
    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=13",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text

    usages = (
        await dbSession.execute(
            select(SessionTokenUsage).where(
                SessionTokenUsage.purpose == "document_relation_extract"
            )
        )
    ).scalars().all()
    assert len(usages) == 1
    assert usages[0].session_id == "document-relation-extract:13"
    assert usages[0].prompt_tokens == 10
    assert usages[0].completion_tokens == 20


# ---------------------------------------------------------------------------
# I3：发布批次指针优先（published_index_run_id）
# ---------------------------------------------------------------------------


async def test_blocks_come_from_published_index_run_pointer(
    client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """有批次指针 ⇒ 取指针 run 的块，而不是同版本另一个更新的 READY run。"""
    import app.services.document_relation_extraction_service as serviceModule

    fake = _FakeClient()
    monkeypatch.setattr(
        serviceModule, "createClient", lambda *args, **kwargs: fake
    )
    await _seedPublishedCatalog(dbSession, catalogId=14)
    versionId = (
        await dbSession.execute(
            select(DocumentParseRun.version_id).where(DocumentParseRun.run_no == 1)
        )
    ).scalar_one()

    pointerRun = DocumentParseRun(
        version_id=versionId,
        run_no=2,
        parser_name="test-parser",
        parser_config_hash="cfg-pointer",
        quality_status="READY",
    )
    decoyRun = DocumentParseRun(
        version_id=versionId,
        run_no=3,
        parser_name="test-parser",
        parser_config_hash="cfg-decoy",
        quality_status="READY",
    )
    dbSession.add_all([pointerRun, decoyRun])
    await dbSession.flush()
    dbSession.add_all([
        DocumentBlock(
            parse_run_id=pointerRun.id,
            block_no=1,
            block_id="b_pointer_1",
            block_type="text",
            text="POINTER-RUN-TEXT",
            original_text="POINTER-RUN-TEXT",
        ),
        DocumentBlock(
            parse_run_id=decoyRun.id,
            block_no=1,
            block_id="b_decoy_1",
            block_type="text",
            text="DECOY-NEWER-RUN-TEXT",
            original_text="DECOY-NEWER-RUN-TEXT",
        ),
    ])
    indexRun = DocumentIndexRun(
        version_id=versionId,
        parse_run_id=pointerRun.id,
        run_no=1,
        model_id="test-model",
        chunk_profile="test-profile",
        state="VERIFIED",
    )
    dbSession.add(indexRun)
    await dbSession.flush()
    catalog = await dbSession.get(DocumentCatalog, 14)
    catalog.published_index_run_id = indexRun.id
    await dbSession.commit()

    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=14",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text

    joined = "\n".join(message.content for message in fake.calls[0])
    assert "POINTER-RUN-TEXT" in joined
    assert "DECOY-NEWER-RUN-TEXT" not in joined


# ---------------------------------------------------------------------------
# 其它：空块、手动端点 503、复核并发
# ---------------------------------------------------------------------------


async def test_empty_blocks_skip_without_llm(
    client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """没有可用块 ⇒ 直接返回，不调 LLM（防模型凭空编造）。"""
    import app.services.document_relation_extraction_service as serviceModule

    fake = _FakeClient()
    monkeypatch.setattr(
        serviceModule, "createClient", lambda *args, **kwargs: fake
    )
    await _seedPublishedCatalog(dbSession, catalogId=15)
    await dbSession.execute(delete(DocumentBlock))
    await dbSession.commit()

    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=15",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"auto": 0, "pending": 0, "skipped": 0}
    assert fake.calls == []


class _RaisingClient:
    async def complete(self, *args, **kwargs):
        raise LlmClientError("provider 503")


async def test_manual_endpoint_returns_503_when_llm_fails(
    client: AsyncClient, dbSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """手动端点：LLM 调用失败 ⇒ 503（worker 侧仍由守卫吞掉）。"""
    import app.services.document_relation_extraction_service as serviceModule

    monkeypatch.setattr(
        serviceModule, "createClient", lambda *args, **kwargs: _RaisingClient()
    )
    await _seedPublishedCatalog(dbSession, catalogId=16)

    resp = await client.post(
        "/api/v1/document-relations-review/extract?catalogId=16",
        headers=AUTH,
        json={},
    )
    assert resp.status_code == 503, resp.text


async def test_concurrent_accept_writes_relation_once(
    client: AsyncClient, dbSession
) -> None:
    """并发复核：CAS 先抢状态，只有一个复核者能写生效关联。"""
    from app.infrastructure import database as dbModule
    from app.services.document_relation_extraction_service import (
        reviewRelationCandidate,
    )

    await _seedPublishedCatalog(dbSession, catalogId=17)
    candidate = DocumentEntityRelationCandidate(
        document_id="DOC-T17",
        entity_type="ONTOLOGY_CLASS",
        entity_key="DIM_SUPPLIER",
        relation_type="CONTRACT",
        confidence=0.6,
        status="PENDING",
    )
    dbSession.add(candidate)
    await dbSession.commit()
    candidateId = candidate.id

    factory = dbModule.getSessionFactory()

    async def review() -> object:
        async with factory() as session:
            return await reviewRelationCandidate(
                session,
                candidateId=candidateId,
                accept=True,
                reviewerId="admin",
            )

    results = await asyncio.gather(review(), review(), return_exceptions=True)
    successes = [r for r in results if not isinstance(r, Exception)]
    conflicts = [r for r in results if isinstance(r, ConflictError)]

    assert len(successes) == 1
    assert len(conflicts) == 1

    async with factory() as checkSession:
        rels = (
            await checkSession.execute(
                select(DocumentEntityRelation).where(
                    DocumentEntityRelation.document_id == "DOC-T17"
                )
            )
        ).scalars().all()
    assert len(rels) == 1
