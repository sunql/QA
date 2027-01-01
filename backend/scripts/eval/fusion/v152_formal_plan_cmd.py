"""V1.5.2 A02 · 正式 28×4 计划的**命令实现**（CLI 壳见 ``scripts.eval.run_fusion_v15``）。

## 产物（三类口径**分别出目录、分别出统计**）

| 文件 | 内容 | 何时写 |
|---|---|---|
| ``plan-keys.jsonl`` | 唯一计划键（题号 × 模式） | 计划本体成立时 |
| ``plan-rows.jsonl`` | 计划行（含身份 / 快照 / 期望决策 / 签核状态） | 计划本体成立时 |
| ``plan-blockers.csv`` | 全部阻断（严重级 / 范围 / 待办） | **总是**写（阻断本身是证据） |
| ``plan-summary.json`` | 统计摘要（口径 / 题数 / 键数 / 阻断分布） | **总是**写 |

## 退出码

- ``0``：计划成立且闸门全开（可进入执行）；
- ``2``：输入结构/技术非法（题数、键数、重复、缺身份、缺快照、缺锚点引用、
  获准规则登记不可解析、输出目录覆盖、统一开关未冻结）；
- ``3``：业务未签认（批准不足、争议未裁定、真值占位、锚点不可核、获准规则为空表）。

⚠️ 本命令**不代签**、不裁定争议、不写业务库、不调用模型。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from scripts.eval.fusion.schema import loadCasesFile
from scripts.eval.fusion.v15_exit import (
    EXIT_NO_APPROVAL,
    EXIT_OK,
    EXIT_REFUSED,
)
from scripts.eval.fusion.v15_io import writeCsv, writeJson
from scripts.eval.fusion.v152_formal_plan import (
    BLOCKER_COLUMNS,
    PROFILES,
    PlanProfile,
    buildFormalPlan,
    checkRunDir,
    diagnosticCases,
    loadPlanRows,
)

__all__ = ["commandFormalPlan", "resolveProfile"]


def resolveProfile(name: str) -> PlanProfile:
    """按名字取口径；非法 ⇒ 拒绝（不静默回退到默认口径）。"""
    profile = PROFILES.get(name)
    if profile is None:
        raise KeyError(f"计划口径非法：{name}（允许 {sorted(PROFILES)}）")
    return profile


def _loadCases(profile: PlanProfile, casesPath: str) -> tuple[list[dict[str, Any]], list[str]]:
    """按口径取题目（``diagnostic8`` 用内置 8 题；其余用题库文件）。"""
    if profile.name == "diagnostic8":
        return diagnosticCases(), []
    return loadCasesFile(casesPath)


def commandFormalPlan(args: argparse.Namespace) -> int:
    """A02：构建并校验 28×4 正式计划（**执行前的闸门**；有效题集过滤在 buildFormalPlan）。"""
    try:
        profile = resolveProfile(getattr(args, "profile", "formal40") or "formal40")
    except KeyError as exc:
        print(f"拒绝执行：{exc}", file=sys.stderr)
        return EXIT_REFUSED

    outDir = Path(args.out_dir)
    resume = bool(getattr(args, "resume", False))

    # ⚠️ **输出目录闸门先于任何写入**：一旦拒绝覆盖，就**不得**再往该目录写
    # 任何文件（否则会把上一轮的证据覆盖掉）。
    dirBlockers = checkRunDir(outDir, profile, resume)
    if dirBlockers:
        for item in dirBlockers:
            print(f"拒绝执行：{item.code} — {item.detail}", file=sys.stderr)
            print(f"       待办：{item.requiredToClose}", file=sys.stderr)
        print(f"输出目录未改动（既有证据保持原貌）：{outDir}", file=sys.stderr)
        return EXIT_REFUSED

    cases, readErrors = _loadCases(profile, getattr(args, "cases", "") or "")
    if readErrors:
        print(f"拒绝执行：题库存在坏行 ⇒ {readErrors}", file=sys.stderr)
        return EXIT_REFUSED

    planFixtureRows: list[dict[str, Any]] | None = None
    planFixtureErrors: list[str] = []
    plansPath = str(getattr(args, "plans", "") or "")
    if plansPath and profile.name != "diagnostic8":
        planFixtureRows, planFixtureErrors = loadPlanRows(plansPath)

    plan = buildFormalPlan(
        cases,
        profile=profile,
        approvedRulesPath=str(getattr(args, "approved_rules", "") or ""),
        candidateVersion=str(getattr(args, "candidate_version", "") or ""),
        modelRef=str(getattr(args, "model_ref", "") or ""),
        unified=str(getattr(args, "unified", "0") or "0"),
        experimentNote=str(getattr(args, "experiment_note", "") or ""),
        planFixtureRows=planFixtureRows,
        planFixtureErrors=planFixtureErrors,
        today=str(getattr(args, "today", "") or ""),
        sampleFingerprint=str(getattr(args, "sample_fingerprint", "") or "") or None,
    )

    summary = plan.summary()
    summary["read_errors"] = readErrors
    summary["plan_fixture"] = plansPath or "（本口径不比对）"
    summary["approved_rules"] = str(getattr(args, "approved_rules", "") or "")
    summary["candidate_version"] = str(getattr(args, "candidate_version", "") or "")
    summary["model_ref"] = str(getattr(args, "model_ref", "") or "")
    summary["unified_switch"] = str(getattr(args, "unified", "0") or "0")
    summary["experiment_note"] = str(getattr(args, "experiment_note", "") or "")
    summary["today"] = str(getattr(args, "today", "") or "")
    summary["sample_fingerprint"] = str(getattr(args, "sample_fingerprint", "") or "")
    summary["mode_flags"] = _modeFlagMap(str(getattr(args, "unified", "0") or "0"))

    outDir.mkdir(parents=True, exist_ok=True)
    writeCsv(
        outDir / "plan-blockers.csv",
        [item.toDict() for item in plan.blockers],
        list(BLOCKER_COLUMNS),
    )
    if plan.planIntegrityOk:
        _writeJsonl(outDir / "plan-keys.jsonl", [{"key": key} for key in plan.uniqueKeys])
        _writeJsonl(outDir / "plan-rows.jsonl", plan.rows)
    summary["plan_keys_written"] = bool(plan.planIntegrityOk)
    writeJson(outDir / "plan-summary.json", summary)

    _printReport(plan, summary, outDir)

    if plan.refuseBlockers:
        return EXIT_REFUSED
    if plan.blockBlockers:
        return EXIT_NO_APPROVAL
    return EXIT_OK


def _modeFlagMap(unified: str) -> dict[str, dict[str, str]]:
    """四组 00/10/01/11 的**实际生效开关**（统一语义开关按传入值登记）。"""
    from scripts.eval.fusion.mode_flags import MODE_FLAG_MAP

    return {
        mode: {**flags, "CHAT_DOC_CONTEXT_UNIFIED": unified}
        for mode, flags in MODE_FLAG_MAP.items()
    }


def _writeJsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    """写 jsonl（每行一个 JSON 对象）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _printReport(plan: Any, summary: dict[str, Any], outDir: Path) -> None:
    """打印统计（口径 / 题数 / 键数 / 阻断分布 / 结论）。"""
    profile = plan.profile
    print(f"口径：{profile.name}（正式={profile.official}）；{profile.note}")
    print(
        f"题数 {summary['case_count']}（期望 {profile.expectedCaseCount}）；"
        f"计划键 {summary['unique_key_count']}（期望 {profile.expectedKeyCount}）"
    )
    print(
        f"计划本体：{'成立' if plan.planIntegrityOk else '不成立'}；"
        f"阻断 refuse {summary['refuse_count']} / block {summary['block_count']}"
    )
    if summary["by_blocker_code"]:
        print(f"阻断分布：{summary['by_blocker_code']}")
    print(f"输出目录：{outDir}")
    if plan.refuseBlockers:
        first = plan.refuseBlockers[0]
        print(f"结论：**拒绝执行**（输入非法）：{first.code} — {first.detail}")
        print("       待办：" + first.requiredToClose)
        return
    if plan.blockBlockers:
        first = plan.blockBlockers[0]
        print(f"结论：**业务未签认 ⇒ 正式集合阻塞**：{first.code} — {first.detail}")
        print("       待办：" + first.requiredToClose)
        return
    print("结论：计划成立且闸门全开 ⇒ 可进入执行（仍不得代替业务签认）")
