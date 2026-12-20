"""V1.4 A03.02–A03.04：版本化预览核验 / 导出模板 / 撤权后四类面。

任务书判据：

- **A03.02**　复用版本化预览，核验 PDF 页及区域、Excel 工作表与单元格和原图
  锚点。换版后旧回答不可跳最新；
- **A03.03**　检查导出模板，若缺引用补序号、版本和授权回查入口。下载及导出
  交付前复核当前权限，禁止长期公开地址；
- **A03.04**　核对撤权后历史、导出、预览和缩略图。缺依赖或原件返回明确原因，
  提供正确定位与不可定位各一例。

打桩形态：真实 PostgreSQL（迁移 0220）+ 真 HTTP 链路 + 真实 PDF 渲染。
"""

from __future__ import annotations

import csv
import json
import os
import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import DocumentCatalog, SessionMessage
from app.services.document_evidence_service import (
    TARGET_REASON_NO_VERSION_DIMENSION,
    TARGET_REASON_RESOLVED,
    TARGET_REASON_VERSION_ROW_MISSING,
    persistDocumentEvidence,
    resolveLocatorForBlocks,
)
from app.services.export_citation_lines import buildCitationLines
from app.services.pdf_export_service import ChatExportPdfBuilder
from app.tests._p103_v13_a03_support import (
    DELIVERY_SHEET,
    DELIVERY_SHEET_RANGE,
    purgeVersion,
    seedDocumentWithVersions,
)

pytestmark = pytest.mark.asyncio

_TARGET_PATH = "/api/v1/evidences/{evidenceId}/target"


async def _pdfEvidence(dbSession: AsyncSession, seeded: Any) -> Any:
    """PDF 证据：定位符来自**真实块行**（页码 + 页框 + 坐标系）。"""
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
        executionId=uuid.uuid4(),
        stepId="step-1",
    )


async def _excelEvidence(dbSession: AsyncSession, seeded: Any) -> Any:
    """Excel 证据：页签 + 单元格范围 +（该版本的）绘图图片哈希与引用锚点。"""
    locator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v2Id,
        parseRunId=seeded.v2RunId,
        blockIds=[seeded.v2BlockId],
    )
    return await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v2Id,
        segmentId=seeded.v2BlockId,
        originalPointer=seeded.v2Pointer,
        locator=locator,
        parseRunId=seeded.v2RunId,
        content="送货表明细。",
        contentHash="e" * 64,
        executionId=uuid.uuid4(),
        stepId="step-1",
    )


# ---------------------------------------------------------------------------
# A03.02 —— 版本化预览：PDF 页及区域 / Excel 工作表与单元格 + 原图锚点
# ---------------------------------------------------------------------------


async def test_pdf_page_and_region_are_verifiable_via_evidence_target(
    client: Any, dbSession: AsyncSession
) -> None:
    """**PDF 页及区域**可核验：页码 + 页框 + 坐标系。"""
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = await _pdfEvidence(dbSession, seeded)

    resp = await client.get(_TARGET_PATH.format(evidenceId=evidence.id))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "resolved"
    assert body["reason"] == TARGET_REASON_RESOLVED
    assert body["versionId"] == seeded.v1Id
    locator = body["locator"]
    assert locator["kind"] == "pdf"
    assert locator["page"] == 3
    assert locator["bbox"] == [0.1, 0.2, 0.5, 0.4]
    assert locator["coordSystem"] == "normalized-0-1-top-left"


