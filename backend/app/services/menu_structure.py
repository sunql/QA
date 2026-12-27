"""菜单结构分析（纯函数，无 IO）：异常树检测 + 任意深度祖先链。

NAV-02 修复原 ``MenuConfigService.leaf_codes`` 的三级截断问题，并为新导航、
旧接口投影、首页收藏统一提供同一份结构判定：

- 重复 code：全部重复行排除（不择一），子树一并排除；``DUPLICATE_CODE``；
- 缺父（parent_id 不存在）：该行及子树排除，绝不提升为根；``MISSING_PARENT``；
- 环：环上节点 `CYCLE`、其全部后代 `CYCLE_DESCENDANT`，排除；带 visited 防死循环；
- 可见性：自身 + 任意深度祖先 ``visible=true`` 且未被结构排除才算可见。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

__all__ = [
    "MenuRowData",
    "MenuStructure",
    "StructureWarning",
    "analyzeMenuStructure",
]


@dataclass(frozen=True)
class MenuRowData:
    """menu_config 行的最小只读投影。"""

    id: int
    code: str
    parent_id: int | None
    label_key: str
    icon_code: str | None
    sort_order: int
    path: str | None
    permission_code: str | None
    roles: str | None
    visible: bool


@dataclass(frozen=True)
class StructureWarning:
    code: str
    reason: str


@dataclass(frozen=True)
class MenuStructure:
    rows: tuple[MenuRowData, ...]
    nodes_by_id: Mapping[int, MenuRowData]
    unique_by_code: Mapping[str, MenuRowData]
    excluded: Mapping[int, str]
    warnings: tuple[StructureWarning, ...]
    parent_by_id: Mapping[int, int | None]
    children_by_id: Mapping[int, tuple[int, ...]]
    all_leaf_codes: frozenset[str]

    def is_excluded(self, row_id: int) -> bool:
        return row_id in self.excluded

    def descendant_ids(self, root_id: int) -> tuple[int, ...]:
        """子树后代（不含 root 自身），按行序稳定输出。"""
        result: list[int] = []
        stack = list(reversed(self.children_by_id.get(root_id, ())))
        seen: set[int] = {root_id}
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            result.append(current)
            stack.extend(reversed(self.children_by_id.get(current, ())))
        return tuple(result)

    def subtree_ids(self, root_id: int) -> tuple[int, ...]:
        return (root_id, *self.descendant_ids(root_id))

    def ancestor_ids(self, row_id: int) -> tuple[int, ...]:
        """完整父链（不含自身，任意深度，含环防御）。"""
        result: list[int] = []
        seen: set[int] = {row_id}
        current = self.parent_by_id.get(row_id)
        while current is not None and current not in seen:
            seen.add(current)
            result.append(current)
            current = self.parent_by_id.get(current)
        return tuple(result)

    def is_visible_chain(self, row_id: int) -> bool:
        """自身与全部祖先均 visible=true 且未被结构排除。"""
        seen: set[int] = set()
        current: int | None = row_id
        while current is not None and current not in seen:
            seen.add(current)
            if current in self.excluded:
                return False
            node = self.nodes_by_id.get(current)
            if node is None or not node.visible:
                return False
            current = node.parent_id
        return True


def _mark_descendants(
    excluded: dict[int, str],
    children_by_id: Mapping[int, tuple[int, ...]],
    root_id: int,
    reason: str,
) -> None:
    stack = list(children_by_id.get(root_id, ()))
    seen: set[int] = {root_id}
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        excluded.setdefault(current, reason)
        stack.extend(children_by_id.get(current, ()))


def _detect_cycles(
    rows: Sequence[MenuRowData],
    nodes_by_id: Mapping[int, MenuRowData],
    excluded: Mapping[int, str],
) -> set[int]:
    cycles: set[int] = set()
    for row in rows:
        if row.id in excluded or row.id in cycles:
            continue
        chain: list[int] = []
        index_by_id: dict[int, int] = {}
        current: int | None = row.id
        while current is not None and current not in excluded:
            node = nodes_by_id.get(current)
            if node is None:
                break
            if current in index_by_id:
                cycles.update(chain[index_by_id[current] :])
                break
            index_by_id[current] = len(chain)
            chain.append(current)
            current = node.parent_id
    return cycles


def _collect_children(
    rows: Sequence[MenuRowData],
) -> dict[int, tuple[int, ...]]:
    grouped: dict[int, list[int]] = {}
    for row in rows:
        if row.parent_id is not None:
            grouped.setdefault(row.parent_id, []).append(row.id)
    return {parent: tuple(ids) for parent, ids in grouped.items()}


def _collect_warnings(
    rows: Sequence[MenuRowData],
    duplicate_codes: set[str],
    missing_parent_codes: list[str],
    cycle_codes: list[str],
    cycle_descendant_codes: list[str],
) -> tuple[StructureWarning, ...]:
    warnings: list[StructureWarning] = []
    for code in sorted(duplicate_codes):
        warnings.append(StructureWarning(code=code, reason="DUPLICATE_CODE"))
    for code in missing_parent_codes:
        warnings.append(StructureWarning(code=code, reason="MISSING_PARENT"))
    for code in cycle_codes:
        warnings.append(StructureWarning(code=code, reason="CYCLE"))
    for code in cycle_descendant_codes:
        warnings.append(StructureWarning(code=code, reason="CYCLE_DESCENDANT"))
    deduped: dict[tuple[str, str], StructureWarning] = {}
    for warning in warnings:
        deduped.setdefault((warning.code, warning.reason), warning)
    ordered = sorted(deduped.values(), key=lambda item: (item.code, item.reason))
    return tuple(ordered)


def analyzeMenuStructure(rows: Iterable[MenuRowData]) -> MenuStructure:
    """对 menu_config 全量行做异常检测与可见性判定（不查库）。"""
    ordered_rows = tuple(sorted(rows, key=lambda row: (row.sort_order, row.id)))
    nodes_by_id = {row.id: row for row in ordered_rows}
    parent_by_id = {row.id: row.parent_id for row in ordered_rows}
    children_by_id = _collect_children(ordered_rows)
    excluded: dict[int, str] = {}

    counts = Counter(row.code for row in ordered_rows)
    duplicate_codes = {code for code, count in counts.items() if count > 1}
    for row in ordered_rows:
        if row.code in duplicate_codes:
            excluded.setdefault(row.id, "DUPLICATE_CODE")
    for row in ordered_rows:
        if row.id in excluded and excluded[row.id] == "DUPLICATE_CODE":
            _mark_descendants(excluded, children_by_id, row.id, "DUPLICATE_CODE")

    missing_parent_codes: list[str] = []
    for row in ordered_rows:
        if row.parent_id is not None and row.parent_id not in nodes_by_id:
            if row.id not in excluded:
                excluded[row.id] = "MISSING_PARENT"
                missing_parent_codes.append(row.code)
            _mark_descendants(excluded, children_by_id, row.id, "MISSING_PARENT")

    cycle_ids = _detect_cycles(ordered_rows, nodes_by_id, excluded)
    cycle_codes: list[str] = []
    for row in ordered_rows:
        if row.id in cycle_ids:
            excluded[row.id] = "CYCLE"
            cycle_codes.append(row.code)
    cycle_descendant_codes: list[str] = []
    for cycle_id in sorted(cycle_ids):
        stack = list(children_by_id.get(cycle_id, ()))
        seen: set[int] = set(cycle_ids)
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            node = nodes_by_id.get(current)
            if node is not None and current not in excluded:
                excluded[current] = "CYCLE_DESCENDANT"
                cycle_descendant_codes.append(node.code)
            stack.extend(children_by_id.get(current, ()))

    unique_by_code: dict[str, MenuRowData] = {}
    for row in ordered_rows:
        if row.id in excluded:
            continue
        unique_by_code.setdefault(row.code, row)

    warnings = _collect_warnings(
        ordered_rows,
        duplicate_codes,
        missing_parent_codes,
        cycle_codes,
        cycle_descendant_codes,
    )
    return MenuStructure(
        rows=ordered_rows,
        nodes_by_id=MappingProxyType(nodes_by_id),
        unique_by_code=MappingProxyType(unique_by_code),
        excluded=MappingProxyType(excluded),
        warnings=warnings,
        parent_by_id=MappingProxyType(parent_by_id),
        children_by_id=MappingProxyType(children_by_id),
        all_leaf_codes=frozenset(
            row.code for row in ordered_rows if row.path is not None
        ),
    )
