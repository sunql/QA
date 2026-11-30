"""DrawingML 绘图提取器（批 2b-iii-a Task 2）——worker 内纯标准库实现。

解析 xlsx（OOXML zip 包）内的 DrawingML 部件，产出「媒体放置」级证据：

* 锚点：``xdr:twoCellAnchor``（含 ``editAs``）/ ``xdr:oneCellAnchor`` /
  ``xdr:absoluteAnchor`` ⇒ ``cell_range``（如 ``D8:E12``）+ ``page_coords``
  （EMU 原值，不丢偏移）。
* 对象：``xdr:sp``（形状，含 ``a:t`` 文字）/ ``xdr:pic``（图片）/
  ``xdr:grpSp``（组合，递归嵌套形状）/ ``xdr:cxnSp``（连线）/
  ``xdr:graphicFrame``；``object_role`` 记原始对象类型（2b-iii-b 精化）。
* 媒体：``a:blip@r:embed`` → drawing rels → ``xl/media/*`` 字节；
  产出 SHA-256（MinIO 哈希命名由 Task 3 落盘）。**同一媒体重复放置 =
  多条 graphic + 媒体字节只存一份**（V0.2 FX11）。
* 工作表↔drawing：``xl/workbook.xml`` 的 sheet 顺序（页号语义 = 工作表序号，
  0-based）+ ``xl/_rels/workbook.xml.rels`` → worksheet 部件 →
  worksheet 的 ``<drawing r:id>`` + ``xl/worksheets/_rels/*`` → drawing 部件。
  隐藏表（``state=hidden|veryHidden``）跳过 + warning。
* 预算（四层中的三层，转换/渲染超时由 sidecar 承担）：**媒体对象数**截断
  （仅计媒体承载图形——``media_sha256`` 非空的放置；形状/文字/连线是廉价
  evidence 行，照常提取、永不触发对象预算）/ 单媒体跳过 / 媒体总量停止，
  均 warning，不抛给调用方。
* 容错：坏 XML / 缺 rel / 缺媒体部件 ⇒ 该部件跳过 + warning，其余照常。

设计取舍：**不用 openpyxl**（仅测试夹具用）——提取器只依赖 zipfile +
ElementTree，保持 worker 内的确定性与无重依赖；工作表名/隐藏态直接解析
``workbook.xml``，避免 openpyxl 对注入变体（尤其损坏 XML）的额外校验。
"""

from __future__ import annotations

import hashlib
import io
import logging
import posixpath
import zipfile
from dataclasses import dataclass
from xml.etree import ElementTree as ET

logger = logging.getLogger(__name__)

_NS_XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
_NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"

# XML 部件读取上限：预算控的是媒体字节，但 XML 解包同样要防 zip 炸弹式膨胀。
_MAX_XML_PART_BYTES = 16 * 1024 * 1024

_ANCHOR_TYPE_BY_LOCAL = {
    "twoCellAnchor": "two_cell",
    "oneCellAnchor": "one_cell",
    "absoluteAnchor": "absolute",
}

_OBJECT_ROLES = {"sp", "pic", "grpSp", "cxnSp", "graphicFrame"}

_CNVPR_PATH_BY_ROLE = {
    "sp": f"./{{{_NS_XDR}}}nvSpPr/{{{_NS_XDR}}}cNvPr",
    "pic": f"./{{{_NS_XDR}}}nvPicPr/{{{_NS_XDR}}}cNvPr",
    "grpSp": f"./{{{_NS_XDR}}}nvGrpSpPr/{{{_NS_XDR}}}cNvPr",
    "cxnSp": f"./{{{_NS_XDR}}}nvCxnSpPr/{{{_NS_XDR}}}cNvPr",
    "graphicFrame": f"./{{{_NS_XDR}}}nvGraphicFramePr/{{{_NS_XDR}}}cNvPr",
}

