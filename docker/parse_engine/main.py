"""``qa-parse-engine`` sidecar: one HTTP surface for both candidate engines.

HTTP contract
-------------
``GET /health``
    ``{"status": "ok", "engines": ["docling", "paddle"]}`` — never imports an
    engine module, so it cannot trigger a model load.

``POST /parse``
    body::

        {"pdf_b64": "<base64 PDF>",
         "engine": "docling" | "paddle",
         "options": {"dpi": 150, "lang": "ch", "tables": true}}

    response::

        {"blocks": [{"type": "text" | "table", "text": ..., "page": 1,
                     "sectionName": ..., "tableData": {...} | null,
                     "bbox": [x0,y0,x1,y1] | null}],
         "images": [{"page": 1, "bbox": [x0,y0,x1,y1], "label": "image" | "chart",
                     "image_b64": "<base64 PNG>"}],
         "perPage": [{"page": 1, "sourceMethod": "engine_ocr" | "failed",
                      "chars": 123, "ms": 456}],
         "engine": "docling", "ms": 789, "warnings": ["..."]}

``table_row`` expansion is not done here — Task 4 derives row-level blocks in
the worker from ``tableData`` so the sidecar remains engine-only.

``POST /ocr-image``
    body: ``{"image_b64": "<base64 bitmap>", "lang": "ch"}``

    response: ``{"text": str, "engine": "paddle", "ms": int}``.
    Per-image budget (env ``PARSE_IMAGE_OCR_TIMEOUT_S``, default 20s) is a
    **budget outcome**, not a fault: on timeout the response is HTTP 200
    ``{"text": "", "error": "timeout", "ms": int}`` so the worker keeps the
    evidence row (text empty + warning).  Invalid base64/bitmap ⇒ 400;
    oversized body ⇒ 413 by the shared middleware.

``POST /convert-xls``
    body: ``{"xls_b64": "<base64 BIFF8 workbook>"}``

    response: ``{"xlsx_b64": str, "warnings": [...]}``.  LibreOffice headless
    conversion; macro-free by construction (headless ``--convert-to`` never
    executes workbook macros — see ``engines/libreoffice_engine.py``).
    Budget env ``PARSE_CONVERT_TIMEOUT_S`` (default 300s).  Corrupt input ⇒
    400, timeout/missing binary ⇒ 500.

Budgets are enforced inside the engine adapters (per-page 20s / document 600s /
400 pages); env keys mirror the worker config keys so both layers agree.

暴露面（终审 F3）：本服务**不映射宿主端口**（只在 compose 网络内可达，见
``docker/docker-compose.yml`` 的 ``parse-engine`` 服务），因此**没有鉴权**是
可接受的姿态 —— 它与 ``ollama`` 一样属于内网服务。为限制「超大 body 撑爆
内存」这一条残余风险，这里加一道**请求体上限**：超过上限的请求在
**解码之前**即被拒（413），不解码、不进引擎。
"""

from __future__ import annotations

import base64
import binascii
import importlib
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError

from engines.common import (
    InvalidImageError,
    InvalidPdfError,
    clampDpi,
    getConvertTimeoutS,
    getDefaultDpi,
    getImageOcrTimeoutS,
)
from engines.libreoffice_engine import (
    ConversionTimeoutError,
    ConverterUnavailableError,
    InvalidXlsError,
)
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

APP_VERSION = "1.0"

#: 请求体上限（**编码后**的 base64 文本字节数）。base64 长度为解码长度的
#: 4/3，故 64 MiB 编码 ≈ 48 MiB PDF。这是 sidecar 唯一的输入规模闸门：
#: body 超限时在解码前拒绝（413），不占用解码内存、不进引擎。
MAX_ENCODED_REQUEST_BYTES = 64 * 1024 * 1024
#: 解码后的 PDF 字节上限（与上面的编码上限配套：64 MiB 编码 ⇒ 48 MiB PDF）。
MAX_DECODED_PDF_BYTES = 48 * 1024 * 1024
#: 解码后的待转换工作簿上限（同一条编码闸门 ⇒ 最多 48 MiB）。
MAX_DECODED_XLS_BYTES = 48 * 1024 * 1024

ENGINES = ("docling", "paddle")
_ENGINE_MODULES = {
    "docling": "engines.docling_engine",
    "paddle": "engines.paddle_engine",
}

app = FastAPI(title="qa-parse-engine", version=APP_VERSION)


