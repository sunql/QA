"""P1-02 统一知识服务 —— **合并与排序**单测（T05）。

判据要点（对齐任务书 T05「对文档版本及片段稳定去重 / 可解释的秩融合 /
平局按稳定标识排序 / **保留冲突来源及分路排名**」）：

1. **稳定去重**：同一条知识（同版本 + 同片段 + **同内容**）被多路召回 ⇒ 只留一条，
   但**保留各来源通道**与**最佳名次**；
2. **冲突不吞**：同一条知识但**内容不同**（互相矛盾的条款）⇒ **各自保留**
   （上层 `conflicts.detectConflicts` 才能检出冲突）；
3. **可解释的秩融合**：不同分值尺度（向量距离 / 词项得分 / 命中强度）**不可直接比较**
   ⇒ 用**秩**（排名）融合，而不是把分数硬加；
4. **平局按稳定标识**：同分 ⇒ 按稳定标识 ⇒ **结果可复现**。

纯函数（无 IO）⇒ 不需要真实 PG。
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from app.services.knowledge.fusion import (
    FusionCandidate,
    FusedEvidence,
    fuseEvidence,
    stableKey,
)


@dataclass(frozen=True, slots=True)
class _Candidate:
    """测试替身：与被融合的知识条目同形。"""

    channel: str
    kind: str
    ref: str
    score: float = 0.5
    snippet: str = "条款正文"
    version: str = "v1"
    chunk: str = "c1"


def _c(channel: str, ref: str, **kw) -> _Candidate:
    return _Candidate(channel=channel, kind="DOCUMENT", ref=ref, **kw)


def test_stableKeyIgnoresChannel() -> None:
    """稳定键**不含通道** ⇒ 同一知识被多路召回时可合并（并保留来源通道）。"""
    assert stableKey(_c("RAG", "DOC-1")) == stableKey(_c("SQL", "DOC-1"))


def test_stableKeyDistinguishesVersions() -> None:
    """同 ref 不同版本 ⇒ 不同稳定键（版本是知识的一部分，旧版不与新版互相覆盖）。"""
    assert stableKey(_c("RAG", "DOC-1", version="v1")) != stableKey(
        _c("RAG", "DOC-1", version="v2")
    )


def test_stableKeyDistinguishesChunks() -> None:
    """同文档不同片段 ⇒ 不同稳定键（片段级去重，不是文档级）。"""
    assert stableKey(_c("RAG", "DOC-1", chunk="c1")) != stableKey(
        _c("RAG", "DOC-1", chunk="c2")
    )


def test_stableKeyIsDeterministic() -> None:
    assert stableKey(_c("RAG", "DOC-1")) == stableKey(_c("RAG", "DOC-1"))


def test_fusionMergesSameKnowledgeFromTwoChannels() -> None:
    """同一知识（同版本+同片段+同内容）被两路召回 ⇒ 合并成一条，但**保留来源通道**。"""
    result = fuseEvidence(
        [
            FusionCandidate(_c("RAG", "DOC-1"), payload="A", rank=1),
            FusionCandidate(_c("SQL", "DOC-1"), payload="A", rank=3),
        ]
    )

    assert len(result) == 1
    assert set(result[0].channels) == {"RAG", "SQL"}


def test_fusionKeepsConflictingContent() -> None:
    """同一 ref 但**内容不同**（互相矛盾的条款）⇒ **各自保留**（冲突不被去重吞掉）。"""
    result = fuseEvidence(
        [
            FusionCandidate(_c("RAG", "DOC-1", snippet="条款A"), payload="A", rank=1),
            FusionCandidate(_c("SQL", "DOC-1", snippet="条款B"), payload="B", rank=2),
        ]
    )

    assert len(result) == 2
    assert {item.payload for item in result} == {"A", "B"}


def test_fusionKeepsDifferentRefs() -> None:
    """不同 ref ⇒ 各自保留。"""
    result = fuseEvidence(
        [
            FusionCandidate(_c("RAG", "DOC-1"), payload="A", rank=1),
            FusionCandidate(_c("RAG", "DOC-2"), payload="B", rank=2),
        ]
    )

    assert len(result) == 2


def test_fusionRanksByRankNotRawScore() -> None:
    """不同分值尺度 ⇒ 按**秩**融合，不按原始分数硬比。

    词项路分数 0.9（命中权重和），向量路分数 0.2（1-distance）——不可直接比较；
    但向量路的 DOC-1 排第 1 ⇒ 融合后 DOC-1 应在向量路排第 2 的 DOC-2 之前。
    """
    result = fuseEvidence(
        [
            FusionCandidate(_c("RAG", "DOC-1", score=0.2), payload="A", rank=1),
            FusionCandidate(_c("RAG", "DOC-2", score=0.9), payload="B", rank=2),
        ]
    )

    assert [item.ref for item in result] == ["DOC-1", "DOC-2"]


def test_fusionOrdersByFusedRank() -> None:
    """融合后的顺序由**秩**决定（可解释）。"""
    result = fuseEvidence(
        [
            FusionCandidate(_c("RAG", "DOC-1"), payload="A", rank=1),
            FusionCandidate(_c("SQL", "DOC-2"), payload="B", rank=1),
            FusionCandidate(_c("RAG", "DOC-3"), payload="C", rank=2),
        ]
    )

    refs = [item.ref for item in result]
    assert refs.index("DOC-1") < refs.index("DOC-2")
    assert refs.index("DOC-1") < refs.index("DOC-3")


def test_fusionTieBreaksByStableKey() -> None:
    """同分 ⇒ 按稳定标识排序 ⇒ **结果可复现**。"""
    candidates = [
        FusionCandidate(_c("RAG", "DOC-B"), payload="B", rank=1),
        FusionCandidate(_c("RAG", "DOC-A"), payload="A", rank=1),
    ]

    first = fuseEvidence(candidates)
    second = fuseEvidence(list(reversed(candidates)))

    assert [item.ref for item in first] == ["DOC-A", "DOC-B"]
    assert [item.ref for item in first] == [item.ref for item in second]


def test_fusionIsDeterministicAcrossRuns() -> None:
    """同请求固定版本重复执行 ⇒ 结果稳定（任务书 T05 判据）。"""
    candidates = [
        FusionCandidate(_c("RAG", "DOC-2"), payload="B", rank=2),
        FusionCandidate(_c("RAG", "DOC-1"), payload="A", rank=1),
        FusionCandidate(_c("SQL", "DOC-3"), payload="C", rank=1),
    ]

    assert fuseEvidence(candidates) == fuseEvidence(candidates)


def test_fusionRespectsTopK() -> None:
    """条数上限 ⇒ 截断（由调用方显式传 topK）。"""
    candidates = [
        FusionCandidate(_c("RAG", f"DOC-{i}"), payload=str(i), rank=i) for i in range(5)
    ]

    result = fuseEvidence(candidates, topK=3)

    assert len(result) == 3


def test_fusionKeepsBestRankOfMerged() -> None:
    """合并后保留**最佳名次**那条载荷。"""
    result = fuseEvidence(
        [
            FusionCandidate(_c("RAG", "DOC-1"), payload="差", rank=3),
            FusionCandidate(_c("RAG", "DOC-1"), payload="好", rank=1),
        ]
    )

    assert len(result) == 1
    assert result[0].payload == "好"
    assert result[0].bestRank == 1


def test_fusionOfEmptyIsEmptyTuple() -> None:
    assert fuseEvidence([]) == ()


def test_fusionRejectsNonPositiveTopK() -> None:
    with pytest.raises(ValueError):
        fuseEvidence([], topK=0)


def test_fusedEvidenceExposesFusedScore() -> None:
    """融合分（用于解释排序），且**不跨通道比较原始分数**。"""
    result = fuseEvidence([FusionCandidate(_c("RAG", "DOC-1"), payload="A", rank=1)])

    assert result[0].fusedScore > 0
    assert isinstance(result[0], FusedEvidence)


def test_fusionOfSingleChannelKeepsSingleChannel() -> None:
    """单路 ⇒ 来源通道只有一个（不被凭空补齐）。"""
    result = fuseEvidence([FusionCandidate(_c("RAG", "DOC-1"), payload="A", rank=1)])

    assert result[0].channels == ("RAG",)
