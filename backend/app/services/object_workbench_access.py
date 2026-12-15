"""对象工作台的对象级授权判定（ONT-02）。

口径来源：P0-01 冻结的 ``p0-01-scope-v1``（``data_permission_object_scope.py``
的 docstring）——

- **对象授权 = 对象头类源表对应资产键的授权**：``BusinessObject.header_class_id``
  → ``OntologyClass.source_table`` → 结构化资产键。
- **未绑类（``header_class_id IS NULL``）或头类未绑源表 ⇒ 不可查询**，只能维护。
- **附属域不自动授权**（主附域只表归属）。

⚠️ **本模块是能力位判定（前端能否点「查实例」），不是执行层边界**：
真实查询仍走 ``data_access_guard`` / ``data_permission_resolver`` 的执行守卫。
因此这里复用**召回层同口径**的 ``filterClassesByAssetKeys``（其 docstring
明写「仅召回层收窄，不是安全边界」），避免另写一份匹配逻辑造成漂移。

**fail-closed**：身份缺失 / 授权集读不到 ⇒ 拒绝（不默认有权）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import DataSource, OntologyClass
from app.services.data_permission_asset_service import resolveEffectiveAssets
from app.services.data_permission_service import getDataPermissionService
from app.services.recall_datasource_filter import filterClassesByAssetKeys

logger = logging.getLogger(__name__)

#: 不可查询的原因码（前端直接展示）。
REASON_NO_BINDING = "对象未绑定主类"
REASON_NO_SOURCE_TABLE = "主类未绑定源表"
REASON_IDENTITY_UNKNOWN = "身份不可核验"
REASON_NO_DATASOURCE = "无已登记数据源"
REASON_NO_GRANT = "无该表的有效授权"


@dataclass(frozen=True)
class TableAccessDecision:
    """对象头表的可查询判定结果。"""

    allowed: bool
    reason: str


def splitSourceTable(sourceTable: str | None) -> tuple[str | None, str | None]:
    """``OWNER.TABLE`` → ``(owner, name)``；无 owner 段 ⇒ ``(None, name)``。"""
    if not sourceTable:
        return None, None
    segments = [
        segment.strip().strip('"`[]')
        for segment in str(sourceTable).split(".")
        if segment.strip()
    ]
    if not segments:
        return None, None
    name = segments[-1].upper()
    owner = segments[-2].upper() if len(segments) >= 2 else None
    return owner, name


async def _collectAssetKeys(
    session: AsyncSession, *, userId: int
) -> tuple[bool, frozenset[str]]:
    """跨全部已登记数据源收集调用方的有效资产键（并集）。

    Returns:
        ``(fullAccess, assetKeys)``。``fullAccess=True`` ⇒ admin 旁路或全表授权。
    """
    dataSources = (
        await session.execute(select(DataSource).order_by(DataSource.id))
    ).scalars().all()
    keys: set[str] = set()
    fullAccess = False
    for ds in dataSources:
        try:
            access = await resolveEffectiveAssets(
                session, user_id=userId, datasource_id=ds.id
            )
        except Exception:  # noqa: BLE001 - 授权读失败 ⇒ 保守跳过该源
            logger.warning(
                "对象工作台：解析资产授权失败 ds=%s", ds.id, exc_info=True
            )
            continue
        if access.fullAccess:
            fullAccess = True
        keys |= access.assets
    return fullAccess, frozenset(keys)


async def _legacyTableAllowed(
    session: AsyncSession, *, userId: int, owner: str | None, name: str
) -> bool:
    """旧口径（表名授权）是否放行：任一数据源上有全表授权或该表授权。"""
    service = getDataPermissionService()
    candidates = {name}
    if owner:
        candidates.add(f"{owner}.{name}")
    for ds in (
        await session.execute(select(DataSource).order_by(DataSource.id))
    ).scalars().all():
        try:
            access = await service.resolveEffective(
                session,
                user_id=userId,
                datasource_id=ds.id,
                # authoritative=True ⇒ 绕过进程内 TTL 缓存，直接读权威授权行。
                # 能力位判定要求「当前有效」而非「2 秒前的有效」⇒ 不能用缓存快照。
                authoritative=True,
            )
        except Exception:  # noqa: BLE001 - 授权读失败 ⇒ 保守跳过该源
            logger.warning(
                "对象工作台：解析表级授权失败 ds=%s", ds.id, exc_info=True
            )
            continue
        if access.fullAccess:
            return True
        if access.tables & candidates:
            return True
    return False


async def resolveObjectTableAccess(
    session: AsyncSession,
    *,
    headerClass: OntologyClass | None,
    userId: int | None,
) -> TableAccessDecision:
    """判定「当前主体能否查询该对象头表的实例」。

    Args:
        headerClass: 对象头表类（``None`` ⇒ 空绑定 ⇒ 不可查询）。
        userId: ``users.id``（``None`` ⇒ 身份不可核验 ⇒ 拒绝）。

    Returns:
        ``TableAccessDecision``。
    """
    if headerClass is None:
        return TableAccessDecision(False, REASON_NO_BINDING)
    if not headerClass.source_table:
        return TableAccessDecision(False, REASON_NO_SOURCE_TABLE)
    if userId is None:
        return TableAccessDecision(allowed=False, reason=REASON_IDENTITY_UNKNOWN)

    owner, name = splitSourceTable(headerClass.source_table)
    if not name:
        return TableAccessDecision(False, REASON_NO_SOURCE_TABLE)

    dataSourceCount = (
        await session.execute(select(DataSource.id).limit(1))
    ).first()
    if dataSourceCount is None:
        return TableAccessDecision(False, REASON_NO_DATASOURCE)

    fullAccess, assetKeys = await _collectAssetKeys(session, userId=userId)
    if fullAccess:
        return TableAccessDecision(True, "")
    if assetKeys:
        kept, _dropped = filterClassesByAssetKeys([headerClass], assetKeys)
        if kept:
            return TableAccessDecision(True, "")

    if await _legacyTableAllowed(
        session, userId=userId, owner=owner, name=name
    ):
        return TableAccessDecision(True, "")
    return TableAccessDecision(False, REASON_NO_GRANT)
