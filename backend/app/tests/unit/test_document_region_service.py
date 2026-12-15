"""P0-03 区域 OCR 编排单测：目标探测 / 引擎调用 / 坐标回映射 / 去重。

sidecar 用 stub 代替（外部 HTTP 依赖允许 test double）；**不触 DB**。
真实 PG 链路在 ``app/tests/integration/test_p0_03_acceptance.py``。
"""

from __future__ import annotations

import io
from typing import Any

import pytest

from app.services import document_region_service
from app.services.document_region_service import (
    RegionTarget,
    detectRegionTargets,
    mergeRegionBlocks,
    ocrRegions,
)
from app.services.pdf_region_router import RegionBox


def _makeMixedPdf() -> bytes:
    """文字页 + 内嵌扫描图（混排页）。"""

    from PIL import Image, ImageDraw
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    image = Image.new("RGB", (400, 120), "white")
    ImageDraw.Draw(image).text((10, 40), "SCAN 12345", fill="black")
    imageBuffer = io.BytesIO()
    image.save(imageBuffer, format="PNG")

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFont("STSong-Light", 14)
    pdf.drawString(72, 700, "原生文字层第一行")
    pdf.drawImage(
        ImageReader(io.BytesIO(imageBuffer.getvalue())), 72, 300, width=200, height=60
    )
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _fakeEngineResult(blocks: list[dict]):  # type: ignore[no-untyped-def]
    from app.services.parse_engine_client import EnginePageResult

    return EnginePageResult(
        blocks=blocks,
        perPage=[{"page": block["page"], "sourceMethod": "engine_ocr", "chars": 5, "ms": 1} for block in blocks],
        engine="paddle",
        warnings=(),
    )


# ---------------------------------------------------------------------------
# 1. 目标探测
# ---------------------------------------------------------------------------


def test_detect_region_targets_finds_missing_text_region() -> None:
    """混排页 ⇒ 探测出「缺文字的图片区域」目标。"""

    targets, reports, warnings = detectRegionTargets(
        _makeMixedPdf(), pageNumbers=[1]
    )

    assert warnings == []
    assert len(targets) == 1
    assert targets[0].pageNo == 1
    assert reports[1].hasNativeText is True


