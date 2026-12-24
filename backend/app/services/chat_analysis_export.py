"""CHAT-02 分析件渲染（Excel 明细 / 带口径的报告）。

两种产物
--------
- **Excel 明细**：全量授权行（行数与授权集合一致）+ 口径页 + 异常行页；
- **分析报告**：Markdown 正文，含 **口径 / 版本 / 来源 / 缺口** 四段。

安全与诚实
----------
1. **公式注入防护**：以 ``= + - @`` 开头的普通文本写入 Excel 前加 ``'``
   前缀（openpyxl 会把它当公式解释）⇒ 普通文本**不被解释为公式**（C03）。
2. **长文本截断**：单元格超过 32000 字符截断并标注（Excel 硬上限 32767）。
3. **不补造**：缺口逐条列出；未接入的制度条款**不生成**（C04）。
"""

from __future__ import annotations

import io
from typing import Any

from app.schemas.chat_analysis import ChatExportSnapshot

__all__ = [
    "EXCEL_CONTENT_TYPE",
    "REPORT_CONTENT_TYPE",
    "buildExcelArtifact",
    "buildReportMarkdown",
]

EXCEL_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
REPORT_CONTENT_TYPE = "text/markdown; charset=utf-8"

#: Excel 单元格文本上限（留出余量，Excel 硬上限 32767）。
MAX_CELL_CHARS = 32000

#: 需要防公式解释的前缀字符。
_FORMULA_PREFIXES = ("=", "+", "-", "@")

#: 明细列（表头, 取值键候选）。
_DETAIL_COLUMNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("行键", ("rowKey", "row_key")),
    ("组织", ("orgCode", "org_code")),
    ("订单号", ("poNo", "po_no")),
    ("行号", ("poLine", "po_line")),
    ("供应商", ("supplierCode", "supplier_code")),
    ("物料", ("materialCode", "material_code")),
    ("单位", ("unit",)),
    ("订购量", ("orderedQty", "ordered_qty")),
    ("收货量", ("receivedQty", "received_qty")),
    ("未交量", ("openQty", "open_qty")),
    ("承诺日", ("expectedDate", "expected_date")),
    ("逾期天数", ("overdueDays", "overdue_days")),
    ("是否逾期", ("isOverdue", "is_overdue")),
    ("缺承诺日", ("dateMissing", "date_missing")),
    ("行状态", ("lineStatus", "line_status")),
)


