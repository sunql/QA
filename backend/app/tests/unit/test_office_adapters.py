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
PPTX_MIME = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
)
_FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def _makePptx(slides: list[dict]) -> bytes:
    """在内存构造 PPTX（标题 + 正文 + 可选表格 + 可选备注）。

    ``slides`` 每项：``title``（标题占位符）、``texts``（正文内容占位符
    的多段）、``table``（二维单元格）、``notes``（演讲者备注）。用
    「Title and Content」版式（layout 1）——标题占位符与内容占位符都是
    真实 placeholder，避免测试依赖文本框的手工顺序。
    """
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    for spec in slides:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        title = spec.get("title")
        if title:
            slide.shapes.title.text = title
        texts = spec.get("texts") or []
        if texts:
            body = slide.placeholders[1].text_frame
            body.paragraphs[0].text = texts[0]
            for text in texts[1:]:
                body.add_paragraph().text = text
        tableRows = spec.get("table")
        if tableRows:
            rows = len(tableRows)
            cols = len(tableRows[0])
            gfx = slide.shapes.add_table(
                rows, cols, Inches(1), Inches(2), Inches(8), Inches(3)
            )
            for rowIndex, row in enumerate(tableRows):
                for colIndex, cell in enumerate(row):
                    gfx.table.rows[rowIndex].cells[colIndex].text = cell
        notes = spec.get("notes")
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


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


@pytest.mark.asyncio
async def test_docx_table_row_blocks_inherit_section_path() -> None:
    """DOCX 表格在 ``[第一章, 1.2 付款]`` 下：Worker 展开的行块保留面包屑。"""
    from app.services.document_table_blocks import expandTableRows

    content = _makeDocx(
        paras=[("Heading 1", "第一章"), ("Heading 2", "1.2 付款")],
        tables=[[["批次", "金额"], ["1", "100万"]]],
    )
    blocks = await parse_document(content, DOCX_MIME, "t.docx")
    expanded = expandTableRows(blocks)
    rowBlocks = [b for b in expanded if b.block_type == "table_row"]
    assert rowBlocks
    assert all(b.section_path == ["第一章", "1.2 付款"] for b in rowBlocks)
    assert all(b.section_name == "1.2 付款" for b in rowBlocks)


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
async def test_xlsx_merged_region_kept_top_left_only() -> None:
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
    # 值只留在左上角，其余格空（合并区间元数据由 mergedRegions 携带）。
    # 复制满整行会撑大 header/cellRange，行块出现同一串空标签对。
    assert table.table_data["header"] == ["合并表头", ""]


