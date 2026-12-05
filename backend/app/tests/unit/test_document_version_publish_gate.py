"""生效时间闸门纯函数（交付 3 缺项）。"""
from __future__ import annotations

from datetime import date

from app.services.document_version_publish_gate import (
    gatedVersionPublish,
    isVersionPublishDue,
    shouldDeferPublish,
)

TODAY = date(2026, 12, 5)


def test_none_effective_is_due() -> None:
    assert isVersionPublishDue(None, today=TODAY) is True


def test_past_and_today_are_due() -> None:
    assert isVersionPublishDue(date(2026, 12, 1), today=TODAY) is True
    assert isVersionPublishDue(TODAY, today=TODAY) is True


def test_future_is_not_due() -> None:
    assert isVersionPublishDue(date(2026, 12, 20), today=TODAY) is False


def _pendingSnapshot(effectiveAt: date | None) -> dict:
    return {
        "version_id": 7,
        "version_status": "PENDING",
        "version_label": "v2.0",
        "source_url": "s3://b",
        "version_sha256": "b" * 64,
        "version_effective_at": effectiveAt,
        "version_mime_type": "text/plain",
        "version_file_size": 3,
    }


def test_defer_only_for_pending_future_version() -> None:
    """只有 PENDING + 未来才延后；非 PENDING 版本不受 effective_at 闸门约束。"""
    future = date(2026, 12, 20)
    assert shouldDeferPublish(_pendingSnapshot(future), today=TODAY) is True
    assert shouldDeferPublish(_pendingSnapshot(TODAY), today=TODAY) is False
    assert shouldDeferPublish(_pendingSnapshot(None), today=TODAY) is False


def test_published_future_version_is_not_deferred() -> None:
    """PUBLISHED + 未来（legacy 同步/ARCHIVE_ONLY 可达）⇒ 不延后，照常写 v1/切指针。"""
    snapshot = {**_pendingSnapshot(date(2026, 12, 20)), "version_status": "PUBLISHED"}
    assert shouldDeferPublish(snapshot, today=TODAY) is False


def test_no_version_row_future_effective_is_not_deferred() -> None:
    """无版本行（存量目录）⇒ 不延后（effective_at 来自版本行，缺失即无闸门）。"""
    snapshot = {**_pendingSnapshot(date(2026, 12, 20)), "version_status": None}
    assert shouldDeferPublish(snapshot, today=TODAY) is False


def test_gated_version_publish_returns_none_when_not_due() -> None:
    from datetime import timedelta

    future = date.today() + timedelta(days=10)
    assert gatedVersionPublish(_pendingSnapshot(future)) is None


def test_gated_version_publish_returns_publish_dict_when_due() -> None:
    from datetime import timedelta

    past = date.today() - timedelta(days=1)
    result = gatedVersionPublish(_pendingSnapshot(past))
    assert result is not None and result["version_id"] == 7


def test_gated_version_publish_explicit_not_due_overrides_clock() -> None:
    """显式 publishDue=False ⇒ 即使 effective_at 是今天也返回 None（只算一次）。"""
    today = date.today()
    assert gatedVersionPublish(_pendingSnapshot(today), publishDue=False) is None


def test_gated_version_publish_explicit_due_overrides_clock() -> None:
    """显式 publishDue=True ⇒ 即使 effective_at 在未来也返回发布参数。"""
    from datetime import timedelta

    future = date.today() + timedelta(days=10)
    result = gatedVersionPublish(_pendingSnapshot(future), publishDue=True)
    assert result is not None and result["version_id"] == 7
