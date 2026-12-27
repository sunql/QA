"""INT-06 · 三库方言**编译级**对照单测（不碰数据库）。

覆盖：
- Oracle 12c ``row_limiting_clause`` 的**合法顺序**（``OFFSET … ROWS`` 在前、
  ``FETCH FIRST … ROWS ONLY`` 在后）；
- Oracle / MySQL / PostgreSQL 三方的受控 SQL **结构等价**（方言碎片归一后逐字相同）；
- 快照的**列类型映射**与 DDL 在三库间语义一致；
- 快照摘要对**方言中立**（数据只有一份 ⇒ 差异只可能来自方言）。

⚠️ 本文件只做**编译级**对照：**真实执行**依赖获准的三库隔离实例，
当前**无实例** ⇒ 运行结论一律标「编译通过、运行待验」（见归档 verification.md）。
"""

from __future__ import annotations

import calendar
import json
import re
from datetime import date

import pytest

from app.services.object_instance_query import (
    buildControlledCountSql,
    buildControlledLinesSql,
    buildControlledSummarySql,
)
from app.services.procurement_query_utils import SqlDialect
from app.tests.int06 import ddl, scenarios, snapshot
from scripts import int06_crossdb_drill as drill

TODAY = snapshot.FIXED_TODAY
DIALECTS = ddl.DIALECTS


# ── Oracle 12c 分页顺序（本包的核心修复点） ─────────────────────────────────
def test_oracle_tail_offset_precedes_fetch_first() -> None:
    """Oracle 12c：``OFFSET m ROWS`` **必须在** ``FETCH FIRST n ROWS ONLY`` 之前。

    ⚠️ Oracle 的 ``row_limiting_clause`` 语法固定为
    ``[offset_clause] [fetch_clause]`` ⇒ 写成 ``FETCH FIRST n ROWS ONLY OFFSET m``
    会得到 ORA-00907（语法错误）⇒ **该顺序在任何分页查询上都必炸**。
    """
    d = SqlDialect("oracle")
    tail = d.tail(10, 5)
    assert tail == "OFFSET 5 ROWS FETCH FIRST 10 ROWS ONLY"
    assert tail.index("OFFSET") < tail.index("FETCH FIRST")
    assert "ROWS" in tail.split("FETCH FIRST")[0]


def test_oracle_tail_without_offset_keeps_fetch_first_only() -> None:
    d = SqlDialect("oracle")
    assert d.tail(10) == "FETCH FIRST 10 ROWS ONLY"
    assert "OFFSET" not in d.tail(10)


def test_mysql_and_postgres_tail_keep_limit_offset_order() -> None:
    """MySQL / PostgreSQL：``LIMIT n OFFSET m``（顺序与 Oracle 相反，不可混用）。"""
    for name in ("mysql", "postgresql"):
        d = SqlDialect(name)
        assert d.tail(10, 5) == "LIMIT 10 OFFSET 5"
        assert d.tail(10) == "LIMIT 10"
        assert "FETCH FIRST" not in d.tail(10, 5)
        assert "OFFSET" not in d.tail(10)


def test_oracle_controlled_lines_sql_orders_row_limiting_clause() -> None:
    """受控明细（Oracle + offset>0）产出的 SQL 必须满足 12c 合法顺序。"""
    sql = buildControlledLinesSql(
        scenarios.snapshotFilters("oracle", orgCodes=("A",)),
        today=TODAY,
        dialect="oracle",
        limit=10,
        offset=5,
    )
    assert "OFFSET 5 ROWS FETCH FIRST 10 ROWS ONLY" in sql
    assert "LIMIT" not in sql
    assert sql.index("OFFSET") < sql.index("FETCH FIRST")


