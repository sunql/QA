"""文档预览渲染（需求 4「通用查看方式」的服务端实现）。

**一个端点覆盖全部格式**：``GET /api/v1/documents/{id}/preview`` 返回一段
自包含 HTML（内联 CSS），前端只需 iframe 打开。

按 ``preview_kind`` 分派（与 ``document_preview_kinds`` 同源）：

===========  ==========================================================
类别          渲染
===========  ==========================================================
``TEXT``      ``<pre>`` 转义（保行、保留空格）
``MARKDOWN``  markdown 渲染 + HTML 消毒
``HTML``      剥脚本后 iframe sandbox 包裹（**禁止外链图片**）
``PDF``       **不渲染**——返回原件字节让浏览器原生查看器打开（保真 100%）
``OFFICE``    服务端用已有解析库渲染结构（docx 标题/段落/表格、xlsx 每 sheet、
              pptx 每页）
``IMAGE``     ``<img>``（原件字节）
===========  ==========================================================

**为什么 PDF 例外**：PDF 的价值就是版式，转一遍必丢；而浏览器原生 PDF
查看器零成本、零依赖、100% 保真。这是唯一该走「原件直出」的格式。

**为什么 Office 在服务端渲染**：前端要装 mammoth/xlsx/pdf.js（+1MB 打包体积，
PDF.js 还需 worker 跨域配置），而服务端**已有** python-docx / openpyxl /
python-pptx（都是既有依赖），预览是只读展示、不需要前端交互能力。
"""

from __future__ import annotations

import html as htmlLib
from dataclasses import dataclass
from typing import Any

from app.services.document_preview_kinds import (
    KIND_HTML,
    KIND_IMAGE,
    KIND_MARKDOWN,
    KIND_OFFICE,
    KIND_TEXT,
)
from app.services.html_sanitizer import escapeHtml, sanitizeHtml, sanitizeMarkdown

#: 预览页的基础样式（内联，避免额外请求；CSP 允许 inline style）。
_PREVIEW_CSS = """
body{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
 margin:0;padding:24px;line-height:1.7;color:#1f2329;background:#fff}
.doc-title{font-size:18px;font-weight:600;margin:0 0 4px}
.doc-meta{font-size:12px;color:#8f959e;margin:0 0 20px;
 padding-bottom:12px;border-bottom:1px solid #e5e6eb}
pre{white-space:pre-wrap;word-break:break-word;background:#f7f8fa;
 padding:16px;border-radius:6px;margin:0}
table{border-collapse:collapse;margin:12px 0;width:100%;font-size:13px}
th,td{border:1px solid #e5e6eb;padding:6px 10px;text-align:left;
 vertical-align:top}
th{background:#f7f8fa;font-weight:600}
.sheet{margin:20px 0;scroll-margin-top:56px}
.sheet-name{font-weight:600;margin:12px 0 6px;font-size:15px}
/* —— 多 sheet 导航（纯 CSS：预览页 CSP 禁用脚本）—— */
.sheet-nav{position:sticky;top:0;z-index:2;background:#fff;
 border-bottom:1px solid #e5e6eb;padding:8px 0;margin:0 0 12px;
 display:flex;flex-wrap:wrap;gap:6px}
.sheet-nav a{display:inline-block;padding:4px 10px;border:1px solid #e5e6eb;
 border-radius:4px;font-size:13px;color:#1f2329;text-decoration:none;
 background:#fafafa;white-space:nowrap}
.sheet-nav a:hover{background:#f2f3f5;border-color:#c9cdd4}
.sheet-nav .sheet-meta{font-size:12px;color:#8f959e;align-self:center;
 margin-left:4px}
/* 浏览器支持 :has 时升级为「一次只看一个 sheet」；否则退化为长文档（全部可见） */
@supports selector(:has(*)){
 .sheets:has(.sheet:target) .sheet{display:none}
 .sheets:has(.sheet:target) .sheet:target{display:block}
 .sheet:not(:first-of-type){display:none}
 .sheets:has(.sheet:target) .sheet:not(:first-of-type){display:none}
 .sheets:has(.sheet:target) .sheet:target{display:block}
}
.sheet:target .sheet-name{color:#165dff}
.truncated{color:#8f959e;font-size:12px;margin:6px 0}
.unsupported{padding:16px;background:#fff7e6;border:1px solid #ffd591;
 border-radius:6px}
.slide{border:1px solid #e5e6eb;border-radius:6px;padding:14px;margin:12px 0}
.slide-title{font-weight:600;margin-bottom:8px}
.slide-text{margin:4px 0;white-space:pre-wrap}
.img-wrap{text-align:center;padding:16px}
.img-wrap img{max-width:100%;height:auto}
.md h1,.md h2,.md h3{margin:20px 0 10px}
.md pre{overflow:auto}
.md code{background:#f2f3f5;padding:1px 4px;border-radius:3px}
iframe{width:100%;height:70vh;border:1px solid #e5e6eb;border-radius:6px}
"""

