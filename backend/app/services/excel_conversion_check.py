"""XLS（BIFF8）转换完整性核对（P0-04.T05 / B02 · P0-04 V1.3 C01）。

转换件只是派生物：转换丢页签/丢图片时**不得**把缺失内容当作全量发布。
本模块是纯逻辑（无 IO），对照两组机械口径：

- **页签数**：原 ``.xls``（xlrd 读全部工作表，含隐藏）vs 转换 ``.xlsx``
  （openpyxl 读工作表列表）；
- **绘图/图片对象数**：原 BIFF8 流里的 ``MSODRAWINGGROUP`` / ``MSODRAWING``
  / ``OBJ`` 记录（取三者最大值，兼容「全局 drawing group 记录」与「每个图形
  一条 OBJ」两种写出器形态）vs 转换件画布中携带媒体的锚点放置数
  （``extractDrawings`` 的 ``media_sha256`` 非空条目）。

不一致 ⇒ 调用方抛 :class:`XlsConversionIncompleteError`（Worker 失败 ⇒
候选版本保持 PENDING、不发布）；**缺转换引擎**走既有 warning 回退路径，由
调用方记「待验」而非阻断（见 ``graphic_persistence._xlsContentForExtraction``）。
"""

from __future__ import annotations

import io
import logging
import struct
from dataclasses import dataclass

logger = logging.getLogger(__name__)

#: BIFF8 记录号（绘图/图片相关）。
_BIFF_MSODRAWINGGROUP = 0x00EB
_BIFF_MSODRAWING = 0x00EC
_BIFF_OBJ = 0x005D
_OLE2_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_MAX_DRAWING_BUDGET = 1_000_000
_MAX_MEDIA_BYTES = 1024 * 1024 * 1024


@dataclass(frozen=True)
class XlsStructure:
    sheetNames: tuple[str, ...]
    sheetCount: int
    imageCount: int


@dataclass(frozen=True)
class XlsxStructure:
    sheetNames: tuple[str, ...]
    sheetCount: int
    imageCount: int


@dataclass(frozen=True)
class ConversionMismatch:
    kind: str
    expected: object
    actual: object
    detail: str = ""


@dataclass(frozen=True)
class ConversionCheck:
    original: XlsStructure
    converted: XlsxStructure
    mismatches: tuple[ConversionMismatch, ...]

    @property
    def isComplete(self) -> bool:
        return not self.mismatches


class XlsConversionIncompleteError(ValueError):
    """XLS 转换件与原件结构不一致（阻断发布，待复核）。"""

    def __init__(self, check: ConversionCheck) -> None:
        self.check = check
        summary = "; ".join(
            f"{item.kind}: expected={item.expected} actual={item.actual}"
            for item in check.mismatches
        )
        super().__init__(f"XLS 转换不完整（阻断发布）：{summary}")


def _countBiffDrawingRecords(content: bytes) -> int:
    """BIFF8 流内绘图/图片记录 → 图片对象数估计（解析失败 ⇒ 0）。"""
    if not content.startswith(_OLE2_SIGNATURE):
        return 0
    try:
        from xlrd import compdoc

        document = compdoc.CompDoc(content, logfile=io.StringIO())
        stream = document.get_named_stream("Workbook") or document.get_named_stream(
            "Book"
        )
    except Exception as error:  # noqa: BLE001 —— 结构计数失败不冒充有图
        logger.warning("BIFF8 绘图记录扫描失败：%r", error)
        return 0
    if not stream:
        return 0
    drawingGroups = 0
    drawings = 0
    objects = 0
    position = 0
    streamLength = len(stream)
    while position + 4 <= streamLength:
        recordId, recordLength = struct.unpack_from("<HH", stream, position)
        position += 4 + recordLength
        if recordId == _BIFF_MSODRAWINGGROUP:
            drawingGroups += 1
        elif recordId == _BIFF_MSODRAWING:
            drawings += 1
        elif recordId == _BIFF_OBJ:
            objects += 1
    return max(drawings, objects, 1 if drawingGroups else 0)


def readXlsStructure(content: bytes) -> XlsStructure:
    """原 ``.xls``（BIFF8）结构：页签列表 + 绘图对象数估计。"""
    import xlrd

    try:
        workbook = xlrd.open_workbook(file_contents=content, formatting_info=True)
    except NotImplementedError:
        workbook = xlrd.open_workbook(file_contents=content)
    sheetNames = tuple(workbook.sheet_names())
    return XlsStructure(
        sheetNames=sheetNames,
        sheetCount=len(sheetNames),
        imageCount=_countBiffDrawingRecords(content),
    )


def readXlsxStructure(content: bytes) -> XlsxStructure:
    """转换 ``.xlsx`` 结构：页签列表 + 有媒体承载的锚点放置数。"""
    import io as _io

    from openpyxl import load_workbook

    from app.services.drawing_extractor import extractDrawings

    workbook = load_workbook(_io.BytesIO(content), read_only=True, data_only=True)
    try:
        sheetNames = tuple(workbook.sheetnames)
    finally:
        workbook.close()
    extraction = extractDrawings(
        content,
        maxObjects=_MAX_DRAWING_BUDGET,
        maxTotalBytes=_MAX_MEDIA_BYTES,
        maxSingleBytes=_MAX_MEDIA_BYTES,
    )
    imageCount = sum(
        1 for graphic in extraction.graphics if graphic.media_sha256 is not None
    )
    return XlsxStructure(
        sheetNames=sheetNames,
        sheetCount=len(sheetNames),
        imageCount=imageCount,
    )


def validateConversion(originalXls: bytes, convertedXlsx: bytes) -> ConversionCheck:
    """对照原 ``.xls`` 与转换 ``.xlsx`` 的页签数/图片对象数。"""
    original = readXlsStructure(originalXls)
    converted = readXlsxStructure(convertedXlsx)
    mismatches: list[ConversionMismatch] = []
    if original.sheetCount != converted.sheetCount:
        mismatches.append(
            ConversionMismatch(
                kind="sheet_count",
                expected=original.sheetCount,
                actual=converted.sheetCount,
                detail=f"original={original.sheetNames} converted={converted.sheetNames}",
            )
        )
    if original.imageCount != converted.imageCount:
        mismatches.append(
            ConversionMismatch(
                kind="image_count",
                expected=original.imageCount,
                actual=converted.imageCount,
                detail="转换件图片/绘图对象数与原件不一致（有损转待复核）",
            )
        )
    return ConversionCheck(
        original=original,
        converted=converted,
        mismatches=tuple(mismatches),
    )


def assertConversionComplete(originalXls: bytes, convertedXlsx: bytes) -> ConversionCheck:
    """不完整 ⇒ 抛 :class:`XlsConversionIncompleteError`；完整返回核对结果。"""
    check = validateConversion(originalXls, convertedXlsx)
    if not check.isComplete:
        raise XlsConversionIncompleteError(check)
    return check
