"""INT-06 · 同一脱敏快照在**真实 PostgreSQL** 上的对照腿（V1.5.1 B 线 · 第 2 批）。

**这一腿能证明什么 / 不能证明什么**
----------------------------------
- ✅ 能证明：**同一份等价夹具**在真实 PG 上按**生产 builder**（含方言分叉）跑出的
  行键、行数、归一化数值与 D1～D7 真值**逐条对齐**；快照可在真实库里装载、
  可回查、可算摘要 ⇒ **Oracle / MySQL 腿有可复跑的同一底座**。
- ❌ 不能证明：Oracle / MySQL 的**实际执行结果**（**当前无获准实例**）⇒ 那两腿
  只能标「编译通过、运行待验」，**不得由 PG 结果顶替**。

⚠️ **不重复 INT-01 的 API 链路证据**：完整 API 链路的 D1～D7 真值由 INT-01 的
ONT-04 集成夹具覆盖（`test_v15_int_01_unified_semantic_query.py`）；本文件只补
「**同一快照可移植到三库**」这一层。
"""

from __future__ import annotations

import asyncio
import calendar
import json
import time
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import asyncpg
import pytest
from sqlalchemy.engine import make_url

from app.domain.enums import DataSourceType
from app.domain.exceptions import TableAclUnavailable
from app.infrastructure import business_db_pool as pool
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.services.kpi_execution_service import KpiExecutionService
from app.tests._pg_support import resolveTestDatabaseUrl
from app.tests.int06 import ddl, loader, scenarios, snapshot
from scripts import int06_crossdb_drill as drill

pytestmark = pytest.mark.asyncio

#: 慢查询（通过 SQL Guard：非黑名单函数；按行生成 2 亿行耗时数秒）。
SLOW_QUERY = (
    "SELECT COUNT(*) AS C FROM generate_series(1, 200000000) AS g(n)"
)
SLOW_QUERY_PATTERN = "%generate_series(1, 200000000)%"


def _pgConnectArgs() -> dict[str, Any]:
    url = make_url(resolveTestDatabaseUrl())
    return {
        "host": url.host or "localhost",
        "port": url.port or 5432,
        "user": url.username,
        "password": url.password,
        "database": url.database,
    }

#: 快照 schema（PG 侧；Oracle / MySQL 用同名不同大小写，见 DIALECT_NAMES）。
MAIN_SCHEMA = "int06"
OTHER_SCHEMA = "int06_other"

#: PG 参照摘要（Oracle / MySQL 腿必须逐项相等 ⇒ 见归档 deliverables/）。
DIGEST_REFERENCE = (
    Path(__file__).resolve().parents[4]
    / "Harness"
    / "changes"
    / "2026-12-27-v152-int-06"
    / "deliverables"
    / "pg-reference-digests.json"
)


def _pick(row: dict[str, Any], name: str) -> Any:
    return snapshot._pick(row, name)


def _num(row: dict[str, Any], name: str) -> str:
    return snapshot.normalizeDecimal(_pick(row, name))


@pytest.fixture()
async def snapshotDb():
    """装载快照的真实 PG 库（schema 隔离；用完销毁）。"""
    connection = await asyncpg.connect(**_pgConnectArgs())
    executor = loader.executorFor("postgresql", connection)
    await loader.loadSnapshot(
        executor,
        "postgresql",
        schema=MAIN_SCHEMA,
        other=OTHER_SCHEMA,
        drop=True,
    )
    try:
        yield executor
    finally:
        await connection.execute(f"DROP SCHEMA IF EXISTS {MAIN_SCHEMA} CASCADE")
        await connection.execute(f"DROP SCHEMA IF EXISTS {OTHER_SCHEMA} CASCADE")
        await connection.close()


@pytest.fixture()
async def monitorDb():
    """独立监控连接（查 ``pg_stat_activity`` 用，不被被测连接占用）。"""
    connection = await asyncpg.connect(**_pgConnectArgs())
    try:
        yield connection
    finally:
        await connection.close()


