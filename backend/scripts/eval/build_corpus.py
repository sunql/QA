"""A5 合成语料与 golden 集生成器（确定性，seed 驱动）。

产出：
- ``corpus/``：40 篇（合同 14 PDF / 制度 14 PDF / Excel 说明 12 DOCX），
  业务编号 DOC-EVAL-001..040 连续分配（编号写入文档首段，供入库后识别）。
- ``golden.json``：60 用例（contract 22 / policy 20 / excel 14 / negative 4）。

确定性约束：全部随机取自 ``random.Random(seed)``；docx/pdf 字节含生成
时间戳，因此"确定性"以 ``golden.json`` 与**提取文本**为准（测试如此断言）。

页号/段号不是手填的：PDF 写盘后用 pypdf 回读、DOCX 用 python-docx 回读，
按文档里的锚点短语定位。这样 expectedPages 永远与真实产物一致，不会因为
模板改了一行文字就静默错位。``locatorAnchors`` 随用例写入 golden，供测试
在**已提交产物**上复算同一套定位。

问题一律用业务属性（供应商、物料、制度概念词）定位文档，不出现
``DOC-EVAL-xxx`` 业务编号——否则检索命中会退化成字符串套路，基准测不出
真实的语义检索回归。生成期用 ``validateAttributeUniqueness`` 校验每个问题
的属性在同类型语料中只命中期望文档。
"""

from __future__ import annotations

import argparse
import io
import json
import random
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from docx import Document
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle

from scripts.eval.corpus_specs import (
    CROSS_PAGE_INDICES,
    DISTRACTOR_CONTRACT_NOS,
    DISTRACTOR_MATERIAL,
    DISTRACTOR_PAIR,
    DISTRACTOR_RATES,
    EXCEL_SPECS,
    MATERIALS,
    NEGATIVE_QUESTIONS,
    POLICY_SPECS,
    QUALITY_STANDARDS,
    SUPPLIERS,
)

CONTRACT_COUNT = 14
POLICY_COUNT = 14
EXCEL_COUNT = 12
NEGATIVE_COUNT = 4

_CJK_FONT = "STSong-Light"
pdfmetrics.registerFont(UnicodeCIDFont(_CJK_FONT))

_WS_RE = re.compile(r"\s+")
_BASE_SIGN_DATE = date(2025, 3, 3)
_SECURITY_LEVELS = ("L1", "L2", "L3")
_PREPAY_RAW_DAYS = (5, 7, 10)

# --- 栅格化对决语料（批 2b-i Task 5）---------------------------------------
#: 主对决用 150DPI：与 sidecar 默认 PARSE_DPI 对齐（规范要求栅格输入测 150/200 两档）。
RASTER_DPI = 150
#: 200DPI 探针（仅诊断，不进检索语料，避免同内容重复文档污染指标）。
RASTER_PROBE_DPI = 200
#: 低 DPI 噪声挑战。
RASTER_NOISE_LOW_DPI = 72
#: 栅格语料目录名（与 A5 原始 corpus 并列存放）。
RASTER_CORPUS_DIRNAME = "corpus_raster"
#: 清洁对决文档：12 篇（合同 1-10 + 制度 1-2）。
RASTER_CLEAN_CONTRACT_IDS = tuple(f"DOC-EVAL-{idx:03d}" for idx in range(1, 11))
RASTER_CLEAN_POLICY_IDS = ("DOC-EVAL-015", "DOC-EVAL-016")
#: 噪声挑战来源（不进用例：只测 OCR/表格/耗时，不参与 hit@3/CER 检索指标之外的比较）。
RASTER_NOISE_SOURCES = (
    ("DOC-EVAL-011", "watermark"),
    ("DOC-EVAL-012", "dpi72"),
    ("DOC-EVAL-017", "watermark_dpi72"),
)
#: 200DPI 探针来源。
RASTER_PROBE_SOURCE = "DOC-EVAL-002"


@dataclass(frozen=True)
class CorpusBuild:
    files: list[Path]
    golden: dict