_WARN_BAD_ZIP = "无法打开 xlsx 包（非 zip 或损坏）：{error}"
_WARN_MISSING_WORKBOOK = "工作簿部件缺失：{part}"
_WARN_BAD_XML = "XML 解析失败，已跳过 {part}：{error}"
_WARN_XML_TOO_LARGE = "XML 部件超过上限，已跳过 {part}"
_WARN_HIDDEN_SHEET = "工作表 {name} 处于隐藏状态，跳过绘图提取"
_WARN_SHEET_PART_REL = "工作表 {name} 的部件关系缺失，跳过"
_WARN_SHEET_REL_MISSING = "工作表 {name} 的绘图关系 {rid} 缺失，跳过"
_WARN_DRAWING_PART_MISSING = "绘图部件缺失：{part}"
_WARN_BAD_ANCHOR = "工作表 {name} 的锚点缺少 from 坐标，跳过"
_WARN_EMBED_REL_MISSING = "媒体关系 {rid} 缺失，跳过媒体"
_WARN_MEDIA_PART_MISSING = "媒体部件缺失：{part}"
_WARN_MAX_OBJECTS = "媒体对象数超过上限 {limit}，已截断"
_WARN_SINGLE_MEDIA = "媒体 {part} 大小 {size} 字节超过单媒体上限 {limit}，已跳过"
_WARN_TOTAL_MEDIA = "媒体总大小超过上限 {limit} 字节，已停止绘图提取"


@dataclass(frozen=True)
class ExtractedMedia:
    """一处媒体字节（按 SHA-256 去重后的存储单元）。"""

    media_bytes: bytes
    media_sha256: str
    media_size: int
    suggested_ext: str


@dataclass(frozen=True)
class ExtractedGraphic:
    """一次绘图对象放置（同一媒体可被多次放置 = 多条 graphic）。"""

    sheet_index: int
    sheet_name: str
    cell_range: str
    anchor_type: str
    object_id: str | None
    page_coords: dict
    object_role: str
    text_fragments: list[str]
    media_sha256: str | None


@dataclass(frozen=True)
class DrawingExtraction:
    """一个 xlsx 的完整绘图提取结果。"""

    graphics: list[ExtractedGraphic]
    media: list[ExtractedMedia]
    warnings: list[str]


class _BudgetStop(Exception):
    """内部信号：媒体对象数/媒体总量预算耗尽，停止本文件后续提取。"""


class _Accumulator:
    """提取过程中的可变累加器（最终一次性构造 frozen dataclass 输出）。"""

    __slots__ = (
        "graphics",
        "media",
        "mediaBySha",
        "mediaObjects",
        "warnings",
        "totalBytes",
    )

    def __init__(self) -> None:
        self.graphics: list[ExtractedGraphic] = []
        self.media: list[ExtractedMedia] = []
        self.mediaBySha: dict[str, ExtractedMedia] = {}
        self.mediaObjects = 0
        self.warnings: list[str] = []
        self.totalBytes = 0


# ---------------------------------------------------------------------------
# 包读取辅助
# ---------------------------------------------------------------------------


def _localTag(tag: str) -> str:
    """``{ns}tag`` → ``tag``（跨命名空间宽松匹配用）。"""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _relPath(partPath: str) -> str:
    """部件路径 → 关系文件路径（``xl/workbook.xml`` → ``xl/_rels/workbook.xml.rels``）。"""
    directory, name = posixpath.split(partPath)
    return posixpath.join(directory, "_rels", f"{name}.rels")


def _resolveTarget(baseDir: str, target: str) -> str | None:
    """关系 Target → 包内部件路径；拒绝越出包根的 ``../`` 路径。"""
    if not target:
        return None
    if target.startswith("/"):
        resolved = target.lstrip("/")
    else:
        resolved = posixpath.normpath(posixpath.join(baseDir, target))
    if resolved.startswith(".."):
        return None
    return resolved


def _relTargets(
    zf: zipfile.ZipFile, partPath: str, warnings: list[str]
) -> dict[str, str]:
    """读取部件的 ``.rels`` → ``{rId: 包内部件路径}``（缺文件返回空）。"""
    relsPath = _relPath(partPath)
    if relsPath not in zf.namelist():
        return {}
    info = zf.getinfo(relsPath)
    if info.file_size > _MAX_XML_PART_BYTES:
        warnings.append(_WARN_XML_TOO_LARGE.format(part=relsPath))
        return {}
    try:
        root = ET.fromstring(zf.read(relsPath))
    except ET.ParseError as error:
        warnings.append(_WARN_BAD_XML.format(part=relsPath, error=error))
        return {}
    baseDir = posixpath.dirname(partPath)
    targets: dict[str, str] = {}
    for element in root.iter():
        if _localTag(element.tag) != "Relationship":
            continue
        relId = element.get("Id")
        target = element.get("Target")
        if not relId or not target:
            continue
        resolved = _resolveTarget(baseDir, target)
        if resolved:
            targets[relId] = resolved
    return targets


