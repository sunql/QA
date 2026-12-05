"""PaddleOCR PP-StructureV3 adapter (candidate B).

API mapping (paddleocr 3.7.0 / paddlex 3.7.0):
- ``PPStructureV3(lang=..., use_doc_orientation_classify=False, ...).predict(input=image)``
- one result dict per image: ``parsing_res_list`` holds ordered ``LayoutBlock``
  objects with ``.label`` / ``.content`` / ``.bbox``; ``width`` / ``height`` give
  the rendered page size used for bbox normalization.
- table blocks carry HTML in ``block.content``; it is parsed into
  ``{rows, header}`` (a ``<th>`` row becomes ``header``, otherwise the first row
  stays in ``rows`` and ``header`` is empty).
- PDF pages are rendered by us (pypdfium2 at ``dpi``) and passed as a BGR numpy
  array, so the requested DPI is honored instead of paddlex's fixed 2.0 zoom.

Pipelines cache per ``(lang, tables)`` and load models on first construction.
Nothing heavy runs at import time; ``GET /health`` must not initialize Paddle.
"""

from __future__ import annotations

from engines.common import (
    EngineResult,
    InvalidImageError,
    inferTableHeader,
    normalizeBbox,
    parsePagesWithBudget,
    tableBlock,
    textBlock,
)

# Labels that carry no text we can persist; images and charts are cropped out
# as image objects instead (batch 4b).
_IMAGE_LABELS = {"image", "chart"}
_SKIP_LABELS = _IMAGE_LABELS

#: 每页最多裁剪的图片数（防止图表密集页把响应撑爆）。
MAX_PAGE_IMAGES = 30
#: 单张裁剪 PNG 的字节上限；超限的块跳过（不截图）。
MAX_IMAGE_BYTES = 2 * 1024 * 1024

_TABLE_LABEL = "table"
_SECTION_LABELS = {"doc_title", "paragraph_title"}

_PIPELINES: dict[tuple[str, bool], object] = {}
_WARMED: set[tuple[str, bool]] = set()


def _warmEngine(lang: str, tables: bool) -> None:
    """Force model loading once per (lang, tables), outside the page timeout."""
    key = (lang, tables)
    if key in _WARMED:
        return
    import numpy as np

    pipeline = _getPipeline(lang, tables)
    pipeline.predict(
        input=np.full((842, 595, 3), 255, dtype=np.uint8),
        use_table_orientation_classify=False,
    )
    _WARMED.add(key)


def _getPipeline(lang: str, tables: bool):
    key = (lang, tables)
    pipeline = _PIPELINES.get(key)
    if pipeline is not None:
        return pipeline

    from paddleocr import PPStructureV3

    pipeline = PPStructureV3(
        lang=lang,
        # Every optional stage costs a model download + runtime; the duel only
        # measures layout/OCR/table, so pin the rest off.
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        use_seal_recognition=False,
        use_table_recognition=tables,
        use_formula_recognition=False,
        use_chart_recognition=False,
        use_region_detection=False,
    )
    _PIPELINES[key] = pipeline
    return pipeline


def _renderPage(pageBytes: bytes, dpi: int):
    """Render a single-page PDF to a BGR numpy array at the requested DPI."""
    import numpy as np
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(pageBytes)
    try:
        page = document[0]
        try:
            image = page.render(scale=float(dpi) / 72.0).to_pil()
        finally:
            page.close()
    finally:
        document.close()

    rgb = np.asarray(image.convert("RGB"))
    # PaddleX image pipelines consume cv2-style BGR arrays.
    return np.ascontiguousarray(rgb[:, :, ::-1])