def _makeSparseRawXlsx() -> bytes:
    """手工 OOXML：一行里只有 A1 + C1（省略 B1），用于 raw 兜底定位回归。"""
    import zipfile

    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    relNs = (
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    )
    pkgNs = "http://schemas.openxmlformats.org/package/2006/relationships"
    workbook = (
        f'<workbook xmlns="{ns}" xmlns:r="{relNs}">'
        '<sheets><sheet name="稀疏" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels = (
        f'<Relationships xmlns="{pkgNs}">'
        f'<Relationship Id="rId1" Type="{relNs}/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    sheet = (
        f'<worksheet xmlns="{ns}"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>品名</t></is></c>'
        '<c r="C1" t="inlineStr"><is><t>备注</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>螺栓</t></is></c>'
        '<c r="C2" t="inlineStr"><is><t>含税</t></is></c></row>'
        "</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_xlsx_raw_fallback_honors_sparse_cell_refs() -> None:
    """raw 兜底：列号取 ``r`` 引用，稀疏列（A1+C1）不得错配到 B 列。"""
    from app.services.office_adapters import _parseXlsxRawFallback

    blocks = _parseXlsxRawFallback(_makeSparseRawXlsx())
    table = next(b for b in blocks if b.block_type == "table")
    # C1 是第 3 列：中间 B1 为空，值不能挪到 B。
    assert table.table_data["header"] == ["品名", "", "备注"]
    assert table.locator["cellRange"] == "A1:C2"

    rowBlock = next(b for b in blocks if b.block_type == "table_row")
    assert rowBlock.locator["cellRange"] == "A2:C2"
    assert "品名: 螺栓" in rowBlock.text
    assert "备注: 含税" in rowBlock.text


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
    """真实 .xls（BIFF8）fixture：xlrd 读值 + 合并区 → 与 XLSX 同一形状。

    fixture 由 LibreOffice 从 openpyxl 生成的 xlsx 转出（xlrd 的
    ``merged_cells`` 只有 ``formatting_info=True`` 才被填充；xlwt 直接写
    的 .xls 不暴露该记录），含 A2:B2 合并区 ⇒ 覆盖 xlrd 合并区分支。
    """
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
    assert table.locator["cellRange"] == "A1:B4"
    assert table.locator["visible"] is True
    # BIFF8 合并区保留；值只留左上角（其余格空）
    assert table.table_data["mergedRegions"] == [
        {"range": "A2:B2", "topLeftValue": "合并行"}
    ]

    # row2 = 合并行（A2 有值 / B2 空），row3/row4 = 两家客户
    assert len(rowBlocks) == 3
    assert rowBlocks[0].locator["cellRange"] == "A2:B2"
    assert "合并行" in rowBlocks[0].text
    # 只留左上角：B2 必须为空，不得复制成「城市: 合并行」（回归锚）
    assert "城市: 合并行" not in rowBlocks[0].text
    assert rowBlocks[0].text.count("合并行") == 1
    assert rowBlocks[1].locator["cellRange"] == "A3:B3"
    assert "A 公司" in rowBlocks[1].text and "城市" in rowBlocks[1].text


# ---------------------------------------------------------------------------
# PPTX（批 2b-ii Task 3）：页级拆块 + 真实幻灯片页号 + 页内表格
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pptx_page_number_is_slide_number() -> None:
    """``page_number`` = 幻灯片序号（1-based）；修正现状 None。

    每张幻灯片拆成标题块 + 正文块 ⇒ 同一页的块共享页号。
    """
    content = _makePptx(
        [
            {"title": "培训", "texts": ["第一页内容"]},
            {"title": "考核", "texts": ["第二页内容"]},
        ]
    )
    blocks = await parse_document(content, PPTX_MIME, "t.pptx")
    assert [b.page_number for b in blocks] == [1, 1, 2, 2]
    assert [b.paragraph_no for b in blocks] == [1, 2, 3, 4]


@pytest.mark.asyncio
async def test_pptx_title_block_separate_from_body() -> None:
    """标题单独成块；正文块不含标题文本（不再合并成一段）。"""
    content = _makePptx(
        [{"title": "培训提纲", "texts": ["第一章 概述", "第二章 操作"]}]
    )
    blocks = await parse_document(content, PPTX_MIME, "t.pptx")

    assert [b.block_type for b in blocks] == ["text", "text"]
    titleBlock, bodyBlock = blocks
    assert titleBlock.text == "培训提纲"
    assert titleBlock.section_name == "培训提纲"
    assert titleBlock.section_path == ["培训提纲"]
    # 正文继承标题作为章节名；标题文本不重复进正文
    assert bodyBlock.section_name == "培训提纲"
    assert bodyBlock.section_path == ["培训提纲"]
    assert "第一章 概述" in bodyBlock.text
    assert "第二章 操作" in bodyBlock.text
    assert "培训提纲" not in bodyBlock.text
    # 同一页的面包屑一致
    assert titleBlock.page_number == bodyBlock.page_number == 1


@pytest.mark.asyncio
async def test_pptx_table_block_emitted() -> None:
    """``shape.has_table`` → B2 双表征 table 块（行由 Worker 统一展开）。"""
    content = _makePptx(
        [
            {
                "title": "参数",
                "texts": [],
                "table": [["项目", "值"], ["压力", "0.6MPa"]],
            }
        ]
    )
    blocks = await parse_document(content, PPTX_MIME, "t.pptx")
    table = next(b for b in blocks if b.block_type == "table")
    assert table.table_data["header"] == ["项目", "值"]
    assert table.table_data["rows"] == [["压力", "0.6MPa"]]
    assert table.text.startswith("| 项目 | 值 |")
    assert table.section_name == "参数"
    assert table.section_path == ["参数"]
    assert table.page_number == 1
    # 适配器不展开行（与 DOCX/XLSX 同一边界：expandTableRows 在 Worker 侧）
    assert not any(b.block_type == "table_row" for b in blocks)


@pytest.mark.asyncio
async def test_pptx_multiple_text_frames_still_merged_into_one_body() -> None:
    """现状语义保留：页内多个文本框合并为一个正文块（不按框切碎）。"""
    content = _makePptx(
        [
            {
                "title": "流程",
                "texts": ["提交申请", "部门审批", "归档"],
            }
        ]
    )
    blocks = await parse_document(content, PPTX_MIME, "t.pptx")
    assert len(blocks) == 2
    assert blocks[1].text == "提交申请\n部门审批\n归档"


@pytest.mark.asyncio
async def test_pptx_table_only_slide_keeps_page_number() -> None:
    """无标题/无正文的纯表格页：页号仍正确，章节字段留空（不臆造）。"""
    content = _makePptx(
        [{"title": "", "texts": [], "table": [["项目", "值"], ["温度", "80℃"]]}]
    )
    blocks = await parse_document(content, PPTX_MIME, "t.pptx")
    assert len(blocks) == 1
    table = blocks[0]
    assert table.block_type == "table"
    assert table.page_number == 1
    assert table.section_name is None
    assert table.section_path is None


@pytest.mark.asyncio
async def test_pptx_notes_extracted() -> None:
    """演讲者备注作为独立文本块提取（批 4b）：页号/章节继承、段号递增。"""
    content = _makePptx(
        [
            {"title": "第一页", "texts": ["对外要点"], "notes": "备注甲：内部机密"},
            {"title": "第二页", "texts": ["后续内容"], "notes": "备注乙：检查扭矩"},
        ]
    )
    blocks = await parse_document(content, PPTX_MIME, "t.pptx")
    notes = [b for b in blocks if b.text.startswith("[备注]")]
    assert len(notes) == 2
    assert notes[0].text == "[备注] 备注甲：内部机密"
    assert notes[0].page_number == 1
    assert notes[0].section_name == "第一页"
    assert notes[0].section_path == ["第一页"]
    assert notes[1].text == "[备注] 备注乙：检查扭矩"
    assert notes[1].page_number == 2
    assert notes[1].section_name == "第二页"
    assert notes[1].section_path == ["第二页"]
    paragraphNos = [b.paragraph_no for b in blocks]
    assert paragraphNos == sorted(paragraphNos)
    assert [b.paragraph_no for b in notes] == [3, 6]


@pytest.mark.asyncio
async def test_pptx_empty_slide_skipped_without_renumbering() -> None:
    """空幻灯片不产块，但不压缩后续页号（页号反映真实幻灯片位置）。"""
    content = _makePptx(
        [
            {"title": "", "texts": []},
            {"title": "第二页", "texts": ["有内容"]},
        ]
    )
    blocks = await parse_document(content, PPTX_MIME, "t.pptx")
    assert len(blocks) == 2  # 标题块 + 正文块
    assert {b.page_number for b in blocks} == {2}