#: 预览渲染的规模上限（防止 19MB Excel / 十万行表把响应撑爆）。
#: 超限时截断并**明示**「已截断」——静默截断会让用户以为数据只有这些。
MAX_PREVIEW_ROWS = 2000
MAX_PREVIEW_COLS = 50

#: 包裹用户 HTML 的 iframe sandbox（禁止脚本/同源/表单/顶层导航）。
_HTML_SANDBOX = "allow-popups allow-popups-to-escape-sandbox"


@dataclass(frozen=True)
class PreviewResult:
    """预览渲染结果。"""

    html: str
    #: True = 需要前端改用原件字节（PDF/IMAGE 走这条路）
    useSourceBytes: bool = False


_BLOCK_ANCHOR_PREFIX = "blk-"


def anchorIdForBlock(blockNo: int) -> str:
    """解析块号 → 渲染 HTML 的锚点 id（4 位零填充，如 ``blk-0007``）。

    与 ``document_parse_persistence._buildBlockRows`` 的 ``block_no`` 同源；
    渲染器必须按各适配器的块顺序枚举，否则「有 id 但指向错块」比无 id 更糟。
    """
    return f"{_BLOCK_ANCHOR_PREFIX}{blockNo:04d}"


def _shell(title: str, bodyHtml: str) -> str:
    """把内容包进自包含的 HTML 页。"""
    safeTitle = escapeHtml(title)
    return (
        "<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        f"<title>{safeTitle}</title>"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<style>{_PREVIEW_CSS}</style></head><body>"
        f"<div class=\"doc-title\">{safeTitle}</div>"
        f"<div class=\"doc-meta\">{len(bodyHtml)} 字符</div>"
        f"{bodyHtml}</body></html>"
    )


def renderText(content: bytes) -> PreviewResult:
    """纯文本 → ``<pre>``；每个空行分段带 ``blk-*``（与 ``_parsePlainText`` 同源）。"""
    from app.services.document_parser import _splitParagraphs
    from app.services.text_encoding import decodeText

    # 编码探测：国内 Windows 导出的 txt 常是 GBK/GB18030，
    # 一律按 UTF-8 解码会乱码（2026-11-22 实测）
    text = decodeText(content)
    paragraphs = _splitParagraphs(text)
    if not paragraphs:
        body = "<pre></pre>"
    else:
        body = "<pre>" + "\n\n".join(
            f"<span id=\"{anchorIdForBlock(index)}\">{escapeHtml(paragraph)}</span>"
            for index, paragraph in enumerate(paragraphs, start=1)
        ) + "</pre>"
    return PreviewResult(html=_shell("文档预览", body))


def renderMarkdown(content: bytes) -> PreviewResult:
    """Markdown → 消毒后渲染；每个空行分段带 ``blk-*``。"""
    from app.services.document_parser import _splitParagraphs
    from app.services.text_encoding import decodeText

    text = decodeText(content)
    paragraphs = _splitParagraphs(text)
    parts = "".join(
        f"<div id=\"{anchorIdForBlock(index)}\">{sanitizeMarkdown(paragraph)}</div>"
        for index, paragraph in enumerate(paragraphs, start=1)
    )
    body = f"<div class=\"md\">{parts}</div>"
    return PreviewResult(html=_shell("文档预览", body))


