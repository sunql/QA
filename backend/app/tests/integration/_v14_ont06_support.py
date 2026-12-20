"""ONT-06 · 采购只读演示与运营验证的共享夹具（真实 PG + 真实数据库对象）。

## 本模块提供什么

1. **D1～D7 采购联验夹具**（任务书 §4「采购联验夹具」）：
   - 固定工厂当地日期 ``2026-12-14``（按日比较；**不改生产时钟**）；
   - 原始订单行与原始收货记录（含冲销负数量）落进**真实 PostgreSQL**
     的独立 schema ``THBI``（只作可销毁测试环境里的源库替身）；
   - **独立复算** ``reconcileFixture()``：只从原始收货记录按
     (来源, 组织, 订单号, 行号) 汇总净收货，再关联订单行得出逐行真值与汇总；
     不调用任何被测查询/SQL builder（避免「用实现验证实现」）。

2. **元数据夹具**（真实 PG 行）：
   - 数据源 id=1 的 THBI Oracle 源（``table_acl_enabled=True`` /
     ``table_acl_asset_mode="asset"``）；
   - 本体类 + 已确认生效绑定（与 ``seed_procurement_bindings`` 同口径：
     只绑定工具当前消费的属性，**不含**组织/关闭/单位列 ⇒ 用于暴露绑定缺口）；
   - 业务对象目录（PO / GR / SUPPLIER / NCR；SUPPLIER 附 QUALITY 域但不授权）；
   - 三种身份：``A``（仅组织 A 行）、``A+B``（组织 A/B 行）、``none``（无采购权限）。

3. **本地 PG 源适配器**（``LocalThbiAdapter``）：
   - 业务源在生产是 Oracle THBI，本机无 Oracle 实例 ⇒ 用**真实 PG 独立 schema**
     作源库替身（只读查询，不改任何共享/业务库）；
   - 适配器执行顺序与生产 ``_OracleAdapter`` 一致：先 ``assertTablesAllowed``
     （真实用户作用域 + 资产口径守卫），再把 Oracle 方言片段确定性翻译成 PG
     后在真实 PG 只读事务里执行。
   - 替身边界：**只替换业务库连接/方言**；元数据库、权限判定、API 链路、
     真实表与真实行全部保留。

4. 证据落盘（仅当环境变量 ``V14_ONT06_EVIDENCE_DIR`` 指定时才写盘）。
"""

from __future__ import annotations

import csv
import json
import os
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.models import (
    BusinessObject,
    BusinessObjectDomain,
    DataPermissionAssetGrant,
    DataPermissionGrant,
    DataSource,
    OntologyClass,
    OntologyProperty,
    SchemaCache,
    User,
)
from app.domain.procurement_binding_models import (
    ProcurementPropertyBinding,
    ProcurementSourceBinding,
)
from app.models.rbac import Organization, Role, UserOrganization, UserRole
from app.services.data_asset_key import AssetKey, canonicalAssetKey
from app.services.ontology_binding_resolver import THBI_DATASOURCE_ID
from app.tests._pg_support import resolveTestDatabaseUrl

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

#: 与 ``seed_procurement_bindings`` 同口径的当前必需属性（**不含**组织 /
#: 关闭标记 / 单位 / 来源系统 ⇒ 这些缺口留给 T01 差异登记）。
ORDER_COLUMNS: dict[str, str] = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "PO_QTY": "PO_QTY",
    "ORDER_DATE": "ORDER_DATE",
    "SUPPLIER_CODE": "SUPPLIER_CODE",
    "PUR_SITE_CODE": "PUR_SITE_CODE",
    "EXP_RCV_DATE": "EXP_RCV_DATE",
    "ITEM_CODE": "ITEM_CODE",
}
RECEIPT_COLUMNS: dict[str, str] = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "RCV_QTY_STU": "RCV_QTY_STU",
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

