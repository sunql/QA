"""Excel 单元格语义：**公式原式与缓存值分存**（P0-04.T04）。

为什么单独一个模块
------------------
``office_adapters`` 的 XLSX 走 ``openpyxl(data_only=True)`` —— 只拿得到
**缓存的计算结果**，公式原式在解析阶段就被丢弃了。于是：

* 「公式是 ``=SUM(A1:A2)``」与「公式的缓存结果是 ``0``」在产物里**同样**是
  一个字符串 ``"0"``；
* 更糟的是：``openpyxl`` 写出的工作簿里公式格**没有缓存值**（``<v></v>``），
  ``data_only=True`` 读回来是 ``None`` —— 与「空单元格」**完全无法区分**。

红线（任务书 T04 完成判据）：**缺失缓存不推算为零**。所以这里把「原式」与
「缓存值」拆成两个字段，并给缓存值一个**显式三态**：

======== ==================== ==================================
状态     含义                 产出
======== ==================== ==================================
PRESENT  缓存值存在（含 0）   ``cachedValue="0"``
MISSING  公式在、缓存不在     ``cachedValue=None``
（不出现）不是公式格          不进公式集合
======== ==================== ==================================

实现口径
--------
直接读 OOXML（``zipfile`` + ``ElementTree``），**不依赖 openpyxl**：

* ``<c>`` 里同时有 ``<f>``（原式）与 ``<v>``（缓存值）⇒ 一次扫描即可分存；
* ``<v>`` 缺失或为空 ⇒ 缓存**缺失**（不是零、不是空串）；
* 共享公式（``<f t="shared" si="n"/>``）从主机格继承原式，并**标记
  ``translated=False``** —— 未按偏移平移的真值不得冒充已平移的真值。

降级：非 zip / 损坏包 / 缺 ``workbook.xml`` ⇒ 返回**空集合**且不抛
（解析链不得因此炸）；BIFF8（.xls）根本读不到公式，由调用方标
``UNAVAILABLE``。
"""

from __future__ import annotations

import io
import logging
import posixpath
import zipfile
from dataclasses import dataclass
from xml.etree import ElementTree as ET

logger = logging.getLogger(__name__)

_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

#: 缓存值状态：存在（含 0）/ 缺失。
CACHED_STATE_PRESENT = "PRESENT"
CACHED_STATE_MISSING = "MISSING"

#: 公式可读性：OOXML（.xlsx）/ 旧格式不可读（.xls BIFF8）。
FORMULA_SUPPORT_OOXML = "OOXML"
FORMULA_SUPPORT_UNAVAILABLE = "UNAVAILABLE"

#: zip 部件读取上限（防 zip 炸弹）。
_MAX_PART_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class FormulaCell:
    """一个公式格的语义快照（原式与缓存值分存）。

    ``cachedValue`` 为 ``None`` ⇔ ``cachedState == MISSING``；``"0"`` 是**真实
    的零**，与 ``MISSING`` 状态不同。
    """

    cell: str
    row: int
    col: int
    formula: str
    cachedValue: str | None
    cachedState: str
    sharedFrom: str | None = None
    translated: bool = True

    def toDict(self) -> dict:
        """落库/落产物用的**纯 dict**（JSONB 可序列化）。"""
        payload: dict = {
            "cell": self.cell,
            "row": self.row,
            "col": self.col,
            "formula": self.formula,
            "cachedValue": self.cachedValue,
            "cachedState": self.cachedState,
            "translated": self.translated,
        }
        if self.sharedFrom is not None:
            payload["sharedFrom"] = self.sharedFrom
        return payload


@dataclass(frozen=True)
class SheetFormulaSet:
    """一张工作表的公式集合。"""

    sheet: str
    cells: tuple[FormulaCell, ...]
    support: str = FORMULA_SUPPORT_OOXML

    def toDict(self) -> dict:
        return {
            "sheet": self.sheet,
            "support": self.support,
            "cells": [cell.toDict() for cell in self.cells],
        }


def formulaCellText(cell: FormulaCell) -> str:
    """公式格在网格里的**取值文本**。

    缓存存在 ⇒ 用缓存值（真实零就是 ``"0"``）；缓存缺失 ⇒ 用**原式**
    （绝不推算成零，也绝不冒充空单元格）。
    """
    if cell.cachedState == CACHED_STATE_PRESENT and cell.cachedValue is not None:
        return cell.cachedValue
    return cell.formula


