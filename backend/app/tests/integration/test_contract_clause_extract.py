"""LLM 条款抽取管线（批 4a Task 4）：真实 PG + 注入假 LLM 客户端。

钉住七件事：

1. **只抽 CONTRACT**：非合同文档 ⇒ ``skipped=NOT_CONTRACT``，一次 LLM 都不调；
2. **只抽已发布版本**：``published_index_run_id`` 为空 ⇒ ``skipped=NOT_PUBLISHED``；
3. **幂等**：同版本重跑 ⇒ ``skipped=ALREADY_EXTRACTED``、候选数不变、LLM 只调一次；
4. **锚点幻觉拒绝**：blockIds 不在输入块集合 / pageNumber 与所引块页码不符 ⇒
   该条 rejected 且不落表，合法条目照常落表；
5. **字段齐全**：pageNumber / blockIds / versionId / evidence_refs / llm_model /
   extracted_by / status / content_hash；
6. **Token 记账**：成功与「回复解析失败」两种路径都写 ``session_token_usage``
   （purpose=contract_clause_extract，token/cost 与响应一致）；
7. **失败不阻塞管线**：守卫包装器吞异常返回 None；服务直调抛领域异常。

⚠️ 本文件不联网：所有 LLM 都由 ``_FakeLlm`` 注入。
"""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import func, select