#: 现有采购 SQL 查询未消费/无法从当前绑定表示的列（差异登记用）。
BINDING_GAPS = (
    {
        "gap": "ORG_KEY",
        "detail": "当前绑定（seed_procurement_bindings）未绑定组织列；"
                  "receiptAggregate 只按 PO_NO+PO_LINE_NO 汇总 ⇒ 跨组织同号"
                  "（D1 A/PO01-10 与 D5 B/PO01-10）会同键碰撞。",
        "affected": "D1/D5（A+B 范围）、C04/C10",
    },
    {
        "gap": "CLOSED_EXCLUSION",
        "detail": "当前绑定/查询未绑定或过滤关闭标记 ⇒ D7（已关闭）被计入"
                  "欠交与逾期。",
        "affected": "D7（A 范围 +20 件 / +1 行）",
    },
    {
        "gap": "NO_DATE_ANOMALY",
        "detail": "EXP_RCV_DATE 为空时 OVERDUE_DAYS 为 NULL（不计逾期），"
                  "但 summary 无「日期异常单列」计数（excludedRows 只计"
                  "欠交量 ≥1e6）。",
        "affected": "D4",
    },
    {
        "gap": "UNIT_GROUPING",
        "detail": "当前绑定无单位属性、SQL 直接对数量求和；本夹具 D1～D7 均为"
                  "「件」故不触发混单位加总，但结构上无法按单位隔离。",
        "affected": "全部样本（潜在）",
    },
    {
        "gap": "REVERSAL_REPRESENTATION",
        "detail": "冲销以负数量行进入净收货 SUM 可被表示（D6 60 + (-10) = 50 ⇒ "
                  "未交 30 与真值一致）；无需额外列，但依赖源侧冲销为负号约定。",
        "affected": "D6（可表示）",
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


# ---------------------------------------------------------------------------
# 元数据夹具
# ---------------------------------------------------------------------------


async def _dropBusinessSchema(session: AsyncSession) -> None:
    await session.rollback()
    await session.execute(text(f"DROP SCHEMA IF EXISTS {BUSINESS_SCHEMA.lower()} CASCADE"))
    await session.commit()


async def _createBusinessSchema(session: AsyncSession) -> None:
    await _dropBusinessSchema(session)
    await session.execute(text(f"CREATE SCHEMA {BUSINESS_SCHEMA.lower()}"))
    await session.execute(
        text(
            f"CREATE TABLE {BUSINESS_SCHEMA}.{ORDER_TABLE} ("
            "po_no text, po_line_no text, item_code text, supplier_code text, "
            "po_qty integer, order_date date, exp_rcv_date date, "
            "pur_site_code text, org_code text, source_system text, "
            "order_status text, unit text)"
        )
    )
    await session.execute(
        text(
            f"CREATE TABLE {BUSINESS_SCHEMA}.{RECEIPT_TABLE} ("
            "po_no text, po_line_no text, item_code text, rcv_qty_stu integer, "
            "rcv_date date, org_code text, source_system text, is_reversal boolean)"
        )
    )
    await session.execute(
        text(
            f"CREATE TABLE {BUSINESS_SCHEMA}.{FACILITY_TABLE} ("
            "fcy_0 text, fcynam_0 text)"
        )
    )
    await session.execute(
        text(
            f"CREATE TABLE {BUSINESS_SCHEMA}.{SUPPLIER_TABLE} ("
            "bpsnum_0 text, bpsnam_0 text)"
        )
    )
    await session.commit()

    orderInsert = text(
        f"INSERT INTO {BUSINESS_SCHEMA}.{ORDER_TABLE} ("
        "po_no, po_line_no, item_code, supplier_code, po_qty, order_date, "
        "exp_rcv_date, pur_site_code, org_code, source_system, order_status, unit"
        ") VALUES (:poNo, :poLine, :itemCode, :supplierCode, :orderQty, :orderDate, "
        ":expDate, :siteCode, :org, :sourceSystem, :orderStatus, :unit)"
    )
    for order in RAW_ORDERS:
        await session.execute(
            orderInsert,
            {
                "poNo": order["poNo"],
                "poLine": str(order["poLine"]),
                "itemCode": order["itemCode"],
                "supplierCode": order["supplierCode"],
                "orderQty": int(order["orderQty"]),
                "orderDate": date.fromisoformat(order["orderDate"]),
                "expDate": (
                    date.fromisoformat(order["expDate"]) if order["expDate"] else None
                ),
                "siteCode": order["siteCode"],
                "org": order["org"],
                "sourceSystem": order["sourceSystem"],
                "orderStatus": order["orderStatus"],
                "unit": order["unit"],
            },
        )
    receiptInsert = text(
        f"INSERT INTO {BUSINESS_SCHEMA}.{RECEIPT_TABLE} ("
        "po_no, po_line_no, item_code, rcv_qty_stu, rcv_date, org_code, "
        "source_system, is_reversal) VALUES (:poNo, :poLine, :itemCode, :qty, "
        ":rcvDate, :org, :sourceSystem, :isReversal)"
    )
    for receipt in RAW_RECEIPTS:
        await session.execute(
            receiptInsert,
            {
                "poNo": receipt["poNo"],
                "poLine": str(receipt["poLine"]),
                "itemCode": "MAT-R",
                "qty": int(receipt["qty"]),
                "rcvDate": date.fromisoformat(receipt["rcvDate"]),
                "org": receipt["org"],
                "sourceSystem": receipt["sourceSystem"],
                "isReversal": bool(receipt["isReversal"]),
            },
        )
    await session.execute(
        text(
            f"INSERT INTO {BUSINESS_SCHEMA}.{FACILITY_TABLE} VALUES "
            "('SITE_A','工厂A'), ('SITE_B','工厂B')"
        )
    )
    await session.commit()


async def _seedClassAndBinding(
    session: AsyncSession,
    *,
    className: str,
    sourceTable: str,
    propertyColumns: dict[str, str],
    needBinding: bool = True,
) -> OntologyClass:
    """建本体类（+ 属性 + 已确认生效绑定），类 ``source_table`` 指向 THBI 物理表。"""
    existing = (
        await session.execute(
            select(OntologyClass).where(OntologyClass.class_name == className)
        )
    ).scalars().first()
    if existing is None:
        cls = OntologyClass(
            class_name=className,
            source_table=f"{BUSINESS_SCHEMA}.{sourceTable}",
            version=1,
            created_by="ont06-fixture",
        )
        session.add(cls)
        await session.flush()
    else:
        cls = existing
        cls.source_table = f"{BUSINESS_SCHEMA}.{sourceTable}"
        await session.flush()

    if not needBinding:
        await session.commit()
        return cls

    props: dict[str, Any] = {}
    for propName in propertyColumns:
        prop = (
            await session.execute(
                select(OntologyProperty).where(
                    OntologyProperty.class_id == cls.id,
                    OntologyProperty.property_name == propName,
                )
            )
        ).scalars().first()
        if prop is None:
            prop = OntologyProperty(
                class_id=cls.id,
                property_name=propName,
                data_type="string",
                is_primary_key=False,
                is_foreign_key=False,
                source_column=propertyColumns[propName],
            )
            session.add(prop)
            await session.flush()
        props[propName] = prop

    source = ProcurementSourceBinding(
        class_id=cls.id,
        datasource_id=THBI_DATASOURCE_ID,
        schema_name=BUSINESS_SCHEMA,
        source_table=sourceTable,
        binding_role="BASE",
        is_candidate=False,
        confirmed_by="ont06-fixture",
        confirmed_time=datetime.now(UTC),
    )
    session.add(source)
    await session.flush()
    for prop in props.values():
        session.add(
            ProcurementPropertyBinding(
                source_binding_id=source.id,
                property_id=prop.id,
                source_column=propertyColumns[prop.property_name],
                key_ordinal=None,
                is_candidate=False,
                confirmed_by="ont06-fixture",
                confirmed_time=datetime.now(UTC),
            )
        )
    await session.commit()
    await session.refresh(cls)
    return cls


async def _mkUser(
    session: AsyncSession,
    *,
    username: str,
    roleCode: str,
    orgCodes: tuple[str, ...],
) -> User:
    user = User(
        username=username,
        display_name=username,
        enabled=True,
        must_change_password=False,
    )
    session.add(user)
    await session.flush()
    role = (
        await session.execute(select(Role).where(Role.code == roleCode))
    ).scalars().first()
    if role is None:
        role = Role(code=roleCode, name=roleCode)
        session.add(role)
        await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))
    for orgCode in orgCodes:
        org = (
            await session.execute(
                select(Organization).where(Organization.code == orgCode)
            )
        ).scalars().first()
        if org is None:
            org = Organization(code=orgCode, name=orgCode)
            session.add(org)
            await session.flush()
        session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    await session.commit()
    await session.refresh(user)
    return user


