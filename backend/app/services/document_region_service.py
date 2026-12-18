"""PDF 区域解析编排（P0-03.T03/T04）：把「缺文字区域」送引擎 OCR 并并回块流。

**在既有逐页路由之上的增量**
批 2b-i 的 :func:`app.services.document_parser_routing.parsePdfRouted` 是**页级**
路由：有文字层的页整页走文字抽取，无文字层的页整页送引擎。**混排页**（原生
文字 + 内嵌扫描批注）的图片区域因此被整体丢弃。

本模块补上这一段，且**不改变既有页级路由的行为**：

1. :func:`detectRegionTargets` 用 pdfplumber 量出每页「缺文字的图片区域」
   （已有 OCR 层的区域被排除，见 :mod:`app.services.pdf_region_router`）。
2. :func:`ocrRegions` 把这些区域裁成一份多页 PDF，**一次**送 sidecar
   （引擎的页预算语义继续按页生效）。
3. :func:`mergeRegionBlocks` 把引擎块映射回**原页**坐标，再按 T04 联合判据
   去重（坐标重叠 + 文本相似 + 关键值一致 ⇒ 丢弃 OCR 副本，保留原生文字）。

**降级语义（与既有路由一致）**
- 引擎不可达 ⇒ 区域 OCR 整体放弃，**保留原生文字块**（不比整档降级更差：
  缺的是图片区域的可选增强，不是文档主体）。
- 单个区域失败 ⇒ 该区域无块，其余区域照常。
- 版面量测失败 ⇒ 不做区域 OCR（warning），其余流程不变。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.services.document_parser import TextBlock
from app.services.pdf_region_crop import buildRegionCropPdf
from app.services.pdf_region_router import (
    PageRegionReport,
    RegionBox,
    detectPageRegions,
    isDuplicateOfNativeText,
    mapEngineBboxToPage,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RegionTarget:
    """一个待 OCR 的区域目标（原页号 + 原页归一化框）。"""

    pageNo: int
    box: RegionBox


@dataclass(frozen=True)
class RegionOcrOutcome:
    """区域 OCR 的结果（成功/失败）。"""

    pageNo: int
    box: RegionBox
    blocks: tuple[TextBlock, ...] = ()
    error: str | None = None


@dataclass
class RegionOcrResult:
    """一次区域 OCR 批次的汇总。"""

    outcomes: list[RegionOcrOutcome] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    engineUsed: str | None = None

    @property
    def blocks(self) -> list[TextBlock]:
        return [block for outcome in self.outcomes for block in outcome.blocks]


def detectRegionTargets(
    pdfBytes: bytes,
    *,
    pageNumbers: list[int],
) -> tuple[list[RegionTarget], dict[int, PageRegionReport], list[str]]:
    """量测版面 ⇒ 待 OCR 区域目标。

    只对**指定页**求区域（省掉整份文档的 plumber 开销由调用方控制）。

    Returns:
        ``(目标列表, 逐页量测结果, 警告列表)``。量测失败 ⇒ 空目标 + 警告
        （调用方据此跳过区域 OCR，不影响原生文字抽取）。
    """

    try:
        reports = detectPageRegions(pdfBytes)
    except Exception as exc:  # noqa: BLE001 —— 量测失败只降级区域增强
        logger.warning("PDF 版面量测失败，跳过区域 OCR：%s", exc, exc_info=True)
        return [], {}, [f"region layout detection failed: {exc}"]

    targets: list[RegionTarget] = []
    for pageNo in pageNumbers:
        report = reports.get(pageNo)
        if report is None:
            continue
        for box in report.ocrRegions:
            targets.append(RegionTarget(pageNo=pageNo, box=box))
    return targets, reports, []


async def ocrRegions(
    pdfBytes: bytes,
    targets: list[RegionTarget],
    *,
    engineUrl: str,
    engineName: str,
    dpi: int,
    pageTimeoutS: float,
    docTimeoutS: float,
) -> RegionOcrResult:
    """把区域裁成一份多页 PDF，一次送引擎 OCR。

    引擎不可达 ⇒ 返回带 warning 的空结果（调用方保留原生文字块）。
    """

    from app.services import parse_engine_client

    if not targets:
        return RegionOcrResult()

    try:
        cropPdfBytes, boxes = buildRegionCropPdf(
            pdfBytes, [(target.pageNo, target.box) for target in targets]
        )
    except Exception as exc:  # noqa: BLE001 —— 裁剪失败只降级区域增强
        logger.warning("PDF 区域裁剪失败，跳过区域 OCR：%s", exc, exc_info=True)
        return RegionOcrResult(warnings=[f"region crop failed: {exc}"])

    try:
        engineResult = await parse_engine_client.parsePages(
            cropPdfBytes,
            list(range(1, len(boxes) + 1)),
            engineName,
            dpi,
            url=engineUrl,
            pageTimeoutS=pageTimeoutS,
            docTimeoutS=docTimeoutS,
        )
    except parse_engine_client.EngineUnavailableError as exc:
        logger.warning("parse-engine 不可达，跳过区域 OCR：%s", exc)
        return RegionOcrResult(
            warnings=[f"region ocr skipped: engine unavailable: {exc}"]
        )

    blocksByCropPage: dict[int, list[dict]] = {}
    for flat in engineResult.blocks:
        cropPage = flat.get("page")
        if not isinstance(cropPage, int):
            continue
        blocksByCropPage.setdefault(cropPage, []).append(flat)

    outcomes: list[RegionOcrOutcome] = []
    warnings = list(engineResult.warnings)
    for index, target in enumerate(targets):
        cropPage = index + 1
        flatBlocks = blocksByCropPage.get(cropPage, [])
        if not flatBlocks:
            outcomes.append(
                RegionOcrOutcome(
                    pageNo=target.pageNo,
                    box=target.box,
                    error="region produced no blocks",
                )
            )
            continue
        outcomes.append(
            RegionOcrOutcome(
                pageNo=target.pageNo,
                box=target.box,
                blocks=_blocksForRegion(flatBlocks, target, cropPage),
            )
        )
    return RegionOcrResult(
        outcomes=outcomes, warnings=warnings, engineUsed=engineResult.engine
    )


async def retryFailedRegions(
    pdfBytes: bytes,
    targets: list[RegionTarget],
    previous: RegionOcrResult,
    *,
    engineUrl: str,
    engineName: str,
    dpi: int,
    pageTimeoutS: float,
    docTimeoutS: float,
) -> RegionOcrResult:
    """只对**失败区域**再跑一次引擎（T06「单页失败按版本和区域重试」）。

    - 重试粒度是 **(页号, 区域框)**：只把 ``error`` 非空的区域重新送引擎；
    - **已成功的区域不重跑** ⇒ 成功块**不会重复**（也不会重复计费）；
    - **页级超时（V1.4 C01.03）**：每个失败区域**单独**一次引擎调用，重试
      预算 = **页级** ``pageTimeoutS``（不再沿用整档 ``docTimeoutS``）⇒
      单区域超时不拖垮其余区域的重试，也不会把整档预算耗在重试上；
    - 单区域调用不可达 ⇒ 该区域显式 ``error``（失败可见），**后续区域继续**
      （逐区域降级，不熔断整批重试）。

    「版本」维度由调用方（B01 / Worker）持有：重试发生在同一版本内，
    版本键在归档里登记为接线点。
    """

    failedTargets = [
        target
        for outcome, target in zip(previous.outcomes, targets, strict=False)
        if outcome.error
    ]
    if not failedTargets:
        return RegionOcrResult()

    outcomes: list[RegionOcrOutcome] = []
    warnings: list[str] = []
    engineUsed: str | None = None
    for target in failedTargets:
        retry = await ocrRegions(
            pdfBytes,
            [target],
            engineUrl=engineUrl,
            engineName=engineName,
            dpi=dpi,
            pageTimeoutS=pageTimeoutS,
            docTimeoutS=pageTimeoutS,
        )
        warnings.extend(retry.warnings)
        if retry.engineUsed:
            engineUsed = retry.engineUsed
        if retry.outcomes:
            outcomes.extend(retry.outcomes)
            continue
        # 单区域调用没有产出任何 outcome ⇒ 裁剪失败 / 引擎不可达等，
        # 该区域的失败必须**显式可见**（不得静默消失）。
        outcomes.append(
            RegionOcrOutcome(
                pageNo=target.pageNo,
                box=target.box,
                blocks=(),
                error=f"region retry skipped: {'; '.join(retry.warnings)}"
                if retry.warnings
                else "region retry produced no outcomes",
            )
        )
    # 重试结果按**失败区域**对齐（outcomes 顺序 = failedTargets 的顺序）。
    return RegionOcrResult(
        outcomes=outcomes, warnings=warnings, engineUsed=engineUsed
    )


def _blocksForRegion(
    flatBlocks: list[dict],
    target: RegionTarget,
    cropPage: int,
) -> tuple[TextBlock, ...]:
    """引擎块 ⇒ 原页块（bbox 逆变换回原页归一化坐标）。"""

    blocks: list[TextBlock] = []
    for offset, flat in enumerate(flatBlocks, start=1):
        text = str(flat.get("text") or "").strip()
        if not text:
            continue
        engineBox = flat.get("bbox")
        bbox = (
            mapEngineBboxToPage(engineBox, target.box)
            if isinstance(engineBox, (list, tuple)) and len(engineBox) == 4
            else None
        )
        blocks.append(
            TextBlock(
                text=text,
                page_number=target.pageNo,
                section_name=flat.get("sectionName"),
                paragraph_no=offset,
                block_type=str(flat.get("type") or "text"),
                table_data=flat.get("tableData"),
                bbox=bbox.asTuple() if bbox is not None else None,
            )
        )
    return tuple(blocks)


def mergeRegionBlocks(
    regionBlocks: list[TextBlock],
    *,
    reports: dict[int, PageRegionReport],
    targets: list[RegionTarget],
) -> list[TextBlock]:
    """把区域块并入文字流，按 T04 联合判据去重。

    - **重复**（坐标重叠 + 文本相似 + 关键值一致）⇒ 丢弃 OCR 副本，保留原生文字。
    - **冲突值**（重叠但关键值不同）⇒ 两边都保留（交人工复核）。
    - **异区同值**（不重叠）⇒ 两边都保留。
    """

    if not regionBlocks:
        return []

    kept: list[TextBlock] = []
    for block in regionBlocks:
        if block.page_number is None or block.bbox is None:
            kept.append(block)
            continue
        report = reports.get(block.page_number)
        if report is None:
            kept.append(block)
            continue
        regionBox = RegionBox(*(float(value) for value in block.bbox))
        if isDuplicateOfNativeText(block.text, regionBox, report.nativeWords):
            continue
        kept.append(block)
    return kept
