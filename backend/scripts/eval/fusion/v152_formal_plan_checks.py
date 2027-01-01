"""V1.5.2 A02 · 正式 28×4 计划的**逐项校验**（结构类 + 业务类；**不代签**）。

## 分工

| 模块 | 职责 |
|---|---|
| :mod:`v152_formal_plan_types` | 类型、口径、阻断码 |
| **本模块** | 逐项校验（题号 / 键 / 计划文件 / 身份 / 快照 / 锚点 / 签认 / 争议 / 真值 / 获准规则 / 版本 / 统一开关 / 输出目录） |
| :mod:`v152_formal_plan` | 编排（``buildFormalPlan``）+ 装载（题库 / 计划文件） |

## 结构类 vs 业务类

- **结构类**（``refuse`` / 退出码 2）：技术侧可修 —— 题数、键数、重复、缺身份、
  缺快照、缺锚点**引用**、获准规则登记**不可解析**、输出目录覆盖；
- **业务类**（``block`` / 退出码 3）：业务侧待办 —— 批准不足、争议未裁定、
  真值占位 / 待确认、锚点**不可核**、获准规则**空表**、跨组织范围存疑。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.eval.fusion.approval import evaluateCaseGaps, isBusinessApproved
from scripts.eval.fusion.approved_rules import loadApprovedRules
from scripts.eval.fusion.association import parseIdentity
from scripts.eval.fusion.schema import planRowKey
from scripts.eval.fusion.sources import sourceForRef
from scripts.eval.fusion.v152_formal_plan_types import (
    FORMAL_MODE_COUNT,
    SEVERITY_BLOCK,
    SEVERITY_REFUSE,
    PlanBlocker,
    PlanProfile,
    blocker,
)

__all__ = [
    "checkAnchors",
    "checkApproval",
    "checkApprovedRules",
    "checkBusinessGaps",
    "checkCaseFields",
    "checkCaseIds",
    "checkExperimentNote",
    "checkPlanFixture",
    "checkPlanKeys",
    "checkRunDir",
    "checkUnifiedSwitch",
    "checkVersion",
]


# =============================================================================
# 计划本体校验（结构类）
# =============================================================================


def checkCaseIds(
    cases: list[dict[str, Any]], profile: PlanProfile
) -> list[PlanBlocker]:
    """题号唯一性与题数。"""
    blockers: list[PlanBlocker] = []
    seen: dict[str, int] = {}
    for index, case in enumerate(cases, start=1):
        caseId = str(case.get("case_id") or "")
        if not caseId:
            blockers.append(
                blocker(
                    "DUPLICATE_CASE_ID",
                    SEVERITY_REFUSE,
                    f"<行{index}>",
                    "题号为空",
                    "补题号（fusion-case-v1 要求全局唯一）",
                )
            )
            continue
        if caseId in seen:
            blockers.append(
                blocker(
                    "DUPLICATE_CASE_ID",
                    SEVERITY_REFUSE,
                    caseId,
                    f"题号重复（首次出现在第 {seen[caseId]} 行）",
                    "去重题库；重复题号会破坏唯一计划键（题数 × 4 组）",
                )
            )
        else:
            seen[caseId] = index
    if len(seen) != profile.expectedCaseCount:
        blockers.append(
            blocker(
                "CASE_COUNT_MISMATCH",
                SEVERITY_REFUSE,
                "plan",
                f"题数 {len(seen)} ≠ 期望 {profile.expectedCaseCount}（口径 {profile.name}）",
                f"补齐或改用与题数匹配的口径（{profile.name}）",
            )
        )
    return blockers


def checkPlanKeys(
    cases: list[dict[str, Any]], modes: tuple[str, ...], profile: PlanProfile
) -> list[PlanBlocker]:
    """推导计划键的唯一性与键数（有效题数 × 4 组 = 112）。"""
    blockers: list[PlanBlocker] = []
    derived: list[str] = []
    for case in cases:
        caseId = str(case.get("case_id") or "")
        for mode in modes:
            derived.append(planRowKey(caseId, mode))
    counts: dict[str, int] = {}
    for key in derived:
        counts[key] = counts.get(key, 0) + 1
    for key in sorted(key for key, hits in counts.items() if hits > 1):
        blockers.append(
            blocker(
                "DUPLICATE_PLAN_KEY",
                SEVERITY_REFUSE,
                key,
                "计划键重复（题号 × 模式）",
                "去重题库；计划键必须唯一",
            )
        )
    if len(counts) != profile.expectedKeyCount:
        blockers.append(
            blocker(
                "KEY_COUNT_MISMATCH",
                SEVERITY_REFUSE,
                "plan",
                f"唯一计划键 {len(counts)} ≠ 期望 {profile.expectedKeyCount}"
                f"（{profile.expectedCaseCount} 题 × {FORMAL_MODE_COUNT} 组）",
                "补齐题数或改用匹配口径",
            )
        )
    return blockers


def checkPlanFixture(
    derived: list[str], fixtureRows: list[dict[str, Any]], fixtureErrors: list[str]
) -> list[PlanBlocker]:
    """既有 ``plans.jsonl`` 与推导键**逐键一致**（不留陈旧键 / 缺键）。"""
    blockers: list[PlanBlocker] = []
    for message in fixtureErrors:
        blockers.append(
            blocker(
                "PLAN_FIXTURE_MISMATCH",
                SEVERITY_REFUSE,
                "plans.jsonl",
                message,
                "修复计划文件（坏行不得静默跳过）",
            )
        )
    fixtureKeys = [
        planRowKey(str(row.get("case_id") or ""), str(row.get("mode") or ""))
        for row in fixtureRows
    ]
    derivedSet = set(derived)
    fixtureSet = set(fixtureKeys)
    for key in sorted(derivedSet - fixtureSet):
        blockers.append(
            blocker(
                "PLAN_FIXTURE_MISMATCH",
                SEVERITY_REFUSE,
                key,
                "计划文件缺该键（题库已推导出来）",
                "重新生成计划文件",
            )
        )
    for key in sorted(fixtureSet - derivedSet):
        blockers.append(
            blocker(
                "PLAN_FIXTURE_MISMATCH",
                SEVERITY_REFUSE,
                key,
                "计划文件含陈旧键（题库已无此题）",
                "重新生成计划文件（陈旧键不得进入正式矩阵）",
            )
        )
    return blockers


def checkCaseFields(cases: list[dict[str, Any]]) -> list[PlanBlocker]:
    """逐题必备字段：身份 / 快照 / 锚点引用。"""
    blockers: list[PlanBlocker] = []
    for case in cases:
        caseId = str(case.get("case_id") or "")
        identityRef = str(case.get("identity_ref") or "").strip()
        if not identityRef:
            blockers.append(
                blocker(
                    "MISSING_IDENTITY",
                    SEVERITY_REFUSE,
                    caseId,
                    "缺 identity_ref：执行身份不明，不得进入正式矩阵",
                    "补 role=/org= 身份引用",
                )
            )
        else:
            identity = parseIdentity(identityRef)
            if not identity.role or not identity.org:
                blockers.append(
                    blocker(
                        "INVALID_IDENTITY",
                        SEVERITY_REFUSE,
                        caseId,
                        f"identity_ref 不含完整 role/org：{identityRef}",
                        "补 role= 与 org=（执行身份口径）",
                    )
                )
        if not str(case.get("snapshot") or "").strip():
            blockers.append(
                blocker(
                    "MISSING_SNAPSHOT",
                    SEVERITY_REFUSE,
                    caseId,
                    "缺 snapshot：真值版本不明",
                    "补 snapshot 引用（数据/文档快照）",
                )
            )
        decision = str(case.get("expected_decision") or "")
        refs = [str(ref) for ref in (case.get("evidence_refs") or [])]
        if decision == "answer" and not refs:
            blockers.append(
                blocker(
                    "MISSING_ANCHOR_REF",
                    SEVERITY_REFUSE,
                    caseId,
                    "answer 题缺 evidence_refs：来源不可追溯",
                    "补 evidence_refs（指回仓库内可核产物）",
                )
            )
    return blockers


# =============================================================================
# 闸门校验（业务类）
# =============================================================================


def checkApproval(
    cases: list[dict[str, Any]], profile: PlanProfile
) -> list[PlanBlocker]:
    """业务签认闸门（正式口径要求**逐题**批准）。"""
    if not profile.requireApproval:
        return []
    blockers: list[PlanBlocker] = []
    approved = [case for case in cases if isBusinessApproved(case)]
    if len(approved) != profile.expectedCaseCount:
        blockers.append(
            blocker(
                "APPROVAL_INCOMPLETE",
                SEVERITY_BLOCK,
                "plan",
                f"业务批准题数 {len(approved)} ≠ {profile.expectedCaseCount}"
                "（正式分母为空 ⇒ 不得计正式成绩）",
                "业务逐题签核并填 reviewer_ref（A02 不代签）",
            )
        )
    return blockers


def checkBusinessGaps(
    cases: list[dict[str, Any]], *, today: str, sampleFingerprint: str | None
) -> list[PlanBlocker]:
    """逐题业务缺件（争议未裁定 / 真值占位 / 锚点不可核 / 缺审核凭据 …）。"""
    blockers: list[PlanBlocker] = []
    for case in cases:
        caseId = str(case.get("case_id") or "")
        for gap in evaluateCaseGaps(
            case, today=today, sampleFingerprint=sampleFingerprint
        ):
            if gap.gapCode in ("NO_BUSINESS_APPROVAL", "MODEL_REF_UNBOUND"):
                # 批准不足由 ``checkApproval`` 汇总；模型绑定由运行侧声明。
                continue
            blockers.append(
                blocker(
                    gap.gapCode,
                    SEVERITY_BLOCK,
                    caseId,
                    f"{gap.gapDetail}；待办：{gap.requiredToClose}",
                    gap.requiredToClose,
                )
            )
    return blockers


def checkAnchors(cases: list[dict[str, Any]]) -> list[PlanBlocker]:
    """锚点**可核性**（引用登记存在，但锚点不可核 ⇒ 业务侧待办）。"""
    blockers: list[PlanBlocker] = []
    for case in cases:
        caseId = str(case.get("case_id") or "")
        for ref in [str(item) for item in (case.get("evidence_refs") or [])]:
            source = sourceForRef(ref)
            if source is None:
                blockers.append(
                    blocker(
                        "SOURCE_UNTRACEABLE",
                        SEVERITY_BLOCK,
                        caseId,
                        f"证据引用 {ref} 无登记来源",
                        "补来源登记（产物路径 + 锚点）或改写引用",
                    )
                )
            elif not source.anchorVerifiable:
                blockers.append(
                    blocker(
                        "ANCHOR_NOT_VERIFIABLE",
                        SEVERITY_BLOCK,
                        caseId,
                        f"证据引用 {ref} 的锚点在 {source.artifact} 里不可核：{source.note}",
                        "由真值提供可核锚点（页码/条款号），不得虚构",
                    )
                )
    return blockers


def checkApprovedRules(path: str, profile: PlanProfile) -> list[PlanBlocker]:
    """获准规则登记闸门。

    - 路径缺失 / 文件不可读 / 非 R13 形状 ⇒ ``refuse``（技术输入非法）；
    - R13 形状但 ``rules[]`` 为空 ⇒ ``block``（业务尚未批准发布任何规则）。
    """
    if not profile.requireApproval:
        return []
    if not path:
        return [
            blocker(
                "APPROVED_RULES_PATH_MISSING",
                SEVERITY_REFUSE,
                "approved-rules",
                "正式口径必须指定 --approved-rules（R13 交付的已批准规则登记）",
                "指向 Harness/changes/2026-12-27-v152-r13/approved-rules.json",
            )
        ]
    target = Path(path)
    if not target.is_file():
        return [
            blocker(
                "APPROVED_RULES_PATH_MISSING",
                SEVERITY_REFUSE,
                "approved-rules",
                f"获准规则登记文件不存在：{target}",
                "改指向真实登记文件",
            )
        ]
    if loadApprovedRules(path):
        return []
    return [
        blocker(
            "APPROVED_RULES_EMPTY",
            SEVERITY_BLOCK,
            "approved-rules",
            f"获准规则登记为空表或不可解析（{target}）⇒ 规则相关差异恒记 UNTRACEABLE",
            "独立授权人四眼审批并发布正式规则后回填 rules[]（R13 不代签）",
        )
    ]


def checkVersion(
    candidateVersion: str, modelRef: str, profile: PlanProfile
) -> list[PlanBlocker]:
    """版本声明闸门（签核须绑定模型版本 ⇒ 版本不明不得入正式矩阵）。"""
    if not profile.requireApproval:
        return []
    blockers: list[PlanBlocker] = []
    if not candidateVersion.strip():
        blockers.append(
            blocker(
                "VERSION_UNDECLARED",
                SEVERITY_REFUSE,
                "plan",
                "缺候选版本（--candidate-version）：批次身份不完整",
                "声明本轮候选版本（与签核批次一致）",
            )
        )
    if not modelRef.strip():
        blockers.append(
            blocker(
                "MODEL_REF_UNDECLARED",
                SEVERITY_REFUSE,
                "plan",
                "缺模型版本（--model-ref）：签核结论无法归属到具体模型",
                "声明本轮模型版本标识",
            )
        )
    return blockers


def checkUnifiedSwitch(unified: str, profile: PlanProfile) -> list[PlanBlocker]:
    """统一语义开关闸门。

    正式口径**冻结为 0**（R17 起的既有约定）；新参数实验只允许在
    ``explore`` 口径里把开关打开 ⇒ 该口径**单列**，不得冒充正式成绩。
    """
    if unified not in ("0", "1"):
        return [
            blocker(
                "UNIFIED_SWITCH_INVALID",
                SEVERITY_REFUSE,
                "plan",
                f"统一语义开关取值非法：{unified!r}（只允许 0 / 1）",
                "改用 0（正式）或 1（仅 explore 口径）",
            )
        ]
    if profile.name == "explore":
        return []
    if unified != "0":
        return [
            blocker(
                "UNIFIED_SWITCH_NOT_FROZEN",
                SEVERITY_REFUSE,
                "plan",
                f"正式/诊断口径的统一语义开关必须冻结为 0，实得 {unified}",
                "改用 explore 口径承载新参数实验（单列输出目录）",
            )
        ]
    return []


def checkExperimentNote(note: str, profile: PlanProfile) -> list[PlanBlocker]:
    """新参数探索口径必须写明实验说明（否则与正式口径混淆）。"""
    if profile.name != "explore":
        return []
    if note.strip():
        return []
    return [
        blocker(
            "EXPERIMENT_NOTE_MISSING",
            SEVERITY_REFUSE,
            "plan",
            "新参数探索口径必须写明 --experiment-note（与正式口径单列）",
            "补实验说明（新参数、对比基线、结论口径）",
        )
    ]


def checkRunDir(outDir: Path, profile: PlanProfile, resume: bool) -> list[PlanBlocker]:
    """输出目录闸门（**执行前**调用）：**不得覆盖既有证据**；不同口径**不得共目录**。

    ⚠️ 调用方**必须**在写任何产物**之前**调用本函数：一旦拒绝，就**不得**再往
    该目录写文件（否则会把上一轮的证据覆盖掉）。
    """
    summaryPath = outDir / "plan-summary.json"
    if not summaryPath.is_file():
        return []
    if resume:
        return []
    blockers = [
        blocker(
            "RUN_DIR_NOT_EMPTY",
            SEVERITY_REFUSE,
            "out-dir",
            f"输出目录已有计划证据：{summaryPath}（拒绝覆盖）",
            "换用新目录（或显式 --resume 追加）",
        )
    ]
    try:
        payload = json.loads(summaryPath.read_text(encoding="utf-8"))
        existing = str((payload.get("profile") or {}).get("name") or "")
    except (OSError, ValueError):
        existing = ""
    if existing and existing != profile.name:
        blockers.append(
            blocker(
                "PROFILE_DIR_MISMATCH",
                SEVERITY_REFUSE,
                "out-dir",
                f"输出目录已属口径 {existing}，与本轮口径 {profile.name} 不同 ⇒ 禁止共目录",
                "8 题诊断 / 28 题正式 / 新参数探索分别使用各自目录",
            )
        )
    return blockers
