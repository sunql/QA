"""Office 适配器（批 2b-ii）：DOCX / XLSX / XLS / PPTX。

从 ``document_parser`` 拆出（原文件逼近 800 行治理上限；批 2b-ii 三适配器
重写会进一步膨胀）。对外接口经 ``document_parser`` 的模块级 ``__getattr__``
惰性再导出 ⇒ 调用方与测试的 import 路径不变（``from app.services.document_parser
import _parseDocx`` 仍可用）。

本模块依赖 ``document_parser`` 的 ``TextBlock`` / ``DocumentParserError`` /
``_renderTableAsMarkdown``；反向依赖只在 ``document_parser`` 的
``parse_document`` 内部以局部 import 出现，避免模块加载期循环导入。

批 2b-ii Task 1 只重写 DOCX（文档流顺序 + 标题层级 + 表格双表征）；
XLSX / XLS / PPTX 在本批为**原样搬迁**（行为零变化，由 Task 2/3 重写）。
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
    （一套机制贯穿 PDF/DOCX/XLSX）。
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
# XLSX / XLS（批 2b-ii 原样搬迁；Task 2 重写）
# ---------------------------------------------------------------------------

# 单 sheet 渲出的文本上限。Excel 大表按 sheet 拆块，每块仍受上游
# ``_MAX_SOURCE_CHARS``（1MB）兜底 —— 这里把每 sheet 自身先按行数封顶，
# 避免单 sheet 10000 行就把整文件吃光预算。
_MAX_EXCEL_ROWS_PER_SHEET = 2000
_MAX_EXCEL_CELL_CHARS = 200


def _parseXlsx(content: bytes) -> list[TextBlock]:
    """解析 XLSX：每个 sheet = 一个 TextBlock（结构化表格文本）。

    表格渲为 markdown table：首行表头 + 后续行数据，列间 ``|`` 对齐。
    ``page_number`` = None；``section_name`` = sheet 名。

    大表保护：超过 ``_MAX_EXCEL_ROWS_PER_SHEET`` 行的 sheet 只取前 N 行
    并在末尾追加截断标记 —— 让下游切分器能看到「这是张表」而不是被静
    默截断。

    兜底策略（2026-09-14）：openpyxl 对某些第三方导出（WPS / 某些 BI
    工具）的 xlsx 抛 ``could not read stylesheet from None``，但实际数
    据完整。openpyxl 失败时降级到 ``_parseXlsxRawFallback`` 直接读 OOXML
    —— 只取 cell 值，不碰 stylesheet，能解开绝大多数此类文件。
    """
    try:
        import io

        from openpyxl import load_workbook

        # ``data_only=True``：对有公式的 cell 取**缓存的计算结果**而非公式
        # 字符串，否则下游拿到的是 ``=SUM(B1:B5)`` 而不是数字。
        wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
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

    blocks: list[TextBlock] = []
    try:
        for ws in wb.worksheets:
            rows = list(ws.iter_rows(values_only=True))
            rendered = _renderSheetAsMarkdown(
                ws.title, rows, truncated=False
            )
            if rendered is None:
                continue
            blocks.append(
                TextBlock(
                    text=rendered,
                    page_number=None,
                    section_name=ws.title,
                    paragraph_no=len(blocks) + 1,
                )
            )
    finally:
        wb.close()
    return blocks


def _parseXls(content: bytes) -> list[TextBlock]:
    """解析老式 .xls（OLE2 二进制）—— 走 xlrd 2.x。

    xlrd 2.x 已**只读 .xls**：读 .xlsx 会抛 ``XLRDError``。dispatch 已
    把 .xlsx 路由到 ``_parseXlsx``，这里只处理 .xls。

    已知 xlrd 2.x 限制（用户常踩）：
    - BIFF4（Excel 95 早期）格式不支持
    - 含 chart-only / VBA project 的工作簿可能解析失败
    - .xls 后缀但实际是 .xlsx 改名（Excel 偶发）→ 抛 ``XLRDError: Excel
      xlsx file; not supported``
    这三种情况给前端一句具体提示（"用 WPS/Excel 另存为 xlsx"），而不是
    笼统的「文件损坏」。
    """
    try:
        import xlrd

        wb = xlrd.open_workbook(file_contents=content)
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
    for sheet in wb.sheets():
        rows: list[list[str]] = []
        for r in range(sheet.nrows):
            row: list[str] = []
            for c in range(sheet.ncols):
                cell = sheet.cell_value(r, c)
                row.append("" if cell is None else str(cell))
            rows.append(row)
        rendered = _renderSheetAsMarkdown(sheet.name, rows, truncated=False)
        if rendered is None:
            continue
        blocks.append(
            TextBlock(
                text=rendered,
                page_number=None,
                section_name=sheet.name,
                paragraph_no=len(blocks) + 1,
            )
        )
    return blocks


def _parseXlsxRawFallback(content: bytes) -> list[TextBlock]:
    """直接读 OOXML 包兜底 openpyxl 的 stylesheet 解析 bug。

    已知触发场景（实测）：WPS 导出、某些 BI 工具导出、以及被 Excel
    "修复"过的 xlsx —— styles.xml 合法但 openpyxl 内部样式解析器对
    其内容校验失败，抛 ``could not read stylesheet from None``。

    本路径只取 cell 值（绕过样式系统），保证数据完整提取。公式 cell
    取公式字符串而非计算结果 —— openpyxl 路径拿的是 ``data_only=True``
    缓存值，本路径拿不到。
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

    # 3. 逐 sheet 抽 cell 值
    blocks: list[TextBlock] = []
    for sheetName, sheetPath in sheetsOrder:
        if sheetPath not in zf.namelist():
            continue
        rows: list[list[str]] = []
        try:
            sheetRoot = ET.fromstring(zf.read(sheetPath))
        except ET.ParseError:
            continue
        for row in sheetRoot.iter(f"{NS}row"):
            cells: list[str] = []
            for c in row.findall(f"{NS}c"):
                t = c.get("t")
                v = c.find(f"{NS}v")
                inline = c.find(f"{NS}is")
                if v is not None:
                    raw = v.text or ""
                    if t == "s":
                        try:
                            cells.append(shared[int(raw)])
                        except (ValueError, IndexError):
                            cells.append(raw)
                    else:
                        cells.append(raw)
                elif inline is not None:
                    # inlineStr：文本直接在 ``<is><t>...</t></is>``
                    cells.append("".join((tt.text or "") for tt in inline.iter(f"{NS}t")))
                else:
                    cells.append("")
            if any(cells):
                rows.append(cells)
        rendered = _renderSheetAsMarkdown(sheetName, rows, truncated=False)
        if rendered is None:
            continue
        blocks.append(
            TextBlock(
                text=rendered,
                page_number=None,
                section_name=sheetName,
                paragraph_no=len(blocks) + 1,
            )
        )
    return blocks


