"""B02 · P0-04 V1.3：Excel 模板/图片/换版 专项单元测试（纯逻辑）。

覆盖本轮新增/修复的 Excel 适配器行为（工件与真实 PG 用例分文件）：

- 隐藏页内容默认不进入发布切分（落块保留 + ``visible=false`` + 排除标记）；
- 合并多级表头路径恢复（``headerPaths`` / ``headerRows`` + 原始列坐标）；
- 行级块消费公式元数据（真零 / 缺缓存 / 旧格式不可读可辨）；
- 相同图片两处放置保留两个位置（复用提取器既有能力，作为验收锚点）。
"""

from __future__ import annotations

import io
import zipfile

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XImage
from PIL import Image

from app.services.chunk_splitter import split_by_paragraphs
from app.services.document_parser import parse_document

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _validPng() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (255, 0, 0)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_hidden_sheet_is_retained_but_excluded_from_publish_chunks() -> None:
    """隐藏页：块保留（审计/复核可见）但默认不进发布切分。"""
    wb = Workbook()
    visible = wb.active
    visible.title = "公开"
    visible.append(["品名", "单价"])
    visible.append(["螺栓", "0.5"])
    hidden = wb.create_sheet("隐藏")
    hidden.append(["内部", "机密成本"])
    hidden.append(["secret", "999"])
    hidden.sheet_state = "hidden"
    # openpyxl 写出的 hidden 属性需要保存后经 workbook.xml 读回；适配器按
    # ws.sheet_state == "visible" 判定（此处 openpyxl 对象已是 hidden）。
    hidden.append(["only-hidden-token", "42"])
    buf = io.BytesIO()
    wb.save(buf)

    import asyncio

    blocks = asyncio.run(parse_document(buf.getvalue(), XLSX_MIME, "t.xlsx"))
    hiddenBlocks = [
        b for b in blocks if (b.locator or {}).get("sheet") == "隐藏"
    ]
    assert hiddenBlocks, "隐藏页块必须保留（不删除，供对照/复核）"
    assert all(b.locator["visible"] is False for b in hiddenBlocks)
    assert all((b.table_data or {}).get("hidden") is True for b in hiddenBlocks if b.block_type == "table")
    assert all(b.is_boilerplate is True for b in hiddenBlocks), (
        "未获授权的隐藏内容必须默认排除在发布切分之外"
    )

    chunks = split_by_paragraphs(blocks)
    chunkText = "\n".join(c.text for c in chunks)
    assert "only-hidden-token" not in chunkText
    assert "螺栓" in chunkText


