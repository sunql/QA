"""绘图提取器单测（批 2b-iii-a Task 2）：纯标准库 DrawingML 解析。

夹具策略（确定性、不依赖 LibreOffice）：openpyxl 只负责生成**基础 xlsx 骨架**
（工作簿/工作表/关系表），再用 ``zipfile`` 在包级别注入 DrawingML 变体
——双锚点（含 ``editAs``）/单锚点/绝对锚点、图形文字、组合、连线、媒体引用、
隐藏表、损坏 XML 与预算路径都能逐项构造。

覆盖：
- 锚点 → ``cell_range``（EMU 偏移进 ``page_coords`` 原值）
- ``a:t`` 文字片段收集（段落内多 run 拼接）
- ``grpSp`` 角色 + 嵌套形状、``cxnSp`` 角色
- ``a:blip r:embed`` → drawing rels → ``xl/media/*`` 字节 + SHA-256
- 预算：媒体对象数截断（仅计媒体承载图形，非媒体形状不受限）/
  单媒体超限跳过 / 总量超限停止
- 隐藏工作表跳过 + warning；坏 XML 跳过但其余工作表照常
"""

from __future__ import annotations

import hashlib
import io
import zipfile

from app.services.drawing_extractor import extractDrawings

_XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_IMAGE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
_DRAWING_REL = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing"
)

#: 1x1 PNG（合法最小位图，openpyxl 可直接写入；无需 Pillow）
_PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d4944415478da63fcff0f0003000200010000000000000000"
)

#: 默认预算（测试内显式传入，避免测试依赖 config 默认值）
_DEFAULT_BUDGET = {
    "maxObjects": 1000,
    "maxTotalBytes": 100 * 1024 * 1024,
    "maxSingleBytes": 20 * 1024 * 1024,
}


# ---------------------------------------------------------------------------
# 包构造辅助（openpyxl 骨架 + zipfile 注入 DrawingML）
# ---------------------------------------------------------------------------


def _makeWorkbook(sheetNames: list[str], hidden: set[str] | None = None) -> bytes:
    """内存构造基础 xlsx：工作表顺序 = ``sheetNames``；隐藏表写 ``state=hidden``。"""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = sheetNames[0]
    for name in sheetNames[1:]:
        wb.create_sheet(name)
    for name in hidden or set():
        wb[name].sheet_state = "hidden"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _readEntries(data: bytes) -> list[tuple[str, bytes]]:
    """zip 包 → 有序 ``(名称, 字节)`` 列表（重写时保留原顺序）。"""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return [(name, zf.read(name)) for name in zf.namelist()]


