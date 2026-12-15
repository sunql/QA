"""Excel 单元格语义单测（P0-04.T04）：公式原式与缓存值分存。

覆盖的硬要求：

- **原式与缓存值分存**：公式格同时带 ``formula``（原式）与 ``cachedValue``；
- **缓存缺失 ≠ 零**：``<f>`` 存在而 ``<v>`` 缺失 ⇒ ``cachedState=MISSING``，
  ``cachedValue=None``；真实零值（``<v>0</v>``）⇒ ``cachedState=PRESENT``、
  ``cachedValue="0"`` —— 三者状态互不相同；
- **不推算**：缓存缺失时**不得**用 0 / 空串冒充计算结果；
- 共享公式（``t="shared"``）从主机继承原式并标记**未按偏移平移**；
- 非 zip / 损坏包 ⇒ 返回空集合且不抛（显式降级，不炸解析链）。

只测纯逻辑（无 IO），故不需要真实 PG。
"""

from __future__ import annotations

import io
import zipfile

from app.services.excel_cell_semantics import (
    CACHED_STATE_MISSING,
    CACHED_STATE_PRESENT,
    collectFormulaSets,
    formulaCellText,
    formulaCellsByRow,
)

_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def _sheetXml(rows: str) -> str:
    return (
        f'<worksheet xmlns="{_MAIN_NS}">'
        f"<sheetData>{rows}</sheetData>"
        "</worksheet>"
    )


