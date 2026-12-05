"""文档解析器：把 PDF/DOCX/MD 解析成带定位信息的文本块。

P0 溯源地基：原实现返回扁平字符串，PDF 的页码与 DOCX 的段落结构在
``"\\n".join(...)`` 处被丢弃，导致下游证据链无出处可填。本实现改为返回
``list[TextBlock]``，把定位符一路带到 Chunk 与 Milvus。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)


class DocumentParserError(Exception):
    """解析失败。"""
    pass


class UnsupportedFileTypeError(DocumentParserError):
    """文件类型不在支持范围内。

    与「文件损坏」分开：前者换格式即可，后者要换文件。调用方要据此给出
    **不同**的提示，合并成一句会让用户拿着一个损坏的 PDF 反复换扩展名。
    """
    pass


@dataclass(frozen=True)
class TextBlock:
    """带定位信息的最小文本单元。

    定位符语义（各格式不同，下游按此解释）：

    - PDF：``page_number`` 为 1-based 页码，``paragraph_no`` 为**页内**段号
    - DOCX：``paragraph_no`` 为文档内段号，``page_number`` 为 None
    - MD/TXT：``section_name`` 由 ``#`` 标题识别，``paragraph_no`` 为文档内段号

    批 2b-i 统一 JSON 扩展（默认值保持批 2a 形状 ⇒ 旧调用点零改动）：

    - ``block_type``：``text`` | ``table`` | ``table_row``（引擎 OCR 表格块）
    - ``table_data``：B2 表格双表征的结构化数据（行列/表头）；非表格为 None
    - ``bbox``：引擎可提供的归一化区域（``[x0, y0, x1, y1]``，左上原点）
    - ``is_boilerplate``：B3 页眉/页脚样板标记（**不删除**，切分排除）
    - ``section_path``：批 2b-ii DOCX 多级标题栈（``[L1, L2, ...]``）；其余
      格式为 None。纯 Python 侧扩展，落库映射到批 2a 已有的
      ``document_block.section_path`` JSONB 列（无迁移）。
    - ``locator``：批 2b-ii XLSX/XLS 单元格定位（``sheet`` / ``cellRange`` /
      ``rowStart`` / ``rowEnd`` / ``visible`` / ``printArea``）；其余格式为
      None。落库时 **并入** ``document_block.locator`` JSONB（与批 2a 的
      ``page/paragraphNo/sectionName`` 及批 2b-i 的 ``pdfRegion`` 共存，
      不自成一层）。

    路由路径把文字层块与 sidecar 块**统一成同一类型**：文字层块用默认
    ``block_type='text'``，引擎块携带 ``table_data``/``bbox``。下游
    （chunk_splitter / parse_run 落盘）仍只读 ``text/page_number/section_name/
    paragraph_no``，扩展字段由 Task 4 消费。
    """

    text: str
    page_number: int | None
    section_name: str | None
    paragraph_no: int | None
    block_type: str = "text"
    table_data: dict | None = None
    bbox: tuple[float, ...] | None = None
    is_boilerplate: bool = False
    section_path: list[str] | None = None
    locator: dict | None = None


# 空行（含仅空白行）分段。PDF 的 extract_text 常在同一段内插换行，
# 按单个 \n 切会把一段切成多块，故只认空行。
_BLANK_LINE_RE = re.compile(r"\n\s*\n")
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


async def parse_document(content: bytes, mime_type: str, filename: str) -> list[TextBlock]:
    """解析文档内容为带定位信息的文本块列表。

    Args:
        content: 文件字节内容
        mime_type: MIME 类型（如 application/pdf）
        filename: 原始文件名（用于扩展名推断）

    Returns:
        文本块列表；空文档返回空列表

    Raises:
        UnsupportedFileTypeError: 格式不支持
        DocumentParserError: 文件损坏或解析失败
    """
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if mime_type == "text/plain" or ext in ("txt", "md", "markdown"):
        # 编码探测：GBK/GB18030 的 txt 若按 UTF-8 解码，**入库切块也是乱码**
        # （比预览乱码更糟：检索会命中一堆乱码片段）
        from app.services.text_encoding import decodeText

        return _parsePlainText(decodeText(content))

    if mime_type == "application/pdf" or ext == "pdf":
        return _parsePdf(content)

    # 只认 docx（OOXML 包），**不含**老式二进制 ``.doc``：python-docx 读不了
    # 后者，会抛 ``Package not found`` —— 那是个误导性的「解析失败」，真相是
    # 「这种格式根本不支持」。
    if mime_type in (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ) or ext == "docx":
        # 局部 import：office_adapters 反向依赖本模块的 TextBlock/渲染函数，
        # 模块加载期导入会形成循环。
        from app.services.office_adapters import _parseDocx

        return _parseDocx(content)

    # PPTX（OOXML 包），**.ppt** 是老式二进制，python-pptx 读不了 —— 显式
    # 抛 UnsupportedFileTypeError 让前端告诉用户「请另存为 .pptx」而不是
    # 误导性的「文件损坏」。
    if (
        mime_type
        == "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        or ext == "pptx"
    ):
        from app.services.pptx_adapter import _parsePptx

        return _parsePptx(content)
    if ext == "ppt":
        raise UnsupportedFileTypeError(
            f"Legacy .ppt (binary) is not supported. Please re-save as .pptx: {filename}"
        )

    # 图片文档（批 4b）：没有文本层；OCR 文本由 image_evidence_service 产块。
    # 这里返回空列表，不等于「解析失败」——图片管线会单独提取图对象。
    if mime_type in ("image/png", "image/jpeg") or ext in ("png", "jpg", "jpeg"):
        return []

    # Excel 双格式分叉：
    # - xlsx（OOXML 包）→ openpyxl
    # - xls  （OLE2 二进制）→ xlrd 2.x（**只读 .xls**，2.x 已不再支持 xlsx）
    if (
        mime_type
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        or ext == "xlsx"
    ):
        from app.services.office_adapters import _parseXlsx

        return _parseXlsx(content)
    if mime_type == "application/vnd.ms-excel" or ext == "xls":
        from app.services.office_adapters import _parseXls

        return _parseXls(content)

    raise UnsupportedFileTypeError(f"Unsupported file type: {mime_type} ({filename})")


def _splitParagraphs(text: str) -> list[str]:
    """按空行切段；无空行时整段作为一段。"""
    return [p.strip() for p in _BLANK_LINE_RE.split(text) if p.strip()]


def _parsePlainText(text: str) -> list[TextBlock]:
    """解析 MD/TXT：``#`` 标题开章节，标题本身保留为块。"""
    blocks: list[TextBlock] = []
    section: str | None = None
    paraNo = 0
    for para in _splitParagraphs(text):
        heading = _MD_HEADING_RE.match(para)
        if heading:
            section = heading.group(2)
        paraNo += 1
        blocks.append(
            TextBlock(
                text=para, page_number=None, section_name=section, paragraph_no=paraNo
            )
        )
    return blocks


