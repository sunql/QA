#!/usr/bin/env python3
"""V1.0 B02 · O-18 双 registry 热更新实测（真双进程 + 真 PG LISTEN/NOTIFY + 审计）。

父进程用生产 ``FeatureRuleService`` + ``notifyRegistryChanged``（事务内
pg_notify，提交才广播）依次执行：创建（发布）→ 更新（版本+1）→ 乐观锁冲突
（失败回滚，不广播）→ 停用（失效）→ 重新启用（回滚失效）→ 删除（回滚/移除）；
两个**独立子进程**各自持有 ``FeatureRuleRegistry`` + ``FeatureRuleCacheMonitor``
（独立 DB 连接 LISTEN），每步核对两边快照收敛与快照保留，并核对
``audit_outbox`` 审计事件完整留存。

隔离：使用独立测试库 ``qa_metadata_test_b02``（5434），不碰 5433 / D01。
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
CODE = "B02_HOT_RULE"
SCOPE = ("B02_HOT", "FEATURE", "RISK")


def _assertIsolatedTestDb(url: str) -> Any:
    """只允许回环主机上的 qa_metadata_test* 测试库（防误删共享/生产审计）。"""
    import re

    from sqlalchemy.engine import make_url

    parsed = make_url(url)
    host = (parsed.host or "").lower()
    name = parsed.database or ""
    if host not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit(f"拒绝：非回环测试库主机 {host!r}")
    if not re.match(r"^qa_metadata_test($|_)", name):
        raise SystemExit(f"拒绝：非测试库名 {name!r}（必须 qa_metadata_test*）")
    return parsed


async def workerMain(args: argparse.Namespace) -> int:
    dbUrl = os.environ.get("B02_WORKER_DATABASE_URL") or args.db_url
    _assertIsolatedTestDb(dbUrl)
    os.environ["DATABASE_URL"] = dbUrl
    os.environ["APP_ENV"] = "test"
    from app.config import getSettings

    getSettings.cache_clear()
    from app.services.feature_rule_cache_monitor import FeatureRuleCacheMonitor
    from app.services.feature_rule_registry import feature_rule_registry

    monitor = FeatureRuleCacheMonitor()
    await monitor.start()
    statusPath = Path(args.status_dir) / f"worker-{args.worker}.json"
    stopPath = Path(args.status_dir) / f"stop-{args.worker}"

    def snapshot() -> dict[str, Any]:
        try:
            rules = feature_rule_registry.getEnabledRules(*SCOPE)
            items = [
                {
                    "id": rule.id,
                    "code": rule.code,
                    "priority": rule.priority,
                    "feature": rule.feature_name,
                    "thresholds": [
                        [
                            th.severity,
                            th.operator,
                            str(th.threshold_value),
                            th.unit,
                        ]
                        for th in rule.thresholds
                    ],
                }
                for rule in rules
            ]
        except Exception as exc:  # noqa: BLE001
            items = []
            return {
                "worker": args.worker,
                "pid": os.getpid(),
                "ready": False,
                "error": f"{type(exc).__name__}: {exc}"[:160],
                "rules": [],
                "ts": time.time(),
            }
        return {
            "worker": args.worker,
            "pid": os.getpid(),
            "ready": feature_rule_registry.isReady(),
            "rules": items,
            "ts": time.time(),
        }

    while not stopPath.exists():
        tmp = statusPath.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(snapshot(), ensure_ascii=False), encoding="utf-8"
        )
        tmp.replace(statusPath)
        await asyncio.sleep(0.05)
    await monitor.stop()
    return 0


def _readStatus(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


async def _waitConverge(
    statusDir: Path, predicate: Any, *, timeout: float = 12.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        statuses = {}
        for worker in ("a", "b"):
            status = _readStatus(statusDir / f"worker-{worker}.json")
            if status is not None:
                statuses[worker] = status
        last = statuses
        if len(statuses) == 2 and all(
            status.get("ready")
            and not status.get("error")
            and predicate(status.get("rules") or [])
            for status in statuses.values()
        ):
            return statuses
        await asyncio.sleep(0.1)
    raise TimeoutError(f"双 registry 未在 {timeout}s 内收敛：{last}")


def _ruleView(rules: list[dict[str, Any]]) -> dict[str, Any] | None:
    for rule in rules:
        if rule.get("code") == CODE:
            return rule
    return None


async def _auditCount(session: Any) -> int:
    from sqlalchemy import text

    rows = (
        await session.execute(
            text(
                "SELECT payload FROM audit_outbox "
                "WHERE entity_type = 'feature_rule' ORDER BY id"
            )
        )
    ).all()
    count = 0
    for (payload,) in rows:
        data = payload if isinstance(payload, dict) else json.loads(payload or "{}")
        for side in ("before", "after"):
            if isinstance(data.get(side), dict) and data[side].get("code") == CODE:
                count += 1
                break
    return count


async def runParent(args: argparse.Namespace) -> int:
    parsedDb = _assertIsolatedTestDb(args.db_url)
    os.environ["DATABASE_URL"] = args.db_url
    os.environ["APP_ENV"] = "test"
    from app.config import getSettings
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import (
        AsyncSession,
        async_sessionmaker,
        create_async_engine,
    )

    getSettings.cache_clear()
    from app.dependencies import CurrentUser
    from app.domain.exceptions import FeatureRuleVersionConflictError
    from app.domain.schemas import (
        FeatureRuleCreate,
        FeatureRuleUpdate,
    )
    from app.services.feature_rule_registry import notifyRegistryChanged
    from app.services.feature_rule_service import FeatureRuleService

    statusDir = Path(
        args.status_dir or "/tmp/b02_o18_status"
    ).resolve()
    statusDir.mkdir(parents=True, exist_ok=True)
    for file in statusDir.glob("worker-*.json"):
        file.unlink()
    for file in statusDir.glob("stop-*"):
        file.unlink()

    engine = create_async_engine(args.db_url)
    sessionFactory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )

    async def cleanupRule() -> None:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "DELETE FROM feature_rule_threshold WHERE rule_id IN "
                    "(SELECT id FROM feature_rule WHERE code = :c)"
                ),
                {"c": CODE},
            )
            await conn.execute(
                text("DELETE FROM feature_rule WHERE code = :c"), {"c": CODE}
            )
            rows = (
                await conn.execute(
                    text(
                        "SELECT id, payload FROM audit_outbox "
                        "WHERE entity_type = 'feature_rule'"
                    )
                )
            ).all()
            deleteIds = []
            for rowId, payload in rows:
                data = (
                    payload
                    if isinstance(payload, dict)
                    else json.loads(payload or "{}")
                )
                if any(
                    isinstance(data.get(side), dict)
                    and data[side].get("code") == CODE
                    for side in ("before", "after")
                ):
                    deleteIds.append(int(rowId))
            if deleteIds:
                await conn.execute(
                    text("DELETE FROM audit_outbox WHERE id = ANY(:ids)"),
                    {"ids": deleteIds},
                )

    await cleanupRule()

    env = dict(os.environ)
    env["DATABASE_URL"] = args.db_url
    env["B02_WORKER_DATABASE_URL"] = args.db_url
    env["APP_ENV"] = "test"
    env["PYTHONPATH"] = str(BACKEND_DIR)
    script = str(Path(__file__).resolve())
    workers: dict[str, subprocess.Popen] = {}
    steps: list[dict[str, Any]] = []
    failures: list[str] = []
    try:
        for worker in ("a", "b"):
            workers[worker] = subprocess.Popen(
                [
                    sys.executable,
                    script,
                    "--worker",
                    worker,
                    "--status-dir",
                    str(statusDir),
                ],
                env=env,
                cwd=str(BACKEND_DIR),
            )
        await _waitConverge(statusDir, lambda rules: _ruleView(rules) is None)
        pids = {w: p.pid for w, p in workers.items()}

        actor = CurrentUser(
            userId="b02-hot-admin",
            tenantId="default",
            roles=("admin",),
            departments=("b02_test",),
            dbUserId=None,
        )
        service = FeatureRuleService()
        async with sessionFactory() as session:
            audit0 = await _auditCount(session)

        async def recordStep(name: str, statuses: dict[str, Any]) -> None:
            async with sessionFactory() as session:
                audit = await _auditCount(session)
            steps.append(
                {
                    "step": name,
                    "workerA": statuses.get("a"),
                    "workerB": statuses.get("b"),
                    "auditCount": audit,
                    "pids": [statuses.get(w, {}).get("pid") for w in ("a", "b")],
                }
            )

        # 1) 创建（发布）
        async with sessionFactory() as session:
            dto = FeatureRuleCreate.model_validate(
                {
                    "code": CODE,
                    "data_object": SCOPE[0],
                    "data_layer": SCOPE[1],
                    "target_level": SCOPE[2],
                    "feature_name": "b02_hot_score",
                    "enabled": True,
                    "priority": 100,
                    "thresholds": [
                        {
                            "severity": "HIGH",
                            "operator": "lt",
                            "threshold_value": 50,
                            "unit": "score",
                            "threshold_order": 1,
                        }
                    ],
                }
            )
            row = await service.createRule(session, dto, actor)
            await notifyRegistryChanged(
                session, rule_id=row.id, reason="create"
            )
            await session.commit()
            ruleId = row.id
        statuses = await _waitConverge(
            statusDir,
            lambda rules: (_ruleView(rules) or {}).get("priority") == 100,
        )
        await recordStep("create", statuses)

        # 2) 更新（版本 +1）
        async with sessionFactory() as session:
            await service.updateRule(
                session, CODE, FeatureRuleUpdate(version=1, priority=200), actor
            )
            await notifyRegistryChanged(
                session, rule_id=ruleId, reason="update"
            )
            await session.commit()
        statuses = await _waitConverge(
            statusDir,
            lambda rules: (_ruleView(rules) or {}).get("priority") == 200,
        )
        await recordStep("update", statuses)

        # 3) 乐观锁冲突（失败回滚；不广播；快照/审计不变）
        async with sessionFactory() as session:
            auditBeforeConflict = await _auditCount(session)
            conflictError = ""
            try:
                await service.updateRule(
                    session,
                    CODE,
                    FeatureRuleUpdate(version=1, priority=999),
                    actor,
                )
                await notifyRegistryChanged(
                    session, rule_id=ruleId, reason="update"
                )
                await session.commit()
            except FeatureRuleVersionConflictError as exc:
                conflictError = str(exc)
                await session.rollback()
        await asyncio.sleep(0.4)
        statuses = await _waitConverge(
            statusDir,
            lambda rules: (_ruleView(rules) or {}).get("priority") == 200,
        )
        async with sessionFactory() as session:
            auditAfterConflict = await _auditCount(session)
        steps.append(
            {
                "step": "conflict_rollback",
                "conflictError": conflictError,
                "auditBefore": auditBeforeConflict,
                "auditAfter": auditAfterConflict,
                "workerA": statuses.get("a"),
                "workerB": statuses.get("b"),
            }
        )
        if not conflictError or auditBeforeConflict != auditAfterConflict:
            failures.append("乐观锁冲突未正确拒绝或审计被写入")

        # 4) 停用（失效）
        async with sessionFactory() as session:
            await service.toggleEnabled(session, CODE, False, actor)
            await notifyRegistryChanged(
                session, rule_id=ruleId, reason="toggle"
            )
            await session.commit()
        statuses = await _waitConverge(
            statusDir, lambda rules: _ruleView(rules) is None
        )
        await recordStep("disable", statuses)

        # 5) 重新启用（回滚失效）
        async with sessionFactory() as session:
            await service.toggleEnabled(session, CODE, True, actor)
            await notifyRegistryChanged(
                session, rule_id=ruleId, reason="toggle"
            )
            await session.commit()
        statuses = await _waitConverge(
            statusDir,
            lambda rules: (_ruleView(rules) or {}).get("priority") == 200,
        )
        await recordStep("reenable_rollback", statuses)

        # 6) 删除（回滚/移除）
        async with sessionFactory() as session:
            await service.deleteRule(session, CODE, actor)
            await notifyRegistryChanged(
                session, rule_id=ruleId, reason="delete"
            )
            await session.commit()
        statuses = await _waitConverge(
            statusDir, lambda rules: _ruleView(rules) is None
        )
        await recordStep("delete_rollback", statuses)

        # 审计事件与快照核对
        async with sessionFactory() as session:
            auditRows = (
                await session.execute(
                    text(
                        "SELECT id, event_type, entity_id, actor, payload "
                        "FROM audit_outbox WHERE entity_type = 'feature_rule' "
                        "ORDER BY id"
                    )
                )
            ).all()
        events = []
        for rowId, eventType, entityId, actorName, payload in auditRows:
            data = (
                payload
                if isinstance(payload, dict)
                else json.loads(payload or "{}")
            )
            if any(
                isinstance(data.get(side), dict)
                and data[side].get("code") == CODE
                for side in ("before", "after")
            ):
                events.append(
                    {
                        "id": int(rowId),
                        "eventType": eventType,
                        "entityId": int(entityId),
                        "actor": actorName,
                        "hasBefore": data.get("before") is not None,
                        "hasAfter": data.get("after") is not None,
                        "afterPriority": (
                            data.get("after", {}).get("priority")
                            if isinstance(data.get("after"), dict)
                            else None
                        ),
                    }
                )
        eventTypes = [event["eventType"] for event in events]
        expected = [
            "feature_rule_created",
            "feature_rule_updated",
            "feature_rule_updated",
            "feature_rule_updated",
            "feature_rule_deleted",
        ]
        if eventTypes != expected:
            failures.append(f"审计事件序列不符：{eventTypes} != {expected}")
        if pids["a"] == pids["b"]:
            failures.append("两个 registry 不是独立进程")
        for step in steps:
            if step.get("workerA", {}).get("pid") == step.get(
                "workerB", {}
            ).get("pid"):
                failures.append(f"{step['step']}：双进程 PID 相同")
    finally:
        for worker in ("a", "b"):
            (statusDir / f"stop-{worker}").write_text("stop", encoding="utf-8")
        for worker, proc in workers.items():
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
        await engine.dispose()

    payload = {
        "tool": "B02 dual_registry_hot_update",
        "database": parsedDb.database,
        "host": f"{parsedDb.host}:{parsedDb.port or ''}",
        "ruleCode": CODE,
        "auditStartCount": audit0,
        "pids": pids,
        "steps": steps,
        "auditEvents": events,
        "failures": failures,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if args.out_csv:
        with open(args.out_csv, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(
                [
                    "step",
                    "pid_a",
                    "pid_b",
                    "worker_a_rules",
                    "worker_b_rules",
                    "audit_count",
                ]
            )
            for step in steps:
                writer.writerow(
                    [
                        step["step"],
                        (step.get("workerA") or {}).get("pid"),
                        (step.get("workerB") or {}).get("pid"),
                        json.dumps(
                            (step.get("workerA") or {}).get("rules"), ensure_ascii=False
                        ),
                        json.dumps(
                            (step.get("workerB") or {}).get("rules"), ensure_ascii=False
                        ),
                        step.get("auditCount", ""),
                    ]
                )
    print(
        f"O18 双 registry：步骤 {len(steps)}；审计事件 {len(events)}；"
        f"PIDs {pids.get('a')}/{pids.get('b')}；失败 {len(failures)}"
    )
    for failure in failures:
        print("  FAIL:", failure)
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="B02 O18 双 registry 热更新")
    parser.add_argument("--worker", default="")
    parser.add_argument("--db-url", default="")
    parser.add_argument("--status-dir", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--out-csv", default="")
    args = parser.parse_args()
    if args.worker:
        return asyncio.run(workerMain(args))
    if not args.db_url:
        args.db_url = os.environ.get("B02_TEST_DATABASE_URL") or os.environ.get(
            "TEST_DATABASE_URL", ""
        )
    if not args.db_url:
        print("缺少 --db-url / B02_TEST_DATABASE_URL / TEST_DATABASE_URL", file=sys.stderr)
        return 2
    return asyncio.run(runParent(args))


if __name__ == "__main__":
    raise SystemExit(main())
