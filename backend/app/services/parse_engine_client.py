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

**读超时口径**（终审 F2）：``read = docTimeoutS + pageTimeoutS``，
**严格大于** sidecar 的整档预算 —— 否则 sidecar 算完「已完成页 + 部分结果」
的同一瞬间被客户端掐断，部分结果全丢（见 ``computeReadTimeoutS``）。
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


def computeReadTimeoutS(*, pageTimeoutS: float, docTimeoutS: float) -> float:
    """客户端读超时（秒）—— 必须**严格大于** sidecar 的整档预算。

    sidecar 的文档截止线是 ``started + doc_timeout_s``，``started`` 取在
    warmup 之前（模型加载计入文档总预算），截止后仍要序列化响应体；因此
    客户端若取 ``read = docTimeoutS``，会在 sidecar 刚好算完「已完成页 +
    部分结果」的瞬间抢先超时 ⇒ ``EngineUnavailableError`` ⇒ 整档重走
    pytesseract，已完成页的成果全丢（spec 的「已完成页照常返回」落空）。

    多给一个**单页预算**的余量：``read = docTimeoutS + pageTimeoutS``。

    纯函数（无 I/O），便于单测直接断言「read > sidecar 文档预算」。
    """

    return float(docTimeoutS) + float(pageTimeoutS)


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
    # read 超时必须**大于** sidecar 的整档预算，否则 sidecar 刚够时间算完
    # 「已完成页 + 部分结果」就会被客户端抢先掐断 ⇒ ReadTimeout ⇒
    # EngineUnavailableError ⇒ 整档重走 pytesseract，已完成页的成果全丢。
    #
    # sidecar 的截止线是 ``started + doc_timeout_s``，而 ``started`` 取在
    # **warmup 之前**（模型加载计入文档总预算），且截止后还要序列化响应体。
    # 故 read = docTimeoutS + pageTimeoutS：多给一个单页预算的余量，
    # 让「sidecar 已按预算放弃剩余页并返回部分结果」这条路径真的能到达客户端。
    timeout = httpx.Timeout(
        connect=float(pageTimeoutS),
        read=computeReadTimeoutS(
            pageTimeoutS=pageTimeoutS, docTimeoutS=docTimeoutS
        ),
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
