"""INT-06 · 同一脱敏快照（等价夹具）与三库列类型映射。

**为什么是「等价夹具」而不是「三份夹具」**
------------------------------------
任务书要求「导入同一脱敏快照并校验行数、类型和摘要」。若为三库各写一份夹具，
差异会同时来自「数据不同」与「方言不同」⇒ 无法归因。本模块因此把快照拆成
**方言中立的数据**（``ORDER_ROWS`` / ``RECEIPT_ROWS``）+ **方言相关的映射**
（``DIALECT_TYPES`` / ``ddlStatements`` / ``insertStatements``）：

- 数据只有一份 ⇒ 三库装的是同一批行、同一批值；
- 差异只可能来自方言（类型映射 / 字面量语法 / 分页语法 / 时区语义）。

**与 D1～D7 真值对齐**
--------------------
D1～D7 直接沿用 ONT-04 集成夹具（``_v14_ont04_support``）的同一批业务值，
保证「同一快照」在 PG 侧与既有真值世界**逐值一致**（INT-01 的
2 行 60 件 / 1 行 30 件 / 3 行 140 件锚点必须原样成立）。

**边集（ORG_CODE='Z'）**
----------------------
边集行放在独立组织 ``Z`` ⇒ **不进 A / A+B 的真值口径**（真值锚点不被污染），
只由管理员在显式组织范围内观察，用来覆盖：精度、空值、日期边界（左闭右开）、
时区、分页并列值、同号不同组织、同名异 owner 隔离。

⚠️ **不实现生产达成率口径**：任务书 §4 的「生产」段（110/150 = 73.33%）
明确写「该口径为演练假设，正式采用前由生产负责人核定」⇒ 本包**不实现**该口径，
登记为待核定（见归档 blockers），避免用未核定口径固化成测试断言。
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

# ── 固定业务时点 ──────────────────────────────────────────────────────────────
#: 快照的固定「工厂当地日期」（与 ONT-04 夹具同值）。
FIXED_TODAY = date(2026, 12, 14)
#: 快照的业务时区（订单 / 收货时刻按此时区登记；三库一律存同一「时刻」）。
BUSINESS_TZ = timezone(timedelta(hours=8))
#: 三库统一使用的月份回看窗（``monthsBack=12`` ⇒ ``[2025-12-14, 2026-12-14)``）。
MONTHS_BACK = 12
#: 显式边界窗（左闭右开）——用于日期边界场景。
WINDOW_FROM = date(2026, 11, 14)
WINDOW_TO = date(2026, 12, 14)

# ── 表与 schema（方言相关命名） ───────────────────────────────────────────────
ORDER_TABLE = "dwd_purchase_order_dtl"
RECEIPT_TABLE = "dwd_goods_receipt_dtl"
#: 同名异 owner 的影子表（验证「同名表不得串数据」）。
OTHER_ORDER_TABLE = ORDER_TABLE
OTHER_RECEIPT_TABLE = RECEIPT_TABLE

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


@dataclass(frozen=True)
class Column:
    """一列的规范定义（名称 + 规范类型）。"""

    name: str
    type: str


#: 订单行列（顺序即 INSERT 列序）。
ORDER_COLUMNS: tuple[Column, ...] = (
    Column("PO_NO", "text"),
    Column("PO_LINE_NO", "integer"),
    Column("PO_QTY", "decimal(14,2)"),
    Column("ORDER_DATE", "date"),
    Column("SUPPLIER_CODE", "text"),
    Column("EXP_RCV_DATE", "date"),
    Column("ITEM_CODE", "text"),
    Column("ORG_CODE", "text"),
    Column("LINE_STATUS", "text"),
    Column("ORDER_AMT", "decimal(14,2)"),
    Column("UNIT", "text"),
    Column("ORDER_TS", "timestamp_tz"),
    Column("PROMISE_TS", "timestamp_tz"),
)

#: 收货行列（**不含单位列** ⇒ 与 ONT-04 夹具同构：收货量按标准单位计）。
RECEIPT_COLUMNS: tuple[Column, ...] = (
    Column("PO_NO", "text"),
    Column("PO_LINE_NO", "integer"),
    Column("RCV_QTY_STU", "decimal(14,2)"),
    Column("ORG_CODE", "text"),
    Column("RCV_TS", "timestamp_tz"),
)

# ── 快照数据（方言中立） ──────────────────────────────────────────────────────
#: D1–D7 + 异常行（与 ONT-04 夹具逐值一致）。
_TRUTH_ORDER_ROWS: tuple[tuple[Any, ...], ...] = (
    # D1 A PO01-10 甲 12-13 订 100（收 40+30）
    ("PO01", 10, 100, "2026-11-20", "JIA", "2026-12-13", "M1", "A", "OPEN", 1000,
     "件", "2026-11-20T09:00:00+08:00", "2026-12-13T18:00:00+08:00"),
    # D2 A PO01-20 甲 12-14 订 50（收 10）—— 今天到期，不逾期
    ("PO01", 20, 50, "2026-11-20", "JIA", "2026-12-14", "M1", "A", "OPEN", 500,
     "件", "2026-11-20T09:05:00+08:00", "2026-12-14T00:00:00+08:00"),
    # D3 A PO02-10 乙 12-12 订 60（收 60）—— 已结清
    ("PO02", 10, 60, "2026-11-21", "YI", "2026-12-12", "M2", "A", "OPEN", 600,
     "件", "2026-11-21T10:00:00+08:00", "2026-12-12T08:00:00+08:00"),
    # D4 A PO03-10 乙 **无承诺日** 订 20（收 0）—— 缺日期异常
    ("PO03", 10, 20, "2026-11-22", "YI", None, "M2", "A", "OPEN", 200,
     "件", "2026-11-22T11:00:00+08:00", None),
    # D5 B PO01-10 甲 12-12 订 100（收 20）—— 与 D1 同号跨组织
    ("PO01", 10, 100, "2026-11-20", "JIA", "2026-12-12", "M1", "B", "OPEN", 1000,
     "件", "2026-11-20T09:00:00+08:00", "2026-12-12T18:00:00+08:00"),
    # D6 A PO04-10 乙 12-11 订 80（收 60、冲销 -10 ⇒ 净 50）
    ("PO04", 10, 80, "2026-11-23", "YI", "2026-12-11", "M2", "A", "OPEN", 800,
     "件", "2026-11-23T14:00:00+08:00", "2026-12-11T08:00:00+08:00"),
    # D7 A PO05-10 乙 12-10 订 20 —— 已关闭 ⇒ 排除
    ("PO05", 10, 20, "2026-11-23", "YI", "2026-12-10", "M2", "A", "CLOSED", 200,
     "件", "2026-11-23T14:05:00+08:00", "2026-12-10T08:00:00+08:00"),
    # 异常大额行：OPEN_QTY ≥ 1e6 ⇒ 单列 EXCLUDED_ROWS（不混进合计）
    ("PO06", 10, 2000000, "2026-11-24", "YI", "2026-12-10", "M2", "A", "OPEN", 999,
     "件", "2026-11-24T15:00:00+08:00", "2026-12-10T08:00:00+08:00"),
)

#: 边集（ORG_CODE='Z'）——不进 A / A+B 真值口径。
_EDGE_ORDER_ROWS: tuple[tuple[Any, ...], ...] = (
    # E1 精度：订 100 收 40.35 ⇒ 未交 **59.65**（两位小数精确值）
    ("PO08", 10, 100, "2026-11-20", "YI", "2026-12-20", "M3", "Z", "OPEN", 800,
     "件", "2026-11-20T16:00:00+08:00", "2026-12-20T09:00:00+08:00"),
    # E2 精度：订 10.554 收 0.054 ⇒ 落库 10.55 / 0.05 ⇒ 未交 **10.50**
    ("PO09", 10, 10.554, "2026-11-20", "YI", "2026-12-20", "M3", "Z", "OPEN", 80,
     "件", "2026-11-20T16:05:00+08:00", "2026-12-20T09:05:00+08:00"),
    # E3 左边界（显式窗 dateFrom 当天）⇒ 纳入
    ("PO10", 10, 31, "2026-11-14", "YI", "2026-12-20", "M3", "Z", "OPEN", 310,
     "件", "2026-11-14T08:00:00+08:00", "2026-12-20T09:00:00+08:00"),
    # E4 右边界（显式窗 dateTo 当天）⇒ **排除**（左闭右开）
    ("PO11", 10, 41, "2026-12-14", "YI", "2026-12-20", "M3", "Z", "OPEN", 410,
     "件", "2026-12-14T08:00:00+08:00", "2026-12-20T09:00:00+08:00"),
    # E5–E7 并列值（未交均为 20）⇒ 分页边界横跨同值行
    ("PO12", 10, 20, "2026-11-20", "YI", "2026-12-20", "M3", "Z", "OPEN", 200,
     "件", "2026-11-20T16:10:00+08:00", "2026-12-20T09:10:00+08:00"),
    ("PO13", 10, 20, "2026-11-20", "YI", "2026-12-20", "M3", "Z", "OPEN", 200,
     "件", "2026-11-20T16:15:00+08:00", "2026-12-20T09:15:00+08:00"),
    ("PO14", 10, 20, "2026-11-20", "YI", "2026-12-20", "M3", "Z", "OPEN", 200,
     "件", "2026-11-20T16:20:00+08:00", "2026-12-20T09:20:00+08:00"),
    # E8 早于 12 个月窗左边界 ⇒ 排除
    ("PO15", 10, 50, "2025-12-13", "YI", "2026-12-20", "M3", "Z", "OPEN", 500,
     "件", "2025-12-13T08:00:00+08:00", "2026-12-20T09:00:00+08:00"),
    # E9 **正好**落在 12 个月窗左边界 ⇒ 纳入
    ("PO16", 10, 7, "2025-12-14", "YI", "2026-12-20", "M3", "Z", "OPEN", 70,
     "件", "2025-12-14T08:00:00+08:00", "2026-12-20T09:00:00+08:00"),
    # E_TZ 时区陷阱：本地 12-14 07:00(+08) = UTC 12-13 23:00（**UTC 日期差一天**）
    ("PO17", 10, 13, "2026-12-13", "YI", "2026-12-14", "M3", "Z", "OPEN", 130,
     "件", "2026-12-13T23:30:00+08:00", "2026-12-14T07:00:00+08:00"),
)

ORDER_ROWS: tuple[tuple[Any, ...], ...] = _TRUTH_ORDER_ROWS + _EDGE_ORDER_ROWS

#: 收货行（含冲销负数量行）。
RECEIPT_ROWS: tuple[tuple[Any, ...], ...] = (
    ("PO01", 10, 40, "A", "2026-11-25T09:00:00+08:00"),
    ("PO01", 10, 30, "A", "2026-11-26T09:00:00+08:00"),
    ("PO01", 20, 10, "A", "2026-11-27T09:00:00+08:00"),
    ("PO02", 10, 60, "A", "2026-11-28T09:00:00+08:00"),
    ("PO01", 10, 20, "B", "2026-11-25T10:00:00+08:00"),
    ("PO04", 10, 60, "A", "2026-11-29T09:00:00+08:00"),
    ("PO04", 10, -10, "A", "2026-11-30T09:00:00+08:00"),  # 冲销
    ("PO08", 10, 40.35, "Z", "2026-11-25T11:00:00+08:00"),
    ("PO09", 10, 0.054, "Z", "2026-11-25T11:05:00+08:00"),
)

#: 同名异 owner 的影子行（PO_NO / PO_LINE_NO 与 D1 相同 ⇒ 若串库会改写真值）。
OTHER_ORDER_ROWS: tuple[tuple[Any, ...], ...] = (
    ("PO01", 10, 9999, "2026-11-20", "JIA", "2026-12-13", "M1", "A", "OPEN", 9999,
     "件", "2026-11-20T09:00:00+08:00", "2026-12-13T18:00:00+08:00"),
)
OTHER_RECEIPT_ROWS: tuple[tuple[Any, ...], ...] = (
    ("PO01", 10, 5000, "A", "2026-11-25T09:00:00+08:00"),
)

# ── 真值锚点（与任务书 §4 / INT-01 集成断言逐字一致） ─────────────────────────
#: 逾期口径：「承诺日早于当天、未关闭且未交 > 0」。
TRUTH_ANCHORS: dict[str, Any] = {
    # 组织 A 全量（不叠加逾期过滤）：D1 D2 D4 D6
    "A_open_lines": 4,
    "A_open_qty": "120.00",
    "A_overdue_lines": 2,
    "A_overdue_qty": "60.00",
    "A_missing_date_lines": 1,
    "A_excluded_rows": 1,
    # 追问甲（JIA）+ 逾期：D1
    "JIA_overdue_lines": 1,
    "JIA_overdue_qty": "30.00",
    # 授权 A+B + 逾期：D1 D5 D6
    "AB_overdue_lines": 3,
    "AB_overdue_qty": "140.00",
    # 逾期行键（顺序 = 生产 builder 的 ORDER BY：OPEN_QTY DESC, ORG, PO, LINE）
    "A_overdue_rowkeys": ["A:PO01:10", "A:PO04:10"],
    "JIA_overdue_rowkeys": ["A:PO01:10"],
    "AB_overdue_rowkeys": ["B:PO01:10", "A:PO01:10", "A:PO04:10"],
    # 边集（组织 Z）：默认 12 个月窗 ⇒ E1 E2 E3 E5 E6 E7 E9 E_TZ（E4 右边界排除、
    # E8 早于左边界排除）
    "Z_lines_default": 8,
    "Z_open_qty_default": "181.15",
    # 显式窗 [2026-11-14, 2026-12-14) ⇒ E1 E2 E3 E5 E6 E7 E_TZ
    # 59.65 + 10.50 + 31 + 20 + 20 + 20 + 13 = 174.15
    "Z_lines_window": 7,
    "Z_open_qty_window": "174.15",
    # 分页并列值组（未交均为 20 ⇒ 跨页）
    "Z_tie_rowkeys": ["Z:PO12:10", "Z:PO13:10", "Z:PO14:10"],
    # 空分母样本（无任何行的组织）⇒ 汇总 0 行、计数 0，**不得**降级成 0%
    "EMPTY_lines": 0,
    "EMPTY_total": 0,
    # 时区归一（本地 12-14 07:00+08 ⇒ UTC 12-13 23:00Z）
    "TZ_promise_utc": "2026-12-13T23:00:00.000Z",
    "TZ_order_utc": "2026-12-13T15:30:00.000Z",
}


# ── 字面量与 DDL 生成 ────────────────────────────────────────────────────────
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


# ── 归一化与摘要（跨库等价的判定依据） ───────────────────────────────────────
def normalizeInstant(value: Any) -> str:
    """时刻归一化 ⇒ UTC ISO（毫秒精度）。

    - 朴素时间（MySQL ``datetime(6)``）按 **UTC** 解读；
    - 带时区时间（PG ``timestamptz`` / Oracle ``TIMESTAMP WITH TIME ZONE``）
      ⇒ 转 UTC（**不保留原偏移**，否则同一时刻会因库而异）。
    """
    if value is None:
        return ""
    if isinstance(value, datetime):
        moment = (
            value.replace(tzinfo=UTC)
            if value.tzinfo is None
            else value.astimezone(UTC)
        )
        return moment.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def normalizeDecimal(value: Any) -> str:
    """数值归一化 ⇒ 两位小数字符串（消除 float 尾差）。"""
    if value is None:
        return ""
    return f"{Decimal(str(value)).quantize(Decimal('0.01')):.2f}"


def normalizeDate(value: Any) -> str:
    """日期归一化 ⇒ ISO 日期（Oracle 的 DATE 会返回 datetime ⇒ 取日期部分）。"""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)[:10]


def normalizeRow(
    row: dict[str, Any], columns: Sequence[tuple[str, str]]
) -> tuple[str, ...]:
    """一行 ⇒ 归一化元组（列序固定 ⇒ 可直接比摘要）。"""
    out: list[str] = []
    for name, kind in columns:
        raw = _pick(row, name)
        if kind == "decimal":
            out.append(normalizeDecimal(raw))
        elif kind == "date":
            out.append(normalizeDate(raw))
        elif kind == "instant":
            out.append(normalizeInstant(raw))
        else:
            out.append("" if raw is None else str(raw))
    return tuple(out)


def _pick(row: dict[str, Any], name: str) -> Any:
    """大小写不敏感取列（Oracle 游标返回大写标识符）。"""
    if name in row:
        return row[name]
    lowered = name.lower()
    for key, value in row.items():
        if isinstance(key, str) and key.lower() == lowered:
            return value
    return None


def digestRows(rows: Sequence[Sequence[str]]) -> str:
    """行集摘要（排序归一后 sha256[:32]）。

    ⚠️ **只用于跨库相等性**（Oracle/MySQL 必须等于 PG 参照），
    **不是**独立期望值——期望值另由业务真值锚点断言（避免自证）。
    """
    payload = "\n".join("|".join(row) for row in sorted(rows))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


__all__ = [
    "BUSINESS_TZ",
    "DIALECT_NAMES",
    "DIALECT_TYPES",
    "DIALECTS",
    "FIXED_TODAY",
    "MONTHS_BACK",
    "ORDER_COLUMNS",
    "ORDER_ROWS",
    "ORDER_TABLE",
    "OTHER_ORDER_ROWS",
    "OTHER_RECEIPT_ROWS",
    "RECEIPT_COLUMNS",
    "RECEIPT_ROWS",
    "RECEIPT_TABLE",
    "TRUTH_ANCHORS",
    "WINDOW_FROM",
    "WINDOW_TO",
    "Column",
    "ddlStatements",
    "digestRows",
    "extraReceiptStatement",
    "insertStatements",
    "normalizeDate",
    "normalizeDecimal",
    "normalizeInstant",
    "normalizeRow",
]
