"""PDF 区域路由（P0-03.T03/T04）：页内「哪段走 OCR、哪段走文本抽取」。

**为什么需要这个模块（现状缺口）**
批 2b-i 的逐页路由是**页级**的：有文字层的页整页走文字抽取，无文字层的页整页送
引擎 OCR。**混排页**（原生文字 + 内嵌扫描批注/图章）因此丢掉图片里的文字 ——
图片区域既不在文字层里、也没进引擎 ⇒ 关键值（如批注编号、金额）整体消失。

本模块把路由粒度降到**区域级**：

1. :func:`detectPageRegions` 用 pdfplumber 逐页量出
   - 原生文字覆盖框（words 的 bbox）；
   - 图片框（``page.images``，含扫描批注）；
   - 每个图片框被原生文字覆盖的比例 ⇒ 区分「已有 OCR 层」与「缺失区域」。
2. :func:`mergeOverlappingRegions` 把互相重叠的图片框并成一个（避免同一片内容
   被 OCR 两次）。
3. :func:`mapEngineBboxToPage` 把引擎在**裁剪页**上给的归一化 bbox 逆变换回
   **原页**归一化 bbox（裁剪 + 缩放两段逆变换；旋转由 ``pdf_region_crop``
   在裁剪前烘焙进内容，见该模块）。
4. :func:`isDuplicateOfNativeText` 实现 T04 的**联合判据**：坐标重叠 **且**
   标准化文本相似 ⇒ 判为重复（保留原生文字块，丢掉 OCR 副本）；只在坐标上
   重叠但文本不同 ⇒ **不删**（异区同值/冲突值必须都留下）。

**坐标约定（与全仓一致）**
所有 bbox 都是**归一化 0..1、左上原点**（与 sidecar ``normalizeBbox``、
``document_boilerplate`` 的页眉页脚判定同口径）。plumber 的 ``top``/``bottom``
是「距页顶」，换算成归一化即 ``top / page.height``。

**纯函数、无 I/O 副作用**：除 :func:`detectPageRegions` 读 PDF 字节外，全部是
纯计算 ⇒ 可直接单测。
"""

from __future__ import annotations

import difflib
import unicodedata
from dataclasses import dataclass

#: 图片框内原生文字覆盖率 **达到** 该值 ⇒ 判定「该区域已有 OCR 层」，不再 OCR。
#: 取 0.2：扫描件常见的 OCR 层只覆盖图片的一小部分也能识别，但覆盖率太低时
#: （例如 3% 的页眉文字恰好压在图上）不应误判为「已有 OCR 层」。
TEXT_COVERAGE_THRESHOLD = 0.2

#: 图片框面积占页面积 **低于** 该值 ⇒ 视为装饰（logo/分隔线），不 OCR。
MIN_REGION_AREA_RATIO = 0.005

#: T04 联合判据：区域被原生文字覆盖的面积比例阈值（坐标重叠）。
DUP_OVERLAP_THRESHOLD = 0.5

#: T04 联合判据：标准化文本相似度阈值。
DUP_SIMILARITY_THRESHOLD = 0.8


@dataclass(frozen=True)
class RegionBox:
    """归一化区域框（0..1，左上原点，x 向右、y 向下）。"""

    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)

    @property
    def area(self) -> float:
        return self.width * self.height

    def intersectionArea(self, other: "RegionBox") -> float:
        """与另一框的重叠面积（归一化单位）。"""

        dx = min(self.x1, other.x1) - max(self.x0, other.x0)
        dy = min(self.y1, other.y1) - max(self.y0, other.y0)
        if dx <= 0 or dy <= 0:
            return 0.0
        return dx * dy

    def asTuple(self) -> tuple[float, float, float, float]:
        return (self.x0, self.y0, self.x1, self.y1)


@dataclass(frozen=True)
class WordEvidence:
    """原生文字的一个词及其位置（用于 T04 联合判据）。"""

    text: str
    box: RegionBox