# ── 三方结构等价（方言碎片归一后逐字相同） ─────────────────────────────────
def _normalize(sql: str, dialect: str) -> str:
    """把方言碎片归一成占位符 ⇒ 归一后三库 SQL 应**逐字相同**。"""
    out = sql
    names = ddl.DIALECT_NAMES[dialect]
    # schema / owner 命名大小写按库不同（Oracle 未加引号 ⇒ 大写）⇒ 归一。
    out = out.replace(names["schema"], "<<SCHEMA>>")
    out = out.replace(names["other"], "<<OTHER>>")
    if dialect == "oracle":
        out = re.sub(
            r"TRUNC\(DATE '\d{4}-\d{2}-\d{2}'\) - TRUNC\(([^()]*)\)",
            r"<<DAYS:\1>>",
            out,
        )
        out = out.replace("NVL(", "COALESCE(")
    elif dialect == "mysql":
        out = re.sub(
            r"DATEDIFF\(DATE '\d{4}-\d{2}-\d{2}', ([^()]*)\)",
            r"<<DAYS:\1>>",
            out,
        )
    else:
        out = re.sub(
            r"\(DATE '\d{4}-\d{2}-\d{2}' - CAST\(([^()]*) AS DATE\)\)",
            r"<<DAYS:\1>>",
            out,
        )
    out = re.sub(r"OFFSET \d+ ROWS FETCH FIRST (\d+) ROWS ONLY", r"<<TAIL:\1>>", out)
    out = re.sub(r"FETCH FIRST (\d+) ROWS ONLY", r"<<TAIL:\1>>", out)
    out = re.sub(r"LIMIT (\d+) OFFSET \d+", r"<<TAIL:\1>>", out)
    out = re.sub(r"LIMIT (\d+)", r"<<TAIL:\1>>", out)
    return out


@pytest.mark.parametrize(
    ("builder", "kwargs"),
    [
        ("summary", {}),
        ("count", {}),
        ("lines", {"limit": 10, "offset": 5}),
    ],
)
def test_three_dialects_produce_structurally_equivalent_sql(
    builder: str, kwargs: dict
) -> None:
    """同一场景下，三库 SQL 经方言归一后**逐字相同** ⇒ 只差方言碎片。"""
    rendered: dict[str, str] = {}
    for dialect in DIALECTS:
        filters = scenarios.snapshotFilters(dialect, orgCodes=("A",))
        if builder == "summary":
            sql = buildControlledSummarySql(filters, today=TODAY, dialect=dialect)
        elif builder == "count":
            sql = buildControlledCountSql(filters, today=TODAY, dialect=dialect)
        else:
            sql = buildControlledLinesSql(
                filters, today=TODAY, dialect=dialect, **kwargs
            )
        rendered[dialect] = _normalize(sql, dialect)
    assert rendered["oracle"] == rendered["mysql"] == rendered["postgresql"]


def test_dialect_fragments_are_dialect_specific() -> None:
    """方言碎片必须**真的**分叉（否则「结构等价」只是同一条 SQL 自比）。"""
    oracle = SqlDialect("oracle")
    mysql = SqlDialect("mysql")
    postgres = SqlDialect("postgresql")
    assert oracle.coalesce("x", "0") == "NVL(x, 0)"
    assert mysql.coalesce("x", "0") == "COALESCE(x, 0)"
    assert postgres.coalesce("x", "0") == "COALESCE(x, 0)"
    assert "TRUNC(" in oracle.overdueDays("DATE '2026-12-14'", "O.EXP")
    assert "DATEDIFF(" in mysql.overdueDays("DATE '2026-12-14'", "O.EXP")
    assert "CAST(" in postgres.overdueDays("DATE '2026-12-14'", "O.EXP")
    assert oracle.fromAdapter(type("A", (), {"dialect": "oracle"})).name == "oracle"
    assert oracle.fromAdapter(type("A", (), {"dialect": "unknown"})).name == "oracle"


def test_no_dialect_leaks_limit_into_oracle_and_vice_versa() -> None:
    """Oracle 侧不得出现 ``LIMIT``；MySQL / PG 侧不得出现 ``FETCH FIRST``。"""
    for dialect in DIALECTS:
        filters = scenarios.snapshotFilters(dialect, orgCodes=("A",))
        sql = buildControlledLinesSql(
            filters, today=TODAY, dialect=dialect, limit=10, offset=5
        )
        if dialect == "oracle":
            assert "LIMIT" not in sql
            assert "FETCH FIRST 10 ROWS ONLY" in sql
        else:
            assert "FETCH FIRST" not in sql
            assert "LIMIT 10 OFFSET 5" in sql


# ── 快照：列类型映射与 DDL 的三库一致性 ────────────────────────────────────
def test_snapshot_type_mapping_covers_every_column() -> None:
    """每个规范列在三库都有物理类型 ⇒ 不会「建表缺列」导致口径漂移。"""
    for dialect in DIALECTS:
        types = ddl.DIALECT_TYPES[dialect]
        for column in snapshot.ORDER_COLUMNS + snapshot.RECEIPT_COLUMNS:
            assert column.type in types, f"{dialect} 缺 {column.name} 的类型映射"
            assert types[column.type]