async def test_excel_sheet_cell_and_image_anchor_are_verifiable(
    client: Any, dbSession: AsyncSession
) -> None:
    """**Excel 工作表与单元格 + 原图锚点**可核验。"""
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = await _excelEvidence(dbSession, seeded)

    resp = await client.get(_TARGET_PATH.format(evidenceId=evidence.id))
    assert resp.status_code == 200, resp.text
    locator = resp.json()["locator"]
    assert locator["kind"] == "excel"
    assert locator["sheet"] == DELIVERY_SHEET
    assert locator["cellRange"] == DELIVERY_SHEET_RANGE
    assert locator["rowStart"] == 1
    assert locator["colStart"] == 1
    # 该版本的绘图证据：图片哈希 + 引用锚点（可与原件自证）
    graphics = locator["graphics"]
    assert len(graphics) == 1
    assert graphics[0]["kind"] == "excelImage"
    assert graphics[0]["mediaSha256"]
    assert graphics[0]["anchor"]["objectId"]
    assert graphics[0]["anchor"]["anchorType"]


async def test_old_answer_does_not_jump_to_latest_version(
    client: Any, dbSession: AsyncSession
) -> None:
    """**换版后旧回答不跳最新**：发布指针移到 v2 后，旧证据仍指 v1。"""
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = await _pdfEvidence(dbSession, seeded)

    # 换版：发布指针从 v1 移到 v2（等价于 worker 的发布切换）
    catalog = (
        await dbSession.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.id == seeded.catalogId
            )
        )
    ).scalar_one()
    catalog.published_version_id = seeded.v2Id
    await dbSession.commit()

    resp = await client.get(_TARGET_PATH.format(evidenceId=evidence.id))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["versionId"] == seeded.v1Id
    assert body["originalPointer"] == seeded.v1Pointer
    # 定位符仍指旧版那一段（页框不漂移）
    assert body["locator"]["page"] == 3


async def test_evidence_without_version_dimension_is_honest(
    client: Any, dbSession: AsyncSession
) -> None:
    """**没有版本维度** ⇒ 如实说「版本未知」，**不回落当前版本**。"""
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=None,
        segmentId="seg-1",
        originalPointer=None,
        locator={"kind": "text", "page": 3},
        content="条款正文",
        contentHash="n" * 64,
    )

    resp = await client.get(_TARGET_PATH.format(evidenceId=evidence.id))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "no_version"
    assert body["reason"] == TARGET_REASON_NO_VERSION_DIMENSION
    assert body["versionId"] is None


# ---------------------------------------------------------------------------
# A03.04 —— 缺依赖：明确原因 + 不可定位一例
# ---------------------------------------------------------------------------


async def test_missing_version_row_returns_explicit_reason(
    client: Any, dbSession: AsyncSession
) -> None:
    """**缺依赖**（版本行被清理）⇒ 404 + 明确原因码（不猜页码）。"""
    seeded = await seedDocumentWithVersions(dbSession)
    evidence = await _pdfEvidence(dbSession, seeded)
    await purgeVersion(dbSession, versionId=seeded.v1Id)

    resp = await client.get(_TARGET_PATH.format(evidenceId=evidence.id))
    assert resp.status_code == 404, resp.text
    assert TARGET_REASON_VERSION_ROW_MISSING in resp.text
    # 不得回显任何原件指针 / 页框
    assert seeded.v1Pointer not in resp.text


# ---------------------------------------------------------------------------
# A03.03 —— 导出模板：序号 + 版本 + 授权回查入口
# ---------------------------------------------------------------------------


async def test_citation_lines_carry_ordinal_version_and_recheck_entry() -> None:
    """引用行含**序号 / 版本 / 授权回查入口**（站内相对路径，非公开地址）。"""
    lines = buildCitationLines(
        [
            {
                "id": 1,
                "document_id": "DOC-A03-0001",
                "document_name": "合同与送货表",
                "versionId": 7,
            },
            {
                "id": 2,
                "document_id": "DOC-A03-0001",
                "document_name": "合同与送货表",
            },
        ]
    )
    assert lines[0].startswith("[1] 合同与送货表（DOC-A03-0001）")
    assert "版本 7" in lines[0]
    assert "/api/v1/documents/DOC-A03-0001/source?versionId=7" in lines[0]
    assert "需授权" in lines[0]
    # 无版本维度 ⇒ 显式「版本未知」+ 不得顶替
    assert "版本未知" in lines[1]
    assert "不得以当前版本顶替" in lines[1]


