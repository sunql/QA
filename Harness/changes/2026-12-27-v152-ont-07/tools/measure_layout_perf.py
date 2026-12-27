#!/usr/bin/env python3
"""V1.5.2 ONT-07 · 画布首屏 / 局部展开分档实测（真实 PG + 完整 ASGI API 链路）。

用法（必须在隔离测试库上跑；脚本会 TRUNCATE 目标库）：
  cd backend
  TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c2' \
    .venv/bin/python ../Harness/changes/2026-12-27-v152-ont-07/tools/measure_layout_perf.py \
    ../Harness/changes/2026-12-27-v152-ont-07/layout-perf-backend.csv

⚠️ 只允许 qa_metadata_test* 库（复用 `app.tests._pg_support` 的双白名单护栏）。
⚠️ 数字口径：``first_call_ms`` / ``warm_call_ms`` 为进程内 ASGI（无网络跳）；
``peak_python_alloc_mb`` 为 tracemalloc 观测的 **Python 堆**峰值（非浏览器内存）。
"""

from __future__ import annotations

import asyncio
import csv
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

TIERS = (200, 1000, 3000)
_HEADERS = {
    "X-User-Id": "ont07-perf-reader",
    "X-User-Roles": "user",
    "X-User-Departments": "dept-a",
}
_COLUMNS = [
    "tier",
    "nodes",
    "edges",
    "mode",
    "returned_nodes",
    "returned_edges",
    "first_call_ms",
    "warm_call_ms",
    "peak_python_alloc_mb",
    "response_bytes",
    "http_status",
    "environment",
    "note",
]


async def _seed(factory: Any, count: int) -> tuple[int, int]:
    """种子 ``count`` 个类 + 链式关系（含一个 10 分支 hub 供局部展开）。"""
    from app.domain.models import OntologyClass, OntologyRelation

    async with factory() as session:
        classes = [
            OntologyClass(
                class_name=f"PERF_{index:05d}",
                class_alias=f"性能类 {index}",
                source_table=f"T_PERF_{index:05d}",
                object_type="Transaction",
                responsible_department="dept-a",
                responsible_user="owner1",
                version=1,
            )
            for index in range(count)
        ]
        session.add_all(classes)
        await session.flush()
        pairs: list[tuple[int, int, str]] = [
            (classes[i].id, classes[i + 1].id, "SUPPLIES" if i % 2 else "CONTAINS")
            for i in range(count - 1)
        ]
        for index in range(5, min(15, count)):
            pairs.append((classes[0].id, classes[index].id, "RELATED_TO"))
        session.add_all(
            [
                OntologyRelation(
                    source_class_id=source,
                    target_class_id=target,
                    relation_type=relation_type,
                )
                for source, target, relation_type in pairs
            ]
        )
        await session.commit()
    return count, len(pairs)


async def _timed_get(client: Any, params: dict[str, Any]) -> dict[str, Any]:
    tracemalloc.start()
    started = time.perf_counter()
    response = await client.get(
        "/api/v1/ontology/canvas", params=params, headers=_HEADERS
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    body = response.json() if response.status_code == 200 else {}
    return {
        "status": response.status_code,
        "elapsedMs": round(elapsed_ms, 2),
        "peakMb": round(peak / (1024 * 1024), 3),
        "bytes": len(response.content),
        "nodeCount": len(body.get("nodes", [])),
        "edgeCount": len(body.get("edges", [])),
    }


async def _measure_tier(client: Any, tier: int, nodes: int, edges: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    modes = (
        ("full", {}, f"GET /api/v1/ontology/canvas（全量，默认 ENABLE_KNOWLEDGE_DRAFT=false）"),
        (
            "focus_depth1",
            {"focus": "class:PERF_00000", "depth": 1},
            "局部展开：focus=hub PERF_00000，depth=1",
        ),
    )
    for mode, params, note in modes:
        cold = await _timed_get(client, params)
        warm = await _timed_get(client, params)
        rows.append(
            {
                "tier": tier,
                "nodes": nodes,
                "edges": edges,
                "mode": mode,
                "returned_nodes": warm["nodeCount"],
                "returned_edges": warm["edgeCount"],
                "first_call_ms": cold["elapsedMs"],
                "warm_call_ms": warm["elapsedMs"],
                "peak_python_alloc_mb": max(cold["peakMb"], warm["peakMb"]),
                "response_bytes": warm["bytes"],
                "http_status": warm["status"],
                "environment": "real PG (qa_metadata_test_v152_c2@5434) + in-process ASGI full chain",
                "note": note,
            }
        )
    return rows


async def main(out_path: Path) -> int:
    from httpx import ASGITransport, AsyncClient

    from app.infrastructure import database as dbModule
    from app.tests import _pg_support
    from app.tests._testapp import buildTestApp
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    engine = await _pg_support._newEngine()
    factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    dbModule._sessionFactory = factory
    dbModule._engine = engine
    rows: list[dict[str, Any]] = []
    try:
        app = buildTestApp(factory)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            for tier in TIERS:
                await _pg_support._truncateAll(engine)
                nodes, edges = await _seed(factory, tier)
                rows.extend(await _measure_tier(client, tier, nodes, edges))
    finally:
        await engine.dispose()

    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(
            f"tier={row['tier']} mode={row['mode']} nodes={row['returned_nodes']} "
            f"edges={row['returned_edges']} cold={row['first_call_ms']}ms "
            f"warm={row['warm_call_ms']}ms peak={row['peak_python_alloc_mb']}MB "
            f"status={row['http_status']}"
        )
    return 0


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("layout-perf-backend.csv")
    raise SystemExit(asyncio.run(main(target)))
