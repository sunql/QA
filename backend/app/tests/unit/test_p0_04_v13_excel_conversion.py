"""B02 · P0-04 V1.3：XLS 转换完整性核对（C01 / V13-02）。

验证「转换不完整阻断发布，缺转换引擎仅记待验」：
- 结构对照只看机械口径：页签数 + 绘图/图片对象数（原 BIFF8 记录 vs 转换件锚点）；
- 不完整 ⇒ 抛出 XlsConversionIncompleteError（Worker 失败 ⇒ 该候选不发布）；
- 引擎未配置/不可用 ⇒ 只记待验 warning，不抛（保留原件、legacy 回退）。
"""

from __future__ import annotations

import io
import logging
from pathlib import Path

import pytest
import xlwt
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XImage
from PIL import Image

from app.services.excel_conversion_check import (
    XlsConversionIncompleteError,
    readXlsStructure,
    validateConversion,
)

XLS_MIME = "application/vnd.ms-excel"
_FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def _xlsWithSheetsAndImage(tmp_path: Path) -> bytes:
    """xlwt 生成 .xls：2 个页签（1 隐藏）+ 1 张 BMP 图。"""
    bmpPath = tmp_path / "dot.bmp"
    Image.new("RGB", (32, 32), (0, 255, 0)).save(bmpPath, format="BMP")
    wb = xlwt.Workbook()
    first = wb.add_sheet("工序")
    first.write(0, 0, "步骤")
    first.write(1, 0, "上料")
    first.insert_bitmap(str(bmpPath), 2, 0)
    hidden = wb.add_sheet("隐藏")
    hidden.write(0, 0, "内部")
    hidden.visibility = 1
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _xlsxWithSheets(sheets: list[str], *, withImage: bool = False) -> bytes:
    wb = Workbook()
    first = wb.active
    first.title = sheets[0]
    first.append(["标题"])
    if withImage:
        png = io.BytesIO()
        Image.new("RGB", (8, 8), (255, 0, 0)).save(png, format="PNG")
        first.add_image(XImage(io.BytesIO(png.getvalue())), "C3")
    for name in sheets[1:]:
        wb.create_sheet(name).append(["x"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_read_xls_structure_reports_sheet_count_and_drawing_objects(
    tmp_path: Path,
) -> None:
    structure = readXlsStructure(_xlsWithSheetsAndImage(tmp_path))

    assert structure.sheetCount == 2
    assert structure.sheetNames == ("工序", "隐藏")
    assert structure.imageCount >= 1


def test_validate_conversion_matches_existing_minimal_fixture_shape() -> None:
    """既有 minimal.xls + 单图画册转换件：结构一致（1 页签 / 1 绘图对象）。"""
    xls = (_FIXTURES / "minimal.xls").read_bytes()
    xlsx = _xlsxWithSheets(["S"], withImage=True)

    result = validateConversion(xls, xlsx)

    assert result.isComplete, result.mismatches


def test_validate_conversion_detects_missing_sheet_and_missing_image(
    tmp_path: Path,
) -> None:
    xls = _xlsWithSheetsAndImage(tmp_path)

    missingSheet = validateConversion(xls, _xlsxWithSheets(["工序"], withImage=True))
    assert not missingSheet.isComplete
    assert any(m.kind == "sheet_count" for m in missingSheet.mismatches)

    missingImage = validateConversion(
        xls, _xlsxWithSheets(["工序", "隐藏"], withImage=False)
    )
    assert not missingImage.isComplete
    assert any(m.kind == "image_count" for m in missingImage.mismatches)


def test_incomplete_conversion_blocks_graphics_pipeline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """persistSpreadsheetGraphics 遇到结构不一致 ⇒ 抛错（阻断发布）。"""
    import asyncio

    from app.config import getSettings
    from app.services import graphic_persistence as gp

    xls = _xlsWithSheetsAndImage(tmp_path)
    converted = _xlsxWithSheets(["工序"], withImage=True)  # 丢掉隐藏页签

    async def fakeConvertXls(content: bytes, *, url: str, timeoutS: float) -> bytes:
        return converted

    monkeypatch.setenv("PARSE_ENGINE_URL", "http://parse-engine:8100")
    getSettings.cache_clear()
    monkeypatch.setattr(gp, "convertXls", fakeConvertXls)
    monkeypatch.setattr(gp, "putSourceObject", lambda *args, **kwargs: None)
    try:
        with pytest.raises(XlsConversionIncompleteError):
            asyncio.run(
                gp.persistSpreadsheetGraphics(
                    None,  # type: ignore[arg-type] — 在落库前即阻断
                    versionId=1,
                    parseRunId=1,
                    content=xls,
                    mimeType=XLS_MIME,
                    filename="工序.xls",
                )
            )
    finally:
        getSettings.cache_clear()


def test_missing_engine_only_records_pending_not_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """缺转换引擎：不抛错（仅记待验），返回原件字节。"""
    import asyncio

    from app.config import getSettings
    from app.services import graphic_persistence as gp

    xls = _xlsWithSheetsAndImage(tmp_path)
    monkeypatch.setenv("PARSE_ENGINE_URL", "")
    getSettings.cache_clear()
    monkeypatch.setattr(gp, "putSourceObject", lambda *args, **kwargs: None)
    caplog.set_level(logging.WARNING)
    try:
        result = asyncio.run(
            gp._xlsContentForExtraction(xls, filename="工序.xls", settings=getSettings())
        )
    finally:
        getSettings.cache_clear()
    assert result == xls
    assert any("待验" in record.getMessage() or "未配置" in record.getMessage() for record in caplog.records)
