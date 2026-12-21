"""ONT-06 · D1–D7 固定夹具、独立复算、证据落盘与本地源库替身。

本模块不触元数据库（只做纯计算 + 证据落盘 + 本地 PG 只读替身）。
元数据夹具与水合入口见 ``_v14_ont06_support.py``。
"""

from __future__ import annotations

import csv
import json
import os
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

#: 证据落盘目录（未设置 ⇒ 不落盘，测试只做断言）。
EVIDENCE_DIR_ENV = "V14_ONT06_EVIDENCE_DIR"

#: 固定工厂当地日期（按日比较；不改生产时钟）。
FIXED_TODAY_ISO = "2026-12-14"
FIXED_TODAY = date(2026, 12, 14)
FACTORY_TIMEZONE = "Asia/Shanghai（工厂当地日期，按日比较）"

ORG_A = "A"
ORG_B = "B"

#: 业务表（真实 PG schema ``THBI``；物理表/列只来自绑定）。
BUSINESS_SCHEMA = "THBI"
ORDER_TABLE = "DWD_PURCHASE_ORDER_DTL"
RECEIPT_TABLE = "DWD_GOODS_RECEIPT_DTL"
FACILITY_TABLE = "DIM_FACILITY"
SUPPLIER_TABLE = "DIM_SUPPLIER"

#: 与 ``seed_procurement_bindings`` 同口径的订单/收货绑定属性（含修复后的
#: 组织键 / 关闭状态 / 来源系统键；**单位键也已绑定** —— V1.4 缺口修复线 2
#: 关闭 ``UNIT_GROUPING``：不同单位不直接加总 ⇒ 查询层必须能拿到逐行单位）。
#:
#: ``UNIT`` 是**单位属性**：物理表本来就有 ``unit`` 列（见 ``_v14_ont06_support``），
#: 此前只是**没绑** ⇒ 汇总无法按单位隔离。
ORDER_COLUMNS: dict[str, str] = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "PO_QTY": "PO_QTY",
    "ORDER_DATE": "ORDER_DATE",
    "SUPPLIER_CODE": "SUPPLIER_CODE",
    "PUR_SITE_CODE": "PUR_SITE_CODE",
    "EXP_RCV_DATE": "EXP_RCV_DATE",
    "ITEM_CODE": "ITEM_CODE",
    "ORG_CODE": "ORG_CODE",
    "SOURCE_SYSTEM": "SOURCE_SYSTEM",
    "ORDER_STATUS": "ORDER_STATUS",
    "UNIT": "UNIT",
}
RECEIPT_COLUMNS: dict[str, str] = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "RCV_QTY_STU": "RCV_QTY_STU",
    "ORG_CODE": "ORG_CODE",
    "SOURCE_SYSTEM": "SOURCE_SYSTEM",
    "RCV_DATE": "RCV_DATE",
}
FACILITY_COLUMNS: dict[str, str] = {"FCY_0": "FCY_0", "FCYNAM_0": "FCYNAM_0"}

#: 三种身份（用户名；DB 账号真实存在，stub 头按用户名解析 DB 角色）。
USER_A = "ont06-a"
USER_AB = "ont06-ab"
USER_NONE = "ont06-none"
IDENTITY_HEADERS: dict[str, dict[str, str]] = {
    "A": {"X-User-Id": USER_A, "X-User-Roles": "procurement_buyer_a"},
    "A+B": {"X-User-Id": USER_AB, "X-User-Roles": "procurement_buyer_ab"},
    "none": {"X-User-Id": USER_NONE, "X-User-Roles": "viewer"},
}

# ---------------------------------------------------------------------------
# D1～D7 原始数据（任务书 §4 逐字映射；**外挂**来源/组织/关闭/单位列）
# ---------------------------------------------------------------------------

