"""待到货 / 逾期未到（`pending_delivery_query`，2026-11-25 迁本体 + THBI）。

口径（与到货跟踪同一套，spec 4.1 / 4.2）
----------------------------------------
    已收量（行级）  RECEIVED = SUM(<RCV_QTY_STU>)   -- 收货类按 PO_NO+PO_LINE_NO 聚合
    行级欠交量      OPEN_QTY = <PO_QTY> - RECEIVED
    逾期天数        今天 - <EXP_RCV_DATE>（> 0 即逾期）
    脏数据          行级 OPEN_QTY >= 1e6 ⇒ 源侧录入错误行：统计里剔除，
                    只在 EXCLUDED_ROWS 显式计数（明细仍保留供人核查）

硬规则
------
- 一切对象出自 THBI（`datasource_id=1` + `schema_name=THBI`），由绑定解析保证；
  `datasourceId` **不是**工具参数（调用方给了即 fail-closed）；
- 物理表名 / 列名只来自本体绑定解析（`ResolvedBinding`），**不进代码常量**；
- 供应商名 / 物料名走 MDM（`entity_mapping`），**不 JOIN 数仓字典**；
- 失败一律显式抛出，不静默回退（绑定缺失 `BindingResolutionError`，
  参数/名称无法解析 `ValidationError`）。

本模块从 `agent_tools_procurement` 拆出（文件规模治理）：SQL builder 是纯函数，
handler 是装配层；`agent_tools_procurement` 保留同名 re-export，既有导入路径不变。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ValidationError
from app.services.agent_tool_types import AgentToolContext, ToolResult
from app.services.entity_mapping_names import loadMdmNames
from app.services.ontology_binding_resolver import (
    BindingResolutionError,
    ResolvedBinding,
    resolveBinding,
)
from app.services.pending_delivery_args import (
    readFilterArgs,
    readIntArg,
    readOptionalInt,
    rejectCallerDatasource,
)
from app.services.pending_delivery_rows import (
    camelPendingRow as _camelPendingRow,
)
from app.services.pending_delivery_rows import (
    withNames as _withNames,
)
from app.services.procurement_datasource import (
    adapterFor as _adapterFor,
)
from app.services.procurement_datasource import (
    loadActiveDatasource as _loadActiveDatasource,
)
from app.services.procurement_query_utils import (
    CLOSED_STATUS_VALUES,
    MAX_LIMIT,
    MONTHS_BACK_MAX,
    MONTHS_BACK_MIN,
    OPEN_QTY_SANITY_MAX,
    QueryBindingCapabilities,
    QueryBindingCapabilityError,
    SqlDialect,
    colValue,
    dateWindowPredicate,
    escapeLiteral,
    monthsBackWindow,
    receiptAggregate,
    resolveQueryBindingCapabilities,
)

ORDER_CLASS_NAME = "DWD_PURCHASE_ORDER_DTL"
RECEIPT_CLASS_NAME = "DWD_GOODS_RECEIPT_DTL"
FACILITY_CLASS_NAME = "DIM_FACILITY"

#: 绑定必需属性（与三段 SQL 的取值一一对应；缺一即 fail-closed）。
_ORDER_REQUIRED_PROPERTIES = (
    "PO_NO",
    "PO_LINE_NO",
    "PO_QTY",
    "ORDER_DATE",
    "SUPPLIER_CODE",
    "PUR_SITE_CODE",
    "EXP_RCV_DATE",
)
_RECEIPT_REQUIRED_PROPERTIES = ("PO_NO", "PO_LINE_NO", "RCV_QTY_STU")
_FACILITY_REQUIRED_PROPERTIES = ("FCY_0", "FCYNAM_0")

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CJK_RE = re.compile(r"[一-鿿]")

#: 待到货查询的同日结果缓存：key = 全部过滤参数 + 数据源 + 绑定签名 + 当天日期，
#: TTL = 距当日午夜（ODS 每日 ETL ⇒ 同日数据视为不变，2026-11-24 需求）。
#: 进程内缓存：重启即失效（保守侧），跨天由 key 中的日期自然隔离。
_PENDING_RESULT_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def clearPendingResultCache() -> None:
    """清空待到货同日结果缓存（权限版本变化 / 退出清理时调用）。"""
    _PENDING_RESULT_CACHE.clear()


def validateDateArg(value: str | None, field: str) -> str | None:
    """YYYY-MM-DD 参数校验（格式/日历非法 fail-closed）。"""
    if value is None:
        return None
    if not _DATE_RE.match(value):
        raise ValidationError(f"{field} 日期格式应为 YYYY-MM-DD，收到 {value!r}")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError(f"{field} 不是有效日期：{value!r}") from exc
    return value


@dataclass(frozen=True)
class PendingDeliveryFilters:
    """待到货查询过滤（2026-11-24：多选供应商/物料/基地 + 日期段）。

    - 绑定随过滤器一起传递：SQL builder 是纯函数，物理表列只从 `ResolvedBinding`
      取，不在模块里留任何表名/列名常量；
    - `materialKeys`：**必须是已解析的物料编码**（中文名由 handler 先经 MDM
      解析成 `enterprise_code`）；`siteKeys` 每项既匹配编码也匹配基地名
      （基地名走 `DIM_FACILITY` 的 `FCYNAM_0` 模糊）；
    - `dateFrom/dateTo`（YYYY-MM-DD）：给出即**覆盖** monthsBack；
      非法格式 fail-closed 抛 ValidationError，不静默忽略。
    """

    orderBinding: ResolvedBinding
    receiptBinding: ResolvedBinding
    facilityBinding: ResolvedBinding | None = None
    supplierKeys: tuple[str, ...] = ()
    materialKeys: tuple[str, ...] = ()
    siteKeys: tuple[str, ...] = ()
    dateFrom: str | None = None
    dateTo: str | None = None

    def __post_init__(self) -> None:
        validateDateArg(self.dateFrom, "dateFrom")
        validateDateArg(self.dateTo, "dateTo")

    @staticmethod
    def _splitKeys(keys: tuple[str, ...]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """按「含中文 ⇒ 名称」分类：编码走 IN，名称走字典表 LIKE。"""
        codes = tuple(k for k in keys if not _CJK_RE.search(k))
        names = tuple(k for k in keys if _CJK_RE.search(k))
        return codes, names

    def _siteNameKeys(self) -> tuple[str, ...]:
        """基地名称项（需要 JOIN `DIM_FACILITY`）。"""
        return tuple(k for k in self.siteKeys if _CJK_RE.search(k))

    def windowSql(self, monthsBack: int, today: date, alias: str = "O") -> str:
        """时间窗：显式区间优先，否则近 N 月；**左闭右开**（spec 4.3）。

        与到货跟踪同一构造（`dateWindowPredicate`）：旧实现显式区间是闭区间、
        monthsBack 无上界（含未来下单），同一份数据两个工具给出不同订单集合。
        """
        orderDate = f"{alias}.{self.orderBinding.column('ORDER_DATE')}"
        if self.dateFrom and self.dateTo:
            return dateWindowPredicate(
                orderDate,
                date.fromisoformat(self.dateFrom),
                date.fromisoformat(self.dateTo),
            )
        since, until = monthsBackWindow(
            today, max(MONTHS_BACK_MIN, min(monthsBack, MONTHS_BACK_MAX))
        )
        return dateWindowPredicate(orderDate, since, until)

    def joinSql(self) -> str:
        """基地名过滤需要的 `DIM_FACILITY` JOIN（无名称项 ⇒ 不 JOIN）。"""
        if not self._siteNameKeys():
            return ""
        facility = self.facilityBinding
        if facility is None:
            raise ValidationError(
                "siteKeys 含基地名称，但缺少 DIM_FACILITY 本体绑定"
            )
        orderSite = self.orderBinding.column("PUR_SITE_CODE")
        return (
            f" JOIN {facility.qualifiedTable()} f"
            f" ON f.{facility.column('FCY_0')} = O.{orderSite}"
        )

    def filterSql(self) -> str:
        """过滤条件：供应商编码 / 物料编码 / 基地编码与名称。

        物料名称必须已在 handler 侧经 MDM 解析成编码；残留名称项 fail-closed
        （旧实现靠数仓字典 LIKE 兜底，迁 THBI 后字典不在数仓层）。
        """
        order = self.orderBinding
        conds: list[str] = []
        if self.supplierKeys:
            conds.append(
                f"O.{order.column('SUPPLIER_CODE')} IN "
                f"({_literalList(self.supplierKeys)})"
            )
        if self.materialKeys:
            codes, names = self._splitKeys(self.materialKeys)
            if names:
                raise ValidationError(
                    f"materialKeys 含未解析的物料名称：{list(names)}"
                    "（请先经 MDM 解析为物料编码）"
                )
            conds.append(
                f"O.{order.column('ITEM_CODE')} IN ({_literalList(codes)})"
            )
        if self.siteKeys:
            codes, names = self._splitKeys(self.siteKeys)
            parts: list[str] = []
            if codes:
                parts.append(
                    f"O.{order.column('PUR_SITE_CODE')} IN ({_literalList(codes)})"
                )
            if names:
                facility = self.facilityBinding
                if facility is None:
                    raise ValidationError(
                        "siteKeys 含基地名称，但缺少 DIM_FACILITY 本体绑定"
                    )
                nameColumn = facility.column("FCYNAM_0")
                parts.extend(
                    f"f.{nameColumn} LIKE '%{escapeLiteral(k)}%'" for k in names
                )
            conds.append("(" + " OR ".join(parts) + ")")
        return (" AND " + " AND ".join(conds)) if conds else ""


# ---------------------------------------------------------------- 绑定 / 名称


async def resolvePendingDeliveryBindings(
    session: AsyncSession,
) -> tuple[ResolvedBinding, ResolvedBinding]:
    """解析订单行 / 收货行两条**必需**绑定（缺一即 fail-closed）。

    ⚠️ 基地（`DIM_FACILITY`）**不在这里**解析：它只服务基地过滤与 `/sites`
    端点（`resolveFacilityBinding`）。旧实现在这里无条件解析三条 ⇒ 任何缺
    facility 绑定行的库（启动 seed 未跑）都会让不按基地过滤的 summary/lines
    整体 422 —— 用不上基地的请求也跟着挂掉。
    """
    order = await resolveBinding(
        session,
        className=ORDER_CLASS_NAME,
        requiredProperties=_ORDER_REQUIRED_PROPERTIES,
    )
    receipt = await resolveBinding(
        session,
        className=RECEIPT_CLASS_NAME,
        requiredProperties=_RECEIPT_REQUIRED_PROPERTIES,
    )
    return order, receipt


async def resolveFacilityBinding(session: AsyncSession) -> ResolvedBinding:
    """解析基地字典绑定（**按需**：基地过滤 / `/sites` 端点才调用）。"""
    return await resolveBinding(
        session,
        className=FACILITY_CLASS_NAME,
        requiredProperties=_FACILITY_REQUIRED_PROPERTIES,
    )


async def resolveMaterialKeys(
    session: AsyncSession, terms: tuple[str, ...]
) -> tuple[str, ...]:
    """物料项 → 编码列表：编码原样保留，中文名经 MDM 解析成 `enterprise_code`。

    名称在 MDM 无任何命中 ⇒ `ValidationError`（fail-closed）：静默丢掉一个
    用户显式给的过滤条件，会把「查指定物料」悄悄变成「查全部物料」。
    """
    if not terms:
        return ()
    from app.services.entity_mapping_service import EntityMappingService

    codes, names = PendingDeliveryFilters._splitKeys(terms)
    resolved: list[str] = list(codes)
    for term in names:
        hits = await EntityMappingService().searchMappings(
            session, q=term, entityType="MATERIAL", limit=MAX_LIMIT
        )
        termCodes = [
            str(getattr(row, "enterprise_code", "") or "")
            for row in hits
            if getattr(row, "enterprise_code", None)
        ]
        if not termCodes:
            raise ValidationError(f"物料「{term}」在 MDM 中没有匹配编码")
        for code in termCodes:
            if code not in resolved:
                resolved.append(code)
    return tuple(resolved)




# ---------------------------------------------------------------- SQL 片段


def _literalList(values: tuple[str, ...]) -> str:
    """`'a', 'b'` 字面量列表（调用方已保证非空）。"""
    return ", ".join(f"'{escapeLiteral(value)}'" for value in values)


def _requireCapabilities(
    order: ResolvedBinding, receipt: ResolvedBinding
) -> QueryBindingCapabilities:
    """绑定能力校验（缺组织/状态/来源键 ⇒ fail-closed，不猜）。"""
    try:
        return resolveQueryBindingCapabilities(order, receipt)
    except QueryBindingCapabilityError as exc:
        raise BindingResolutionError(f"{exc.reason}：{exc.message}") from exc


def _rawOpenQty(order: ResolvedBinding) -> str:
    """行级未交量（未做 0 下限）：`PO_QTY - 净收货`。"""
    return f"O.{order.column('PO_QTY')} - COALESCE(R.RECEIVED_QTY, 0)"


def _openQty(order: ResolvedBinding) -> str:
    """行级欠交量：`max(PO_QTY - 收货聚合净收货, 0)`（下限 0）。"""
    raw = _rawOpenQty(order)
    return f"CASE WHEN ({raw}) < 0 THEN 0 ELSE ({raw}) END"


def _notClosedPredicate(
    order: ResolvedBinding,
    capabilities: QueryBindingCapabilities,
    dialect: SqlDialect,
) -> str:
    """排除已关闭/取消行（大小写归一；NULL 状态视为未关闭）。"""
    statusCol = order.column(capabilities.statusProperty)
    expr = dialect.coalesce(f"UPPER(O.{statusCol})", "''")
    return f"{expr} NOT IN ({_literalList(CLOSED_STATUS_VALUES)})"


def _receiptJoin(
    order: ResolvedBinding,
    receipt: ResolvedBinding,
    *,
    windowSql: str,
    capabilities: QueryBindingCapabilities | None = None,
) -> str:
    """订单行 LEFT JOIN 收货聚合（按 来源 → 组织 → PO_NO + PO_LINE_NO）。

    聚合片段来自 `procurement_query_utils.receiptAggregate`（与到货跟踪**同一份**）；
    并通过 `windowSql` 做 PO_NO 半连接，避免每次汇总全表 GROUP BY 收货明细。
    归属列（组织 + 来源系统）同时进 GROUP BY 与 JOIN ON ⇒ 跨组织/跨来源同号
    订单行不会被汇到同一个已收量里。
    """
    caps = capabilities or _requireCapabilities(order, receipt)
    groupColumns: list[str] = []
    if caps.sourceProperty:
        groupColumns.append(caps.sourceProperty)
    groupColumns.append(caps.orgProperty)
    poNoSubquery = (
        f"SELECT PO.{order.column('PO_NO')} FROM {order.qualifiedTable()} PO"
        f" WHERE {windowSql}"
    )
    join = (
        f" LEFT JOIN {receiptAggregate(receipt, poNoSubquery=poNoSubquery, groupColumns=tuple(groupColumns))} R"
        f" ON R.PO_NO = O.{order.column('PO_NO')}"
        f" AND R.PO_LINE_NO = O.{order.column('PO_LINE_NO')}"
        f" AND R.{caps.orgProperty} = O.{order.column(caps.orgProperty)}"
    )
    if caps.sourceProperty:
        join += (
            f" AND R.{caps.sourceProperty}"
            f" = O.{order.column(caps.sourceProperty)}"
        )
    return join


def _openQtyCond(order: ResolvedBinding) -> str:
    """欠交为正且未超脏数据阈值（统计 / 明细 / 计数共用同一口径）。"""
    open_qty = _openQty(order)
    return (
        f"{open_qty} > 0"
        f" AND {open_qty} < {OPEN_QTY_SANITY_MAX}"
    )


# ---------------------------------------------------------------- SQL 模板


def buildPendingDeliverySummarySql(
    *,
    monthsBack: int,
    today: date,
    filters: PendingDeliveryFilters,
    dialect: str = "oracle",
) -> str:
    """欠交汇总（单语句）：行数 / 总欠交量 / 逾期 / 无日期异常 / 脏数据。

    派生表别名 ``) t``：MySQL 必须有（错误 1248），裸别名（无 AS）Oracle 也合法。
    无日期异常单列：``MISSING_DATE_LINES`` / ``MISSING_DATE_QTY``（不计逾期）。
    """
    order = filters.orderBinding
    receipt = filters.receiptBinding
    d = SqlDialect(dialect)
    capabilities = _requireCapabilities(order, receipt)
    todayLit = f"DATE '{today.isoformat()}'"
    overdue = d.overdueDays(
        todayLit, "O." + order.column("EXP_RCV_DATE")
    )
    window = filters.windowSql(monthsBack, today)
    receiptJoin = _receiptJoin(
        order,
        receipt,
        windowSql=filters.windowSql(monthsBack, today, alias="PO"),
        capabilities=capabilities,
    )
    closed = _notClosedPredicate(order, capabilities, d)
    where = f"{window} AND {closed}{filters.filterSql()}"
    active = f"OPEN_QTY > 0 AND OPEN_QTY < {OPEN_QTY_SANITY_MAX}"
    return f"""