def _readXmlPart(
    zf: zipfile.ZipFile, partPath: str, warnings: list[str]
) -> ET.Element | None:
    """读 XML 部件；超限/损坏 ⇒ warning + None（调用方跳过该部件）。"""
    if partPath not in zf.namelist():
        return None
    info = zf.getinfo(partPath)
    if info.file_size > _MAX_XML_PART_BYTES:
        warnings.append(_WARN_XML_TOO_LARGE.format(part=partPath))
        return None
    try:
        return ET.fromstring(zf.read(partPath))
    except ET.ParseError as error:
        warnings.append(_WARN_BAD_XML.format(part=partPath, error=error))
        return None


# ---------------------------------------------------------------------------
# 工作表 ↔ drawing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _SheetRef:
    index: int
    name: str
    partPath: str
    visible: bool


def _readSheetRefs(
    zf: zipfile.ZipFile, warnings: list[str]
) -> list[_SheetRef]:
    """``workbook.xml`` + workbook rels ⇒ 工作表引用（顺序即页号语义）。"""
    workbookPart = "xl/workbook.xml"
    if workbookPart not in zf.namelist():
        warnings.append(_WARN_MISSING_WORKBOOK.format(part=workbookPart))
        return []
    root = _readXmlPart(zf, workbookPart, warnings)
    if root is None:
        return []
    targets = _relTargets(zf, workbookPart, warnings)
    refs: list[_SheetRef] = []
    sheetElements = [
        element
        for element in root.iter()
        if _localTag(element.tag) == "sheet"
    ]
    for index, element in enumerate(sheetElements):
        name = element.get("name") or f"Sheet{index + 1}"
        state = element.get("state") or "visible"
        relId = element.get(f"{{{_NS_R}}}id")
        partPath = targets.get(relId) if relId else None
        if not partPath:
            warnings.append(_WARN_SHEET_PART_REL.format(name=name))
            continue
        refs.append(
            _SheetRef(
                index=index,
                name=name,
                partPath=partPath,
                visible=state not in ("hidden", "veryHidden"),
            )
        )
    return refs


def _drawingPartForSheet(
    zf: zipfile.ZipFile, sheet: _SheetRef, warnings: list[str]
) -> str | None:
    """worksheet 的 ``<drawing r:id>`` → worksheet rels → drawing 部件路径。"""
    root = _readXmlPart(zf, sheet.partPath, warnings)
    if root is None:
        return None
    drawingElement = next(
        (
            element
            for element in root.iter()
            if _localTag(element.tag) == "drawing"
        ),
        None,
    )
    if drawingElement is None:
        return None
    relId = drawingElement.get(f"{{{_NS_R}}}id")
    if not relId:
        return None
    targets = _relTargets(zf, sheet.partPath, warnings)
    drawingPart = targets.get(relId)
    if not drawingPart:
        warnings.append(
            _WARN_SHEET_REL_MISSING.format(name=sheet.name, rid=relId)
        )
        return None
    if drawingPart not in zf.namelist():
        warnings.append(_WARN_DRAWING_PART_MISSING.format(part=drawingPart))
        return None
    return drawingPart


# ---------------------------------------------------------------------------
# 锚点 / 对象解析
# ---------------------------------------------------------------------------


