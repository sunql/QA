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
from app.tests._pdf_support import makePdf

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

#: 共享夹具（``app/tests/_pdf_support.py``）—— reportlab 造多页 PDF 的唯一实现
_makePdf = makePdf


def _enableRouting(monkeypatch: pytest.MonkeyPatch, engine: str = "docling") -> None:
    monkeypatch.setenv("PARSE_ENGINE_URL", "http://parse-engine:8100")
    monkeypatch.setenv("PARSE_ENGINE_NAME", engine)
    from app.config import getSettings

    getSettings.cache_clear()


async def _collectBlocks(pdfBytes: bytes) -> list[TextBlock]:
    return await parse_document(pdfBytes, "application/pdf", "a.pdf")


# ---------------------------------------------------------------------------
# 1. 回归底线：URL 空 = 现状；URL 开 + 纯文字档 = 与现状逐块一致
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_empty_url_is_equivalent_to_current_parser_on_corpus() -> None:
    """A5 真实语料：URL 空 ⇒ 与现路径块级一致（engineUsed=None）。

    这是 **URL 空委托**的用例（``parsePdfRouted`` 直接调 ``parse_document``）——
    它锁的是「开关关闭 = 零行为变化」，**不是**路由抽取器与现状的等价性；
    后者的验收线见下方 ``test_routed_text_layer_path_is_block_equivalent_to_legacy``。
    """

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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "label",
    ["a5-corpus", "synthetic-3page"],
)
async def test_routed_text_layer_path_is_block_equivalent_to_legacy(
    monkeypatch: pytest.MonkeyPatch, label: str
) -> None:
    """**真等价验收线**：URL 开、纯文字档 ⇒ 路由抽取器输出 == 现状 ``parse_document``。

    与上方 URL 空的用例不同，本用例强制走**生产路由路径**
    （``extractTextLayerPerPage`` + ``_blocksFromPageText``），且断言块级
    （页码/段号/章节/文本）与 legacy 完全一致。若有人改动逐页段号或页序，
    这里会立刻变红 —— 否则「URL 打开后 chunk 的 page_number/paragraphNo
    漂移」会静默穿过全套测试。

    纯文字档 ⇒ 没有无文字页，sidecar 一次都不会被调用（用 boom 证明）。
    """

    _enableRouting(monkeypatch)
    # ⚠️ V1.3 C01：表格恢复默认开（``PARSE_TABLE_RECOVERY_ENABLED``）⇒ 含表格的
    # 语料（a5-corpus 有交付批次表）路由输出会多出表格块 —— 那是 C01 的**有意**
    # 行为变化（单测见 test_pdf_table_recovery.py）。本用例测的是「**路由抽取器**
    # 的输出 == legacy」⇒ 关掉表格恢复再比，保持这条等价性验收线的原意。
    monkeypatch.setenv("PARSE_TABLE_RECOVERY_ENABLED", "false")
    from app.config import getSettings

    getSettings.cache_clear()

    async def boom(*args: Any, **kwargs: Any) -> EnginePageResult:
        raise AssertionError("纯文字档的等价性用例不得调用 sidecar")

    monkeypatch.setattr(parse_engine_client, "parsePages", boom)

    if label == "a5-corpus":
        corpus = _CORPUS_DIR / "contract_001.pdf"
        assert corpus.exists(), f"A5 语料缺失：{corpus}"
        content = corpus.read_bytes()
        filename = corpus.name
    else:
        content = _makePdf(["第一页正文", "第二页正文", "第三页正文"])
        filename = "synthetic-3page.pdf"

    routed = await parsePdfRouted(content, "application/pdf", filename)
    legacy = await _collectBlocks(content)

    # 块级全等：text/page_number/section_name/paragraph_no（含扩展默认字段）
    assert routed.blocks == legacy
    # perPage 按原页号升序、每页一条，且全部走文字层（没有一页落到引擎）
    assert [entry["page"] for entry in routed.perPage] == sorted(
        {block.page_number for block in routed.blocks}
    )
    assert {entry["sourceMethod"] for entry in routed.perPage} == {"text_layer"}
    assert routed.engineUsed == "docling", "URL 开 ⇒ 记录路由目标（Task 4 区分实调）"
    assert routed.fallbackUsed is False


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
        {"page": 1, "sourceMethod": "text_layer", "chars": 5, "ms": 0, "status": "complete"},
        {"page": 2, "sourceMethod": "engine_ocr", "chars": 7, "ms": 25, "status": "complete"},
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

    # 硬编码单点断言（防止两个实现一起漂） + 与 legacy 的块级等价（真验收线）
    assert [b.text for b in routed.blocks] == ["只有文字"]
    assert routed.blocks == await parse_document(content, "application/pdf", "text.pdf")
    assert routed.perPage == [
        {"page": 1, "sourceMethod": "text_layer", "chars": 4, "ms": 0, "status": "complete"}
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


# ---------------------------------------------------------------------------
# 7. 批 4b T7：纯图扫描 PDF（blocks=[] + sidecar images 非空）交给图片管线
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scanned_pdf_with_only_image_objects_does_not_raise(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """无文字层 + sidecar 只回 image/chart 对象 ⇒ 不抛，图片留给 Worker 产块。

    这是 T7 端到端冒烟的真实缺陷：若在此处抛 ``DocumentParserError``，扫描页
    图片对象永远到不了图片管线（G8 无法入库）。
    """

    _enableRouting(monkeypatch)
    content = _makePdf([None])

    async def imagesOnly(
        pdfBytes: bytes, pagesNeedingOcr: list[int], engine: str, dpi: int, **kwargs: Any
    ) -> EnginePageResult:
        return EnginePageResult(
            blocks=[],
            perPage=[{"page": 1, "sourceMethod": "engine_ocr", "chars": 0, "ms": 10}],
            engine="docling",
            images=[
                {
                    "page": 1,
                    "bbox": [0.1, 0.2, 0.3, 0.4],
                    "label": "image",
                    "image_b64": "ZmFrZS1wbmc=",
                }
            ],
        )

    monkeypatch.setattr(parse_engine_client, "parsePages", imagesOnly)

    routed = await parsePdfRouted(content, "application/pdf", "scan.pdf")

    assert routed.blocks == []
    assert len(routed.images) == 1
    assert routed.images[0]["page"] == 1
    assert routed.engineUsed == "docling"
    assert routed.fallbackUsed is False


@pytest.mark.asyncio
async def test_image_only_page_is_not_marked_failed_in_per_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """有图片对象但无文本块的页 ⇒ perPage 记 engine_ocr / chars=0（M3）。"""

    _enableRouting(monkeypatch)
    content = _makePdf([None])

    async def imagesButNoText(
        pdfBytes: bytes, pagesNeedingOcr: list[int], engine: str, dpi: int, **kwargs: Any
    ) -> EnginePageResult:
        return EnginePageResult(
            blocks=[],
            perPage=[{"page": 1, "sourceMethod": "failed", "chars": 0, "ms": 20000}],
            engine="docling",
            images=[
                {
                    "page": 1,
                    "bbox": [0.1, 0.2, 0.3, 0.4],
                    "label": "image",
                    "image_b64": "ZmFrZS1wbmc=",
                }
            ],
        )

    monkeypatch.setattr(parse_engine_client, "parsePages", imagesButNoText)

    routed = await parsePdfRouted(content, "application/pdf", "scan.pdf")

    assert routed.blocks == []
    assert routed.perPage == [
        {"page": 1, "sourceMethod": "engine_ocr", "chars": 0, "ms": 20000, "status": "complete"}
    ]


@pytest.mark.asyncio
async def test_scanned_pdf_without_images_still_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """blocks=[] 且 images=[] ⇒ 没有图片可救，保持既有解析错误语义。"""

    _enableRouting(monkeypatch)
    content = _makePdf([None])

    async def noTextNoImages(
        pdfBytes: bytes, pagesNeedingOcr: list[int], engine: str, dpi: int, **kwargs: Any
    ) -> EnginePageResult:
        return EnginePageResult(
            blocks=[],
            perPage=[{"page": 1, "sourceMethod": "failed", "chars": 0, "ms": 20000}],
            engine="docling",
            images=[],
            warnings=("page 1 timed out",),
        )

    monkeypatch.setattr(parse_engine_client, "parsePages", noTextNoImages)

    with pytest.raises(DocumentParserError):
        await parsePdfRouted(content, "application/pdf", "scan.pdf")
