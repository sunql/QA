"""ONT-04 · 对象实例与指标受控查询的 SQL 构形（纯函数，可独立单测）。

本模块补的是既有 ``pending_delivery_query`` **控不到的三件事**（任务书 T01）：

1. **组织键**：收货聚合与订单行关联必须按「来源 / 组织 / 订单号 / 行号」，
   否则不同组织同号订单（D1 vs D5）会被汇成同一行；
2. **关闭行**：有效未关闭行才计未交（D7 已关闭 ⇒ 排除）；
3. **净收货与下限**：收货含冲销（负数量行）⇒ SUM 即净收货；未交量下限 0。

绑定缺组织键或状态键时**拒绝歧义**（抛 ``InstanceQueryUnavailable``），
由调用方把状态如实报成「服务不可用 / 绑定不完整」，不得改预期迁就实现
（任务书 §4「若现有绑定无法表示跨组织键、关闭或冲销，登记差异、保持歧义
数据不可操作」）。

异常量阈值沿用 ``procurement_query_utils.OPEN_QTY_SANITY_MAX``（同口径单份实现）；
时间窗沿用左闭右开 ``dateWindowPredicate``；方言走 ``SqlDialect``
（Oracle / MySQL / PostgreSQL）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.domain.exceptions import ValidationError
from app.services.ontology_binding_resolver import ResolvedBinding
from app.services.pending_delivery_query import validateDateArg
from app.services.procurement_query_utils import (
    CLOSED_STATUS_VALUES,
    MAX_LIMIT,
    MONTHS_BACK_MAX,
    MONTHS_BACK_MIN,
    OPEN_QTY_SANITY_MAX,
    QueryBindingCapabilityError,
    SqlDialect,
    dateWindowPredicate,
    escapeLiteral,
    monthsBackWindow,
    receiptAggregate,
    resolveQueryBindingCapabilities,
)
from app.services.procurement_unit_capability import (
    UnitCapability,
    UnitCapabilityUnavailable,
    resolveUnitCapability,
)

#: 金额属性名候选（可选；存在才选出，供列级权限策略拦截）。
AMOUNT_PROPERTY_CANDIDATES = (
    "ORDER_AMT",
    "ORDER_AMOUNT",
    "AMOUNT",
    "LINE_AMT",
)

#: 实例列表单页上限（工具侧 50；对象面板允许翻页查看，上限 200）。
MAX_INSTANCE_PAGE_SIZE = 200
#: 异常行单列返回上限（不隐去异常，但避免响应体失控）。
MAX_EXCLUDED_ROWS = 50


class InstanceQueryUnavailable(Exception):
    """绑定/数据源不足 ⇒ 受控「服务不可用」（不是用户输入错误，也不猜数据）。"""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


@dataclass(frozen=True)
class InstanceBindingCapabilities:
    """受控实例查询依赖的绑定属性（组织 / 状态 / 单位必需；金额/来源可选）。

    **单位能力**（``UNIT_GROUPING``）：与采购只读工具**共用同一份**判定
    （``procurement_unit_capability.resolveUnitCapability``）—— 不同单位不直接
    加总 ⇒ 绑定判不出逐行单位时，受控汇总**拒绝给数量**（不猜、不静默加总）。
    """

    orgProperty: str
    statusProperty: str
    unitCapability: UnitCapability
    amountProperty: str | None = None
    sourceProperty: str | None = None


def _firstBound(
    binding: ResolvedBinding, candidates: tuple[str, ...]
) -> str | None:
    for name in candidates:
        if name in binding.columns:
            return name
    return None


def resolveInstanceBindingCapabilities(
    orderBinding: ResolvedBinding,
    receiptBinding: ResolvedBinding,
) -> InstanceBindingCapabilities:
    """校验绑定能否表达「跨组织 + 关闭行」；不能则明确拒绝（不降级猜）。

    能力判定本体与 ``pending_delivery_query`` 共用
    ``procurement_query_utils.resolveQueryBindingCapabilities``（单一实现）。
    """
    # ⚠️ **两段判定（保住「权限边界优先」）**：先判组织/状态/来源（口径能力），
    # 再判单位 —— 单位错若在入口就抛，会抢在表 ACL 守卫之前 ⇒ 破坏安全语义。
    # 缺口清单仍**一次报全**：单位缺口**附带**在组织/状态/来源缺口旁
    # （见 `procurement_query_utils.resolveQueryBindingCapabilities`）。
    try:
        shared = resolveQueryBindingCapabilities(orderBinding, receiptBinding)
    except QueryBindingCapabilityError as exc:
        # 本面沿用「服务不可用 + 原因码」的既有约定（503），
        # 与待到货工具面的 422 形状不同，但**判定与原因码同源**。
        raise InstanceQueryUnavailable(exc.reason, exc.message) from exc
    try:
        unitCapability = resolveUnitCapability(orderBinding, receiptBinding)
    except UnitCapabilityUnavailable as exc:
        raise InstanceQueryUnavailable(exc.reason, exc.message) from exc
    amountProperty = _firstBound(orderBinding, AMOUNT_PROPERTY_CANDIDATES)
    return InstanceBindingCapabilities(
        orgProperty=shared.orgProperty,
        statusProperty=shared.statusProperty,
        unitCapability=unitCapability,
        amountProperty=amountProperty,
        sourceProperty=shared.sourceProperty,
    )


@dataclass(frozen=True)
class ControlledInstanceFilters:
    """受控实例 / 指标查询的过滤条件（不可变；全部来自服务端校验后入参）。"""

    orderBinding: ResolvedBinding
    receiptBinding: ResolvedBinding
    capabilities: InstanceBindingCapabilities
    orgCodes: tuple[str, ...] = ()
    supplierKeys: tuple[str, ...] = ()
    materialKeys: tuple[str, ...] = ()
    dateFrom: str | None = None
    dateTo: str | None = None
    monthsBack: int = 12
    minOverdueDays: int | None = None
    overdueOnly: bool = False

    def __post_init__(self) -> None:
        validateDateArg(self.dateFrom, "dateFrom")
        validateDateArg(self.dateTo, "dateTo")
        if self.dateFrom and not self.dateTo:
            raise ValidationError("给出 dateFrom 时必须同时给出 dateTo")
        if self.dateTo and not self.dateFrom:
            raise ValidationError("给出 dateTo 时必须同时给出 dateFrom")
        if self.monthsBack < MONTHS_BACK_MIN or self.monthsBack > MONTHS_BACK_MAX:
            raise ValidationError(
                f"monthsBack 必须在 {MONTHS_BACK_MIN}..{MONTHS_BACK_MAX}"
            )
        if self.minOverdueDays is not None and self.minOverdueDays < 0:
            raise ValidationError("minOverdueDays 不能为负")

    def windowSql(self, today: date, alias: str = "O") -> str:
        orderDate = f"{alias}.{self.orderBinding.column('ORDER_DATE')}"
        if self.dateFrom and self.dateTo:
            return dateWindowPredicate(
                orderDate,
                date.fromisoformat(self.dateFrom),
                date.fromisoformat(self.dateTo),
            )
        since, until = monthsBackWindow(today, self.monthsBack)
        return dateWindowPredicate(orderDate, since, until)


def _literalList(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{escapeLiteral(value)}'" for value in values)


def _rawOpenQty(
    filters: ControlledInstanceFilters, dialect: SqlDialect
) -> str:
    """订单量 - 净收货（未做 0 下限）。"""
    order = filters.orderBinding
    received = dialect.coalesce("R.RECEIVED_QTY", "0")
    return f"O.{order.column('PO_QTY')} - {received}"


def _openQty(filters: ControlledInstanceFilters, dialect: SqlDialect) -> str:
    """未交数量（下限 0，任务书「最低为 0」）。"""
    raw = _rawOpenQty(filters, dialect)
    return f"CASE WHEN ({raw}) < 0 THEN 0 ELSE ({raw}) END"


def _receiptJoin(filters: ControlledInstanceFilters, today: date) -> str:
    order = filters.orderBinding
    receipt = filters.receiptBinding
    orgProp = filters.capabilities.orgProperty
    unitCapability = filters.capabilities.unitCapability
    poNoSubquery = (
        f"SELECT PO.{order.column('PO_NO')} FROM {order.qualifiedTable()} PO"
        f" WHERE {filters.windowSql(today, alias='PO')}"
    )
    # 收货侧也绑定了单位属性 ⇒ 收货聚合同样按单位分组（跨单位收货量不抵减）。
    groupColumns = (
        (orgProp, *((unitCapability.unitProperty,) if unitCapability.hasReceiptUnit else ()))
    )
    aggregate = receiptAggregate(
        receipt,
        poNoSubquery=poNoSubquery,
        groupColumns=groupColumns,
    )
    join = (
        f" LEFT JOIN {aggregate} R"
        f" ON R.PO_NO = O.{order.column('PO_NO')}"
        f" AND R.PO_LINE_NO = O.{order.column('PO_LINE_NO')}"
        f" AND R.{orgProp} = O.{order.column(orgProp)}"
    )
    if unitCapability.hasReceiptUnit:
        join += (
            f" AND R.{unitCapability.unitProperty}"
            f" = O.{unitCapability.orderUnitColumn}"
        )
    return join


def _statusPredicate(
    filters: ControlledInstanceFilters, dialect: SqlDialect
) -> str:
    order = filters.orderBinding
    statusCol = order.column(filters.capabilities.statusProperty)
    expr = dialect.coalesce(f"UPPER(O.{statusCol})", "''")
    closed = _literalList(CLOSED_STATUS_VALUES)
    return f"{expr} NOT IN ({closed})"


def _filterPredicates(
    filters: ControlledInstanceFilters, dialect: SqlDialect, today: date
) -> list[str]:
    order = filters.orderBinding
    clauses = [
        filters.windowSql(today, alias="O"),
        _statusPredicate(filters, dialect),
    ]
    if filters.orgCodes:
        orgCol = order.column(filters.capabilities.orgProperty)
        clauses.append(f"O.{orgCol} IN ({_literalList(filters.orgCodes)})")
    if filters.supplierKeys:
        clauses.append(
            f"O.{order.column('SUPPLIER_CODE')} IN "
            f"({_literalList(filters.supplierKeys)})"
        )
    if filters.materialKeys:
        clauses.append(
            f"O.{order.column('ITEM_CODE')} IN "
            f"({_literalList(filters.materialKeys)})"
        )
    return clauses


def _baseWhere(
    filters: ControlledInstanceFilters, dialect: SqlDialect, today: date
) -> str:
    return " AND ".join(_filterPredicates(filters, dialect, today))


def _overdueDaysExpr(
    filters: ControlledInstanceFilters, dialect: SqlDialect, today: date
) -> str:
    order = filters.orderBinding
    todayLit = f"DATE '{today.isoformat()}'"
    return dialect.overdueDays(todayLit, "O." + order.column("EXP_RCV_DATE"))


def _overduePredicate(
    filters: ControlledInstanceFilters, dialect: SqlDialect, today: date
) -> str:
    return f"{_overdueDaysExpr(filters, dialect, today)} > 0"


def _openActivePredicates(
    filters: ControlledInstanceFilters, dialect: SqlDialect
) -> list[str]:
    openQty = _openQty(filters, dialect)
    return [
        f"({openQty}) > 0",
        f"({openQty}) < {OPEN_QTY_SANITY_MAX}",
    ]


def _lineSelectColumns(
    filters: ControlledInstanceFilters, dialect: SqlDialect, today: date
) -> str:
    order = filters.orderBinding
    caps = filters.capabilities
    todayLit = f"DATE '{today.isoformat()}'"
    overdue = dialect.overdueDays(todayLit, "O." + order.column("EXP_RCV_DATE"))
    received = dialect.coalesce("R.RECEIVED_QTY", "0")
    columns = [
        f"O.{order.column('PO_NO')} AS PO_NO",
        f"O.{order.column('PO_LINE_NO')} AS PO_LINE_NO",
        f"O.{order.column(caps.orgProperty)} AS ORG_CODE",
        f"O.{order.column('ITEM_CODE')} AS ITEM_CODE",
        f"O.{order.column('SUPPLIER_CODE')} AS SUPPLIER_CODE",
        f"O.{order.column(caps.unitCapability.unitProperty)} AS UNIT",
        f"O.{order.column('PO_QTY')} AS ORDERED_QTY",
        f"{received} AS RECEIVED_QTY",
        f"{_openQty(filters, dialect)} AS OPEN_QTY",
        f"O.{order.column('EXP_RCV_DATE')} AS EXPECTED_DATE",
        f"{overdue} AS OVERDUE_DAYS",
        f"O.{order.column(caps.statusProperty)} AS LINE_STATUS",
    ]
    if caps.amountProperty is not None:
        columns.append(
            f"O.{order.column(caps.amountProperty)} AS ORDER_AMT"
        )
    return ",\n       ".join(columns)


def _fromBlock(filters: ControlledInstanceFilters, today: date) -> str:
    order = filters.orderBinding
    return (
        f"FROM {order.qualifiedTable()} O"
        f"{_receiptJoin(filters, today)}"
    )


def buildControlledSummarySql(
    filters: ControlledInstanceFilters, *, today: date, dialect: str
) -> str:
    """受控指标汇总：普通未交 / 逾期 / 缺日期 / 异常行分别计数。

    **按单位分组**（``UNIT_GROUPING``）：汇总**一行一个单位** ⇒ 调用方不得
    跨行相加（不同单位不直接加总）；单一单位时与既有单行结果逐值一致。
    """
    d = SqlDialect(dialect)
    openQty = _openQty(filters, d)
    overdueDays = _overdueDaysExpr(filters, d, today)
    where = _baseWhere(filters, d, today)
    unitColumn = (
        f"O.{filters.orderBinding.column(filters.capabilities.unitCapability.unitProperty)}"
    )
    innerColumns = ",\n         ".join(
        [
            f"O.{filters.orderBinding.column('PO_NO')} AS PO_NO",
            f"O.{filters.orderBinding.column('PO_LINE_NO')} AS PO_LINE_NO",
            f"O.{filters.orderBinding.column(filters.capabilities.orgProperty)} AS ORG_CODE",
            f"{unitColumn} AS UNIT",
            f"({openQty}) AS OPEN_QTY",
            f"O.{filters.orderBinding.column('EXP_RCV_DATE')} AS EXPECTED_DATE",
            f"({overdueDays}) AS OVERDUE_DAYS",
        ]
    )
    active = f"OPEN_QTY > 0 AND OPEN_QTY < {OPEN_QTY_SANITY_MAX}"
    return f"""
