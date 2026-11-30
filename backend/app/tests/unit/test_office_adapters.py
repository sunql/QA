"""Office 适配器单测（批 2b-ii Task 1）：DOCX 文档流顺序 + 标题层级 + 表格。

夹具全部在内存构造（``io.BytesIO``）：python-docx 包内含时间戳，提交二进制
会让「同输入不同字节」的假差异混进测试；这里只断言**提取文本/块形状**。
"""

from __future__ import annotations

import io

import pytest

from app.services.document_parser import parse_document

DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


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
