"""P1-03.V1.3 A03 · 定位符构造（纯函数单测）。

覆盖 A03.02 的「定位符必须说得清」：

- **PDF**：页号 + **页框** + **坐标系**（归一化 0..1、左上原点）；
- **Excel**：页签 + 单元格范围（行/列起止）；
- **Excel 图片**：页签 + 单元格范围 + **图片哈希** + **引用锚点**；
- **图像块**：页号 + 图片哈希 + 序号；
- **缺失即未知**：形状不对的页框**不补默认值、不猜页码**。

打桩形态：纯构造（无 DB、无外部服务）⇒ 只验形状与「不虚构」。
"""

from __future__ import annotations

import pytest

from app.services.document_evidence_service import (
    COORD_SYSTEM_PDF_NORMALIZED,
    LOCATOR_KIND_EXCEL,
    LOCATOR_KIND_EXCEL_IMAGE,
    LOCATOR_KIND_IMAGE,
    LOCATOR_KIND_PDF,
    LOCATOR_KIND_TEXT,
    buildBlockLocator,
    buildDocumentEvidenceEnvelope,
    buildGraphicLocator,
    hashSegment,
)


class _FakeBlock:
    """``document_block`` 行的最小替身（只带定位符构造需要的属性）。"""

    def __init__(self, locator: dict | None) -> None:
        self.locator = locator


class _FakeGraphic:
    """``graphic_evidence`` 行的最小替身。"""

    def __init__(self, **kwargs) -> None:
        self.sheet_name = kwargs.get("sheet_name", "图页")
        self.cell_range = kwargs.get("cell_range", "D8:E12")
        self.object_id = kwargs.get("object_id", "3")
        self.anchor_type = kwargs.get("anchor_type", "two_cell")
        self.page_coords = kwargs.get("page_coords", {"page": 1})
        self.media_sha256 = kwargs.get("media_sha256", "a" * 64)


def test_pdf_block_locator_carries_page_bbox_and_coord_system() -> None:
    """PDF 块 ⇒ 页号 + 页框 + **坐标系**（坐标系此前只存在于注释里）。"""
    locator = buildBlockLocator(
        _FakeBlock(
            {
                "page": 3,
                "paragraphNo": 7,
                "sectionName": "第三章",
                "pdfRegion": [0.1, 0.2, 0.5, 0.4],
            }
        )
    )

    assert locator["kind"] == LOCATOR_KIND_PDF
    assert locator["page"] == 3
    assert locator["bbox"] == [0.1, 0.2, 0.5, 0.4]
    assert locator["coordSystem"] == COORD_SYSTEM_PDF_NORMALIZED
    assert locator["paragraphNo"] == 7
    assert locator["sectionName"] == "第三章"


def test_pdf_block_locator_drops_malformed_bbox_without_fabricating() -> None:
    """页框形状不对 ⇒ **不补默认值**（页框缺失 ≠ 页框为 0）。

    ⚠️ 「不虚构」是硬要求：把坏形状静默变成 ``[0,0,0,0]`` 会让回查定位到
    页面左上角 ⇒ 看起来能点开，其实指错位置。
    """
    locator = buildBlockLocator(
        _FakeBlock({"page": 2, "pdfRegion": [0.1, 0.2]})
    )

    assert "bbox" not in locator
    assert locator["kind"] == LOCATOR_KIND_TEXT
    assert locator["page"] == 2


def test_excel_block_locator_carries_sheet_and_cell_range() -> None:
    """Excel 块 ⇒ 页签 + 单元格范围 + 行/列起止。"""
    locator = buildBlockLocator(
        _FakeBlock(
            {
                "page": None,
                "paragraphNo": 1,
                "sectionName": "送货表",
                "sheet": "送货表",
                "cellRange": "A1:D3",
                "rowStart": 1,
                "rowEnd": 3,
                "colStart": 1,
                "colEnd": 4,
                "visible": True,
            }
        )
    )

    assert locator["kind"] == LOCATOR_KIND_EXCEL
    assert locator["sheet"] == "送货表"
    assert locator["cellRange"] == "A1:D3"
    assert locator["rowStart"] == 1
    assert locator["rowEnd"] == 3
    assert locator["colStart"] == 1
    assert locator["colEnd"] == 4
    # Excel 块没有页框 ⇒ 不产出 pdfRegion / coordSystem
    assert "bbox" not in locator
    assert "coordSystem" not in locator


