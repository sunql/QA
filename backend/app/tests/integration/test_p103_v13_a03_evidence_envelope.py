"""P1-03.V1.3 A03.02：文档证据绑定 **资产 / 版本 / 片段 / 原件指针**（T05）。

任务书 A03.02 完成判据：

> T05 文档证据绑定资产、版本、片段、原件指针；PDF 保存页号、页框和坐标系，
> Excel 保存页签、单元格范围、图片哈希及引用锚点。SQL 留执行记录与指标版本。

覆盖：

1. 文档证据落库后 **asset_id / version_id / segment_id / original_pointer**
   四项齐全，且 payload 里带**信封契约**；
2. **PDF**：页号 + 页框 + 坐标系；
3. **Excel**：页签 + 单元格范围（行/列起止）；
4. **Excel 图片**：**图片哈希** + **引用锚点**；
5. **换版后旧证据仍指旧版**（回查目标不随发布指针漂移）；
6. **SQL 留执行记录与指标版本**（执行号 + 步骤号 + ``metric_version``）。

打桩形态：真实 PostgreSQL（迁移 0218）+ 真实模型行（catalog/version/run/block/graphic）。
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.wiki_models import Evidence
from app.services.claim_evidence_service import (
    BINDING_ROLE_SUPPORTS,
    bindClaimEvidence,
    buildClaimMap,
)
from app.services.document_evidence_service import (
    COORD_SYSTEM_PDF_NORMALIZED,
    EVIDENCE_ENVELOPE_CONTRACT,
    SOURCE_TYPE_DOCUMENT,
    persistDocumentEvidence,
    resolveEvidenceTarget,
    resolveLocatorForBlocks,
)
from app.services.evidence_record_service import (
    buildMetricResultPayload,
    buildSqlEvidencePayload,
    computeResultHash,
    persistMetricResultEvidence,
    persistSqlQueryEvidence,
)
from app.tests._p103_v13_a03_support import (
    CONTRACT_PDF_PAGE,
    DELIVERY_SHEET,
    DELIVERY_SHEET_RANGE,
    seedClaim,
    seedDocumentWithVersions,
)

pytestmark = pytest.mark.asyncio


async def _persistPdfEvidence(
    dbSession: AsyncSession, seeded: Any, *, executionId: uuid.UUID
) -> Evidence:
    """PDF（合同 v1）证据：定位符来自**真实块行**（页号/页框/坐标系）。"""
    locator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v1Id,
        parseRunId=seeded.v1RunId,
        blockIds=[seeded.v1BlockId],
    )
    return await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator=locator,
        parseRunId=seeded.v1RunId,
        content="合同付款条件条款正文。",
        contentHash="p" * 64,
        pageNumber=CONTRACT_PDF_PAGE,
        sectionName="付款条件",
        executionId=executionId,
        stepId="step-1",
    )


async def test_document_evidence_binds_asset_version_segment_and_pointer(
    dbSession: AsyncSession,
) -> None:
    """文档证据 ⇒ 资产 / 版本 / 片段 / 原件指针 四项齐全（+ 信封契约）。"""
    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)

    evidence = await _persistPdfEvidence(
        dbSession, seeded, executionId=executionId
    )

    assert evidence.source_type == SOURCE_TYPE_DOCUMENT
    assert evidence.asset_id == seeded.documentId
    assert evidence.version_id == seeded.v1Id
    assert evidence.segment_id == seeded.v1BlockId
    assert evidence.original_pointer == seeded.v1Pointer
    assert evidence.execution_id == executionId
    assert evidence.step_id == "step-1"

    envelope = evidence.payload["envelope"]
    assert envelope["contract"] == EVIDENCE_ENVELOPE_CONTRACT
    assert envelope["asset"]["assetId"] == seeded.documentId
    assert envelope["version"]["versionId"] == seeded.v1Id
    assert envelope["version"]["parseRunId"] == seeded.v1RunId
    assert envelope["segment"]["segmentId"] == seeded.v1BlockId
    assert envelope["original"]["pointer"] == seeded.v1Pointer


async def test_pdf_evidence_keeps_page_bbox_and_coordinate_system(
    dbSession: AsyncSession,
) -> None:
    """PDF 证据 ⇒ 页号 + 页框 + **坐标系**。"""
    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)

    evidence = await _persistPdfEvidence(
        dbSession, seeded, executionId=executionId
    )

    locator = evidence.locator
    assert locator["kind"] == "pdf"
    assert locator["page"] == CONTRACT_PDF_PAGE
    assert locator["bbox"] == [0.10, 0.20, 0.50, 0.40]
    assert locator["coordSystem"] == COORD_SYSTEM_PDF_NORMALIZED
    assert locator["blockIds"] == [seeded.v1BlockId]


async def test_excel_evidence_keeps_sheet_and_cell_range(
    dbSession: AsyncSession,
) -> None:
    """Excel 证据 ⇒ 页签 + 单元格范围（行/列起止）。"""
    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)

    locator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v2Id,
        parseRunId=seeded.v2RunId,
        blockIds=[seeded.v2BlockId],
    )
    evidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v2Id,
        segmentId=seeded.v2BlockId,
        originalPointer=seeded.v2Pointer,
        locator=locator,
        parseRunId=seeded.v2RunId,
        content="订单行 / 交期 / 订量 / 收货",
        contentHash="x" * 64,
        executionId=executionId,
    )

    assert evidence.locator["kind"] == "excel"
    assert evidence.locator["sheet"] == DELIVERY_SHEET
    assert evidence.locator["cellRange"] == DELIVERY_SHEET_RANGE
    assert evidence.locator["rowStart"] == 1
    assert evidence.locator["rowEnd"] == 3
    assert evidence.locator["colStart"] == 1
    assert evidence.locator["colEnd"] == 4


async def test_excel_image_evidence_keeps_image_hash_and_reference_anchor(
    dbSession: AsyncSession,
) -> None:
    """Excel 图片 ⇒ **图片哈希** + **引用锚点**（引用锚点 = object_id + 锚型）。"""
    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)

    locator = await resolveLocatorForBlocks(
        dbSession, versionId=seeded.v2Id, parseRunId=seeded.v2RunId
    )
    evidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v2Id,
        originalPointer=seeded.v2Pointer,
        locator=locator,
        parseRunId=seeded.v2RunId,
        executionId=executionId,
    )

    graphics = evidence.locator["graphics"]
    assert len(graphics) == 1
    graphic = graphics[0]
    assert graphic["kind"] == "excelImage"
    assert graphic["sheet"] == DELIVERY_SHEET
    assert graphic["cellRange"] == "F13"
    assert graphic["mediaSha256"] == "c" * 64
    assert graphic["anchor"]["objectId"] == "7"
    assert graphic["anchor"]["anchorType"] == "one_cell"


async def test_old_evidence_still_points_to_old_version_after_republish(
    dbSession: AsyncSession,
) -> None:
    """换版后：**旧证据仍指旧版**（回查目标不随发布指针漂移）。

    这是 A03.03「不能用最新版替换旧引用」的数据侧前提。
    """
    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = await _persistPdfEvidence(
        dbSession, seeded, executionId=executionId
    )

    # 发布指针已在 v2（夹具即如此）；再跑一遍「换版」⇒ 旧证据不受影响
    target = await resolveEvidenceTarget(dbSession, evidence)

    assert target.versionId == seeded.v1Id
    assert target.originalPointer == seeded.v1Pointer
    assert target.assetId == seeded.documentId
    assert target.segmentId == seeded.v1BlockId


async def test_document_evidence_can_be_bound_to_a_claim(
    dbSession: AsyncSession,
) -> None:
    """文档证据可绑到结论（规则结论 ⇒ 逐条证据可追溯）。"""
    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    claim = await seedClaim(dbSession)
    evidence = await _persistPdfEvidence(
        dbSession, seeded, executionId=executionId
    )

    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=evidence.id,
        role=BINDING_ROLE_SUPPORTS,
        executionId=executionId,
        stepId="step-1",
    )

    rows = await buildClaimMap(dbSession, executionId=executionId)
    assert len(rows) == 1
    row = rows[0]
    assert row["sourceType"] == SOURCE_TYPE_DOCUMENT
    assert row["versionId"] == seeded.v1Id
    assert row["segmentId"] == seeded.v1BlockId
    assert row["originalPointer"] == seeded.v1Pointer
    assert row["locator"]["kind"] == "pdf"


async def test_sql_evidence_keeps_execution_record_and_step(
    dbSession: AsyncSession,
) -> None:
    """SQL 证据 ⇒ 执行记录（执行号 + 步骤号）齐备。"""
    executionId = uuid.uuid4()
    rows = [{"org": "A", "units": 60}]
    payload = buildSqlEvidencePayload(
        sql="select sum(net_open) from po_line",
        resultHash=computeResultHash(rows),
        rowCount=len(rows),
        executionTimeMs=5,
        datasourceId=1,
    )

    await persistSqlQueryEvidence(
        payload=payload, sessionId=None, executionId=executionId, stepId="step-2"
    )

    stored = (
        (
            await dbSession.execute(
                select(Evidence).where(Evidence.execution_id == executionId)
            )
        )
        .scalars()
        .all()
    )
    assert len(stored) == 1
    assert stored[0].source_type == "SQL_QUERY"
    assert stored[0].execution_id == executionId
    assert stored[0].step_id == "step-2"
    assert stored[0].payload["result_hash"] == computeResultHash(rows)


async def test_metric_evidence_keeps_metric_version(
    dbSession: AsyncSession,
) -> None:
    """指标证据 ⇒ **指标版本**（口径可回溯）留档。"""
    executionId = uuid.uuid4()
    payload = buildMetricResultPayload(
        metricCode="overdue_units",
        metricName="逾期件数",
        confidence=0.9,
        period="2026-12-14",
        sampleValue=60,
        rowCount=1,
        resultHash="mh",
        calcTime="2026-12-14T00:00:00+00:00",
        datasourceId=1,
        metricVersion="v1.0",
        metricRevision=3,
    )

    await persistMetricResultEvidence(
        payload=payload, sessionId=None, executionId=executionId, stepId="step-1"
    )

    stored = (
        (
            await dbSession.execute(
                select(Evidence).where(Evidence.execution_id == executionId)
            )
        )
        .scalars()
        .all()
    )
    assert len(stored) == 1
    assert stored[0].source_type == "METRIC_RESULT"
    assert stored[0].payload["metric_version"] == "v1.0"
    assert stored[0].payload["metric_revision"] == 3
    assert stored[0].step_id == "step-1"


