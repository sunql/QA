"""P0-03 区域路由单元测试：版面量测 / 联合判据 / 坐标逆变换。

不触 DB、不触网络 ⇒ 放 unit 目录。真实 PG 链路在
``app/tests/integration/test_p0_03_acceptance.py``。
"""

from __future__ import annotations

import io

from app.services.pdf_region_router import (
    RegionBox,
    detectPageRegions,
    isDuplicateOfNativeText,
    mapEngineBboxToPage,
    mergeOverlappingRegions,
    normalizeTextForCompare,
    textSimilarity,
)


def _makePdfWithImage(pageTexts: list[str | None], imageCount: int = 1) -> bytes:
    """造一份「文字页 + 内嵌图片」的 PDF（reportlab，仓库已声明依赖）。"""

    from PIL import Image, ImageDraw
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    image = Image.new("RGB", (400, 120), "white")
    ImageDraw.Draw(image).text((10, 40), "SCAN 12345", fill="black")
    imageBuffer = io.BytesIO()
    image.save(imageBuffer, format="PNG")

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    for text in pageTexts:
        if text is not None:
            pdf.setFont("STSong-Light", 14)
            pdf.drawString(72, 700, text)
        for index in range(imageCount):
            pdf.drawImage(
                ImageReader(io.BytesIO(imageBuffer.getvalue())),
                72,
                300 + index * 150,
                width=200,
                height=60,
            )
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# 1. 版面量测
# ---------------------------------------------------------------------------


def test_detect_page_regions_finds_image_region_without_text_coverage() -> None:
    """文字页 + 内嵌图片 ⇒ 图片区域被识别为「缺文字区域」（需 OCR）。"""

    content = _makePdfWithImage(["原生文字层第一行"])

    reports = detectPageRegions(content)

    assert set(reports) == {1}
    report = reports[1]
    assert report.hasNativeText is True
    assert report.isBlank is False
    assert len(report.imageBoxes) == 1
    assert len(report.ocrRegions) == 1
    # 区域落在页面下半部（图在 y≈300~360pt 处，A4 高 842pt）
    assert report.ocrRegions[0].y0 > 0.3


def test_detect_page_regions_marks_page_without_content_as_blank() -> None:
    """既无文字也无图片的页 ⇒ isBlank=True，且没有待 OCR 区域。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.showPage()
    pdf.save()

    reports = detectPageRegions(buffer.getvalue())

    assert reports[1].isBlank is True
    assert reports[1].ocrRegions == ()
    assert reports[1].hasNativeText is False


def test_detect_page_regions_skips_image_already_covered_by_text() -> None:
    """图片框被原生文字**密排**盖住 ⇒ 判定「已有 OCR 层」，不再 OCR 该区域。

    模拟真实扫描件的隐形 OCR 层：文字行铺满整张图（⇒ 图片内容已被文字层
    转写过一次，再 OCR 一次只是重复计费 + 制造重复块）。
    """

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas
    from PIL import Image

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    image = Image.new("RGB", (400, 120), "white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")

    out = io.BytesIO()
    pdf = canvas.Canvas(out, pagesize=A4)
    pdf.setFont("STSong-Light", 14)
    # 图片 y 300~360（PDF 用户空间），文字基线 305/325/345 ⇒ 三行铺满图区
    pdf.drawImage(ImageReader(io.BytesIO(buffer.getvalue())), 72, 300, width=200, height=60)
    for baseline, text in (
        (312, "第一行扫描文字"),
        (330, "第二行扫描文字"),
        (348, "第三行扫描文字"),
    ):
        pdf.drawString(72, baseline, text)
    pdf.showPage()
    pdf.save()

    reports = detectPageRegions(out.getvalue())

    assert reports[1].hasNativeText is True
    assert reports[1].ocrRegions == (), "已被原生文字覆盖 ⇒ 不重复 OCR"


def test_detect_page_regions_ignores_tiny_decorative_image() -> None:
    """极小的装饰图（面积占比 < 0.5%）⇒ 不进 OCR 区域（省一次引擎调用）。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from PIL import Image

    image = Image.new("RGB", (10, 10), "white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")

    out = io.BytesIO()
    pdf = canvas.Canvas(out, pagesize=A4)
    pdf.drawImage(ImageReader(io.BytesIO(buffer.getvalue())), 72, 700, width=6, height=6)
    pdf.showPage()
    pdf.save()

    reports = detectPageRegions(out.getvalue())

    assert reports[1].ocrRegions == ()


def test_detect_page_regions_reports_each_page_separately() -> None:
    """多页 PDF ⇒ 逐页一份报告，页号从 1 开始。"""

    content = _makePdfWithImage(["第一页文字", "第二页文字"])

    reports = detectPageRegions(content)

    assert sorted(reports) == [1, 2]
    assert reports[2].hasNativeText is True


# ---------------------------------------------------------------------------
# 2. 重叠区域合并
# ---------------------------------------------------------------------------