@dataclass(frozen=True)
class PageRegionReport:
    """单页的版面量测结果。

    - ``hasNativeText``：该页有原生文字层（⇒ 该页走文字抽取，不整页送 OCR）。
    - ``isBlank``：既无原生文字也无图片 ⇒ 真正的空白页。
    - ``textBoxes``：原生文字覆盖框。
    - ``imageBoxes``：全部图片框。
    - ``ocrRegions``：**缺文字**的图片框（需要 OCR）；已有 OCR 层的被排除。
    - ``nativeWords``：原生词 + 位置（T04 判据用）。
    """

    pageNo: int
    pageWidth: float
    pageHeight: float
    hasNativeText: bool
    isBlank: bool
    textBoxes: tuple[RegionBox, ...]
    imageBoxes: tuple[RegionBox, ...]
    ocrRegions: tuple[RegionBox, ...]
    nativeWords: tuple[WordEvidence, ...]


def _normalizedBox(
    x0: float, top: float, x1: float, bottom: float, width: float, height: float
) -> RegionBox | None:
    """plumber 的像素坐标 → 归一化框；退化尺寸（0 宽/高）⇒ ``None``。"""

    if width <= 0 or height <= 0:
        return None
    return RegionBox(
        x0=min(x0, x1) / width,
        y0=min(top, bottom) / height,
        x1=max(x0, x1) / width,
        y1=max(top, bottom) / height,
    )


def _coveredRatio(region: RegionBox, textBoxes: tuple[RegionBox, ...]) -> float:
    """区域被原生文字框覆盖的面积比例（上限 1）。"""

    if region.area <= 0:
        return 0.0
    covered = sum(region.intersectionArea(box) for box in textBoxes)
    return min(1.0, covered / region.area)


def _mergeTwo(a: RegionBox, b: RegionBox) -> RegionBox:
    """两个框的并集（矩形并集的外接框）。"""

    return RegionBox(
        x0=min(a.x0, b.x0),
        y0=min(a.y0, b.y0),
        x1=max(a.x1, b.x1),
        y1=max(a.y1, b.y1),
    )


def mergeOverlappingRegions(regions: list[RegionBox]) -> tuple[RegionBox, ...]:
    """合并互相重叠（交集面积 > 0）的区域框。

    同一片内容被多个图片框盖住时（嵌套框、相邻图章）不 OCR 两次 —— 合并成一个
    外接框即可。**不修改入参**（返回新元组）。
    """

    if not regions:
        return ()
    ordered = sorted(regions, key=lambda box: (box.y0, box.x0))
    merged: list[RegionBox] = []
    for box in ordered:
        if merged and merged[-1].intersectionArea(box) > 0:
            merged[-1] = _mergeTwo(merged[-1], box)
            continue
        merged.append(box)
    return tuple(merged)


def detectPageRegions(pdfBytes: bytes) -> dict[int, PageRegionReport]:
    """逐页量测版面：文字覆盖 / 图片框 / 空白页 / 缺文字区域。

    只读 PDF 字节，不写任何东西。**PDF 不可读 ⇒ 抛异常**（调用方决定降级）。
    """

    import io

    import pdfplumber

    reports: dict[int, PageRegionReport] = {}
    with pdfplumber.open(io.BytesIO(pdfBytes)) as pdf:
        for pageNo, page in enumerate(pdf.pages, start=1):
            width = float(page.width)
            height = float(page.height)
            words = page.extract_words() or []
            textBoxes: list[RegionBox] = []
            nativeWords: list[WordEvidence] = []
            for word in words:
                box = _normalizedBox(
                    float(word["x0"]),
                    float(word["top"]),
                    float(word["x1"]),
                    float(word["bottom"]),
                    width,
                    height,
                )
                if box is None:
                    continue
                textBoxes.append(box)
                nativeWords.append(WordEvidence(text=str(word.get("text") or ""), box=box))

            imageBoxes: list[RegionBox] = []
            for image in page.images or []:
                box = _normalizedBox(
                    float(image["x0"]),
                    float(image["top"]),
                    float(image["x1"]),
                    float(image["bottom"]),
                    width,
                    height,
                )
                if box is None:
                    continue
                imageBoxes.append(box)

            hasNativeText = any(word.text.strip() for word in nativeWords)
            mergedImages = mergeOverlappingRegions(imageBoxes)
            ocrRegions = tuple(
                box
                for box in mergedImages
                if box.area >= MIN_REGION_AREA_RATIO
                and _coveredRatio(box, tuple(textBoxes)) < TEXT_COVERAGE_THRESHOLD
            )
            reports[pageNo] = PageRegionReport(
                pageNo=pageNo,
                pageWidth=width,
                pageHeight=height,
                hasNativeText=hasNativeText,
                isBlank=not hasNativeText and not mergedImages,
                textBoxes=tuple(textBoxes),
                imageBoxes=mergedImages,
                ocrRegions=ocrRegions,
                nativeWords=tuple(nativeWords),
            )
    return reports


