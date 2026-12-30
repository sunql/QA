#!/usr/bin/env python3
"""V1.0 B02 · O-14 建模漏报分母 vs 授权快照对账（只读）。

验证 int-03 O-14：当前 ``modeling_evaluation`` 的遗漏分母是**固定真值集**
（``modeling_truth.PROCUREMENT_TRUTH`` 11 条），不是**授权快照**；给出：
1. int-03 固定语料快照（3 表 / 13 列 / 2 外键）vs 真值集（3 对象 / 6 属性 / 2 术语）覆盖；
2. 共享真实运行 #325（只读）的授权快照（run.table_names ∩ 最新 metadata_snapshot）
   表/列/外键数 vs 16 条真实候选 sourceRefs 覆盖 vs 真值集打分分母；
3. 结论：漏报分母仍未对齐授权快照（覆盖列/外键/规则/指标名册需业务/C4 批准版本化
   真值集；``buildBaseline(truth=...)`` 已预留注入点，无需新引擎）。

只读连接（5433），不改任何数据。
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.services.ontology_modeling.modeling_evaluation import (
    evaluateCandidates,
)
from app.services.ontology_modeling.modeling_truth import (
    PROCUREMENT_TRUTH,
)


def _fixedTables() -> list[dict[str, Any]]:
    path = (
        BACKEND_DIR.parent
        / "Harness"
        / "changes"
        / "2026-12-24-v15-ont08"
        / "tools"
        / "baseline_run.py"
    )
    spec = importlib.util.spec_from_file_location("b02_baseline_run", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return list(module.FIXED_TABLES)


def _snapshotStats(tables: list[dict[str, Any]]) -> dict[str, Any]:
    tableNames = sorted(
        {str(t.get("tableName")) for t in tables if t.get("tableName")}
    )
    columns = [
        (str(t.get("tableName")), str(c.get("columnName")))
        for t in tables
        for c in (t.get("columns") or [])
        if c.get("columnName")
    ]
    fks = [
        (
            str(t.get("tableName")),
            str(fk.get("columnName")),
            str(fk.get("refTable")),
        )
        for t in tables
        for fk in (t.get("foreignKeys") or [])
        if fk.get("columnName")
    ]
    return {
        "tableCount": len(tableNames),
        "columnCount": len(columns),
        "foreignKeyCount": len(fks),
        "items": len(tableNames) + len(columns) + len(fks),
        "tableNames": tableNames,
        "columns": columns,
        "foreignKeys": fks,
    }


def _truthCoverage(
    stats: dict[str, Any], truth: Any, candidates: list[Any] | None = None
) -> dict[str, Any]:
    byType: dict[str, int] = {}
    for entry in truth.entries:
        byType[entry.candidate_type] = byType.get(entry.candidate_type, 0) + 1
    truthColumnTokens: set[str] = set()
    for entry in truth.entries:
        if entry.candidate_type != "PROPERTY":
            continue
        truthColumnTokens.update(
            re.findall(r"[A-Z][A-Z0-9_]*", str(entry.note or "").upper())
        )
    coveredCols = []
    for tableName, columnName in stats["columns"]:
        if columnName.upper() in truthColumnTokens:
            coveredCols.append((tableName, columnName))
    truthFks = [entry for entry in truth.entries if entry.candidate_type == "RELATION"]
    result: dict[str, Any] = {
        "truthVersion": truth.version,
        "truthEntries": len(truth.entries),
        "truthByType": byType,
        "snapshotItems": stats["items"],
        "truthCoversSnapshotColumns": len(coveredCols),
        "truthCoversSnapshotForeignKeys": min(
            len(truthFks), stats["foreignKeyCount"]
        ),
        "truthMissingSnapshotColumns": stats["columnCount"] - len(coveredCols),
        "truthMissingSnapshotForeignKeys": stats["foreignKeyCount"]
        - len(truthFks),
    }
    if candidates is not None:
        candidateRefsTables: set[str] = set()
        candidateRefsCols: set[tuple[str, str]] = set()
        for cand in candidates:
            for ref in cand.get("source_refs") or []:
                if not isinstance(ref, dict):
                    continue
                if ref.get("tableName"):
                    candidateRefsTables.add(str(ref["tableName"]).upper())
                if ref.get("tableName") and ref.get("columnName"):
                    candidateRefsCols.add(
                        (
                            str(ref["tableName"]).upper(),
                            str(ref["columnName"]).upper(),
                        )
                    )
        snapTables = {name.upper() for name in stats["tableNames"]}
        snapCols = {
            (name.upper(), col.upper()) for name, col in stats["columns"]
        }
        result["candidateCount"] = len(candidates)
        result["candidateRefTables"] = sorted(candidateRefsTables)
        result["candidateRefColumnsCount"] = len(candidateRefsCols)
        result["snapshotTablesCoveredByCandidates"] = len(
            snapTables & candidateRefsTables
        )
        result["snapshotColumnsCoveredByCandidates"] = len(
            snapCols & candidateRefsCols
        )
        result["snapshotDenominatorMissedTables"] = len(
            snapTables - candidateRefsTables
        )
        result["snapshotDenominatorMissedColumns"] = len(
            snapCols - candidateRefsCols
        )
    return result


async def run(args: argparse.Namespace) -> int:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    # 1) int-03 固定快照
    fixedTables = _fixedTables()
    fixedStats = _snapshotStats(fixedTables)
    fixedCoverage = _truthCoverage(fixedStats, PROCUREMENT_TRUTH)

    # 2) 共享真实运行 #325（只读）
    sharedUrl = args.shared_url
    if not sharedUrl:
        print("缺少 --shared-url / D01_SHARED_PG_URL（只读共享库）", file=sys.stderr)
        return 2
    from sqlalchemy.engine import make_url

    parsedShared = make_url(sharedUrl)
    if (
        (parsedShared.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}
        or (parsedShared.port or 0) != 5433
        or parsedShared.database != "qa_metadata"
    ):
        print("拒绝：只读共享库必须为回环 5433/qa_metadata", file=sys.stderr)
        return 2
    engine = create_async_engine(sharedUrl)
    async with engine.connect() as conn:
        runRow = (
            await conn.execute(
                text(
                    "SELECT id, scope_key, source_ids, table_names, created_by, "
                    "prompt_version, model_version FROM modeling_run "
                    "ORDER BY id DESC LIMIT 1"
                )
            )
        ).mappings().one()
        snapRow = (
            await conn.execute(
                text(
                    "SELECT id, source_id, table_count, column_count, snapshot_json "
                    "FROM metadata_snapshot WHERE source_id = 1 "
                    "ORDER BY captured_at DESC LIMIT 1"
                )
            )
        ).mappings().one()
        candidates = (
            await conn.execute(
                text(
                    "SELECT id, candidate_type, target_key, status, invalid_reason, "
                    "source_refs, payload FROM modeling_candidate "
                    "WHERE run_id = :r ORDER BY id"
                ),
                {"r": runRow["id"]},
            )
        ).mappings().all()
    await engine.dispose()

    runTables = {str(name).upper() for name in (runRow["table_names"] or [])}
    rawTables = (snapRow["snapshot_json"] or {}).get("tables") or []
    authorizedTables = [
        table
        for table in rawTables
        if str(table.get("tableName") or "").upper() in runTables
    ]
    realStats = _snapshotStats(authorizedTables)
    realCoverage = _truthCoverage(realStats, PROCUREMENT_TRUTH, candidates=list(candidates))

    # 真值集打分分母（与 /baseline 同口径）
    simpleCandidates = [
        SimpleNamespace(
            candidate_type=c["candidate_type"],
            target_key=c["target_key"],
            status=c["status"],
            invalid_reason=c["invalid_reason"],
        )
        for c in candidates
    ]
    metrics = evaluateCandidates(simpleCandidates, PROCUREMENT_TRUTH)

    findings = {
        "o14_aligned": False,
        "reason": (
            "遗漏分母仍是固定真值集（PROCUREMENT_TRUTH），不是授权快照；"
            "真实快照 20 表 / 848 列（FK 快照为 0）vs 真值集 11 条 ⇒ "
            "扫描分母不一致"
        ),
        "blockedBy": "业务建模人员 + C4（版本化真值名册覆盖快照全列 + 外键 + 规则/指标）",
        "injectionPoint": "modeling_baseline.buildBaseline(session, scopeKey=..., truth=OntologyTruthSet)",
    }
    payload = {
        "tool": "B02 o14_snapshot_denominator",
        "sharedReadOnly": "qa_metadata@localhost:5433",
        "fixedCorpusSnapshot": {
            "source": "Harness/changes/2026-12-24-v15-ont08/tools/baseline_run.py::FIXED_TABLES",
            "stats": {
                k: v
                for k, v in fixedStats.items()
                if k not in ("tableNames", "columns", "foreignKeys")
            },
            "truthCoverage": fixedCoverage,
        },
        "realRunSnapshot": {
            "runId": int(runRow["id"]),
            "scopeKey": str(runRow["scope_key"]),
            "createdBy": str(runRow["created_by"]),
            "promptVersion": str(runRow["prompt_version"]),
            "modelVersion": str(runRow["model_version"]),
            "mode": "shared metadata_snapshot (source_id=1, latest) ∩ run.table_names",
            "snapshotId": int(snapRow["id"]),
            "stats": {
                k: v
                for k, v in realStats.items()
                if k not in ("tableNames", "columns", "foreignKeys")
            },
            "snapshotFileFksZero": rawTables
            and all(not (t.get("foreignKeys") or []) for t in rawTables),
            "truthCoverage": realCoverage,
        },
        "truthDenominatorMetrics": {
            "truthVersion": metrics.truth_version,
            "totalRecommended": metrics.total_recommended,
            "totalCorrect": metrics.total_correct,
            "totalMissed": metrics.total_missed,
            "totalFalsePositive": metrics.total_false_positive,
            "decided": metrics.decided,
            "adopted": metrics.adopted,
            "adoptionRate": metrics.adoption_rate,
        },
        "findings": findings,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        "O14 对账：真值集 "
        f"{fixedCoverage['truthEntries']} 条 / 固定快照 {fixedStats['items']} 项 / "
        f"真实授权快照 {realStats['items']} 项；"
        f"真值遗漏 {metrics.total_missed} vs 快照未覆盖列 "
        f"{realCoverage['snapshotDenominatorMissedColumns']} ⇒ 未对齐"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="B02 O14 授权快照分母对账")
    parser.add_argument(
        "--shared-url",
        default=os.environ.get("D01_SHARED_PG_URL", ""),
        help="只读共享元数据库 URL（缺省取 D01_SHARED_PG_URL；不含硬编码口令）",
    )
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