def test_detect_region_targets_skips_page_without_images() -> None:
    """纯文字页（无图片）⇒ 无目标（零引擎调用）。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFont("Helvetica", 12)
    pdf.drawString(72, 700, "plain text page")
    pdf.showPage()
    pdf.save()

    targets, _reports, _warnings = detectRegionTargets(
        buffer.getvalue(), pageNumbers=[1]
    )

    assert targets == []


def test_detect_region_targets_degrades_when_layout_unreadable() -> None:
    """版面量测失败（坏 PDF）⇒ 返回空目标 + 警告，不抛。"""

    targets, reports, warnings = detectRegionTargets(
        b"not a pdf at all", pageNumbers=[1]
    )

    assert targets == []
    assert reports == {}
    assert warnings, "量测失败必须留警告（不是静默跳过）"


# ---------------------------------------------------------------------------
# 2. 引擎调用与坐标回映射
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ocr_regions_maps_engine_bbox_back_to_original_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """引擎在**裁剪页**给的 bbox ⇒ 逆变换回**原页**归一化 bbox。"""

    content = _makeMixedPdf()
    targets, _reports, _warnings = detectRegionTargets(content, pageNumbers=[1])
    assert targets

    async def fakeParsePages(pdfBytes: bytes, pageNumbers: list[int], *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        assert pdfBytes, "必须把裁剪后的 PDF 送引擎"
        assert pageNumbers == [1]
        return _fakeEngineResult(
            [
                {
                    "type": "text",
                    "text": "SCAN 12345",
                    "page": 1,
                    "sectionName": None,
                    "tableData": None,
                    "bbox": [0.0, 0.0, 1.0, 1.0],
                }
            ]
        )

    monkeypatch.setattr(
        "app.services.parse_engine_client.parsePages", fakeParsePages
    )

    result = await ocrRegions(
        content,
        targets,
        engineUrl="http://parse-engine:8100",
        engineName="paddle",
        dpi=150,
        pageTimeoutS=20,
        docTimeoutS=600,
    )

    assert len(result.outcomes) == 1
    outcome = result.outcomes[0]
    assert outcome.error is None
    assert len(outcome.blocks) == 1
    block = outcome.blocks[0]
    assert block.page_number == 1, "页号必须回到原页"
    assert block.text == "SCAN 12345"
    # bbox=[0,0,1,1]（覆盖整个裁剪页）⇒ 逆变换 = 该区域本身
    region = targets[0].box
    assert block.bbox is not None
    assert block.bbox[0] == pytest.approx(region.x0, abs=1e-6)
    assert block.bbox[1] == pytest.approx(region.y0, abs=1e-6)
    assert block.bbox[2] == pytest.approx(region.x1, abs=1e-6)
    assert block.bbox[3] == pytest.approx(region.y1, abs=1e-6)


@pytest.mark.asyncio
async def test_ocr_regions_degrades_when_engine_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """引擎不可达 ⇒ 区域 OCR 放弃 + 警告（不抛，调用方保留原生文字）。"""

    from app.services.parse_engine_client import EngineUnavailableError

    content = _makeMixedPdf()
    targets, _reports, _warnings = detectRegionTargets(content, pageNumbers=[1])

    async def unreachable(*args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        raise EngineUnavailableError("connection refused")

    monkeypatch.setattr("app.services.parse_engine_client.parsePages", unreachable)

    result = await ocrRegions(
        content,
        targets,
        engineUrl="http://parse-engine:8100",
        engineName="paddle",
        dpi=150,
        pageTimeoutS=20,
        docTimeoutS=600,
    )

    assert result.blocks == []
    assert result.warnings, "不可达必须留警告"


@pytest.mark.asyncio
async def test_ocr_regions_with_no_targets_does_not_call_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """无目标 ⇒ 零引擎调用。"""

    async def boom(*args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        raise AssertionError("无目标时不得调用引擎")

    monkeypatch.setattr("app.services.parse_engine_client.parsePages", boom)

    result = await ocrRegions(
        b"irrelevant",
        [],
        engineUrl="http://parse-engine:8100",
        engineName="paddle",
        dpi=150,
        pageTimeoutS=20,
        docTimeoutS=600,
    )

    assert result.blocks == []
    assert result.warnings == []


# ---------------------------------------------------------------------------
# 3. T04 去重
# ---------------------------------------------------------------------------


def _reportWithNativeWords(text: str, box: RegionBox):  # type: ignore[no-untyped-def]
    from app.services.pdf_region_router import PageRegionReport, WordEvidence

    return PageRegionReport(
        pageNo=1,
        pageWidth=1.0,
        pageHeight=1.0,
        hasNativeText=True,
        isBlank=False,
        textBoxes=(box,),
        imageBoxes=(box,),
        ocrRegions=(box,),
        nativeWords=(WordEvidence(text=text, box=box),),
    )


def _regionBlock(text: str, box: RegionBox):  # type: ignore[no-untyped-def]
    from app.services.document_parser import TextBlock

    return TextBlock(
        text=text,
        page_number=1,
        section_name=None,
        paragraph_no=1,
        bbox=box.asTuple(),
    )


def test_merge_region_blocks_drops_duplicate_of_native_text() -> None:
    """区域 OCR 与原生文字重复 ⇒ 丢弃 OCR 副本（保留原生）。"""

    from app.services.document_parser import TextBlock

    box = RegionBox(0.1, 0.1, 0.5, 0.3)
    native = TextBlock(text="金额 1000 元", page_number=1, section_name=None, paragraph_no=1)
    duplicate = _regionBlock("金额1000元", box)
    reports = {1: _reportWithNativeWords("金额 1000 元", box)}

    kept = mergeRegionBlocks([duplicate], reports=reports, targets=[])

    assert kept == []
    assert native.text == "金额 1000 元", "原生块不受影响"


def test_merge_region_blocks_keeps_conflicting_value() -> None:
    """区域 OCR 金额与原生不同 ⇒ **两边都保留**（冲突值交人工复核）。"""

    box = RegionBox(0.1, 0.1, 0.5, 0.3)
    conflicting = _regionBlock("金额 2000 元", box)
    reports = {1: _reportWithNativeWords("金额 1000 元", box)}

    kept = mergeRegionBlocks([conflicting], reports=reports, targets=[])

    assert len(kept) == 1
    assert kept[0].text == "金额 2000 元"


def test_merge_region_blocks_keeps_same_value_in_different_region() -> None:
    """异区同值 ⇒ 保留（不同位置的同值是不同事实）。"""

    regionBox = RegionBox(0.6, 0.6, 0.9, 0.8)
    nativeBox = RegionBox(0.1, 0.1, 0.4, 0.3)
    block = _regionBlock("金额 1000 元", regionBox)
    reports = {1: _reportWithNativeWords("金额 1000 元", nativeBox)}

    kept = mergeRegionBlocks([block], reports=reports, targets=[])

    assert len(kept) == 1


def test_merge_region_blocks_without_bbox_keeps_block() -> None:
    """无 bbox 的区域块 ⇒ 原样保留（不做判据，避免误删）。"""

    from app.services.document_parser import TextBlock

    block = TextBlock(
        text="无位置信息", page_number=1, section_name=None, paragraph_no=1
    )
    reports = {1: _reportWithNativeWords("金额 1000 元", RegionBox(0.1, 0.1, 0.5, 0.3))}

    kept = mergeRegionBlocks([block], reports=reports, targets=[])

    assert len(kept) == 1
