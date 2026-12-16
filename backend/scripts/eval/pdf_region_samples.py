"""P0-03 区域路由**样本构造**（V1.3 C01 · T01/T02–T04）。

**为什么重写构造（V1.3 的关键发现）**
批 2 的样本构造（``pdf_region_corpus.py`` 旧版）有三个**结构性缺陷**，使它的
86.95% / 37.50% / 43.33% **不能代表任何引擎能力**：

1. **表格组不是表格** —— 用 ``drawString`` 画了「序号 | 项目 | 金额」这样的
   **纯文本行**，没有网格线 ⇒ ``pdfplumber.extract_tables()`` 根本检不出表
   ⇒ T05（行列边界/跨页续表）**从未被测过**。
2. **图纸组没有图** —— 只有矢量矩形 + 原生文字，**没有任何图片区域**
   ⇒ 「图纸批注单独裁剪 / 原生正文与扫描注释并存」**从未被测过**。
3. **真值与渲染内容不一致** —— 例如表格组真值写「附件 1 …」而页面渲染的是
   「样本 P003-table-01 附件 1 …」⇒ CER 的分子里混着**构造噪声**，不是引擎
   错误；批注图用 PIL 默认位图字体（11px）画在 700×160 的图上再缩到 250×57
   ⇒ 像素几乎不可读，OCR 必然失败。

⇒ 本模块按**任务书五组**重新构造样本，每组都能**真的**触发对应能力：

| 组 | 构造 | 触发 |
|---|---|---|
| ``text`` | 页眉 + 正文 + 页脚的纯文字层 | C01（页眉可追踪、正文不重复） |
| ``scan`` | 整页光栅图（**无**文字层），ASCII 多行 | C06 / 清晰扫描 CER |
| ``mixed`` | 原生中文正文 + 内嵌**光栅批注** + 异处同值 | C02 / X01 / X02 |
| ``table`` | **带网格线**的跨页表（重复表头）+ 相邻异表 + 跨列合并 | C05 / V13-03 |
| ``drawing`` | 矢量图形 + **光栅批注图**（叠在图形上） | C03 / X01 |

**可复现**：固定种子 + reportlab ``invariant=1`` + 固定布局 ⇒ 字节与哈希稳定
（manifest 记 sha256）。光栅图用 Pillow 自带可缩放默认字体（ASCII）⇒ 不依赖
系统字体，跨平台一致。

⚠️ 真值仍是**构造出来的** ⇒ 只能当**回归基线与口径自证**；业务准确率必须
用**授权脱敏业务集**（见 :mod:`scripts.eval.pdf_region_truth` 的诚实声明）。
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from scripts.eval.pdf_region_truth import PageTruth, RegionTruth, TableTruth

#: A4 尺寸（pt）—— 与 reportlab ``A4`` 一致，用于归一化坐标换算。
_PAGE_WIDTH = 595.276
_PAGE_HEIGHT = 841.89

#: reportlab 内置 CID 中文字体（无需外部字体文件）。
_CJK_FONT = "STSong-Light"

#: 光栅图上的 ASCII 字号（Pillow 可缩放默认字体）。
_RASTER_FONT_SIZE = 40


@dataclass(frozen=True)
class BuiltSample:
    """一份构造好的样本：PDF 字节 + 逐页真值。"""

    pdfBytes: bytes
    pages: tuple[PageTruth, ...]


def _normalizedBox(
    x: float, y: float, width: float, height: float
) -> tuple[float, float, float, float]:
    """reportlab（原点左下）矩形 → 归一化框（左上原点，同 RegionBox 口径）。"""

    return (
        round(x / _PAGE_WIDTH, 6),
        round((_PAGE_HEIGHT - (y + height)) / _PAGE_HEIGHT, 6),
        round((x + width) / _PAGE_WIDTH, 6),
        round((_PAGE_HEIGHT - y) / _PAGE_HEIGHT, 6),
    )


def _rasterPng(lines: list[str], width: int, height: int) -> bytes:
    """把若干行 ASCII 文字渲染成 PNG（Pillow 自带字体 ⇒ 跨平台一致）。"""

    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=_RASTER_FONT_SIZE)
    lineHeight = _RASTER_FONT_SIZE + 14
    for index, line in enumerate(lines):
        draw.text((16, 16 + index * lineHeight), line, fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _newCanvas() -> tuple[object, io.BytesIO]:
    """建 reportlab canvas（返回 canvas + 缓冲区）。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont(_CJK_FONT))
    buffer = io.BytesIO()
    return canvas.Canvas(buffer, pagesize=A4, invariant=1), buffer


