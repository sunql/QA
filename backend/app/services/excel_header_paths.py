"""合并多级表头路径（P0-04.T04）：保留原坐标并还原每列完整表头路径。

工作簿里常见的两级表头形如::

    A1:B1 = "基本信息"（合并）   C1:D1 = "参数"（合并）
    A2="名称" B2="型号"          C2="最小值" D2="最大值"

既有逻辑只把合并区左上角值放进 ``header``，其余列是空串 ⇒ 行级文本
``_rowText`` 落到 ``列3``/``列4``，检索丢失「参数」「最小值」语义。本模块
是纯函数（无 IO），输入仍是 ``office_adapters`` 已经产出的网格与
``mergedRegions``，**不改既有 header 字段形状**（只新增 ``headerRows`` /
``headerPaths``），因此下游模板关联逐字不动。
"""

from __future__ import annotations

import re

_COLUMN_RE = re.compile(r"^([A-Z]+)(\d+)")
_MAX_HEADER_ROWS = 3


def _columnIndex(letters: str) -> int:
    col = 0
    for char in letters.upper():
        col = col * 26 + (ord(char) - ord("A") + 1)
    return col


def _parseRange(text: str) -> tuple[int, int, int, int] | None:
    """``"A1:B2"`` / ``"A1"`` → ``(topRow, leftCol, bottomRow, rightCol)``。"""
    if not isinstance(text, str) or not text:
        return None
    parts = text.split(":")
    parsed: list[tuple[int, int]] = []
    for part in parts[:2]:
        match = _COLUMN_RE.match(part.strip().upper())
        if match is None:
            return None
        parsed.append((int(match.group(2)), _columnIndex(match.group(1))))
    topRow, leftCol = parsed[0]
    if len(parsed) == 2:
        bottomRow, rightCol = parsed[1]
    else:
        bottomRow, rightCol = topRow, leftCol
    if bottomRow < topRow:
        topRow, bottomRow = bottomRow, topRow
    if rightCol < leftCol:
        leftCol, rightCol = rightCol, leftCol
    return topRow, leftCol, bottomRow, rightCol


def _regionBoxes(mergedRegions: list[dict]) -> list[tuple[int, int, int, int, str]]:
    boxes: list[tuple[int, int, int, int, str]] = []
    for region in mergedRegions or []:
        if not isinstance(region, dict):
            continue
        parsed = _parseRange(str(region.get("range") or ""))
        if parsed is None:
            continue
        topRow, leftCol, bottomRow, rightCol = parsed
        boxes.append(
            (topRow, leftCol, bottomRow, rightCol, str(region.get("topLeftValue") or ""))
        )
    return boxes


def _gridValue(
    rows: list[list[str]], topRow: int, leftCol: int, row: int, col: int
) -> str:
    offsetRow = row - topRow
    offsetCol = col - leftCol
    if offsetRow < 0 or offsetRow >= len(rows):
        return ""
    line = rows[offsetRow]
    if offsetCol < 0 or offsetCol >= len(line):
        return ""
    return (line[offsetCol] or "").strip()


def _cellValue(
    rows: list[list[str]],
    boxes: list[tuple[int, int, int, int, str]],
    *,
    topRow: int,
    leftCol: int,
    row: int,
    col: int,
) -> str:
    for bTop, bLeft, bBottom, bRight, topLeftValue in boxes:
        if bTop <= row <= bBottom and bLeft <= col <= bRight:
            return topLeftValue.strip()
    return _gridValue(rows, topRow, leftCol, row, col)


def detectHeaderRows(
    rows: list[list[str]],
    *,
    topRow: int,
    leftCol: int,
    mergedRegions: list[dict],
) -> int:
    """推断表头占用行数（1..3）。

    判定保守：仅当当前表头行存在 **≥2 个横向合并** 或存在**纵向合并跨入下一行**
    时才把下一行纳入表头——单行横幅（``A1:B1="合并表头"``）仍按 1 行处理，
    避免把数据行误当表头。
    """
    if not rows:
        return 0
    boxes = _regionBoxes(mergedRegions)
    headerRows = 1
    while headerRows < _MAX_HEADER_ROWS and headerRows < len(rows):
        candidateRow = topRow + headerRows - 1
        nextRow = topRow + headerRows
        horizontalMerges = [
            box for box in boxes if box[0] == candidateRow and box[1] < box[3]
        ]
        verticalIntoNext = any(
            box[0] <= candidateRow < box[2] and box[2] >= nextRow for box in boxes
        )
        nextHasContent = bool(
            any(
                _cellValue(
                    rows,
                    boxes,
                    topRow=topRow,
                    leftCol=leftCol,
                    row=nextRow,
                    col=col,
                )
                for col in range(leftCol, leftCol + max((len(r) for r in rows), default=1))
            )
        )
        if not nextHasContent:
            break
        if len(horizontalMerges) >= 2 or verticalIntoNext:
            headerRows += 1
            continue
        break
    return headerRows


def buildHeaderPaths(
    rows: list[list[str]],
    *,
    topRow: int,
    leftCol: int,
    mergedRegions: list[dict],
    headerRows: int,
) -> list[str]:
    """每列完整表头路径（``父/子``）；空列回落 ``列N``。"""
    if not rows:
        return []
    boxes = _regionBoxes(mergedRegions)
    width = max((len(row) for row in rows), default=1)
    paths: list[str] = []
    for offset in range(width):
        col = leftCol + offset
        parts: list[str] = []
        for row in range(topRow, topRow + max(1, headerRows)):
            value = _cellValue(
                rows, boxes, topRow=topRow, leftCol=leftCol, row=row, col=col
            )
            if value and (not parts or parts[-1] != value):
                parts.append(value)
        paths.append("/".join(parts) if parts else f"列{offset + 1}")
    return paths


def resolveHeaderPaths(
    rows: list[list[str]],
    *,
    topRow: int,
    leftCol: int,
    mergedRegions: list[dict],
) -> tuple[int, list[str]]:
    """``(headerRows, headerPaths)`` 单点入口。"""
    headerRows = detectHeaderRows(
        rows, topRow=topRow, leftCol=leftCol, mergedRegions=mergedRegions
    )
    headerPaths = buildHeaderPaths(
        rows,
        topRow=topRow,
        leftCol=leftCol,
        mergedRegions=mergedRegions,
        headerRows=headerRows,
    )
    return headerRows, headerPaths