def renderHtml(content: bytes) -> PreviewResult:
    """用户 HTML → 消毒 + iframe sandbox 包裹。

    **外链图片禁止**（跟踪像素 / 视觉 SSRF）⇒ 已在消毒器里剥掉 ``<img>``。
    """
    from app.services.text_encoding import decodeText

    text = decodeText(content)
    safe = sanitizeHtml(text)
    body = (
        f"<iframe sandbox=\"{_HTML_SANDBOX}\" srcdoc=\"{htmlLib.escape(safe, quote=True)}\">"
        "</iframe>"
    )
    return PreviewResult(html=_shell("文档预览", body))


def renderImage(content: bytes, filename: str) -> PreviewResult:
    """图片 → ``<img>``（用 data URI 内联，避免二次请求与鉴权绕过）。"""
    import base64

    from app.services.document_preview_kinds import mimeFor

    mime = mimeFor(None, filename)
    encoded = base64.b64encode(content).decode("ascii")
    body = (
        f"<div class=\"img-wrap\"><img alt=\"{escapeHtml(filename)}\" "
        f"src=\"data:{mime};base64,{encoded}\"></div>"
    )
    return PreviewResult(html=_shell(filename, body))


# ---------------------------------------------------------------------------
# Office：docx / xlsx / pptx（用既有解析库，服务端渲染结构）
# ---------------------------------------------------------------------------


def _renderDocx(content: bytes) -> PreviewResult:
    """docx → 标题 + 段落 + 表格；每块带 ``blk-*`` 锚点。"""
    import io

    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    from app.services.office_adapters import _headingLevel

    document = Document(io.BytesIO(content))
    parts: list[str] = []
    blockNo = 0
    for element in document.element.body:
        if element.tag.endswith("}p"):
            paragraph = Paragraph(element, document)
            text = paragraph.text.strip()
            if not text:
                continue
            blockNo += 1
            anchor = anchorIdForBlock(blockNo)
            level = _headingLevel(paragraph)
            if level is not None:
                parts.append(f"<h{level} id=\"{anchor}\">{escapeHtml(text)}</h{level}>")
            else:
                parts.append(f"<p id=\"{anchor}\">{escapeHtml(text)}</p>")
        elif element.tag.endswith("}tbl"):
            table = Table(element, document)
            rows = [
                [(cell.text or "").strip() for cell in row.cells]
                for row in table.rows
            ]
            if not any(any(cell for cell in row) for row in rows):
                continue
            blockNo += 1
            parts.append(
                f"<div class=\"blk-table\" id=\"{anchorIdForBlock(blockNo)}\">"
                f"{_renderTable(table)}</div>"
            )
    return PreviewResult(html=_shell("文档预览", "".join(parts)))


def _renderTable(table: Any) -> str:
    """表格 → HTML（全部转义）。"""
    rows: list[str] = []
    for row in table.rows:
        cells = "".join(f"<td>{escapeHtml(cell.text)}</td>" for cell in row.cells)
        rows.append(f"<tr>{cells}</tr>")
    if not rows:
        return ""
    return "<table>" + "".join(rows) + "</table>"


def _truncatedNote() -> str:
    return (
        f"<p class=\"truncated\">仅预览前 {MAX_PREVIEW_ROWS} 行；"
        "完整内容请下载原文。</p>"
    )


def _rowIsEmpty(row: Any) -> bool:
    return not any(value is not None and str(value).strip() for value in row)


def _trimEmptyRows(rows: list[Any]) -> list[Any]:
    """去掉首尾全空行（与适配器 ``_trimmedGrid`` 的行裁剪同口径）。"""
    start = 0
    while start < len(rows) and _rowIsEmpty(rows[start]):
        start += 1
    end = len(rows)
    while end > start and _rowIsEmpty(rows[end - 1]):
        end -= 1
    return rows[start:end]


def _gridHtml(rows: list[Any], rowAnchors: list[str | None]) -> str:
    parts: list[str] = []
    for row, anchor in zip(rows, rowAnchors, strict=True):
        anchorAttr = f" id=\"{anchor}\"" if anchor else ""
        cells = "".join(
            f"<td>{escapeHtml('' if value is None else str(value))}</td>"
            for value in row[:MAX_PREVIEW_COLS]
        )
        parts.append(f"<tr{anchorAttr}>{cells}</tr>")
    return "<table>" + "".join(parts) + "</table>" if parts else ""