def _imageToBgr(imageBytes: bytes):
    """Decode arbitrary bitmap bytes (PNG/JPEG/…) into a BGR numpy array.

    Deliberately does not import paddle: the decode step is Pillow-only, so
    the offline contract tests can exercise the 400 classification without the
    heavy engine installed.  Undecodable bytes raise
    :class:`InvalidImageError` (caller error ⇒ HTTP 400).
    """
    import io

    import numpy as np
    from PIL import Image

    try:
        image = Image.open(io.BytesIO(imageBytes))
        image.load()
    except (
        Image.UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError,
        ValueError,
    ) as exc:
        raise InvalidImageError(f"cannot decode image: {exc}") from exc

    rgb = np.asarray(image.convert("RGB"))
    return np.ascontiguousarray(rgb[:, :, ::-1])


def _tableDataFromHtml(html: str) -> dict | None:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html or "", "html.parser")
    table = soup.find("table")
    if table is None:
        return None

    rows_text: list[list[str]] = []
    header: list[str] = []
    for row_index, row in enumerate(table.find_all("tr")):
        cells = row.find_all(["td", "th"])
        if not cells:
            continue
        texts = [" ".join(cell.get_text(" ", strip=True).split()) for cell in cells]
        if row_index == 0 and any(cell.name == "th" for cell in cells):
            header = texts
            continue
        rows_text.append(texts)

    if not rows_text and not header:
        return None
    return inferTableHeader(rows_text, header)


def _htmlPlainText(html: str) -> str:
    from bs4 import BeautifulSoup

    return " ".join(BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True).split())


def _blockField(block, name: str, default=None):
    """LayoutBlock exposes attributes; be tolerant of dict-shaped results."""
    value = getattr(block, name, None)
    if value is None and isinstance(block, dict):
        value = block.get(name, default)
    return value if value is not None else default


def _cropImageBlocks(
    pageBgr, blocks: list[dict], *, width: float, height: float
) -> list[dict]:
    """裁剪 image/chart 版面块为 PNG（批 4b）。

    ``pageBgr`` 是 ``_renderPage`` 返回的 BGR numpy 数组。bbox 是渲染像素坐标，
    clamp 到页内并归一化到 ``0..1``；每页最多 :data:`MAX_PAGE_IMAGES` 张、
    单张编码后不超过 :data:`MAX_IMAGE_BYTES`。``page`` 由调用方回填。
    """
    import base64
    import io

    from PIL import Image

    crops: list[dict] = []
    if width <= 0 or height <= 0:
        return crops
    maxX = min(float(width), float(pageBgr.shape[1]))
    maxY = min(float(height), float(pageBgr.shape[0]))
    rgb = pageBgr[:, :, ::-1]
    for block in blocks:
        if len(crops) >= MAX_PAGE_IMAGES:
            break
        label = str(_blockField(block, "label", "") or "")
        if label not in _IMAGE_LABELS:
            continue
        bbox = _blockField(block, "bbox", None)
        # ``bbox`` may be a numpy array; never rely on its truthiness.
        if bbox is None or len(bbox) != 4:
            continue
        x0, y0, x1, y1 = (float(v) for v in bbox)
        left, right = sorted((max(0.0, min(maxX, x0)), max(0.0, min(maxX, x1))))
        top, bottom = sorted((max(0.0, min(maxY, y0)), max(0.0, min(maxY, y1))))
        if right - left < 2 or bottom - top < 2:
            continue
        crop = Image.fromarray(rgb[int(top):int(bottom), int(left):int(right)])
        buffer = io.BytesIO()
        crop.save(buffer, format="PNG")
        data = buffer.getvalue()
        if len(data) > MAX_IMAGE_BYTES:
            continue
        crops.append(
            {
                "page": None,  # filled in by the caller
                "bbox": [left / width, top / height, right / width, bottom / height],
                "label": label,
                "image_b64": base64.b64encode(data).decode("ascii"),
            }
        )
    return crops