from app.domain.contract_clause_models import ContractClauseCandidate
from app.domain.document_index_models import DocumentIndexRun
from app.domain.document_pipeline_models import (
    DocumentBlock,
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.exceptions import LlmClientError, ValidationError
from app.domain.models import DocumentCatalog, LlmConfig, SessionTokenUsage
from app.infrastructure import database as dbModule
from app.infrastructure.llm.base_client import LlmMessage, LlmResponse
from app.services.contract_clause_service import (
    EXTRACTION_MAX_TOKENS,
    MAX_PROMPT_BLOCKS,
    ContractClauseService,
    extractContractClauses,
    runContractClauseExtractionGuarded,
)
from app.services.document_parser import TextBlock
from app.services.document_parser_routing import RoutedParseResult
from app.workers import document_worker

_MODEL_NAME = "contract-fake-model"
_PROMPT_TOKENS = 100
_COMPLETION_TOKENS = 20
# 0.003/1k input + 0.006/1k output ⇒ 100*0.003/1000 + 20*0.006/1000
_EXPECTED_COST = Decimal("0.000420")


class _FakeLlm:
    """记录调用次数的最小 LLM 替身（可注入异常）。"""

    def __init__(
        self,
        content: str,
        *,
        error: Exception | None = None,
        modelName: str = _MODEL_NAME,
    ) -> None:
        self.content = content
        self.error = error
        self.modelName = modelName
        self.calls: list[list[LlmMessage]] = []
        self.kwargs: list[dict[str, Any]] = []

    async def complete(self, messages: list[LlmMessage], **kwargs: Any) -> LlmResponse:
        self.calls.append(messages)
        self.kwargs.append(kwargs)
        if self.error is not None:
            raise self.error
        return LlmResponse(
            content=self.content,
            modelName=self.modelName,
            promptTokens=_PROMPT_TOKENS,
            completionTokens=_COMPLETION_TOKENS,
            totalTokens=_PROMPT_TOKENS + _COMPLETION_TOKENS,
        )


def _clause(**overrides: Any) -> dict[str, Any]:
    clause: dict[str, Any] = {
        "clauseNo": "5.2",
        "clauseType": "payment",
        "title": "付款条款",
        "content": "买方应在验收后 30 日内支付货款。",
        "amount": "人民币 100 万元",
        "effectiveDate": "2026-01-01",
        "counterparty": "测试供应商",
        "contractNo": "HT-2026-1205-001",
        "confidence": 0.9,
        "blockIds": ["b_1_0001"],
        "pageNumber": 1,
    }
    clause.update(overrides)
    return clause


def _response(*clauses: dict[str, Any]) -> str:
    return json.dumps({"clauses": list(clauses)}, ensure_ascii=False)


class _WorkerFakeLlm(_FakeLlm):
    """Worker 钩子用替身：调用时先跑 ``onComplete``（用于断言调用顺序）。"""

    def __init__(self, content: str, *, onComplete: Any = None) -> None:
        super().__init__(content)
        self._onComplete = onComplete

    async def complete(self, messages: list[LlmMessage], **kwargs: Any) -> LlmResponse:
        if self._onComplete is not None:
            await self._onComplete()
        return await super().complete(messages, **kwargs)


def _stubWorkerPipeline(monkeypatch: pytest.MonkeyPatch, *, indexRunId: int) -> list[str]:
    """打桩 ``_executePipeline`` 的外部世界，只保留发布 → 抽取的顺序可观测。"""
    import app.services.document_index_publish_service as publishModule
    import app.services.document_index_service as indexModule
    import app.services.document_source_service as sourceModule
    import app.services.rag_service as ragModule

    order: list[str] = []

    async def fakeReadSource(storageUrl: str | None) -> bytes:
        return b"contract"

    async def fakeParse(content: bytes, mime: str, filename: str) -> RoutedParseResult:
        return RoutedParseResult(
            blocks=[
                TextBlock(
                    text="5.2 买方应在验收后 30 日内支付货款。",
                    page_number=1,
                    section_name=None,
                    paragraph_no=1,
                )
            ],
            perPage=[],
            engineUsed=None,
            fallbackUsed=False,
        )

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1, 0.2]

    async def fakeRunIndex(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"v2Status": "WRITTEN", "indexRunId": indexRunId}

    async def fakePublish(
        session_factory: Any,
        *,
        indexRunId: int,
        catalogId: int,
        deferPointer: bool = False,
    ) -> dict[str, Any]:
        order.append("publish")
        async with session_factory() as session:
            catalog = await session.get(DocumentCatalog, catalogId)
            assert catalog is not None
            if not deferPointer:
                catalog.published_index_run_id = indexRunId
            await session.commit()
        return {
            "state": "VERIFIED",
            "published": not deferPointer,
            "retired": [],
            "deferred": deferPointer,
        }

    async def fakePersistParseRun(*args: Any, **kwargs: Any) -> SimpleNamespace:
        return SimpleNamespace(id=999)

    async def noop(*args: Any, **kwargs: Any) -> None:
        return None

    async def fakeAdvance(*args: Any, **kwargs: Any) -> bool:
        return True

    async def fakeLease(*args: Any, **kwargs: Any) -> bool:
        return True

    monkeypatch.setattr(sourceModule, "readSourceBytes", fakeReadSource)
    monkeypatch.setattr("app.services.document_parser.parsePdfRouted", fakeParse)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    monkeypatch.setattr(indexModule, "runIndexForVersion", fakeRunIndex)
    monkeypatch.setattr(publishModule, "verifyAndPublishIndexRun", fakePublish)
    monkeypatch.setattr(document_worker, "_persistParseRun", fakePersistParseRun)
    monkeypatch.setattr(document_worker, "persistSpreadsheetGraphics", noop)
    monkeypatch.setattr(document_worker, "runWorkbookAssociation", noop)
    monkeypatch.setattr(document_worker, "advanceJobStage", fakeAdvance)
    monkeypatch.setattr(document_worker, "_assertLeaseHeld", fakeLease)
    return order


async def _seedLlmConfig(
    factory: Any,
    *,
    modelName: str = _MODEL_NAME,
    isActive: bool = True,
    maxInputTokens: int = 8000,
) -> int:
    async with factory() as session:
        config = LlmConfig(
            model_name=modelName,
            provider="openai",
            cost_per_1k_input=Decimal("0.003"),
            cost_per_1k_output=Decimal("0.006"),
            is_active=isActive,
            max_input_tokens=maxInputTokens,
        )
        session.add(config)
        await session.commit()
        return config.id


