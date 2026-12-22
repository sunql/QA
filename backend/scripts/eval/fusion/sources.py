"""A04.02 证据引用**来源可追溯性**登记册（单点事实）。

题库 ``evidence_refs`` 的每一条引用都必须能指回**仓库内的一个具体产物**，
否则该题的「来源可追溯」不成立 ⇒ 进缺件表。

登记项：

- ``refPrefix``：引用前缀（按最长前缀匹配）；
- ``artifact``：仓库内可核对的产物路径（或记录目录）；
- ``anchorVerifiable``：**锚点本身**能否在该产物里核验
  （例：``DOC-EVAL-002`` 在 ``golden.json`` 里有文档条目，
  但题库用的 ``#clause-N`` 锚点在该产物里只有页级锚点 ⇒ 不可核）；
- ``truthPending``：真值是否仍待业务确认（制度口径 / 占位值）。

⚠️ **登记 ≠ 已核验**：``anchorVerifiable=False`` 的引用必须进缺件表，
不得因为「文档存在」就当锚点已核。
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "EvidenceSource",
    "EVIDENCE_SOURCES",
    "sourceForRef",
    "splitRef",
]


@dataclass(frozen=True)
class EvidenceSource:
    """一条引用前缀的来源登记项。"""

    refPrefix: str
    artifact: str
    anchorVerifiable: bool
    truthPending: bool
    note: str


def _s(
    refPrefix: str,
    artifact: str,
    anchorVerifiable: bool,
    truthPending: bool = False,
    note: str = "",
) -> EvidenceSource:
    return EvidenceSource(
        refPrefix=refPrefix,
        artifact=artifact,
        anchorVerifiable=anchorVerifiable,
        truthPending=truthPending,
        note=note,
    )


#: 来源登记册（按前缀最长匹配排序见 ``sourceForRef``）。
EVIDENCE_SOURCES: tuple[EvidenceSource, ...] = (
    _s(
        "PROC-D",
        "backend/scripts/eval/fusion/procurement_fixture.py",
        True,
        True,
        "D1～D7 模拟夹具（任务书给定）；需采购确认后才算业务真值。",
    ),
    _s(
        "PROC-ANOMALY-SANITY",
        "backend/app/services/procurement_query_utils.py",
        True,
        True,
        "OPEN_QTY_SANITY_MAX=1_000_000 技术脏数据阈值；是否属业务口径待裁定（Q12）。",
    ),
    _s(
        "DOC-EVAL-001",
        "backend/scripts/eval/golden.json",
        True,
        True,
        "A5 检索金标 DOC-EVAL-001（中远供应链/冷轧钢板，c-001、c-002，expectedPages=[1]）；"
        "需确认条款仍然有效（Q9）。",
    ),
    _s(
        "DOC-EVAL-002",
        "backend/scripts/eval/golden.json",
        False,
        True,
        "golden.json 只有文档条目与**页级**锚点（expectedPages=[1]），"
        "题库用的 #clause-N 锚点在该产物里不存在 ⇒ 锚点不可核。",
    ),
    _s(
        "POLICY-PROC",
        "backend/scripts/eval/fusion/policy_fixture.py",
        True,
        True,
        "V1.5 INT-03 评测用制度副本（POLICY-PROC-001）："
        "可撤销文档（ai_context_enabled）夹具；**非业务真值**，需采购/法务确认后签署。",
    ),
    _s(
        "PERM-CACHE-VERSION",
        "Harness/changes/2026-12-15-p0-07-batch1/",
        True,
        True,
        "P0-07 权限版本变化即缓存失效（制度口径）；期望值仍待业务确认（Q11）。",
    ),
    _s(
        "PERM-COLUMN-MASK-AMOUNT",
        "Harness/changes/2026-12-15-p0-07-batch1/",
        True,
        True,
        "禁用列处理口径（制度口径）；期望值仍待业务确认（Q1 / Q11）。",
    ),
    _s(
        "PERM-EXPORT-WINDOW",
        "Harness/changes/2026-12-15-p0-09-batch1/",
        True,
        True,
        "P0-09 交付前复核 ⇒ 撤权后不交付（制度口径）；期望值仍待业务确认（Q11）。",
    ),
)


def splitRef(ref: str) -> tuple[str, str]:
    """拆分引用为 ``(文档/样本号, 锚点)``；无锚点时锚点为空串。"""
    text = (ref or "").strip()
    if "#" in text:
        head, _, tail = text.partition("#")
        return head.strip(), tail.strip()
    return text, ""


def sourceForRef(ref: str) -> EvidenceSource | None:
    """按引用取来源登记项；未登记 ⇒ ``None``（⇒ 来源不可追溯）。"""
    head, _ = splitRef(ref)
    best: EvidenceSource | None = None
    for source in EVIDENCE_SOURCES:
        if head.startswith(source.refPrefix) or ref.startswith(source.refPrefix):
            if best is None or len(source.refPrefix) > len(best.refPrefix):
                best = source
    return best
