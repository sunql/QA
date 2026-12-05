"""Contract tests for the ``qa-parse-engine`` sidecar.

These tests deliberately run WITHOUT torch/docling/paddle installed: the
handlers resolve engine adapters through ``main._loadEngineParse`` and the
tests monkeypatch that seam with fake engines.  The fakes still drive the
**real** budget orchestrator in ``engines.common`` (page split, per-page
timeout, 600s document guard, 400-page truncation), so the guarantees the
worker depends on are actually exercised here.

Run via the backend venv (it has fastapi/httpx/pypdf; no extra installs):
    cd docker/parse_engine
    ../../backend/.venv/bin/python -m pytest test_parse_engine.py -q

The image does NOT install pytest, so tests are not run inside the container;
real-engine acceptance is the smoke test described in the task report.
"""

from __future__ import annotations

import base64
import io
import time

import main
import pytest
from engines import common
from fastapi.testclient import TestClient
from pypdf import PdfWriter


def _makePdf(pageCount: int) -> bytes:
    writer = PdfWriter()
    for _ in range(pageCount):
        writer.add_blank_page(width=595, height=842)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _b64(pdfBytes: bytes) -> str:
    return base64.b64encode(pdfBytes).decode("ascii")


def _fakeEngine(pageFn):
    """Build a fake adapter that uses the real per-page budget orchestrator."""

    def parse(pdfBytes, dpi, *, lang="ch", tables=True):
        del lang, tables
        return common.parsePagesWithBudget(pdfBytes, dpi, pageFn)

    return parse


def _installFake(monkeypatch, pageFn):
    calls = []

    fake = _fakeEngine(pageFn)

    def loader(name):
        calls.append(name)
        return fake

    monkeypatch.setattr(main, "_loadEngineParse", loader)
    return calls


def _defaultPageFn(pageBytes, page, dpi):
    del pageBytes, dpi
    blocks = [
        common.textBlock(
            f"text of page {page}", page, bbox=[0.1, 0.1, 0.5, 0.2]
        )
    ]
    if page == 2:
        blocks.append(
            common.tableBlock(
                "组 | 值\n甲 | 1",
                page,
                {"rows": [["甲", "1"]], "header": ["组", "值"]},
                bbox=[0.1, 0.3, 0.9, 0.5],
            )
        )
    return blocks


client = TestClient(main.app)


def test_health_does_not_load_an_engine(monkeypatch):
    def explodingLoader(name):
        raise AssertionError(f"health must not import engine {name}")

    monkeypatch.setattr(main, "_loadEngineParse", explodingLoader)

    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["engines"] == ["docling", "paddle"]


def test_parse_contract_shape_for_docling(monkeypatch):
    _installFake(monkeypatch, _defaultPageFn)

    response = client.post(
        "/parse",
        json={
            "pdf_b64": _b64(_makePdf(2)),
            "engine": "docling",
            "options": {"dpi": 150, "lang": "ch", "tables": True},
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"blocks", "images", "perPage", "engine", "ms", "warnings"}
    assert body["images"] == []
    assert body["engine"] == "docling"
    assert isinstance(body["ms"], int) and body["ms"] >= 0
    assert body["warnings"] == []

    assert len(body["perPage"]) == 2
    for entry in body["perPage"]:
        assert set(entry) == {"page", "sourceMethod", "chars", "ms"}
        assert entry["sourceMethod"] == "engine_ocr"

    textBlocks = [b for b in body["blocks"] if b["type"] == "text"]
    tableBlocks = [b for b in body["blocks"] if b["type"] == "table"]
    assert len(textBlocks) == 2
    assert len(tableBlocks) == 1

    for block in body["blocks"]:
        assert set(block) == {
            "type",
            "text",
            "page",
            "sectionName",
            "tableData",
            "bbox",
        }
    assert tableBlocks[0]["page"] == 2
    assert tableBlocks[0]["tableData"] == {
        "rows": [["甲", "1"]],
        "header": ["组", "值"],
    }
    assert tableBlocks[0]["bbox"] == [0.1, 0.3, 0.9, 0.5]
    assert [b["page"] for b in textBlocks] == [1, 2]


def test_parse_routes_to_paddle(monkeypatch):
    calls = _installFake(monkeypatch, _defaultPageFn)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(1)), "engine": "paddle"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["engine"] == "paddle"
    assert calls == ["paddle"]


