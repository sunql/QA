"""P0-03 样本集与质量报告单测（T01/T07）。

不触 DB、不触网络、不依赖真实引擎 ⇒ 放 unit 目录。
"""

from __future__ import annotations

import json
from pathlib import Path

from scripts.eval.pdf_region_corpus import (
    GROUP_NAMES,
    MANIFEST_COLUMNS,
    SAMPLES_PER_GROUP,
    buildRegionCorpus,
)
from scripts.eval.pdf_region_metrics import (
    ACCURACY_THRESHOLD,
    buildReport,
    evaluatePage,
    renderReport,
)


def test_corpus_contains_thirty_samples_across_five_groups(tmp_path: Path) -> None:
    """30 份样本、五组各 6 份（任务书 T01 的分组口径）。"""

    build = buildRegionCorpus(tmp_path)

    assert len(build.files) == 30
    assert len(build.rows) == 30
    counts = {group: 0 for group in GROUP_NAMES}
    for row in build.rows:
        counts[row["group"]] += 1
    assert set(counts) == set(GROUP_NAMES)
    assert all(count == SAMPLES_PER_GROUP for count in counts.values())


def test_manifest_records_hash_and_required_columns(tmp_path: Path) -> None:
    """manifest.csv 带哈希、分组与真值字段（任务书 T01 完成判据）。"""

    build = buildRegionCorpus(tmp_path)

    header = build.manifestPath.read_text(encoding="utf-8").splitlines()[0]
    assert header == ",".join(MANIFEST_COLUMNS)
    for row in build.rows:
        assert len(row["sha256"]) == 64, "必须记录 sha256"
        assert row["group"] in GROUP_NAMES
        assert int(row["page_count"]) >= 1
        assert int(row["truth_chars"]) > 0
        assert row["key_fields"], "关键字段不得为空"
        assert row["units"], "单位不得为空"
        assert row["reading_order"], "阅读顺序不得为空"


def test_corpus_is_byte_deterministic(tmp_path: Path) -> None:
    """同种子两次构建 ⇒ 字节与哈希完全一致（样本可冻结、可复现）。"""

    first = buildRegionCorpus(tmp_path / "a")
    second = buildRegionCorpus(tmp_path / "b")

    assert [row["sha256"] for row in first.rows] == [
        row["sha256"] for row in second.rows
    ]


def test_corpus_includes_rotated_samples(tmp_path: Path) -> None:
    """覆盖 90° 旋转样本（任务书 T01 要求）。"""

    import pypdf

    build = buildRegionCorpus(tmp_path)
    corpusDir = build.manifestPath.parent
    rotated = 0
    for row in build.rows:
        reader = pypdf.PdfReader(str(corpusDir / row["file_name"]))
        if any(page.get("/Rotate") for page in reader.pages):
            rotated += 1
    assert rotated >= len(GROUP_NAMES), "每组至少一份旋转样本"


def test_mixed_samples_have_missing_text_regions(tmp_path: Path) -> None:
    """混排样本必须能被区域路由检出「缺文字区域」（否则样本组无意义）。"""

    from app.services.document_region_service import detectRegionTargets

    build = buildRegionCorpus(tmp_path)
    corpusDir = build.manifestPath.parent
    mixedRows = [row for row in build.rows if row["group"] == "mixed"]

    for row in mixedRows:
        targets, _reports, _warnings = detectRegionTargets(
            (corpusDir / row["file_name"]).read_bytes(), pageNumbers=[1, 2, 3]
        )
        assert targets, f"{row['sample_id']} 应检出待 OCR 区域"


def test_truth_json_carries_per_page_truth(tmp_path: Path) -> None:
    """truth.json 带**逐页**真值（V1.3：结构化页真值 v2）。"""

    build = buildRegionCorpus(tmp_path)
    truthPath = build.manifestPath.parent / "truth.json"

    payload = json.loads(truthPath.read_text(encoding="utf-8"))

    assert payload["version"] == 2
    assert set(payload["pageTruth"]) == {row["sample_id"] for row in build.rows}
    for row in build.rows:
        pages = payload["pageTruth"][row["sample_id"]]
        assert len(pages) == int(row["page_count"])


