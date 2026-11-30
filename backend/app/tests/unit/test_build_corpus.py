"""A5 合成语料生成器契约单测（Task 2）。

断言五组契约：

1. **确定性** —— 同 seed 两跑，``golden.json`` 完全一致，且**提取文本**一致。
   docx/pdf 字节里嵌着生成时间戳，两跑字节必然不同，所以只能比文本；
   拿字节做断言会在 CI 上随机红。
2. **覆盖度** —— 40 篇语料、60 用例，类型分布与 brief 一致，业务编号连续。
3. **难点用例真实存在** —— 跨页条款、近似干扰对（共享供应商/物料/金额，
   仅费率不同）、Excel 用例只给段号、负例不期望文档。
4. **检索有效性** —— 问题里不得出现 ``DOC-EVAL-`` 业务编号或文档标题；
   每个问题提到的业务属性只命中期望文档（生成期已强制校验，这里复核）。
5. **已提交产物自洽** —— 用 golden 里的 ``locatorAnchors`` 在仓库内已提交的
   corpus 上复算页号/段号，防止陈旧或只提交了一半的产物混过 CI。

纯单测：不碰 DB / Milvus，只跑生成器 + 文档解析回读。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
from collections import Counter
from pathlib import Path

import pytest

from app.services.document_parser import parse_document
from scripts.eval.build_corpus import (
    _docxParagraphsWith,
    _pdfPagesWith,
    _renderPdfToPngs,
    buildCorpus,
    buildRasterCorpus,
    validateAttributeUniqueness,
)
from scripts.eval.corpus_specs import (
    DISTRACTOR_MATERIAL,
    DISTRACTOR_PAIR,
    DISTRACTOR_RATES,
)

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
BUSINESS_ID_RE = re.compile(r"DOC-EVAL-")
CONTRACT_NO_RE = re.compile(r"HT-\d{4}-\d{4}")
RATE_RE = re.compile(r"每日 ([\d.]+%)")
COMMITTED_EVAL_DIR = Path(__file__).resolve().parents[3] / "scripts" / "eval"


def _mimeFor(path: Path) -> str:
    return "application/pdf" if path.suffix.lower() == ".pdf" else DOCX_MIME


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
    assert len(corpus.files) == 40
    assert len({p.name for p in corpus.files}) == 40
    assert all(p.is_file() for p in corpus.files)

    cases = corpus.golden["cases"]
    assert len(cases) == 60
    types = Counter(c["type"] for c in cases)
    assert types["contract"] == 22
    assert types["policy"] == 20
    assert types["excel"] == 14
    assert types["negative"] == 4

    # 业务编号连续且带前缀（DOC-EVAL-001..040）
    docIds = [d["id"] for d in corpus.golden["documents"]]
    assert docIds == [f"DOC-EVAL-{i:03d}" for i in range(1, 41)]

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
    assert len(documents) == 40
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
        if document["type"] == "excel":
            assert _docxParagraphsWith(path, case["locatorAnchors"]) == case["expectedParagraphs"]
        else:
            assert _pdfPagesWith(path, case["locatorAnchors"]) == case["expectedPages"]


# ---------------------------------------------------------------------------
# 栅格化对决语料（批 2b-i Task 5）
# ---------------------------------------------------------------------------


def test_committed_golden_raster_inherits_page_labels() -> None:
    """已提交 golden-raster 的每个正例页号/锚点与 A5 golden 逐字一致。"""

    golden = json.loads((COMMITTED_EVAL_DIR / "golden.json").read_text(encoding="utf-8"))
    raster = json.loads((COMMITTED_EVAL_DIR / "golden-raster.json").read_text(encoding="utf-8"))
    sourceCases = {case["id"]: case for case in golden["cases"]}
    sourceDocs = {doc["id"]: doc for doc in golden["documents"]}

    assert raster["sourceGolden"] == "golden.json"
    assert raster["rasterDpi"] == 150
    assert len(raster["documents"]) == 12
    rasterIds = {doc["id"] for doc in raster["documents"]}
    assert len(rasterIds) == len(raster["documents"]), "栅格文档编号重复"

    positiveCount = 0
    for case in raster["cases"]:
        if case["negative"]:
            assert case["expectedDocuments"] == []
            continue
        positiveCount += 1
        source = sourceCases[case["id"]]
        assert case["expectedPages"] == source["expectedPages"], case["id"]
        assert case["locatorAnchors"] == source["locatorAnchors"], case["id"]
        assert set(case["expectedDocuments"]) <= rasterIds
        assert case["sourceDocuments"] == source["expectedDocuments"]
    assert positiveCount >= 12

    # 栅格文件页数与源文档一致，且**无文字层**（栅格化已抹除）
    import pypdf

    rasterDir = COMMITTED_EVAL_DIR / "corpus_raster"
    for document in raster["documents"]:
        source = sourceDocs[document["sourceDocumentId"]]
        sourceReader = pypdf.PdfReader(str(COMMITTED_EVAL_DIR / "corpus" / source["filename"]))
        rasterReader = pypdf.PdfReader(str(rasterDir / document["filename"]))
        assert len(sourceReader.pages) == len(rasterReader.pages) == document["pageCount"]
        chars = sum(len(page.extract_text() or "") for page in rasterReader.pages)
        assert chars == 0, f"{document['filename']} 仍有 {chars} 字符文字层"


def test_committed_raster_diagnostics_are_not_in_retrieval_corpus() -> None:
    """噪声/200DPI 探针只在 diagnostics：不得出现在 documents/cases 里污染指标。"""

    raster = json.loads((COMMITTED_EVAL_DIR / "golden-raster.json").read_text(encoding="utf-8"))
    docIds = {doc["id"] for doc in raster["documents"]}
    diagnosticIds = {doc["id"] for doc in raster["diagnostics"]}
    assert len(diagnosticIds) == 4
    assert not (docIds & diagnosticIds)
    assert {"watermark", "dpi72"} <= {doc["variant"] for doc in raster["diagnostics"]}
    for case in raster["cases"]:
        assert not (set(case["expectedDocuments"]) & diagnosticIds), case["id"]


@pytest.mark.skipif(shutil.which("pdftoppm") is None, reason="需要 poppler 的 pdftoppm")
def test_pdftoppm_rendering_is_deterministic(tmp_path: Path) -> None:
    """同 PDF/DPI 两次渲染的 PNG 字节一致（栅格语料可重复构建的前提）。"""

    sourcePath = COMMITTED_EVAL_DIR / "corpus" / "contract_001.pdf"
    roundOne = _renderPdfToPngs(sourcePath, 150, tmp_path, "a")
    roundTwo = _renderPdfToPngs(sourcePath, 150, tmp_path, "b")
    assert len(roundOne) == len(roundTwo) == 1
    digestOne = hashlib.sha256(roundOne[0].read_bytes()).hexdigest()
    digestTwo = hashlib.sha256(roundTwo[0].read_bytes()).hexdigest()
    assert digestOne == digestTwo


@pytest.mark.skipif(shutil.which("pdftoppm") is None, reason="需要 poppler 的 pdftoppm")
def test_raster_corpus_regeneration_matches_committed_golden(tmp_path: Path) -> None:
    """在临时目录重建栅格语料 ⇒ golden 与仓内 golden-raster.json 完全一致。"""

    committedPath = COMMITTED_EVAL_DIR / "golden-raster.json"
    committed = json.loads(committedPath.read_text(encoding="utf-8"))

    # 只需 golden.json + corpus/：复制到临时目录后跑生成器
    workDir = tmp_path / "eval"
    workDir.mkdir()
    shutil.copy(COMMITTED_EVAL_DIR / "golden.json", workDir / "golden.json")
    shutil.copytree(COMMITTED_EVAL_DIR / "corpus", workDir / "corpus")
    rebuilt = buildRasterCorpus(workDir, dpi=150, seed=42)

    assert rebuilt.golden == committed
    onDisk = {path.name for path in (workDir / "corpus_raster").iterdir()}
    assert onDisk == {doc["filename"] for doc in committed["documents"]} | {
        doc["filename"] for doc in committed["diagnostics"]
    }
