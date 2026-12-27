"""旧 GET /menu-config 兼容投影（NAV-02）。

- 迁移前：由各端点沿用旧 ``list_sections``（行为不变）。
- 迁移后：用 ``nav_config_v1.json`` 的 ``legacyParents`` 把**同一份实时有效
  叶码 E(user)** 分组回旧两级 DTO（synthetic section 元数据取旧 seed 冻结值），
  叶子字段沿用 DB 当前值。旧快照不参与权限计算 ⇒ 撤权后立即可见。
- 缺失旧父级投影的叶 fail-closed 跳过并记日志（不猜测归属）；NAV-07 可用
  ``nav_metadata.legacyProjectionMissingCodes`` 在切换前检查缺口并禁止切换。
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.role_codes import parse_role_codes
from app.schemas.menu_config import MenuConfigRead, MenuItemRead, MenuSectionRead
from app.services.menu_structure import MenuRowData, MenuStructure
from app.services.menu_visibility import resolveMenuAccess
from app.services.nav_metadata import LegacySectionMeta, NavConfig, loadNavConfig

if TYPE_CHECKING:  # pragma: no cover
    from app.dependencies import CurrentUser

logger = logging.getLogger(__name__)

__all__ = ["buildLegacyMenuConfig", "isMigratedMenuTree"]


def isMigratedMenuTree(structure: MenuStructure, config: NavConfig) -> bool:
    """DB 是否已完成中心树迁移（存在注册中心根行 center.*, path=NULL）。"""
    return any(
        row.parent_id is None
        and row.path is None
        and row.code in config.centers
        for row in structure.rows
    )


def _toItem(row: MenuRowData) -> MenuItemRead:
    return MenuItemRead(
        code=row.code,
        label_key=row.label_key,
        icon_code=row.icon_code,
        sort_order=row.sort_order,
        permission_code=row.permission_code,
        roles=parse_role_codes(row.roles),
        path=row.path,
    )


def _groupByOldParent(
    structure: MenuStructure,
    config: NavConfig,
    codes: Iterable[str],
) -> dict[str, list[MenuRowData]]:
    grouped: dict[str, list[MenuRowData]] = {}
    for code in sorted(set(codes)):
        row = structure.unique_by_code.get(code)
        if row is None or row.path is None:
            continue
        oldParent = config.legacy_parents.get(code)
        if oldParent is None or oldParent not in config.legacy_sections:
            logger.warning(
                "legacy menu projection missing oldParent code=%s oldParent=%s",
                code,
                oldParent,
            )
            continue
        grouped.setdefault(oldParent, []).append(row)
    return grouped


def _toSection(section: LegacySectionMeta, rows: list[MenuRowData]) -> MenuSectionRead:
    return MenuSectionRead(
        code=section.code,
        label_key=section.label_key,
        icon_code=section.icon_code,
        sort_order=section.sort_order,
        permission_code=section.permission_code,
        roles=list(section.roles),
        path=None,
        children=[_toItem(row) for row in sorted(rows, key=lambda r: (r.sort_order, r.id))],
    )


def buildLegacyMenuConfig(
    structure: MenuStructure,
    config: NavConfig,
    codes: Iterable[str],
    *,
    version: str,
) -> MenuConfigRead:
    grouped = _groupByOldParent(structure, config, codes)
    sections = [
        _toSection(config.legacy_sections[sectionCode], rows)
        for sectionCode, rows in sorted(
            grouped.items(),
            key=lambda item: (
                config.legacy_sections[item[0]].sort_order,
                item[0],
            ),
        )
    ]
    return MenuConfigRead(version=version, sections=sections)


async def buildLegacyMenuConfigForUser(
    session: AsyncSession,
    *,
    user: CurrentUser,
    structure: MenuStructure,
    version: str,
) -> MenuConfigRead:
    access = await resolveMenuAccess(session, user=user, structure=structure)
    return buildLegacyMenuConfig(
        structure, loadNavConfig(), access.codes, version=version
    )