def test_merge_overlapping_regions_unions_boxes() -> None:
    """重叠的图片框合并成一个外接框（同一片内容不 OCR 两次）。"""

    a = RegionBox(0.1, 0.1, 0.4, 0.4)
    b = RegionBox(0.3, 0.3, 0.6, 0.6)

    merged = mergeOverlappingRegions([a, b])

    assert len(merged) == 1
    assert merged[0].asTuple() == (0.1, 0.1, 0.6, 0.6)


def test_merge_overlapping_regions_keeps_disjoint_boxes() -> None:
    """不相交的区域保持独立（异区同值不能误删）。"""

    a = RegionBox(0.1, 0.1, 0.3, 0.3)
    b = RegionBox(0.6, 0.6, 0.8, 0.8)

    merged = mergeOverlappingRegions([a, b])

    assert len(merged) == 2


def test_merge_overlapping_regions_does_not_mutate_input() -> None:
    """入参不可变（返回新元组，不改调用方的列表）。"""

    a = RegionBox(0.1, 0.1, 0.4, 0.4)
    b = RegionBox(0.3, 0.3, 0.6, 0.6)
    regions = [a, b]

    mergeOverlappingRegions(regions)

    assert regions == [a, b]


# ---------------------------------------------------------------------------
# 3. 坐标逆变换（裁剪 + 缩放）
# ---------------------------------------------------------------------------


def test_map_engine_bbox_to_page_maps_region_local_bbox_back() -> None:
    """引擎在裁剪页给的 bbox ⇒ 原页归一化 bbox（区域起点 + 引擎坐标 × 区域尺寸）。"""

    region = RegionBox(0.2, 0.4, 0.6, 0.8)  # 宽 0.4、高 0.4
    engineBox = [0.0, 0.0, 0.5, 0.25]

    mapped = mapEngineBboxToPage(engineBox, region)

    assert mapped.asTuple() == (0.2, 0.4, 0.4, 0.5)


def test_map_engine_bbox_to_page_rejects_wrong_arity() -> None:
    """引擎 bbox 元素数不对 ⇒ 抛错（不静默产出错坐标）。"""

    import pytest

    with pytest.raises(ValueError):
        mapEngineBboxToPage([0.0, 0.0, 1.0], RegionBox(0.0, 0.0, 1.0, 1.0))


# ---------------------------------------------------------------------------
# 4. T04 联合判据（坐标重叠 + 标准化文本相似）
# ---------------------------------------------------------------------------


def _nativeWords(text: str, box: RegionBox):  # type: ignore[no-untyped-def]
    from app.services.pdf_region_router import WordEvidence

    return (WordEvidence(text=text, box=box),)


def test_duplicate_detected_when_overlap_and_text_match() -> None:
    """区域 OCR 文本与原生文字既重叠又相似 ⇒ 判重复（保留原生，丢 OCR 副本）。"""

    region = RegionBox(0.1, 0.1, 0.5, 0.3)
    words = _nativeWords("合同金额 1000 元", RegionBox(0.1, 0.1, 0.5, 0.3))

    assert isDuplicateOfNativeText("合同金额1000元", region, words) is True


def test_duplicate_not_detected_when_text_conflicts() -> None:
    """区域重叠但文本不同（冲突值）⇒ **不判重复**（两处都要留给人工复核）。"""

    region = RegionBox(0.1, 0.1, 0.5, 0.3)
    words = _nativeWords("合同金额 1000 元", RegionBox(0.1, 0.1, 0.5, 0.3))

    assert isDuplicateOfNativeText("合同金额 2000 元", region, words) is False


def test_duplicate_not_detected_for_same_value_in_different_region() -> None:
    """异区同值（区域不重叠）⇒ **不判重复**（不同位置的同值是不同事实）。"""

    region = RegionBox(0.6, 0.6, 0.9, 0.8)
    words = _nativeWords("金额 1000 元", RegionBox(0.1, 0.1, 0.4, 0.3))

    assert isDuplicateOfNativeText("金额1000元", region, words) is False


def test_duplicate_not_detected_when_overlap_too_small() -> None:
    """坐标重叠不足（< 50%）⇒ 不判重复（只是擦边不算同一区域）。"""

    region = RegionBox(0.1, 0.1, 0.5, 0.3)
    # 原生文字只盖住区域左上角一小块
    words = _nativeWords("合同金额 1000 元", RegionBox(0.1, 0.1, 0.15, 0.12))

    assert isDuplicateOfNativeText("合同金额1000元", region, words) is False


def test_normalize_text_for_compare_keeps_digits_and_units() -> None:
    """归一只抹排版噪声：数字/小数点/单位差异必须保留（CER 口径）。"""

    assert normalizeTextForCompare("金额 1,000.50 元") == "金额1,000.50元"
    assert normalizeTextForCompare("ＡＢＣ") == "abc"


def test_text_similarity_handles_empty_inputs() -> None:
    """空文本相似度边界：两边都空 ⇒ 1；一边空 ⇒ 0。"""

    assert textSimilarity("", "") == 1.0
    assert textSimilarity("abc", "") == 0.0
