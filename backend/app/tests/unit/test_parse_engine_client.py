"""``parse_engine_client`` 单元测试：页子集裁剪、页号重映射、不可达归类。

Task 3 的交接点（Task 2 复审）：sidecar 收到的是**无文字层页的子集 PDF**，
它返回的 ``page`` / ``perPage[].page`` 是**子集内 1-based 序号**，客户端必须
重映射回**原 PDF 页号**，否则 pageHitRate 会把 OCR 页的证据指错页。

不启动真实 sidecar：httpx ``MockTransport`` 直接伪造 /parse 响应。
"""

from __future__ import annotations

import base64
import io
import json
import logging

import httpx
import pytest

from app.services.parse_engine_client import (
    EngineUnavailableError,
    OcrImageError,
    computeReadTimeoutS,
    convertXls,
    ocrImage,
    parsePages,
)

# ---------------------------------------------------------------------------
# 夹具：多页 PDF（每页一行文字）
# ---------------------------------------------------------------------------


def _makePdf(pageTexts: list[str]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for text in pageTexts:
        c.setFont("STSong-Light", 14)
        c.drawString(72, 720, text)
        c.showPage()
    c.save()
    return buf.getvalue()


def _pageTexts(pdfBytes: bytes) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(pdfBytes))
    return [(page.extract_text() or "").strip() for page in reader.pages]


# ---------------------------------------------------------------------------
# 页子集裁剪
# ---------------------------------------------------------------------------


def test_parse_pages_sends_only_requested_subset_and_remaps_page_numbers() -> None:
    """送 page 2/5 ⇒ 子集 PDF 只有 2 页；响应页 1/2 ⇒ 原页 2/5。"""

    pdf = _makePdf(["第一页", "第二页", "第三页", "第四页", "第五页"])
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        captured.update(body)
        subset = base64.b64decode(body["pdf_b64"])
        captured["subsetPages"] = _pageTexts(subset)
        return httpx.Response(
            200,
            json={
                "blocks": [
                    {"type": "text", "text": "OCR 第二页", "page": 1,
                     "sectionName": None, "tableData": None, "bbox": None},
                    {"type": "table", "text": "OCR 第五页表格", "page": 2,
                     "sectionName": "表", "tableData": {"rows": [["a"]], "header": []},
                     "bbox": [0.1, 0.2, 0.3, 0.4]},
                ],
                "perPage": [
                    {"page": 1, "sourceMethod": "engine_ocr", "chars": 6, "ms": 10},
                    {"page": 2, "sourceMethod": "engine_ocr", "chars": 8, "ms": 20},
                ],
                "engine": "docling",
                "ms": 30,
                "warnings": [],
            },
        )

    transport = httpx.MockTransport(handler)
    result = _run(
        parsePages(
            pdf,
            [2, 5],
            "docling",
            150,
            url="http://parse-engine:8100",
            pageTimeoutS=20,
            docTimeoutS=600,
            transport=transport,
        )
    )

    # 只裁剪出被请求的页，且内容与原件对应页一致
    assert captured["subsetPages"] == ["第二页", "第五页"]
    assert captured["engine"] == "docling"
    assert captured["options"] == {"dpi": 150}
    assert result.engine == "docling"
    # 子集页 1/2 → 原页 2/5
    assert [b["page"] for b in result.blocks] == [2, 5]
    assert [entry["page"] for entry in result.perPage] == [2, 5]
    # 结构字段必须原样保留（Task 4 的 B2 依赖 tableData/bbox）
    assert result.blocks[1]["tableData"] == {"rows": [["a"]], "header": []}
    assert result.blocks[1]["bbox"] == [0.1, 0.2, 0.3, 0.4]


def test_parse_pages_synthesizes_failed_for_missing_per_page_entry() -> None:
    """sidecar 漏报某页（如文档总时长截断）⇒ 客户端补 ``failed``，不冒充成功。"""

    pdf = _makePdf(["甲", "乙", "丙"])

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "blocks": [
                    {"type": "text", "text": "乙的 OCR", "page": 1,
                     "sectionName": None, "tableData": None, "bbox": None}
                ],
                "perPage": [
                    {"page": 1, "sourceMethod": "engine_ocr", "chars": 4, "ms": 5}
                ],
                "engine": "docling",
                "ms": 5,
                "warnings": ["doc timeout"],
            },
        )

    result = _run(
        parsePages(
            pdf,
            [2, 3],
            "docling",
            150,
            url="http://parse-engine:8100",
            pageTimeoutS=20,
            docTimeoutS=600,
            transport=httpx.MockTransport(handler),
        )
    )

    assert [b["page"] for b in result.blocks] == [2]
    assert [entry["page"] for entry in result.perPage] == [2, 3]
    assert result.perPage[0]["sourceMethod"] == "engine_ocr"
    assert result.perPage[1]["sourceMethod"] == "failed"
    assert result.perPage[1]["chars"] == 0