async def _seedDocument(
    factory: Any,
    *,
    documentId: str = "DOC-CLAUSE-EXTRACT",
    documentType: str = "CONTRACT",
    published: bool = True,
    withParseRun: bool = True,
    blocks: list[tuple[str, int | None, str]] | None = None,
    aiContextEnabled: bool = True,
    versionCreatedBy: str | None = None,
) -> SimpleNamespace:
    """直插 catalog/version/parse_run/blocks/index_run（真实 PG）。"""
    blockSpecs = blocks or [
        ("b_1_0001", 1, "5.2 买方应在验收后 30 日内支付货款。"),
        ("b_1_0002", 2, "6.1 卖方应在合同签署后交付全部货物。"),
    ]
    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=documentId,
            document_name=f"{documentId}.pdf",
            document_type=documentType,
            ai_context_enabled=aiContextEnabled,
        )
        session.add(catalog)
        await session.flush()

        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label="v1.0",
            source_key=f"s3://qa-knowledge-sources/{documentId}.pdf",
            status="PUBLISHED",
            created_by=versionCreatedBy,
        )
        session.add(version)
        await session.flush()

        parseRun = DocumentParseRun(
            version_id=version.id,
            run_no=1,
            parser_name="contract-clause-test",
            parser_config_hash="contract-clause-test-hash",
            quality_status="READY",
            block_count=len(blockSpecs),
        )
        session.add(parseRun)
        await session.flush()

        session.add_all(
            [
                DocumentBlock(
                    parse_run_id=parseRun.id,
                    block_no=position,
                    block_id=blockId,
                    block_type="text",
                    text=text,
                    original_text=text,
                    locator={"page": page, "paragraphNo": position},
                )
                for position, (blockId, page, text) in enumerate(blockSpecs, start=1)
            ]
        )

        indexRun = DocumentIndexRun(
            version_id=version.id,
            parse_run_id=parseRun.id if withParseRun else None,
            run_no=1,
            model_id="contract-clause-test",
            chunk_profile="contract-clause-test",
            expected_count=1,
            written_count=1,
            state="VERIFIED",
        )
        session.add(indexRun)
        await session.flush()

        if published:
            catalog.published_index_run_id = indexRun.id

        await session.commit()
        return SimpleNamespace(
            catalogId=catalog.id,
            versionId=version.id,
            parseRunId=parseRun.id,
            indexRunId=indexRun.id,
            documentId=documentId,
        )


@pytest.fixture
def factory(client: Any) -> Any:
    """真实 PG（client 夹具负责 TRUNCATE + 引擎替换）。"""
    return dbModule.getSessionFactory()


async def _candidates(factory: Any, versionId: int) -> list[ContractClauseCandidate]:
    async with factory() as session:
        return list(
            (
                await session.execute(
                    select(ContractClauseCandidate)
                    .where(ContractClauseCandidate.version_id == versionId)
                    .order_by(ContractClauseCandidate.id)
                )
            )
            .scalars()
            .all()
        )


# ---------------------------------------------------------------------------
# 前置守卫
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_non_contract_document_is_skipped_without_llm_call(client: Any, factory: Any) -> None:
    """非 CONTRACT ⇒ skipped=NOT_CONTRACT，LLM 调用 0 次。"""
    doc = await _seedDocument(factory, documentType="SOP")
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause()))

    result = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert result == {"extracted": 0, "rejected": 0, "skipped": "NOT_CONTRACT"}
    assert fake.calls == []
    assert await _candidates(factory, doc.versionId) == []


@pytest.mark.integration
async def test_unpublished_document_is_skipped(client: Any, factory: Any) -> None:
    """published_index_run_id 为空 ⇒ skipped=NOT_PUBLISHED，LLM 调用 0 次。"""
    doc = await _seedDocument(factory, published=False)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause()))

    result = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert result == {"extracted": 0, "rejected": 0, "skipped": "NOT_PUBLISHED"}
    assert fake.calls == []
    assert await _candidates(factory, doc.versionId) == []


