"""PPTX 适配器（批 2b-ii Task 3）：页级拆块 + 真实幻灯片页号 + 页内表格。

从 ``office_adapters`` 再拆出（Task 3 把该模块推过 800 行治理上限）。
依赖方向与 ``office_adapters`` 相同：本模块从 ``document_parser`` 拿
``TextBlock`` / ``DocumentParserError`` / ``_renderTableAsMarkdown``；
对外经 ``document_parser.__getattr__`` 惰性再导出 ⇒
``from app.services.document_parser import _parsePptx`` 仍可用。
"""

from __future__ import annotations

from app.services.document_parser import (
    DocumentParserError,
    TextBlock,
    _renderTableAsMarkdown,
)


def _shapeText(shape: object) -> str | None:
    """shape 的文本框文本（去首尾空白）；无文本框或文本为空返回 None。"""
    if not getattr(shape, "has_text_frame", False):
        return None
    text = (shape.text_frame.text or "").strip()  # type: ignore[attr-defined]
    return text or None


def _slideTableRows(shape: object) -> list[list[str]]:
    """表格 shape → 二维文本网格；全空行剔除（不产无意义行列）。"""
    rows = [
        [(cell.text or "").strip() for cell in row.cells]
        for row in shape.table.rows  # type: ignore[attr-defined]
    ]
    return [row for row in rows if any(row)]


def _isSameShape(shape: object, other: object) -> bool:
    """按 ``shape_id`` 判等 —— python-pptx 每次访问都返回新的代理对象，
    身份比较（``is``）不可靠。"""
    return getattr(shape, "shape_id", None) == getattr(other, "shape_id", None)


def _pptxBlock(
    text: str,
    *,
    pageNumber: int,
    sectionName: str | None,
    sectionPath: list[str] | None,
    paragraphNo: int,
    blockType: str = "text",
    tableData: dict | None = None,
) -> TextBlock:
    """构造一个 PPTX 块（页号/章节字段由调用方按页传入）。"""
    return TextBlock(
        text=text,
        page_number=pageNumber,
        section_name=sectionName,
        paragraph_no=paragraphNo,
        block_type=blockType,
        table_data=tableData,
        section_path=sectionPath,
    )


def _parsePptx(content: bytes) -> list[TextBlock]:
    """解析 PPTX：每张幻灯片拆成 标题块 / 正文块 / 表格块。

    定位语义（批 2b-ii 行为变更，A5 无 PPT 用例 ⇒ 零回归）：
    - ``page_number`` = **幻灯片序号**（1-based，enumerate 顺序）。旧实现
      恒 None；修正后下游按页切分 / 页级指标自动受益。空幻灯片不产块，
      但其序号不被压缩（页号反映真实位置）。
    - ``paragraph_no`` = 文档内**块**序号（全局递增，每块唯一）。旧实现
      等于幻灯片序号；块数不再逐一页 ⇔ 一序号。
    - ``section_name`` = 该页标题（无标题则 None）；正文/表格块继承。
    - ``section_path`` = ``[标题]``（PPT 只做一层；设计稿不要求多级标题栈）。
      无标题时为 None（不臆造章节名）。

    标题识别：优先真实标题占位符（``slide.shapes.title``）；无占位符时
    沿用旧语义 —— 第一个非空文本框当标题（兼容无标题版式的导出件）。

    正文：其余文本框按 shape 顺序合并为一**块**（保留 2026-09-14 决策：
    PPT 的「段」概念弱，按框切会把 30 页培训册碎成数百块）。

    表格：``shape.has_table`` → B2 双表征 ``block_type='table'`` +
    ``table_data={header, rows}``；**行级化不在适配器做**，由 Worker 的
    ``expandTableRows`` 统一展开（与 DOCX/XLSX 同一边界）。

    备注（批 4b）：有备注页且备注文本非空 ⇒ 该页追加一个 ``[备注] …`` 文本块
    （设计稿「需要时提取」落地；备注常含操作要点/检查项）。
    """
    try:
        import io

        from pptx import Presentation

        prs = Presentation(io.BytesIO(content))
    except Exception as e:
        raise DocumentParserError(f"PPTX parsing failed: {e}") from e

    blocks: list[TextBlock] = []
    paragraphNo = 1
    for slideIndex, slide in enumerate(prs.slides, start=1):
        titleShape = slide.shapes.title
        titleText = _shapeText(titleShape) if titleShape is not None else None

        bodyParts: list[str] = []
        tableShapes: list[object] = []
        for shape in slide.shapes:
            if getattr(shape, "has_table", False):
                tableShapes.append(shape)
                continue
            text = _shapeText(shape)
            if text is None:
                continue
            if titleShape is not None and _isSameShape(shape, titleShape):
                continue  # 标题占位符已在上面处理，不重复进正文
            bodyParts.append(text)

        # 无标题占位符（或占位符为空）时：第一个非空文本框当标题（旧语义）
        if titleText is None and bodyParts:
            titleText = bodyParts.pop(0)

        sectionName = titleText
        sectionPath = [titleText] if titleText else None

        if titleText is not None:
            blocks.append(
                _pptxBlock(
                    titleText,
                    pageNumber=slideIndex,
                    sectionName=sectionName,
                    sectionPath=sectionPath,
                    paragraphNo=paragraphNo,
                )
            )
            paragraphNo += 1
        if bodyParts:
            blocks.append(
                _pptxBlock(
                    "\n".join(bodyParts),
                    pageNumber=slideIndex,
                    sectionName=sectionName,
                    sectionPath=sectionPath,
                    paragraphNo=paragraphNo,
                )
            )
            paragraphNo += 1
        for shape in tableShapes:
            rows = _slideTableRows(shape)
            if not rows:
                continue
            blocks.append(
                _pptxBlock(
                    _renderTableAsMarkdown(rows),
                    pageNumber=slideIndex,
                    sectionName=sectionName,
                    sectionPath=sectionPath,
                    paragraphNo=paragraphNo,
                    blockType="table",
                    tableData={"header": rows[0], "rows": rows[1:]},
                )
            )
            paragraphNo += 1
        if getattr(slide, "has_notes_slide", False):
            notesFrame = slide.notes_slide.notes_text_frame
            notesText = (notesFrame.text or "").strip() if notesFrame else ""
            if notesText:
                blocks.append(
                    _pptxBlock(
                        f"[备注] {notesText}", pageNumber=slideIndex,
                        sectionName=sectionName, sectionPath=sectionPath,
                        paragraphNo=paragraphNo,
                    )
                )
                paragraphNo += 1
    return blocks
