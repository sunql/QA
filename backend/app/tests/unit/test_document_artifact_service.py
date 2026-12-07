"""批 5b：产物清单 / coverage 纯函数单测（无 I/O、无 DB）。

守住四件事：
1. coverage 口径：逐页四态 / 图片页 / 整档降级 / 无 perPage 下界 / 页数截断；
2. 块统计：类型分布 / 空文本 / 样板 / 表格；
3. 确定性：同输入两次序列化逐字节相同、哈希相同；`text`/`originalText` 都取
   不可变 `original_text`（复核后快照仍可重建）；
4. 读取侧校验：清单哈希不符 / 条目哈希不符 / `..` 与未登记名一律拒绝。
"""

from __future__ import annotations

import pytest

from app.services import document_artifact_service as artifactService
from app.services.document_artifact_service import (
    ARTIFACT_MANIFEST_NAME,
    ARTIFACT_STANDARDIZED_NAME,
    MAX_ARTIFACT_BYTES,
    ArtifactHashMismatchError,
    ArtifactNameNotAllowedError,
    ArtifactTooLargeError,
    artifactObjectKey,
    artifactPrefix,
    buildCoverage,
    buildManifest,
    buildStandardizedBlock,
    buildStandardizedPayload,
    canonicalJsonBytes,
    indexPerPage,
    normalizeLocator,
    resolveArtifactEntry,
    resolveBlockSourceMethod,
    serializeArtifact,
    sha256Hex,
    verifyArtifactEntry,
    verifyManifest,
)


def _block(
    *,
    order: int = 1,
    blockType: str = "text",
    page: int | None = 1,
    text: str = "正文",
    isBoilerplate: bool = False,
    tableData: dict | None = None,
) -> dict:
    return buildStandardizedBlock(
        blockId=f"b_1_{order:04d}",
        order=order,
        blockType=blockType,
        sectionPath=["第一章"],
        locator={"page": page, "paragraphNo": order, "sectionName": "第一章"},
        originalText=text,
        sourceMethod=resolveBlockSourceMethod(
            blockType=blockType, page=page, perPageByPage={}
        ),
        tableData=tableData,
        isBoilerplate=isBoilerplate,
    )


def test_artifact_object_key_layout() -> None:
    assert artifactPrefix(catalogId=318, versionId=42, parseRunId=912) == (
        "documents/318/42/912"
    )
    assert artifactObjectKey(
        catalogId=318, versionId=42, parseRunId=912, name=ARTIFACT_MANIFEST_NAME
    ) == "documents/318/42/912/manifest.json"
    assert artifactObjectKey(
        catalogId=318, versionId=42, parseRunId=912, name=ARTIFACT_STANDARDIZED_NAME
    ) == "documents/318/42/912/parse.json"


