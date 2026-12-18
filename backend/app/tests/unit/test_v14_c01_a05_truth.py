"""A05 原文真值交付物（V1.4 C01 · 首日交付）。

任务书：首日提供 A05 的原文真值（页码 / 区域 / 文本对应关系），
字段与 A03 locator 契约对齐（``pdfRegion`` + ``normalized-0-1-top-left``）。

真值来源分级（诚实口径）：
- ``synthetic``：构造即真值（``truthStatus=asserted``）；
- ``real_copy``：真值 = **作者内嵌文字层**（不是 OCR 输出），区域框 =
  版面量测几何（不是识别输出），区域文本**不虚构** ⇒
  ``truthStatus=needs_human_annotation``。
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest

from scripts.eval.a05_page_region_truth import (
    A05_LOCATOR_CONTRACT,
    buildSampleTruth,
    buildTruthBundle,
    writeTruth,
)


def _twoPagePdf() -> bytes:
    """两页原生文字 PDF（reportlab，可复现字节）。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    pdf.drawString(72, 700, "alpha page one")
    pdf.showPage()
    pdf.drawString(72, 700, "beta page two")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _imagePagePdf() -> bytes:
    """一页：原生文字 + 内嵌位图（区域量测应给出缺文字区域框）。"""

    import reportlab
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    stamp = str(Path(reportlab.__file__).parent / "resources" / "images" / "a85.jpg")
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    pdf.drawString(72, 700, "native caption")
    if Path(stamp).exists():
        pdf.drawImage(stamp, 72, 300, width=200, height=120)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _locatorFields(entry: dict) -> None:
    """页 / 区域条目必须带 A03 locator 契约字段。"""

    assert entry["pageNo"] >= 1
    assert entry["coordSystem"] == A05_LOCATOR_CONTRACT["coordSystem"]


def test_real_copy_truth_uses_text_layer_and_locator_fields() -> None:
    """real_copy：真值 = 文字层；页条目带 A03 locator 契约字段。"""

    pdfBytes = _twoPagePdf()
    entry = buildSampleTruth(
        sampleId="REAL-test-01",
        pdfBytes=pdfBytes,
        fileName="two-page.pdf",
        corpusKind="real_copy",
    )

    assert entry["sampleId"] == "REAL-test-01"
    assert entry["sha256"] == hashlib.sha256(pdfBytes).hexdigest()
    assert entry["corpusKind"] == "real_copy"
    assert entry["truthBasis"] == "text_layer"
    assert len(entry["pages"]) == 2
    pageOne = entry["pages"][0]
    _locatorFields(pageOne)
    assert "alpha page one" in pageOne["text"]
    assert entry["pages"][1]["text"].strip() == "beta page two"


def test_real_copy_image_region_not_fabricated() -> None:
    """real_copy：量测出的图片区域给**几何框**，文本不虚构（待人工标注）。"""

    entry = buildSampleTruth(
        sampleId="REAL-test-02",
        pdfBytes=_imagePagePdf(),
        fileName="image-page.pdf",
        corpusKind="real_copy",
    )
    pageOne = entry["pages"][0]
    _locatorFields(pageOne)
    assert "native caption" in pageOne["text"]
    regionTexts = [region["text"] for region in pageOne["regions"]]
    assert all(text == "" for text in regionTexts), "区域文本不得虚构"
    for region in pageOne["regions"]:
        assert region["truthStatus"] == "needs_human_annotation"
        assert region["coordSystem"] == A05_LOCATOR_CONTRACT["coordSystem"]
        x0, y0, x1, y1 = region["pdfRegion"]
        assert 0.0 <= x0 < x1 <= 1.0
        assert 0.0 <= y0 < y1 <= 1.0


def test_synthetic_truth_regions_pass_through_as_asserted(tmp_path: Path) -> None:
    """synthetic：truth.json 的区域真值原样透传（truthStatus=asserted）。"""

    truthPath = tmp_path / "truth.json"
    truthPath.write_text(
        json.dumps(
            {
                "version": 2,
                "pageTruth": {
                    "P003-mixed-01": [
                        {
                            "pageNo": 1,
                            "text": "body text",
                            "tables": [],
                            "regions": [
                                {
                                    "kind": "annotation",
                                    "text": "APPROVED",
                                    "bbox": [0.5, 0.1, 0.9, 0.3],
                                }
                            ],
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    bundle = buildTruthBundle(syntheticTruthPath=truthPath)
    sample = next(item for item in bundle["samples"] if item["sampleId"] == "P003-mixed-01")
    assert sample["corpusKind"] == "synthetic"
    assert sample["truthBasis"] == "construction"
    region = sample["pages"][0]["regions"][0]
    assert region["truthStatus"] == "asserted"
    assert region["text"] == "APPROVED"
    assert region["pdfRegion"] == [0.5, 0.1, 0.9, 0.3]
    assert region["coordSystem"] == A05_LOCATOR_CONTRACT["coordSystem"]


def test_write_truth_is_deterministic_json(tmp_path: Path) -> None:
    """写出两次 ⇒ 字节一致（可 diff 归档）。"""

    bundle = buildTruthBundle(
        realCopies=[
            (
                "REAL-test-01",
                _twoPagePdf(),
                "two-page.pdf",
            )
        ]
    )
    first = writeTruth(bundle, tmp_path / "a.json")
    second = writeTruth(bundle, tmp_path / "b.json")
    assert first.read_bytes() == second.read_bytes()
    payload = json.loads(first.read_text(encoding="utf-8"))
    assert payload["locatorContract"] == A05_LOCATOR_CONTRACT


def test_sample_ids_are_unique() -> None:
    with pytest.raises(ValueError, match="duplicate sampleId"):
        buildTruthBundle(
            realCopies=[
                ("REAL-a", _twoPagePdf(), "a.pdf"),
                ("REAL-a", _imagePagePdf(), "b.pdf"),
            ]
        )
