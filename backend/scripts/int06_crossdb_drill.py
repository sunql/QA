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
- ``--load``：装载快照（会 **DROP** 该 schema 下的同名表 ⇒ 只许在隔离实例跑）；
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
import sys
from pathlib import Path
from typing import Any

from app.tests.int06 import loader, scenarios, snapshot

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
    _printSql("DDL", snapshot.ddlStatements(dialect, drop=True))
    _printSql("DML", snapshot.insertStatements(dialect))
    for item in scenarios.scenarios(dialect):
        print(f"── 场景 {item.id}（{item.covers}）：{item.title}")
        print(f"  {item.sql}")


async def _connect(dialect: str, dsn: str) -> Any:
    """按方言建立连接（驱动缺失 ⇒ 明确报错，不静默跳过）。"""
    if dialect == "postgresql":
        import asyncpg

        return await asyncpg.connect(dsn)
    if dialect == "mysql":
        import aiomysql

        return await aiomysql.connect(dsn)
    if dialect == "oracle":
        import oracledb

        return oracledb.connect(dsn)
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="INT-06 三库对照演练")
    parser.add_argument("--dialect", default="postgresql", choices=snapshot.DIALECTS)
    parser.add_argument("--dsn", default="", help="目标实例 DSN（只读隔离实例）")
    parser.add_argument("--load", action="store_true", help="装载快照（会 DROP 同名表）")
    parser.add_argument("--emit-csv", default="", help="记录表输出路径")
    parser.add_argument("--compare", default="", help="PG 参照摘要 JSON 路径")
    args = parser.parse_args(argv)

    if not args.load and not args.emit_csv:
        _dryRun(args.dialect)
        return 0
    if not args.dsn:
        print("--emit-csv 需要同时提供 --dsn", file=sys.stderr)
        return 2

    records = asyncio.run(_run(args.dialect, args.dsn, load=args.load))
    mismatched = 0
    if args.compare:
        mismatched = _compare(records, Path(args.compare))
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