# ---------------------------------------------------------------------------
# 批 4b：/parse ``images`` 字段（旧 sidecar 无字段；坏条目丢弃不炸）
# ---------------------------------------------------------------------------


def test_parse_pages_missing_images_field_yields_empty_list() -> None:
    """旧 sidecar 无 ``images`` 字段 ⇒ 空列表（向后兼容，不 KeyError）。"""

    pdf = _makePdf(["甲"])

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "blocks": [],
                "perPage": [],
                "engine": "docling",
                "ms": 1,
                "warnings": [],
            },
        )

    result = _run(
        parsePages(
            pdf,
            [1],
            "docling",
            150,
            url="http://parse-engine:8100",
            pageTimeoutS=20,
            docTimeoutS=600,
            transport=httpx.MockTransport(handler),
        )
    )

    assert result.images == []


def test_parse_pages_images_not_list_raises_engine_unavailable() -> None:
    """``images`` 非 list ⇒ 协议形状非法 ⇒ EngineUnavailableError。"""

    pdf = _makePdf(["甲"])

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "blocks": [],
                "perPage": [],
                "images": "oops",
                "engine": "docling",
                "ms": 1,
                "warnings": [],
            },
        )

    with pytest.raises(EngineUnavailableError, match="images"):
        _run(
            parsePages(
                pdf,
                [1],
                "docling",
                150,
                url="http://parse-engine:8100",
                pageTimeoutS=20,
                docTimeoutS=600,
                transport=httpx.MockTransport(handler),
            )
        )


def test_parse_pages_images_remap_and_drop_malformed(caplog) -> None:
    """子集页→原页 remap；坏条目丢弃 + warning；畸形 bbox 置 None。"""

    pdf = _makePdf(["一", "二", "三", "四", "五"])
    b64 = base64.b64encode(b"fake-png").decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "blocks": [],
                "perPage": [],
                "images": [
                    # 合法：子集页 1/2 → 原页 2/5；bbox 归一为 float
                    {"page": 1, "bbox": [0.1, 0.2, 0.3, 0.4], "image_b64": b64},
                    {"page": 2, "bbox": None, "image_b64": b64},
                    # 合法但 bbox 畸形 ⇒ 整条保留、bbox 置 None
                    {"page": 1, "bbox": [0.1, 0.2], "image_b64": b64},
                    {"page": 1, "bbox": ["x", 0, 0, 0], "image_b64": b64},
                    # 非法条目 ⇒ 丢弃
                    "not-a-dict",
                    {"page": "1", "image_b64": b64},
                    {"page": True, "image_b64": b64},
                    {"page": 9, "image_b64": b64},
                    {"page": 1, "image_b64": 123},
                    {"page": 1, "image_b64": ""},
                ],
                "engine": "docling",
                "ms": 1,
                "warnings": [],
            },
        )

    with caplog.at_level(logging.WARNING):
        result = _run(
            parsePages(
                pdf,
                [2, 5],
                "docling",
                150,
                url="http://parse-engine:8100",
                pageTimeoutS=20,
                docTimeoutS=600,
                transport=httpx.MockTransport(handler),
            )
        )

    assert [image["page"] for image in result.images] == [2, 5, 2, 2]
    assert result.images[0]["bbox"] == [0.1, 0.2, 0.3, 0.4]
    assert result.images[1]["bbox"] is None
    assert result.images[2]["bbox"] is None
    assert result.images[3]["bbox"] is None

    messages = [record.message for record in caplog.records]
    assert any("not an object" in message for message in messages)
    assert any("not an int" in message for message in messages)
    assert any("not in the requested subset" in message for message in messages)
    assert any("image_b64" in message for message in messages)
    assert any("bbox" in message for message in messages)


