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
        False,
        "D1～D7 模拟夹具（任务书给定）；2027-01-01 孙启琳签认（Q2～Q5 / Q7 / Q8 / Q10 裁定）"
        "为业务真值。",
    ),
    _s(
        "PROC-ANOMALY-SANITY",
        "backend/app/services/procurement_query_utils.py",
        True,
        False,
        "OPEN_QTY_SANITY_MAX=1_000_000 为技术脏数据阈值（非业务口径）；"
        "2027-01-01 孙启琳 Q12 裁定确认。",
    ),
    _s(
        "DOC-EVAL-001",
        "backend/scripts/eval/golden.json",
        True,
        False,
        "A5 检索金标 DOC-EVAL-001（中远供应链/冷轧钢板，c-001、c-002，expectedPages=[1]）；"
        "2027-01-01 孙启琳 Q9 裁定确认条款仍然有效（013 = 比例 0.003、014 = 比例 0.3）。",
    ),
    _s(
        "DOC-EVAL-002",
        "backend/scripts/eval/golden.json",
        False,
        False,
        "golden.json 只有文档条目与**页级**锚点（expectedPages=[1]），"
        "题库用的 #clause-N 锚点在该产物里不存在 ⇒ 锚点不可核；"
        "涉及题（015～020）已按 D-11 / D-17 书面驳回，不再签核。",
    ),
    _s(
        "POLICY-PROC",
        "backend/scripts/eval/fusion/policy_fixture.py",
        True,
        False,
        "V1.5 INT-03 评测用制度副本（POLICY-PROC-001）："
        "可撤销文档（ai_context_enabled）夹具；2027-01-01 孙启琳签认作评测用制度口径。",
    ),
    _s(
        "PERM-CACHE-VERSION",
        "Harness/changes/2026-12-15-p0-07-batch1/",
        True,
        False,
        "P0-07 权限版本变化即缓存失效（制度口径）；2027-01-01 孙启琳 Q11 裁定确认。",
    ),
    _s(
        "PERM-COLUMN-MASK-AMOUNT",
        "Harness/changes/2026-12-15-p0-07-batch1/",
        True,
        False,
        "禁用列处理口径（制度口径）；2027-01-01 孙启琳 Q1 / Q11 裁定确认。",
    ),
    _s(
        "PERM-EXPORT-WINDOW",
        "Harness/changes/2026-12-15-p0-09-batch1/",
        True,
        False,
        "P0-09 交付前复核 ⇒ 撤权后不交付（制度口径）；2027-01-01 孙启琳 Q11 裁定确认。",
    ),
    # —— Q4-A04 扩容（D-10，2027-01-01 孙启琳授权）新增来源 ——
    _s(
        "PROD-SAMPLE",
        "backend/app/services/answer_sample_service.py",
        True,
        False,
        "V1.5.1 总控 §9.1 生产双行样本（计划 100/50、完成 80/30）；"
        "2027-01-01 孙启琳 D-10 授权扩容引用为评测真值来源（生产业务口径另行确认）。",
    ),
    _s(
        "DOC-EVAL-015",
        "backend/scripts/eval/golden.json",
        True,
        False,
        "A5 检索金标 DOC-EVAL-015（供应商管理制度，p-001，第 1 页）；D-10 扩容引用。",
    ),
    _s(
        "DOC-EVAL-016",
        "backend/scripts/eval/golden.json",
        True,
        False,
        "A5 检索金标 DOC-EVAL-016（采购管理办法，p-003，第 1 页）；D-10 扩容引用。",
    ),
    _s(
        "DOC-EVAL-017",
        "backend/scripts/eval/golden.json",
        True,
        False,
        "A5 检索金标 DOC-EVAL-017（合同管理制度，p-006，第 1 页）；D-10 扩容引用。",
    ),
    _s(
        "DOC-EVAL-018",
        "backend/scripts/eval/golden.json",
        True,
        False,
        "A5 检索金标 DOC-EVAL-018（招标投标管理办法，p-008，第 1 页）；D-10 扩容引用。",
    ),
    _s(
        "DOC-EVAL-019",
        "backend/scripts/eval/golden.json",
        True,
        False,
        "A5 检索金标 DOC-EVAL-019（物资验收管理制度，p-009，第 1 页）；D-10 扩容引用。",
    ),
    _s(
        "DOC-EVAL-027",
        "backend/scripts/eval/golden.json",
        True,
        False,
        "A5 检索金标 DOC-EVAL-027（采购档案管理规定，p-019，第 1 页）；D-10 扩容引用。",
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
        if (
            head.startswith(source.refPrefix)
            or ref.startswith(source.refPrefix)
        ) and (best is None or len(source.refPrefix) > len(best.refPrefix)):
            best = source
    return best