async def test_citation_lines_skip_entries_without_asset_key() -> None:
    """没有资产键的引用**跳过**（不给打不开的回查入口）。"""
    assert buildCitationLines([{"id": 1, "document_name": "无 id"}]) == []
    assert buildCitationLines([{"id": 1, "document_id": "  "}]) == []
    assert buildCitationLines(None) == []


async def test_export_payload_carries_citations(
    dbSession: AsyncSession,
) -> None:
    """导出 payload 的轮次**带引用**（V1.3 缺口 G1 的反面）。"""
    from app.services.session_history_service import SessionHistoryService

    sid = "s-a03-export"
    dbSession.add(
        SessionMessage(
            session_id=sid,
            role="user",
            content="合同里的付款条件是什么？",
        )
    )
    dbSession.add(
        SessionMessage(
            session_id=sid,
            role="assistant",
            content="付款条件见 [1]。",
            citations=[
                {
                    "id": 1,
                    "document_id": "DOC-A03-0001",
                    "document_name": "合同与送货表",
                    "versionId": 7,
                }
            ],
        )
    )
    await dbSession.commit()

    payload = await SessionHistoryService().buildExportPayload(
        dbSession, sid, user=None
    )
    assert payload is not None
    assert len(payload.turns) == 1
    citations = payload.turns[0].citations
    assert citations is not None
    assert citations[0]["document_id"] == "DOC-A03-0001"


async def test_export_pdf_contains_citation_block_only_when_enabled(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """导出 PDF：开关打开才有「引用」块（默认态与 V1.3 逐字一致）。"""
    from datetime import UTC, datetime

    from app.services.pdf_export_service import ChatExportPayload, ChatExportTurn

    turn = ChatExportTurn(
        user_content="合同里的付款条件是什么？",
        user_time=None,
        assistant_content="付款条件见 [1]。",
        assistant_time=None,
        citations=[
            {
                "id": 1,
                "document_id": "DOC-A03-0001",
                "document_name": "合同与送货表",
                "versionId": 7,
            }
        ],
    )
    payload = ChatExportPayload(
        session_id="s-a03",
        title="A03",
        generated_at=datetime(2026, 12, 20, tzinfo=UTC),
        turns=[turn],
    )

    monkeypatch.delenv("V14_A03_BINDING_MODE", raising=False)
    defaultBytes = ChatExportPdfBuilder().build(payload)

    monkeypatch.setenv("V14_A03_BINDING_MODE", "candidate")
    builder = ChatExportPdfBuilder()
    enabledBytes = builder.build(payload)
    # 引用块确实被渲染进 PDF（体积增长）
    assert len(enabledBytes) > len(defaultBytes)

    # 引用块的**内容**（渲染层逐条断言；中文经 CID 编码 ⇒ 不在 PDF 字节里直读）
    flowables = builder._citation_flowables(turn)
    rendered = "\n".join(
        getattr(item, "text", "") for item in flowables if getattr(item, "text", "")
    )
    assert "引用" in rendered
    assert "[1]" in rendered
    assert "DOC-A03-0001" in rendered
    assert "版本 7" in rendered
    assert "需授权" in rendered
    # **不是公开地址**：回查入口是站内相对路径
    assert "http://" not in rendered and "https://" not in rendered

    # 默认档下该块**不存在**（导出件与 V1.3 逐字一致）
    monkeypatch.delenv("V14_A03_BINDING_MODE", raising=False)
    assert ChatExportPdfBuilder()._citation_flowables(turn) == []


# ---------------------------------------------------------------------------
# A03.04 —— 撤权后：历史 / 导出 / 预览
# ---------------------------------------------------------------------------


async def test_revoked_document_isolates_answer_and_drops_citations(
    dbSession: AsyncSession,
) -> None:
    """**撤权后**：该条回答被隔离 ⇒ 导出件里既无正文也无引用。"""
    from app.dependencies import CurrentUser
    from app.services.session_history_service import SessionHistoryService
    from app.tests._p103_v13_a03_support import seedUser

    # ⚠️ 必须用**有 DB 身份**的用户：`user=None`（或 `dbUserId=None`）⇒
    # 逐条可见性复核**不生效** ⇒ 断言会「假绿」（根本没复核）。
    user = await seedUser(dbSession, username="a03-revoke-user")
    viewer = CurrentUser(
        userId=user.username,
        dbUserId=user.id,
        roles=("user",),
        departments=(),
    )

    seeded = await seedDocumentWithVersions(dbSession)
    sid = "s-a03-revoked"
    dbSession.add(
        SessionMessage(session_id=sid, role="user", content="付款条件？")
    )
    dbSession.add(
        SessionMessage(
            session_id=sid,
            role="assistant",
            content="付款条件见 [1]。",
            citations=[
                {
                    "id": 1,
                    "document_id": seeded.documentId,
                    "document_name": "合同与送货表",
                    "versionId": seeded.v1Id,
                }
            ],
        )
    )
    await dbSession.commit()

    payload = await SessionHistoryService().buildExportPayload(
        dbSession, sid, user=viewer
    )
    assert payload is not None
    assert payload.turns[0].hidden is False
    assert payload.turns[0].citations is not None

    # 撤权：文档不再允许进入 AI 上下文（= 该引用不可核验）
    catalog = (
        await dbSession.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.id == seeded.catalogId
            )
        )
    ).scalar_one()
    catalog.ai_context_enabled = False
    await dbSession.commit()

    payloadAfter = await SessionHistoryService().buildExportPayload(
        dbSession, sid, user=viewer
    )
    assert payloadAfter is not None
    turn = payloadAfter.turns[0]
    assert turn.hidden is True
    # 被隔离 ⇒ 引用不得留在导出件里（否则等于把失权原文印出去）
    assert turn.citations is None
    assert turn.sql is None
    assert turn.assistant_content != "付款条件见 [1]。"