@pytest.mark.integration
async def test_sentinel_index_run_is_skipped_as_no_parse_run(client: Any, factory: Any) -> None:
    """索引批次 parse_run 为哨兵（NULL）⇒ skipped=NO_PARSE_RUN，LLM 0 次。"""
    doc = await _seedDocument(factory, withParseRun=False)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause()))

    result = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert result == {"extracted": 0, "rejected": 0, "skipped": "NO_PARSE_RUN"}
    assert fake.calls == []


# ---------------------------------------------------------------------------
# 幂等
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_same_version_rerun_is_idempotent(client: Any, factory: Any) -> None:
    """同版本重跑 ⇒ ALREADY_EXTRACTED、候选数不变、LLM 仍只调一次。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause()))

    first = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)
    assert first == {"extracted": 1, "rejected": 0, "skipped": None}
    countAfterFirst = len(await _candidates(factory, doc.versionId))

    second = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert second == {"extracted": 0, "rejected": 0, "skipped": "ALREADY_EXTRACTED"}
    assert len(fake.calls) == 1, "同版本已抽过 ⇒ 绝不重复调模型（钱）"
    assert len(await _candidates(factory, doc.versionId)) == countAfterFirst


# ---------------------------------------------------------------------------
# 锚点校验
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_hallucinated_and_mismatched_anchors_are_rejected(client: Any, factory: Any) -> None:
    """幻觉 blockIds / 页码不符 ⇒ 该条 rejected 不落表；合法条照常落表。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    valid = _clause(clauseNo="5.2", blockIds=["b_1_0001"], pageNumber=1)
    hallucinated = _clause(clauseNo="9.9", blockIds=["b_9_9999"], pageNumber=1)
    mismatched = _clause(clauseNo="7.1", blockIds=["b_1_0002"], pageNumber=1)
    fake = _FakeLlm(_response(valid, hallucinated, mismatched))

    result = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert result == {"extracted": 1, "rejected": 2, "skipped": None}
    rows = await _candidates(factory, doc.versionId)
    assert [row.clause_no for row in rows] == ["5.2"], "只允许锚点合法的条目落表"
    assert rows[0].block_ids == ["b_1_0001"]
    assert rows[0].page_number == 1


@pytest.mark.integration
async def test_no_page_blocks_land_with_null_page_and_needs_evidence(client: Any, factory: Any) -> None:
    """DOCX/XLSX 形态（所引块全无页码）⇒ 接受锚点、page_number NULL、待核对。

    LLM 即便自报 pageNumber=1，后端也必须以输入块为准落 NULL（页码不可信）。
    """
    doc = await _seedDocument(factory, blocks=[("b_docx_0001", None, "5.2 买方应在验收后 30 日内支付货款。")])
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause(blockIds=["b_docx_0001"], pageNumber=1)))

    result = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert result == {"extracted": 1, "rejected": 0, "skipped": None}
    [row] = await _candidates(factory, doc.versionId)
    assert row.page_number is None, "所引块全无页码 ⇒ 不得采信 LLM 自报页码"
    assert row.status == "NEEDS_EVIDENCE", "锚点不完整（缺页）⇒ 强制人工核对"
    assert row.block_ids == ["b_docx_0001"]
    assert row.evidence_refs[0]["pageNumber"] is None


@pytest.mark.integration
async def test_page_bearing_blocks_still_reject_forged_page(client: Any, factory: Any) -> None:
    """回归：所引块**有**页码时，伪造页码仍 rejected（缺页放行不得放宽有页校验）。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause(blockIds=["b_1_0001"], pageNumber=2)))

    result = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert result == {"extracted": 0, "rejected": 1, "skipped": None}
    assert await _candidates(factory, doc.versionId) == []


@pytest.mark.integration
async def test_non_object_clause_element_is_rejected_not_batch_failure(client: Any, factory: Any) -> None:
    """clauses 中非对象元素 ⇒ 只丢该条（不再是整批 ClauseFormatError）。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(json.dumps({"clauses": ["oops", _clause()]}, ensure_ascii=False))

    result = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert result == {"extracted": 1, "rejected": 1, "skipped": None}
    rows = await _candidates(factory, doc.versionId)
    assert [row.clause_no for row in rows] == ["5.2"]