RAW_ORDERS: tuple[dict[str, Any], ...] = (
    {
        "sample": "D1", "sourceSystem": "ERP", "org": ORG_A,
        "poNo": "PO01", "poLine": "10", "supplierCode": "甲",
        "expDate": "2026-12-13", "orderQty": 100, "orderDate": "2026-12-01",
        "itemCode": "MAT-D1", "unit": "件", "orderStatus": "OPEN",
        "siteCode": "SITE_A",
    },
    {
        "sample": "D2", "sourceSystem": "ERP", "org": ORG_A,
        "poNo": "PO01", "poLine": "20", "supplierCode": "甲",
        "expDate": "2026-12-14", "orderQty": 50, "orderDate": "2026-12-01",
        "itemCode": "MAT-D2", "unit": "件", "orderStatus": "OPEN",
        "siteCode": "SITE_A",
    },
    {
        "sample": "D3", "sourceSystem": "ERP", "org": ORG_A,
        "poNo": "PO02", "poLine": "10", "supplierCode": "乙",
        "expDate": "2026-12-12", "orderQty": 60, "orderDate": "2026-12-01",
        "itemCode": "MAT-D3", "unit": "件", "orderStatus": "OPEN",
        "siteCode": "SITE_A",
    },
    {
        "sample": "D4", "sourceSystem": "ERP", "org": ORG_A,
        "poNo": "PO03", "poLine": "10", "supplierCode": "乙",
        "expDate": None, "orderQty": 20, "orderDate": "2026-12-01",
        "itemCode": "MAT-D4", "unit": "件", "orderStatus": "OPEN",
        "siteCode": "SITE_A",
    },
    {
        "sample": "D5", "sourceSystem": "ERP", "org": ORG_B,
        "poNo": "PO01", "poLine": "10", "supplierCode": "甲",
        "expDate": "2026-12-12", "orderQty": 100, "orderDate": "2026-12-01",
        "itemCode": "MAT-D5", "unit": "件", "orderStatus": "OPEN",
        "siteCode": "SITE_B",
    },
    {
        "sample": "D6", "sourceSystem": "ERP", "org": ORG_A,
        "poNo": "PO04", "poLine": "10", "supplierCode": "乙",
        "expDate": "2026-12-11", "orderQty": 80, "orderDate": "2026-12-01",
        "itemCode": "MAT-D6", "unit": "件", "orderStatus": "OPEN",
        "siteCode": "SITE_A",
    },
    {
        "sample": "D7", "sourceSystem": "ERP", "org": ORG_A,
        "poNo": "PO05", "poLine": "10", "supplierCode": "乙",
        "expDate": "2026-12-10", "orderQty": 20, "orderDate": "2026-12-01",
        "itemCode": "MAT-D7", "unit": "件", "orderStatus": "CLOSED",
        "siteCode": "SITE_A",
    },
)

RAW_RECEIPTS: tuple[dict[str, Any], ...] = (
    {"sample": "D1", "sourceSystem": "ERP", "org": ORG_A,
     "poNo": "PO01", "poLine": "10", "qty": 40, "rcvDate": "2026-12-02",
     "isReversal": False},
    {"sample": "D1", "sourceSystem": "ERP", "org": ORG_A,
     "poNo": "PO01", "poLine": "10", "qty": 30, "rcvDate": "2026-12-04",
     "isReversal": False},
    {"sample": "D2", "sourceSystem": "ERP", "org": ORG_A,
     "poNo": "PO01", "poLine": "20", "qty": 10, "rcvDate": "2026-12-05",
     "isReversal": False},
    {"sample": "D3", "sourceSystem": "ERP", "org": ORG_A,
     "poNo": "PO02", "poLine": "10", "qty": 60, "rcvDate": "2026-12-06",
     "isReversal": False},
    {"sample": "D5", "sourceSystem": "ERP", "org": ORG_B,
     "poNo": "PO01", "poLine": "10", "qty": 20, "rcvDate": "2026-12-03",
     "isReversal": False},
    {"sample": "D6", "sourceSystem": "ERP", "org": ORG_A,
     "poNo": "PO04", "poLine": "10", "qty": 60, "rcvDate": "2026-12-02",
     "isReversal": False},
    {"sample": "D6", "sourceSystem": "ERP", "org": ORG_A,
     "poNo": "PO04", "poLine": "10", "qty": -10, "rcvDate": "2026-12-03",
     "isReversal": True},
)

