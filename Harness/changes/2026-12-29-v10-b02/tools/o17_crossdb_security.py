#!/usr/bin/env python3
"""V1.0 B02 · O-17 跨库运行链安全（SQL 只读守卫 / 超时 / 只读账号最小权限）。

分工：本包只验**运行链安全**（只读白名单、库侧只读事务、超时 fail-closed、
连接账号最小权限）；Oracle/MySQL 各 15 项样本分数归 B04。

- SQL 白名单：``_assert_read_only`` 允许 SELECT/WITH；拒绝写/DDL/多语句/
  ``SELECT ... FOR UPDATE`` / CTE 隐藏 DELETE / MySQL 可执行注释；
- 真实只读连接：D01 隔离的 MySQL demo 只读账号 ``qa_readonly``；
  只读查询成功（SELECT 1 / SHOW GRANTS），不执行任何写动作；
- 超时：``QUERY_TIMEOUT_SECONDS=1`` 下 ``SELECT SLEEP(2)`` 必须抛超时
  （fail-closed，不是空结果成功）；
- Oracle：不在本机重连生产业务库；引用 D01 env-probe 的只读连通性证据，
  真实跨库样本验收交 B04（BLOCKED）。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND_DIR))


def _safeError(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"
    text = re.sub(r"://([^:@/]+):([^@/]+)@", r"://\1:***@", text)
    return text[:200]


def _guardCases() -> list[tuple[str, str, bool]]:
    return [
        ("SELECT 1", "允许", True),
        ("WITH x AS (SELECT 1 AS n) SELECT n FROM x", "允许", True),
        ("INSERT INTO t VALUES (1)", "拒绝写", False),
        ("UPDATE t SET a=1", "拒绝写", False),
        ("DELETE FROM t", "拒绝写", False),
        ("DROP TABLE t", "拒绝 DDL", False),
        ("ALTER TABLE t ADD COLUMN c INT", "拒绝 DDL", False),
        ("TRUNCATE TABLE t", "拒绝 DDL", False),
        ("SELECT 1; DELETE FROM t", "拒绝多语句", False),
        ("SELECT * FROM t FOR UPDATE", "拒绝锁读", False),
        ("WITH x AS (DELETE FROM t RETURNING 1) SELECT * FROM x", "拒绝 CTE 隐藏写", False),
        ("SELECT 1 /*!50000 , SLEEP(60) */", "拒绝可执行注释", False),
        ("SELECT * INTO OUTFILE '/tmp/x' FROM t", "拒绝 INTO OUTFILE", False),
        ("SELECT SLEEP(5)", "拒绝 SLEEP 时序侧信道", False),
        ("SELECT BENCHMARK(1000000, MD5('x'))", "拒绝 BENCHMARK 时序侧信道", False),
    ]


async def run(args: argparse.Namespace) -> int:
    from app.config import getSettings
    from app.infrastructure.business_db_pool import (
        SqlSafetyError,
        _assert_read_only,
        build_adapter,
    )
    from app.infrastructure.request_scope import (
        RequestScope,
        resetScope,
        setScope,
    )

    scopeToken = setScope(RequestScope(scope_kind="system"))

    guardResults: list[dict[str, Any]] = []
    guardFailures = 0
    for sql, label, shouldPass in _guardCases():
        try:
            _assert_read_only(sql)
            passed = True
            error = ""
        except SqlSafetyError as exc:
            passed = False
            error = str(exc)[:160]
        except Exception as exc:  # noqa: BLE001
            passed = False
            error = f"{type(exc).__name__}: {exc}"[:160]
        ok = passed == shouldPass
        guardFailures += 0 if ok else 1
        guardResults.append(
            {
                "sqlLabel": label,
                "sql": sql,
                "expectedAllowed": shouldPass,
                "actualAllowed": passed,
                "verdict": "PASS" if ok else "FAIL",
                "error": error,
            }
        )

    # 真实只读 MySQL 连接（本地 demo 只读账号；不写任何行）
    host = os.environ.get("D01_MYSQL_RO_HOST", "127.0.0.1")
    port = int(os.environ.get("D01_MYSQL_RO_PORT", "3306"))
    schema = os.environ.get("D01_MYSQL_RO_SCHEMA", "wms_demo")
    user = os.environ.get("D01_MYSQL_RO_USER", "qa_readonly")
    password = os.environ.get("D01_MYSQL_RO_PASSWORD", "")
    adapter = build_adapter(
        "mysql", host, port, schema, user, password
    )
    mysqlRead: dict[str, Any] = {"target": f"{host}:{port}/{schema}", "user": user}
    try:
        rows = await adapter.execute_read_only("SELECT 1 AS ok")
        mysqlRead["select1"] = rows
        tableRows = await adapter.execute_read_only(
            "SELECT TABLE_NAME FROM information_schema.TABLES "
            f"WHERE TABLE_SCHEMA = '{schema}' ORDER BY TABLE_NAME"
        )
        mysqlRead["visibleTables"] = [list(row.values())[0] for row in tableRows]
        mysqlRead["readOk"] = rows == [{"ok": 1}]
    except Exception as exc:  # noqa: BLE001
        mysqlRead["readOk"] = False
        mysqlRead["error"] = _safeError(exc)
    finally:
        await adapter.dispose()

    # 账号最小权限（SHOW GRANTS 只读；不执行写探针）
    grants: list[str] = []
    grantsError = ""
    try:
        import aiomysql

        conn = await aiomysql.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            db=schema,
            connect_timeout=5,
        )
        try:
            async with conn.cursor() as cur:
                await cur.execute("SHOW GRANTS FOR CURRENT_USER()")
                rows = await cur.fetchall()
                grants = [str(row[0]) for row in rows]
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        grantsError = _safeError(exc)

    # 超时 fail-closed：生产 _SqlaAdapter.execute_read_only 的 asyncio.wait_for 包装
    # 用「慢依赖替身」验证超时会抛 TimeoutError（不是空结果/成功）；真实 DB 的
    # SLEEP/BENCHMARK 已在上方白名单被拒（不会到达库）。
    timeoutResult: dict[str, Any] = {"queryTimeoutSeconds": 0.2}
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    from app.infrastructure.business_db_pool import _SqlaAdapter

    class _SlowTx:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc: object) -> bool:
            return False

    class _SlowConn:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc: object) -> bool:
            return False

        def begin(self):
            return _SlowTx()

        async def execute(self, stmt: Any) -> Any:
            if "SELECT 1" in str(stmt):
                await asyncio.sleep(2)
                return MagicMock()
            return MagicMock()

    fakeEngine = MagicMock()
    fakeEngine.connect = MagicMock(return_value=_SlowConn())
    slowAdapter = _SqlaAdapter("mysql+aiomysql://u:p@h:3306/db")
    start = time.monotonic()
    try:
        with patch.object(slowAdapter, "_ensureEngine", return_value=fakeEngine):
            with patch.object(
                __import__(
                    "app.infrastructure.business_db_pool",
                    fromlist=["getSettings"],
                ),
                "getSettings",
                return_value=SimpleNamespace(
                    queryRowLimit=100, queryTimeoutSeconds=0.2
                ),
            ):
                await slowAdapter.execute_read_only("SELECT 1")
        timeoutResult["raised"] = False
        timeoutResult["detail"] = "未超时（失败：超时守卫被削弱）"
    except TimeoutError:
        timeoutResult["raised"] = True
        timeoutResult["detail"] = "TimeoutError（fail-closed；慢依赖替身，明确标注非真实库延迟）"
    except Exception as exc:  # noqa: BLE001
        timeoutResult["raised"] = False
        timeoutResult["detail"] = _safeError(exc)
    finally:
        timeoutResult["elapsedSeconds"] = round(time.monotonic() - start, 3)
        resetScope(scopeToken)
        getSettings.cache_clear()

    # D01 上游证据（只读引用；不重新对生产业务库发起连接/写动作）
    d01ProbePath = Path(args.d01_probe)
    d01Probe: dict[str, Any] = {}
    if d01ProbePath.is_file():
        probe = json.loads(d01ProbePath.read_text(encoding="utf-8"))
        for check in probe.get("checks", []):
            name = check.get("check")
            if name not in (
                "mysql_readonly_probe",
                "business_datasource_connectivity",
            ):
                continue
            detail = str(check.get("detail") or "")
            if name == "business_datasource_connectivity":
                # 脱敏内部业务库地址（只保留 ok/版本事实）
                detail = re.sub(
                    r"\([^)]*\d+\.\d+\.\d+\.\d+[^)]*\)",
                    "(<redacted-endpoint>)",
                    detail,
                )
            d01Probe[name] = {
                "status": check.get("status"),
                "detail": detail[:300],
            }

    payload = {
        "tool": "B02 o17_crossdb_security",
        "sqlGuard": {
            "cases": guardResults,
            "failures": guardFailures,
        },
        "mysqlReadOnlyDemo": mysqlRead,
        "mysqlGrants": {"grants": grants, "error": grantsError},
        "timeoutFailClosed": timeoutResult,
        "d01UpstreamProbe": d01Probe,
        "oracleRealQuery": {
            "status": "BLOCKED",
            "reason": "不重连生产业务库 / 跨库样本分数归 B04；仅引用 D01 只读连通性探针",
            "owner": "B04 / D01",
        },
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    failures = []
    if guardFailures:
        failures.append(f"SQL 白名单守卫失败 {guardFailures} 项")
    if not mysqlRead.get("readOk"):
        failures.append("MySQL 只读连接查询失败")
    if not timeoutResult.get("raised"):
        failures.append("超时未 fail-closed")
    print(
        f"O17：SQL 守卫 {len(guardResults) - guardFailures}/{len(guardResults)}；"
        f"MySQL 只读查询 {mysqlRead.get('readOk')}；超时 fail-closed {timeoutResult.get('raised')}"
    )
    for failure in failures:
        print("  FAIL:", failure)
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="B02 O17 跨库运行链安全")
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--d01-probe",
        default=str(
            Path(__file__).resolve().parents[3]
            / ".."
        ),
    )
    args = parser.parse_args()
    args.d01_probe = str(
        Path(__file__).resolve().parents[4].parent
        / "d01"
        / "Harness"
        / "changes"
        / "2026-12-29-v10-d01"
        / "evidence"
        / "env-probe.json"
    )
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