# ---------------------------------------------------------------------------
# 不可达归类（worker 据此整档降级 pytesseract）
# ---------------------------------------------------------------------------


def test_connection_refused_raises_engine_unavailable() -> None:
    pdf = _makePdf(["页"])

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(EngineUnavailableError):
        _run(
            parsePages(
                pdf,
                [1],
                "docling",
                150,
                url="http://parse-engine:8100",
                pageTimeoutS=20,
                docTimeoutS=600,
                transport=httpx.MockTransport(handler),
            )
        )


def test_http_500_raises_engine_unavailable() -> None:
    pdf = _makePdf(["页"])

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"detail": "engine crashed"})

    with pytest.raises(EngineUnavailableError):
        _run(
            parsePages(
                pdf,
                [1],
                "docling",
                150,
                url="http://parse-engine:8100",
                pageTimeoutS=20,
                docTimeoutS=600,
                transport=httpx.MockTransport(handler),
            )
        )


def test_out_of_range_page_is_rejected_before_sending() -> None:
    pdf = _makePdf(["只有一页"])

    with pytest.raises(ValueError):
        _run(
            parsePages(
                pdf,
                [2],
                "docling",
                150,
                url="http://parse-engine:8100",
                pageTimeoutS=20,
                docTimeoutS=600,
                transport=httpx.MockTransport(lambda request: httpx.Response(200)),
            )
        )


# ---------------------------------------------------------------------------
# 读超时口径（终审 F2）：read 必须严格大于 sidecar 的整档预算
# ---------------------------------------------------------------------------


def test_read_timeout_exceeds_sidecar_document_budget() -> None:
    """客户端 read 超时 > sidecar 的 ``started + doc_timeout_s`` 预算。

    否则 sidecar 刚算完「已完成页 + 部分结果」就被客户端掐断 ⇒
    ReadTimeout ⇒ EngineUnavailableError ⇒ 整档重走 pytesseract，
    已完成页的成果全丢（spec 承诺的「已完成页照常返回」落空）。
    """

    pageTimeoutS = 20.0
    docTimeoutS = 600.0
    readTimeoutS = computeReadTimeoutS(
        pageTimeoutS=pageTimeoutS, docTimeoutS=docTimeoutS
    )

    # sidecar 的截止线（含 warmup 计入 + 响应体序列化余量）
    sidecarDeadline = docTimeoutS
    assert readTimeoutS > sidecarDeadline
    # 余量恰为一个单页预算（不多不少，避免无谓拉长失败等待）
    assert readTimeoutS == docTimeoutS + pageTimeoutS


def test_read_timeout_slack_scales_with_page_budget() -> None:
    """余量 = 单页预算：单页预算越大，客户端给的松弛越多。"""

    assert computeReadTimeoutS(pageTimeoutS=180.0, docTimeoutS=1200.0) == 1380.0
    assert computeReadTimeoutS(pageTimeoutS=0.1, docTimeoutS=0.2) == pytest.approx(0.3)


# ---------------------------------------------------------------------------
# /convert-xls（批 2b-iii-b 前置：worker BIFF8 接线）
#
# 契约（docker/parse_engine/main.py）：POST /convert-xls {"xls_b64"} →
# {"xlsx_b64", "warnings"}。不可达归类与 /parse 同一口径 ⇒
# EngineUnavailableError（worker 据此回退 legacy 路径，不判文档失败）。
# ---------------------------------------------------------------------------

_XLS_BYTES = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"fake-biff8-payload"
_XLSX_BYTES = b"PK\x03\x04" + b"fake-xlsx-payload"


def test_convert_xls_posts_b64_and_returns_decoded_xlsx_bytes() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        body = json.loads(request.content)
        captured["xls"] = base64.b64decode(body["xls_b64"])
        return httpx.Response(
            200,
            json={
                "xlsx_b64": base64.b64encode(_XLSX_BYTES).decode("ascii"),
                "warnings": ["font fallback: 宋体 -> Calibri"],
            },
        )

    result = _run(
        convertXls(
            _XLS_BYTES,
            url="http://parse-engine:8100",
            timeoutS=300,
            transport=httpx.MockTransport(handler),
        )
    )

    assert result == _XLSX_BYTES
    assert captured["path"] == "/convert-xls"
    assert captured["xls"] == _XLS_BYTES


