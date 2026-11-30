"""栅格化对决语料单测（批 2b-i Task 5）。

从 ``test_build_corpus.py`` 拆出（随 ``raster_corpus.py`` 模块化）。
覆盖：golden 页号/锚点继承、诊断隔离、pdftoppm 渲染确定性、再生成一致。
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from scripts.eval.raster_corpus import _renderPdfToPngs, buildRasterCorpus

COMMITTED_EVAL_DIR = Path(__file__).resolve().parents[3] / "scripts" / "eval"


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
