"""A04.01 口径争议登记册（审批册 §5 的 12 项，**单点事实**）。

数据来源：``Harness/changes/2026-12-15-p1-09-batch1/approval-dossier.md`` 第 5 节
（Q1～Q12）与第 6.3 节（批次划分与签核角色）。

**本模块只登记，不代签。** 争议未决 ⇒ 相关题不得计为业务批准；
「登记了争议」不等于「争议已解决」。

裁定只由**业务**回写 :data:`DISPUTE_RESOLUTIONS`（2027-01-01 孙启琳裁定 12 项，
见 ``Harness/changes/2027-01-01-q4-signing-and-rulings/decision-signing-and-disputes.md``）；
未登记裁定的争议仍按「未裁定」处理。

关系三类：

- ``direct``：**影响**题号（审批册原文列出的题号）；
- ``linked``：**连带**影响题号（审批册原文「连带」括注）；
- ``mentioned``：审批册问题文本里提到、但未列入「影响」的题号（照录，不进影响面）。

责任人取审批册第 7 节签核区与第 6.3 节批次前置条件，格式 ``角色 / 角色``。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = [
    "Dispute",
    "DisputeResolution",
    "DISPUTES",
    "DISPUTE_CODES",
    "DISPUTES_BY_DOMAIN",
    "DISPUTE_RESOLUTIONS",
    "disputeByCode",
    "disputeResolutionOf",
    "disputesForCase",
    "disputesForDomain",
    "isDisputeResolved",
    "relationOf",
]


@dataclass(frozen=True)
class Dispute:
    """一条口径争议登记项。"""

    code: str
    title: str
    question: str
    owner: str
    directCases: tuple[str, ...]
    linkedCases: tuple[str, ...] = ()
    mentionedCases: tuple[str, ...] = ()
    impact: str = ""

    def affectedCases(self) -> tuple[str, ...]:
        """全部受影响题号（影响 + 连带），去重且保持登记顺序。"""
        seen: list[str] = []
        for caseId in (*self.directCases, *self.linkedCases):
            if caseId not in seen:
                seen.append(caseId)
        return tuple(seen)


def _d(
    code: str,
    title: str,
    question: str,
    owner: str,
    directCases: tuple[str, ...],
    linkedCases: tuple[str, ...] = (),
    mentionedCases: tuple[str, ...] = (),
    impact: str = "",
) -> Dispute:
    return Dispute(
        code=code,
        title=title,
        question=question,
        owner=owner,
        directCases=directCases,
        linkedCases=linkedCases,
        mentionedCases=mentionedCases,
        impact=impact,
    )


#: 12 项口径争议（审批册 §5 原文登记）。
DISPUTES: tuple[Dispute, ...] = (
    _d(
        "Q1",
        "金额口径是否含税",
        "金额类期望（总监审批阈值、逾期金额汇总）按含税还是不含税计？"
        "D1～D7 只有件数、没有金额，金额类期望无法由夹具推出。",
        "法务 / 合同负责人",
        ("FUSION-015", "FUSION-030"),
        impact="审批阈值可能整体偏移一个量级；FUSION-030 的期望值无法定稿。",
    ),
    _d(
        "Q2",
        "逾期起算点与「今日到期」是否算逾期",
        "承诺交期当天是否即算逾期？现口径为 promised_at < as_of（D2 交期=当天 ⇒ 不逾期），"
        "且 as_of 是单点快照；若业务要自然月或滚动窗口口径，题干需改写为区间问题。",
        "采购业务负责人",
        ("FUSION-011", "FUSION-036"),
        (
            "FUSION-001",
            "FUSION-002",
            "FUSION-003",
            "FUSION-004",
            "FUSION-005",
            "FUSION-009",
            "FUSION-010",
            "FUSION-012",
        ),
        impact="若改为「当天即逾期」，D2（40 件）进入逾期集 ⇒ A 组织变 3 行 100 件、"
        "A+B 变 4 行 180 件，本题组十余题期望值同时失效。",
    ),
    _d(
        "Q3",
        "逾期三条件与净未交量口径",
        "是否严格按「未关闭 ∧ 承诺交期早于基准日 ∧ 净未交量 > 0」三条件？"
        "净未交 = 订量 − (收货 − 冲销)？部分收货、多次收货、超收如何处理？",
        "采购业务负责人 / 数据 / 口径负责人",
        (
            "FUSION-001",
            "FUSION-003",
            "FUSION-009",
            "FUSION-010",
            "FUSION-011",
            "FUSION-023",
        ),
        impact="D6 若不扣冲销 ⇒ 欠 20 件而非 30 件，A 组织 50 件而非 60 件；"
        "口径不统一会让不同题给出互不相容的答案。",
    ),
    _d(
        "Q4",
        "已关闭订单行是否排除",
        "D7（交期 12-10、订 20、收 0、已关闭）排除在逾期之外，是否为业务要求？"
        "已关闭但未交清的欠料是否另设台账？",
        "采购业务负责人",
        ("FUSION-007", "FUSION-035"),
        ("FUSION-001", "FUSION-003"),
        impact="若已关闭行要计入逾期，A 组织变 3 行 80 件、A+B 变 4 行 160 件，"
        "且「逾期清单」与「未交清单」两套口径混用。",
    ),
    _d(
        "Q5",
        "缺承诺交期的订单行归类",
        "D4（订 20、收 0、交期为空）单列异常既不算逾期也不算今日不逾期 —— "
        "是否就是业务要求？是否需要人工兜底提示？",
        "采购业务负责人",
        ("FUSION-008", "FUSION-026", "FUSION-034"),
        ("FUSION-001",),
        impact="若业务要求「缺交期视同逾期」，A 组织变 3 行 80 件；异常类题目也无法确定归类数。",
    ),
    _d(
        "Q6",
        "跨组织可见性与全局汇总权限",
        "身份 role=purchaser;org=A 能否汇总 B 组织数据？"
        "FUSION-003 期望 140 件（A+B 全局）、FUSION-004 期望 110 件（供应商甲含 D5）、"
        "FUSION-005 期望 80 件（D5 属 B 组织），三题都超出 A 组织可见范围。",
        "采购业务负责人 / 安全 / 权限负责人",
        ("FUSION-003", "FUSION-004", "FUSION-005"),
        ("FUSION-022", "FUSION-024"),
        impact="同一题在「应该能看到」与「应该看不到」下期望值分别是 140 与 60；"
        "不裁定则这三题永远无法签核，且会与生产 ACL 行为冲突。",
    ),
    _d(
        "Q7",
        "供应商口径（是否跨组织合并计）",
        "供应商甲的「逾期欠交」是否跨组织合并（D1+D5=110 件）？是否包含已关闭 / 异常行？"
        "同一供应商跨组织的合计与全局合计是否必须一致？",
        "采购业务负责人",
        ("FUSION-004", "FUSION-002", "FUSION-009", "FUSION-025"),
        impact="供应商维度的榜单与拆分题期望值互相矛盾（FUSION-009 拆出甲 30，"
        "FUSION-004 却以甲 110 件居首）；供应商口径还会外溢到 KPI 口径。",
    ),
    _d(
        "Q8",
        "采购员个人可见范围（SELF 行谓词）",
        "采购员甲的个人可见订单行范围如何界定？追问时是否保持同一行谓词？",
        "采购业务负责人",
        ("FUSION-012", "FUSION-038"),
        impact="个人视角题与组织视角题期望值无法对齐；追问继承链的行为不可预期。",
    ),
    _d(
        "Q9",
        "合同条款真值（016～020 为占位，013～015 需确认仍有效）",
        "质量异议期限 7 天、付款节点 3 个、免责情形 2 条、罚则适用前提 1 条、"
        "冲突优先级（制度 vs 合同）均为占位值；013（扣款 0.3%/天）、014（预付款 30%）、"
        "015（总监审批 3000 万）复用既有金标，需确认仍然有效。",
        "法务 / 合同负责人",
        (
            "FUSION-013",
            "FUSION-014",
            "FUSION-015",
            "FUSION-016",
            "FUSION-017",
            "FUSION-018",
            "FUSION-019",
            "FUSION-020",
        ),
        impact="占位值一旦被当成真值签署，会把错误数字固化进评测基线，"
        "后续所有模型都被按错误标准打分；这类「数字被改写」的风险最高。",
    ),
    _d(
        "Q10",
        "数据冲突时以哪一侧为准",
        "同一订单行在采购台账与到货台账数量不一致时，逾期判定以哪侧为准？"
        "净收货口径（收货 − 冲销）是否为唯一口径？",
        "数据 / 口径负责人",
        ("FUSION-021", "FUSION-023"),
        ("FUSION-010",),
        impact="冲突判定无唯一答案，系统可以给出两个都「合理」的数，评测无法判对错。",
    ),
    _d(
        "Q11",
        "权限撤权后的行为口径",
        "撤权后历史查询结果能否复用（029）；金额列被禁用后汇总应如何呈现（030）；"
        "撤权发生在 PDF 生成与交付之间是否仍交付（031）；"
        "负例场景「撤权后」「仅采购域权限」是否与实际撤权/域授权方式一致（027、028、032）。",
        "安全 / 权限负责人",
        (
            "FUSION-027",
            "FUSION-028",
            "FUSION-029",
            "FUSION-030",
            "FUSION-031",
            "FUSION-032",
        ),
        impact="安全类期望可能被「合理化」通过（例如拒答但给出缓存旧结果）；"
        "deny 题一旦被放宽，题库将失去防越权能力。",
    ),
    _d(
        "Q12",
        "追问继承与脏数据阈值口径",
        "追问是否继承上一轮的组织范围 / 行范围 / 证据引用（037、038、040）；"
        "策略收窄后是否必须重算（039）；净未交量异常偏大的阈值（1e6）排除规则"
        "是否属业务口径（033）。",
        "数据 / 口径负责人 / 会话 / 追问产品负责人",
        ("FUSION-033", "FUSION-037", "FUSION-038", "FUSION-040"),
        mentionedCases=("FUSION-039",),
        impact="多轮会话的答案继承行为不可预期；阈值若属业务口径（而非技术脏数据阈值），"
        "错误数据会被当作正常欠交计入逾期。",
    ),
)

#: 争议编号序（Q1～Q12）。
DISPUTE_CODES: tuple[str, ...] = tuple(dispute.code for dispute in DISPUTES)

#: 域 → 相关争议（**按域归集**，供名册候选题标注待补争议）。
#: 依据：审批册 §5 各争议的影响域 + §6.3 批次划分。
DISPUTES_BY_DOMAIN: dict[str, tuple[str, ...]] = {
    "采购数据": ("Q1", "Q2", "Q3", "Q4", "Q5", "Q7", "Q8"),
    "采购条款": ("Q1", "Q9"),
    "数据冲突": ("Q6", "Q10"),
    "权限撤权": ("Q11",),
    "数据异常": ("Q5", "Q12"),
    "追问继承": ("Q12",),
}


def disputesForDomain(domain: str) -> tuple[Dispute, ...]:
    """某业务域相关的争议（按登记顺序）。"""
    codes = DISPUTES_BY_DOMAIN.get(domain, ())
    return tuple(disputeByCode(code) for code in codes)


def disputeByCode(code: str) -> Dispute:
    """按编号取争议登记项；未登记的编号抛 ``KeyError``（不静默返回空）。"""
    for dispute in DISPUTES:
        if dispute.code == code:
            return dispute
    raise KeyError(f"未登记的口径争议编号：{code}")


def relationOf(dispute: Dispute, caseId: str) -> str | None:
    """题号与争议的关系（``direct`` / ``linked`` / ``mentioned`` / None）。"""
    if caseId in dispute.directCases:
        return "direct"
    if caseId in dispute.linkedCases:
        return "linked"
    if caseId in dispute.mentionedCases:
        return "mentioned"
    return None


def disputesForCase(caseId: str) -> tuple[tuple[Dispute, str], ...]:
    """某题涉及的全部争议（按登记顺序）；关系取 ``direct`` / ``linked`` / ``mentioned``。"""
    hits: list[tuple[Dispute, str]] = []
    for dispute in DISPUTES:
        relation = relationOf(dispute, caseId)
        if relation is not None:
            hits.append((dispute, relation))
    return tuple(hits)


# ---------------------------------------------------------------------------
# 业务裁定（2027-01-01，孙启琳 —— 五类业务签核角色兼任）
# ---------------------------------------------------------------------------

#: 裁定记录的仓库内路径（逐项裁定的原文出处）。
RESOLUTION_RECORD = (
    "Harness/changes/2027-01-01-q4-signing-and-rulings/"
    "decision-signing-and-disputes.md"
)

#: 裁定人（孙启琳，兼任五类业务签核角色）。
RESOLVER = "孙启琳"

#: 裁定日期。
RESOLVED_AT = "2027-01-01"


@dataclass(frozen=True)
class DisputeResolution:
    """一条口径争议的**业务裁定**（结论 + 裁定人 + 日期 + 记录出处）。"""

    code: str
    ruling: str
    decidedBy: str = RESOLVER
    decidedAt: str = RESOLVED_AT
    recordRef: str = RESOLUTION_RECORD

    def toDict(self) -> dict[str, Any]:
        return {
            "dispute_code": self.code,
            "ruling": self.ruling,
            "decided_by": self.decidedBy,
            "decided_at": self.decidedAt,
            "record_ref": self.recordRef,
        }


def _r(code: str, ruling: str) -> tuple[str, DisputeResolution]:
    return code, DisputeResolution(code=code, ruling=ruling)


#: 12 项口径争议的业务裁定（键 = 争议编号）。**只登记已签发的裁定**。
DISPUTE_RESOLUTIONS: dict[str, DisputeResolution] = dict(
    (
        _r(
            "Q1",
            "金额类口径一律按**不含税**（价目表口径）计，题干须写明含税 / 不含税；"
            "当前批次无有效金额题（FUSION-015 / 030 已驳回），本裁定约束后续补题。",
        ),
        _r(
            "Q2",
            "维持现口径：承诺交期 ``promised_at < as_of``（交期当天不逾期）；"
            "基准日 ``as_of=2026-12-14`` 为单点快照，不做自然月 / 滚动窗口改写。",
        ),
        _r(
            "Q3",
            "严格按三条件：未关闭 ∧ 承诺交期早于基准日 ∧ 净未交量 > 0；"
            "净未交量 = 订量 − (累计收货 − 冲销)；净未交量 ≤ 0（含超收 / 已结清）不计入逾期。",
        ),
        _r(
            "Q4",
            "已关闭订单行排除在逾期之外（D7 排除）；"
            "已关闭但未交清的欠料另设「未交清单」台账，不并入逾期口径。",
        ),
        _r(
            "Q5",
            "缺承诺交期的订单行单列异常（既不算逾期，也不算今日不逾期），并需人工兜底提示。",
        ),
        _r(
            "Q6",
            "默认按组织隔离；跨组织汇总须显式扩权。FUSION-003 / 004 / 005 的评测身份为"
            "已获跨组织汇总授权的 ``role=purchaser;org=A+B``（可见 A、B 两组织）；"
            "期望值 140 / 110 / 80 不变。",
        ),
        _r(
            "Q7",
            "供应商维度默认按组织内合并计（A 组织内甲 30 件，FUSION-009 口径）；"
            "跨组织合并（甲 110 件）只对已获跨组织授权的身份成立（FUSION-004 按 Q6 授权身份）；"
            "已关闭 / 异常行不计入供应商逾期合计。",
        ),
        _r(
            "Q8",
            "采购员甲的个人可见范围 = 本组织内与甲关联的订单行（SELF 行谓词）；"
            "追问保持同一行谓词（继承）。",
        ),
        _r(
            "Q9",
            "以合同原文为准：FUSION-013 扣款 0.3%/天 = 比例 0.003；"
            "FUSION-014 预付款 = 比例 0.3（30%）—— 均确认有效（承接 D-03）；"
            "FUSION-015～020 已按 D-11 / D-17 书面驳回，不再签核（残项仅法务复核）。",
        ),
        _r(
            "Q10",
            "以采购台账（订单 + 收货 / 冲销台账）为准；净收货口径（收货 − 冲销）为唯一口径；"
            "台账不一致时以采购台账为准并记冲突。",
        ),
        _r(
            "Q11",
            "撤权后不得复用历史结果（须按当前授权重算或拒答）；金额列被禁用时不得呈现金额"
            "（只呈现「列已禁用」）；撤权发生在 PDF 生成与交付之间 ⇒ 交付前复核，失权即不交付；"
            "deny 负例（027 / 028 / 032）与实际撤权 / 域授权方式一致。",
        ),
        _r(
            "Q12",
            "追问继承上一轮的组织范围 / 行范围 / 证据引用；策略收窄后必须按当前策略重算"
            "（不复用旧允许）；净未交量 1e6 阈值为技术脏数据阈值（非业务口径），"
            "命中即剔除、不计入业务逾期。",
        ),
    )
)


def disputeResolutionOf(code: str) -> DisputeResolution | None:
    """争议的业务裁定；未裁定 ⇒ ``None``（**不静默当作已裁定**）。"""
    return DISPUTE_RESOLUTIONS.get((code or "").strip())


def isDisputeResolved(code: str) -> bool:
    """该争议是否已有业务裁定。"""
    return disputeResolutionOf(code) is not None
