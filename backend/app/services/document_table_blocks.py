"""B2 表格双表征（批 2b-i Task 4）：结构块 + 行级化文本块。

引擎 ``table`` 块携带 ``tableData = {"header": [...], "rows": [[...]]}``：

- **parent table 块**原样保留（``block_type='table'`` + ``table_data``），供
  对照抽屉渲染表格；
- 每个数据行展开成 ``block_type='table_row'`` 文本块，文本形如
  ``表头: 列A | 列B\\n列A: 值1 | 列B: 值2`` —— 表头前缀给向量检索上下文，
  「列名: 值」对让行内语义可检索。

行块继承 parent 的 ``page_number`` / ``section_name`` / ``paragraph_no`` /
``section_path``（定位符与标题面包屑不丢），但**不继承 bbox**（行在表内的
精确区域未知，不冒充）。
表头为空时用 ``列1``..``列N`` 作列名；短表头用列序号补齐。全空行不产块。
"""

from __future__ import annotations

from app.domain.document_pipeline_models import (
    BLOCK_TYPE_TABLE,
    BLOCK_TYPE_TABLE_ROW,
)
from app.services.document_parser import TextBlock

_HEADER_PREFIX = "表头: "


def _cellText(value: object) -> str:
    return "" if value is None else str(value).strip()


def _headerLabels(header: object) -> list[str]:
    if not isinstance(header, (list, tuple)):
        return []
    return [_cellText(label) for label in header]


def _rowText(headerLabels: list[str], row: list[object]) -> str:
    """单行 → 「列名: 值 | ...」，有表头时顶部加表头上下文前缀。"""

    pairs: list[str] = []
    for columnIndex, value in enumerate(row):
        label = (
            headerLabels[columnIndex]
            if columnIndex < len(headerLabels) and headerLabels[columnIndex]
            else f"列{columnIndex + 1}"
        )
        pairs.append(f"{label}: {_cellText(value)}")
    rowText = " | ".join(pairs)
    if headerLabels:
        return f"{_HEADER_PREFIX}{' | '.join(headerLabels)}\n{rowText}"
    return rowText


def _rowBlocks(
    parent: TextBlock, headerLabels: list[str], rows: object
) -> list[TextBlock]:
    if not isinstance(rows, (list, tuple)):
        return []
    blocks: list[TextBlock] = []
    for row in rows:
        if not isinstance(row, (list, tuple)):
            continue
        if not any(_cellText(cell) for cell in row):
            continue  # 全空行不进检索
        blocks.append(
            TextBlock(
                text=_rowText(headerLabels, list(row)),
                page_number=parent.page_number,
                section_name=parent.section_name,
                paragraph_no=parent.paragraph_no,
                block_type=BLOCK_TYPE_TABLE_ROW,
                # 行块继承面包屑（DOCX 标题栈 / PPTX 页标题）；拷贝列表
                # 防共享可变引用（TextBlock frozen 但 list 本身可变）。
                section_path=(
                    list(parent.section_path) if parent.section_path else None
                ),
            )
        )
    return blocks


def expandTableRows(blocks: list[TextBlock]) -> list[TextBlock]:
    """把 ``table`` 块展开为 parent + 行级化块（其余块原样透传）。

    行块紧跟在 parent 之后，保证同页内容相邻；落库时 ``block_no`` 按展开
    后的顺序连续编号。
    """

    expanded: list[TextBlock] = []
    for block in blocks:
        expanded.append(block)
        if block.block_type != BLOCK_TYPE_TABLE or not isinstance(
            block.table_data, dict
        ):
            continue
        if block.table_data.get("rowsExpanded") is True:
            # 批 2b-ii XLSX/XLS：适配器已产出带 cellRange 的 table_row 块，
            # 这里若再按 tableData.rows 展开会同源行落两份（重复向量）。
            continue
        headerLabels = _headerLabels(block.table_data.get("header"))
        expanded.extend(
            _rowBlocks(block, headerLabels, block.table_data.get("rows"))
        )
    return expanded
