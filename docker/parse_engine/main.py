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
         "perPage": [{"page": 1, "sourceMethod": "engine_ocr" | "failed",
                      "chars": 123, "ms": 456}],
         "engine": "docling", "ms": 789, "warnings": ["..."]}

``table_row`` expansion is not done here — Task 4 derives row-level blocks in
the worker from ``tableData`` so the sidecar remains engine-only.

Budgets are enforced inside the engine adapters (per-page 20s / document 600s /
400 pages); env keys mirror the worker config keys so both layers agree.
"""

from __future__ import annotations

import base64
import binascii
import importlib
import logging
import threading

from engines.common import InvalidPdfError, clampDpi, getDefaultDpi
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

APP_VERSION = "1.0"

ENGINES = ("docling", "paddle")
_ENGINE_MODULES = {
    "docling": "engines.docling_engine",
    "paddle": "engines.paddle_engine",
}

app = FastAPI(title="qa-parse-engine", version=APP_VERSION)

# Engine pipelines/models are not parallel-safe (and one process holds one set
# of weights), so serialize engine calls.  Uvicorn runs sync handlers in a
# threadpool; /health stays responsive because it never takes this lock.
_ENGINE_LOCK = threading.Lock()


class ParseOptions(BaseModel):
    dpi: int = Field(default_factory=getDefaultDpi)
    lang: str = "ch"
    tables: bool = True


class ParseRequest(BaseModel):
    pdf_b64: str
    engine: str = "docling"
    options: ParseOptions = Field(default_factory=ParseOptions)


def _loadEngineParse(name: str):
    """Resolve an adapter's ``parse`` function lazily.

    Tests monkeypatch this seam to supply fake engines; production imports the
    heavy module only when that engine is actually requested.
    """
    module = importlib.import_module(_ENGINE_MODULES[name])
    return module.parse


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

    try:
        pdfBytes = base64.b64decode(request.pdf_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"pdf_b64 is not valid base64: {exc}")
    if not pdfBytes:
        raise HTTPException(status_code=400, detail="pdf_b64 decoded to empty bytes")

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
        "perPage": result.perPage,
        "engine": request.engine,
        "ms": result.ms,
        "warnings": result.warnings,
    }
