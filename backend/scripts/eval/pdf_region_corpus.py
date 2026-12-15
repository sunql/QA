"""P0-03 区域路由样本集构建（T01/T02）：30 份混合解析样本 + manifest.csv。

**为什么是合成样本**
任务书 T01 要求「30 份脱敏 PDF」并附**人工真值**。仓内没有可用的脱敏业务
PDF（`scripts/eval/corpus` 是**文字层**语料，不含图片区域），因此本模块
**合成** 30 份覆盖任务书五组的样本，并把「真值」写进 manifest.csv：

| 组 | 份数 | 内容 | 对应验收 |
|---|---|---|---|
| ``text`` | 6 | 纯文字层（含页眉/页脚） | C01 |
| ``scan`` | 6 | 纯图（无文字层，整页扫描） | C06 |
| ``mixed`` | 6 | 文字层 + 内嵌扫描批注（**混排**，本包核心） | C02 |
| ``table`` | 6 | 跨页表格（表头重复） | C05 |
| ``drawing`` | 6 | 图纸批注（矢量图形 + 标注） | C03 |

**可复现**：固定种子 + 固定字体 ⇒ 同样的输入产出同样的字节与哈希
（manifest 记录 sha256）。

**真值口径（manifest.csv 列）**
- ``page_count``：总页数；
- ``key_fields``：关键字段（字段名=值，``|`` 分隔）；
- ``units``：单位；
- ``reading_order``：阅读顺序（每页一个序号串）；
- ``regions``：区域内文字（``区域文本@页号`` 形式，``|`` 分隔）；
- ``truth_chars``：真值字符数（ CER 分母）。

⚠️ 合成样本的**真值是构造出来的**（不是人工标注的真实业务值）⇒ 用于
**回归与口径自证**，不可当作业务准确性证据（见归档 tasks.md T01）。
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import random
from dataclasses import dataclass
from pathlib import Path

#: 每组样本份数（任务书 T01：五组各 6 份，共 30 份）。
SAMPLES_PER_GROUP = 6

#: 样本文件名与 manifest 的分组名。
GROUP_NAMES = ("text", "scan", "mixed", "table", "drawing")

#: manifest.csv 的列（顺序固定 ⇒ 可 diff）。
MANIFEST_COLUMNS = (
    "sample_id",
    "group",
    "file_name",
    "sha256",
    "byte_size",
    "page_count",
    "key_fields",
    "units",
    "reading_order",
    "regions",
    "truth_chars",
)

#: 中文字体（reportlab 内置 CID 字体，无需外部字体文件）。
_CJK_FONT = "STSong-Light"

#: 关键字段模板（每份样本从中取若干个，值带样本序号）。
_KEY_FIELD_TEMPLATES = (
    ("合同编号", "HT-2025-{seq:04d}"),
    ("供应商", "中远供应链"),
    ("材料", "冷轧钢板"),
    ("逾期扣款比例", "0.3%"),
    ("预付款比例", "30%"),
    ("交付日期", "2025-06-{day:02d}"),
)

#: 单位（manifest 单列，便于核对「单位差异必须计入 CER」）。
_UNITS = ("元", "吨", "%", "天")


@dataclass(frozen=True)
class SampleBuild:
    """一次样本集构建的产物。"""

    files: list[Path]
    manifestPath: Path
    rows: list[dict[str, str]]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _pageImage(text: str, width: int, height: int) -> bytes:
    """把一段文字渲染成 PNG（模拟扫描页/扫描批注）。"""

    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    draw.text((12, 16), text, fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _buildTextPdf(sampleId: str, seq: int, pageCount: int) -> tuple[bytes, list[str]]:
    """纯文字层 PDF（含页眉页脚），返回（字节, 每页真值文本）。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont(_CJK_FONT))
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    truth: list[str] = []
    for pageNo in range(1, pageCount + 1):
        header = f"第 {pageNo} 页 / 共 {pageCount} 页"
        body = f"样本 {sampleId} 正文第 {pageNo} 页 合同编号 HT-2025-{seq:04d} 金额 {seq * 100} 元"
        pdf.setFont(_CJK_FONT, 9)
        pdf.drawString(72, 800, header)
        pdf.setFont(_CJK_FONT, 14)
        pdf.drawString(72, 700, body)
        pdf.setFont(_CJK_FONT, 9)
        pdf.drawString(72, 60, f"机密 L1 {sampleId}")
        pdf.showPage()
        truth.append(f"{header} {body} 机密 L1 {sampleId}")
    pdf.save()
    return buffer.getvalue(), truth


