"""表格恢复的**误检防护**（V1.4 C01.02 —— 真实副本上发现的三类误拼/错序）。

真实副本（产品宣传册 + 系统手册，20 页）实跑定位到三类候选版回归：

1. **整页吞没**：设计版面的装饰框被 pdfplumber 判成 **1 列大表** ⇒ 整页文字
   进单个表头格（段落结构丢失）⇒ 列数 < 2 的网格不认为表；
2. **卡片版面错序**：无表头的 2×2 卡片网格被当表 ⇒ 页块被替换后
   「表外文字在前、卡片在后」⇒ 阅读顺序与视觉顺序相反 ⇒ 页面任一网格
   **无表头** ⇒ 保守回退文字层（内容不丢，只放弃结构增强）；
3. **跨页误拼**：同页/隔页的**同表头异表**被拼成一张逻辑表 ⇒ 合并只允许
   **相邻页**（``candidate.pageNo == 前表末来源页 + 1``）。
"""

from __future__ import annotations

import io

import pytest

from app.services.document_parser import parsePdfRouted
from app.services.pdf_table_recovery import (
    MIN_TABLE_COLUMNS,
    extractPageContent,
    mergeCrossPageTables,
    pageTablesHaveHeader,
)


def _settings(monkeypatch: pytest.MonkeyPatch, url: str = "http://engine:8100"):
    monkeypatch.setenv("PARSE_ENGINE_URL", url)
    monkeypatch.setenv("PARSE_ENGINE_NAME", "paddle")
    from app.config import getSettings

    getSettings.cache_clear()
    return getSettings()


@pytest.fixture(autouse=True)
def _clearSettings() -> None:
    from app.config import getSettings

    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


def _decorativeFramePdf() -> bytes:
    """整页 1 列装饰框（宣传册版式）：框内是正文段落，不是表。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Table, TableStyle

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFont("Helvetica", 10)
    pdf.drawString(72, 500, "intro paragraph outside")
    grid = [["whole page of marketing copy in one cell"], ["second band"]]
    table = Table(grid, colWidths=[450], rowHeights=[300, 200])
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.6, "black"),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
            ]
        )
    )
    table.wrapOn(pdf, 450, 600)
    table.drawOn(pdf, 60, 100)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _cardGridPdf() -> bytes:
    """卡片版面（宣传册第 2 页版式）：无表头 2×2 网格 + 页面正文。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Table, TableStyle

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFont("Helvetica", 10)
    pdf.drawString(72, 300, "diagram caption paragraph")
    grid = [
        ["", "card one body text"],
        ["", ""],
    ]
    table = Table(grid, colWidths=[200, 200], rowHeights=[80, 40])
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.6, "black"),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
            ]
        )
    )
    table.wrapOn(pdf, 400, 120)
    table.drawOn(pdf, 60, 400)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def test_single_column_frame_is_not_a_table() -> None:
    """列数 < 2 的整页装饰框不产表（正文回文字层，结构不吞没）。"""

    assert MIN_TABLE_COLUMNS >= 2, "装饰框防线：1 列网格不认为表"
    pages = extractPageContent(_decorativeFramePdf())
    assert pages[1].tables == (), "1 列大框不得判成表"


@pytest.mark.asyncio
async def test_headerless_grid_page_keeps_text_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """无表头网格的页保守回退：文字层块原样保留（阅读顺序不被打乱）。"""

    _settings(monkeypatch)
    content = _cardGridPdf()
    result = await parsePdfRouted(content, "application/pdf", "cards.pdf")

    pageBlocks = [b for b in result.blocks if b.page_number == 1]
    assert pageBlocks, "页面块不得丢失"
    texts = [b.text for b in pageBlocks]
    assert any("card one body text" in text for text in texts), "卡片文字必须在"
    assert any("diagram caption" in text for text in texts), "表外文字必须在"
    assert all(
        getattr(b, "block_type", "text") != "table" for b in pageBlocks
    ), "无表头网格页不得产表块（回退文字层）"


def test_page_tables_have_header_predicate() -> None:
    """页面守卫谓词：全部带表头 ⇒ True；任一无表头 ⇒ False。"""

    from app.services.pdf_table_recovery import PageTable

    headered = PageTable(
        pageNo=1,
        grid=(("a", "b"), ("1", "2")),
        spans=(),
        bbox=(0.0, 0.0, 1.0, 1.0),
    )
    headerless = PageTable(
        pageNo=1,
        grid=(("", "card"), ("", "")),
        spans=(),
        bbox=(0.0, 0.0, 1.0, 1.0),
    )
    assert pageTablesHaveHeader([headered]) is True
    assert pageTablesHaveHeader([headered, headerless]) is False
    assert pageTablesHaveHeader([]) is False


def _pageTable(pageNo: int, grid: tuple, bbox: tuple) -> object:
    from app.services.pdf_table_recovery import PageTable

    return PageTable(pageNo=pageNo, grid=grid, spans=(), bbox=bbox)


_HEADER = ("字段", "说明")
_GRID = ((_HEADER), ("provider", "openai"), ("weight", "加权"))


def test_same_page_same_header_tables_not_merged() -> None:
    """同页同表头异表：不再拼成一张（相邻异表不得误拼）。"""

    tables = mergeCrossPageTables(
        [
            _pageTable(1, _GRID, (0.1, 0.1, 0.9, 0.4)),
            _pageTable(1, _GRID, (0.1, 0.6, 0.9, 0.9)),
        ]
    )
    assert len(tables) == 2, "同页两张同表头表 = 两张独立表"
    assert tables[0].sourcePages == (1,)
    assert tables[1].sourcePages == (1,)


def test_non_adjacent_page_same_header_tables_not_merged() -> None:
    """隔页（中间无表）同表头：不再拼成一张。"""

    tables = mergeCrossPageTables(
        [
            _pageTable(1, _GRID, (0.1, 0.1, 0.9, 0.4)),
            _pageTable(3, _GRID, (0.1, 0.1, 0.9, 0.4)),
        ]
    )
    assert len(tables) == 2, "页 1 与页 3 不相邻 ⇒ 不合并"
    assert [t.sourcePages for t in tables] == [(1,), (3,)]


def test_adjacent_page_same_header_still_merged() -> None:
    """真跨页续表（相邻页 + 同表头）：合并行为保持（V1.3 C05 底线）。"""

    tables = mergeCrossPageTables(
        [
            _pageTable(1, _GRID, (0.1, 0.1, 0.9, 0.4)),
            _pageTable(2, _GRID, (0.1, 0.1, 0.9, 0.4)),
        ]
    )
    assert len(tables) == 1
    assert tables[0].sourcePages == (1, 2)
    assert len(tables[0].rows) == 4, "重复表头不入数据行：2 + 2 = 4"