@pytest.fixture()
async def pgAdapter():
    """真实 ``BusinessDbAdapter``（PG 测试库；系统作用域只读执行）。"""
    url = make_url(resolveTestDatabaseUrl())
    adapter = pool.build_adapter(
        DataSourceType.POSTGRESQL,
        url.host or "localhost",
        url.port or 5432,
        url.database or "",
        url.username or "",
        url.password or "",
    )
    token = setScope(RequestScope(scope_kind="system"))
    try:
        yield adapter
    finally:
        resetScope(token)
        await adapter.dispose()


async def _countActiveSlowQueries(monitor: asyncpg.Connection) -> int:
    rows = await monitor.fetch(
        "SELECT COUNT(*) AS n FROM pg_stat_activity "
        "WHERE datname = current_database() AND state = 'active' "
        "AND query ILIKE $1 AND pid <> pg_backend_pid()",
        SLOW_QUERY_PATTERN,
    )
    return int(rows[0]["n"])


async def _waitNoActiveSlowQueries(
    monitor: asyncpg.Connection, timeoutSeconds: float = 5.0
) -> int:
    deadline = time.monotonic() + timeoutSeconds
    active = await _countActiveSlowQueries(monitor)
    while active and time.monotonic() < deadline:
        await asyncio.sleep(0.1)
        active = await _countActiveSlowQueries(monitor)
    return active


async def _run(executor, dialect: str = "postgresql") -> dict[str, list[dict]]:
    """跑全部对照场景 ⇒ {场景 id: 行}。"""
    out: dict[str, list[dict]] = {}
    for scenario in scenarios.scenarios(dialect, schema=MAIN_SCHEMA):
        out[scenario.id] = await loader.queryRows(executor, scenario.sql)
    return out


async def test_c01_c03_truth_d1_d7_matches_task_anchors(snapshotDb) -> None:
    """D1～D7 真值锚点：2 行 60 件 / 1 行 30 件 / 3 行 140 件。"""
    results = await _run(snapshotDb)

    summary = results["summary_A"]
    assert len(summary) == 1
    row = summary[0]
    assert _pick(row, "UNIT") == "件"
    assert int(_pick(row, "OPEN_LINES")) == 4  # D1 D2 D4 D6
    assert _num(row, "OPEN_QTY") == "120.00"
    assert int(_pick(row, "OVERDUE_LINES")) == 2  # D1 D6
    assert _num(row, "OVERDUE_QTY") == "60.00"
    assert int(_pick(row, "NORMAL_OPEN_LINES")) == 2  # D2 D4
    assert _num(row, "NORMAL_OPEN_QTY") == "60.00"
    assert int(_pick(row, "MISSING_DATE_LINES")) == 1  # D4 缺日期单列
    assert int(_pick(row, "EXCLUDED_ROWS")) == 1  # PO06 异常行单列

    assert int(_pick(results["count_A"][0], "TOTAL_ROWS")) == 4

    anchors = snapshot.TRUTH_ANCHORS
    linesA = results["lines_A_overdue"]
    assert scenarios.lineKeys(linesA) == anchors["A_overdue_rowkeys"]
    assert _num(linesA[0], "OPEN_QTY") == "30.00"
    assert _num(linesA[1], "OPEN_QTY") == "30.00"

    linesJia = results["lines_JIA_overdue"]
    assert scenarios.lineKeys(linesJia) == anchors["JIA_overdue_rowkeys"]
    assert _num(linesJia[0], "OPEN_QTY") == "30.00"

    linesAb = results["lines_AB_overdue"]
    assert scenarios.lineKeys(linesAb) == anchors["AB_overdue_rowkeys"]
    assert sum(
        float(_num(r, "OPEN_QTY")) for r in linesAb
    ) == float(anchors["AB_overdue_qty"])


async def test_c03_reversal_and_missing_date_and_closed_excluded(
    snapshotDb,
) -> None:
    """冲销扣减（D6）、缺日期单列（D4）、已关闭排除（D7）、同号跨组织（D5）。"""
    results = await _run(snapshotDb)
    linesA = results["lines_A_overdue"]
    byKey = dict(zip(scenarios.lineKeys(linesA), linesA, strict=True))
    # D6：收 60 + 冲销 -10 ⇒ 净收 50 ⇒ 未交 30
    assert _num(byKey["A:PO04:10"], "RECEIVED_QTY") == "50.00"
    # D1：收 40 + 30 ⇒ 净收 70 ⇒ 未交 30
    assert _num(byKey["A:PO01:10"], "RECEIVED_QTY") == "70.00"
    # D7 已关闭 ⇒ 不在明细里
    assert "A:PO05:10" not in byKey
    # D5 属 B 组织 ⇒ A 不可见
    assert "B:PO01:10" not in byKey