def _buildScanPdf(sampleId: str, seq: int, pageCount: int) -> tuple[bytes, list[str]]:
    """纯扫描 PDF（整页图片，**无文字层**）。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    truth: list[str] = []
    for pageNo in range(1, pageCount + 1):
        text = f"SCAN {sampleId} P{pageNo} AMOUNT {seq * 10 + pageNo} YUAN"
        pngBytes = _pageImage(text, 1000, 1400)
        pdf.drawImage(
            ImageReader(io.BytesIO(pngBytes)), 0, 0, width=A4[0], height=A4[1]
        )
        pdf.showPage()
        truth.append(text)
    pdf.save()
    return buffer.getvalue(), truth


def _buildMixedPdf(
    sampleId: str, seq: int, pageCount: int
) -> tuple[bytes, list[str], list[str]]:
    """混排 PDF：文字层 + 内嵌扫描批注（**本包核心场景**）。

    Returns:
        ``(字节, 每页真值文本, 区域内文字)``。
    """

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont(_CJK_FONT))
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    truth: list[str] = []
    regionTexts: list[str] = []
    for pageNo in range(1, pageCount + 1):
        body = f"样本 {sampleId} 第 {pageNo} 页 正文 合同编号 HT-2025-{seq:04d}"
        annotation = f"ANNOT {sampleId} P{pageNo} {seq * 7 + pageNo}"
        pdf.setFont(_CJK_FONT, 14)
        pdf.drawString(72, 700, body)
        pngBytes = _pageImage(annotation, 700, 160)
        pdf.drawImage(
            ImageReader(io.BytesIO(pngBytes)), 72, 300, width=250, height=57
        )
        pdf.showPage()
        truth.append(f"{body} {annotation}")
        regionTexts.append(annotation)
    pdf.save()
    return buffer.getvalue(), truth, regionTexts


def _buildTablePdf(sampleId: str, seq: int) -> tuple[bytes, list[str]]:
    """跨页表格 PDF（每页重复表头 ⇒ 续表）。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont(_CJK_FONT))
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    truth: list[str] = []
    header = "序号 | 项目 | 金额（元）"
    for pageNo in (1, 2):
        pdf.setFont(_CJK_FONT, 12)
        pdf.drawString(72, 760, f"样本 {sampleId} 附件 {pageNo}")
        pdf.setFont(_CJK_FONT, 11)
        pdf.drawString(72, 720, header)
        row = f"{pageNo} | 货款 | {seq * 100 + pageNo * 10} 元"
        pdf.drawString(72, 700, row)
        pdf.showPage()
        truth.append(f"附件 {pageNo} {header} {row}")
    pdf.save()
    return buffer.getvalue(), truth


def _buildDrawingPdf(sampleId: str, seq: int) -> tuple[bytes, list[str]]:
    """图纸批注 PDF：矢量图形 + 批注文字。"""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont(_CJK_FONT))
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    pdf.setFont(_CJK_FONT, 14)
    pdf.drawString(72, 700, f"样本 {sampleId} 图纸 A-01")
    pdf.rect(120, 300, 300, 250)
    pdf.line(120, 420, 420, 420)
    annotation = f"批注 {sampleId} 尺寸 1000 吨"
    pdf.setFont(_CJK_FONT, 11)
    pdf.drawString(130, 330, annotation)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue(), [f"图纸 A-01 {annotation}"]