def _parsePdf(content: bytes) -> list[TextBlock]:
    """解析 PDF：每页按空行切段，段号在页内重新计数。

    策略：
    1. pypdf — 优先（原生文本 PDF 最快）
    2. pdfplumber — pypdf 文本过少时的 fallback（含表格时结构更准）
    3. pdftoppm + pytesseract OCR — 扫描件/图片型 PDF 的终极 fallback

    判定逻辑修订（2026-09-14）：
    原版用 ``total_chars < 20`` 判定扫描件，对纯中文短文本（一句标题就
    只 6 字符）误判。修正：用「前两步是否成功抽出**非空内容**」判定，
    0 字符 = 真的是扫描件或损坏文件；只要有任何字符就放行，OCR 仅作
    增强。
    """
    blocks: list[TextBlock] = []
    total_chars = 0

    # Step 1: pypdf（最快的文字型 PDF 提取，无表格结构）
    try:
        blocks = _parsePdfWithPypdf(content)
        total_chars = sum(len(b.text) for b in blocks)
    except Exception:
        pass

    # Step 2: pdfplumber（保留表格结构 + 部分 PDF 文字更准）。
    # 仅在 pypdf 抽出 0 字符时启用 —— 否则会重复输出同一段文字。
    # 表格结构带来的精度收益不足以覆盖重复文本带来的脏数据。
    if total_chars == 0:
        try:
            pdfplumber_blocks = _parsePdfWithPdfplumber(content)
            pdfplumber_chars = sum(len(b.text) for b in pdfplumber_blocks)
            if pdfplumber_chars > total_chars:
                blocks = pdfplumber_blocks
                total_chars = pdfplumber_chars
        except Exception:
            pass

    # Step 3: OCR fallback（扫描件/图片型 PDF）
    if total_chars == 0:
        try:
            ocr_blocks = _parsePdfWithOcr(content)
            ocr_chars = sum(len(b.text) for b in ocr_blocks)
            if ocr_chars > total_chars:
                blocks = ocr_blocks
                total_chars = ocr_chars
        except DocumentParserError:
            # OCR 依赖未装 / pdftoppm 不可用 —— 静默跳过，让上层按"扫描件"
            # 以外的路径处理（缺 tesseract 时不是扫描件，是环境配置问题）
            pass
        except Exception:
            # OCR 跑挂（pdftoppm 失败 / 单页超时）也静默降级 —— 文字型 PDF
            # 早已被前两步覆盖，OCR 失败不影响主路径。
            pass

    if total_chars == 0:
        raise DocumentParserError(
            "PDF 解析完成但未提取到任何文本，可能为扫描件或图片型 PDF"
        )
    return blocks


