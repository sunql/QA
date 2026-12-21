"""关联有效期**写入口**的口径单测（V1.4 关系有效期缺口 · 纯函数，无 IO）。

覆盖写侧与读侧共用的**唯一**口径 `knowledge.relation_validity`：

1. **不传窗口** ⇒ 两列皆空 = 无期限约束 = 恒有效（= 存量行语义）；
2. **只给一端** ⇒ 无起点 / 无终点（合法）；
3. **窗口自洽**（终点晚于起点）⇒ 放行；
4. **终点早于起点** ⇒ 拒（422，不进 DB）；
5. **终点 == 起点** ⇒ **也拒**（与 DB CHECK ``ck_doc_rel_valid_range``
   的严格 ``>`` 同口径 ⇒ 避免「应用层放行 + DB 拒绝」⇒ 500）；
6. **naive 时刻** ⇒ 按 UTC 归一（不因缺时区炸）。

⚠️ 口径只有一份：读侧判定（``evaluateRelationValidity``）与写侧校验
（``prepareRelationValidityWindow``）都在 ``relation_validity`` 里 ⇒
本文件即该模块的**写侧**契约。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from app.domain.schemas import DocEntityRelationUpdate
from app.services.knowledge.relation_validity import prepareRelationValidityWindow

_FROM = datetime(2026, 1, 1, tzinfo=UTC)
_TO = datetime(2026, 12, 1, tzinfo=UTC)


def test_both_none_is_unbounded_and_valid() -> None:
    """两列皆空 ⇒ 无期限约束（= 恒有效 = 存量行语义）。"""
    window = prepareRelationValidityWindow(validFrom=None, validTo=None)
    assert window.isValid is True
    assert window.isUnbounded is True
    assert window.validFrom is None
    assert window.validTo is None
    assert window.reason is None


def test_only_start_is_valid_and_bounded() -> None:
    """只给起点 ⇒ 无终点（长期有效），合法且**有**期限约束。"""
    window = prepareRelationValidityWindow(validFrom=_FROM, validTo=None)
    assert window.isValid is True
    assert window.isUnbounded is False
    assert window.validFrom == _FROM
    assert window.validTo is None


def test_only_end_is_valid_and_bounded() -> None:
    """只给终点 ⇒ 无起点（立即生效），合法且**有**期限约束。"""
    window = prepareRelationValidityWindow(validFrom=None, validTo=_TO)
    assert window.isValid is True
    assert window.isUnbounded is False
    assert window.validTo == _TO


def test_ordered_window_is_valid() -> None:
    """终点晚于起点 ⇒ 放行。"""
    window = prepareRelationValidityWindow(validFrom=_FROM, validTo=_TO)
    assert window.isValid is True
    assert window.reason is None


def test_inverted_window_is_rejected() -> None:
    """终点早于起点 ⇒ 拒（写前拦住 ⇒ 422 而不是 DB CHECK 报出来的 500）。"""
    window = prepareRelationValidityWindow(validFrom=_TO, validTo=_FROM)
    assert window.isValid is False
    assert window.reason is not None and "晚于" in window.reason


def test_equal_bounds_are_rejected_like_db_check() -> None:
    """终点 == 起点 ⇒ **也拒**（DB CHECK 是严格 ``>`` ⇒ 必须同口径）。"""
    window = prepareRelationValidityWindow(validFrom=_FROM, validTo=_FROM)
    assert window.isValid is False
    assert window.reason is not None


def test_naive_datetime_is_normalized_to_utc() -> None:
    """naive 时刻按 UTC 归一（写 ``timestamptz`` 前统一处理）。"""
    window = prepareRelationValidityWindow(
        validFrom=datetime(2026, 1, 1), validTo=datetime(2026, 12, 1)
    )
    assert window.isValid is True
    assert window.validFrom == _FROM
    assert window.validTo == _TO
    assert window.validFrom.tzinfo is not None


def test_non_utc_offset_is_converted_to_utc() -> None:
    """带非 UTC 偏移的时刻 ⇒ 归一到 UTC（比较与落库同一口径）。"""
    offset = timezone(timedelta(hours=8))
    window = prepareRelationValidityWindow(
        validFrom=datetime(2026, 1, 1, 8, 0, tzinfo=offset),
        validTo=datetime(2026, 12, 1, 8, 0, tzinfo=offset),
    )
    assert window.isValid is True
    assert window.validFrom == _FROM
    assert window.validTo == _TO


def test_update_dto_distinguishes_absent_from_explicit_null() -> None:
    """更新 DTO：区分「没传」与「显式传 null」（null = 清空窗口）。"""
    absent = DocEntityRelationUpdate()
    explicitNull = DocEntityRelationUpdate(valid_to=None)
    assert absent.model_fields_set == set()
    assert explicitNull.model_fields_set == {"valid_to"}
    assert "valid_to" not in absent.model_dump(
        exclude_unset=True, exclude_none=True, exclude={"valid_from", "valid_to"}
    )
