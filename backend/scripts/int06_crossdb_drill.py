"""INT-06 · 三库对照演练 CLI（拿到**获准实例**后使用）。

用法（**只读 + 只写隔离库**；严禁对生产库执行）：

```bash
cd backend
# PostgreSQL
INT06_DIALECT=postgresql \\
INT06_DSN=postgresql://qa_user:<pwd>@localhost:5434/qa_metadata_int06 \\
python scripts/int06_crossdb_drill.py --load --emit-csv /tmp/int06_pg.csv

# MySQL
INT06_DIALECT=mysql \\
INT06_DSN=mysql://qa_user:<pwd>@localhost:3306/int06 \\
python scripts/int06_crossdb_drill.py --load --emit-csv /tmp/int06_mysql.csv

# Oracle（owner INT06 / INT06_OTHER 需由 DBA 预先建好）
INT06_DIALECT=oracle \\
INT06_DSN=oracledb://<user>:<pwd>@<host>:1521/?service_name=<svc> \\
python scripts/int06_crossdb_drill.py --load --emit-csv /tmp/int06_oracle.csv
```

模式：

- ``--dry-run``（默认）：只打印该方言的 DDL / 插入 / 场景 SQL，**不连库**；
- 配置来源：``--dialect`` / ``--dsn`` 优先；未给时回落到环境变量
  ``INT06_DIALECT`` / ``INT06_DSN``（默认方言 ``postgresql``）。
  DSN 语法错误或与方言不匹配 ⇒ 明确报错并以退出码 2 结束（不静默回落）；
- ``--load``：装载快照（会 **DROP** 该 schema 下的同名表 ⇒ 只许在隔离实例跑）；
  装载后会核对四张表的行数（缺行/多行 ⇒ 立即失败，不进入对照）；
- ``--emit-csv <path>`：把逐场景结果写成记录表（与归档
  ``deliverables/dialect-execution-record.csv`` 同格式）；
- ``--compare <path>`：与 PG 参照摘要（``pg-reference-digests.json``）逐项比对。

⚠️ **无实例时的正确姿势**：只跑 ``--dry-run``，把结论登记为
「编译通过、运行待验」——**不得**用 PG 结果冒充三库对照。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from app.tests.int06 import ddl, loader, scenarios

#: 场景 → 验收编号（写记录表用）。
COVERS: dict[str, str] = {
    item.id: item.covers for item in scenarios.scenarios("postgresql")
}


def _printSql(title: str, statements: list[str]) -> None:
    print(f"── {title} ──")
    for statement in statements:
        print(f"  {statement}")


def _dryRun(dialect: str) -> None:
    """打印该方言的完整执行计划（**不连库**）。"""
    print(f"== INT-06 三库对照 · 方言 {dialect} ==")
    _printSql("DDL", ddl.ddlStatements(dialect, drop=True))
    _printSql("DML", ddl.insertStatements(dialect))
    for item in scenarios.scenarios(dialect):
        print(f"── 场景 {item.id}（{item.covers}）：{item.title}")
        print(f"  {item.sql}")


#: 各方言 DSN 允许的 scheme（大小写不敏感）。
_DSN_SCHEMES: dict[str, tuple[str, ...]] = {
    "postgresql": ("postgresql", "postgres", "postgresql+asyncpg"),
    "mysql": ("mysql", "mysql+aiomysql"),
    "oracle": ("oracledb", "oracle"),
}


def _dsnError(dialect: str, dsn: str, reason: str) -> ValueError:
    """DSN 配置错误（**不回显密码**）。"""
    parsed = urlparse(dsn)
    safe = f"{parsed.scheme or '?'}://{parsed.hostname or '?'}"
    return ValueError(f"{dialect} DSN 非法（{reason}）：{safe}")


def _parseDsn(dialect: str, dsn: str) -> dict[str, Any]:
    """把 DSN URL 解析成该驱动接受的连接参数。

    - postgresql：``postgresql://user:pwd@host:5432/db`` → asyncpg 直接吃 URL；
    - mysql：``mysql://user:pwd@host:3306/db`` → aiomysql 关键字参数；
    - oracle：``oracledb://user:pwd@host:1521/?service_name=SVC`` →
      oracledb 的 ``user/password/dsn``（owner 由 DBA 预建）。
    """
    if not dsn:
        raise _dsnError(dialect, dsn, "为空")
    parsed = urlparse(dsn)
    schemes = _DSN_SCHEMES.get(dialect)
    if schemes is None:
        raise ValueError(f"未知方言：{dialect}")
    if (parsed.scheme or "").lower() not in schemes:
        raise _dsnError(
            dialect, dsn, f"scheme 应为 {'/'.join(schemes)}"
        )
    if dialect == "postgresql":
        if not parsed.hostname:
            raise _dsnError(dialect, dsn, "缺少主机")
        return {"dsn": dsn}
    if dialect == "mysql":
        if not parsed.hostname:
            raise _dsnError(dialect, dsn, "缺少主机")
        if not parsed.username:
            raise _dsnError(dialect, dsn, "缺少用户名")
        return {
            "host": parsed.hostname,
            "port": parsed.port or 3306,
            "user": unquote(parsed.username),
            "password": unquote(parsed.password or ""),
            "db": (parsed.path or "").lstrip("/") or None,
        }
    # oracle
    if not parsed.hostname:
        raise _dsnError(dialect, dsn, "缺少主机")
    if not parsed.username:
        raise _dsnError(dialect, dsn, "缺少用户名")
    service = (parse_qs(parsed.query).get("service_name") or [""])[0]
    if not service:
        service = (parsed.path or "").lstrip("/")
    if not service:
        raise _dsnError(dialect, dsn, "缺少 service_name")
    return {
        "user": unquote(parsed.username),
        "password": unquote(parsed.password or ""),
        "dsn": f"{parsed.hostname}:{parsed.port or 1521}/{service}",
    }


async def _connect(dialect: str, dsn: str) -> Any:
    """按方言建立连接（驱动缺失 ⇒ 明确报错，不静默跳过）。"""
    parts = _parseDsn(dialect, dsn)
    if dialect == "postgresql":
        import asyncpg

        return await asyncpg.connect(parts["dsn"])
    if dialect == "mysql":
        import aiomysql

        # autocommit：DDL/DML 装载后立即可见（否则 INSERT 在默认事务里不可见）。
        return await aiomysql.connect(**parts, autocommit=True)
    if dialect == "oracle":
        import oracledb

        return await asyncio.to_thread(oracledb.connect, **parts)
    raise ValueError(f"未知方言：{dialect}")


async def _run(dialect: str, dsn: str, *, load: bool) -> list[dict[str, Any]]:
    """装载 + 跑全部场景 ⇒ 记录行。"""
    connection = await _connect(dialect, dsn)
    executor = loader.executorFor(dialect, connection)
    try:
        if load:
            await loader.loadSnapshot(executor, dialect, drop=True)
        records: list[dict[str, Any]] = []
        for item in scenarios.scenarios(dialect):
            rows = await loader.queryRows(executor, item.sql)
            records.append(
                {
                    "dialect": dialect,
                    "scenario": item.id,
                    "covers": item.covers,
                    "title": item.title,
                    "rowCount": len(rows),
                    "digest": scenarios.scenarioDigest(item, rows),
                    "status": "observed",
                }
            )
        return records
    finally:
        closer = getattr(connection, "close", None)
        if closer is not None:
            result = closer()
            if asyncio.iscoroutine(result):
                await result


def _compare(records: list[dict[str, Any]], referencePath: Path) -> int:
    """与 PG 参照摘要逐项比对 ⇒ 返回不一致条数。"""
    reference = json.loads(referencePath.read_text(encoding="utf-8"))["digests"]
    mismatched = 0
    for record in records:
        expected = reference.get(record["scenario"])
        if expected is None:
            record["status"] = "unknown_scenario"
            mismatched += 1
            continue
        record["expectedDigest"] = expected
        record["status"] = "match" if expected == record["digest"] else "mismatch"
        if record["status"] == "mismatch":
            mismatched += 1
    return mismatched


def _resolveConfig(args: argparse.Namespace) -> tuple[str, str]:
    """解析方言与 DSN：命令行参数优先，其次环境变量（默认 postgresql）。"""
    dialect = (
        args.dialect
        or os.environ.get("INT06_DIALECT", "").strip()
        or "postgresql"
    )
    if dialect not in ddl.DIALECTS:
        raise ValueError(
            f"未知方言：{dialect}（允许：{', '.join(ddl.DIALECTS)}）"
        )
    dsn = args.dsn if args.dsn is not None else os.environ.get("INT06_DSN", "").strip()
    return dialect, dsn


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="INT-06 三库对照演练",
        epilog=(
            "环境变量（命令行未给时生效）：INT06_DIALECT（默认 postgresql）、"
            "INT06_DSN。DSN 示例：postgresql://user:pwd@host:5432/db、"
            "mysql://user:pwd@host:3306/db、"
            "oracledb://user:pwd@host:1521/?service_name=SVC"
        ),
    )
    parser.add_argument("--dialect", default=None, choices=ddl.DIALECTS,
                        help="目标方言（默认取 INT06_DIALECT 或 postgresql）")
    parser.add_argument("--dsn", default=None,
                        help="目标实例 DSN（默认取 INT06_DSN；只读隔离实例）")
    parser.add_argument("--dry-run", action="store_true",
                        help="只打印该方言的执行计划，不连库")
    parser.add_argument("--load", action="store_true", help="装载快照（会 DROP 同名表）")
    parser.add_argument("--emit-csv", default="", help="记录表输出路径")
    parser.add_argument("--compare", default="", help="PG 参照摘要 JSON 路径")
    args = parser.parse_args(argv)

    try:
        dialect, dsn = _resolveConfig(args)
    except ValueError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2

    wantsRun = args.load or bool(args.emit_csv) or bool(args.compare)
    if args.dry_run or not wantsRun:
        _dryRun(dialect)
        return 0
    if not dsn:
        print(
            "缺少 DSN：请用 --dsn 或环境变量 INT06_DSN 提供目标隔离实例",
            file=sys.stderr,
        )
        return 2

    try:
        records = asyncio.run(_run(dialect, dsn, load=args.load))
    except ValueError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI 顶层：明确报错并返回非零
        print(f"执行失败：{exc}", file=sys.stderr)
        return 1

    mismatched = 0
    if args.compare:
        referencePath = Path(args.compare)
        if not referencePath.is_file():
            print(f"参照摘要文件不存在：{referencePath}", file=sys.stderr)
            return 2
        mismatched = _compare(records, referencePath)
    if args.emit_csv:
        path = Path(args.emit_csv)
        path.parent.mkdir(parents=True, exist_ok=True)
        fields = [
            "dialect",
            "scenario",
            "covers",
            "title",
            "rowCount",
            "digest",
            "expectedDigest",
            "status",
        ]
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            for record in records:
                writer.writerow({key: record.get(key, "") for key in fields})
        print(f"记录表已写出：{path}")
    print(f"场景数：{len(records)}；与参照不一致：{mismatched}")
    return 1 if mismatched else 0


if __name__ == "__main__":
    raise SystemExit(main())
