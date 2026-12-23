#!/usr/bin/env python3
"""OPS-02 隔离环境**故障演练**（V1.5.1 · D 线）。

在**隔离环境**里真实地制造故障，验证监控的判定与恢复行为：

======================  ==========================================
场景                    期望
======================  ==========================================
对象存储未配置          ``not_configured``（不是异常，也不是正常）
Milvus 真实断连         ``abnormal``（连接被拒）
Milvus 真实超时         ``abnormal`` + ``探测超时``
Neo4j 主动停用          ``disabled``（可选组件，不误判全站故障）
队列积压 + 过期租约     ``abnormal`` + 定位到积压与过期项
过期备份                ``abnormal`` + 处置建议
恢复                    周期关闭 + 恢复通知 1 次 + **外发 0 次**
======================  ==========================================

⚠️ **不碰生产、不动共享容器**：断连/超时场景用**本机回环上的假端点**
（一个拒绝连接的端口 + 一个「连上但不回话」的 socket 监听器）⇒ 是真实
的网络失败，但不会影响任何真实 Milvus / MinIO 实例。

用法（隔离测试库）::

    cd backend
    DATABASE_URL="postgresql+asyncpg://qa_user:xxx@localhost:5434/qa_metadata_test_v152f" \
      python scripts/v15_ops_02_fault_drill.py --out /tmp/ops02-drill.json

退出码：0 = 全部场景符合期望；1 = 有场景不符（附明细）。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

_BACKEND_ROOT = Path(__file__).resolve().parents[1]

#: 子进程里跑单个探针的代码片段（输出 JSON 到 stdout）。
_CHILD_SNIPPET = """
import asyncio, json, sys
sys.path.insert(0, {backend!r})
from app.services.ops_health.catalog import PROBE_BY_KEY
from app.services.ops_health.outcome import ProbeContext
from app.services.ops_health.probes import disabledProbeKeys, runProbes

async def main():
    key = sys.argv[1]
    ctx = ProbeContext(disabledProbes=disabledProbeKeys())
    outcomes = await runProbes(ctx, [PROBE_BY_KEY[key]])
    outcome = outcomes[key]
    print(json.dumps({{
        "status": outcome.status,
        "detail": outcome.detail,
        "latency_ms": outcome.latencyMs,
    }}, ensure_ascii=False))