#: 期望核对结果（任务书原文）。
EXPECTED_OVERDUE = {
    "A": {"lines": 2, "qty": 60, "samples": ("D1", "D6")},
    "A+supplier甲": {"lines": 1, "qty": 30, "samples": ("D1",)},
    "A+B": {"lines": 3, "qty": 140, "samples": ("D1", "D5", "D6")},
}

#: 剩余未关闭的绑定/口径缺口（**本批全部关闭** ⇒ 空表；已关闭缺口见
#: ``RESOLVED_GAPS`` 留痕）。
#:
#: ⚠️ 关闭信息一律**追加**到 ``RESOLVED_GAPS``（保留原始登记编号与原文），
#: 不改写历史描述 ⇒ 差异台账既不丢历史，也不谎报未关闭。
BINDING_GAPS: tuple[dict[str, str], ...] = ()

#: 已关闭的绑定/口径缺口（保留编号以便追溯到原登记）。
#:
#: ORG_KEY / CLOSED_EXCLUSION / NO_DATE_ANOMALY / REVERSAL_REPRESENTATION 由
#: **ONT-06 缺口修复线 1**（#269）关闭；UNIT_GROUPING 由 **V1.4 缺口修复线 2**
#: （本包）关闭。
RESOLVED_GAPS = (
    {
        "gap": "ORG_KEY",
        "detail": "已绑定 ORG_CODE 并在收货聚合/JOIN 中按 来源→组织→订单号→"
                  "行号分组；跨组织同号不再碰撞。",
        "affected": "D1/D5（A+B 范围）、C04/C10",
    },
    {
        "gap": "CLOSED_EXCLUSION",
        "detail": "已绑定 ORDER_STATUS 并排除 CLOSED/CANCELLED/VOID 等关闭态。",
        "affected": "D7（A 范围）",
    },
    {
        "gap": "NO_DATE_ANOMALY",
        "detail": "无承诺到货日期行在 summary.missingDateLines/missingDateQty "
                  "与 missingDateRows 单列（不计逾期）。",
        "affected": "D4",
    },
    {
        "gap": "REVERSAL_REPRESENTATION",
        "detail": "冲销以负数量行进入净收货 SUM 自然扣减（D6 60 + (-10) = 50 ⇒ "
                  "未交 30），未交量下限 0。",
        "affected": "D6（可表示）",
    },
    {
        "gap": "UNIT_GROUPING",
        "detail": "当前绑定无单位属性、SQL 直接对数量求和；本夹具 D1～D7 均为"
                  "「件」故不触发混单位加总，但结构上无法按单位隔离。",
        "affected": "全部样本（潜在）",
        "closedBy": "2026-12-20-v14-gapfix2",
        "closedNote": "绑定可承载单位属性（本体属性 → 物理列，无须新表）："
                      "缺单位属性 ⇒ fail-closed（422 BINDING_MISSING_UNIT）；"
                      "单位不一致 ⇒ 按单位分组、不跨单位求和；一致 ⇒ 汇总。",
    },
)


# ---------------------------------------------------------------------------
# 证据落盘
# ---------------------------------------------------------------------------


def evidenceDir() -> Path | None:
    raw = os.environ.get(EVIDENCE_DIR_ENV, "").strip()
    if not raw:
        return None
    path = Path(raw)
    path.mkdir(parents=True, exist_ok=True)
    return path


def writeEvidenceJson(name: str, payload: Any) -> Path | None:
    directory = evidenceDir()
    if directory is None:
        return None
    target = directory / name
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return target


def writeEvidenceCsv(
    name: str, header: list[str], rows: list[list[Any]]
) -> Path | None:
    directory = evidenceDir()
    if directory is None:
        return None
    target = directory / name
    with target.open("w", encoding="utf-8", newline="") as handle:
        # lineterminator="\n"：默认 "\r\n" 会被 git diff --check 判成行尾空白。
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)
    return target


# ---------------------------------------------------------------------------
# 独立复算（只吃原始收货记录 / 订单行；不调用被测实现）
# ---------------------------------------------------------------------------


