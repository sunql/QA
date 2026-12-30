"""C03 · 知识证据的引用位置与版本契约（真实 PostgreSQL）。

覆盖 O-5（文档级 vs 页级）与 O-10（换版定位）在**生产文档检索证据**上的闭环：

1. v2 命中（带 ``version_id`` / ``parse_run_id`` / ``block_ids`` / 页码）⇒
   ``KnowledgeEvidence.read`` 的 ``ref`` 是**页级**锚点（``DOC#p3``），
   ``sourceRef`` 回填 ``page`` / ``chunkId`` / ``versionId`` / ``parseRunId`` /
   ``blockIds``；
2. **换版不漂移**：旧版本证据的版本维度不变，按它解析定位符仍是旧版页码；
   新检索命中新版（Excel 单元格）⇒ 指向新版 sheet + 单元格；
3. 过期 / 撤权（catalog 非 ACTIVE）⇒ 证据为空（零泄漏）。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import DocumentCatalog
from app.services.document_evidence_service import resolveLocatorForBlocks
from app.services.knowledge.document_search import searchProcurementDocuments
from app.tests._p103_v13_a03_support import (
    CONTRACT_PDF_PAGE,
    DELIVERY_SHEET,
    DELIVERY_SHEET_RANGE,
    DOC_ID,
    V1_BLOCK_ID,
    V2_BLOCK_ID,
    seedDocumentWithVersions,
)

pytestmark = pytest.mark.asyncio

_USER = CurrentUser(
    userId="c03-user",
    tenantId="default",
    roles=("admin",),
    departments=(),
    dbUserId=None,
)


def _hit(
    *,
    versionId: int,
    parseRunId: int,
    blockId: str,
    chunkId: str,
    text: str,
    page: int | None,
) -> dict[str, Any]:
    """一条 v2 形态命中（字段名与 ``searchDocumentChunksV2`` 契约一致）。"""
    return {
        "document_id": DOC_ID,
        "version_id": versionId,
        "parse_run_id": parseRunId,
        "block_ids": blockId,
        "chunk_id": chunkId,
        "chunk_text": text,
        "chunk_sequence": 0,
        "distance": 0.1,
        "score": 0.9,
        "document_name": "合同与送货表",
        "page_number": page,
    }


def _stub(hits: list[dict[str, Any]]):
    async def _search(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return list(hits)

    return _search


async def test_evidencePinsPageAndVersion_thenVersionChangeDoesNotDrift(
    dbSession: AsyncSession,
) -> None:
    seeded = await seedDocumentWithVersions(dbSession, documentId=DOC_ID)

    v1Hit = _hit(
        versionId=seeded.v1Id,
        parseRunId=seeded.v1RunId,
        blockId=seeded.v1BlockId,
        chunkId="chunk-v1-p3",
        text="第三页：合同付款条件条款正文。",
        page=CONTRACT_PDF_PAGE,
    )
    evidences = await searchProcurementDocuments(
        dbSession,
        _USER,
        query="合同付款条件",
        searchFn=_stub([v1Hit]),
        visibleEntityTypes=[],
    )
    assert len(evidences) == 1
    evidence = evidences[0]
    assert evidence.ref == f"{DOC_ID}#p{CONTRACT_PDF_PAGE}"
    ref = evidence.source_ref
    assert ref is not None
    assert ref.page == CONTRACT_PDF_PAGE and ref.chunk_id == "chunk-v1-p3"
    assert ref.version_id == seeded.v1Id and ref.parse_run_id == seeded.v1RunId
    assert ref.block_ids == (V1_BLOCK_ID,)

    v1Locator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v1Id,
        parseRunId=seeded.v1RunId,
        blockIds=list(ref.block_ids),
    )
    assert v1Locator["page"] == CONTRACT_PDF_PAGE
    assert v1Locator["kind"] == "pdf"

    # 换版：新检索命中 v2（Excel 单元格，无页码 ⇒ 文档级 ref，不猜页）
    v2Hit = _hit(
        versionId=seeded.v2Id,
        parseRunId=seeded.v2RunId,
        blockId=V2_BLOCK_ID,
        chunkId="chunk-v2-sheet",
        text="订单行 / 交期 / 订量 / 收货",
        page=None,
    )
    newEvidences = await searchProcurementDocuments(
        dbSession,
        _USER,
        query="送货表",
        searchFn=_stub([v2Hit]),
        visibleEntityTypes=[],
    )
    assert len(newEvidences) == 1
    newEvidence = newEvidences[0]
    assert newEvidence.ref == DOC_ID, "无页码 ⇒ 文档级，不猜页"
    newRef = newEvidence.source_ref
    assert newRef is not None
    assert newRef.version_id == seeded.v2Id and newRef.page is None

    v2Locator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v2Id,
        parseRunId=seeded.v2RunId,
        blockIds=list(newRef.block_ids),
    )
    assert v2Locator["kind"] == "excel"
    assert v2Locator["sheet"] == DELIVERY_SHEET
    assert v2Locator["cellRange"] == DELIVERY_SHEET_RANGE

    # 旧证据仍指向旧版本（换版不漂移）
    again = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v1Id,
        parseRunId=seeded.v1RunId,
        blockIds=list(ref.block_ids),
    )
    assert again["page"] == CONTRACT_PDF_PAGE and again["kind"] == "pdf"


async def test_expiredDocumentYieldsNoEvidence(
    dbSession: AsyncSession,
) -> None:
    """撤权/过期（catalog 非 ACTIVE）⇒ 不返回任何证据（零泄漏）。"""
    seeded = await seedDocumentWithVersions(dbSession, documentId=DOC_ID)
    catalog = await dbSession.get(DocumentCatalog, seeded.catalogId)
    assert catalog is not None
    catalog.status = "EXPIRED"
    await dbSession.commit()

    hit = _hit(
        versionId=seeded.v1Id,
        parseRunId=seeded.v1RunId,
        blockId=seeded.v1BlockId,
        chunkId="chunk-v1-p3",
        text="第三页：合同付款条件条款正文。",
        page=CONTRACT_PDF_PAGE,
    )
    assert (
        await searchProcurementDocuments(
            dbSession,
            _USER,
            query="合同付款条件",
            searchFn=_stub([hit]),
            visibleEntityTypes=[],
        )
        == []
    )