@dataclass(frozen=True)
class _Sheet:
    """一个待渲染的工作表。"""

    index: int
    name: str
    tableHtml: str
    rows: int
    cols: int
    truncated: bool
    anchorId: str = ""


def _sheetSection(sheet: _Sheet) -> str:
    """单个 sheet → ``<section id="sheet-N">``，内部再给整表块一个 ``blk-*``。"""
    truncated = _truncatedNote() if sheet.truncated else ""
    blockOpen = (
        f"<div class=\"sheet-block\" id=\"{sheet.anchorId}\">"
        if sheet.anchorId
        else "<div class=\"sheet-block\">"
    )
    return (
        f"<section class=\"sheet\" id=\"sheet-{sheet.index}\">"
        f"<div class=\"sheet-name\">{escapeHtml(sheet.name)}</div>"
        f"{truncated}{blockOpen}{sheet.tableHtml}</div></section>"
    )


def _sheetsDocument(sheets: list[_Sheet]) -> str:
    """多个 sheet → **带目录导航**的文档。

    为什么用纯 CSS（``:target`` + ``:has``）而不是 JS：预览页的 CSP 是
    ``default-src 'none'``（**禁脚本**）—— 把用户内容渲染出的页面开脚本，
    等于把 XSS 面重新打开。``:target`` 锚点切换零脚本即可用：
    - 支持 ``:has`` 的浏览器：点目录 = 只看那一个 sheet（tab 效果）
    - 不支持：退化为长文档（全部可见 + 目录可跳转），功能不丢
    """
    if not sheets:
        return "<p>（工作簿无内容）</p>"
    anyTruncated = any(sheet.truncated for sheet in sheets)
    headerNote = (
        f"<span class=\"sheet-meta\">{len(sheets)} 个工作表"
        + ("（内容较长，已截断）" if anyTruncated else "")
        + "</span>"
    )
    navLinks = "".join(
        f"<a href=\"#sheet-{sheet.index}\" title=\"{sheet.rows} 行 × {sheet.cols} 列\">"
        f"{escapeHtml(sheet.name)}</a>"
        for sheet in sheets
    )
    sections = "".join(_sheetSection(sheet) for sheet in sheets)
    return (
        f"<div class=\"sheets\"><div class=\"sheet-nav\">{headerNote}{navLinks}</div>"
        f"{sections}</div>"
    )


def _renderXlsx(content: bytes) -> PreviewResult:
    """xlsx → 每个 sheet 一张表；整表块 + 每个非空数据行各一个 ``blk-*``。"""
    import io

    from openpyxl import load_workbook

    workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    sheets: list[_Sheet] = []
    blockNo = 0
    for index, sheet in enumerate(workbook.worksheets, start=1):
        rawRows: list[Any] = []
        truncated = False
        started = False
        for row in sheet.iter_rows(values_only=True):
            if not started:
                if _rowIsEmpty(row):
                    continue  # 先丢掉前导空行（与适配器 _trimmedGrid 同口径）
                started = True
            if len(rawRows) >= MAX_PREVIEW_ROWS:
                truncated = True
                break
            rawRows.append(row)
        rows = _trimEmptyRows(rawRows) if rawRows else []
        if not rows:
            sheets.append(_Sheet(index=index, name=sheet.title, tableHtml="", rows=0, cols=0, truncated=False))
            continue
        blockNo += 1
        sheetAnchor = anchorIdForBlock(blockNo)
        rowAnchors: list[str | None] = [None] * len(rows)
        if not truncated:
            for rowIndex, row in enumerate(rows[1:], start=1):
                if _rowIsEmpty(row):
                    continue
                blockNo += 1
                rowAnchors[rowIndex] = anchorIdForBlock(blockNo)
        width = max((len(row) for row in rows), default=1)
        sheets.append(
            _Sheet(
                index=index,
                name=sheet.title,
                tableHtml=_gridHtml(rows, rowAnchors),
                rows=len(rows),
                cols=width,
                truncated=truncated,
                anchorId=sheetAnchor,
            )
        )
    return PreviewResult(html=_shell("文档预览", _sheetsDocument(sheets)))


