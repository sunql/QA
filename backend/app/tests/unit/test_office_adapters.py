"""Office 适配器单测（批 2b-ii）：DOCX 文档流顺序 + XLSX/XLS 行级化。

夹具：DOCX/XLSX 在内存构造（``io.BytesIO``），避免二进制时间戳混进
「同输入不同字节」的假差异；.xls（BIFF8）由 xlwt 一次性生成并入库
（``fixtures/minimal.xls``）—— xlrd 2.x 只读，测试不依赖生成器。
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from app.services.document_parser import parse_document

DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)
XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
XLS_MIME = "application/vnd.ms-excel"
_FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def _makeXlsx(sheets: dict[str, list[list[object]]]) -> bytes:
    """用 openpyxl 在内存构造 XLSX（首个 sheet 用活动表，避免多余空表）。"""
    from openpyxl import Workbook

    wb = Workbook()
    firstName = next(iter(sheets))
    ws = wb.active
    ws.title = firstName
    for row in sheets[firstName]:
        ws.append(row)
    for name, rows in list(sheets.items())[1:]:
        ws = wb.create_sheet(title=name)
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _makeDocx(
    paras: list[tuple[str | None, str]], tables: list[list[list[str]]]
) -> bytes:
    """(style, text) 段落序列 + 表格 → docx bytes。``None`` = 正文样式。"""
    from docx import Document

    doc = Document()
    for style, text in paras:
        doc.add_paragraph(text, style=style) if style else doc.add_paragraph(text)
    for rows in tables:
        table = doc.add_table(rows=len(rows), cols=len(rows[0]))
        for rowIndex, row in enumerate(rows):
            for colIndex, cell in enumerate(row):
                table.rows[rowIndex].cells[colIndex].text = cell
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _makeInterleavedDocx() -> bytes:
    """段落 → 表格 → 段落：验证 body 迭代保留真实文档流顺序。"""
    from docx import Document

    doc = Document()
    doc.add_paragraph("前段")
    table = doc.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text = "批次"
    table.rows[0].cells[1].text = "金额"
    table.rows[1].cells[0].text = "1"
    table.rows[1].cells[1].text = "100万"
    doc.add_paragraph("后段")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_docx_table_blocks_emitted() -> None:
    content = _makeDocx(
        paras=[("Heading 1", "付款条款"), (None, "按以下表格执行。")],
        tables=[[["批次", "金额"], ["1", "100万"], ["2", "200万"]]],
    )
    blocks = await parse_document(content, DOCX_MIME, "t.docx")
    types = [block.block_type for block in blocks]
    assert "table" in types
    tableBlock = next(block for block in blocks if block.block_type == "table")
    assert tableBlock.table_data["header"] == ["批次", "金额"]
    assert len(tableBlock.table_data["rows"]) == 2
    # markdown 文本沿用既有渲染，表头 + 分隔行 + 两数据行
    assert tableBlock.text.startswith("| 批次 | 金额 |")


@pytest.mark.asyncio
async def test_docx_heading_stack_builds_section_path() -> None:
    content = _makeDocx(
        paras=[
            ("Heading 1", "第一章"),
            ("Heading 2", "1.1 交付"),
            (None, "正文A"),
        ],
        tables=[],
    )
    blocks = await parse_document(content, DOCX_MIME, "t.docx")
    body = blocks[-1]
    assert body.section_path == ["第一章", "1.1 交付"]
    assert body.section_name == "1.1 交付"


@pytest.mark.asyncio
async def test_docx_body_order_interleaves_paragraphs_and_tables() -> None:
    blocks = await parse_document(_makeInterleavedDocx(), DOCX_MIME, "t.docx")
    assert [block.block_type for block in blocks] == ["text", "table", "text"]
    assert [block.text for block in blocks if block.block_type == "text"] == [
        "前段",
        "后段",
    ]


@pytest.mark.asyncio
async def test_docx_table_inherits_current_heading() -> None:
    content = _makeDocx(
        paras=[("Heading 1", "第一章"), ("Heading 2", "1.2 付款")],
        tables=[[["批次", "金额"], ["1", "100万"]]],
    )
    blocks = await parse_document(content, DOCX_MIME, "t.docx")
    tableBlock = next(block for block in blocks if block.block_type == "table")
    assert tableBlock.section_name == "1.2 付款"
    assert tableBlock.section_path == ["第一章", "1.2 付款"]


@pytest.mark.asyncio
async def test_docx_empty_table_skipped() -> None:
    content = _makeDocx(
        paras=[(None, "只有正文")],
        tables=[[["", ""], ["", ""]]],
    )
    blocks = await parse_document(content, DOCX_MIME, "t.docx")
    assert [block.block_type for block in blocks] == ["text"]


# ---------------------------------------------------------------------------
# XLSX（批 2b-ii Task 2）：行级化 + 单元格范围 locator + 合并区 + 截断
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_xlsx_row_level_blocks_with_cell_range() -> None:
    content = _makeXlsx(
        {"报价": [["品名", "单价"], ["螺栓", "0.5"], ["垫片", "0.2"]]}
    )
    blocks = await parse_document(content, XLSX_MIME, "t.xlsx")
    tableBlocks = [b for b in blocks if b.block_type == "table"]
    rowBlocks = [b for b in blocks if b.block_type == "table_row"]

    assert len(tableBlocks) == 1
    table = tableBlocks[0]
    assert table.table_data["header"] == ["品名", "单价"]
    assert table.locator["sheet"] == "报价"
    assert table.locator["cellRange"] == "A1:B3"
    assert table.locator["visible"] is True
    assert table.section_name == "报价"

    assert len(rowBlocks) == 2
    first = rowBlocks[0]
    loc = first.locator or {}
    assert loc["sheet"] == "报价"
    assert loc["cellRange"] == "A2:B2"  # 数据从第 2 行起（表头占 1）
    assert loc["rowStart"] == 2 and loc["rowEnd"] == 2
    assert "螺栓" in first.text and "单价" in first.text  # 表头上下文
    # table 块在前，行块紧随其后
    assert blocks.index(table) < blocks.index(rowBlocks[0])


@pytest.mark.asyncio
async def test_xlsx_merged_region_preserved_and_expanded_to_top_left() -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "合并"
    ws.append(["合并表头", None])
    ws.append(["螺栓", "0.5"])
    ws.merge_cells("A1:B1")
    buf = io.BytesIO()
    wb.save(buf)

    blocks = await parse_document(buf.getvalue(), XLSX_MIME, "t.xlsx")
    table = next(b for b in blocks if b.block_type == "table")
    merged = table.table_data["mergedRegions"]
    assert merged == [{"range": "A1:B1", "topLeftValue": "合并表头"}]
    # 非左上角格显式填充左上角值（openpyxl 读值为 None，不填充会丢语义）
    assert table.table_data["header"] == ["合并表头", "合并表头"]


@pytest.mark.asyncio
async def test_xlsx_hidden_sheet_and_print_area_in_locator() -> None:
    from openpyxl import Workbook

    wb = Workbook()
    visibleSheet = wb.active
    visibleSheet.title = "报价"
    visibleSheet.append(["品名", "单价"])
    visibleSheet.append(["螺栓", "0.5"])
    visibleSheet.print_area = "A1:B2"
    hiddenSheet = wb.create_sheet("隐藏")
    hiddenSheet.append(["x", "y"])
    hiddenSheet.sheet_state = "hidden"
    buf = io.BytesIO()
    wb.save(buf)

    blocks = await parse_document(buf.getvalue(), XLSX_MIME, "t.xlsx")
    visibleTable = next(
        b
        for b in blocks
        if b.block_type == "table" and b.locator["sheet"] == "报价"
    )
    assert visibleTable.locator["visible"] is True
    assert visibleTable.locator["printArea"].endswith("$A$1:$B$2")

    hiddenTable = next(
        b
        for b in blocks
        if b.block_type == "table" and b.locator["sheet"] == "隐藏"
    )
    assert hiddenTable.locator["visible"] is False
    assert "printArea" not in hiddenTable.locator


@pytest.mark.asyncio
async def test_xlsx_large_sheet_truncation_marked_not_silent() -> None:
    rows = [["品名", "数量"]] + [[f"item{i}", i] for i in range(2100)]
    content = _makeXlsx({"大表": rows})
    blocks = await parse_document(content, XLSX_MIME, "t.xlsx")
    tableBlock = next(b for b in blocks if b.block_type == "table")
    assert tableBlock.table_data.get("truncated") is True
    assert tableBlock.locator["rowEnd"] == 2000  # 截断诚实：不冒充全表
    rowBlocks = [b for b in blocks if b.block_type == "table_row"]
    assert len(rowBlocks) <= 2000
    # 明确截断标记仍在文本里（原文数，不冒充全表）
    assert "已截断到前 2000 行" in tableBlock.text
    assert "原 sheet 共 2101 行" in tableBlock.text


# ---------------------------------------------------------------------------
# XLS / BIFF8（批 2b-ii Task 2）：与 XLSX 同一输出形状
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_xls_biff8_minimal_reading() -> None:
    """真实 .xls（BIFF8）fixture：xlrd 读值 → table + table_row，共享 locator 形状。"""
    fixturePath = _FIXTURES / "minimal.xls"
    assert fixturePath.exists(), f"missing fixture: {fixturePath}"

    blocks = await parse_document(
        fixturePath.read_bytes(), XLS_MIME, "minimal.xls"
    )
    tableBlocks = [b for b in blocks if b.block_type == "table"]
    rowBlocks = [b for b in blocks if b.block_type == "table_row"]
    assert len(tableBlocks) == 1
    table = tableBlocks[0]
    assert table.locator["sheet"] == "客户"
    assert table.table_data["header"] == ["名称", "城市"]
    assert table.locator["cellRange"] == "A1:B3"
    assert table.locator["visible"] is True

    assert len(rowBlocks) == 2
    assert rowBlocks[0].locator["cellRange"] == "A2:B2"
    assert "A 公司" in rowBlocks[0].text and "城市" in rowBlocks[0].text
