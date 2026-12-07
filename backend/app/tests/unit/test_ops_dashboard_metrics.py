"""批 5c T4：看板指标纯函数（无 DB）。

severity 取值按设计稿「severity（服务端 SSOT）」= ``ok|warn|error|unknown``
（brief 里的 ``bad`` 与设计稿冲突，以设计稿为准）。
"""

from __future__ import annotations

from app.services.ops_dashboard_service import (
    DATA_NOTE_CODES,
    MIN_PERCENTILE_SAMPLES,
    percentiles,
    ratio,
    severityFor,
)


def test_ratio_returns_null_when_denominator_zero():
    assert ratio(0, 0) is None
    assert ratio(3, 4) == 0.75


def test_percentiles_null_for_small_samples():
    assert MIN_PERCENTILE_SAMPLES == 5
    out = percentiles([100, 200])
    assert out["sampleCount"] == 2
    assert out["p50Ms"] is None and out["p95Ms"] is None
    assert out["avgMs"] == 150 and out["maxMs"] == 200


def test_percentiles_values_with_enough_samples():
    out = percentiles(list(range(1, 11)))
    assert out["sampleCount"] == 10
    assert out["p50Ms"] is not None and out["p95Ms"] is not None
    assert out["maxMs"] == 10


def test_severity_thresholds():
    assert severityFor(queueOldestSeconds=10, failureRate=0.0, recallStale=False)["queue"] == "ok"
    assert severityFor(queueOldestSeconds=100000, failureRate=0.5, recallStale=True)["failure"] == "error"
    # 设计稿：有 run 且 passed=false ⇒ error；stale ⇒ warn；无 run ⇒ unknown
    assert (
        severityFor(
            queueOldestSeconds=None,
            failureRate=None,
            recallStale=False,
            recallPassed=False,
        )["recall"]
        == "error"
    )
    assert (
        severityFor(
            queueOldestSeconds=None,
            failureRate=None,
            recallStale=True,
        )["recall"]
        == "warn"
    )
    assert (
        severityFor(
            queueOldestSeconds=None,
            failureRate=None,
            recallStale=None,
        )["recall"]
        == "unknown"
    )


def test_data_note_codes_are_closed_vocabulary():
    assert "LEGACY_QUEUE_WAIT_MISSING" in DATA_NOTE_CODES
    assert all(code.isupper() for code in DATA_NOTE_CODES)