SELECT
  SUM(CASE WHEN {active} THEN 1 ELSE 0 END) AS OPEN_LINES,
  {d.coalesce(f"SUM(CASE WHEN {active} THEN OPEN_QTY ELSE 0 END)", "0")} AS OPEN_QTY,
  SUM(CASE WHEN {active} AND OVERDUE_DAYS > 0 THEN 1 ELSE 0 END) AS OVERDUE_LINES,
  SUM(CASE WHEN {active} AND EXPECTED_DATE IS NULL THEN 1 ELSE 0 END) AS MISSING_DATE_LINES,
  {d.coalesce(f"SUM(CASE WHEN {active} AND EXPECTED_DATE IS NULL THEN OPEN_QTY ELSE 0 END)", "0")} AS MISSING_DATE_QTY,
  SUM(CASE WHEN OPEN_QTY >= {OPEN_QTY_SANITY_MAX} THEN 1 ELSE 0 END) AS EXCLUDED_ROWS
FROM (
  SELECT O.{order.column("PO_NO")} AS PO_NO,
         O.{order.column("PO_LINE_NO")} AS PO_LINE_NO,
         {_openQty(order)} AS OPEN_QTY,
         O.{order.column("EXP_RCV_DATE")} AS EXPECTED_DATE,
         {overdue} AS OVERDUE_DAYS
  FROM {order.qualifiedTable()} O{filters.joinSql()}{receiptJoin}
  WHERE {where}
) t""".strip()


def buildPendingDeliveryBySupplierSql(
    *,
    monthsBack: int,
    today: date,
    limit: int,
    filters: PendingDeliveryFilters,
    dialect: str = "oracle",
) -> str:
    """按供应商聚合欠交（催货清单的分组视角）。方言语义同 summary。

    供应商名称由装配层从 MDM 补（SQL 只出编码）⇒ 不 JOIN 数仓字典。
    """
    order = filters.orderBinding
    receipt = filters.receiptBinding
    d = SqlDialect(dialect)
    capabilities = _requireCapabilities(order, receipt)
    todayLit = f"DATE '{today.isoformat()}'"
    bounded = max(1, min(limit, MAX_LIMIT))
    overdue = d.overdueDays(todayLit, "O." + order.column("EXP_RCV_DATE"))
    window = filters.windowSql(monthsBack, today)
    receiptJoin = _receiptJoin(
        order,
        receipt,
        windowSql=filters.windowSql(monthsBack, today, alias="PO"),
        capabilities=capabilities,
    )
    closed = _notClosedPredicate(order, capabilities, d)
    return f"""