def _drawRaster(
    canvasObj: object, pngBytes: bytes, x: float, y: float, width: float, height: float
) -> None:
    """把 PNG 贴到页面（保持调用方给定的宽高）。"""

    from reportlab.lib.utils import ImageReader

    canvasObj.drawImage(  # type: ignore[attr-defined]
        ImageReader(io.BytesIO(pngBytes)), x, y, width=width, height=height
    )


def _cjkFont() -> str:
    return _CJK_FONT


# ---------------------------------------------------------------------------
# 组一：纯文字层（含页眉页脚）—— C01
# ---------------------------------------------------------------------------


def buildTextSample(sampleId: str, seq: int, pageCount: int) -> BuiltSample:
    """纯文字层 PDF：页眉 + 正文 + 页脚。"""

    canvasObj, buffer = _newCanvas()
    pages: list[PageTruth] = []
    for pageNo in range(1, pageCount + 1):
        header = f"第 {pageNo} 页 / 共 {pageCount} 页"
        body = f"样本 {sampleId} 正文第 {pageNo} 页 合同编号 HT-2025-{seq:04d} 金额 {seq * 100} 元"
        footer = f"机密 L1 {sampleId}"
        canvasObj.setFont(_cjkFont(), 9)
        canvasObj.drawString(72, 800, header)
        canvasObj.setFont(_cjkFont(), 14)
        canvasObj.drawString(72, 700, body)
        canvasObj.setFont(_cjkFont(), 9)
        canvasObj.drawString(72, 60, footer)
        canvasObj.showPage()
        pages.append(
            PageTruth(
                pageNo=pageNo,
                text=f"{header} {body} {footer}",
                note="页眉/页脚各一行 + 正文一行",
            )
        )
    canvasObj.save()
    return BuiltSample(pdfBytes=buffer.getvalue(), pages=tuple(pages))


# ---------------------------------------------------------------------------
# 组二：整页扫描（无文字层）—— C06 / 清晰扫描 CER
# ---------------------------------------------------------------------------


def buildScanSample(sampleId: str, seq: int, pageCount: int) -> BuiltSample:
    """纯扫描 PDF：整页一张光栅图，**无文字层**。"""

    canvasObj, buffer = _newCanvas()
    pages: list[PageTruth] = []
    for pageNo in range(1, pageCount + 1):
        amount = seq * 10 + pageNo
        lines = [
            f"SCAN {sampleId}",
            f"PAGE {pageNo} OF {pageCount}",
            f"AMOUNT {amount} YUAN",
            f"CONTRACT HT-2025-{seq:04d}",
        ]
        pngBytes = _rasterPng(lines, 1000, 1400)
        from reportlab.lib.utils import ImageReader

        canvasObj.drawImage(
            ImageReader(io.BytesIO(pngBytes)),
            0,
            0,
            width=_PAGE_WIDTH,
            height=_PAGE_HEIGHT,
        )
        canvasObj.showPage()
        pages.append(
            PageTruth(
                pageNo=pageNo,
                # 扫描页**没有文字层** ⇒ 页面文字为空，内容全部记在**区域**里
                # （否则同一段文字会被真值算两遍 ⇒ CER 分母翻倍 ⇒ 假低分）。
                text="",
                regions=(
                    RegionTruth(
                        kind="scan",
                        text=" ".join(lines),
                        bbox=(0.0, 0.0, 1.0, 1.0),
                    ),
                ),
                note="整页光栅图（无文字层）",
            )
        )
    canvasObj.save()
    return BuiltSample(pdfBytes=buffer.getvalue(), pages=tuple(pages))


