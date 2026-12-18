"""A05 原文真值交付物（V1.4 C01 · 首日交付）。

**给 A05 的原文真值**：页码 / 区域 / 文本的对应关系，字段与 A03 locator
契约对齐（``pdfRegion`` + ``normalized-0-1-top-left``，见
:mod:`app.services.document_evidence_service` 的
``COORD_SYSTEM_PDF_NORMALIZED``）。A05 据此核对引用定位，**页码与区域由
本文件提供，不虚构**。

**真值来源分级（manifest 的 ``corpus_kind`` 同口径）**

| corpusKind | truthBasis | 含义 | 可否当业务准确率 |
|---|---|---|---|
| ``synthetic`` | ``construction`` | 构造即真值（V1.3 30 份样本集） | 否（回归/口径自证） |
| ``real_copy`` | ``text_layer`` | 真 PDF（本产品公开材料副本）：页文本 = **作者内嵌文字层**（非 OCR 输出）；区域框 = **版面量测几何**（非识别输出）；区域文本**不虚构**（``needs_human_annotation``） | 否（机制验证） |
| ``business`` | ``human_annotated`` | 授权脱敏业务件 + 人工标注 | 是（**外部待验**：V1.4 仍无授权来源 ⇒ 登记缺口） |

**A05 消费方式**：引用定位核对时，取
``samples[?].pages[?].pageNo``（1-based）与 ``regions[?].pdfRegion``
（``[x0, y0, x1, y1]``，归一化 0..1，左上原点）拼 A03 locator：
``{"kind": "pdf", "page": pageNo, "pdfRegion": [...],
"coordSystem": "normalized-0-1-top-left"}``。

用法::

    uv run python -m scripts.eval.a05_page_region_truth \\
      --synthetic-corpus /tmp/v14c01/corpus/pdf_region_corpus \\
      --real 宣传册-QA-System商业介绍.pdf 系统简介.pdf \\
      --out /tmp/v14c01/a05/a05_page_region_truth.json
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

#: 与 A03 / 证据服务同一契约（SSOT=``document_evidence_service``）。
A05_LOCATOR_CONTRACT: dict[str, str] = {
    "kind": "pdf",
    "page": "1-based",
    "pdfRegion": "[x0, y0, x1, y1] normalized 0..1, top-left origin",
    "coordSystem": "normalized-0-1-top-left",
}

#: 真值状态：``asserted``（构造/人工断言）与 ``needs_human_annotation``（不虚构）。
TRUTH_ASSERTED = "asserted"
TRUTH_NEEDS_HUMAN = "needs_human_annotation"

_BUNDLE_VERSION = 1


def _sha256(pdfBytes: bytes) -> str:
    return hashlib.sha256(pdfBytes).hexdigest()


def _pageTruthFromTextLayer(pdfBytes: bytes) -> list[dict]:
    """real_copy 页真值：文字层文本 + 版面量测的区域**几何框**。

    文字层复用生产探针 :func:`app.services.document_parser_routing.extractTextLayerPerPage`
    （pypdf → pdfplumber 复核，与生产同口径）；区域框复用
    :func:`app.services.pdf_region_router.detectPageRegions` 的
    ``ocrRegions``（缺文字的图片区域）。两者都是**读几何**，不是识别输出。
    """

    from app.services.document_parser_routing import extractTextLayerPerPage
    from app.services.pdf_region_router import detectPageRegions

    pageBlocks = extractTextLayerPerPage(pdfBytes)
    reports = detectPageRegions(pdfBytes)

    pages: list[dict] = []
    for pageNo in sorted(pageBlocks):
        blocks = pageBlocks[pageNo]
        text = "\n".join(block.text for block in blocks if block.text)
        report = reports.get(pageNo)
        regions = [
            {
                "kind": "annotation",
                "text": "",
                "truthStatus": TRUTH_NEEDS_HUMAN,
                "pdfRegion": [
                    round(box.x0, 6),
                    round(box.y0, 6),
                    round(box.x1, 6),
                    round(box.y1, 6),
                ],
                "coordSystem": A05_LOCATOR_CONTRACT["coordSystem"],
            }
            for box in (report.ocrRegions if report is not None else [])
        ]
        pages.append(
            {
                "pageNo": pageNo,
                "text": text,
                "tables": [],
                "regions": regions,
                "coordSystem": A05_LOCATOR_CONTRACT["coordSystem"],
                "truthStatus": TRUTH_ASSERTED,
                "truthBasisNote": "author-embedded text layer (not OCR output)",
                "blank": bool(report is not None and report.isBlank),
            }
        )
    return pages


def buildSampleTruth(
    *,
    sampleId: str,
    pdfBytes: bytes,
    fileName: str,
    corpusKind: str,
    truthPages: list[dict] | None = None,
) -> dict:
    """单样本真值条目（字段与 A03 locator 契约对齐）。"""

    if corpusKind == "real_copy":
        pages = _pageTruthFromTextLayer(pdfBytes)
        truthBasis = "text_layer"
    elif corpusKind == "synthetic":
        if truthPages is None:
            raise ValueError(f"synthetic sample {sampleId} requires truthPages")
        pages = [_assertPage(page) for page in truthPages]
        truthBasis = "construction"
    elif corpusKind == "business":
        if truthPages is None:
            raise ValueError(f"business sample {sampleId} requires truthPages")
        pages = [_assertPage(page) for page in truthPages]
        truthBasis = "human_annotated"
    else:
        raise ValueError(f"unknown corpusKind: {corpusKind!r}")

    return {
        "sampleId": sampleId,
        "file": fileName,
        "sha256": _sha256(pdfBytes),
        "corpusKind": corpusKind,
        "truthBasis": truthBasis,
        "pageCount": len(pages),
        "pages": pages,
    }


def _assertPage(page: dict) -> dict:
    """synthetic/business 页真值：补 locator 契约字段（区域文本=断言值）。"""

    regions = [
        {
            "kind": str(region.get("kind") or "annotation"),
            "text": str(region.get("text") or ""),
            "truthStatus": TRUTH_ASSERTED,
            "pdfRegion": [
                float(value) for value in (region.get("bbox") or [0, 0, 0, 0])
            ],
            "coordSystem": A05_LOCATOR_CONTRACT["coordSystem"],
        }
        for region in (page.get("regions") or [])
    ]
    return {
        "pageNo": int(page.get("pageNo") or 0),
        "text": str(page.get("text") or ""),
        "tables": list(page.get("tables") or []),
        "regions": regions,
        "coordSystem": A05_LOCATOR_CONTRACT["coordSystem"],
        "truthStatus": TRUTH_ASSERTED,
        "truthBasisNote": "constructed truth (synthetic) or human annotation (business)",
        "blank": False,
    }


def buildTruthBundle(
    *,
    syntheticTruthPath: Path | None = None,
    realCopies: list[tuple[str, bytes, str]] | None = None,
) -> dict:
    """整包真值：合成集（truth.json v2）+ 真实副本（机制真值）。

    Args:
        syntheticTruthPath: V1.3 样本集 ``truth.json``（缺省 = 不含合成集）。
        realCopies: ``(sampleId, pdfBytes, fileName)`` 列表。

    Raises:
        ValueError: sampleId 重复（真值文件必须可按键取用）。
    """

    samples: list[dict] = []
    seen: set[str] = set()

    if syntheticTruthPath is not None:
        from scripts.eval.pdf_region_truth import loadTruthPages

        pageTruth = loadTruthPages(syntheticTruthPath)
        for sampleId in sorted(pageTruth):
            if sampleId in seen:
                raise ValueError(f"duplicate sampleId: {sampleId}")
            seen.add(sampleId)
            pages = [page.asDict() for page in pageTruth[sampleId]]
            samples.append(
                buildSampleTruth(
                    sampleId=sampleId,
                    pdfBytes=b"",  # 合成件字节以 manifest 为准，此处不重复读
                    fileName=f"{sampleId}.pdf",
                    corpusKind="synthetic",
                    truthPages=pages,
                )
            )
            # 合成件的 sha256 由 manifest 承载 ⇒ 这里置空标记，避免假哈希
            samples[-1]["sha256"] = ""
            samples[-1]["sha256Note"] = "see manifest.csv (byte-reproducible corpus)"

    for sampleId, pdfBytes, fileName in realCopies or []:
        if sampleId in seen:
            raise ValueError(f"duplicate sampleId: {sampleId}")
        seen.add(sampleId)
        samples.append(
            buildSampleTruth(
                sampleId=sampleId,
                pdfBytes=pdfBytes,
                fileName=fileName,
                corpusKind="real_copy",
            )
        )

    return {
        "version": _BUNDLE_VERSION,
        "generatedBy": "scripts.eval.a05_page_region_truth",
        "consumedBy": "A05 (四模式问答评测) / A03 (引用定位)",
        "locatorContract": A05_LOCATOR_CONTRACT,
        "truthBasisLegend": {
            "construction": "构造即真值（synthetic）——回归与口径自证",
            "text_layer": "作者内嵌文字层（real_copy）——机制验证",
            "human_annotated": "人工标注（business）——业务准确率（V1.4 外部待验）",
        },
        "sampleCount": len(samples),
        "samples": samples,
    }


def writeTruth(bundle: dict, path: Path) -> Path:
    """写 JSON（UTF-8、缩进 2、键排序 ⇒ 字节可 diff）。"""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(bundle, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return target


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="A05 原文真值交付物构建")
    parser.add_argument("--synthetic-corpus", help="V1.3 样本集目录（含 truth.json）")
    parser.add_argument(
        "--real", nargs="*", default=[], help="真实只读副本 PDF（可多个）"
    )
    parser.add_argument("--out", required=True, help="输出 JSON 路径")
    args = parser.parse_args(argv)

    realCopies: list[tuple[str, bytes, str]] = []
    for index, rawPath in enumerate(args.real, start=1):
        pdfPath = Path(rawPath)
        pdfBytes = pdfPath.read_bytes()
        sampleId = f"REAL-{pdfPath.stem}-{index:02d}"
        realCopies.append((sampleId, pdfBytes, pdfPath.name))

    syntheticTruthPath = (
        Path(args.synthetic_corpus) / "truth.json" if args.synthetic_corpus else None
    )
    bundle = buildTruthBundle(
        syntheticTruthPath=syntheticTruthPath, realCopies=realCopies
    )
    outPath = writeTruth(bundle, Path(args.out))

    byKind: dict[str, int] = {}
    for sample in bundle["samples"]:
        byKind[sample["corpusKind"]] = byKind.get(sample["corpusKind"], 0) + 1
    print(f"真值样本 {bundle['sampleCount']} 份（{byKind}）⇒ {outPath}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