def reconcileFixture(
    orders: tuple[dict[str, Any], ...] = RAW_ORDERS,
    receipts: tuple[dict[str, Any], ...] = RAW_RECEIPTS,
    today: date = FIXED_TODAY,
) -> dict[str, Any]:
    """从原始记录独立复算 D1～D7 的逐行真值与汇总。

    口径（任务书原文）：
    - 净收货先按 (来源, 组织, 订单号, 行号) 汇总（冲销为负数量，自然扣减）；
    - 未交 = max(订单数量 - 净收货, 0)；
    - 承诺日期早于当天且未交 > 0 才算逾期；
    - 无日期单列异常（不计逾期）；关闭行排除；
    - 不同单位不直接加总（夹具全部为「件」；按单位分组汇报）。
    """
    netReceived: dict[tuple[str, str, str, str], int] = defaultdict(int)
    for receipt in receipts:
        key = (
            str(receipt["sourceSystem"]),
            str(receipt["org"]),
            str(receipt["poNo"]),
            str(receipt["poLine"]),
        )
        netReceived[key] += int(receipt["qty"])

    lines: list[dict[str, Any]] = []
    for order in orders:
        key = (
            str(order["sourceSystem"]),
            str(order["org"]),
            str(order["poNo"]),
            str(order["poLine"]),
        )
        received = netReceived.get(key, 0)
        openQty = max(int(order["orderQty"]) - received, 0)
        expRaw = order.get("expDate")
        expDate = date.fromisoformat(expRaw) if expRaw else None
        closed = str(order.get("orderStatus", "OPEN")).upper() in {
            "CLOSED", "CANCELLED", "VOID",
        }
        if closed:
            state = "EXCLUDED_CLOSED"
            isOverdue = False
            overdueDays: int | None = None
        elif expDate is None:
            state = "ANOMALY_NO_DATE"
            isOverdue = False
            overdueDays = None
        else:
            overdueDays = (today - expDate).days
            isOverdue = expDate < today and openQty > 0
            state = "OVERDUE" if isOverdue else ("OPEN" if openQty > 0 else "SETTLED")
        lines.append(
            {
                "sample": order["sample"],
                "sourceSystem": order["sourceSystem"],
                "org": order["org"],
                "poNo": order["poNo"],
                "poLine": str(order["poLine"]),
                "supplierCode": order["supplierCode"],
                "expectedDate": expRaw,
                "orderQty": int(order["orderQty"]),
                "netReceived": received,
                "openQty": openQty,
                "unit": order.get("unit", ""),
                "orderStatus": order.get("orderStatus", "OPEN"),
                "overdueDays": overdueDays,
                "state": state,
                "isOverdue": isOverdue,
            }
        )

    def _overdueAgg(
        predicate: Any,
    ) -> dict[str, Any]:
        picked = [line for line in lines if line["isOverdue"] and predicate(line)]
        return {
            "lines": len(picked),
            "qty": sum(line["openQty"] for line in picked),
            "samples": [line["sample"] for line in picked],
            "units": sorted({line["unit"] for line in picked}),
        }

    return {
        "today": today.isoformat(),
        "timezone": FACTORY_TIMEZONE,
        "lines": lines,
        "aggregates": {
            "A": _overdueAgg(lambda line: line["org"] == ORG_A),
            "A+supplier甲": _overdueAgg(
                lambda line: line["org"] == ORG_A and line["supplierCode"] == "甲"
            ),
            "A+B": _overdueAgg(lambda line: line["org"] in (ORG_A, ORG_B)),
        },
        "excludedClosed": [
            line["sample"] for line in lines if line["state"] == "EXCLUDED_CLOSED"
        ],
        "anomaliesNoDate": [
            line["sample"] for line in lines if line["state"] == "ANOMALY_NO_DATE"
        ],
        "settled": [line["sample"] for line in lines if line["state"] == "SETTLED"],
        "bindingGaps": list(BINDING_GAPS),
        "resolvedGaps": list(RESOLVED_GAPS),
    }