@app.middleware("http")
async def _rejectOversizedBody(request, callNext):
    """body 超上限 ⇒ 413（在读 body 之前拦，不解码、不进引擎）。

    只看 ``Content-Length``（客户端未给该头时无法预判，退到 handler 里的
    编码串长度检查）。这是唯一一条「规模」闸门，值见
    ``MAX_ENCODED_REQUEST_BYTES``。
    """

    rawLength = request.headers.get("content-length")
    if rawLength is not None:
        try:
            declaredBytes = int(rawLength)
        except ValueError:
            declaredBytes = 0
        if declaredBytes > MAX_ENCODED_REQUEST_BYTES:
            return JSONResponse(
                status_code=413,
                content={
                    "detail": (
                        "request body exceeds "
                        f"{MAX_ENCODED_REQUEST_BYTES} bytes "
                        f"(declared {declaredBytes})"
                    )
                },
            )
    return await callNext(request)

# Engine pipelines/models are not parallel-safe (and one process holds one set
# of weights), so serialize engine calls.  Uvicorn runs sync handlers in a
# threadpool; /health stays responsive because it never takes this lock.
_ENGINE_LOCK = threading.Lock()
# LibreOffice conversions are their own heavy process (and write a per-call
# profile): serialize them too, but on a separate lock so an XLS conversion and
# a PDF parse can still make progress independently (they share no singleton).
_CONVERT_LOCK = threading.Lock()


class ParseOptions(BaseModel):
    dpi: int = Field(default_factory=getDefaultDpi)
    lang: str = "ch"
    tables: bool = True


class ParseRequest(BaseModel):
    pdf_b64: str
    engine: str = "docling"
    options: ParseOptions = Field(default_factory=ParseOptions)


class OcrImageRequest(BaseModel):
    image_b64: str
    lang: str = "ch"


class ConvertXlsRequest(BaseModel):
    xls_b64: str


def _loadEngineParse(name: str):
    """Resolve an adapter's ``parse`` function lazily.

    Tests monkeypatch this seam to supply fake engines; production imports the
    heavy module only when that engine is actually requested.
    """
    module = importlib.import_module(_ENGINE_MODULES[name])
    return module.parse


def _loadImageOcr():
    """Resolve the image-OCR adapter lazily (tests monkeypatch this seam)."""
    module = importlib.import_module("engines.paddle_engine")
    return module.ocrImage


def _loadXlsConverter():
    """Resolve the XLS→XLSX converter lazily (tests monkeypatch this seam)."""
    module = importlib.import_module("engines.libreoffice_engine")
    return module.convertXls


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "engines": list(ENGINES), "version": APP_VERSION}


@app.post("/parse")
def parse(request: ParseRequest) -> dict:
    if request.engine not in ENGINES:
        raise HTTPException(
            status_code=400,
            detail=f"unknown engine {request.engine!r}; expected one of {list(ENGINES)}",
        )

    options = request.options
    if not (50 <= int(options.dpi) <= 300):
        raise HTTPException(
            status_code=400, detail=f"dpi must be within [50, 300], got {options.dpi}"
        )
    if not request.pdf_b64:
        raise HTTPException(status_code=400, detail="pdf_b64 is empty")
    # 编码串长度闸门（兜底：Content-Length 缺失/撒谎时仍能拦住）。
    # 放在解码之前 —— 解码会再吃一份内存，超大 body 不该走到那一步。
    if len(request.pdf_b64) > MAX_ENCODED_REQUEST_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                "pdf_b64 exceeds the encoded size limit "
                f"{MAX_ENCODED_REQUEST_BYTES} bytes "
                f"(got {len(request.pdf_b64)})"
            ),
        )

    try:
        pdfBytes = base64.b64decode(request.pdf_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"pdf_b64 is not valid base64: {exc}")
    if not pdfBytes:
        raise HTTPException(status_code=400, detail="pdf_b64 decoded to empty bytes")
    if len(pdfBytes) > MAX_DECODED_PDF_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"decoded PDF exceeds {MAX_DECODED_PDF_BYTES} bytes "
                f"(got {len(pdfBytes)})"
            ),
        )

    try:
        parseFn = _loadEngineParse(request.engine)
        with _ENGINE_LOCK:
            result = parseFn(
                pdfBytes,
                clampDpi(options.dpi),
                lang=options.lang,
                tables=options.tables,
            )
    except InvalidPdfError as exc:
        # Only PDF parsing failures are caller errors; engine/model-init
        # ValueError must not be reported as "your PDF is bad".
        raise HTTPException(status_code=400, detail=f"invalid PDF: {exc}")
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("engine %s failed", request.engine)
        raise HTTPException(
            status_code=500,
            detail=f"{request.engine} parse failed: {type(exc).__name__}: {exc}",
        )

    return {
        "blocks": result.blocks,
        "images": result.images,
        "perPage": result.perPage,
        "engine": request.engine,
        "ms": result.ms,
        "warnings": result.warnings,
    }


