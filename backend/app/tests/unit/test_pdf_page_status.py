"""PDF 页状态单测（P0-03.T06 · V1.3 C01.04）。

覆盖四态（complete / partial / blank / failed）、静默丢页防护、重试页选取与
发布判据。
"""

from __future__ import annotations

from app.services.pdf_page_status import (
    PAGE_STATUS_BLANK,
    PAGE_STATUS_COMPLETE,
    PAGE_STATUS_FAILED,
    PAGE_STATUS_PARTIAL,
    classifyPages,
    isPublishable,
    selectRetryPages,
    summarize,
)


def _perPage() -> list[dict]:
    return [
        {"page": 1, "sourceMethod": "text_layer", "chars": 120, "ms": 0},
        {"page": 2, "sourceMethod": "engine_ocr", "chars": 80, "ms": 10},
        {"page": 3, "sourceMethod": "failed", "chars": 0, "ms": 20},
        {"page": 4, "sourceMethod": "text_layer", "chars": 60, "ms": 0},
    ]


def test_page_with_content_is_complete() -> None:
    """有内容且无失败区域 ⇒ complete。"""

    statuses = classifyPages(perPage=_perPage())

    byPage = {entry.pageNo: entry.status for entry in statuses}
    assert byPage[1] == PAGE_STATUS_COMPLETE
    assert byPage[2] == PAGE_STATUS_COMPLETE


def test_failed_region_makes_page_partial() -> None:
    """有内容但有区域 OCR 失败 ⇒ partial（缺字区域没补上）。"""

    statuses = classifyPages(perPage=_perPage(), failedRegionPages={4})

    byPage = {entry.pageNo: entry.status for entry in statuses}
    assert byPage[4] == PAGE_STATUS_PARTIAL


def test_blank_page_is_not_failure() -> None:
    """量测确认的空白页 ⇒ blank（不是 failed）。"""

    perPage = _perPage()
    statuses = classifyPages(perPage=perPage, blankPages={3})

    byPage = {entry.pageNo: entry.status for entry in statuses}
    assert byPage[3] == PAGE_STATUS_BLANK


def test_page_without_evidence_is_failed_not_silently_dropped() -> None:
    """**缺证据的页**必须记 failed（禁止静默丢页）。"""

    statuses = classifyPages(
        perPage=_perPage(), expectedPageCount=6
    )

    byPage = {entry.pageNo: entry.status for entry in statuses}
    assert byPage[5] == PAGE_STATUS_FAILED
    assert byPage[6] == PAGE_STATUS_FAILED
    assert len(statuses) == 6


def test_retry_pages_select_failed_and_partial() -> None:
    """重试页 = failed + partial。"""

    statuses = classifyPages(perPage=_perPage(), failedRegionPages={4})

    assert selectRetryPages(statuses) == [3, 4]


def test_failed_page_blocks_publish() -> None:
    """存在 failed 页 ⇒ **不可发布**（未通过候选不得发布）。"""

    statuses = classifyPages(perPage=_perPage())

    assert isPublishable(statuses) is False


def test_partial_page_does_not_block_publish_but_is_counted() -> None:
    """partial 页不阻断发布，但必须被统计出来。"""

    perPage = [
        {"page": 1, "sourceMethod": "text_layer", "chars": 120, "ms": 0},
        {"page": 4, "sourceMethod": "text_layer", "chars": 60, "ms": 0},
    ]
    statuses = classifyPages(perPage=perPage, failedRegionPages={4})

    assert isPublishable(statuses) is True
    assert summarize(statuses)[PAGE_STATUS_PARTIAL] == 1


def test_all_pages_ok_is_publishable() -> None:
    """全部页正常 ⇒ 可发布。"""

    perPage = [
        {"page": 1, "sourceMethod": "text_layer", "chars": 10, "ms": 0},
        {"page": 2, "sourceMethod": "engine_ocr", "chars": 10, "ms": 0},
    ]

    assert isPublishable(classifyPages(perPage=perPage)) is True
