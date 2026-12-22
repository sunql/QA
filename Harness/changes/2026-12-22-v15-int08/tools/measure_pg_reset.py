#!/usr/bin/env python3
"""B03-PG 小样实测（INT-08 · T03）：同一独占测试库交替 full / selective。

只做真实 PostgreSQL 清理计费：每轮先 full 清空，再写入 1 行 wiki_page（稀疏态），
分别测 full 与 selective 的清理表数与耗时；输出 JSON（无连接串/业务正文）。
需显式导出 ``TEST_DATABASE_URL``（库名 ``qa_metadata_test*`` + 回环主机）。
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.tests import _pg_reset, _pg_support
from sqlalchemy import text

TRIALS = 5


def _median(rows: list[dict], key: str) -> float:
    return round(statistics.median(float(row[key]) for row in rows), 2)


async def _seedSparseRow(engine, label: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO wiki_page (page_id, title, content) VALUES (:pid, :t, :c)"),
            {"pid": f"INT08-PG-{label}", "t": "稀疏写入", "c": "c"},
        )


async def main() -> int:
    if not (os.environ.get("TEST_DATABASE_URL") or "").strip():
        print("缺少 TEST_DATABASE_URL（必须指向独占测试库）", file=sys.stderr)
        return 2
    engine = await _pg_support._newEngine()
    results: dict[str, list[dict]] = {"full": [], "selective": []}
    try:
        for trial in range(1, TRIALS + 1):
            order = ("full", "selective") if trial % 2 else ("selective", "full")
            for mode in order:
                await _pg_reset.executeReset(engine, mode="full")
                await _seedSparseRow(engine, f"{trial}-{mode}")
                started = time.perf_counter()
                report = await _pg_reset.executeReset(engine, mode=mode)
                wallMs = (time.perf_counter() - started) * 1000.0
                results[mode].append(
                    {
                        "trial": trial,
                        "wallMs": round(wallMs, 2),
                        "totalMs": round(report.totalMs, 2),
                        "probeMs": round(report.probeMs, 2),
                        "lockWaitMs": round(report.lockWaitMs, 2),
                        "truncateMs": round(report.truncateMs, 2),
                        "totalTables": report.totalTables,
                        "truncatedTables": len(report.truncatedTables),
                        "directTables": len(report.directTables),
                        "closureTables": len(report.closureTables),
                        "executedMode": report.executedMode,
                        "fallbackReason": report.fallbackReason,
                    }
                )
        await _pg_reset.executeReset(engine, mode="full")
    finally:
        await engine.dispose()
    summary = {
        mode: {
            "trials": len(rows),
            "medianTotalMs": _median(rows, "totalMs"),
            "medianWallMs": _median(rows, "wallMs"),
            "medianTruncatedTables": _median(rows, "truncatedTables"),
            "rows": rows,
        }
        for mode, rows in results.items()
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
