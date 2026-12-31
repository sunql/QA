#!/usr/bin/env python3
"""Q4-C06 · 组装 docs/nav/ui/run-q4-c06.json（与 run-q4-c05.json 同 schema 族）。"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
EVID = Path(__file__).resolve().parents[1] / "evidence"
OUT = ROOT / "docs" / "nav" / "ui" / "run-q4-c06.json"


def load(name: str) -> dict:
    return json.loads((EVID / name).read_text(encoding="utf8"))


def main() -> int:
    env = load("00-env-snapshot.json")
    nav = load("01-nav-snapshot.json")
    probes = load("02-probes.json")
    cap = load("03-capture.json")
    chart = load("06-chart-resize.json") if (EVID / "06-chart-resize.json").exists() else None

    shots = []
    with (EVID / "04-shot-manifest.csv").open(encoding="utf8") as fh:
        for row in csv.DictReader(fh):
            shots.append(row)

    out = {
        "schema": "nav-ui-run/v1",
        "task": "Q4-C06",
        "phase": "after",
        "candidate": "feat/q4-c06-config-ops-security (base ca2fcfe2)",
        "branch": "feat/q4-c06-config-ops-security",
        "capturedAt": cap.get("capturedAt"),
        "baseUrl": "http://127.0.0.1:5213",
        "apiBase": "http://127.0.0.1:8063/api/v1",
        "db": "5434/qa_metadata_test_q4c06",
        "alembic": env["dedicated"]["alembicVersion"],
        "identities": ["q4c06_admin", "q4c06_ops", "q4c06_noauth"],
        "navSummary": {
            u: {
                "centers": nav[u]["centers"],
                "uniqueLeafCodes": nav[u]["uniqueLeafCodes"],
                "utilities": nav[u]["utilities"],
                "warningsCount": nav[u]["warningsCount"],
                "c06LeafCodesPresent": nav[u]["c06LeafCodesPresent"],
                "c06LeafCodesAbsent": nav[u]["c06LeafCodesAbsent"],
            }
            for u in nav
        },
        "menuStats": probes["menuStats"],
        "adminVisibleUniqueLeafCodes": probes["adminVisibleUniqueLeafCodes"],
        "hiddenItemCodesAbsentFromAdminNav": probes["hiddenItemCodesAbsentFromAdminNav"],
        "c06MenuVisibility": probes["c06MenuVisibility"],
        "shots": shots,
        "shotCount": len(shots),
        "measurements": cap["measurements"],
        "flows": cap["flows"],
        "chartResize": chart["routes"] if chart else None,
        "consoleErrors": cap["consoleErrors"],
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"wrote {OUT} shots={len(shots)} measurements={len(cap['measurements'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