def mapEngineBboxToPage(
    engineBox: tuple[float, float, float, float] | list[float],
    region: RegionBox,
) -> RegionBox:
    """引擎在**裁剪页**上给的归一化 bbox → **原页**归一化 bbox。

    引擎 bbox 是相对裁剪页的 0..1（左上原点）。裁剪页是原页区域的一个子矩形，
    于是原页坐标 = 区域起点 + 引擎坐标 × 区域尺寸（两段逆变换：裁剪 + 缩放）。
    旋转在裁剪前已烘焙进页面内容（``pdf_region_crop``），故此处无需再旋转。
    """

    if len(engineBox) != 4:
        raise ValueError(f"engine bbox must have 4 elements, got {len(engineBox)}")
    ex0, ey0, ex1, ey1 = (float(value) for value in engineBox)
    return RegionBox(
        x0=region.x0 + ex0 * region.width,
        y0=region.y0 + ey0 * region.height,
        x1=region.x0 + ex1 * region.width,
        y1=region.y0 + ey1 * region.height,
    )


def normalizeTextForCompare(text: str) -> str:
    """比较用文本归一：NFKC（全/半角统一）+ 去所有空白 + casefold。

    **不消除小数点、符号、单位差异** —— T07 的 CER 口径要求这类差异计入错误，
    这里只抹掉排版噪声（换行/空格/全半角）。
    """

    folded = unicodedata.normalize("NFKC", str(text)).casefold()
    return "".join(folded.split())


def digitSignature(text: str) -> str:
    """文本里的**关键值签名**（按出现顺序的数字串）。

    数字承载合同金额/编号这类关键值。OCR 与原生文字只要数字不同，就是**冲突值**
    （T04「冲突值进入复核」）而不是重复 —— 哪怕整体文字相似度很高
    （「1000」与「2000」只差一位，字符相似度仍有 0.9）。
    """

    return "".join(char for char in normalizeTextForCompare(text) if char.isdigit())


def textSimilarity(left: str, right: str) -> float:
    """两段文本的相似度（0..1，``difflib`` 比值）。"""

    a = normalizeTextForCompare(left)
    b = normalizeTextForCompare(right)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def isDuplicateOfNativeText(
    regionText: str,
    regionBox: RegionBox,
    nativeWords: tuple[WordEvidence, ...],
    *,
    overlapThreshold: float = DUP_OVERLAP_THRESHOLD,
    similarityThreshold: float = DUP_SIMILARITY_THRESHOLD,
) -> bool:
    """T04 联合判据：区域 OCR 结果是否与原生文字重复。

    **坐标重叠** 且 **标准化文本相似** 且 **关键值一致** 才判重复：

    - 只重叠、文本不同 ⇒ 冲突值（两处金额不一致）⇒ **不删**，交给人工复核。
    - 文本相同但区域不同 ⇒ 异区同值 ⇒ **不删**（不同位置的同值是不同事实）。
    - 数字不同 ⇒ 即使字符相似度很高也是**冲突值** ⇒ **不删**
      （「1000」与「2000」字符相似度 0.9，但金额冲突，必须两处都保留）。

    命中重复时返回 ``True`` ⇒ 调用方丢掉 OCR 副本，保留原生文字块。
    """

    overlapping = [
        word for word in nativeWords if word.box.intersectionArea(regionBox) > 0
    ]
    if not overlapping:
        return False
    covered = sum(regionBox.intersectionArea(word.box) for word in overlapping)
    overlapRatio = min(1.0, covered / regionBox.area) if regionBox.area > 0 else 0.0
    if overlapRatio < overlapThreshold:
        return False
    nativeText = "".join(word.text for word in overlapping)
    if textSimilarity(regionText, nativeText) < similarityThreshold:
        return False
    # 关键值（数字）不同 ⇒ 冲突值，不是重复。
    return digitSignature(regionText) == digitSignature(nativeText)