def test_unknown_engine_is_400(monkeypatch):
    _installFake(monkeypatch, _defaultPageFn)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(1)), "engine": "mineru"},
    )

    assert response.status_code == 400
    assert "unknown engine" in response.json()["detail"]


@pytest.mark.parametrize(
    "body",
    [
        {"pdf_b64": "!!!not-base64!!!", "engine": "docling"},
        {"pdf_b64": "", "engine": "docling"},
        {
            "pdf_b64": _b64(_makePdf(1)),
            "engine": "docling",
            "options": {"dpi": 10},
        },
    ],
)
def test_bad_request_is_400(monkeypatch, body):
    _installFake(monkeypatch, _defaultPageFn)

    response = client.post("/parse", json=body)

    assert response.status_code == 400


def test_unreadable_pdf_is_400(monkeypatch):
    _installFake(monkeypatch, _defaultPageFn)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(b"definitely not a pdf"), "engine": "docling"},
    )

    assert response.status_code == 400
    assert "invalid PDF" in response.json()["detail"]


def test_engine_init_valueerror_is_500(monkeypatch):
    def parse(pdfBytes, dpi, *, lang="ch", tables=True):
        del pdfBytes, dpi, lang, tables
        raise ValueError("model init failed")

    monkeypatch.setattr(main, "_loadEngineParse", lambda name: parse)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(1)), "engine": "docling"},
    )

    # Engine/model-init failures must not be reported as caller's bad PDF.
    assert response.status_code == 500
    assert "model init failed" in response.json()["detail"]


def test_page_timeout_wedges_engine_and_skips_remaining(monkeypatch):
    monkeypatch.setenv("PARSE_PAGE_TIMEOUT_S", "0.1")
    monkeypatch.setenv("PARSE_DOC_TIMEOUT_S", "600")
    monkeypatch.setenv("PARSE_MAX_PAGES", "400")

    attempted: list[int] = []

    def pageFn(pageBytes, page, dpi):
        del pageBytes, dpi
        attempted.append(page)
        if page == 2:
            time.sleep(0.5)
        return [common.textBlock(f"page {page}", page)]

    _installFake(monkeypatch, pageFn)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(3)), "engine": "docling"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    perPage = {entry["page"]: entry for entry in body["perPage"]}
    assert perPage[1]["sourceMethod"] == "engine_ocr"
    assert perPage[2]["sourceMethod"] == "failed"
    # Wedged engine: page 3 is never attempted (no concurrent pipeline call).
    assert perPage[3]["sourceMethod"] == "failed"
    assert perPage[3]["ms"] == 0
    assert attempted == [1, 2]
    assert any("防并发损坏" in w for w in body["warnings"])


def test_document_timeout_marks_remaining_pages_failed(monkeypatch):
    attempted: list[int] = []

    def pageFn(pageBytes, page, dpi):
        del pageBytes, dpi
        attempted.append(page)
        return [common.textBlock(f"page {page}", page)]

    def parse(pdfBytes, dpi, *, lang="ch", tables=True):
        del lang, tables
        return common.parsePagesWithBudget(
            pdfBytes,
            dpi,
            pageFn,
            budgets=common.BudgetSettings(
                page_timeout_s=20, doc_timeout_s=0.1, max_pages=400
            ),
            # Consume the tiny document budget before the page loop starts.
            warmupFn=lambda: time.sleep(0.2),
        )

    monkeypatch.setattr(main, "_loadEngineParse", lambda name: parse)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(3)), "engine": "docling"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert all(entry["sourceMethod"] == "failed" for entry in body["perPage"])
    assert any("document timeout" in w for w in body["warnings"])
    assert attempted == []