def buildCorpus(outDir: Path, seed: int = 42) -> CorpusBuild:
    """生成 40 篇语料 + 60 用例，返回产物清单与 golden 字典。"""
    outDir = Path(outDir)
    corpusDir = outDir / "corpus"
    corpusDir.mkdir(parents=True, exist_ok=True)
    _clearGeneratedArtifacts(corpusDir)

    rng = random.Random(seed)
    files: list[Path] = []
    documents: list[dict] = []
    cases: list[dict] = []

    contractDocs, contractCases, contractFiles = _buildContracts(corpusDir, rng)
    policyDocs, policyCases, policyFiles = _buildPolicies(corpusDir)
    excelDocs, excelCases, excelFiles = _buildExcelExplainers(corpusDir)

    documents = contractDocs + policyDocs + excelDocs
    cases = contractCases + policyCases + excelCases + _negativeCases()
    files = contractFiles + policyFiles + excelFiles

    golden = {"version": 1, "seed": seed, "documents": documents, "cases": cases}
    build = CorpusBuild(files=files, golden=golden)
    violations = validateAttributeUniqueness(build)
    if violations:
        raise RuntimeError("用例属性唯一性校验失败：\n" + "\n".join(violations))

    goldenPath = outDir / "golden.json"
    goldenPath.write_text(
        json.dumps(golden, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return build


# ---------------------------------------------------------------------------
# 合同（PDF）
# ---------------------------------------------------------------------------


def _buildContracts(corpusDir: Path, rng: random.Random) -> tuple[list[dict], list[dict], list[Path]]:
    paramsList = [_contractParams(rng, idx) for idx in range(CONTRACT_COUNT)]
    _applyDistractorPair(paramsList)

    documents: list[dict] = []
    files: list[Path] = []
    cases: list[dict] = []

    for idx, params in enumerate(paramsList):
        docId = f"DOC-EVAL-{idx + 1:03d}"
        params["id"] = docId
        filename = f"contract_{idx + 1:03d}.pdf"
        path = corpusDir / filename
        path.write_bytes(_pdfBytes(_contractStory(params)))
        files.append(path)
        documents.append(
            {
                "id": docId,
                "filename": filename,
                "type": "contract",
                "title": f"{params['supplier']}采购合同",
                "securityLevel": params["securityLevel"],
                "supplier": params["supplier"],
                "material": params["material"],
                "amount": params["amount"],
                "penaltyRate": params["rate"],
            }
        )

        penaltyAnchors = ["6.1", "6.2"] if params["crossPage"] else [params["rate"]]
        matchAttributes: dict = {
            "supplier": params["supplier"],
            "material": params["material"],
        }
        if idx in DISTRACTOR_PAIR:
            matchAttributes["penaltyRate"] = params["rate"]
        cases.append(
            _makeCase(
                f"c-{len(cases) + 1:03d}",
                "contract",
                _penaltyQuestion(idx, params),
                [docId],
                _pdfPagesWith(path, penaltyAnchors),
                [],
                locatorAnchors=penaltyAnchors,
                securityLevel=params["securityLevel"],
                matchAttributes=matchAttributes,
            )
        )

        # 每篇合同还有 1 个附加用例（共 8 篇），覆盖付款/交付/金额/质量四类口径
        extra = _contractExtraCase(idx, params, path, len(cases))
        if extra is not None:
            cases.append(extra)

    return documents, cases, files


def _contractParams(rng: random.Random, idx: int) -> dict:
    # 每篇合同一种物料：问题靠 (供应商, 物料) 就能唯一定位文档，
    # 不靠首段的 DOC-EVAL-xxx 业务编号（那会让检索命中变成字符串套路）
    material = MATERIALS[idx]
    qty = rng.choice((80, 120, 160, 200))
    unitPrice = rng.randint(40, 220) * 50
    signDate = _BASE_SIGN_DATE + timedelta(days=idx * 13)
    return {
        "id": "",  # 生成时填 DOC-EVAL-xxx
        "supplier": rng.choice(SUPPLIERS),
        "material": material,
        "qty": qty,
        "unitPrice": unitPrice,
        "amount": qty * unitPrice,
        "signDate": signDate,
        "contractNo": f"HT-2025-{idx + 1:04d}",
        "rate": rng.choice(("0.3%", "0.5%", "1%")),
        "prepayDays": rng.choice(_PREPAY_RAW_DAYS),
        "crossPage": idx in CROSS_PAGE_INDICES,
        "standard": QUALITY_STANDARDS[idx],
        "securityLevel": _SECURITY_LEVELS[idx % len(_SECURITY_LEVELS)],
        # 交付期限表三批次
        "batchDates": [
            signDate + timedelta(days=30),
            signDate + timedelta(days=60),
            signDate + timedelta(days=90),
        ],
    }


def _penaltyQuestion(idx: int, params: dict) -> str:
    """违约金问题。按（供应商 + 物料）定位文档，不点名 DOC-EVAL 业务编号。

    干扰对两份合同共享（供应商, 物料），靠问题里引用的**费率**区分；
    这正是孪生合同要考察的语义分辨力。
    """
    if idx in DISTRACTOR_PAIR:
        return (
            f"华信实业供应的{params['material']}有两份采购合同，"
            f"约定逾期交货扣款为每日 {params['rate']} 的是哪一份？"
        )
    return f"供应商{params['supplier']}供应的{params['material']}采购合同约定的逾期交货扣款比例为每日多少？"


def _applyDistractorPair(paramsList: list[dict]) -> None:
    """近似干扰对：同供应商/物料/金额/日期，只有违约金率与合同编号不同。"""
    left, right = DISTRACTOR_PAIR
    base = dict(paramsList[left])
    base.update(
        {
            "supplier": "华信实业",
            # 专用物料：保证"冷轧钢卷"只出现在这对孪生合同里，
            # 干扰力来自费率而非稀缺词
            "material": DISTRACTOR_MATERIAL,
            "qty": 160,
            "unitPrice": 8000,
            "amount": 160 * 8000,
            "standard": "GB/T 700",
        }
    )
    for offset, idx in enumerate((left, right)):
        params = dict(base)
        params["rate"] = DISTRACTOR_RATES[offset]
        params["contractNo"] = DISTRACTOR_CONTRACT_NOS[offset]
        paramsList[idx] = params


def _contractStory(params: dict) -> list:
    styles = _pdfStyles()
    amountText = f"{params['amount']:,}"
    story: list = [
        Paragraph(f"编号：{params['id']}", styles["normal"]),
        Paragraph("采购合同", styles["title"]),
        Paragraph(f"合同编号：{params['contractNo']}", styles["normal"]),
        Paragraph("第一条 合同双方", styles["heading"]),
        Paragraph(
            f"买方：启明制造股份有限公司（以下简称“买方”）；"
            f"卖方：{params['supplier']}有限公司（以下简称“卖方”）。",
            styles["normal"],
        ),
        Paragraph(
            f"签订日期：{params['signDate'].isoformat()}；签订地点：上海市。",
            styles["normal"],
        ),
        Paragraph("第二条 合同标的与金额", styles["heading"]),
        Paragraph(
            f"卖方向买方供应{params['material']}，数量 {params['qty']} 吨，"
            f"单价 {params['unitPrice']} 元/吨，合同总金额为人民币 {amountText} 元（含税）。",
            styles["normal"],
        ),
        Paragraph("第三条 付款方式", styles["heading"]),
        Paragraph(
            "买方在合同签订后 10 个工作日内支付合同总金额的 30% 作为预付款；"
            "货到验收合格后 30 个工作日内支付 60%；余款 10% 作为质保金，"
            "于质保期满后 30 日内无息支付。",
            styles["normal"],
        ),
        Paragraph("第四条 交付期限", styles["heading"]),
        Paragraph("卖方应按下列批次交付：", styles["normal"]),
        _deliveryTable(params),
        Paragraph("第五条 质量标准", styles["heading"]),
        Paragraph(
            f"{params['material']}应符合国家标准 {params['standard']} 的规定，"
            "验收以买方质检部门出具的检验报告为准。",
            styles["normal"],
        ),
        Paragraph("第六条 违约责任", styles["heading"]),
        Paragraph(
            "6.1 卖方逾期交货的，每逾期一日，按合同总金额的 "
            f"{params['rate']} 向买方支付逾期交货扣款（违约金），",
            styles["normal"],
        ),
    ]
    if params["crossPage"]:
        story.append(PageBreak())
    story.extend(
        [
            Paragraph(
                "6.2 上款扣款自约定交付日次日起算，累计不超过合同总金额的 20%；"
                "逾期超过 30 日的，买方有权解除合同并要求赔偿损失。",
                styles["normal"],
            ),
            Paragraph("第七条 其他", styles["heading"]),
            Paragraph(
                "本合同一式两份，双方各执一份，自双方盖章之日起生效。未尽事宜由双方协商解决。",
                styles["normal"],
            ),
        ]
    )
    return story


def _deliveryTable(params: dict) -> Table:
    styles = _pdfStyles()
    header = ["批次", "品名", "数量（吨）", "交付日期"]
    rows = [
        ["1", params["material"], str(params["qty"] // 2), params["batchDates"][0].isoformat()],
        ["2", params["material"], str(params["qty"] // 4), params["batchDates"][1].isoformat()],
        [
            "3",
            params["material"],
            str(params["qty"] - params["qty"] // 2 - params["qty"] // 4),
            params["batchDates"][2].isoformat(),
        ],
    ]
    data = [[Paragraph(cell, styles["normal"]) for cell in header]]
    data.extend([Paragraph(cell, styles["normal"]) for cell in row] for row in rows)
    table = Table(data, colWidths=[50, 150, 90, 120])
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.6, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF7")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    return table


def _contractExtraCase(idx: int, params: dict, path: Path, ordinal: int) -> dict | None:
    docId = params["id"]
    matchAttributes = {"supplier": params["supplier"], "material": params["material"]}
    subject = f"供应商{params['supplier']}供应的{params['material']}采购合同"
    if idx in (0, 3, 6, 11):
        anchors = ["30%作为预付款"]
        question = f"{subject}约定的预付款比例是多少？"
    elif idx in (1, 7):
        anchors = [params["batchDates"][0].isoformat()]
        question = f"{subject}的交付期限表中，第一批次的交付日期是哪天？"
    elif idx == 4:
        anchors = [f"{params['amount']:,}"]
        question = f"{subject}的合同总金额是多少元？"
    elif idx == 12:
        anchors = [params["standard"]]
        question = f"{subject}约定适用哪个国家标准？"
    else:
        return None
    return _makeCase(
        f"c-{ordinal + 1:03d}",
        "contract",
        question,
        [docId],
        _pdfPagesWith(path, anchors),
        [],
        locatorAnchors=anchors,
        securityLevel=params["securityLevel"],
        matchAttributes=matchAttributes,
    )


# ---------------------------------------------------------------------------
# 制度（PDF）
# ---------------------------------------------------------------------------


def _buildPolicies(corpusDir: Path) -> tuple[list[dict], list[dict], list[Path]]:
    documents: list[dict] = []
    files: list[Path] = []
    cases: list[dict] = []

    for idx, spec in enumerate(POLICY_SPECS):
        docId = f"DOC-EVAL-{CONTRACT_COUNT + idx + 1:03d}"
        filename = f"policy_{idx + 1:03d}.pdf"
        path = corpusDir / filename
        path.write_bytes(_pdfBytes(_policyStory(docId, spec)))
        files.append(path)
        level = _SECURITY_LEVELS[idx % len(_SECURITY_LEVELS)]
        documents.append(
            {
                "id": docId,
                "filename": filename,
                "type": "policy",
                "title": spec["name"],
                "securityLevel": level,
            }
        )
        for question, anchor, matchTerm in spec["questions"]:
            cases.append(
                _makeCase(
                    f"p-{len(cases) + 1:03d}",
                    "policy",
                    question,
                    [docId],
                    _pdfPagesWith(path, [anchor]),
                    [],
                    locatorAnchors=[anchor],
                    securityLevel=level,
                    matchTerms=[matchTerm],
                )
            )
    return documents, cases, files


def _policyStory(docId: str, spec: dict) -> list:
    styles = _pdfStyles()
    story: list = [
        Paragraph(f"编号：{docId}", styles["normal"]),
        Paragraph(spec["name"], styles["title"]),
        Paragraph(f"（{spec['chapter']}）", styles["normal"]),
    ]
    for heading, text in spec["clauses"]:
        story.append(Paragraph(heading, styles["heading"]))
        story.append(Paragraph(text, styles["normal"]))
    story.append(Paragraph("附则", styles["heading"]))
    story.append(Paragraph(spec["appendix"], styles["normal"]))
    return story


# ---------------------------------------------------------------------------
# Excel 说明（DOCX）
# ---------------------------------------------------------------------------


def _buildExcelExplainers(corpusDir: Path) -> tuple[list[dict], list[dict], list[Path]]:
    documents: list[dict] = []
    files: list[Path] = []
    cases: list[dict] = []

    for idx, spec in enumerate(EXCEL_SPECS):
        docId = f"DOC-EVAL-{CONTRACT_COUNT + POLICY_COUNT + idx + 1:03d}"
        filename = f"excel_{idx + 1:03d}.docx"
        path = corpusDir / filename
        path.write_bytes(_excelDocxBytes(docId, spec))
        files.append(path)
        documents.append(
            {
                "id": docId,
                "filename": filename,
                "type": "excel",
                "title": spec["title"],
                "securityLevel": "L1",
            }
        )
        for question, anchor, matchTerm in spec["questions"]:
            cases.append(
                _makeCase(
                    f"x-{len(cases) + 1:03d}",
                    "excel",
                    question,
                    [docId],
                    [],
                    _docxParagraphsWith(path, [anchor]),
                    locatorAnchors=[anchor],
                    securityLevel="L1",
                    matchTerms=[matchTerm],
                )
            )
    return documents, cases, files


def _excelDocxBytes(docId: str, spec: dict) -> bytes:
    doc = Document()
    doc.add_paragraph(f"编号：{docId}")
    doc.add_heading(spec["title"], level=1)
    doc.add_paragraph(f"本说明依据 {spec['period']} 采购系统导出数据整理，统计口径为已确认收货订单。")
    table = doc.add_table(rows=1, cols=len(spec["headers"]))
    table.style = "Table Grid"
    for cell, text in zip(table.rows[0].cells, spec["headers"], strict=True):
        cell.text = text
    for row in spec["rows"]:
        cells = table.add_row().cells
        for cell, text in zip(cells, row, strict=True):
            cell.text = text
    for paragraph in spec["paragraphs"]:
        doc.add_paragraph(paragraph)
    doc.add_paragraph("数据来源：采购管理系统导出。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 负例 / 通用
# ---------------------------------------------------------------------------


def _negativeCases() -> list[dict]:
    return [
        _makeCase(
            f"n-{idx + 1:03d}",
            "negative",
            question,
            [],
            [],
            [],
            locatorAnchors=[],
            negative=True,
        )
        for idx, question in enumerate(NEGATIVE_QUESTIONS)
    ]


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

    ``locatorAnchors`` 是 expectedPages/expectedParagraphs 的派生依据（R5 用它
    在已提交产物上复算定位）；``matchAttributes`` / ``matchTerms`` 是问题里
    用来唯一定位文档的业务属性，供生成期唯一性校验与测试复核。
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


# ---------------------------------------------------------------------------
# 渲染与回读定位
# ---------------------------------------------------------------------------


def _pdfStyles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    normal = ParagraphStyle(
        "cnNormal",
        parent=base["Normal"],
        fontName=_CJK_FONT,
        fontSize=10.5,
        leading=17,
        spaceAfter=5,
    )
    heading = ParagraphStyle(
        "cnHeading",
        parent=normal,
        fontSize=13,
        leading=20,
        spaceBefore=7,
        spaceAfter=6,
    )
    title = ParagraphStyle(
        "cnTitle",
        parent=heading,
        fontSize=18,
        leading=26,
        alignment=TA_CENTER,
        spaceAfter=10,
    )
    return {"normal": normal, "heading": heading, "title": title}


def _pdfBytes(story: list) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        title="qa-system retrieval eval corpus",
        author="qa-system",
    )
    doc.build(story)
    return buf.getvalue()


def _normalize(text: str) -> str:
    return _WS_RE.sub("", text)


def _pdfPagesWith(path: Path, anchors: list[str]) -> list[int]:
    """回读 PDF，返回命中任一锚点的页码（1-based，去重升序）。"""
    import pypdf

    normalizedAnchors = [_normalize(anchor) for anchor in anchors]
    reader = pypdf.PdfReader(str(path))
    pages: list[int] = []
    for idx, page in enumerate(reader.pages):
        pageText = _normalize(page.extract_text() or "")
        if any(anchor in pageText for anchor in normalizedAnchors):
            pages.append(idx + 1)
    if not pages:
        raise RuntimeError(f"锚点 {anchors} 在 {path.name} 中未命中，语料与 golden 失配")
    return sorted(set(pages))


def _docxParagraphsWith(path: Path, anchors: list[str]) -> list[int]:
    """回读 DOCX，返回命中锚点的段号（仅计非空段落，与 document_parser 一致）。"""
    normalizedAnchors = [_normalize(anchor) for anchor in anchors]
    doc = Document(str(path))
    hits: list[int] = []
    paraNo = 0
    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        paraNo += 1
        normalizedText = _normalize(text)
        if any(anchor in normalizedText for anchor in normalizedAnchors):
            hits.append(paraNo)
    if not hits:
        raise RuntimeError(f"锚点 {anchors} 在 {path.name} 中未命中，语料与 golden 失配")
    return sorted(set(hits))


def _documentTexts(files: list[Path]) -> dict[str, str]:
    """回读每篇产物的全文（归一化），用于问题属性唯一性校验。"""
    import pypdf

    texts: dict[str, str] = {}
    for path in files:
        if path.suffix.lower() == ".pdf":
            reader = pypdf.PdfReader(str(path))
            raw = "".join(page.extract_text() or "" for page in reader.pages)
        else:
            doc = Document(str(path))
            raw = "".join(paragraph.text for paragraph in doc.paragraphs)
        texts[path.name] = _normalize(raw)
    return texts


def validateAttributeUniqueness(build: CorpusBuild) -> list[str]:
    """校验"问题里提到的业务属性"能在同类型语料中唯一定位到期望文档。

    这是评测有效性的底线：若某问题提到的（供应商, 物料）同时命中两篇合同，
    或者某制度问题的概念词在多份制度里出现，用例期望就不再是"唯一正确答案"，
    指标会被口径歧义污染。检索实现不影响本校验——它只看语料文本。
    """
    texts = _documentTexts(build.files)
    documents = build.golden["documents"]
    violations: list[str] = []
    for case in build.golden["cases"]:
        if case["negative"]:
            if case.get("matchAttributes") or case.get("matchTerms"):
                violations.append(f"{case['id']}: 负例不应携带定位属性")
            continue
        attributes = case.get("matchAttributes")
        terms = case.get("matchTerms")
        if attributes is None and terms is None:
            violations.append(f"{case['id']}: 正例缺少定位属性")
            continue
        candidates: list[str] = []
        for document in documents:
            if document["type"] != case["type"]:
                continue
            text = texts[document["filename"]]
            if attributes is not None and not all(
                _normalize(str(value)) in text for value in attributes.values()
            ):
                continue
            if terms is not None and not all(_normalize(term) in text for term in terms):
                continue
            candidates.append(document["id"])
        if candidates != case["expectedDocuments"]:
            violations.append(f"{case['id']}: 属性候选 {candidates} != 期望 {case['expectedDocuments']}")
    return violations


def _clearGeneratedArtifacts(corpusDir: Path) -> None:
    """清掉本生成器自己的产物（缩小篇数时不留陈旧文件）；不碰其他文件。"""
    patterns = ("contract_*.pdf", "policy_*.pdf", "excel_*.docx")
    for pattern in patterns:
        for stale in corpusDir.glob(pattern):
            stale.unlink()


# ---------------------------------------------------------------------------
# 栅格化对决语料（批 2b-i Task 5）
# ---------------------------------------------------------------------------


def _requirePdftoppm() -> None:
    if shutil.which("pdftoppm") is None:
        raise RuntimeError(
            "未找到 pdftoppm（poppler）：栅格化对决语料需要 poppler-utils。"
            "macOS: brew install poppler；Debian/Ubuntu: apt-get install poppler-utils"
        )


def _pageNumberFromPng(path: Path) -> int:
    """``prefix-12.png`` → 12（pdftoppm 的 1-based 页号后缀）。"""

    return int(path.stem.rsplit("-", 1)[-1])


def _renderPdfToPngs(srcPath: Path, dpi: int, workDir: Path, prefix: str) -> list[Path]:
    """用 pdftoppm 把 PDF 逐页渲染成 PNG（页号升序），确定性由 poppler 保证。"""

    _requirePdftoppm()
    completed = subprocess.run(
        ["pdftoppm", "-r", str(dpi), "-png", str(srcPath), str(workDir / prefix)],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"pdftoppm 失败（{srcPath.name}, {dpi}DPI）: {completed.stderr.strip()}"
        )
    pages = sorted(workDir.glob(f"{prefix}-*.png"), key=_pageNumberFromPng)
    if not pages:
        raise RuntimeError(f"pdftoppm 未产出页面：{srcPath} @ {dpi}DPI")
    return pages


def _imagesToPdf(imagePaths: list[Path], outPath: Path) -> None:
    """PNG 逐页铺满 A4 重建**无文字层** PDF（栅格化后文字层被抹除）。"""

    from reportlab.pdfgen import canvas

    pdf = canvas.Canvas(str(outPath), pagesize=A4)
    for imagePath in imagePaths:
        pdf.drawImage(str(imagePath), 0, 0, width=A4[0], height=A4[1])
        pdf.showPage()
    pdf.save()


def _watermarkPng(srcPath: Path, outPath: Path, text: str = "INTERNAL COPY") -> None:
    """叠加半透明水印文字（确定性：位置/字号只由图片尺寸推导）。"""

    from PIL import Image, ImageDraw, ImageFont

    image = Image.open(srcPath).convert("RGB")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    fontSize = max(24, image.width // 18)
    try:
        font = ImageFont.load_default(size=fontSize)
    except TypeError:  # pragma: no cover —— 老版本 Pillow 没有 size 参数
        font = ImageFont.load_default()
    fill = (96, 96, 96, 80)
    step = max(120, image.height // 6)
    for y in range(step // 2, image.height, step):
        draw.text((image.width // 10, y), text, font=font, fill=fill)
    combined = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    combined.save(outPath, format="PNG")


def _rasterizeOne(
    srcPath: Path,
    outPath: Path,
    *,
    dpi: int,
    watermark: bool,
    workDir: Path,
) -> int:
    """单篇 PDF → 无文字层栅格 PDF；返回页数。"""

    prefix = f"src_{outPath.stem}"
    images = _renderPdfToPngs(srcPath, dpi, workDir, prefix)
    if watermark:
        for image in images:
            watermarked = workDir / f"{image.stem}_wm.png"
            _watermarkPng(image, watermarked)
            image.unlink()
            watermarked.rename(image)
    _imagesToPdf(images, outPath)
    return len(images)


def _rasterId(index: int) -> str:
    return f"DOC-EVAL-RAS-{index:03d}"


def _caseForRaster(case: dict, sourceToRaster: dict[str, str], cleanSourceIds: set[str]) -> dict | None:
    """把 A5 用例映射到栅格文档编号；引用了非清洁源的用例跳过。"""

    expected = case.get("expectedDocuments") or []
    if case.get("negative"):
        return {
            "id": case["id"],
            "type": case.get("type", "negative"),
            "question": case["question"],
            "expectedDocuments": [],
            "expectedPages": [],
            "expectedParagraphs": [],
            "locatorAnchors": [],
            "negative": True,
            "rasterInherited": True,
        }
    if not expected or any(docId not in cleanSourceIds for docId in expected):
        return None
    return {
        "id": case["id"],
        "type": case["type"],
        "question": case["question"],
        "expectedDocuments": [sourceToRaster[docId] for docId in expected],
        "expectedPages": list(case.get("expectedPages") or []),
        "expectedParagraphs": list(case.get("expectedParagraphs") or []),
        "locatorAnchors": list(case.get("locatorAnchors") or []),
        "negative": False,
        "securityLevel": case.get("securityLevel"),
        "sourceDocuments": list(expected),
        "rasterInherited": True,
    }


def buildRasterCorpus(
    outDir: Path,
    *,
    dpi: int = RASTER_DPI,
    seed: int = 42,
) -> CorpusBuild:
    """基于已提交的 A5 语料生成栅格化对决语料 + ``golden-raster.json``。

    - 12 篇清洁文档（合同 1-10 + 制度 1-2）栅格化为无文字层 PDF；
      golden 用例按 ``sourceDocuments`` 映射，页号/锚点**原样继承**。
    - 3 篇噪声挑战 + 1 篇 200DPI 探针只进 ``diagnostics``，**不进检索语料**：
      同内容重复文档会污染 hit@3，且噪声篇幅不应改变检索用例分母。
    """

    outDir = Path(outDir)
    goldenPath = outDir / "golden.json"
    sourceCorpus = outDir / "corpus"
    if not goldenPath.is_file():
        raise RuntimeError(f"缺少 A5 golden：{goldenPath}（先跑不带 --rasterize 的生成）")
    sourceGolden = _loadGolden(goldenPath)
    documentsById = {doc["id"]: doc for doc in sourceGolden["documents"]}

    cleanIds = [*RASTER_CLEAN_CONTRACT_IDS, *RASTER_CLEAN_POLICY_IDS]
    missing = [docId for docId in cleanIds if docId not in documentsById]
    if missing:
        raise RuntimeError(f"栅格源文档在 golden 中不存在：{missing}")

    rasterDir = outDir / RASTER_CORPUS_DIRNAME
    rasterDir.mkdir(parents=True, exist_ok=True)
    for stale in rasterDir.glob("raster_*.pdf"):
        stale.unlink()
    for stale in rasterDir.glob("diag_*.pdf"):
        stale.unlink()

    documents: list[dict] = []
    files: list[Path] = []
    sourceToRaster: dict[str, str] = {}
    with tempfile.TemporaryDirectory(dir=outDir, prefix=".raster-work-") as workRoot:
        workDir = Path(workRoot)
        for index, sourceId in enumerate(cleanIds, start=1):
            sourceDoc = documentsById[sourceId]
            srcPath = sourceCorpus / sourceDoc["filename"]
            if not srcPath.is_file():
                raise RuntimeError(f"缺少栅格源文件：{srcPath}")
            rasterId = _rasterId(index)
            outPath = rasterDir / f"raster_{srcPath.stem}.pdf"
            pageCount = _rasterizeOne(
                srcPath, outPath, dpi=dpi, watermark=False, workDir=workDir
            )
            sourceToRaster[sourceId] = rasterId
            files.append(outPath)
            documents.append(
                {
                    "id": rasterId,
                    "filename": outPath.name,
                    "type": sourceDoc["type"],
                    "title": sourceDoc["title"],
                    "securityLevel": sourceDoc.get("securityLevel", "L1"),
                    "sourceDocumentId": sourceId,
                    "sourceFilename": sourceDoc["filename"],
                    "pageCount": pageCount,
                    "rasterDpi": dpi,
                }
            )

    cleanSourceIds = set(sourceToRaster)
    cases = [
        mapped
        for case in sourceGolden["cases"]
        if (mapped := _caseForRaster(case, sourceToRaster, cleanSourceIds)) is not None
    ]
    if not cases:
        raise RuntimeError("栅格语料未继承到任何用例，检查 A5 golden 与清洁文档选择")

    diagnostics: list[dict] = []
    diagFiles: list[Path] = []
    with tempfile.TemporaryDirectory(dir=outDir, prefix=".raster-diag-") as workRoot:
        workDir = Path(workRoot)
        for index, (sourceId, variant) in enumerate(RASTER_NOISE_SOURCES, start=1):
            if sourceId not in documentsById:
                raise RuntimeError(f"噪声源文档在 golden 中不存在：{sourceId}")
            sourceDoc = documentsById[sourceId]
            srcPath = sourceCorpus / sourceDoc["filename"]
            if not srcPath.is_file():
                raise RuntimeError(f"缺少噪声源文件：{srcPath}")
            noiseDpi = RASTER_NOISE_LOW_DPI if "dpi72" in variant else dpi
            watermark = "watermark" in variant
            outPath = rasterDir / f"diag_{srcPath.stem}_{variant}.pdf"
            pageCount = _rasterizeOne(
                srcPath, outPath, dpi=noiseDpi, watermark=watermark, workDir=workDir
            )
            diagFiles.append(outPath)
            diagnostics.append(
                {
                    "id": f"DOC-EVAL-RAS-D{index:02d}",
                    "filename": outPath.name,
                    "type": sourceDoc["type"],
                    "sourceDocumentId": sourceId,
                    "sourceFilename": sourceDoc["filename"],
                    "variant": variant,
                    "rasterDpi": noiseDpi,
                    "watermark": watermark,
                    "pageCount": pageCount,
                }
            )

        probeSource = documentsById.get(RASTER_PROBE_SOURCE)
        if probeSource is None:
            raise RuntimeError(f"200DPI 探针源文档在 golden 中不存在：{RASTER_PROBE_SOURCE}")
        probeSrc = sourceCorpus / probeSource["filename"]
        if not probeSrc.is_file():
            raise RuntimeError(f"缺少 200DPI 探针源文件：{probeSrc}")
        probePath = rasterDir / f"diag_{probeSrc.stem}_dpi{RASTER_PROBE_DPI}.pdf"
        probePageCount = _rasterizeOne(
            probeSrc,
            probePath,
            dpi=RASTER_PROBE_DPI,
            watermark=False,
            workDir=workDir,
        )
        diagFiles.append(probePath)
        diagnostics.append(
            {
                "id": "DOC-EVAL-RAS-D99",
                "filename": probePath.name,
                "type": probeSource["type"],
                "sourceDocumentId": RASTER_PROBE_SOURCE,
                "sourceFilename": probeSource["filename"],
                "variant": f"dpi{RASTER_PROBE_DPI}",
                "rasterDpi": RASTER_PROBE_DPI,
                "watermark": False,
                "pageCount": probePageCount,
            }
        )

    golden = {
        "version": 1,
        "seed": seed,
        "sourceGolden": "golden.json",
        "rasterDpi": dpi,
        "documents": documents,
        "cases": cases,
        "diagnostics": diagnostics,
    }
    goldenPathRaster = outDir / "golden-raster.json"
    goldenPathRaster.write_text(
        json.dumps(golden, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return CorpusBuild(files=[*files, *diagFiles], golden=golden)


def _loadGolden(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise RuntimeError(f"读取 golden 失败: {path}: {e}") from e


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 A5 检索评估合成语料与 golden 集")
    parser.add_argument(
        "--out",
        default="scripts/eval",
        help="输出目录（默认 scripts/eval，相对 backend/）",
    )
    parser.add_argument("--seed", type=int, default=42, help="随机种子（默认 42）")
    parser.add_argument("--print-summary", action="store_true", help="打印文档/用例统计")
    parser.add_argument(
        "--rasterize",
        action="store_true",
        help="基于已提交 A5 语料生成栅格化对决语料 + golden-raster.json（需 poppler）",
    )
    parser.add_argument(
        "--raster-dpi",
        type=int,
        default=RASTER_DPI,
        help=f"栅格化主 DPI（默认 {RASTER_DPI}；规范要求 150/200 两档，200 由探针覆盖）",
    )
    args = parser.parse_args(argv)

    if args.rasterize:
        rasterBuild = buildRasterCorpus(Path(args.out), dpi=args.raster_dpi, seed=args.seed)
        if args.print_summary:
            docCount = len(rasterBuild.golden["documents"])
            caseCount = len(rasterBuild.golden["cases"])
            diagCount = len(rasterBuild.golden["diagnostics"])
            print(f"rasterDocuments={docCount} diagnostics={diagCount} cases={caseCount}")
        return 0

    result = buildCorpus(Path(args.out), seed=args.seed)
    if args.print_summary:
        byType: dict[str, int] = {}
        for document in result.golden["documents"]:
            byType[document["type"]] = byType.get(document["type"], 0) + 1
        caseType: dict[str, int] = {}
        for case in result.golden["cases"]:
            caseType[case["type"]] = caseType.get(case["type"], 0) + 1
        print(f"documents={len(result.golden['documents'])} {byType}")
        print(f"cases={len(result.golden['cases'])} {caseType}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
