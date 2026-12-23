"""INT-06 · 三库的 DDL / DML 生成（列类型映射的**唯一**实现）。

快照**数据**在 :mod:`app.tests.int06.snapshot`（方言中立）；本模块只负责把
同一份数据**渲染成三库各自的建表 / 插入语句** ⇒ 差异只可能来自方言。

⚠️ Oracle 假定 owner（``INT06`` / ``INT06_OTHER``）已由 DBA 建好；PG / MySQL
由本模块 ``CREATE SCHEMA`` / ``CREATE DATABASE``。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.tests.int06.snapshot import (
    ORDER_COLUMNS,
    ORDER_ROWS,
    ORDER_TABLE,
    OTHER_ORDER_ROWS,
    OTHER_ORDER_TABLE,
    OTHER_RECEIPT_ROWS,
    OTHER_RECEIPT_TABLE,
    RECEIPT_COLUMNS,
    RECEIPT_ROWS,
    RECEIPT_TABLE,
    Column,
)

#: 各方言的 owner / schema / database 命名（Oracle 大写、PG·MySQL 小写）。
DIALECT_NAMES: dict[str, dict[str, str]] = {
    "postgresql": {"schema": "int06", "other": "int06_other"},
    "mysql": {"schema": "int06", "other": "int06_other"},
    "oracle": {"schema": "INT06", "other": "INT06_OTHER"},
}

#: 三个受支持方言（顺序即对照顺序）。
DIALECTS: tuple[str, ...] = ("oracle", "mysql", "postgresql")

# ── 列类型映射（T02 交付物） ──────────────────────────────────────────────────
#: 规范类型 → 三库物理类型。**同一列在三库的物理类型不同是允许的**
#: （Oracle 无 ``numeric``、MySQL 无时区类型），但**语义**必须一致。
DIALECT_TYPES: dict[str, dict[str, str]] = {
    "postgresql": {
        "text": "text",
        "integer": "integer",
        "decimal(14,2)": "numeric(14,2)",
        "date": "date",
        "timestamp_tz": "timestamptz",
    },
    "mysql": {
        "text": "varchar(64)",
        "integer": "int",
        "decimal(14,2)": "decimal(14,2)",
        "date": "date",
        # ⚠️ MySQL **无时区类型** ⇒ 统一存 **UTC 朴素时间**（装载时换算），
        # 归一化时按 UTC 解读 ⇒ 与 PG / Oracle 的同一时刻一致。
        "timestamp_tz": "datetime(6)",
    },
    "oracle": {
        "text": "varchar2(64)",
        "integer": "number(10)",
        "decimal(14,2)": "number(14,2)",
        "date": "date",
        "timestamp_tz": "timestamp(6) with time zone",
    },
}


def _sqlText(value: str) -> str:
    """文本字面量（单引号翻倍）。"""
    return "'" + str(value).replace("'", "''") + "'"


def _literal(value: Any, typeName: str, dialect: str) -> str:
    """按（规范类型, 方言）渲染字面量。"""
    if value is None:
        return "NULL"
    if typeName == "text":
        return _sqlText(value)
    if typeName == "integer":
        return str(int(value))
    if typeName == "decimal(14,2)":
        return str(Decimal(str(value)))
    if typeName == "date":
        # ⚠️ 三库都支持标准 SQL 的 ``DATE 'str'`` 形式（MySQL 8.0 亦支持）。
        return f"DATE {_sqlText(value)}"
    if typeName == "timestamp_tz":
        moment = datetime.fromisoformat(value)
        if dialect == "postgresql":
            return f"TIMESTAMPTZ {_sqlText(moment.isoformat())}"
        if dialect == "oracle":
            # Oracle 的 TZR 格式：`+HH:MM`（带冒号；Oracle 默认时间戳格式
            # ``YYYY-MM-DD HH24:MI:SS[.FF] TZR``）。
            offset = moment.strftime("%z") or "+00:00"
            offset = offset[:3] + ":" + offset[3:]
            return "TIMESTAMP " + _sqlText(
                moment.strftime("%Y-%m-%d %H:%M:%S") + " " + offset
            )
        # MySQL：无时区类型 ⇒ 存 **UTC 朴素** 时间（会话时区无关）
        utc = moment.astimezone(UTC)
        return _sqlText(utc.strftime("%Y-%m-%d %H:%M:%S"))
    raise ValueError(f"未知规范类型：{typeName}")


def _columnClause(column: Column, dialect: str) -> str:
    return f"{column.name} {DIALECT_TYPES[dialect][column.type]}"


def _qualified(schema: str, table: str) -> str:
    return f"{schema}.{table}"


def ddlStatements(
    dialect: str,
    *,
    schema: str | None = None,
    other: str | None = None,
    drop: bool = True,
) -> list[str]:
    """该方言的建表 / 清理语句（**不含**数据）。

    ⚠️ Oracle 假定 owner 已由 DBA 建好（无建用户权限）⇒ 只给 DDL；
    PG / MySQL 会建 schema / database。
    """
    names = DIALECT_NAMES[dialect]
    main = schema or names["schema"]
    shadow = other or names["other"]
    stmts: list[str] = []
    if drop:
        if dialect == "postgresql":
            stmts.append(f"DROP SCHEMA IF EXISTS {main} CASCADE")
            stmts.append(f"DROP SCHEMA IF EXISTS {shadow} CASCADE")
        elif dialect == "mysql":
            stmts.append(f"DROP DATABASE IF EXISTS {main}")
            stmts.append(f"DROP DATABASE IF EXISTS {shadow}")
        else:
            stmts.append(
                f"DROP TABLE {_qualified(main, ORDER_TABLE)} PURGE"
            )
            stmts.append(
                f"DROP TABLE {_qualified(main, RECEIPT_TABLE)} PURGE"
            )
            stmts.append(
                f"DROP TABLE {_qualified(shadow, OTHER_ORDER_TABLE)} PURGE"
            )
            stmts.append(
                f"DROP TABLE {_qualified(shadow, OTHER_RECEIPT_TABLE)} PURGE"
            )
    if dialect == "postgresql":
        stmts.append(f"CREATE SCHEMA {main}")
        stmts.append(f"CREATE SCHEMA {shadow}")
    elif dialect == "mysql":
        stmts.append(f"CREATE DATABASE {main}")
        stmts.append(f"CREATE DATABASE {shadow}")
    for target, table, columns in (
        (main, ORDER_TABLE, ORDER_COLUMNS),
        (main, RECEIPT_TABLE, RECEIPT_COLUMNS),
        (shadow, OTHER_ORDER_TABLE, ORDER_COLUMNS),
        (shadow, OTHER_RECEIPT_TABLE, RECEIPT_COLUMNS),
    ):
        clause = ", ".join(_columnClause(c, dialect) for c in columns)
        stmts.append(f"CREATE TABLE {_qualified(target, table)} ({clause})")
    return stmts


def insertStatements(
    dialect: str,
    *,
    schema: str | None = None,
    other: str | None = None,
) -> list[str]:
    """该方言的插入语句（数据来自**同一份**快照）。"""
    names = DIALECT_NAMES[dialect]
    main = schema or names["schema"]
    shadow = other or names["other"]

    def _insert(target: str, table: str, columns: tuple[Column, ...],
                rows: Sequence[tuple[Any, ...]]) -> list[str]:
        colList = ", ".join(c.name for c in columns)
        out: list[str] = []
        for row in rows:
            values = ", ".join(
                _literal(value, column.type, dialect)
                for value, column in zip(row, columns, strict=True)
            )
            out.append(
                f"INSERT INTO {_qualified(target, table)} ({colList}) VALUES ({values})"
            )
        return out

    stmts = _insert(main, ORDER_TABLE, ORDER_COLUMNS, ORDER_ROWS)
    stmts += _insert(main, RECEIPT_TABLE, RECEIPT_COLUMNS, RECEIPT_ROWS)
    stmts += _insert(shadow, OTHER_ORDER_TABLE, ORDER_COLUMNS, OTHER_ORDER_ROWS)
    stmts += _insert(shadow, OTHER_RECEIPT_TABLE, RECEIPT_COLUMNS, OTHER_RECEIPT_ROWS)
    return stmts


def extraReceiptStatement(
    dialect: str,
    *,
    schema: str | None = None,
    poNo: str,
    line: int,
    qty: float,
    org: str,
) -> str:
    """追加一条收货（用于「同日再收」场景）。"""
    names = DIALECT_NAMES[dialect]
    main = schema or names["schema"]
    columns = RECEIPT_COLUMNS
    colList = ", ".join(c.name for c in columns)
    values = ", ".join(
        _literal(value, column.type, dialect)
        for value, column in zip(
            (poNo, line, qty, org, "2026-12-14T10:00:00+08:00"),
            columns,
            strict=True,
        )
    )
    return f"INSERT INTO {_qualified(main, RECEIPT_TABLE)} ({colList}) VALUES ({values})"

__all__ = [
    "DIALECT_NAMES",
    "DIALECT_TYPES",
    "DIALECTS",
    "ddlStatements",
    "extraReceiptStatement",
    "insertStatements",
]
