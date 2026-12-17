"""PDF 逐页路由（批 2b-i Task 3）：文字层直抽 + sidecar OCR + tesseract 降级。

从 ``document_parser`` 拆出（原文件已超 800 行治理上限）。对外接口经
``document_parser`` 的模块级 ``__getattr__`` 惰性再导出 ⇒ 调用方与测试的
import 路径不变（``from app.services.document_parser import parsePdfRouted``）。

**回归底线**：``PARSE_ENGINE_URL`` 为空（默认）⇒ 直接委托现状
``parse_document``，块级输出逐字节一致。非 PDF 在 URL 打开时同样走现状。

``PARSE_ENGINE_URL`` 非空且为 PDF ⇒：

1. ``extractTextLayerPerPage`` 按页探测文字层；
2. 只把**无文字层页**交 ``parse_engine_client.parsePages``（客户端裁剪 +
   页号重映射回原页号）；
3. 合并文字层块与引擎块（统一 ``TextBlock``，按原页号升序）；
4. 任一请求级不可达 ⇒ ``parse_document`` 的整档 pytesseract 兜底。

``run.engine`` 三态由 ``engineUsed`` 承载：路由成功 = ``parseEngineName``；
降级 = ``tesseract_fallback``；现状路径 = ``None``。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.services import document_parser
from app.services.document_parse_source_methods import (
    SOURCE_METHOD_ENGINE_OCR,
    SOURCE_METHOD_FAILED,
    SOURCE_METHOD_TESSERACT_FALLBACK,
    SOURCE_METHOD_TEXT_LAYER,
)
from app.services.document_parser import (
    DocumentParserError,
    TextBlock,
    _renderTableAsMarkdown,
    _splitParagraphs,
)

logger = logging.getLogger(__name__)

# --- sourceMethod 四态 ------------------------------------------------------
# 四态字面量集中在 ``document_parse_source_methods``（生产侧与产物侧共用一份），
# 上面的 import 已把四个名字重新绑定到本模块 ⇒ 既有
# ``from ...document_parser_routing import SOURCE_METHOD_*`` 的调用路径不变。

#: 逐页文字层门限：与现状整档判定一致 —— **0 字符**才视为无文字层
#: （现行 ``total_chars == 0`` 才触发 OCR）。非空即有文字层，零引擎调用。
_MIN_TEXT_LAYER_CHARS = 1


@dataclass(frozen=True)
class RoutedParseResult:
    """逐页路由产物（``parsePdfRouted`` 返回）。

    - ``blocks``：合并后的统一块（文字层 + 引擎块），按原页号升序
    - ``perPage``：逐页来源证据，``page`` 一律是**原 PDF 页号**
    - ``engineUsed``：写入 ``document_parse_run.engine`` 的三态之一
      （``parseEngineName`` / ``tesseract_fallback`` / ``None``）
    - ``fallbackUsed``：True = sidecar 不可达、已降级 pytesseract
    - ``images``：sidecar 提取的图片（``page`` 已重映射回原 PDF 页号）；
      非路由路径为空列表（旧 sidecar 无该字段同样为空）
    - ``totalPageCount``：物理总页数（批 5b；None = 现状路径/非 PDF 无从得知）
    - ``pageLimitTruncated``：页数上限截断（批 5b；coverage 不得用块内最大页码冒充）
    """

    blocks: list[TextBlock]
    perPage: list[dict]
    engineUsed: str | None
    fallbackUsed: bool
    warnings: tuple[str, ...] = ()
    images: list[dict] = field(default_factory=list)
    totalPageCount: int | None = None
    pageLimitTruncated: bool = False


def _isPdf(mime_type: str, filename: str) -> bool:
    """判定是否 PDF（与 ``parse_document`` 的 dispatch 逐字一致）。"""

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return mime_type == "application/pdf" or ext == "pdf"


def _blocksFromPageText(pageText: str, pageNo: int) -> list[TextBlock]:
    """单页文本 → 页内段号递增的 TextBlock（与 pypdf 现状逐页语义一致）。"""

    return [
        TextBlock(
            text=para,
            page_number=pageNo,
            section_name=None,
            paragraph_no=paragraphNo,
        )
        for paragraphNo, para in enumerate(_splitParagraphs(pageText), start=1)
    ]


def extractTextLayerPerPage(content: bytes) -> dict[int, list[TextBlock]]:
    """逐页探测文字层：返回 ``{原页号: [TextBlock, ...]}``，无文字页为空列表。

    探测顺序与现行 ``_parsePdf`` 的前两步一致：先 pypdf（最快），仅对
    **pypdf 抽不到任何字符**的页用 pdfplumber 复核（表格/特殊字体 PDF 更准）。
    **不打开 pdfplumber** 除非确有零字符页 —— 全文字档维持单次 pypdf 成本。

    Raises:
        Exception: PDF 不可读（由调用方决定降级/上抛）。
    """

    import io

    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(content))
    pages: dict[int, list[TextBlock]] = {}
    noTextPages: list[int] = []
    for pageIdx, page in enumerate(reader.pages):
        pageNo = pageIdx + 1
        try:
            pageText = page.extract_text() or ""
        except Exception:  # noqa: BLE001 —— 单页抽字失败按无文字层处理
            pageText = ""
        pageBlocks = _blocksFromPageText(pageText, pageNo)
        pages[pageNo] = pageBlocks
        if sum(len(b.text) for b in pageBlocks) < _MIN_TEXT_LAYER_CHARS:
            noTextPages.append(pageNo)

    if noTextPages:
        _fillPagesWithPdfplumber(content, pages, noTextPages)
    return pages


def _fillPagesWithPdfplumber(
    content: bytes, pages: dict[int, list[TextBlock]], noTextPages: list[int]
) -> None:
    """对 pypdf 零字符页做 pdfplumber 复核（原地替换 dict 值，函数内局部状态）。"""

    import io

    import pdfplumber

    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for pageIdx, page in enumerate(pdf.pages):
                pageNo = pageIdx + 1
                if pageNo not in noTextPages:
                    continue
                blocks = _blocksFromPdfplumberPage(page, pageNo)
                if sum(len(b.text) for b in blocks) >= _MIN_TEXT_LAYER_CHARS:
                    pages[pageNo] = blocks
    except Exception:  # noqa: BLE001 —— 复核失败不掩盖 pypdf 的结果
        logger.info("pdfplumber 逐页复核失败，保留 pypdf 文字层结果", exc_info=True)


def _blocksFromPdfplumberPage(page: object, pageNo: int) -> list[TextBlock]:
    """pdfplumber 单页抽取（表格→markdown + 正文段落），语义照 ``_parsePdfWithPdfplumber``。"""

    texts: list[str] = []
    try:
        tables = page.extract_tables() or []  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        tables = []
    for table in tables:
        rendered = _renderTableAsMarkdown(table)
        if rendered:
            texts.append(rendered)
    try:
        pageText = (page.extract_text() or "").strip()  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pageText = ""
    texts.extend(_splitParagraphs(pageText))
    return [
        TextBlock(
            text=text,
            page_number=pageNo,
            section_name=None,
            paragraph_no=paragraphNo,
        )
        for paragraphNo, text in enumerate(texts, start=1)
    ]


def _engineBlockToTextBlock(flat: dict, pageNo: int, paragraphNo: int) -> TextBlock | None:
    """sidecar 扁平块 → 统一 TextBlock（保留 type/tableData/bbox 供 Task 4）。"""

    text = str(flat.get("text") or "").strip()
    if not text:
        return None
    bbox = flat.get("bbox")
    return TextBlock(
        text=text,
        page_number=pageNo,
        section_name=flat.get("sectionName"),
        paragraph_no=paragraphNo,
        block_type=str(flat.get("type") or "text"),
        table_data=flat.get("tableData"),
        bbox=tuple(bbox) if bbox else None,
    )


async def parsePdfRouted(
    content: bytes,
    mime_type: str,
    filename: str,
    *,
    settings: object | None = None,
) -> RoutedParseResult:
    """PDF 逐页路由：文字层直抽、无文字页调 sidecar、不可达降级 pytesseract。"""

    from app.config import getSettings

    effectiveSettings = settings or getSettings()
    engineUrl = (effectiveSettings.parseEngineUrl or "").strip()  # type: ignore[attr-defined]

    if not _isPdf(mime_type, filename) or not engineUrl:
        blocks = await document_parser.parse_document(content, mime_type, filename)
        return RoutedParseResult(
            blocks=blocks, perPage=[], engineUsed=None, fallbackUsed=False
        )

    try:
        pageBlocks = extractTextLayerPerPage(content)
    except Exception:  # noqa: BLE001 —— 探测失败交回现状路径（其错误语义更准）
        logger.warning("逐页文字层探测失败，回退现状解析路径：%s", filename, exc_info=True)
        blocks = await document_parser.parse_document(content, mime_type, filename)
        return RoutedParseResult(
            blocks=blocks, perPage=[], engineUsed=None, fallbackUsed=False
        )

    totalPages = len(pageBlocks)
    maxPages = int(effectiveSettings.parseMaxPages)  # type: ignore[attr-defined]
    pageLimitTruncated = totalPages > maxPages
    warnings: list[str] = []
    if pageLimitTruncated:
        warnings.append(
            f"page limit {maxPages} exceeded: {totalPages} pages truncated to {maxPages}"
        )
        consideredPages = range(1, maxPages + 1)
    else:
        consideredPages = range(1, totalPages + 1)

    ocrPages = [pageNo for pageNo in consideredPages if not pageBlocks.get(pageNo)]
    engineUsed = str(effectiveSettings.parseEngineName)  # type: ignore[attr-defined]

    if not ocrPages:
        # 整份都有文字层：仍可能有**混排页**（原生文字 + 内嵌扫描批注）。
        # 区域路由只做「补缺失区域」，不改变已有文字块。
        merged = _mergeRoutedResult(
            pageBlocks=pageBlocks,
            consideredPages=consideredPages,
            engineBlocksByPage={},
            enginePerPage={},
            engineUsed=engineUsed,
            warnings=tuple(warnings),
            totalPageCount=totalPages,
            pageLimitTruncated=pageLimitTruncated,
        )
        return await _finalizeRouting(
            merged,
            content=content,
            consideredPages=consideredPages,
            effectiveSettings=effectiveSettings,
            engineUrl=engineUrl,
            engineUsed=engineUsed,
            nativeTextPages=[
                pageNo for pageNo in consideredPages if pageBlocks.get(pageNo)
            ],
        )

    from app.services import parse_engine_client

    try:
        engineResult = await parse_engine_client.parsePages(
            content,
            ocrPages,
            str(effectiveSettings.parseEngineName),  # type: ignore[attr-defined]
            int(effectiveSettings.parseDpi),  # type: ignore[attr-defined]
            url=engineUrl,
            pageTimeoutS=float(effectiveSettings.parsePageTimeoutS),  # type: ignore[attr-defined]
            docTimeoutS=float(effectiveSettings.parseDocTimeoutS),  # type: ignore[attr-defined]
        )
    except parse_engine_client.EngineUnavailableError as exc:
        logger.warning(
            "parse-engine 不可达，整档降级 pytesseract：%s（%s）", filename, exc
        )
        return await _fallbackToTesseract(
            content,
            mime_type,
            filename,
            pageBlocks=pageBlocks,
            consideredPages=consideredPages,
            warnings=warnings,
            totalPageCount=totalPages,
            pageLimitTruncated=pageLimitTruncated,
        )

    engineBlocksByPage: dict[int, list[TextBlock]] = {}
    for flat in engineResult.blocks:
        pageNo = flat.get("page")
        if pageNo not in ocrPages:
            warnings.append(f"sidecar 返回未知页 {pageNo!r} 的块，已忽略")
            continue
        paragraphNo = len(engineBlocksByPage.get(pageNo, [])) + 1
        textBlock = _engineBlockToTextBlock(flat, int(pageNo), paragraphNo)
        if textBlock is not None:
            engineBlocksByPage.setdefault(int(pageNo), []).append(textBlock)

    enginePerPage = {entry.get("page"): entry for entry in engineResult.perPage}
    allWarnings = tuple([*warnings, *engineResult.warnings])
    merged = _mergeRoutedResult(
        pageBlocks=pageBlocks,
        consideredPages=consideredPages,
        engineBlocksByPage=engineBlocksByPage,
        enginePerPage=enginePerPage,
        engineUsed=engineUsed,
        warnings=allWarnings,
        engineImages=engineResult.images,
        totalPageCount=totalPages,
        pageLimitTruncated=pageLimitTruncated,
    )
    # 混合文档（部分页有文字层、部分页纯扫描）**同样**可能有混排页 ⇒
    # 区域路由对「有文字层的页」一律生效，与整页 OCR 路径互不冲突
    # （整页 OCR 只处理无文字层的页，区域 OCR 只处理有文字层的页的缺字区域）。
    return await _finalizeRouting(
        merged,
        content=content,
        consideredPages=consideredPages,
        effectiveSettings=effectiveSettings,
        engineUrl=engineUrl,
        engineUsed=engineUsed,
        nativeTextPages=[
            pageNo for pageNo in consideredPages if pageBlocks.get(pageNo)
        ],
    )


async def _finalizeRouting(
    result: RoutedParseResult,
    *,
    content: bytes,
    consideredPages: range,
    effectiveSettings: object,
    engineUrl: str,
    engineUsed: str,
    nativeTextPages: list[int] | None = None,
) -> RoutedParseResult:
    """路由收尾：**表格恢复** ⇒ 区域 OCR（+ 单页重试）⇒ 页状态标注。

    **顺序有讲究**：表格恢复必须**先于**区域 OCR —— 表格恢复会「替换」某页
    的文字层块（表格区域不再以普通文字出现），若在区域 OCR 之后做，替换区间
    会把该页的**区域块一起吞掉**（区域块被追加在块流末尾，不与该页文字块连续）。

    三段都**只增强不破坏**：任一段失败 ⇒ 保留既有块并记 warning。
    """

    withTables = await _appendRecoveredTables(
        result,
        content=content,
        consideredPages=consideredPages,
        effectiveSettings=effectiveSettings,
        nativeTextPages=nativeTextPages,
    )
    withRegions, blankPages, failedRegionPages = await _appendRegionBlocks(
        withTables,
        content=content,
        consideredPages=consideredPages,
        effectiveSettings=effectiveSettings,
        engineUrl=engineUrl,
        engineUsed=engineUsed,
        nativeTextPages=nativeTextPages,
    )
    return _annotatePageStatus(
        withRegions,
        consideredPages=consideredPages,
        blankPages=blankPages,
        failedRegionPages=failedRegionPages,
    )


def _annotatePageStatus(
    result: RoutedParseResult,
    *,
    consideredPages: range,
    blankPages: set[int],
    failedRegionPages: set[int],
) -> RoutedParseResult:
    """给逐页证据补 ``status``（四态：complete/partial/blank/failed）。

    **缺证据的页一律记 ``failed``** ⇒ 禁止静默丢页（任务书 C06）。
    """

    from app.services import pdf_page_status

    statuses = pdf_page_status.classifyPages(
        perPage=result.perPage,
        blankPages=blankPages,
        failedRegionPages=failedRegionPages,
        expectedPageCount=len(consideredPages),
    )
    statusByPage = {entry.pageNo: entry.status for entry in statuses}
    perPage = [
        {**entry, "status": statusByPage.get(int(entry.get("page") or 0), "failed")}
        for entry in result.perPage
    ]
    knownPages = {int(entry.get("page") or 0) for entry in perPage}
    for pageNo in range(1, len(consideredPages) + 1):
        if pageNo in knownPages:
            continue
        perPage.append(
            {
                "page": pageNo,
                "sourceMethod": "failed",
                "chars": 0,
                "ms": 0,
                "status": "failed",
            }
        )
    perPage.sort(key=lambda entry: int(entry.get("page") or 0))
    return RoutedParseResult(
        blocks=result.blocks,
        perPage=perPage,
        engineUsed=result.engineUsed,
        fallbackUsed=result.fallbackUsed,
        warnings=result.warnings,
        images=result.images,
        totalPageCount=result.totalPageCount,
        pageLimitTruncated=result.pageLimitTruncated,
    )


async def _appendRecoveredTables(
    result: RoutedParseResult,
    *,
    content: bytes,
    consideredPages: range,
    effectiveSettings: object,
    nativeTextPages: list[int] | None = None,
) -> RoutedParseResult:
    """PDF 表格恢复（P0-03.T05 · V1.3 C01.02）：恢复行列边界 + 跨页续表。

    **行为变化（受 ``PARSE_TABLE_RECOVERY_ENABLED`` 控制，默认开）**
    - 有表的页：原本被逐页抽成**普通文字**（表头重复、行列丢失）⇒ 现在
      **表格区域不再进普通文字**，改为产出 ``block_type='table'`` 块
      （结构化 ``table_data``：表头 / 行 / 跨格 / 来源页 / 每页框）。
    - 跨页表：按**列数相同 + 表头相同**合并为**一张逻辑表**；续表页的重复
      表头**不入数据行**；相邻的**异表**（列数/表头不同）**不合并**。
    - 表格框之外的文字**照旧**保留（表格内容不会被算两遍）。

    任何一步失败 ⇒ 只记 warning，**保留既有块**（表格恢复是增强）。
    """

    from app.services import pdf_table_recovery

    if not bool(getattr(effectiveSettings, "parseTableRecoveryEnabled", True)):
        return result

    try:
        pageContents = pdf_table_recovery.extractPageContent(
            content, pageNumbers=list(consideredPages)
        )
    except Exception as exc:  # noqa: BLE001 —— 表格恢复失败只降级增强
        logger.warning("PDF 表格恢复失败，保留既有块：%s", exc, exc_info=True)
        return result

    tablesByPage: dict[int, list[object]] = {}
    for pageNo, pageContent in pageContents.items():
        if not pageContent.tables:
            continue
        if nativeTextPages is not None and pageNo not in set(nativeTextPages):
            # 无文字层的页（整页 OCR 路径）不替换块 —— 避免丢掉引擎块。
            logger.info("跳过无文字层页的表格恢复：page=%s", pageNo)
            continue
        if not pdf_table_recovery.pageTablesHaveHeader(list(pageContent.tables)):
            # V1.4 C01.02（真实副本教训）：无表头网格无法与卡片/装饰版面
            # 误检区分 ⇒ 整页保守回退文字层（内容不丢，阅读顺序不被打乱）。
            logger.info("页 %s 存在无表头网格，保持文字层块（不产表）", pageNo)
            continue
        tablesByPage[pageNo] = list(pageContent.tables)
    if not tablesByPage:
        return result

    # **跨页合并**：所有页的表放在一起判续表（相邻页 + 列数相同 + 表头相同）。
    allPageTables = [
        table
        for pageNo in sorted(tablesByPage)
        for table in tablesByPage[pageNo]
    ]
    recovered = pdf_table_recovery.mergeCrossPageTables(allPageTables)
    if not recovered:
        return result

    blocks = list(result.blocks)
    for pageNo in sorted(tablesByPage):
        newBlocks = _blocksForRecoveredPage(
            pageNo=pageNo,
            pageContent=pageContents[pageNo],
            recovered=recovered,
        )
        blocks = _replacePageBlocks(blocks, pageNo, newBlocks)

    return RoutedParseResult(
        blocks=blocks,
        perPage=result.perPage,
        engineUsed=result.engineUsed,
        fallbackUsed=result.fallbackUsed,
        warnings=result.warnings,
        images=result.images,
        totalPageCount=result.totalPageCount,
        pageLimitTruncated=result.pageLimitTruncated,
    )


def _blocksForRecoveredPage(
    *,
    pageNo: int,
    pageContent: object,
    recovered: list[object],
) -> list[TextBlock]:
    """一页的新块：表外文字 + **每个来源页各一个** ``table`` 块。

    跨页表在**每个来源页**各出一个块 ⇒ 每一行都留在它**物理所在**的页上
    （证据链可回查），同时 ``table_data.sourcePages`` / ``frames`` 记录
    「它们是同一张表」。续表页的**重复表头不是数据行**（在 ``header`` 字段里，
    不进 ``rows``）。
    """

    blocks: list[TextBlock] = []
    paragraphNo = 0
    text = getattr(pageContent, "textOutsideTables", "") or ""
    for para in _splitParagraphs(text):
        paragraphNo += 1
        blocks.append(
            TextBlock(
                text=para,
                page_number=pageNo,
                section_name=None,
                paragraph_no=paragraphNo,
            )
        )
    for table in recovered:
        pageSlice = _tablePageSlice(table, pageNo)
        if pageSlice is None:
            continue
        rows, spans = pageSlice
        paragraphNo += 1
        tableData = {
            **table.asDict(),
            "rows": [list(row) for row in rows],
            "spans": [dict(span) for span in spans],
            "rowPages": [pageNo for _ in rows],
            "isContinuation": pageNo != table.sourcePages[0],
        }
        blocks.append(
            TextBlock(
                text=pdfTableMarkdown(table.header, rows),
                page_number=pageNo,
                section_name=None,
                paragraph_no=paragraphNo,
                block_type="table",
                table_data=tableData,
            )
        )
    return blocks


def _tablePageSlice(table: object, pageNo: int) -> tuple[list, list] | None:
    """取一张合并表在某页上的（行, 跨格）；该页无内容 ⇒ ``None``。

    跨格的 ``row`` 下标换成**该页切片内**的下标。
    """

    localRows: list = []
    localIndexes: list[int] = []
    for index, (row, rowPage) in enumerate(
        zip(table.rows, table.rowPages, strict=False)
    ):
        if rowPage == pageNo:
            localRows.append(row)
            localIndexes.append(index)
    if not localRows:
        return None
    indexByMergedRow = {merged: local for local, merged in enumerate(localIndexes)}
    spans = []
    for span in table.spans:
        rowIndex = int(span.get("row", 0))
        if rowIndex < 0:
            continue
        localIndex = indexByMergedRow.get(rowIndex)
        if localIndex is None:
            continue
        spans.append(
            {
                "row": localIndex,
                "col": int(span.get("col", 0)),
                "rowSpan": int(span.get("rowSpan", 1)),
                "colSpan": int(span.get("colSpan", 1)),
            }
        )
    return localRows, spans


def pdfTableMarkdown(header: tuple[str, ...], rows: list) -> str:
    """渲染（表头 + 行）⇒ markdown（薄封装，便于测试打桩）。"""

    from app.services.pdf_table_recovery import renderRowsMarkdown

    return renderRowsMarkdown(header, rows)


def _replacePageBlocks(
    blocks: list[TextBlock], pageNo: int, newBlocks: list[TextBlock]
) -> list[TextBlock]:
    """把某页的块整体换成 ``newBlocks``（该页没有块时追加到末尾）。"""

    indices = [
        index
        for index, block in enumerate(blocks)
        if block.page_number == pageNo
    ]
    if not indices:
        return [*blocks, *newBlocks]
    start = indices[0]
    end = indices[-1]
    return [*blocks[:start], *newBlocks, *blocks[end + 1 :]]


async def _appendRegionBlocks(
    result: RoutedParseResult,
    *,
    content: bytes,
    consideredPages: range,
    effectiveSettings: object,
    engineUrl: str,
    engineUsed: str,
    nativeTextPages: list[int] | None = None,
) -> tuple[RoutedParseResult, set[int], set[int]]:
    """补「缺文字区域」的 OCR 结果并并入块流（P0-03.T03/T04/T06）。

    **只在有原生文字的页上补**（无文字的页已由整页 OCR 覆盖 ⇒ 区域 OCR 会
    与整页 OCR 重复）。区域结果按 T04 联合判据去重后追加。

    **单页重试（T06）**：只对**失败区域**（按「页号 + 区域框」）再送一次引擎；
    已成功的区域**不重跑** ⇒ 成功块**不重复**。

    降级：任一步失败 ⇒ 只记 warning，**保留既有块**（区域 OCR 是增强，不是
    文档主体）。

    Returns:
        ``(结果, 空白页集合, 有失败区域的页集合)``（供页状态判定使用）。
    """

    from app.services import document_region_service

    if nativeTextPages is None:
        # 兜底：按「该页产出了文字块」判定有原生文字的页。
        pagesWithText = {
            block.page_number for block in result.blocks if block.page_number
        }
        nativeTextPages = [pageNo for pageNo in consideredPages if pageNo in pagesWithText]
    if not nativeTextPages:
        return result, set(), set()

    targets, reports, detectWarnings = document_region_service.detectRegionTargets(
        content, pageNumbers=list(consideredPages)
    )
    blankPages = {
        pageNo
        for pageNo, report in reports.items()
        if report.isBlank
    }
    # 只有**有原生文字**的页才补区域（无文字的页已由整页 OCR 覆盖）。
    targets = [target for target in targets if target.pageNo in set(nativeTextPages)]
    if not targets:
        if detectWarnings:
            logger.warning("区域路由跳过：%s", detectWarnings)
        return result, blankPages, set()

    regionResult = await document_region_service.ocrRegions(
        content,
        targets,
        engineUrl=engineUrl,
        engineName=engineUsed,
        dpi=int(effectiveSettings.parseDpi),  # type: ignore[attr-defined]
        pageTimeoutS=float(effectiveSettings.parsePageTimeoutS),  # type: ignore[attr-defined]
        docTimeoutS=float(effectiveSettings.parseDocTimeoutS),  # type: ignore[attr-defined]
    )
    if regionResult.warnings:
        for warning in regionResult.warnings:
            logger.warning("区域 OCR：%s", warning)

    # --- T06：单页失败按「页 + 区域」重试（成功的区域不重跑） ---
    retryResult = await document_region_service.retryFailedRegions(
        content,
        targets,
        regionResult,
        engineUrl=engineUrl,
        engineName=engineUsed,
        dpi=int(effectiveSettings.parseDpi),  # type: ignore[attr-defined]
        pageTimeoutS=float(effectiveSettings.parsePageTimeoutS),  # type: ignore[attr-defined]
        docTimeoutS=float(effectiveSettings.parseDocTimeoutS),  # type: ignore[attr-defined]
    )
    failedRegionPages = {
        outcome.pageNo
        for outcome in regionResult.outcomes
        if outcome.error
    } - {
        outcome.pageNo
        for outcome in retryResult.outcomes
        if not outcome.error
    }
    if retryResult.warnings:
        for warning in retryResult.warnings:
            logger.warning("区域 OCR 重试：%s", warning)

    allRegionBlocks = [*regionResult.blocks, *retryResult.blocks]
    kept = document_region_service.mergeRegionBlocks(
        allRegionBlocks,
        reports=reports,
        targets=targets,
    )
    if not kept:
        return result, blankPages, failedRegionPages

    return (
        RoutedParseResult(
            blocks=[*result.blocks, *kept],
            perPage=result.perPage,
            engineUsed=result.engineUsed,
            fallbackUsed=result.fallbackUsed,
            warnings=tuple([*result.warnings, *regionResult.warnings]),
            images=result.images,
            totalPageCount=result.totalPageCount,
            pageLimitTruncated=result.pageLimitTruncated,
        ),
        blankPages,
        failedRegionPages,
    )


def _mergeRoutedResult(
    *,
    pageBlocks: dict[int, list[TextBlock]],
    consideredPages: range,
    engineBlocksByPage: dict[int, list[TextBlock]],
    enginePerPage: dict[object, dict],
    engineUsed: str,
    warnings: tuple[str, ...],
    engineImages: list[dict] | None = None,
    totalPageCount: int | None = None,
    pageLimitTruncated: bool = False,
) -> RoutedParseResult:
    """按页合并文字层 + 引擎块，并产出逐页 sourceMethod。

    合并顺序固定为原页号升序 ⇒ 同一页内 chunk 的 page_number 恒定；
    任一无文字页既无引擎块又无 ``engine_ocr`` 证据 ⇒ ``failed``（不冒充）。
    ``blocks`` 为空但 ``engineImages`` 非空（纯扫描页）⇒ **不抛**：图片对象
    交给上层图片管线产块（批 4b T7 冒烟缺陷修复）。
    """

    # 有图片对象的页：即使没有文本块也不标 failed —— 该页的「内容」是图片，
    # 由图片管线产块（批 4b；标 failed 会让页面证据与实际情况矛盾）。
    imagePages: set[int] = set()
    for image in engineImages or []:
        if not isinstance(image, dict):
            continue
        try:
            imagePages.add(int(image.get("page")))
        except (TypeError, ValueError):
            continue

    blocks: list[TextBlock] = []
    perPage: list[dict] = []
    for pageNo in consideredPages:
        textLayerBlocks = pageBlocks.get(pageNo) or []
        if textLayerBlocks:
            blocks.extend(textLayerBlocks)
            perPage.append(
                {
                    "page": pageNo,
                    "sourceMethod": SOURCE_METHOD_TEXT_LAYER,
                    "chars": sum(len(b.text) for b in textLayerBlocks),
                    "ms": 0,
                }
            )
            continue

        entry = enginePerPage.get(pageNo) or {}
        engineBlocks = engineBlocksByPage.get(pageNo) or []
        if entry.get("sourceMethod") == SOURCE_METHOD_ENGINE_OCR and engineBlocks:
            blocks.extend(engineBlocks)
            perPage.append(
                {
                    "page": pageNo,
                    "sourceMethod": SOURCE_METHOD_ENGINE_OCR,
                    "chars": int(
                        entry.get("chars") or sum(len(b.text) for b in engineBlocks)
                    ),
                    "ms": int(entry.get("ms") or 0),
                }
            )
            continue

        if pageNo in imagePages:
            # 有图无文：页面实际交付了图片对象（后续 OCR/证据走图片管线），
            # 记 engine_ocr + chars=0，而不是 failed（M3）。
            perPage.append(
                {
                    "page": pageNo,
                    "sourceMethod": SOURCE_METHOD_ENGINE_OCR,
                    "chars": 0,
                    "ms": int(entry.get("ms") or 0),
                }
            )
            continue

        perPage.append(
            {
                "page": pageNo,
                "sourceMethod": SOURCE_METHOD_FAILED,
                "chars": 0,
                "ms": int(entry.get("ms") or 0),
            }
        )

    if not blocks and not engineImages:
        # 无文字层且 sidecar 未给出任何图片对象 ⇒ 没有可救的内容（真·空文档）。
        raise DocumentParserError(
            "PDF 解析完成但未提取到任何文本，可能为扫描件或图片型 PDF"
        )
    # 批 4b：纯扫描 PDF（blocks=[]）但 sidecar 返回 image/chart 对象 ⇒ 不抛：
    # 交给 Worker 图片管线产块（与「有文字但图片 OCR SKIPPED」同一语义）。
    return RoutedParseResult(
        blocks=blocks,
        perPage=perPage,
        engineUsed=engineUsed,
        fallbackUsed=False,
        warnings=warnings,
        images=list(engineImages or []),
        totalPageCount=totalPageCount,
        pageLimitTruncated=pageLimitTruncated,
    )


async def _fallbackToTesseract(
    content: bytes,
    mime_type: str,
    filename: str,
    *,
    pageBlocks: dict[int, list[TextBlock]],
    consideredPages: range,
    warnings: list[str],
    totalPageCount: int | None = None,
    pageLimitTruncated: bool = False,
) -> RoutedParseResult:
    """sidecar 不可达 ⇒ 复用现有 ``parse_document`` 的整档 pytesseract 路径。

    文字层页保留已抽出的块（不重复 OCR）；无文字页取 ``parse_document``
    产出的块（若其 OCR 步骤真的跑过）。``perPage`` 统一标
    ``tesseract_fallback``，``run.engine`` 明示降级而不是冒充引擎。
    """

    fallbackBlocks = await document_parser.parse_document(content, mime_type, filename)
    fallbackByPage: dict[int, list[TextBlock]] = {}
    for textBlock in fallbackBlocks:
        if textBlock.page_number is not None:
            fallbackByPage.setdefault(textBlock.page_number, []).append(textBlock)

    blocks: list[TextBlock] = []
    perPage: list[dict] = []
    for pageNo in consideredPages:
        pageFallback = fallbackByPage.get(pageNo) or []
        if pageBlocks.get(pageNo):
            pageTextBlocks = pageBlocks[pageNo]
            blocks.extend(pageTextBlocks)
            chars = sum(len(b.text) for b in pageTextBlocks)
        else:
            blocks.extend(pageFallback)
            chars = sum(len(b.text) for b in pageFallback)
        perPage.append(
            {
                "page": pageNo,
                "sourceMethod": SOURCE_METHOD_TESSERACT_FALLBACK,
                "chars": chars,
                "ms": 0,
            }
        )
    if not blocks:
        raise DocumentParserError(
            "PDF 解析完成但未提取到任何文本，可能为扫描件或图片型 PDF"
        )
    warnings.append("parse-engine unreachable: degraded to tesseract fallback")
    return RoutedParseResult(
        blocks=blocks,
        perPage=perPage,
        engineUsed=SOURCE_METHOD_TESSERACT_FALLBACK,
        fallbackUsed=True,
        warnings=tuple(warnings),
        totalPageCount=totalPageCount,
        pageLimitTruncated=pageLimitTruncated,
    )
