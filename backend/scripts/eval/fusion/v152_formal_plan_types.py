"""V1.5.2 A02 · 正式 28×4 计划的**类型与口径**（单一事实；**不代签**）。

口径名 ``formal40`` 沿用历史名（40 题题库），自 2027-01-01 起按**有效分母
28 题**（40 − 12 道书面驳回题 D-11/D-17）执行 ⇒ 28 × 4 = 112 唯一计划键。

## 两类阻断（退出码不同）

| 类别 | 退出码 | 含义 | 谁来修 |
|---|---|---|---|
| ``refuse`` | 2 | 输入**结构/技术**不合法（题数、键数、重复、缺身份、缺快照、缺锚点引用、获准规则登记不可解析、输出目录覆盖） | 技术侧（A02 / A03 / B02） |
| ``block`` | 3 | **业务未签认**（批准不足有效分母 28、争议未裁定、真值占位、锚点不可核、获准规则为空表） | 业务侧（D01 / D03） |

## 三种口径（**分别出目录、分别出统计**）

| 口径 | 题数 | 计划键 | 是否正式 | 是否要求业务签认 |
|---|---:|---:|---|---|
| ``diagnostic8`` | 8 | 32 | 否 | 否 |
| ``formal40`` | 28 | 112 | **是** | **是** |
| ``explore`` | 28 | 112 | 否（新参数实验单列） | 否 |

⚠️ 本模块**只读**：不写回 ``review_status`` / ``reviewer_ref``、**不代签**任何
题目、**不裁定**任何口径争议、不改任何既有证据。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scripts.eval.fusion.schema import MODES

__all__ = [
    "BLOCKER_COLUMNS",
    "FORMAL_CASE_COUNT",
    "FORMAL_KEY_COUNT",
    "FORMAL_MODE_COUNT",
    "PROFILES",
    "REJECTED_REVIEW_STATUS",
    "SEVERITY_BLOCK",
    "SEVERITY_REFUSE",
    "FormalPlan",
    "PlanBlocker",
    "PlanProfile",
    "blocker",
    "countBy",
    "effectiveFormalCases",
    "rejectedCaseIds",
]

#: 正式分母（G2 口径）：D-11/D-17 书面驳回 12 题后有效分母 = 40 − 12 = 28
#: （2027-01-01 用户裁定，按 28 × 4 = 112 唯一计划键执行）。
FORMAL_CASE_COUNT = 28

#: 正式名册的模式组数（00 / 10 / 01 / 11）。
FORMAL_MODE_COUNT = 4

#: 正式名册的唯一计划键数（题数 × 模式数）。
FORMAL_KEY_COUNT = FORMAL_CASE_COUNT * FORMAL_MODE_COUNT

#: 题库 ``review_status`` 的驳回态：D-11/D-17 驳回题不进正式/探索计划。
REJECTED_REVIEW_STATUS = "rejected"


def rejectedCaseIds(cases: list[dict[str, Any]]) -> set[str]:
    """题集中被书面驳回的题号集合（用于剔除题库级计划清单里的陈旧键）。"""
    return {
        str(case.get("case_id") or "")
        for case in cases
        if str(case.get("review_status") or "") == REJECTED_REVIEW_STATUS
    }


def effectiveFormalCases(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """正式/探索口径的有效题集（``review_status != "rejected"``）。

    计划行、唯一键与全部校验只对有效题集生效；驳回题仍留在
    ``cases.jsonl`` / ``plans.jsonl``（题库级清单，160 行），但不进正式分母。
    """
    return [
        case
        for case in cases
        if str(case.get("review_status") or "") != REJECTED_REVIEW_STATUS
    ]

#: 阻断严重级：``refuse`` ⇒ 技术侧输入非法；``block`` ⇒ 业务侧未签认。
SEVERITY_REFUSE = "refuse"
SEVERITY_BLOCK = "block"

#: 缺件明细表列。
BLOCKER_COLUMNS: tuple[str, ...] = (
    "code",
    "severity",
    "scope",
    "detail",
    "required_to_close",
)

#: **计划本体**类阻断（命中 ⇒ 计划键本身不可信 ⇒ 不出键文件）。
PLAN_INTEGRITY_CODES: frozenset[str] = frozenset(
    {
        "CASE_COUNT_MISMATCH",
        "DUPLICATE_CASE_ID",
        "KEY_COUNT_MISMATCH",
        "DUPLICATE_PLAN_KEY",
        "PLAN_FIXTURE_MISMATCH",
        "MISSING_IDENTITY",
        "INVALID_IDENTITY",
        "MISSING_SNAPSHOT",
        "MISSING_ANCHOR_REF",
    }
)


@dataclass(frozen=True)
class PlanProfile:
    """一次计划的口径（题数 / 是否正式 / 是否要求业务签认）。"""

    name: str
    official: bool
    requireApproval: bool
    expectedCaseCount: int
    expectedKeyCount: int
    note: str

    def toDict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "official": self.official,
            "require_approval": self.requireApproval,
            "expected_case_count": self.expectedCaseCount,
            "expected_key_count": self.expectedKeyCount,
            "note": self.note,
        }


#: 三种口径**分别出目录、分别出统计**（禁止互相覆盖）。
PROFILES: dict[str, PlanProfile] = {
    "diagnostic8": PlanProfile(
        name="diagnostic8",
        official=False,
        requireApproval=False,
        expectedCaseCount=8,
        expectedKeyCount=8 * FORMAL_MODE_COUNT,
        note="8 题诊断口径（R17 预跑同集：6 采购数据运行样本 + 2 合同事实题）；非正式成绩。",
    ),
    "formal40": PlanProfile(
        name="formal40",
        official=True,
        requireApproval=True,
        expectedCaseCount=FORMAL_CASE_COUNT,
        expectedKeyCount=FORMAL_KEY_COUNT,
        note=(
            "正式口径（口径名沿用历史名 formal40；自 2027-01-01 起按有效分母 28 题执行：D-11/D-17 驳回 12 题后 40 − 12 = 28 题 × 4 组 = 112 条唯一主记录）。"
        ),
    ),
    "explore": PlanProfile(
        name="explore",
        official=False,
        requireApproval=False,
        expectedCaseCount=FORMAL_CASE_COUNT,
        expectedKeyCount=FORMAL_KEY_COUNT,
        note="新参数探索口径（28 题有效题集 × 4 组 = 112 键；统一语义开关等新参数单列）；**非正式**，不得作为成绩。",
    ),
}


@dataclass(frozen=True)
class PlanBlocker:
    """一条阻断（机器可读；``severity`` 决定退出码归属）。"""

    code: str
    severity: str
    scope: str
    detail: str
    requiredToClose: str

    def toDict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "scope": self.scope,
            "detail": self.detail,
            "required_to_close": self.requiredToClose,
        }


@dataclass
class FormalPlan:
    """一次计划构建的结果（计划行 + 唯一键 + 阻断 + 统计）。"""

    profile: PlanProfile
    rows: list[dict[str, Any]] = field(default_factory=list)
    keys: tuple[str, ...] = ()
    blockers: list[PlanBlocker] = field(default_factory=list)

    @property
    def uniqueKeys(self) -> tuple[str, ...]:
        return tuple(sorted(set(self.keys)))

    @property
    def refuseBlockers(self) -> list[PlanBlocker]:
        return [item for item in self.blockers if item.severity == SEVERITY_REFUSE]

    @property
    def blockBlockers(self) -> list[PlanBlocker]:
        return [item for item in self.blockers if item.severity == SEVERITY_BLOCK]

    @property
    def planIntegrityOk(self) -> bool:
        """计划本体（题数 / 键数 / 唯一性 / 逐题必备字段）是否成立。"""
        return not any(item.code in PLAN_INTEGRITY_CODES for item in self.blockers)

    def summary(self) -> dict[str, Any]:
        """统计摘要（**不含**任何凭据）。"""
        caseIds = sorted({str(row.get("case_id") or "") for row in self.rows})
        return {
            "profile": self.profile.toDict(),
            "case_count": len(caseIds),
            "key_count": len(self.keys),
            "unique_key_count": len(self.uniqueKeys),
            "modes": list(MODES),
            "case_ids": caseIds,
            "plan_integrity_ok": self.planIntegrityOk,
            "blocker_count": len(self.blockers),
            "refuse_count": len(self.refuseBlockers),
            "block_count": len(self.blockBlockers),
            "by_blocker_code": countBy(self.blockers),
            "official": self.profile.official,
            "note": (
                "正式计划**不等于**正式成绩：只有业务签认齐备且闸门全开时才允许执行；"
                "本模块不代签、不裁定争议、不覆盖既有证据。"
            ),
        }


def countBy(blockers: list[PlanBlocker]) -> dict[str, int]:
    """阻断按原因码计数。"""
    counts: dict[str, int] = {}
    for item in blockers:
        counts[item.code] = counts.get(item.code, 0) + 1
    return counts


def blocker(
    code: str, severity: str, scope: str, detail: str, required: str
) -> PlanBlocker:
    """构造一条阻断（不可变）。"""
    return PlanBlocker(
        code=code,
        severity=severity,
        scope=scope,
        detail=detail,
        requiredToClose=required,
    )
