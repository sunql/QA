"""结构化资产授权的**读面**（P0-01 §T04/T05）。

本模块把 ``data_permission_asset_grant``（0206）解析成「某用户在某数据源上的
有效资产权限」，并提供执行层守卫要用的资产键集合与策略。

## 与旧读面的关系

旧读面 ``data_permission_service.resolveEffective`` 用**裸名**集合；
本模块用**资产键**集合。两者语义对齐但粒度不同：

- 旧口径：``{ORDER_DETAIL}``（跨 owner 混在一起 ⇒ 同名表不可区分）；
- 新口径：``{v1:UNKNOWN::PURCHASE:ORDER_DETAIL,
  v1:UNKNOWN::FINANCE:ORDER_DETAIL}``。

**迁移完成前两者并存**：守卫按 ``data_source`` 上的开关决定用哪一套
（见 ``data_access_guard``），避免一次性切换造成大面积 403。

## 三主体并集（口径不变）

用户直授 ∪ 角色授权 ∪ 组织授权 —— 与旧读面**逐字一致**（同主体合并规则
不变，见任务书「不改三主体并集语义」的边界要求）。

## 行/列策略

授权行可带 ``row_predicate`` / ``allowed_columns`` / ``masked_columns``。
解析时：

- 行谓词只允许「列名 + 绑定值」，``source=SELF`` 时值取当前主体的用户名
  （员工号）；
- 列允许集与脱敏规则按资产键聚合（同一资产被多个主体授权 ⇒ 取**并集**的
  允许列、最**严**的脱敏）。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.models import (
    DataPermissionAssetGrant,
    Role,
    UserOrganization,
    UserRole,
)
from app.models.rbac import ADMIN_ROLE_CODE
from app.services.data_asset_key import AssetKey, canonicalAssetKey, parseCanonicalAssetKey
from app.services.data_permission_contract import (
    ColumnMask,
    PermissionDecision,
    RowPredicate,
    SubjectRef,
)

logger = logging.getLogger(__name__)

#: 行谓词的 ``source`` 取值。
ROW_SOURCE_SELF = "SELF"
ROW_SOURCE_LITERAL = "LITERAL"

#: 行谓词允许的算子。
_ROW_OPERATORS = frozenset({"EQ", "IN", "NE"})

#: 行谓词列名的白名单（普通 SQL 标识符）。含空格/运算符/引号的 ⇒ 整条谓词丢弃。
_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_$#]*$")


@dataclass(frozen=True)
class EffectiveAssetAccess:
    """某用户在某数据源上的有效**资产级**权限。

    Attributes:
        userId: 主体用户 id。
        datasourceId: 数据源 id。
        fullAccess: True ⇒ 全表授权（任主体有 ``asset_key IS NULL`` 行，
            或 admin 旁路）。
        assets: 允许访问的资产键集合（**规范串**形态）。
        rowPredicates: 资产键 → 行谓词（同一资产多谓词 ⇒ 全部生效 ⇒ AND）。
        allowedColumns: 资产键 → 允许列集合（缺该键 ⇒ 不限制）。
        maskedColumns: 资产键 → 脱敏规则。
        grantSources: 资产键 → **解析来源**（兑现该键的主体类型集合）。

            ⚠️ 三主体并集**只留下结果、不留来源** ⇒ 「这个对象为什么对我可见」
            无法回答（审计与目录口径都需要）。本字段补上这一层：
            值域恒为 ``{"USER", "ROLE", "ORGANIZATION"}`` 的子集。

            **只记真正生效的来源**：行谓词绑不上的授权行被 fail-closed 跳过
            ⇒ **不**出现在本字段里（否则会把「没生效的授权」说成「生效来源」）。
    """

    user_id: int
    datasource_id: int
    fullAccess: bool
    assets: frozenset[str] = frozenset()
    rowPredicates: dict[str, tuple[RowPredicate, ...]] = field(default_factory=dict)
    allowedColumns: dict[str, frozenset[str]] = field(default_factory=dict)
    maskedColumns: dict[str, dict[str, ColumnMask]] = field(default_factory=dict)
    grantSources: dict[str, frozenset[str]] = field(default_factory=dict)

    def allowsAsset(self, assetKey: AssetKey) -> bool:
        """该资产是否在有效授权集内。"""
        if self.fullAccess:
            return True
        return canonicalAssetKey(assetKey) in self.assets

    def sourcesOf(self, assetKey: str) -> frozenset[str]:
        """某资产键的**解析来源**（空集 ⇒ 该键不在有效授权集内）。"""
        return self.grantSources.get(assetKey, frozenset())


async def resolveEffectiveAssets(
    session: AsyncSession,
    *,
    user_id: int,
    datasource_id: int,
    username: str = "",
) -> EffectiveAssetAccess:
    """解析用户的有效资产权限（三主体并集 + admin 旁路）。

    Args:
        session: 元数据库会话。
        user_id: ``users.id``。
        datasource_id: 数据源 id。
        username: 当前主体的用户名（行谓词 ``source=SELF`` 时作为绑定值）。

    Returns:
        ``EffectiveAssetAccess``。零授权行 ⇒ ``fullAccess=False`` 且
        ``assets`` 为空集（**fail-closed 的起点**：不等于全表）。
    """
    roleRows = (
        await session.execute(
            select(UserRole.role_id, Role.code)
            .join(Role, Role.id == UserRole.role_id)
            .where(UserRole.user_id == user_id)
        )
    ).all()
    roleIds = [roleId for roleId, _ in roleRows]
    isAdmin = any(code == ADMIN_ROLE_CODE for _, code in roleRows)
    if isAdmin:
        return EffectiveAssetAccess(
            user_id=user_id,
            datasource_id=datasource_id,
            fullAccess=True,
        )

    orgIds = list(
        (
            await session.execute(
                select(UserOrganization.organization_id).where(
                    UserOrganization.user_id == user_id
                )
            )
        )
        .scalars()
        .all()
    )

    conditions = [
        and_(
            DataPermissionAssetGrant.subject_type == GrantSubjectType.USER.value,
            DataPermissionAssetGrant.subject_id == user_id,
        )
    ]
    if roleIds:
        conditions.append(
            and_(
                DataPermissionAssetGrant.subject_type == GrantSubjectType.ROLE.value,
                DataPermissionAssetGrant.subject_id.in_(roleIds),
            )
        )
    if orgIds:
        conditions.append(
            and_(
                DataPermissionAssetGrant.subject_type
                == GrantSubjectType.ORGANIZATION.value,
                DataPermissionAssetGrant.subject_id.in_(orgIds),
            )
        )

    rows = (
        await session.execute(
            select(DataPermissionAssetGrant).where(
                DataPermissionAssetGrant.datasource_id == datasource_id,
                or_(*conditions),
            )
        )
    ).scalars().all()

    return _mergeAssetGrants(
        rows, user_id=user_id, datasource_id=datasource_id, username=username
    )


def _mergeAssetGrants(
    rows: list[DataPermissionAssetGrant],
    *,
    user_id: int,
    datasource_id: int,
    username: str,
) -> EffectiveAssetAccess:
    """授权行 → 有效资产权限（三主体并集后的合并口径）。

    合并规则：

    - 任一行 ``asset_key IS NULL`` ⇒ **全表**授权；
    - 资产键集合取**并集**；
    - 同一资产的行谓词**全部**生效（AND）；
    - 允许列取**并集**（任一主体授权该列即可见）；
    - 脱敏规则取**最严**（FULL > PARTIAL > HASH）；
    - **解析来源**：同一键可由多个主体类型共同兑现 ⇒ 来源集合取并集。
    """
    assets: set[str] = set()
    rowPredicates: dict[str, list[RowPredicate]] = {}
    allowedColumns: dict[str, set[str]] = {}
    maskedColumns: dict[str, dict[str, ColumnMask]] = {}
    grantSources: dict[str, set[str]] = {}
    fullAccess = False

    for row in rows:
        if row.asset_key is None:
            fullAccess = True
            continue
        key = row.asset_key
        predicate = _parseRowPredicate(row.row_predicate, username=username)
        if predicate is not None:
            rowPredicates.setdefault(key, []).append(predicate)
        elif _hasRowPredicatePayload(row.row_predicate):
            # ⚠️ **声明了行谓词却绑不上**（典型：``source=SELF`` 但拿不到
            # ``username`` —— 例如调度 run 作用域只带 user_id+role_codes）
            # ⇒ **整条授权不生效**，而不是「丢弃谓词、保留全表读」。
            # 丢弃谓词会让用户看到整张表而非本人行 = fail-open，
            # 比直接拒绝危险得多。原则：歧义不扩权（任务书 T04/T06）。
            logger.warning(
                "资产授权行谓词无法绑定 ⇒ 按 fail-closed 跳过该授权 key=%s",
                key,
            )
            continue
        assets.add(key)
        # ⚠️ 只在**真正生效**的分支记来源（fail-closed 跳过的行不记）。
        grantSources.setdefault(key, set()).add(row.subject_type)
        columns = _parseAllowedColumns(row.allowed_columns)
        if columns is not None:
            allowedColumns.setdefault(key, set()).update(columns)
        for mask in _parseMaskedColumns(row.masked_columns):
            existing = maskedColumns.setdefault(key, {})
            current = existing.get(mask.column)
            if current is None or _maskSeverity(mask) > _maskSeverity(current):
                existing[mask.column] = mask

    return EffectiveAssetAccess(
        user_id=user_id,
        datasource_id=datasource_id,
        fullAccess=fullAccess,
        assets=frozenset(assets),
        rowPredicates={
            key: tuple(predicates) for key, predicates in rowPredicates.items()
        },
        allowedColumns={
            key: frozenset(columns) for key, columns in allowedColumns.items()
        },
        maskedColumns={key: dict(masks) for key, masks in maskedColumns.items()},
        grantSources={
            key: frozenset(sources) for key, sources in grantSources.items()
        },
    )


def _hasRowPredicatePayload(raw: Any) -> bool:
    """授权行是否**声明**了行谓词（哪怕内容非法）。

    区分三种情况，别把「没写谓词」误判成「写了但绑不上」：

    - ``None`` / 空 dict ⇒ 没声明 ⇒ 该资产按无行限制授权（合法）；
    - 非空但也非 dict ⇒ 脏值，按「声明了但不可解析」处理 ⇒ 拒绝（fail-closed）；
    - 非空 dict ⇒ 声明了 ⇒ 交给 ``_parseRowPredicate`` 判定能否绑定。
    """
    if raw is None:
        return False
    if isinstance(raw, dict):
        return bool(raw)
    return True


def _parseRowPredicate(
    raw: dict[str, Any] | None, *, username: str
) -> RowPredicate | None:
    """行谓词 JSON → ``RowPredicate``；脏值 ⇒ ``None``（不放宽 ⇒ 不加谓词）。

    ⚠️ **只接受列名 + 绑定值**：``column`` 必须是**合法标识符**（白名单正则），
    否则整条谓词丢弃。自由 SQL 片段（如 ``"1=1 OR 1=1"``）不在契约内 ——
    它会被拼进用户可控的查询里，等于开一个 SQL 注入面。
    """
    if not raw:
        return None
    column = raw.get("column")
    operator = raw.get("operator")
    source = raw.get("source", ROW_SOURCE_LITERAL)
    values = raw.get("values")
    if not isinstance(column, str) or not column.strip():
        return None
    if not _IDENTIFIER_PATTERN.fullmatch(column.strip()):
        return None
    if operator not in _ROW_OPERATORS:
        return None
    if not isinstance(values, list):
        return None
    bound = tuple(str(value) for value in values)
    if source == ROW_SOURCE_SELF:
        if not username:
            return None
        bound = (username,)
    if not bound:
        return None
    return RowPredicate(column=column.strip(), operator=operator, values=bound)


def _parseAllowedColumns(raw: list[str] | None) -> frozenset[str] | None:
    """允许列 JSON → 列名集合；``None`` ⇒ 不限制。"""
    if raw is None:
        return None
    if not isinstance(raw, list):
        return None
    return frozenset(
        str(column).strip().upper() for column in raw if str(column).strip()
    )


def _parseMaskedColumns(raw: list[dict[str, Any]] | None) -> tuple[ColumnMask, ...]:
    """脱敏规则 JSON → 规则元组；脏值跳过。"""
    if not raw or not isinstance(raw, list):
        return ()
    masks: list[ColumnMask] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        column = item.get("column")
        if not isinstance(column, str) or not column.strip():
            continue
        kind = item.get("kind", "FULL")
        if kind not in ("FULL", "PARTIAL", "HASH"):
            continue
        keepTail = item.get("keepTail", 0)
        try:
            keep = int(keepTail)
        except (TypeError, ValueError):
            keep = 0
        masks.append(
            ColumnMask(column=column.strip(), kind=kind, keepTail=max(0, keep))
        )
    return tuple(masks)


def _maskSeverity(mask: ColumnMask) -> int:
    """脱敏严��度（取最严时用）。FULL > PARTIAL > HASH。"""
    return {"HASH": 1, "PARTIAL": 2, "FULL": 3}.get(mask.kind, 0)


def assetsFromDecision(
    decision: PermissionDecision,
) -> frozenset[str]:  # pragma: no cover - 便捷别名
    """从契约结果取资产键集合。"""
    return decision.allowedAssets


def parseAssetKeyOf(row: DataPermissionAssetGrant) -> AssetKey | None:
    """授权行 → 资产键（``asset_key IS NULL`` ⇒ 全表授权 ⇒ ``None``）。"""
    if row.asset_key is None:
        return None
    return parseCanonicalAssetKey(row.asset_key)


def subjectFromUser(
    *,
    user_id: int | None,
    role_codes: frozenset[str],
    role_ids: frozenset[int],
    organization_ids: frozenset[int],
) -> SubjectRef:
    """组装契约主体（调用方从 DB 解析后传入）。"""
    return SubjectRef(
        userId=user_id,
        roleCodes=role_codes,
        roleIds=role_ids,
        organizationIds=organization_ids,
        isAdmin=ADMIN_ROLE_CODE in role_codes,
    )