def _splitColumns(body: str) -> list[str]:
    """按**括号外的逗号**切列定义（``decimal(14,2)`` 内含逗号）。"""
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    for char in body:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(current))
            current = []
            continue
        current.append(char)
    parts.append("".join(current))
    return [part.strip() for part in parts if part.strip()]


def test_snapshot_ddl_has_same_columns_across_dialects() -> None:
    """三库建表语句的**列集合逐表一致**（只有类型不同）。"""
    perDialect: list[list[tuple[str, ...]]] = []
    for dialect in DIALECTS:
        stmts = ddl.ddlStatements(dialect, drop=False)
        create = [s for s in stmts if s.startswith("CREATE TABLE")]
        assert len(create) == 4
        tables: list[tuple[str, ...]] = []
        for stmt in create:
            body = stmt[stmt.index("(") + 1 : stmt.rindex(")")]
            tables.append(tuple(part.split()[0] for part in _splitColumns(body)))
        perDialect.append(tables)
    assert perDialect[0] == perDialect[1] == perDialect[2]
    # 订单行 13 列 / 收货行 5 列（防止夹具改列后忘了同步对侧）
    assert len(perDialect[0][0]) == len(snapshot.ORDER_COLUMNS)
    assert len(perDialect[0][1]) == len(snapshot.RECEIPT_COLUMNS)


def test_snapshot_data_is_dialect_neutral() -> None:
    """快照数据只有一份 ⇒ 三库装载的行数与列数必须一致。"""
    counts = set()
    for dialect in DIALECTS:
        inserts = ddl.insertStatements(dialect)
        counts.add((len(inserts), len(snapshot.ORDER_ROWS), len(snapshot.RECEIPT_ROWS)))
    assert len(counts) == 1


def test_snapshot_truth_anchors_are_self_consistent() -> None:
    """真值锚点与快照行**自洽**（防止改夹具后锚点忘记同步）。"""
    anchors = snapshot.TRUTH_ANCHORS
    order = snapshot.ORDER_ROWS
    receipt = snapshot.RECEIPT_ROWS
    # 真值行数：A 组织未关闭且未交 > 0 的行（D1 D2 D4 D6）
    closed = {"CLOSED", "CLOSE", "CANCELLED", "CANCELED", "已关闭"}
    received: dict[tuple[str, str, str], float] = {}
    for poNo, line, qty, org, _ts in receipt:
        key = (org, poNo, str(line))
        received[key] = received.get(key, 0.0) + float(qty)
    activeA = 0
    for row in order:
        poNo, line, qty, orderDate, _sup, exp, _item, org, status, _amt, _unit, _o, _p = row
        if org != "A" or status in closed:
            continue
        openQty = float(qty) - received.get((org, poNo, str(line)), 0.0)
        # ⚠️ 与生产 builder 同口径：``0 < 未交量 < 1e6`` 才计入有效行
        # （≥ 1e6 的源侧脏行单列 EXCLUDED_ROWS，不混进合计）。
        if 0 < openQty < 1_000_000:
            activeA += 1
    assert activeA == anchors["A_open_lines"]
    # 边集行数（默认 12 个月窗：ORDER_DATE ∈ [2025-12-14, 2026-12-14)）
    since = snapshot.FIXED_TODAY.replace(year=2025)
    zLines = 0
    for row in order:
        poNo, line, qty, orderDate, _sup, _exp, _item, org, status, _amt, _unit, _o, _p = row
        if org != "Z" or status in closed:
            continue
        if not (since <= date.fromisoformat(orderDate) < snapshot.FIXED_TODAY):
            continue
        zLines += 1
    assert zLines == anchors["Z_lines_default"]


def test_snapshot_digest_is_order_independent() -> None:
    """摘要对行序**不敏感**（三库 ORDER BY 细节可能不同 ⇒ 归一后排序再摘要）。"""
    rows = [("A", "1"), ("B", "2"), ("C", "3")]
    assert snapshot.digestRows(rows) == snapshot.digestRows(list(reversed(rows)))
    assert snapshot.digestRows(rows) != snapshot.digestRows(rows[:2])