def formulaCellsByRow(cells: tuple[FormulaCell, ...] | list[FormulaCell]) -> dict:
    """按 1-based 行号分组（行级块据此只带自己那一行的公式格）。"""
    grouped: dict[int, list[FormulaCell]] = {}
    for cell in cells:
        grouped.setdefault(cell.row, []).append(cell)
    return grouped


def overlayMissingCacheFormulas(
    cellValues: dict[tuple[int, int], object],
    cells: tuple[FormulaCell, ...] | list[FormulaCell],
) -> dict[tuple[int, int], object]:
    """把「有原式、缓存缺失」的格子按**原式**补进网格（返回**新**字典）。

    只补**缺失缓存**的格子：缓存存在的格子保留读取方已有的值（不改动既有
    渲染口径，避免把 ``3.0`` 改写成 ``3`` 这类无谓漂移）。

    补进去的是**原式文本**（如 ``A1+A2``）—— 不是 0、不是空串：缺失缓存
    绝不能被推算成零（任务书 T04 完成判据）。
    """
    merged = dict(cellValues)
    for cell in cells:
        if cell.cachedState != CACHED_STATE_MISSING:
            continue
        key = (cell.row, cell.col)
        if merged.get(key) not in (None, ""):
            continue
        merged[key] = cell.formula
    return merged


# ---------------------------------------------------------------------------
# OOXML 读取
# ---------------------------------------------------------------------------


def _readPart(archive: zipfile.ZipFile, name: str) -> bytes | None:
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    if info.file_size > _MAX_PART_BYTES:
        logger.warning("Excel 部件过大，跳过：%s（%d 字节）", name, info.file_size)
        return None
    try:
        return archive.read(name)
    except (KeyError, zipfile.BadZipFile, OSError) as error:
        logger.warning("Excel 部件读取失败，跳过：%s（%s）", name, error)
        return None


def _parseXml(data: bytes | None) -> ET.Element | None:
    if not data:
        return None
    try:
        return ET.fromstring(data)
    except ET.ParseError as error:
        logger.warning("Excel XML 解析失败，跳过该部件：%s", error)
        return None


def _resolvePart(baseDir: str, target: str) -> str:
    """rels ``Target`` → zip 内部件路径（相对 ``xl/`` 或绝对 ``/xl/...``）。"""
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(baseDir, target))


def _sheetPartMap(archive: zipfile.ZipFile) -> list[tuple[str, str]]:
    """``[(sheet 名, 部件路径)]``（按 ``workbook.xml`` 的 sheet 顺序）。"""
    workbook = _parseXml(_readPart(archive, "xl/workbook.xml"))
    if workbook is None:
        return []
    rels = _parseXml(_readPart(archive, "xl/_rels/workbook.xml.rels"))
    targets: dict[str, str] = {}
    if rels is not None:
        for relation in rels.findall(f"{{{_PKG_REL_NS}}}Relationship"):
            relId = relation.get("Id")
            target = relation.get("Target")
            if relId and target:
                targets[relId] = _resolvePart("xl", target)
    result: list[tuple[str, str]] = []
    for sheet in workbook.iter(f"{{{_MAIN_NS}}}sheet"):
        name = sheet.get("name")
        relId = sheet.get(f"{{{_REL_NS}}}id")
        if not name or not relId:
            continue
        part = targets.get(relId)
        if part:
            result.append((name, part))
    return result


def _sharedStrings(archive: zipfile.ZipFile) -> list[str]:
    """``sharedStrings.xml`` → 字符串列表（公式格一般用不到，兜底而已）。"""
    root = _parseXml(_readPart(archive, "xl/sharedStrings.xml"))
    if root is None:
        return []
    return [
        "".join(node.itertext())
        for node in root.findall(f"{{{_MAIN_NS}}}si")
    ]


def _cellRefParts(ref: str) -> tuple[int, int]:
    """``"B3"`` → ``(row=3, col=2)``；解析失败 ⇒ ``(0, 0)``。"""
    letters = ""
    digits = ""
    for char in ref:
        if char.isalpha():
            letters += char
        elif char.isdigit():
            digits += char
    if not letters or not digits:
        return (0, 0)
    col = 0
    for char in letters.upper():
        col = col * 26 + (ord(char) - ord("A") + 1)
    return (int(digits), col)


