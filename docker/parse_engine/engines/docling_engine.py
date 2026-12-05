"""Docling adapter (candidate A).

API mapping (docling 2.69.1):
- ``DocumentConverter(format_options={PDF: PdfFormatOption(PdfPipelineOptions)})``
- ``converter.convert(DocumentStream(name=..., stream=BytesIO(singlePagePdf)))``
- iterate ``result.document.iterate_items()``; ``TextItem`` ⇒ ``text`` block,
  ``TableItem.data.grid`` ⇒ ``tableData.rows/header`` (cells flagged
  ``column_header`` form the header row).
- ``images_scale = dpi / 72`` (Docling's scale is relative to PDF points);
  ``RapidOcrOptions`` is pinned so OCR models ship inside the rapidocr wheel
  (offline-safe) instead of auto-resolving to EasyOCR.
- bbox is normalized against ``DoclingDocument.pages[page_no].size``.

The converter and its pipelines are cached per DPI.  Models lazy-load on the
first ``convert`` (slow first request is expected); nothing here runs at import
time, so ``GET /health`` stays fast.
"""

from __future__ import annotations

import io

from engines.common import (
    EngineResult,
    blankPdfBytes,
    inferTableHeader,
    normalizeBbox,
    parsePagesWithBudget,
    tableBlock,
    textBlock,
)

# Cached per (dpi, tables) because both are baked into converter options.
_CONVERTERS: dict[tuple[int, bool], object] = {}
_WARMED: set[tuple[int, bool]] = set()


def _warmEngine(dpi: int, tables: bool) -> None:
    """Force weight loading once per (dpi, tables), outside the page timeout."""
    key = (dpi, tables)
    if key in _WARMED:
        return
    from docling.datamodel.base_models import DocumentStream

    converter = _getConverter(dpi, tables)
    converter.convert(
        DocumentStream(name="engine-warmup.pdf", stream=io.BytesIO(blankPdfBytes()))
    )
    _WARMED.add(key)


def _getConverter(dpi: int, tables: bool):
    key = (dpi, tables)
    converter = _CONVERTERS.get(key)
    if converter is not None:
        return converter

    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions()
    options.do_ocr = True
    options.do_table_structure = tables
    # Docling scale is relative to 72 dpi PDF points.
    options.images_scale = max(1.0, float(dpi) / 72.0)
    options.ocr_options = RapidOcrOptions()

    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )
    _CONVERTERS[key] = converter
    return converter


def _doclingBbox(item, document) -> list[float] | None:
    """Normalize the first provenance bbox against the page size."""
    prov = getattr(item, "prov", None)
    if not prov:
        return None
    first = prov[0]
    bbox = getattr(first, "bbox", None)
    page_no = getattr(first, "page_no", None)
    if bbox is None or page_no is None:
        return None
    page_item = document.pages.get(page_no)
    size = getattr(page_item, "size", None)
    if size is None:
        return None

    x0, x1 = bbox.l, bbox.r
    y0, y1 = bbox.t, bbox.b
    if str(getattr(bbox, "coord_origin", "TOPLEFT")).upper().endswith("BOTTOMLEFT"):
        y0 = size.height - bbox.t
        y1 = size.height - bbox.b
    return normalizeBbox(x0, y0, x1, y1, size.width, size.height)


def _tableDataFromDocling(tableItem) -> dict:
    """Map ``TableData.grid`` into ``{rows, header}``.

    Docling flags header cells with ``column_header``.  The first such row
    becomes ``header`` and is removed from ``rows``; when Docling found no
    header the full grid stays in ``rows`` and ``header`` is empty.
    """
    grid = tableItem.data.grid or []
    rows_text = [[str(cell.text or "").strip() for cell in row] for row in grid]

    header_index = None
    for index, row in enumerate(grid):
        if any(getattr(cell, "column_header", False) for cell in row):
            header_index = index
            break

    if header_index is None:
        return inferTableHeader(rows_text, [])
    return {
        "rows": [row for index, row in enumerate(rows_text) if index != header_index],
        "header": rows_text[header_index],
    }


def _tableText(tableData: dict) -> str:
    lines: list[str] = []
    if tableData.get("header"):
        lines.append(" | ".join(tableData["header"]))
    lines.extend(" | ".join(row) for row in tableData.get("rows", []))
    return "\n".join(lines)


def _parsePage(
    pageBytes: bytes, page: int, dpi: int, tables: bool
) -> tuple[list[dict], list[dict]]:
    from docling.datamodel.base_models import DocumentStream
    from docling_core.types.doc import DocItemLabel, TableItem, TextItem

    converter = _getConverter(dpi, tables)
    result = converter.convert(
        DocumentStream(name=f"page-{page}.pdf", stream=io.BytesIO(pageBytes))
    )
    document = result.document

    blocks: list[dict] = []
    section: str | None = None
    for item, _level in document.iterate_items():
        if isinstance(item, TextItem):
            text = str(item.text or "").strip()
            if not text:
                continue
            is_section_header = item.label == DocItemLabel.SECTION_HEADER
            if is_section_header:
                section = text
            blocks.append(
                textBlock(
                    text=text,
                    page=page,
                    sectionName=None if is_section_header else section,
                    bbox=_doclingBbox(item, document),
                )
            )
        elif isinstance(item, TableItem):
            table_data = _tableDataFromDocling(item)
            if not table_data["rows"] and not table_data["header"]:
                continue
            blocks.append(
                tableBlock(
                    text=_tableText(table_data),
                    page=page,
                    tableData=table_data,
                    sectionName=section,
                    bbox=_doclingBbox(item, document),
                )
            )
        # PictureItem and other floating items carry no text; skip them.

    # Docling does not crop images; return the tuple shape for contract parity.
    return blocks, []


def parse(
    pdfBytes: bytes,
    dpi: int,
    *,
    lang: str = "ch",
    tables: bool = True,
) -> EngineResult:
    """Parse a PDF with Docling, one page at a time under budget enforcement.

    ``lang`` is accepted for interface parity but is a documented no-op:
    Docling's RapidOCR models are bilingual (English + Chinese) and RapidOCR
    does not expose a language switch.  ``tables`` controls
    ``do_table_structure`` in the cached converter options.
    """
    del lang  # documented no-op; see docstring
    return parsePagesWithBudget(
        pdfBytes,
        dpi,
        lambda pageBytes, page, pageDpi: _parsePage(pageBytes, page, pageDpi, tables),
        warmupFn=lambda: _warmEngine(dpi, tables),
    )
