"""V1.5.2 A02 · 正式 **40×4** 运行计划的**构建与编排**（技术准备；**不代签**）。

## 为什么需要本包

R17 的候选预跑只有 **8 题 × 4 组 = 32** 次（6 道采购数据运行样本 + 2 道合同
事实题）；G2 正式门槛却是 **40 道业务批准题 × 4 组 = 160** 次。既有正式驱动
``scripts.eval.run_fusion_v15`` 的 ``generate`` 子命令**只能**取 ``v15`` /
``contract`` / ``all`` 三个样本集（合计 8 题）⇒ **结构上产不出 160 条主记录**。

本包补上**执行前的计划闸门**：

- 由题库（``fixtures/fusion/cases.jsonl``）**推导** 40×4 计划；
- 与既有 ``fixtures/fusion/plans.jsonl`` **逐键比对**（不得留陈旧键 / 缺键）；
- 在**执行前**把「结构非法」与「业务未签认」两类阻断**分开**给出。

## 模块分工

| 模块 | 职责 |
|---|---|
| :mod:`v152_formal_plan_types` | 类型、口径、阻断码 |
| :mod:`v152_formal_plan_checks` | 逐项校验（结构类 + 业务类） |
| **本模块** | 装载（题库 / 计划文件）+ 编排（``buildFormalPlan``） |

⚠️ 本包**只读**题库与登记册：不写回 ``review_status`` / ``reviewer_ref``、
**不代签**任何题目、**不裁定**任何口径争议、不改任何既有证据。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.eval.fusion.schema import MODES, buildPlanRows, planRowKey
from scripts.eval.fusion.v152_formal_plan_checks import (
    checkAnchors,
    checkApproval,
    checkApprovedRules,
    checkBusinessGaps,
    checkCaseFields,
    checkCaseIds,
    checkExperimentNote,
    checkPlanFixture,
    checkPlanKeys,
    checkRunDir,
    checkUnifiedSwitch,
    checkVersion,
)
from scripts.eval.fusion.v152_formal_plan_types import (
    BLOCKER_COLUMNS,
    FORMAL_CASE_COUNT,
    FORMAL_KEY_COUNT,
    FORMAL_MODE_COUNT,
    PROFILES,
    SEVERITY_BLOCK,
    SEVERITY_REFUSE,
    FormalPlan,
    PlanBlocker,
    PlanProfile,
)

__all__ = [
    "BLOCKER_COLUMNS",
    "FORMAL_CASE_COUNT",
    "FORMAL_KEY_COUNT",
    "FORMAL_MODE_COUNT",
    "PROFILES",
    "SEVERITY_BLOCK",
    "SEVERITY_REFUSE",
    "FormalPlan",
    "PlanBlocker",
    "PlanProfile",
    "buildFormalPlan",
    "checkRunDir",
    "diagnosticCases",
    "loadPlanRows",
]


# =============================================================================
# 样本装载
# =============================================================================


def diagnosticCases() -> list[dict[str, Any]]:
    """8 题诊断口径的题目（R17 预跑同集）。

    = 6 道采购数据运行样本（``V15-*``）+ 2 道合同事实题（``FUSION-013/014``）。
    """
    from scripts.eval.fusion.v15_samples import V15_SAMPLES
    from scripts.eval.fusion.v152_contract_samples import CONTRACT_SAMPLES

    return [sample.toCase() for sample in (*V15_SAMPLES, *CONTRACT_SAMPLES)]


def loadPlanRows(path: str | Path) -> tuple[list[dict[str, Any]], list[str]]:
    """读计划 jsonl ⇒ (计划行, 读文件错误)。

    坏行**不静默丢**：进错误列表 ⇒ 由调用方判为结构阻断。
    """
    target = Path(path)
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    if not target.is_file():
        return rows, [f"计划文件不存在：{target}"]
    with target.open(encoding="utf-8") as handle:
        for lineNo, raw in enumerate(handle, start=1):
            text = raw.strip()
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"line {lineNo}: 非法 JSON：{exc}")
                continue
            if not isinstance(payload, dict):
                errors.append(f"line {lineNo}: 计划行不是 JSON 对象")
                continue
            rows.append(payload)
    return rows, errors


# =============================================================================
# 主入口
# =============================================================================


def buildFormalPlan(
    cases: list[dict[str, Any]],
    *,
    profile: PlanProfile,
    modes: tuple[str, ...] = MODES,
    planFixtureRows: list[dict[str, Any]] | None = None,
    planFixtureErrors: list[str] | None = None,
    approvedRulesPath: str = "",
    candidateVersion: str = "",
    modelRef: str = "",
    unified: str = "0",
    experimentNote: str = "",
    today: str = "",
    sampleFingerprint: str | None = None,
) -> FormalPlan:
    """构建并校验一次运行计划（**不代签、不裁定**）。

    返回的计划里：``rows`` 是推导出的计划行（题数 × 模式数），
    ``keys`` 是唯一键列表，``blockers`` 是全部阻断（按严重级分类）。
    """
    plan = FormalPlan(profile=profile)
    plan.rows = buildPlanRows(cases, modes=modes)
    plan.keys = tuple(
        planRowKey(str(row.get("case_id") or ""), str(row.get("mode") or ""))
        for row in plan.rows
    )

    plan.blockers.extend(checkCaseIds(cases, profile))
    plan.blockers.extend(checkPlanKeys(cases, modes, profile))
    if planFixtureRows is not None:
        plan.blockers.extend(
            checkPlanFixture(
                list(plan.keys), planFixtureRows, planFixtureErrors or []
            )
        )
    plan.blockers.extend(checkCaseFields(cases))
    plan.blockers.extend(checkApproval(cases, profile))
    plan.blockers.extend(
        checkBusinessGaps(cases, today=today, sampleFingerprint=sampleFingerprint)
    )
    plan.blockers.extend(checkAnchors(cases))
    plan.blockers.extend(checkApprovedRules(approvedRulesPath, profile))
    plan.blockers.extend(checkVersion(candidateVersion, modelRef, profile))
    plan.blockers.extend(checkUnifiedSwitch(unified, profile))
    plan.blockers.extend(checkExperimentNote(experimentNote, profile))
    return plan
