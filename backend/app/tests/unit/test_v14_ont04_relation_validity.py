"""ONT-04 关系有效期窗口的**判定口径**单测（0225 · 纯函数，无 IO）。

覆盖五种情形 + 边界：

1. **无期限**（存量行语义）：两列皆空 ⇒ 恒有效；
2. **已过期**：``valid_to < now``；
3. **尚未生效**：``valid_from > now``；
4. **有效期内**：起止都在窗口内；
5. **候选不参与正式判断**：候选表**不在**本模块口径内（候选由
   ``relation_access`` 的未决候选过滤负责）⇒ 本模块只管**生效行**的窗口。

⚠️ 边界（右闭）被**钉死**：``valid_to == now`` 仍算有效。
若 D02/D03 决定改成右开（与文档级 / P1-05 草案一致）⇒ 改
``relation_validity.VALIDITY_END_IS_INCLUSIVE`` 一个常量 + 本文件的用例。
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from app.domain.exceptions import ValidationError
from app.services.execution_context import (
    ENTRY_CHAT_SYNC,
    enterExecutionContext,
    newExecutionContext,
    resetExecutionContext,
)
from app.services.knowledge.relation_validity import (
    VALIDITY_EFFECTIVE,
    VALIDITY_END_IS_INCLUSIVE,
    VALIDITY_EXPIRED,
    VALIDITY_NOT_YET_EFFECTIVE,
    evaluateRelationValidity,
)
from app.services.knowledge.validity_time import (
    QUERY_TIME_PROTOCOL_VERSION,
    VALIDITY_TIME_ENTRIES_ENV,
    businessDateOf,
    fixedRequestValidityAt,
    parseValidityAt,
    requestValidityAt,
    resolveQueryTime,
    validityTimeEnabled,
    validityTimeEntries,
)

_NOW = datetime(2026, 12, 14, 12, 0, 0, tzinfo=UTC)


def _evaluate(validFrom: datetime | None, validTo: datetime | None):
    return evaluateRelationValidity(validFrom=validFrom, validTo=validTo, now=_NOW)


def test_unbounded_window_is_always_effective() -> None:
    """两列皆空（= 0225 之前的存量行）⇒ 恒有效（零改写、行为不变）。"""
    result = _evaluate(None, None)
    assert result.state == VALIDITY_EFFECTIVE
    assert result.isEffective is True
    assert result.isBounded is False
    assert result.reason is None


def test_expired_window_is_excluded() -> None:
    """``valid_to < now`` ⇒ 已过期。"""
    result = _evaluate(_NOW - timedelta(days=10), _NOW - timedelta(seconds=1))
    assert result.state == VALIDITY_EXPIRED
    assert result.isEffective is False
    assert result.isBounded is True
    assert result.reason is not None and "过期" in result.reason


def test_not_yet_effective_window_is_excluded() -> None:
    """``valid_from > now`` ⇒ 尚未生效。"""
    result = _evaluate(_NOW + timedelta(seconds=1), None)
    assert result.state == VALIDITY_NOT_YET_EFFECTIVE
    assert result.isEffective is False
    assert result.isBounded is True
    assert result.reason is not None and "尚未生效" in result.reason


def test_window_covering_now_is_effective() -> None:
    """窗口覆盖此刻 ⇒ 有效期内。"""
    result = _evaluate(_NOW - timedelta(days=1), _NOW + timedelta(days=1))
    assert result.state == VALIDITY_EFFECTIVE
    assert result.isEffective is True
    assert result.isBounded is True


def test_open_ended_window_is_effective() -> None:
    """只有起点（无终点）且起点已到 ⇒ 长期有效。"""
    result = _evaluate(_NOW - timedelta(days=1), None)
    assert result.state == VALIDITY_EFFECTIVE
    assert result.isBounded is True


def test_end_boundary_is_inclusive() -> None:
    """**右闭**边界：``valid_to == now`` 仍算有效（口径钉死点）。"""
    result = _evaluate(_NOW - timedelta(days=1), _NOW)
    if VALIDITY_END_IS_INCLUSIVE:
        assert result.state == VALIDITY_EFFECTIVE
    else:
        assert result.state == VALIDITY_EXPIRED


def test_start_boundary_is_inclusive() -> None:
    """``valid_from == now`` 即已生效（左闭）。"""
    result = _evaluate(_NOW, _NOW + timedelta(days=1))
    assert result.state == VALIDITY_EFFECTIVE


def test_naive_datetime_is_treated_as_utc() -> None:
    """naive 时刻按 UTC 处理（不因缺时区抛 ``TypeError``）。"""
    naive = datetime(2026, 12, 14, 11, 0, 0)
    result = evaluateRelationValidity(
        validFrom=None, validTo=naive, now=_NOW
    )
    assert result.state == VALIDITY_EXPIRED


def test_expired_and_not_yet_effective_are_distinguishable() -> None:
    """过期 / 尚未生效**不混同**（两者都是「无效」但状态与原因不同）。"""
    expired = _evaluate(None, _NOW - timedelta(days=1))
    future = _evaluate(_NOW + timedelta(days=1), None)
    assert expired.state != future.state
    assert expired.reason != future.reason


@pytest.mark.parametrize(
    ("validFrom", "validTo", "expected"),
    [
        (None, None, VALIDITY_EFFECTIVE),
        (_NOW - timedelta(days=2), _NOW - timedelta(days=1), VALIDITY_EXPIRED),
        (_NOW + timedelta(days=1), _NOW + timedelta(days=2), VALIDITY_NOT_YET_EFFECTIVE),
        (_NOW - timedelta(days=1), _NOW + timedelta(days=1), VALIDITY_EFFECTIVE),
    ],
)
def test_five_scenarios_matrix(
    validFrom: datetime | None, validTo: datetime | None, expected: str
) -> None:
    """五种情形的矩阵化断言（无期限 / 已过期 / 尚未生效 / 有效期内）。"""
    assert _evaluate(validFrom, validTo).state == expected


# ---------------------------------------------------------------------------
# V1.5.2 · B1 INT-01：统一查询业务时点（validityAt）契约服务
# ---------------------------------------------------------------------------


def test_protocol_version_is_frozen() -> None:
    assert QUERY_TIME_PROTOCOL_VERSION == "v152-int01-query-time-v1"


def test_parse_validity_at_preserves_instant_and_business_zone() -> None:
    # 带时区 ⇒ 原样换算 UTC
    aware = parseValidityAt("2026-12-14T08:00:00+08:00")
    assert aware == datetime(2026, 12, 14, 0, 0, tzinfo=UTC)
    # 不带时区 ⇒ 按签署业务时区 Asia/Shanghai 解释（不是 UTC）
    naive = parseValidityAt("2026-12-14T08:00:00")
    assert naive == datetime(2026, 12, 14, 0, 0, tzinfo=UTC)
    # 纯日期 ⇒ 业务日 0 点
    day = parseValidityAt(date(2026, 12, 14))
    assert day == datetime(2026, 12, 13, 16, 0, tzinfo=UTC)
    assert businessDateOf(day) == date(2026, 12, 14)
    assert businessDateOf(aware) == date(2026, 12, 14)
    # 业务日跨 UTC 日界：UTC 16:00 已是业务次日 0 点
    assert businessDateOf(datetime(2026, 12, 14, 16, 0, tzinfo=UTC)) == date(2026, 12, 15)


@pytest.mark.parametrize("raw", ["", "   ", "not-a-date", "2026-13-40T99:00:00"])
def test_parse_validity_at_rejects_invalid_input(raw: str) -> None:
    with pytest.raises(ValidationError):
        parseValidityAt(raw)


def test_resolve_query_time_request_vs_now() -> None:
    fixedNow = datetime(2026, 12, 14, 4, 0, tzinfo=UTC)
    fromNow = resolveQueryTime(now=fixedNow)
    assert fromNow.source == "now"
    assert fromNow.validityAt == fixedNow
    assert fromNow.businessDate == date(2026, 12, 14)
    fromRequest = resolveQueryTime("2026-12-14T12:00:00+08:00")
    assert fromRequest.source == "request"
    assert fromRequest.validityAt == datetime(2026, 12, 14, 4, 0, tzinfo=UTC)


def test_request_validity_at_explicit_always_wins_over_switch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(VALIDITY_TIME_ENTRIES_ENV, raising=False)
    assert validityTimeEntries() == ()
    assert validityTimeEnabled("chat") is False
    assert requestValidityAt("chat") is None
    explicit = requestValidityAt("chat", "2026-12-14T08:00:00+08:00")
    assert explicit == datetime(2026, 12, 14, 0, 0, tzinfo=UTC)


def test_request_validity_at_switch_is_per_entry_and_fixed_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(VALIDITY_TIME_ENTRIES_ENV, " chat , ")
    assert validityTimeEntries() == ("chat",)
    assert validityTimeEnabled("chat") is True
    assert validityTimeEnabled("agent") is False
    token = enterExecutionContext(newExecutionContext(entry=ENTRY_CHAT_SYNC))
    try:
        first = requestValidityAt("chat", now=datetime(2026, 12, 14, 1, 0, tzinfo=UTC))
        second = requestValidityAt("chat", now=datetime(2026, 12, 14, 2, 0, tzinfo=UTC))
        assert first == datetime(2026, 12, 14, 1, 0, tzinfo=UTC)
        assert second == first, "一次请求只固定一次业务时点（执行上下文共享）"
        assert fixedRequestValidityAt(now=datetime(2026, 12, 14, 9, 0, tzinfo=UTC)) == first
        assert requestValidityAt("agent") is None, "未列入口保持旧行为（None）"
    finally:
        resetExecutionContext(token)


def test_workbench_entry_switch_fixes_validity_at_in_normalize_params(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """逐入口实际调用：workbench 入口未显式给时点时按开关固定当前时刻。"""
    from app.services.object_instance_service import (
        InstanceQueryParams,
        _normalizeParams,
    )

    monkeypatch.delenv(VALIDITY_TIME_ENTRIES_ENV, raising=False)
    assert _normalizeParams(InstanceQueryParams()).validityAt is None
    monkeypatch.setenv(VALIDITY_TIME_ENTRIES_ENV, "workbench")
    pinned = _normalizeParams(InstanceQueryParams())
    assert pinned.validityAt is not None
    explicit = _normalizeParams(
        InstanceQueryParams(validityAt=datetime(2026, 12, 14, 4, 0, tzinfo=UTC))
    )
    assert explicit.validityAt == datetime(2026, 12, 14, 4, 0, tzinfo=UTC)
