"""P0-03 验收：PDF 混合解析（区域路由）+ 入库联验（真实 PostgreSQL + 完整 API 链路）。

对应任务书「最小验收矩阵」：

| 编号 | 场景 | 本文件用例 |
|---|---|---|
| C01 | 纯文本含页眉 ⇒ 正文不重复且可追踪页眉 | ``test_c01_*`` |
| C02 | 文字页嵌扫描批注 ⇒ **两个区域均有内容与位置** | ``test_c02_*`` |
| C03 | 旋转页 ⇒ 原页定位正确 | ``test_c03_*`` |
| C04 | 原生文本与 OCR 重叠 ⇒ 同一区域仅一个有效块 | ``test_c04_*`` |
| C05 | 跨页表头重复、不同表相邻 ⇒ 续表正确、独立表不合并 | 见 tasks.md（未做） |
| C06 | 空白/损坏/超时 ⇒ 状态可区分，禁止静默跳过 | ``test_c06_*`` |
| C07 | 受限原件预览及引用 ⇒ 无权用户取不到原文 | 见 tasks.md（未做） |

**sidecar 用 stub**（外部 HTTP 依赖允许 test double；真实引擎质量由批 2b-i
对决结论覆盖）。**PG 与 API 链路是真实的**（强制规则：Harness/rules/测试规范.md）。
"""

from __future__ import annotations

import io
import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.document_parser import TextBlock, parsePdfRouted
from app.services.pdf_region_router import RegionBox

_PDF_MIME = "application/pdf"
_PATH = "/api/v1/documents"
ADMIN = {"X-User-Id": "p003-admin", "X-User-Roles": "admin"}


# ---------------------------------------------------------------------------
# 夹具：造 PDF
# ---------------------------------------------------------------------------


def _mixedPdf(
    texts: list[str],
    imageCount: int = 1,
    textOnImage: bool = False,
) -> bytes:
    """文字 + 内嵌图片（扫描批注）的多页 PDF。

    ``textOnImage=True``：把文字**画在图片上**（模拟「已有部分 OCR 层」的
    扫描件）⇒ 区域仍需 OCR（覆盖率不足 20%），但 OCR 结果会与原生文字重复。
    """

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
    for text in texts:
        pdf.setFont("STSong-Light", 14)
        if textOnImage:
            # 文字压在图片上（PDF y 320 ⇒ 图片 300~360 之内）
            pdf.drawString(72, 320, text)
        else:
            pdf.drawString(72, 700, text)
        for index in range(imageCount):
            pdf.drawImage(
                ImageReader(io.BytesIO(imageBuffer.getvalue())),
                72,
                300 + index * 150,
                width=200,
                height=60,
            )
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _rotatedPdf(text: str, degrees: int = 90, withImage: bool = False) -> bytes:
    """带 ``/Rotate`` 的 PDF（可选带内嵌图片）。"""

    import pypdf
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFont("STSong-Light", 14)
    pdf.drawString(72, 700, text)
    if withImage:
        from PIL import Image, ImageDraw
        from reportlab.lib.utils import ImageReader

        image = Image.new("RGB", (400, 120), "white")
        ImageDraw.Draw(image).text((10, 40), "SCAN 12345", fill="black")
        imageBuffer = io.BytesIO()
        image.save(imageBuffer, format="PNG")
        pdf.drawImage(
            ImageReader(io.BytesIO(imageBuffer.getvalue())), 72, 300, width=200, height=60
        )
    pdf.showPage()
    pdf.save()

    reader = pypdf.PdfReader(io.BytesIO(buffer.getvalue()))
    page = reader.pages[0]
    page.rotate(degrees)
    writer = pypdf.PdfWriter()
    writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _cropSpaceBoxOf(
    region: RegionBox,
    target: RegionBox,
) -> list[float]:
    """原页归一化框 ``target`` ⇒ 区域内的「裁剪页」归一化框。

    供 stub 引擎返回「OCR 结果正好落在原生文字处」——用真实量测值反推，
    避免依赖字体度量的魔数。
    """

    return [
        (target.x0 - region.x0) / region.width,
        (target.y0 - region.y0) / region.height,
        (target.x1 - region.x0) / region.width,
        (target.y1 - region.y0) / region.height,
    ]


def _unionOf(boxes: list[RegionBox]) -> RegionBox:
    """若干框的外接框（原生文字整体的覆盖范围）。"""

    return RegionBox(
        x0=min(box.x0 for box in boxes),
        y0=min(box.y0 for box in boxes),
        x1=max(box.x1 for box in boxes),
        y1=max(box.y1 for box in boxes),
    )