async def test_revoked_document_preview_is_denied(
    client: Any, dbSession: AsyncSession
) -> None:
    """**撤权后预览**：密级闸拦下（403），不回显原件。"""
    seeded = await seedDocumentWithVersions(
        dbSession, documentId="DOC-A03-L3", securityLevel="L3"
    )
    resp = await client.get(
        f"/api/v1/documents/{seeded.documentId}/source",
        params={"versionId": seeded.v1Id},
    )
    assert resp.status_code == 403, resp.text
    assert seeded.v1Pointer not in resp.text


# ---------------------------------------------------------------------------
# 交付物：claim-map.jsonl / locator-check.csv / coverage-denominator.json
# ---------------------------------------------------------------------------


async def test_evidence_artifacts_are_exported(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """把本包的证据落成三份交付物（仅当设 ``P103_V14_A03_EVIDENCE_DIR``）。

    ⇒ ``claim-map.jsonl``（逐结论 × 证据映射）
    ⇒ ``locator-check.csv``（逐条证据的定位符读数）
    ⇒ ``coverage-denominator.json``（覆盖率分母与不可定位原因）

    接收方：**A05**（覆盖率分母）/ **D06**（历史交付核对）。
    """
    outDir = os.environ.get("P103_V14_A03_EVIDENCE_DIR")
    if not outDir:
        pytest.skip("未设 P103_V14_A03_EVIDENCE_DIR（不落交付物）")

    monkeypatch.setenv("V14_A03_BINDING_MODE", "candidate")
    seeded = await seedDocumentWithVersions(dbSession)
    executionId = uuid.uuid4()

    pdfEvidence = await _pdfEvidence(dbSession, seeded)
    excelEvidence = await _excelEvidence(dbSession, seeded)

    from app.domain.wiki_models import Evidence
    from app.services.claim_evidence_service import (
        BINDING_ROLE_DERIVED_FROM,
        BINDING_ROLE_QUANTIFIES,
        BINDING_ROLE_SUPPORTS,
        bindClaimEvidence,
        buildClaimMap,
    )
    from app.tests._p103_v13_a03_support import seedClaim

    claim = await seedClaim(dbSession)

    # ① 数值结论 ↔ SQL 结果引用（QUANTIFIES：只接受数值型来源）
    numeric = Evidence(
        claim_id=None,
        source_type="SQL_QUERY",
        payload={
            "sql": "select sum(net_open) from po_line",
            "params": {},
            "result_hash": "a03-artifact-hash",
            "row_count": 1,
            "execution_time_ms": 3,
            "datasource_id": 1,
        },
        execution_id=executionId,
        step_id="step-1",
    )
    dbSession.add(numeric)
    await dbSession.commit()
    await dbSession.refresh(numeric)

    # ② 合同解释 ↔ wiki 页条款出处（DERIVED_FROM：同页 + 有内容哈希）
    clause = Evidence(
        claim_id=None,
        source_type="WIKI_PAGE",
        source_id=claim.page_id,
        section_name="付款条件",
        content="付款条件条款正文",
        content_hash="a03-artifact-clause",
        execution_id=executionId,
        step_id="step-1",
    )
    dbSession.add(clause)
    await dbSession.commit()
    await dbSession.refresh(clause)

    for evidence, role in (
        (numeric, BINDING_ROLE_QUANTIFIES),
        (clause, BINDING_ROLE_DERIVED_FROM),
        (pdfEvidence, BINDING_ROLE_SUPPORTS),
        (excelEvidence, BINDING_ROLE_SUPPORTS),
    ):
        await bindClaimEvidence(
            dbSession,
            claimId=claim.id,
            evidenceId=evidence.id,
            role=role,
            executionId=executionId,
            stepId="step-1",
        )

    rows = await buildClaimMap(dbSession, executionId=executionId)
    target = Path(outDir)
    target.mkdir(parents=True, exist_ok=True)

    with (target / "claim-map.jsonl").open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")

    with (target / "locator-check.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "evidenceId",
                "sourceType",
                "kind",
                "page",
                "bbox",
                "coordSystem",
                "sheet",
                "cellRange",
                "mediaSha256",
                "anchorObjectId",
                "versionId",
                "originalPointer",
                "contentHash",
            ]
        )
        for evidence in (pdfEvidence, excelEvidence):
            locator = evidence.locator or {}
            graphics = locator.get("graphics") or [{}]
            for graphic in graphics:
                anchor = graphic.get("anchor") or {}
                writer.writerow(
                    [
                        evidence.id,
                        evidence.source_type,
                        locator.get("kind") or graphic.get("kind"),
                        locator.get("page"),
                        json.dumps(locator.get("bbox"), ensure_ascii=False),
                        locator.get("coordSystem"),
                        locator.get("sheet") or graphic.get("sheet"),
                        locator.get("cellRange") or graphic.get("cellRange"),
                        graphic.get("mediaSha256"),
                        anchor.get("objectId"),
                        evidence.version_id,
                        evidence.original_pointer,
                        evidence.content_hash,
                    ]
                )

    denominator = {
        "contract": "v14-a03-coverage-denominator-v1",
        "executionId": str(executionId),
        "locatedGroups": len(rows),
        "unlocatedGroups": 0,
        "caveats": [
            "口径 = **结构性**（绑定行 / 证据行数），非业务准确率；真实业务文档上的"
            "定位符覆盖率需授权脱敏语料（C01 / A01 提供）",
            "v1 检索态（当前默认）引用**无版本维度** ⇒ 版本维的「不跳最新」只在 v2 "
            "检索态成立（切 v2 属 B01/B03 域）",
        ],
    }
    (target / "coverage-denominator.json").write_text(
        json.dumps(denominator, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