def _renderSheetAsMarkdown(
    sheetName: str,
    rows: list[list[object]],
    *,
    truncated: bool,
) -> str | None:
    """把二维行数据渲成 markdown table 字符串。

    返回 ``None`` 表示整张表都是空的（跳过该 sheet）；返回 ``""`` 表示
    表存在但全空单元格。
    """
    cleaned: list[list[str]] = []
    for row in rows:
        cells: list[str] = []
        for cell in row:
            if cell is None:
                cells.append("")
            else:
                s = str(cell).strip().replace("\n", " ")
                # 单 cell 长度封顶，防止「超大备注 cell」污染整块
                cells.append(s[:_MAX_EXCEL_CELL_CHARS])
        if any(cells):
            cleaned.append(cells)
    if not cleaned:
        return None

    truncatedNote = ""
    if len(cleaned) > _MAX_EXCEL_ROWS_PER_SHEET:
        # 必须在截断切片**之前**记录原行数 —— 否则提示恒等于上限（2026-11-28 bug）。
        originalRowCount = len(cleaned)
        cleaned = cleaned[:_MAX_EXCEL_ROWS_PER_SHEET]
        truncatedNote = (
            f"\n\n_(已截断到前 {_MAX_EXCEL_ROWS_PER_SHEET} 行，原 sheet 共 "
            f"{originalRowCount} 行；如需全量请拆分文件)_"
        )

    width = max(len(r) for r in cleaned)
    for r in cleaned:
        r.extend([""] * (width - len(r)))

    lines = [f"## {sheetName}", ""]
    lines.append("| " + " | ".join(cleaned[0]) + " |")
    lines.append("|" + "|".join(["---"] * width) + "|")
    for row in cleaned[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines) + truncatedNote


# ---------------------------------------------------------------------------
# PPTX（批 2b-ii 原样搬迁；Task 3 升级）
# ---------------------------------------------------------------------------


def _parsePptx(content: bytes) -> list[TextBlock]:
    """解析 PPTX：每张幻灯片 = 一个 TextBlock。

    定位语义：
    - ``section_name`` = 第一个文本框（通常作标题）
    - ``page_number`` = None（PPT 没有页概念，区别于 PDF）
    - ``paragraph_no`` = 幻灯片序号，文档内递增

    关键决策（2026-09-14）：
    旧实现没 PPT 解析，``Phase 5`` 引入。每张幻灯片的所有文本框按添加
    顺序合并为一个段落（不去重、不分段）—— PPT 的"段"概念弱，强行按
    框切会让一份 30 页的培训手册变 300 块，反切分时只能按空行切，毫无
    价值。合并后由 Markdown 切分器按 ``#`` 重新识别。
    """
    try:
        import io

        from pptx import Presentation

        prs = Presentation(io.BytesIO(content))
    except Exception as e:
        raise DocumentParserError(f"PPTX parsing failed: {e}") from e

    blocks: list[TextBlock] = []
    for slide in prs.slides:
        parts: list[str] = []
        section: str | None = None
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            text = shape.text_frame.text.strip()
            if not text:
                continue
            if section is None:
                section = text  # 第一个文本框当 section 标题
            parts.append(text)
        if not parts:
            continue
        blocks.append(
            TextBlock(
                text="\n".join(parts),
                page_number=None,
                section_name=section,
                paragraph_no=len(blocks) + 1,
            )
        )
    return blocks
