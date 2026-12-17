"""PDF 表格恢复（P0-03.T05 / C01 · V1.3 C01.02）：行列边界 + 跨页续表。

**现状缺口（批 2 遗留）**
批 2 的 PDF 表格处理只有 :func:`app.services.document_parser._renderTableAsMarkdown`
—— **逐页**把 pdfplumber 的 ``list[list[str]]`` 渲成 markdown。于是：

1. **跨页表被截断**：同一张表跨两页 ⇒ 两段独立 markdown，表头重复出现；
2. **重复表头进数据**：续表页的表头行被当成第一行数据；
3. **跨行跨列丢失**：pdfplumber 用 ``None`` 标记被合并覆盖的格子 ⇒ 直接
   渲染会丢列对齐；
4. **相邻异表可能误拼**：没有任何「是不是同一张表」的判据。

**本模块的判据（任务书 C01.02）**
- **续表**：相邻页的表 **列数相同** 且 **表头归一化后相同** ⇒ 合并为一张表，
  续表页的重复表头 **不入数据行**；
- **列不兼容拆表**：列数不同（或表头不同）⇒ **不合并**，各自成表；
- **跨页保留每个来源页框**：合并后的表保留每个来源页的归一化框（``frames``），
  证据链能回查「这一行来自第几页」；
- **跨行跨列**：由 pdfplumber 的单元格 bbox 与行/列边界比对得出 ``colSpan`` /
  ``rowSpan``，被合并覆盖的格子以空串占位（**不丢列对齐**）；
- **旋转页**：pdfplumber 按**显示空间**（``/Rotate`` 已生效）建网格 ⇒ 旋转页
  的表是**转置**的 ⇒ 按 ``/Rotate`` 把网格转回作者空间（连同跨格信息）。

**装饰性图形不产表**：矢量图形（矩形 + 线）会被 pdfplumber 误检成「空表」
⇒ **整表无有效文字 ⇒ 丢弃**（图纸批注仍走区域 OCR，见
:mod:`app.services.pdf_region_router`）。

**纯函数、无 I/O 副作用**：除 :func:`extractDocumentTables` 读 PDF 字节外，
全部是纯计算 ⇒ 可直接单测。
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

#: 表至少要有这么多列才认为是「表」（否则是图形/装饰框误检）。
#: V1.4 C01.02（真实副本教训）：设计版面的整页装饰框会被判成 **1 列大表**
#: ⇒ 整页文字进单个表头格（段落结构丢失）⇒ 1 列网格不再认为表。
MIN_TABLE_COLUMNS = 2

#: 跨页续表判据的**页边界容差**（归一化 0..1，左上原点）。
#: 续表必须发生在**相邻页**；页内/隔页的同表头表是**异表**（不合并）。
CONTINUATION_ADJACENT_PAGES = 1

#: 表头判定：表至少要有这么多行才有表头（只有 1 行 ⇒ 无表头）。
MIN_HEADER_ROWS = 2

#: 单元格跨行/跨列判定用的边界容差（pt）。
_BOUNDARY_EPS = 0.5


@dataclass(frozen=True)
class TableFrame:
    """表在**某个来源页**上的框（归一化 0..1，左上原点）。"""

    pageNo: int
    bbox: tuple[float, float, float, float]

    def asDict(self) -> dict:
        return {"page": self.pageNo, "bbox": [round(v, 6) for v in self.bbox]}


@dataclass(frozen=True)
class RecoveredTable:
    """恢复出的一张表（可能跨多页）。

    - ``tableId``：恢复顺序里的表序号（``T1``、``T2``…）。
    - ``header``：表头列名（空元组 = 无表头）。
    - ``rows``：数据行（**不含**表头；续表页的重复表头已剔除）。
    - ``spans``：跨行跨列：``{"row","col","rowSpan","colSpan"}``；``row``
      为**表体**行下标（从 0 起），表头自身的跨列记 ``row=-1``。
    - ``sourcePages``：来源页号（升序）。
    - ``frames``：每个来源页的框（与 ``sourcePages`` 一一对应）。
    - ``rowPages``：**每一行**来自哪一页（与 ``rows`` 一一对应）⇒ 跨页表的
      每一行都能回查来源页。
    """

    tableId: str
    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    spans: tuple[dict, ...]
    sourcePages: tuple[int, ...]
    frames: tuple[TableFrame, ...]
    rowPages: tuple[int, ...] = ()

    @property
    def columnCount(self) -> int:
        """列数（表头列数；无表头时取最宽数据行）。"""

        if self.header:
            return len(self.header)
        return max((len(row) for row in self.rows), default=0)

    def asDict(self) -> dict:
        """结构化字典（落进 ``TextBlock.table_data`` 的形状）。"""

        return {
            "header": list(self.header),
            "rows": [list(row) for row in self.rows],
            "spans": [dict(span) for span in self.spans],
            "sourcePages": list(self.sourcePages),
            "frames": [frame.asDict() for frame in self.frames],
            "rowPages": list(self.rowPages),
        }


@dataclass(frozen=True)
class PageTable:
    """单页单张表（**未跨页合并**）。"""

    pageNo: int
    grid: tuple[tuple[str, ...], ...]
    spans: tuple[dict, ...]
    bbox: tuple[float, float, float, float]


# ---------------------------------------------------------------------------
# 纯计算：归一化 / 网格变换 / 续表判据
# ---------------------------------------------------------------------------


def normalizeCellText(value: object) -> str:
    """单元格文字归一：NFKC + 折叠空白（pdfplumber 会在单元格里断行）。"""

    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value))
    return " ".join(text.split())


def headerSignature(header: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """表头签名（用于续表判据）：归一 + casefold。

    只抹排版噪声（空白/全半角/大小写）⇒ 「金额（元）」与「金额(元)」视为同一
    表头，但**不**抹内容差异（「金额」vs「数量」⇒ 不同表头 ⇒ 不合并）。
    """

    return tuple(normalizeCellText(cell).casefold() for cell in header)


def rotateGrid(
    grid: tuple[tuple[str, ...], ...] | list[list[str]], degrees: int
) -> tuple[tuple[str, ...], ...]:
    """把网格旋转（**逆时针为正**）。

    **方向约定**：``/Rotate=90`` 表示页面**顺时针**显示 ⇒ pdfplumber 的网格是
    「作者空间顺时针转 90°」的结果 ⇒ 转回作者空间需**逆时针**转 90°。

    - ``degrees=90``：逆时针 90°（用于 ``/Rotate=90`` 的页面）；
    - ``degrees=270``：顺时针 90°（用于 ``/Rotate=270`` 的页面）；
    - ``degrees=180``：180°（用于 ``/Rotate=180`` 的页面）。
    """

    rows = [tuple(row) for row in grid]
    if not rows:
        return ()
    normalized = degrees % 360
    if normalized == 0:
        return tuple(rows)
    if normalized == 180:
        return tuple(tuple(reversed(row)) for row in reversed(rows))
    width = max(len(row) for row in rows)
    padded = [row + ("",) * (width - len(row)) for row in rows]
    height = len(padded)
    if normalized == 90:
        return tuple(
            tuple(padded[rowIndex][colIndex] for rowIndex in range(height))
            for colIndex in range(width - 1, -1, -1)
        )
    if normalized == 270:
        return tuple(
            tuple(
                padded[rowIndex][colIndex] for rowIndex in range(height - 1, -1, -1)
            )
            for colIndex in range(width)
        )
    raise ValueError(f"unsupported rotation: {degrees}")


def rotateSpans(
    spans: tuple[dict, ...], degrees: int, gridWidth: int, gridHeight: int
) -> tuple[dict, ...]:
    """跨格信息随网格一起旋转。

    旋转把「行 ↔ 列」互换 ⇒ ``rowSpan`` 与 ``colSpan`` 也要互换；起点坐标
    按旋转后的网格尺寸重算（保持覆盖的格子集合不变）。
    """

    normalized = degrees % 360
    if normalized == 0:
        return spans
    rotated: list[dict] = []
    for span in spans:
        row = int(span.get("row", 0))
        col = int(span.get("col", 0))
        rowSpan = int(span.get("rowSpan", 1))
        colSpan = int(span.get("colSpan", 1))
        if normalized == 180:
            rotated.append(
                {
                    "row": gridHeight - row - rowSpan,
                    "col": gridWidth - col - colSpan,
                    "rowSpan": rowSpan,
                    "colSpan": colSpan,
                }
            )
        elif normalized == 90:
            rotated.append(
                {
                    "row": gridWidth - col - colSpan,
                    "col": row,
                    "rowSpan": colSpan,
                    "colSpan": rowSpan,
                }
            )
        else:  # 270
            rotated.append(
                {
                    "row": col,
                    "col": gridHeight - row - rowSpan,
                    "rowSpan": colSpan,
                    "colSpan": rowSpan,
                }
            )
    return tuple(rotated)


def isContinuation(previous: RecoveredTable, candidate: RecoveredTable) -> bool:
    """续表判据：列数相同 **且** 表头归一化后相同。

    任一不满足 ⇒ **拆表**（不合并）。**空表头**不参与判据（无表头的表无法
    判断是不是续表 ⇒ 保守不合并）。
    """

    if not previous.header or not candidate.header:
        return False
    if previous.columnCount != candidate.columnCount:
        return False
    return headerSignature(previous.header) == headerSignature(candidate.header)


def splitHeaderAndRows(
    grid: tuple[tuple[str, ...], ...],
) -> tuple[tuple[str, ...], tuple[tuple[str, ...], ...]]:
    """网格 ⇒ （表头, 数据行）。

    表头判定：**首行全非空** 且 **总行数 ≥ 2** ⇒ 首行是表头；否则整表都是
    数据行（表头为空元组）。
    """

    if not grid:
        return (), ()
    hasHeader = len(grid) >= MIN_HEADER_ROWS and all(
        normalizeCellText(cell) for cell in grid[0]
    )
    if not hasHeader:
        return (), tuple(tuple(normalizeCellText(cell) for cell in row) for row in grid)
    header = tuple(normalizeCellText(cell) for cell in grid[0])
    rows = tuple(
        tuple(normalizeCellText(cell) for cell in row) for row in grid[1:]
    )
    return header, rows


def pageTablesHaveHeader(pageTables: list[PageTable]) -> bool:
    """页面的网格是否**全部带表头**（块替换守卫，V1.4 C01.02）。

    **为什么按页守卫**：无表头的网格无法与「卡片/装饰版面误检」区分 ——
    真实副本（宣传册第 2 页）上，无表头 2×2 卡片网格被当表替换后，页块变成
    「表外文字在前、卡片在后」，阅读顺序与视觉顺序相反。表格恢复是
    **增强**，输入不可信时保守回退文字层（内容不丢，只放弃结构增强）⇒
    页面任一网格无表头 ⇒ 整页保持文字层块。
    """

    if not pageTables:
        return False
    return all(splitHeaderAndRows(table.grid)[0] for table in pageTables)


# ---------------------------------------------------------------------------
# pdfplumber 抽取
# ---------------------------------------------------------------------------


def _axisBoundaries(
    cellsByRow: list[list[tuple[float, float, float, float] | None]],
    axis: str,
) -> list[float]:
    """行/列边界（坐标切点）：由所有单元格的端点去重排序得到。

    合并单元格的端点与普通边界重合 ⇒ 不会引入伪列/伪行。
    """

    endpoints: set[float] = set()
    for row in cellsByRow:
        for bbox in row:
            if bbox is None:
                continue
            if axis == "x":
                endpoints.add(round(float(bbox[0]), 3))
                endpoints.add(round(float(bbox[2]), 3))
            else:
                endpoints.add(round(float(bbox[1]), 3))
                endpoints.add(round(float(bbox[3]), 3))
    return sorted(endpoints)


def _coveredBands(
    low: float, high: float, boundaries: list[float]
) -> list[int]:
    """区间 ``[low, high]`` 覆盖了哪些边界带（带下标）。"""

    return [
        index
        for index in range(len(boundaries) - 1)
        if boundaries[index] < high - _BOUNDARY_EPS
        and boundaries[index + 1] > low + _BOUNDARY_EPS
    ]


def _pageTables(page: object, pageNo: int, rotation: int) -> list[PageTable]:
    """单页的表（pdfplumber ``find_tables`` ⇒ 网格 + 跨格 + **作者空间**框）。

    框会被转回**作者空间**（原页坐标）⇒ 旋转页的框与未旋转页同口径。
    页内多张表按**作者空间**的上下位置排序（显示空间的顺序在旋转页上是反的）。
    """

    tables = page.find_tables()  # type: ignore[attr-defined]
    pageWidth = float(page.width)
    pageHeight = float(page.height)
    results: list[PageTable] = []
    for table in tables:
        rows = list(table.rows)
        if not rows:
            continue
        cellsByRow: list[list[tuple[float, float, float, float] | None]] = [
            list(row.cells) for row in rows
        ]
        extracted = table.extract()
        xBoundaries = _axisBoundaries(cellsByRow, "x")
        yBoundaries = _axisBoundaries(cellsByRow, "y")
        columnCount = len(xBoundaries) - 1
        rowCount = len(yBoundaries) - 1
        if columnCount < MIN_TABLE_COLUMNS or rowCount <= 0:
            continue
        grid: list[tuple[str, ...]] = []
        spans: list[dict] = []
        for rowIndex, cells in enumerate(cellsByRow):
            texts = ["" for _ in range(columnCount)]
            rowTexts = extracted[rowIndex] if rowIndex < len(extracted) else []
            for colIndex, bbox in enumerate(cells):
                if bbox is None:
                    continue
                xBands = _coveredBands(float(bbox[0]), float(bbox[2]), xBoundaries)
                yBands = _coveredBands(float(bbox[1]), float(bbox[3]), yBoundaries)
                if not xBands or not yBands:
                    continue
                startCol = xBands[0]
                startRow = yBands[0]
                rawText = rowTexts[colIndex] if colIndex < len(rowTexts) else None
                texts[startCol] = normalizeCellText(rawText)
                colSpan = len(xBands)
                rowSpan = len(yBands)
                if colSpan > 1 or rowSpan > 1:
                    spans.append(
                        {
                            "row": startRow,
                            "col": startCol,
                            "rowSpan": rowSpan,
                            "colSpan": colSpan,
                        }
                    )
            grid.append(tuple(texts))
        if not _hasContent(grid):
            continue  # 图形误检（矢量矩形被当成空表）
        bbox = table.bbox
        authorBBox = authorSpaceBBox(
            (
                float(bbox[0]),
                float(bbox[1]),
                float(bbox[2]),
                float(bbox[3]),
            ),
            rotation,
            pageWidth,
            pageHeight,
        )
        inverse = inverseRotation(rotation)
        if inverse:
            displayWidth = max(len(row) for row in grid)
            displayHeight = len(grid)
            spans = list(
                rotateSpans(
                    tuple(spans),
                    inverse,
                    gridWidth=displayWidth,
                    gridHeight=displayHeight,
                )
            )
            grid = rotateGrid(grid, inverse)
        results.append(
            PageTable(
                pageNo=pageNo,
                grid=tuple(grid),
                spans=tuple(spans),
                bbox=tuple(round(value, 6) for value in authorBBox),
            )
        )
    results.sort(key=lambda table: (table.bbox[1], table.bbox[0]))
    return results


def _hasContent(grid: list[tuple[str, ...]]) -> bool:
    """网格里是否有有效文字（空表 = 图形误检）。"""

    return any(normalizeCellText(cell) for row in grid for cell in row)


def _pageRotations(pdfBytes: bytes) -> dict[int, int]:
    """逐页 ``/Rotate``（0/90/180/270；读不到 ⇒ 0）。"""

    import io

    import pypdf

    rotations: dict[int, int] = {}
    try:
        reader = pypdf.PdfReader(io.BytesIO(pdfBytes))
        for index, page in enumerate(reader.pages, start=1):
            raw = page.get("/Rotate")
            rotations[index] = int(raw) % 360 if raw else 0
    except Exception:  # noqa: BLE001 —— 读不到旋转按 0 处理
        return {}
    return rotations


def inverseRotation(rotate: int) -> int:
    """``/Rotate`` ⇒ 网格要施加的**逆**旋转角度（逆时针为正）。"""

    if rotate == 90:
        return 90
    if rotate == 270:
        return 270
    if rotate == 180:
        return 180
    return 0


def authorSpaceBBox(
    displayBBox: tuple[float, float, float, float],
    rotation: int,
    displayWidth: float,
    displayHeight: float,
) -> tuple[float, float, float, float]:
    """显示空间框 ⇒ **作者空间**归一化框（左上原点，0..1）。

    pdfplumber 的页面几何已按 ``/Rotate`` 旋转 ⇒ 它的框是**显示空间**的。
    证据链要的是「原页坐标」⇒ 必须转回去。

    ``/Rotate=90``（顺时针显示）：显示空间的**右边**对应作者空间的**上边**，
    显示空间的**上边**对应作者空间的**左边**。
    """

    x0, top, x1, bottom = displayBBox
    if rotation == 90:
        return (
            top / displayHeight,
            (displayWidth - x1) / displayWidth,
            bottom / displayHeight,
            (displayWidth - x0) / displayWidth,
        )
    if rotation == 270:
        return (
            (displayHeight - bottom) / displayHeight,
            x0 / displayWidth,
            (displayHeight - top) / displayHeight,
            x1 / displayWidth,
        )
    if rotation == 180:
        return (
            (displayWidth - x1) / displayWidth,
            (displayHeight - bottom) / displayHeight,
            (displayWidth - x0) / displayWidth,
            (displayHeight - top) / displayHeight,
        )
    return (x0 / displayWidth, top / displayHeight, x1 / displayWidth, bottom / displayHeight)


@dataclass(frozen=True)
class PageContent:
    """单页的「表外文字 + 表」。

    - ``textOutsideTables``：**表格框之外**的文字（表格内容已被剔除 ⇒ 不会
      与恢复出的表格块**重复**）。
    - ``tables``：该页的表（作者空间坐标、已按作者空间上下位置排序）。
    """

    pageNo: int
    textOutsideTables: str
    tables: tuple[PageTable, ...]


def _outsideTableText(page: object, tableBBoxes: list[tuple[float, float, float, float]]) -> str:
    """剔除表格框内的字符后的页文字。"""

    if not tableBBoxes:
        try:
            return (page.extract_text() or "").strip()  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001 —— 取不到文字按空处理
            return ""

    def keep(obj: dict) -> bool:
        if obj.get("object_type") != "char":
            return True
        x0 = float(obj.get("x0", 0.0))
        x1 = float(obj.get("x1", 0.0))
        top = float(obj.get("top", 0.0))
        bottom = float(obj.get("bottom", 0.0))
        for bx0, btop, bx1, bbottom in tableBBoxes:
            if x0 < bx1 and x1 > bx0 and top < bbottom and bottom > btop:
                return False
        return True

    try:
        filtered = page.filter(keep)  # type: ignore[attr-defined]
        return (filtered.extract_text() or "").strip()
    except Exception:  # noqa: BLE001 —— 取不到文字按空处理
        return ""


def extractPageContent(
    content: bytes,
    *,
    pageNumbers: list[int] | None = None,
) -> dict[int, PageContent]:
    """一次 pdfplumber 扫描 ⇒ ``页号 → PageContent``（表外文字 + 表）。

    **一次扫描**同时拿「表」与「表外文字」⇒ 表格内容不会被算两遍。
    """

    import io

    import pdfplumber

    rotations = _pageRotations(content)
    results: dict[int, PageContent] = {}
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for pageIndex, page in enumerate(pdf.pages, start=1):
            if pageNumbers is not None and pageIndex not in pageNumbers:
                continue
            rotation = rotations.get(pageIndex, 0)
            pageTables = _pageTables(page, pageIndex, rotation)
            text = _outsideTableText(page, _displayTableBBoxes(page))
            results[pageIndex] = PageContent(
                pageNo=pageIndex,
                textOutsideTables=text,
                tables=tuple(pageTables),
            )
    return results


def _displayTableBBoxes(page: object) -> list[tuple[float, float, float, float]]:
    """页内所有表在**显示空间**的框（用于剔除表内字符）。"""

    try:
        tables = page.find_tables()  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return []
    boxes: list[tuple[float, float, float, float]] = []
    for table in tables:
        bbox = table.bbox
        boxes.append(
            (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
        )
    return boxes


def extractDocumentTables(
    content: bytes,
    *,
    pageNumbers: list[int] | None = None,
) -> list[PageTable]:
    """逐页抽表（**未跨页合并**）⇒ ``PageTable`` 列表。

    旋转页的网格会被**转回作者空间**（否则整张表是转置的）。
    """

    return [
        table
        for pageContent in extractPageContent(content, pageNumbers=pageNumbers).values()
        for table in pageContent.tables
    ]


# ---------------------------------------------------------------------------
# 跨页合并
# ---------------------------------------------------------------------------


def mergeCrossPageTables(pageTables: list[PageTable]) -> list[RecoveredTable]:
    """把逐页的表合并成「表」（跨页续表合并，独立表不合并）。

    合并规则见 :func:`isContinuation`：**列数相同 + 表头相同**才合并；
    续表页的重复表头 **不入数据行**；合并后保留每个来源页的框。
    """

    recovered: list[RecoveredTable] = []
    perPage: dict[int, list[PageTable]] = {}
    for table in pageTables:
        perPage.setdefault(table.pageNo, []).append(table)

    for pageNo in sorted(perPage):
        for pageTable in perPage[pageNo]:
            header, rows = splitHeaderAndRows(pageTable.grid)
            rowOffset = 1 if header else 0
            candidate = RecoveredTable(
                tableId="",
                header=header,
                rows=rows,
                spans=_shiftSpans(pageTable.spans, -rowOffset),
                sourcePages=(pageNo,),
                frames=(TableFrame(pageNo=pageNo, bbox=pageTable.bbox),),
                rowPages=tuple(pageNo for _ in rows),
            )
            previous = recovered[-1] if recovered else None
            if (
                previous is not None
                # V1.4 C01.02（真实副本教训）：只允许**相邻页**续表 ——
                # 同页 / 隔页的同表头表是**异表**（相邻异表不得误拼）。
                and candidate.sourcePages[0] - previous.sourcePages[-1]
                == CONTINUATION_ADJACENT_PAGES
                and isContinuation(previous, candidate)
            ):
                recovered[-1] = _appendContinuation(previous, candidate)
                continue
            recovered.append(candidate)

    return [
        RecoveredTable(
            tableId=f"T{index + 1}",
            header=table.header,
            rows=table.rows,
            spans=table.spans,
            sourcePages=table.sourcePages,
            frames=table.frames,
            rowPages=table.rowPages,
        )
        for index, table in enumerate(recovered)
    ]


def _shiftSpans(spans: tuple[dict, ...], rowOffset: int) -> tuple[dict, ...]:
    """跨格行下标平移（表头行剔除 ⇒ 减 1；接在已有表体之后 ⇒ 加偏移）。"""

    return tuple(
        {
            "row": int(span.get("row", 0)) + rowOffset,
            "col": int(span.get("col", 0)),
            "rowSpan": int(span.get("rowSpan", 1)),
            "colSpan": int(span.get("colSpan", 1)),
        }
        for span in spans
    )


def _appendContinuation(
    previous: RecoveredTable, candidate: RecoveredTable
) -> RecoveredTable:
    """把续表接到前一张表后面（重复表头不入数据行）。"""

    return RecoveredTable(
        tableId=previous.tableId,
        header=previous.header,
        rows=previous.rows + candidate.rows,
        spans=previous.spans + _shiftSpans(candidate.spans, len(previous.rows)),
        sourcePages=previous.sourcePages + candidate.sourcePages,
        frames=previous.frames + candidate.frames,
        rowPages=previous.rowPages + candidate.rowPages,
    )


# ---------------------------------------------------------------------------
# 渲染
# ---------------------------------------------------------------------------


def renderTableMarkdown(table: RecoveredTable) -> str:
    """恢复出的表 ⇒ markdown（表头只出现一次；跨页只此一处）。"""

    return renderRowsMarkdown(table.header, table.rows)


def renderRowsMarkdown(
    header: tuple[str, ...], rows: tuple[tuple[str, ...], ...] | list
) -> str:
    """（表头 + 行）⇒ markdown。

    表头行与数据行分开 ⇒ 续表页的**重复表头**不会变成数据行。
    """

    width = len(header) if header else max((len(row) for row in rows), default=0)
    if width <= 0:
        return ""
    lines: list[str] = []
    if header:
        headerCells = list(header) + [""] * (width - len(header))
        lines.append("| " + " | ".join(headerCells) + " |")
        lines.append("|" + "|".join(["---"] * width) + "|")
    for row in rows:
        cells = list(row) + [""] * (width - len(row))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)