@pytest.mark.integration
@pytest.mark.parametrize("clauseType", [["payment"], {"kind": "payment"}])
async def test_non_string_clause_type_is_rejected_not_type_error(
    client: Any, factory: Any, clauseType: Any
) -> None:
    """非字符串 clauseType（list/dict 不可哈希）⇒ 该条 rejected，不得裸露 TypeError。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause(clauseType=clauseType), _clause(clauseNo="6.1")))

    result = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert result == {"extracted": 1, "rejected": 1, "skipped": None}
    rows = await _candidates(factory, doc.versionId)
    assert [row.clause_no for row in rows] == ["6.1"]


@pytest.mark.integration
@pytest.mark.parametrize("confidence", [None, 1.5, "0.9"])
async def test_invalid_confidence_lands_as_needs_evidence_without_out_of_range_value(
    client: Any, factory: Any, confidence: Any
) -> None:
    """confidence 缺失/越界/非数字 ⇒ NEEDS_EVIDENCE 且落库值不越界（None）。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause(confidence=confidence)))

    result = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert result == {"extracted": 1, "rejected": 0, "skipped": None}
    [row] = await _candidates(factory, doc.versionId)
    assert row.status == "NEEDS_EVIDENCE"
    assert row.confidence is None, "越界/非数字值不得落库（DB CHECK 只允许 [0,1]）"


@pytest.mark.integration
async def test_missing_confidence_key_lands_as_needs_evidence(client: Any, factory: Any) -> None:
    """confidence 键缺失（不是 null）⇒ 同样 NEEDS_EVIDENCE。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    clause = _clause()
    del clause["confidence"]
    fake = _FakeLlm(_response(clause))

    result = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert result == {"extracted": 1, "rejected": 0, "skipped": None}
    [row] = await _candidates(factory, doc.versionId)
    assert row.status == "NEEDS_EVIDENCE"
    assert row.confidence is None


# ---------------------------------------------------------------------------
# Worker 钩子：发布之后才抽取
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_worker_hook_runs_extraction_after_publish_for_contract(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CONTRACT + 已发布 ⇒ 抽取恰一次，且发生在发布**之后**。"""
    doc = await _seedDocument(factory, published=False, documentType="CONTRACT")
    await _seedLlmConfig(factory)
    order = _stubWorkerPipeline(monkeypatch, indexRunId=doc.indexRunId)

    async def assertPublishedThenRecord() -> None:
        async with factory() as session:
            catalog = await session.get(DocumentCatalog, doc.catalogId)
            assert catalog is not None
            assert catalog.published_index_run_id == doc.indexRunId, (
                "钩子必须在发布链把指针写入之后才执行（否则本断言失败）"
            )
        order.append("extract")

    fake = _WorkerFakeLlm(_response(_clause()), onComplete=assertPublishedThenRecord)
    monkeypatch.setattr(ContractClauseService, "_createClient", lambda self, config: fake)

    await document_worker._executePipeline(
        factory, catalogId=doc.catalogId, jobId=1, leaseToken="lease-token"
    )

    assert order == ["publish", "extract"], "顺序必须是先发布、后抽取"
    assert len(fake.calls) == 1
    assert len(await _candidates(factory, doc.versionId)) == 1