def _rotatePdf(pdfBytes: bytes, degrees: int) -> bytes:
    """给 PDF 加 ``/Rotate``（覆盖 90 度旋转样本）。"""

    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(pdfBytes))
    for page in reader.pages:
        page.rotate(degrees)
    writer = pypdf.PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _keyFields(seq: int) -> tuple[str, str]:
    """取 3 个关键字段 ⇒ （``字段=值`` 串, 单位串）。"""

    chosen = random.Random(seq).sample(_KEY_FIELD_TEMPLATES, 3)
    fields = "|".join(
        f"{name}={template.format(seq=seq, day=(seq % 28) + 1)}"
        for name, template in chosen
    )
    units = "|".join(random.Random(seq + 7).sample(_UNITS, 2))
    return fields, units


def buildRegionCorpus(outDir: Path, seed: int = 42) -> SampleBuild:
    """构建 30 份样本 + manifest.csv，返回产物清单。"""

    outDir = Path(outDir)
    corpusDir = outDir / "pdf_region_corpus"
    corpusDir.mkdir(parents=True, exist_ok=True)

    files: list[Path] = []
    rows: list[dict[str, str]] = []
    pageTruth: dict[str, list[str]] = {}
    seq = 0
    for group in GROUP_NAMES:
        for index in range(1, SAMPLES_PER_GROUP + 1):
            seq += 1
            sampleId = f"P003-{group}-{index:02d}"
            pageCount = 1 + (seq % 3)
            regions: list[str] = []
            if group == "text":
                data, truth = _buildTextPdf(sampleId, seq, pageCount)
            elif group == "scan":
                data, truth = _buildScanPdf(sampleId, seq, pageCount)
            elif group == "mixed":
                data, truth, regionTexts = _buildMixedPdf(sampleId, seq, pageCount)
                regions = [f"{text}@{pageNo}" for pageNo, text in enumerate(regionTexts, 1)]
            elif group == "table":
                data, truth = _buildTablePdf(sampleId, seq)
                pageCount = 2
            else:
                data, truth = _buildDrawingPdf(sampleId, seq)
                pageCount = 1

            # 每组的第 3 份加 90° 旋转 ⇒ 覆盖旋转场景（任务书 T01 要求）。
            rotation = 0
            if index == 3:
                data = _rotatePdf(data, 90)
                rotation = 90

            fileName = f"{sampleId}.pdf"
            path = corpusDir / fileName
            path.write_bytes(data)
            files.append(path)

            keyFields, units = _keyFields(seq)
            truthChars = sum(len(text) for text in truth)
            pageTruth[sampleId] = truth
            rows.append(
                {
                    "sample_id": sampleId,
                    "group": group,
                    "file_name": fileName,
                    "sha256": _sha256(data),
                    "byte_size": str(len(data)),
                    "page_count": str(pageCount),
                    "key_fields": keyFields,
                    "units": units,
                    "reading_order": "|".join(
                        f"{pageNo}:{pageNo}" for pageNo in range(1, pageCount + 1)
                    ),
                    "regions": "|".join(regions),
                    "truth_chars": str(truthChars),
                }
            )

    manifestPath = corpusDir / "manifest.csv"
    with manifestPath.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(MANIFEST_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    truthPath = corpusDir / "truth.json"
    truthPath.write_text(
        json.dumps(
            {
                "version": 1,
                "seed": seed,
                "samples": rows,
                # 逐页真值（CER 的逐页分子/分母来源；manifest 只留汇总）
                "pageTruth": pageTruth,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return SampleBuild(files=files, manifestPath=manifestPath, rows=rows)


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="构建 P0-03 区域路由样本集")
    parser.add_argument("--out", default="scripts/eval", help="输出根目录")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    build = buildRegionCorpus(Path(args.out), seed=args.seed)
    print(f"样本 {len(build.files)} 份，manifest：{build.manifestPath}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
