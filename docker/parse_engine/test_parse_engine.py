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
    assert set(body) == {"blocks", "perPage", "engine", "ms", "warnings"}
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
