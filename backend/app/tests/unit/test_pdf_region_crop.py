"""P0-03 区域裁剪单元测试：旋转烘焙 / 裁剪坐标 / 区域反查。

不触 DB、不触网络。核心不变量：**烘焙旋转不改变渲染结果**（否则裁出来的
区域和用户在阅读器里看到的不是同一块）。
"""

from __future__ import annotations

import io

from app.services.pdf_region_crop import (
    bakePageRotations,
    cropRegionToPdf,
    cropRegions,
)
from app.services.pdf_region_router import RegionBox


def _makePdf(texts: list[str | None]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    for text in texts:
        if text is not None:
            pdf.setFont("STSong-Light", 14)
            pdf.drawString(72, 700, text)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _rotatedPdf(text: str, degrees: int = 90) -> bytes:
    """造一份带 ``/Rotate`` 的 PDF。"""

    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(_makePdf([text])))
    page = reader.pages[0]
    page.rotate(degrees)
    writer = pypdf.PdfWriter()
    writer.add_page(page)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _renderSize(pdfBytes: bytes) -> tuple[int, int]:
    """用 pdfplumber 渲染首页，返回像素尺寸。"""

    import pdfplumber

    with pdfplumber.open(io.BytesIO(pdfBytes)) as pdf:
        image = pdf.pages[0].to_image(resolution=72).original
        return image.size


# ---------------------------------------------------------------------------
# 1. 旋转烘焙
# ---------------------------------------------------------------------------


def test_bake_page_rotations_removes_rotate_entry() -> None:
    """烘焙后 ``/Rotate`` 归零、mediabox 变成旋转后的尺寸。"""

    import pypdf

    baked = bakePageRotations(_rotatedPdf("旋转页文字"))

    reader = pypdf.PdfReader(io.BytesIO(baked))
    page = reader.pages[0]
    assert page.get("/Rotate") in (None, 0)
    assert float(page.mediabox.width) > float(page.mediabox.height), (
        "旋转 90° 后应是横版"
    )


def test_bake_page_rotations_preserves_rendered_pixels() -> None:
    """**关键不变量**：烘焙前后渲染像素逐点相同。

    若不成立 ⇒ 裁剪用的坐标系和用户看到的页面不是同一套 ⇒ 区域裁错。
    """

    import numpy as np

    rotated = _rotatedPdf("旋转页文字")
    baked = bakePageRotations(rotated)

    import pdfplumber

    def render(pdfBytes: bytes):  # type: ignore[no-untyped-def]
        with pdfplumber.open(io.BytesIO(pdfBytes)) as pdf:
            return np.asarray(
                pdf.pages[0].to_image(resolution=72).original.convert("RGB")
            ).astype(int)

    before = render(rotated)
    after = render(baked)
    assert before.shape == after.shape
    assert int((np.abs(before - after).sum(axis=2) > 30).sum()) == 0


def test_bake_page_rotations_keeps_unrotated_pdf_readable() -> None:
    """无旋转的 PDF 烘焙后仍可解析（不炸）。"""

    baked = bakePageRotations(_makePdf(["第一页", "第二页"]))

    import pypdf

    assert len(pypdf.PdfReader(io.BytesIO(baked)).pages) == 2


# ---------------------------------------------------------------------------
# 2. 裁剪坐标
# ---------------------------------------------------------------------------


def test_crop_region_to_pdf_produces_region_sized_page() -> None:
    """裁剪出的页尺寸 == 区域尺寸（归一化框 × 原页尺寸）。"""

    content = _makePdf(["第一页文字"])

    cropped = cropRegionToPdf(content, 1, RegionBox(0.1, 0.1, 0.6, 0.4))

    import pdfplumber

    with pdfplumber.open(io.BytesIO(cropped)) as pdf:
        page = pdf.pages[0]
        assert len(pdf.pages) == 1
        assert page.width == pytest_approx(0.5 * 595.2756)
        assert page.height == pytest_approx(0.3 * 841.8898)


def pytest_approx(value: float) -> object:
    import pytest

    return pytest.approx(value, abs=0.5)


def test_crop_region_to_pdf_rejects_out_of_range_page() -> None:
    """页号越界 ⇒ 抛错（不静默裁错页）。"""

    import pytest

    content = _makePdf(["第一页"])

    with pytest.raises(ValueError):
        cropRegionToPdf(content, 5, RegionBox(0.0, 0.0, 1.0, 1.0))


def test_crop_region_to_pdf_rejects_degenerate_region() -> None:
    """零面积区域 ⇒ 抛错。"""

    import pytest

    content = _makePdf(["第一页"])

    with pytest.raises(ValueError):
        cropRegionToPdf(content, 1, RegionBox(0.2, 0.2, 0.2, 0.5))


def test_crop_region_to_pdf_keeps_text_inside_region() -> None:
    """区域内的文字出现在裁剪页上（裁的是真内容，不是空白）。"""

    content = _makePdf(["区域内的文字"])

    cropped = cropRegionToPdf(content, 1, RegionBox(0.0, 0.0, 1.0, 0.3))

    import pdfplumber

    with pdfplumber.open(io.BytesIO(cropped)) as pdf:
        page = pdf.pages[0]
        # 文字基线 700pt ⇒ 距页顶 842-700=142pt ⇒ 归一化 142/842≈0.169 ⇒ 在 0~0.3 内
        words = page.extract_words()
        assert any("区域内的文字" in word["text"] for word in words)


def test_crop_regions_batches_multiple_regions() -> None:
    """批量裁剪 ⇒ 每个区域一份单页 PDF，页号保持原页号。"""

    content = _makePdf(["第一页文字", "第二页文字"])

    crops = cropRegions(
        content,
        [(1, RegionBox(0.0, 0.0, 1.0, 0.3)), (2, RegionBox(0.0, 0.0, 1.0, 0.3))],
    )

    assert [crop.pageNo for crop in crops] == [1, 2]
    assert all(crop.pdfBytes for crop in crops)


def test_crop_regions_on_rotated_pdf_keeps_region_visible() -> None:
    """旋转页上裁剪仍落在内容上（烘焙后坐标系与用户所见一致）。"""

    content = _rotatedPdf("旋转页文字")

    crops = cropRegions(content, [(1, RegionBox(0.0, 0.0, 1.0, 0.4))])

    import pdfplumber

    with pdfplumber.open(io.BytesIO(crops[0].pdfBytes)) as pdf:
        page = pdf.pages[0]
        words = page.extract_words()
        assert words, "旋转页裁剪后不应为空"


def test_render_size_helper_works() -> None:
    """辅助函数自检（渲染尺寸可读）。"""

    size = _renderSize(_makePdf(["第一页文字"]))

    assert size[0] > 0 and size[1] > 0
