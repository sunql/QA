"""批 4b T3：PPTX 图片/备注、独立图片文档、上传魔数。"""
from __future__ import annotations

import io

import pytest
from fastapi import HTTPException

from app.services.document_receive import assertMagicBytes
from app.services.image_evidence_service import (
    IMAGE_SOURCE_IMAGE_DOC,
    IMAGE_SOURCE_PPTX,
    collectImages,
    extractPptxImages,
)


def _pptxWithImage() -> bytes:
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    buffer = io.BytesIO()
    Image.new("RGB", (120, 80), (200, 30, 30)).save(buffer, format="PNG")
    buffer.seek(0)
    slide.shapes.add_picture(buffer, Inches(1), Inches(1), Inches(2), Inches(1))
    slide.notes_slide.notes_text_frame.text = "这是备注：检查扭矩"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def test_pptx_images_and_notes_extracted():
    images = extractPptxImages(_pptxWithImage())
    assert len(images) == 1
    assert images[0].sourceKind == IMAGE_SOURCE_PPTX
    assert images[0].pageNumber == 1
    assert images[0].mime == "image/png"

    # 备注走文本块（由 _parsePptx 产出）；图片 shape 不进文本层
    from app.tests.docx_adapter_probe import parsePptxForTest
    blocks = parsePptxForTest(_pptxWithImage())
    assert len(blocks) == 1
    assert blocks[0].text.startswith("[备注]")
    assert "这是备注" in blocks[0].text


def test_pptx_broken_shape_is_skipped_without_dropping_whole_file(monkeypatch):
    """单个坏图形（外链/未知格式）只跳过该图，其余图片照常提取。

    ``shape.image`` 对外链图片抛 ``ValueError("no embedded image")``；
    python-pptx 不认识的格式在 ``image.ext`` 抛 ``ValueError``。异常若逃出
    ``extractPptxImages`` 会让整份 PPTX 的图片全部丢失。
    """
    import pptx

    png = b"\x89PNG\r\n\x1a\nfake-png-bytes"

    class _LinkedPicture:
        shape_type = 13

        @property
        def image(self):
            raise ValueError("no embedded image")

    class _GoodImage:
        blob = png
        ext = "png"

    class _GoodPicture:
        shape_type = 13
        image = _GoodImage()

    class _UnknownFormatImage:
        blob = png

        @property
        def ext(self):
            raise ValueError("unsupported image format: EMF")

    class _UnknownFormatPicture:
        shape_type = 13
        image = _UnknownFormatImage()

    class _Slide:
        shapes = [_LinkedPicture(), _GoodPicture(), _UnknownFormatPicture()]

    class _Presentation:
        def __init__(self, _stream):
            self.slides = [_Slide()]

    monkeypatch.setattr(pptx, "Presentation", _Presentation)

    images = extractPptxImages(b"fake-pptx")

    assert len(images) == 1, "坏图不得拖垮整份 PPTX 的其它图片"
    assert images[0].imageBytes == png
    assert images[0].pageNumber == 1
    # 三个形状都是图片形状 ⇒ 好图占据第 2 个序号（坏图占位但不产对象）
    assert images[0].objectOrdinal == 2


def test_standalone_image_document_collects_single_object():
    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", (100, 100), (0, 0, 0)).save(buffer, format="JPEG")
    images = collectImages(
        content=buffer.getvalue(), mimeType="image/jpeg",
        filename="scan.jpg", sidecarImages=[],
    )
    assert len(images) == 1
    assert images[0].sourceKind == IMAGE_SOURCE_IMAGE_DOC
    assert images[0].pageNumber == 1


def test_standalone_jpeg_with_generic_mime_derives_jpeg_by_suffix():
    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", (100, 100), (0, 0, 0)).save(buffer, format="JPEG")
    images = collectImages(
        content=buffer.getvalue(), mimeType="application/octet-stream",
        filename="scan.jpg", sidecarImages=[],
    )
    assert len(images) == 1
    assert images[0].mime == "image/jpeg"


def test_sidecar_images_are_decoded_and_marked_pdf():
    images = collectImages(
        content=b"%PDF-1.4", mimeType="application/pdf", filename="a.pdf",
        sidecarImages=[{"page": 3, "bbox": [0.1, 0.2, 0.3, 0.4], "label": "chart",
                        "image_b64": "aGVsbG8="}],
    )
    assert len(images) == 1
    assert (images[0].pageNumber, images[0].sourceKind) == (3, "pdf_page")
    assert images[0].imageBytes == b"hello"


def test_malformed_sidecar_entries_are_skipped_without_crashing():
    images = collectImages(
        content=b"%PDF-1.4", mimeType="application/pdf", filename="a.pdf",
        sidecarImages=[
            None,  # 非 dict 条目
            {"page": "not-a-number", "image_b64": "aGVsbG8="},  # 畸形页号
            {"page": -5, "image_b64": "aGVsbG8="},  # 非正页号
        ],
    )
    assert [i.pageNumber for i in images] == [1, 1]
    assert [i.imageBytes for i in images] == [b"hello", b"hello"]


def test_forged_image_suffix_rejected():
    with pytest.raises(HTTPException) as excInfo:
        assertMagicBytes(b"not-an-image", "image/png")
    assert excInfo.value.status_code == 400