def _assetKey(
    *,
    datasourceId: int,
    database: str,
    owner: str,
    name: str,
) -> str:
    return canonicalAssetKey(
        AssetKey(
            datasourceId=datasourceId,
            database=database,
            owner=owner,
            objectType="UNKNOWN",
            name=name,
        )
    )


@dataclass
class Ont06World:
    """隔离副本世界（真实 PG 行 + 本地源库替身）。"""

    adapter: LocalThbiAdapter
    datasourceId: int
    users: dict[str, User]
    truth: dict[str, Any]
    orderAssetKey: str
    receiptAssetKey: str
    facilityAssetKey: str


async def seedOnt06World(
    session: AsyncSession,
    *,
    keepGrants: bool = True,
) -> Ont06World:
    """装载 D1～D7 到真实 PG 源库 + 元数据夹具（三种身份）。"""
    from app.services.business_object_registry import businessObjectRegistry

    urlString = resolveTestDatabaseUrl()

    await _createBusinessSchema(session)

    # 数据源 id 必须 = 1（ontology_binding_resolver 硬闸）。
    dataSource = DataSource(
        name="THBI Oracle",
        type=DataSourceType.ORACLE,
        host="oracle-thbi.internal",
        port=1521,
        database_name="THBI",
        username="THBI",
        password_encrypted="encrypted-placeholder",
        is_active=True,
        oracle_version="19c",
        table_acl_enabled=True,
        table_acl_asset_mode="asset",
    )
    session.add(dataSource)
    await session.flush()
    assert dataSource.id == THBI_DATASOURCE_ID
    await session.commit()

    session.add(
        SchemaCache(
            datasource_id=dataSource.id,
            schema_name=BUSINESS_SCHEMA,
            schema_data=[
                {
                    "table_name": ORDER_TABLE,
                    "owner": BUSINESS_SCHEMA,
                    "columns": [{"column_name": c} for c in ORDER_COLUMNS],
                },
                {
                    "table_name": RECEIPT_TABLE,
                    "owner": BUSINESS_SCHEMA,
                    "columns": [{"column_name": c} for c in RECEIPT_COLUMNS],
                },
                {
                    "table_name": FACILITY_TABLE,
                    "owner": BUSINESS_SCHEMA,
                    "columns": [{"column_name": c} for c in FACILITY_COLUMNS],
                },
                {
                    "table_name": SUPPLIER_TABLE,
                    "owner": BUSINESS_SCHEMA,
                    "columns": [{"column_name": "BPSNUM_0"}, {"column_name": "BPSNAM_0"}],
                },
            ],
            schema_version="v-ont06",
        )
    )
    await session.commit()

    orderClass = await _seedClassAndBinding(
        session,
        className=ORDER_TABLE,
        sourceTable=ORDER_TABLE,
        propertyColumns=ORDER_COLUMNS,
    )
    receiptClass = await _seedClassAndBinding(
        session,
        className=RECEIPT_TABLE,
        sourceTable=RECEIPT_TABLE,
        propertyColumns=RECEIPT_COLUMNS,
    )
    await _seedClassAndBinding(
        session,
        className=FACILITY_TABLE,
        sourceTable=FACILITY_TABLE,
        propertyColumns=FACILITY_COLUMNS,
    )
    supplierClass = await _seedClassAndBinding(
        session,
        className="ThbiDimSupplier",
        sourceTable=SUPPLIER_TABLE,
        propertyColumns={"BPSNUM_0": "BPSNUM_0", "BPSNAM_0": "BPSNAM_0"},
        needBinding=False,
    )

    # 目录：清掉 conftest 默认 BO，换成夹具对象。
    await session.execute(delete(BusinessObjectDomain))
    await session.execute(delete(BusinessObject))
    objects = (
        ("PO", "采购订单", "PROCUREMENT", orderClass, "DWD_PURCHASE_ORDER_DTL", ()),
        ("GR", "到货", "PROCUREMENT", receiptClass, "DWD_GOODS_RECEIPT_DTL", ()),
        (
            "SUPPLIER", "供应商", "PROCUREMENT", supplierClass,
            "ThbiDimSupplier", ("QUALITY",),
        ),
        ("NCR", "质量异常", "QUALITY", None, None, ()),
    )
    for code, name, domainId, cls, graphLabel, attached in objects:
        session.add(
            BusinessObject(
                code=code,
                name=name,
                header_class_id=cls.id if cls is not None else None,
                primary_domain_id=domainId,
                graph_label=graphLabel,
            )
        )
        await session.flush()
        for domainCode in attached:
            session.add(
                BusinessObjectDomain(bo_code=code, domain_id=domainCode)
            )
    await session.commit()
    businessObjectRegistry.invalidate()
    await businessObjectRegistry.warmUp(session)

    # 三种身份（真实 DB 账号 + 组织归属 + 行/表授权）。
    userA = await _mkUser(
        session, username=USER_A, roleCode="procurement_buyer_a", orgCodes=(ORG_A,)
    )
    userAB = await _mkUser(
        session,
        username=USER_AB,
        roleCode="procurement_buyer_ab",
        orgCodes=(ORG_A, ORG_B),
    )
    userNone = await _mkUser(
        session, username=USER_NONE, roleCode="viewer", orgCodes=()
    )

    orderAssetKey = _assetKey(
        datasourceId=dataSource.id,
        database="THBI",
        owner=BUSINESS_SCHEMA,
        name=ORDER_TABLE,
    )
    receiptAssetKey = _assetKey(
        datasourceId=dataSource.id,
        database="THBI",
        owner=BUSINESS_SCHEMA,
        name=RECEIPT_TABLE,
    )
    facilityAssetKey = _assetKey(
        datasourceId=dataSource.id,
        database="THBI",
        owner=BUSINESS_SCHEMA,
        name=FACILITY_TABLE,
    )

    def _addGrant(
        *,
        user: User,
        assetKey: str,
        tableName: str,
        rowPredicate: dict[str, Any],
    ) -> None:
        session.add(
            DataPermissionAssetGrant(
                subject_type=GrantSubjectType.USER.value,
                subject_id=user.id,
                datasource_id=dataSource.id,
                asset_key=assetKey,
                object_type="UNKNOWN",
                owner_name=BUSINESS_SCHEMA,
                object_name=tableName,
                row_predicate=rowPredicate,
            )
        )
        session.add(
            DataPermissionGrant(
                subject_type=GrantSubjectType.USER.value,
                subject_id=user.id,
                datasource_id=dataSource.id,
                table_name=tableName,
            )
        )

    if keepGrants:
        for user, operator, values in (
            (userA, "EQ", [ORG_A]),
            (userAB, "IN", [ORG_A, ORG_B]),
        ):
            predicate = {
                "column": "ORG_CODE",
                "operator": operator,
                "values": values,
                "source": "LITERAL",
            }
            _addGrant(
                user=user,
                assetKey=orderAssetKey,
                tableName=ORDER_TABLE,
                rowPredicate=predicate,
            )
            _addGrant(
                user=user,
                assetKey=receiptAssetKey,
                tableName=RECEIPT_TABLE,
                rowPredicate=predicate,
            )
            facilityPredicate = {
                "column": "FCY_0",
                "operator": operator,
                "values": ["SITE_A"] if operator == "EQ" else ["SITE_A", "SITE_B"],
                "source": "LITERAL",
            }
            _addGrant(
                user=user,
                assetKey=facilityAssetKey,
                tableName=FACILITY_TABLE,
                rowPredicate=facilityPredicate,
            )
        await session.commit()

    adapter = LocalThbiAdapter(datasourceId=dataSource.id, url=urlString)
    return Ont06World(
        adapter=adapter,
        datasourceId=dataSource.id,
        users={"A": userA, "A+B": userAB, "none": userNone},
        truth=reconcileFixture(),
        orderAssetKey=orderAssetKey,
        receiptAssetKey=receiptAssetKey,
        facilityAssetKey=facilityAssetKey,
    )