SELECT
  SUPPLIER_CODE,
  COUNT(*) AS OPEN_LINES,
  SUM(OPEN_QTY) AS OPEN_QTY,
  SUM(CASE WHEN OVERDUE_DAYS > 0 THEN 1 ELSE 0 END) AS OVERDUE_LINES
FROM (
  SELECT O.{order.column("SUPPLIER_CODE")} AS SUPPLIER_CODE,
         {_openQty(order)} AS OPEN_QTY,
         {overdue} AS OVERDUE_DAYS
  FROM {order.qualifiedTable()} O{filters.joinSql()}{receiptJoin}
  WHERE {window}
    AND {closed}
    AND {_openQtyCond(order)}{filters.filterSql()}
) t
GROUP BY SUPPLIER_CODE
ORDER BY OPEN_QTY DESC
{d.tail(bounded)}""".strip()


def buildPendingDeliveryLinesSql(
    *,
    monthsBack: int,
    today: date,
    filters: PendingDeliveryFilters,
    minOverdueDays: int | None,
    limit: int,
    offset: int = 0,
    dialect: str = "oracle",
) -> str:
    """TOP 欠交订单行（明细下钻）：多选供应商/物料/基地 + 日期段 + 逾期下限。"""
    order = filters.orderBinding
    receipt = filters.receiptBinding
    d = SqlDialect(dialect)
    capabilities = _requireCapabilities(order, receipt)
    todayLit = f"DATE '{today.isoformat()}'"
    bounded = max(1, min(limit, MAX_LIMIT))
    boundedOffset = max(0, int(offset))
    overdue = d.overdueDays(todayLit, "O." + order.column("EXP_RCV_DATE"))
    window = filters.windowSql(monthsBack, today)
    receiptJoin = _receiptJoin(
        order,
        receipt,
        windowSql=filters.windowSql(monthsBack, today, alias="PO"),
        capabilities=capabilities,
    )
    closed = _notClosedPredicate(order, capabilities, d)
    conds = [window, closed, _openQtyCond(order)]
    if minOverdueDays:
        conds.append(f"{overdue} >= {int(minOverdueDays)}")
    where = " AND ".join(conds) + filters.filterSql()
    return f"""