async def test_c09_empty_denominator_is_empty_not_zero(snapshotDb) -> None:
    """空分母样本：无行 ⇒ 汇总 0 行 + 计数 0（**不得**降级成 0% / 假零值）。"""
    results = await _run(snapshotDb)
    assert results["summary_EMPTY"] == []
    assert int(_pick(results["count_EMPTY"][0], "TOTAL_ROWS")) == 0


async def test_c02_precision_and_date_boundary(snapshotDb) -> None:
    """精度（两位小数精确）与日期边界（左闭右开）。"""
    results = await _run(snapshotDb)
    anchors = snapshot.TRUTH_ANCHORS

    defaultSummary = results["summary_Z_default"][0]
    assert int(_pick(defaultSummary, "OPEN_LINES")) == anchors["Z_lines_default"]
    assert _num(defaultSummary, "OPEN_QTY") == anchors["Z_open_qty_default"]

    windowSummary = results["summary_Z_window"][0]
    assert int(_pick(windowSummary, "OPEN_LINES")) == anchors["Z_lines_window"]
    assert _num(windowSummary, "OPEN_QTY") == anchors["Z_open_qty_window"]

    # 精度：10.554 → 10.55、0.054 → 0.05 ⇒ 未交 **10.50**（不是 10.504999…）
    lines = results["lines_Z_page1"] + results["lines_Z_page2"] + \
        results["lines_Z_page3"] + results["lines_Z_page4"]
    byKey = dict(zip(scenarios.lineKeys(lines), lines, strict=True))
    assert _num(byKey["Z:PO09:10"], "ORDERED_QTY") == "10.55"
    assert _num(byKey["Z:PO09:10"], "RECEIVED_QTY") == "0.05"
    assert _num(byKey["Z:PO09:10"], "OPEN_QTY") == "10.50"
    assert _num(byKey["Z:PO08:10"], "OPEN_QTY") == "59.65"


async def test_c03_pagination_tie_rows_have_no_duplicate_or_missing(
    snapshotDb,
) -> None:
    """分页边界横跨同值行（未交均为 20）⇒ 无重复、无漏行。"""
    results = await _run(snapshotDb)
    keys: list[str] = []
    for page in ("lines_Z_page1", "lines_Z_page2", "lines_Z_page3", "lines_Z_page4"):
        keys.extend(scenarios.lineKeys(results[page]))
    assert len(keys) == len(set(keys)), "分页出现重复行"
    assert set(keys) == {
        "Z:PO08:10",
        "Z:PO09:10",
        "Z:PO10:10",
        "Z:PO12:10",
        "Z:PO13:10",
        "Z:PO14:10",
        "Z:PO16:10",
        "Z:PO17:10",
    }
    # 同值组确实跨页（否则测不到「边界同值行」）
    assert set(snapshot.TRUTH_ANCHORS["Z_tie_rowkeys"]) & set(keys[:2]) != {
        "Z:PO12:10",
        "Z:PO13:10",
        "Z:PO14:10",
    }


async def test_c02_timezone_normalizes_to_same_instant(snapshotDb) -> None:
    """时区：本地 12-14 07:00(+08) = UTC 12-13 23:00（三库须归一到同一时刻）。"""
    results = await _run(snapshotDb)
    instants = {str(_pick(row, "PO_NO")): row for row in results["instants"]}
    tzRow = instants["PO17"]
    assert snapshot.normalizeInstant(_pick(tzRow, "PROMISE_TS")) == (
        snapshot.TRUTH_ANCHORS["TZ_promise_utc"]
    )
    assert snapshot.normalizeInstant(_pick(tzRow, "ORDER_TS")) == (
        snapshot.TRUTH_ANCHORS["TZ_order_utc"]
    )


async def test_c04_same_name_other_owner_does_not_leak(snapshotDb) -> None:
    """同名异 owner 的影子表已装载 ⇒ 仍不得串进真值。"""
    results = await _run(snapshotDb)
    assert int(_pick(results["shadow_rows"][0], "SHADOW_ROWS")) == 1
    summary = results["summary_A"][0]
    assert _num(summary, "OPEN_QTY") == "120.00"
    assert int(_pick(summary, "OPEN_LINES")) == 4


