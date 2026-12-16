"""PDF 表格恢复单测（P0-03.T05 · V1.3 C01.02）。

覆盖：
- 跨页续表合并（重复表头**不入数据行**）；
- 相邻**异表**不误拼（列数/表头不兼容 ⇒ 拆表）；
- 跨列合并（``colSpan``）与列对齐（被合并覆盖的格子留空、不丢列）；
- 旋转页（``/Rotate``）的表能**转回作者空间**（与未旋转页同构）；
- 图形误检（矢量矩形）**不产表**；
- 表头签名归一（空白/大小写/全半角差异不算不同表头）。
"""

from __future__ import annotations

from pathlib import Path

from app.services.pdf_table_recovery import (
    RecoveredTable,
    extractDocumentTables,
    headerSignature,
    isContinuation,
    mergeCrossPageTables,
    renderTableMarkdown,
    rotateGrid,
)
from scripts.eval.pdf_region_samples import buildTableSample


def _tablesFor(sampleId: str = "P003-table-01", seq: int = 1) -> list:
    built = buildTableSample(sampleId, seq)
    return extractDocumentTables(built.pdfBytes)


def test_cross_page_table_is_merged_into_one_table() -> None:
    """跨页表合并成一张（来源页 = 两页）。"""

    tables = mergeCrossPageTables(_tablesFor())

    assert len(tables) == 2, "应有「跨页表 T1」+「独立表 T2」两张"
    crossPage = tables[0]
    assert crossPage.sourcePages == (1, 2)
    assert crossPage.header == ("序号", "项目", "金额(元)")


def test_repeated_header_is_not_a_data_row() -> None:
    """续表页的重复表头**不入数据行**（表头只出现一次）。"""

    tables = mergeCrossPageTables(_tablesFor())

    rows = tables[0].rows
    assert len(rows) == 5, f"3 行（第 1 页）+ 2 行（第 2 页）= 5 行，实际 {rows}"
    assert not any(row[:1] == ("序号",) for row in rows), "表头不得进数据行"


def test_adjacent_different_table_is_not_merged() -> None:
    """相邻的**异表**（2 列）不与 3 列的跨页表合并。"""

    tables = mergeCrossPageTables(_tablesFor())

    other = tables[1]
    assert other.sourcePages == (2,)
    assert other.header == ("编号", "说明")
    assert other.rows == (("A-1", "独立表"),)


def test_merged_cell_keeps_column_alignment() -> None:
    """跨列合并的「合计」行：跨 2 列，被覆盖的格子留空（不丢列）。"""

    tables = mergeCrossPageTables(_tablesFor())

    crossPage = tables[0]
    totalRows = [row for row in crossPage.rows if row[0] == "合计"]
    assert totalRows, "应有「合计」行"
    assert totalRows[0] == ("合计", "", "130 元")
    assert len(totalRows[0]) == 3, "列数不变（被合并的格子留空）"
    spans = [span for span in crossPage.spans if span["colSpan"] == 2]
    assert spans, "应识别出跨 2 列"


def test_rotated_page_recovers_same_structure() -> None:
    """旋转 90° 的页：表格能转回作者空间（与未旋转页同构）。"""

    straight = mergeCrossPageTables(_tablesFor("P003-table-01", 1))
    rotated = mergeCrossPageTables(_tablesFor("P003-table-03", 3))

    assert len(rotated) == len(straight)
    assert rotated[0].header == straight[0].header
    assert len(rotated[0].rows) == len(straight[0].rows)
    assert [len(row) for row in rotated[0].rows] == [
        len(row) for row in straight[0].rows
    ]


def test_rotated_page_frames_are_in_author_space() -> None:
    """旋转页的表框也是**作者空间**（与未旋转页同口径）。"""

    straight = mergeCrossPageTables(_tablesFor("P003-table-01", 1))
    rotated = mergeCrossPageTables(_tablesFor("P003-table-03", 3))

    assert rotated[0].frames[0].bbox == straight[0].frames[0].bbox


def test_vector_drawing_is_not_a_table() -> None:
    """矢量图形（矩形 + 线）被 pdfplumber 误检成空表 ⇒ 丢弃。"""

    from scripts.eval.pdf_region_samples import buildDrawingSample

    built = buildDrawingSample("P003-drawing-01", 1)

    assert extractDocumentTables(built.pdfBytes) == []


def test_header_signature_ignores_layout_noise() -> None:
    """表头签名：空白/大小写/全半角差异 ⇒ 同一表头。"""

    assert headerSignature(("金额（元）",)) == headerSignature(("金额(元)",))
    assert headerSignature(("金额",)) == headerSignature(("  金额 ",))
    assert headerSignature(("A",)) != headerSignature(("B",))


def test_is_continuation_requires_same_columns_and_header() -> None:
    """续表判据：列数相同 + 表头相同。"""

    base = RecoveredTable(
        tableId="T1",
        header=("序号", "项目"),
        rows=(("1", "货款"),),
        spans=(),
        sourcePages=(1,),
        frames=(),
    )
    same = RecoveredTable(
        tableId="T2",
        header=("序号", "项目"),
        rows=(("2", "运费"),),
        spans=(),
        sourcePages=(2,),
        frames=(),
    )
    otherColumns = RecoveredTable(
        tableId="T3",
        header=("序号",),
        rows=(("3",),),
        spans=(),
        sourcePages=(2,),
        frames=(),
    )
    otherHeader = RecoveredTable(
        tableId="T4",
        header=("编号", "说明"),
        rows=(("4", "x"),),
        spans=(),
        sourcePages=(2,),
        frames=(),
    )

    assert isContinuation(base, same) is True
    assert isContinuation(base, otherColumns) is False
    assert isContinuation(base, otherHeader) is False


def test_rotate_grid_round_trip() -> None:
    """网格旋转 4 次回到原样（90° 逆时针）。"""

    grid = (("a", "b", "c"), ("d", "e", "f"))
    turned = rotateGrid(grid, 90)

    assert turned != grid
    assert rotateGrid(turned, 270) == grid


def test_render_table_markdown_has_header_once() -> None:
    """渲染：表头只出现一次（续表页的重复表头不进数据行）。"""

    tables = mergeCrossPageTables(_tablesFor())

    text = renderTableMarkdown(tables[0])
    assert text.count("| 序号 |") == 1
    assert text.count("| 3 | 保险 |") == 1


def test_table_pages_carry_source_frames(tmp_path: Path) -> None:
    """跨页表保留**每个来源页的框**（证据链可回查）。"""

    tables = mergeCrossPageTables(_tablesFor())

    frames = tables[0].frames
    assert [frame.pageNo for frame in frames] == [1, 2]
    assert all(frame.bbox[0] >= 0 and frame.bbox[2] <= 1 for frame in frames)