SELECT O.{order.column("PO_NO")} AS PO_NO,
       O.{order.column("PO_LINE_NO")} AS PO_LINE_NO,
       O.{order.column(capabilities.orgProperty)} AS ORG_CODE,
       O.{order.column("ITEM_CODE")} AS ITEM_CODE,
       O.{order.column("SUPPLIER_CODE")} AS SUPPLIER_CODE,
       O.{order.column("PO_QTY")} AS ORDERED_QTY,
       COALESCE(R.RECEIVED_QTY, 0) AS RECEIVED_QTY,
       {_openQty(order)} AS OPEN_QTY,
       O.{order.column("EXP_RCV_DATE")} AS EXPECTED_DATE,
       {overdue} AS OVERDUE_DAYS
FROM {order.qualifiedTable()} O{filters.joinSql()}{receiptJoin}
WHERE {where}
ORDER BY OPEN_QTY DESC, ORG_CODE ASC, PO_NO ASC, PO_LINE_NO ASC
{d.tail(bounded, boundedOffset)}""".strip()


def buildPendingDeliveryCountSql(
    *,
    monthsBack: int,
    today: date,
    filters: PendingDeliveryFilters,
    dialect: str = "oracle",
) -> str:
    """欠交行总数（明细页分页用）——与 lines SQL 同口径（含脏数据阈值）。"""
    order = filters.orderBinding
    receipt = filters.receiptBinding
    d = SqlDialect(dialect)
    capabilities = _requireCapabilities(order, receipt)
    window = filters.windowSql(monthsBack, today)
    receiptJoin = _receiptJoin(
        order,
        receipt,
        windowSql=filters.windowSql(monthsBack, today, alias="PO"),
        capabilities=capabilities,
    )
    closed = _notClosedPredicate(order, capabilities, d)
    where = " AND ".join([window, closed, _openQtyCond(order)]) + filters.filterSql()
    return f"""
