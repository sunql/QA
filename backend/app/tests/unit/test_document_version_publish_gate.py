"""生效时间闸门纯函数（交付 3 缺项）。"""
from __future__ import annotations

from datetime import date

from app.services.document_version_publish_gate import (
    gatedVersionPublish,
    isVersionPublishDue,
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
