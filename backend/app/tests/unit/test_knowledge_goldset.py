"""P1-02 统一知识服务 —— **金标与效果指标**单测（T02 / T07）。

判据要点：
1. **可复跑**：金标 = 问题 + 期望命中 + **固定身份/固定预算** ⇒ 同一金标两次跑
   结果一致（口径冻结）；
2. **Recall@K**：按题算「命中相关片段数 / 应命中数」再**取宏平均**
   （不是把命中数直接相加 —— 那样会让题目多的类型主导）；
3. **Top5 / Top10 分别测**（不得用默认 3 条代算）；
4. **无相关项题单列误报率**（negative 题命中任何证据 ⇒ 记一次误报）；
5. **不把空集合当成功**（空命中 ⇒ 命中数 0，不是「通过」）。

纯函数（无 IO）⇒ 不需要真实 PG。
"""

from __future__ import annotations

import pytest

from app.services.knowledge.goldset import (
    GoldCase,
    GoldResult,
    evaluateGold,
    macroRecall,
    parseGoldCases,
    summarize,
)


def _case(
    caseId: str,
    *,
    expected: tuple[str, ...] = ("DOC-1",),
    negative: bool = False,
    topK: int = 10,
) -> GoldCase:
    return GoldCase(
        id=caseId,
        question="问句",
        expectedRefs=expected,
        expectedChannels=(),
        identity=("user",),
        departments=("procurement",),
        topK=topK,
        negative=negative,
    )


def _hits(refs: tuple[str, ...]) -> list[str]:
    return list(refs)


# ---------------------------------------------------------------------------
# 契约
# ---------------------------------------------------------------------------


def test_goldCaseIsImmutable() -> None:
    """不可变数据（仓内硬约束）。"""
    case = _case("c-1")

    with pytest.raises(Exception):
        case.id = "c-2"  # type: ignore[misc]


def test_goldCaseRequiresId() -> None:
    with pytest.raises(ValueError):
        GoldCase(
            id="",
            question="问句",
            expectedRefs=("DOC-1",),
            expectedChannels=(),
            identity=("user",),
            departments=("procurement",),
            topK=10,
        )


def test_goldCaseRequiresTopK() -> None:
    with pytest.raises(ValueError):
        GoldCase(
            id="c-1",
            question="问句",
            expectedRefs=("DOC-1",),
            expectedChannels=(),
            identity=("user",),
            departments=("procurement",),
            topK=0,
        )


def test_negativeCaseMustHaveNoExpectedRefs() -> None:
    """无相关项题**不许**同时声明期望命中（自相矛盾 ⇒ 拒绝）。"""
    with pytest.raises(ValueError):
        GoldCase(
            id="n-1",
            question="无关问句",
            expectedRefs=("DOC-1",),
            expectedChannels=(),
            identity=("user",),
            departments=("procurement",),
            topK=10,
            negative=True,
        )


# ---------------------------------------------------------------------------
# 指标
# ---------------------------------------------------------------------------


def test_recallIsOneWhenAllExpectedHit() -> None:
    case = _case("c-1", expected=("DOC-1", "DOC-2"))

    result = evaluateGold(case, _hits(("DOC-1", "DOC-2", "DOC-9")))

    assert result.recall == 1.0
    assert result.hitCount == 2
    assert result.expectedCount == 2


def test_recallIsPartialWhenSomeExpectedHit() -> None:
    case = _case("c-1", expected=("DOC-1", "DOC-2"))

    result = evaluateGold(case, _hits(("DOC-1",)))

    assert result.recall == 0.5


def test_recallIsZeroWhenNothingHit() -> None:
    case = _case("c-1", expected=("DOC-1",))

    result = evaluateGold(case, _hits(("DOC-9",)))

    assert result.recall == 0.0
    assert result.hitCount == 0


def test_emptyHitsIsZeroNotSuccess() -> None:
    """空命中 ⇒ 命中数 0（**不把空集合当成功**）。"""
    case = _case("c-1")

    result = evaluateGold(case, [])

    assert result.recall == 0.0
    assert result.hitCount == 0
    assert result.passed is False


def test_duplicateHitsCountOnce() -> None:
    """同一条重复命中只计一次（去重后计数）。"""
    case = _case("c-1", expected=("DOC-1",))

    result = evaluateGold(case, _hits(("DOC-1", "DOC-1")))

    assert result.hitCount == 1


def test_macroRecallAveragesPerCase() -> None:
    """宏平均：逐题 recall 取平均（题目多的类型不主导）。"""
    cases = [
        (_case("c-1", expected=("DOC-1",)), _hits(("DOC-1",))),  # 1.0
        (_case("c-2", expected=("DOC-2",)), _hits(("DOC-9",))),  # 0.0
    ]

    assert macroRecall([evaluateGold(c, h) for c, h in cases]) == 0.5