SELECT COUNT(*) AS TOTAL_ROWS
FROM {order.qualifiedTable()} O{filters.joinSql()}{receiptJoin}
WHERE {where}""".strip()


def buildPendingDeliveryMissingDateSql(
    *,
    monthsBack: int,
    today: date,
    filters: PendingDeliveryFilters,
    limit: int,
    dialect: str = "oracle",
) -> str:
    """无承诺到货日期（日期异常）行单列：不计逾期，也不混入逾期汇总。"""
    order = filters.orderBinding
    receipt = filters.receiptBinding
    d = SqlDialect(dialect)
    capabilities = _requireCapabilities(order, receipt)
    bounded = max(1, min(limit, MAX_LIMIT))
    todayLit = f"DATE '{today.isoformat()}'"
    overdue = d.overdueDays(todayLit, "O." + order.column("EXP_RCV_DATE"))
    window = filters.windowSql(monthsBack, today)
    receiptJoin = _receiptJoin(
        order,
        receipt,
        windowSql=filters.windowSql(monthsBack, today, alias="PO"),
        capabilities=capabilities,
    )
    closed = _notClosedPredicate(order, capabilities, d)
    noDate = f"O.{order.column('EXP_RCV_DATE')} IS NULL"
    where = (
        f"{window} AND {closed} AND {noDate}"
        f" AND {_openQtyCond(order)}{filters.filterSql()}"
    )
    return f"""
SELECT O.{order.column("PO_NO")} AS PO_NO,
       O.{order.column("PO_LINE_NO")} AS PO_LINE_NO,
       O.{order.column(capabilities.orgProperty)} AS ORG_CODE,
       O.{order.column("ITEM_CODE")} AS ITEM_CODE,
       O.{order.column("SUPPLIER_CODE")} AS SUPPLIER_CODE,
       O.{order.column("PO_QTY")} AS ORDERED_QTY,
       COALESCE(R.RECEIVED_QTY, 0) AS RECEIVED_QTY,
       {_openQty(order)} AS OPEN_QTY,
       O.{order.column("EXP_RCV_DATE")} AS EXPECTED_DATE,
       {overdue} AS OVERDUE_DAYS
FROM {order.qualifiedTable()} O{filters.joinSql()}{receiptJoin}
WHERE {where}
ORDER BY OPEN_QTY DESC, ORG_CODE ASC, PO_NO ASC, PO_LINE_NO ASC
{d.tail(bounded)}""".strip()


def buildPendingDeliveryFreshnessSql(
    *,
    monthsBack: int,
    today: date,
    filters: PendingDeliveryFilters,
    dialect: str = "oracle",
) -> str:
    """数据新鲜度戳（源数据版本摘要）：订单/收货的计数、数量合计与最大日期。

    用于缓存 key 绑定数据新鲜度戳（同参数同日源库补收/冲销 ⇒ 戳变化 ⇒
    不复用旧缓存）。只做轻量聚合，不替代三段主查询。
    """
    order = filters.orderBinding
    receipt = filters.receiptBinding
    windowO = filters.windowSql(monthsBack, today, alias="O")
    windowPO = filters.windowSql(monthsBack, today, alias="PO")
    receiptSubquery = (
        f"SELECT PO.{order.column('PO_NO')} FROM {order.qualifiedTable()} PO"
        f" WHERE {windowPO}"
    )
    hasRcvDate = "RCV_DATE" in receipt.columns
    rcvMaxSelect = (
        f",\n  (SELECT MAX(R.{receipt.column('RCV_DATE')})"
        f" FROM {receipt.qualifiedTable()} R"
        f" WHERE R.{receipt.column('PO_NO')} IN ({receiptSubquery})) AS RECEIPT_MAX_DATE"
        if hasRcvDate
        else ""
    )
    return f"""
SELECT
  (SELECT COUNT(*) FROM {order.qualifiedTable()} O WHERE {windowO}) AS ORDER_COUNT,
  (SELECT COALESCE(SUM(O.{order.column("PO_QTY")}), 0) FROM {order.qualifiedTable()} O WHERE {windowO}) AS ORDER_QTY_SUM,
  (SELECT MAX(O.{order.column("ORDER_DATE")}) FROM {order.qualifiedTable()} O WHERE {windowO}) AS ORDER_MAX_DATE,
  (SELECT COUNT(*) FROM {receipt.qualifiedTable()} R WHERE R.{receipt.column("PO_NO")} IN ({receiptSubquery})) AS RECEIPT_COUNT,
  (SELECT COALESCE(SUM(R.{receipt.column("RCV_QTY_STU")}), 0) FROM {receipt.qualifiedTable()} R WHERE R.{receipt.column("PO_NO")} IN ({receiptSubquery})) AS RECEIPT_QTY_SUM{rcvMaxSelect}
