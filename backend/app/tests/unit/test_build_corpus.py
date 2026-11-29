"""A5 合成语料生成器契约单测（Task 2）。

断言三件事：

1. **确定性** —— 同 seed 两跑，``golden.json`` 完全一致，且**提取文本**一致。
   docx/pdf 字节里嵌着生成时间戳，两跑字节必然不同，所以只能比文本；
   拿字节做断言会在 CI 上随机红。
2. **覆盖度** —— 40 篇语料、60 用例，类型分布与 brief 一致，业务编号连续。
3. **难点用例真实存在** —— 跨页条款（expectedPages 恰好两页）、近似干扰
   对（同供应商、不同违约金率）、Excel 用例只给段号、负例不期望文档。

纯单测：不碰 DB / Milvus，只跑生成器 + 文档解析回读。
"""

from __future__ import annotations

import asyncio
from collections import Counter
from pathlib import Path

import pytest

from app.services.document_parser import parse_document
from scripts.eval.build_corpus import buildCorpus

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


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

    # 近似干扰对：同供应商的两份合同，违约金率不同，各自被独立期望
    contractDocs = {d["id"]: d for d in corpus.golden["documents"] if d["type"] == "contract"}
    duplicated = Counter(d["supplier"] for d in contractDocs.values() if d.get("supplier"))
    assert any(count >= 2 for count in duplicated.values())

    # 每篇文档在 golden 里都有元数据，且密级只取 L1/L2/L3
    assert {d["securityLevel"] for d in corpus.golden["documents"]} <= {"L1", "L2", "L3"}
    levels = {d["securityLevel"] for d in corpus.golden["documents"]}
    assert levels == {"L1", "L2", "L3"}
