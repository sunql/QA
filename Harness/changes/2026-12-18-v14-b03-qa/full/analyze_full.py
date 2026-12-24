#!/usr/bin/env python3
"""B03-QA 全分片诊断结果汇总（读取本地四分片 CI 格式产物，输出逐轮 CSV 与中位数）。

输入目录形态（与 ci.yml 上传产物一致）：
  full/runs/<candidate_sha>/<run_id>/<attempt>/<shard>/
    files.txt, files.nul, phases.jsonl, operations.jsonl, session.json,
    results.xml, wall.json, exit-code.txt

用法：
  python3 analyze_full.py [--runs <full/runs 目录>] [--out <输出目录>]
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

MODE_BY_GROUP = {
    "A": ("full", "false"),
    "B": ("selective", "false"),
    "C": ("full", "true"),
    "D": ("selective", "true"),
}


def readJson(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def readOps(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def parseResults(path: Path) -> tuple[int, int, int, int]:
    if not path.exists():
        return (0, 0, 0, 0)
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return (0, 0, 0, 0)
    suites = root.findall("testsuite") if root.tag == "testsuites" else [root]
    tests = sum(int(s.attrib.get("tests", 0)) for s in suites)
    failures = sum(int(s.attrib.get("failures", 0)) for s in suites)
    errors = sum(int(s.attrib.get("errors", 0)) for s in suites)
    skipped = sum(int(s.attrib.get("skipped", 0)) for s in suites)
    return tests, failures, errors, skipped


def summarizeShard(shard_dir: Path) -> dict[str, Any]:
    session = readJson(shard_dir / "session.json")
    wall = readJson(shard_dir / "wall.json")
    ops = readOps(shard_dir / "operations.jsonl")
    tests, failures, errors, skipped = parseResults(shard_dir / "results.xml")
    pgTruncate = [o for o in ops if o.get("operation") == "pg.truncate"]
    pgProbe = [o for o in ops if o.get("operation") == "pg.reset_probe"]
    pgLock = [o for o in ops if o.get("operation") == "pg.reset_lock"]
    pgFallback = [o for o in ops if o.get("operation") == "pg.reset_fallback"]
    milvusFlush = [o for o in ops if o.get("operation") == "Collection.flush"]
    batch200 = [
        o
        for o in ops
        if "test_medium_batch_with_all_ids_hitting_deletes_and_audits_every_row"
        in str(o.get("case", ""))
    ]
    batch200Flush = [o for o in batch200 if o.get("operation") == "Collection.flush"]
    batch200Delete = [o for o in batch200 if o.get("operation") == "Collection.delete"]
    phases = readOps(shard_dir / "phases.jsonl")
    setupS = sum(p.get("seconds", 0) for p in phases if p.get("phase") == "setup")
    callS = sum(p.get("seconds", 0) for p in phases if p.get("phase") == "call")
    teardownS = sum(p.get("seconds", 0) for p in phases if p.get("phase") == "teardown")
    return {
        "run": session.get("run", "unknown"),
        "sha": session.get("sha", "unknown"),
        "attempt": session.get("attempt", "1"),
        "shard": session.get("shard", shard_dir.name),
        "job_s": float(wall.get("wall_s", 0)),
        "pytest_s": float(session.get("total_seconds", 0)),
        "setup_s": round(setupS, 3),
        "call_s": round(callS, 3),
        "teardown_s": round(teardownS, 3),
        "pg_reset_s": round(sum(o.get("elapsed_ms", 0) for o in pgTruncate) / 1000, 3),
        "pg_probe_s": round(sum(o.get("elapsed_ms", 0) for o in pgProbe) / 1000, 3),
        "pg_lock_s": round(sum(o.get("elapsed_ms", 0) for o in pgLock) / 1000, 3),
        "pg_fallback_count": len(pgFallback),
        "flush_count": len(milvusFlush),
        "flush_s": round(sum(o.get("elapsed_ms", 0) for o in milvusFlush) / 1000, 3),
        "passed": tests - failures - errors - skipped,
        "failed": failures + errors,
        "skipped": skipped,
        "exit_code": int((shard_dir / "exit-code.txt").read_text().strip())
        if (shard_dir / "exit-code.txt").exists()
        else -1,
        "wiki200_delete_count": len(batch200Delete),
        "wiki200_flush_count": len(batch200Flush),
        "wiki200_flush_s": round(
            sum(o.get("elapsed_ms", 0) for o in batch200Flush) / 1000, 3
        ),
        "evidence": str(shard_dir),
    }


def groupOfRun(runName: str) -> tuple[int, str]:
    # local-r1-A / round1-A / r1-A
    cleaned = runName.replace("local-", "").replace("round", "r")
    parts = cleaned.split("-")
    roundNum = int(parts[0].lstrip("r")) if parts and parts[0].lstrip("r").isdigit() else 0
    group = parts[-1] if parts else "?"
    return roundNum, group


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--runs",
        default=str(Path(__file__).resolve().parent / "runs"),
    )
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parent / "report"),
    )
    args = parser.parse_args()
    runsRoot = Path(args.runs)
    outDir = Path(args.out)
    outDir.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    for shardDir in sorted(runsRoot.rglob("session.json")):
        parent = shardDir.parent
        runName = parent.parent.parent.name  # .../<run>/1/<shard>
        if "INVALID" in runName or "smoke" in runName:
            continue
        roundNum, group = groupOfRun(runName)
        row = summarizeShard(parent)
        row["round"] = roundNum
        row["group"] = group
        row["run_name"] = runName
        rows.append(row)

    if not rows:
        print("no completed shard artifacts found")
        return 1

    fieldnames = [
        "group", "round", "run_name", "sha", "attempt", "shard",
        "job_s", "pytest_s", "setup_s", "call_s", "teardown_s",
        "pg_reset_s", "pg_probe_s", "pg_lock_s", "pg_fallback_count",
        "flush_count", "flush_s", "wiki200_delete_count", "wiki200_flush_count",
        "wiki200_flush_s", "passed", "failed", "skipped", "exit_code", "evidence",
    ]
    with (outDir / "shards.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: (r["group"], r["round"], str(r["shard"]))))

    print("=== per group/round totals (sum of 4 shards) ===")
    summaryRows: list[dict[str, Any]] = []
    for group in sorted({r["group"] for r in rows}):
        for roundNum in sorted({r["round"] for r in rows if r["group"] == group}):
            sub = [r for r in rows if r["group"] == group and r["round"] == roundNum]
            if len(sub) != 4:
                print(f"{group} round {roundNum}: incomplete ({len(sub)}/4 shards)")
                continue
            jobS = sum(r["job_s"] for r in sub)
            pytestS = sum(r["pytest_s"] for r in sub)
            pgResetS = sum(r["pg_reset_s"] for r in sub)
            flushS = sum(r["flush_s"] for r in sub)
            maxShard = max(r["job_s"] for r in sub)
            summaryRows.append({
                "group": group, "round": roundNum,
                "job_sum_s": round(jobS, 3),
                "pytest_sum_s": round(pytestS, 3),
                "max_shard_s": round(maxShard, 3),
                "pg_reset_s": round(pgResetS, 3),
                "flush_s": round(flushS, 3),
                "flush_count": sum(r["flush_count"] for r in sub),
                "wiki200_delete": sum(r["wiki200_delete_count"] for r in sub),
                "wiki200_flush": sum(r["wiki200_flush_count"] for r in sub),
                "passed": sum(r["passed"] for r in sub),
                "failed": sum(r["failed"] for r in sub),
                "skipped": sum(r["skipped"] for r in sub),
                "rc_ok": all(r["exit_code"] == 0 for r in sub),
            })
            row = summaryRows[-1]
            print(
                f"{group} r{roundNum}: job_sum={row['job_sum_s']:.1f}s "
                f"pytest_sum={row['pytest_sum_s']:.1f}s max_shard={row['max_shard_s']:.1f}s "
                f"pg_reset={row['pg_reset_s']:.1f}s flush_n={row['flush_count']} "
                f"flush={row['flush_s']:.1f}s passed={row['passed']} failed={row['failed']} "
                f"skipped={row['skipped']} rc_ok={row['rc_ok']}"
            )
    if summaryRows:
        with (outDir / "rounds.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(summaryRows[0].keys()))
            writer.writeheader()
            writer.writerows(summaryRows)

    # Medians across rounds for each group (only complete 4-shard rounds)
    print("=== medians across complete rounds ===")
    medians: dict[str, dict[str, float]] = {}
    for group in sorted({r["group"] for r in summaryRows}):
        sub = [r for r in summaryRows if r["group"] == group]
        if not sub:
            continue
        med = {
            k: round(statistics.median(r[k] for r in sub), 3)
            for k in ("job_sum_s", "pytest_sum_s", "max_shard_s", "pg_reset_s", "flush_s")
        }
        medians[group] = med
        print(f"{group} (n={len(sub)}): {med}")

    if "A" in medians and "D" in medians:
        a, d = medians["A"], medians["D"]
        if a["job_sum_s"]:
            print(
                f"D vs A job_sum_s: "
                f"{(1 - d['job_sum_s'] / a['job_sum_s']) * 100:.2f}%"
            )
        if a["pg_reset_s"] and "B" in medians and medians["B"]["pg_reset_s"]:
            b = medians["B"]
            print(
                f"PG reset B vs A: "
                f"{(1 - b['pg_reset_s'] / a['pg_reset_s']) * 100:.2f}%"
            )
        if a["flush_s"] and "C" in medians and medians["C"]["flush_s"]:
            c = medians["C"]
            print(
                f"Milvus flush C vs A: "
                f"{(1 - c['flush_s'] / a['flush_s']) * 100:.2f}%"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