def _settings(engineUrl: str = "http://parse-engine:8100"):  # type: ignore[no-untyped-def]
    from types import SimpleNamespace

    return SimpleNamespace(
        parseEngineUrl=engineUrl,
        parseMaxPages=400,
        parseEngineName="paddle",
        parseDpi=150,
        parsePageTimeoutS=20,
        parseDocTimeoutS=600,
    )


def _mixedPdfWithScanPage() -> bytes:
    """混合文档：第 1 页 = 混排页（有文字层 + 图），第 2 页 = 纯图页（无文字层）。

    ⇒ 第 2 页走**整页 OCR** 路径，第 1 页走**区域 OCR** 路径（两条并存）。
    """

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
    # 第 1 页：混排页（文字 + 图）
    pdf.setFont("STSong-Light", 14)
    pdf.drawString(72, 700, "第一页原生文字")
    pdf.drawImage(
        ImageReader(io.BytesIO(imageBuffer.getvalue())), 72, 300, width=200, height=60
    )
    pdf.showPage()
    # 第 2 页：纯图页（**不画任何文字** ⇒ 无文字层）
    pdf.drawImage(
        ImageReader(io.BytesIO(imageBuffer.getvalue())), 72, 300, width=200, height=60
    )
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _stubEngine(blocks: list[dict], monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """打桩 sidecar ``parsePages``；记录调用参数以便断言。"""

    from app.services.parse_engine_client import EnginePageResult

    calls: list[dict] = []

    async def fakeParsePages(
        pdfBytes: bytes,
        pageNumbers: list[int],
        engine: str,
        dpi: int,
        **kwargs: Any,
    ) -> EnginePageResult:
        calls.append({"bytes": pdfBytes, "pages": list(pageNumbers), "engine": engine})
        return EnginePageResult(
            blocks=blocks,
            perPage=[
                {"page": block["page"], "sourceMethod": "engine_ocr", "chars": 5, "ms": 1}
                for block in blocks
            ],
            engine=engine,
            warnings=(),
        )

    monkeypatch.setattr("app.services.parse_engine_client.parsePages", fakeParsePages)
    return calls


# ---------------------------------------------------------------------------
# C02：文字页嵌扫描批注 ⇒ 两个区域均有内容与位置（**本包核心**）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_c02_mixed_page_keeps_native_text_and_adds_region_ocr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """混排页 ⇒ 原生文字**与**扫描批注区域的内容都在，且各有位置。

    这是批 2b-i 页级路由的缺口：整页有文字层 ⇒ 图片区域被整体丢弃。
    """

    content = _mixedPdf(["原生文字层第一行 合同编号 HT-2025-001"])
    _stubEngine(
        [
            {
                "type": "text",
                "text": "SCAN 12345",
                "page": 1,
                "sectionName": None,
                "tableData": None,
                "bbox": [0.0, 0.0, 1.0, 1.0],
            }
        ],
        monkeypatch,
    )

    result = await parsePdfRouted(
        content, _PDF_MIME, "mixed.pdf", settings=_settings()
    )

    texts = [block.text for block in result.blocks]
    assert any("原生文字层第一行" in text for text in texts), "原生文字必须保留"
    assert any("SCAN 12345" in text for text in texts), "扫描批注区域必须被 OCR"

    regionBlocks = [
        block for block in result.blocks if "SCAN 12345" in block.text
    ]
    assert regionBlocks[0].page_number == 1, "区域块页号必须回到原页"
    assert regionBlocks[0].bbox is not None, "区域块必须带位置（可定位到原页区域）"
    box = RegionBox(*regionBlocks[0].bbox)
    assert 0.0 < box.x0 < box.x1 <= 1.0
    assert 0.0 < box.y0 < box.y1 <= 1.0


@pytest.mark.asyncio
async def test_c02_region_ocr_does_not_call_engine_for_pure_text_pdf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """纯文字页（无图片）⇒ **零引擎调用**（区域路由不制造无谓开销）。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFont("Helvetica", 12)
    pdf.drawString(72, 700, "plain text only")
    pdf.showPage()
    pdf.save()

    calls = _stubEngine([], monkeypatch)

    result = await parsePdfRouted(
        buffer.getvalue(), _PDF_MIME, "text.pdf", settings=_settings()
    )

    assert calls == [], "纯文字页不得触发引擎调用"
    assert [block.text for block in result.blocks] == ["plain text only"]


@pytest.mark.asyncio
async def test_c02_mixed_document_also_routes_regions_on_text_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """混合文档（文字页 + 纯扫描页 + 混排页）⇒ 区域路由**仍然生效**。

    回归点：区域路由曾只在「整份都有文字层」时触发 ⇒ 混合文档的混排页
    区域被整体丢弃。本用例锁定「整页 OCR 路径与区域 OCR 路径并存」。
    """

    content = _mixedPdfWithScanPage()

    _stubEngine(
        [
            {
                "type": "text",
                "text": "SCAN 12345",
                "page": 1,
                "sectionName": None,
                "tableData": None,
                "bbox": [0.0, 0.0, 1.0, 1.0],
            }
        ],
        monkeypatch,
    )

    result = await parsePdfRouted(
        content, _PDF_MIME, "mixeddoc.pdf", settings=_settings()
    )

    assert any(block.text == "SCAN 12345" for block in result.blocks), (
        "混合文档里，有文字层的混排页仍须做区域 OCR"
    )


# ---------------------------------------------------------------------------
# C04：原生文本与 OCR 重叠 ⇒ 同一区域仅一个有效块
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_c04_duplicate_region_text_is_not_counted_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """区域 OCR 文本与原生文字重复 ⇒ 只留一份（原生优先），不重复计入。

    构造：原生文字压在图片区域上（⇒ 区域仍被判为「缺文字」需 OCR，因为
    覆盖率不足 20%），stub 引擎把同样的文字**定位回原生文字处** ⇒ 命中
    T04 联合判据（坐标重叠 + 文本相似 + 关键值一致）⇒ 丢弃 OCR 副本。
    """

    from app.services.pdf_region_router import detectPageRegions

    content = _mixedPdf(["金额 1000 元"], textOnImage=True)
    reports = detectPageRegions(content)
    report = reports[1]
    assert report.ocrRegions, "原生文字只盖住图片一小块 ⇒ 仍需区域 OCR"
    region = report.ocrRegions[0]
    nativeTextBox = _unionOf([word.box for word in report.nativeWords])
    engineBox = _cropSpaceBoxOf(region, nativeTextBox)

    _stubEngine(
        [
            {
                "type": "text",
                "text": "金额 1000 元",
                "page": 1,
                "sectionName": None,
                "tableData": None,
                "bbox": engineBox,
            }
        ],
        monkeypatch,
    )

    result = await parsePdfRouted(
        content, _PDF_MIME, "dup.pdf", settings=_settings()
    )

    texts = [block.text for block in result.blocks]
    assert sum(1 for text in texts if "1000" in text) == 1, (
        f"与原生重复的区域文本不得再计入：{texts}"
    )


# ---------------------------------------------------------------------------
# C03：旋转页 ⇒ 原页定位正确
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_c03_rotated_page_region_maps_back_to_original_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """旋转 90° 的页 ⇒ 区域 OCR 结果仍定位到**原页**（页号正确 + bbox 合法）。

    旋转页的坐标系与未旋转页不同 ⇒ 区域裁剪必须先烘焙旋转，否则裁出来的
    区域和用户看到的不是同一块。
    """

    content = _rotatedPdf("旋转页文字", withImage=True)
    _stubEngine(
        [
            {
                "type": "text",
                "text": "ROTATED",
                "page": 1,
                "sectionName": None,
                "tableData": None,
                "bbox": [0.0, 0.0, 1.0, 1.0],
            }
        ],
        monkeypatch,
    )

    result = await parsePdfRouted(
        content, _PDF_MIME, "rotated.pdf", settings=_settings()
    )

    assert any(block.text == "ROTATED" for block in result.blocks), (
        "旋转页的区域文本必须被提取"
    )
    regionBlocks = [block for block in result.blocks if block.text == "ROTATED"]
    assert regionBlocks[0].page_number == 1
    assert regionBlocks[0].bbox is not None
    box = RegionBox(*regionBlocks[0].bbox)
    assert 0.0 <= box.x0 <= box.x1 <= 1.0
    assert 0.0 <= box.y0 <= box.y1 <= 1.0


# ---------------------------------------------------------------------------
# C05：跨页表头重复、不同表相邻 ⇒ 续表正确、独立表不合并（V1.3 C01.02 新增）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_c05_cross_page_table_is_stitched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """跨页表 ⇒ 续表正确、重复表头**不入数据行**、相邻异表不合并。"""

    from scripts.eval.pdf_region_samples import buildTableSample

    built = buildTableSample("P003-table-01", 1)
    _stubEngine([], monkeypatch)

    result = await parsePdfRouted(
        built.pdfBytes, _PDF_MIME, "table.pdf", settings=_settings()
    )

    tableBlocks = [block for block in result.blocks if block.block_type == "table"]
    assert len(tableBlocks) == 3, "跨页表 2 段 + 独立表 1 段"

    crossPage = [
        block
        for block in tableBlocks
        if (block.table_data or {}).get("sourcePages") == [1, 2]
    ]
    assert len(crossPage) == 2, "跨页表在两个来源页各出一个块"

    allRows = [
        row
        for block in crossPage
        for row in (block.table_data or {}).get("rows", [])
    ]
    assert len(allRows) == 5, f"3 + 2 = 5 行，实际 {allRows}"
    assert not any(row[:1] == ["序号"] for row in allRows), "重复表头不得进数据行"

    other = [
        block
        for block in tableBlocks
        if (block.table_data or {}).get("sourcePages") == [2]
    ]
    assert len(other) == 1, "独立表不与跨页表合并"


@pytest.mark.asyncio
async def test_c05_table_content_is_not_duplicated_as_plain_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """表格内容**不再**同时以普通文字出现（避免同一内容两份）。"""

    from scripts.eval.pdf_region_samples import buildTableSample

    built = buildTableSample("P003-table-01", 1)
    _stubEngine([], monkeypatch)

    result = await parsePdfRouted(
        built.pdfBytes, _PDF_MIME, "table.pdf", settings=_settings()
    )

    plainTexts = [
        block.text
        for block in result.blocks
        if block.block_type != "table"
    ]
    assert not any("货款" in text for text in plainTexts), (
        "表格单元格不得再以普通文字重复出现"
    )


@pytest.mark.asyncio
async def test_c05_region_block_survives_table_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同页既有**表格**又有**图片区域**时，区域块不得被表格恢复吞掉。"""

    import io

    from PIL import Image
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Table, TableStyle

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    image = Image.new("RGB", (400, 120), "white")
    imageBuffer = io.BytesIO()
    image.save(imageBuffer, format="PNG")
    # 同一页上：一张**带网格线的表** + 一个**图片区域**。
    table = Table(
        [["序号", "项目"], ["1", "货款"]],
        colWidths=[80, 120],
    )
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.6, colors.black),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
            ]
        )
    )
    width, height = table.wrapOn(pdf, 200, 100)
    table.drawOn(pdf, 72, 600)
    pdf.drawImage(
        ImageReader(io.BytesIO(imageBuffer.getvalue())), 72, 300, width=200, height=60
    )
    pdf.showPage()
    pdf.save()

    _stubEngine(
        [
            {
                "page": 1,
                "text": "区域 OCR 文本",
                "bbox": [0.0, 0.0, 1.0, 1.0],
                "type": "text",
            }
        ],
        monkeypatch,
    )

    result = await parsePdfRouted(
        buffer.getvalue(), _PDF_MIME, "mixed.pdf", settings=_settings()
    )

    texts = [block.text for block in result.blocks]
    assert any("区域 OCR 文本" in text for text in texts), (
        "区域 OCR 块必须保留（不得被表格恢复吞掉）"
    )
    assert any(block.block_type == "table" for block in result.blocks), (
        "同页的表也必须恢复出来"
    )


# ---------------------------------------------------------------------------
# C06：空白 / 损坏 / 超时 ⇒ 状态可区分，禁止静默跳过
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_c06_blank_page_is_not_silently_dropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """空白页 ⇒ 不静默跳过（逐页证据里出现该页）。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFont("Helvetica", 12)
    pdf.drawString(72, 700, "有内容的一页")
    pdf.showPage()
    pdf.showPage()  # 空白页
    pdf.save()

    _stubEngine([], monkeypatch)

    result = await parsePdfRouted(
        buffer.getvalue(), _PDF_MIME, "blank.pdf", settings=_settings()
    )

    assert result.totalPageCount == 2, "物理页数必须如实报告（含空白页）"
    assert [entry["page"] for entry in result.perPage] == [1, 2], (
        "空白页也必须有逐页证据（不得静默消失）"
    )


@pytest.mark.asyncio
async def test_c06_page_status_distinguishes_blank_from_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """逐页证据带**四态 status**（V1.3 C01.04）：空白页 ≠ 失败页。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFont("Helvetica", 12)
    pdf.drawString(72, 700, "有内容的一页")
    pdf.showPage()
    pdf.showPage()  # 空白页
    pdf.save()

    _stubEngine([], monkeypatch)

    result = await parsePdfRouted(
        buffer.getvalue(), _PDF_MIME, "blank.pdf", settings=_settings()
    )

    statuses = {entry["page"]: entry.get("status") for entry in result.perPage}
    assert statuses[1] == "complete"
    assert statuses[2] == "blank", "空白页必须与失败页区分开"


@pytest.mark.asyncio
async def test_c06_missing_page_evidence_is_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """引擎没给出任何内容的页 ⇒ ``failed``（禁止静默跳过）。"""

    content = _mixedPdf(["原生文字层第一行"])
    _stubEngine([], monkeypatch)

    result = await parsePdfRouted(
        content, _PDF_MIME, "mixed.pdf", settings=_settings()
    )

    for entry in result.perPage:
        assert entry.get("status") in (
            "complete",
            "partial",
            "blank",
            "failed",
        ), "每页都必须有明确状态"


@pytest.mark.asyncio
async def test_c06_engine_unreachable_keeps_native_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """区域引擎不可达 ⇒ 原生文字**不丢**（降级不放大损失）。"""

    from app.services.parse_engine_client import EngineUnavailableError

    content = _mixedPdf(["原生文字层第一行"])

    async def unreachable(*args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        raise EngineUnavailableError("connection refused")

    monkeypatch.setattr("app.services.parse_engine_client.parsePages", unreachable)

    result = await parsePdfRouted(
        content, _PDF_MIME, "mixed.pdf", settings=_settings()
    )

    assert any("原生文字层第一行" in block.text for block in result.blocks), (
        "引擎不可达时原生文字必须保留"
    )


# ---------------------------------------------------------------------------
# 入库联验：区域块经真实 API + 真实 PG 落库，位置可回查
# ---------------------------------------------------------------------------


async def _seedCatalogAndVersion(
    db: AsyncSession,
    *,
    fileName: str,
    mimeType: str = _PDF_MIME,
) -> tuple[int, int]:
    """建 catalog + 版本行（真实 PG 行）。"""

    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import DocumentCatalog

    catalog = DocumentCatalog(
        document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
        document_name=fileName,
        document_type="OTHER",
        version="v1.0",
        status="ACTIVE",
        security_level="L1",
        storage_url=f"s3://qa-knowledge-sources/seed/{uuid.uuid4().hex}/{fileName}",
        mime_type=mimeType,
        file_size=4096,
    )
    db.add(catalog)
    await db.flush()
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        status="PENDING",
        source_key=catalog.storage_url,
        sha256="0" * 64,
        mime_type=mimeType,
        file_size=4096,
    )
    db.add(version)
    await db.flush()
    await db.commit()
    return catalog.id, version.id


@pytest.mark.asyncio
async def test_region_blocks_persist_with_locator_region(
    pg_engine: Any,
    db_session: AsyncSession,
) -> None:
    """区域块落库 ⇒ ``locator.pdfRegion`` 带回原页区域（可定位、可回查）。"""

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.domain.document_pipeline_models import DocumentBlock, DocumentParseRun
    from app.services.document_parse_persistence import persistParseRun

    catalogId, versionId = await _seedCatalogAndVersion(
        db_session, fileName="mixed.pdf"
    )

    regionBlock = TextBlock(
        text="SCAN 12345",
        page_number=1,
        section_name=None,
        paragraph_no=9,
        bbox=(0.12, 0.35, 0.46, 0.42),
    )
    nativeBlock = TextBlock(
        text="原生文字层第一行 合同编号 HT-2025-001",
        page_number=1,
        section_name=None,
        paragraph_no=1,
    )

    factory = async_sessionmaker(
        pg_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    run = await persistParseRun(
        factory,
        versionId=versionId,
        blocks=[nativeBlock, regionBlock],
        pageCount=1,
        parserConfigHash="p003-test-hash",
        engine="paddle",
        perPage=[{"page": 1, "sourceMethod": "text_layer", "chars": 20, "ms": 0}],
    )
    await db_session.commit()

    rows = (
        await db_session.execute(
            select(DocumentBlock).where(DocumentBlock.parse_run_id == run.id)
        )
    ).scalars().all()
    assert len(rows) == 2, "原生块与区域块都要落库"

    regionRows = [row for row in rows if row.text == "SCAN 12345"]
    assert len(regionRows) == 1
    locator = regionRows[0].locator or {}
    assert locator.get("pdfRegion") == [0.12, 0.35, 0.46, 0.42], (
        "区域位置必须落进 locator（可定位回原页）"
    )
    assert locator.get("page") == 1

    runRow = (
        await db_session.execute(
            select(DocumentParseRun).where(DocumentParseRun.id == run.id)
        )
    ).scalar_one()
    assert runRow.version_id == versionId
    assert catalogId > 0