# ---------------------------------------------------------------------------
# 组三：混排（原生正文 + 光栅批注 + 异处同值）—— C02 / X01 / X02
# ---------------------------------------------------------------------------


def buildMixedSample(sampleId: str, seq: int, pageCount: int) -> BuiltSample:
    """混排 PDF：原生中文正文 + 内嵌光栅批注；同一金额出现在两个位置。"""

    canvasObj, buffer = _newCanvas()
    pages: list[PageTruth] = []
    for pageNo in range(1, pageCount + 1):
        amount = seq * 100 + pageNo
        body = f"样本 {sampleId} 第 {pageNo} 页 正文 合同编号 HT-2025-{seq:04d}"
        amountLine = f"金额 {amount} 元"
        # 异处同值（X02）：同一金额在正文的**另一个位置**再出现一次 ⇒ 两处都要留。
        repeatLine = f"复核金额 {amount} 元"
        annotation = f"ANNOT {sampleId} P{pageNo} {amount} TON"
        canvasObj.setFont(_cjkFont(), 14)
        canvasObj.drawString(72, 700, body)
        canvasObj.setFont(_cjkFont(), 12)
        canvasObj.drawString(72, 660, amountLine)
        canvasObj.drawString(72, 630, repeatLine)
        pngBytes = _rasterPng([annotation], 900, 200)
        _drawRaster(canvasObj, pngBytes, 72, 300, 300, 67)
        canvasObj.showPage()
        pages.append(
            PageTruth(
                pageNo=pageNo,
                text=f"{body} {amountLine} {repeatLine}",
                regions=(
                    RegionTruth(
                        kind="annotation",
                        text=annotation,
                        bbox=_normalizedBox(72, 300, 300, 67),
                    ),
                ),
                note="原生正文 + 光栅批注；同金额两处出现",
            )
        )
    canvasObj.save()
    return BuiltSample(pdfBytes=buffer.getvalue(), pages=tuple(pages))


# ---------------------------------------------------------------------------
# 组四：跨页表格（重复表头）+ 相邻异表 + 跨列合并 —— C05 / V13-03
# ---------------------------------------------------------------------------


def _tableGrid(sampleId: str, seq: int, pageNo: int) -> list[list[str]]:
    """跨页表的页面内容（页 1 末行与页 2 续行都带「合计」合并行）。"""

    if pageNo == 1:
        return [
            ["序号", "项目", "金额（元）"],
            ["1", "货款", f"{seq * 100 + 10} 元"],
            ["2", "运费", f"{seq * 100 + 20} 元"],
            ["合计", "", f"{seq * 100 + 30} 元"],
        ]
    return [
        ["序号", "项目", "金额（元）"],
        ["3", "保险", f"{seq * 100 + 40} 元"],
        ["合计", "", f"{seq * 100 + 50} 元"],
    ]


def _drawTable(
    canvasObj: object,
    rows: list[list[str]],
    *,
    x: float,
    y: float,
    spanRow: int | None = None,
) -> None:
    """画**带网格线**的表格（pdfplumber 才能检出表）。"""

    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle

    table = Table(rows, colWidths=[80, 120, 120])
    style = [
        ("GRID", (0, 0), (-1, -1), 0.6, colors.black),
        ("FONTNAME", (0, 0), (-1, -1), _cjkFont()),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]
    if spanRow is not None:
        style.append(("SPAN", (0, spanRow), (1, spanRow)))
    table.setStyle(TableStyle(style))
    width, height = table.wrapOn(canvasObj, 320, 200)
    table.drawOn(canvasObj, x, y - height)