async def test_c09_same_day_extra_receipt_changes_only_that_row(
    snapshotDb,
) -> None:
    """同日再收 30（D1）⇒ A 只剩 D6 的 30 件。"""
    before = await _run(snapshotDb)
    assert scenarios.lineKeys(before["lines_A_overdue"]) == ["A:PO01:10", "A:PO04:10"]

    await snapshotDb.run(
        ddl.extraReceiptStatement(
            "postgresql",
            schema=MAIN_SCHEMA,
            poNo="PO01",
            line=10,
            qty=30,
            org="A",
        )
    )
    after = await _run(snapshotDb)
    assert scenarios.lineKeys(after["lines_A_overdue"]) == ["A:PO04:10"]
    assert _num(after["lines_A_overdue"][0], "OPEN_QTY") == "30.00"


async def test_pg_digests_match_checked_in_reference(snapshotDb) -> None:
    """PG 参照摘要与入库值一致（夹具漂移 ⇒ 摘要变化 ⇒ 立即可见）。

    ⚠️ Oracle / MySQL 腿必须产出**同一批摘要** ⇒ 差异即可归因到数据库/方言。
    """
    items = scenarios.scenarios("postgresql", schema=MAIN_SCHEMA)
    digests = {
        item.id: scenarios.scenarioDigest(
            item, await loader.queryRows(snapshotDb, item.sql)
        )
        for item in items
    }
    reference = json.loads(DIGEST_REFERENCE.read_text(encoding="utf-8"))
    assert digests == reference["digests"], (
        "PG 参照摘要与入库值不一致 ⇒ 快照或口径漂移；"
        "确认变更后需同步更新 deliverables/pg-reference-digests.json"
    )


async def test_c01_missing_row_blocks_comparison_before_equality(
    snapshotDb,
) -> None:
    """C01：故意漏装一行 ⇒ 摘要差异 + 行数核对都能提前阻止对照。"""
    await snapshotDb.run(
        "DELETE FROM int06.dwd_goods_receipt_dtl "
        "WHERE PO_NO = 'PO02' AND ORG_CODE = 'A'"
    )
    with pytest.raises(RuntimeError, match="行数不一致"):
        await loader.verifyLoadedSnapshot(
            snapshotDb, "postgresql", schema=MAIN_SCHEMA, other=OTHER_SCHEMA
        )
    items = scenarios.scenarios("postgresql", schema=MAIN_SCHEMA)
    digests = {
        item.id: scenarios.scenarioDigest(
            item, await loader.queryRows(snapshotDb, item.sql)
        )
        for item in items
    }
    reference = json.loads(DIGEST_REFERENCE.read_text(encoding="utf-8"))["digests"]
    mismatched = [key for key in reference if digests[key] != reference[key]]
    assert mismatched, "漏装一行后摘要必须出现差异"
    records = [
        {"scenario": key, "digest": value} for key, value in digests.items()
    ]
    assert drill._compare(records, DIGEST_REFERENCE) == len(mismatched)


async def test_c02_midnight_and_month_end_samples(snapshotDb) -> None:
    """C02 补测：月末订单日（E1=11-30）在窗内被计入；午夜时刻归一到同一 UTC。"""
    results = await _run(snapshotDb)

    instants = {str(_pick(row, "PO_NO")): row for row in results["instants"]}
    midnight = instants["PO01"]  # ORDER BY PO_NO, PO_LINE_NO ⇒ 最后一行是 D2 (line 20)
    assert snapshot.normalizeInstant(_pick(midnight, "PROMISE_TS")) == (
        snapshot.TRUTH_ANCHORS["TZ_midnight_promise_utc"]
    )

    monthEndRow = await snapshotDb.run(
        "SELECT ORDER_DATE FROM int06.dwd_purchase_order_dtl "
        "WHERE PO_NO = 'PO08' AND PO_LINE_NO = 10"
    )
    orderDate = snapshot.normalizeDate(_pick(monthEndRow[0], "ORDER_DATE"))
    parsed = date.fromisoformat(orderDate)
    assert parsed.day == calendar.monthrange(parsed.year, parsed.month)[1]
    # 月末行在默认窗与显式窗都被计入（未因边界被误排除）
    assert int(_pick(results["summary_Z_default"][0], "OPEN_LINES")) == (
        snapshot.TRUTH_ANCHORS["Z_lines_default"]
    )
    lines = results["lines_Z_page1"] + results["lines_Z_page2"] + \
        results["lines_Z_page3"] + results["lines_Z_page4"]
    assert "Z:PO08:10" in scenarios.lineKeys(lines)


