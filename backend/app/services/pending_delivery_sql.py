"""待到货查询 SQL 构形（纯函数；2026-12-20 缺口修复线从 pending_delivery_query 拆出）。

口径：
- 净收货按 **来源 → 组织 → 订单号 → 行号** 汇总（`receiptAggregate(groupColumns=...)`），
  负数量冲销自然扣减；未交量下限 0；
- 已关闭/取消行排除（`CLOSED_STATUS_VALUES`）；
- 无承诺到货日期行单列异常（`buildPendingDeliveryMissingDateSql`），不计逾期；
- 绑定缺组织/状态/来源（不对称）⇒ `BindingResolutionError` fail-closed（不猜）。

模块只放纯 SQL 字符串构造；绑定解析/缓存/装配留在 ``pending_delivery_query``。
既有导入路径（``pending_delivery_query`` / ``agent_tools_procurement`` /
``procurement_chase_lookup``）经 re-export 保持不变。
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from app.services.ontology_binding_resolver import (
    BindingResolutionError,
    ResolvedBinding,
)
from app.services.procurement_query_utils import (
    CLOSED_STATUS_VALUES,
    MAX_LIMIT,
    OPEN_QTY_SANITY_MAX,
    ProcurementCapabilityError,
    QueryBindingCapabilities,
    QueryBindingCapabilityError,
    SqlDialect,
    escapeLiteral,
    receiptAggregate,
    resolveProcurementCapabilities,
    resolveQueryBindingCapabilities,
)
from app.services.procurement_unit_capability import (
    UNIT_CAPABILITY_REASONS,
    UnitCapability,
    UnitCapabilityUnavailable,
)

if TYPE_CHECKING:
    from app.services.pending_delivery_query import PendingDeliveryFilters


def _literalList(values: tuple[str, ...]) -> str:
    """`'a', 'b'` 字面量列表（调用方已保证非空）。"""
    return ", ".join(f"'{escapeLiteral(value)}'" for value in values)


def _requireQueryCapabilities(
    order: ResolvedBinding, receipt: ResolvedBinding
) -> QueryBindingCapabilities:
    """**只**判组织 / 状态 / 来源键（**不含单位**）。

    供**通用 JOIN 构形**兜底使用（``_receiptJoin`` 的 ``capabilities`` 缺省路径）：
    单位维度在该构形里是**可选**的（``unitCapability=None`` ⇒ 不带单位列），
    ⇒ 兜底路径**不得**要求单位属性，否则会把「催货回查面」「到货跟踪概览」
    这两个**未登记单位缺口**的面一并拖成 422（越界扩张）。
    """
    try:
        return resolveQueryBindingCapabilities(order, receipt)
    except QueryBindingCapabilityError as exc:
        raise BindingResolutionError(f"{exc.reason}：{exc.message}") from exc


def _requireProcurementCapabilities(
    order: ResolvedBinding, receipt: ResolvedBinding
) -> tuple[QueryBindingCapabilities, UnitCapability]:
    """采购只读三类能力（组织 / 状态 / 来源 + 单位）**一次判定**。

    口径仍由既有两份单源实现给出（``resolveQueryBindingCapabilities`` 与
    ``procurement_unit_capability.resolveUnitCapability``）；本函数只做**合并与排序**，
    不重写任何判定 ⇒ 待到货面与 ONT-04 受控实例查询面拿到**同一份**缺口清单。

    **互不遮蔽**：同时缺多项时主码仍是优先级最高的那个，但 ``missing`` 列出
    **每一个**缺失原因码 ⇒ 补录方一次就能看到要补哪几项，不必修一个再发现下一个。

    为什么单位也 fail-closed：「不同单位不直接加总」是采购域硬口径 ⇒ 绑定判不出
    逐行单位时，汇总要么给不出单位、要么跨单位加总（算错）⇒ 宁可拒绝。
    """
    try:
        return resolveProcurementCapabilities(order, receipt)
    except ProcurementCapabilityError as exc:
        # ⭐ **保持既有错误形状**（不因聚合而改变调用方可见的异常类型）：
        # - primary 是**单位**码 ⇒ 仍抛 ``UnitCapabilityUnavailable``（422，
        #   ``details.reason`` = 该码；#272 建立的契约）；
        # - primary 是组织/状态/来源 ⇒ 仍抛 ``BindingResolutionError``（422），
        #   **新增**带上 ``details.reason`` 与全部 ``missing`` 码（补录方一次看全）。
        if exc.reason in UNIT_CAPABILITY_REASONS:
            raise UnitCapabilityUnavailable(exc.reason, exc.message) from exc
        raise BindingResolutionError(
            f"{exc.reason}：{exc.message}",
            details={"reason": exc.reason, "missing": list(exc.missing)},
        ) from exc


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
    unitCapability: UnitCapability | None = None,
) -> str:
    """订单行 LEFT JOIN 收货聚合（按 来源 → 组织 → PO_NO + PO_LINE_NO）。

    聚合片段来自 `procurement_query_utils.receiptAggregate`（与到货跟踪**同一份**）；
    并通过 `windowSql` 做 PO_NO 半连接，避免每次汇总全表 GROUP BY 收货明细。
    归属列（组织 + 来源系统）同时进 GROUP BY 与 JOIN ON ⇒ 跨组织/跨来源同号
    订单行不会被汇到同一个已收量里。

    **单位维度**（``UNIT_GROUPING`` 缺口修复）：收货侧也绑定了单位属性时，
    收货聚合**同样按单位分组**，连接条件额外带单位 ⇒ 「件」的收货量永远不会
    抵掉「吨」的订单行数量（跨单位抵减 = 算错）。
    """
    caps = capabilities or _requireQueryCapabilities(order, receipt)
    # ⚠️ 单位能力**由调用方显式传入**：待到货面的数量型 builder 传（缺单位 ⇒
    # fail-closed）；**催货回查面**（``procurement_chase_lookup``）不传 ⇒ 该面
    # 维持既有行为（它**未登记**单位缺口，见本包归档的观察项）。
    unit = unitCapability
    groupColumns: list[str] = []
    if caps.sourceProperty:
        groupColumns.append(caps.sourceProperty)
    groupColumns.append(caps.orgProperty)
    if unit is not None and unit.hasReceiptUnit:
        groupColumns.append(unit.unitProperty)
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
    if unit is not None and unit.hasReceiptUnit:
        # ⚠️ **两侧各用各自的物理列**：收货侧是 ``receiptUnitColumn``（收货行的单位列），
        # 订单侧是 ``orderUnitColumn``。此前左侧误用**订单侧属性名**当列名
        # ⇒ 属性名 ≠ 物理列名时（生产：属性 ``UNIT`` → 列 ``PO_UOM``）会生成
        # **不存在的列** ⇒ SQL 直接报错（夹具里属性名==列名 ⇒ 假绿）。
        join += (
            f" AND R.{unit.receiptUnitColumn} = O.{unit.orderUnitColumn}"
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

    **按单位分组**（``UNIT_GROUPING``）：汇总**按单位分组返回**（一行一个单位）
    ⇒ 调用方不得把多行直接相加（跨单位加总无物理含义）；单一单位时与既有
    单行结果逐值一致。
    """
    order = filters.orderBinding
    receipt = filters.receiptBinding
    d = SqlDialect(dialect)
    capabilities, unitCapability = _requireProcurementCapabilities(order, receipt)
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
        unitCapability=unitCapability,
    )
    closed = _notClosedPredicate(order, capabilities, d)
    where = f"{window} AND {closed}{filters.filterSql()}"
    active = f"OPEN_QTY > 0 AND OPEN_QTY < {OPEN_QTY_SANITY_MAX}"
    unitColumn = f"O.{unitCapability.orderUnitColumn}"
    return f"""
SELECT
  UNIT,
  SUM(CASE WHEN {active} THEN 1 ELSE 0 END) AS OPEN_LINES,
  {d.coalesce(f"SUM(CASE WHEN {active} THEN OPEN_QTY ELSE 0 END)", "0")} AS OPEN_QTY,
  SUM(CASE WHEN {active} AND OVERDUE_DAYS > 0 THEN 1 ELSE 0 END) AS OVERDUE_LINES,
  SUM(CASE WHEN {active} AND EXPECTED_DATE IS NULL THEN 1 ELSE 0 END) AS MISSING_DATE_LINES,
  {d.coalesce(f"SUM(CASE WHEN {active} AND EXPECTED_DATE IS NULL THEN OPEN_QTY ELSE 0 END)", "0")} AS MISSING_DATE_QTY,
  SUM(CASE WHEN OPEN_QTY >= {OPEN_QTY_SANITY_MAX} THEN 1 ELSE 0 END) AS EXCLUDED_ROWS
FROM (
  SELECT O.{order.column("PO_NO")} AS PO_NO,
         O.{order.column("PO_LINE_NO")} AS PO_LINE_NO,
         {unitColumn} AS UNIT,
         {_openQty(order)} AS OPEN_QTY,
         O.{order.column("EXP_RCV_DATE")} AS EXPECTED_DATE,
         {overdue} AS OVERDUE_DAYS
  FROM {order.qualifiedTable()} O{filters.joinSql()}{receiptJoin}
  WHERE {where}
) t
GROUP BY UNIT""".strip()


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

    **按（供应商 × 单位）分组**（``UNIT_GROUPING``）：同一供应商的不同计量单位
    分列两行 ⇒ 不产生跨单位的供应商合计。
    """
    order = filters.orderBinding
    receipt = filters.receiptBinding
    d = SqlDialect(dialect)
    capabilities, unitCapability = _requireProcurementCapabilities(order, receipt)
    todayLit = f"DATE '{today.isoformat()}'"
    bounded = max(1, min(limit, MAX_LIMIT))
    overdue = d.overdueDays(todayLit, "O." + order.column("EXP_RCV_DATE"))
    window = filters.windowSql(monthsBack, today)
    receiptJoin = _receiptJoin(
        order,
        receipt,
        windowSql=filters.windowSql(monthsBack, today, alias="PO"),
        capabilities=capabilities,
        unitCapability=unitCapability,
    )
    closed = _notClosedPredicate(order, capabilities, d)
    unitColumn = f"O.{unitCapability.orderUnitColumn}"
    return f"""