SELECT
  UNIT,
  SUM(CASE WHEN {active} THEN 1 ELSE 0 END) AS OPEN_LINES,
  {d.coalesce(f"SUM(CASE WHEN {active} THEN OPEN_QTY ELSE 0 END)", "0")} AS OPEN_QTY,
  SUM(CASE WHEN {active} AND OVERDUE_DAYS > 0 THEN 1 ELSE 0 END) AS OVERDUE_LINES,
  {d.coalesce(f"SUM(CASE WHEN {active} AND OVERDUE_DAYS > 0 THEN OPEN_QTY ELSE 0 END)", "0")} AS OVERDUE_QTY,
  SUM(CASE WHEN {active} AND (EXPECTED_DATE IS NULL OR OVERDUE_DAYS <= 0) THEN 1 ELSE 0 END) AS NORMAL_OPEN_LINES,
  {d.coalesce(f"SUM(CASE WHEN {active} AND (EXPECTED_DATE IS NULL OR OVERDUE_DAYS <= 0) THEN OPEN_QTY ELSE 0 END)", "0")} AS NORMAL_OPEN_QTY,
  SUM(CASE WHEN {active} AND EXPECTED_DATE IS NULL THEN 1 ELSE 0 END) AS MISSING_DATE_LINES,
  SUM(CASE WHEN OPEN_QTY >= {OPEN_QTY_SANITY_MAX} THEN 1 ELSE 0 END) AS EXCLUDED_ROWS
