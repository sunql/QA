"""P1-02 统一知识服务 —— **合并与排序**（T05）。

为什么不能直接加分数
--------------------
各路的分值**尺度不同**：向量路给的是 ``1 - distance``（[0,1] 连续值）、
词项路给的是**命中词项权重和**（整数、可到几十）、元数据路给的是**命中强度**。
把这些数直接相加 ⇒ 「词项多的那条」永远赢，与语义相关性无关。

⇒ 本模块用**秩融合**（Reciprocal Rank Fusion，RRF）：只用**名次**，不用分值
⇒ 跨尺度可比、可解释（能说清「因为它在向量路排第 1、词项路排第 3，所以排第 1」）。

三条纪律（对齐任务书 T05「保留冲突来源及分路排名」）
--------------------------------------------------
1. **稳定去重**：同一知识（版本 + 片段 + **内容**）被多路召回 ⇒ 合并成一条，
   但**保留来源通道集合**与**最佳名次**（不丢来源、不丢分路排名）；
2. **冲突不吞**：同一 ``ref`` 但**内容不同**（互相矛盾的条款）⇒ **各自保留**
   ⇒ 上层 `conflicts.detectConflicts` 才检得出冲突（去重把冲突吞掉 = 静默说谎）；
3. **平局按稳定标识**：同分 ⇒ 按稳定键排序 ⇒ **同请求重复执行结果稳定**。

纯函数（无 IO）⇒ 可直接单测。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

#: RRF 的平滑常数（标准取 60；越大越接近「只看名次不看差距」）。
RRF_K = 60

PayloadT = TypeVar("PayloadT")


@dataclass(frozen=True, slots=True)
class FusionCandidate(Generic[PayloadT]):
    """一路召回的**候选**（进融合前）。

    Attributes:
        item: 候选本体（带 ``channel``/``kind``/``ref`` 等属性的对象）。
        payload: 该候选的载荷（合并后被保留的那一份）。
        rank: 该候选在**本路**内的名次（1-based）—— 融合只看它，不看原始分值。
        route: 该候选的**来源路**（如 ``document`` / ``ontology``）。
            ⚠️ 与 ``item.channel`` **不是一回事**：``item.channel`` 是**知识的通道**
            （DOCUMENT / GRAPH …），``route`` 是**哪条路召回的它**
            ⇒ 「同一知识被两路召回」时，来源通道要记的是**路**。
            缺省 ⇒ 回退到 ``item.channel``（单路场景等价）。
    """

    item: Any
    payload: PayloadT
    rank: int
    route: str | None = None

    @property
    def sourceRoute(self) -> str:
        """来源路（缺省回退到 ``item.channel``）。"""
        if self.route is not None:
            return self.route
        return str(getattr(self.item, "channel", "") or "")


@dataclass(frozen=True, slots=True)
class FusedEvidence(Generic[PayloadT]):
    """融合后的一条证据。

    Attributes:
        item: 载荷本体（被保留的那条候选的 ``item``）。
        payload: 载荷。
        fusedScore: 融合分（RRF 加权和）—— 只用于**排序与解释**。
        channels: 命中它的**来源通道**集合（已排序）—— 可解释「为什么被选中」。
        bestRank: 各路中的**最佳名次**。
        stableKey: 稳定标识（去重与平局排序都用它）。
    """

    item: Any
    payload: PayloadT
    fusedScore: float
    channels: tuple[str, ...]
    bestRank: int
    stableKey: str

    @property
    def ref(self) -> str:
        """被融合条目的**引用**（排序与展示时用）。"""
        return str(getattr(self.item, "ref", "") or "")


def _contentFingerprint(item: Any) -> str:
    """内容指纹（归一后取 SHA-256 前 16 位）。

    为什么要内容进键：**同一条知识但内容不同** = 互相矛盾的条款
    ⇒ 必须各自保留（去重吞掉冲突 = 静默说谎）。
    """
    raw = str(getattr(item, "snippet", "") or "")
    normalized = "".join(raw.split()).lower()
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode()).hexdigest()[:16]


def stableKey(candidate: Any) -> str:
    """候选的**稳定标识**（去重键 + 平局排序键）。

    组成：``种类 / 引用 / 版本 / 发布 / 片段 / 内容指纹``。

    - **不含通道**：同一知识被多路召回时应当**合并**（并保留来源通道）——
      通道不是知识的一部分，是知识的**来源**；
    - **含版本**：同一条制度文档的**不同版本**是不同知识（旧版不与新版互相覆盖）；
    - **含发布**（V1.3 A01）：语义发布面的证据带 `releaseId` / `releaseVersion`
      ⇒ **不同发布版的同一条知识不互相覆盖**（各自保留版本与来源）；
      文档片段（`source=LIVE`）没有发布号 ⇒ 该段为空，不影响既有键。
    - **含片段**：同一文档的不同片段也是不同知识（条款级定位）；
    - **含内容指纹**：同 ref 但内容不同 ⇒ 互相矛盾 ⇒ 各自保留（冲突不被吞）。
    """
    kind = str(getattr(candidate, "kind", "") or "")
    ref = str(getattr(candidate, "ref", "") or "")
    version = str(getattr(candidate, "version", "") or "")
    if not version:
        version = str(getattr(candidate, "release_version", "") or "")
    release = str(getattr(candidate, "release_id", "") or "")
    chunk = str(getattr(candidate, "chunk", "") or "")
    return "/".join((kind, ref, version, release, chunk, _contentFingerprint(candidate)))


def _rrfScore(rank: int) -> float:
    """RRF 单路得分：``1 / (K + rank)``（名次越靠前得分越高）。"""
    return 1.0 / (RRF_K + max(1, rank))


def fuseEvidence(
    candidates: list[FusionCandidate[PayloadT]],
    *,
    topK: int | None = None,
) -> tuple[FusedEvidence[PayloadT], ...]:
    """把多路候选合并去重并排序（秩融合）。

    Args:
        candidates: 各路候选（**顺序不限** ⇒ 结果只由内容决定）。
        topK: 结果条数上限；`None` ⇒ 不截断。

    Returns:
        融合后的证据元组（按融合分降序；同分按稳定键升序 ⇒ **可复现**）。

    Raises:
        ValueError: `topK` 非正。
    """
    if topK is not None and topK < 1:
        raise ValueError(f"topK 必须 ≥1，实际：{topK}")

    merged: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        key = stableKey(candidate.item)
        entry = merged.get(key)
        if entry is None:
            merged[key] = {
                "candidate": candidate,
                "score": _rrfScore(candidate.rank),
                "channels": {candidate.sourceRoute},
                "bestRank": candidate.rank,
            }
            continue
        channels: set[str] = entry["channels"]
        channels.add(candidate.sourceRoute)
        if candidate.rank < entry["bestRank"]:
            # 名次更好 ⇒ 换载荷（保留**最佳名次**那条的内容）。
            merged[key] = {
                "candidate": candidate,
                "score": entry["score"] + _rrfScore(candidate.rank),
                "channels": channels,
                "bestRank": candidate.rank,
            }
        else:
            merged[key] = {
                "candidate": entry["candidate"],
                "score": entry["score"] + _rrfScore(candidate.rank),
                "channels": channels,
                "bestRank": entry["bestRank"],
            }

    fused = [
        FusedEvidence(
            item=entry["candidate"].item,
            payload=entry["candidate"].payload,
            fusedScore=entry["score"],
            channels=tuple(sorted(entry["channels"])),
            bestRank=entry["bestRank"],
            stableKey=key,
        )
        for key, entry in merged.items()
    ]
    # 排序：融合分降序 → 稳定键升序（**同分按稳定标识** ⇒ 结果可复现）。
    fused.sort(key=lambda item: (-item.fusedScore, item.stableKey))
    return tuple(fused[:topK] if topK is not None else fused)


__all__ = [
    "RRF_K",
    "FusionCandidate",
    "FusedEvidence",
    "fuseEvidence",
    "stableKey",
]
