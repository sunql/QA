"""``qa-parse-engine`` sidecar HTTP 客户端（批 2b-i Task 3）。

契约（与 ``docker/parse_engine/main.py`` 一致）::

    POST /parse
      {"pdf_b64": "<base64 PDF>", "engine": "docling"|"paddle",
       "options": {"dpi": 150}}
    → {"blocks": [{"type", "text", "page", "sectionName", "tableData", "bbox"}],
       "perPage": [{"page", "sourceMethod", "chars", "ms"}],
       "engine": str, "ms": int, "warnings": [str]}

**页子集与页号重映射（Task 2 复审的交接点）**：worker 只把**无文字层页**
送引擎。客户端在此用 pypdf 裁剪出单页子集 PDF 再发送，sidecar 看到的是
子集内 1-based 序号；响应里的 ``blocks[].page`` 与 ``perPage[].page`` 必须
统一映射回**原 PDF 页号** —— 否则 ``pageHitRate`` 与证据链会指错页。

**不可达归类**：连接拒绝 / 超时 / 非 200 / 协议形状非法 ⇒
``EngineUnavailableError``。worker 据此整档降级现有 pytesseract 路径，
而不是把整份文档判失败。
"""

from __future__ import annotations

import base64
import io
import logging

import httpx

logger = logging.getLogger(__name__)


class ParseEngineError(Exception):
    """sidecar 客户端错误基类。"""


class EngineUnavailableError(ParseEngineError):
    """sidecar 不可达或返回协议级错误 ⇒ 调用方应降级（而非判文档失败）。"""


class EnginePageResult:
    """重映射后的 /parse 结果（``page`` 一律是原 PDF 页号）。"""

    __slots__ = ("blocks", "engine", "perPage", "warnings")

    def __init__(
        self,
        *,
        blocks: list[dict],
        perPage: list[dict],
        engine: str,
        warnings: tuple[str, ...] = (),
    ) -> None:
        self.blocks = blocks
        self.perPage = perPage
        self.engine = engine
        self.warnings = warnings

    def __repr__(self) -> str:  # pragma: no cover —— 排障友好
        return (
            f"EnginePageResult(engine={self.engine!r}, "
            f"blocks={len(self.blocks)}, perPage={len(self.perPage)})"
        )


def _subsetPdfPages(pdfBytes: bytes, pages: list[int]) -> tuple[bytes, dict[int, int]]:
    """裁剪出**只含指定原页号**的子集 PDF，并返回 ``子集页号 → 原页号``。

    子集按原页号升序构建（确定性强于调用方传入顺序）。页号越界 / 空页集
    **在发送前** fail-fast：这是调用方 bug，不该变成一次 HTTP 往返。
    """

    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(io.BytesIO(pdfBytes))
    totalPages = len(reader.pages)
    if totalPages == 0:
        raise EngineUnavailableError("PDF has no pages")
    uniquePages = sorted({int(pageNo) for pageNo in pages})
    if not uniquePages:
        raise ValueError("pagesNeedingOcr is empty")
    for pageNo in uniquePages:
        if pageNo < 1 or pageNo > totalPages:
            raise ValueError(
                f"page {pageNo} out of range [1, {totalPages}]; "
                "pagesNeedingOcr must be original 1-based page numbers"
            )

    writer = PdfWriter()
    subsetToOriginal: dict[int, int] = {}
    for subsetPageNo, originalPageNo in enumerate(uniquePages, start=1):
        writer.add_page(reader.pages[originalPageNo - 1])
        subsetToOriginal[subsetPageNo] = originalPageNo
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue(), subsetToOriginal


def _remapBlock(block: object, subsetToOriginal: dict[int, int]) -> dict:
    if not isinstance(block, dict):
        raise EngineUnavailableError("sidecar blocks[] entry is not an object")
    subsetPage = block.get("page")
    try:
        originalPage = subsetToOriginal[int(subsetPage)]  # type: ignore[arg-type]
    except (KeyError, TypeError, ValueError) as exc:
        raise EngineUnavailableError(
            f"sidecar block page {subsetPage!r} is not in the requested subset"
        ) from exc
    return {**block, "page": originalPage}


