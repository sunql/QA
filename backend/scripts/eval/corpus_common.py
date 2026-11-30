"""A5 语料生成的共享小工具（build_corpus / corpus_office 共用）。

从 ``build_corpus`` 拆出以控制单文件行数（批 2b-ii 新增三格式生成器会把
原文件推过 800 行治理上限）。这里只放**与具体格式无关**的逻辑：

- ``_makeCase`` 用例字典构造（各格式生成器共用同一形状）
- ``_normalize`` 空白归一化（锚点定位/唯一性校验共用）
- ``_docxParagraphsWith`` / ``_xlsxRowParagraphsWith`` / ``_pptxPagesWith``
  在已写盘产物上复算段号/页号（**走真实适配器**，保证 golden 与解析结果
  同一套编号）
- ``_documentTexts`` 回读全文，供属性唯一性校验

这一层不做任何渲染，也不持有业务字面量（那些在 ``corpus_specs``）。
"""

from __future__ import annotations

import re
from pathlib import Path

_WS_RE = re.compile(r"\s+")


def _normalize(text: str) -> str:
    return _WS_RE.sub("", text)


def _makeCase(
    caseId: str,
    caseType: str,
    question: str,
    expectedDocuments: list[str],
    expectedPages: list[int],
    expectedParagraphs: list[int],
    locatorAnchors: list[str],
    negative: bool = False,
    securityLevel: str | None = None,
    matchAttributes: dict | None = None,
    matchTerms: list[str] | None = None,
) -> dict:
    """用例字典。

    ``locatorAnchors`` 是 expectedPages/expectedParagraphs 的派生依据（测试
    用它在一个个已提交产物上复算定位）；``matchAttributes`` / ``matchTerms``
    是问题里用来唯一定位文档的业务属性，供生成期唯一性校验与测试复核。
    """
    case = {
        "id": caseId,
        "type": caseType,
        "question": question,
        "expectedDocuments": expectedDocuments,
        "expectedPages": expectedPages,
        "expectedParagraphs": expectedParagraphs,
        "locatorAnchors": locatorAnchors,
        "negative": negative,
    }
    if securityLevel is not None:
        case["securityLevel"] = securityLevel
    if matchAttributes is not None:
        case["matchAttributes"] = matchAttributes
    if matchTerms is not None:
        case["matchTerms"] = matchTerms
    return case


def _docxParagraphsWith(path: Path, anchors: list[str]) -> list[int]:
    """回读 DOCX，返回命中锚点的**块号**（段落与表格块按文档流顺序编号）。

    DOCX 没有页码（``page_number=None``），批 2b-ii 的 Word 用例与 Excel 说明
    都用段号定位。编号必须与 ``office_adapters._parseDocx`` 一致：它按
    ``document.element.body`` 顺序遍历，非空段落与表格都各占一个块号——旧版
    只计段落，表格之后的段号会整体前移一位。
    """
    from app.services.office_adapters import _parseDocx

    blocks = _parseDocx(path.read_bytes())
    normalizedAnchors = [_normalize(anchor) for anchor in anchors]
    hits = sorted(
        {
            block.paragraph_no
            for block in blocks
            if block.paragraph_no is not None
            and any(anchor in _normalize(block.text) for anchor in normalizedAnchors)
        }
    )
    if not hits:
        raise RuntimeError(f"锚点 {anchors} 在 {path.name} 中未命中，语料与 golden 失配")
    return hits


def _xlsxRowParagraphsWith(path: Path, anchors: list[str]) -> list[int]:
    """回读 XLSX，返回命中锚点的**行级块号**（``block_type='table_row'``）。

    适配器把每个 sheet 拆成「1 个 table 块 + 每个数据行 1 个 table_row 块」，
    Excel 用例的 ``expectedParagraphs`` 指行级化块所在序号（spec §A5）。表格
    块的 markdown 也包含同一串值，故优先只看行块；万一锚点只在表头（table
    块独有）才回落全块，保证不误报「未命中」。
    """
    from app.services.office_adapters import _parseXlsx

    blocks = _parseXlsx(path.read_bytes())
    normalizedAnchors = [_normalize(anchor) for anchor in anchors]

    def _hits(blockTypes: set[str]) -> list[int]:
        return sorted(
            {
                block.paragraph_no
                for block in blocks
                if block.paragraph_no is not None
                and block.block_type in blockTypes
                and any(anchor in _normalize(block.text) for anchor in normalizedAnchors)
            }
        )

    hits = _hits({"table_row"}) or _hits({"table", "table_row"})
    if not hits:
        raise RuntimeError(f"锚点 {anchors} 在 {path.name} 中未命中，语料与 golden 失配")
    return hits


def _pptxPagesWith(path: Path, anchors: list[str]) -> list[int]:
    """回读 PPTX，返回命中锚点的**幻灯片页号**（1-based，去重升序）。"""
    from app.services.pptx_adapter import _parsePptx

    blocks = _parsePptx(path.read_bytes())
    normalizedAnchors = [_normalize(anchor) for anchor in anchors]
    pages = sorted(
        {
            block.page_number
            for block in blocks
            if block.page_number is not None
            and any(anchor in _normalize(block.text) for anchor in normalizedAnchors)
        }
    )
    if not pages:
        raise RuntimeError(f"锚点 {anchors} 在 {path.name} 中未命中，语料与 golden 失配")
    return pages


def _documentTexts(files: list[Path]) -> dict[str, str]:
    """回读每篇产物的全文（归一化），用于问题属性唯一性校验。

    统一走真实适配器（含表格文本），而不是只读 ``doc.paragraphs``——DOCX
    表格与 XLSX/PPTX 的属性值都在表格里，漏读会让唯一性校验误判「候选为空」。
    """
    from app.services.office_adapters import _parseDocx, _parseXlsx
    from app.services.pptx_adapter import _parsePptx

    texts: dict[str, str] = {}
    for path in files:
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            import pypdf

            reader = pypdf.PdfReader(str(path))
            raw = "".join(page.extract_text() or "" for page in reader.pages)
        elif suffix == ".docx":
            raw = "".join(block.text for block in _parseDocx(path.read_bytes()))
        elif suffix == ".xlsx":
            raw = "".join(block.text for block in _parseXlsx(path.read_bytes()))
        elif suffix == ".pptx":
            raw = "".join(block.text for block in _parsePptx(path.read_bytes()))
        else:  # pragma: no cover —— 生成器只产出以上四种
            raise RuntimeError(f"不支持回读的语料格式: {path.name}")
        texts[path.name] = _normalize(raw)
    return texts