def _renderXls(content: bytes) -> PreviewResult:
    """**老式 .xls（OLE2 二进制）** → 与 xlsx 相同的整表块 + 非空数据行锚点。

    ⚠️ 这个分支是必需的不是可选的：`.xls` 是**二进制**，若不单独渲染而落到
    文本兜底，字节会被当 UTF-8 解码 ⇒ **页面上全是乱码**（2026-11-22 实测：
    用户上传 19MB 的 .xls，预览乱码）。
    """
    import xlrd

    workbook = xlrd.open_workbook(file_contents=content)
    sheets: list[_Sheet] = []
    blockNo = 0
    for index, sheet in enumerate(workbook.sheets(), start=1):
        allRows = [
            [
                _xlsCellText(sheet.cell_value(rowIndex, colIndex))
                for colIndex in range(min(sheet.ncols, MAX_PREVIEW_COLS))
            ]
            for rowIndex in range(sheet.nrows)
        ]
        allRows = _trimEmptyRows(allRows) if allRows else []
        truncated = len(allRows) > MAX_PREVIEW_ROWS
        rows = allRows[:MAX_PREVIEW_ROWS]
        if not rows:
            sheets.append(_Sheet(index=index, name=sheet.name, tableHtml="", rows=0, cols=0, truncated=False))
            continue
        blockNo += 1
        sheetAnchor = anchorIdForBlock(blockNo)
        rowAnchors: list[str | None] = [None] * len(rows)
        if not truncated:
            for rowIndex, row in enumerate(rows[1:], start=1):
                if _rowIsEmpty(row):
                    continue
                blockNo += 1
                rowAnchors[rowIndex] = anchorIdForBlock(blockNo)
        sheets.append(
            _Sheet(
                index=index,
                name=sheet.name,
                tableHtml=_gridHtml(rows, rowAnchors),
                rows=sheet.nrows,
                cols=sheet.ncols,
                truncated=truncated,
                anchorId=sheetAnchor,
            )
        )
    return PreviewResult(html=_shell("文档预览", _sheetsDocument(sheets)))


def _renderXls(content: bytes) -> PreviewResult:
    """**老式 .xls（OLE2 二进制）** → 每个 sheet 一张表（走 xlrd 2.x）。

    ⚠️ 这个分支是必需的不是可选的：`.xls` 是**二进制**，若不单独渲染而落到
    文本兜底，字节会被当 UTF-8 解码 ⇒ **页面上全是乱码**（2026-11-22 实测：
    用户上传 19MB 的 .xls，预览乱码）。
    """
    import xlrd

    workbook = xlrd.open_workbook(file_contents=content)
    sheets: list[_Sheet] = []
    for index, sheet in enumerate(workbook.sheets(), start=1):
        rows: list[str] = []
        visibleRows = min(sheet.nrows, MAX_PREVIEW_ROWS)
        for rowIndex in range(visibleRows):
            cells = "".join(
                f"<td>{escapeHtml(_xlsCellText(sheet.cell_value(rowIndex, colIndex)))}</td>"
                for colIndex in range(min(sheet.ncols, MAX_PREVIEW_COLS))
            )
            rows.append(f"<tr>{cells}</tr>")
        sheets.append(
            _Sheet(
                index=index,
                name=sheet.name,
                tableHtml=("<table>" + "".join(rows) + "</table>") if rows else "",
                rows=sheet.nrows,
                cols=sheet.ncols,
                truncated=sheet.nrows > MAX_PREVIEW_ROWS,
            )
        )
    return PreviewResult(html=_shell("文档预览", _sheetsDocument(sheets)))