def test_merged_multilevel_header_paths_and_original_coordinates() -> None:
    """两级合并表头：每列还原完整路径，原始坐标/合并区间不漂移。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "报价"
    ws.append(["基本信息", None, "参数", None])
    ws.append(["名称", "型号", "最小值", "最大值"])
    ws.append(["螺栓", "M8", "1", "9"])
    ws.merge_cells("A1:B1")
    ws.merge_cells("C1:D1")
    # 数据从第 3 行起（表头 2 行）——原始坐标必须保持 1-based。
    buf = io.BytesIO()
    wb.save(buf)

    import asyncio

    blocks = asyncio.run(parse_document(buf.getvalue(), XLSX_MIME, "t.xlsx"))
    table = next(b for b in blocks if b.block_type == "table")
    data = table.table_data
    assert data["headerRows"] == 2
    assert data["headerPaths"] == [
        "基本信息/名称",
        "基本信息/型号",
        "参数/最小值",
        "参数/最大值",
    ]
    # 既有 header 形状保持不变（向下兼容）
    assert data["header"] == ["基本信息", "", "参数", ""]
    assert sorted(data["mergedRegions"], key=lambda r: r["range"]) == [
        {"range": "A1:B1", "topLeftValue": "基本信息"},
        {"range": "C1:D1", "topLeftValue": "参数"},
    ]
    locator = table.locator
    assert locator["cellRange"] == "A1:D3"
    assert locator["rowStart"] == 1 and locator["rowEnd"] == 3
    assert locator["colStart"] == 1 and locator["colEnd"] == 4

    rowBlock = next(b for b in blocks if b.block_type == "table_row")
    assert rowBlock.locator["cellRange"] == "A3:D3"
    assert "基本信息/名称: 螺栓" in rowBlock.text
    assert "参数/最大值: 9" in rowBlock.text


def test_formula_row_metadata_keeps_zero_and_missing_distinct() -> None:
    """行级块携带本行公式元数据：真零 PRESENT/0 与缺缓存 MISSING/None 可辨。"""

    import asyncio

    # 用最小 OOXML 包（_parseXlsx 走 raw fallback，也是必须可用的降级路径）。
    workbook = (
        f'<workbook xmlns="{_MAIN_NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="计算" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    sheet = (
        f'<worksheet xmlns="{_MAIN_NS}"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>项目</t></is></c>'
        '<c r="B1" t="inlineStr"><is><t>运算</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>真零</t></is></c>'
        '<c r="B2"><f>A3-A3</f><v>0</v></c></row>'
        '<row r="3"><c r="A3" t="inlineStr"><is><t>缺缓存</t></is></c>'
        '<c r="B3"><f>A3+A4</f></c></row>'
        "</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)

    blocks = asyncio.run(parse_document(buf.getvalue(), XLSX_MIME, "calc.xlsx"))
    table = next(b for b in blocks if b.block_type == "table")
    assert table.table_data["formulaSupport"] == "OOXML"
    cells = {c["cell"]: c for c in table.table_data["formulaCells"]}
    assert cells["B2"]["cachedState"] == "PRESENT"
    assert cells["B2"]["cachedValue"] == "0"
    assert cells["B3"]["cachedState"] == "MISSING"
    assert cells["B3"]["cachedValue"] is None

    rowBlocks = [b for b in blocks if b.block_type == "table_row"]
    byRow = {b.locator["rowStart"]: b for b in rowBlocks}
    row2Cells = (byRow[2].table_data or {}).get("formulaCells")
    assert row2Cells and row2Cells[0]["cell"] == "B2"
    assert row2Cells[0]["cachedState"] == "PRESENT"
    assert "0" in byRow[2].text
    row3Cells = (byRow[3].table_data or {}).get("formulaCells")
    assert row3Cells and row3Cells[0]["cell"] == "B3"
    assert row3Cells[0]["cachedState"] == "MISSING"
    # 缓存缺失不得推算为零：网格文本用原式。
    assert "A3+A4" in byRow[3].text
    assert "0" not in byRow[3].text


def test_same_image_two_placements_keep_two_positions_and_one_content() -> None:
    """同图两处：提取器已具备（C04 复用锚点）。"""
    import hashlib

    from app.services.drawing_extractor import extractDrawings
    from app.tests.unit.test_drawing_extractor import (
        _drawing,
        _drawingRels,
        _injectDrawing,
        _makeWorkbook,
        _oneCellAnchor,
        _picture,
        _twoCellAnchor,
    )

    png = _validPng()
    workbook = _injectDrawing(
        _makeWorkbook(["S"]),
        drawingXml=_drawing(
            _twoCellAnchor(_picture(1)),
            _oneCellAnchor(_picture(2), frm=(5, 0, 12, 0)),
        ),
        relsXml=_drawingRels(("rId1", "same.png")),
        media={"same.png": png},
    )
    result = extractDrawings(
        workbook, maxObjects=100, maxTotalBytes=1024 * 1024, maxSingleBytes=1024 * 1024
    )
    assert [g.cell_range for g in result.graphics] == ["D8:E12", "F13"]
    assert {g.media_sha256 for g in result.graphics} == {
        hashlib.sha256(png).hexdigest()
    }
    assert len(result.media) == 1


def test_xlsx_native_image_anchor_uses_openpyxl() -> None:
    """真实 openpyxl 写图（oneCellAnchor）经 drawing_extractor 可取原图与坐标。"""
    import hashlib

    from app.services.drawing_extractor import extractDrawings

    png = _validPng()
    wb = Workbook()
    ws = wb.active
    ws.title = "图页"
    ws.append(["title"])
    ws.add_image(XImage(io.BytesIO(png)), "C3")
    buf = io.BytesIO()
    wb.save(buf)

    result = extractDrawings(
        buf.getvalue(), maxObjects=100, maxTotalBytes=1024 * 1024, maxSingleBytes=1024 * 1024
    )
    assert len(result.graphics) == 1
    graphic = result.graphics[0]
    assert graphic.sheet_name == "图页"
    assert graphic.cell_range == "C3"
    assert graphic.anchor_type == "one_cell"
    assert graphic.media_sha256 == hashlib.sha256(png).hexdigest()
    assert result.media[0].media_bytes == png


def test_primary_and_fallback_paths_agree_on_formula_semantics() -> None:
    """X03：主路径（openpyxl）与降级路径读同一公式，原式/缓存语义一致。"""
    import asyncio

    from openpyxl import Workbook as _Workbook

    from app.services.office_adapters import _parseXlsxRawFallback

    wb = _Workbook()
    ws = wb.active
    ws.title = "计算"
    ws.append(["项目", "运算"])
    ws.append(["真零", "=A3-A3"])
    ws.append(["缺缓存", "=A3+A4"])
    buf = io.BytesIO()
    wb.save(buf)
    # 给 B2 补缓存值 0；B3 保持无缓存（openpyxl 写空 <v></v>）
    raw = buf.getvalue()
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(out, "w") as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == "xl/worksheets/sheet1.xml":
                text = data.decode("utf-8")
                text = text.replace(
                    '<c r="B2"><f>A3-A3</f><v></v></c>',
                    '<c r="B2"><f>A3-A3</f><v>0</v></c>',
                )
                data = text.encode("utf-8")
            dst.writestr(name, data)
    primaryBytes = out.getvalue()

    primary = asyncio.run(parse_document(primaryBytes, XLSX_MIME, "p.xlsx"))
    fallback = _parseXlsxRawFallback(primaryBytes)

    def summarize(blocks):
        table = next(b for b in blocks if b.block_type == "table")
        rows = [b for b in blocks if b.block_type == "table_row"]
        return (
            table.table_data["formulaSupport"],
            [
                (c["cell"], c["formula"], c["cachedValue"], c["cachedState"])
                for c in table.table_data["formulaCells"]
            ],
            [(b.locator["rowStart"], (b.table_data or {}).get("formulaCells")) for b in rows],
        )

    assert summarize(primary) == summarize(fallback)
    support, cells, rowCells = summarize(primary)
    assert support == "OOXML"
    byCell = {cell: rest for cell, *rest in cells}
    assert byCell["B2"] == ["A3-A3", "0", "PRESENT"]
    assert byCell["B3"] == ["A3+A4", None, "MISSING"]
    assert rowCells[0][0] == 2 and rowCells[0][1][0]["cachedState"] == "PRESENT"
    assert rowCells[1][0] == 3 and rowCells[1][1][0]["cachedState"] == "MISSING"


def test_row_insert_sheet_rename_and_image_move_or_replace_keep_versions_isolated() -> None:
    """C05 / X02 / V13-01：插行+改名+移图（同哈希）/换图（新哈希），旧版锚点不漂移。"""
    import hashlib

    from app.services.drawing_extractor import extractDrawings
    from app.tests.unit.test_drawing_extractor import (
        _drawing,
        _drawingRels,
        _injectDrawing,
        _makeWorkbook,
        _picture,
        _twoCellAnchor,
    )

    pngV1 = _validPng()
    other = io.BytesIO()
    Image.new("RGB", (8, 8), (0, 0, 255)).save(other, format="PNG")
    pngV2 = other.getvalue()
    shaV1 = hashlib.sha256(pngV1).hexdigest()
    shaV2 = hashlib.sha256(pngV2).hexdigest()

    def build(sheetName: str, anchorFrom: tuple[int, int, int, int], anchorTo: tuple[int, int, int, int], imageBytes: bytes) -> bytes:
        xlsx = _makeWorkbook([sheetName])
        return _injectDrawing(
            xlsx,
            drawingXml=_drawing(
                _twoCellAnchor(_picture(1), frm=anchorFrom, to=anchorTo)
            ),
            relsXml=_drawingRels(("rId1", "pic.png")),
            media={"pic.png": imageBytes},
        )

    def extract(data: bytes):
        return extractDrawings(
            data, maxObjects=100, maxTotalBytes=1024 * 1024, maxSingleBytes=1024 * 1024
        )

    # 原版：D8:E12，图内一
    v1Bytes = build("OP20", (3, 0, 7, 0), (4, 0, 11, 0), pngV1)
    # 修订版：插行/改名 → 锚点整体下移一行 D9:E13，图换成图二
    v2Bytes = build("OP20-改名", (3, 0, 8, 0), (4, 0, 12, 0), pngV2)

    v1 = extract(v1Bytes)
    v2 = extract(v2Bytes)
    assert v1.graphics[0].sheet_name == "OP20"
    assert v1.graphics[0].cell_range == "D8:E12"
    assert v1.graphics[0].media_sha256 == shaV1
    assert v2.graphics[0].sheet_name == "OP20-改名"
    assert v2.graphics[0].cell_range == "D9:E13"
    assert v2.graphics[0].media_sha256 == shaV2

    # 旧版重新提取：锚点/哈希稳定（旧引用不漂移）
    again = extract(v1Bytes)
    assert again.graphics[0].cell_range == "D8:E12"
    assert again.graphics[0].media_sha256 == shaV1

    # 只移动图片（同内容）：哈希不变，仅位置变化
    movedBytes = build("OP20", (3, 0, 9, 0), (4, 0, 13, 0), pngV1)
    moved = extract(movedBytes)
    assert moved.graphics[0].cell_range == "D10:E14"
    assert moved.graphics[0].media_sha256 == shaV1
    assert moved.media[0].media_bytes == pngV1