# ---------------------------------------------------------------------------
# 固定时钟（只改测试进程内模块引用；**不改生产时钟**）
# ---------------------------------------------------------------------------


class FixedDate(date):
    """``date.today()`` 固定为 2026-12-14（其余行为与原 date 一致）。"""

    @classmethod
    def today(cls) -> FixedDate:
        return cls(FIXED_TODAY.year, FIXED_TODAY.month, FIXED_TODAY.day)


def installFixedToday(monkeypatch: Any) -> None:
    """把采购查询模块里的 ``date`` 换成固定日期类（测试进程内）。"""
    from app.api.v1 import procurement_analytics
    from app.services import pending_delivery_query

    monkeypatch.setattr(pending_delivery_query, "date", FixedDate)
    monkeypatch.setattr(procurement_analytics, "date", FixedDate)
    monkeypatch.setattr(procurement_analytics, "_today", lambda: FIXED_TODAY)


# ---------------------------------------------------------------------------
# Oracle → PG 方言翻译（仅测试替身；只覆盖当前 SQL builder 的差异片段）
# ---------------------------------------------------------------------------

_TO_DATE_RE = re.compile(
    r"\bTO_DATE\(\s*'([0-9]{4}-[0-9]{2}-[0-9]{2})'\s*,\s*'[^']+'\s*\)",
    re.IGNORECASE,
)
_TRUNC_DD_RE = re.compile(
    r"\bTRUNC\(\s*(.+?)\s*,\s*'DD'\s*\)",
    re.IGNORECASE,
)
_TRUNC_RE = re.compile(
    r"\bTRUNC\(\s*(DATE\s*'[^']+'|[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*)\s*\)",
    re.IGNORECASE,
)
_FETCH_RE = re.compile(
    r"FETCH FIRST\s+(\d+)\s+ROWS ONLY(?:\s+OFFSET\s+(\d+))?",
    re.IGNORECASE,
)


def oracleToPostgres(sql: str) -> str:
    """把采购 SQL builder / sqlglot 重生成的 Oracle 片段确定性翻译成 PostgreSQL。"""
    translated = re.sub(r"\bNVL\(", "COALESCE(", sql)
    # sqlglot 重生成 Oracle SQL 时把 DATE '...' 写成 TO_DATE('...', 'YYYY-MM-DD')
    translated = _TO_DATE_RE.sub(r"CAST('\1' AS DATE)", translated)
    translated = _TRUNC_DD_RE.sub(r"CAST(\1 AS DATE)", translated)
    translated = _TRUNC_RE.sub(r"CAST(\1 AS DATE)", translated)

    def _limit(match: re.Match[str]) -> str:
        base = f"LIMIT {match.group(1)}"
        offset = match.group(2)
        return f"{base} OFFSET {offset}" if offset else base

    return _FETCH_RE.sub(_limit, translated)


class LocalThbiAdapter:
    """本地 PG 源库替身：**先过真实执行层守卫**，再在真实 PG 只读事务执行。"""

    dialect = "oracle"

    def __init__(self, datasourceId: int, url: str) -> None:
        self.datasourceId = datasourceId
        self._url = url
        self.originalSqls: list[str] = []
        self.translatedSqls: list[str] = []

    async def execute_read_only(
        self, sql: str, *, maxRows: int | None = None
    ) -> list[dict[str, Any]]:
        from app.services.data_access_guard import assertTablesAllowed

        self.originalSqls.append(sql)
        authorized = await assertTablesAllowed(
            session=None, datasourceId=self.datasourceId, sql=sql
        )
        translated = oracleToPostgres(authorized.sql)
        self.translatedSqls.append(translated)
        engine = create_async_engine(self._url, pool_size=1, max_overflow=0)
        try:
            async with engine.connect() as conn:  # noqa: SIM117
                async with conn.begin():
                    await conn.execute(text("SET TRANSACTION READ ONLY"))
                    result = await conn.execute(text(translated))
                    rows = [dict(row) for row in result.mappings().all()]
        finally:
            await engine.dispose()
        if maxRows is not None and maxRows > 0:
            rows = rows[:maxRows]
        return rows