def test_macroRecallOfEmptyIsNone() -> None:
    """无样本 ⇒ **None**（不是 0.0）—— 分母为 0 不谎报「零命中」。"""
    assert macroRecall([]) is None


def test_negativeCaseCountsAsFalsePositive() -> None:
    """无相关项题命中任何证据 ⇒ 记一次误报。"""
    case = _case("n-1", expected=(), negative=True)

    result = evaluateGold(case, _hits(("DOC-1",)))

    assert result.falsePositive is True


def test_negativeCaseWithoutHitsIsNotFalsePositive() -> None:
    case = _case("n-1", expected=(), negative=True)

    result = evaluateGold(case, [])

    assert result.falsePositive is False


def test_negativeCaseIsExcludedFromRecall() -> None:
    """无相关项题**不进**宏平均分母（否则会污染 Recall 口径）。"""
    results = [
        evaluateGold(_case("c-1"), _hits(("DOC-1",))),
        evaluateGold(_case("n-1", expected=(), negative=True), []),
    ]

    assert macroRecall(results) == 1.0


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------


def test_summarizeReportsBothTop5AndTop10() -> None:
    """Top5 与 Top10 **分别**给出（不得用默认 3 条代算）。"""
    cases = [
        (_case("c-1", topK=10), _hits(("DOC-1",))),
    ]

    summary = summarize(cases)

    assert summary.recallAt5 is not None
    assert summary.recallAt10 is not None
    assert summary.sampleCount == 1


def test_top5AndTop10DifferWhenHitIsBeyondFive() -> None:
    """期望片段排在第 6 位 ⇒ Top5 记 0、Top10 记 1（**真的截断**了）。

    这是「分别测 Top5/Top10」的意义所在：若两档口径相同 ⇒ 根本没测截断。
    """
    hits = ("D0", "D1", "D2", "D3", "D4", "DOC-1")
    cases = [(_case("c-1", expected=("DOC-1",)), hits)]

    summary = summarize(cases)

    assert summary.recallAt5 == 0.0
    assert summary.recallAt10 == 1.0


def test_summarizeReportsFalsePositiveRate() -> None:
    """误报率 = 误报负例数 / 负例总数。"""
    cases = [
        (_case("c-1"), _hits(("DOC-1",))),
        (_case("n-1", expected=(), negative=True), _hits(("DOC-1",))),
        (_case("n-2", expected=(), negative=True), []),
    ]

    summary = summarize(cases)

    assert summary.falsePositiveRate == 0.5  # 2 条负例，误报 1 条
    assert summary.negativeCount == 2


def test_summarizeHasNoFalsePositiveRateWithoutNegatives() -> None:
    """无负例 ⇒ 误报率为 None（不是 0.0 —— 分母为 0）。"""
    summary = summarize([(_case("c-1"), _hits(("DOC-1",)))])

    assert summary.falsePositiveRate is None


def test_summarizeIsDeterministic() -> None:
    """同一金标两次跑 ⇒ 汇总一致（**可复跑**）。"""
    cases = [(_case("c-1"), _hits(("DOC-1",)))]

    assert summarize(cases) == summarize(cases)


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------


def test_parseGoldCasesReadsJsonShape() -> None:
    payload = {
        "cases": [
            {
                "id": "c-001",
                "question": "问句",
                "expectedRefs": ["DOC-1"],
                "identity": ["user"],
                "departments": ["procurement"],
                "topK": 10,
            }
        ]
    }

    cases = parseGoldCases(payload)

    assert len(cases) == 1
    assert cases[0].id == "c-001"
    assert cases[0].expectedRefs == ("DOC-1",)


def test_parseGoldCasesRejectsDuplicateIds() -> None:
    payload = {
        "cases": [
            {"id": "c-001", "question": "a", "expectedRefs": ["D"], "identity": [], "departments": [], "topK": 5},
            {"id": "c-001", "question": "b", "expectedRefs": ["D"], "identity": [], "departments": [], "topK": 5},
        ]
    }

    with pytest.raises(ValueError):
        parseGoldCases(payload)


def test_parseGoldCasesRejectsMissingCasesArray() -> None:
    with pytest.raises(ValueError):
        parseGoldCases({})


def test_parseGoldCasesRejectsNegativeWithExpectedRefs() -> None:
    payload = {
        "cases": [
            {
                "id": "n-001",
                "question": "a",
                "expectedRefs": ["D"],
                "identity": [],
                "departments": [],
                "topK": 5,
                "negative": True,
            }
        ]
    }

    with pytest.raises(ValueError):
        parseGoldCases(payload)


def test_goldResultExposesPassed() -> None:
    """结果对象可判定通过与否（供 CI 引用）。"""
    result = evaluateGold(_case("c-1"), _hits(("DOC-1",)))

    assert isinstance(result, GoldResult)
    assert result.passed is True
