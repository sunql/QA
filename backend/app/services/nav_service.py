"""新用户导航服务（GET /api/v1/menu-config/navigation，version="nav-v1"）。

构树口径见 docs/nav/contract.md §4/§5/§8：
- 读取全量 menu_config（一次 SELECT）+ 版本化元数据 nav_config_v1.json；
- 结构异常（重复码/缺父/环/非注册中心根）fail-closed 排除并附 warnings；
- 只保留有效叶（resolveMenuAccess 同一 E(user)）及其祖先路径；
- 数据中心按可用视角过滤分组/投影；别名不新增授权；空集返回空树。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.navigation import (
    NavCenter,
    NavFocusTarget,
    NavGroup,
    NavigationRead,
    NavPage,
    NavPresentation,
    NavWarning,
)
from app.services.menu_structure import MenuRowData, MenuStructure, StructureWarning
from app.services.menu_visibility import MenuAccess, resolveMenuAccess
from app.services.nav_metadata import (
    NavConfig,
    NavLeafMeta,
    NavPresentationMeta,
    loadNavConfig,
)

if TYPE_CHECKING:  # pragma: no cover
    from app.dependencies import CurrentUser

logger = logging.getLogger(__name__)

NAV_VERSION = "nav-v1"
__all__ = ["NAV_VERSION", "buildNavigation"]


@dataclass(frozen=True)
class _LeafContext:
    row: MenuRowData
    meta: NavLeafMeta | None
    group_row: MenuRowData | None
    center_row: MenuRowData


def _validate_centers(
    structure: MenuStructure, config: NavConfig
) -> tuple[frozenset[int], list[StructureWarning]]:
    """根必须是注册中心 center.*（path=NULL）；旧分区/自定义根排除其子树。

    另隔离「无路径叶」：path=NULL 但既不是中心根也不是中心下的一级分组
    （如挂在分组下的 path=NULL 畸形节点）⇒ 子树排除 + OUTSIDE_CENTER。
    """
    outsideIds: set[int] = set()
    warnings: list[StructureWarning] = []
    starts: list[MenuRowData] = []
    for row in structure.rows:
        if row.id in structure.excluded:
            continue
        if row.parent_id is None:
            if row.path is not None or row.code not in config.centers:
                warnings.append(StructureWarning(code=row.code, reason="OUTSIDE_CENTER"))
                outsideIds.update(structure.subtree_ids(row.id))
            continue
        starts.append(row)
    for row in starts:
        if row.id in outsideIds or row.path is not None:
            continue
        parent = structure.nodes_by_id.get(row.parent_id)
        if parent is None:
            continue
        isGroupUnderCenter = (
            parent.parent_id is None
            and parent.path is None
            and parent.code in config.centers
            and parent.id not in structure.excluded
        )
        if isGroupUnderCenter:
            continue
        warnings.append(StructureWarning(code=row.code, reason="OUTSIDE_CENTER"))
        outsideIds.update(structure.subtree_ids(row.id))
    return frozenset(outsideIds), warnings


def _resolveLeafPlacement(
    row: MenuRowData, structure: MenuStructure, config: NavConfig
) -> tuple[MenuRowData | None, MenuRowData] | None:
    """解析叶的物理 3 层位置：返回 (groupRow|None, centerRow)，非法返回 None。"""
    if row.parent_id is None:
        return None
    parent = structure.nodes_by_id.get(row.parent_id)
    if parent is None or parent.id in structure.excluded:
        return None
    if parent.parent_id is None and parent.path is None and parent.code in config.centers:
        return (None, parent)
    if parent.path is not None or parent.parent_id is None:
        return None
    center = structure.nodes_by_id.get(parent.parent_id)
    if (
        center is None
        or center.id in structure.excluded
        or center.path is not None
        or center.parent_id is not None
        or center.code not in config.centers
    ):
        return None
    return (parent, center)


def _canonicalPerspective(meta: NavLeafMeta | None) -> str | None:
    if meta is None:
        return None
    for presentation in meta.presentations:
        if presentation.canonical:
            return presentation.perspective
    return None


def _availablePerspectives(
    contexts: list[_LeafContext],
) -> dict[int, set[str]]:
    available: dict[int, set[str]] = {}
    for ctx in contexts:
        if ctx.meta is not None and ctx.meta.placement == "utility":
            continue
        perspective = _canonicalPerspective(ctx.meta)
        if perspective is not None:
            available.setdefault(ctx.center_row.id, set()).add(perspective)
    return available


def _perspectivesForCenter(
    center_code: str, available: set[str], config: NavConfig
) -> list[str]:
    centerMeta = config.centers.get(center_code)
    if centerMeta is None or not centerMeta.perspectives:
        return []
    return [item for item in centerMeta.perspectives if item in available]


def _defaultPerspective(perspectives: list[str]) -> str | None:
    if "business" in perspectives:
        return "business"
    if "technical" in perspectives:
        return "technical"
    return None


def _toFocusTarget(raw: object) -> NavFocusTarget | None:
    if not isinstance(raw, dict):
        return None
    return NavFocusTarget.model_validate(raw)


def _fallbackPresentation(row: MenuRowData, placement: str) -> NavPresentationMeta:
    return NavPresentationMeta(
        id=f"{row.code}#{placement}",
        perspective=None,
        canonical=True,
        group_code=None,
        label_key=None,
        focus_target=None,
        order=None,
    )


def _presentationsOf(ctx: _LeafContext) -> tuple[NavPresentationMeta, ...]:
    placement = ctx.meta.placement if ctx.meta is not None else "global"
    if ctx.meta is None or not ctx.meta.presentations:
        return (_fallbackPresentation(ctx.row, placement),)
    return ctx.meta.presentations


def _selectPresentations(
    ctx: _LeafContext, available: set[str], isPerspectiveCenter: bool
) -> list[NavPresentationMeta]:
    presentations = _presentationsOf(ctx)
    if isPerspectiveCenter:
        return [
            item
            for item in presentations
            if item.perspective is None or item.perspective in available
        ]
    return [item for item in presentations if item.canonical]


def _buildPage(
    ctx: _LeafContext, presentation: NavPresentationMeta
) -> NavPage:
    meta = ctx.meta
    placement = meta.placement if meta is not None else "global"
    labelKey = presentation.label_key or ctx.row.label_key
    sortOrder = (
        presentation.order
        if presentation.order is not None
        else (meta.order if meta is not None and meta.order is not None else ctx.row.sort_order)
    )
    focusTarget = _toFocusTarget(presentation.focus_target)
    presentationDto = NavPresentation(
        id=presentation.id,
        perspective=presentation.perspective,
        canonical=presentation.canonical,
        label_key=labelKey,
        focus_target=focusTarget,
    )
    return NavPage(
        code=ctx.row.code,
        label_key=labelKey,
        icon_code=ctx.row.icon_code,
        sort_order=int(sortOrder),
        path=ctx.row.path or "",
        placement=placement,  # type: ignore[arg-type]
        flag=meta.flag if meta is not None else None,
        presentation_id=presentation.id,
        canonical=presentation.canonical,
        alias_of=None if presentation.canonical else ctx.row.code,
        focus_target=focusTarget,
        presentations=[presentationDto],
    )


def _resolveProjectionGroup(
    ctx: _LeafContext,
    presentation: NavPresentationMeta,
    structure: MenuStructure,
) -> MenuRowData | None:
    if presentation.canonical or not presentation.group_code:
        return ctx.group_row
    group = structure.unique_by_code.get(presentation.group_code)
    if group is None or group.path is not None or group.id in structure.excluded:
        return None
    if group.parent_id != ctx.center_row.id:
        return None
    if not structure.is_visible_chain(group.id):
        return None
    return group


def _groupPerspectiveAllowed(
    group: MenuRowData, available: set[str], config: NavConfig
) -> bool:
    groupMeta = config.groups.get(group.code)
    if groupMeta is None or groupMeta.perspective is None:
        return True
    return groupMeta.perspective in available


def _attachPages(
    contexts: list[_LeafContext],
    structure: MenuStructure,
    config: NavConfig,
    availableByCenter: dict[int, set[str]],
) -> tuple[
    dict[int, list[NavPage]],
    dict[int, list[NavPage]],
    list[NavPage],
]:
    pagesByGroup: dict[int, list[NavPage]] = {}
    directByCenter: dict[int, list[NavPage]] = {}
    utilities: list[NavPage] = []
    for ctx in contexts:
        available = availableByCenter.get(ctx.center_row.id, set())
        centerMeta = config.centers.get(ctx.center_row.code)
        isPerspectiveCenter = bool(centerMeta and centerMeta.perspectives)
        if ctx.meta is not None and ctx.meta.placement == "utility":
            canonical = next(
                (item for item in _presentationsOf(ctx) if item.canonical),
                _presentationsOf(ctx)[0],
            )
            utilities.append(_buildPage(ctx, canonical))
            continue
        for presentation in _selectPresentations(ctx, available, isPerspectiveCenter):
            group = _resolveProjectionGroup(ctx, presentation, structure)
            if group is not None and not _groupPerspectiveAllowed(group, available, config):
                continue
            page = _buildPage(ctx, presentation)
            if group is None:
                if not presentation.canonical:
                    continue
                directByCenter.setdefault(ctx.center_row.id, []).append(page)
            else:
                pagesByGroup.setdefault(group.id, []).append(page)
    return pagesByGroup, directByCenter, utilities


def _pageSortKey(page: NavPage) -> tuple[int, str, str]:
    return (page.sort_order, page.code, page.presentation_id)


def _buildGroup(
    groupRow: MenuRowData,
    pages: list[NavPage],
    available: set[str],
    config: NavConfig,
) -> NavGroup:
    groupMeta = config.groups.get(groupRow.code)
    perspective = groupMeta.perspective if groupMeta is not None else None
    perspectives = [perspective] if perspective and perspective in available else []
    return NavGroup(
        code=groupRow.code,
        label_key=groupRow.label_key or (groupMeta.label_key if groupMeta else groupRow.code),
        sort_order=groupRow.sort_order,
        perspectives=perspectives,
        children=sorted(pages, key=_pageSortKey),
    )


def _buildCenters(
    contexts: list[_LeafContext],
    structure: MenuStructure,
    config: NavConfig,
    availableByCenter: dict[int, set[str]],
    pagesByGroup: dict[int, list[NavPage]],
    directByCenter: dict[int, list[NavPage]],
) -> list[NavCenter]:
    centerRows: dict[int, MenuRowData] = {}
    for ctx in contexts:
        if ctx.meta is not None and ctx.meta.placement == "utility":
            continue
        centerRows.setdefault(ctx.center_row.id, ctx.center_row)
    centers: list[NavCenter] = []
    for centerRow in sorted(centerRows.values(), key=lambda row: (row.sort_order, row.code)):
        centerMeta = config.centers[centerRow.code]
        available = availableByCenter.get(centerRow.id, set())
        perspectives = _perspectivesForCenter(centerRow.code, available, config)
        groupDtos: list[NavGroup] = []
        for groupRow in sorted(
            (
                structure.nodes_by_id[groupId]
                for groupId in pagesByGroup
                if structure.nodes_by_id[groupId].parent_id == centerRow.id
            ),
            key=lambda row: (row.sort_order, row.code),
        ):
            if not _groupPerspectiveAllowed(groupRow, available, config):
                continue
            groupDtos.append(
                _buildGroup(groupRow, pagesByGroup[groupRow.id], available, config)
            )
        children: list = list(groupDtos)
        for page in sorted(directByCenter.get(centerRow.id, []), key=_pageSortKey):
            children.append(page)
        children.sort(key=lambda item: (item.sort_order, 0 if item.kind == "group" else 1, item.code))
        if not children:
            continue
        centers.append(
            NavCenter(
                code=centerRow.code,
                label_key=centerRow.label_key,
                short_label_key=centerMeta.short_label_key,
                icon_code=(
                    centerRow.icon_code
                    if centerRow.icon_code is not None
                    else centerMeta.icon_code
                ),
                sort_order=centerRow.sort_order,
                perspectives=perspectives,
                default_perspective=_defaultPerspective(perspectives),
                children=children,
            )
        )
    return centers


def _collectWarnings(
    access: MenuAccess,
    config: NavConfig,
    contexts: list[_LeafContext],
    centerWarnings: list[StructureWarning],
    placementWarnings: list[StructureWarning],
    outsideIds: frozenset[int],
) -> list[NavWarning]:
    validCodes = {ctx.row.code for ctx in contexts}
    combined: list[StructureWarning] = list(access.structure.warnings)
    combined.extend(centerWarnings)
    combined.extend(placementWarnings)
    for warning in access.flag_warnings:
        row = access.structure.unique_by_code.get(warning.code)
        if row is None or row.id in outsideIds:
            continue
        if warning.code in validCodes or _resolveLeafPlacement(row, access.structure, config):
            combined.append(warning)
    deduped: dict[tuple[str, str], NavWarning] = {}
    for warning in combined:
        key = (warning.code, warning.reason)
        deduped.setdefault(key, NavWarning(code=warning.code, reason=warning.reason))
    orderedKeys = sorted(deduped, key=lambda pair: (pair[0], pair[1]))
    idsByCode: dict[str, list[int]] = {}
    for row in access.structure.rows:
        idsByCode.setdefault(row.code, []).append(row.id)
    for key in orderedKeys:
        logger.warning(
            "nav anomaly code=%s reason=%s rowIds=%s",
            key[0],
            key[1],
            idsByCode.get(key[0], []),
        )
    return [deduped[key] for key in orderedKeys]


async def buildNavigation(session: AsyncSession, *, user: CurrentUser) -> NavigationRead:
    """构建当前用户的新导航响应（只读；单次结构查询 + 权限查询）。"""
    config = loadNavConfig()
    access = await resolveMenuAccess(session, user=user)
    structure = access.structure
    outsideIds, centerWarnings = _validate_centers(structure, config)
    contexts: list[_LeafContext] = []
    placementWarnings: list[StructureWarning] = []
    for code in sorted(access.codes):
        row = structure.unique_by_code.get(code)
        if row is None or row.path is None or row.id in outsideIds:
            continue
        placement = _resolveLeafPlacement(row, structure, config)
        if placement is None:
            placementWarnings.append(StructureWarning(code=code, reason="OUTSIDE_CENTER"))
            continue
        groupRow, centerRow = placement
        contexts.append(
            _LeafContext(
                row=row,
                meta=config.leaves.get(code),
                group_row=groupRow,
                center_row=centerRow,
            )
        )
    availableByCenter = _availablePerspectives(contexts)
    pagesByGroup, directByCenter, utilities = _attachPages(
        contexts, structure, config, availableByCenter
    )
    centers = _buildCenters(
        contexts, structure, config, availableByCenter, pagesByGroup, directByCenter
    )
    warnings = _collectWarnings(
        access, config, contexts, centerWarnings, placementWarnings, outsideIds
    )
    return NavigationRead(
        version=NAV_VERSION,
        config_version=config.config_version,
        centers=sorted(centers, key=lambda item: (item.sort_order, item.code)),
        utilities=sorted(utilities, key=_pageSortKey),
        warnings=warnings,
    )
