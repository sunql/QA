#!/usr/bin/env python3
"""Q4-A04 · 500 题名册准备（只读、确定性产出；不代签、不改题库）。

入口：读 40 题 cases.jsonl + 60 题 cases-expansion.jsonl + 500 题 roster-500.jsonl
+ 400 条 plans-500.jsonl，产出 500 题名册准备件（候选逐题表 / 汇总 / 五类 /
分层 / 证据映射 / 签核角色盘点）。
核心常量与行构造见 ``q4a04_roster_core.py``。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from q4a04_roster_core import (  # noqa: E402
    A02_ROSTER_MATRIX,
    CASES_PATH,
    EXPANSION_CASES_PATH,
    FIVE_HUNDRED_TARGET,
    PACKAGE_DIR,
    PENDING_SIGNATURES,
    PLANS_500_PATH,
    PLANS_PATH,
    PROPOSED_FUSION_TARGET,
    PROPOSED_STRATUM_TARGET,
    REPO_ROOT,
    ROSTER_500_PATH,
    ROSTER_COLUMNS,
    ROSTER_PATH,
    SIGNER_BY_DOMAIN,
    SIGNER_ROLES,
    STRATA,
    TODAY,
    _candidateRow,
    _readCsv,
    _readJsonl,
    _sha256,
    _structuredRow,
    _summarize,
    _writeCsv,
)

from scripts.eval.fusion.schema import loadCasesFile  # noqa: E402
from scripts.eval.fusion.sources import sourceForRef  # noqa: E402


def _loadCases(path: Path) -> list[dict[str, Any]]:
    cases, errors = loadCasesFile(path)
    if errors:
        raise SystemExit(f"拒绝：{path.name} 读取错误：{errors}")
    return [case for case in cases if isinstance(case, dict)]


def _candidateRowFor(
    entry: dict[str, Any], *, index: int, rosterSha: str
) -> dict[str, Any]:
    return _candidateRow(entry, index=index, rosterSha=rosterSha)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Q4-A04 500 题名册准备（只读）")
    parser.add_argument("--out-dir", default=str(PACKAGE_DIR / "artifacts"))
    parser.add_argument("--candidate-sha", default="")
    args = parser.parse_args(argv)
    outDir = Path(args.out_dir)
    outDir.mkdir(parents=True, exist_ok=True)

    oldCases = _loadCases(CASES_PATH)
    expansionCases = _loadCases(EXPANSION_CASES_PATH)
    cases = oldCases + expansionCases
    casesById = {str(case.get("case_id")): case for case in cases}
    oldCaseIds = {str(case.get("case_id")) for case in oldCases}
    expansionCaseIds = {str(case.get("case_id")) for case in expansionCases}

    rosterPath = ROSTER_500_PATH if ROSTER_500_PATH.exists() else ROSTER_PATH
    plansPath = PLANS_500_PATH if PLANS_500_PATH.exists() else PLANS_PATH
    roster = _readJsonl(rosterPath)
    plans = _readJsonl(plansPath)
    matrix = {row["case_id"]: row for row in _readCsv(A02_ROSTER_MATRIX)}
    pending = {row["case_id"]: row for row in _readCsv(PENDING_SIGNATURES)}
    casesSha = _sha256(CASES_PATH)
    rosterSha = _sha256(rosterPath)
    candidateSha = str(args.candidate_sha or "").strip()
    if not candidateSha:
        try:
            candidateSha = subprocess.check_output(
                ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True
            ).strip()
        except Exception:  # noqa: BLE001 - candidate sha 仅作归档标注
            candidateSha = ""

    # 名册覆盖校验：旧 40 与扩容 60 都必须能在名册中找到且一一对应。
    rosterBatch1 = {
        str(entry.get("case_id"))
        for entry in roster
        if entry.get("source") == "batch1-gold"
    }
    if rosterBatch1 != oldCaseIds:
        raise SystemExit("拒绝：名册 batch1-gold 行与旧 cases.jsonl 不一致")
    rosterExpansionFusion = {
        str(entry.get("case_id"))
        for entry in roster
        if entry.get("is_fusion") is True
    }
    if rosterExpansionFusion != expansionCaseIds:
        raise SystemExit("拒绝：名册扩容融合题行与 cases-expansion.jsonl 不一致")
    if len(roster) != FIVE_HUNDRED_TARGET:
        raise SystemExit(f"拒绝：名册行数 {len(roster)} != {FIVE_HUNDRED_TARGET}")

    rows: list[dict[str, Any]] = []
    structuredRows: list[dict[str, Any]] = []
    candidateRows: list[dict[str, Any]] = []
    for index, entry in enumerate(roster, start=1):
        caseId = str(entry.get("case_id") or "")
        case = casesById.get(caseId)
        if case is not None:
            isExpansion = caseId in expansionCaseIds
            row = _structuredRow(
                case,
                index=index,
                matrix=matrix,
                pending=pending,
                casesSha=casesSha,
                snapshotNow=TODAY,
                source="expansion-2027-01-01" if isExpansion else "batch1-gold",
                caliberOverride=(
                    str(entry.get("caliber_version") or "")
                    if isExpansion
                    else ""
                ),
            )
            structuredRows.append(row)
        else:
            row = _candidateRowFor(entry, index=index, rosterSha=rosterSha)
            candidateRows.append(row)
        rows.append(row)
    if len(rows) != len(roster):
        raise SystemExit(f"拒绝：名册行数不符（{len(rows)} != {len(roster)}）")

    publicRows = [
        {column: row.get(column, "") for column in ROSTER_COLUMNS} for row in rows
    ]
    _writeCsv(outDir / "roster-500-candidate.csv", publicRows, ROSTER_COLUMNS)

    summary = _summarize(
        rows,
        cases=cases,
        oldCases=oldCases,
        roster=roster,
        plans=plans,
        candidateSha=candidateSha,
    )
    with (outDir / "roster-500-summary.json").open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")

    categoryRows = [
        {
            "category": category,
            "count": count,
            "pct": f"{(count / len(rows) * 100):.1f}%",
        }
        for category, count in (
            (name, summary["categories"]["primary_tally"].get(name, 0))
            for name in ("已批", "待批", "冲突", "过期", "缺依据")
        )
    ]
    categoryRows.append(
        {
            "category": "合计",
            "count": sum(item["count"] for item in categoryRows),
            "pct": "100.0%",
        }
    )
    _writeCsv(
        outDir / "roster-500-categories.csv",
        categoryRows,
        ("category", "count", "pct"),
    )

    stratumRows: list[dict[str, Any]] = []
    for stratum in STRATA:
        tally = summary["strata"]["tally"][stratum]
        proposedTarget = PROPOSED_STRATUM_TARGET[stratum]
        fusionTarget = PROPOSED_FUSION_TARGET[stratum]
        stratumRows.append(
            {
                "stratum": stratum,
                "existing_total": tally["existing_total"],
                "old_structured_gold": tally["old_structured_gold"],
                "expansion_total": tally["expansion_total"],
                "expansion_fusion": tally["expansion_fusion"],
                "expansion_stems": tally["expansion_stems"],
                "fusion_total": tally["fusion_total"],
                "proposed_target": proposedTarget,
                "proposed_gap": max(0, proposedTarget - tally["existing_total"]),
                "proposed_fusion_target": fusionTarget,
                "proposed_fusion_gap": max(
                    0, fusionTarget - tally["fusion_total"]
                ),
                "d10_quota": summary["gaps"]["d10_expansion_quota"][stratum],
                "d10_gap": summary["gaps"]["stratum_gaps_d10"][stratum],
                "proposal_status": "ADOPTED_BY_D10（2027-01-01 孙启琳）",
                "note": (
                    "生产分层经 D-10 扩容由 0 → 100"
                    if stratum == "生产"
                    else (
                        "数据异常归入规则冲突（A04 映射，D-10 采纳）"
                        if stratum == "规则冲突"
                        else ""
                    )
                ),
            }
        )
    _writeCsv(
        outDir / "roster-500-strata.csv",
        stratumRows,
        (
            "stratum",
            "existing_total",
            "old_structured_gold",
            "expansion_total",
            "expansion_fusion",
            "expansion_stems",
            "fusion_total",
            "proposed_target",
            "proposed_gap",
            "proposed_fusion_target",
            "proposed_fusion_gap",
            "d10_quota",
            "d10_gap",
            "proposal_status",
            "note",
        ),
    )

    # 融合题证据来源映射（按 evidence 前缀；覆盖 100 道融合题）。
    prefixRows: dict[str, dict[str, Any]] = {}
    for row in structuredRows:
        for ref in filter(None, str(row["evidence_refs"]).split(";")):
            source = sourceForRef(ref)
            prefix = source.refPrefix if source else "UNREGISTERED"
            item = prefixRows.setdefault(
                prefix,
                {
                    "ref_prefix": prefix,
                    "artifact": source.artifact if source else "",
                    "anchor_verifiable": (
                        "yes" if source and source.anchorVerifiable else "no"
                    ),
                    "truth_pending": "yes" if source and source.truthPending else "no",
                    "ref_count": 0,
                    "question_ids": [],
                    "strata": set(),
                },
            )
            item["ref_count"] += 1
            if row["case_id"] not in item["question_ids"]:
                item["question_ids"].append(row["case_id"])
            item["strata"].add(row["stratum"])
    evidenceRows = []
    for prefix in sorted(prefixRows):
        item = prefixRows[prefix]
        evidenceRows.append(
            {
                **item,
                "question_ids": ";".join(sorted(item["question_ids"])),
                "strata": ";".join(sorted(item["strata"])),
            }
        )
    _writeCsv(
        outDir / "fusion-evidence-map.csv",
        evidenceRows,
        (
            "ref_prefix",
            "artifact",
            "anchor_verifiable",
            "truth_pending",
            "ref_count",
            "question_ids",
            "strata",
        ),
    )

    # 签核角色盘点（五类业务签核角色；500 题）.
    roleTally: dict[str, dict[str, int]] = {
        role: {"rows_total": 0, "approved": 0} for role in SIGNER_ROLES
    }
    for row in rows:
        role = str(row.get("_signerRole") or SIGNER_BY_DOMAIN.get(str(row.get("domain")), "未登记"))
        roleTally.setdefault(role, {"rows_total": 0, "approved": 0})
        roleTally[role]["rows_total"] += 1
        if row.get("approved") == "yes":
            roleTally[role]["approved"] += 1
    roleRows = []
    for role, counts in roleTally.items():
        roleRows.append(
            {
                "signer_role": role,
                "rows_total": counts["rows_total"],
                "approved": counts["approved"],
                "pending": counts["rows_total"] - counts["approved"],
                "status": "APPROVED_PARTIAL（28 已批；其余待签核/待补真值）"
                if counts["approved"]
                else "BLOCKED（平台无可登录业务签核角色，见 D01 B03-ROLE）",
                "qa_accounting": f"QA 评测负责人（落账 {len(rows)}）",
            }
        )
    roleRows.append(
        {
            "signer_role": "合计",
            "rows_total": sum(c["rows_total"] for c in roleTally.values()),
            "approved": sum(c["approved"] for c in roleTally.values()),
            "pending": sum(c["rows_total"] - c["approved"] for c in roleTally.values()),
            "status": "MIXED",
            "qa_accounting": f"QA 评测负责人（落账 {len(rows)}）",
        }
    )
    _writeCsv(
        outDir / "signoff-role-tally.csv",
        roleRows,
        (
            "signer_role",
            "rows_total",
            "approved",
            "pending",
            "status",
            "qa_accounting",
        ),
    )

    print(json.dumps(
        {
            "out_dir": str(outDir),
            "rows": len(publicRows),
            "roster_file": rosterPath.name,
            "plans_file": plansPath.name,
            "counts": summary["counts"],
            "categories": summary["categories"]["primary_tally"],
            "dedupe": summary["dedupe"],
            "gaps": summary["gaps"],
            "g5_blockers": summary["g5_blockers"],
        },
        ensure_ascii=False,
        indent=2,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