def _parsePage(
    pageBytes: bytes, page: int, dpi: int, lang: str, tables: bool
) -> tuple[list[dict], list[dict]]:
    image = _renderPage(pageBytes, dpi)
    pipeline = _getPipeline(lang, tables)
    outputs = pipeline.predict(input=image, use_table_orientation_classify=False)
    if not outputs:
        return [], []

    result = outputs[0]
    try:
        parsing = result["parsing_res_list"]
    except (KeyError, TypeError):
        parsing = getattr(result, "parsing_res_list", None) or []
    width = float(getattr(result, "width", 0) or image.shape[1])
    height = float(getattr(result, "height", 0) or image.shape[0])

    rawBlocks = list(parsing)
    images = _cropImageBlocks(image, rawBlocks, width=width, height=height)
    for item in images:
        item["page"] = page

    blocks: list[dict] = []
    section: str | None = None
    for block in rawBlocks:
        label = str(_blockField(block, "label", "") or "")
        if label in _SKIP_LABELS:
            continue

        bbox_px = _blockField(block, "bbox", None)
        bbox = (
            normalizeBbox(bbox_px[0], bbox_px[1], bbox_px[2], bbox_px[3], width, height)
            if bbox_px and len(bbox_px) == 4
            else None
        )
        content = str(_blockField(block, "content", "") or "")
        if not content.strip() and label != _TABLE_LABEL:
            continue

        if label == _TABLE_LABEL:
            table_data = _tableDataFromHtml(content)
            if table_data is None:
                plain = _htmlPlainText(content)
                if plain:
                    blocks.append(textBlock(plain, page, section, bbox))
                continue
            lines: list[str] = []
            if table_data["header"]:
                lines.append(" | ".join(table_data["header"]))
            lines.extend(" | ".join(row) for row in table_data["rows"])
            blocks.append(
                tableBlock(
                    text="\n".join(lines),
                    page=page,
                    tableData=table_data,
                    sectionName=section,
                    bbox=bbox,
                )
            )
            continue

        text = content.strip()
        if not text:
            continue
        if label in _SECTION_LABELS:
            section = text
        blocks.append(
            textBlock(
                text=text,
                page=page,
                sectionName=None if label in _SECTION_LABELS else section,
                bbox=bbox,
            )
        )

    return blocks, images


def parse(
    pdfBytes: bytes,
    dpi: int,
    *,
    lang: str = "ch",
    tables: bool = True,
) -> EngineResult:
    """Parse a PDF with PP-StructureV3, one page at a time under budget rules."""
    return parsePagesWithBudget(
        pdfBytes,
        dpi,
        lambda pageBytes, page, pageDpi: _parsePage(
            pageBytes, page, pageDpi, lang, tables
        ),
        warmupFn=lambda: _warmEngine(lang, tables),
    )


def ocrImage(imageBytes: bytes, *, lang: str = "ch") -> str:
    """OCR a single bitmap (embedded Excel picture) with the already-loaded pipeline.

    Paddle was chosen over tesseract for the sidecar because PaddleX's PP-
    StructureV3 models are already baked into the image and warmed at build
    time (``download_models.py``); tesseract is not installed in this image
    (it lives in the *backend* base image for the PDF fallback path).  Adding a
    second OCR stack just for images would cost another model layer and an
    offline-install story for no accuracy gain on the same Chinese text.

    ``tables=True`` reuses the same cached pipeline as ``/parse`` instead of
    loading a second set of weights; the table stage is a no-op for a plain
    text picture and table pictures degrade to plain text via ``_htmlPlainText``.
    Text-less images legitimately return ``""`` (the worker keeps the evidence
    row and records a warning there).
    """
    image = _imageToBgr(imageBytes)
    pipeline = _getPipeline(lang, True)
    outputs = pipeline.predict(input=image, use_table_orientation_classify=False)
    if not outputs:
        return ""

    result = outputs[0]
    try:
        parsing = result["parsing_res_list"]
    except (KeyError, TypeError):
        parsing = getattr(result, "parsing_res_list", None) or []

    texts: list[str] = []
    for block in parsing:
        label = str(_blockField(block, "label", "") or "")
        if label in _SKIP_LABELS:
            continue
        content = str(_blockField(block, "content", "") or "")
        if label == _TABLE_LABEL:
            plain = _htmlPlainText(content)
            if plain:
                texts.append(plain)
            continue
        if content.strip():
            texts.append(content.strip())
    return "\n".join(texts)
