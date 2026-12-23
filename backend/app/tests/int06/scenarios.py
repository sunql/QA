"""INT-06 · 三库对照场景（SQL 一律由**生产 builder** 生成）。

⚠️ **不另写统计口径**：本模块只做三件事——

1. 用 ``object_instance_query`` 的生产 builder（``buildControlledSummarySql`` /
   ``buildControlledCountSql`` / ``buildControlledLinesSql``）按方言生成 SQL；
2. 描述每个场景的**归一化列**（用于跨库摘要比对）；
3. 给出场景的**业务期望**（引用 :data:`snapshot.TRUTH_ANCHORS`，不重算口径）。

⇒ 三库跑的是**同一份生产 SQL 构形**（仅方言碎片不同），差异只可能来自数据库。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.object_instance_query import (
    ControlledInstanceFilters,
    InstanceBindingCapabilities,
    buildControlledCountSql,
    buildControlledLinesSql,
    buildControlledSummarySql,
    resolveInstanceBindingCapabilities,
)
from app.services.ontology_binding_resolver import ResolvedBinding
from app.tests.int06 import snapshot

#: 汇总结果的归一化列（顺序固定）。
SUMMARY_COLUMNS: tuple[tuple[str, str], ...] = (
    ("UNIT", "text"),
    ("OPEN_LINES", "integer"),
    ("OPEN_QTY", "decimal"),
    ("OVERDUE_LINES", "integer"),
    ("OVERDUE_QTY", "decimal"),
    ("NORMAL_OPEN_LINES", "integer"),
    ("NORMAL_OPEN_QTY", "decimal"),
    ("MISSING_DATE_LINES", "integer"),
    ("EXCLUDED_ROWS", "integer"),
)

#: 明细结果的归一化列（顺序固定）。
LINE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("PO_NO", "text"),
    ("PO_LINE_NO", "integer"),
    ("ORG_CODE", "text"),
    ("ITEM_CODE", "text"),
    ("SUPPLIER_CODE", "text"),
    ("UNIT", "text"),
    ("ORDERED_QTY", "decimal"),
    ("RECEIVED_QTY", "decimal"),
    ("OPEN_QTY", "decimal"),
    ("EXPECTED_DATE", "date"),
    ("OVERDUE_DAYS", "integer"),
    ("LINE_STATUS", "text"),
    ("ORDER_AMT", "decimal"),
)

#: 时刻场景的归一化列。
INSTANT_COLUMNS: tuple[tuple[str, str], ...] = (
    ("PO_NO", "text"),
    ("ORDER_TS", "instant"),
    ("PROMISE_TS", "instant"),
)


@dataclass(frozen=True)
class Scenario:
    """一个对照场景（id / 标题 / 归一化列 / SQL）。"""

    id: str
    title: str
    columns: tuple[tuple[str, str], ...]
    sql: str
    #: 该场景归属的验收编号（C01–C09）。
    covers: str


def snapshotBindings(
    dialect: str, *, schema: str | None = None
) -> tuple[ResolvedBinding, ResolvedBinding]:
    """快照的订单行 / 收货行绑定（**与 ONT-04 夹具同构**）。

    ⚠️ 收货侧**不绑单位列** ⇒ 与 ONT-04 一致（收货量按标准单位计），
    避免三库在「跨单位抵减」上引入额外口径分歧。
    """
    names = snapshot.DIALECT_NAMES[dialect]
    target = schema or names["schema"]
    order = ResolvedBinding(
        className="INT06_ORDER",
        datasourceId=1,
        schemaName=target,
        sourceTable=snapshot.ORDER_TABLE,
        columns={
            "PO_NO": "PO_NO",
            "PO_LINE_NO": "PO_LINE_NO",
            "PO_QTY": "PO_QTY",
            "ORDER_DATE": "ORDER_DATE",
            "SUPPLIER_CODE": "SUPPLIER_CODE",
            "EXP_RCV_DATE": "EXP_RCV_DATE",
            "ITEM_CODE": "ITEM_CODE",
            "ORG_CODE": "ORG_CODE",
            "LINE_STATUS": "LINE_STATUS",
            "ORDER_AMT": "ORDER_AMT",
            "UNIT": "UNIT",
        },
    )
    receipt = ResolvedBinding(
        className="INT06_RECEIPT",
        datasourceId=1,
        schemaName=target,
        sourceTable=snapshot.RECEIPT_TABLE,
        columns={
            "PO_NO": "PO_NO",
            "PO_LINE_NO": "PO_LINE_NO",
            "RCV_QTY_STU": "RCV_QTY_STU",
            "ORG_CODE": "ORG_CODE",
        },
    )
    return order, receipt


def snapshotCapabilities(
    dialect: str, *, schema: str | None = None
) -> InstanceBindingCapabilities:
    """快照绑定的能力判定（组织 / 状态 / 单位）。"""
    order, receipt = snapshotBindings(dialect, schema=schema)
    return resolveInstanceBindingCapabilities(order, receipt)


def snapshotFilters(
    dialect: str,
    *,
    schema: str | None = None,
    orgCodes: tuple[str, ...] = (),
    supplierKeys: tuple[str, ...] = (),
    overdueOnly: bool = False,
    dateFrom: str | None = None,
    dateTo: str | None = None,
) -> ControlledInstanceFilters:
    """构造受控过滤（组织 / 供应商 / 逾期 / 显式时间窗）。"""
    order, receipt = snapshotBindings(dialect, schema=schema)
    capabilities = resolveInstanceBindingCapabilities(order, receipt)
    return ControlledInstanceFilters(
        orderBinding=order,
        receiptBinding=receipt,
        capabilities=capabilities,
        orgCodes=orgCodes,
        supplierKeys=supplierKeys,
        overdueOnly=overdueOnly,
        dateFrom=dateFrom,
        dateTo=dateTo,
        monthsBack=snapshot.MONTHS_BACK,
    )


def _lineKey(row: dict[str, Any]) -> str:
    """明细行键（组织:订单:行号）——与 ONT-04 的 ``rowKey`` 同构。"""
    def _v(name: str) -> str:
        raw = snapshot._pick(row, name)
        return "" if raw is None else str(raw)

    return f"{_v('ORG_CODE')}:{_v('PO_NO')}:{_v('PO_LINE_NO')}"


def lineKeys(rows: list[dict[str, Any]]) -> list[str]:
    """明细行键列表（保持 SQL 的 ORDER BY 顺序）。"""
    return [_lineKey(row) for row in rows]


def scenarios(
    dialect: str, *, schema: str | None = None
) -> list[Scenario]:
    """该方言的**全部对照场景**（SQL 已按方言生成）。"""
    today = snapshot.FIXED_TODAY
    names = snapshot.DIALECT_NAMES[dialect]
    target = schema or names["schema"]
    shadow = names["other"]

    def _summary(**kwargs: Any) -> str:
        return buildControlledSummarySql(
            snapshotFilters(dialect, schema=schema, **kwargs),
            today=today,
            dialect=dialect,
        )

    def _count(**kwargs: Any) -> str:
        return buildControlledCountSql(
            snapshotFilters(dialect, schema=schema, **kwargs),
            today=today,
            dialect=dialect,
        )

    def _lines(limit: int, offset: int, **kwargs: Any) -> str:
        return buildControlledLinesSql(
            snapshotFilters(dialect, schema=schema, **kwargs),
            today=today,
            dialect=dialect,
            limit=limit,
            offset=offset,
        )

    out: list[Scenario] = []
    out.append(
        Scenario(
            "summary_A",
            "组织 A 受控汇总（12 个月窗）",
            SUMMARY_COLUMNS,
            _summary(orgCodes=("A",)),
            "C01/C03",
        )
    )
    out.append(
        Scenario(
            "count_A",
            "组织 A 受控明细计数",
            (("TOTAL_ROWS", "integer"),),
            _count(orgCodes=("A",)),
            "C03",
        )
    )
    out.append(
        Scenario(
            "lines_A_overdue",
            "组织 A 逾期明细（D1 + D6）",
            LINE_COLUMNS,
            _lines(50, 0, orgCodes=("A",), overdueOnly=True),
            "C03/C09",
        )
    )
    out.append(
        Scenario(
            "lines_JIA_overdue",
            "追问甲（供应商 JIA）逾期明细",
            LINE_COLUMNS,
            _lines(50, 0, orgCodes=("A",), supplierKeys=("JIA",), overdueOnly=True),
            "C03",
        )
    )
    out.append(
        Scenario(
            "lines_AB_overdue",
            "授权 A+B 逾期明细（D1 + D5 + D6）",
            LINE_COLUMNS,
            _lines(50, 0, orgCodes=("A", "B"), overdueOnly=True),
            "C03/C04",
        )
    )
    out.append(
        Scenario(
            "summary_EMPTY",
            "空分母样本（无任何行的组织）",
            SUMMARY_COLUMNS,
            _summary(orgCodes=("NOPE",)),
            "C09",
        )
    )
    out.append(
        Scenario(
            "count_EMPTY",
            "空分母样本计数",
            (("TOTAL_ROWS", "integer"),),
            _count(orgCodes=("NOPE",)),
            "C09",
        )
    )
    out.append(
        Scenario(
            "summary_Z_default",
            "边集组织 Z 汇总（默认 12 个月窗：精度 / 边界 / 时区 / 并列值）",
            SUMMARY_COLUMNS,
            _summary(orgCodes=("Z",)),
            "C02",
        )
    )
    out.append(
        Scenario(
            "summary_Z_window",
            "边集组织 Z 汇总（显式窗 [2026-11-14, 2026-12-14)：左闭右开）",
            SUMMARY_COLUMNS,
            _summary(
                orgCodes=("Z",),
                dateFrom=snapshot.WINDOW_FROM.isoformat(),
                dateTo=snapshot.WINDOW_TO.isoformat(),
            ),
            "C02",
        )
    )
    for index, (limit, offset) in enumerate(((2, 0), (2, 2), (2, 4), (2, 6)), start=1):
        out.append(
            Scenario(
                f"lines_Z_page{index}",
                f"边集组织 Z 分页第 {index} 页（limit=2 offset={(index - 1) * 2}）",
                LINE_COLUMNS,
                _lines(limit, offset, orgCodes=("Z",)),
                "C03",
            )
        )
    out.append(
        Scenario(
            "instants",
            "时区归一（同一时刻在三库落库后一致）",
            INSTANT_COLUMNS,
            (
                "SELECT PO_NO, ORDER_TS, PROMISE_TS FROM "
                f"{target}.{snapshot.ORDER_TABLE} ORDER BY PO_NO, PO_LINE_NO"
            ),
            "C02",
        )
    )
    out.append(
        Scenario(
            "shadow_rows",
            "同名异 owner 影子表行数（证明快照已装载且不得串入真值）",
            (("SHADOW_ROWS", "integer"),),
            (
                "SELECT COUNT(*) AS SHADOW_ROWS FROM "
                f"{shadow}.{snapshot.OTHER_ORDER_TABLE}"
            ),
            "C04",
        )
    )
    return out


def scenarioById(items: list[Scenario], scenarioId: str) -> Scenario:
    """按 id 取场景（找不到 ⇒ 抛错，不静默跳过）。"""
    for item in items:
        if item.id == scenarioId:
            return item
    raise KeyError(f"未知对照场景：{scenarioId}")


def normalizedRows(
    scenario: Scenario, rows: list[dict[str, Any]]
) -> list[tuple[str, ...]]:
    """场景结果 ⇒ 归一化行集（用于跨库摘要）。"""
    return [snapshot.normalizeRow(row, scenario.columns) for row in rows]


def scenarioDigest(
    scenario: Scenario, rows: list[dict[str, Any]]
) -> str:
    """场景结果摘要（跨库相等性依据；**不是**独立期望值）。"""
    return snapshot.digestRows(normalizedRows(scenario, rows))


__all__ = [
    "INSTANT_COLUMNS",
    "LINE_COLUMNS",
    "SUMMARY_COLUMNS",
    "Scenario",
    "lineKeys",
    "normalizedRows",
    "scenarioById",
    "scenarioDigest",
    "scenarios",
    "snapshotBindings",
    "snapshotCapabilities",
    "snapshotFilters",
]