def test_truth_carries_table_cells_and_region_coordinates(tmp_path: Path) -> None:
    """v2 真值带**表格单元格**与**图片区域坐标**（T05/T07 的结构核对来源）。"""

    build = buildRegionCorpus(tmp_path)
    truthPath = build.manifestPath.parent / "truth.json"

    payload = json.loads(truthPath.read_text(encoding="utf-8"))

    tablePages = payload["pageTruth"]["P003-table-01"]
    assert tablePages[0]["tables"], "表格组必须有表格真值"
    assert tablePages[0]["tables"][0]["header"]
    assert tablePages[0]["tables"][0]["rows"]
    assert tablePages[0]["tables"][0]["spans"], "跨列合并必须有真值"

    mixedPages = payload["pageTruth"]["P003-mixed-01"]
    assert mixedPages[0]["regions"], "混排组必须有图片区域真值"
    bbox = mixedPages[0]["regions"][0]["bbox"]
    assert len(bbox) == 4
    assert all(0.0 <= value <= 1.0 for value in bbox), "区域框必须归一化"


def test_table_group_contains_real_ruled_tables(tmp_path: Path) -> None:
    """表格组必须是**带网格线的真表**（否则 T05 根本没被测到）。"""

    import pdfplumber

    build = buildRegionCorpus(tmp_path)
    corpusDir = build.manifestPath.parent
    row = next(r for r in build.rows if r["group"] == "table")
    filePath = corpusDir / row["file_name"]

    with pdfplumber.open(filePath) as pdf:
        pageTables = [page.find_tables() for page in pdf.pages]

    assert pageTables[0], "第 1 页必须有网格表"
    assert pageTables[1], "第 2 页必须有网格表（续表 + 独立表）"
    assert len(pageTables[1]) == 2, "第 2 页：续表 + 相邻异表两张"


def test_drawing_group_contains_raster_annotation(tmp_path: Path) -> None:
    """图纸组必须含**光栅批注**（否则「图纸批注单独裁剪」没被测到）。"""

    import pdfplumber

    build = buildRegionCorpus(tmp_path)
    corpusDir = build.manifestPath.parent
    row = next(r for r in build.rows if r["group"] == "drawing")
    filePath = corpusDir / row["file_name"]

    with pdfplumber.open(filePath) as pdf:
        images = [len(page.images) for page in pdf.pages]

    assert any(count >= 1 for count in images), "图纸组必须含图片（扫描批注）"


def test_scan_group_has_no_text_layer(tmp_path: Path) -> None:
    """扫描组**没有文字层**（否则测的是文字抽取而不是 OCR）。"""

    import pypdf

    build = buildRegionCorpus(tmp_path)
    corpusDir = build.manifestPath.parent
    row = next(r for r in build.rows if r["group"] == "scan")
    reader = pypdf.PdfReader(str(corpusDir / row["file_name"]))

    for page in reader.pages:
        assert not (page.extract_text() or "").strip(), "扫描页不应有文字层"


def test_manifest_records_structural_truth_size(tmp_path: Path) -> None:
    """manifest 记**结构真值规模**（单元格数 / 区域数）+ 真值来源分级。"""

    build = buildRegionCorpus(tmp_path)

    for row in build.rows:
        assert int(row["cell_count"]) >= 0
        assert int(row["region_count"]) >= 0
        assert row["corpus_kind"] in ("synthetic", "business")
    tableRow = next(r for r in build.rows if r["group"] == "table")
    assert int(tableRow["cell_count"]) > 0
    mixedRow = next(r for r in build.rows if r["group"] == "mixed")
    assert int(mixedRow["region_count"]) > 0


# ---------------------------------------------------------------------------
# 质量报告（T07 口径）
# ---------------------------------------------------------------------------


def test_evaluate_page_perfect_match_is_accurate() -> None:
    """真值与解析完全一致 ⇒ 准确率 1.0。"""

    outcome = evaluatePage(
        sampleId="S-1",
        pageNo=1,
        truthText="金额 1000 元",
        parsedText="金额 1000 元",
        status="parsed",
    )

    assert outcome.accuracy == 1.0
    assert outcome.truthChars > 0