def test_page_limit_truncates_and_warns(monkeypatch):
    monkeypatch.setenv("PARSE_MAX_PAGES", "2")

    attempted: list[int] = []

    def pageFn(pageBytes, page, dpi):
        del pageBytes, dpi
        attempted.append(page)
        return [common.textBlock(f"page {page}", page)]

    _installFake(monkeypatch, pageFn)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(3)), "engine": "docling"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert [entry["page"] for entry in body["perPage"]] == [1, 2]
    # Truncation happens at split time, so page 3 never reaches the engine.
    assert attempted == [1, 2]
    assert any("page limit 2 exceeded" in w for w in body["warnings"])


def test_empty_engine_page_is_failed_not_silent(monkeypatch):
    def pageFn(pageBytes, page, dpi):
        del pageBytes, dpi
        return [] if page == 1 else [common.textBlock(f"page {page}", page)]

    _installFake(monkeypatch, pageFn)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(2)), "engine": "docling"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["perPage"][0]["sourceMethod"] == "failed"
    assert body["perPage"][1]["sourceMethod"] == "engine_ocr"
    assert any("produced no blocks" in w for w in body["warnings"])


def test_engine_warmup_runs_once_before_pages(monkeypatch):
    events: list[tuple[str, int]] = []

    def parse(pdfBytes, dpi, *, lang="ch", tables=True):
        del dpi, lang, tables

        def pageFn(pageBytes, page, pageDpi):
            del pageBytes, pageDpi
            events.append(("page", page))
            return [common.textBlock(f"page {page}", page)]

        return common.parsePagesWithBudget(
            pdfBytes,
            150,
            pageFn,
            budgets=common.BudgetSettings(),
            warmupFn=lambda: events.append(("warmup", 0)),
        )

    monkeypatch.setattr(main, "_loadEngineParse", lambda name: parse)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(2)), "engine": "docling"},
    )

    assert response.status_code == 200, response.text
    assert events[0] == ("warmup", 0)
    assert events[1:] == [("page", 1), ("page", 2)]


def test_infer_table_header_from_label_row():
    data = common.inferTableHeader(
        [["批次", "品名", "数量（吨）"], ["1", "冷轧钢板", "40"]], []
    )

    assert data["header"] == ["批次", "品名", "数量（吨）"]
    assert data["rows"] == [["1", "冷轧钢板", "40"]]


def test_infer_table_header_keeps_numeric_first_row_as_data():
    rows = [["1", "40"], ["2", "20"]]

    data = common.inferTableHeader(rows, [])

    assert data["header"] == []
    assert data["rows"] == rows


def test_infer_table_header_respects_engine_header():
    data = common.inferTableHeader([["1", "40"]], ["批次", "数量"])

    assert data["header"] == ["批次", "数量"]
    assert data["rows"] == [["1", "40"]]


def test_infer_table_header_leaves_all_text_table_alone():
    rows = [["类别", "说明"], ["甲", "乙"]]

    data = common.inferTableHeader(rows, [])

    assert data["header"] == []
    assert data["rows"] == rows


def test_oversized_encoded_body_is_413(monkeypatch):
    """编码串超上限 ⇒ 413，且**不进引擎**（解码前就拒）。"""

    _installFake(monkeypatch, _defaultPageFn)
    # 把上限调到极小 ⇒ 正常 PDF 的 base64 也超限
    monkeypatch.setattr(main, "MAX_ENCODED_REQUEST_BYTES", 16)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(1)), "engine": "docling"},
    )

    assert response.status_code == 413
    assert "exceeds" in response.json()["detail"]


