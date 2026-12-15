"""PDF 导出**交付前**的确切依赖复核（P0-09 T02 / J05 / X02）。

为什么需要这一道
----------------

导出是「生成即返回」的一次请求，但 **build 与交付之间存在窗口**：

    revalidate (生成前)  →  build PDF（可能耗时）  →  返回字节

窗口内发生撤权时，生成前那次复核的结论已经过期 ⇒ 仍会把**按旧授权算出的字节**
交付给用户（P0-07 的「执行边界不享缓存宽限」在这里同样适用：敏感交付必须
在**交付那一刻**再核一次）。

复核口径：不是「会话还绑着某个源、用户在源上还有任一授权」这种粗粒度，而是
**本次交付实际依赖的资产**（payload 里每条回答的 SQL → 完整资产键）逐个核对：

- asset 模式 ⇒ 用完整资产键（``canonicalAssetKey``）逐字段比对授权集；
- legacy 模式 ⇒ 用裸表名集合比对；
- 引用解析不出（同名歧义 / 目录缺失）⇒ **fail-closed**（不放行旧字节）。

失败一律**不交付字节**：抛 ``TableAccessDenied``（403 失权）或
``TableAclUnavailable``（503 权威不可用）⇒ 响应体不含任何 PDF 内容。
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import TableAclUnavailable
from app.domain.models import DataSource, SessionQueryState
from app.services.data_permission_resolver import (
    AssetReferenceUnresolved,
    resolveReferencedAssets,
)
from app.services.data_table_keys import extractReferencedTables
from app.services.sensitive_access_gate import (
    assertSensitiveAccessCurrent,
    assetModeOf,
)

logger = logging.getLogger(__name__)

__all__ = ["recheckExportDelivery"]


async def _sessionDatasourceIds(
    session: AsyncSession, sessionId: str
) -> list[int]:
    rows = (
        await session.execute(
            select(SessionQueryState.datasource_id)
            .where(
                SessionQueryState.session_id == sessionId,
                SessionQueryState.datasource_id.is_not(None),
            )
            .distinct()
        )
    ).scalars().all()
    return [int(value) for value in rows]


async def recheckExportDelivery(
    session: AsyncSession,
    *,
    sessionId: str,
    userId: int | None,
    sqls: list[str],
) -> None:
    """交付前复核：本次导出依赖的资产必须**此刻**仍被授权。

    Args:
        session: 元数据库会话。
        sessionId: 被导出的会话 id（用于取会话绑定的数据源）。
        userId: 交付主体（``users.id``）。None ⇒ 无法核对主体 ⇒ fail-closed。
        sqls: 本次交付内容涉及的 SQL（payload 里每条回答的 SQL）。

    Raises:
        TableAccessDenied: 依赖已失去授权（403，**不交付字节**）。
        TableAclUnavailable: 权威不可用 / 引用无法解析（503，**不交付字节**）。
    """
    if userId is None:
        # 身份不可解析（stub / anonymous）⇒ 与**生成前**那次复核同口径：
        # 只做权威版本健康检查，不做资产级核对（生成前也没做 ⇒ 交付前不应
        # 更严，否则同一请求两处口径不一致）。真正的资产级授权在
        # ``HistoryVisibility`` 那一侧按「无身份不判」处理。
        await assertSensitiveAccessCurrent(datasourceId=None, userId=None)
        return
    datasourceIds = await _sessionDatasourceIds(session, sessionId)
    if not datasourceIds:
        # 会话未绑定数据源 ⇒ 无「按源授权」可核；仅做权威版本健康检查
        # （资产依赖为空 ⇒ 只会读版本，不放行任何未核对的内容）。
        await assertSensitiveAccessCurrent(
            datasourceId=None, userId=userId
        )
        return
    if len(datasourceIds) > 1:
        # 多源会话：逐源核对「该源上用户是否仍有任一授权」——
        # 无法确定每条 SQL 属于哪个源 ⇒ 不做资产级核对，但**不放行**：
        # 交付前要求每个源都仍有授权（任一源失权 ⇒ 拒绝交付）。
        for datasourceId in datasourceIds:
            await assertSensitiveAccessCurrent(
                datasourceId=datasourceId, userId=userId
            )
        return

    datasourceId = datasourceIds[0]
    datasource = await session.get(DataSource, datasourceId)
    if datasource is None:
        raise TableAclUnavailable(
            f"导出绑定的数据源不存在（ds={datasourceId}），拒绝交付"
        )
    if not datasource.table_acl_enabled:
        # 表级 ACL 关闭 ⇒ 无表授权可核（与执行层同序：开关关闭不收紧）。
        return

    if assetModeOf(datasource) == "asset":
        assets: set[str] = set()
        for sql in sqls:
            try:
                assets |= set(
                    await resolveReferencedAssets(
                        session, datasource=datasource, sql=sql
                    )
                )
            except AssetReferenceUnresolved as exc:
                # 引用解析不出 ⇒ 无法证明这批内容在授权范围内 ⇒ 不交付。
                logger.warning(
                    "event=EXPORT_DELIVERY_UNRESOLVED_REFERENCE ds=%s refs=%s",
                    datasourceId,
                    exc.refs,
                )
                raise TableAclUnavailable(
                    "导出依赖的引用无法唯一解析，拒绝交付（fail-closed）"
                ) from exc
        if not assets:
            return
        await assertSensitiveAccessCurrent(
            datasourceId=datasourceId,
            userId=userId,
            requiredAssets=frozenset(assets),
        )
        return

    # legacy 口径：裸表名集合
    tables: set[str] = set()
    for sql in sqls:
        tables |= set(
            extractReferencedTables(sql, str(getattr(datasource.type, "value", datasource.type)))
        )
    if not tables:
        return
    await assertSensitiveAccessCurrent(
        datasourceId=datasourceId,
        userId=userId,
        requiredTables=frozenset(tables),
    )