def _buildXlsx(sheets: list[tuple[str, str]]) -> bytes:
    """按给定 ``(sheet 名, sheetData XML)`` 造一个最小 xlsx 包。"""
    workbook = (
        f'<workbook xmlns="{_MAIN_NS}" xmlns:r="{_REL_NS}">'
        "<sheets>"
        + "".join(
            f'<sheet name="{name}" sheetId="{index}" r:id="rId{index}"/>'
            for index, (name, _) in enumerate(sheets, start=1)
        )
        + "</sheets></workbook>"
    )
    rels = (
        f'<Relationships xmlns="{_PKG_REL_NS}">'
        + "".join(
            f'<Relationship Id="rId{index}" '
            f'Type="{_REL_NS}/worksheet" Target="worksheets/sheet{index}.xml"/>'
            for index, _ in enumerate(sheets, start=1)
        )
        + "</Relationships>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", rels)
        for index, (_, rows) in enumerate(sheets, start=1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", _sheetXml(rows))
    return buffer.getvalue()


def _cell(ref: str, *, formula: str | None = None, value: str | None = None) -> str:
    """一个 ``<c>`` 片段：``formula`` ⇒ ``<f>``；``value`` ⇒ ``<v>``。"""
    body = ""
    if formula is not None:
        body += f"<f>{formula}</f>"
    if value is not None:
        body += f"<v>{value}</v>"
    return f'<c r="{ref}">{body}</c>'


# ---------------------------------------------------------------------------
# 原式 / 缓存值分存
# ---------------------------------------------------------------------------


def test_formula_cell_keeps_formula_and_cached_value_apart() -> None:
    """缓存存在 ⇒ 原式与缓存值同时可见，状态 PRESENT。"""
    data = _buildXlsx(
        [("S1", '<row r="1">' + _cell("A1", formula="A2+A3", value="7") + "</row>")]
    )

    sets = collectFormulaSets(data)

    assert len(sets) == 1
    assert sets[0].sheet == "S1"
    assert sets[0].support == "OOXML"
    assert len(sets[0].cells) == 1
    cell = sets[0].cells[0]
    assert cell.cell == "A1"
    assert cell.formula == "A2+A3"
    assert cell.cachedValue == "7"
    assert cell.cachedState == CACHED_STATE_PRESENT


def test_formula_without_cached_value_is_missing_not_zero() -> None:
    """``<f>`` 有、``<v>`` 无 ⇒ MISSING；缓存值必须是 None（不是 "0"、不是 ""）。"""
    data = _buildXlsx(
        [("S1", '<row r="1">' + _cell("B2", formula="SUM(A1:A9)") + "</row>")]
    )

    cell = collectFormulaSets(data)[0].cells[0]

    assert cell.cachedValue is None
    assert cell.cachedState == CACHED_STATE_MISSING
    assert cell.formula == "SUM(A1:A9)"


def test_formula_with_cached_zero_differs_from_missing_cache() -> None:
    """缓存值真的是 0（``<v>0</v>``）⇒ PRESENT + "0"，与 MISSING 状态不同。"""
    data = _buildXlsx(
        [("S1", '<row r="1">' + _cell("C3", formula="A1-A1", value="0") + "</row>")]
    )

    cell = collectFormulaSets(data)[0].cells[0]

    assert cell.cachedState == CACHED_STATE_PRESENT
    assert cell.cachedValue == "0"


def test_formula_cell_text_prefers_cache_then_falls_back_to_formula() -> None:
    """渲染口径：缓存存在 ⇒ 用缓存值；缓存缺失 ⇒ 用原式（绝不推算成零）。"""
    present = collectFormulaSets(
        _buildXlsx([("S1", '<row r="1">' + _cell("A1", formula="1+1", value="2") + "</row>")])
    )[0].cells[0]
    missing = collectFormulaSets(
        _buildXlsx([("S1", '<row r="1">' + _cell("A1", formula="1+1") + "</row>")])
    )[0].cells[0]

    assert formulaCellText(present) == "2"
    assert formulaCellText(missing) == "1+1"


# ---------------------------------------------------------------------------
# 多表 / 共享公式 / 降级
# ---------------------------------------------------------------------------


def test_formula_sets_follow_sheet_names_across_sheets() -> None:
    """两张表各自成集合，表名取自 ``workbook.xml``（不是部件名）。"""
    data = _buildXlsx(
        [
            ("工序表", '<row r="1">' + _cell("A1", formula="1+1", value="2") + "</row>"),
            ("检验页", '<row r="1">' + _cell("B2", formula="2+2") + "</row>"),
        ]
    )

    sets = collectFormulaSets(data)

    assert [item.sheet for item in sets] == ["工序表", "检验页"]
    assert sets[1].cells[0].cell == "B2"


def test_shared_formula_slave_inherits_master_and_marks_untranslated() -> None:
    """共享公式从主机继承原式，并标记「未按偏移平移」（不冒充已平移的真值）。"""
    data = _buildXlsx(
        [
            (
                "S1",
                '<row r="2">'
                + '<c r="B2"><f t="shared" ref="B2:B3" si="0">A1*2</f></c>'
                + "</row>"
                '<row r="3">'
                + '<c r="B3"><f t="shared" si="0"/></c>'
                + "</row>",
            )
        ]
    )

    cells = {cell.cell: cell for cell in collectFormulaSets(data)[0].cells}

    assert cells["B3"].formula == "A1*2"
    assert cells["B3"].sharedFrom == "B2"
    assert cells["B3"].translated is False
    assert cells["B2"].translated is True


def test_non_zip_payload_degrades_to_empty_without_raising() -> None:
    """非 zip / 损坏包 ⇒ 空集合 + 不抛（解析链不得因此炸）。"""
    assert collectFormulaSets(b"not-a-zip") == ()
    assert collectFormulaSets(b"") == ()


def test_formula_cells_grouped_by_row() -> None:
    """按行分组：行级块据此只带自己那一行的公式格。"""
    data = _buildXlsx(
        [
            (
                "S1",
                '<row r="1">' + _cell("A1", formula="1+1", value="2") + "</row>"
                '<row r="2">' + _cell("A2", formula="2+2", value="4") + "</row>",
            )
        ]
    )

    grouped = formulaCellsByRow(collectFormulaSets(data)[0].cells)

    assert sorted(grouped) == [1, 2]
    assert grouped[2][0].cell == "A2"