def test_content_length_over_cap_is_413_before_reading_body(monkeypatch):
    """Content-Length 超上限 ⇒ 413（body 不被读入，更不和解码）。"""

    _installFake(monkeypatch, _defaultPageFn)
    monkeypatch.setattr(main, "MAX_ENCODED_REQUEST_BYTES", 16)

    payload = _b64(_makePdf(1)).encode("ascii")
    response = client.post(
        "/parse",
        content=payload,
        headers={"content-type": "application/json", "content-length": str(len(payload))},
    )

    assert response.status_code == 413


def test_decoded_pdf_over_cap_is_413(monkeypatch):
    """解码后 PDF 超上限 ⇒ 413。"""

    _installFake(monkeypatch, _defaultPageFn)
    monkeypatch.setattr(main, "MAX_DECODED_PDF_BYTES", 8)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(1)), "engine": "docling"},
    )

    assert response.status_code == 413
    assert "decoded PDF exceeds" in response.json()["detail"]


# ===========================================================================
# /ocr-image —— 图片 OCR 契约（引擎缝被 monkeypatch，真预算编排不涉及）
# ===========================================================================


def _installFakeOcr(monkeypatch, ocrFn):
    """Replace the lazily-resolved image-OCR adapter with a fake."""

    monkeypatch.setattr(main, "_loadImageOcr", lambda: ocrFn)


def _pngBytes(width: int = 10, height: int = 6) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (255, 255, 255)).save(buffer, "PNG")
    return buffer.getvalue()


def test_ocr_image_contract_shape(monkeypatch):
    seen: dict = {}

    def fakeOcr(imageBytes, *, lang="ch"):
        seen["bytes"] = imageBytes
        seen["lang"] = lang
        return "识别文本"

    _installFakeOcr(monkeypatch, fakeOcr)

    response = client.post(
        "/ocr-image",
        json={"image_b64": _b64(_pngBytes()), "lang": "ch"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"text", "engine", "ms"}
    assert body["text"] == "识别文本"
    assert body["engine"] == "paddle"
    assert isinstance(body["ms"], int) and body["ms"] >= 0
    assert seen["lang"] == "ch"
    assert seen["bytes"].startswith(b"\x89PNG")


def test_ocr_image_empty_text_is_not_an_error(monkeypatch):
    """Blank image ⇒ 200 with empty text（worker 侧保留证据 + warning）。"""

    _installFakeOcr(monkeypatch, lambda imageBytes, *, lang="ch": "")

    response = client.post("/ocr-image", json={"image_b64": _b64(_pngBytes())})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["text"] == ""
    assert body["engine"] == "paddle"


@pytest.mark.parametrize(
    "body",
    [
        {"image_b64": "!!!not-base64!!!"},
        {"image_b64": ""},
    ],
)
def test_ocr_image_bad_request_is_400(monkeypatch, body):
    def explodingOcr(imageBytes, *, lang="ch"):
        raise AssertionError("invalid input must be rejected before the engine")

    _installFakeOcr(monkeypatch, explodingOcr)

    response = client.post("/ocr-image", json=body)

    assert response.status_code == 400


def test_ocr_image_timeout_is_budget_outcome_not_500(monkeypatch):
    monkeypatch.setenv("PARSE_IMAGE_OCR_TIMEOUT_S", "0.1")

    def slowOcr(imageBytes, *, lang="ch"):
        time.sleep(0.5)
        return "late text"

    _installFakeOcr(monkeypatch, slowOcr)

    response = client.post("/ocr-image", json={"image_b64": _b64(_pngBytes())})

    assert response.status_code == 200, response.text
    body = response.json()
    # timeout 契约：text 空 + error 标记，不含 engine（未产出可信结果）。
    assert set(body) == {"text", "error", "ms"}
    assert body["text"] == ""
    assert body["error"] == "timeout"
    assert isinstance(body["ms"], int) and body["ms"] >= 0


def test_ocr_image_undecodable_image_is_400(monkeypatch):
    from engines import common

    def badImage(imageBytes, *, lang="ch"):
        raise common.InvalidImageError("cannot identify image file")

    _installFakeOcr(monkeypatch, badImage)

    response = client.post("/ocr-image", json={"image_b64": _b64(b"not an image")})

    assert response.status_code == 400
    assert "invalid image" in response.json()["detail"]


def test_ocr_image_engine_failure_is_500(monkeypatch):
    def explodingOcr(imageBytes, *, lang="ch"):
        raise RuntimeError("paddle init failed")

    _installFakeOcr(monkeypatch, explodingOcr)

    response = client.post("/ocr-image", json={"image_b64": _b64(_pngBytes())})

    assert response.status_code == 500
    assert "paddle init failed" in response.json()["detail"]


def test_ocr_image_oversized_encoded_body_is_413(monkeypatch):
    _installFakeOcr(monkeypatch, lambda imageBytes, *, lang="ch": "text")
    monkeypatch.setattr(main, "MAX_ENCODED_REQUEST_BYTES", 16)

    response = client.post("/ocr-image", json={"image_b64": _b64(_pngBytes())})

    assert response.status_code == 413


def test_paddle_image_decoder_returns_bgr_array():
    """适配器只依赖 Pillow/numpy，不 import paddle（离线契约测试可跑）。"""
    from engines import paddle_engine

    array = paddle_engine._imageToBgr(_pngBytes(width=8, height=5))

    assert array.shape == (5, 8, 3)
    assert array.dtype.name == "uint8"


def test_paddle_image_decoder_rejects_non_image():
    from engines import common, paddle_engine

    with pytest.raises(common.InvalidImageError):
        paddle_engine._imageToBgr(b"not an image")


# ===========================================================================
# /convert-xls —— LibreOffice 转换契约（转换器缝被 monkeypatch）
# ===========================================================================


def _installFakeConverter(monkeypatch, convertFn):
    monkeypatch.setattr(main, "_loadXlsConverter", lambda: convertFn)


def test_convert_xls_contract_shape(monkeypatch):
    monkeypatch.setenv("PARSE_CONVERT_TIMEOUT_S", "300")
    xlsxBytes = b"PK\x03\x04fake xlsx"
    seen: dict = {}

    def fakeConvert(xlsBytes, *, timeoutS):
        seen["bytes"] = xlsBytes
        seen["timeoutS"] = timeoutS
        return xlsxBytes, []

    _installFakeConverter(monkeypatch, fakeConvert)

    response = client.post("/convert-xls", json={"xls_b64": _b64(b"fake xls")})

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"xlsx_b64", "warnings"}
    assert base64.b64decode(body["xlsx_b64"]) == xlsxBytes
    assert body["warnings"] == []
    assert seen["bytes"] == b"fake xls"
    assert seen["timeoutS"] == 300.0