@pytest.mark.integration
async def test_worker_hook_does_not_extract_non_contract_document(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """非 CONTRACT 即便已发布 ⇒ 抽取 0 次（钩子被调用但服务内跳过）。"""
    doc = await _seedDocument(factory, published=False, documentType="SOP")
    await _seedLlmConfig(factory)
    order = _stubWorkerPipeline(monkeypatch, indexRunId=doc.indexRunId)

    async def recordExtract() -> None:
        order.append("extract")

    fake = _WorkerFakeLlm(_response(_clause()), onComplete=recordExtract)
    monkeypatch.setattr(ContractClauseService, "_createClient", lambda self, config: fake)

    await document_worker._executePipeline(
        factory, catalogId=doc.catalogId, jobId=1, leaseToken="lease-token"
    )

    assert order == ["publish"]
    assert fake.calls == []
    assert await _candidates(factory, doc.versionId) == []


# ---------------------------------------------------------------------------
# 落表字段 + 低置信
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_successful_extraction_persists_full_anchored_candidate(client: Any, factory: Any) -> None:
    """成功抽取 ⇒ 候选字段齐全（锚点/证据/模型/抽取人/状态/hash）。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause()))

    result = await extractContractClauses(
        factory,
        catalogId=doc.catalogId,
        llmClient=fake,
        modelId=modelId,
        extractedBy="user:reviewer-trigger",
    )

    assert result == {"extracted": 1, "rejected": 0, "skipped": None}
    [row] = await _candidates(factory, doc.versionId)

    assert row.status == "CANDIDATE"
    assert row.clause_no == "5.2"
    assert row.clause_type == "payment"
    assert row.title == "付款条款"
    assert row.content
    assert row.amount == "人民币 100 万元"
    assert row.effective_date == "2026-01-01"
    assert row.counterparty == "测试供应商"
    assert row.contract_no == "HT-2026-1205-001"
    assert row.version_id == doc.versionId
    assert row.page_number == 1
    assert row.block_ids == ["b_1_0001"]
    assert row.confidence == pytest.approx(0.9)
    assert row.llm_model == _MODEL_NAME
    assert row.extracted_by == "user:reviewer-trigger"
    assert fake.kwargs[0]["maxTokens"] == EXTRACTION_MAX_TOKENS, (
        "抽取必须显式限制输出 token（防用户触发的无限花费）"
    )
    assert len(row.content_hash) == 64
    int(row.content_hash, 16)  # 合法 SHA-256 hex
    assert row.evidence_refs == [
        {
            "documentId": doc.documentId,
            "versionId": doc.versionId,
            "parseRunId": doc.parseRunId,
            "pageNumber": 1,
            "blockIds": ["b_1_0001"],
        }
    ]


@pytest.mark.integration
async def test_missing_contract_no_lands_as_null(client: Any, factory: Any) -> None:
    """LLM 未返回 contractNo（老 prompt / 合同无编号）⇒ 落库 NULL，不猜。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    clause = _clause()
    del clause["contractNo"]
    fake = _FakeLlm(_response(clause))

    result = await extractContractClauses(
        factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId
    )

    assert result == {"extracted": 1, "rejected": 0, "skipped": None}
    [row] = await _candidates(factory, doc.versionId)
    assert row.contract_no is None


@pytest.mark.integration
async def test_low_confidence_clause_lands_as_needs_evidence(client: Any, factory: Any) -> None:
    """低置信（低于阈值）但锚点合法 ⇒ 落 NEEDS_EVIDENCE，不丢弃。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause(confidence=0.2)))

    result = await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    assert result == {"extracted": 1, "rejected": 0, "skipped": None}
    [row] = await _candidates(factory, doc.versionId)
    assert row.status == "NEEDS_EVIDENCE"
    assert row.confidence == pytest.approx(0.2)
    assert row.evidence_refs, "证据非空约束必须满足"


# ---------------------------------------------------------------------------
# Token 记账
# ---------------------------------------------------------------------------


async def _usageRows(factory: Any, catalogId: int) -> list[SessionTokenUsage]:
    async with factory() as session:
        return list(
            (
                await session.execute(
                    select(SessionTokenUsage).where(
                        SessionTokenUsage.session_id == f"contract-extract:{catalogId}",
                        SessionTokenUsage.purpose == "contract_clause_extract",
                    )
                )
            )
            .scalars()
            .all()
        )


@pytest.mark.integration
async def test_token_usage_recorded_for_successful_call(client: Any, factory: Any) -> None:
    """成功调用 ⇒ session_token_usage 有 purpose=contract_clause_extract 的行。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause()))

    await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    [usage] = await _usageRows(factory, doc.catalogId)
    assert usage.session_id == f"contract-extract:{doc.catalogId}"
    assert usage.model_config_id == modelId
    assert usage.model_name == _MODEL_NAME
    assert usage.prompt_tokens == _PROMPT_TOKENS
    assert usage.completion_tokens == _COMPLETION_TOKENS
    assert usage.total_tokens == _PROMPT_TOKENS + _COMPLETION_TOKENS
    assert Decimal(usage.cost) == _EXPECTED_COST
    assert usage.cost_source == "measured"


