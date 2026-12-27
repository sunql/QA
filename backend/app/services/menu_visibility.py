"""菜单可见性判定（唯一判定落点，NAV-02 升级为「有效叶码」口径）。

**为什么唯一**：``GET /api/v1/menu-config``（旧侧边栏）、新导航
``GET /api/v1/menu-config/navigation``、首页收藏（``/api/v1/home/favorites``）
必须对「同一用户看到哪些菜单」给出同一份答案 ⇒ 三处都走本模块。

判定规则（contract.md §5.1）::

    E(user) = { code ∈ LEAVES | code ∈ AUTH(user)
                              ∧ 自身及任意深度祖先 visible=true
                              ∧ 结构异常未排除（重复码/缺父/环）
                              ∧ FLAG(row) 对应功能开关开启 }

- ``AUTH``：admin 角色或 stub 回退（``dbUserId is None``）⇒ 全部 DB 叶码；
  否则 ``PermissionService.computeEffective``（direct ∪ role ∪ org）。
- ``LEAVES``：DB 中 ``path IS NOT NULL`` 的真实行；元数据多出的 code 永不产生授权。
- 空集 ≠ 全部：无授权/全隐藏 ⇒ 空集合。
- admin 同样受 visual/开关约束（只跳过 grant 过滤）。
- 未知 flag ⇒ fail-closed 排除（新导航附 ``UNKNOWN_FLAG`` 告警）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.models.menu_config import MenuConfig
from app.models.rbac import ADMIN_ROLE_CODE
from app.services.menu_structure import (
    MenuRowData,
    MenuStructure,
    StructureWarning,
    analyzeMenuStructure,
)
from app.services.nav_metadata import flagPolicy, loadNavConfig
from app.services.permission_service import PermissionService

if TYPE_CHECKING:  # pragma: no cover —— 仅类型标注，避免运行期 import 环
    from app.dependencies import CurrentUser

__all__ = [
    "MenuAccess",
    "loadMenuStructure",
    "resolveMenuAccess",
    "resolveVisibleMenuCodes",
]


@dataclass(frozen=True)
class MenuAccess:
    codes: frozenset[str]
    structure: MenuStructure
    flag_warnings: tuple[StructureWarning, ...]


async def loadMenuStructure(session: AsyncSession) -> MenuStructure:
    """一次 SELECT 读取全部 menu_config 行并做结构分析（无逐节点查询）。"""
    result = await session.execute(
        select(
            MenuConfig.id,
            MenuConfig.code,
            MenuConfig.parent_id,
            MenuConfig.label_key,
            MenuConfig.icon_code,
            MenuConfig.sort_order,
            MenuConfig.path,
            MenuConfig.permission_code,
            MenuConfig.roles,
            MenuConfig.visible,
        ).order_by(MenuConfig.sort_order, MenuConfig.id)
    )
    rows = [
        MenuRowData(
            id=rowId,
            code=code,
            parent_id=parentId,
            label_key=labelKey,
            icon_code=iconCode,
            sort_order=sortOrder,
            path=path,
            permission_code=permissionCode,
            roles=roles,
            visible=visible,
        )
        for rowId, code, parentId, labelKey, iconCode, sortOrder, path, permissionCode, roles, visible in result.all()
    ]
    return analyzeMenuStructure(rows)


async def _authorizedLeafCandidates(
    session: AsyncSession,
    *,
    user: CurrentUser,
    structure: MenuStructure,
) -> frozenset[str]:
    allLeaf = structure.all_leaf_codes
    if user.dbUserId is None or ADMIN_ROLE_CODE in (user.roles or ()):
        return frozenset(
            code
            for code, row in structure.unique_by_code.items()
            if row.path is not None
        )
    effective = await PermissionService().computeEffective(
        session, user.dbUserId, all_menu_codes=allLeaf
    )
    return frozenset(effective.menu_codes)


async def resolveMenuAccess(
    session: AsyncSession,
    *,
    user: CurrentUser,
    structure: MenuStructure | None = None,
) -> MenuAccess:
    """当前用户的有效叶码 + 结构 + 未知开关告警（唯一判定入口）。"""
    resolvedStructure = structure or await loadMenuStructure(session)
    candidates = await _authorizedLeafCandidates(
        session, user=user, structure=resolvedStructure
    )
    settings = getSettings()
    metadata = loadNavConfig()
    effectiveCodes: set[str] = set()
    flagWarnings: list[StructureWarning] = []
    for code in sorted(candidates):
        row = resolvedStructure.unique_by_code.get(code)
        if row is None or row.path is None:
            continue
        if not resolvedStructure.is_visible_chain(row.id):
            continue
        leafMeta = metadata.leaves.get(code)
        policy = flagPolicy(leafMeta.flag if leafMeta is not None else None, settings)
        if policy == "allowed":
            effectiveCodes.add(code)
        elif policy == "unknown":
            flagWarnings.append(StructureWarning(code=code, reason="UNKNOWN_FLAG"))
    return MenuAccess(
        codes=frozenset(effectiveCodes),
        structure=resolvedStructure,
        flag_warnings=tuple(sorted(flagWarnings, key=lambda item: item.code)),
    )


async def resolveVisibleMenuCodes(
    session: AsyncSession,
    *,
    user: CurrentUser,
) -> set[str]:
    """当前用户可见（有效）的菜单叶码集合。"""
    access = await resolveMenuAccess(session, user=user)
    return set(access.codes)