def test_image_block_locator_carries_image_hash_and_ordinal() -> None:
    """图像块 ⇒ 页号 + 图片哈希 + 序号。"""
    locator = buildBlockLocator(
        _FakeBlock(
            {
                "page": 4,
                "imageSourceKind": "embedded",
                "imageOrdinal": 2,
                "imageSha256": "b" * 64,
            }
        )
    )

    assert locator["kind"] == LOCATOR_KIND_IMAGE
    assert locator["page"] == 4
    assert locator["imageSha256"] == "b" * 64
    assert locator["imageOrdinal"] == 2


def test_graphic_locator_carries_sheet_range_image_hash_and_anchor() -> None:
    """Excel 绘图 ⇒ 页签 + 单元格范围 + **图片哈希** + **引用锚点**。"""
    locator = buildGraphicLocator(
        _FakeGraphic(
            sheet_name="图页",
            cell_range="D8:E12",
            object_id="3",
            anchor_type="two_cell",
            page_coords={"anchorType": "two_cell", "cellRange": "D8:E12"},
            media_sha256="c" * 64,
        )
    )

    assert locator["kind"] == LOCATOR_KIND_EXCEL_IMAGE
    assert locator["sheet"] == "图页"
    assert locator["cellRange"] == "D8:E12"
    assert locator["mediaSha256"] == "c" * 64
    assert locator["anchor"]["objectId"] == "3"
    assert locator["anchor"]["anchorType"] == "two_cell"
    assert locator["anchor"]["pageCoords"]["cellRange"] == "D8:E12"


def test_graphic_locator_keeps_anchor_even_without_media_hash() -> None:
    """纯形状 / 连线没有媒体对象 ⇒ 图片哈希缺失，但**锚点仍在**。

    ⇒ 「图片哈希缺失」不能等同于「定位信息缺失」（否则纯图形证据无法回查）。
    """
    locator = buildGraphicLocator(_FakeGraphic(media_sha256=None))

    assert "mediaSha256" not in locator
    assert locator["anchor"]["objectId"] == "3"


def test_envelope_binds_asset_version_segment_and_original_pointer() -> None:
    """证据信封 ⇒ 四个必答项各占一个字段（资产/版本/片段/原件指针）。"""
    envelope = buildDocumentEvidenceEnvelope(
        assetId="DOC-1",
        versionId=7,
        segmentId="b_1_0001",
        originalPointer="s3://bucket/sources/ab/cd/name.pdf",
        locator={"kind": LOCATOR_KIND_PDF},
        parseRunId=3,
        contentHash="d" * 64,
    )

    assert envelope["contract"] == "evidence-envelope-v1"
    assert envelope["asset"]["assetId"] == "DOC-1"
    assert envelope["version"]["versionId"] == 7
    assert envelope["version"]["parseRunId"] == 3
    assert envelope["segment"]["segmentId"] == "b_1_0001"
    assert envelope["original"]["pointer"].startswith("s3://")
    assert envelope["locator"]["kind"] == LOCATOR_KIND_PDF


@pytest.mark.parametrize("text", [None, ""])
def test_hash_segment_returns_none_for_missing_text(text: str | None) -> None:
    """无正文 ⇒ ``None``（= 未知），**不是空串**（空串像「内容为空」）。"""
    assert hashSegment(text) is None


def test_hash_segment_is_stable_sha256() -> None:
    """片段哈希口径固定：sha256(utf-8 正文)。"""
    assert hashSegment("abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
