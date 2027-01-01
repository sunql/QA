"""Q4-A04 · 500 题扩容构建器（D-10，2027-01-01 孙启琳授权）。

## 依据

用户 2027-01-01 裁定（D-10，`Harness/changes/2026-12-31-q4-authz-decisions/
decision-authorization-batch.md`）：

- **补 200 题**：生产 100 / 采购 36 / 历史引用 27 / 越权拒答 25 / 规则冲突 12；
- **融合题补 60（40 → 100）**：其中 200 题里的 60 道融合题（含证据来源与可复算真值），
  其余 140 道为候选题干（pending，无真值、不代签）。

## 口径（与 D-10 原文一致）

| 项 | 口径 |
|---|---|
| 总题数 | 旧 300（40 结构化 + 260 题干）+ 新 200 = **500** |
| 融合题 | 旧 40（28 已批 + 12 驳回）+ 新 60 = **100** |
| 驳回 12 题 | **另账**：保留在旧名册（只读），不从 60 道新融合题里扣 |
| 新融合题 | `review_status = candidate`（**不代签**）；真值由既有夹具推导（不手写） |
| 新候选题干 | `review_status = pending`，无期望真值/证据（缺依据） |
| 历史名册 | **只读**：`roster.jsonl` 不改；新版写入 `roster-500.jsonl` |

模块拆分：常量与真值推导见 ``expansion_base.py``，60 道融合题见 ``expansion_cases.py``，
候选题干与名册/计划见 ``expansion_roster.py``。

用法（从 ``backend/``）::

    .venv/bin/python -m scripts.eval.build_fusion_expansion
    .venv/bin/python -m scripts.eval.build_fusion_expansion --check
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from scripts.eval.build_fusion_cases import buildCases
from scripts.eval.fusion.expansion_base import (
    _FIXTURE_DIR,
    EXPANSION_AUTHORIZATION_REF,
    EXPANSION_BATCH,
    EXPANSION_FUSION_BY_STRATUM,
    EXPANSION_SIGNED_AT,
    EXPANSION_SIGNER,
    EXPANSION_TOTAL_BY_STRATUM,
    FUSION_500_TARGET,
    ROSTER_500_TARGET,
    STRATUM_BY_DOMAIN,
)
from scripts.eval.fusion.expansion_cases import buildExpansionCases
from scripts.eval.fusion.expansion_roster import (
    _expansionCasesSha,
    buildExpansionStems,
    buildPlans500,
    buildRoster500,
)
from scripts.eval.fusion.schema import normalizeQuestion, validateCases

__all__ = [
    "EXPANSION_BATCH",
    "EXPANSION_SIGNER",
    "EXPANSION_SIGNED_AT",
    "EXPANSION_AUTHORIZATION_REF",
    "EXPANSION_TOTAL_BY_STRATUM",
    "EXPANSION_FUSION_BY_STRATUM",
    "STRATUM_BY_DOMAIN",
    "ROSTER_500_TARGET",
    "FUSION_500_TARGET",
    "buildExpansionCases",
    "buildExpansionStems",
    "buildRoster500",
    "buildPlans500",
    "validateExpansion",
]


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------


def validateExpansion() -> dict[str, Any]:
    """校验扩容内容（重复键 / 配额 / 融合数 / 不代签 / 五维唯一）。"""
    issues: list[str] = []
    baseCases = buildCases()
    expansionCases = buildExpansionCases()
    combined = baseCases + expansionCases

    report = validateCases(combined)
    for issue in report.issues:
        issues.append(f"[{issue.code}] line={issue.line} {issue.caseId}: {issue.detail}")

    for case in expansionCases:
        if case.get("review_status") != "candidate":
            issues.append(f"新融合题不得代签：{case.get('case_id')} status={case.get('review_status')}")
        if case.get("reviewer_ref") is not None:
            issues.append(f"新融合题不得预填 reviewer_ref：{case.get('case_id')}")
        if case.get("expected_decision") == "deny" and (
            case.get("expected_rows") or case.get("evidence_refs")
        ):
            issues.append(f"负例不得携带真值/证据：{case.get('case_id')}")

    roster = buildRoster500()
    ids = [str(row["case_id"]) for row in roster]
    if len(set(ids)) != len(ids):
        issues.append("名册题号重复")
    semantic = [
        f"{row['domain']}::{normalizeQuestion(str(row['question']))}" for row in roster
    ]
    if len(set(semantic)) != len(semantic):
        issues.append("名册同域问题重复")

    byStratum: dict[str, int] = {}
    fusionCount = 0
    for row in roster:
        stratum = str(
            row.get("stratum") or STRATUM_BY_DOMAIN.get(str(row.get("domain")), "UNMAPPED")
        )
        byStratum[stratum] = byStratum.get(stratum, 0) + 1
        if row.get("is_fusion") or row.get("source") == "batch1-gold":
            fusionCount += 1
    newByStratum: dict[str, int] = {}
    for stratum, quota in EXPANSION_TOTAL_BY_STRATUM.items():
        newByStratum[stratum] = sum(
            1
            for row in roster
            if row.get("source") == EXPANSION_BATCH
            and (row.get("stratum") or STRATUM_BY_DOMAIN.get(str(row.get("domain")))) == stratum
        )
        if newByStratum[stratum] != quota:
            issues.append(f"{stratum} 新增配额不符：{newByStratum[stratum]} != {quota}")
    for stratum, quota in EXPANSION_FUSION_BY_STRATUM.items():
        got = sum(1 for c in expansionCases if STRATUM_BY_DOMAIN[str(c["domain"])] == stratum)
        if got != quota:
            issues.append(f"{stratum} 融合题配额不符：{got} != {quota}")
    if fusionCount != FUSION_500_TARGET:
        issues.append(f"融合题数不符：{fusionCount} != {FUSION_500_TARGET}")

    return {
        "ok": not issues,
        "issues": issues,
        "expansionCases": len(expansionCases),
        "roster500": len(roster),
        "fusionTotal": fusionCount,
        "newByStratum": newByStratum,
        "totalByStratum": byStratum,
        "expansionCasesSha256": _expansionCasesSha(expansionCases),
    }


def _writeJsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _readJsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Q4-A04 · 500 题扩容构建器（离线、无 DB、无模型调用）"
    )
    parser.add_argument(
        "--out-dir",
        default=str(_FIXTURE_DIR),
        help="输出目录",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="只校验（不写文件）；夹具与构建器不一致 ⇒ 退出码 1",
    )
    args = parser.parse_args(argv)
    outDir = Path(args.out_dir)
    expansionCases = buildExpansionCases()
    roster = buildRoster500()
    plans = buildPlans500()
    validation = validateExpansion()
    if not validation["ok"]:
        for issue in validation["issues"]:
            print(f"FAIL {issue}")
        return 1
    targets = {
        "cases-expansion.jsonl": expansionCases,
        "roster-500.jsonl": roster,
        "plans-500.jsonl": plans,
    }
    if args.check:
        for name, rows in targets.items():
            disk = _readJsonl(outDir / name)
            if disk != rows:
                print(f"FAIL 夹具与构建器不一致：{name}")
                return 1
        print(json.dumps(validation, ensure_ascii=False, indent=2))
        return 0
    for name, rows in targets.items():
        _writeJsonl(outDir / name, rows)
    print(json.dumps(validation, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