@pytest.mark.integration
async def test_token_usage_recorded_even_when_response_is_unparseable(client: Any, factory: Any) -> None:
    """回复整批坏 ⇒ 抛 ValidationError，但钱已花 ⇒ 仍必须先记账。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm("这不是 JSON")

    with pytest.raises(ValidationError):
        await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    [usage] = await _usageRows(factory, doc.catalogId)
    assert usage.prompt_tokens == _PROMPT_TOKENS
    assert usage.completion_tokens == _COMPLETION_TOKENS
    assert await _candidates(factory, doc.versionId) == []


# ---------------------------------------------------------------------------
# 失败语义
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_llm_error_raises_in_service_but_not_in_worker_guard(client: Any, factory: Any) -> None:
    """服务直调抛领域异常；Worker 守卫包装器吞异常返回 None（管线不死）。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(), error=RuntimeError("provider down"))

    with pytest.raises(LlmClientError):
        await extractContractClauses(factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId)

    guarded = await runContractClauseExtractionGuarded(
        factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId
    )
    assert guarded is None, "守卫包装器必须吞异常（发布管线不因抽取失败而死）"
    # 失败路径不产生候选
    async with factory() as session:
        count = (
            await session.execute(select(func.count()).select_from(ContractClauseCandidate))
        ).scalar_one()
    assert count == 0


# ---------------------------------------------------------------------------
# 终审修复：四眼来源 / AI 上下文闸 / prompt 有界 / 模型可用性
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_extracted_by_comes_from_version_creator(client: Any, factory: Any) -> None:
    """I-1：extracted_by = 抽取版本行的 document_version.created_by。"""
    doc = await _seedDocument(factory, versionCreatedBy="alice")
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause()))

    await extractContractClauses(
        factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId
    )

    [row] = await _candidates(factory, doc.versionId)
    assert row.extracted_by == "alice", "四眼输入必须取真实上传人，否则永远等于 system"


@pytest.mark.integration
async def test_extracted_by_falls_back_to_system(client: Any, factory: Any) -> None:
    """I-1：版本无 created_by ⇒ 回落 system:document-worker。"""
    doc = await _seedDocument(factory)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause()))

    await extractContractClauses(
        factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId
    )

    [row] = await _candidates(factory, doc.versionId)
    assert row.extracted_by == "system:document-worker"


@pytest.mark.integration
async def test_ai_context_disabled_skips_without_llm_call(
    client: Any, factory: Any
) -> None:
    """I-6：ai_context_enabled=False ⇒ 不调 LLM（数据出境闸）。"""
    doc = await _seedDocument(factory, aiContextEnabled=False)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause()))

    result = await extractContractClauses(
        factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId
    )

    assert result == {"extracted": 0, "rejected": 0, "skipped": "AI_CONTEXT_DISABLED"}
    assert fake.calls == []
    assert await _candidates(factory, doc.versionId) == []


