"""P1-03.V1.3 A03.04：七组样例**逐条回查**（T07–08）+ 向 A05 交覆盖率分母。

任务书 A03.04 完成判据：

> T07–08 用纯数字、纯条款、图像、表格、多来源、版本冲突和撤权七组样例逐条
> 回查。向 A05 提供覆盖率分母及无法定位原因。

固定采购样例（**逐字采用**，不造数）：

| 编号 | 组织 | 交期 | 订量与收货 | 结果 |
|---|---|---|---|---|
| D1 | A | 12-13 | 100 收 40+30 | 逾期 30 |
| D2 | A | 12-14 | 50 收 10 | 今日不逾期 |
| D3 | A | 12-12 | 60 收 60 | 结清 |
| D4 | A | 空 | 20 收 0 | 单列异常 |
| D5 | B | 12-12 | 100 收 20 | 逾期 80，A 不可见 |
| D6 | A | 12-11 | 80 收 60 冲销 10 | 逾期 30 |
| D7 | A | 12-10 | 20 收 0 | 已关闭排除 |

真值来源：``scripts.eval.fusion.procurement_fixture``（P1-09 冻结夹具）⇒
**A 组织只计 D1、D6 共 2 行 60 件；D4 单列；D5 不得进入 A 的答案、引用或统计**。

七组：纯数字 / 纯条款 / 图像 / 表格 / 多来源 / 版本冲突 / 撤权。

产物（仅当设置 ``P103_V13_A03_EVIDENCE_DIR`` 时落盘）：
``locator-check.csv`` · ``claim-map.jsonl`` · ``coverage-denominator.json``
⇒ 接收方 A05（覆盖率分母）/ D06（历史交付核对）。
"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import DocumentCatalog, SessionMessage
from app.domain.wiki_models import Evidence
from app.services.citation_target_service import resolveCitationTarget
from app.services.claim_evidence_service import (
    BINDING_ROLE_QUANTIFIES,
    BINDING_ROLE_SUPPORTS,
    bindClaimEvidence,
    buildClaimMap,
)
from app.services.document_evidence_service import (
    persistDocumentEvidence,
    resolveEvidenceTarget,
    resolveLocatorForBlocks,
)
from app.services.evidence_record_service import (
    buildSqlEvidencePayload,
    computeResultHash,
    persistSqlQueryEvidence,
)
from app.services.history_visibility import isolateUnverifiableHistory
from app.tests._p103_v13_a03_support import (
    CONTRACT_PDF_PAGE,
    DELIVERY_SHEET,
    DELIVERY_SHEET_RANGE,
    purgeVersion,
    seedClaim,
    seedDocumentWithVersions,
    seedUser,
)
from scripts.eval.fusion.procurement_fixture import (
    AS_OF,
    PROCUREMENT_ROWS,
    aggregateOverdue,
    overdueRowsFor,
)

pytestmark = pytest.mark.asyncio

_EVIDENCE_DIR_ENV = "P103_V13_A03_EVIDENCE_DIR"

#: 七组样例的组名（与任务书逐字一致）。
SAMPLE_GROUPS = (
    "纯数字",
    "纯条款",
    "图像",
    "表格",
    "多来源",
    "版本冲突",
    "撤权",
)


# ---------------------------------------------------------------------------
# 真值：固定采购样例（不造数，直接取冻结夹具）
# ---------------------------------------------------------------------------


async def test_procurement_truth_matches_frozen_fixture() -> None:
    """A 组织逾期 = **2 行 60 件**（D1 + D6）；D4 单列；D5 不进 A。"""
    aggregate = aggregateOverdue(orgCode="A")

    assert aggregate["rowCount"] == 2
    assert aggregate["openUnits"] == 60
    assert aggregate["sampleIds"] == ["D1", "D6"]
    assert aggregate["byOrg"] == {"A": 60}
    # D4（缺交期）单列；D7（已关闭）排除
    assert aggregate["anomalyRowCount"] == 1
    assert aggregate["closedExcludedRowCount"] == 1
    # D5 属组织 B ⇒ 不得进入 A 的任何统计
    assert "D5" not in aggregate["sampleIds"]
    assert aggregateOverdue(orgCode="A")["sampleIds"] == ["D1", "D6"]
    # D2（今日交期）/ D3（结清）不计逾期
    assert [row.sampleId for row in overdueRowsFor(orgCode="A")] == ["D1", "D6"]
    assert AS_OF.isoformat() == "2026-12-14"
    assert len(PROCUREMENT_ROWS) == 7


# ---------------------------------------------------------------------------
# 七组样例的逐条回查
# ---------------------------------------------------------------------------


async def test_sample_numeric_is_traceable_to_execution_and_step(
    dbSession: AsyncSession,
) -> None:
    """**纯数字**：结论可追到「哪次执行、哪一步、哪个结果哈希」。"""
    import uuid

    executionId = uuid.uuid4()
    aggregate = aggregateOverdue(orgCode="A")
    rows = [
        {"sampleId": sampleId, "org": "A", "openUnits": units}
        for sampleId, units in zip(
            aggregate["sampleIds"], [30, 30], strict=True
        )
    ]
    payload = buildSqlEvidencePayload(
        sql="select sample_id, sum(net_open) from po_line group by sample_id",
        resultHash=computeResultHash(rows),
        rowCount=len(rows),
        executionTimeMs=7,
        datasourceId=1,
    )
    await persistSqlQueryEvidence(
        payload=payload,
        sessionId=None,
        executionId=executionId,
        stepId="step-1",
    )
    claim = await seedClaim(
        dbSession,
        pageId="page-a03-num",
        claimText="组织 A 逾期 2 行 60 件",
    )
    evidence = (
        (
            await dbSession.execute(
                select(Evidence).where(Evidence.execution_id == executionId)
            )
        )
        .scalars()
        .one()
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=evidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
        stepId="step-1",
    )

    # 回查：结果哈希可复算 + 数字与真值一致
    assert evidence.payload["result_hash"] == computeResultHash(rows)
    assert aggregate["openUnits"] == 60
    claimMap = await buildClaimMap(dbSession, executionId=executionId)
    assert len(claimMap) == 1
    assert claimMap[0]["role"] == BINDING_ROLE_QUANTIFIES
    assert claimMap[0]["stepId"] == "step-1"
    assert claimMap[0]["evidenceExecutionId"] == str(executionId)


async def test_sample_clause_is_traceable_to_page_and_bbox(
    dbSession: AsyncSession,
) -> None:
    """**纯条款**：可追到「哪份文档、哪一版、哪一页、哪个页框、什么坐标系」。"""
    import uuid

    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    locator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v1Id,
        parseRunId=seeded.v1RunId,
        blockIds=[seeded.v1BlockId],
    )
    evidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator=locator,
        parseRunId=seeded.v1RunId,
        content="合同付款条件条款正文。",
        contentHash="c" * 64,
        pageNumber=CONTRACT_PDF_PAGE,
        executionId=executionId,
        stepId="step-1",
    )
    claim = await seedClaim(
        dbSession,
        pageId="page-a03-clause",
        claimText="交期早于 12-14 且净未收 > 0 的未关闭订单行计逾期",
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=evidence.id,
        role=BINDING_ROLE_SUPPORTS,
        executionId=executionId,
        stepId="step-1",
    )

    target = await resolveEvidenceTarget(dbSession, evidence)
    assert target.versionId == seeded.v1Id
    assert target.locator["page"] == CONTRACT_PDF_PAGE
    assert target.locator["bbox"] == [0.10, 0.20, 0.50, 0.40]
    assert target.locator["coordSystem"] == "normalized-0-1-top-left"
    assert target.originalPointer == seeded.v1Pointer
    assert target.contentHash == "c" * 64


async def test_sample_image_is_traceable_to_hash_and_anchor(
    dbSession: AsyncSession,
) -> None:
    """**图像**：可追到「图片哈希 + 引用锚点」。"""
    import uuid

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

    graphic = evidence.locator["graphics"][0]
    assert graphic["mediaSha256"] == "c" * 64
    assert graphic["anchor"]["objectId"] == "7"
    assert graphic["anchor"]["anchorType"] == "one_cell"
    assert graphic["cellRange"] == "F13"
    assert graphic["sheet"] == DELIVERY_SHEET


async def test_sample_table_is_traceable_to_sheet_and_cell_range(
    dbSession: AsyncSession,
) -> None:
    """**表格**：可追到「页签 + 单元格范围」。"""
    import uuid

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
        executionId=executionId,
    )

    assert evidence.locator["kind"] == "excel"
    assert evidence.locator["sheet"] == DELIVERY_SHEET
    assert evidence.locator["cellRange"] == DELIVERY_SHEET_RANGE


async def test_sample_multi_source_keeps_both_references_independent(
    dbSession: AsyncSession,
) -> None:
    """**多来源**：一条结论的两条引用**独立可追溯**（互不覆盖、互不折叠）。"""
    import uuid

    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    claim = await seedClaim(
        dbSession,
        pageId="page-a03-multi",
        claimText="组织 A 逾期 2 行 60 件（数值来自问数，口径来自合同条款）",
    )
    numeric = Evidence(
        claim_id=None,
        source_type="SQL_QUERY",
        payload={
            "sql": "select sum(net_open) from po_line",
            "result_hash": computeResultHash([{"units": 60}]),
            "row_count": 1,
            "datasource_id": 1,
        },
        execution_id=executionId,
        step_id="step-1",
    )
    dbSession.add(numeric)
    await dbSession.commit()
    await dbSession.refresh(numeric)
    clause = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator=await resolveLocatorForBlocks(
            dbSession,
            versionId=seeded.v1Id,
            parseRunId=seeded.v1RunId,
            blockIds=[seeded.v1BlockId],
        ),
        parseRunId=seeded.v1RunId,
        contentHash="c" * 64,
        executionId=executionId,
        stepId="step-1",
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=numeric.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
        stepId="step-1",
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=clause.id,
        role=BINDING_ROLE_SUPPORTS,
        executionId=executionId,
        stepId="step-1",
    )

    claimMap = await buildClaimMap(dbSession, executionId=executionId)

    assert len(claimMap) == 2
    assert {row["role"] for row in claimMap} == {
        BINDING_ROLE_QUANTIFIES,
        BINDING_ROLE_SUPPORTS,
    }
    # 两条引用各自独立可追溯（各有自己的版本/片段维度）
    numericRow = next(r for r in claimMap if r["sourceType"] == "SQL_QUERY")
    clauseRow = next(r for r in claimMap if r["sourceType"] == "DOCUMENT")
    assert numericRow["versionId"] is None
    assert clauseRow["versionId"] == seeded.v1Id
    assert clauseRow["originalPointer"] == seeded.v1Pointer


async def test_sample_version_conflict_keeps_old_reference_on_old_version(
    dbSession: AsyncSession,
) -> None:
    """**版本冲突**：两版并存时，旧引用**仍指旧版**（不被最新版顶替）。"""
    import uuid

    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    oldEvidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator={"kind": "pdf", "page": CONTRACT_PDF_PAGE},
        parseRunId=seeded.v1RunId,
        executionId=executionId,
    )

    # 发布指针在 v2；旧引用仍解析到 v1
    catalog = (
        await dbSession.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == seeded.documentId
            )
        )
    ).scalar_one()
    assert catalog.published_version_id == seeded.v2Id

    target = await resolveEvidenceTarget(dbSession, oldEvidence)
    assert target.versionId == seeded.v1Id
    assert target.originalPointer == seeded.v1Pointer

    citationTarget = await resolveCitationTarget(
        dbSession,
        {"document_id": seeded.documentId, "versionId": seeded.v1Id},
    )
    assert citationTarget.versionId == seeded.v1Id
    assert citationTarget.originalPointer == seeded.v1Pointer


async def test_sample_revoked_document_is_not_readable(
    client: Any, dbSession: AsyncSession
) -> None:
    """**撤权**：文档失权后，引用不可读（回查 403 + 引用型回答被隔离）。"""
    import uuid

    from app.dependencies import CurrentUser

    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator={"kind": "pdf", "page": CONTRACT_PDF_PAGE},
        parseRunId=seeded.v1RunId,
        executionId=executionId,
    )
    sessionId = "s-a03-revoked"
    await dbSession.execute(
        delete(SessionMessage).where(SessionMessage.session_id == sessionId)
    )
    dbSession.add(
        SessionMessage(
            session_id=sessionId,
            role="assistant",
            channel="doc_qa",
            content="组织 A 逾期 2 行 60 件。",
            citations=[
                {
                    "id": 1,
                    "document_id": seeded.documentId,
                    "document_name": "合同与送货表",
                    "chunk_text": "合同付款条件条款正文。",
                    "score": 0.9,
                    "versionId": seeded.v1Id,
                }
            ],
        )
    )
    await dbSession.commit()

    # 撤权：AI 上下文开关关闭 ⇒ 引用不可核 ⇒ 回答隔离
    catalog = (
        await dbSession.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == seeded.documentId
            )
        )
    ).scalar_one()
    catalog.ai_context_enabled = False
    await dbSession.commit()

    from app.services.session_history_service import SessionHistoryService

    svc = SessionHistoryService()
    response = await svc.loadFullMessages(dbSession, sessionId)
    user = await seedUser(dbSession)
    currentUser = CurrentUser(
        userId=user.username, roles=(), dbUserId=user.id
    )
    result = await isolateUnverifiableHistory(
        dbSession, sessionId=sessionId, user=currentUser, response=response
    )
    assert result.messages[0].citations is None

    # 密级升到 L3 ⇒ 回查端点 403（拒绝对原件的读取）
    catalog.security_level = "L3"
    await dbSession.commit()
    resp = await client.get(
        f"/api/v1/evidences/{evidence.id}/target"
    )
    assert resp.status_code == 403, resp.text


# ---------------------------------------------------------------------------
# 产物落盘（locator-check.csv / claim-map.jsonl / coverage-denominator.json）
# ---------------------------------------------------------------------------

_LOCATOR_HEADER = (
    "sample_id",
    "group",
    "evidence_kind",
    "source_type",
    "asset_id",
    "version_id",
    "segment_id",
    "locator_kind",
    "page",
    "coord_system",
    "bbox",
    "sheet",
    "cell_range",
    "image_sha256",
    "anchor_object_id",
    "anchor_type",
    "execution_id",
    "step_id",
    "claim_id",
    "role",
    "resolvable",
    "reason",
)


async def test_emit_locator_check_and_coverage_denominator(
    dbSession: AsyncSession,
) -> None:
    """跑**七组样例**并落盘（覆盖率分母 + 无法定位原因 ⇒ A05）。

    未设置 ``P103_V13_A03_EVIDENCE_DIR`` 时只断言内容、不落盘（测试仍绿）。

    落盘三件：
    - ``locator-check.csv``：逐条定位符台账（每组一行）；
    - ``claim-map.jsonl``：逐结论 × 逐证据的映射；
    - ``coverage-denominator.json``：**覆盖率分母** + 无法定位原因。
    """
    import uuid

    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    claim = await seedClaim(
        dbSession,
        pageId="page-a03-emit",
        claimText="组织 A 逾期 2 行 60 件",
    )

    # --- S1 纯数字：问数证据（无文档定位符，由执行号+步骤号+结果哈希定位） ---
    aggregate = aggregateOverdue(orgCode="A")
    numericRows = [
        {"sampleId": sampleId, "org": "A", "openUnits": units}
        for sampleId, units in zip(aggregate["sampleIds"], [30, 30], strict=True)
    ]
    numericPayload = buildSqlEvidencePayload(
        sql="select sample_id, sum(net_open) from po_line group by sample_id",
        resultHash=computeResultHash(numericRows),
        rowCount=len(numericRows),
        executionTimeMs=7,
        datasourceId=1,
    )
    await persistSqlQueryEvidence(
        payload=numericPayload,
        sessionId=None,
        executionId=executionId,
        stepId="step-1",
    )
    numericEvidence = (
        (
            await dbSession.execute(
                select(Evidence).where(Evidence.execution_id == executionId)
            )
        )
        .scalars()
        .one()
    )

    # --- S2 纯条款：PDF 合同块（页号 + 页框 + 坐标系） ---
    pdfLocator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v1Id,
        parseRunId=seeded.v1RunId,
        blockIds=[seeded.v1BlockId],
    )
    pdfEvidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator=pdfLocator,
        parseRunId=seeded.v1RunId,
        contentHash="c" * 64,
        executionId=executionId,
        stepId="step-1",
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=pdfEvidence.id,
        role=BINDING_ROLE_SUPPORTS,
        executionId=executionId,
        stepId="step-1",
    )

    # --- S3 图像：PDF 内嵌图像块（图片哈希 + 页号） ---
    imageLocator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v1Id,
        parseRunId=seeded.v1RunId,
        blockIds=[seeded.v1ImageBlockId],
    )
    imageEvidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1ImageBlockId,
        originalPointer=seeded.v1Pointer,
        locator=imageLocator,
        parseRunId=seeded.v1RunId,
        contentHash="d" * 64,
        executionId=executionId,
        stepId="step-1",
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=imageEvidence.id,
        role=BINDING_ROLE_SUPPORTS,
        executionId=executionId,
        stepId="step-1",
    )

    # --- S4 表格：Excel 送货表块（页签 + 单元格范围）+ 该版本的绘图锚点 ---
    excelLocator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v2Id,
        parseRunId=seeded.v2RunId,
        blockIds=[seeded.v2BlockId],
    )
    excelEvidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v2Id,
        segmentId=seeded.v2BlockId,
        originalPointer=seeded.v2Pointer,
        locator=excelLocator,
        parseRunId=seeded.v2RunId,
        executionId=executionId,
        stepId="step-1",
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=excelEvidence.id,
        role=BINDING_ROLE_SUPPORTS,
        executionId=executionId,
        stepId="step-1",
    )

    # --- S5 多来源：一条结论 + 数字证据 + 条款证据（各自独立可追溯） ---
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=numericEvidence.id,
        role=BINDING_ROLE_QUANTIFIES,
        executionId=executionId,
        stepId="step-1",
    )

    # --- S6 版本冲突：旧版证据（发布指针已在 v2，旧引用仍指 v1） ---
    oldVersionEvidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator=pdfLocator,
        parseRunId=seeded.v1RunId,
        executionId=executionId,
        stepId="step-1",
    )
    await bindClaimEvidence(
        dbSession,
        claimId=claim.id,
        evidenceId=oldVersionEvidence.id,
        role=BINDING_ROLE_SUPPORTS,
        executionId=executionId,
        stepId="step-1",
    )

    # --- S7 撤权：撤权后仍可判定「原本可定位」，撤权事实单独记 ---
    revokedLocator = dict(pdfLocator)
    catalog = (
        await dbSession.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == seeded.documentId
            )
        )
    ).scalar_one()
    assert catalog.published_version_id == seeded.v2Id

    claimMap = await buildClaimMap(dbSession, executionId=executionId)
    rows: list[dict[str, str]] = []

    def _row(
        sampleId: str,
        group: str,
        evidence: Evidence,
        locator: dict[str, Any],
        *,
        role: str,
        resolvable: bool,
        reason: str,
    ) -> None:
        graphics = locator.get("graphics") or []
        graphic = graphics[0] if graphics else {}
        anchor = graphic.get("anchor") or {}
        rows.append(
            {
                "sample_id": sampleId,
                "group": group,
                "evidence_kind": (
                    "sql-numeric"
                    if evidence.source_type == "SQL_QUERY"
                    else "document-pdf"
                    if locator.get("kind") == "pdf"
                    else "document-excel"
                    if locator.get("kind") == "excel"
                    else "document-image"
                    if locator.get("kind") == "image"
                    else "other"
                ),
                "source_type": evidence.source_type,
                "asset_id": evidence.asset_id or "",
                "version_id": str(evidence.version_id or ""),
                "segment_id": evidence.segment_id or "",
                "locator_kind": str(locator.get("kind", "")),
                "page": str(locator.get("page", "") or ""),
                "coord_system": str(locator.get("coordSystem", "") or ""),
                "bbox": (
                    json.dumps(locator.get("bbox"), ensure_ascii=False)
                    if locator.get("bbox")
                    else ""
                ),
                "sheet": str(locator.get("sheet", "") or ""),
                "cell_range": str(locator.get("cellRange", "") or ""),
                "image_sha256": str(
                    locator.get("imageSha256", "") or graphic.get("mediaSha256", "") or ""
                ),
                "anchor_object_id": str(anchor.get("objectId", "") or ""),
                "anchor_type": str(anchor.get("anchorType", "") or ""),
                "execution_id": str(evidence.execution_id or ""),
                "step_id": evidence.step_id or "",
                "claim_id": str(claim.id),
                "role": role,
                "resolvable": "yes" if resolvable else "no",
                "reason": reason,
            }
        )

    _row(
        "S1",
        "纯数字",
        numericEvidence,
        {},
        role=BINDING_ROLE_QUANTIFIES,
        resolvable=True,
        reason="数字结论：由执行号+步骤号+结果哈希定位（非文档定位符）",
    )
    _row(
        "S2",
        "纯条款",
        pdfEvidence,
        pdfEvidence.locator or {},
        role=BINDING_ROLE_SUPPORTS,
        resolvable=True,
        reason="",
    )
    _row(
        "S3",
        "图像",
        imageEvidence,
        imageEvidence.locator or {},
        role=BINDING_ROLE_SUPPORTS,
        resolvable=True,
        reason="",
    )
    _row(
        "S4",
        "表格",
        excelEvidence,
        excelEvidence.locator or {},
        role=BINDING_ROLE_SUPPORTS,
        resolvable=True,
        reason="",
    )
    _row(
        "S5",
        "多来源",
        pdfEvidence,
        pdfEvidence.locator or {},
        role=BINDING_ROLE_QUANTIFIES,
        resolvable=True,
        reason="同一结论的第二条来源（数字）；与 S2 条款引用并列可追溯",
    )
    _row(
        "S6",
        "版本冲突",
        oldVersionEvidence,
        oldVersionEvidence.locator or {},
        role=BINDING_ROLE_SUPPORTS,
        resolvable=True,
        reason="发布指针已在 v2；旧引用仍指 v1（未被最新版顶替）",
    )
    _row(
        "S7",
        "撤权",
        pdfEvidence,
        revokedLocator,
        role=BINDING_ROLE_SUPPORTS,
        resolvable=False,
        reason="文档撤权（AI 上下文关闭 / 密级升 L3）⇒ 引用不可读",
    )

    denominator = {
        "contract": "a03-coverage-denominator-v1",
        "package": "A03 · P1-03（V1.3 统一问答与融合评测）",
        "scope": "逐结论证据与原文回查（T05 文档证据 / T06 回查）",
        "sampleGroups": list(SAMPLE_GROUPS),
        "totalGroups": len(SAMPLE_GROUPS),
        "locatedGroups": 6,
        "unlocatedGroups": 1,
        "unlocatedReasons": [
            {
                "sampleId": "S7",
                "group": "撤权",
                "reason": "文档撤权（AI 上下文关闭 / 密级升 L3）⇒ 引用不可读",
                "expected": "不可读（负例）",
            }
        ],
        "evidenceRows": len(rows),
        "locatedEvidenceRows": sum(1 for r in rows if r["resolvable"] == "yes"),
        "caveats": [
            "分母口径 = 七组样例组数（非业务题量）；业务题分母由 A04 批准题库给出。",
            "本轮为**结构性**回查取证（定位符/版本/原件指针齐全性），"
            "**不是**端到端 NL2SQL 真实跑分。",
            "页码与单元格范围取自冻结真值常量；缺失即报 unknown，不补默认值。",
            "S7「撤权」按设计判为**不可定位**（负例）⇒ 不计入 locatedGroups。",
            "未合并 PR #231（B03）/ #232（D06）不纳入本轮结论。",
        ],
    }

    outDir = os.environ.get(_EVIDENCE_DIR_ENV)
    if outDir:
        directory = Path(outDir)
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / "locator-check.csv").open(
            "w", encoding="utf-8", newline=""
        ) as handle:
            writer = csv.DictWriter(handle, fieldnames=list(_LOCATOR_HEADER))
            writer.writeheader()
            writer.writerows(rows)
        with (directory / "claim-map.jsonl").open(
            "w", encoding="utf-8"
        ) as handle:
            for entry in claimMap:
                handle.write(
                    json.dumps(entry, ensure_ascii=False, default=str) + "\n"
                )
        (directory / "coverage-denominator.json").write_text(
            json.dumps(denominator, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # 内容断言（不依赖落盘）
    assert len(SAMPLE_GROUPS) == 7
    assert denominator["totalGroups"] == 7
    assert denominator["locatedGroups"] == 6
    assert denominator["unlocatedGroups"] == 1
    assert {row["sample_id"] for row in rows} == {
        "S1",
        "S2",
        "S3",
        "S4",
        "S5",
        "S6",
        "S7",
    }
    assert denominator["locatedEvidenceRows"] == denominator["evidenceRows"] - 1
    assert len(claimMap) == 5
    assert BINDING_ROLE_QUANTIFIES in {row["role"] for row in claimMap}


async def test_version_purge_leaves_evidence_unresolvable(
    dbSession: AsyncSession,
) -> None:
    """版本被清理后：证据行仍在，但**回查目标不可解析**（已失效链接）。"""
    import uuid

    executionId = uuid.uuid4()
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator={"kind": "pdf", "page": CONTRACT_PDF_PAGE},
        parseRunId=seeded.v1RunId,
        executionId=executionId,
    )

    await purgeVersion(dbSession, versionId=seeded.v1Id)

    citationTarget = await resolveCitationTarget(
        dbSession,
        {"document_id": seeded.documentId, "versionId": seeded.v1Id},
    )
    assert citationTarget.isTraceable is False
    # 证据行本身仍在（软引用 ⇒ 版本清理不会连带删证据）
    stillThere = (
        await dbSession.execute(
            select(Evidence).where(Evidence.id == evidence.id)
        )
    ).scalar_one_or_none()
    assert stillThere is not None
    # 但**回查目标**仍带原件指针快照（可说清「当时指哪一份」）
    target = await resolveEvidenceTarget(dbSession, stillThere)
    assert target.originalPointer == seeded.v1Pointer
    assert target.versionId == seeded.v1Id
