"""CHAT-02 分析件渲染的**单元**断言（V1.5.1 A 线）。

覆盖任务书 C03 / C04 里可由纯函数证明的部分：

- **公式注入**：以 ``= + - @`` 开头的普通文本**不被解释为公式**；
- **长文本**：超过 Excel 单元格上限的文本被截断并标注（不静默丢内容）；
- **报告结构**：口径 / 版本 / 来源 / 缺口四段齐全，缺口不补造条款。
"""

from __future__ import annotations

import io

from app.schemas.chat_analysis import ChatExportSnapshot
from app.services.chat_analysis_export import (
    buildExcelArtifact,
    buildReportMarkdown,
)


def _snapshot(**overrides) -> ChatExportSnapshot:
    payload = {
        "generated_at": "2026-12-24T10:00:00+08:00",
        "object_code": "PUR_ORDER_DETAIL",
        "metric_code": "OVERDUE_LINES",
        "caliber": "组织 A；仅逾期；月份窗口 12",
        "source": "UNIFIED_SEMANTIC_QUERY",
        "semantic_version": None,
        "semantic_release_id": None,
        "query_hash": "abc123",
        "unit": "件",
        "mixed_units": False,
        "total_rows": 2,
        "exported_rows": 2,
        "truncated": False,
        "gaps": ["缺承诺日行 1 条（单列，不并入合计）", "本报告不补造未接入的制度条款原文"],
    }
    payload.update(overrides)
    return ChatExportSnapshot.model_validate(payload)


def _rows(**overrides) -> list[dict]:
    row = {
        "rowKey": "A:PO01:10",
        "orgCode": "A",
        "poNo": "PO01",
        "poLine": "10",
        "supplierCode": "JIA",
        "materialCode": "M1",
        "unit": "件",
        "orderedQty": 100,
        "receivedQty": 70,
        "openQty": 30,
        "expectedDate": "2026-12-13",
        "overdueDays": 1,
        "isOverdue": True,
        "dateMissing": False,
        "lineStatus": "OPEN",
    }
    row.update(overrides)
    return [row]


def test_excel_formula_style_text_is_not_a_formula() -> None:
    """``=SUM(1,2)`` 这类文本写进 Excel 后**不是公式**（加 ' 前缀）。"""
    from openpyxl import load_workbook

    payload = buildExcelArtifact(
        rows=_rows(supplierCode="=SUM(1,2)"),
        summary={"overdueQty": 30},
        snapshot=_snapshot(),
        excludedRows=[],
    )
    workbook = load_workbook(io.BytesIO(payload))
    detail = workbook["明细"]
    cells = [
        cell
        for row in detail.iter_rows(min_row=2)
        for cell in row
        if isinstance(cell.value, str) and "=SUM(1,2)" in cell.value
    ]
    assert cells, "公式样式文本应当出现在明细里"
    for cell in cells:
        assert cell.data_type != "f"
        assert cell.value.startswith("'=")


def test_excel_long_text_is_truncated_with_marker() -> None:
    """超长文本被截断并标注（不静默丢内容，也不撑爆单元格）。"""
    from openpyxl import load_workbook

    longText = "长" * 40000
    payload = buildExcelArtifact(
        rows=_rows(materialCode=longText),
        summary=None,
        snapshot=_snapshot(),
        excludedRows=[],
    )
    workbook = load_workbook(io.BytesIO(payload))
    detail = workbook["明细"]
    value = detail.cell(row=2, column=6).value
    assert isinstance(value, str)
    assert value.endswith("…（已截断）")
    assert len(value) <= 32000 + len("…（已截断）")


def test_report_has_caliber_version_source_and_gaps() -> None:
    """报告四段齐全；缺口如实列出；**不补造**条款。"""
    text = buildReportMarkdown(
        title="采购逾期分析",
        question="A 组织逾期未交分析",
        rows=_rows(),
        summary={"overdueLines": 1, "overdueQty": 30, "unit": "件"},
        snapshot=_snapshot(),
        excludedRows=[{"rowKey": "A:PO06:10", "reason": "OPEN_QTY_SANITY_MAX"}],
    )
    assert "## 口径" in text
    assert "## 版本" in text
    assert "## 来源" in text
    assert "## 证据缺口" in text
    # 版本未知就是 unknown（不编造版本号）
    assert "unknown" in text
    # 缺口逐条列出
    assert "缺承诺日行 1 条" in text
    assert "不补造" in text
    # 明细行逐条呈现
    assert "PO01" in text