@pytest.mark.integration
async def test_too_many_blocks_skips_without_llm_call(client: Any, factory: Any) -> None:
    """I-4：块数超 MAX_PROMPT_BLOCKS ⇒ skipped=PROMPT_TOO_LARGE，0 次调用。"""
    blocks = [
        (f"b_1_{index:04d}", 1, f"第{index}条 内容。")
        for index in range(MAX_PROMPT_BLOCKS + 1)
    ]
    doc = await _seedDocument(factory, blocks=blocks)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause()))

    result = await extractContractClauses(
        factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId
    )

    assert result == {"extracted": 0, "rejected": 0, "skipped": "PROMPT_TOO_LARGE"}
    assert fake.calls == []


@pytest.mark.integration
async def test_too_many_prompt_chars_skips_without_llm_call(
    client: Any, factory: Any
) -> None:
    """I-4：总字符超 MAX_PROMPT_CHARS ⇒ skipped=PROMPT_TOO_LARGE，0 次调用。"""
    # 每块 4000 字（buildClauseBlockFacts 的单块截断上限）× 20 = 80000 > 60000
    blocks = [
        (f"b_1_{index:04d}", 1, "x" * 4000) for index in range(20)
    ]
    doc = await _seedDocument(factory, blocks=blocks)
    modelId = await _seedLlmConfig(factory)
    fake = _FakeLlm(_response(_clause()))

    result = await extractContractClauses(
        factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId
    )

    assert result == {"extracted": 0, "rejected": 0, "skipped": "PROMPT_TOO_LARGE"}
    assert fake.calls == []


@pytest.mark.integration
async def test_prompt_estimate_over_model_max_input_skips(
    client: Any, factory: Any
) -> None:
    """I-4：估算 token 超 LlmConfig.max_input_tokens ⇒ 跳过，0 次调用。"""
    doc = await _seedDocument(
        factory, blocks=[("b_1_0001", 1, "x" * 300)]
    )
    modelId = await _seedLlmConfig(factory, maxInputTokens=10)
    fake = _FakeLlm(_response(_clause()))

    result = await extractContractClauses(
        factory, catalogId=doc.catalogId, llmClient=fake, modelId=modelId
    )

    assert result == {"extracted": 0, "rejected": 0, "skipped": "PROMPT_TOO_LARGE"}
    assert fake.calls == []


@pytest.mark.integration
async def test_unavailable_lower_id_config_falls_through_to_next(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I-5：id 小的配置无 key ⇒ 继续尝试 id 大的可用配置。"""
    doc = await _seedDocument(factory)
    badId = await _seedLlmConfig(factory, modelName="contract-bad-model")
    await _seedLlmConfig(factory, modelName="contract-good-model")
    fake = _FakeLlm(_response(_clause()), modelName="contract-good-model")

    def fakeCreate(self: Any, config: Any) -> Any:
        if config.id == badId:
            raise LlmClientError("no key")
        return fake

    monkeypatch.setattr(ContractClauseService, "_createClient", fakeCreate)

    result = await extractContractClauses(
        factory, catalogId=doc.catalogId, modelId=None
    )

    assert result == {"extracted": 1, "rejected": 0, "skipped": None}
    assert fake.calls, "必须落到可用配置，而不是静默空页"


@pytest.mark.integration
async def test_all_configs_unavailable_raises_and_guard_swallows(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I-5：全部 active 配置不可用 ⇒ 服务抛 LlmClientError，守卫吞成 None。"""
    doc = await _seedDocument(factory)
    await _seedLlmConfig(factory, modelName="contract-unavailable-1")
    await _seedLlmConfig(factory, modelName="contract-unavailable-2")

    def fakeCreate(self: Any, config: Any) -> Any:
        raise LlmClientError("no key")

    monkeypatch.setattr(ContractClauseService, "_createClient", fakeCreate)

    with pytest.raises(LlmClientError):
        await extractContractClauses(factory, catalogId=doc.catalogId)

    guarded = await runContractClauseExtractionGuarded(
        factory, catalogId=doc.catalogId
    )
    assert guarded is None, "守卫仍须吞异常（发布管线不因抽取失败而死）"
