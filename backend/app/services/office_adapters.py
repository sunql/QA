"""Office 适配器（批 2b-ii）：DOCX / XLSX / XLS / PPTX。

从 ``document_parser`` 拆出（原文件逼近 800 行治理上限；批 2b-ii 三适配器
重写会进一步膨胀）。对外接口经 ``document_parser`` 的模块级 ``__getattr__``
惰性再导出 ⇒ 调用方与测试的 import 路径不变（``from app.services.document_parser
import _parseDocx`` 仍可用）。

本模块依赖 ``document_parser`` 的 ``TextBlock`` / ``DocumentParserError`` /
``_renderTableAsMarkdown``；反向依赖只在 ``document_parser`` 的
``parse_document`` 内部以局部 import 出现，避免模块加载期循环导入。

批 2b-ii 进度：
- Task 1：DOCX 重写（文档流顺序 + 标题层级 + 表格双表征）
- Task 2：XLSX/XLS 重写（行级化 + 单元格 locator + 合并区保留 + 截断标记）
          表格行级化在**适配器内**完成：行块需要 ``cellRange`` 这类单元格
          坐标，Worker 的 ``expandTableRows`` 无法凭空推导，故 XLSX table 块
          以 ``table_data.rowsExpanded=True`` 显式声明「行已展开」，Worker 跳过
          二次展开（避免同一行落两份向量）。
- Task 3：PPTX 升级（页级拆块 标题/正文/表格 + 真实幻灯片页号）。
"""

from __future__ import annotations

import logging
import re