""".strip()


# ---------------------------------------------------------------- 结果缓存 / 装配


def _bindingSignature(filters: PendingDeliveryFilters) -> str:
    """绑定签名：同参数但绑定被换过 ⇒ 不能复用旧 SQL 的结果。"""
    parts = []
    for binding in (filters.orderBinding, filters.receiptBinding, filters.facilityBinding):
        if binding is None:
            parts.append("")
            continue
        columns = ",".join(f"{k}={v}" for k, v in sorted(binding.columns.items()))
        parts.append(f"{binding.qualifiedTable()}[{columns}]")
    return "|".join(parts)


def _cacheIdentity(ctx: AgentToolContext | None) -> str:
    """业务结果缓存的**身份指纹**（P0-07 X02）。

    同一过滤参数 + 同日 + 同权限版本，不代表不同身份能看到同一结果
    （行谓词 ``source=SELF`` / 不同主体授权集）。缓存 key 必须绑定当前执行
    身份（user_id + username + 角色/组织），禁止跨用户复用结果缓存。
    """
    from app.infrastructure.request_scope import currentScope

    scope = currentScope()
    if scope is not None and scope.scope_kind == "user":
        return "user:" + json.dumps(
            {
                "userId": scope.user_id,
                "username": scope.username,
                "roles": sorted(scope.role_codes),
                "orgs": sorted(scope.organization_ids),
            },
            sort_keys=True,
            ensure_ascii=False,
        )
    if scope is not None:
        return f"scope:{scope.scope_kind}"
    actor = getattr(ctx, "actor", "") or ""
    return f"ctx:{actor}"


def _pendingCacheKey(
    *,
    datasourceId: int,
    monthsBack: int,
    filters: PendingDeliveryFilters,
    minOverdueDays: int | None,
    limit: int,
    today: date,
    policyVersion: int = 0,
    identity: str = "",
    dataStamp: str = "",
) -> str:
    payload = {
        "ds": datasourceId,
        # P0-07 T04：业务结果缓存必须绑定权限版本 —— 撤权后旧版本的结果
        # 不得被复用（历史版本不可重用）。
        "policyVersion": int(policyVersion),
        # P0-07 X02：同日同筛选但身份改变 ⇒ 不得复用跨用户结果缓存。
        "identity": identity,
        "months": monthsBack,
        "from": filters.dateFrom,
        "to": filters.dateTo,
        "suppliers": sorted(filters.supplierKeys),
        "materials": sorted(filters.materialKeys),
        "sites": sorted(filters.siteKeys),
        "overdue": minOverdueDays,
        # topLines 的截断长度是查询结果的一部分：漏了它，同日 limit=50 与
        # limit=20 会命中同一个 key ⇒ 200 截断样本冒充 20（或反之）。
        "limit": limit,
        "day": today.isoformat(),
        "binding": _bindingSignature(filters),
        # C10：同日源库数据新鲜度戳（补收/冲销/新订单 ⇒ 戳变化 ⇒ cache miss）。
        "data": dataStamp,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def _readDataFreshnessStamp(
    adapter: Any,
    *,
    monthsBack: int,
    today: date,
    filters: PendingDeliveryFilters,
) -> str:
    """读源数据新鲜度戳（轻量聚合；缓存 key 的一部分）。

    - 取订单窗口内订单行计数/数量合计/最大下单日 + 对应收货行计数/数量合计/
      最大收货日；任何补收、冲销、新增订单都会改变摘要 ⇒ 同参数同日也不命中
      旧缓存；
    - 适配器返回缺列（测试替身/非标准源）时返回空串，保持既有缓存 key 形态；
    - 失败显式上抛（不静默回退），由外层按数据源错误处理。
    """
    sql = buildPendingDeliveryFreshnessSql(
        monthsBack=monthsBack,
        today=today,
        filters=filters,
    )
    rows = await adapter.execute_read_only(sql)
    row = rows[0] if rows else {}
    names = (
        "ORDER_COUNT",
        "ORDER_QTY_SUM",
        "ORDER_MAX_DATE",
        "RECEIPT_COUNT",
        "RECEIPT_QTY_SUM",
        "RECEIPT_MAX_DATE",
    )
    values = {name: colValue(row, name) for name in names}
    if all(value is None for value in values.values()):
        return ""
    raw = json.dumps(
        {name: str(value) if value is not None else None for name, value in values.items()},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _cacheTtlSeconds(now: datetime) -> int:
    """TTL = 距当日午夜（同日复用，跨天自然失效）。"""
    midnight = datetime.combine(now.date() + timedelta(days=1), time.min)
    return max(60, int((midnight - now).total_seconds()))


async def _loadNamesForRows(
    session: AsyncSession, rows: list[dict[str, Any]]
) -> tuple[dict[str, str], dict[str, str]]:
    """收集行里的供应商/物料编码并批量取 MDM 名称。"""
    supplierCodes = {
        str(code)
        for code in (colValue(row, "SUPPLIER_CODE") for row in rows)
        if code is not None
    }
    materialCodes = {
        str(code)
        for code in (colValue(row, "ITEM_CODE") for row in rows)
        if code is not None
    }
    supplierNames = await loadMdmNames(
        session, entityType="SUPPLIER", codes=tuple(sorted(supplierCodes))
    )
    materialNames = await loadMdmNames(
        session, entityType="MATERIAL", codes=tuple(sorted(materialCodes))
    )
    return supplierNames, materialNames


async def enrichPendingLineRows(
    session: AsyncSession, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """明细行补 MDM 名称（API 明细页复用；返回新 dict，不原地改）。"""
    supplierNames, materialNames = await _loadNamesForRows(session, rows)
    return [
        _withNames(row, supplierNames=supplierNames, materialNames=materialNames)
        for row in rows
    ]


async def _runPendingQueries(
    adapter: Any,
    *,
    monthsBack: int,
    today: date,
    filters: PendingDeliveryFilters,
    minOverdueDays: int | None,
    limit: int,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """执行四段只读 SQL（汇总 / 按供应商 / 明细 / 无日期异常单列）。"""
    dialect = SqlDialect.fromAdapter(adapter).name
    summaryRows = await adapter.execute_read_only(
        buildPendingDeliverySummarySql(
            monthsBack=monthsBack, today=today, filters=filters, dialect=dialect
        )
    )
    supplierRows = await adapter.execute_read_only(
        buildPendingDeliveryBySupplierSql(
            monthsBack=monthsBack, today=today, limit=5, filters=filters,
            dialect=dialect,
        )
    )
    lineRows = await adapter.execute_read_only(
        buildPendingDeliveryLinesSql(
            monthsBack=monthsBack, today=today, filters=filters,
            minOverdueDays=minOverdueDays, limit=limit, dialect=dialect,
        )
    )
    missingDateRows = await adapter.execute_read_only(
        buildPendingDeliveryMissingDateSql(
            monthsBack=monthsBack, today=today, filters=filters,
            limit=limit, dialect=dialect,
        )
    )
    return summaryRows, supplierRows, lineRows, missingDateRows


async def _assemblePendingData(
    session: AsyncSession,
    summaryRows: list[dict[str, Any]],
    supplierRows: list[dict[str, Any]],
    lineRows: list[dict[str, Any]],
    missingDateRows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """SQL 行 → 工具结果（MDM 补名称；返回新结构，不改入参）。"""
    summaryRow = summaryRows[0] if summaryRows else {}
    anomalyRows = list(missingDateRows or [])
    supplierNames, materialNames = await _loadNamesForRows(
        session, [*supplierRows, *lineRows, *anomalyRows]
    )
    enrichedSupplier = [
        _withNames(row, supplierNames=supplierNames, materialNames={})
        for row in supplierRows
    ]
    enrichedLines = [
        _withNames(row, supplierNames=supplierNames, materialNames=materialNames)
        for row in lineRows
    ]
    enrichedAnomalies = [
        _withNames(row, supplierNames=supplierNames, materialNames=materialNames)
        for row in anomalyRows
    ]
    return {
        "summary": {
            "openLines": int(colValue(summaryRow, "OPEN_LINES") or 0),
            "openQty": colValue(summaryRow, "OPEN_QTY"),
            "overdueLines": int(colValue(summaryRow, "OVERDUE_LINES") or 0),
            "missingDateLines": int(colValue(summaryRow, "MISSING_DATE_LINES") or 0),
            "missingDateQty": colValue(summaryRow, "MISSING_DATE_QTY"),
            "excludedRows": int(colValue(summaryRow, "EXCLUDED_ROWS") or 0),
        },
        "bySupplier": [
            {
                "supplierCode": colValue(row, "SUPPLIER_CODE"),
                "supplierName": colValue(row, "SUPPLIER_NAME"),
                "openLines": int(colValue(row, "OPEN_LINES") or 0),
                "openQty": colValue(row, "OPEN_QTY"),
                "overdueLines": int(colValue(row, "OVERDUE_LINES") or 0),
            }
            for row in enrichedSupplier
        ],
        "topLines": [dict(row) for row in enrichedLines],
        "missingDateRows": [dict(row) for row in enrichedAnomalies],
    }


async def _loadPendingDeliveryData(
    session: AsyncSession,
    adapter: Any,
    *,
    datasourceId: int,
    monthsBack: int,
    today: date,
    filters: PendingDeliveryFilters,
    minOverdueDays: int | None,
    limit: int,
    identity: str = "",
) -> dict[str, Any]:
    """四段查询（汇总/按供应商/明细/异常单列）+ 同日结果缓存。

    缓存 key 绑定数据新鲜度戳（源库当日补收/冲销 ⇒ 戳变化 ⇒ 不再命中旧值）；
    命中 ⇒ 只省去主查询与 MDM 补名（新鲜度探针仍执行）。
    """
    from app.services.policy_version_service import readVersion

    # 能力校验先于查库：绑定缺组织/状态键 ⇒ fail-closed（不猜）。
    _requireCapabilities(filters.orderBinding, filters.receiptBinding)

    # 权威版本读取失败 ⇒ 抛错（fail-closed），不读旧版本缓存。
    #
    # ⚠️ ``session is None``（工具被无会话场景调用，例如纯函数式单测）：
    # 拿不到权威版本就**不能给结果打版本标记** ⇒ 既不读缓存也不写缓存
    # （``cacheKey=None``），本次直接查库。
    # 这样做是安全的：执行边界（``execute_read_only`` 首行）本身**每次**都从
    # 权威授权行复核（P0-07 T05，不享缓存宽限）⇒ 无缓存只是少一层性能优化，
    # 不会放过已撤销的权限。反过来「把版本当 0 继续用缓存」才是 fail-open。
    policyVersion = (
        await readVersion(session, datasourceId=datasourceId)
        if session is not None
        else None
    )
    dataStamp = ""
    if policyVersion is not None:
        dataStamp = await _readDataFreshnessStamp(
            adapter, monthsBack=monthsBack, today=today, filters=filters
        )
    cacheKey = (
        _pendingCacheKey(
            datasourceId=datasourceId,
            monthsBack=monthsBack,
            filters=filters,
            minOverdueDays=minOverdueDays,
            limit=limit,
            today=today,
            policyVersion=policyVersion,
            identity=identity,
            dataStamp=dataStamp,
        )
        if policyVersion is not None
        else None
    )
    hit = _PENDING_RESULT_CACHE.get(cacheKey) if cacheKey is not None else None
    now = datetime.now()
    if hit is not None and hit[0] > now.timestamp():
        return hit[1]

    summaryRows, supplierRows, lineRows, missingDateRows = await _runPendingQueries(
        adapter,
        monthsBack=monthsBack,
        today=today,
        filters=filters,
        minOverdueDays=minOverdueDays,
        limit=limit,
    )
    data = await _assemblePendingData(
        session, summaryRows, supplierRows, lineRows, missingDateRows
    )
    if cacheKey is not None:
        _PENDING_RESULT_CACHE[cacheKey] = (
            _cacheTtlSeconds(now) + now.timestamp(),
            data,
        )
    return data


# ---------------------------------------------------------------- handler 装配


async def buildPendingDeliveryFilters(
    session: AsyncSession,
    *,
    orderBinding: ResolvedBinding,
    receiptBinding: ResolvedBinding,
    facilityBinding: ResolvedBinding | None,
    supplierKeys: tuple[str, ...] = (),
    materialKeys: tuple[str, ...] = (),
    siteKeys: tuple[str, ...] = (),
    dateFrom: str | None = None,
    dateTo: str | None = None,
) -> PendingDeliveryFilters:
    """过滤参数 → `PendingDeliveryFilters`（物料名先经 MDM 解析成编码）。"""
    resolvedMaterialKeys = await resolveMaterialKeys(session, materialKeys)
    return PendingDeliveryFilters(
        orderBinding=orderBinding,
        receiptBinding=receiptBinding,
        facilityBinding=facilityBinding,
        supplierKeys=supplierKeys,
        materialKeys=resolvedMaterialKeys,
        siteKeys=siteKeys,
        dateFrom=dateFrom,
        dateTo=dateTo,
    )


def _buildPendingToolResult(
    *,
    datasourceId: int,
    monthsBack: int,
    summary: dict[str, Any],
    bySupplier: list[dict[str, Any]],
    lineRows: list[dict[str, Any]],
    missingDateRows: list[dict[str, Any]] | None = None,
) -> ToolResult:
    """装配工具结果（无欠交时显式告知，不返回空壳）。

    **末尾附业务口径来源句**：编排层把 answer 当作「该怎么引用来源」的范本；
    不给范本时 LLM 会照抄观测 JSON 里的内部字段名（工具名 / datasourceId 等），
    业务方看不懂（2026-11-26 实测：83 条成功 run 里 68 条把工具名写进正文）。
    """
    anomalyRows = list(missingDateRows or [])
    openLines = int(summary["openLines"] or 0)
    if openLines == 0:
        return ToolResult(
            data={
                "via": "business_db", "datasourceId": datasourceId,
                "summary": summary, "bySupplier": [], "topLines": [],
                "missingDateRows": anomalyRows,
            },
            answer=(
                f"近 {monthsBack} 个月没有欠交订单行（全部已交清）。"
                f"来源：采购订单与到货记录，统计窗口近 {monthsBack} 个月。"
            ),
        )
    topSuppliers = "、".join(
        f"{item['supplierCode']}({item['openQty']})" for item in bySupplier[:3]
    )
    excludedNote = (
        f"；另有 {summary['excludedRows']} 行源侧数量异常已剔除"
        if summary["excludedRows"]
        else ""
    )
    missingDateLines = int(summary.get("missingDateLines") or 0)
    missingDateNote = (
        f"；另有 {missingDateLines} 行缺少承诺到货日期（日期异常，单列不计逾期）"
        if missingDateLines
        else ""
    )
    return ToolResult(
        data={
            "via": "business_db", "datasourceId": datasourceId,
            "summary": summary, "bySupplier": bySupplier, "topLines": lineRows,
            "missingDateRows": anomalyRows,
        },
        answer=(
            f"近 {monthsBack} 个月欠交 {openLines} 行、总量 {summary['openQty']}；"
            f"其中逾期 {summary['overdueLines']} 行{missingDateNote}{excludedNote}。"
            f"欠交 TOP 供应商：{topSuppliers}。"
            f"来源：采购订单与到货记录，统计窗口近 {monthsBack} 个月。"
        ),
    )


async def pendingDeliveryHandler(
    session: AsyncSession, args: dict, ctx: AgentToolContext
) -> ToolResult:
    """`pending_delivery_query`：欠交汇总 + 按供应商 + TOP 明细 + 无日期异常单列。

    数据源固定 THBI（`datasource_id=1`，由绑定解析闸门保证），物理表列全部
    来自本体绑定；调用方给 `datasourceId` 一律拒绝（不是工具参数）。

    口径：净收货按来源 → 组织 → 订单号 → 行号汇总（扣冲销、下限 0）；已关闭行
    排除；无承诺到货日期行单列异常（``summary.missingDateLines`` /
    ``missingDateRows``，不计逾期）；脏数据（欠交量 ≥ 1e6）在
    ``summary.excludedRows`` 显式回报。绑定缺组织/状态键 ⇒ fail-closed。
    """
    rejectCallerDatasource(args)
    monthsBack = readIntArg(args.get("monthsBack"), "monthsBack", 12)
    minOverdueDays = readOptionalInt(args.get("minOverdueDays"), "minOverdueDays")
    limit = readIntArg(args.get("limit"), "limit", 20)
    supplierKeys, materialKeys, siteKeys, dateFrom, dateTo = readFilterArgs(args)

    order, receipt = await resolvePendingDeliveryBindings(session)
    # 基地绑定**按需**解析：只有真的按基地过滤时才需要它；缺绑定不应让
    # 不带基地过滤的 summary/lines 整体挂掉（降级而非全挂）。
    facility = await resolveFacilityBinding(session) if siteKeys else None
    filters = await buildPendingDeliveryFilters(
        session,
        orderBinding=order,
        receiptBinding=receipt,
        facilityBinding=facility,
        supplierKeys=supplierKeys,
        materialKeys=materialKeys,
        siteKeys=siteKeys,
        dateFrom=dateFrom,
        dateTo=dateTo,
    )
    ds = await _loadActiveDatasource(session, order.datasourceId)
    adapter = _adapterFor(order.datasourceId, ds)
    data = await _loadPendingDeliveryData(
        session, adapter, datasourceId=order.datasourceId, monthsBack=monthsBack,
        today=date.today(), filters=filters,
        minOverdueDays=minOverdueDays, limit=limit,
        identity=_cacheIdentity(ctx),
    )
    return _buildPendingToolResult(
        datasourceId=order.datasourceId,
        monthsBack=monthsBack,
        summary=data["summary"],
        bySupplier=data["bySupplier"],
        lineRows=[_camelPendingRow(row) for row in data["topLines"]],
        missingDateRows=[
            _camelPendingRow(row) for row in data.get("missingDateRows", [])
        ],
    )
