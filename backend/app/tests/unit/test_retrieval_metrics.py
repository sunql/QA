"""A5 五项检索指标纯函数单测（Task 3）。

固定命中列表 ⇒ 断言数值；重点覆盖分母口径（pageHitRate 只算「期望文档已
命中且 expectedPages 非空」的正例、negativeRejectRate 无负例 ⇒ None）与边界
（rank 3/5、同文档多块只取最佳排名、score 恰等于阈值不算拒绝）。

纯单测：不碰 DB / Milvus。
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from scripts.eval.metrics import EvalMetrics, compareMetrics, computeMetrics


def _hit(docId: str, score: float, page: int | None = None) -> dict:
    return {"document_id": docId, "score": score, "page_number": page}


def _positive(caseId: str, documents: list[str], pages: list[int] | None = None) -> dict:
    return {
        "id": caseId,
        "expectedDocuments": documents,
        "expectedPages": pages or [],
        "negative": False,
    }


def _negative(caseId: str) -> dict:
    return {"id": caseId, "expectedDocuments": [], "expectedPages": [], "negative": True}


def test_compute_metrics_basic() -> None:
    # Arrange
    cases = [
        _positive("c1", ["DOC-A"], [2]),
        _positive("c2", ["DOC-B"], [1]),
        _negative("n1"),
    ]
    results = {
        "c1": [_hit("DOC-X", 0.9), _hit("DOC-A", 0.8, 2)],  # 命中，排名 2
        "c2": [_hit("DOC-C", 0.7), _hit("DOC-D", 0.65)],  # 未命中
        "n1": [_hit("DOC-X", 0.3)],  # 负例，正确拒绝
    }

    # Act
    metrics = computeMetrics(cases, results)

    # Assert
    assert metrics.hitAt3 == 0.5
    assert metrics.hitAt5 == 0.5
    assert metrics.mrr == pytest.approx((0.5 + 0.0) / 2)
    assert metrics.pageHitRate == pytest.approx(1.0)  # 只有 c1 入分母
    assert metrics.negativeRejectRate == pytest.approx(1.0)
    assert metrics.sampleCount == 2


def test_compute_metrics_zero_denominator_returns_none() -> None:
    # Arrange：唯一用例是负例 ⇒ 没有正例，也没有正例页定位
    cases = [_negative("n")]
    results = {"n": [_hit("DOC-X", 0.9)]}

    # Act
    metrics = computeMetrics(cases, results)

    # Assert：0.9 ≥ 0.5 ⇒ 未拒绝
    assert metrics.pageHitRate is None
    assert metrics.negativeRejectRate == 0.0
    assert metrics.hitAt3 == 0.0
    assert metrics.hitAt5 == 0.0
    assert metrics.mrr == 0.0
    assert metrics.sampleCount == 0


def test_empty_cases_has_no_division_by_zero() -> None:
    # Act
    metrics = computeMetrics([], {})

    # Assert
    assert (metrics.hitAt3, metrics.hitAt5, metrics.mrr) == (0.0, 0.0, 0.0)
    assert metrics.pageHitRate is None
    assert metrics.negativeRejectRate is None
    assert metrics.sampleCount == 0


def test_multi_chunk_same_document_counted_once_at_best_rank() -> None:
    # Arrange：early 的 DOC-A 出现在 rank 2/3/4；late 的 DOC-B 只出现在 rank 4/5
    cases = [_positive("early", ["DOC-A"]), _positive("late", ["DOC-B"])]
    results = {
        "early": [
            _hit("DOC-X", 0.9),
            _hit("DOC-A", 0.8),
            _hit("DOC-A", 0.7),
            _hit("DOC-A", 0.6),
        ],
        "late": [
            _hit("DOC-X", 0.9),
            _hit("DOC-Y", 0.8),
            _hit("DOC-Z", 0.7),
            _hit("DOC-B", 0.6),
            _hit("DOC-B", 0.5),
        ],
    }

    # Act
    metrics = computeMetrics(cases, results)

    # Assert：最佳排名 2 与 4；多块不重复计分
    assert metrics.hitAt3 == pytest.approx(0.5)
    assert metrics.hitAt5 == pytest.approx(1.0)
    assert metrics.mrr == pytest.approx((1 / 2 + 1 / 4) / 2)


def test_hit_boundaries_at_rank_three_and_five() -> None:
    # Arrange：DOC-C 恰在 rank 3，DOC-E 恰在 rank 5
    cases = [_positive("c3", ["DOC-C"]), _positive("c5", ["DOC-E"])]
    results = {
        "c3": [_hit("DOC-X", 0.9), _hit("DOC-Y", 0.8), _hit("DOC-C", 0.7)],
        "c5": [
            _hit("DOC-X", 0.9),
            _hit("DOC-Y", 0.8),
            _hit("DOC-Z", 0.7),
            _hit("DOC-W", 0.6),
            _hit("DOC-E", 0.5),
        ],
    }

    # Act
    metrics = computeMetrics(cases, results)

    # Assert
    assert metrics.hitAt3 == pytest.approx(0.5)  # 只有 rank 3 那条进前 3
    assert metrics.hitAt5 == pytest.approx(1.0)
    assert metrics.mrr == pytest.approx((1 / 3 + 1 / 5) / 2)


def test_page_hit_rate_excludes_unhit_and_empty_page_cases() -> None:
    # Arrange
    cases = [
        _positive("p1", ["DOC-A"], [2]),  # 命中 + 页命中 ⇒ 分子/分母
        _positive("p2", ["DOC-B"], [5]),  # 命中 + 页不中 ⇒ 只在分母
        _positive("p3", ["DOC-C"], [9]),  # 文档未命中 ⇒ 排除
        _positive("p4", ["DOC-D"], []),  # 无期望页 ⇒ 排除
    ]
    results = {
        "p1": [_hit("DOC-A", 0.9, 2)],
        "p2": [_hit("DOC-B", 0.9, 7)],
        "p3": [_hit("DOC-X", 0.9, 9)],
        "p4": [_hit("DOC-D", 0.9, 4)],
    }

    # Act
    metrics = computeMetrics(cases, results)

    # Assert：分母 = {p1, p2}
    assert metrics.pageHitRate == pytest.approx(0.5)


def test_page_hit_rate_requires_page_on_expected_document_chunk() -> None:
    # Arrange：页 2 的块属于非期望文档 DOC-X；期望文档 DOC-A 落在页 7
    cases = [_positive("c", ["DOC-A"], [2])]
    results = {"c": [_hit("DOC-X", 0.9, 2), _hit("DOC-A", 0.8, 7)]}

    # Act
    metrics = computeMetrics(cases, results)

    # Assert
    assert metrics.pageHitRate == 0.0


def test_page_hit_rate_none_when_no_eligible_cases() -> None:
    # Arrange：一个未命中、一个无期望页
    cases = [_positive("unhit", ["DOC-A"], [1]), _positive("noPages", ["DOC-B"], [])]
    results = {
        "unhit": [_hit("DOC-X", 0.9)],
        "noPages": [_hit("DOC-B", 0.9, 3)],
    }

    # Act
    metrics = computeMetrics(cases, results)

    # Assert
    assert metrics.pageHitRate is None


def test_negative_reject_rate_none_without_negative_cases() -> None:
    # Arrange
    cases = [_positive("c", ["DOC-A"])]
    results = {"c": [_hit("DOC-A", 0.9)]}

    # Act
    metrics = computeMetrics(cases, results)

    # Assert
    assert metrics.negativeRejectRate is None
    assert metrics.sampleCount == 1


def test_negative_reject_rate_strictly_below_threshold() -> None:
    # Arrange
    cases = [_negative("n1"), _negative("n2"), _negative("n3")]
    results = {
        "n1": [_hit("DOC-X", 0.5)],  # 恰等于阈值 ⇒ 不算拒绝
        "n2": [_hit("DOC-X", 0.499)],  # 低于阈值 ⇒ 拒绝
        "n3": [_hit("DOC-X", 0.9)],  # 高于阈值 ⇒ 未拒绝
    }

    # Act
    metrics = computeMetrics(cases, results)

    # Assert
    assert metrics.negativeRejectRate == pytest.approx(1 / 3)


def test_negative_without_hits_is_not_counted_as_rejected() -> None:
    # Arrange：没有 top1 就不满足「top1 score < 阈值」；空结果不能被当绿
    cases = [_negative("n1")]

    # Act
    metrics = computeMetrics(cases, {"n1": []})

    # Assert
    assert metrics.negativeRejectRate == 0.0


def test_reject_score_parameter_overrides_default() -> None:
    # Arrange
    cases = [_negative("n1")]
    results = {"n1": [_hit("DOC-X", 0.3)]}

    # Act / Assert
    assert computeMetrics(cases, results).negativeRejectRate == pytest.approx(1.0)
    assert computeMetrics(cases, results, rejectScore=0.2).negativeRejectRate == pytest.approx(0.0)


def test_compare_metrics_none_passthrough_and_delta() -> None:
    # Arrange
    a = {
        "hitAt3": 0.5,
        "hitAt5": 0.75,
        "mrr": 0.4,
        "pageHitRate": None,
        "negativeRejectRate": 1.0,
    }
    b = {
        "hitAt3": 0.6,
        "hitAt5": 0.7,
        "mrr": 0.45,
        "pageHitRate": 0.9,
        "negativeRejectRate": None,
    }

    # Act
    rows = compareMetrics(a, b)

    # Assert
    assert [row["metric"] for row in rows] == [
        "hitAt3",
        "hitAt5",
        "mrr",
        "pageHitRate",
        "negativeRejectRate",
    ]
    byKey = {row["metric"]: row for row in rows}
    assert byKey["hitAt3"]["delta"] == pytest.approx(0.1)  # b - a（正 = 改善）
    assert byKey["mrr"]["delta"] == pytest.approx(0.05)
    assert byKey["pageHitRate"] == {
        "metric": "pageHitRate",
        "a": None,
        "b": 0.9,
        "delta": None,
    }
    assert byKey["negativeRejectRate"] == {
        "metric": "negativeRejectRate",
        "a": 1.0,
        "b": None,
        "delta": None,
    }
    for row in rows:
        assert set(row) == {"metric", "a", "b", "delta"}


def test_compare_metrics_missing_keys_are_none() -> None:
    # Act
    rows = compareMetrics({"hitAt3": 0.5}, {"hitAt3": 0.4})

    # Assert
    byKey = {row["metric"]: row for row in rows}
    assert byKey["hitAt3"]["delta"] == pytest.approx(-0.1)  # b(0.4) - a(0.5)
    assert byKey["pageHitRate"] == {
        "metric": "pageHitRate",
        "a": None,
        "b": None,
        "delta": None,
    }


def test_multiple_expected_documents_uses_best_rank() -> None:
    # Arrange：两个期望文档分别出现在 rank 2(DOC-B)/rank 4(DOC-A)
    cases = [_positive("c", ["DOC-A", "DOC-B"])]
    results = {
        "c": [
            _hit("DOC-X", 0.9),
            _hit("DOC-B", 0.8),
            _hit("DOC-Y", 0.7),
            _hit("DOC-A", 0.6),
        ]
    }

    # Act
    metrics = computeMetrics(cases, results)

    # Assert：取两个期望文档中的最佳排名 2
    assert metrics.hitAt3 == 1.0
    assert metrics.mrr == pytest.approx(0.5)


def test_missing_results_entry_for_positive_counts_as_miss() -> None:
    # Arrange：results 完全没有该正例的键
    cases = [_positive("c", ["DOC-A"])]

    # Act：不抛错，按未命中计
    metrics = computeMetrics(cases, {})

    # Assert
    assert (metrics.hitAt3, metrics.hitAt5, metrics.mrr) == (0.0, 0.0, 0.0)
    assert metrics.sampleCount == 1


def test_sample_count_excludes_negative_cases() -> None:
    # Arrange：2 正例 + 2 负例
    cases = [
        _positive("c1", ["DOC-A"]),
        _positive("c2", ["DOC-B"]),
        _negative("n1"),
        _negative("n2"),
    ]
    results = {
        "c1": [_hit("DOC-A", 0.9)],
        "c2": [_hit("DOC-B", 0.9)],
        "n1": [_hit("DOC-X", 0.1)],
        "n2": [],
    }

    # Act
    metrics = computeMetrics(cases, results)

    # Assert：sampleCount = 正例数（hitAt/mrr 的分母），不是全部用例数
    assert metrics.sampleCount == 2


def test_eval_metrics_is_frozen() -> None:
    # Arrange
    metrics = EvalMetrics(
        hitAt3=0.0,
        hitAt5=0.0,
        mrr=0.0,
        pageHitRate=None,
        negativeRejectRate=None,
        sampleCount=0,
    )

    # Act / Assert
    with pytest.raises(FrozenInstanceError):
        metrics.hitAt3 = 1.0  # type: ignore[misc]
