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


class OcrImageError(EngineUnavailableError):
    """单图 OCR 失败（sidecar 已应答：4xx/413/payload ``error``）。

    继承 ``EngineUnavailableError`` 以兼容既有「sidecar 失败 ⇒ 降级」调用方；
    但 ``graphic_persistence`` 会**先**捕获本类：按「这一张图坏了」处理
    （warning + 继续下一媒体），而不是熔断整批。连接级失败（拒绝/超时/
    HTTP 5xx）仍抛基类，触发熔断（不再逐媒体重试）。
    """


class EnginePageResult:
    """重映射后的 /parse 结果（``page`` 一律是原 PDF 页号）。"""

    __slots__ = ("blocks", "engine", "images", "perPage", "warnings")

    def __init__(
        self,
        *,
        blocks: list[dict],
        perPage: list[dict],
        engine: str,
        warnings: tuple[str, ...] = (),
        images: list[dict] | None = None,
    ) -> None:
        self.blocks = blocks
        self.perPage = perPage
        self.engine = engine
        self.warnings = warnings
        #: sidecar 提取的图片（``page`` 已重映射回原 PDF 页号；旧 sidecar 无 ⇒ 空）
        self.images = images or []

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


def _normalizeImageBbox(value: object) -> list[float] | None:
    """图片 bbox 归一：非 4 元素/非数值 ⇒ ``None``（畸形 bbox 不毁整档）。

    ``persistParseRun`` 会对非空 bbox 做 ``float()``；若原样透传 ``"x"`` 这类
    值，落盘会抛错并把整份文档判失败——这里提前丢弃畸形 bbox（warning）。
    """

    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        logger.warning("sidecar images[] bbox is not a 4-element array，set None")
        return None
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError):
        logger.warning("sidecar images[] bbox has non-numeric value，set None")
        return None


def _remapImageEntry(
    entry: object, subsetToOriginal: dict[int, int]
) -> dict | None:
    """sidecar 图片条目 → 原页号；非法条目丢弃（warning，不毁整档）。

    校验口径：``page`` 必须是 int（bool 显式排除）且属于本次请求的子集页；
    ``image_b64`` 必须是非空 str（T4 的 ``collectImages`` 才可安全解码）。
    ``bbox`` 畸形（非 4 元素/非数值）⇒ 置 ``None`` 而非丢弃整条。
    旧 sidecar 无 ``images`` 字段 ⇒ 调用方得到空列表（向后兼容）。
    """

    if not isinstance(entry, dict):
        logger.warning("sidecar images[] entry is not an object, dropped")
        return None
    subsetPage = entry.get("page")
    if isinstance(subsetPage, bool) or not isinstance(subsetPage, int):
        logger.warning("sidecar images[] page is not an int（%r），dropped", subsetPage)
        return None
    imageB64 = entry.get("image_b64")
    if not isinstance(imageB64, str) or not imageB64:
        logger.warning("sidecar images[] image_b64 is not a non-empty str，dropped")
        return None
    originalPage = subsetToOriginal.get(subsetPage)
    if originalPage is None:
        logger.warning(
            "sidecar images[] page %s is not in the requested subset，dropped",
            subsetPage,
        )
        return None
    return {
        **entry,
        "page": originalPage,
        "bbox": _normalizeImageBbox(entry.get("bbox")),
    }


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

    # 批 4b：图片对象（旧 sidecar 无该字段 ⇒ 空列表，逐项校验后重映射原页号）。
    rawImages = payload.get("images") or []
    if not isinstance(rawImages, list):
        raise EngineUnavailableError("sidecar payload images is not a list")
    images = [
        mapped
        for entry in rawImages
        if (mapped := _remapImageEntry(entry, subsetToOriginal)) is not None
    ]

    rawWarnings = payload.get("warnings") or []
    warnings = tuple(str(item) for item in rawWarnings) if isinstance(rawWarnings, list) else ()
    return EnginePageResult(
        blocks=blocks,
        perPage=perPage,
        engine=str(payload.get("engine") or engine),
        warnings=warnings,
        images=images,
    )


# ---------------------------------------------------------------------------
# /convert-xls（批 2b-iii-b 前置：worker BIFF8 接线）
# ---------------------------------------------------------------------------

#: 连接/池超时上限（秒）：转换是大文件往返，connect/pool 只需够建连。
_CONVERT_CONNECT_TIMEOUT_CAP_S = 10.0

_CONVERT_PATH = "/convert-xls"


