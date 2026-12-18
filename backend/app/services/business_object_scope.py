"""业务对象目录可见范围解析（D02 · ONT-01 消费 P0-01 契约）。

口径来源：``data_permission_object_scope.py``（``p0-01-scope-v1``）。

- 对象可见 = **可查询**（对象头类源表对应的完整资产键已授权）**或可维护**
  （具备对象维护权限，未绑类对象据此可见但不可查询）。
- 对象授权按数据源上下文解析：``BusinessObject.header_class_id`` →
  ``OntologyClass.source_table`` → 权威目录（``schema_cache``）→ 完整资产键；
  同一 source_table 在不同数据源下解析出不同 database 段的资产键 ⇒
  跨数据源/同名异 owner 不扩权。
- **fail-closed**：身份不可解析（非 admin 且无 dbUserId）或授权读取失败 ⇒
  该数据源不产生任何可见对象，**绝不回退全量**。
- 不引入跨请求缓存：每次请求按当前身份与权威授权行实时解析，撤权即时生效。

本模块只返回「可见/可查询/可维护 code 集合」，供目录 list/get 在响应组装前
过滤（统计、搜索、排序、分页均基于过滤后的集合）。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import DEFAULT_STUB_USER_ID, CurrentUser
from app.domain.models import (
    BusinessObject,
    DataSource,
    OntologyClass,
)
from app.models.rbac import ADMIN_ROLE_CODE
from app.services.data_asset_catalog import (
    defaultOwnerFor,
    loadDatasourceAssetCatalog,
)
from app.services.data_asset_key import (
    AssetKey,
    canonicalAssetKey,
    parseAssetKeyReference,
)
from app.services.data_permission_asset_service import resolveEffectiveAssets
from app.services.data_permission_object_scope import (
    DirectoryObject,
    deriveObjectScope,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ObjectDirectoryScope:
    """目录可见范围解析结果（全部为 code 冻结集合）。"""

    visibleCodes: frozenset[str] = frozenset()
    queryableCodes: frozenset[str] = frozenset()
    maintenanceCodes: frozenset[str] = frozenset()


def _directoryObjects(objects: Sequence[BusinessObject]) -> list[DirectoryObject]:
    return [
        DirectoryObject(
            code=obj.code,
            headerClassId=obj.header_class_id,
            primaryDomainId=obj.primary_domain_id,
        )
        for obj in objects
    ]


async def _objectAssetKeysForDatasource(
    session: AsyncSession,
    *,
    datasource: DataSource,
    objects: Sequence[BusinessObject],
    classes: dict[int, OntologyClass],
) -> dict[str, frozenset[str]]:
    """按数据源上下文推导「对象 code → 必需资产键集合」。

    目录/授权读取失败 ⇒ 该数据源下所有对象都没有可查询键（fail-closed）。
    """
    try:
        catalog = await loadDatasourceAssetCatalog(
            session, datasourceId=datasource.id
        )
    except Exception:  # noqa: BLE001 - 目录不可读 ⇒ 不可查询（fail-closed）
        logger.warning(
            "对象目录：读取资产目录失败 ds=%s", datasource.id, exc_info=True
        )
        return {obj.code: frozenset() for obj in objects}

    dialect = str(getattr(datasource.type, "value", datasource.type))
    defaultOwners = defaultOwnerFor(
        dialect=dialect,
        username=datasource.username or "",
        database=datasource.database_name or "",
        catalog=catalog,
    )
    keyMap: dict[str, frozenset[str]] = {}
    for obj in objects:
        keys: set[str] = set()
        headerClass = (
            classes.get(obj.header_class_id) if obj.header_class_id else None
        )
        sourceTable = headerClass.source_table if headerClass is not None else None
        if sourceTable:
            ref = parseAssetKeyReference(sourceTable, dialect=dialect)
            if ref is not None:
                entry = catalog.resolve(
                    ref.name,
                    owner=ref.owner or None,
                    defaultOwners=defaultOwners,
                )
                if entry is not None:
                    keys.add(
                        canonicalAssetKey(
                            AssetKey(
                                datasourceId=datasource.id,
                                database=datasource.database_name or "",
                                owner=entry.owner,
                                objectType=entry.objectType,
                                name=entry.name,
                            )
                        )
                    )
        keyMap[obj.code] = frozenset(keys)
    return keyMap


def hasMaintenanceGrant(user: CurrentUser) -> bool:
    """调用方是否具备**维护权**（= admin 且身份可核验）。

    与 ``resolveObjectDirectoryScope`` 的 admin 判定**同口径**（角色含 admin 且
    身份可核验：dbUserId 命中或本地默认桩）⇒ 伪造 ``X-User-Id`` +
    ``X-User-Roles: admin`` 查无 DB 账号时**不授**维护权。

    与范围服务的区别：本函数**不依赖对象清单** ⇒ 空目录时「新建第一个对象」
    也能正确判定（范围服务在空清单下返回空范围，无法据此判定新建）。
    """

    roles = tuple(user.roles or ())
    if ADMIN_ROLE_CODE not in roles:
        return False
    return user.dbUserId is not None or user.userId == DEFAULT_STUB_USER_ID


async def resolveObjectDirectoryScope(
    session: AsyncSession,
    *,
    user: CurrentUser,
    objects: Sequence[BusinessObject],
) -> ObjectDirectoryScope:
    """解析当前主体对给定业务对象集合的目录可见范围。"""
    ordered = tuple(sorted(objects, key=lambda item: item.code))
    if not ordered:
        return ObjectDirectoryScope()

    roles = tuple(user.roles or ())
    # admin 旁路只在身份可核验时生效：DB 账号（dbUserId）或本地默认桩
    # （无头请求的 dev/test 默认身份）。伪造 X-User-Id + X-User-Roles: admin
    # 查无 DB 账号 ⇒ 不授 admin（不回落全量）。
    isAdmin = ADMIN_ROLE_CODE in roles and (
        user.dbUserId is not None or user.userId == DEFAULT_STUB_USER_ID
    )
    canMaintain = isAdmin
    if not isAdmin and user.dbUserId is None:
        # 身份不可解析 ⇒ 无授权（不回落 admin / 不回落全量）
        return ObjectDirectoryScope()

    dataSources = list(
        (
            await session.execute(select(DataSource).order_by(DataSource.id))
        ).scalars().all()
    )
    if not dataSources:
        if not isAdmin:
            return ObjectDirectoryScope()
        codes = frozenset(obj.code for obj in ordered)
        return ObjectDirectoryScope(
            visibleCodes=codes,
            queryableCodes=frozenset(),
            maintenanceCodes=codes,
        )

    classes = {
        cls.id: cls
        for cls in (
            await session.execute(select(OntologyClass))
        ).scalars().all()
    }
    directoryObjects = _directoryObjects(ordered)
    queryable: set[str] = set()
    maintenance: set[str] = set()

    for datasource in dataSources:
        keyMap = await _objectAssetKeysForDatasource(
            session,
            datasource=datasource,
            objects=ordered,
            classes=classes,
        )
        if isAdmin:
            fullAccess = True
            granted: frozenset[str] = frozenset()
        else:
            try:
                access = await resolveEffectiveAssets(
                    session,
                    user_id=user.dbUserId,  # type: ignore[arg-type]
                    datasource_id=datasource.id,
                    username=user.userId,
                )
            except Exception:  # noqa: BLE001 - 授权读失败 ⇒ 该源保守跳过
                logger.warning(
                    "对象目录：解析资产授权失败 ds=%s user=%s",
                    datasource.id,
                    user.dbUserId,
                    exc_info=True,
                )
                continue
            fullAccess = access.fullAccess
            granted = access.assets
        scope = deriveObjectScope(
            directoryObjects,
            objectAssetKeys=keyMap,
            grantedAssetKeys=granted,
            fullAccess=fullAccess,
            canMaintain=canMaintain,
        )
        queryable.update(scope.queryableCodes)
        maintenance.update(scope.maintenanceCodes)

    visible = queryable | maintenance
    return ObjectDirectoryScope(
        visibleCodes=frozenset(visible),
        queryableCodes=frozenset(queryable),
        maintenanceCodes=frozenset(maintenance),
    )