async def revokeOrgB(session: AsyncSession, world: Ont06World) -> int:
    """撤销 ``A+B`` 身份对组织 B 的访问（资产行谓词收窄到 A）+ 权威版本递增。

    模拟真实授权写事务：更新 ``data_permission_asset_grant`` 行谓词 →
    ``bumpPolicyVersion`` → commit → 清本进程授权缓存。
    返回新的统一策略版本号。
    """
    from app.services.data_permission_service import getDataPermissionService
    from app.services.policy_version_service import bumpPolicyVersion

    userAB = world.users["A+B"]
    rows = (
        await session.execute(
            select(DataPermissionAssetGrant).where(
                DataPermissionAssetGrant.subject_id == userAB.id,
                DataPermissionAssetGrant.datasource_id == world.datasourceId,
            )
        )
    ).scalars().all()
    for row in rows:
        predicate = dict(row.row_predicate or {})
        if predicate.get("operator") == "IN":
            predicate = {
                **predicate,
                "operator": "EQ",
                "values": [ORG_A],
            }
        elif predicate.get("column") == "FCY_0":
            predicate = {**predicate, "values": ["SITE_A"]}
        row.row_predicate = predicate
    await session.flush()
    newVersion = await bumpPolicyVersion(
        session, datasourceIds=(world.datasourceId,), reason="ont06:revoke-b"
    )
    await session.commit()
    getDataPermissionService().clearCache()
    return int(newVersion)


