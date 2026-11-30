"""文档管线批 0 的解析/开关回归测试。

覆盖两个 2026-11-28 修复：

1. Excel 截断元数据：``office_adapters._sheetBlocks`` 在截断**之后**才取
   ``len(rows)``，导致截断提示里的「原 sheet 共 N 行」恒等于上限
   2000 —— 修复为截断**前**记录真实行数。
2. ``DOCUMENT_ASYNC_ENABLED`` 配置开关（文档上传异步化底座，批 0）：
   默认必须为 ``False``。
"""

from __future__ import annotations

import io

import pytest

from app.config import getSettings
from app.services.document_parser import parse_document


def _makeXlsx(sheets: dict[str, list[list[object]]]) -> bytes:
    """用 openpyxl 在内存构造 XLSX（与 test_document_parser 夹具同模式）。"""
    from openpyxl import Workbook

    wb = Workbook()
    firstName = next(iter(sheets))
    ws = wb.active
    assert ws is not None
    ws.title = firstName
    for row in sheets[firstName]:
        ws.append(row)
    for name, rows in list(sheets.items())[1:]:
        ws = wb.create_sheet(title=name)
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TestExcelTruncationMetadata:
    """Excel 截断提示必须报告**真实**原行数，而非恒等于上限。"""

    @pytest.mark.asyncio
    async def test_excel_truncation_reports_true_row_count(self) -> None:
        """截断提示里的『原行数』必须是真实行数（2026-11-28 bug：恒等于上限）。"""
        trueRowCount = 2500
        rows = [["名称", "等级"]] + [
            [f"供应商-{i}", "A级"] for i in range(trueRowCount - 1)
        ]
        xlsx = _makeXlsx({"大表": rows})
        blocks = await parse_document(xlsx, "application/octet-stream", "big.xlsx")

        assert len(blocks) == 1
        text = blocks[0].text
        # 截断确实发生（保留前 2000 行），且提示里的原行数是真实值
        assert "已截断到前 2000 行" in text
        assert f"原 sheet 共 {trueRowCount} 行" in text
        # 回归锚：旧实现恒报告上限值 2000
        assert "原 sheet 共 2000 行" not in text

    @pytest.mark.asyncio
    async def test_excel_within_limit_has_no_truncation_note(self) -> None:
        """未触发截断的 sheet 不应出现截断提示。"""
        rows = [["名称", "等级"], ["供应商-A", "A级"]]
        xlsx = _makeXlsx({"小表": rows})
        blocks = await parse_document(xlsx, "application/octet-stream", "small.xlsx")

        tableBlock = next(b for b in blocks if b.block_type == "table")
        assert tableBlock.table_data["truncated"] is False
        assert "已截断" not in tableBlock.text


class TestDocumentAsyncEnabledFlag:
    """``DOCUMENT_ASYNC_ENABLED`` 配置开关（批 0 底座）。"""

    def test_document_async_enabled_defaults_false(self, monkeypatch) -> None:
        """默认关闭：环境未设置时开关必须为 False（同步链路不受影响）。"""
        monkeypatch.delenv("DOCUMENT_ASYNC_ENABLED", raising=False)
        getSettings.cache_clear()
        try:
            assert getSettings().documentAsyncEnabled is False
        finally:
            getSettings.cache_clear()

    def test_document_async_enabled_env_override_true(self, monkeypatch) -> None:
        """环境变量可显式开启（灰度放量用）。"""
        monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
        getSettings.cache_clear()
        try:
            assert getSettings().documentAsyncEnabled is True
        finally:
            getSettings.cache_clear()
