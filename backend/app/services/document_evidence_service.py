"""文档型证据信封与**原文回查定位**（P1-03.V1.3 A03 · T05 / A03.02）。

## 为什么要有这个模块

存量 ``evidence`` 表记不下「这条结论说的是哪份资产的哪一版的哪一段，原件在
哪，页框/单元格在哪」⇒ 文档引用**无法逐条回查原文**，换版后也无法证明旧
引用仍指旧版。本模块定义**证据信封 v1**（``evidence-envelope-v1``）并提供
两个方向的函数：

- **写入方向**：``buildDocumentEvidenceEnvelope`` 把「资产 / 版本 / 片段 /
  原件指针 / 定位符」封成信封，``persistDocumentEvidence`` 落成一行
  ``Evidence``（``source_type="DOCUMENT"``）；
- **回查方向**：``resolveEvidenceTarget`` 从一行 ``Evidence`` 反解出
  「哪份文档、哪一版、哪一段、原件指针、定位符」，供预览/导出按**当时版本**
  取原件，而不是拿最新版顶替。

## 定位符口径（locator）

定位符是**加性**结构，按来源类型给出不同字段；**坐标系必须显式写出**
（``coordSystem``）——仓内既有 PDF 页框口径是「归一化 0..1、左上原点」
（见 ``pdf_region_router`` 模块头），但此前只存在于注释里 ⇒ 跨系统消费
无法自证 ⇒ 本模块把它固化成字段。

| kind | 字段 |
|---|---|
| ``pdf`` | ``page``（1-based）、``bbox``（归一化 0..1 四元组）、``coordSystem`` |
| ``excel`` | ``sheet``、``cellRange``、``rowStart``/``rowEnd``/``colStart``/``colEnd`` |
| ``excelImage`` | ``sheet``、``cellRange``、``mediaSha256``、``anchor``（引用锚点） |
| ``image`` | ``page``、``imageSha256``、``imageOrdinal``、``bbox`` |
| ``text`` | ``page``/``sectionName``/``paragraphNo`` |

⚠️ **缺失即未知**：定位符里取不到的字段**不填默认值、不猜页码**
（任务书「页码由真值提供，不虚构」）。
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import (
    DocumentBlock,
    DocumentParseRun,
    DocumentVersion,
    GraphicEvidence,
)
from app.domain.models import DocumentCatalog
from app.domain.wiki_models import Evidence

__all__ = [
    "COORD_SYSTEM_PDF_NORMALIZED",
    "EVIDENCE_ENVELOPE_CONTRACT",
    "LOCATOR_KIND_EXCEL",
    "LOCATOR_KIND_EXCEL_IMAGE",
    "LOCATOR_KIND_IMAGE",
    "LOCATOR_KIND_PDF",
    "LOCATOR_KIND_TEXT",
    "SOURCE_TYPE_DOCUMENT",
    "TARGET_REASON_NO_ASSET",
    "TARGET_REASON_NO_VERSION_DIMENSION",
    "TARGET_REASON_NOT_DOCUMENT_EVIDENCE",
    "TARGET_REASON_ORIGINAL_POINTER_MISSING",
    "TARGET_REASON_RESOLVED",
    "TARGET_REASON_VERSION_ROW_MISSING",
    "DocumentEvidenceTarget",
    "buildDocumentEvidenceEnvelope",
    "buildGraphicLocator",
    "buildBlockLocator",
    "evidenceTargetFromRow",
    "hashSegment",
    "persistDocumentEvidence",
    "resolveEvidenceTarget",
    "resolveLocatorForBlocks",
]

#: 证据信封契约版本（形状变更即升版）。
EVIDENCE_ENVELOPE_CONTRACT = "evidence-envelope-v1"

#: 文档型证据的 ``source_type``。
SOURCE_TYPE_DOCUMENT = "DOCUMENT"

#: PDF 页框坐标系：归一化 0..1、左上原点（仓内既有口径，见 pdf_region_router）。
COORD_SYSTEM_PDF_NORMALIZED = "normalized-0-1-top-left"

LOCATOR_KIND_PDF = "pdf"
LOCATOR_KIND_EXCEL = "excel"
LOCATOR_KIND_EXCEL_IMAGE = "excelImage"
LOCATOR_KIND_IMAGE = "image"
LOCATOR_KIND_TEXT = "text"

#: 回查目标的**原因码**（V1.4 A03.04）——「不可定位」要说得清是哪一种不可定位。
TARGET_REASON_RESOLVED = "RESOLVED"
#: 该证据没有版本维度（v1 检索态）⇒ **不得以当前版本顶替**。
TARGET_REASON_NO_VERSION_DIMENSION = "NO_VERSION_DIMENSION"
#: 不是文档型证据（SQL / 指标证据没有原件）。
TARGET_REASON_NOT_DOCUMENT_EVIDENCE = "NOT_DOCUMENT_EVIDENCE"
#: 证据未绑定资产。
TARGET_REASON_NO_ASSET = "NO_ASSET"
#: **缺依赖**：版本行已清理 / 不属于该文档。
TARGET_REASON_VERSION_ROW_MISSING = "VERSION_ROW_MISSING"
#: 版本行在，但原件指针缺失或不可解析。
TARGET_REASON_ORIGINAL_POINTER_MISSING = "ORIGINAL_POINTER_MISSING"

_MAX_POINTER_LENGTH = 512
_MAX_SEGMENT_LENGTH = 128


def hashSegment(text: str | None) -> str | None:
    """片段正文哈希（片段级内容指纹）；无正文 ⇒ ``None``（= 未知，不是空串）。"""
    if not text:
        return None
    return hashlib.sha256(text.encode()).hexdigest()


def _coordSystem() -> str:
    return COORD_SYSTEM_PDF_NORMALIZED


def _floatTuple(value: Any) -> list[float] | None:
    """页框归一化：四元组 float；形状不对 ⇒ ``None``（不猜、不补默认值）。"""
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError):
        return None


def buildBlockLocator(block: DocumentBlock) -> dict[str, Any]:
    """``document_block`` 行 ⇒ 定位符。

    按块自身形状判别来源：**Excel 适配器**给出 ``sheet``/``cellRange`` ⇒
    ``excel``；**PDF 适配器**给出 ``pdfRegion`` ⇒ ``pdf``（并固化坐标系）；
    图片块给出 ``imageSha256`` ⇒ ``image``；其余 ⇒ ``text``。
    """
    raw = block.locator if isinstance(block.locator, dict) else {}
    base: dict[str, Any] = {"kind": LOCATOR_KIND_TEXT}
    page = raw.get("page")
    if isinstance(page, int) and page > 0:
        base["page"] = page
    sectionName = raw.get("sectionName")
    if isinstance(sectionName, str) and sectionName.strip():
        base["sectionName"] = sectionName
    paragraphNo = raw.get("paragraphNo")
    if isinstance(paragraphNo, int) and paragraphNo >= 0:
        base["paragraphNo"] = paragraphNo

    sheet = raw.get("sheet")
    cellRange = raw.get("cellRange")
    if isinstance(sheet, str) and sheet.strip():
        base["kind"] = LOCATOR_KIND_EXCEL
        base["sheet"] = sheet
        if isinstance(cellRange, str) and cellRange.strip():
            base["cellRange"] = cellRange
        for key in ("rowStart", "rowEnd", "colStart", "colEnd"):
            value = raw.get(key)
            if isinstance(value, int):
                base[key] = value

    bbox = _floatTuple(raw.get("pdfRegion"))
    if bbox is not None:
        base["kind"] = LOCATOR_KIND_PDF
        base["bbox"] = bbox
        base["coordSystem"] = _coordSystem()

    imageSha = raw.get("imageSha256")
    if isinstance(imageSha, str) and imageSha.strip():
        base["kind"] = LOCATOR_KIND_IMAGE
        base["imageSha256"] = imageSha
        ordinal = raw.get("imageOrdinal")
        if isinstance(ordinal, int):
            base["imageOrdinal"] = ordinal
    return base


def buildGraphicLocator(graphic: GraphicEvidence) -> dict[str, Any]:
    """``graphic_evidence`` 行 ⇒ 定位符（Excel 绘图：页签 + 单元格 + 图片哈希 + 锚点）。

    **图片哈希**与**引用锚点**都在这里落：``mediaSha256`` 是图片本身的
    SHA-256（可与原件自证），``anchor`` 是 DrawingML 锚点（``object_id`` +
    ``anchorType`` + 原始坐标）。
    """
    locator: dict[str, Any] = {
        "kind": LOCATOR_KIND_EXCEL_IMAGE,
        "sheet": graphic.sheet_name,
    }
    if graphic.cell_range:
        locator["cellRange"] = graphic.cell_range
    if graphic.media_sha256:
        locator["mediaSha256"] = graphic.media_sha256
    anchor: dict[str, Any] = {"objectId": graphic.object_id}
    if graphic.anchor_type:
        anchor["anchorType"] = graphic.anchor_type
    if isinstance(graphic.page_coords, dict):
        anchor["pageCoords"] = graphic.page_coords
    locator["anchor"] = anchor
    return locator


async def resolveLocatorForBlocks(
    session: AsyncSession,
    *,
    versionId: int,
    parseRunId: int | None = None,
    blockIds: list[str] | None = None,
) -> dict[str, Any]:
    """按版本（+解析批次）+块 id 解析定位符。

    - 块 id 命中 ``document_block`` ⇒ 用块行自身的定位符；
    - 该版本下的**绘图证据**（Excel 图片）⇒ 并入 ``graphics`` 列表
      （图片哈希 + 引用锚点）；
    - 命中不到 ⇒ 返回 ``{}``（**未知**），不返回「第一页 / 第一个表格」。

    ⚠️ 只读该版本的块（``parse_run_id`` 限定到同一批次）⇒ 换版后旧片段
    不会被新版的同名块顶替。
    """
    locator: dict[str, Any] = {}
    wanted = [bid for bid in (blockIds or []) if isinstance(bid, str) and bid]
    if wanted:
        stmt = select(DocumentBlock).where(
            DocumentBlock.block_id.in_(wanted)
        )
        if parseRunId is not None:
            stmt = stmt.where(
                DocumentBlock.parse_run_id == parseRunId
            )
        rows = (await session.execute(stmt)).scalars().all()
        if rows:
            locator = buildBlockLocator(rows[0])
            locator["blockIds"] = [row.block_id for row in rows]

    graphics: list[dict[str, Any]] = []
    graphicStmt = select(GraphicEvidence).where(
        GraphicEvidence.version_id == versionId
    )
    if parseRunId is not None:
        graphicStmt = graphicStmt.where(
            GraphicEvidence.parse_run_id == parseRunId
        )
    for graphic in (await session.execute(graphicStmt)).scalars().all():
        graphics.append(buildGraphicLocator(graphic))
    if graphics:
        locator["graphics"] = graphics
    return locator


def buildDocumentEvidenceEnvelope(
    *,
    assetId: str,
    versionId: int | None,
    segmentId: str | None = None,
    originalPointer: str | None = None,
    locator: dict[str, Any] | None = None,
    parseRunId: int | None = None,
    documentName: str | None = None,
    mimeType: str | None = None,
    contentHash: str | None = None,
) -> dict[str, Any]:
    """构造证据信封（``evidence-envelope-v1``）。

    四个必答项各占一个字段：**资产 / 版本 / 片段 / 原件指针**；定位符另置
    ``locator``（PDF 页框与坐标系 / Excel 页签、单元格、图片哈希、锚点）。

    ⚠️ ``versionId`` 允许为 ``None`` = **版本未知**（v1 检索态没有版本维度）。
    此时信封里显式写 ``{"versionId": None}`` —— **不省略、不回落当前版本**
    （省略会让消费侧误以为「没有版本信息」而不是「版本未知」）。
    """
    envelope: dict[str, Any] = {
        "contract": EVIDENCE_ENVELOPE_CONTRACT,
        "asset": {"assetId": assetId},
        "version": {"versionId": versionId},
    }
    if parseRunId is not None:
        envelope["version"]["parseRunId"] = parseRunId
    if segmentId:
        envelope["segment"] = {"segmentId": segmentId}
    if originalPointer:
        envelope["original"] = {"pointer": originalPointer}
    if documentName:
        envelope["asset"]["documentName"] = documentName
    if mimeType:
        envelope["version"]["mimeType"] = mimeType
    if contentHash:
        envelope["version"]["sha256"] = contentHash
    if locator:
        envelope["locator"] = locator
    return envelope


@dataclass(frozen=True)
class DocumentEvidenceTarget:
    """一条文档证据的**回查目标**（不可变）。

    ``assetId``/``versionId``/``segmentId``/``originalPointer``/``locator``
    全部来自证据行自身 ⇒ **不依赖「当前发布版本」** ⇒ 换版后仍指旧版。
    """

    evidenceId: int
    assetId: str | None
    versionId: int | None
    segmentId: str | None
    originalPointer: str | None
    locator: dict[str, Any] | None
    sourceType: str
    contentHash: str | None


def evidenceTargetFromRow(evidence: Evidence) -> DocumentEvidenceTarget:
    """``Evidence`` 行 ⇒ 回查目标（纯函数，可单测）。"""
    return DocumentEvidenceTarget(
        evidenceId=evidence.id,
        assetId=evidence.asset_id,
        versionId=evidence.version_id,
        segmentId=evidence.segment_id,
        originalPointer=evidence.original_pointer,
        locator=evidence.locator if isinstance(evidence.locator, dict) else None,
        sourceType=evidence.source_type,
        contentHash=evidence.content_hash,
    )


async def resolveEvidenceTarget(
    session: AsyncSession, evidence: Evidence
) -> DocumentEvidenceTarget:
    """回查目标 = 证据行自身（必要时补齐原件指针）。

    证据行已存原件指针 ⇒ 直接用（**快照语义**：版本行被清理后仍能说清
    「当时指哪份原件」）。缺指针时按版本行补一次（若版本行还在）。
    """
    target = evidenceTargetFromRow(evidence)
    if target.originalPointer is None and target.versionId is not None:
        version = (
            await session.execute(
                select(DocumentVersion).where(
                    DocumentVersion.id == target.versionId
                )
            )
        ).scalar_one_or_none()
        if version is not None:
            return DocumentEvidenceTarget(
                evidenceId=target.evidenceId,
                assetId=target.assetId,
                versionId=target.versionId,
                segmentId=target.segmentId,
                originalPointer=version.source_key,
                locator=target.locator,
                sourceType=target.sourceType,
                contentHash=target.contentHash,
            )
    return target


async def persistDocumentEvidence(
    session: AsyncSession,
    *,
    assetId: str,
    versionId: int | None,
    segmentId: str | None = None,
    originalPointer: str | None = None,
    locator: dict[str, Any] | None = None,
    parseRunId: int | None = None,
    content: str | None = None,
    contentHash: str | None = None,
    sectionName: str | None = None,
    paragraphNo: int | None = None,
    pageNumber: int | None = None,
    executionId: uuid.UUID | None = None,
    stepId: str | None = None,
    sessionId: str | None = None,
    claimId: int | None = None,
) -> Evidence:
    """落一条文档型证据（``source_type="DOCUMENT"``）并返回该行。

    幂等由调用方保证（本函数**每次新建一行**；同一片段重复引用时，
    由 :func:`app.services.claim_evidence_service.bindClaimEvidence` 的
    「同一对只绑一次」语义兜住重复写）。
    """
    envelope = buildDocumentEvidenceEnvelope(
        assetId=assetId,
        versionId=versionId,
        segmentId=segmentId,
        originalPointer=originalPointer,
        locator=locator,
        parseRunId=parseRunId,
        contentHash=contentHash,
    )
    payload: dict[str, Any] = {"envelope": envelope}
    if content is not None:
        payload["content"] = content
    evidence = Evidence(
        claim_id=claimId,
        source_type=SOURCE_TYPE_DOCUMENT,
        source_id=assetId[:128] if assetId else None,
        page_number=pageNumber,
        section_name=sectionName,
        paragraph_no=paragraphNo,
        content=content,
        content_hash=contentHash,
        payload=payload,
        session_id=sessionId,
        execution_id=executionId,
        asset_id=assetId[:128] if assetId else None,
        version_id=versionId,
        segment_id=(
            segmentId[:_MAX_SEGMENT_LENGTH] if segmentId else None
        ),
        original_pointer=(
            originalPointer[:_MAX_POINTER_LENGTH]
            if originalPointer
            else None
        ),
        step_id=stepId,
        locator=locator,
    )
    session.add(evidence)
    await session.commit()
    await session.refresh(evidence)
    return evidence


async def loadCatalogForVersion(
    session: AsyncSession, versionId: int
) -> DocumentCatalog | None:
    """版本 ⇒ 目录行（回查时确认资产归属）。"""
    version = (
        await session.execute(
            select(DocumentVersion).where(DocumentVersion.id == versionId)
        )
    ).scalar_one_or_none()
    if version is None:
        return None
    return (
        await session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.id == version.catalog_id
            )
        )
    ).scalar_one_or_none()


async def loadParseRun(
    session: AsyncSession, parseRunId: int
) -> DocumentParseRun | None:
    """解析批次行（存在性核验）。"""
    return (
        await session.execute(
            select(DocumentParseRun).where(
                DocumentParseRun.id == parseRunId
            )
        )
    ).scalar_one_or_none()
