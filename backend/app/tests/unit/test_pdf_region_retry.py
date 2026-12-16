"""区域 OCR **单页重试**单测（P0-03.T06 · V1.3 C01.04）。

判据：重试粒度是 **(页号, 区域框)**；已成功的区域**不重跑** ⇒ 成功块
**不重复**。
"""

from __future__ import annotations

from typing import Any

from app.services.document_region_service import (
    RegionOcrOutcome,
    RegionOcrResult,
    RegionTarget,
    retryFailedRegions,
)
from app.services.pdf_region_router import RegionBox


class _RecordingEngine:
    """记录每次引擎调用收到哪些区域（模拟 sidecar）。"""

    def __init__(self, failFirstCall: bool) -> None:
        self.calls: list[list[tuple[int, tuple[float, float, float, float]]]] = []
        self.failFirstCall = failFirstCall

    async def parsePages(  # type: ignore[no-untyped-def]
        self,
        pdfBytes: bytes,
        pageNumbers: list[int],
        engineName: str,
        dpi: int,
        *,
        url: str,
        pageTimeoutS: float,
        docTimeoutS: float,
    ):
        from app.services.parse_engine_client import EnginePageResult

        cropPages = len(pageNumbers)
        self.calls.append([])
        if self.failFirstCall and len(self.calls) == 1:
            return EnginePageResult(
                blocks=[],
                perPage=[],
                engine="paddle",
                warnings=("mock engine failure",),
            )
        blocks = [
            {
                "page": index,
                "text": f"OCR-{index}",
                "bbox": [0.1, 0.1, 0.9, 0.9],
                "type": "text",
            }
            for index in range(1, cropPages + 1)
        ]
        return EnginePageResult(
            blocks=blocks,
            perPage=[
                {"page": block["page"], "sourceMethod": "engine_ocr", "chars": 5, "ms": 1}
                for block in blocks
            ],
            engine="paddle",
            warnings=(),
        )


def _targets() -> list[RegionTarget]:
    return [
        RegionTarget(pageNo=1, box=RegionBox(0.0, 0.0, 0.4, 0.4)),
        RegionTarget(pageNo=1, box=RegionBox(0.5, 0.5, 0.9, 0.9)),
    ]


def _pdfBytes() -> bytes:
    """一张真实 PDF（区域裁剪要能跑 ⇒ 不能用假字节）。"""

    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.drawString(72, 700, "native text")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _previous(failedIndexes: set[int]) -> RegionOcrResult:
    outcomes = []
    for index, _target in enumerate(_targets()):
        outcomes.append(
            RegionOcrOutcome(
                pageNo=1,
                box=_targets()[index].box,
                blocks=() if index in failedIndexes else (),
                error="region produced no blocks" if index in failedIndexes else None,
            )
        )
    return RegionOcrResult(outcomes=outcomes, warnings=(), engineUsed="paddle")


async def test_retry_only_reruns_failed_regions(monkeypatch: Any) -> None:
    """只有失败区域被重试（成功的区域不重跑 ⇒ 不重复计费/不重复块）。"""

    engine = _RecordingEngine(failFirstCall=False)
    monkeypatch.setattr(
        "app.services.parse_engine_client.parsePages", engine.parsePages
    )

    retry = await retryFailedRegions(
        _pdfBytes(),
        _targets(),
        _previous(failedIndexes={1}),
        engineUrl="http://engine:8100",
        engineName="paddle",
        dpi=150,
        pageTimeoutS=20,
        docTimeoutS=600,
    )

    assert len(engine.calls) == 1, "只应调用一次引擎（重试）"
    assert len(retry.outcomes) == 1, "只重试失败的区域"
    assert retry.outcomes[0].box == RegionBox(0.5, 0.5, 0.9, 0.9)
    assert retry.outcomes[0].error is None
    assert retry.outcomes[0].blocks, "重试成功应有块"


async def test_retry_is_skipped_when_nothing_failed(monkeypatch: Any) -> None:
    """没有失败区域 ⇒ **不调用引擎**（成功块绝不重复）。"""

    engine = _RecordingEngine(failFirstCall=False)
    monkeypatch.setattr(
        "app.services.parse_engine_client.parsePages", engine.parsePages
    )

    retry = await retryFailedRegions(
        _pdfBytes(),
        _targets(),
        _previous(failedIndexes=set()),
        engineUrl="http://engine:8100",
        engineName="paddle",
        dpi=150,
        pageTimeoutS=20,
        docTimeoutS=600,
    )

    assert engine.calls == [], "无失败区域时不得调用引擎"
    assert retry.outcomes == []


async def test_engine_unavailable_keeps_previous_blocks(monkeypatch: Any) -> None:
    """重试时引擎不可达 ⇒ 返回空结果（**不覆盖**既有成功块）。"""

    from app.services.parse_engine_client import EngineUnavailableError

    async def _boom(*args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        raise EngineUnavailableError("engine down")

    monkeypatch.setattr("app.services.parse_engine_client.parsePages", _boom)

    retry = await retryFailedRegions(
        _pdfBytes(),
        _targets(),
        _previous(failedIndexes={0}),
        engineUrl="http://engine:8100",
        engineName="paddle",
        dpi=150,
        pageTimeoutS=20,
        docTimeoutS=600,
    )

    assert retry.blocks == []
    assert retry.warnings
