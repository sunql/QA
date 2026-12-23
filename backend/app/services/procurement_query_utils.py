"""采购只读工具的通用 SQL 碎片（2026-11-25 从 `agent_tools_procurement` 抽出）。

只放**纯函数 / 常量**：不读写数据库、不依赖模块内状态，供
`agent_tools_procurement` 与 `pending_delivery_query` 共用，避免拆模块时
复制一份「方言 / 转义 / 月份偏移」而慢慢漂移。
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any

from app.services.procurement_unit_capability import (
    UNIT_CAPABILITY_REASONS,
    UnitCapability,
    UnitCapabilityUnavailable,
    probeUnitGaps,
    resolveUnitCapability,
)

if TYPE_CHECKING:
    from app.services.ontology_binding_resolver import ResolvedBinding

#: 单次只读查询的行数上限（防大结果集拖垮只读适配器）。
MAX_LIMIT = 50
MONTHS_BACK_MIN, MONTHS_BACK_MAX = 1, 36

#: 归属（组织）属性名候选（本体属性名；物理列名只从绑定取）。
#:
#: ``COM_CODE`` 是**生产 THBI 本体里已存在的**公司/组织维度属性：订单行与收货行
#: **同名**（``DWD_PURCHASE_ORDER_DTL.COM_CODE`` / ``DWD_GOODS_RECEIPT_DTL.COM_CODE``），
#: 且与 ``DIM_FACILITY.LEGCPY_0``（公司编码）对齐 ⇒ 天然满足「两侧组织属性同名」的
#: 判定约束（``resolveQueryBindingCapabilities`` 判 ``receiptOrg != orgProperty`` 即拒）。
#: 加它只是**承认既有属性也能担任该角色**，不复制绑定数据、不新增判定逻辑。
#:
#: ⚠ 名单**顺序敏感**（``_firstBound`` 取第一个命中项）⇒ ``COM_CODE`` 放在
#: ``ORG_CODE`` 之后：既有夹具（绑 ``ORG_CODE``）解析结果不变。
ORG_PROPERTY_CANDIDATES = (
    "ORG_CODE",
    "COM_CODE",
    "COMPANY_CODE",
    "ORGANIZATION_CODE",
    "PUR_ORG_CODE",
)
#: 行状态属性名候选（关闭 / 取消行排除）。
STATUS_PROPERTY_CANDIDATES = (
    "LINE_STATUS",
    "ORDER_STATUS",
    "STATUS_CODE",
    "ORDER_LINE_STATUS",
)
#: 来源系统属性名候选（净收货按来源 → 组织 → 订单号 → 行号汇总）。
SOURCE_PROPERTY_CANDIDATES = (
    "SOURCE_SYSTEM",
    "SOURCE_SYSTEM_CODE",
    "SRC_SYSTEM",
)
#: 关闭态字面量（统一大写比较；与 ONT-04 受控实例查询同口径）。
CLOSED_STATUS_VALUES = (
    "CLOSED",
    "CLOSE",
    "CANCELLED",
    "CANCELED",
    "已关闭",
)

#: 三类能力原因码的**上报顺序**（主码取第一个，其余进 ``details.missing``）。
#:
#: 顺序 = 组织 → 状态 → 来源 → 单位：与既有判定顺序一致（**不改既有主码**），
#: 而**全部**缺失原因码都随错误一起上报 ⇒ 三个原因码互不遮蔽
#: （缺单位不再因为「也缺组织」而被完全遮住）。
CAPABILITY_REASON_ORDER: tuple[str, ...] = (
    "BINDING_MISSING_ORG_KEY",
    "BINDING_MISSING_STATUS",
    "BINDING_MISSING_SOURCE_KEY",
) + UNIT_CAPABILITY_REASONS


#: 单位缺口的人读文案（附带在组织/状态/来源缺口旁，供补录方一次看全）。
_UNIT_GAP_MESSAGES: dict[str, str] = {
    "BINDING_MISSING_UNIT": "订单行绑定缺少单位属性（不同单位不直接加总 ⇒ 无法判定数量口径）",
    "BINDING_UNIT_KEY_MISMATCH": "收货行与订单行的单位属性不同名且未在口径配对表中 ⇒ 无法判定数量口径",
}


@dataclass(frozen=True)
class CapabilityGap:
    """一条能力缺口（原因码 + 人读文案）。"""

    reason: str
    message: str


class QueryBindingCapabilityError(Exception):
    """绑定无法表达查询口径（缺组织/状态/来源键）⇒ fail-closed，不猜。"""

    def __init__(
        self,
        reason: str,
        message: str,
        gaps: tuple[CapabilityGap, ...] = (),
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message
        #: **全部**缺口（不遮蔽：同时缺多项时逐项列出，``reason``/``message`` 仍是第一项）。
        self.gaps: tuple[CapabilityGap, ...] = gaps or (CapabilityGap(reason, message),)

    @property
    def reasons(self) -> tuple[str, ...]:
        """全部缺失原因码（按判定顺序）。"""
        return tuple(gap.reason for gap in self.gaps)


@dataclass(frozen=True)
class QueryBindingCapabilities:
    """受控查询依赖的绑定能力（组织 / 状态必需；来源可选但两侧须一致）。"""

    orgProperty: str
    statusProperty: str
    sourceProperty: str | None = None


def _firstBound(
    binding: ResolvedBinding, candidates: tuple[str, ...]
) -> str | None:
    for name in candidates:
        if name in binding.columns:
            return name
    return None


def resolveQueryBindingCapabilities(
    orderBinding: ResolvedBinding, receiptBinding: ResolvedBinding
) -> QueryBindingCapabilities:
    """校验绑定能否表达「组织键 + 关闭行 + 来源键」；不能则明确拒绝。

    与 ONT-04 ``resolveInstanceBindingCapabilities`` 共用同一份实现：
    - 缺组织键/收货侧无同口径组织键 ⇒ ``BINDING_MISSING_ORG_KEY``；
    - 缺行状态键 ⇒ ``BINDING_MISSING_STATUS``；
    - 来源键一侧有另一侧无（或两侧名称不一致）⇒ ``BINDING_MISSING_SOURCE_KEY``；
    - 两侧都无来源键 ⇒ 按组织键汇总（单来源等价；不猜多来源）。

    **缺项全收（不遮蔽）**：同时缺组织键与状态键时，两个原因码都出现在
    ``QueryBindingCapabilityError.reasons`` 里（``reason`` 仍是优先级最高的
    那个）⇒ 补录方一次就能看到要补哪几项，不必修一个再发现下一个。
    """
    missing: list[tuple[str, str]] = []
    orgProperty = _firstBound(orderBinding, ORG_PROPERTY_CANDIDATES)
    if orgProperty is None:
        missing.append(
            (
                "BINDING_MISSING_ORG_KEY",
                "订单行绑定缺少组织键属性（无法区分跨组织同号订单 ⇒ 拒绝歧义）",
            )
        )
    else:
        receiptOrg = _firstBound(receiptBinding, ORG_PROPERTY_CANDIDATES)
        if receiptOrg != orgProperty:
            missing.append(
                (
                    "BINDING_MISSING_ORG_KEY",
                    "收货行绑定缺少同口径组织键属性（无法按组织汇总净收货）",
                )
            )
    statusProperty = _firstBound(orderBinding, STATUS_PROPERTY_CANDIDATES)
    if statusProperty is None:
        missing.append(
            (
                "BINDING_MISSING_STATUS",
                "订单行绑定缺少行状态属性（无法排除关闭行 ⇒ 保持歧义数据不可操作）",
            )
        )
    orderSource = _firstBound(orderBinding, SOURCE_PROPERTY_CANDIDATES)
    receiptSource = _firstBound(receiptBinding, SOURCE_PROPERTY_CANDIDATES)
    if orderSource != receiptSource:
        missing.append(
            (
                "BINDING_MISSING_SOURCE_KEY",
                "订单行与收货行的来源系统键不一致或缺失（无法按来源汇总净收货 ⇒ 拒绝歧义）",
            )
        )
    if missing:
        reason, message = missing[0]
        gaps = [CapabilityGap(code, text) for code, text in missing]
        # ⭐ **附带单位缺口**（补录方一次看全要补哪几项），但**不抢先抛单位错**：
        # 执行顺序是「入口能力判定 → 表 ACL 守卫(403) → 单位判定(builder)」；
        # 单位错若在入口就抛 ⇒ 会**抢在 ACL 之前** ⇒ 破坏「权限边界优先」的安全语义
        # （表都无权访问时应报 403 越权，而不是 422 口径缺失）。
        for unitReason in probeUnitGaps(orderBinding, receiptBinding):
            if unitReason not in {gap.reason for gap in gaps}:
                gaps.append(CapabilityGap(unitReason, _UNIT_GAP_MESSAGES[unitReason]))
        raise QueryBindingCapabilityError(reason, message, tuple(gaps))
    return QueryBindingCapabilities(
        orgProperty=orgProperty,
        statusProperty=statusProperty,
        sourceProperty=orderSource,
    )


class ProcurementCapabilityError(Exception):
    """采购只读三类能力（组织 / 状态 / 来源 + 单位）缺口。

    **一次判定、全部上报**：同时缺多项时，``missing`` 列出**每一个**缺失原因码
    ⇒ 组织 / 状态 / 单位三个码互不遮蔽（缺单位不会因「也缺组织」而看不见）。
    """

    def __init__(
        self,
        reason: str,
        message: str,
        missing: tuple[str, ...],
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message
        #: 全部缺失原因码（按 :data:`CAPABILITY_REASON_ORDER` 排序）。
        self.missing: tuple[str, ...] = missing


def resolveProcurementCapabilities(
    orderBinding: ResolvedBinding, receiptBinding: ResolvedBinding
) -> tuple[QueryBindingCapabilities, UnitCapability]:
    """采购只读**三类能力一次判定**（组织 / 状态 / 来源 + 单位）。

    判定口径仍由既有两份单源实现给出（:func:`resolveQueryBindingCapabilities`
    与 ``procurement_unit_capability.resolveUnitCapability``）；本函数只负责
    **合并与排序**，不重写任何判定 ⇒ 待到货面与 ONT-04 受控实例查询面
    拿到**同一份**缺口清单 ⇒ 原因码互不遮蔽。

    顺序见 :data:`CAPABILITY_REASON_ORDER`（主码取第一个，其余进 ``missing``）。
    缺项 ⇒ 抛 :class:`ProcurementCapabilityError`（由各面映射成自己的错误形状）。
    """
    gaps: list[CapabilityGap] = []
    capabilities: QueryBindingCapabilities | None = None
    unitCapability: UnitCapability | None = None
    try:
        capabilities = resolveQueryBindingCapabilities(orderBinding, receiptBinding)
    except QueryBindingCapabilityError as exc:
        gaps.extend(exc.gaps)
    try:
        unitCapability = resolveUnitCapability(orderBinding, receiptBinding)
    except UnitCapabilityUnavailable as exc:
        gaps.append(CapabilityGap(exc.reason, exc.message))
    if gaps:
        byReason = {gap.reason: gap for gap in gaps}
        ordered = [
            byReason[code] for code in CAPABILITY_REASON_ORDER if code in byReason
        ]
        ordered.extend(
            gap for gap in gaps if gap.reason not in CAPABILITY_REASON_ORDER
        )
        primary = ordered[0]
        detail = "；".join(f"{gap.reason}（{gap.message}）" for gap in ordered)
        raise ProcurementCapabilityError(
            primary.reason,
            f"绑定缺少查询口径所需能力（{detail}）",
            tuple(gap.reason for gap in ordered),
        )
    return capabilities, unitCapability


#: 行级欠交量上限（spec 4.4）：≥ 1e6 判为源侧录入错误的脏行，剔除并显式计数。
#:
#: ⚠ 判据是**欠交量**（`PO_QTY - RECEIVED`），不是**订购量**：大额订购是真实业务
#: （spec 4.2 明确拒绝按订购量剔行）。待到货与到货跟踪两个工具**共用**本常量，
#: 两侧各写一份会让「同口径」的承诺慢慢漂移。
OPEN_QTY_SANITY_MAX = 1_000_000


def escapeLiteral(value: str) -> str:
    """字面量转义（单引号翻倍；模板参数只接受标识符级输入）。"""
    return value.replace("'", "''")


def shiftMonths(base: date, months: int) -> date:
    """date 偏移 N 月（无 dateutil 依赖；月末夹齐：11-30 减 3 月 = 08-31；N 可负）。"""
    total = base.year * 12 + (base.month - 1) + months
    year, monthIndex = divmod(total, 12)
    month = monthIndex + 1
    day = min(base.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def minusMonths(base: date, months: int) -> date:
    """date - N 月（`shiftMonths` 的减法形态，保留既有调用点语义）。"""
    return shiftMonths(base, -months)


def monthsBackWindow(today: date, monthsBack: int) -> tuple[date, date]:
    """近 N 月窗口：`[today - N 月, today)`（左闭右开，spec 4.3）。"""
    return minusMonths(today, monthsBack), today


def dateWindowPredicate(column: str, dateFrom: date, dateTo: date) -> str:
    """时间窗谓词：`column` 落在 `[dateFrom, dateTo)`（左闭右开，spec 4.3）。

    两个采购工具共用同一构造：待到货曾是闭区间、到货跟踪是左闭右开 ⇒
    末日订单在两者间被算进/算不进，同一份数据两个数字。
    """
    return (
        f"{column} >= DATE '{dateFrom.isoformat()}'"
        f" AND {column} < DATE '{dateTo.isoformat()}'"
    )


def colValue(row: Any, name: str) -> Any:
    """**大小写不敏感**地取列值。

    ⚠️ Oracle 的 ``cursor.description`` 返回大写标识符，而 ``business_db_pool``
    统一把它们**小写化** ⇒ 用大写 key 去 get **永远拿到 None**
    （2026-11-22 实测踩到，见 `agent_tools_procurement._col` 的完整说明）。
    """
    if not isinstance(row, dict):
        return None
    if name in row:
        return row[name]
    lowered = name.lower()
    for key, value in row.items():
        if isinstance(key, str) and key.lower() == lowered:
            return value
    return None


class SqlDialect:
    """SQL 的方言碎片（2026-11-24 生产实测：切 MySQL 源 500）。

    根因：builder 硬编码 Oracle 方言，而场景槽位（datasourceId）可切到
    MySQL 源——派生表无别名（MySQL 1248）、NVL/TRUNC 不存在。
    只分叉差异构造，其余模板两边共用；派生表别名统一用**无 AS 裸别名**
    （Oracle 不允许 ``AS`` 表别名，裸别名两边合法）。
    其余方言（如 postgresql）回落 Oracle 分支——不预期出现在采购影子表；
    真出现时错误语义同现在（fail loud），不做静默适配。
    """

    def __init__(self, name: str) -> None:
        self.name = name

    def overdueDays(self, todayLit: str, col: str) -> str:
        """今天 - 预期到货日的天数差。"""
        if self.name == "mysql":
            return f"DATEDIFF({todayLit}, {col})"
        if self.name == "postgresql":
            return f"({todayLit} - CAST({col} AS DATE))"
        return f"TRUNC({todayLit}) - TRUNC({col})"

    def coalesce(self, expr: str, default: str) -> str:
        if self.name in ("mysql", "postgresql"):
            return f"COALESCE({expr}, {default})"
        return f"NVL({expr}, {default})"

    def tail(self, limit: int, offset: int = 0) -> str:
        """行数限制（+ 可选偏移）：MySQL 8.0.19 以下不支持 FETCH FIRST，统一 LIMIT 更稳。

        Oracle 12c+：``OFFSET m ROWS FETCH FIRST n ROWS ONLY``；
        MySQL / PostgreSQL：``LIMIT n OFFSET m``（注意顺序与 Oracle 相反）。

        ⚠️ **Oracle 的子句顺序是固定的**（12c ``row_limiting_clause`` =
        ``[offset_clause] [fetch_clause]``）⇒ 写成
        ``FETCH FIRST n ROWS ONLY OFFSET m`` 会得到 **ORA-00907**（语法错误），
        **任何带 offset 的分页查询都必炸** ⇒ 偏移必须排在 ``FETCH FIRST`` **之前**
        （V1.5.1 INT-06 三库对照发现并修复）。
        """
        if self.name in ("mysql", "postgresql"):
            base = f"LIMIT {int(limit)}"
            return f"{base} OFFSET {int(offset)}" if offset else base
        if offset:
            return (
                f"OFFSET {int(offset)} ROWS FETCH FIRST {int(limit)} ROWS ONLY"
            )
        return f"FETCH FIRST {int(limit)} ROWS ONLY"

    @staticmethod
    def fromAdapter(adapter: Any) -> SqlDialect:
        """从 adapter 读方言；Oracle 适配器（或测试桩）缺属性 ⇒ 回落 oracle。"""
        name = str(getattr(adapter, "dialect", "") or "oracle").lower()
        if name not in ("mysql", "oracle", "postgresql"):
            name = "oracle"
        return SqlDialect(name)


def receiptAggregate(
    receipt: ResolvedBinding,
    *,
    includeItemDesc: bool = False,
    includeRcvDate: bool = False,
    poNoSubquery: str | None = None,
    groupColumns: tuple[str, ...] = (),
) -> str:
    """收货子查询：按 PO_NO+PO_LINE_NO（+可选归属列）聚合已收量（采购工具共用）。

    - `includeItemDesc` / `includeRcvDate`：明细展示用的物料名与最后收货日
      （只有到货跟踪需要；待到货只取数量 ⇒ 聚合并集更小）；
    - `poNoSubquery`：`SELECT ... PO_NO FROM <订单行> WHERE <窗口>`，把聚合
      收敛到窗口内出现过的订单（semi-join）——否则每次汇总都全表 GROUP BY
      整张收货明细（欢迎态热路径）；
    - `groupColumns`（V1.4 ONT-04）：**归属列**（如 ``ORG_CODE``）一并进
      SELECT 与 GROUP BY ⇒ 跨组织同号订单行不会被汇到同一个已收量里。
      默认空元组 ⇒ 输出与既有实现逐字节一致。
    """
    poNo = receipt.column("PO_NO")
    poLine = receipt.column("PO_LINE_NO")
    groupColumns = tuple(name for name in groupColumns if name)
    selects = [
        f"{poNo} AS PO_NO",
        f"{poLine} AS PO_LINE_NO",
        *(f"{receipt.column(name)} AS {name}" for name in groupColumns),
        f"SUM({receipt.column('RCV_QTY_STU')}) AS RECEIVED_QTY",
    ]
    if includeItemDesc:
        selects.append(f"MAX({receipt.column('ITEM_DESC')}) AS ITEM_DESC")
    if includeRcvDate:
        selects.append(f"MAX({receipt.column('RCV_DATE')}) AS RECEIPT_DATE")
    where = "" if poNoSubquery is None else f" WHERE {poNo} IN ({poNoSubquery})"
    groupBy = ", ".join([poNo, poLine, *(receipt.column(name) for name in groupColumns)])
    return (
        f"(SELECT {', '.join(selects)}"
        f" FROM {receipt.qualifiedTable()}{where}"
        f" GROUP BY {groupBy})"
    )
