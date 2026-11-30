"""栅格化对决语料（批 2b-i Task 5）：从 A5 文字层语料重建图片型 PDF。

从 ``build_corpus.py`` 拆出（原文件超 800 行治理上限）。对外入口
``buildRasterCorpus``：12 篇清洁文档 + 4 篇诊断（水印 / 72DPI / 200DPI），
golden 页号与锚点从 A5 ``golden.json`` 按 ``sourceDocumentId`` 逐字继承。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from reportlab.lib.pagesizes import A4

from scripts.eval.corpus_types import CorpusBuild

# --- 栅格化对决语料（批 2b-i Task 5）---------------------------------------
#: 主对决用 150DPI：与 sidecar 默认 PARSE_DPI 对齐（规范要求栅格输入测 150/200 两档）。
RASTER_DPI = 150
#: 200DPI 探针（仅诊断，不进检索语料，避免同内容重复文档污染指标）。
RASTER_PROBE_DPI = 200
#: 低 DPI 噪声挑战。
RASTER_NOISE_LOW_DPI = 72
#: 栅格语料目录名（与 A5 原始 corpus 并列存放）。
RASTER_CORPUS_DIRNAME = "corpus_raster"
#: 清洁对决文档：12 篇（合同 1-10 + 制度 1-2）。
RASTER_CLEAN_CONTRACT_IDS = tuple(f"DOC-EVAL-{idx:03d}" for idx in range(1, 11))
RASTER_CLEAN_POLICY_IDS = ("DOC-EVAL-015", "DOC-EVAL-016")
#: 噪声挑战来源（只测质量，不进检索用例/分母）。
RASTER_NOISE_SOURCES = (
    ("DOC-EVAL-011", "watermark"),
    ("DOC-EVAL-012", "dpi72"),
    ("DOC-EVAL-017", "watermark_dpi72"),
)
#: 200DPI 探针来源。
RASTER_PROBE_SOURCE = "DOC-EVAL-002"


def _loadGolden(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise RuntimeError(f"读取 golden 失败: {path}: {e}") from e


def _requirePdftoppm() -> None:
    if shutil.which("pdftoppm") is None:
        raise RuntimeError(
            "未找到 pdftoppm（poppler）：栅格化对决语料需要 poppler-utils。"
            "macOS: brew install poppler；Debian/Ubuntu: apt-get install poppler-utils"
        )


def _pageNumberFromPng(path: Path) -> int:
    """``prefix-12.png`` → 12（pdftoppm 的 1-based 页号后缀）。"""

    return int(path.stem.rsplit("-", 1)[-1])


def _renderPdfToPngs(srcPath: Path, dpi: int, workDir: Path, prefix: str) -> list[Path]:
    """用 pdftoppm 把 PDF 逐页渲染成 PNG（页号升序），确定性由 poppler 保证。"""

    _requirePdftoppm()
    completed = subprocess.run(
        ["pdftoppm", "-r", str(dpi), "-png", str(srcPath), str(workDir / prefix)],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"pdftoppm 失败（{srcPath.name}, {dpi}DPI）: {completed.stderr.strip()}"
        )
    pages = sorted(workDir.glob(f"{prefix}-*.png"), key=_pageNumberFromPng)
    if not pages:
        raise RuntimeError(f"pdftoppm 未产出页面：{srcPath} @ {dpi}DPI")
    return pages


def _imagesToPdf(imagePaths: list[Path], outPath: Path) -> None:
    """PNG 逐页铺满 A4 重建**无文字层** PDF（栅格化后文字层被抹除）。"""

    from reportlab.pdfgen import canvas

    pdf = canvas.Canvas(str(outPath), pagesize=A4)
    for imagePath in imagePaths:
        pdf.drawImage(str(imagePath), 0, 0, width=A4[0], height=A4[1])
        pdf.showPage()
    pdf.save()


def _watermarkPng(srcPath: Path, outPath: Path, text: str = "INTERNAL COPY") -> None:
    """叠加半透明水印文字（确定性：位置/字号只由图片尺寸推导）。"""

    from PIL import Image, ImageDraw, ImageFont

    image = Image.open(srcPath).convert("RGB")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    fontSize = max(24, image.width // 18)
    try:
        font = ImageFont.load_default(size=fontSize)
    except TypeError:  # pragma: no cover —— 老版本 Pillow 没有 size 参数
        font = ImageFont.load_default()
    fill = (96, 96, 96, 80)
    step = max(120, image.height // 6)
    for y in range(step // 2, image.height, step):
        draw.text((image.width // 10, y), text, font=font, fill=fill)
    combined = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    combined.save(outPath, format="PNG")


def _rasterizeOne(
    srcPath: Path,
    outPath: Path,
    *,
    dpi: int,
    watermark: bool,
    workDir: Path,
) -> int:
    """单篇 PDF → 无文字层栅格 PDF；返回页数。"""

    prefix = f"src_{outPath.stem}"
    images = _renderPdfToPngs(srcPath, dpi, workDir, prefix)
    if watermark:
        for image in images:
            watermarked = workDir / f"{image.stem}_wm.png"
            _watermarkPng(image, watermarked)
            image.unlink()
            watermarked.rename(image)
    _imagesToPdf(images, outPath)
    return len(images)


def _rasterId(index: int) -> str:
    return f"DOC-EVAL-RAS-{index:03d}"


def _caseForRaster(case: dict, sourceToRaster: dict[str, str], cleanSourceIds: set[str]) -> dict | None:
    """把 A5 用例映射到栅格文档编号；引用了非清洁源的用例跳过。"""

    expected = case.get("expectedDocuments") or []
    if case.get("negative"):
        return {
            "id": case["id"],
            "type": case.get("type", "negative"),
            "question": case["question"],
            "expectedDocuments": [],
            "expectedPages": [],
            "expectedParagraphs": [],
            "locatorAnchors": [],
            "negative": True,
            "rasterInherited": True,
        }
    if not expected or any(docId not in cleanSourceIds for docId in expected):
        return None
    return {
        "id": case["id"],
        "type": case["type"],
        "question": case["question"],
        "expectedDocuments": [sourceToRaster[docId] for docId in expected],
        "expectedPages": list(case.get("expectedPages") or []),
        "expectedParagraphs": list(case.get("expectedParagraphs") or []),
        "locatorAnchors": list(case.get("locatorAnchors") or []),
        "negative": False,
        "securityLevel": case.get("securityLevel"),
        "sourceDocuments": list(expected),
        "rasterInherited": True,
    }


def buildRasterCorpus(
    outDir: Path,
    *,
    dpi: int = RASTER_DPI,
    seed: int = 42,
) -> CorpusBuild:
    """基于已提交的 A5 语料生成栅格化对决语料 + ``golden-raster.json``。

    - 12 篇清洁文档（合同 1-10 + 制度 1-2）栅格化为无文字层 PDF；
      golden 用例按 ``sourceDocuments`` 映射，页号/锚点**原样继承**。
    - 3 篇噪声挑战 + 1 篇 200DPI 探针只进 ``diagnostics``，**不进检索语料**：
      同内容重复文档会污染 hit@3，且噪声篇幅不应改变检索用例分母。
    """

    outDir = Path(outDir)
    goldenPath = outDir / "golden.json"
    sourceCorpus = outDir / "corpus"
    if not goldenPath.is_file():
        raise RuntimeError(f"缺少 A5 golden：{goldenPath}（先跑不带 --rasterize 的生成）")
    sourceGolden = _loadGolden(goldenPath)
    documentsById = {doc["id"]: doc for doc in sourceGolden["documents"]}

    cleanIds = [*RASTER_CLEAN_CONTRACT_IDS, *RASTER_CLEAN_POLICY_IDS]
    missing = [docId for docId in cleanIds if docId not in documentsById]
    if missing:
        raise RuntimeError(f"栅格源文档在 golden 中不存在：{missing}")

    rasterDir = outDir / RASTER_CORPUS_DIRNAME
    rasterDir.mkdir(parents=True, exist_ok=True)
    for stale in rasterDir.glob("raster_*.pdf"):
        stale.unlink()
    for stale in rasterDir.glob("diag_*.pdf"):
        stale.unlink()

    documents: list[dict] = []
    files: list[Path] = []
    sourceToRaster: dict[str, str] = {}
    with tempfile.TemporaryDirectory(dir=outDir, prefix=".raster-work-") as workRoot:
        workDir = Path(workRoot)
        for index, sourceId in enumerate(cleanIds, start=1):
            sourceDoc = documentsById[sourceId]
            srcPath = sourceCorpus / sourceDoc["filename"]
            if not srcPath.is_file():
                raise RuntimeError(f"缺少栅格源文件：{srcPath}")
            rasterId = _rasterId(index)
            outPath = rasterDir / f"raster_{srcPath.stem}.pdf"
            pageCount = _rasterizeOne(
                srcPath, outPath, dpi=dpi, watermark=False, workDir=workDir
            )
            sourceToRaster[sourceId] = rasterId
            files.append(outPath)
            documents.append(
                {
                    "id": rasterId,
                    "filename": outPath.name,
                    "type": sourceDoc["type"],
                    "title": sourceDoc["title"],
                    "securityLevel": sourceDoc.get("securityLevel", "L1"),
                    "sourceDocumentId": sourceId,
                    "sourceFilename": sourceDoc["filename"],
                    "pageCount": pageCount,
                    "rasterDpi": dpi,
                }
            )

    cleanSourceIds = set(sourceToRaster)
    cases = [
        mapped
        for case in sourceGolden["cases"]
        if (mapped := _caseForRaster(case, sourceToRaster, cleanSourceIds)) is not None
    ]
    if not cases:
        raise RuntimeError("栅格语料未继承到任何用例，检查 A5 golden 与清洁文档选择")

    diagnostics: list[dict] = []
    diagFiles: list[Path] = []
    with tempfile.TemporaryDirectory(dir=outDir, prefix=".raster-diag-") as workRoot:
        workDir = Path(workRoot)
        for index, (sourceId, variant) in enumerate(RASTER_NOISE_SOURCES, start=1):
            if sourceId not in documentsById:
                raise RuntimeError(f"噪声源文档在 golden 中不存在：{sourceId}")
            sourceDoc = documentsById[sourceId]
            srcPath = sourceCorpus / sourceDoc["filename"]
            if not srcPath.is_file():
                raise RuntimeError(f"缺少噪声源文件：{srcPath}")
            noiseDpi = RASTER_NOISE_LOW_DPI if "dpi72" in variant else dpi
            watermark = "watermark" in variant
            outPath = rasterDir / f"diag_{srcPath.stem}_{variant}.pdf"
            pageCount = _rasterizeOne(
                srcPath, outPath, dpi=noiseDpi, watermark=watermark, workDir=workDir
            )
            diagFiles.append(outPath)
            diagnostics.append(
                {
                    "id": f"DOC-EVAL-RAS-D{index:02d}",
                    "filename": outPath.name,
                    "type": sourceDoc["type"],
                    "sourceDocumentId": sourceId,
                    "sourceFilename": sourceDoc["filename"],
                    "variant": variant,
                    "rasterDpi": noiseDpi,
                    "watermark": watermark,
                    "pageCount": pageCount,
                }
            )

        probeSource = documentsById.get(RASTER_PROBE_SOURCE)
        if probeSource is None:
            raise RuntimeError(f"200DPI 探针源文档在 golden 中不存在：{RASTER_PROBE_SOURCE}")
        probeSrc = sourceCorpus / probeSource["filename"]
        if not probeSrc.is_file():
            raise RuntimeError(f"缺少 200DPI 探针源文件：{probeSrc}")
        probePath = rasterDir / f"diag_{probeSrc.stem}_dpi{RASTER_PROBE_DPI}.pdf"
        probePageCount = _rasterizeOne(
            probeSrc,
            probePath,
            dpi=RASTER_PROBE_DPI,
            watermark=False,
            workDir=workDir,
        )
        diagFiles.append(probePath)
        diagnostics.append(
            {
                "id": "DOC-EVAL-RAS-D99",
                "filename": probePath.name,
                "type": probeSource["type"],
                "sourceDocumentId": RASTER_PROBE_SOURCE,
                "sourceFilename": probeSource["filename"],
                "variant": f"dpi{RASTER_PROBE_DPI}",
                "rasterDpi": RASTER_PROBE_DPI,
                "watermark": False,
                "pageCount": probePageCount,
            }
        )

    golden = {
        "version": 1,
        "seed": seed,
        "sourceGolden": "golden.json",
        "rasterDpi": dpi,
        "documents": documents,
        "cases": cases,
        "diagnostics": diagnostics,
    }
    goldenPathRaster = outDir / "golden-raster.json"
    goldenPathRaster.write_text(
        json.dumps(golden, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return CorpusBuild(files=[*files, *diagFiles], golden=golden)