def _xlsCellText(value: Any) -> str:
    """xlrd 的 cell 值 → 展示文本（浮点整数去掉 '.0'，None ⇒ 空）。"""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _renderPptx(content: bytes) -> PreviewResult:
    """pptx → 每页标题/正文/表格/备注，块顺序与 ``_parsePptx`` 一致。"""
    import io

    from pptx import Presentation

    presentation = Presentation(io.BytesIO(content))
    parts: list[str] = []
    blockNo = 0
    for index, slide in enumerate(presentation.slides, start=1):
        blocks: list[str] = ["<div class=\"slide\">", f"<div class=\"slide-title\">第 {index} 页</div>"]
        titleShape = slide.shapes.title
        titleText = (titleShape.text_frame.text or "").strip() if titleShape is not None and getattr(titleShape, "has_text_frame", False) else ""
        bodyParts: list[str] = []
        tableShapes: list[Any] = []
        for shape in slide.shapes:
            if getattr(shape, "has_table", False):
                tableShapes.append(shape)
                continue
            if not getattr(shape, "has_text_frame", False):
                continue
            text = (shape.text_frame.text or "").strip()
            if not text:
                continue
            if titleShape is not None and getattr(shape, "shape_id", None) == getattr(titleShape, "shape_id", None):
                continue
            bodyParts.append(text)
        if not titleText and bodyParts:
            titleText = bodyParts.pop(0)
        if titleText:
            blockNo += 1
            blocks.append(f"<div class=\"slide-title\" id=\"{anchorIdForBlock(blockNo)}\">{escapeHtml(titleText)}</div>")
        if bodyParts:
            blockNo += 1
            blocks.append(
                f"<div class=\"slide-text\" id=\"{anchorIdForBlock(blockNo)}\">"
                f"{escapeHtml(chr(10).join(bodyParts))}</div>"
            )
        for shape in tableShapes:
            rows = [
                [(cell.text or "").strip() for cell in row.cells]
                for row in shape.table.rows
            ]
            rows = [row for row in rows if any(row)]
            if not rows:
                continue
            blockNo += 1
            blocks.append(
                f"<div class=\"blk-table\" id=\"{anchorIdForBlock(blockNo)}\">"
                f"{_gridHtml(rows, [None] * len(rows))}</div>"
            )
        if getattr(slide, "has_notes_slide", False):
            notesFrame = slide.notes_slide.notes_text_frame
            notesText = (notesFrame.text or "").strip() if notesFrame else ""
            if notesText:
                blockNo += 1
                blocks.append(
                    f"<div class=\"slide-text\" id=\"{anchorIdForBlock(blockNo)}\">"
                    f"{escapeHtml(f'[备注] {notesText}')}</div>"
                )
        blocks.append("</div>")
        parts.append("".join(blocks))
    return PreviewResult(html=_shell("文档预览", "".join(parts)))


def renderOffice(content: bytes, filename: str) -> PreviewResult:
    """Office → 按扩展名分派渲染（失败 ⇒ 退回纯文本，不 500）。"""
    from app.services.document_preview_kinds import extensionOf

    extension = extensionOf(filename)
    try:
        if extension == "docx":
            return _renderDocx(content)
        if extension in ("xlsx", "xlsm"):
            return _renderXlsx(content)
        if extension == "xls":
            return _renderXls(content)
        if extension == "pptx":
            return _renderPptx(content)
    except Exception:  # noqa: BLE001 —— 渲染失败给可行动提示，不让预览整个挂掉
        return _unsupportedPreview(filename)
    # 未知 Office 扩展名（如旧 .doc/.ppt）：**不能**按文本读二进制（会乱码）
    return _unsupportedPreview(filename)


def _unsupportedPreview(filename: str) -> PreviewResult:
    """无法在线渲染时的可行动提示（**绝不**把二进制当文本吐出来）。"""
    body = (
        "<div class=\"unsupported\">"
        f"<p>当前格式（{escapeHtml(filename)}）暂不支持在线预览。</p>"
        "<p>请使用「原文」按钮下载后，用对应的办公软件打开。</p>"
        "</div>"
    )
    return PreviewResult(html=_shell("文档预览", body))


def renderPreview(
    content: bytes, *, previewKind: str, filename: str
) -> PreviewResult:
    """按类别渲染（**总入口**）。未知类别 ⇒ 纯文本（最保守）。"""
    if previewKind == KIND_MARKDOWN:
        return renderMarkdown(content)
    if previewKind == KIND_HTML:
        return renderHtml(content)
    if previewKind == KIND_IMAGE:
        return renderImage(content, filename)
    if previewKind == KIND_OFFICE:
        return renderOffice(content, filename)
    if previewKind == KIND_TEXT:
        return renderText(content)
    return renderText(content)