def test_snapshot_covers_month_end_and_midnight_samples() -> None:
    """C02 补测样本：月末日期（E1=11-30）与午夜时刻（D2=本地 00:00+08）在快照里。"""
    e1 = next(row for row in snapshot.ORDER_ROWS if row[0] == "PO08")
    monthEnd = date.fromisoformat(e1[3])
    lastDay = calendar.monthrange(monthEnd.year, monthEnd.month)[1]
    assert monthEnd.day == lastDay, f"E1 ORDER_DATE 应为月末日，实得 {monthEnd}"
    d2 = next(row for row in snapshot.ORDER_ROWS if row[0] == "PO01" and row[1] == 20)
    assert d2[12] == "2026-12-14T00:00:00+08:00"
    assert snapshot.TRUTH_ANCHORS["TZ_midnight_promise_utc"] == (
        "2026-12-13T16:00:00.000Z"
    )


# ── 演练 CLI 配置与帮助（Δ：先核 --help / 配置） ────────────────────────────
def test_drill_accepts_documented_dry_run_flag(capsys) -> None:
    """``--dry-run`` 是文档化开关（旧实现会报 unrecognized arguments）。"""
    assert drill.main(["--dialect", "oracle", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "== INT-06 三库对照 · 方言 oracle ==" in out
    assert "OFFSET" in out and "FETCH FIRST" in out


def test_drill_reads_env_config_when_flags_absent(
    monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """文档/记录表里的 ``INT06_DIALECT`` 环境变量必须真的生效。"""
    monkeypatch.setenv("INT06_DIALECT", "mysql")
    monkeypatch.delenv("INT06_DSN", raising=False)
    assert drill.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "方言 mysql" in out
    assert "LIMIT" in out


def test_drill_rejects_unknown_env_dialect(
    monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setenv("INT06_DIALECT", "sqlite")
    assert drill.main(["--dry-run"]) == 2
    assert "未知方言" in capsys.readouterr().err


def test_drill_requires_dsn_for_run_mode(
    monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.delenv("INT06_DSN", raising=False)
    assert drill.main(["--dialect", "mysql", "--load"]) == 2
    assert "INT06_DSN" in capsys.readouterr().err


def test_drill_parse_dsn_builds_driver_specific_params() -> None:
    """MySQL / Oracle 驱动不接受 URL 字符串 ⇒ 必须先解析成关键字参数。"""
    assert drill._parseDsn(
        "mysql", "mysql://u:p%40ss@db.example:3307/int06"
    ) == {
        "host": "db.example",
        "port": 3307,
        "user": "u",
        "password": "p@ss",
        "db": "int06",
    }
    assert drill._parseDsn(
        "oracle", "oracledb://usr:pw@ora.example:1521/?service_name=THBI"
    ) == {"user": "usr", "password": "pw", "dsn": "ora.example:1521/THBI"}
    assert drill._parseDsn(
        "postgresql", "postgresql://u:p@localhost:5434/db"
    ) == {"dsn": "postgresql://u:p@localhost:5434/db"}


@pytest.mark.parametrize(
    ("dialect", "dsn", "reason"),
    [
        ("mysql", "postgresql://u:p@h:3306/db", "scheme"),
        ("oracle", "oracledb://u:p@h:1521/", "service_name"),
        ("oracle", "oracledb://h:1521/?service_name=THBI", "用户名"),
        ("postgresql", "postgresql://", "主机"),
    ],
)
def test_drill_parse_dsn_rejects_mismatch_or_missing_parts(
    dialect: str, dsn: str, reason: str
) -> None:
    with pytest.raises(ValueError, match=reason):
        drill._parseDsn(dialect, dsn)


def test_drill_compare_flags_missing_row_digest_as_mismatch(tmp_path) -> None:
    """C01：任一场景摘要与参照不等（如漏装一行）⇒ 对照被提前阻止。"""
    reference = tmp_path / "ref.json"
    reference.write_text(
        json.dumps({"digests": {"summary_A": "aaa"}}), encoding="utf-8"
    )
    records = [
        {"scenario": "summary_A", "digest": "bbb"},
        {"scenario": "count_A", "digest": "ccc"},
    ]
    assert drill._compare(records, reference) == 2
    assert records[0]["status"] == "mismatch"
    assert records[1]["status"] == "unknown_scenario"
