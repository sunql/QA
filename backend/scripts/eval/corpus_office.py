"""批 2b-ii A5 扩展：Word 表格合同 / 真 xlsx / PPT 培训册生成器。

从 ``build_corpus`` 拆出（三格式生成器会把原文件推过 800 行治理上限）。
业务字面量在 ``corpus_office_specs``；本模块只负责渲染产物 + 用真实适配器回读
定位（段号/页号），并把结果交给共享的 ``_makeCase`` 组装成 golden 用例。

去识别化继承：问题一律用业务属性（供应商/物料/主题概念词）定位文档，
不出现 ``DOC-EVAL-xxx`` 业务编号或文档标题。生成期由
``build_corpus.validateAttributeUniqueness`` 强制校验唯一性。
"""

from __future__ import annotations

import io
from pathlib import Path

from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

from scripts.eval.corpus_common import (
    _docxParagraphsWith,
    _makeCase,
    _pptxPagesWith,
)
from scripts.eval.corpus_common import _xlsxRowParagraphsWith as _xlsxRowLocators
from scripts.eval.corpus_office_specs import (
    DECK_SPECS,
    SPREADSHEET_SPECS,
    WORD_TABLE_SPECS,
)

# ---------------------------------------------------------------------------
# Word 表格合同（DOCX）
# ---------------------------------------------------------------------------


def _appendDocxTable(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    """追加一张带表头的网格表（python-docx 的 add_table 从空行起）。"""
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for cell, text in zip(table.rows[0].cells, headers, strict=True):
        cell.text = str(text)
    for row in rows:
        cells = table.add_row().cells
        for cell, text in zip(cells, row, strict=True):
            cell.text = str(text)


def _wordContractDocxBytes(docId: str, spec: dict) -> bytes:
    """渲染一篇「表格条款版」Word 合同（付款/交付条款落在真实表格）。"""
    doc = Document()
    doc.add_paragraph(f"编号：{docId}")
    doc.add_heading("采购合同（表格条款版）", level=1)
    doc.add_heading("第一条 合同双方", level=2)
    doc.add_paragraph(f"买方：启明制造股份有限公司；卖方：{spec['supplier']}有限公司。")
    doc.add_heading("第二条 合同标的与金额", level=2)
    amount = spec["qty"] * spec["unitPrice"]
    doc.add_paragraph(
        f"卖方向买方供应{spec['material']}，数量 {spec['qty']} 吨，"
        f"单价 {spec['unitPrice']} 元/吨，合同总金额为人民币 {amount:,} 元（含税）。"
    )
    doc.add_heading("第三条 付款方式", level=2)
    doc.add_paragraph("双方约定的付款节点如下：")
    _appendDocxTable(doc, ["付款节点", "比例", "期限"], spec["paymentRows"])
    doc.add_heading("第四条 交付期限", level=2)
    doc.add_paragraph("交付批次安排如下：")
    _appendDocxTable(doc, ["批次", "品名", "数量（吨）", "交付日期"], spec["deliveryRows"])
    doc.add_heading("第五条 违约责任", level=2)
    doc.add_paragraph(
        f"卖方逾期交货的，每逾期一日，按合同总金额的 {spec['penaltyRate']} 向买方支付逾期交货扣款（违约金）。"
    )
    doc.add_paragraph("本合同一式两份，双方各执一份，自双方盖章之日起生效。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def buildWordTableContracts(
    corpusDir: Path, firstDocNo: int, securityLevels: tuple[str, ...]
) -> tuple[list[dict], list[dict], list[Path]]:
    """生成 Word 表格合同（每篇 2 个用例：付款比例 + 交付日期/违约金）。"""
    documents: list[dict] = []
    files: list[Path] = []
    cases: list[dict] = []

    for idx, spec in enumerate(WORD_TABLE_SPECS):
        docId = f"DOC-EVAL-{firstDocNo + idx:03d}"
        filename = f"word_contract_{idx + 1:03d}.docx"
        path = corpusDir / filename
        path.write_bytes(_wordContractDocxBytes(docId, spec))
        files.append(path)
        level = securityLevels[idx % len(securityLevels)]
        matchAttributes = {"supplier": spec["supplier"], "material": spec["material"]}
        documents.append(
            {
                "id": docId,
                "filename": filename,
                "type": "word_table",
                "title": spec["title"],
                "securityLevel": level,
                "supplier": spec["supplier"],
                "material": spec["material"],
                "penaltyRate": spec["penaltyRate"],
            }
        )
        for questionSpec in spec["questions"]:
            anchor = questionSpec["anchor"]
            question = questionSpec["template"].format(supplier=spec["supplier"], material=spec["material"])
            cases.append(
                _makeCase(
                    f"w-{len(cases) + 1:03d}",
                    "word_table",
                    question,
                    [docId],
                    [],  # DOCX 无页码
                    _docxParagraphsWith(path, [anchor]),
                    locatorAnchors=[anchor],
                    securityLevel=level,
                    matchAttributes=matchAttributes,
                )
            )
    return documents, cases, files


# ---------------------------------------------------------------------------
# 真 xlsx（报价单/对账小表 + 合并表头）
# ---------------------------------------------------------------------------


def _xlsxBytes(spec: dict) -> bytes:
    """渲染两 sheet 报价工作簿：sheet1 有合并表头 banner + 数据行，sheet2 对账。"""
    wb = Workbook()
    quoteSheet = wb.active
    quoteSheet.title = spec["sheetNames"][0]
    # 合并表头（banner）：跨整行，值只留在左上角 —— 适配器应保留 mergedRegions。
    quoteSheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(spec["quoteHeaders"]))
    quoteSheet.cell(1, 1).value = spec["banner"]
    for col, value in enumerate(spec["quoteHeaders"], start=1):
        quoteSheet.cell(2, col).value = value
    amount = spec["unitPrice"] * spec["qty"]
    dataRow = [spec["supplier"], spec["material"], spec["unitPrice"], spec["qty"], amount]
    for col, value in enumerate(dataRow, start=1):
        quoteSheet.cell(3, col).value = value

    ledgerSheet = wb.create_sheet(spec["sheetNames"][1])
    for col, value in enumerate(spec["ledgerHeaders"], start=1):
        ledgerSheet.cell(1, col).value = value
    for col, value in enumerate(spec["ledgerRow"], start=1):
        ledgerSheet.cell(2, col).value = value

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def buildSpreadsheets(
    corpusDir: Path, firstDocNo: int, securityLevels: tuple[str, ...]
) -> tuple[list[dict], list[dict], list[Path]]:
    """生成真 xlsx（每篇 1 个用例：报价单价，expectedParagraphs 指行块）。"""
    documents: list[dict] = []
    files: list[Path] = []
    cases: list[dict] = []

    for idx, spec in enumerate(SPREADSHEET_SPECS):
        docId = f"DOC-EVAL-{firstDocNo + idx:03d}"
        filename = f"spreadsheet_{idx + 1:03d}.xlsx"
        path = corpusDir / filename
        path.write_bytes(_xlsxBytes(spec))
        files.append(path)
        level = securityLevels[idx % len(securityLevels)]
        documents.append(
            {
                "id": docId,
                "filename": filename,
                "type": "spreadsheet",
                "title": spec["title"],
                "securityLevel": level,
                "supplier": spec["supplier"],
                "material": spec["material"],
                "quoteNo": spec["quoteNo"],
            }
        )
        for questionSpec in spec["questions"]:
            anchor = questionSpec["anchor"]
            question = questionSpec["template"].format(supplier=spec["supplier"], material=spec["material"])
            cases.append(
                _makeCase(
                    f"s-{len(cases) + 1:03d}",
                    "spreadsheet",
                    question,
                    [docId],
                    [],  # xlsx 无页码
                    _xlsxRowLocators(path, [anchor]),
                    locatorAnchors=[anchor],
                    securityLevel=level,
                    matchAttributes={"supplier": spec["supplier"], "material": spec["material"]},
                )
            )
    return documents, cases, files


