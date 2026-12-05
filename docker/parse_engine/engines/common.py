"""Engine-agnostic types and per-page budget orchestration for ``qa-parse-engine``.

Boundary with the worker (Task 3/4): ``POST /parse`` emits only ``text`` and
``table`` blocks; a ``table`` block carries ``tableData`` (rows/header).  Row-level
``table_row`` blocks are expanded **worker-side** by Task 4 — the sidecar must stay
an engine adapter and not encode chunking policy.

The unified block shape is the batch-2a shape plus 2b extensions::

    {"type": "text" | "table",
     "text": str,
     "page": int,            # 1-based, real page number in the source PDF
     "sectionName": str | None,
     "tableData": {"rows": list[list[str]], "header": list[str]} | None,
     "bbox": [x0, y0, x1, y1] | None}   # normalized 0..1, top-left origin

Budget ownership: this module enforces the sidecar-side budgets (per-page 20s,
document 600s, 400 pages).  The worker enforces the same values as a coarse
outer guard (Task 3); the two layers are intentionally not merged.
"""

from __future__ import annotations

import io
import logging
import os
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

BLOCK_TYPE_TEXT = "text"
BLOCK_TYPE_TABLE = "table"

SOURCE_METHOD_ENGINE = "engine_ocr"
SOURCE_METHOD_FAILED = "failed"

DEFAULT_PAGE_TIMEOUT_S = 20.0
DEFAULT_DOC_TIMEOUT_S = 600.0
DEFAULT_MAX_PAGES = 400
DEFAULT_DPI = 150
#: 单张媒体图片 OCR 的墙钟预算（批 2b-iii-a）。超时是**预算结果**：返回
#: ``text="" + error="timeout"``（HTTP 200），不是 500。
DEFAULT_IMAGE_OCR_TIMEOUT_S = 20.0
#: XLS→XLSX 转换的墙钟预算；镜像侧与 worker 的 ``PARSE_CONVERT_TIMEOUT_S`` 同键。
DEFAULT_CONVERT_TIMEOUT_S = 300.0

_MIN_DPI = 50
_MAX_DPI = 300


class InvalidPdfError(ValueError):
    """Caller-supplied PDF is unreadable/encrypted/empty ⇒ HTTP 400.

    Deliberately distinct from engine/model-init ``ValueError`` (internal fault
    ⇒ HTTP 500): only this class should be blamed on the request.
    """


class InvalidImageError(ValueError):
    """Caller-supplied image bytes are not a decodable bitmap ⇒ HTTP 400."""


class InvalidXlsError(ValueError):
    """Caller-supplied XLS is corrupt/unreadable by LibreOffice ⇒ HTTP 400."""


@dataclass(frozen=True)
class BudgetSettings:
    """Sidecar-side budgets, mirrored from the worker config keys."""

    page_timeout_s: float = DEFAULT_PAGE_TIMEOUT_S
    doc_timeout_s: float = DEFAULT_DOC_TIMEOUT_S
    max_pages: int = DEFAULT_MAX_PAGES


@dataclass(frozen=True)
class EngineResult:
    """What every engine adapter returns; ``main.py`` serializes it verbatim."""

    blocks: list[dict] = field(default_factory=list)
    #: 批 4b：paddle 裁剪出的 image/chart 图片（``{"page", "bbox", "label", "image_b64"}``）。
    images: list[dict] = field(default_factory=list)
    perPage: list[dict] = field(default_factory=list)
    ms: int = 0
    warnings: list[str] = field(default_factory=list)


def _readNumberEnv(name: str, default, cast):
    """Read a numeric env override; invalid values fall back to the default.

    Invalid env is a deployment mistake worth a loud log line, but it must not
    make every ``/parse`` request fail — the sidecar still has a safe default.
    """
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = cast(raw)
    except (TypeError, ValueError):
        logger.warning("ignoring invalid %s=%r; using default %s", name, raw, default)
        return default
    if value <= 0:
        logger.warning("ignoring non-positive %s=%r; using default %s", name, raw, default)
        return default
    return value


def getBudgetSettings() -> BudgetSettings:
    """Read budgets from the environment on every call (cheap, test-friendly)."""
    return BudgetSettings(
        page_timeout_s=_readNumberEnv(
            "PARSE_PAGE_TIMEOUT_S", DEFAULT_PAGE_TIMEOUT_S, float
        ),
        doc_timeout_s=_readNumberEnv("PARSE_DOC_TIMEOUT_S", DEFAULT_DOC_TIMEOUT_S, float),
        max_pages=int(
            _readNumberEnv("PARSE_MAX_PAGES", DEFAULT_MAX_PAGES, int)
        ),
    )


def getDefaultDpi() -> int:
    return int(_readNumberEnv("PARSE_DPI", DEFAULT_DPI, int))


def getImageOcrTimeoutS() -> float:
    """Per-image OCR budget (env ``PARSE_IMAGE_OCR_TIMEOUT_S``)."""
    return _readNumberEnv(
        "PARSE_IMAGE_OCR_TIMEOUT_S", DEFAULT_IMAGE_OCR_TIMEOUT_S, float
    )


