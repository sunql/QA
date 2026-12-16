"""P0-03 区域路由样本集构建（V1.3 C01 · T01/T02–T04）：30 份样本 + manifest.csv。

**样本分组（任务书五组）**

| 组 | 份数 | 内容 | 对应验收 |
|---|---|---|---|
| ``text`` | 6 | 纯文字层（含页眉/页脚） | C01 |
| ``scan`` | 6 | 整页光栅图（无文字层） | C06 / 清晰扫描 CER |
| ``mixed`` | 6 | 原生正文 + 内嵌**光栅批注**（混排） | C02 / X01 / X02 |
| ``table`` | 6 | **跨页表**（重复表头）+ 相邻异表 + 跨列合并 | C05 / V13-03 |
| ``drawing`` | 6 | 矢量图形 + **光栅批注** | C03 / X01 |

具体构造在 :mod:`scripts.eval.pdf_region_samples`；真值模型在
:mod:`scripts.eval.pdf_region_truth`。

**可复现**：固定种子 + 固定布局 + reportlab ``invariant=1`` ⇒ 字节与哈希稳定
（manifest 记录 sha256）。

**真值口径（manifest.csv 列）**
- ``page_count``：总页数；
- ``key_fields`` / ``units``：关键字段与单位（核对「单位差异必须计入 CER」）；
- ``reading_order``：阅读顺序；
- ``truth_chars``：真值字符数（CER 分母，= 逐页 ``flatText`` 长度之和）；
- ``cell_count`` / ``region_count``：**结构真值**规模（表格单元格数 / 图片
  区域数）⇒ T05/T07 的结构核对有分母；
- ``corpus_kind``：``synthetic``（构造真值）或 ``business``（人工标注真值）⇒
  报告里**分开汇总**，合成件不得当业务准确率。

⚠️ 合成样本的真值是**构造出来的**（不是人工标注的真实业务值）⇒ 用于
**回归与口径自证**，不可当作业务准确性证据。
"""

from __future__ import annotations

import csv
import hashlib
import random
from dataclasses import dataclass
from pathlib import Path

from scripts.eval.pdf_region_samples import (
    buildDrawingSample,
    buildMixedSample,
    buildScanSample,
    buildTableSample,
    buildTextSample,
)
from scripts.eval.pdf_region_truth import TruthBundle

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
    "cell_count",
    "region_count",
    "corpus_kind",
)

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


def _rotatePdf(pdfBytes: bytes, degrees: int) -> bytes:
    """给 PDF 加 ``/Rotate``（覆盖 90 度旋转样本）。"""

    import io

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


def _buildGroupSample(group: str, sampleId: str, seq: int) -> object:
    """按分组构造一份样本 ⇒ ``BuiltSample``（字节 + 逐页真值）。"""

    if group == "text":
        return buildTextSample(sampleId, seq, 1 + (seq % 3))
    if group == "scan":
        return buildScanSample(sampleId, seq, 1 + (seq % 3))
    if group == "mixed":
        return buildMixedSample(sampleId, seq, 1 + (seq % 3))
    if group == "table":
        return buildTableSample(sampleId, seq)
    return buildDrawingSample(sampleId, seq)


def buildRegionCorpus(outDir: Path, seed: int = 42) -> SampleBuild:
    """构建 30 份样本 + manifest.csv + truth.json，返回产物清单。"""

    outDir = Path(outDir)
    corpusDir = outDir / "pdf_region_corpus"
    corpusDir.mkdir(parents=True, exist_ok=True)

    files: list[Path] = []
    rows: list[dict[str, str]] = []
    bundle = TruthBundle(version=2, seed=seed, corpusKind="synthetic")
    seq = 0
    for group in GROUP_NAMES:
        for index in range(1, SAMPLES_PER_GROUP + 1):
            seq += 1
            sampleId = f"P003-{group}-{index:02d}"
            built = _buildGroupSample(group, sampleId, seq)
            data = built.pdfBytes
            pageCount = len(built.pages)

            # 每组的第 3 份加 90° 旋转 ⇒ 覆盖旋转场景（任务书 T01 要求）。
            if index == 3:
                data = _rotatePdf(data, 90)

            fileName = f"{sampleId}.pdf"
            path = corpusDir / fileName
            path.write_bytes(data)
            files.append(path)

            keyFields, units = _keyFields(seq)
            truthChars = sum(len(page.flatText()) for page in built.pages)
            bundle.pageTruth[sampleId] = list(built.pages)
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
                    "regions": "|".join(
                        f"{region.text}@{pageNo}"
                        for pageNo, page in enumerate(bundle.pageTruth[sampleId], 1)
                        for region in page.regions
                    ),
                    "truth_chars": str(truthChars),
                    "cell_count": str(
                        sum(
                            len(table.rows) * max(len(table.header), 1)
                            for page in bundle.pageTruth[sampleId]
                            for table in page.tables
                        )
                    ),
                    "region_count": str(
                        sum(len(page.regions) for page in bundle.pageTruth[sampleId])
                    ),
                    "corpus_kind": "synthetic",
                }
            )

    manifestPath = corpusDir / "manifest.csv"
    with manifestPath.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(MANIFEST_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    bundle.samples = rows
    bundle.writeTo(corpusDir / "truth.json")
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
