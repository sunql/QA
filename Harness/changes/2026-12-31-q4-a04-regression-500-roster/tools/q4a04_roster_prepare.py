#!/usr/bin/env python3
"""Q4-A04 · 500 题名册准备（只读、确定性产出；不代签、不改题库）。

入口：读 40 题 cases.jsonl + 300 题 roster.jsonl + 160 条 plans.jsonl，
产出 500 题名册准备件（候选逐题表 / 汇总 / 五类 / 分层 / 证据映射 / 签核角色盘点）。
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
    FIVE_HUNDRED_TARGET,
    FUSION_TARGET,
    PACKAGE_DIR,
    PENDING_SIGNATURES,
    PLANS_PATH,
    PROPOSED_FUSION_TARGET,
    PROPOSED_STRATUM_TARGET,
    REPO_ROOT,
    ROSTER_COLUMNS,
    ROSTER_PATH,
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
    loadCasesFile,
)
from scripts.eval.fusion.sources import sourceForRef  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Q4-A04 500 题名册准备（只读）")
    parser.add_argument("--out-dir", default=str(PACKAGE_DIR / "artifacts"))
    parser.add_argument("--candidate-sha", default="")
    args = parser.parse_args(argv)
    outDir = Path(args.out_dir)
    outDir.mkdir(parents=True, exist_ok=True)

    cases, loadErrors = loadCasesFile(CASES_PATH)
    if loadErrors:
        raise SystemExit(f"拒绝：cases.jsonl 读取错误：{loadErrors}")
    cases = [case for case in cases if isinstance(case, dict)]
    roster = _readJsonl(ROSTER_PATH)
    plans = _readJsonl(PLANS_PATH)
    matrix = {row["case_id"]: row for row in _readCsv(A02_ROSTER_MATRIX)}
    pending = {row["case_id"]: row for row in _readCsv(PENDING_SIGNATURES)}
    casesSha = _sha256(CASES_PATH)
    rosterSha = _sha256(ROSTER_PATH)
    candidateSha = str(args.candidate_sha or "").strip()
    if not candidateSha:
        try:
            candidateSha = subprocess.check_output(
                ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], text=True
            ).strip()
        except Exception:  # noqa: BLE001 - candidate sha 仅作归档标注
            candidateSha = ""

    structuredRows = [
        _structuredRow(
            case,
            index=index,
            matrix=matrix,
            pending=pending,
            casesSha=casesSha,
            snapshotNow=TODAY,
        )
        for index, case in enumerate(cases, start=1)
    ]
    candidateRows = [
        _candidateRow(entry, index=len(cases) + index, rosterSha=rosterSha)
        for index, entry in enumerate(
            [entry for entry in roster if str(entry.get("case_id", "")).startswith("CAND-")],
            start=1,
        )
    ]
    # 校验 roster 覆盖：batch1-gold 行与 cases 一一对应，不漏不重。
    rosterGoldIds = [
        str(entry.get("case_id"))
        for entry in roster
        if entry.get("source") == "batch1-gold"
    ]
    caseIdsOrdered = [str(case.get("case_id")) for case in cases]
    if sorted(rosterGoldIds) != sorted(caseIdsOrdered):
        raise SystemExit("拒绝：roster.jsonl 的 batch1-gold 行与 cases.jsonl 不一致")
    rows = structuredRows + candidateRows
    if len(rows) != len(roster):
        raise SystemExit(f"拒绝：名册行数不符（{len(rows)} != {len(roster)}）")

    publicRows = [
        {column: row.get(column, "") for column in ROSTER_COLUMNS} for row in rows
    ]
    _writeCsv(outDir / "roster-500-candidate.csv", publicRows, ROSTER_COLUMNS)

    summary = _summarize(
        rows, cases=cases, roster=roster, plans=plans, candidateSha=candidateSha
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
                "structured_gold": tally["structured_gold"],
                "candidate_stems": tally["candidate_stems"],
                "structured_with_evidence_or_deny": tally[
                    "structured_with_evidence_or_deny"
                ],
                "candidate_with_evidence": 0,
                "proposed_target": proposedTarget,
                "proposed_gap": max(0, proposedTarget - tally["existing_total"]),
                "proposed_fusion_target": fusionTarget,
                "proposed_fusion_gap": max(
                    0, fusionTarget - tally["structured_gold"]
                ),
                "proposal_status": "PROPOSED_PENDING_BUSINESS_APPROVAL",
                "note": (
                    "生产分层无现成题（0）"
                    if stratum == "生产"
                    else (
                        "数据异常归入规则冲突（A04 建议映射，待确认）"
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
            "structured_gold",
            "candidate_stems",
            "structured_with_evidence_or_deny",
            "candidate_with_evidence",
            "proposed_target",
            "proposed_gap",
            "proposed_fusion_target",
            "proposed_fusion_gap",
            "proposal_status",
            "note",
        ),
    )

    # 融合题证据来源映射（按 evidence 前缀）。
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

    # 签核角色盘点（五类业务签核角色）。
    roleTally = {role: {"existing_40": 0, "existing_260": 0, "approved": 0} for role in SIGNER_ROLES}
    for row in structuredRows:
        role = row.get("_signerRole") or "未登记"
        roleTally.setdefault(
            role, {"existing_40": 0, "existing_260": 0, "approved": 0}
        )
        roleTally[role]["existing_40"] += 1
    for row in candidateRows:
        role = row.get("_signerRole") or "未登记"
        roleTally.setdefault(
            role, {"existing_40": 0, "existing_260": 0, "approved": 0}
        )
        roleTally[role]["existing_260"] += 1
    roleRows = []
    for role, counts in roleTally.items():
        roleRows.append(
            {
                "signer_role": role,
                "existing_40": counts["existing_40"],
                "existing_260": counts["existing_260"],
                "total_pending": counts["existing_40"] + counts["existing_260"],
                "approved": counts["approved"],
                "status": "BLOCKED（平台无可登录业务签核角色，见 D01 B03-ROLE）",
                "qa_accounting": "QA 评测负责人（落账 300）",
            }
        )
    roleRows.append(
        {
            "signer_role": "合计",
            "existing_40": sum(counts["existing_40"] for counts in roleTally.values()),
            "existing_260": sum(counts["existing_260"] for counts in roleTally.values()),
            "total_pending": sum(
                counts["existing_40"] + counts["existing_260"]
                for counts in roleTally.values()
            ),
            "approved": 0,
            "status": "BLOCKED",
            "qa_accounting": "QA 评测负责人（落账 300）",
        }
    )
    _writeCsv(
        outDir / "signoff-role-tally.csv",
        roleRows,
        (
            "signer_role",
            "existing_40",
            "existing_260",
            "total_pending",
            "approved",
            "status",
            "qa_accounting",
        ),
    )

    print(json.dumps(
        {
            "out_dir": str(outDir),
            "rows": len(publicRows),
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
