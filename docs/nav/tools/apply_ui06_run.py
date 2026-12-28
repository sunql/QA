#!/usr/bin/env python3
"""把 docs/nav/ui/run-<phase>.json 运行结果回填到 coverage.json（不改矩阵分母）。

状态口径（UI-06 规则）：
- 隐藏行且确认未出现在授权导航：status=N/A，附 hiddenEvidence（不放开权限）；
- 开放行真实截图全部采集：本阶段（改前）status 保持「待验」并写入 shots.before，
  待整改后同视口复拍与人工逐页对照后才可置 PASS/FAIL；
- 任一阻塞：status=BLOCKED；失败：status=FAIL；
- 不写本地绝对路径，只写相对 docs/nav/ui 的路径。
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
UI_DIR = ROOT / "docs" / "nav" / "ui"
COVERAGE = UI_DIR / "coverage.json"


def apply_run(phase: str) -> None:
    run_path = UI_DIR / f"run-{phase}.json"
    if not run_path.exists():
        raise SystemExit(f"run report not found: {run_path}")
    coverage = json.loads(COVERAGE.read_text(encoding="utf-8"))
    run = json.loads(run_path.read_text(encoding="utf-8"))
    rows = coverage.get("rows", [])
    applied = {"captured": 0, "blocked": 0, "failed": 0, "hidden-verified": 0}
    for row in rows:
        entry = run.get("rows", {}).get(row["id"])
        if not entry:
            continue
        status = entry.get("status")
        applied[status] = applied.get(status, 0) + 1
        row.setdefault("shots", {"before": [], "after": []})
        if status == "hidden-verified":
            row["status"] = "N/A"
            row["hiddenEvidence"] = entry.get("hiddenEvidence")
            row["note"] = (
                "隐藏项：已核验授权导航响应不含该叶码（未放开权限）；"
                "不可见证据见 docs/nav/ui/run-%s.json" % phase
            )
            continue
        row["runStatus"] = status
        if status == "blocked":
            row["status"] = "BLOCKED"
            row["note"] = entry.get("reason") or "BLOCKED（缺少真实环境/前提）"
            continue
        if status == "failed":
            row["status"] = "FAIL"
            row["note"] = entry.get("reason") or "采集失败"
            continue
        # captured
        shots = [
            vp["screenshot"]
            for vp in entry.get("viewports", [])
            if vp.get("screenshot")
        ]
        fulls = [
            vp["fullPageScreenshot"]
            for vp in entry.get("viewports", [])
            if vp.get("fullPageScreenshot")
        ]
        row["shots"][phase] = shots
        if fulls:
            row["shots"][f"{phase}FullPage"] = fulls
        if phase == "before":
            row["status"] = "待验"
            row["note"] = (
                "改前实图已采（%d 视口%s）；待整改后同路由同视口复拍并人工逐页对照"
                % (len(shots), "，另含长页 fullPage %d 张" % len(fulls) if fulls else "")
            )
        else:
            row["status"] = "待验"
            row["note"] = "改后实图已采；待人工逐页核对差异并给出 PASS/FAIL 结论"
    coverage["lastRun"] = {
        "phase": phase,
        "sha": run.get("sha"),
        "baseUrl": run.get("baseUrl"),
        "startedAt": run.get("startedAt"),
        "updatedAt": run.get("updatedAt"),
        "navApiStatus": run.get("navApiStatus"),
        "authorizedCenters": run.get("authorizedCenters"),
        "authorizedLeafCount": run.get("authorizedLeafCount"),
        "counts": applied,
    }
    if run.get("navApiStatus") == 200:
        centers = len(run.get("authorizedCenters") or [])
        leaves = run.get("authorizedLeafCount") or 0
        coverage.setdefault("reconciliation", {})["authorizedNavVerification"] = (
            "隔离环境真实响应 200：已授权中心 %d 个（%s），叶码 %d 个（合成 admin 身份）；"
            "本地共享栈仍 BLOCKED（旧构建/未迁移/未开启 ENABLE_NAV_CENTERS）"
            % (centers, "、".join(run.get("authorizedCenters") or []), leaves)
        )
    COVERAGE.write_text(
        json.dumps(coverage, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_shot_manifest(phase, coverage, run)
    print(f"applied {phase}: {applied}")


def write_shot_manifest(phase: str, coverage: dict, run: dict) -> None:
    """写出逐视口截图清单 CSV（相对路径，离线可查）。"""
    rows_by_id = {row["id"]: row for row in coverage.get("rows", [])}
    manifest = UI_DIR / f"shot-manifest-{phase}.csv"
    fieldnames = [
        "id", "center", "name", "path", "tier", "condition", "viewport",
        "status", "finalUrl", "navApiStatus", "screenshot", "fullPageScreenshot",
        "capturedAt", "note",
    ]
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row_id in sorted(run.get("rows", {}).keys(), key=lambda value: int(value[1:])):
            entry = run["rows"][row_id]
            row = rows_by_id.get(row_id, {})
            if entry.get("status") in ("hidden-verified", "blocked", "failed"):
                writer.writerow({
                    "id": row_id,
                    "center": row.get("center", ""),
                    "name": row.get("name", ""),
                    "path": row.get("path", ""),
                    "tier": row.get("tier", ""),
                    "condition": row.get("condition", ""),
                    "viewport": "all",
                    "status": entry.get("status", ""),
                    "finalUrl": "",
                    "navApiStatus": run.get("navApiStatus", ""),
                    "screenshot": "",
                    "fullPageScreenshot": "",
                    "capturedAt": "",
                    "note": entry.get("reason") or "",
                })
                continue
            for vp in entry.get("viewports", []):
                writer.writerow({
                    "id": row_id,
                    "center": row.get("center", ""),
                    "name": row.get("name", ""),
                    "path": row.get("path", ""),
                    "tier": row.get("tier", ""),
                    "condition": row.get("condition", ""),
                    "viewport": vp.get("viewport", ""),
                    "status": vp.get("status", ""),
                    "finalUrl": vp.get("finalUrl", ""),
                    "navApiStatus": vp.get("navApiStatus", ""),
                    "screenshot": vp.get("screenshot", ""),
                    "fullPageScreenshot": vp.get("fullPageScreenshot", ""),
                    "capturedAt": vp.get("capturedAt", ""),
                    "note": vp.get("blockedReason") or vp.get("error") or "",
                })


def main() -> None:
    phase = sys.argv[1] if len(sys.argv) > 1 else "before"
    if phase not in ("before", "after"):
        raise SystemExit("phase must be before or after")
    apply_run(phase)


if __name__ == "__main__":
    main()