SELECT
  SUPPLIER_CODE,
  UNIT,
  COUNT(*) AS OPEN_LINES,
  SUM(OPEN_QTY) AS OPEN_QTY,
  SUM(CASE WHEN OVERDUE_DAYS > 0 THEN 1 ELSE 0 END) AS OVERDUE_LINES
FROM (
  SELECT O.{order.column("SUPPLIER_CODE")} AS SUPPLIER_CODE,
         {unitColumn} AS UNIT,
         {_openQty(order)} AS OPEN_QTY,
         {overdue} AS OVERDUE_DAYS
  FROM {order.qualifiedTable()} O{filters.joinSql()}{receiptJoin}
  WHERE {window}
    AND {closed}
    AND {_openQtyCond(order)}{filters.filterSql()}
) t
GROUP BY SUPPLIER_CODE, UNIT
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
    """TOP 欠交订单行（明细下钻）：多选供应商/物料/基地 + 日期段 + 逾期下限。

    **每行带单位**（``UNIT_GROUPING``）：数量必须能被读成「多少件 / 多少吨」。
    """
    order = filters.orderBinding
    receipt = filters.receiptBinding
    d = SqlDialect(dialect)
    capabilities, unitCapability = _requireProcurementCapabilities(order, receipt)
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
        unitCapability=unitCapability,
    )
    closed = _notClosedPredicate(order, capabilities, d)
    unitColumn = f"O.{unitCapability.orderUnitColumn}"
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
       {unitColumn} AS UNIT,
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
    """欠交行总数（明细页分页用）——与 lines SQL 同口径（含脏数据阈值）。

    ⚠️ 与 lines SQL **同一条收货连接口径**（含单位分组）⇒ 计数与明细行数
    必然一致（否则会出现「总数 5、明细只有 4 行」的自相矛盾）。
    """
    order = filters.orderBinding
    receipt = filters.receiptBinding
    d = SqlDialect(dialect)
    capabilities, unitCapability = _requireProcurementCapabilities(order, receipt)
    window = filters.windowSql(monthsBack, today)
    receiptJoin = _receiptJoin(
        order,
        receipt,
        windowSql=filters.windowSql(monthsBack, today, alias="PO"),
        capabilities=capabilities,
        unitCapability=unitCapability,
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
    """无承诺到货日期（日期异常）行单列：不计逾期，也不混入逾期汇总。

    **每行带单位**（``UNIT_GROUPING``）：异常行同样要能读出计量单位。
    """
    order = filters.orderBinding
    receipt = filters.receiptBinding
    d = SqlDialect(dialect)
    capabilities, unitCapability = _requireProcurementCapabilities(order, receipt)
    bounded = max(1, min(limit, MAX_LIMIT))
    todayLit = f"DATE '{today.isoformat()}'"
    overdue = d.overdueDays(todayLit, "O." + order.column("EXP_RCV_DATE"))
    window = filters.windowSql(monthsBack, today)
    receiptJoin = _receiptJoin(
        order,
        receipt,
        windowSql=filters.windowSql(monthsBack, today, alias="PO"),
        capabilities=capabilities,
        unitCapability=unitCapability,
    )
    closed = _notClosedPredicate(order, capabilities, d)
    unitColumn = f"O.{unitCapability.orderUnitColumn}"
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
       {unitColumn} AS UNIT,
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