def test_convert_xls_passes_through_converter_warnings(monkeypatch):
    def fakeConvert(xlsBytes, *, timeoutS):
        del xlsBytes, timeoutS
        return b"PK", ["workbook has no visible sheets"]

    _installFakeConverter(monkeypatch, fakeConvert)

    response = client.post("/convert-xls", json={"xls_b64": _b64(b"x")})

    assert response.status_code == 200, response.text
    assert response.json()["warnings"] == ["workbook has no visible sheets"]


@pytest.mark.parametrize(
    "body",
    [
        {"xls_b64": "!!!not-base64!!!"},
        {"xls_b64": ""},
    ],
)
def test_convert_xls_bad_request_is_400(monkeypatch, body):
    def explodingConvert(xlsBytes, *, timeoutS):
        raise AssertionError("invalid input must be rejected before conversion")

    _installFakeConverter(monkeypatch, explodingConvert)

    response = client.post("/convert-xls", json=body)

    assert response.status_code == 400


def test_convert_xls_rejects_non_workbook_bytes():
    """Garbage bytes must be rejected at the boundary, not fed to LibreOffice.

    LibreOffice re-interprets arbitrary text as delimited data and emits a
    bogus sheet, so the adapter validates the OLE2/ZIP signature first.
    """
    from engines import libreoffice_engine

    with pytest.raises(libreoffice_engine.InvalidXlsError):
        libreoffice_engine.convertXls(b"definitely not a workbook", timeoutS=1)


