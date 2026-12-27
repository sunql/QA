"""管理端菜单结构统一校验（NAV-04，纯函数无 IO）。

create / update / 移动都在**提交后的完整节点状态**上调用本模块：
允许的形状只有「中心 → 页面」与「中心 → 分组 → 页面」（根计 1，深度 ≤ 3），
并校验环、孤儿、叶子挂子项、非法 path、code 前缀/类型与顶层中心上限。

与 NAV-02 的 ``menu_structure``（面向读路径的容错分析，异常子树排除）分工：
本模块是**写路径**的强校验——任何非法状态整体拒绝，不做部分写入。
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.services.menu_structure import MenuRowData

__all__ = [
    "CENTER_CODE_PREFIX",
    "GROUP_CODE_PREFIX",
    "ITEM_CODE_PREFIX",
    "MAX_MENU_DEPTH",
    "MAX_TOP_LEVEL_CENTERS",
    "AddIssue",
    "MenuValidationIssue",
    "formatMenuIssues",
    "isLegacyRootRow",
    "isTopLevelCenterRow",
    "menuNodeKind",
    "validateMenuTree",
]

#: 根节点计第 1 层；中心(1) → 分组(2) → 页面(3) 为最大深度。
MAX_MENU_DEPTH = 3
#: 产品轨顶层中心（code 前缀 center.）数量上限。
MAX_TOP_LEVEL_CENTERS = 7

CENTER_CODE_PREFIX = "center."
GROUP_CODE_PREFIX = "group."
ITEM_CODE_PREFIX = "item."

#: 页面路由：必须以 / 开头，且不含空白字符。
_VALID_PATH_RE = re.compile(r"^/[^\s]*$")


AddIssue = Callable[[str, str], None]


@dataclass(frozen=True)
class MenuValidationIssue:
    """一条写路径校验失败项。"""

    rule: str
    message: str


def menuNodeKind(path: str | None, parent_id: int | None) -> str:
    """节点类型（契约 center / group / page 语义）。"""
    if path is not None:
        return "page"
    return "center" if parent_id is None else "group"


def isLegacyRootRow(
    path: str | None, parent_id: int | None, code: str
) -> bool:
    """迁移存档旧根：顶层无 path 目录，且不是产品轨 ``center.*`` 中心。"""
    return (
        path is None
        and parent_id is None
        and not code.startswith(CENTER_CODE_PREFIX)
    )


def isTopLevelCenterRow(
    path: str | None, parent_id: int | None, code: str
) -> bool:
    """产品轨顶层中心（计入 7 个上限）。"""
    return (
        path is None
        and parent_id is None
        and code.startswith(CENTER_CODE_PREFIX)
    )


def _addIssue(
    issues: list[MenuValidationIssue],
    seen: set[tuple[str, str]],
    rule: str,
    message: str,
) -> None:
    key = (rule, message)
    if key in seen:
        return
    seen.add(key)
    issues.append(MenuValidationIssue(rule=rule, message=message))


def _ancestorChain(
    rowId: int, rowsById: dict[int, MenuRowData]
) -> list[int] | None:
    """self → root 的完整链；缺父或成环返回 None（由各自规则单独报告）。"""
    chain: list[int] = []
    seen: set[int] = set()
    current: int | None = rowId
    while current is not None:
        if current in seen or current not in rowsById:
            return None
        seen.add(current)
        chain.append(current)
        current = rowsById[current].parent_id
    return chain


def _detectCycleGroups(
    rows: Sequence[MenuRowData], rowsById: dict[int, MenuRowData]
) -> list[list[str]]:
    done: set[int] = set()
    groups: list[list[str]] = []
    for row in rows:
        if row.id in done or row.id not in rowsById:
            continue
        chain: list[int] = []
        position: dict[int, int] = {}
        current: int | None = row.id
        while (
            current is not None
            and current in rowsById
            and current not in done
        ):
            if current in position:
                cycleIds = chain[position[current] :]
                groups.append([rowsById[i].code for i in cycleIds])
                break
            position[current] = len(chain)
            chain.append(current)
            current = rowsById[current].parent_id
        done.update(chain)
    return groups


def _validateCodeShape(row: MenuRowData, add: AddIssue) -> None:
    """code 前缀与节点类型/层级的一致性。"""
    if row.code.startswith(CENTER_CODE_PREFIX):
        if row.path is not None:
            add(
                "INVALID_KIND",
                f"中心必须是无 path 的目录节点: {row.code}",
            )
        if row.parent_id is not None:
            add(
                "INVALID_KIND",
                f"中心必须位于顶层（不能挂在其它节点下）: {row.code}",
            )
    elif row.code.startswith(GROUP_CODE_PREFIX):
        if row.path is not None:
            add(
                "INVALID_KIND",
                f"分组必须是无 path 的目录节点: {row.code}",
            )
        if row.parent_id is None:
            add(
                "INVALID_KIND",
                f"分组必须挂在中心或根目录下: {row.code}",
            )
    elif row.code.startswith(ITEM_CODE_PREFIX) and row.path is None:
        add(
            "INVALID_KIND",
            f"页面 code 必须声明 path 路由: {row.code}",
        )


def _validateRows(
    rows: Sequence[MenuRowData],
    rowsById: dict[int, MenuRowData],
    add: AddIssue,
) -> None:
    """逐行检查 code 形状 / path 格式 / 父级存在性 / 深度。"""
    pageParentsWithChildren = {
        row.parent_id
        for row in rows
        if row.parent_id is not None
        and row.parent_id in rowsById
        and rowsById[row.parent_id].path is not None
    }
    for parentId in sorted(pageParentsWithChildren):
        add(
            "LEAF_HAS_CHILDREN",
            f"页面不能挂子项: {rowsById[parentId].code}",
        )

    for row in rows:
        _validateCodeShape(row, add)
        if row.path is not None and not _VALID_PATH_RE.match(row.path):
            add(
                "INVALID_PATH",
                f"页面 path 非法（须以 / 开头且不含空白）: {row.code}={row.path!r}",
            )
        if row.parent_id is None:
            if row.path is not None:
                add(
                    "ORPHAN",
                    f"页面必须挂在中心或分组下: {row.code}",
                )
        elif row.parent_id not in rowsById:
            add(
                "ORPHAN",
                f"菜单父节点不存在: {row.code}",
            )
        chain = _ancestorChain(row.id, rowsById)
        if chain is None:
            continue
        depth = len(chain)
        if depth > MAX_MENU_DEPTH:
            add(
                "TOO_DEEP",
                f"菜单层级超过 {MAX_MENU_DEPTH} 级（根计 1）: {row.code}",
            )
        if row.path is None and depth > 2:
            add(
                "DIRECTORY_DEPTH",
                f"目录节点不能嵌套到第 3 层（仅允许 中心→分组→页面）: {row.code}",
            )
        if row.parent_id is not None and row.parent_id in rowsById:
            parent = rowsById[row.parent_id]
            if parent.path is not None:
                add(
                    "LEAF_HAS_CHILDREN",
                    f"页面不能挂子项: {parent.code}",
                )


def validateMenuTree(
    rows: Sequence[MenuRowData],
) -> tuple[MenuValidationIssue, ...]:
    """对提交后的完整菜单节点集合做统一校验，返回全部问题（空元组 = 合法）。"""
    issues: list[MenuValidationIssue] = []
    seen: set[tuple[str, str]] = set()

    def add(rule: str, message: str) -> None:
        _addIssue(issues, seen, rule, message)

    rowsById: dict[int, MenuRowData] = {}
    for row in rows:
        if row.id in rowsById:
            add("DUPLICATE_CODE", f"菜单行 id 重复: {row.id}")
            continue
        rowsById[row.id] = row

    codeCounts = Counter(row.code for row in rows)
    for code in sorted(code for code, count in codeCounts.items() if count > 1):
        add("DUPLICATE_CODE", f"菜单 code 重复: {code}")

    for codes in _detectCycleGroups(rows, rowsById):
        add("CYCLE", f"菜单存在循环引用: {' -> '.join(sorted(codes))}")

    _validateRows(rows, rowsById, add)

    centerCount = sum(
        1
        for row in rows
        if isTopLevelCenterRow(row.path, row.parent_id, row.code)
    )
    if centerCount > MAX_TOP_LEVEL_CENTERS:
        add(
            "CENTER_LIMIT",
            f"顶层中心最多 {MAX_TOP_LEVEL_CENTERS} 个（当前 {centerCount} 个）",
        )
    return tuple(issues)


def formatMenuIssues(issues: Sequence[MenuValidationIssue]) -> str:
    """把校验问题拼成一条可展示的中文错误信息。"""
    return "；".join(issue.message for issue in issues)
