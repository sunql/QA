"""Engine adapters for ``qa-parse-engine``.

Each adapter exposes ``parse(pdfBytes: bytes, dpi: int, *, lang: str, tables: bool)``
and returns :class:`engines.common.EngineResult`.  The two-argument form
``parse(pdfBytes, dpi)`` is supported with defaults, which is the shared
interface the worker/client contract documents.

Heavy imports (torch/docling/paddle) are deliberately performed *inside* the
functions: importing this package or calling ``GET /health`` must never load
models or initialize an engine.
"""