from app.services.document_parser import (
    DocumentParserError,
    TextBlock,
    _renderTableAsMarkdown,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# DOCX（批 2b-ii Task 1 重写）
# ---------------------------------------------------------------------------


_HEADING_STYLE_PREFIX = "heading"
_HEADING_LEVEL_RE = re.compile(r"\d+")


def _headingLevel(para: object) -> int | None:
    """段落若是标题则返回其层级（1..N），否则 None。

    为什么直读 ``w:pStyle/@w:val`` 而不是 ``para.style.name``：后者要先解析
    ``word/styles.xml``，部件缺失时 python-docx 会把**所有**段落一律报成
    ``Normal``（已实测）——标题被静默漏掉。样式 ID 是任何合规 DOCX 都带的
    原始属性，不受样式表能否解析影响。

    已知限制：中文版 Word 可能用数字样式 ID（``1``/``2``/``3``），本实现只认
    ``Heading<n>`` 形式；这类文档退化为无 ``section_path``（页码/段号不受影响）。
    """
    from docx.oxml.ns import qn

    pPr = para._p.find(qn("w:pPr"))  # type: ignore[attr-defined]
    if pPr is None:
        return None
    pStyle = pPr.find(qn("w:pStyle"))
    if pStyle is None:
        return None
    styleId = (pStyle.get(qn("w:val")) or "").lower()
    if not styleId.startswith(_HEADING_STYLE_PREFIX):
        return None
    match = _HEADING_LEVEL_RE.search(styleId[len(_HEADING_STYLE_PREFIX) :])
    return int(match.group()) if match else 1


def _parseDocx(content: bytes) -> list[TextBlock]:
    """解析 DOCX：文档流顺序遍历（段落 + 表格交错），标题层级进 section_path。

    关键修复：python-docx 的 ``doc.paragraphs`` **不含**表格，旧实现遍历段落
    ⇒ 表格被静默丢弃。这里改遍历 ``document.element.body``（``w:p`` 与
    ``w:tbl`` 按真实顺序交错）。

    表格走 B2 双表征：``block_type='table'`` + ``table_data={header, rows}``；
    **行级化不在适配器做**——Worker 的 ``expandTableRows`` 统一展开
    （一套机制贯穿 PDF/DOCX）。
    """
    try:
        import io

        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        doc = Document(io.BytesIO(content))
        blocks: list[TextBlock] = []
        sectionPath: list[str] = []
        blockNo = 0
        for element in doc.element.body:
            if element.tag.endswith("}p"):
                para = Paragraph(element, doc)
                text = para.text.strip()
                if not text:
                    continue
                blockNo += 1
                level = _headingLevel(para)
                if level is not None:
                    # 层级栈：同级及更深的旧标题弹出后再压入新标题
                    del sectionPath[level - 1 :]
                    sectionPath.append(text)
                blocks.append(
                    TextBlock(
                        text=text,
                        page_number=None,
                        section_name=sectionPath[-1] if sectionPath else None,
                        paragraph_no=blockNo,
                        section_path=list(sectionPath) or None,
                    )
                )
            elif element.tag.endswith("}tbl"):
                table = Table(element, doc)
                rows = [
                    [(cell.text or "").strip() for cell in row.cells]
                    for row in table.rows
                ]
                rows = [row for row in rows if any(row)]
                if not rows:
                    continue
                blockNo += 1
                blocks.append(
                    TextBlock(
                        text=_renderTableAsMarkdown(rows),
                        page_number=None,
                        section_name=sectionPath[-1] if sectionPath else None,
                        paragraph_no=blockNo,
                        block_type="table",
                        table_data={"rows": rows[1:], "header": rows[0]},
                        section_path=list(sectionPath) or None,
                    )
                )
        return blocks
    except Exception as e:
        raise DocumentParserError(f"DOCX parsing failed: {e}") from e


# ---------------------------------------------------------------------------
# XLSX / XLS（批 2b-ii Task 2 重写）
# ---------------------------------------------------------------------------

# 单 sheet 的行数上限。Excel 大表按 sheet 拆块，每块仍受上游
# ``_MAX_SOURCE_CHARS``（1MB）兜底 —— 这里把每 sheet 自身先按行数封顶，
# 避免单 sheet 10000 行就把整文件吃光预算。
_MAX_EXCEL_ROWS_PER_SHEET = 2000
_MAX_EXCEL_CELL_CHARS = 200

_TRUNCATION_NOTE = (
    "\n\n_(已截断到前 {shown} 行，原 sheet 共 {total} 行；"
    "如需全量请拆分文件)_"
)


def _columnLetter(colIndex: int) -> str:
    """1-based 列号 → Excel 列字母（1→A，27→AA）。"""
    letters = ""
    while colIndex > 0:
        colIndex, remainder = divmod(colIndex - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def _columnIndexFromRef(cellRef: str) -> int | None:
    """单元格引用 ``"C12"`` → 1-based 列号（``C`` → 3）；无字母返回 None。

    稀疏写入的导出（WPS / BI 工具）常用 ``<c r="C1">`` 而省略中间的 B 列
    ``<c>`` —— 若按出现顺序编号，C1 会被错配到 B 列、值与标签错位。
    """
    letters = ""
    for char in cellRef:
        if char.isalpha():
            letters += char
        else:
            break
    if not letters:
        return None
    colIndex = 0
    for char in letters.upper():
        colIndex = colIndex * 26 + (ord(char) - ord("A") + 1)
    return colIndex


def _cellRange(
    topRow: int, leftCol: int, bottomRow: int, rightCol: int
) -> str:
    """矩形区域 → ``A1:B3`` 形式（行列均为 1-based 绝对坐标）。"""
    return (
        f"{_columnLetter(leftCol)}{topRow}:"
        f"{_columnLetter(rightCol)}{bottomRow}"
    )


def _cleanCell(value: object) -> str:
    """单元格值 → 文本：None 空串、换行压平、单 cell 长度封顶。"""
    if value is None:
        return ""
    text = str(value).strip().replace("\n", " ")
    return text[:_MAX_EXCEL_CELL_CHARS]


def _normalizePrintArea(printArea: object) -> str | None:
    """``ws.print_area`` 统一成字符串（openpyxl 可能给 str/list/空串）。"""
    if not printArea:
        return None
    if isinstance(printArea, (list, tuple)):
        joined = ",".join(str(part) for part in printArea if part)
        return joined or None
    return str(printArea)


def _excelLocator(
    sheetName: str,
    topRow: int,
    leftCol: int,
    bottomRow: int,
    rightCol: int,
    *,
    visible: bool,
    printArea: str | None,
) -> dict:
    """单元格范围定位符（落库时并入 ``document_block.locator`` JSONB）。"""
    locator: dict = {
        "sheet": sheetName,
        "cellRange": _cellRange(topRow, leftCol, bottomRow, rightCol),
        "rowStart": topRow,
        "rowEnd": bottomRow,
        "visible": visible,
    }
    if printArea:
        locator["printArea"] = printArea
    return locator


def _trimmedGrid(
    cellValues: dict[tuple[int, int], object],
) -> tuple[list[list[str]], int, int] | None:
    """绝对坐标单元格字典 → 去掉四周全空行/列后的矩形网格。

    返回 ``(rows, topRow, leftCol)``，``topRow``/``leftCol`` 是矩形左上角的
    **原始** 1-based 坐标 —— ``cellRange`` 必须反映真实位置（如数据从第 2 行
    起就不能报 ``A1``）。全空返回 ``None``。
    """
    nonEmpty = [
        (row, col)
        for (row, col), value in cellValues.items()
        if _cleanCell(value)
    ]
    if not nonEmpty:
        return None
    topRow = min(row for row, _ in nonEmpty)
    bottomRow = max(row for row, _ in nonEmpty)
    leftCol = min(col for _, col in nonEmpty)
    rightCol = max(col for _, col in nonEmpty)
    rows = [
        [
            _cleanCell(cellValues.get((row, col)))
            for col in range(leftCol, rightCol + 1)
        ]
        for row in range(topRow, bottomRow + 1)
    ]
    return rows, topRow, leftCol


def _renderGridAsMarkdown(
    sheetName: str, rows: list[list[str]], note: str
) -> str:
    """二维行数据 → markdown table（表头 + 分隔行 + 数据行）。"""
    width = max((len(row) for row in rows), default=1)
    padded = [row + [""] * (width - len(row)) for row in rows]
    lines = [f"## {sheetName}", ""]
    lines.append("| " + " | ".join(padded[0]) + " |")
    lines.append("|" + "|".join(["---"] * width) + "|")
    for row in padded[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines) + note


def _headerLabel(header: list[str], colIndex: int) -> str:
    label = header[colIndex] if colIndex < len(header) else ""
    return label or f"列{colIndex + 1}"


def _rowText(sheetName: str, header: list[str], row: list[str]) -> str:
    """单行 → ``Sheet名 | 列名: 值 | …``（检索侧可读的行级文本）。"""
    pairs = [
        f"{_headerLabel(header, colIndex)}: {value}"
        for colIndex, value in enumerate(row)
    ]
    return f"{sheetName} | " + " | ".join(pairs)


def _sheetBlocks(
    sheetName: str,
    rows: list[list[str]],
    *,
    topRow: int,
    leftCol: int,
    mergedRegions: list[dict],
    visible: bool,
    printArea: str | None,
    paragraphStart: int,
) -> tuple[list[TextBlock], int]:
    """一张 sheet → 1 个 table 块 + 每行 1 个 table_row 块。

    截断语义：总行数（含表头）超过 ``_MAX_EXCEL_ROWS_PER_SHEET`` ⇒ **只出**
    table 块并置 ``table_data.truncated=True`` + 文本截断标记（不冒充全表）。
    此时不产行块 —— 大表逐行块会一次性膨胀数百上千块，且已明确标记不完整。

    ``table_data.rowsExpanded=True`` 是给 Worker 的信号：行级化已经由适配器
    完成（行块带 ``cellRange``），``expandTableRows`` 不得二次展开。
    """
    if not rows:
        return [], paragraphStart

    totalRows = len(rows)
    truncated = totalRows > _MAX_EXCEL_ROWS_PER_SHEET
    shownRows = rows[:_MAX_EXCEL_ROWS_PER_SHEET] if truncated else rows
    width = max((len(row) for row in shownRows), default=1)
    rightCol = leftCol + width - 1
    lastRow = topRow + len(shownRows) - 1
    header = shownRows[0]

    note = ""
    if truncated:
        note = _TRUNCATION_NOTE.format(
            shown=_MAX_EXCEL_ROWS_PER_SHEET, total=totalRows
        )

    blocks: list[TextBlock] = [
        TextBlock(
            text=_renderGridAsMarkdown(sheetName, shownRows, note),
            page_number=None,
            section_name=sheetName,
            paragraph_no=paragraphStart,
            block_type="table",
            table_data={
                "header": header,
                "rows": shownRows[1:],
                "mergedRegions": mergedRegions,
                "truncated": truncated,
                "rowsExpanded": True,
            },
            locator=_excelLocator(
                sheetName,
                topRow,
                leftCol,
                lastRow,
                rightCol,
                visible=visible,
                printArea=printArea,
            ),
        )
    ]

    if truncated:
        return blocks, paragraphStart + 1

    paragraphNo = paragraphStart + 1
    for offset, row in enumerate(shownRows[1:], start=1):
        if not any(row):
            continue  # 全空行不进检索（与 Worker expandTableRows 一致）
        actualRow = topRow + offset
        blocks.append(
            TextBlock(
                text=_rowText(sheetName, header, row),
                page_number=None,
                section_name=sheetName,
                paragraph_no=paragraphNo,
                block_type="table_row",
                locator=_excelLocator(
                    sheetName,
                    actualRow,
                    leftCol,
                    actualRow,
                    rightCol,
                    visible=visible,
                    printArea=printArea,
                ),
            )
        )
        paragraphNo += 1
    return blocks, paragraphNo


def _blocksFromOpenpyxlWorkbook(wb: object) -> list[TextBlock]:
    """已加载的 openpyxl workbook → 行级化块（每 sheet 一段）。"""
    blocks: list[TextBlock] = []
    paragraphNo = 1
    for ws in wb.worksheets:  # type: ignore[attr-defined]
        cellValues: dict[tuple[int, int], object] = {}
        for rowIdx, row in enumerate(ws.iter_rows(values_only=True), start=1):
            for colIdx, value in enumerate(row, start=1):
                if value is not None:
                    cellValues[(rowIdx, colIdx)] = value

        mergedRegions: list[dict] = []
        for mergedRange in ws.merged_cells.ranges:
            # 值语义 = 只保留左上角值，其余格空（openpyxl 读值本就是 None）。
            # 合并区间元数据由 mergedRegions 原样携带，不靠复制值再表达 ——
            # 把 banner（如 A1:E1）复制满整行会让 header/cellRange 被撑大、
            # 行块出现同一串空标签对。
            topLeft = ws.cell(mergedRange.min_row, mergedRange.min_col).value
            mergedRegions.append(
                {
                    "range": str(mergedRange),
                    "topLeftValue": _cleanCell(topLeft),
                }
            )

        grid = _trimmedGrid(cellValues)
        if grid is None:
            continue
        rows, topRow, leftCol = grid
        sheetBlocks, paragraphNo = _sheetBlocks(
            ws.title,
            rows,
            topRow=topRow,
            leftCol=leftCol,
            mergedRegions=mergedRegions,
            visible=ws.sheet_state == "visible",
            printArea=_normalizePrintArea(ws.print_area),
            paragraphStart=paragraphNo,
        )
        blocks.extend(sheetBlocks)
    return blocks


def _parseXlsx(content: bytes) -> list[TextBlock]:
    """解析 XLSX：每 sheet = table 块 + 每数据行 table_row 块（行级化）。

    读取策略：
    - ``data_only=True``：公式 cell 取**缓存的计算结果**而非公式字符串。
    - **不用** ``read_only=True``：只读工作表不暴露 ``merged_cells`` /
      ``print_area``（实测 ``ReadOnlyWorksheet`` 无该属性），而这两项正是
      V0.2「原生网格」地基要求的字段。
    - 合并区原样进 ``table_data.mergedRegions``；单元格值只保留在左上角，
      其余格为空（不复制填充）。

    兜底策略（2026-09-14）：openpyxl 对某些第三方导出（WPS / 某些 BI
    工具）的 xlsx 抛 ``could not read stylesheet from None``，但实际数据
    完整。openpyxl 失败时降级到 ``_parseXlsxRawFallback`` 直接读 OOXML。
    """
    try:
        import io

        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(content), data_only=True)
        try:
            return _blocksFromOpenpyxlWorkbook(wb)
        finally:
            wb.close()
    except Exception as primaryError:
        logger.info(
            "openpyxl 解析 xlsx 失败，降级到 raw XML 读取: %s", primaryError
        )
        try:
            return _parseXlsxRawFallback(content)
        except Exception as fallbackError:
            # 兜底也挂才当作真错误上抛 —— 此时文件多半真损坏
            raise DocumentParserError(
                f"XLSX parsing failed: openpyxl={primaryError}; raw={fallbackError}"
            ) from fallbackError


def _openXlsWorkbook(content: bytes) -> object:
    """打开 BIFF8 工作簿，**带上格式信息**（合并区解析的前提）。

    xlrd 2.x 实测：``sheet.merged_cells`` 只有在 ``formatting_info=True`` 时
    才被填充；默认 ``False`` 恒为空 ⇒ 合并区会被静默丢失。少数文件不支持
    格式信息（抛 ``NotImplementedError``）时退回普通打开（数据仍可读，
    仅合并区拿不到）。
    """
    import xlrd

    try:
        return xlrd.open_workbook(
            file_contents=content, formatting_info=True
        )
    except NotImplementedError:
        return xlrd.open_workbook(file_contents=content)


def _parseXls(content: bytes) -> list[TextBlock]:
    """解析老式 .xls（BIFF8，OLE2 二进制）—— 走 xlrd 2.x。

    输出形状与 XLSX **完全一致**：table 块（tableData 含 mergedRegions/
    truncated）+ 每数据行 table_row 块 + 同一套 locator（sheet/cellRange/
    rowStart/rowEnd/visible/printArea）。BIFF8 的「公式缓存」= 存储值直读。

    xlrd 2.x 已**只读 .xls**：读 .xlsx 会抛 ``XLRDError``。dispatch 已
    把 .xlsx 路由到 ``_parseXlsx``，这里只处理 .xls。

    已知 xlrd 2.x 限制（用户常踩）：
    - BIFF4（Excel 95 早期）格式不支持
    - 含 chart-only / VBA project 的工作簿可能解析失败
    - .xls 后缀但实际是 .xlsx 改名（Excel 偶发）→ 抛 ``XLRDError``
    这三种情况给前端一句具体提示（"用 WPS/Excel 另存为 xlsx"），而不是
    笼统的「文件损坏」。
    """
    import xlrd

    try:
        wb = _openXlsWorkbook(content)
    except xlrd.XLRDError as e:
        msg = str(e)
        if "xlsx file" in msg:
            raise DocumentParserError(
                "文件扩展名是 .xls 但实际是 Excel 2007+ 的 xlsx 格式。"
                "请在 Excel/WPS 中『另存为 → Excel 97-2003 工作簿 (.xls)』"
                "或直接改后缀为 .xlsx 重试。"
            ) from e
        if "BIFF" in msg or "unsupported" in msg.lower():
            raise DocumentParserError(
                f"无法解析此 .xls 文件（xlrd 不支持 BIFF4/BIFF5 等极早期格式）：{msg}"
            ) from e
        raise DocumentParserError(f"XLS 解析失败：{msg}") from e
    except Exception as e:
        raise DocumentParserError(f"XLS parsing failed: {e}") from e

    blocks: list[TextBlock] = []
    paragraphNo = 1
    for sheet in wb.sheets():
        cellValues: dict[tuple[int, int], object] = {}
        for r in range(sheet.nrows):
            for c in range(sheet.ncols):
                value = sheet.cell_value(r, c)
                if value not in (None, ""):
                    cellValues[(r + 1, c + 1)] = value

        mergedRegions: list[dict] = []
        for merged in getattr(sheet, "merged_cells", []) or []:
            # xlrd merged_cells：[(rlo, rhi, clo, chi), ...]，rhi/chi 为开区间。
            rlo, rhi, clo, chi = merged
            topLeft = (
                sheet.cell_value(rlo, clo)
                if rlo < sheet.nrows and clo < sheet.ncols
                else ""
            )
            mergedRegions.append(
                {
                    "range": _cellRange(rlo + 1, clo + 1, rhi, chi),
                    "topLeftValue": _cleanCell(topLeft),
                }
            )
            # 值只留在左上角；其余格保持 xlrd 读出的空值（不复制填充）。

        grid = _trimmedGrid(cellValues)
        if grid is None:
            continue
        rows, topRow, leftCol = grid
        sheetBlocks, paragraphNo = _sheetBlocks(
            sheet.name,
            rows,
            topRow=topRow,
            leftCol=leftCol,
            mergedRegions=mergedRegions,
            visible=getattr(sheet, "visibility", 0) == 0,
            printArea=None,  # xlrd 2.x 不暴露打印区域
            paragraphStart=paragraphNo,
        )
        blocks.extend(sheetBlocks)
    return blocks


# 命名对齐计划（``_parseXlsBiff8``）；实现即 ``_parseXls``，dispatch 仍用后者。
_parseXlsBiff8 = _parseXls


def _parseXlsxRawFallback(content: bytes) -> list[TextBlock]:
    """直接读 OOXML 包兜底 openpyxl 的 stylesheet 解析 bug。

    已知触发场景（实测）：WPS 导出、某些 BI 工具导出、以及被 Excel
    "修复"过的 xlsx —— styles.xml 合法但 openpyxl 内部样式解析器对
    其内容校验失败，抛 ``could not read stylesheet from None``。

    本路径只取 cell 值（绕过样式系统），保证数据完整提取。公式 cell
    取公式字符串而非计算结果 —— openpyxl 路径拿的是 ``data_only=True``
    缓存值，本路径拿不到。raw XML 不解析 ``mergeCells`` / sheet 可见性，
    故 ``mergedRegions`` 恒空、``visible`` 恒 True（该降级路径是异常兜底，
    不冒充精确元数据）。
    """
    import io
    import zipfile
    from xml.etree import ElementTree as ET

    NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

    zf = zipfile.ZipFile(io.BytesIO(content))

    # 1. 解析 workbook.xml：sheet 顺序 + sheetId → sheet 文件路径
    workbook = ET.fromstring(zf.read("xl/workbook.xml"))
    sheetsOrder: list[tuple[str, str]] = []  # (sheet_name, sheet_path)
    sheetByRid: dict[str, str] = {}
    for sh in workbook.iter(f"{NS}sheet"):
        rid = sh.get(f"{REL_NS}id") or ""
        name = sh.get("name") or ""
        sheetByRid[rid] = name
    wbRels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    for rel in wbRels.iter(
        "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
    ):
        rid = rel.get("Id")
        target = rel.get("Target") or ""
        if rid in sheetByRid:
            # target 是相对 xl/ 的路径
            path = "xl/" + target if not target.startswith("/") else target.lstrip("/")
            sheetsOrder.append((sheetByRid[rid], path))

    # 2. 解析 sharedStrings.xml（cell type="s" 的索引）
    shared: list[str] = []
    if "xl/sharedStrings.xml" in zf.namelist():
        ssRoot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        for si in ssRoot.iter(f"{NS}si"):
            text = "".join((t.text or "") for t in si.iter(f"{NS}t"))
            shared.append(text)

    # 3. 逐 sheet 抽 cell 值（行/列号取 XML 的 ``r`` 引用；缺失才按出现
    #    顺序补号 —— 稀疏导出会省略中间空格，不能按 ``<c>`` 个数顺排）
    blocks: list[TextBlock] = []
    paragraphNo = 1
    for sheetName, sheetPath in sheetsOrder:
        if sheetPath not in zf.namelist():
            continue
        try:
            sheetRoot = ET.fromstring(zf.read(sheetPath))
        except ET.ParseError:
            continue
        cellValues: dict[tuple[int, int], object] = {}
        nextRowNo = 1
        for row in sheetRoot.iter(f"{NS}row"):
            # ``r`` 缺失时按出现顺序补行号（不能跳过 ⇒ 静默丢数据）。
            rowNo = int(row.get("r") or 0)
            if rowNo <= 0:
                rowNo = nextRowNo
            nextRowNo = rowNo + 1
            sequentialCol = 0
            for c in row.findall(f"{NS}c"):
                sequentialCol += 1
                # 列号优先取 cell 引用（稀疏导出会省略中间的 ``<c>``）；
                # 无引用时才退回出现顺序。
                colNo = _columnIndexFromRef(c.get("r") or "") or sequentialCol
                t = c.get("t")
                v = c.find(f"{NS}v")
                inline = c.find(f"{NS}is")
                if v is not None:
                    raw = v.text or ""
                    if t == "s":
                        try:
                            value = shared[int(raw)]
                        except (ValueError, IndexError):
                            value = raw
                    else:
                        value = raw
                elif inline is not None:
                    # inlineStr：文本直接在 ``<is><t>...</t></is>``
                    value = "".join(
                        (tt.text or "") for tt in inline.iter(f"{NS}t")
                    )
                else:
                    continue
                if value != "":
                    cellValues[(rowNo, colNo)] = value

        grid = _trimmedGrid(cellValues)
        if grid is None:
            continue
        rows, topRow, leftCol = grid
        sheetBlocks, paragraphNo = _sheetBlocks(
            sheetName,
            rows,
            topRow=topRow,
            leftCol=leftCol,
            mergedRegions=[],
            visible=True,
            printArea=None,
            paragraphStart=paragraphNo,
        )
        blocks.extend(sheetBlocks)
    return blocks


# ---------------------------------------------------------------------------
# PPTX（批 2b-ii Task 3 升级：页级拆块 + 真实幻灯片页号 + 页内表格）
# ---------------------------------------------------------------------------


def _shapeText(shape: object) -> str | None:
    """shape 的文本框文本（去首尾空白）；无文本框或文本为空返回 None。"""
    if not getattr(shape, "has_text_frame", False):
        return None
    text = (shape.text_frame.text or "").strip()  # type: ignore[attr-defined]
    return text or None


def _slideTableRows(shape: object) -> list[list[str]]:
    """表格 shape → 二维文本网格；全空行剔除（不产无意义行列）。"""
    rows = [
        [(cell.text or "").strip() for cell in row.cells]
        for row in shape.table.rows  # type: ignore[attr-defined]
    ]
    return [row for row in rows if any(row)]


def _isSameShape(shape: object, other: object) -> bool:
    """按 ``shape_id`` 判等 —— python-pptx 每次访问都返回新的代理对象，
    身份比较（``is``）不可靠。"""
    return getattr(shape, "shape_id", None) == getattr(other, "shape_id", None)


def _pptxBlock(
    text: str,
    *,
    pageNumber: int,
    sectionName: str | None,
    sectionPath: list[str] | None,
    paragraphNo: int,
    blockType: str = "text",
    tableData: dict | None = None,
) -> TextBlock:
    """构造一个 PPTX 块（页号/章节字段由调用方按页传入）。"""
    return TextBlock(
        text=text,
        page_number=pageNumber,
        section_name=sectionName,
        paragraph_no=paragraphNo,
        block_type=blockType,
        table_data=tableData,
        section_path=sectionPath,
    )


def _parsePptx(content: bytes) -> list[TextBlock]:
    """解析 PPTX：每张幻灯片拆成 标题块 / 正文块 / 表格块。

    定位语义（批 2b-ii 行为变更，A5 无 PPT 用例 ⇒ 零回归）：
    - ``page_number`` = **幻灯片序号**（1-based，enumerate 顺序）。旧实现
      恒 None；修正后下游按页切分 / 页级指标自动受益。空幻灯片不产块，
      但其序号不被压缩（页号反映真实位置）。
    - ``paragraph_no`` = 文档内**块**序号（全局递增，每块唯一）。旧实现
      等于幻灯片序号；块数不再逐一页 ⇔ 一序号。
    - ``section_name`` = 该页标题（无标题则 None）；正文/表格块继承。
    - ``section_path`` = ``[标题]``（PPT 只做一层；设计稿不要求多级标题栈）。
      无标题时为 None（不臆造章节名）。

    标题识别：优先真实标题占位符（``slide.shapes.title``）；无占位符时
    沿用旧语义 —— 第一个非空文本框当标题（兼容无标题版式的导出件）。

    正文：其余文本框按 shape 顺序合并为一**块**（保留 2026-09-14 决策：
    PPT 的「段」概念弱，按框切会把 30 页培训册碎成数百块）。

    表格：``shape.has_table`` → B2 双表征 ``block_type='table'`` +
    ``table_data={header, rows}``；**行级化不在适配器做**，由 Worker 的
    ``expandTableRows`` 统一展开（与 DOCX/XLSX 同一边界）。

    备注：不取（``slide.notes_slide`` 不读 —— 设计稿「需要时提取」推后续）。
    """
    try:
        import io

        from pptx import Presentation

        prs = Presentation(io.BytesIO(content))
    except Exception as e:
        raise DocumentParserError(f"PPTX parsing failed: {e}") from e

    blocks: list[TextBlock] = []
    paragraphNo = 1
    for slideIndex, slide in enumerate(prs.slides, start=1):
        titleShape = slide.shapes.title
        titleText = _shapeText(titleShape) if titleShape is not None else None

        bodyParts: list[str] = []
        tableShapes: list[object] = []
        for shape in slide.shapes:
            if getattr(shape, "has_table", False):
                tableShapes.append(shape)
                continue
            text = _shapeText(shape)
            if text is None:
                continue
            if titleShape is not None and _isSameShape(shape, titleShape):
                continue  # 标题占位符已在上面处理，不重复进正文
            bodyParts.append(text)

        # 无标题占位符（或占位符为空）时：第一个非空文本框当标题（旧语义）
        if titleText is None and bodyParts:
            titleText = bodyParts.pop(0)

        sectionName = titleText
        sectionPath = [titleText] if titleText else None

        if titleText is not None:
            blocks.append(
                _pptxBlock(
                    titleText,
                    pageNumber=slideIndex,
                    sectionName=sectionName,
                    sectionPath=sectionPath,
                    paragraphNo=paragraphNo,
                )
            )
            paragraphNo += 1
        if bodyParts:
            blocks.append(
                _pptxBlock(
                    "\n".join(bodyParts),
                    pageNumber=slideIndex,
                    sectionName=sectionName,
                    sectionPath=sectionPath,
                    paragraphNo=paragraphNo,
                )
            )
            paragraphNo += 1
        for shape in tableShapes:
            rows = _slideTableRows(shape)
            if not rows:
                continue
            blocks.append(
                _pptxBlock(
                    _renderTableAsMarkdown(rows),
                    pageNumber=slideIndex,
                    sectionName=sectionName,
                    sectionPath=sectionPath,
                    paragraphNo=paragraphNo,
                    blockType="table",
                    tableData={"header": rows[0], "rows": rows[1:]},
                )
            )
            paragraphNo += 1
    return blocks
