"""重试路径的**页级超时**注入（V1.4 C01.03）。

任务书：现有重试路径注入页级超时 ⇒ 单页（单区域）重试超时**不拖垮其他
区域的重试**；核对三点：

1. **已成功区域不重写**（成功区域绝不重发引擎）；
2. **失败区域可见**（重试后仍失败 ⇒ 显式 ``error``，页状态照常 ``partial``）；
3. **原始坐标不丢**（重试块 bbox 映射回**原页**归一化坐标）。
"""

from __future__ import annotations

import io
from typing import Any

from app.services.document_region_service import (
    RegionOcrOutcome,
    RegionOcrResult,
    RegionTarget,
    retryFailedRegions,
)
from app.services.pdf_region_router import RegionBox


class _RecordingEngine:
    """记录每次引擎调用的参数（模拟 sidecar）。"""

    def __init__(self, behaviors: list[Any]) -> None:
        #: 每个元素对应一次调用：``"ok"`` | ``"empty"`` | ``Exception``
        self.behaviors = behaviors
        self.calls: list[dict] = []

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
        **_kwargs: Any,
    ):
        from app.services.parse_engine_client import EnginePageResult

        self.calls.append(
            {
                "pageNumbers": list(pageNumbers),
                "pageTimeoutS": pageTimeoutS,
                "docTimeoutS": docTimeoutS,
            }
        )
        behavior = self.behaviors[len(self.calls) - 1]
        if isinstance(behavior, Exception):
            raise behavior
        if behavior == "empty":
            return EnginePageResult(
                blocks=[], perPage=[], engine="paddle", warnings=("mock timeout",)
            )
        blocks = [
            {
                "page": index,
                "text": f"OCR-{len(self.calls)}-{index}",
                "bbox": [0.05, 0.05, 0.9, 0.9],
                "type": "text",
            }
            for index in range(1, len(pageNumbers) + 1)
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
        RegionTarget(pageNo=2, box=RegionBox(0.0, 0.0, 0.3, 0.3)),
    ]


def _pdfBytes() -> bytes:
    """两页真实 PDF（区域裁剪要能跑 ⇒ 不能用假字节）。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.drawString(72, 700, "native text page one")
    pdf.showPage()
    pdf.drawString(72, 700, "native text page two")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _previous(failedIndexes: set[int]) -> RegionOcrResult:
    outcomes = []
    for index, target in enumerate(_targets()):
        outcomes.append(
            RegionOcrOutcome(
                pageNo=target.pageNo,
                box=target.box,
                blocks=(),
                error="region produced no blocks" if index in failedIndexes else None,
            )
        )
    return RegionOcrResult(outcomes=outcomes, warnings=(), engineUsed="paddle")


PAGE_TIMEOUT_S = 3
DOC_TIMEOUT_S = 600


async def test_retry_one_engine_call_per_failed_region_with_page_budget(
    monkeypatch: Any,
) -> None:
    """页级超时注入：每个失败区域**单独**一次引擎调用，预算 = 页级预算。"""

    engine = _RecordingEngine(["ok", "ok"])
    monkeypatch.setattr(
        "app.services.parse_engine_client.parsePages", engine.parsePages
    )

    retry = await retryFailedRegions(
        _pdfBytes(),
        _targets(),
        _previous(failedIndexes={0, 2}),
        engineUrl="http://engine:8100",
        engineName="paddle",
        dpi=150,
        pageTimeoutS=PAGE_TIMEOUT_S,
        docTimeoutS=DOC_TIMEOUT_S,
    )

    assert len(engine.calls) == 2, "每个失败区域各一次调用"
    assert all(
        call["docTimeoutS"] == PAGE_TIMEOUT_S for call in engine.calls
    ), "重试预算必须是**页级**（pageTimeoutS），不得沿用整档预算"
    # 成功区域（index 1）绝不出现在任何调用里：每次裁剪只含 1 页
    assert all(len(call["pageNumbers"]) == 1 for call in engine.calls)
    # 两次重试都成功 ⇒ 无 error
    assert all(outcome.error is None for outcome in retry.outcomes)


async def test_retry_failed_region_stays_visible_after_timeout(monkeypatch: Any) -> None:
    """重试后仍超时 ⇒ 显式 ``error``（失败区域可见），成功区域不重写。"""

    engine = _RecordingEngine(["empty", "ok"])
    monkeypatch.setattr(
        "app.services.parse_engine_client.parsePages", engine.parsePages
    )

    retry = await retryFailedRegions(
        _pdfBytes(),
        _targets(),
        _previous(failedIndexes={0, 1}),
        engineUrl="http://engine:8100",
        engineName="paddle",
        dpi=150,
        pageTimeoutS=PAGE_TIMEOUT_S,
        docTimeoutS=DOC_TIMEOUT_S,
    )

    assert len(retry.outcomes) == 2
    first = retry.outcomes[0]
    second = retry.outcomes[1]
    assert first.error, "重试仍超时的区域必须显式携带 error"
    assert first.blocks == (), "超时区域不得产出块"
    assert second.error is None and second.blocks, "重试成功的区域照常产出块"
    assert engine.calls[0]["docTimeoutS"] == PAGE_TIMEOUT_S


async def test_retry_engine_down_midway_degrades_per_region(monkeypatch: Any) -> None:
    """第一个区域重试时引擎不可达 ⇒ 该区域显式失败，**后续区域继续重试**。"""

    from app.services.parse_engine_client import EngineUnavailableError

    engine = _RecordingEngine(
        [EngineUnavailableError("sidecar request failed: connection refused"), "ok"]
    )
    monkeypatch.setattr(
        "app.services.parse_engine_client.parsePages", engine.parsePages
    )

    retry = await retryFailedRegions(
        _pdfBytes(),
        _targets(),
        _previous(failedIndexes={0, 1}),
        engineUrl="http://engine:8100",
        engineName="paddle",
        dpi=150,
        pageTimeoutS=PAGE_TIMEOUT_S,
        docTimeoutS=DOC_TIMEOUT_S,
    )

    assert len(engine.calls) == 2, "单区域不可达不得熔断其余区域的重试"
    assert retry.outcomes[0].error, "不可达区域的失败必须显式可见"
    assert retry.outcomes[1].error is None
    assert retry.warnings, "不可达要有 warning"


async def test_retry_blocks_keep_original_page_coordinates(monkeypatch: Any) -> None:
    """原始坐标不丢：重试块 bbox 映射回**原页**归一化坐标（落在目标框内）。"""

    engine = _RecordingEngine(["ok"])
    monkeypatch.setattr(
        "app.services.parse_engine_client.parsePages", engine.parsePages
    )

    retry = await retryFailedRegions(
        _pdfBytes(),
        _targets(),
        _previous(failedIndexes={2}),
        engineUrl="http://engine:8100",
        engineName="paddle",
        dpi=150,
        pageTimeoutS=PAGE_TIMEOUT_S,
        docTimeoutS=DOC_TIMEOUT_S,
    )

    assert len(retry.outcomes) == 1
    outcome = retry.outcomes[0]
    assert outcome.pageNo == 2
    assert outcome.blocks
    for block in outcome.blocks:
        assert block.page_number == 2, "块必须留在原页"
        assert block.bbox is not None
        x0, y0, x1, y1 = block.bbox
        targetBox = _targets()[2].box
        assert (
            targetBox.x0 - 0.01 <= x0 <= targetBox.x1 + 0.01
            and targetBox.y0 - 0.01 <= y0 <= targetBox.y1 + 0.01
        ), f"bbox 应落在原页目标框内：{block.bbox}"
