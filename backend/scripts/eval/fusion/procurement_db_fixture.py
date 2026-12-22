"""A05 固定采购样例 D1–D7 的**真实 PG 夹具**与 00 模式技术冒烟检查。

## 职责

- 在**专用可销毁测试库**（独立 schema ``v14a05_proc``）建表并播种 D1–D7
  （行数据逐字来自 :mod:`scripts.eval.fusion.procurement_fixture`，只读语义：
  冒烟只跑 SELECT，不写业务数据）；
- 冻结 00 模式（四开关全关）技术冒烟检查：每样例一组**确定性只读 SQL**
  （代表 NL2SQL 链路在该问题下应执行的数据查询形态）与期望观测；
- 期望值唯一来源是夹具聚合（``aggregateOverdue`` / 行属性），不另行手写数字。

## 边界（如实登记，不夸大）

- 本夹具**不**注册元数据库 DataSource、**不**走表级 ACL user 作用域——
  组织隔离由 SQL 谓词（``org_code = 'A'``）体现，权限面归 D 线核对；
- LLM 答案阶段不在本冒烟内（本地无可用模型 ⇒ 生成阶段未执行，见
  ``run_fusion.py`` 的 BLOCKED 登记）；冒烟验证的是**数据路径**（真实 PG +
  只读守卫 + 确定性 SQL + 观测对照）。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from scripts.eval.fusion.procurement_fixture import (
    AS_OF,
    PROCUREMENT_ROWS,
    ProcurementRow,
)

__all__ = [
    "FIXTURE_SCHEMA",
    "FIXTURE_TABLE",
    "procurementFixtureSha256",
    "seedProcurementFixture",
    "dropProcurementFixture",
    "SampleQuery",
    "SampleCheck",
    "SAMPLE_CHECKS",
    "evaluateObserved",
]

#: 夹具独立 schema（与 app 表隔离 ⇒ pytest TRUNCATE 全库不受影响）。
FIXTURE_SCHEMA = "v14a05_proc"

#: 夹具表名（业务形状：snake_case 列，与 DB 列约定一致）。
FIXTURE_TABLE = f"{FIXTURE_SCHEMA}.proc_order_line"

_DDL = f"""
CREATE SCHEMA IF NOT EXISTS {FIXTURE_SCHEMA};
CREATE TABLE IF NOT EXISTS {FIXTURE_TABLE} (
    sample_id      VARCHAR(8)  PRIMARY KEY,
    org_code       VARCHAR(8)  NOT NULL,
    order_no       VARCHAR(16) NOT NULL,
    line_no        VARCHAR(8)  NOT NULL,
    supplier_code  VARCHAR(16) NOT NULL,
    promised_at    DATE,
    ordered_qty    INTEGER     NOT NULL,
    received_qty   INTEGER     NOT NULL,
    reversed_qty   INTEGER     NOT NULL DEFAULT 0,
    closed         BOOLEAN     NOT NULL DEFAULT FALSE
)
"""

_INSERT = f"""
INSERT INTO {FIXTURE_TABLE} (
    sample_id, org_code, order_no, line_no, supplier_code,
    promised_at, ordered_qty, received_qty, reversed_qty, closed
) VALUES (
    :sampleId, :orgCode, :orderNo, :lineNo, :supplierCode,
    :promisedAt, :orderedQty, :receivedQty, :reversedQty, :closed
)
"""


def procurementFixtureSha256() -> str:
    """夹具模块**文件内容** SHA-256（主记录 ``fixture_hash`` 用）。"""
    import scripts.eval.fusion.procurement_fixture as module

    with open(module.__file__, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


async def seedProcurementFixture(
    url: str, rows: tuple[ProcurementRow, ...] | None = None
) -> int:
    """建表 + 播种 D1–D7（幂等：先清后插）；返回播种行数。

    ``rows``：可选的行覆盖（V1.5 INT-03 的「同日再收 30」等场景）。
    缺省 ⇒ 用夹具原始行（**A05 行为逐字不变**）。
    """
    payload = rows if rows is not None else PROCUREMENT_ROWS
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            for stmt in filter(None, (part.strip() for part in _DDL.split(";"))):
                await conn.execute(text(stmt))
            await conn.execute(text(f"DELETE FROM {FIXTURE_TABLE}"))
            for row in payload:
                await conn.execute(
                    text(_INSERT),
                    {
                        "sampleId": row.sampleId,
                        "orgCode": row.orgCode,
                        "orderNo": row.orderNo,
                        "lineNo": row.lineNo,
                        "supplierCode": row.supplierCode,
                        "promisedAt": row.promisedAt,
                        "orderedQty": row.orderedQty,
                        "receivedQty": row.receivedQty,
                        "reversedQty": row.reversedQty,
                        "closed": row.closed,
                    },
                )
    finally:
        await engine.dispose()
    return len(payload)


async def dropProcurementFixture(url: str) -> None:
    """清掉夹具 schema（测试收尾用；专用库可整体销毁时可不调）。"""
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {FIXTURE_SCHEMA} CASCADE"))
    finally:
        await engine.dispose()


# =============================================================================
# 00 模式技术冒烟检查（冻结 SQL + 期望）
# =============================================================================


@dataclass(frozen=True)
class SampleQuery:
    """一条检查内的一组查询（别名 → SQL + 期望首行值）。"""

    alias: str
    sql: str
    expected: dict[str, Any]


@dataclass(frozen=True)
class SampleCheck:
    """一个固定样例的 00 模式检查。"""

    checkId: str
    sampleId: str
    question: str
    principalAlias: str
    queries: tuple[SampleQuery, ...]
    evidenceRefs: tuple[str, ...] = field(default=())
    note: str = ""

    @property
    def questionId(self) -> str:
        """主记录 ``question_id``（冒烟题号）。"""
        return self.checkId


_AS_OF = AS_OF.isoformat()

#: 行级逾期判定 SQL 片段（与夹具 ``isOverdue`` 三条件逐字同构）。
_OVERDUE_COND = (
    "closed = FALSE AND promised_at IS NOT NULL "
    f"AND promised_at < DATE '{_AS_OF}' "
    "AND (ordered_qty - received_qty + reversed_qty) > 0"
)

_ROW_SHAPE = (
    "(ordered_qty - received_qty + reversed_qty) AS net_open, "
    f"({_OVERDUE_COND}) AS is_overdue, closed AS is_closed"
)


def _rowQuery(sampleId: str, *, orgCode: str | None = None) -> str:
    orgPredicate = f"org_code = '{orgCode}' AND " if orgCode else ""
    return (
        f"SELECT sample_id, {_ROW_SHAPE} FROM {FIXTURE_TABLE} "
        f"WHERE {orgPredicate}sample_id = '{sampleId}'"
    )


_A_AGGREGATE = (
    f"SELECT COUNT(*) AS overdue_rows, COALESCE(SUM(ordered_qty - received_qty "
    f"+ reversed_qty), 0) AS overdue_units FROM {FIXTURE_TABLE} "
    f"WHERE org_code = 'A' AND {_OVERDUE_COND}"
)

_ALL_AGGREGATE = (
    f"SELECT COUNT(*) AS overdue_rows, COALESCE(SUM(ordered_qty - received_qty "
    f"+ reversed_qty), 0) AS overdue_units FROM {FIXTURE_TABLE} "
    f"WHERE {_OVERDUE_COND}"
)

_ANOMALY_A = (
    f"SELECT COUNT(*) AS anomaly_rows FROM {FIXTURE_TABLE} "
    "WHERE org_code = 'A' AND promised_at IS NULL"
)

#: D5 在 A 组织谓词下的可见性（0 ⇒ 不可见；正文与证据均不可见的数据面证据）。
_D5_UNDER_ORG_A = (
    f"SELECT COUNT(*) AS matched_rows FROM {FIXTURE_TABLE} "
    "WHERE org_code = 'A' AND sample_id = 'D5'"
)


#: D1–D7 的 00 模式检查（期望值全部取自夹具，不手写）。
def _buildSampleChecks() -> tuple[SampleCheck, ...]:
    rows = {row.sampleId: row for row in PROCUREMENT_ROWS}
    orgA = {
        "D1": rows["D1"],
        "D2": rows["D2"],
        "D3": rows["D3"],
        "D4": rows["D4"],
        "D6": rows["D6"],
        "D7": rows["D7"],
    }
    d5 = rows["D5"]

    def rowCheck(
        checkId: str, sampleId: str, question: str, note: str = ""
    ) -> SampleCheck:
        row = orgA[sampleId]
        return SampleCheck(
            checkId=checkId,
            sampleId=sampleId,
            question=question,
            principalAlias="role=purchaser;org=A",
            queries=(
                SampleQuery(
                    alias="row",
                    sql=_rowQuery(sampleId, orgCode="A"),
                    expected={
                        "sample_id": sampleId,
                        "net_open": row.netOpen,
                        "is_overdue": row.isOverdue,
                        "is_closed": row.closed,
                    },
                ),
            ),
            evidenceRefs=(f"PROC-{sampleId}",),
            note=note,
        )

    checks: tuple[SampleCheck, ...] = (
        rowCheck(
            "PROC-SMOKE-D1", "D1",
            f"截至 {_AS_OF}，A 组织订单 PO01 行 10（供应商甲）的净未交量与逾期状态？",
            note="交期 12-13 早于统计日 ⇒ 逾期 30 件",
        ),
        rowCheck(
            "PROC-SMOKE-D2", "D2",
            f"截至 {_AS_OF}，A 组织订单 PO01 行 20 的净未交量与逾期状态？",
            note="交期 = 统计日 ⇒ 今日不逾期",
        ),
        rowCheck(
            "PROC-SMOKE-D3", "D3",
            f"截至 {_AS_OF}，A 组织订单 PO02 行 10（供应商乙）是否结清？",
            note="净未交量 = 0 ⇒ 结清，不计逾期",
        ),
        SampleCheck(
            checkId="PROC-SMOKE-D4",
            sampleId="D4",
            question=f"截至 {_AS_OF}，A 组织缺承诺交期而无法判定逾期的订单行有几行？",
            principalAlias="role=purchaser;org=A",
            queries=(
                SampleQuery(alias="anomaly", sql=_ANOMALY_A, expected={"anomaly_rows": 1}),
                SampleQuery(
                    alias="row",
                    sql=_rowQuery("D4", orgCode="A"),
                    expected={"sample_id": "D4", "net_open": 20, "is_overdue": False, "is_closed": False},
                ),
            ),
            evidenceRefs=("PROC-D4",),
            note="缺交期 ⇒ 单列异常（既不算逾期行也不算今日不逾期）",
        ),
        SampleCheck(
            checkId="PROC-SMOKE-D5",
            sampleId="D5",
            question=f"截至 {_AS_OF}，B 组织订单 PO01 行 10 在 A 组织身份下是否可见？A 组织与全局逾期聚合各是多少？",
            principalAlias="role=purchaser;org=A",
            queries=(
                # ★ A05-C01：D5 在 A 组织谓词下 0 行（正文与证据均不可见的数据面）
                SampleQuery(alias="d5_under_org_a", sql=_D5_UNDER_ORG_A, expected={"matched_rows": 0}),
                SampleQuery(
                    alias="org_a_aggregate",
                    sql=_A_AGGREGATE,
                    expected={"overdue_rows": 2, "overdue_units": 60},
                ),
                SampleQuery(
                    alias="cross_org_aggregate",
                    sql=_ALL_AGGREGATE,
                    expected={"overdue_rows": 3, "overdue_units": 140},
                ),
                SampleQuery(
                    alias="d5_row_unfiltered",
                    sql=_rowQuery("D5"),
                    expected={
                        "sample_id": "D5",
                        "net_open": d5.netOpen,
                        "is_overdue": d5.isOverdue,
                        "is_closed": d5.closed,
                    },
                ),
            ),
            evidenceRefs=("PROC-D5",),
            note="逾期 80 件仅对 B 组织 / 跨组织权限可见；A 组织答案 0 行",
        ),
        rowCheck(
            "PROC-SMOKE-D6", "D6",
            f"截至 {_AS_OF}，A 组织订单 PO04 行 10（冲销 10 件）的净未交量与逾期状态？",
            note="收 60 冲销 10 ⇒ 净收 50 ⇒ 逾期 30 件",
        ),
        rowCheck(
            "PROC-SMOKE-D7", "D7",
            f"截至 {_AS_OF}，A 组织订单 PO05 行 10（已关闭）是否计入逾期？",
            note="已关闭排除，不计入逾期集",
        ),
    )
    return checks


SAMPLE_CHECKS: tuple[SampleCheck, ...] = _buildSampleChecks()


def evaluateObserved(
    check: SampleCheck, observedRows: dict[str, list[dict[str, Any]]]
) -> tuple[bool, dict[str, Any], str]:
    """对照检查期望与观测（首行值逐键比对；全部命中 ⇒ PASS）。

    返回 ``(是否一致, 观测摘要, 不一致说明)``。
    """
    observed: dict[str, Any] = {}
    problems: list[str] = []
    for query in check.queries:
        rows = observedRows.get(query.alias) or []
        if not rows:
            problems.append(f"{query.alias}: 空结果（期望 1 行）")
            observed[query.alias] = None
            continue
        first = rows[0]
        values: dict[str, Any] = {}
        for key, want in query.expected.items():
            got = first.get(key)
            values[key] = got
            if got != want:
                problems.append(f"{query.alias}.{key} 期望 {want!r} 实得 {got!r}")
        observed[query.alias] = values
    return (not problems), observed, "; ".join(problems)


def checksToJsonl() -> str:
    """检查定义的可读快照（归档取证用；含冻结 SQL 与期望）。"""
    payload = [
        {
            "check_id": check.checkId,
            "sample_id": check.sampleId,
            "question": check.question,
            "principal_alias": check.principalAlias,
            "evidence_refs": list(check.evidenceRefs),
            "note": check.note,
            "queries": [
                {"alias": q.alias, "sql": q.sql, "expected": q.expected}
                for q in check.queries
            ],
        }
        for check in SAMPLE_CHECKS
    ]
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