# ---------------------------------------------------------------------------
# PPT 培训册
# ---------------------------------------------------------------------------


def _pptxBytes(spec: dict) -> bytes:
    """渲染培训册：标题页 + 正文页（真实标题占位符）+ 末页表格。"""
    prs = Presentation()

    titleSlide = prs.slides.add_slide(prs.slide_layouts[0])
    titleSlide.shapes.title.text = spec["topic"]
    if len(titleSlide.placeholders) > 1:
        titleSlide.placeholders[1].text = spec["subtitle"]

    for slideSpec in spec["slides"]:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = slideSpec["title"]
        body = slide.placeholders[1].text_frame
        bullets = slideSpec["bullets"]
        body.text = bullets[0]
        for bullet in bullets[1:]:
            body.add_paragraph().text = bullet

    tableSpec = spec["table"]
    tableSlide = prs.slides.add_slide(prs.slide_layouts[5])
    tableSlide.shapes.title.text = tableSpec["title"]
    shape = tableSlide.shapes.add_table(
        len(tableSpec["rows"]) + 1,
        len(tableSpec["header"]),
        Inches(0.5),
        Inches(1.5),
        Inches(9),
        Inches(2.5),
    )
    table = shape.table
    for col, value in enumerate(tableSpec["header"]):
        table.cell(0, col).text = value
    for rowIdx, row in enumerate(tableSpec["rows"], start=1):
        for col, value in enumerate(row):
            table.cell(rowIdx, col).text = value

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def buildTrainingDecks(
    corpusDir: Path, firstDocNo: int, securityLevels: tuple[str, ...]
) -> tuple[list[dict], list[dict], list[Path]]:
    """生成 PPT 培训册（每篇 2 个用例：正文页 + 表格页，expectedPages 为页号）。"""
    documents: list[dict] = []
    files: list[Path] = []
    cases: list[dict] = []

    for idx, spec in enumerate(DECK_SPECS):
        docId = f"DOC-EVAL-{firstDocNo + idx:03d}"
        filename = f"training_deck_{idx + 1:03d}.pptx"
        path = corpusDir / filename
        path.write_bytes(_pptxBytes(spec))
        files.append(path)
        level = securityLevels[idx % len(securityLevels)]
        documents.append(
            {
                "id": docId,
                "filename": filename,
                "type": "deck",
                "title": spec["topic"],
                "securityLevel": level,
            }
        )
        for questionSpec in spec["questions"]:
            anchor = questionSpec["anchor"]
            cases.append(
                _makeCase(
                    f"d-{len(cases) + 1:03d}",
                    "deck",
                    questionSpec["template"],
                    [docId],
                    _pptxPagesWith(path, [anchor]),
                    [],
                    locatorAnchors=[anchor],
                    securityLevel=level,
                    matchTerms=[anchor],
                )
            )
    return documents, cases, files