async def cleanupOnt06World(session: AsyncSession) -> None:
    """清理隔离源库 schema（元数据由每用例 TRUNCATE 清理）。"""
    await _dropBusinessSchema(session)


def installLocalAdapter(monkeypatch: Any, world: Ont06World) -> None:
    """把业务库 adapter 替换为本地 PG 替身（仍经过真实执行层守卫）。"""

    def _getAdapter(datasourceId: int, ds: Any) -> Any:
        if datasourceId == world.datasourceId:
            return world.adapter
        raise AssertionError(f"ONT-06 夹具不应访问其它数据源：{datasourceId}")

    monkeypatch.setattr(
        "app.infrastructure.business_db_pool.get_adapter", _getAdapter
    )


__all__ = [
    "BINDING_GAPS",
    "EXPECTED_OVERDUE",
    "FACTORY_TIMEZONE",
    "FIXED_TODAY",
    "FIXED_TODAY_ISO",
    "IDENTITY_HEADERS",
    "LocalThbiAdapter",
    "Ont06World",
    "RAW_ORDERS",
    "RAW_RECEIPTS",
    "cleanupOnt06World",
    "evidenceDir",
    "installFixedToday",
    "installLocalAdapter",
    "oracleToPostgres",
    "reconcileFixture",
    "revokeOrgB",
    "seedOnt06World",
    "writeEvidenceCsv",
    "writeEvidenceJson",
]
