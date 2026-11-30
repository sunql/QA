"""A5 合成语料生成器契约单测（Task 2 + 批 2b-ii Task 5）。

断言六组契约：

1. **确定性** —— 同 seed 两跑，``golden.json`` 完全一致，且**提取文本**一致。
   docx/pdf/xlsx/pptx 字节里嵌着生成时间戳，两跑字节必然不同，所以只能比
   文本；拿字节做断言会在 CI 上随机红。
2. **覆盖度** —— 55 篇语料、85 用例，类型分布与 brief 一致，业务编号连续。
3. **难点用例真实存在** —— 跨页条款、近似干扰对（共享供应商/物料/金额，
   仅费率不同）、Excel 用例只给段号、负例不期望文档。
4. **检索有效性** —— 问题里不得出现 ``DOC-EVAL-`` 业务编号或文档标题；
   每个问题提到的业务属性只命中期望文档（生成期已强制校验，这里复核）。
5. **三格式产物形状** —— Word 表格合同含表格块 + 标题栈；xlsx 含合并区 +
   行级块；PPT 块带真实幻灯片页号；用例定位字段符合 spec §A5 约定。
6. **已提交产物自洽** —— 用 golden 里的 ``locatorAnchors`` 在仓库内已提交的
   corpus 上复算页号/段号，防止陈旧或只提交了一半的产物混过 CI。

纯单测：不碰 DB / Milvus，只跑生成器 + 文档解析回读。
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from app.services.document_parser import parse_document
from app.services.office_adapters import _parseDocx, _parseXlsx
from app.services.pptx_adapter import _parsePptx
from scripts.eval.build_corpus import (
    _docxParagraphsWith,
    _pdfPagesWith,
    buildCorpus,
    validateAttributeUniqueness,
)
from scripts.eval.corpus_common import _pptxPagesWith, _xlsxRowParagraphsWith
from scripts.eval.corpus_specs import (
    DISTRACTOR_MATERIAL,
    DISTRACTOR_PAIR,
    DISTRACTOR_RATES,
)

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
BUSINESS_ID_RE = re.compile(r"DOC-EVAL-")
CONTRACT_NO_RE = re.compile(r"HT-\d{4}-\d{4}")
RATE_RE = re.compile(r"每日 ([\d.]+%)")
COMMITTED_EVAL_DIR = Path(__file__).resolve().parents[3] / "scripts" / "eval"
OFFICE_MIME_BY_SUFFIX = {
    ".pdf": "application/pdf",
    ".docx": DOCX_MIME,
    ".xlsx": XLSX_MIME,
    ".pptx": PPTX_MIME,
}


def _mimeFor(path: Path) -> str:
    return OFFICE_MIME_BY_SUFFIX[path.suffix.lower()]


def _extractedTexts(files: list[Path]) -> list[tuple[str, list[tuple[str, int | None, int | None]]]]:
    """把产物逐篇解析回文本块（位置符一并比较）。"""

    async def _one(path: Path) -> tuple[str, list[tuple[str, int | None, int | None]]]:
        blocks = await parse_document(path.read_bytes(), _mimeFor(path), path.name)
        return path.name, [(b.text, b.page_number, b.paragraph_no) for b in blocks]

    async def _all() -> list[tuple[str, list[tuple[str, int | None, int | None]]]]:
        return await asyncio.gather(*(_one(path) for path in files))

    return asyncio.run(_all())


def _textByFilename(files: list[Path]) -> dict[str, str]:
    return {name: "\n".join(text for text, _, _ in blocks) for name, blocks in _extractedTexts(files)}


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory):
    return buildCorpus(tmp_path_factory.mktemp("corpus-build"), seed=42)


def test_build_corpus_is_deterministic(tmp_path: Path) -> None:
    """同 seed 两跑 ⇒ golden.json 一致 + 语料提取文本一致（docx/pdf 字节含时间戳，不比字节）。"""
    a = buildCorpus(tmp_path / "a", seed=42)
    b = buildCorpus(tmp_path / "b", seed=42)
    assert a.golden == b.golden
    assert _extractedTexts(a.files) == _extractedTexts(b.files)


def test_build_corpus_coverage(corpus) -> None:
    assert corpus.golden["version"] == 1
    assert len(corpus.files) == 55
    assert len({p.name for p in corpus.files}) == 55
    assert all(p.is_file() for p in corpus.files)

    cases = corpus.golden["cases"]
    assert len(cases) == 85
    types = Counter(c["type"] for c in cases)
    assert types["contract"] == 22
    assert types["policy"] == 20
    assert types["excel"] == 14
    assert types["word_table"] == 10
    assert types["spreadsheet"] == 5
    assert types["deck"] == 10
    assert types["negative"] == 4

    # 业务编号连续且带前缀（DOC-EVAL-001..055）
    docIds = [d["id"] for d in corpus.golden["documents"]]
    assert docIds == [f"DOC-EVAL-{i:03d}" for i in range(1, 56)]

    positiveDocs = [c["expectedDocuments"][0] for c in cases if not c["negative"]]
    assert all(i.startswith("DOC-EVAL-") for i in positiveDocs)
    assert set(positiveDocs) <= set(docIds)

    # 负例不期望任何文档
    assert all(c["expectedDocuments"] == [] for c in cases if c["negative"])
    negativeQuestions = [c["question"] for c in cases if c["negative"]]
    assert all("办公用品" not in question for question in negativeQuestions)
    assert any("住房公积金" in question for question in negativeQuestions)


def test_build_corpus_hard_cases(corpus) -> None:
    cases = corpus.golden["cases"]

    # 跨页条款：至少 3 个用例的 expectedPages 是两页（且连续页码由真实 PDF 派生）
    crossPage = [c for c in cases if len(c["expectedPages"]) >= 2]
    assert len(crossPage) >= 3
    assert all(c["type"] == "contract" for c in crossPage)

    # Excel 说明：只给段号，不给页号
    excelCases = [c for c in cases if c["type"] == "excel"]
    assert all(c["expectedPages"] == [] for c in excelCases)
    assert all(len(c["expectedParagraphs"]) >= 1 for c in excelCases)

    # 每篇文档在 golden 里都有元数据，且密级 L1/L2/L3 均出现
    assert {d["securityLevel"] for d in corpus.golden["documents"]} == {"L1", "L2", "L3"}


def test_new_format_case_conventions(corpus) -> None:
    """类 4-6 篇、用例定位字段符合 spec §A5（Word/xlsx 用段号，PPT 用页号）。"""
    documents = corpus.golden["documents"]
    byType = Counter(d["type"] for d in documents)
    assert byType["word_table"] == 5
    assert byType["spreadsheet"] == 5
    assert byType["deck"] == 5

    suffixByType = {"word_table": ".docx", "spreadsheet": ".xlsx", "deck": ".pptx"}
    for document in documents:
        if document["type"] in suffixByType:
            assert document["filename"].endswith(suffixByType[document["type"]])

    cases = corpus.golden["cases"]
    wordCases = [c for c in cases if c["type"] == "word_table"]
    sheetCases = [c for c in cases if c["type"] == "spreadsheet"]
    deckCases = [c for c in cases if c["type"] == "deck"]

    # Word / xlsx 无页码 ⇒ 只给段号（DOCX 是块号，xlsx 是行级块号）
    for case in wordCases + sheetCases:
        assert case["expectedPages"] == []
        assert len(case["expectedParagraphs"]) >= 1
        assert case["locatorAnchors"]
    # PPT 有真实幻灯片页号 ⇒ expectedPages 非空、expectedParagraphs 为空
    for case in deckCases:
        assert case["expectedParagraphs"] == []
        assert len(case["expectedPages"]) >= 1
        assert case["locatorAnchors"]


def test_office_format_artifacts_parse_shape(corpus) -> None:
    """三格式产物经真实适配器解析后呈现预期形状（表格/合并区/真实页号）。"""
    documents = [d for d in corpus.golden["documents"] if d["type"] in ("word_table", "spreadsheet", "deck")]
    paths = {p.name: p for p in corpus.files}

    def _firstPath(docType: str) -> Path:
        document = next(d for d in documents if d["type"] == docType)
        return paths[document["filename"]]

    wordBlocks = _parseDocx(_firstPath("word_table").read_bytes())
    assert any(block.block_type == "table" for block in wordBlocks), "Word 表格被丢弃"
    assert any(block.section_path for block in wordBlocks), "Word 标题层级未进 section_path"

    sheetBlocks = _parseXlsx(_firstPath("spreadsheet").read_bytes())
    tableBlocks = [b for b in sheetBlocks if b.block_type == "table"]
    assert tableBlocks, "xlsx 未产 table 块"
    assert any(t.table_data and t.table_data.get("mergedRegions") for t in tableBlocks), "xlsx 合并表头未保留"
    assert any(block.block_type == "table_row" for block in sheetBlocks), "xlsx 未产行级块"

    deckBlocks = _parsePptx(_firstPath("deck").read_bytes())
    assert deckBlocks and all(block.page_number is not None for block in deckBlocks), (
        "PPT 块缺少真实幻灯片页号"
    )
    assert any(block.block_type == "table" for block in deckBlocks), "PPT 页内表格未识别"
    assert max(block.page_number for block in deckBlocks) == 6  # 标题页 + 4 正文页 + 表格页


def test_distractor_pair_properties(corpus) -> None:
    """干扰对必须是"只差关键数字"的孪生合同，且匹配物料不外溢到其他文档。"""
    docs = {d["id"]: d for d in corpus.golden["documents"]}
    leftId, rightId = (f"DOC-EVAL-{idx + 1:03d}" for idx in DISTRACTOR_PAIR)
    left, right = docs[leftId], docs[rightId]

    assert left["supplier"] == right["supplier"]
    assert left["material"] == right["material"] == DISTRACTOR_MATERIAL
    assert left["amount"] == right["amount"]
    assert left["penaltyRate"] != right["penaltyRate"]
    assert {left["penaltyRate"], right["penaltyRate"]} == set(DISTRACTOR_RATES)

    texts = _textByFilename(corpus.files)
    materialDocs = sorted(name for name, text in texts.items() if DISTRACTOR_MATERIAL in text)
    assert materialDocs == sorted([left["filename"], right["filename"]])

    pairCases = [
        c
        for c in corpus.golden["cases"]
        if c["expectedDocuments"] and c["expectedDocuments"][0] in (leftId, rightId)
    ]
    assert len(pairCases) == 2
    for case in pairCases:
        question = case["question"]
        assert not BUSINESS_ID_RE.search(question)
        assert not CONTRACT_NO_RE.search(question)
        match = RATE_RE.search(question)
        assert match is not None, question
        quotedRate = match.group(1)
        expectedId = case["expectedDocuments"][0]
        assert quotedRate == docs[expectedId]["penaltyRate"]

        # 问题引用的（供应商 + 物料 + 费率）在全语料中只命中期望文档
        matching = sorted(
            docId
            for docId, doc in docs.items()
            if doc["type"] == "contract"
            and left["supplier"] in texts[doc["filename"]]
            and DISTRACTOR_MATERIAL in texts[doc["filename"]]
            and quotedRate in texts[doc["filename"]]
        )
        assert matching == case["expectedDocuments"]


def test_questions_do_not_leak_document_identity(corpus) -> None:
    """所有问题都不得含业务编号或文档标题（否则检索命中退化为字符串套路）。"""
    documents = corpus.golden["documents"]
    titles = {d["title"] for d in documents}
    for case in corpus.golden["cases"]:
        question = case["question"]
        assert not BUSINESS_ID_RE.search(question), question
        for title in titles:
            assert title not in question, f"{case['id']} 泄露标题 {title!r}: {question}"


def test_case_attributes_uniquely_select_expected_document(corpus) -> None:
    """问题提到的业务属性必须只命中期望文档（生成期强校验；这里复核）。"""
    assert validateAttributeUniqueness(corpus) == []
    for case in corpus.golden["cases"]:
        if case["negative"]:
            assert "matchAttributes" not in case
            assert "matchTerms" not in case
            continue
        assert case.get("matchAttributes") or case.get("matchTerms"), case["id"]


def test_committed_artifacts_match_golden() -> None:
    """仓库内已提交的 golden + corpus 必须自洽（定位锚点复算一致）。"""
    goldenPath = COMMITTED_EVAL_DIR / "golden.json"
    assert goldenPath.is_file(), f"缺少已提交的 {goldenPath}"
    golden = json.loads(goldenPath.read_text(encoding="utf-8"))

    assert golden["version"] == 1
    documents = golden["documents"]
    assert len(documents) == 55
    corpusDir = COMMITTED_EVAL_DIR / "corpus"
    onDisk = {p.name for p in corpusDir.iterdir() if p.is_file()}
    assert onDisk == {d["filename"] for d in documents}

    docsById = {d["id"]: d for d in documents}
    for case in golden["cases"]:
        if case["negative"]:
            assert case["expectedDocuments"] == []
            assert case["expectedPages"] == []
            assert case["expectedParagraphs"] == []
            continue
        assert case["locatorAnchors"], case["id"]
        document = docsById[case["expectedDocuments"][0]]
        path = corpusDir / document["filename"]
        docType = document["type"]
        if docType in ("excel", "word_table"):
            assert _docxParagraphsWith(path, case["locatorAnchors"]) == case["expectedParagraphs"]
        elif docType == "spreadsheet":
            assert _xlsxRowParagraphsWith(path, case["locatorAnchors"]) == case["expectedParagraphs"]
        elif docType == "deck":
            assert _pptxPagesWith(path, case["locatorAnchors"]) == case["expectedPages"]
        else:
            assert _pdfPagesWith(path, case["locatorAnchors"]) == case["expectedPages"]