def _columnLetter(colIndex: int) -> str:
    """1-based 列号 → Excel 列字母（1→A，27→AA）。"""
    letters = ""
    while colIndex > 0:
        colIndex, remainder = divmod(colIndex - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def _intText(element: ET.Element, tag: str) -> int | None:
    child = element.find(f"{{{_NS_XDR}}}{tag}")
    if child is None or child.text is None:
        return None
    try:
        return int(child.text.strip())
    except ValueError:
        return None


def _intAttr(element: ET.Element, name: str) -> int | None:
    value = element.get(name)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _point(element: ET.Element | None) -> dict | None:
    """``xdr:from``/``xdr:to`` → ``{col,colOff,row,rowOff}``（EMU/0-based 原值）。"""
    if element is None:
        return None
    col = _intText(element, "col")
    row = _intText(element, "row")
    if col is None or row is None:
        return None
    return {
        "col": col,
        "colOff": _intText(element, "colOff"),
        "row": row,
        "rowOff": _intText(element, "rowOff"),
    }


def _cellRef(point: dict) -> str:
    return f"{_columnLetter(point['col'] + 1)}{point['row'] + 1}"


def _anchorInfo(
    anchor: ET.Element, anchorType: str, sheetName: str, warnings: list[str]
) -> tuple[str, dict] | None:
    """锚点元素 → ``(cell_range, page_coords)``；``from`` 缺失返回 None。"""
    fromPoint = _point(anchor.find(f"{{{_NS_XDR}}}from"))
    if anchorType == "absolute":
        posElement = anchor.find(f"{{{_NS_XDR}}}pos")
        extElement = anchor.find(f"{{{_NS_XDR}}}ext")
        coords: dict = {"anchorType": anchorType, "cellRange": ""}
        if posElement is not None:
            pos = {
                "x": _intAttr(posElement, "x"),
                "y": _intAttr(posElement, "y"),
            }
            coords["pos"] = pos
        if extElement is not None:
            coords["ext"] = {
                "cx": _intAttr(extElement, "cx"),
                "cy": _intAttr(extElement, "cy"),
            }
        return "", coords

    if fromPoint is None:
        warnings.append(_WARN_BAD_ANCHOR.format(name=sheetName))
        return None

    coords = {"anchorType": anchorType, "from": fromPoint}
    fromCell = _cellRef(fromPoint)
    toPoint = _point(anchor.find(f"{{{_NS_XDR}}}to"))
    if anchorType == "two_cell" and toPoint is not None:
        cellRange = f"{fromCell}:{_cellRef(toPoint)}"
        coords["to"] = toPoint
        editAs = anchor.get("editAs")
        if editAs:
            coords["editAs"] = editAs
    else:
        # one_cell（或双锚点缺 to 的降级）：只报 from 单元格
        cellRange = fromCell
        extElement = anchor.find(f"{{{_NS_XDR}}}ext")
        if extElement is not None:
            coords["ext"] = {
                "cx": _intAttr(extElement, "cx"),
                "cy": _intAttr(extElement, "cy"),
            }
    coords["cellRange"] = cellRange
    return cellRange, coords


def _objectId(obj: ET.Element, role: str) -> str | None:
    path = _CNVPR_PATH_BY_ROLE.get(role)
    element = obj.find(path) if path else None
    if element is None:
        element = obj.find(f".//{{{_NS_XDR}}}cNvPr")
    if element is None:
        return None
    return element.get("id")


def _textFragments(obj: ET.Element, role: str) -> list[str]:
    """``a:t`` 文字片段：段落内多 run 拼接成一行；组合自身不带文字。"""
    if role == "grpSp":
        return []
    fragments: list[str] = []
    for paragraph in obj.findall(f".//{{{_NS_A}}}p"):
        text = "".join(
            (run.text or "") for run in paragraph.findall(f".//{{{_NS_A}}}t")
        ).strip()
        if text:
            fragments.append(text)
    return fragments


def _objectTree(
    container: ET.Element, groupId: str | None = None
):
    """遍历锚点/组合内的对象（组合先出自身，再出嵌套对象）。"""
    for child in list(container):
        role = _localTag(child.tag)
        if role not in _OBJECT_ROLES:
            continue
        yield child, role, groupId
        if role == "grpSp":
            nestedGroupId = _objectId(child, role) or groupId
            yield from _objectTree(child, nestedGroupId)


def _findBlip(obj: ET.Element) -> ET.Element | None:
    return obj.find(f".//{{{_NS_A}}}blip")


# ---------------------------------------------------------------------------
# 媒体
# ---------------------------------------------------------------------------


def _extractMedia(
    zf: zipfile.ZipFile,
    rels: dict[str, str],
    blip: ET.Element,
    acc: _Accumulator,
    *,
    maxSingleBytes: int,
    maxTotalBytes: int,
) -> ExtractedMedia | None:
    """``a:blip@r:embed`` → rels → 媒体字节；超限/缺失返回 None + warning。"""
    relId = blip.get(f"{{{_NS_R}}}embed")
    if not relId:
        return None
    mediaPart = rels.get(relId)
    if not mediaPart:
        acc.warnings.append(_WARN_EMBED_REL_MISSING.format(rid=relId))
        return None
    if mediaPart not in zf.namelist():
        acc.warnings.append(_WARN_MEDIA_PART_MISSING.format(part=mediaPart))
        return None

    info = zf.getinfo(mediaPart)
    size = info.file_size
    if size > maxSingleBytes:
        acc.warnings.append(
            _WARN_SINGLE_MEDIA.format(
                part=mediaPart, size=size, limit=maxSingleBytes
            )
        )
        return None

    data = zf.read(mediaPart)
    sha256 = hashlib.sha256(data).hexdigest()
    existing = acc.mediaBySha.get(sha256)
    if existing is not None:
        # 同一媒体重复放置：字节只存一份（evidence 行由调用方分别落）
        return existing

    if acc.totalBytes + size > maxTotalBytes:
        acc.warnings.append(_WARN_TOTAL_MEDIA.format(limit=maxTotalBytes))
        raise _BudgetStop

    extension = posixpath.splitext(mediaPart)[1].lower().lstrip(".") or "bin"
    media = ExtractedMedia(
        media_bytes=data,
        media_sha256=sha256,
        media_size=size,
        suggested_ext=extension,
    )
    acc.mediaBySha[sha256] = media
    acc.media.append(media)
    acc.totalBytes += size
    return media


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def _extractFromPackage(
    zf: zipfile.ZipFile,
    acc: _Accumulator,
    *,
    maxObjects: int,
    maxTotalBytes: int,
    maxSingleBytes: int,
) -> None:
    for sheet in _readSheetRefs(zf, acc.warnings):
        if not sheet.visible:
            acc.warnings.append(_WARN_HIDDEN_SHEET.format(name=sheet.name))
            continue
        drawingPart = _drawingPartForSheet(zf, sheet, acc.warnings)
        if drawingPart is None:
            continue
        drawingRoot = _readXmlPart(zf, drawingPart, acc.warnings)
        if drawingRoot is None:
            continue
        drawingRels = _relTargets(zf, drawingPart, acc.warnings)

        for anchor in list(drawingRoot):
            anchorType = _ANCHOR_TYPE_BY_LOCAL.get(_localTag(anchor.tag))
            if anchorType is None:
                continue
            anchorInfo = _anchorInfo(anchor, anchorType, sheet.name, acc.warnings)
            if anchorInfo is None:
                continue
            cellRange, baseCoords = anchorInfo

            for obj, role, groupId in _objectTree(anchor):
                pageCoords = dict(baseCoords)
                if groupId is not None:
                    pageCoords["groupId"] = groupId

                # 对象预算只计媒体承载图形（媒体字节是昂贵的部分）；形状/文字/
                # 连线是廉价 evidence 行，照常提取、永不触发对象预算。
                mediaSha: str | None = None
                if role != "grpSp":
                    blip = _findBlip(obj)
                    if blip is not None:
                        if acc.mediaObjects >= maxObjects:
                            acc.warnings.append(
                                _WARN_MAX_OBJECTS.format(limit=maxObjects)
                            )
                            raise _BudgetStop
                        media = _extractMedia(
                            zf,
                            drawingRels,
                            blip,
                            acc,
                            maxSingleBytes=maxSingleBytes,
                            maxTotalBytes=maxTotalBytes,
                        )
                        if media is not None:
                            mediaSha = media.media_sha256
                            acc.mediaObjects += 1

                acc.graphics.append(
                    ExtractedGraphic(
                        sheet_index=sheet.index,
                        sheet_name=sheet.name,
                        cell_range=cellRange,
                        anchor_type=anchorType,
                        object_id=_objectId(obj, role),
                        page_coords=pageCoords,
                        object_role=role,
                        text_fragments=_textFragments(obj, role),
                        media_sha256=mediaSha,
                    )
                )


def extractDrawings(
    xlsx_bytes: bytes,
    *,
    maxObjects: int,
    maxTotalBytes: int,
    maxSingleBytes: int,
) -> DrawingExtraction:
    """解析 xlsx 字节内的全部绘图对象与媒体。

    ``maxObjects`` 只约束**媒体承载图形**的数量（规格「媒体对象数」语义）；
    无媒体的形状/文字/连线不受对象预算限制。预算超限**不抛异常**：截断/跳过/
    停止均转成 warning（该文件其余证据照常尽量产出）。只有预算参数本身非法
    才 ``ValueError``（fail-fast）。
    """
    if maxObjects < 0 or maxTotalBytes < 0 or maxSingleBytes < 0:
        raise ValueError("绘图提取预算不能为负数")

    acc = _Accumulator()
    try:
        with zipfile.ZipFile(io.BytesIO(xlsx_bytes)) as zf:
            _extractFromPackage(
                zf,
                acc,
                maxObjects=maxObjects,
                maxTotalBytes=maxTotalBytes,
                maxSingleBytes=maxSingleBytes,
            )
    except _BudgetStop:
        pass
    except zipfile.BadZipFile as error:
        acc.warnings.append(_WARN_BAD_ZIP.format(error=error))

    return DrawingExtraction(
        graphics=list(acc.graphics),
        media=list(acc.media),
        warnings=list(acc.warnings),
    )