def test_convert_xls_http_500_raises_engine_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"detail": "conversion failed"})

    with pytest.raises(EngineUnavailableError):
        _run(
            convertXls(
                _XLS_BYTES,
                url="http://parse-engine:8100",
                timeoutS=300,
                transport=httpx.MockTransport(handler),
            )
        )


def test_convert_xls_missing_xlsx_b64_raises_engine_unavailable() -> None:
    """协议形状非法（缺 xlsx_b64）⇒ EngineUnavailableError，不得 KeyError/None。"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"warnings": []})

    with pytest.raises(EngineUnavailableError):
        _run(
            convertXls(
                _XLS_BYTES,
                url="http://parse-engine:8100",
                timeoutS=300,
                transport=httpx.MockTransport(handler),
            )
        )


def test_convert_xls_invalid_base64_raises_engine_unavailable() -> None:
    """xlsx_b64 不是合法 base64 ⇒ EngineUnavailableError（协议形状非法）。"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"xlsx_b64": "!!!not-base64!!!"})

    with pytest.raises(EngineUnavailableError):
        _run(
            convertXls(
                _XLS_BYTES,
                url="http://parse-engine:8100",
                timeoutS=300,
                transport=httpx.MockTransport(handler),
            )
        )


def test_convert_xls_connection_refused_raises_engine_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(EngineUnavailableError):
        _run(
            convertXls(
                _XLS_BYTES,
                url="http://parse-engine:8100",
                timeoutS=300,
                transport=httpx.MockTransport(handler),
            )
        )


# ---------------------------------------------------------------------------
# /ocr-image（批 2b-iii-b Task 4：绘图媒体 OCR 接线）
#
# 契约（docker/parse_engine/main.py）：POST /ocr-image {"image_b64"} →
# {"text", "engine", "ms"} 或 {"text": "", "error": "timeout"}。
# 失败一律 EngineUnavailableError（调用方按 warning 非 fatal 处置）。
# ---------------------------------------------------------------------------

_PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"fake-png-payload"


def test_ocr_image_posts_b64_and_returns_text() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        body = json.loads(request.content)
        captured["image"] = base64.b64decode(body["image_b64"])
        return httpx.Response(200, json={"text": " 图1 NG ", "engine": "paddle", "ms": 12})

    result = _run(
        ocrImage(
            _PNG_BYTES,
            url="http://parse-engine:8100",
            timeoutS=20,
            transport=httpx.MockTransport(handler),
        )
    )

    assert result == "图1 NG"
    assert captured["path"] == "/ocr-image"
    assert captured["image"] == _PNG_BYTES


def test_ocr_image_engine_error_is_per_image_fault() -> None:
    """引擎侧失败（``error`` 非空，如 timeout）⇒ ``OcrImageError``（单图可跳过）。

    与连接级 ``EngineUnavailableError`` 区分：调用方可对它 continue，
    不因一张坏图中止后续媒体。
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": "", "error": "timeout"})

    with pytest.raises(OcrImageError):
        _run(
            ocrImage(
                _PNG_BYTES,
                url="http://parse-engine:8100",
                timeoutS=20,
                transport=httpx.MockTransport(handler),
            )
        )


def test_ocr_image_http_4xx_is_per_image_fault() -> None:
    """4xx/413（非法位图 / 过大）⇒ ``OcrImageError``（warn + continue）。"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(413, json={"detail": "image too large"})

    with pytest.raises(OcrImageError):
        _run(
            ocrImage(
                _PNG_BYTES,
                url="http://parse-engine:8100",
                timeoutS=20,
                transport=httpx.MockTransport(handler),
            )
        )


def test_ocr_image_http_500_raises_engine_unavailable() -> None:
    """5xx（sidecar 自身故障）⇒ 连接级不可达，调用方可熔断整批。"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"detail": "ocr failed"})

    with pytest.raises(EngineUnavailableError) as excinfo:
        _run(
            ocrImage(
                _PNG_BYTES,
                url="http://parse-engine:8100",
                timeoutS=20,
                transport=httpx.MockTransport(handler),
            )
        )
    assert not isinstance(excinfo.value, OcrImageError)


# ---------------------------------------------------------------------------
# 帮助函数：同步跑 async（本文件不需要 pytest-asyncio 的 fixture 语义）
# ---------------------------------------------------------------------------


def _run(coro):
    import asyncio

    return asyncio.run(coro)