def test_coverage_per_page_four_states_and_image_only_page() -> None:
    """四态计数 + 图片页（engine_ocr 且 chars=0）计入已交付。"""
    perPage = [
        {"page": 1, "sourceMethod": "text_layer", "chars": 120, "ms": 0},
        {"page": 2, "sourceMethod": "text_layer", "chars": 80, "ms": 0},
        {"page": 3, "sourceMethod": "engine_ocr", "chars": 60, "ms": 830},
        {"page": 4, "sourceMethod": "engine_ocr", "chars": 0, "ms": 910},
        {"page": 5, "sourceMethod": "failed", "chars": 0, "ms": 500},
    ]
    coverage = buildCoverage(
        blocks=[_block(order=1, page=1)],
        perPage=perPage,
        totalPageCount=5,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["source"] == "per_page_summary"
    assert coverage["pageCount"] == 5
    assert coverage["pagesTextLayer"] == 2
    assert coverage["pagesEngineOcr"] == 2
    assert coverage["pagesFallback"] == 0
    assert coverage["pagesFailed"] == 1
    assert coverage["imageOnlyPages"] == 1
    assert coverage["pagesWithText"] == 3
    assert coverage["pagesDelivered"] == 4, "图片页算已交付，failed 不算"
    assert coverage["pageCoverage"] == 0.8
    assert coverage["pageLimitTruncated"] is False
    assert coverage["computedAt"] == "2026-12-05T10:00:00+00:00"


def test_coverage_tesseract_fallback_marks_whole_document() -> None:
    """整档降级：所有考虑页都是 tesseract_fallback，pagesTextLayer 必为 0。"""
    perPage = [
        {"page": page, "sourceMethod": "tesseract_fallback", "chars": 10, "ms": 0}
        for page in (1, 2, 3)
    ]
    coverage = buildCoverage(
        blocks=[_block()],
        perPage=perPage,
        totalPageCount=3,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["pagesFallback"] == 3
    assert coverage["pagesTextLayer"] == 0
    assert coverage["pagesEngineOcr"] == 0
    assert coverage["pagesDelivered"] == 3
    assert coverage["pageCoverage"] == 1.0


def test_coverage_page_limit_truncation_uses_physical_page_count() -> None:
    """截断时 pageCount 取物理总页数，不得用块内最大页码冒充。"""
    perPage = [
        {"page": page, "sourceMethod": "text_layer", "chars": 10, "ms": 0}
        for page in range(1, 4)
    ]
    coverage = buildCoverage(
        blocks=[_block(page=3)],
        perPage=perPage,
        totalPageCount=400,
        pageLimitTruncated=True,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["pageCount"] == 400
    assert coverage["pageLimitTruncated"] is True
    assert coverage["pagesDelivered"] == 3
    assert coverage["pageCoverage"] == 0.0075


def test_coverage_without_per_page_is_honest_lower_bound() -> None:
    """无逐页证据：source=blocks、来源计数一律 0、pageCount 取块内最大页码。"""
    blocks = [
        _block(order=1, page=1, text="有文本"),
        _block(order=2, page=3, text="有文本"),
        _block(order=3, page=3, text="   "),
    ]
    coverage = buildCoverage(
        blocks=blocks,
        perPage=None,
        totalPageCount=None,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["source"] == "blocks"
    assert coverage["pageCount"] == 3
    assert coverage["pagesWithText"] == 2
    assert coverage["pagesDelivered"] == 2
    assert coverage["pagesTextLayer"] == 0
    assert coverage["pagesEngineOcr"] == 0
    assert coverage["pagesFallback"] == 0
    assert coverage["pagesFailed"] == 0
    assert coverage["pageCoverage"] == 0.6667


def test_coverage_page_count_unknown_yields_null_ratio() -> None:
    """块无页码 ⇒ pageCount 与 pageCoverage 都是 None（不冒充 0）。"""
    coverage = buildCoverage(
        blocks=[_block(page=None)],
        perPage=None,
        totalPageCount=None,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["pageCount"] is None
    assert coverage["pageCoverage"] is None


def test_coverage_blocks_branch_passes_through_truncation_and_total_pages() -> None:
    """blocks 分支也必须透传页数上限截断标志与物理总页数。

    早期版本在 blocks 分支硬编码 ``pageLimitTruncated=False``，并把「块内最大
    页码」当 ``pageCount`` ⇒ 截断文档的 coverage 会谎称「没截断、只有 1 页」。
    """
    coverage = buildCoverage(
        blocks=[_block(page=1)],
        perPage=[],
        totalPageCount=400,
        pageLimitTruncated=True,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["source"] == "blocks"
    assert coverage["pageLimitTruncated"] is True, "截断是运行级事实，不得被吞"
    assert coverage["pageCount"] == 400, "物理总页数优先于块内最大页码"
    assert coverage["blocksMaxPage"] == 1, "块内最大页码单列，仅为下界"
    assert coverage["pageCoverage"] == 0.0025


def test_coverage_blocks_branch_reports_blocks_max_page_as_lower_bound() -> None:
    """无物理页数 ⇒ pageCount 回落块内最大页码，并在 blocksMaxPage 单列说明。"""
    coverage = buildCoverage(
        blocks=[_block(order=1, page=1), _block(order=2, page=3)],
        perPage=None,
        totalPageCount=None,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["pageCount"] == 3
    assert coverage["blocksMaxPage"] == 3


def test_coverage_per_page_with_truncated_flag_keeps_flag() -> None:
    """有逐页证据 + 截断 ⇒ coverage.pageLimitTruncated 原样为 True。"""
    perPage = [
        {"page": page, "sourceMethod": "text_layer", "chars": 10, "ms": 0}
        for page in range(1, 4)
    ]
    coverage = buildCoverage(
        blocks=[_block(page=3)],
        perPage=perPage,
        totalPageCount=400,
        pageLimitTruncated=True,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["source"] == "per_page_summary"
    assert coverage["pageLimitTruncated"] is True
    assert coverage["pageCount"] == 400
    assert coverage["blocksMaxPage"] == 3


def test_coverage_unknown_source_method_counts_as_failed() -> None:
    """未知来源归入 failed ⇒ 四态之和 == 页数（不出现「哪一态都不算」的页）。"""
    perPage = [
        {"page": 1, "sourceMethod": "text_layer", "chars": 10, "ms": 0},
        {"page": 2, "sourceMethod": "brand_new_engine", "chars": 5, "ms": 0},
    ]
    coverage = buildCoverage(
        blocks=[_block(page=1)],
        perPage=perPage,
        totalPageCount=2,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["pagesFailed"] == 1
    fourStates = (
        coverage["pagesTextLayer"]
        + coverage["pagesEngineOcr"]
        + coverage["pagesFallback"]
        + coverage["pagesFailed"]
    )
    assert fourStates == 2, "四态之和必须等于页数"
    assert coverage["pagesDelivered"] == 1, "未知来源不冒充已交付"


def test_coverage_block_statistics() -> None:
    blocks = [
        _block(order=1, blockType="text", text="正文"),
        _block(order=2, blockType="text", text="   "),
        _block(order=3, blockType="table", text="表格", tableData={"rows": []}),
        _block(order=4, blockType="table_row", text="行"),
        _block(order=5, blockType="image", text="图", isBoilerplate=True),
    ]
    coverage = buildCoverage(
        blocks=blocks,
        perPage=None,
        totalPageCount=None,
        pageLimitTruncated=False,
        computedAt="2026-12-05T10:00:00+00:00",
    )
    assert coverage["blockCount"] == 5
    assert coverage["blockTypeCounts"] == {
        "text": 2, "table": 1, "table_row": 1, "image": 1,
    }
    assert coverage["emptyTextBlocks"] == 1
    assert coverage["boilerplateBlocks"] == 1
    assert coverage["tableBlocks"] == 1


def test_standardized_block_uses_immutable_original_text() -> None:
    """快照的 text/originalText 都取 original_text（复核只改 PG 的 text）。"""
    block = buildStandardizedBlock(
        blockId="b_1_0004",
        order=4,
        blockType="text",
        sectionPath=["交付要求", "逾期处理"],
        locator={"page": 6, "paragraphNo": 4, "sectionName": "逾期处理"},
        originalText="逾期交货按本条约定处理。",
        sourceMethod="engine_ocr",
        tableData=None,
        isBoilerplate=False,
    )
    assert block["text"] == "逾期交货按本条约定处理。"
    assert block["originalText"] == "逾期交货按本条约定处理。"
    assert block["clauseNumber"] is None
    assert block["tableData"] is None


def test_normalize_locator_is_additive_only() -> None:
    """补 type/bbox，但绝不删原始键、绝不覆盖已有同名键。"""
    normalized = normalizeLocator(
        {"page": 6, "paragraphNo": 4, "pdfRegion": [0.1, 0.2, 0.3, 0.4]}
    )
    assert normalized["type"] == "pdf_region"
    assert normalized["bbox"] == [0.1, 0.2, 0.3, 0.4]
    assert normalized["paragraphNo"] == 4

    sheet = normalizeLocator({"sheet": "报价", "cellRange": "A1:B2"})
    assert sheet["type"] == "xlsx_cell"
    assert "bbox" not in sheet
    assert sheet["cellRange"] == "A1:B2"

    explicit = normalizeLocator({"type": "custom", "pdfRegion": [0, 0, 1, 1]})
    assert explicit["type"] == "custom", "已有同名键不覆盖"

    assert normalizeLocator(None) == {"type": "text"}


def test_resolve_block_source_method_rules() -> None:
    perPageByPage = indexPerPage(
        [{"page": 6, "sourceMethod": "engine_ocr", "chars": 120, "ms": 830}]
    )
    assert resolveBlockSourceMethod(
        blockType="text", page=6, perPageByPage=perPageByPage
    ) == "engine_ocr"
    assert resolveBlockSourceMethod(
        blockType="image", page=6, perPageByPage=perPageByPage
    ) == "image_ocr"
    assert resolveBlockSourceMethod(
        blockType="table_row", page=99, perPageByPage=perPageByPage
    ) == "derived"
    assert resolveBlockSourceMethod(
        blockType="text", page=99, perPageByPage=perPageByPage
    ) == "unknown"
    assert resolveBlockSourceMethod(
        blockType="text", page=None, perPageByPage=perPageByPage
    ) == "unknown"


def test_canonical_json_is_deterministic() -> None:
    """同输入两次序列化逐字节相同（哈希可复现）。"""
    payload = {"b": 1, "a": {"z": "中文", "y": [3, 2, 1]}}
    first = canonicalJsonBytes(payload)
    second = canonicalJsonBytes({"a": {"y": [3, 2, 1], "z": "中文"}, "b": 1})
    assert first == second
    assert sha256Hex(first) == sha256Hex(second)
    assert first.decode("utf-8") == '{"a":{"y":[3,2,1],"z":"中文"},"b":1}'


def test_serialize_artifact_returns_canonical_bytes() -> None:
    """正常体积 ⇒ 与 canonicalJsonBytes 逐字节相同（体积守卫不改变内容）。"""
    payload = {"b": 1, "a": "中文"}
    assert serializeArtifact(payload) == canonicalJsonBytes(payload)


def test_serialize_artifact_skips_oversize_without_truncating(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """超上限 ⇒ 抛 ArtifactTooLargeError（不写、不截断）。"""
    monkeypatch.setattr(artifactService, "MAX_ARTIFACT_BYTES", 10)
    with pytest.raises(ArtifactTooLargeError, match="产物超上限"):
        artifactService.serializeArtifact({"payload": "x" * 100})


def test_max_artifact_bytes_is_64_mib() -> None:
    assert MAX_ARTIFACT_BYTES == 64 * 1024 * 1024


def _manifestAndBytes() -> tuple[dict, bytes]:
    standardizedBytes = canonicalJsonBytes(
        buildStandardizedPayload(
            catalogId=318, versionId=42, parseRunId=912,
            parserName="text-blocks", parserConfigHash="c" * 64,
            engine="docling", pages=[], blocks=[_block()],
        )
    )
    coverage = buildCoverage(
        blocks=[_block()], perPage=None, totalPageCount=None,
        pageLimitTruncated=False, computedAt="2026-12-05T10:00:00+00:00",
    )
    manifest = buildManifest(
        catalogId=318, versionId=42, parseRunId=912, runNo=1,
        generatedAt="2026-12-05T10:00:00+00:00",
        parserName="text-blocks", parserConfigHash="c" * 64, engine="docling",
        sourceKey="s3://qa-knowledge-sources/sources/ab/xx/合同.pdf",
        sourceSha256="d" * 64, sourceVerified=True, blockCount=1, pageCount=1,
        coverage=coverage, standardizedBytes=standardizedBytes,
    )
    return manifest, canonicalJsonBytes(manifest)


def test_manifest_shape_and_entry_hash() -> None:
    manifest, manifestBytes = _manifestAndBytes()
    assert manifest["artifactFormat"] == "qa-parse-artifact/v1"
    assert manifest["schemaVersion"] == 1
    assert manifest["parser"]["version"] is None, "无持久化来源 ⇒ null，不臆造"
    assert manifest["parser"]["profile"] is None
    assert manifest["source"]["verified"] is True
    entry = manifest["artifacts"][0]
    assert entry["role"] == "standardized"
    assert entry["path"] == ARTIFACT_STANDARDIZED_NAME
    assert entry["mediaType"] == "application/json"
    assert entry["blockCount"] == 1
    assert entry["sizeBytes"] > 0
    assert sha256Hex(manifestBytes) != entry["sha256"]


def test_verify_manifest_accepts_matching_hash_and_rejects_tampering() -> None:
    _, manifestBytes = _manifestAndBytes()
    parsed = verifyManifest(manifestBytes, sha256Hex(manifestBytes))
    assert parsed["artifactFormat"] == "qa-parse-artifact/v1"

    tampered = manifestBytes + b" "
    with pytest.raises(ArtifactHashMismatchError, match="manifest 哈希不符"):
        verifyManifest(tampered, sha256Hex(manifestBytes))


def test_resolve_artifact_entry_is_allow_list_only() -> None:
    manifest, _ = _manifestAndBytes()
    entry = resolveArtifactEntry(manifest, ARTIFACT_STANDARDIZED_NAME)
    assert entry["path"] == ARTIFACT_STANDARDIZED_NAME

    for badName in ("../secrets.json", "/etc/passwd", "..\\x", "unknown.json"):
        with pytest.raises(ArtifactNameNotAllowedError):
            resolveArtifactEntry(manifest, badName)


def test_verify_artifact_entry_rejects_tampered_bytes() -> None:
    manifest, _ = _manifestAndBytes()
    entry = resolveArtifactEntry(manifest, ARTIFACT_STANDARDIZED_NAME)
    with pytest.raises(ArtifactHashMismatchError, match="条目哈希不符"):
        verifyArtifactEntry(entry, b"tampered")