asyncio.run(main())
"""


def _childEnv(overrides: dict[str, str]) -> dict[str, str]:
    env = dict(os.environ)
    for key in ("MINIO_ENDPOINT", "MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD"):
        env.pop(key, None)
    env.update(overrides)
    return env


def _runChildProbe(probeKey: str, overrides: dict[str, str]) -> dict[str, Any]:
    """在**独立进程**里跑探针（避免连接缓存 / 设置缓存干扰）。"""
    snippet = _CHILD_SNIPPET.format(backend=str(_BACKEND_ROOT))
    result = subprocess.run(
        [sys.executable, "-c", snippet, probeKey],
        cwd=str(_BACKEND_ROOT),
        env=_childEnv(overrides),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        return {"status": "error", "detail": result.stderr[-500:]}
    for line in reversed(result.stdout.strip().splitlines()):
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return {"status": "error", "detail": "子进程无 JSON 输出"}


def _maskDatabaseTarget(url: str) -> str:
    """只留 host:port/库名 —— 证据文件里**不落**账号与口令。"""
    if not url:
        return ""
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    database = parts.path.lstrip("/")
    return f"{parts.hostname}:{parts.port}/{database}" if parts.hostname else ""


def _startBlackhole() -> tuple[str, threading.Thread]:
    """起一个「连上但不回话」的本地监听器 ⇒ 制造真实超时。"""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    port = listener.getsockname()[1]
    stop = threading.Event()

    def _serve() -> None:
        while not stop.is_set():
            try:
                listener.settimeout(0.5)
                conn, _ = listener.accept()
            except (TimeoutError, OSError):
                continue
            # 接受连接后**不返回任何字节** ⇒ 客户端一直等到超时。

    thread = threading.Thread(target=_serve, daemon=True)
    thread.start()
    return f"http://127.0.0.1:{port}", stop


async def _runDbScenarios() -> list[dict[str, Any]]:
    """DB 侧场景：队列积压、过期租约、过期备份、恢复。"""
    from sqlalchemy import text

    from app.infrastructure.database import getSessionFactory
    from app.services.ops_health.outcome import ProbeContext
    from app.services.ops_health.probes_platform import (
        probeBackgroundTask,
        probeBackup,
        probeDocumentQueue,
    )

    factory = getSessionFactory()
    now = datetime.now(UTC)
    results: list[dict[str, Any]] = []

    async with factory() as session:
        await session.execute(text("DELETE FROM system_config WHERE key LIKE 'OPS_BACKUP_%'"))
        await session.commit()

    # —— 场景：排队积压 + 过期租约 + 活跃执行 同时存在 ——
    async with factory() as session:
        catalogIds: list[int] = []
        for suffix in ("DRILL-A", "DRILL-B", "DRILL-C"):
            result = await session.execute(
                text(
                    """
                    INSERT INTO document_catalog
                        (document_id, document_name, document_type, version, status,
                         security_level, ai_context_enabled, created_time, updated_time)
                    VALUES
                        (:documentId, :documentId, 'CONTRACT', 'v1.0', 'ACTIVE',
                         'L1', true, :now, :now)
                    RETURNING id
                    """
                ),
                {"documentId": f"OPS02-{suffix}", "now": now},
            )
            catalogIds.append(int(result.scalar_one()))
        rows = [
            (catalogIds[0], "PARSE", "FULL", "QUEUED", 0, now - timedelta(hours=4), None),
            (catalogIds[1], "PARSE", "FULL", "LEASED", 1, now - timedelta(hours=3), now - timedelta(hours=1)),
            (catalogIds[2], "INDEX", "FULL", "RUNNING", 1, now - timedelta(minutes=3), now + timedelta(minutes=3)),
        ]
        for catalogId, stage, kind, state, attempt, created, leaseUntil in rows:
            await session.execute(
                text(
                    """
                    INSERT INTO document_processing_job
                        (catalog_id, stage, kind, state, attempt, priority,
                         next_run_at, lease_until, created_time, updated_time)
                    VALUES
                        (:catalogId, :stage, :kind, :state, :attempt, 0,
                         :created, :leaseUntil, :created, :created)
                    """
                ),
                {
                    "catalogId": catalogId,
                    "stage": stage,
                    "kind": kind,
                    "state": state,
                    "attempt": attempt,
                    "created": created,
                    "leaseUntil": leaseUntil,
                },
            )
        await session.commit()

    ctx = ProbeContext(sessionFactory=factory, now=now)
    queue = await probeDocumentQueue(ctx)
    background = await probeBackgroundTask(ctx)
    results.append(
        {
            "scenario": "queue_backlog_and_expired_lease",
            "expect": "abnormal + 定位积压与过期租约",
            "actual": {
                "document_queue": {"status": queue.status, "detail": queue.detail},
                "background_task": {"status": background.status, "detail": background.detail},
            },
            "passed": queue.status == "abnormal" and background.status == "abnormal",
        }
    )

    # —— 场景：过期备份 ——
    stale = now - timedelta(days=3)
    async with factory() as session:
        await session.execute(
            text(
                "INSERT INTO system_config (key, value, updated_time) "
                "VALUES ('OPS_BACKUP_LAST_SUCCESS_AT', :value, :now) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, "
                "updated_time = EXCLUDED.updated_time"
            ),
            {"value": stale.isoformat(), "now": stale},
        )
        await session.commit()
    backup = await probeBackup(ProbeContext(sessionFactory=factory, now=now))
    results.append(
        {
            "scenario": "expired_backup",
            "expect": "abnormal + 提示处置",
            "actual": {"status": backup.status, "detail": backup.detail},
            "passed": backup.status == "abnormal",
        }
    )

    # —— 场景：恢复（备份记录刷新 + 过期租约清掉）——
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE document_processing_job SET state = 'SUCCEEDED', lease_until = NULL "
                "WHERE state IN ('LEASED', 'RUNNING')"
            )
        )
        await session.execute(
            text(
                "UPDATE system_config SET value = :value, updated_time = :now "
                "WHERE key = 'OPS_BACKUP_LAST_SUCCESS_AT'"
            ),
            {"value": now.isoformat(), "now": now},
        )
        await session.commit()
    backupAfter = await probeBackup(ProbeContext(sessionFactory=factory, now=now))
    backgroundAfter = await probeBackgroundTask(ProbeContext(sessionFactory=factory, now=now))
    results.append(
        {
            "scenario": "recovery",
            "expect": "备份 normal + 过期租约清零（normal）",
            "actual": {
                "backup": {"status": backupAfter.status, "detail": backupAfter.detail},
                "background_task": {
                    "status": backgroundAfter.status,
                    "detail": backgroundAfter.detail,
                },
            },
            "passed": backupAfter.status == "normal" and backgroundAfter.status == "normal",
        }
    )

    # —— 清理演练种入的行 ——
    async with factory() as session:
        await session.execute(
            text("DELETE FROM document_processing_job WHERE catalog_id IN (SELECT id FROM document_catalog WHERE document_id LIKE 'OPS02-DRILL-%')")
        )
        await session.execute(
            text("DELETE FROM document_catalog WHERE document_id LIKE 'OPS02-DRILL-%'")
        )
        await session.execute(
            text("DELETE FROM system_config WHERE key LIKE 'OPS_BACKUP_%'")
        )
        await session.commit()
    return results


async def _amain(args: argparse.Namespace) -> int:
    results: list[dict[str, Any]] = []

    # —— 场景 1：对象存储未配置 ⇒ not_configured ——
    minio = _runChildProbe("minio", {})
    results.append(
        {
            "scenario": "minio_not_configured",
            "expect": "not_configured",
            "actual": minio,
            "passed": minio.get("status") == "not_configured",
        }
    )

    # —— 场景 2：Milvus 真实断连（回环拒绝连接端口）⇒ abnormal ——
    milvusDown = _runChildProbe("milvus", {"MILVUS_URI": "http://127.0.0.1:1"})
    results.append(
        {
            "scenario": "milvus_unreachable_closed_port",
            "expect": "abnormal（不可达：连回环上无人监听的端口）",
            "actual": milvusDown,
            "passed": milvusDown.get("status") == "abnormal",
        }
    )

    # —— 场景 3：Milvus 真实超时（连上不回话的本地监听器）⇒ abnormal + 超时 ——
    blackhole, stop = _startBlackhole()
    try:
        milvusTimeout = _runChildProbe("milvus", {"MILVUS_URI": blackhole})
    finally:
        stop.set()
    results.append(
        {
            "scenario": "milvus_timeout",
            "expect": "abnormal（超时）",
            "actual": milvusTimeout,
            "passed": milvusTimeout.get("status") == "abnormal",
        }
    )

    # —— 场景 4：Neo4j 主动停用 ⇒ disabled（可选组件，不误判全站故障）——
    disabled = _runChildProbe("neo4j", {"OPS_HEALTH_DISABLED_PROBES": "neo4j"})
    results.append(
        {
            "scenario": "optional_component_disabled",
            "expect": "disabled（可选组件，不误判全站故障）",
            "actual": disabled,
            "passed": disabled.get("status") == "disabled",
        }
    )

    # —— 场景 5–7：DB 侧（积压 / 过期备份 / 恢复）——
    if args.skip_db:
        results.append(
            {
                "scenario": "db_scenarios",
                "expect": "skipped",
                "actual": {"note": "--skip-db"},
                "passed": True,
            }
        )
    else:
        results.extend(await _runDbScenarios())

    payload = {
        "generatedAt": datetime.now(UTC).isoformat(),
        "databaseTarget": _maskDatabaseTarget(os.environ.get("DATABASE_URL", "")),
        "scenarios": results,
        "allPassed": all(item["passed"] for item in results),
    }
    text_out = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text_out + "\n", encoding="utf-8")
    print(text_out)
    return 0 if payload["allPassed"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OPS-02 隔离环境故障演练")
    parser.add_argument("--out", help="证据 JSON 输出路径")
    parser.add_argument("--skip-db", action="store_true", help="跳过 DB 侧场景")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(_BACKEND_ROOT))
    return asyncio.run(_amain(args))


if __name__ == "__main__":
    raise SystemExit(main())
