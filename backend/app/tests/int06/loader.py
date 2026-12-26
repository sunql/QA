"""INT-06 · 快照装载与回查（三套驱动适配）。

⚠️ **驱动适配层只做「执行」**，不含任何业务口径：SQL 一律来自
:mod:`app.tests.int06.scenarios`（生产 builder 生成）或
:mod:`app.tests.int06.snapshot`（DDL/DML）。

三套驱动（本地 venv 已具备，**但当前无获准实例** ⇒ 实际执行仍阻塞）：

============  ==========================================  ==================
方言          驱动                                        备注
============  ==========================================  ==================
postgresql    ``asyncpg``                                直连；参数用 ``$1``
mysql         ``aiomysql``                               直连
oracle        ``oracledb``（**同步**）                    用 ``asyncio.to_thread`` 包装
============  ==========================================  ==================
"""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from app.tests.int06 import ddl, snapshot


class SqlExecutor(Protocol):
    """执行器协议（DDL/DML 与查询共用）。"""

    async def run(self, sql: str) -> list[dict[str, Any]]:
        """执行一条 SQL；查询语句返回行字典列表（DML 返回空列表）。"""
        ...


class PgExecutor:
    """asyncpg 执行器。"""

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    async def run(self, sql: str) -> list[dict[str, Any]]:
        stripped = sql.lstrip().upper()
        if stripped.startswith("SELECT") or stripped.startswith("WITH"):
            records = await self._connection.fetch(sql)
            return [dict(record) for record in records]
        await self._connection.execute(sql)
        return []


class MySqlExecutor:
    """aiomysql 执行器（DictCursor ⇒ 列名原样返回）。"""

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    async def run(self, sql: str) -> list[dict[str, Any]]:
        import aiomysql

        async with self._connection.cursor(aiomysql.DictCursor) as cursor:
            await cursor.execute(sql)
            hasResult = cursor.description is not None
            rows = await cursor.fetchall() if hasResult else []
        if not hasResult:
            # DDL/DML：未开 autocommit 的连接须显式提交（否则装载行不可见）。
            await self._connection.commit()
            return []
        return [dict(row) for row in rows or []]


class OracleExecutor:
    """oracledb 执行器（**同步驱动** ⇒ 放进线程池，不阻塞事件循环）。"""

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    async def run(self, sql: str) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._runSync, sql)

    def _runSync(self, sql: str) -> list[dict[str, Any]]:
        with self._connection.cursor() as cursor:
            cursor.execute(sql)
            if cursor.description is None:
                self._connection.commit()
                return []
            columns = [column[0] for column in cursor.description]
            rows = cursor.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]


def executorFor(dialect: str, connection: Any) -> SqlExecutor:
    """按方言取执行器。"""
    if dialect == "postgresql":
        return PgExecutor(connection)
    if dialect == "mysql":
        return MySqlExecutor(connection)
    if dialect == "oracle":
        return OracleExecutor(connection)
    raise ValueError(f"未知方言：{dialect}")


async def loadSnapshot(
    executor: SqlExecutor,
    dialect: str,
    *,
    schema: str | None = None,
    other: str | None = None,
    drop: bool = True,
    verify: bool = True,
) -> None:
    """装载快照（清理 → 建表 → 灌数 → 行数核对）。

    ⚠️ 行数核对失败 ⇒ 抛 ``RuntimeError``（**先阻止对照**，不拿缺行快照继续比摘要）。
    """
    for statement in ddl.ddlStatements(
        dialect, schema=schema, other=other, drop=drop
    ):
        await executor.run(statement)
    for statement in ddl.insertStatements(
        dialect, schema=schema, other=other
    ):
        await executor.run(statement)
    if verify:
        await verifyLoadedSnapshot(
            executor, dialect, schema=schema, other=other
        )


async def snapshotRowCounts(
    executor: SqlExecutor,
    dialect: str,
    *,
    schema: str | None = None,
    other: str | None = None,
) -> dict[str, int]:
    """回查四张对照表的实际行数（装载后的独立核对）。"""
    names = ddl.DIALECT_NAMES[dialect]
    main = schema or names["schema"]
    shadow = other or names["other"]
    targets = (
        ("order", main, snapshot.ORDER_TABLE),
        ("receipt", main, snapshot.RECEIPT_TABLE),
        ("shadowOrder", shadow, snapshot.OTHER_ORDER_TABLE),
        ("shadowReceipt", shadow, snapshot.OTHER_RECEIPT_TABLE),
    )
    counts: dict[str, int] = {}
    for key, target, table in targets:
        rows = await queryRows(
            executor, f"SELECT COUNT(*) AS ROW_COUNT FROM {target}.{table}"
        )
        if len(rows) != 1:
            raise RuntimeError(
                f"行数回查异常：{target}.{table} 返回 {len(rows)} 行"
            )
        value = snapshot._pick(rows[0], "ROW_COUNT")
        if value is None:
            raise RuntimeError(f"行数回查异常：{target}.{table} 缺 ROW_COUNT 列")
        counts[key] = int(value)
    return counts


async def verifyLoadedSnapshot(
    executor: SqlExecutor,
    dialect: str,
    *,
    schema: str | None = None,
    other: str | None = None,
) -> None:
    """核对装载行数与方言中立快照逐表一致（缺行/多行 ⇒ 立即失败）。"""
    expected = {
        "order": len(snapshot.ORDER_ROWS),
        "receipt": len(snapshot.RECEIPT_ROWS),
        "shadowOrder": len(snapshot.OTHER_ORDER_ROWS),
        "shadowReceipt": len(snapshot.OTHER_RECEIPT_ROWS),
    }
    actual = await snapshotRowCounts(
        executor, dialect, schema=schema, other=other
    )
    mismatches = [
        f"{key}: expected {expected[key]}, got {actual[key]}"
        for key in expected
        if actual[key] != expected[key]
    ]
    if mismatches:
        raise RuntimeError(
            "快照装载行数不一致（已阻止对照）：" + "; ".join(mismatches)
        )


async def queryRows(
    executor: SqlExecutor, sql: str
) -> list[dict[str, Any]]:
    """执行一条查询并返回行字典列表。"""
    return await executor.run(sql)


__all__ = [
    "MySqlExecutor",
    "OracleExecutor",
    "PgExecutor",
    "SqlExecutor",
    "executorFor",
    "loadSnapshot",
    "queryRows",
    "snapshotRowCounts",
    "verifyLoadedSnapshot",
]
