"""标准响应样本（CHAT-01 · V1.5.1 A 线）—— 回答卡片的**展示用样本**。

⚠️ 这是**演练样本**，不是业务真值来源，不得当作已确认的业务口径：

- 样本内容 = V1.5.1 总控 §9.1「两套公共真值」公布的 D1–D7 采购样本与生产双行样本；
- 口径 = **样本自身的定义**（未交量 = 订购量 − 净收货，冲销扣减；逾期 = 承诺日早于
  固定日、未关闭、未交量 > 0），**不是**采购业务系统的生产口径；
- 超产 / 零计划 / 返工 / 单位 / 时区规则**尚未**由生产负责人核定（总控 §5.1）
  ⇒ 本模块的任何数字都不得被引用为已核定口径。

为什么需要它
------------
CHAT-01 的验收要求「图 / 表 / 指标与服务端汇总一致，翻页不改变总量」「切换范围后
旧缓存与明细清除」。要证明这两条，必须有一个**服务端**能算出确定数字的样本，
否则前端要么自己算（违反「数据计算由 B 负责，前端只呈现」），要么只能对着静态
JSON 自证。

契约
----
本模块产出的结构与 INT-04 `ai_application_query` 的结果同形（``OVERDUE_OPEN_LINES``
/ ``RATIO_AGGREGATE``），因此前端的同一个归一化器能同时吃「样本」与「真实运行」
两类来源。**所有聚合都在服务端算完再下发**：行数、未交量、达成率、图表分组与
总量都由本模块（或后续 INT-04 真实运行）给出，前端只呈现。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from app.domain.chart_spec import (
    ChartSpec,
    SpecDimension,
    SpecMeasure,
    SpecSeries,
    tableSpec,
)
from app.domain.enums import ChartType
from app.services.chart_renderer import renderChartOption

# ===== 样本常量（锚点固定，见总控 §9.1）=====

#: 工厂当地固定日（样本不可变 ⇒ 逾期判定结果可复现）。
SAMPLE_ANCHOR_DATE = "2026-12-14"

#: 样本单位（件）。不同单位不直接相加 ⇒ 混合单位时回退表格。
SAMPLE_UNIT = "件"

#: 采购样本的组织键。
SAMPLE_ORG_A = "A"
SAMPLE_ORG_B = "B"

#: 生产样本的固定口径（计划 / 完成，两行同工厂同期间同单位）。
SAMPLE_PRODUCTION_PERIOD = "2026-12"

#: 行上限（服务端分页上限；与明细页一致量级）。
SAMPLE_PAGE_MAX = 200

#: 回答卡片载荷协议版本（V1.5.2 起显式给出：降级标记 / 授权范围 / 运行号）。
CARD_PROTOCOL_VERSION = "chat01-card/v2"


@dataclass(frozen=True)
class _SampleLine:
    """样本订单行（不可变）。

    字段与总控 §9.1 的 D1–D7 表格逐列对应：``receivedQty`` 是**净收货前的累计收货**
    （D1 分两次收 40 与 30），``reversalQty`` 是冲销（正数 = 扣减）。
    """

    org: str
    poNo: str
    lineNo: int
    supplier: str
    promiseDate: str | None
    orderedQty: int
    receivedQty: int
    reversalQty: int
    closed: bool
    unit: str = SAMPLE_UNIT
    #: 是否属于「等量调整」变体（总量不变、行级结果改变 ⇒ 防止只凭总量判缓存有效）。
    adjusted: bool = False

    @property
    def netReceived(self) -> int:
        """净收货 = 累计收货 − 冲销。"""
        return self.receivedQty - self.reversalQty

    @property
    def openQty(self) -> int:
        """未交量 = 订购量 − 净收货，最低 0。"""
        return max(0, self.orderedQty - self.netReceived)


#: D1–D7（总控 §9.1 采购真值）：A 共 2 行 60 件；追问甲 1 行 30 件；A+B 3 行 140 件。
_SAMPLE_LINES: tuple[_SampleLine, ...] = (
    _SampleLine("A", "PO01", 10, "甲", "2026-12-13", 100, 70, 0, False),
    _SampleLine("A", "PO01", 20, "甲", "2026-12-14", 50, 10, 0, False),
    _SampleLine("A", "PO02", 10, "乙", "2026-12-12", 60, 60, 0, False),
    _SampleLine("A", "PO03", 10, "乙", None, 20, 0, 0, False),
    _SampleLine("B", "PO01", 10, "甲", "2026-12-12", 100, 20, 0, False),
    _SampleLine("A", "PO04", 10, "乙", "2026-12-11", 80, 60, 10, False),
    _SampleLine("A", "PO05", 10, "乙", "2026-12-10", 20, 0, 0, True),
)

#: 「等量调整」变体（§4：另测等量调整但行级结果改变，防止仅凭总量判定缓存有效）：
#: D1 少欠 10 件（收 80），D3 由已结清变为逾期 10 件 ⇒ A 的逾期总量仍是 60 件，
#: 但行集合变了（多 D3、少 D1）。仅在 ``scenario="adjusted"`` 时启用。
_ADJUSTED_LINES: tuple[_SampleLine, ...] = (
    _SampleLine("A", "PO01", 10, "甲", "2026-12-13", 100, 80, 0, False),
    _SampleLine("A", "PO01", 20, "甲", "2026-12-14", 50, 10, 0, False),
    _SampleLine("A", "PO02", 10, "乙", "2026-12-12", 50, 40, 0, False),
    _SampleLine("A", "PO03", 10, "乙", None, 20, 0, 0, False),
    _SampleLine("B", "PO01", 10, "甲", "2026-12-12", 100, 20, 0, False),
    _SampleLine("A", "PO04", 10, "乙", "2026-12-11", 80, 60, 10, False),
    _SampleLine("A", "PO05", 10, "乙", "2026-12-10", 20, 0, 0, True),
)

#: 其它单位的样本行（件 vs 箱）。**不参与件数汇总**（不同单位不直接相加），
#: 仅用于演示「单位混合 ⇒ 回退表格」这条展示规则。
_OTHER_UNIT_LINES: tuple[_SampleLine, ...] = (
    _SampleLine("A", "PO06", 10, "丙", "2026-12-13", 5, 0, 0, False, unit="箱"),
)

#: 生产样本（总控 §9.1）：同期间、同工厂、同单位两行，计划 100/50、完成 80/30。
_PRODUCTION_LINES: tuple[dict[str, Any], ...] = (
    {"lineKey": "PLAN-L1", "plannedQty": 100, "completedQty": 80},
    {"lineKey": "PLAN-L2", "plannedQty": 50, "completedQty": 30},
)

#: 跨期记录（排除，不进合计）。
_PRODUCTION_EXCLUDED: tuple[dict[str, Any], ...] = (
    {"lineKey": "PLAN-L0", "plannedQty": 200, "completedQty": 200, "period": "2026-11"},
)


# ===== 对外入口 =====


def sampleProcurementCard(
    *,
    orgs: tuple[str, ...] = (),
    suppliers: tuple[str, ...] = (),
    groupBy: str = "none",
    offset: int = 0,
    limit: int = 20,
    sortBy: str = "promiseDate",
    sortOrder: str = "asc",
    scenario: str = "default",
    includeOtherUnits: bool = False,
) -> dict[str, Any]:
    """采购样本的回答卡片（服务端聚合完毕）。

    返回结构与 INT-04 ``OVERDUE_OPEN_LINES`` 同形（``metrics`` / ``asOfDate`` /
    ``filters`` / ``rows`` / ``total``），外加图表负载。
    """
    lines = _ADJUSTED_LINES if scenario == "adjusted" else _SAMPLE_LINES
    anchor = date.fromisoformat(SAMPLE_ANCHOR_DATE)
    # ⚠️ 无授权组织**不回落默认组织**（V1.5.1 曾回落 A ⇒ 越权起点）；空范围即空卡。
    orgScope = tuple(org for org in orgs if str(org).strip())
    supplierScope = tuple(suppliers)
    if not orgScope:
        return _emptyScopeProcurementCard(
            supplierScope=supplierScope,
            offset=offset,
            limit=limit,
            sortBy=sortBy,
            sortOrder=sortOrder,
        )

    scoped = [
        line
        for line in lines
        if line.org in orgScope and (not supplierScope or line.supplier in supplierScope)
    ]
    otherUnit = [line for line in _OTHER_UNIT_LINES if line.org in orgScope]

    overdue = [line for line in scoped if _isOverdue(line, anchor)]
    missingDate = [
        line
        for line in scoped
        if line.promiseDate is None and line.openQty > 0 and not line.closed
    ]
    dueToday = [
        line
        for line in scoped
        if line.promiseDate == SAMPLE_ANCHOR_DATE and line.openQty > 0 and not line.closed
    ]
    excludedClosed = [line for line in scoped if line.closed]
    settled = [line for line in scoped if line.openQty == 0 and not line.closed]

    overdueQty = sum(line.openQty for line in overdue)
    unit = SAMPLE_UNIT
    mixedUnits = bool(otherUnit) and includeOtherUnits

    rows = [_rowOf(line) for line in _sortLines(overdue, sortBy, sortOrder)]
    total = len(rows)
    pageRows = rows[offset : offset + limit] if total else []

    metrics = [
        _metric("overdueLines", "逾期行数", len(overdue), None),
        _metric("overdueQty", "逾期未交量", overdueQty, unit),
        _metric("missingDateLines", "缺日期异常行数", len(missingDate), None),
        _metric("dueTodayLines", "今日到期行数", len(dueToday), None),
        _metric("excludedClosedLines", "已关闭排除行数", len(excludedClosed), None),
        _metric("settledLines", "已结清行数", len(settled), None),
    ]

    grouped = _groupOverdue(overdue, groupBy)
    chartType, chartOption, tableOption, rationale = _chartFor(grouped, groupBy, mixedUnits)

    return {
        "cardVersion": "v1",
        "protocolVersion": CARD_PROTOCOL_VERSION,
        "state": "READY" if total else "EMPTY",
        "reason": None if total else "NO_ROWS_IN_SCOPE",
        "detail": None,
        "degraded": False,
        "degradationReasons": [],
        "runId": None,
        "dataset": "procurement_sample",
        "conclusion": _procurementConclusion(len(overdue), overdueQty, unit),
        "metrics": metrics,
        "asOfDate": SAMPLE_ANCHOR_DATE,
        "filters": {
            "organizationCodes": list(orgScope),
            "supplierKeys": list(supplierScope),
            "period": None,
            "siteCode": None,
            "unit": unit,
        },
        "unit": unit,
        "mixedUnits": mixedUnits,
        "otherUnitRows": [_rowOf(line) for line in otherUnit] if includeOtherUnits else [],
        "rows": pageRows,
        "columns": _PROCUREMENT_COLUMNS,
        "total": total,
        "offset": offset,
        "limit": limit,
        "sortBy": sortBy,
        "sortOrder": sortOrder,
        "chartType": chartType,
        "chartOption": chartOption,
        "tableOption": tableOption,
        "visualRationale": rationale,
        "evidence": [],
        "evidenceState": "MISSING",
        "executionId": None,
    }


def _emptyScopeProcurementCard(
    *,
    supplierScope: tuple[str, ...],
    offset: int,
    limit: int,
    sortBy: str,
    sortOrder: str,
) -> dict[str, Any]:
    """无授权组织时的空卡（**不回落默认组织**、不给出任何行/指标）。"""
    return {
        "cardVersion": "v1",
        "protocolVersion": CARD_PROTOCOL_VERSION,
        "state": "EMPTY",
        "reason": "NO_AUTHORIZED_SCOPE",
        "detail": "当前账号没有可展示的授权组织范围",
        "degraded": False,
        "degradationReasons": [],
        "runId": None,
        "dataset": "procurement_sample",
        "conclusion": "当前授权范围内没有可展示的组织",
        "metrics": [],
        "asOfDate": SAMPLE_ANCHOR_DATE,
        "filters": {
            "organizationCodes": [],
            "supplierKeys": list(supplierScope),
            "period": None,
            "siteCode": None,
            "unit": SAMPLE_UNIT,
        },
        "unit": SAMPLE_UNIT,
        "mixedUnits": False,
        "otherUnitRows": [],
        "rows": [],
        "columns": _PROCUREMENT_COLUMNS,
        "total": 0,
        "offset": offset,
        "limit": limit,
        "sortBy": sortBy,
        "sortOrder": sortOrder,
        "chartType": None,
        "chartOption": None,
        "tableOption": None,
        "visualRationale": None,
        "evidence": [],
        "evidenceState": "MISSING",
        "executionId": None,
    }


def sampleProductionCard(
    *,
    scenario: str = "default",
    groupBy: str = "line",
    offset: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    """生产样本的回答卡片（达成率 = 合计完成 / 合计计划，不是行比例的平均）。"""
    zeroPlan = scenario == "zero"
    lines = [
        {**row, "plannedQty": 0, "completedQty": 0} for row in _PRODUCTION_LINES
    ] if zeroPlan else [dict(row) for row in _PRODUCTION_LINES]

    planned = sum(int(row["plannedQty"]) for row in lines)
    completed = sum(int(row["completedQty"]) for row in lines)
    rate = (completed / planned * 100) if planned > 0 else None

    rows = [_productionRowOf(row) for row in lines]
    total = len(rows)
    pageRows = rows[offset : offset + limit] if total else []

    metrics = [
        _metric("plannedQty", "计划合计", planned, SAMPLE_UNIT),
        _metric("completedQty", "完成合计", completed, SAMPLE_UNIT),
        _metric(
            "completionRate",
            "达成率",
            round(rate, 2) if rate is not None else None,
            "%",
        ),
    ]

    chartType, chartOption, tableOption, rationale = _productionChart(rows, zeroPlan)

    state = "READY" if planned > 0 else "EMPTY"
    return {
        "cardVersion": "v1",
        "protocolVersion": CARD_PROTOCOL_VERSION,
        "state": state,
        "reason": None if state == "READY" else "ZERO_TOTAL_PLAN",
        "detail": None if state == "READY" else "总计划为 0，不计算达成率",
        "degraded": False,
        "degradationReasons": [],
        "runId": None,
        "dataset": "production_sample",
        "conclusion": (
            f"合计完成 {completed} / 合计计划 {planned} = {rate:.2f}%"
            if rate is not None
            else "总计划为 0，无达成率"
        ),
        "metrics": metrics,
        "asOfDate": SAMPLE_ANCHOR_DATE,
        "filters": {
            "organizationCodes": [],
            "supplierKeys": [],
            "period": SAMPLE_PRODUCTION_PERIOD,
            "siteCode": "PLANT-1",
            "unit": SAMPLE_UNIT,
        },
        "unit": SAMPLE_UNIT,
        "mixedUnits": False,
        "otherUnitRows": [],
        "rows": pageRows,
        "columns": _PRODUCTION_COLUMNS,
        "total": total,
        "offset": offset,
        "limit": limit,
        "sortBy": None,
        "sortOrder": None,
        "chartType": chartType,
        "chartOption": chartOption,
        "tableOption": tableOption,
        "visualRationale": rationale,
        "evidence": [],
        "evidenceState": "MISSING",
        "executionId": None,
    }


# ===== 内部工具 =====


_PROCUREMENT_COLUMNS: list[dict[str, str]] = [
    {"field": "orgCode", "label": "组织"},
    {"field": "poNo", "label": "订单号"},
    {"field": "poLine", "label": "行号"},
    {"field": "supplier", "label": "供应商"},
    {"field": "promiseDate", "label": "承诺日"},
    {"field": "orderedQty", "label": "订购量"},
    {"field": "receivedQty", "label": "净收货"},
    {"field": "openQty", "label": "未交量"},
    {"field": "unit", "label": "单位"},
]

_PRODUCTION_COLUMNS: list[dict[str, str]] = [
    {"field": "lineKey", "label": "计划行"},
    {"field": "plannedQty", "label": "计划量"},
    {"field": "completedQty", "label": "完成量"},
    {"field": "unit", "label": "单位"},
]

#: 允许排序的列（白名单；未知列 ⇒ 回落默认排序）。
_SORTABLE_PROCUREMENT = {
    "promiseDate": lambda row: row["promiseDate"] or "",
    "openQty": lambda row: row["openQty"],
    "poNo": lambda row: row["poNo"],
    "supplier": lambda row: row["supplier"],
    "orgCode": lambda row: row["orgCode"],
}


def _metric(key: str, label: str, value: Any, unit: str | None) -> dict[str, Any]:
    return {"key": key, "label": label, "value": value, "unit": unit}


def _isOverdue(line: _SampleLine, anchor: date) -> bool:
    """逾期 = 承诺日早于固定日 + 未关闭 + 未交量 > 0。"""
    if line.promiseDate is None or line.closed or line.openQty <= 0:
        return False
    return date.fromisoformat(line.promiseDate) < anchor


def _rowOf(line: _SampleLine) -> dict[str, Any]:
    return {
        "orgCode": line.org,
        "poNo": line.poNo,
        "poLine": line.lineNo,
        "supplier": line.supplier,
        "promiseDate": line.promiseDate,
        "orderedQty": line.orderedQty,
        "receivedQty": line.netReceived,
        "openQty": line.openQty,
        "unit": line.unit,
    }


def _productionRowOf(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "lineKey": row["lineKey"],
        "plannedQty": row["plannedQty"],
        "completedQty": row["completedQty"],
        "unit": SAMPLE_UNIT,
    }


def _sortLines(
    lines: list[_SampleLine], sortBy: str, sortOrder: str
) -> list[_SampleLine]:
    """服务端排序（不可变：返回新列表）。

    未知列 ⇒ 回落默认排序键（承诺日）；同键时用订单号 + 行号兜底，保证稳定。
    """
    key = _SORTABLE_PROCUREMENT.get(sortBy, _SORTABLE_PROCUREMENT["promiseDate"])
    reverse = sortOrder.lower() == "desc"
    return sorted(
        lines,
        key=lambda line: (key(_rowOf(line)), line.poNo, line.lineNo),
        reverse=reverse,
    )


def _groupOverdue(lines: list[_SampleLine], groupBy: str) -> list[dict[str, Any]]:
    """按维度分组（服务端聚合）⇒ 图表数据源。

    ``groupBy`` 取值：``none``（不分组）/ ``supplier``（分类）/ ``promiseDate``（时间序列）。
    其它值 ⇒ 不分组。
    """
    if groupBy not in ("supplier", "promiseDate"):
        return []
    buckets: dict[str, int] = {}
    for line in lines:
        key = line.supplier if groupBy == "supplier" else (line.promiseDate or "")
        buckets[key] = buckets.get(key, 0) + line.openQty
    return [
        {"groupKey": key, "openQty": qty, "unit": SAMPLE_UNIT}
        for key, qty in sorted(buckets.items())
    ]


def _chartFor(
    grouped: list[dict[str, Any]], groupBy: str, mixedUnits: bool
) -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    """按维度选图（**服务端**决定 ⇒ 前端不发明图型）。

    规则（CHAT-01 §建设顺序 ②）：

    - 单位混合 / 非可比数据 ⇒ 回退表格；
    - 时间序列（按承诺日）⇒ 趋势图；
    - 分类比较（按供应商）⇒ 条形图；
    - 未分组 ⇒ 表格。
    """
    if mixedUnits:
        spec = tableSpec(
            [item["field"] for item in _PROCUREMENT_COLUMNS],
            columnLabels={
                item["field"]: item["label"] for item in _PROCUREMENT_COLUMNS
            },
        )
        return (
            ChartType.TABLE.value,
            renderChartOption(spec, []),
            None,
            {"code": "CHAT01_MIXED_UNITS_TABLE", "params": {"kind": "table"}},
        )
    if groupBy == "promiseDate" and grouped:
        spec = _groupedSpec(grouped, "groupKey", "openQty", "承诺日", "未交量", ChartType.LINE)
        return (
            ChartType.LINE.value,
            renderChartOption(spec, grouped),
            None,
            {"code": "CHAT01_TIME_SERIES_TREND", "params": {"kind": "line"}},
        )
    if groupBy == "supplier" and grouped:
        spec = _groupedSpec(grouped, "groupKey", "openQty", "供应商", "未交量", ChartType.BAR)
        return (
            ChartType.BAR.value,
            renderChartOption(spec, grouped),
            None,
            {"code": "CHAT01_CATEGORY_BAR", "params": {"kind": "bar"}},
        )
    spec = tableSpec(
        [item["field"] for item in _PROCUREMENT_COLUMNS],
        columnLabels={item["field"]: item["label"] for item in _PROCUREMENT_COLUMNS},
    )
    return (
        ChartType.TABLE.value,
        renderChartOption(spec, []),
        None,
        {"code": "CHAT01_DETAIL_TABLE", "params": {"kind": "table"}},
    )


def _groupedSpec(
    grouped: list[dict[str, Any]],
    dimensionField: str,
    measureField: str,
    dimensionLabel: str,
    measureLabel: str,
    kind: ChartType,
) -> ChartSpec:
    return ChartSpec(
        kind=kind,
        title=f"{measureLabel} 按 {dimensionLabel}",
        columns=(dimensionField, measureField),
        dimensions=(SpecDimension(field=dimensionField, label=dimensionLabel),),
        measures=(SpecMeasure(field=measureField, label=measureLabel, unit=SAMPLE_UNIT),),
        series=(
            SpecSeries(
                name=measureLabel,
                kind="line" if kind is ChartType.LINE else "bar",
                dimension=dimensionField,
                measure=measureField,
                axis="left",
            ),
        ),
        showLegend=False,
        columnLabels={dimensionField: dimensionLabel, measureField: measureLabel},
        axisLabels={dimensionField: dimensionLabel},
    )


def _productionChart(
    rows: list[dict[str, Any]], zeroPlan: bool
) -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    """生产样本图：计划 vs 完成（按计划行）。零总计划 ⇒ 表格（无数据）。"""
    if zeroPlan:
        spec = tableSpec(
            [item["field"] for item in _PRODUCTION_COLUMNS],
            columnLabels={item["field"]: item["label"] for item in _PRODUCTION_COLUMNS},
        )
        return (
            ChartType.TABLE.value,
            renderChartOption(spec, []),
            None,
            {"code": "CHAT01_ZERO_PLAN_TABLE", "params": {"kind": "table"}},
        )
    spec = ChartSpec(
        kind=ChartType.BAR,
        title="计划与完成对比",
        columns=("lineKey", "plannedQty", "completedQty"),
        dimensions=(SpecDimension(field="lineKey", label="计划行"),),
        measures=(
            SpecMeasure(field="plannedQty", label="计划量", unit=SAMPLE_UNIT),
            SpecMeasure(field="completedQty", label="完成量", unit=SAMPLE_UNIT),
        ),
        series=(
            SpecSeries(
                name="计划量",
                kind="bar",
                dimension="lineKey",
                measure="plannedQty",
                axis="left",
            ),
            SpecSeries(
                name="完成量",
                kind="bar",
                dimension="lineKey",
                measure="completedQty",
                axis="left",
            ),
        ),
        showLegend=True,
        columnLabels={
            "lineKey": "计划行",
            "plannedQty": "计划量",
            "completedQty": "完成量",
        },
        axisLabels={"lineKey": "计划行"},
    )
    return (
        ChartType.BAR.value,
        renderChartOption(spec, rows),
        None,
        {"code": "CHAT01_CATEGORY_BAR", "params": {"kind": "bar"}},
    )


def _procurementConclusion(lineCount: int, qty: int, unit: str) -> str:
    if lineCount == 0:
        return "当前范围内没有逾期未交行"
    return f"共 {lineCount} 行逾期未交，合计 {qty} {unit}"