def buildTableSample(sampleId: str, seq: int) -> BuiltSample:
    """跨页表（页 2 重复表头）+ 页 2 相邻的**另一张表**（列数不同）。"""

    canvasObj, buffer = _newCanvas()
    pages: list[PageTruth] = []

    # --- 页 1：跨页表 T1 的前半 ---
    grid1 = _tableGrid(sampleId, seq, 1)
    title1 = f"样本 {sampleId} 附件 1"
    canvasObj.setFont(_cjkFont(), 12)
    canvasObj.drawString(72, 760, title1)
    _drawTable(canvasObj, grid1, x=72, y=730, spanRow=3)
    canvasObj.showPage()
    pages.append(
        PageTruth(
            pageNo=1,
            text=title1,
            tables=(
                TableTruth(
                    tableId="T1",
                    header=tuple(grid1[0]),
                    rows=tuple(tuple(row) for row in grid1[1:]),
                    spans=({"row": 2, "col": 0, "rowSpan": 1, "colSpan": 2},),
                ),
            ),
            note="跨页表 T1 第 1 页（末行「合计」跨 2 列）",
        )
    )

    # --- 页 2：T1 续表（重复表头）+ 相邻的独立表 T2（列数不同） ---
    grid2 = _tableGrid(sampleId, seq, 2)
    title2 = f"样本 {sampleId} 附件 2"
    canvasObj.setFont(_cjkFont(), 12)
    canvasObj.drawString(72, 760, title2)
    _drawTable(canvasObj, grid2, x=72, y=730, spanRow=2)
    gridOther = [["编号", "说明"], ["A-1", "独立表"]]
    _drawTable(canvasObj, gridOther, x=72, y=450)
    canvasObj.showPage()
    pages.append(
        PageTruth(
            pageNo=2,
            text=title2,
            tables=(
                TableTruth(
                    tableId="T1",
                    header=tuple(grid2[0]),
                    rows=tuple(tuple(row) for row in grid2[1:]),
                    spans=({"row": 1, "col": 0, "rowSpan": 1, "colSpan": 2},),
                ),
                TableTruth(
                    tableId="T2",
                    header=tuple(gridOther[0]),
                    rows=tuple(tuple(row) for row in gridOther[1:]),
                    spans=(),
                ),
            ),
            note="T1 续表（重复表头）+ 相邻独立表 T2（2 列）",
        )
    )

    canvasObj.save()
    return BuiltSample(pdfBytes=buffer.getvalue(), pages=tuple(pages))


# ---------------------------------------------------------------------------
# 组五：图纸（矢量图形 + 光栅批注）—— C03 / X01
# ---------------------------------------------------------------------------


def buildDrawingSample(sampleId: str, seq: int, pageCount: int = 1) -> BuiltSample:
    """图纸 PDF：矢量矩形/线 + 叠在图形上的**光栅批注**。"""

    canvasObj, buffer = _newCanvas()
    pages: list[PageTruth] = []
    for pageNo in range(1, pageCount + 1):
        title = f"样本 {sampleId} 图纸 A-{pageNo:02d}"
        annotation = f"NOTE {sampleId} TORQUE 12.5 TON"
        canvasObj.setFont(_cjkFont(), 14)
        canvasObj.drawString(72, 760, title)
        canvasObj.rect(120, 300, 300, 250)
        canvasObj.line(120, 420, 420, 420)
        pngBytes = _rasterPng([annotation], 900, 200)
        _drawRaster(canvasObj, pngBytes, 140, 320, 260, 58)
        canvasObj.showPage()
        pages.append(
            PageTruth(
                pageNo=pageNo,
                text=title,
                regions=(
                    RegionTruth(
                        kind="annotation",
                        text=annotation,
                        bbox=_normalizedBox(140, 320, 260, 58),
                    ),
                ),
                note="矢量图形 + 叠放的光栅批注",
            )
        )
    canvasObj.save()
    return BuiltSample(pdfBytes=buffer.getvalue(), pages=tuple(pages))