def test_convert_xls_corrupt_input_is_400(monkeypatch):
    from engines import libreoffice_engine

    def corruptConvert(xlsBytes, *, timeoutS):
        del xlsBytes, timeoutS
        raise libreoffice_engine.InvalidXlsError("no output produced")

    _installFakeConverter(monkeypatch, corruptConvert)

    response = client.post("/convert-xls", json={"xls_b64": _b64(b"corrupt")})

    assert response.status_code == 400
    assert "invalid XLS" in response.json()["detail"]


def test_convert_xls_timeout_is_500(monkeypatch):
    from engines import libreoffice_engine

    def timeoutConvert(xlsBytes, *, timeoutS):
        del xlsBytes, timeoutS
        raise libreoffice_engine.ConversionTimeoutError("exceeded 300s")

    _installFakeConverter(monkeypatch, timeoutConvert)

    response = client.post("/convert-xls", json={"xls_b64": _b64(b"big")})

    assert response.status_code == 500
    assert "exceeded 300s" in response.json()["detail"]


def test_convert_xls_libreoffice_missing_is_500(monkeypatch):
    from engines import libreoffice_engine

    def unavailableConvert(xlsBytes, *, timeoutS):
        del xlsBytes, timeoutS
        raise libreoffice_engine.ConverterUnavailableError("soffice not found")

    _installFakeConverter(monkeypatch, unavailableConvert)

    response = client.post("/convert-xls", json={"xls_b64": _b64(b"x")})

    assert response.status_code == 500


def test_convert_xls_oversized_encoded_body_is_413(monkeypatch):
    _installFakeConverter(
        monkeypatch, lambda xlsBytes, *, timeoutS: (b"PK", [])
    )
    monkeypatch.setattr(main, "MAX_ENCODED_REQUEST_BYTES", 16)

    response = client.post("/convert-xls", json={"xls_b64": _b64(b"x" * 8)})

    assert response.status_code == 413


def test_parse_collects_images_from_tuple_returning_page_fn(monkeypatch):
    """契约：``pageParseFn`` 可返回 ``(blocks, images)``（批 4b），images 一并返回。"""

    def pageFn(pageBytes, page, dpi):
        del pageBytes, dpi
        blocks = [common.textBlock(f"page {page}", page)]
        images = [
            {
                "page": page,
                "bbox": [0.1, 0.2, 0.5, 0.6],
                "label": "image",
                "image_b64": "aGVsbG8=",
            }
        ]
        return blocks, images

    _installFake(monkeypatch, pageFn)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(2)), "engine": "paddle"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert [image["page"] for image in body["images"]] == [1, 2]
    assert body["images"][0]["label"] == "image"


def test_image_only_page_is_not_failed(monkeypatch):
    """扫描页可能只有图片、无文本块；有 images 就不算 failed（批 4b）。"""

    def pageFn(pageBytes, page, dpi):
        del pageBytes, dpi
        return [], [{"page": page, "bbox": [0.0, 0.0, 1.0, 1.0],
                     "label": "image", "image_b64": "aGVsbG8="}]

    _installFake(monkeypatch, pageFn)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(1)), "engine": "paddle"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["perPage"][0]["sourceMethod"] == "engine_ocr"
    assert len(body["images"]) == 1


def test_crop_image_blocks_returns_png_for_each_image_bbox(monkeypatch):
    import numpy as np
    from engines import paddle_engine
    from PIL import Image

    page = np.full((200, 100, 3), 255, dtype=np.uint8)
    blocks = [
        {"label": "image", "bbox": [10, 20, 60, 80], "content": ""},
        {"label": "chart", "bbox": [50, 50, 90, 150], "content": ""},
        {"label": "text", "bbox": [0, 0, 10, 10], "content": "x"},
    ]
    images = paddle_engine._cropImageBlocks(page, blocks, width=100, height=200)
    assert len(images) == 2
    decoded = Image.open(io.BytesIO(base64.b64decode(images[0]["image_b64"])))
    assert decoded.size == (50, 60)
    assert images[0]["label"] == "image"