def _pick(row: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in row:
            return row[key]
    return None


def _safeCell(value: Any) -> Any:
    """单元格值 ⇒ **不会被解释为公式**的文本。

    - 文本以 ``= + - @`` 开头 ⇒ 加 ``'`` 前缀（Excel 里是字面量）；
    - 超长文本 ⇒ 截断并标注（保留可读性，不静默丢内容）；
    - 数值 / 布尔 / 空 ⇒ 原样（数字不该被引号化）。
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        return value
    text = str(value)
    if text.startswith(_FORMULA_PREFIXES):
        text = "'" + text
    if len(text) > MAX_CELL_CHARS:
        text = text[:MAX_CELL_CHARS] + "…（已截断）"
    return text


def buildExcelArtifact(
    *,
    rows: list[dict[str, Any]],
    summary: dict[str, Any] | None,
    snapshot: ChatExportSnapshot,
    excludedRows: list[dict[str, Any]],
) -> bytes:
    """全量明细 + 口径页 + 异常行页 ⇒ Excel 字节。"""
    from openpyxl import Workbook

    workbook = Workbook()
    detail = workbook.active
    detail.title = "明细"
    detail.append([label for label, _ in _DETAIL_COLUMNS])
    for row in rows:
        detail.append(
            [_safeCell(_pick(row, keys)) for _, keys in _DETAIL_COLUMNS]
        )

    caliber = workbook.create_sheet("口径与版本")
    caliber.append(["项", "值"])
    caliberRows: list[tuple[str, Any]] = [
        ("生成时间", snapshot.generated_at),
        ("业务对象", snapshot.object_code),
        ("指标", snapshot.metric_code or "unknown"),
        ("口径", snapshot.caliber),
        ("取数来源", snapshot.source),
        ("语义发布号", snapshot.semantic_version or "unknown"),
        ("语义发布 id", snapshot.semantic_release_id or "unknown"),
        ("查询计划指纹", snapshot.query_hash or "unknown"),
        ("单位", snapshot.unit or "unknown"),
        ("多单位", "是" if snapshot.mixed_units else "否"),
        ("授权行数", snapshot.total_rows if snapshot.total_rows is not None else "unknown"),
        ("导出行数", snapshot.exported_rows),
        ("是否截断", "是" if snapshot.truncated else "否"),
    ]
    for label, value in caliberRows:
        caliber.append([label, _safeCell(value)])
    if summary:
        caliber.append([])
        caliber.append(["汇总项", "值"])
        for key in sorted(summary):
            caliber.append([_safeCell(key), _safeCell(summary[key])])

    gapSheet = workbook.create_sheet("证据缺口")
    gapSheet.append(["缺口"])
    for gap in snapshot.gaps:
        gapSheet.append([_safeCell(gap)])
    if excludedRows:
        gapSheet.append([])
        gapSheet.append(["排除行键", "订单号", "行号", "原因"])
        for row in excludedRows:
            gapSheet.append(
                [
                    _safeCell(_pick(row, ("rowKey", "row_key"))),
                    _safeCell(_pick(row, ("poNo", "po_no"))),
                    _safeCell(_pick(row, ("poLine", "po_line"))),
                    _safeCell(row.get("reason")),
                ]
            )

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _summaryLine(summary: dict[str, Any] | None) -> str:
    if not summary:
        return "（本次没有可用汇总口径）"
    parts: list[str] = []
    for label, key in (
        ("行数", "openLines"),
        ("逾期行数", "overdueLines"),
        ("逾期数量", "overdueQty"),
        ("未交数量", "openQty"),
        ("缺承诺日行", "missingDateLines"),
        ("已排除行", "excludedRows"),
    ):
        if key in summary:
            parts.append(f"{label} {summary[key]}")
    unit = summary.get("unit")
    if unit:
        parts.append(f"单位 {unit}")
    if summary.get("mixedUnits"):
        parts.append("多单位各有量（不给跨单位合计）")
    return "；".join(parts) if parts else "（本次没有可用汇总口径）"


def buildReportMarkdown(
    *,
    title: str,
    question: str,
    rows: list[dict[str, Any]],
    summary: dict[str, Any] | None,
    snapshot: ChatExportSnapshot,
    excludedRows: list[dict[str, Any]],
) -> str:
    """带口径 / 版本 / 来源 / 缺口的分析报告（Markdown）。

    ⚠️ 缺章节里写「没有」而不是补一个看起来合理的值。
    """
    lines: list[str] = [
        f"# {title}",
        "",
        f"- 业务问题：{question}",
        f"- 生成时间：{snapshot.generated_at}",
        "",
        "## 口径",
        "",
        f"- {snapshot.caliber}",
        f"- 汇总：{_summaryLine(summary)}",
        f"- 导出行数：{snapshot.exported_rows}（授权行数 "
        f"{snapshot.total_rows if snapshot.total_rows is not None else 'unknown'}）",
        "",
        "## 版本",
        "",
        f"- 语义发布号：{snapshot.semantic_version or 'unknown'}",
        f"- 语义发布 id：{snapshot.semantic_release_id or 'unknown'}",
        f"- 查询计划指纹：{snapshot.query_hash or 'unknown'}",
        "",
        "## 来源",
        "",
        f"- 取数服务：{snapshot.source}",
        f"- 业务对象：{snapshot.object_code}",
        f"- 指标：{snapshot.metric_code or 'unknown'}",
        "- 行键：组织 / 订单号 / 行号",
        "",
        "## 证据缺口",
        "",
    ]
    if snapshot.gaps:
        lines.extend(f"- {gap}" for gap in snapshot.gaps)
    else:
        lines.append("- （本次未登记缺口）")
    if excludedRows:
        lines.extend(
            f"- 排除行 {_pick(row, ('rowKey', 'row_key'))}"
            f"（{_pick(row, ('reason',))}）"
            for row in excludedRows
        )
    lines.extend(["", "## 明细", ""])
    if not rows:
        lines.append("（本次没有可交付的明细行）")
    else:
        lines.append("| 组织 | 订单号 | 行号 | 单位 | 未交量 | 承诺日 | 逾期天数 |")
        lines.append("|---|---|---|---|---|---|---|")
        for row in rows:
            lines.append(
                "| {org} | {po} | {line} | {unit} | {open} | {date} | {days} |".format(
                    org=_pick(row, ("orgCode", "org_code")),
                    po=_pick(row, ("poNo", "po_no")),
                    line=_pick(row, ("poLine", "po_line")),
                    unit=_pick(row, ("unit",)),
                    open=_pick(row, ("openQty", "open_qty")),
                    date=_pick(row, ("expectedDate", "expected_date")),
                    days=_pick(row, ("overdueDays", "overdue_days")),
                )
            )
    return "\n".join(lines) + "\n"