def _writeEntries(entries: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return buf.getvalue()


def _setEntry(entries: list[tuple[str, bytes]], name: str, data: bytes) -> None:
    """就地替换同名部件，不存在则追加（仅测试辅助，不影响产品代码不可变约束）。"""
    for index, (entryName, _) in enumerate(entries):
        if entryName == name:
            entries[index] = (name, data)
            return
    entries.append((name, data))


def _drawingRels(*pairs: tuple[str, str]) -> str:
    """drawing rels：``(rId, media 文件名)`` → 相对 target ``../media/<名>``。"""
    relationships = "".join(
        f'<Relationship Id="{rid}" Type="{_IMAGE_REL}" '
        f'Target="../media/{name}"/>'
        for rid, name in pairs
    )
    return f'<Relationships xmlns="{_PKG_REL}">{relationships}</Relationships>'


def _sheetRels(drawingPart: str, relId: str) -> str:
    return (
        f'<Relationships xmlns="{_PKG_REL}">'
        f'<Relationship Id="{relId}" Type="{_DRAWING_REL}" '
        f'Target="/{drawingPart}"/>'
        f"</Relationships>"
    )


def _injectDrawing(
    xlsx: bytes,
    *,
    drawingXml: str,
    relsXml: str | None = None,
    media: dict[str, bytes] | None = None,
    sheetNumber: int = 1,
    drawingNumber: int = 1,
    relId: str = "rId1",
) -> bytes:
    """把 DrawingML 部件塞进 xlsx 包（替换/新增）。

    ``sheetNumber`` 对应 openpyxl 的 ``xl/worksheets/sheetN.xml``；同时补
    worksheet 的 ``<drawing r:id>`` 元素与 worksheet rels。
    """
    entries = _readEntries(xlsx)
    drawingPart = f"xl/drawings/drawing{drawingNumber}.xml"
    _setEntry(entries, drawingPart, drawingXml.encode("utf-8"))
    if relsXml is not None:
        _setEntry(
            entries,
            f"xl/drawings/_rels/drawing{drawingNumber}.xml.rels",
            relsXml.encode("utf-8"),
        )
    for name, data in (media or {}).items():
        _setEntry(entries, f"xl/media/{name}", data)

    sheetPart = f"xl/worksheets/sheet{sheetNumber}.xml"
    sheetEntry = next((data for name, data in entries if name == sheetPart), None)
    if sheetEntry is None:
        raise AssertionError(f"基础 xlsx 缺少 {sheetPart}")
    sheetXml = sheetEntry.decode("utf-8")
    if "<drawing " not in sheetXml and "<drawing/" not in sheetXml:
        tag = f'<drawing xmlns:r="{_R}" r:id="{relId}"/>'
        sheetXml = sheetXml.replace("</worksheet>", tag + "</worksheet>")
    _setEntry(entries, sheetPart, sheetXml.encode("utf-8"))
    _setEntry(
        entries,
        f"xl/worksheets/_rels/sheet{sheetNumber}.xml.rels",
        _sheetRels(drawingPart, relId).encode("utf-8"),
    )
    return _writeEntries(entries)


# ---------------------------------------------------------------------------
# DrawingML 片段构造
# ---------------------------------------------------------------------------


def _drawing(*anchors: str) -> str:
    return f'<xdr:wsDr xmlns:xdr="{_XDR}" xmlns:a="{_A}" xmlns:r="{_R}">{"".join(anchors)}</xdr:wsDr>'


def _shape(shapeId: int, paragraphs: list[str]) -> str:
    body = "".join(
        f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p>" for text in paragraphs
    )
    return (
        f'<xdr:sp><xdr:nvSpPr><xdr:cNvPr id="{shapeId}" name="Shape {shapeId}"/>'
        f"<xdr:cNvSpPr/></xdr:nvSpPr><xdr:spPr/>"
        f"<xdr:txBody><a:bodyPr/>{body}</xdr:txBody></xdr:sp>"
    )


def _picture(picId: int, embed: str = "rId1") -> str:
    return (
        f'<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="{picId}" name="Pic {picId}"/>'
        f"<xdr:cNvPicPr/></xdr:nvPicPr><xdr:blipFill>"
        f'<a:blip r:embed="{embed}"/><a:stretch><a:fillRect/></a:stretch>'
        f"</xdr:blipFill><xdr:spPr/></xdr:pic>"
    )


def _group(groupId: int, children: list[str]) -> str:
    return (
        f'<xdr:grpSp><xdr:grpSpPr/><xdr:nvGrpSpPr>'
        f'<xdr:cNvPr id="{groupId}" name="Group {groupId}"/>'
        f"<xdr:cNvGrpSpPr/></xdr:nvGrpSpPr>"
        f'{"".join(children)}</xdr:grpSp>'
    )


def _connector(connectorId: int) -> str:
    return (
        f'<xdr:cxnSp><xdr:nvCxnSpPr><xdr:cNvPr id="{connectorId}" '
        f'name="Connector {connectorId}"/><xdr:cNvCxnSpPr/></xdr:nvCxnSpPr>'
        f"<xdr:spPr/></xdr:cxnSp>"
    )


def _twoCellAnchor(
    objects: str,
    *,
    editAs: str | None = "oneCell",
    frm: tuple[int, int, int, int] = (3, 0, 7, 0),
    to: tuple[int, int, int, int] = (4, 0, 11, 0),
) -> str:
    edit = f' editAs="{editAs}"' if editAs else ""
    fromCol, fromColOff, fromRow, fromRowOff = frm
    toCol, toColOff, toRow, toRowOff = to
    return (
        f"<xdr:twoCellAnchor{edit}>"
        f"<xdr:from><xdr:col>{fromCol}</xdr:col><xdr:colOff>{fromColOff}</xdr:colOff>"
        f"<xdr:row>{fromRow}</xdr:row><xdr:rowOff>{fromRowOff}</xdr:rowOff></xdr:from>"
        f"<xdr:to><xdr:col>{toCol}</xdr:col><xdr:colOff>{toColOff}</xdr:colOff>"
        f"<xdr:row>{toRow}</xdr:row><xdr:rowOff>{toRowOff}</xdr:rowOff></xdr:to>"
        f"{objects}<xdr:clientData/></xdr:twoCellAnchor>"
    )


def _oneCellAnchor(
    objects: str,
    *,
    frm: tuple[int, int, int, int] = (3, 0, 7, 0),
    ext: tuple[int, int] = (19050, 19050),
) -> str:
    fromCol, fromColOff, fromRow, fromRowOff = frm
    cx, cy = ext
    return (
        "<xdr:oneCellAnchor>"
        f"<xdr:from><xdr:col>{fromCol}</xdr:col><xdr:colOff>{fromColOff}</xdr:colOff>"
        f"<xdr:row>{fromRow}</xdr:row><xdr:rowOff>{fromRowOff}</xdr:rowOff></xdr:from>"
        f'<xdr:ext cx="{cx}" cy="{cy}"/>'
        f"{objects}<xdr:clientData/></xdr:oneCellAnchor>"
    )


def _absoluteAnchor(objects: str, *, x: int = 100, y: int = 200, cx: int = 300, cy: int = 400) -> str:
    return (
        f'<xdr:absoluteAnchor><xdr:pos x="{x}" y="{y}"/>'
        f'<xdr:ext cx="{cx}" cy="{cy}"/>{objects}<xdr:clientData/>'
        "</xdr:absoluteAnchor>"
    )


def _extract(data: bytes, **budget: int):
    return extractDrawings(data, **{**_DEFAULT_BUDGET, **budget})


# ---------------------------------------------------------------------------
# 锚点解析
# ---------------------------------------------------------------------------


def test_two_cell_anchor_cell_range_offsets_edit_as_and_shape_text() -> None:
    drawing = _drawing(
        _twoCellAnchor(_shape(42, ["工序一", "注意安全"]), editAs="oneCell")
    )
    xlsx = _injectDrawing(_makeWorkbook(["冲压"]), drawingXml=drawing)

    result = _extract(xlsx)

    assert result.warnings == []
    assert len(result.graphics) == 1
    graphic = result.graphics[0]
    assert graphic.sheet_index == 0
    assert graphic.sheet_name == "冲压"
    assert graphic.anchor_type == "two_cell"
    assert graphic.cell_range == "D8:E12"
    assert graphic.object_id == "42"
    assert graphic.object_role == "sp"
    assert graphic.text_fragments == ["工序一", "注意安全"]
    assert graphic.media_sha256 is None
    coords = graphic.page_coords
    assert coords["anchorType"] == "two_cell"
    assert coords["cellRange"] == "D8:E12"
    assert coords["editAs"] == "oneCell"
    # EMU 原值保留
    assert coords["from"] == {"col": 3, "colOff": 0, "row": 7, "rowOff": 0}
    assert coords["to"] == {"col": 4, "colOff": 0, "row": 11, "rowOff": 0}


def test_one_cell_anchor_single_cell_and_ext() -> None:
    drawing = _drawing(_oneCellAnchor(_shape(5, ["标注"]), ext=(9525, 9525)))
    xlsx = _injectDrawing(_makeWorkbook(["S"]), drawingXml=drawing)

    graphic = _extract(xlsx).graphics[0]

    assert graphic.anchor_type == "one_cell"
    assert graphic.cell_range == "D8"
    assert graphic.page_coords["ext"] == {"cx": 9525, "cy": 9525}
    assert graphic.page_coords["from"]["row"] == 7


def test_absolute_anchor_has_empty_cell_range_and_pos_ext() -> None:
    drawing = _drawing(_absoluteAnchor(_shape(9, ["绝对"])))
    xlsx = _injectDrawing(_makeWorkbook(["S"]), drawingXml=drawing)

    graphic = _extract(xlsx).graphics[0]

    assert graphic.anchor_type == "absolute"
    assert graphic.cell_range == ""
    assert graphic.page_coords["pos"] == {"x": 100, "y": 200}
    assert graphic.page_coords["ext"] == {"cx": 300, "cy": 400}


# ---------------------------------------------------------------------------
# 角色：组合 / 连线 / 嵌套
# ---------------------------------------------------------------------------


def test_group_role_emits_group_and_nested_shapes() -> None:
    drawing = _drawing(
        _twoCellAnchor(
            _group(7, [_shape(8, ["内层一"]), _shape(9, ["内层二"])])
        )
    )
    xlsx = _injectDrawing(_makeWorkbook(["S"]), drawingXml=drawing)

    graphics = _extract(xlsx).graphics

    assert [g.object_role for g in graphics] == ["grpSp", "sp", "sp"]
    assert [g.object_id for g in graphics] == ["7", "8", "9"]
    assert graphics[0].text_fragments == []
    assert graphics[1].text_fragments == ["内层一"]
    # 嵌套形状带 groupId，锚点区间与组一致
    assert graphics[1].page_coords["groupId"] == "7"
    assert graphics[1].cell_range == graphics[0].cell_range == "D8:E12"


def test_connector_role_and_no_media() -> None:
    drawing = _drawing(_twoCellAnchor(_connector(10)))
    xlsx = _injectDrawing(_makeWorkbook(["S"]), drawingXml=drawing)

    graphic = _extract(xlsx).graphics[0]

    assert graphic.object_role == "cxnSp"
    assert graphic.object_id == "10"
    assert graphic.media_sha256 is None


# ---------------------------------------------------------------------------
# 媒体提取
# ---------------------------------------------------------------------------


def test_picture_media_bytes_sha256_and_repeat_placement_dedupe() -> None:
    media = {"image1.png": _PNG_BYTES}
    drawing = _drawing(
        _twoCellAnchor(_picture(1), frm=(3, 0, 7, 0), to=(4, 0, 11, 0)),
        _oneCellAnchor(_picture(2), frm=(5, 0, 12, 0)),
    )
    xlsx = _injectDrawing(
        _makeWorkbook(["S"]),
        drawingXml=drawing,
        relsXml=_drawingRels(("rId1", "image1.png")),
        media=media,
    )

    result = _extract(xlsx)

    expectedSha = hashlib.sha256(_PNG_BYTES).hexdigest()
    assert len(result.graphics) == 2
    assert [g.media_sha256 for g in result.graphics] == [expectedSha, expectedSha]
    # 同一媒体多处放置：媒体字节只存一份（evidence 行仍两条）
    assert len(result.media) == 1
    stored = result.media[0]
    assert stored.media_bytes == _PNG_BYTES
    assert stored.media_sha256 == expectedSha
    assert stored.media_size == len(_PNG_BYTES)
    assert stored.suggested_ext == "png"


def test_openpyxl_native_image_anchor_is_parsed() -> None:
    """真实 openpyxl ``ws.add_image`` 输出（oneCellAnchor + 绝对 rel target）可直接解析。"""
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image

    wb = Workbook()
    ws = wb.active
    ws.title = "S"
    ws.add_image(Image(io.BytesIO(_PNG_BYTES)), "D8")
    buf = io.BytesIO()
    wb.save(buf)

    result = _extract(buf.getvalue())

    assert len(result.graphics) == 1
    graphic = result.graphics[0]
    assert graphic.anchor_type == "one_cell"
    assert graphic.cell_range == "D8"
    assert graphic.object_role == "pic"
    assert graphic.media_sha256 == hashlib.sha256(_PNG_BYTES).hexdigest()
    assert result.media[0].suggested_ext == "png"


# ---------------------------------------------------------------------------
# 隐藏表
# ---------------------------------------------------------------------------


def test_hidden_sheet_skipped_with_warning_visible_sheet_extracted() -> None:
    workbook = _makeWorkbook(["可见", "隐藏"], hidden={"隐藏"})
    workbook = _injectDrawing(
        workbook,
        drawingXml=_drawing(_twoCellAnchor(_shape(1, ["可见表"]))),
        sheetNumber=1,
        drawingNumber=1,
    )
    workbook = _injectDrawing(
        workbook,
        drawingXml=_drawing(_twoCellAnchor(_shape(2, ["隐藏表"]))),
        sheetNumber=2,
        drawingNumber=2,
    )

    result = _extract(workbook)

    assert [g.sheet_name for g in result.graphics] == ["可见"]
    assert any("隐藏" in warning and "工作表" in warning for warning in result.warnings)


# ---------------------------------------------------------------------------
# 预算
# ---------------------------------------------------------------------------


def test_max_objects_truncates_media_with_warning() -> None:
    """对象预算只计媒体承载图形：3 图 + maxObjects=2 ⇒ 截断到 2 图 + warning。"""
    drawing = _drawing(
        _twoCellAnchor(_picture(1), to=(4, 0, 8, 0)),
        _oneCellAnchor(_picture(2), frm=(5, 0, 12, 0)),
        _oneCellAnchor(_picture(3), frm=(7, 0, 16, 0)),
    )
    xlsx = _injectDrawing(
        _makeWorkbook(["S"]),
        drawingXml=drawing,
        relsXml=_drawingRels(("rId1", "image1.png")),
        media={"image1.png": _PNG_BYTES},
    )

    result = _extract(xlsx, maxObjects=2)

    assert [g.object_id for g in result.graphics] == ["1", "2"]
    assert all(g.media_sha256 is not None for g in result.graphics)
    assert any("媒体对象数" in warning and "上限" in warning for warning in result.warnings)


def test_non_media_shapes_do_not_consume_object_budget() -> None:
    """>200 非媒体形状 + 1 图 + maxObjects=200 ⇒ 不截断，全部提取（规格语义）。"""
    shapes = "".join(_shape(index, [f"标注{index}"]) for index in range(250))
    drawing = _drawing(
        _twoCellAnchor(shapes),
        _oneCellAnchor(_picture(999), frm=(9, 0, 20, 0)),
    )
    xlsx = _injectDrawing(
        _makeWorkbook(["S"]),
        drawingXml=drawing,
        relsXml=_drawingRels(("rId1", "image1.png")),
        media={"image1.png": _PNG_BYTES},
    )

    result = _extract(xlsx, maxObjects=200)

    assert len(result.graphics) == 251
    assert len(result.media) == 1
    assert result.graphics[-1].object_id == "999"
    assert result.graphics[-1].media_sha256 == hashlib.sha256(_PNG_BYTES).hexdigest()
    assert result.warnings == []


def test_media_object_budget_truncates_at_200_media() -> None:
    """201 媒体放置 + maxObjects=200 ⇒ 恰在 200 媒体处截断（同一 sha 重复放置也各计）。"""
    pictures = "".join(
        _oneCellAnchor(_picture(index), frm=(0, 0, index % 50, 0))
        for index in range(201)
    )
    drawing = _drawing(pictures)
    xlsx = _injectDrawing(
        _makeWorkbook(["S"]),
        drawingXml=drawing,
        relsXml=_drawingRels(("rId1", "image1.png")),
        media={"image1.png": _PNG_BYTES},
    )

    result = _extract(xlsx, maxObjects=200)

    assert len(result.graphics) == 200
    assert all(g.media_sha256 is not None for g in result.graphics)
    # 同一媒体重复放置：字节只存一份，但每个放置都是一条 media-bearing graphic
    assert len(result.media) == 1
    assert any("媒体对象数" in warning for warning in result.warnings)


def test_single_media_over_limit_skipped_but_graphic_kept() -> None:
    big = b"x" * 1000
    drawing = _drawing(_oneCellAnchor(_picture(1)))
    xlsx = _injectDrawing(
        _makeWorkbook(["S"]),
        drawingXml=drawing,
        relsXml=_drawingRels(("rId1", "big.png")),
        media={"big.png": big},
    )

    result = _extract(xlsx, maxSingleBytes=500)

    assert len(result.graphics) == 1
    assert result.graphics[0].media_sha256 is None
    assert result.media == []
    assert any("单媒体" in warning and "跳过" in warning for warning in result.warnings)


def test_total_media_over_limit_stops_extraction() -> None:
    drawing = _drawing(
        _twoCellAnchor(_picture(1, embed="rId1"), to=(4, 0, 8, 0)),
        _twoCellAnchor(
            _picture(2, embed="rId2"), frm=(5, 0, 12, 0), to=(6, 0, 13, 0)
        ),
    )
    xlsx = _injectDrawing(
        _makeWorkbook(["S"]),
        drawingXml=drawing,
        relsXml=_drawingRels(("rId1", "a.png"), ("rId2", "b.png")),
        media={"a.png": b"a" * 60, "b.png": b"b" * 60},
    )

    result = _extract(xlsx, maxTotalBytes=100)

    assert len(result.media) == 1
    assert len(result.graphics) == 1
    assert result.graphics[0].media_sha256 == hashlib.sha256(b"a" * 60).hexdigest()
    assert any("总大小" in warning for warning in result.warnings)


# ---------------------------------------------------------------------------
# 容错
# ---------------------------------------------------------------------------


def test_malformed_drawing_xml_skips_sheet_and_others_proceed() -> None:
    workbook = _makeWorkbook(["坏", "好"])
    workbook = _injectDrawing(
        workbook,
        drawingXml="<xdr:wsDr><unclosed>",
        sheetNumber=1,
        drawingNumber=1,
    )
    workbook = _injectDrawing(
        workbook,
        drawingXml=_drawing(_twoCellAnchor(_shape(2, ["正常"]))),
        sheetNumber=2,
        drawingNumber=2,
    )

    result = _extract(workbook)

    assert [g.sheet_name for g in result.graphics] == ["好"]
    assert any("损坏" in warning or "解析失败" in warning for warning in result.warnings)


def test_missing_media_part_warns_and_keeps_graphic() -> None:
    drawing = _drawing(_oneCellAnchor(_picture(1)))
    # rels 指向不存在的媒体部件
    xlsx = _injectDrawing(
        _makeWorkbook(["S"]),
        drawingXml=drawing,
        relsXml=_drawingRels(("rId1", "missing.png")),
        media={},
    )

    result = _extract(xlsx)

    assert len(result.graphics) == 1
    assert result.graphics[0].media_sha256 is None
    assert any("媒体部件" in warning for warning in result.warnings)


def test_workbook_without_drawings_returns_empty() -> None:
    result = _extract(_makeWorkbook(["S"]))

    assert result.graphics == []
    assert result.media == []
    assert result.warnings == []