def getConvertTimeoutS() -> float:
    """XLS→XLSX budget (env ``PARSE_CONVERT_TIMEOUT_S``, same key as the worker)."""
    return _readNumberEnv("PARSE_CONVERT_TIMEOUT_S", DEFAULT_CONVERT_TIMEOUT_S, float)


def clampDpi(dpi: int) -> int:
    """Bound the requested DPI to a sane raster window."""
    return max(_MIN_DPI, min(_MAX_DPI, int(dpi)))


def textBlock(
    text: str,
    page: int,
    sectionName: str | None = None,
    bbox: list[float] | None = None,
) -> dict:
    return {
        "type": BLOCK_TYPE_TEXT,
        "text": text,
        "page": page,
        "sectionName": sectionName,
        "tableData": None,
        "bbox": bbox,
    }


def tableBlock(
    text: str,
    page: int,
    tableData: dict | None,
    sectionName: str | None = None,
    bbox: list[float] | None = None,
) -> dict:
    return {
        "type": BLOCK_TYPE_TABLE,
        "text": text,
        "page": page,
        "sectionName": sectionName,
        "tableData": tableData,
        "bbox": bbox,
    }


_NUMERIC_CELL_RE = re.compile(r"^[\d.,%()\-+/ ]+$")


def _looksNumeric(cell: str) -> bool:
    text = cell.strip()
    return bool(text) and bool(_NUMERIC_CELL_RE.match(text))


def inferTableHeader(rows: list[list[str]], header: list[str]) -> dict:
    """Fill ``header`` when an engine gave us no explicit header signal.

    Neither Docling (OCR cells zero out ``column_header``) nor PaddleX
    (``pred_html`` uses ``<td>`` even for header rows) reliably flags headers
    on real documents.  Conservative fallback: treat row 0 as the header only
    when it is fully populated, contains no purely numeric cell, and at least
    one later row contains a numeric cell.  The engine-declared header always
    wins; anything else keeps ``header=[]`` so the worker (Task 4) can decide.
    """
    if header or len(rows) < 2:
        return {"rows": rows, "header": header}

    first = rows[0]
    later = rows[1:]
    firstIsHeader = (
        all(cell.strip() for cell in first)
        and not any(_looksNumeric(cell) for cell in first)
        and any(any(_looksNumeric(cell) for cell in row) for row in later)
    )
    if not firstIsHeader:
        return {"rows": rows, "header": header}
    return {"rows": later, "header": first}


def normalizeBbox(
    x0: float, y0: float, x1: float, y1: float, width: float, height: float
) -> list[float] | None:
    """Normalize a pixel bbox to ``[0..1]`` with a top-left origin.

    Coordinates outside the page are clamped; an unusable page size returns
    ``None`` rather than emitting a misleading region.
    """
    if width <= 0 or height <= 0:
        return None
    xa, xb = sorted((float(x0), float(x1)))
    ya, yb = sorted((float(y0), float(y1)))
    return [
        round(max(0.0, min(1.0, xa / width)), 4),
        round(max(0.0, min(1.0, ya / height)), 4),
        round(max(0.0, min(1.0, xb / width)), 4),
        round(max(0.0, min(1.0, yb / height)), 4),
    ]


def blankPdfBytes(width: int = 595, height: int = 842) -> bytes:
    """One-page blank PDF used for engine warmup (never emitted to callers)."""
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=width, height=height)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def splitPdfPages(
    pdfBytes: bytes, maxPages: int | None = None
) -> tuple[list[bytes], int]:
    """Split a PDF into single-page PDF byte strings (1-based order preserved).

    ``maxPages`` truncates at split time: a 2,000-page scanned PDF must not
    materialize 2,000 single-page byte buffers (hundreds of MB, OOM risk next
    to resident torch+paddle weights) before the budget check.  Returns
    ``(pages, totalPageCount)`` so the caller can warn about truncation.

    Per-page splitting is what makes the per-page timeout enforceable: an
    engine call that hangs on one page can be abandoned without losing the
    pages already parsed.  Unreadable/encrypted/empty input raises
    :class:`InvalidPdfError` (a ``ValueError`` subclass) so the HTTP layer can
    answer 400 without blaming engine-init failures on the caller.
    """
    from pypdf import PdfReader, PdfWriter

    try:
        reader = PdfReader(io.BytesIO(pdfBytes))
        if reader.is_encrypted:
            raise InvalidPdfError("encrypted PDF is not supported")
        pageCount = len(reader.pages)
    except InvalidPdfError:
        raise
    except Exception as exc:  # pypdf raises many concrete types on corrupt input
        raise InvalidPdfError(f"cannot read PDF: {exc}") from exc

    if pageCount == 0:
        raise InvalidPdfError("PDF has no pages")

    sourcePages = reader.pages if maxPages is None else reader.pages[:maxPages]
    pages: list[bytes] = []
    for page in sourcePages:
        writer = PdfWriter()
        writer.add_page(page)
        buffer = io.BytesIO()
        writer.write(buffer)
        pages.append(buffer.getvalue())
    return pages, pageCount