def _parsePdfWithPypdf(content: bytes) -> list[TextBlock]:
    """用 pypdf 解析 PDF。"""
    import io
    import pypdf
    reader = pypdf.PdfReader(io.BytesIO(content))
    blocks: list[TextBlock] = []
    for pageIdx, page in enumerate(reader.pages):
        pageText = page.extract_text() or ""
        paraNo = 0
        for para in _splitParagraphs(pageText):
            paraNo += 1
            blocks.append(
                TextBlock(
                    text=para,
                    page_number=pageIdx + 1,
                    section_name=None,
                    paragraph_no=paraNo,
                )
            )
    return blocks


def _parsePdfWithPdfplumber(content: bytes) -> list[TextBlock]:
    """用 pdfplumber 解析 PDF（pypdf fallback，含表格时结构更准）。

    表格提取策略：先调 ``page.extract_tables()``，把表格渲为 markdown table
    文本（保留列对齐），再与普通段落文本合并。空表/无表 fallback 到
    ``extract_text``，不丢内容。
    """
    import io
    import pdfplumber
    blocks: list[TextBlock] = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for pageIdx, page in enumerate(pdf.pages):
            paraNo = 0
            # 表格 → markdown 形式，列对齐保留为 ``|`` 分隔
            try:
                tables = page.extract_tables() or []
            except Exception:
                tables = []
            for table in tables:
                rendered = _renderTableAsMarkdown(table)
                if not rendered:
                    continue
                paraNo += 1
                blocks.append(
                    TextBlock(
                        text=rendered,
                        page_number=pageIdx + 1,
                        section_name=None,
                        paragraph_no=paraNo,
                    )
                )
            # 文本段落
            pageText = (page.extract_text() or "").strip()
            for para in _splitParagraphs(pageText):
                paraNo += 1
                blocks.append(
                    TextBlock(
                        text=para,
                        page_number=pageIdx + 1,
                        section_name=None,
                        paragraph_no=paraNo,
                    )
                )
    return blocks


