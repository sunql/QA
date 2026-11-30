"""B2 表格双表征（批 2b-i Task 4）：table_data 保留 + 行级化文本块。

- 引擎 ``table`` 块原样保留（``block_type='table'`` + ``table_data``）供
  对照抽屉渲染；
- 每行数据展开为 ``block_type='table_row'`` 文本块（「列名: 值 | ...」+
  表头上下文前缀），供向量检索；
- 行块继承 ``page_number``/``section_name``/``section_path``；表头为空时用
  列序号当列名。
"""

from __future__ import annotations

from app.services.document_parser import TextBlock
from app.services.document_table_blocks import expandTableRows


def _tableBlock(
    *,
    tableData: dict | None,
    page: int = 2,
    bbox: tuple[float, ...] | None = (0.1, 0.3, 0.9, 0.5),
) -> TextBlock:
    return TextBlock(
        text="| 组 | 值 |",
        page_number=page,
        section_name="付款条款",
        paragraph_no=3,
        block_type="table",
        table_data=tableData,
        bbox=bbox,
    )


def test_table_expands_to_parent_plus_one_block_per_row() -> None:
    """3 列 × 4 行（表头 + 3 数据行）⇒ 1 个 table + 3 个 table_row。"""
    table = _tableBlock(
        tableData={
            "header": ["组", "值", "币种"],
            "rows": [["甲", "1", "CNY"], ["乙", "2", "USD"], ["丙", "3", "EUR"]],
        }
    )

    expanded = expandTableRows([table])

    assert len(expanded) == 4
    assert expanded[0] is table, "parent table 块保留原对象供展示"
    assert expanded[0].block_type == "table"
    assert expanded[0].table_data == table.table_data
    assert [b.block_type for b in expanded[1:]] == ["table_row"] * 3
    assert expanded[1].page_number == 2, "行块继承 locator.page"
    assert expanded[1].section_name == "付款条款"
    assert expanded[1].table_data is None, "行级化块不再挂结构数据"
    assert expanded[1].bbox is None, "行块无自身 bbox（不冒充区域）"


def test_row_text_has_header_prefix_and_label_value_pairs() -> None:
    table = _tableBlock(
        tableData={"header": ["组", "值"], "rows": [["甲", "1"]]},
    )

    expanded = expandTableRows([table])
    row = expanded[1]

    assert row.text == "表头: 组 | 值\n组: 甲 | 值: 1"


def test_empty_header_falls_back_to_column_index_labels() -> None:
    table = _tableBlock(
        tableData={"header": [], "rows": [["甲", "1"]]},
    )

    expanded = expandTableRows([table])
    row = expanded[1]

    assert row.text == "列1: 甲 | 列2: 1"
    assert "表头" not in row.text


def test_short_header_pads_missing_labels_with_column_index() -> None:
    table = _tableBlock(
        tableData={"header": ["组"], "rows": [["甲", "1"]]},
    )

    expanded = expandTableRows([table])
    row = expanded[1]

    assert row.text == "表头: 组\n组: 甲 | 列2: 1"


def test_empty_rows_do_not_create_row_blocks() -> None:
    table = _tableBlock(
        tableData={"header": ["组", "值"], "rows": [[None, ""], ["甲", "1"]]},
    )

    expanded = expandTableRows([table])

    assert len(expanded) == 2, "全空行跳过；table 与 1 行数据保留"


def test_non_table_blocks_pass_through_unchanged() -> None:
    textBlock = TextBlock("正文", 1, None, 1)
    table = _tableBlock(tableData={"header": ["组"], "rows": [["甲"]]})

    expanded = expandTableRows([textBlock, table])

    assert expanded[0] is textBlock
    assert {b.block_type for b in expanded} == {"text", "table", "table_row"}


def test_table_without_table_data_is_not_expanded() -> None:
    table = _tableBlock(tableData=None)

    assert expandTableRows([table]) == [table]


def test_row_blocks_inherit_section_path() -> None:
    """DOCX 表格在 ``[第一章, 1.2 付款]`` 下展开：行块保留标题面包屑。

    Task 1 审查指出 ``_rowBlocks`` 只拷贝 page/section/paragraph，丢了
    ``section_path`` —— DOCX 表格行因此丢失多级标题上下文。
    """
    table = TextBlock(
        text="| 批次 | 金额 |",
        page_number=None,
        section_name="1.2 付款",
        paragraph_no=3,
        block_type="table",
        table_data={"header": ["批次", "金额"], "rows": [["1", "100万"]]},
        section_path=["第一章", "1.2 付款"],
    )

    expanded = expandTableRows([table])
    row = expanded[1]

    assert row.section_path == ["第一章", "1.2 付款"]
    assert row.section_path is not table.section_path, "拷贝列表，不共享可变引用"
