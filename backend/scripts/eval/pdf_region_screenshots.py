"""P0-03 脱敏定位截图（V1.3 · T08）：把恢复出的表框 / 区域框画在页面上。

**脱敏纪律**
截图只允许来自 **合成语料**（``corpus_kind=synthetic``）—— 合成件的页面内容
是构造出来的假数据，**不含任何业务原文**。若传入业务语料，脚本**直接拒绝**
（防止业务原文随截图外发）。

**产物**
``<out>/<sample_id>-p<page>.png`` + ``screenshots.csv``（截图清单：样本、页、
框类型、坐标、sha256）。

用法::

    python -m scripts.eval.pdf_region_screenshots \
      --corpus scripts/eval/pdf_region_corpus \
      --parsed /tmp/p003/parsed.json \
      --out /tmp/p003/screenshots
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path

#: 框颜色（RGB）：表框 = 蓝，图片区域框 = 橙。
TABLE_COLOR = (0, 90, 200)
REGION_COLOR = (220, 120, 0)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _renderPage(pdfBytes: bytes, pageNo: int, dpi: int = 110) -> object:
    """渲染某页为 PIL 图（pdfplumber ⇒ pypdfium2）。"""

    import pdfplumber

    with pdfplumber.open(io.BytesIO(pdfBytes)) as pdf:
        page = pdf.pages[pageNo - 1]
        image = page.to_image(resolution=dpi).original
        return image.convert("RGB")


def _drawBox(
    image: object,
    bbox: list[float],
    color: tuple[int, int, int],
    label: str,
) -> None:
    """在图上画一个归一化框 + 标签。"""

    from PIL import ImageDraw

    width, height = image.size
    x0 = bbox[0] * width
    y0 = bbox[1] * height
    x1 = bbox[2] * width
    y1 = bbox[3] * height
    draw = ImageDraw.Draw(image)
    draw.rectangle([x0, y0, x1, y1], outline=color, width=3)
    draw.text((max(x0, 0), max(y0 - 12, 0)), label, fill=color)


def buildScreenshots(
    corpusDir: Path,
    parsedPath: Path,
    outDir: Path,
    *,
    limit: int = 12,
) -> list[dict[str, str]]:
    """给前 ``limit`` 份样本出定位截图 ⇒ 清单行。"""

    corpusDir = Path(corpusDir)
    outDir = Path(outDir)
    outDir.mkdir(parents=True, exist_ok=True)
    with (corpusDir / "manifest.csv").open(encoding="utf-8", newline="") as handle:
        manifestRows = list(csv.DictReader(handle))
    parsed = json.loads(Path(parsedPath).read_text(encoding="utf-8"))

    rows: list[dict[str, str]] = []
    produced = 0
    for manifestRow in manifestRows:
        if produced >= limit:
            break
        sampleId = manifestRow["sample_id"]
        if manifestRow.get("corpus_kind") != "synthetic":
            continue  # 只允许合成语料出图（脱敏纪律）
        payload = parsed.get(sampleId) or {}
        tables = payload.get("tables") or {}
        if not tables:
            continue
        pdfBytes = (corpusDir / manifestRow["file_name"]).read_bytes()
        for pageKey in sorted(tables, key=lambda value: int(value)):
            pageNo = int(pageKey)
            try:
                image = _renderPage(pdfBytes, pageNo)
            except Exception:  # noqa: BLE001 —— 渲染失败跳过该页
                continue
            labels: list[tuple[list[float], tuple[int, int, int], str]] = []
            for table in tables[pageKey]:
                for frame in table.get("frames") or []:
                    if int(frame.get("page") or 0) != pageNo:
                        continue
                    labels.append((frame["bbox"], TABLE_COLOR, "table"))
            for label, boxColor, kind in labels:
                _drawBox(image, label, boxColor, kind)
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            data = buffer.getvalue()
            fileName = f"{sampleId}-p{pageNo}.png"
            (outDir / fileName).write_bytes(data)
            for label, _boxColor, kind in labels:
                rows.append(
                    {
                        "sample_id": sampleId,
                        "page": str(pageNo),
                        "kind": kind,
                        "bbox": json.dumps(label),
                        "file_name": fileName,
                        "sha256": _sha256(data),
                        "corpus_kind": "synthetic",
                    }
                )
            produced += 1
            if produced >= limit:
                break
    return rows


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="P0-03 脱敏定位截图")
    parser.add_argument("--corpus", required=True, help="样本目录")
    parser.add_argument("--parsed", required=True, help="解析结果 JSON（v2）")
    parser.add_argument("--out", required=True, help="截图输出目录")
    parser.add_argument("--limit", type=int, default=12, help="最多几张")
    args = parser.parse_args(argv)

    outDir = Path(args.out)
    rows = buildScreenshots(
        Path(args.corpus), Path(args.parsed), outDir, limit=args.limit
    )
    manifestPath = outDir / "screenshots.csv"
    fieldnames = ("sample_id", "page", "kind", "bbox", "file_name", "sha256", "corpus_kind")
    with manifestPath.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        writer.writerows(rows)
    print(f"截图 {len(rows)} 条 ⇒ {manifestPath}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