def _decodeBase64Input(value: str, fieldName: str, maxDecodedBytes: int) -> bytes:
    """Shared base64 validation for the non-PDF endpoints.

    Mirrors the ``/parse`` checks: empty ⇒ 400, encoded over the request cap
    ⇒ 413 **before decoding**, invalid base64 ⇒ 400, decoded over the payload
    cap ⇒ 413.
    """
    if not value:
        raise HTTPException(status_code=400, detail=f"{fieldName} is empty")
    if len(value) > MAX_ENCODED_REQUEST_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"{fieldName} exceeds the encoded size limit "
                f"{MAX_ENCODED_REQUEST_BYTES} bytes (got {len(value)})"
            ),
        )
    try:
        decoded = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail=f"{fieldName} is not valid base64: {exc}"
        )
    if not decoded:
        raise HTTPException(
            status_code=400, detail=f"{fieldName} decoded to empty bytes"
        )
    if len(decoded) > maxDecodedBytes:
        raise HTTPException(
            status_code=413,
            detail=(
                "decoded payload exceeds "
                f"{maxDecodedBytes} bytes (got {len(decoded)})"
            ),
        )
    return decoded


@app.post("/ocr-image")
def ocrImage(request: OcrImageRequest) -> dict:
    """OCR one embedded picture; timeout is a budget outcome, not a 500."""
    imageBytes = _decodeBase64Input(
        request.image_b64, "image_b64", MAX_DECODED_PDF_BYTES
    )

    ocrFn = _loadImageOcr()
    timeoutS = getImageOcrTimeoutS()
    started = time.monotonic()

    def runOcr() -> str:
        # Same singleton pipeline as /parse: never call it concurrently.
        with _ENGINE_LOCK:
            return ocrFn(imageBytes, lang=request.lang)

    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ocr-image")
    try:
        text = pool.submit(runOcr).result(timeout=timeoutS)
    except FuturesTimeoutError:
        # The call keeps running in its thread (Python cannot kill threads);
        # it still holds _ENGINE_LOCK until it returns, which is the same
        # wedge behaviour /parse documents.  The caller gets a budget outcome.
        return {
            "text": "",
            "error": "timeout",
            "ms": int((time.monotonic() - started) * 1000),
        }
    except InvalidImageError as exc:
        raise HTTPException(status_code=400, detail=f"invalid image: {exc}")
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("image OCR failed")
        raise HTTPException(
            status_code=500,
            detail=f"image OCR failed: {type(exc).__name__}: {exc}",
        )
    finally:
        # Never wait: a timed-out OCR thread is deliberately abandoned.
        pool.shutdown(wait=False, cancel_futures=True)

    return {
        "text": text,
        "engine": "paddle",
        "ms": int((time.monotonic() - started) * 1000),
    }


@app.post("/convert-xls")
def convertXls(request: ConvertXlsRequest) -> dict:
    """Convert a BIFF8 workbook to XLSX with macro-free headless LibreOffice."""
    xlsBytes = _decodeBase64Input(
        request.xls_b64, "xls_b64", MAX_DECODED_XLS_BYTES
    )

    convertFn = _loadXlsConverter()
    timeoutS = getConvertTimeoutS()

    try:
        with _CONVERT_LOCK:
            xlsxBytes, warnings = convertFn(xlsBytes, timeoutS=timeoutS)
    except InvalidXlsError as exc:
        raise HTTPException(status_code=400, detail=f"invalid XLS: {exc}")
    except ConversionTimeoutError as exc:
        raise HTTPException(status_code=500, detail=f"conversion failed: {exc}")
    except ConverterUnavailableError as exc:
        raise HTTPException(
            status_code=500, detail=f"conversion unavailable: {exc}"
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("xls conversion failed")
        raise HTTPException(
            status_code=500,
            detail=f"xls conversion failed: {type(exc).__name__}: {exc}",
        )

    return {
        "xlsx_b64": base64.b64encode(xlsxBytes).decode("ascii"),
        "warnings": warnings,
    }