def test_crop_image_blocks_caps_images_per_page():
    import numpy as np
    from engines import paddle_engine

    many = [{"label": "image", "bbox": [0, 0, 10, 10], "content": ""}] * 40
    images = paddle_engine._cropImageBlocks(
        np.full((100, 100, 3), 255, dtype=np.uint8),
        many,
        width=100,
        height=100,
    )
    assert len(images) == paddle_engine.MAX_PAGE_IMAGES


def test_crop_image_blocks_skips_png_over_byte_limit(monkeypatch):
    """超过 ``MAX_IMAGE_BYTES`` 的裁剪不进入响应（批 4b 单张上限）。"""
    import numpy as np
    from engines import paddle_engine

    monkeypatch.setattr(paddle_engine, "MAX_IMAGE_BYTES", 1)
    images = paddle_engine._cropImageBlocks(
        np.full((100, 100, 3), 255, dtype=np.uint8),
        [{"label": "image", "bbox": [0, 0, 50, 50], "content": ""}],
        width=100,
        height=100,
    )
    assert images == []


def test_parse_page_crops_images_and_returns_tuple(monkeypatch):
    """接线用例：``_parsePage`` 必须实际调用 ``_cropImageBlocks``（删接线即红）。"""
    import numpy as np
    from engines import paddle_engine

    page = np.full((100, 200, 3), 255, dtype=np.uint8)
    parsing = [
        {"label": "image", "bbox": [10, 20, 60, 80], "content": ""},
        {"label": "chart", "bbox": [50, 50, 90, 150], "content": ""},
        {"label": "text", "bbox": [0, 0, 10, 10], "content": "正文"},
    ]

    class FakePipeline:
        def predict(self, *, input, use_table_orientation_classify):
            del input, use_table_orientation_classify
            return [{"parsing_res_list": parsing, "width": 200, "height": 100}]

    monkeypatch.setattr(paddle_engine, "_renderPage", lambda pageBytes, dpi: page)
    monkeypatch.setattr(
        paddle_engine, "_getPipeline", lambda lang, tables: FakePipeline()
    )

    blocks, images = paddle_engine._parsePage(b"x", 3, 72, "ch", True)

    # 2) image/chart 不进入文本块。
    assert [block["type"] for block in blocks] == ["text"]
    assert blocks[0]["text"] == "正文"

    # 3) 两条裁剪、页号回填、bbox 归一化（x0,y0,x1,y1）、PNG 编码。
    assert len(images) == 2
    assert all(image["page"] == 3 for image in images)
    assert images[0]["label"] == "image"
    assert images[0]["bbox"] == [0.05, 0.2, 0.3, 0.8]
    assert images[1]["label"] == "chart"
    assert images[1]["bbox"] == [0.25, 0.5, 0.45, 1.0]
    for image in images:
        assert base64.b64decode(image["image_b64"]).startswith(b"\x89PNG\r\n\x1a\n")


def test_docling_parse_page_annotation_is_tuple():
    """契约一致：docling ``_parsePage`` 也声明返回 ``(blocks, images)``。"""
    import typing

    from engines import docling_engine

    hints = typing.get_type_hints(docling_engine._parsePage)
    assert hints["return"] == tuple[list[dict], list[dict]]


def test_adapter_exception_marks_page_failed(monkeypatch):
    def pageFn(pageBytes, page, dpi):
        del pageBytes, dpi
        if page == 1:
            raise RuntimeError("boom")
        return [common.textBlock(f"page {page}", page)]

    _installFake(monkeypatch, pageFn)

    response = client.post(
        "/parse",
        json={"pdf_b64": _b64(_makePdf(2)), "engine": "docling"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["perPage"][0]["sourceMethod"] == "failed"
    assert any("RuntimeError: boom" in w for w in body["warnings"])
