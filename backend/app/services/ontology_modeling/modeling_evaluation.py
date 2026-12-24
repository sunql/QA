"""ONT-08 · **效果基线**：与人工真值**逐类对照**（不虚设准确率）。

为什么单独一个模块
------------------
「首轮用于建立基线，**不虚设准确率**」（任务书 V1.5.1 §2 验收交付）——
这句话是本模块存在的**全部理由**：

- **基线数字必须来自真跑**：本模块只**计算**已落库的候选与**人工真值**的差集，
  **绝不**写死任何「准确率 92%」。
- **真值来自人**：真值集是**人工标注**的期望结果（``OntologyTruthSet``），
  与候选**类型化**逐条比对 ⇒ 「推荐数 / 正确数 / 遗漏数 / 误判数」四类数字
  都可**复算**。
- **采纳率要有分母**：采纳率 = 已决候选里「接受 + 修改 + 合并」占**已决**的比例
  ⇒ 分母是**已决数**（不是总数）⇒ 未评审的候选不会稀释采纳率。

口径定义（写在这里 ⇒ 数字可复算）
--------------------------------
- **推荐数**：本次范围内产出的**有效**候选数（不含 ``INVALID``）。
- **正确数**：候选的 ``target_key`` 命中真值集**同类型**条目。
- **遗漏数**：真值集里**没有**对应候选的条目数。
- **误判数**：候选里**不在**真值集的条目数。
- **采纳率**：``(接受 + 修改 + 合并) / 已决数``（已决 = 接受 / 修改 / 合并 / 驳回）。
- **耗时**：运行记录的 ``elapsed_ms``（毫秒）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from app.domain.ontology_modeling_models import (
    CANDIDATE_STATUS_ACCEPTED,
    CANDIDATE_STATUS_MERGED,
    CANDIDATE_STATUS_MODIFIED,
    CANDIDATE_STATUS_REJECTED,
    ModelingCandidate,
)

#: **已决**状态（人工做过决定 ⇒ 进采纳率分母）。
DECIDED_STATUSES: frozenset[str] = frozenset(
    {
        CANDIDATE_STATUS_ACCEPTED,
        CANDIDATE_STATUS_MODIFIED,
        CANDIDATE_STATUS_MERGED,
        CANDIDATE_STATUS_REJECTED,
    }
)

#: **采纳**状态（进采纳率分子）。
ADOPTED_STATUSES: frozenset[str] = frozenset(
    {
        CANDIDATE_STATUS_ACCEPTED,
        CANDIDATE_STATUS_MODIFIED,
        CANDIDATE_STATUS_MERGED,
    }
)


@dataclass(frozen=True, slots=True)
class TruthEntry:
    """一条**人工真值**（期望产出的候选）。

    Attributes:
        candidate_type: 候选类型（与 ``modeling_candidate.candidate_type`` 同口径）。
        target_key: 期望的目标键。
        note: 备注（为什么它是期望结果 ⇒ 真值可被人复核）。
    """

    candidate_type: str
    target_key: str
    note: str | None = None


@dataclass(frozen=True, slots=True)
class OntologyTruthSet:
    """一组人工真值（**一个版本口径** ⇒ 可复算）。"""

    version: str
    entries: tuple[TruthEntry, ...]
    #: 真值的范围说明（哪套采购表 / 制度 ⇒ 数字的适用范围）。
    scope_note: str = ""

    def keys(self) -> set[tuple[str, str]]:
        """真值键集合（类型 + 目标键 ⇒ **类型化**比对）。"""
        return {(entry.candidate_type, entry.target_key) for entry in self.entries}


@dataclass(frozen=True, slots=True)
class TypeMetrics:
    """**按类型**拆分的指标。"""

    candidate_type: str
    recommended: int
    correct: int
    missed: int
    false_positive: int

    def asDict(self) -> dict[str, Any]:
        return {
            "candidateType": self.candidate_type,
            "recommended": self.recommended,
            "correct": self.correct,
            "missed": self.missed,
            "falsePositive": self.false_positive,
        }


@dataclass(frozen=True, slots=True)
class BaselineMetrics:
    """一次效果基线的结论（全部数字可复算）。"""

    truth_version: str
    scope_note: str
    by_type: tuple[TypeMetrics, ...]
    total_recommended: int
    total_correct: int
    total_missed: int
    total_false_positive: int
    decided: int
    adopted: int
    adoption_rate: float | None
    elapsed_ms: int

    def asDict(self) -> dict[str, Any]:
        return {
            "truthVersion": self.truth_version,
            "scopeNote": self.scope_note,
            "byType": [item.asDict() for item in self.by_type],
            "totalRecommended": self.total_recommended,
            "totalCorrect": self.total_correct,
            "totalMissed": self.total_missed,
            "totalFalsePositive": self.total_false_positive,
            "decided": self.decided,
            "adopted": self.adopted,
            "adoptionRate": self.adoption_rate,
            "elapsedMs": self.elapsed_ms,
        }


def evaluateCandidates(
    candidates: Iterable[ModelingCandidate],
    truth: OntologyTruthSet,
    *,
    elapsedMs: int = 0,
) -> BaselineMetrics:
    """把候选与真值**逐类**对照 ⇒ 效果基线。

    ⚠️ 只统计**有效**候选（``INVALID`` 不算推荐 ⇒ 否则「模型乱说」会拉低分母
    的可比性；``INVALID`` 的数量另有口径记录）。
    """
    truthKeys = truth.keys()
    valid = [
        candidate
        for candidate in candidates
        if candidate.status != "INVALID" and candidate.invalid_reason is None
    ]
    candidateKeys = {
        (candidate.candidate_type, candidate.target_key) for candidate in valid
    }
    candidateTypes = sorted({candidate.candidate_type for candidate in valid})
    truthTypes = sorted({entry.candidate_type for entry in truth.entries})

    byType: list[TypeMetrics] = []
    for candidateType in sorted(set(candidateTypes) | set(truthTypes)):
        typeTruth = {
            key for key in truthKeys if key[0] == candidateType
        }
        typeCandidates = {
            key for key in candidateKeys if key[0] == candidateType
        }
        correct = len(typeTruth & typeCandidates)
        byType.append(
            TypeMetrics(
                candidate_type=candidateType,
                recommended=len(typeCandidates),
                correct=correct,
                missed=len(typeTruth - typeCandidates),
                false_positive=len(typeCandidates - typeTruth),
            )
        )

    decided = sum(
        1 for candidate in valid if candidate.status in DECIDED_STATUSES
    )
    adopted = sum(
        1 for candidate in valid if candidate.status in ADOPTED_STATUSES
    )
    return BaselineMetrics(
        truth_version=truth.version,
        scope_note=truth.scope_note,
        by_type=tuple(byType),
        total_recommended=len(candidateKeys),
        total_correct=len(truthKeys & candidateKeys),
        total_missed=len(truthKeys - candidateKeys),
        total_false_positive=len(candidateKeys - truthKeys),
        decided=decided,
        adopted=adopted,
        adoption_rate=(adopted / decided) if decided else None,
        elapsed_ms=elapsedMs,
    )


__all__ = [
    "ADOPTED_STATUSES",
    "BaselineMetrics",
    "DECIDED_STATUSES",
    "OntologyTruthSet",
    "TruthEntry",
    "TypeMetrics",
    "evaluateCandidates",
]