async def convertXls(
    xlsBytes: bytes,
    *,
    url: str,
    timeoutS: float,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bytes:
    """BIFF8 → XLSX 转换（sidecar ``POST /convert-xls``），返回转换件字节。

    契约（与 ``docker/parse_engine/main.py`` 一致）::

        POST /convert-xls {"xls_b64": "<base64 BIFF8>"}
        → {"xlsx_b64": "<base64 XLSX>", "warnings": [str]}

    不可达归类与 :func:`parsePages` 同一口径：连接拒绝 / 超时 / 非 200 /
    协议形状非法（缺 ``xlsx_b64`` / 非法 base64 / 空字节）⇒
    ``EngineUnavailableError`` —— worker 据此回退 legacy 路径
    （原始 BIFF8 不产生绘图证据），而不是把整份文档判失败。

    sidecar 转换自身有 ``PARSE_CONVERT_TIMEOUT_S`` 的整档预算（300s 默认）；
    这里没有「已完成部分结果」可保全（转换是原子成败），故 read 直接取
    预算值即可，不需要 parsePages 那「read > 整档预算」的余量。

    Args:
        xlsBytes: 原始 BIFF8 工作簿字节
        url: sidecar 基地址（``PARSE_ENGINE_URL``）
        timeoutS: 转换预算（秒），读/写超时按它取；connect/pool 收窄到 ≤10s
        transport: 测试注入点（httpx MockTransport）

    Raises:
        EngineUnavailableError: 连接拒绝 / 超时 / 非 200 / 协议形状非法
    """

    connectTimeout = min(_CONVERT_CONNECT_TIMEOUT_CAP_S, float(timeoutS))
    timeout = httpx.Timeout(
        connect=connectTimeout,
        read=float(timeoutS),
        write=float(timeoutS),
        pool=connectTimeout,
    )
    body = {"xls_b64": base64.b64encode(xlsBytes).decode("ascii")}
    # trust_env=False：与 parsePages 同一理由（内网服务，拒绝系统/环境代理）。
    try:
        async with httpx.AsyncClient(
            base_url=url.rstrip("/"),
            timeout=timeout,
            transport=transport,
            trust_env=False,
        ) as client:
            response = await client.post(_CONVERT_PATH, json=body)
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

    xlsxB64 = payload.get("xlsx_b64")
    if not isinstance(xlsxB64, str):
        raise EngineUnavailableError("sidecar payload xlsx_b64 is not a string")
    try:
        xlsxBytes = base64.b64decode(xlsxB64.encode("ascii"), validate=True)
    except ValueError as exc:
        raise EngineUnavailableError(
            f"sidecar payload xlsx_b64 is not valid base64: {exc}"
        ) from exc
    if not xlsxBytes:
        raise EngineUnavailableError("sidecar returned an empty xlsx payload")

    rawWarnings = payload.get("warnings") or []
    if isinstance(rawWarnings, list):
        for warning in rawWarnings:
            logger.warning("sidecar /convert-xls warning: %s", warning)
    return xlsxBytes


# ---------------------------------------------------------------------------
# /ocr-image（批 2b-iii-b Task 4：绘图媒体 → extracted_text）
# ---------------------------------------------------------------------------

#: 单图 OCR 端点（批 2b-iii-a Task 4 sidecar 已提供）。
_OCR_PATH = "/ocr-image"


async def ocrImage(
    imageBytes: bytes,
    *,
    url: str,
    timeoutS: float,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """单张位图 OCR（sidecar ``POST /ocr-image``），返回识别文本（可空串）。

    契约（与 ``docker/parse_engine/main.py`` 一致）::

        POST /ocr-image {"image_b64": "<base64 位图>"}
        → {"text": str, "engine": str, "ms": int}
        → {"text": "", "error": "timeout"}（引擎侧失败）

    失败归类与 :func:`parsePages` / :func:`convertXls` 同一口径：连接拒绝 /
    超时 / 非 200 / 协议形状非法 / ``error`` 非空 ⇒ ``EngineUnavailableError``。
    调用方（``graphic_persistence``）按「warning 非 fatal」处置：证据照落，
    OCR 文本为空，不阻塞整次解析。

    Args:
        imageBytes: 位图字节
        url: sidecar 基地址（``PARSE_ENGINE_URL``）
        timeoutS: 单图预算（秒），读/写超时按它取；connect/pool 收窄到 ≤10s
        transport: 测试注入点（httpx MockTransport）
    """

    if not imageBytes:
        raise ValueError("imageBytes is empty")
    connectTimeout = min(_CONVERT_CONNECT_TIMEOUT_CAP_S, float(timeoutS))
    timeout = httpx.Timeout(
        connect=connectTimeout,
        read=float(timeoutS),
        write=float(timeoutS),
        pool=connectTimeout,
    )
    body = {"image_b64": base64.b64encode(imageBytes).decode("ascii")}
    # trust_env=False：与 parsePages 同一理由（内网服务，拒绝系统/环境代理）。
    try:
        async with httpx.AsyncClient(
            base_url=url.rstrip("/"),
            timeout=timeout,
            transport=transport,
            trust_env=False,
        ) as client:
            response = await client.post(_OCR_PATH, json=body)
    except httpx.HTTPError as exc:
        raise EngineUnavailableError(
            f"sidecar request failed: {type(exc).__name__}: {exc}"
        ) from exc

    if response.status_code != 200:
        # 4xx（非法位图/413  oversized）是**单图**问题 ⇒ OcrImageError；
        # 5xx 是 sidecar 自身故障 ⇒ 基类（熔断语义）。
        errorClass = (
            OcrImageError
            if 400 <= response.status_code < 500
            else EngineUnavailableError
        )
        raise errorClass(
            f"sidecar returned HTTP {response.status_code}: {response.text[:200]}"
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise EngineUnavailableError(f"sidecar returned invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise EngineUnavailableError("sidecar payload is not a JSON object")

    error = payload.get("error")
    if error:
        # 引擎侧单图失败（如 timeout / decode failed）⇒ 该图跳过即可。
        raise OcrImageError(f"sidecar /ocr-image error: {error}")
    text = payload.get("text")
    if not isinstance(text, str):
        raise EngineUnavailableError("sidecar payload text is not a string")
    return text.strip()