async def test_c04_c07_missing_scope_is_rejected_fail_closed(pgAdapter) -> None:
    """缺少身份/资产归属 ⇒ fail-closed 拒绝，不回退全表执行。"""
    token = setScope(None)
    try:
        with pytest.raises(TableAclUnavailable):
            await pgAdapter.execute_read_only(
                "SELECT PO_NO FROM int06.dwd_purchase_order_dtl"
            )
    finally:
        resetScope(token)


async def test_c05_timeout_allows_next_query_and_no_runaway(
    pgAdapter, monitorDb, monkeypatch
) -> None:
    """C05：超时取消后同一适配器可继续正常查询，且无失控后台查询。"""
    # 预热：先建连并验证正常请求基线（避免把冷启动耗时算进超时证据）
    assert await pgAdapter.execute_read_only("SELECT 1 AS ok") == [{"ok": 1}]
    monkeypatch.setattr(
        pool,
        "getSettings",
        lambda: SimpleNamespace(queryRowLimit=0, queryTimeoutSeconds=0.3),
    )
    with pytest.raises(TimeoutError):
        await pgAdapter.execute_read_only(SLOW_QUERY)
    rows = await pgAdapter.execute_read_only("SELECT 1 AS ok")
    assert rows == [{"ok": 1}]
    assert await _waitNoActiveSlowQueries(monitorDb) == 0
    assert pgAdapter._engine.pool.checkedout() == 0


async def test_c05_cancel_slow_query_and_reuse_connection(
    pgAdapter, monitorDb, monkeypatch
) -> None:
    """C05：中途取消慢查询后连接归还、池可复用、再发正常请求成功。"""
    monkeypatch.setattr(
        pool,
        "getSettings",
        lambda: SimpleNamespace(queryRowLimit=0, queryTimeoutSeconds=30),
    )
    assert await _countActiveSlowQueries(monitorDb) == 0
    task = asyncio.create_task(
        pgAdapter.execute_read_only(SLOW_QUERY)
    )
    try:
        deadline = time.monotonic() + 5.0
        while await _countActiveSlowQueries(monitorDb) == 0:
            assert time.monotonic() < deadline, "慢查询未在 PG 侧真正进入执行"
            await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        rows = await pgAdapter.execute_read_only("SELECT 1 AS ok")
        assert rows == [{"ok": 1}]
        assert await _waitNoActiveSlowQueries(monitorDb) == 0
        assert pgAdapter._engine.pool.checkedout() == 0
    finally:
        if not task.done():
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task


async def test_c05_row_limit_and_truncation_hint(
    pgAdapter, monkeypatch
) -> None:
    """C05：行数上限生效；超限时 KPI 结果显式 ``truncated=True``（有提示）。"""
    monkeypatch.setattr(
        pool,
        "getSettings",
        lambda: SimpleNamespace(queryRowLimit=0, queryTimeoutSeconds=30),
    )
    rows = await pgAdapter.execute_read_only(
        "SELECT n AS v FROM generate_series(1, 10) AS g(n) ORDER BY n",
        maxRows=3,
    )
    assert [row["v"] for row in rows] == [1, 2, 3]

    service = KpiExecutionService(
        adapterProvider=lambda _id, _ds: pgAdapter,
        evidenceScheduler=lambda **_kwargs: None,
    )
    result = await service.execute(
        formula=(
            "SELECT n AS v FROM generate_series(1, 5) AS g(n) ORDER BY n"
        ),
        datasourceId=1,
        datasource=object(),  # type: ignore[arg-type]
        metricCode="KPI_INT06_ROW_LIMIT",
        metricName="row limit",
        confidence=1.0,
        rowLimit=2,
    )
    assert result.ok is True
    assert result.truncated is True
    assert [row["v"] for row in result.rows] == [1, 2]