#: A page adapter returns ``blocks`` (legacy) or ``(blocks, images)`` (batch 4b).
PageParseFn = Callable[[bytes, int, int], list[dict] | tuple[list[dict], list[dict]]]
WarmupFn = Callable[[], None]


def _failedPage(page: int, ms: int = 0) -> dict:
    return {"page": page, "sourceMethod": SOURCE_METHOD_FAILED, "chars": 0, "ms": ms}


def parsePagesWithBudget(
    pdfBytes: bytes,
    dpi: int,
    pageParseFn: PageParseFn,
    budgets: BudgetSettings | None = None,
    warmupFn: WarmupFn | None = None,
) -> EngineResult:
    """Run ``pageParseFn`` once per page under the sidecar budget rules.

    ``pageParseFn`` receives ``(singlePagePdfBytes, pageNumber, dpi)`` and
    returns a list of unified blocks for that page (empty ⇒ ``failed``).  A
    batch-4b adapter may instead return ``(blocks, images)``; both shapes are
    accepted so existing adapters keep working unchanged.

    ``warmupFn`` (optional) runs once *before* the page loop so model loading
    is charged to the document total (600s) but NOT to the first page's 20s
    timeout.  Otherwise the very first request after container start would
    mark page 1 ``failed`` merely because weights were loading.

    Timeout is fail-fast: a timed-out engine call keeps running in its thread
    (Python threads cannot be killed), so the engine is marked **wedged** for
    this request and every remaining page is returned as ``failed`` without
    calling the engine again.  This bounds the blast radius to one page and
    avoids racing a non-parallel-safe pipeline.
    """
    settings = budgets or getBudgetSettings()
    started = time.monotonic()
    warnings: list[str] = []

    if warmupFn is not None:
        # Errors here are engine-level (model load/init) and should fail loudly
        # (HTTP 500) rather than be silently turned into per-page failures.
        warmupFn()

    pages, totalPages = splitPdfPages(pdfBytes, settings.max_pages)
    if totalPages > settings.max_pages:
        warnings.append(
            f"page limit {settings.max_pages} exceeded: "
            f"{totalPages} pages truncated to {settings.max_pages}"
        )
    # Backstop: splitPdfPages already caps the split, so this only ever sees
    # <= max_pages entries.
    if len(pages) > settings.max_pages:
        pages = pages[: settings.max_pages]

    deadline = started + settings.doc_timeout_s
    blocks: list[dict] = []
    images: list[dict] = []
    perPage: list[dict] = []
    wedged = False

    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="parse-page")
    try:
        for index, pageBytes in enumerate(pages):
            pageNo = index + 1
            if wedged:
                # One timed-out engine call is still running in its thread and
                # cannot be killed.  Calling the same cached pipeline from
                # another thread would race it (pipelines are documented as
                # non-parallel-safe), so fail every remaining page fast.
                perPage.append(_failedPage(pageNo))
                continue

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                warnings.append(f"page {pageNo} skipped: document timeout")
                perPage.append(_failedPage(pageNo))
                continue

            timeout = min(settings.page_timeout_s, remaining)
            pageStart = time.monotonic()
            try:
                pageOutput = pool.submit(pageParseFn, pageBytes, pageNo, dpi).result(
                    timeout=timeout
                )
            except FuturesTimeoutError:
                elapsed = int((time.monotonic() - pageStart) * 1000)
                wedged = True
                warnings.append(
                    f"page {pageNo} timed out after {timeout:.1f}s; "
                    "引擎超时后跳过剩余页（防并发损坏）"
                )
                perPage.append(_failedPage(pageNo, elapsed))
                continue
            except Exception as exc:  # noqa: BLE001 — isolate a bad page by design
                elapsed = int((time.monotonic() - pageStart) * 1000)
                warnings.append(f"page {pageNo} failed: {type(exc).__name__}: {exc}")
                perPage.append(_failedPage(pageNo, elapsed))
                continue

            elapsed = int((time.monotonic() - pageStart) * 1000)
            if isinstance(pageOutput, tuple):
                pageBlocks, pageImages = pageOutput
            else:
                pageBlocks, pageImages = pageOutput, []
            # A scanned page can be image-only: no text blocks but cropped
            # images is a valid result, not a failed page (batch 4b).
            if not pageBlocks and not pageImages:
                warnings.append(f"page {pageNo} produced no blocks")
                perPage.append(_failedPage(pageNo, elapsed))
                continue

            images.extend(pageImages)
            blocks.extend(pageBlocks)
            chars = sum(len(str(block.get("text") or "")) for block in pageBlocks)
            perPage.append(
                {
                    "page": pageNo,
                    "sourceMethod": SOURCE_METHOD_ENGINE,
                    "chars": chars,
                    "ms": elapsed,
                }
            )
    finally:
        # Never wait: a timed-out page keeps running; we deliberately made no
        # further engine calls, so it cannot corrupt another page's output.
        pool.shutdown(wait=False, cancel_futures=True)

    return EngineResult(
        blocks=blocks,
        images=images,
        perPage=perPage,
        ms=int((time.monotonic() - started) * 1000),
        warnings=warnings,
    )