def _cachedText(
    valueNode: ET.Element | None, cellType: str | None, shared: list[str]
) -> str | None:
    """``<v>`` → 文本；``None``/空 ⇒ 缓存**缺失**。

    类型口径：``b`` ⇒ TRUE/FALSE；``e`` ⇒ 错误字面量；``s`` ⇒ 共享字符串；
    ``str`` ⇒ 内联字符串；其余（数字）⇒ 原字面量。
    """
    if valueNode is None:
        return None
    raw = valueNode.text
    if raw is None or raw == "":
        return None
    if cellType == "b":
        return "TRUE" if raw.strip() not in ("0", "") else "FALSE"
    if cellType == "e":
        return raw.strip()
    if cellType == "s":
        try:
            return shared[int(raw)]
        except (ValueError, IndexError):
            return raw
    return raw


def _parseSheetCells(
    sheetXml: ET.Element | None, shared: list[str]
) -> tuple[FormulaCell, ...]:
    """一张表的 ``<c>`` ⇒ 公式格序列（原式 + 缓存值 + 状态）。"""
    if sheetXml is None:
        return ()
    # 第一遍：共享公式主机（``<f t="shared" si="n">带文本</f>``）。
    masters: dict[str, tuple[str, str]] = {}
    for cellNode in sheetXml.iter(f"{{{_MAIN_NS}}}c"):
        formulaNode = cellNode.find(f"{{{_MAIN_NS}}}f")
        if formulaNode is None:
            continue
        si = formulaNode.get("si")
        text = (formulaNode.text or "").strip()
        ref = cellNode.get("r") or ""
        # 主机登记：带 ``si`` 且**有原式文本**即是主机（不强制 ``t="shared"``
        # —— 部分写出器省略该属性，但主机/从机语义仍靠 ``si`` 配对）。
        if si and text:
            masters[si] = (ref, text)
    # 第二遍：产出公式格。
    cells: list[FormulaCell] = []
    for cellNode in sheetXml.iter(f"{{{_MAIN_NS}}}c"):
        formulaNode = cellNode.find(f"{{{_MAIN_NS}}}f")
        if formulaNode is None:
            continue
        ref = cellNode.get("r") or ""
        row, col = _cellRefParts(ref)
        rawText = (formulaNode.text or "").strip()
        sharedFrom: str | None = None
        translated = True
        formula = rawText
        si = formulaNode.get("si")
        if formulaNode.get("t") == "shared" and not rawText:
            master = masters.get(si or "")
            if master is None:
                # 主机不在本表（异常包）⇒ 原式不可知 ⇒ 跳过该格（不编造）。
                continue
            sharedFrom = master[0]
            formula = master[1]
            translated = False
        elif not rawText:
            # 无文本的普通公式（异常包）⇒ 原式不可知 ⇒ 跳过。
            continue
        valueNode = cellNode.find(f"{{{_MAIN_NS}}}v")
        cached = _cachedText(valueNode, cellNode.get("t"), shared)
        cells.append(
            FormulaCell(
                cell=ref,
                row=row,
                col=col,
                formula=formula,
                cachedValue=cached,
                cachedState=(
                    CACHED_STATE_PRESENT if cached is not None else CACHED_STATE_MISSING
                ),
                sharedFrom=sharedFrom,
                translated=translated,
            )
        )
    return tuple(cells)


def collectFormulaSets(content: bytes) -> tuple[SheetFormulaSet, ...]:
    """xlsx 字节 ⇒ 各工作表的公式集合（**不抛**：坏包降级为空集合）。

    非 zip / 损坏包 / 缺 ``workbook.xml`` ⇒ ``()``；表里没有公式 ⇒ 该表
    ``cells`` 为空但**仍在集合里**（调用方据此知道这张表「读过、无公式」）。
    """
    if not content:
        return ()
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except (zipfile.BadZipFile, OSError) as error:
        logger.warning("Excel 公式扫描：非 zip 包，跳过（%s）", error)
        return ()
    try:
        parts = _sheetPartMap(archive)
        if not parts:
            return ()
        shared = _sharedStrings(archive)
        return tuple(
            SheetFormulaSet(
                sheet=name,
                cells=_parseSheetCells(
                    _parseXml(_readPart(archive, part)), shared
                ),
            )
            for name, part in parts
        )
    except (KeyError, OSError, zipfile.BadZipFile) as error:
        logger.warning("Excel 公式扫描失败，降级为空集合：%s", error)
        return ()
    finally:
        archive.close()
