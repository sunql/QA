"""P1-02 统一知识服务 —— **金标（可复跑的答案基准）与效果指标**（T02 / T07）。

为什么要有金标
--------------
任务书 T02：「按业务对象、时间、同义词、精确编码和文档类型建立脱敏问句及
相关片段集合。**固定身份、授权版本、数据和查询预算**」；T07：「按题计算命中
相关片段数/应命中数后**取宏平均**……分别测试 Top5、Top10，不能用默认 3 条输出代算」。

没有金标 ⇒ 任何对编排层的改动都只能靠"读代码觉得对"验收 ⇒ **不可复跑**。

三条纪律
--------
1. **身份与预算是数据的一部分**：金标里写死 `identity` / `departments` / `topK`
   ⇒ 同一金标两次跑出的差异**只可能**来自被测代码，不来自运行时的偶然。
2. **宏平均，不是命中数求和**：逐题算 recall 再取平均 ⇒ 题目多的类型不主导。
   （把命中数直接相加 = 加权宏平均 = 隐式按题目数加权。）
3. **空集合不是成功**：空命中 ⇒ 命中数 0、Recall 0 ⇒ 「不许把空集合判为成功」。

⚠️ **金标的定位**：它是**回归护栏**（防改动把已知能力弄坏），
**不是业务真值** —— 语料是合成的，与真实业务问法分布不同。
误差归因须如实标注（见 `verification.md`）。

纯函数（无 IO）⇒ 可直接单测；**不调 LLM** ⇒ 费用栏记「不适用」。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

#: Top-K 指标的两档（任务书 T07：分别测 Top5 与 Top10）。
TOP_K_METRICS: tuple[int, ...] = (5, 10)


@dataclass(frozen=True, slots=True)
class GoldCase:
    """一条金标用例（**口径冻结**的最小单位）。

    Attributes:
        id: 用例 id（金标内唯一）。
        question: 脱敏问句。
        expectedRefs: **应命中**的证据 ``ref``。
        expectedChannels: 应命中的通道（空 = 不判通道）。
        identity: 固定身份（角色 code）。
        departments: 固定组织 code。
        topK: 固定查询预算（口径的一部分）。
        negative: 是否为「无相关项」题（单列误报率，**不进** Recall 分母）。
    """

    id: str
    question: str
    expectedRefs: tuple[str, ...]
    expectedChannels: tuple[str, ...]
    identity: tuple[str, ...]
    departments: tuple[str, ...]
    topK: int
    negative: bool = False

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("金标用例必须有 id")
        if self.topK < 1:
            raise ValueError(f"topK 必须 ≥1，实际：{self.topK}")
        if self.negative and self.expectedRefs:
            raise ValueError(
                f"无相关项题（{self.id}）不得声明期望命中（自相矛盾）"
            )


@dataclass(frozen=True, slots=True)
class GoldResult:
    """一条金标的判定结果。

    Attributes:
        id: 用例 id。
        recall: 该题的召回率（命中数 / 应命中数）。
        hitCount: 命中的相关片段数。
        expectedCount: 应命中的相关片段数。
        falsePositive: 是否误报（**仅**无相关项题有意义）。
        passed: 是否通过（正例：召回率 == 1；负例：零命中）。
    """

    id: str
    recall: float
    hitCount: int
    expectedCount: int
    falsePositive: bool
    passed: bool


@dataclass(frozen=True, slots=True)
class GoldSummary:
    """金标整体汇总。

    Attributes:
        recallAt5: Top5 宏平均召回率（无样本 ⇒ `None`）。
        recallAt10: Top10 宏平均召回率（无样本 ⇒ `None`）。
        falsePositiveRate: 误报率（无负例 ⇒ `None`）。
        sampleCount: 正例样本数（Recall 的分母）。
        negativeCount: 负例样本数。
    """

    recallAt5: float | None
    recallAt10: float | None
    falsePositiveRate: float | None
    sampleCount: int
    negativeCount: int


def evaluateGold(case: GoldCase, hitRefs: Sequence[str]) -> GoldResult:
    """判定一条金标：按题算「命中相关片段数 / 应命中数」。

    Args:
        case: 金标用例。
        hitRefs: 本次实际命中的证据 ``ref``（**顺序即排名**）。

    Returns:
        `GoldResult`。
    """
    actual = {str(ref) for ref in hitRefs}
    if case.negative:
        # 无相关项题：命中任何证据 ⇒ 误报；零命中 ⇒ 通过；**不进** Recall 分母。
        falsePositive = bool(actual)
        return GoldResult(
            id=case.id,
            recall=0.0,
            hitCount=0,
            expectedCount=0,
            falsePositive=falsePositive,
            passed=not falsePositive,
        )
    expected = set(case.expectedRefs)
    hitCount = len(expected & actual)
    expectedCount = len(expected)
    recall = (hitCount / expectedCount) if expectedCount else 0.0
    return GoldResult(
        id=case.id,
        recall=recall,
        hitCount=hitCount,
        expectedCount=expectedCount,
        falsePositive=False,
        passed=hitCount == expectedCount and expectedCount > 0,
    )


def macroRecall(results: Sequence[GoldResult]) -> float | None:
    """宏平均召回率（**只取正例**；无样本 ⇒ `None`）。

    ⚠️ 负例（无相关项题）**不进**分母 —— 它们衡量的是误报，不是召回。
    """
    positives = [item for item in results if not item.falsePositive and item.expectedCount > 0]
    if not positives:
        return None
    return sum(item.recall for item in positives) / len(positives)


def recallAtK(
    cases: Sequence[tuple[GoldCase, Sequence[str]]],
    k: int,
) -> float | None:
    """Top-K 口径的宏平均召回率（**只截前 K 条命中**）。

    ⚠️ 任务书 T07 明写「**分别测试 Top5、Top10，不能用默认 3 条输出代算**」
    ⇒ Top-K 必须真的把命中**截到 K 条**再算，否则两档口径相同 = 没测。

    Args:
        cases: ``(金标用例, 实际命中的 ref 序列)`` 序列（顺序即排名）。
        k: 截断档位。

    Returns:
        宏平均召回率；无正例 ⇒ `None`。
    """
    if k < 1:
        raise ValueError(f"K 必须 ≥1，实际：{k}")
    results = [evaluateGold(case, list(hits)[:k]) for case, hits in cases]
    return macroRecall(results)


def summarize(cases: Sequence[tuple[GoldCase, Sequence[str]]]) -> GoldSummary:
    """汇总一组金标运行结果。

    Args:
        cases: ``(金标用例, 实际命中的 ref 序列)`` 序列（顺序即排名）。

    Returns:
        `GoldSummary`（Top5 / Top10 **分别**给出，**真的截断**命中数）。
    """
    results = [evaluateGold(case, hits) for case, hits in cases]
    positives = [item for item in results if item.expectedCount > 0]
    negatives = [item for item in results if item.expectedCount == 0]
    falsePositiveRate = (
        (sum(1 for item in negatives if item.falsePositive) / len(negatives))
        if negatives
        else None
    )
    return GoldSummary(
        recallAt5=recallAtK(cases, 5),
        recallAt10=recallAtK(cases, 10),
        falsePositiveRate=falsePositiveRate,
        sampleCount=len(positives),
        negativeCount=len(negatives),
    )


def parseGoldCases(payload: Mapping[str, object]) -> tuple[GoldCase, ...]:
    """把金标 JSON 解析成用例序列（**解析期失败比跑批期失败好查**）。

    Args:
        payload: ``{"cases": [...]}``。

    Returns:
        用例元组（顺序与文件一致）。

    Raises:
        ValueError: 结构不对 / id 重复 / 取值自相矛盾。
    """
    rawCases = payload.get("cases")
    if not isinstance(rawCases, (list, tuple)):
        raise ValueError("金标必须含 cases 数组")
    cases: list[GoldCase] = []
    seen: set[str] = set()
    for raw in rawCases:
        if not isinstance(raw, Mapping):
            raise ValueError("cases 的每一项必须是对象")
        caseId = str(raw.get("id") or "").strip()
        if not caseId:
            raise ValueError("每条金标用例必须有 id")
        if caseId in seen:
            raise ValueError(f"金标用例 id 重复：{caseId}")
        seen.add(caseId)
        cases.append(_caseFromMapping(raw, caseId))
    return tuple(cases)


def _caseFromMapping(raw: Mapping[str, object], caseId: str) -> GoldCase:
    """一条原始 JSON ⇒ `GoldCase`（取值非法 ⇒ `ValueError`）。"""
    expectedRefs = _strTuple(raw.get("expectedRefs"))
    negative = bool(raw.get("negative", False))
    return GoldCase(
        id=caseId,
        question=str(raw.get("question") or ""),
        expectedRefs=expectedRefs,
        expectedChannels=_strTuple(raw.get("expectedChannels")),
        identity=_strTuple(raw.get("identity")),
        departments=_strTuple(raw.get("departments")),
        topK=int(raw.get("topK") or 10),
        negative=negative,
    )


def _strTuple(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"期望数组，实际：{type(value).__name__}")
    return tuple(str(item) for item in value)


__all__ = [
    "TOP_K_METRICS",
    "GoldCase",
    "GoldResult",
    "GoldSummary",
    "evaluateGold",
    "macroRecall",
    "parseGoldCases",
    "recallAtK",
    "summarize",
]