def _remapPerPage(entry: object, subsetToOriginal: dict[int, int]) -> dict:
    if not isinstance(entry, dict):
        raise EngineUnavailableError("sidecar perPage[] entry is not an object")
    subsetPage = entry.get("page")
    try:
        originalPage = subsetToOriginal[int(subsetPage)]  # type: ignore[arg-type]
    except (KeyError, TypeError, ValueError) as exc:
        raise EngineUnavailableError(
            f"sidecar perPage page {subsetPage!r} is not in the requested subset"
        ) from exc
    return {**entry, "page": originalPage}


async def parsePages(
    pdfBytes: bytes,
    pagesNeedingOcr: list[int],
    engine: str,
    dpi: int,
    *,
    url: str,
    pageTimeoutS: float,
    docTimeoutS: float,
    transport: httpx.AsyncBaseTransport | None = None,
) -> EnginePageResult:
    """把无文字层页的子集送 sidecar，返回**已重映射回原页号**的块与逐页证据。

    Args:
        pdfBytes: 原 PDF 字节
        pagesNeedingOcr: 需要 OCR 的**原 PDF 1-based 页号**
        engine: ``docling`` | ``paddle``（Task 5 对决后由路由开关指向胜者）
        dpi: 引擎栅格化 DPI
        url: sidecar 基地址（``PARSE_ENGINE_URL``）
        pageTimeoutS: 连接/池超时（单页预算由 sidecar 内部强制）
        docTimeoutS: 读超时（整档总时长由 sidecar 内部强制）
        transport: 测试注入点（httpx MockTransport）

    Raises:
        EngineUnavailableError: 连接拒绝 / 超时 / 非 200 / 协议形状非法
        ValueError: 页号越界或空页集（调用方 bug）
    """

    subsetBytes, subsetToOriginal = _subsetPdfPages(pdfBytes, pagesNeedingOcr)
    body = {
        "pdf_b64": base64.b64encode(subsetBytes).decode("ascii"),
        "engine": engine,
        "options": {"dpi": int(dpi)},
    }
    # read 超时取整档总时长（一次请求覆盖多页，单页 20s 是 sidecar 内部预算，
    # 不能拿来当 HTTP 读超时，否则多页请求会被误判不可达）。
    timeout = httpx.Timeout(
        connect=float(pageTimeoutS),
        read=float(docTimeoutS),
        write=float(docTimeoutS),
        pool=float(pageTimeoutS),
    )
    # trust_env=False：sidecar 是内网服务，绝不能被系统/环境代理劫持（同 LLM client）。
    try:
        async with httpx.AsyncClient(
            base_url=url.rstrip("/"),
            timeout=timeout,
            transport=transport,
            trust_env=False,
        ) as client:
            response = await client.post("/parse", json=body)
    except httpx.HTTPError as exc:
        raise EngineUnavailableError(
            f"sidecar request failed: {type(exc).__name__}: {exc}"
        ) from exc

    if response.status_code != 200:
        raise EngineUnavailableError(
            f"sidecar returned HTTP {response.status_code}: {response.text[:200]}"
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise EngineUnavailableError(f"sidecar returned invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise EngineUnavailableError("sidecar payload is not a JSON object")

    rawBlocks = payload.get("blocks") or []
    rawPerPage = payload.get("perPage") or []
    if not isinstance(rawBlocks, list) or not isinstance(rawPerPage, list):
        raise EngineUnavailableError("sidecar payload blocks/perPage is not a list")

    blocks = [_remapBlock(block, subsetToOriginal) for block in rawBlocks]
    perPage = [_remapPerPage(entry, subsetToOriginal) for entry in rawPerPage]

    # sidecar 可能因文档总时长/页数预算漏报某些页 ⇒ 客户端补 failed，
    # 不把「没消息」冒充成 engine_ocr 成功。
    answeredPages = {entry["page"] for entry in perPage}
    for originalPageNo in subsetToOriginal.values():
        if originalPageNo not in answeredPages:
            perPage.append(
                {
                    "page": originalPageNo,
                    "sourceMethod": "failed",
                    "chars": 0,
                    "ms": 0,
                }
            )
    perPage.sort(key=lambda entry: entry["page"])

    rawWarnings = payload.get("warnings") or []
    warnings = tuple(str(item) for item in rawWarnings) if isinstance(rawWarnings, list) else ()
    return EnginePageResult(
        blocks=blocks,
        perPage=perPage,
        engine=str(payload.get("engine") or engine),
        warnings=warnings,
    )
