"""A5 检索评估五项指标（纯函数：无 I/O、无外部依赖）。

口径见 A5 design 的「指标定义」：

- ``hitAt3`` / ``hitAt5``：期望文档出现在前 3/5 条命中；同一文档多个块只计
  一次，按最佳排名；分母是**全部正例**（未命中拉低指标）。
- ``mrr``：每正例取 1/（期望文档最佳排名），未命中记 0；分母同上。
- ``pageHitRate``：分母只含「期望文档已命中且 ``expectedPages`` 非空」的正例；
  分子要求**期望文档的块**中有 ``page_number ∈ expectedPages``。分母为 0 ⇒
  ``None``（不是 0.0），前端显示「—」。
- ``negativeRejectRate``：负例 top1 ``score < rejectScore`` 的占比；无负例 ⇒
  ``None``。恰好等于阈值不算拒绝（严格小于）；没有 top1（空命中）同样不算
  拒绝——宁可让检索故障显形，也不把空结果当成"拒绝"刷绿。
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_REJECT_SCORE = 0.5
HIT_AT_3 = 3
HIT_AT_5 = 5
METRIC_KEYS: tuple[str, ...] = (
    "hitAt3",
    "hitAt5",
    "mrr",
    "pageHitRate",
    "negativeRejectRate",
)


@dataclass(frozen=True)
class EvalMetrics:
    """一次评测的指标快照。

    ``sampleCount`` = **正例数（不含负例）**，即 hitAt3/hitAt5/mrr 的分母；
    与 ``RetrievalEvalRun.case_count``（全部用例，含负例）不同。
    """

    hitAt3: float
    hitAt5: float
    mrr: float
    pageHitRate: float | None
    negativeRejectRate: float | None
    sampleCount: int


def _bestRank(hits: list[dict], expectedDocuments: list[str]) -> int | None:
    """期望文档在命中列表中的最佳 1-based 排名；一个都没出现 ⇒ None。"""
    expected = set(expectedDocuments)
    for rank, hit in enumerate(hits, start=1):
        if hit.get("document_id") in expected:
            return rank
    return None


def _pageHit(hits: list[dict], expectedDocuments: list[str], expectedPages: list[int]) -> bool:
    """期望文档是否返回了落在期望页上的块（其它文档的同页块不算）。"""
    expected = set(expectedDocuments)
    pages = set(expectedPages)
    return any(hit.get("document_id") in expected and hit.get("page_number") in pages for hit in hits)


def _topScore(hits: list[dict]) -> float | None:
    return hits[0].get("score") if hits else None


def computeMetrics(
    cases: list[dict],
    results: dict[str, list[dict]],
    rejectScore: float = DEFAULT_REJECT_SCORE,
) -> EvalMetrics:
    positives = [case for case in cases if not case.get("negative", False)]
    negatives = [case for case in cases if case.get("negative", False)]
    ranks = [
        _bestRank(results.get(case["id"], []), case.get("expectedDocuments") or []) for case in positives
    ]
    total = len(positives)
    hitsAt3 = sum(1 for rank in ranks if rank is not None and rank <= HIT_AT_3)
    hitsAt5 = sum(1 for rank in ranks if rank is not None and rank <= HIT_AT_5)
    reciprocal = sum(1.0 / rank for rank in ranks if rank is not None)

    pageDenom = 0
    pageNumer = 0
    for case, rank in zip(positives, ranks, strict=True):
        pages = case.get("expectedPages") or []
        if rank is None or not pages:
            continue
        pageDenom += 1
        if _pageHit(results.get(case["id"], []), case.get("expectedDocuments") or [], pages):
            pageNumer += 1

    rejected = sum(
        1
        for case in negatives
        if (score := _topScore(results.get(case["id"], []))) is not None and score < rejectScore
    )
    return EvalMetrics(
        hitAt3=hitsAt3 / total if total else 0.0,
        hitAt5=hitsAt5 / total if total else 0.0,
        mrr=reciprocal / total if total else 0.0,
        pageHitRate=pageNumer / pageDenom if pageDenom else None,
        negativeRejectRate=rejected / len(negatives) if negatives else None,
        sampleCount=total,
    )


def compareMetrics(a: dict, b: dict) -> list[dict]:
    """逐指标比较两次运行；任一侧为 None（或不存该键）⇒ delta 为 None。

    delta = b - a（正 = 相对 a 改善）。
    """
    rows = []
    for key in METRIC_KEYS:
        valueA = a.get(key)
        valueB = b.get(key)
        delta = valueB - valueA if valueA is not None and valueB is not None else None
        rows.append({"metric": key, "a": valueA, "b": valueB, "delta": delta})
    return rows