def _renderTableAsMarkdown(table: list[list[str | None]]) -> str:
    """把 pdfplumber 的 ``list[list[Optional[str]]]`` 渲成 markdown table。

    pdfplumber 把空单元格留为 ``None``：本实现渲为空字符串，不丢列对齐。
    表格至少要有 1 行 1 列才渲 —— 全空表格跳过。
    """
    if not table:
        return ""
    cleaned: list[list[str]] = []
    for row in table:
        cells = [(c or "").strip().replace("\n", " ") for c in row]
        if any(cells):
            cleaned.append(cells)
    if not cleaned:
        return ""
    # 列数取最大行长（短行右补空），保证 markdown 对齐
    width = max(len(r) for r in cleaned)
    for r in cleaned:
        r.extend([""] * (width - len(r)))
    lines = ["| " + " | ".join(cleaned[0]) + " |"]
    lines.append("|" + "|".join(["---"] * width) + "|")
    for row in cleaned[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _parsePdfWithOcr(content: bytes) -> list[TextBlock]:
    """用 pdftoppm + pytesseract 对 PDF 页面做 OCR（处理扫描件/图片型 PDF）。

    依赖：poppler-utils（pdftoppm）、tesseract-ocr、tesseract-ocr-chi-sim。
    """
    import io
    import os
    import shutil
    import subprocess
    import tempfile

    # Render PDF pages to JPEG images using pdftoppm
    with tempfile.TemporaryDirectory() as tmpdir:
        pdf_path = os.path.join(tmpdir, "doc.pdf")
        img_prefix = os.path.join(tmpdir, "page")
        with open(pdf_path, "wb") as f:
            f.write(content)
        # -r 150: 150 DPI; -jpeg: output JPEG; -f 1 -l N: first to last page
        result = subprocess.run(
            ["pdftoppm", "-r", "150", "-jpeg", "-f", "1", pdf_path, img_prefix],
            capture_output=True, text=True, timeout=300,
        )
        if result.returncode != 0:
            raise DocumentParserError(f"pdftoppm failed: {result.stderr}")

        # Collect rendered pages
        pages_dir = os.path.join(tmpdir, "pages")
        os.makedirs(pages_dir, exist_ok=True)
        for fname in sorted(os.listdir(tmpdir)):
            if fname.startswith("page-") and fname.endswith(".jpg"):
                shutil.move(os.path.join(tmpdir, fname), pages_dir)

        page_files = sorted(os.listdir(pages_dir))
        if not page_files:
            raise DocumentParserError("pdftoppm produced no page images")

        # OCR each page with pytesseract
        import pytesseract
        blocks: list[TextBlock] = []
        for pageIdx, fname in enumerate(page_files):
            img_path = os.path.join(pages_dir, fname)
            text = pytesseract.image_to_string(img_path, lang="chi_sim+eng", timeout=60)
            pageText = text.strip()
            if not pageText:
                continue
            paraNo = 0
            for para in _splitParagraphs(pageText):
                paraNo += 1
                blocks.append(
                    TextBlock(
                        text=para,
                        page_number=pageIdx + 1,
                        section_name=None,
                        paragraph_no=paraNo,
                    )
                )
        return blocks


# ---------------------------------------------------------------------------
# 批 2b-i 逐页路由：实现拆到独立模块（本文件保持 < 800 行治理上限）。
# 批 2b-ii Office 适配器：DOCX/XLSX/XLS/PPTX 拆到 ``office_adapters``。
# 对外接口保留在 ``document_parser`` 上：调用方/测试的 import 路径不变。
# 惰性导入避免 document_parser ↔ 子模块的循环导入。
# ---------------------------------------------------------------------------

_ROUTING_EXPORTS = frozenset(
    {"RoutedParseResult", "extractTextLayerPerPage", "parsePdfRouted"}
)

_OFFICE_ADAPTER_EXPORTS = frozenset({"_parseDocx", "_parseXlsx", "_parseXls"})

_PPTX_ADAPTER_EXPORTS = frozenset({"_parsePptx"})


def __getattr__(name: str) -> object:
    if name in _ROUTING_EXPORTS:
        from app.services import document_parser_routing

        return getattr(document_parser_routing, name)
    if name in _OFFICE_ADAPTER_EXPORTS:
        from app.services import office_adapters

        return getattr(office_adapters, name)
    if name in _PPTX_ADAPTER_EXPORTS:
        from app.services import pptx_adapter

        return getattr(pptx_adapter, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
