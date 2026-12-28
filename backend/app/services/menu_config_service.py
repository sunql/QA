"""菜单配置服务。

list_sections() 单查询 + 内存分组构造嵌套结构；MenuAdminService 提供管理 CRUD。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.domain.models import PermissionGrant
from app.domain.role_codes import parse_role_codes
from app.models.home_favorite import UserMenuFavorite
from app.models.menu_config import MenuConfig
from app.schemas.menu_config import (
    MenuConfigCreate,
    MenuConfigRead,
    MenuConfigTreeNode,
    MenuConfigUpdate,
    MenuItemRead,
    MenuRowRead,
    MenuSectionRead,
)
from app.services.menu_admin_validation import (
    formatMenuIssues,
    isLegacyRootRow,
    menuNodeKind,
    validateMenuTree,
)
from app.services.menu_structure import MenuRowData, analyzeMenuStructure
from app.services.outbox_service import OutboxService

#: 菜单管理写事务的 PG advisory lock 键（固定 int64，跨进程串行化）。
_MENU_ADMIN_LOCK_KEY = 20260404


class MenuConfigError(RuntimeError):
    """菜单配置结构错误基类。"""


class MenuConfigDuplicateError(MenuConfigError):
    """code 列出现重复。"""


class MenuConfigStructureError(MenuConfigError):
    """一级类填了 path 或叶子项缺 path。"""


class MenuConfigService:
    """菜单数据访问与组装。"""

    DEFAULT_VERSION = "2026-09-01"

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_sections(
        self,
        *,
        version: str = DEFAULT_VERSION,
        allowed_codes: frozenset[str] | None = None,
    ) -> MenuConfigRead:
        """返回菜单树。allowed_codes 非空时：叶子项只保留 code ∈ allowed_codes，
        且该集合为空 → 不显示任何菜单；None → 返回全部可见项（admin / 无过滤）。
        """
        stmt = (
            select(MenuConfig)
            .where(MenuConfig.visible.is_(True))
            .order_by(MenuConfig.sort_order, MenuConfig.id)
        )
        rows = (await self._session.execute(stmt)).scalars().all()

        # Duplicate-code guard
        seen_codes: set[str] = set()
        for row in rows:
            if row.code in seen_codes:
                raise MenuConfigDuplicateError(f"menu_config duplicate code: {row.code}")
            seen_codes.add(row.code)

        # Group by parent_id
        section_rows: list[MenuConfig] = []
        children_by_parent: dict[int, list[MenuConfig]] = {}
        for row in rows:
            if row.parent_id is None:
                section_rows.append(row)
            else:
                children_by_parent.setdefault(row.parent_id, []).append(row)

        sections: list[MenuSectionRead] = []
        for srow in section_rows:
            if srow.path is not None:
                raise MenuConfigStructureError(
                    f"section {srow.code!r} must have path=None (got {srow.path!r})"
                )
            # 旧 DTO 只允许两层：children 必为叶子（path 非空）；嵌套组不下沉也不拍平
            kids = [c for c in children_by_parent.get(srow.id, []) if c.path is not None]
            if allowed_codes is not None:
                kids = [c for c in kids if c.code in allowed_codes]
                if not kids:
                    continue  # 无可见叶子项的一级类不展示
            sections.append(
                MenuSectionRead(
                    code=srow.code,
                    label_key=srow.label_key,
                    icon_code=srow.icon_code,
                    sort_order=srow.sort_order,
                    permission_code=srow.permission_code,
                    roles=parse_role_codes(srow.roles),
                    path=None,
                    children=[_to_item(child) for child in kids],
                )
            )
        return MenuConfigRead(version=version, sections=sections)

    async def list_admin_rows(self) -> list[MenuRowRead]:
        """管理页全量扁平列表（含不可见项），供菜单管理 / 授权勾选树使用。

        NAV-04 增补：kind / legacy_root / has_grants / favorite_count。
        """
        rows = (
            await self._session.execute(
                select(MenuConfig).order_by(MenuConfig.sort_order, MenuConfig.id)
            )
        ).scalars().all()
        child_counts: dict[int, int] = {}
        code_by_id: dict[int, str] = {}
        for row in rows:
            code_by_id[row.id] = row.code
            if row.parent_id is not None:
                child_counts[row.parent_id] = child_counts.get(row.parent_id, 0) + 1
        grant_counts = {
            code: int(count)
            for code, count in (
                await self._session.execute(
                    select(PermissionGrant.menu_code, func.count()).group_by(
                        PermissionGrant.menu_code
                    )
                )
            ).all()
        }
        favorite_counts = {
            code: int(count)
            for code, count in (
                await self._session.execute(
                    select(UserMenuFavorite.menu_code, func.count()).group_by(
                        UserMenuFavorite.menu_code
                    )
                )
            ).all()
        }
        return [
            MenuRowRead(
                id=row.id,
                code=row.code,
                parent_id=row.parent_id,
                parent_code=code_by_id.get(row.parent_id) if row.parent_id else None,
                label_key=row.label_key,
                icon_code=row.icon_code,
                sort_order=row.sort_order,
                path=row.path,
                permission_code=row.permission_code,
                visible=row.visible,
                has_children=child_counts.get(row.id, 0) > 0,
                kind=menuNodeKind(row.path, row.parent_id),
                legacy_root=isLegacyRootRow(row.path, row.parent_id, row.code),
                has_grants=grant_counts.get(row.code, 0) > 0,
                favorite_count=favorite_counts.get(row.code, 0),
            )
            for row in rows
        ]

    async def leaf_codes(self, *, only_visible: bool = True) -> frozenset[str]:
        """所有叶子项 code（path 非空）。

        ``only_visible=True`` 时：自身与**任意深度祖先**都 visible=true，
        且不在重复码/缺父/环的异常子树中（NAV-02：修复旧实现对 path NULL
        节点置 parent=NULL 导致的三级截断；异常隔离由 menu_structure 统一判定）。
        """
        result = await self._session.execute(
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
        structure = analyzeMenuStructure(rows)
        if not only_visible:
            return structure.all_leaf_codes
        return frozenset(
            row.code
            for row in structure.unique_by_code.values()
            if row.path is not None and structure.is_visible_chain(row.id)
        )

    async def list_menu_tree(self) -> list[MenuConfigTreeNode]:
        """返回菜单嵌套树（多根：所有 section；feat-menu-tree）。

        含不可见项 + 含 section 自身（与 /menu-config 的「侧边栏可见」语义
        独立）。一次性按 (sort_order, id) 排序后 Python 侧 O(n) 构建
        （id→节点 + 两趟：建节点、挂 children）。n≤几百行足够快。

    注意：seed 永远只造 2 层（section→item），但本方法对任意层 section 嵌
        套都安全——orphan 检测（parent_id 不在 nodes 里）把脏数据视为根。
        """
        rows = (
            await self._session.execute(
                select(MenuConfig).order_by(MenuConfig.sort_order, MenuConfig.id)
            )
        ).scalars().all()
        nodes: dict[int, MenuConfigTreeNode] = {}
        id_to_code: dict[int, str] = {}
        for r in rows:
            id_to_code[r.id] = r.code
            nodes[r.id] = MenuConfigTreeNode(
                code=r.code,
                label_key=r.label_key,
                icon_code=r.icon_code,
                sort_order=r.sort_order,
                path=r.path,
                permission_code=r.permission_code,
                visible=r.visible,
                parent_code=None,  # 第二趟 fill
                kind=menuNodeKind(r.path, r.parent_id),
                legacy_root=isLegacyRootRow(r.path, r.parent_id, r.code),
                children=[],
            )
        roots: list[MenuConfigTreeNode] = []
        for r in rows:
            node = nodes[r.id]
            if r.parent_id is None:
                roots.append(node)
            elif r.parent_id in nodes:
                parent = nodes[r.parent_id]
                parent.children.append(node)
                node.parent_code = parent.code
            # else: 缺父孤儿不提升为根、也不挂到任何节点（连同其子树不可达）
        return roots


def _to_item(row: MenuConfig) -> MenuItemRead:
    return MenuItemRead(
        code=row.code,
        label_key=row.label_key,
        icon_code=row.icon_code,
        sort_order=row.sort_order,
        permission_code=row.permission_code,
        roles=parse_role_codes(row.roles),
        path=row.path,
    )


def _row_payload(row: MenuConfig) -> dict:
    return {
        "id": row.id,
        "code": row.code,
        "parent_id": row.parent_id,
        "label_key": row.label_key,
        "icon_code": row.icon_code,
        "sort_order": row.sort_order,
        "path": row.path,
        "permission_code": row.permission_code,
        "visible": row.visible,
    }


class MenuAdminService:
    """菜单管理 CRUD（动态增删改菜单，admin only）。code 创建后不可变（权限授予以 code 为键）。

    NAV-04：create / update / delete 统一在**提交后的完整节点状态**上校验
    （``menu_admin_validation.validateMenuTree``）；移动前用
    ``SELECT ... FOR UPDATE`` 锁住全部菜单行，保证并发移动在同一事务内重读重验，
    失败不产生部分写入；删除守卫拒绝含子项 / 被授权 / 被收藏引用的节点。
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._outbox = OutboxService()

    async def _lockAllRows(self) -> list[MenuConfig]:
        """串行化菜单写事务并读取全量菜单行（事务内重读后统一校验）。

        1) 事务级 advisory lock：把 create/update/delete 全部串行化。仅靠
           ``SELECT ... FOR UPDATE`` 在 READ COMMITTED 下会被「新插入行」
           绕过（写事务 A 插入新中心并提交后，排队中的 B 仍看不到该行 ⇒
           第七/第八中心并发双写）。advisory lock 在独立语句中先取得，
           随后的 SELECT 才取快照 ⇒ 看得到前一个事务提交的增/删。
        2) 行锁：与其它按行加锁的路径互斥，保证读到的行状态不被并发修改。
        """
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": _MENU_ADMIN_LOCK_KEY},
        )
        result = await self._session.execute(
            select(MenuConfig).order_by(MenuConfig.id).with_for_update()
        )
        return list(result.scalars().all())

    @staticmethod
    def _fromOrm(row: MenuConfig) -> MenuRowData:
        return MenuRowData(
            id=row.id,
            code=row.code,
            parent_id=row.parent_id,
            label_key=row.label_key,
            icon_code=row.icon_code,
            sort_order=row.sort_order,
            path=row.path,
            permission_code=row.permission_code,
            roles=row.roles,
            visible=row.visible,
        )

    @staticmethod
    def _resolveParentRow(
        byCode: dict[str, MenuConfig], parentCode: str | None
    ) -> MenuConfig | None:
        if parentCode is None:
            return None
        parent = byCode.get(parentCode)
        if parent is None:
            raise NotFoundError(f"菜单不存在: {parentCode}")
        return parent

    @staticmethod
    def _assertValid(rows: list[MenuRowData]) -> None:
        issues = validateMenuTree(rows)
        if issues:
            raise ValidationError(formatMenuIssues(issues))

    async def create(self, dto: MenuConfigCreate, actor: CurrentUser) -> MenuConfig:
        """新增菜单节点。path 为空 → 目录（中心/分组）；否则为页面。"""
        rows = await self._lockAllRows()
        byCode = {row.code: row for row in rows}
        if dto.code in byCode:
            raise ConflictError(f"菜单 code 已存在: {dto.code}")
        parent = self._resolveParentRow(byCode, dto.parent_code)
        if parent is not None and parent.path is not None:
            raise ValidationError(f"父级必须是目录节点（中心/分组）：{dto.parent_code!r}")
        newId = max((row.id for row in rows), default=0) + 1
        candidate = MenuRowData(
            id=newId,
            code=dto.code,
            parent_id=parent.id if parent is not None else None,
            label_key=dto.label_key,
            icon_code=dto.icon_code,
            sort_order=dto.sort_order,
            path=dto.path,
            permission_code=dto.permission_code,
            roles=None,
            visible=dto.visible,
        )
        self._assertValid([*(self._fromOrm(row) for row in rows), candidate])

        row = MenuConfig(
            code=dto.code,
            parent_id=parent.id if parent is not None else None,
            label_key=dto.label_key,
            icon_code=dto.icon_code,
            sort_order=dto.sort_order,
            path=dto.path,
            permission_code=dto.permission_code,
            visible=dto.visible,
        )
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as e:
            await self._session.rollback()
            if "menu_config" in str(e.orig) and "unique" in str(e.orig).lower():
                raise ConflictError(f"菜单 code 已存在: {dto.code}") from e
            raise
        await self._outbox.enqueue(
            self._session,
            event_type="menu_created",
            entity_type="menu",
            entity_id=row.id,
            actor=actor.userId,
            payload={"before": None, "after": _row_payload(row)},
        )
        return row

    def _resolveUpdateTarget(
        self,
        row: MenuConfig,
        dto: MenuConfigUpdate,
        provided: set[str],
        byCode: dict[str, MenuConfig],
    ) -> tuple[int | None, str | None]:
        """计算提交后的 parent_id / path，并拦截非法改 path 与旧根移动。"""
        newPath = row.path
        if "path" in provided:
            newPath = dto.path
            if row.path is None and newPath is not None:
                raise ValidationError("目录节点不能改成页面（path 不可由空改为非空）")
            if row.path is not None and newPath is None:
                raise ValidationError("页面不能清空 path（会变成目录）")
        newParentId = row.parent_id
        if "parent_code" in provided:
            if dto.parent_code == row.code:
                raise ValidationError("parent 不能是自己")
            if (
                isLegacyRootRow(row.path, row.parent_id, row.code)
                and dto.parent_code is not None
            ):
                raise ValidationError(f"旧根（迁移存档）不能移动为子节点: {row.code}")
            parent = self._resolveParentRow(byCode, dto.parent_code)
            if parent is not None and parent.path is not None:
                raise ValidationError(
                    f"父级必须是目录节点（中心/分组）：{dto.parent_code!r}"
                )
            newParentId = parent.id if parent is not None else None
        return newParentId, newPath

    def _collectUpdateChanges(
        self,
        dto: MenuConfigUpdate,
        provided: set[str],
        newParentId: int | None,
        newPath: str | None,
    ) -> dict[str, object]:
        changes: dict[str, object] = {
            "parent_id": newParentId,
            "path": newPath,
        }
        if "label_key" in provided and dto.label_key is not None:
            changes["label_key"] = dto.label_key
        if "icon_code" in provided:
            changes["icon_code"] = dto.icon_code
        if "sort_order" in provided and dto.sort_order is not None:
            changes["sort_order"] = dto.sort_order
        if "permission_code" in provided:
            changes["permission_code"] = dto.permission_code
        if "visible" in provided and dto.visible is not None:
            changes["visible"] = dto.visible
        return changes

    async def update(
        self, code: str, dto: MenuConfigUpdate, actor: CurrentUser
    ) -> MenuConfig:
        """编辑菜单节点；补丁语义 + 提交后完整状态统一校验。"""
        rows = await self._lockAllRows()
        byCode = {row.code: row for row in rows}
        row = byCode.get(code)
        if row is None:
            raise NotFoundError(f"菜单不存在: {code}")
        before = _row_payload(row)
        provided = dto.model_fields_set
        if "code" in provided and dto.code is not None and dto.code != code:
            raise ValidationError("菜单 code 创建后不可变")

        newParentId, newPath = self._resolveUpdateTarget(row, dto, provided, byCode)
        changes = self._collectUpdateChanges(dto, provided, newParentId, newPath)
        candidate = [
            replace(self._fromOrm(r), **changes) if r.id == row.id else self._fromOrm(r)
            for r in rows
        ]
        self._assertValid(candidate)

        for field, value in changes.items():
            setattr(row, field, value)
        row.updated_time = datetime.now(UTC)
        await self._session.flush()
        await self._outbox.enqueue(
            self._session,
            event_type="menu_updated",
            entity_type="menu",
            entity_id=row.id,
            actor=actor.userId,
            payload={"before": before, "after": _row_payload(row)},
        )
        return row

    async def _assertDeletable(
        self, code: str, row: MenuConfig, rows: list[MenuConfig]
    ) -> None:
        hasChildren = any(r.parent_id == row.id for r in rows)
        if hasChildren:
            raise ConflictError(f"菜单含子项，请先删除子项: {code}")
        grantCount = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(PermissionGrant)
                    .where(PermissionGrant.menu_code == code)
                )
            ).scalar_one()
        )
        if grantCount:
            raise ConflictError(
                f"菜单仍被授权引用（{grantCount} 条授权），请先撤销授权后再删除: {code}"
            )
        favoriteCount = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(UserMenuFavorite)
                    .where(UserMenuFavorite.menu_code == code)
                )
            ).scalar_one()
        )
        if favoriteCount:
            raise ConflictError(
                f"菜单仍被收藏引用（{favoriteCount} 条收藏），请先清理收藏后再删除: {code}"
            )

    async def delete(self, code: str, actor: CurrentUser) -> None:
        """删除菜单节点。含子项 / 被授权 / 被收藏引用 → 409（防 FK 级联误删）。"""
        rows = await self._lockAllRows()
        row = next((r for r in rows if r.code == code), None)
        if row is None:
            raise NotFoundError(f"菜单不存在: {code}")
        await self._assertDeletable(code, row, rows)
        before = _row_payload(row)
        await self._session.delete(row)
        await self._session.flush()
        await self._outbox.enqueue(
            self._session,
            event_type="menu_deleted",
            entity_type="menu",
            entity_id=row.id,
            actor=actor.userId,
            payload={"before": before, "after": None},
        )