def test_evaluate_page_conflicting_digit_reduces_accuracy() -> None:
    """关键值不同 ⇒ 准确率下降（但不为 0，衡量的是编辑距离占比）。"""

    outcome = evaluatePage(
        sampleId="S-1",
        pageNo=1,
        truthText="金额 1000 元",
        parsedText="金额 2000 元",
        status="parsed",
    )

    assert outcome.accuracy is not None
    assert outcome.accuracy < 1.0


def test_evaluate_page_keeps_units_and_symbols_in_truth_length() -> None:
    """真值归一只去空白 ⇒ 小数点/单位计入字符数（T07 口径）。"""

    outcome = evaluatePage(
        sampleId="S-1",
        pageNo=1,
        truthText="1,000.50 元",
        parsedText="1,000.50 元",
        status="parsed",
    )

    assert outcome.truthChars == len("1,000.50元")


def test_evaluate_page_empty_truth_is_listed_separately() -> None:
    """空真值 ⇒ ``accuracy=None``（单列，不进分母）。"""

    outcome = evaluatePage(
        sampleId="S-1", pageNo=1, truthText="", parsedText="", status="parsed"
    )

    assert outcome.accuracy is None
    assert outcome.truthChars == 0


def test_report_counts_status_coverage_and_silent_drops(tmp_path: Path) -> None:
    """页面状态覆盖 100% + 静默丢页 0（T07 完成判据）。"""

    build = buildRegionCorpus(tmp_path)
    parsed = {
        row["sample_id"]: {
            pageNo: "文本"
            for pageNo in range(1, int(row["page_count"]) + 1)
        }
        for row in build.rows
    }

    report = buildReport(
        build.manifestPath,
        build.manifestPath.parent / "truth.json",
        parsed,
    )

    assert report.statusCoverage == 1.0
    assert report.silentlyDroppedPages == 0
    assert report.emptyTruthPages == 0
    assert report.weightedAccuracy is not None


def test_legacy_metrics_read_truth_v2(tmp_path: Path) -> None:
    """旧口径模块（``pdf_region_metrics``）也能读 **v2 结构化真值**。

    v2 的分母 = 正文 + 表格单元格 + 图片区域文字（``flatText``）⇒ 漏掉表格或
    批注都会掉准确率（不能只算正文）。
    """

    build = buildRegionCorpus(tmp_path)
    parsed = {
        row["sample_id"]: {
            pageNo: None for pageNo in range(1, int(row["page_count"]) + 1)
        }
        for row in build.rows
    }

    report = buildReport(
        build.manifestPath,
        build.manifestPath.parent / "truth.json",
        parsed,
    )

    assert report.totalTruthChars > 0, "v2 真值必须进分母"
    assert report.emptyTruthPages == 0, "扫描组的内容记在区域里，不算空真值页"


def test_report_flags_silently_dropped_pages(tmp_path: Path) -> None:
    """缺解析结果且无状态 ⇒ 计为静默丢页（禁止静默跳过）。"""

    build = buildRegionCorpus(tmp_path)
    parsed = {row["sample_id"]: {} for row in build.rows}

    report = buildReport(
        build.manifestPath,
        build.manifestPath.parent / "truth.json",
        parsed,
    )

    totalPages = sum(int(row["page_count"]) for row in build.rows)
    assert report.silentlyDroppedPages == totalPages, (
        "全部样本无解析结果 ⇒ 全部页都算静默丢页"
    )
    assert report.statusCoverage < 1.0


def test_render_report_mentions_threshold(tmp_path: Path) -> None:
    """报告文本含门槛与关键指标（可直接归档）。"""

    build = buildRegionCorpus(tmp_path)
    report = buildReport(
        build.manifestPath,
        build.manifestPath.parent / "truth.json",
        {},
    )

    text = renderReport(report)

    assert f"{ACCURACY_THRESHOLD:.0%}" in text
    assert "加权准确率" in text
    assert "静默丢页数" in text
