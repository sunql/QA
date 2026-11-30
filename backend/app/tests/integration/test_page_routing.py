"""批 2b-i Task 3：Worker 侧**逐页路由**（文字层直抽 + sidecar OCR + tesseract 降级）。

回归底线：``PARSE_ENGINE_URL`` 为空 ⇒ ``parsePdfRouted`` 与现状 ``parse_document``
**逐块等价**（A5 真实语料 + 合成多页 PDF 各对拍一次）。

路由路径（URL 非空）要覆盖：
- 文字页直抽、无文字页送 sidecar；引擎返回的**子集页号**必须重映射回原页号；
- 只送无文字层页（文字页零引擎调用）；
- sidecar 连接拒绝/HTTP 不可达 ⇒ 整档降级现有 pytesseract 路径；
- 单页 failed ⇒ 该页 failed，其余页照常（不拖垮整档）。

本文件放 integration 目录（与本批其它任务同套夹具），路由本身不依赖 PG。
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest

from app.services import parse_engine_client
from app.services.document_parser import (
    DocumentParserError,
    TextBlock,
    extractTextLayerPerPage,
    parse_document,
    parsePdfRouted,
)
from app.services.parse_engine_client import EnginePageResult, EngineUnavailableError

_CORPUS_DIR = Path(__file__).resolve().parents[3] / "scripts" / "eval" / "corpus"


@pytest.fixture(autouse=True)
def _clearSettings() -> None:
    from app.config import getSettings

    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


# ---------------------------------------------------------------------------
# 夹具：合成 PDF（None = 无文字层空白页，模拟扫描页）
# ---------------------------------------------------------------------------


def _makePdf(pageTexts: list[str | None]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for text in pageTexts:
        if text is not None:
            c.setFont("STSong-Light", 14)
            c.drawString(72, 720, text)
        c.showPage()
    c.save()
    return buf.getvalue()


def _enableRouting(monkeypatch: pytest.MonkeyPatch, engine: str = "docling") -> None:
    monkeypatch.setenv("PARSE_ENGINE_URL", "http://parse-engine:8100")
    monkeypatch.setenv("PARSE_ENGINE_NAME", engine)
    from app.config import getSettings

    getSettings.cache_clear()


async def _collectBlocks(pdfBytes: bytes) -> list[TextBlock]:
    return await parse_document(pdfBytes, "application/pdf", "a.pdf")


# ---------------------------------------------------------------------------
# 1. 回归底线：URL 空 = 现状
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_empty_url_is_equivalent_to_current_parser_on_corpus() -> None:
    """A5 真实语料：URL 空 ⇒ 与现路径块级一致（engineUsed=None）。"""

    corpus = _CORPUS_DIR / "contract_001.pdf"
    assert corpus.exists(), f"A5 语料缺失：{corpus}"
    content = corpus.read_bytes()

    routed = await parsePdfRouted(content, "application/pdf", corpus.name)
    current = await _collectBlocks(content)

    assert routed.blocks == current
    assert routed.engineUsed is None
    assert routed.fallbackUsed is False


@pytest.mark.asyncio
async def test_empty_url_is_equivalent_to_current_parser_on_multipage() -> None:
    content = _makePdf(["第一页正文", "第二页正文", None, "第四页正文"])

    routed = await parsePdfRouted(content, "application/pdf", "mixed.pdf")
    current = await _collectBlocks(content)

    assert routed.blocks == current


# ---------------------------------------------------------------------------
# 2. 逐页文字层探测
# ---------------------------------------------------------------------------


def test_extract_text_layer_per_page_marks_scan_pages_empty() -> None:
    content = _makePdf(["文字页", None])

    pages = extractTextLayerPerPage(content)

    assert set(pages) == {1, 2}
    assert [b.text for b in pages[1]] == ["文字页"]
    assert pages[2] == [], "无文字层页必须是空列表（路由据此送 sidecar）"


# ---------------------------------------------------------------------------
# 3. 混合文档：文字页直抽 + 扫描页 sidecar OCR（页号重映射）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hybrid_routing_text_layer_plus_engine_ocr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enableRouting(monkeypatch)
    content = _makePdf(["第一页文字", None])  # page 2 无文字层
    calls: list[tuple[Any, ...]] = []

    async def fakeParsePages(
        pdfBytes: bytes, pagesNeedingOcr: list[int], engine: str, dpi: int, **kwargs: Any
    ) -> EnginePageResult:
        calls.append((pagesNeedingOcr, engine, dpi))
        # sidecar 只看到子集（原 page 2 = 子集 page 1），客户端已重映射回 2
        return EnginePageResult(
            blocks=[
                {
                    "type": "text",
                    "text": "第二页扫描文字",
                    "page": 2,
                    "sectionName": None,
                    "tableData": None,
                    "bbox": None,
                }
            ],
            perPage=[
                {"page": 2, "sourceMethod": "engine_ocr", "chars": 7, "ms": 25}
            ],
            engine="docling",
            warnings=(),
        )

    monkeypatch.setattr(parse_engine_client, "parsePages", fakeParsePages)

    routed = await parsePdfRouted(content, "application/pdf", "mixed.pdf")

    assert calls == [([2], "docling", 150)]
    assert [b.page_number for b in routed.blocks] == [1, 2]
    assert routed.blocks[1].text == "第二页扫描文字"
    assert routed.perPage == [
        {"page": 1, "sourceMethod": "text_layer", "chars": 5, "ms": 0},
        {"page": 2, "sourceMethod": "engine_ocr", "chars": 7, "ms": 25},
    ]
    assert routed.engineUsed == "docling"
    assert routed.fallbackUsed is False


@pytest.mark.asyncio
async def test_pure_text_pdf_never_calls_sidecar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enableRouting(monkeypatch)

    async def boom(*args: Any, **kwargs: Any) -> EnginePageResult:
        raise AssertionError("纯文字层 PDF 不得调用 sidecar")

    monkeypatch.setattr(parse_engine_client, "parsePages", boom)
    content = _makePdf(["只有文字"])

    routed = await parsePdfRouted(content, "application/pdf", "text.pdf")

    assert [b.text for b in routed.blocks] == ["只有文字"]
    assert routed.perPage == [
        {"page": 1, "sourceMethod": "text_layer", "chars": 4, "ms": 0}
    ]
    assert routed.fallbackUsed is False


# ---------------------------------------------------------------------------
# 4. sidecar 不可达 ⇒ 整档降级 pytesseract
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sidecar_unreachable_degrades_to_pytesseract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enableRouting(monkeypatch)
    content = _makePdf([None])  # 全扫描档
    ocrCalls: list[bytes] = []

    from app.services import document_parser

    def fakeOcr(pdfBytes: bytes) -> list[TextBlock]:
        ocrCalls.append(pdfBytes)
        return [TextBlock("OCR 兜底文字", 1, None, 1)]

    async def unreachable(*args: Any, **kwargs: Any) -> EnginePageResult:
        raise EngineUnavailableError("connection refused")

    monkeypatch.setattr(parse_engine_client, "parsePages", unreachable)
    monkeypatch.setattr(document_parser, "_parsePdfWithOcr", fakeOcr)

    routed = await parsePdfRouted(content, "application/pdf", "scan.pdf")

    assert len(ocrCalls) == 1, "不可达必须走现有 pdftoppm+pytesseract 整档兜底"
    assert [b.text for b in routed.blocks] == ["OCR 兜底文字"]
    assert routed.engineUsed == "tesseract_fallback"
    assert routed.fallbackUsed is True
    assert [(e["page"], e["sourceMethod"]) for e in routed.perPage] == [
        (1, "tesseract_fallback")
    ]


# ---------------------------------------------------------------------------
# 5. 单页 failed 不拖垮整档
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_single_failed_engine_page_does_not_fail_the_document(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enableRouting(monkeypatch)
    content = _makePdf([None, None, "第三页文字"])

    async def fakeParsePages(
        pdfBytes: bytes, pagesNeedingOcr: list[int], engine: str, dpi: int, **kwargs: Any
    ) -> EnginePageResult:
        return EnginePageResult(
            blocks=[
                {
                    "type": "text",
                    "text": "第一页扫描",
                    "page": 1,
                    "sectionName": None,
                    "tableData": None,
                    "bbox": None,
                }
            ],
            perPage=[
                {"page": 1, "sourceMethod": "engine_ocr", "chars": 4, "ms": 12},
                {"page": 2, "sourceMethod": "failed", "chars": 0, "ms": 20000},
            ],
            engine="docling",
            warnings=("page 2 timed out",),
        )

    monkeypatch.setattr(parse_engine_client, "parsePages", fakeParsePages)

    routed = await parsePdfRouted(content, "application/pdf", "partial.pdf")

    assert [b.page_number for b in routed.blocks] == [1, 3]
    assert [b.text for b in routed.blocks] == ["第一页扫描", "第三页文字"]
    perPage = {entry["page"]: entry["sourceMethod"] for entry in routed.perPage}
    assert perPage == {1: "engine_ocr", 2: "failed", 3: "text_layer"}
    assert routed.engineUsed == "docling"


# ---------------------------------------------------------------------------
# 6. 非 PDF：URL 开着也不改变现状（路由只针对 PDF）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_non_pdf_keeps_legacy_path_even_with_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _enableRouting(monkeypatch)

    routed = await parsePdfRouted(b"hello world", "text/plain", "a.txt")

    assert [b.text for b in routed.blocks] == ["hello world"]
    assert routed.engineUsed is None
    assert routed.perPage == []


@pytest.mark.asyncio
async def test_all_engine_pages_failed_raises_like_current_parser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """全扫描档、sidecar 可用但所有页 failed ⇒ 不冒充空结果，沿用解析错误语义。"""

    _enableRouting(monkeypatch)
    content = _makePdf([None])

    async def allFailed(
        pdfBytes: bytes, pagesNeedingOcr: list[int], engine: str, dpi: int, **kwargs: Any
    ) -> EnginePageResult:
        return EnginePageResult(
            blocks=[],
            perPage=[{"page": 1, "sourceMethod": "failed", "chars": 0, "ms": 20000}],
            engine="docling",
            warnings=("page 1 timed out",),
        )

    monkeypatch.setattr(parse_engine_client, "parsePages", allFailed)

    with pytest.raises(DocumentParserError):
        await parsePdfRouted(content, "application/pdf", "scan.pdf")