FROM (
  SELECT {innerColumns}
  {_fromBlock(filters, today)}
  WHERE {where}
) t
GROUP BY UNIT""".strip()


def _linesWhere(
    filters: ControlledInstanceFilters, dialect: SqlDialect, today: date
) -> str:
    clauses = [
        _baseWhere(filters, dialect, today),
        *_openActivePredicates(filters, dialect),
    ]
    if filters.overdueOnly:
        clauses.append(_overduePredicate(filters, dialect, today))
    elif filters.minOverdueDays:
        todayLit = f"DATE '{today.isoformat()}'"
        overdue = dialect.overdueDays(
            todayLit, "O." + filters.orderBinding.column("EXP_RCV_DATE")
        )
        clauses.append(f"{overdue} >= {int(filters.minOverdueDays)}")
    return " AND ".join(clauses)


def buildControlledCountSql(
    filters: ControlledInstanceFilters, *, today: date, dialect: str
) -> str:
    """明细总行数（与分页查询同口径；合计独立于当前页）。"""
    d = SqlDialect(dialect)
    return (
        f"SELECT COUNT(*) AS TOTAL_ROWS {_fromBlock(filters, today)} "
        f"WHERE {_linesWhere(filters, d, today)}"
    )


def buildControlledLinesSql(
    filters: ControlledInstanceFilters,
    *,
    today: date,
    dialect: str,
    limit: int,
    offset: int,
) -> str:
    """受控明细（稳定分页：ORDER BY 含唯一行键 org+po+line）。"""
    d = SqlDialect(dialect)
    bounded = max(1, min(int(limit), MAX_INSTANCE_PAGE_SIZE, MAX_LIMIT * 4))
    boundedOffset = max(0, int(offset))
    selectColumns = _lineSelectColumns(filters, d, today)
    order = (
        "ORDER BY OPEN_QTY DESC, ORG_CODE ASC, PO_NO ASC, PO_LINE_NO ASC"
    )
    return (
        f"SELECT {selectColumns}\n"
        f"{_fromBlock(filters, today)}\n"
        f"WHERE {_linesWhere(filters, d, today)}\n"
        f"{order}\n"
        f"{d.tail(bounded, boundedOffset)}"
    )


def buildControlledExcludedSql(
    filters: ControlledInstanceFilters,
    *,
    today: date,
    dialect: str,
    limit: int = MAX_EXCLUDED_ROWS,
) -> str:
    """异常行（OPEN_QTY ≥ 1e6）：**单列展示**（不隐去异常，也不混进合计）。"""
    d = SqlDialect(dialect)
    raw = _rawOpenQty(filters, d)
    order = filters.orderBinding
    columns = [
        f"O.{order.column('PO_NO')} AS PO_NO",
        f"O.{order.column('PO_LINE_NO')} AS PO_LINE_NO",
        f"O.{order.column(filters.capabilities.orgProperty)} AS ORG_CODE",
        f"O.{order.column('PO_QTY')} AS ORDERED_QTY",
        f"({raw}) AS OPEN_QTY",
    ]
    bounded = max(1, min(int(limit), MAX_EXCLUDED_ROWS))
    return (
        f"SELECT {', '.join(columns)}\n"
        f"{_fromBlock(filters, today)}\n"
        f"WHERE {_baseWhere(filters, d, today)} AND ({raw}) >= {OPEN_QTY_SANITY_MAX}\n"
        f"ORDER BY ORG_CODE ASC, PO_NO ASC, PO_LINE_NO ASC\n"
        f"{d.tail(bounded)}"
    )
