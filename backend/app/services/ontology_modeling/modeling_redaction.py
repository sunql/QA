"""ONT-08 · **撤权后不可查看受限依据**（候选读的二次授权闸门）。

为什么需要这一层
----------------
候选里带**来源坐标**（表名 / 列名 / 文档 id + 版本）⇒ 这些坐标本身**就是
受限依据**。候选是在**生成当时**按授权范围产生的 ⇒ **生成之后撤权**（表权限
收回 / 文档密级上调 / 文档过期停用 / 人工关掉 AI 上下文）的用户**不该再看到**
那些依据。

⚠️ **不靠"读面限 admin"侥幸**：admin 在**表权限**侧是全表旁路，但
- **文档密级 / 状态 / AI 上下文**有独立口径（``buildClearanceFilter`` + 状态），
- **表授权**对非 admin 有效，
⇒ 读面**必须显式**再判一次授权，不能指望"反正只有 admin 能看"。

口径
----
- 候选的 ``source_refs`` 里**任一**表已无权 ⇒ **整条候选不可见**
  （不是只打码：理由 / 冲突 / 相似对象里也可能带受限信息）。
- 候选的 ``source_refs`` 里**任一**文档已不可见（密级 / 状态 / AI 上下文）
  ⇒ **整条候选不可见**。
- 授权**读不出来** ⇒ **fail-closed**（候选不可见）⇒ 不因授权服务故障而泄露。
"""

from __future__ import annotations

import logging
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.ontology_modeling_models import ModelingCandidate, ModelingRun
from app.services.data_permission_service import getDataPermissionService
from app.services.data_table_keys import normalizeTableName
from app.services.document_clearance import buildClearanceFilter

logger = logging.getLogger(__name__)


async def filterVisibleCandidates(
    session: AsyncSession,
    *,
    candidates: Sequence[ModelingCandidate],
    actor: CurrentUser,
) -> list[ModelingCandidate]:
    """按**当前**授权过滤候选（撤权 ⇒ 依据不可见）。

    Args:
        session: 数据库会话。
        candidates: 待过滤的候选（已按范围 / 类型 / 状态查好）。
        actor: 当前身份（表授权与文档密级都按它判）。

    Returns:
        **仍然可见**的候选（不可见的直接不返回 ⇒ 连条数都不泄露）。
    """
    if not candidates:
        return []
    datasourceByCandidate = await _datasourceByCandidate(session, candidates=candidates)
    tableAccess = await _tableAccessByDatasource(
        session, actor=actor, datasourceIds=set(datasourceByCandidate.values())
    )
    visibleDocuments = await _visibleDocuments(session, actor=actor)
    visible: list[ModelingCandidate] = []
    for candidate in candidates:
        datasourceId = datasourceByCandidate.get(candidate.id)
        if datasourceId is None:
            # 关联不上数据源 ⇒ **fail-closed**（不因"查不到"而放行）。
            continue
        if _isVisible(
            candidate,
            allowedTables=tableAccess.get(datasourceId, frozenset()),
            visibleDocuments=visibleDocuments,
        ):
            visible.append(candidate)
    return visible


def _isVisible(
    candidate: ModelingCandidate,
    *,
    allowedTables: frozenset[str] | None,
    visibleDocuments: frozenset[str],
) -> bool:
    """一条候选是否仍然可见（逐条依据判）。

    ⚠️ ``allowedTables is None`` ⇒ 全表有权（admin 旁路）⇒ 表维度不拦。
    """
    for ref in candidate.source_refs or []:
        if not isinstance(ref, dict):
            continue
        tableName = normalizeTableName(ref.get("tableName"))
        if tableName is not None and allowedTables is not None:
            if tableName not in allowedTables:
                return False  # **撤权 ⇒ 整条不可见**
        documentId = ref.get("documentId")
        if documentId and str(documentId) not in visibleDocuments:
            return False  # 文档密级 / 状态 / AI 上下文已不可用
    return True


async def _datasourceByCandidate(
    session: AsyncSession, *, candidates: Sequence[ModelingCandidate]
) -> dict[int, int]:
    """候选 id → 数据源 id（候选 → 运行 → 发现源 → 数据源）。"""
    from app.domain.discovery_models import DiscoverySource

    runIds = {candidate.run_id for candidate in candidates}
    if not runIds:
        return {}
    runRows = (
        (
            await session.execute(
                select(ModelingRun.id, ModelingRun.source_ids).where(
                    ModelingRun.id.in_(list(runIds))
                )
            )
        )
        .all()
    )
    sourceIds: set[int] = set()
    for _, rawSourceIds in runRows:
        for sourceId in rawSourceIds or []:
            try:
                sourceIds.add(int(sourceId))
            except (TypeError, ValueError):
                continue
    if not sourceIds:
        return {}
    sourceRows = (
        (
            await session.execute(
                select(DiscoverySource.id, DiscoverySource.datasource_id).where(
                    DiscoverySource.id.in_(list(sourceIds))
                )
            )
        )
        .all()
    )
    datasourceBySource = {sourceId: datasourceId for sourceId, datasourceId in sourceRows}
    datasourceByRun: dict[int, int] = {}
    for runId, rawSourceIds in runRows:
        for sourceId in rawSourceIds or []:
            datasourceId = datasourceBySource.get(int(sourceId))
            if datasourceId is not None:
                datasourceByRun[runId] = datasourceId
                break
    return {
        candidate.id: datasourceByRun[candidate.run_id]
        for candidate in candidates
        if candidate.run_id in datasourceByRun
    }


async def _tableAccessByDatasource(
    session: AsyncSession,
    *,
    actor: CurrentUser,
    datasourceIds: set[int],
) -> dict[int, frozenset[str] | None]:
    """每个数据源上，**当前身份**的有效表集合（``None`` ⇒ 全表有权）。

    ⚠️ **fail-closed**：授权读不出来 / 无 DB 身份 ⇒ 该数据源按**空集合**处理
    （= 无权）⇒ 候选不可见 ⇒ 不因授权服务故障而泄露。
    """
    access: dict[int, frozenset[str] | None] = {}
    for datasourceId in datasourceIds:
        if actor.dbUserId is None:
            access[datasourceId] = frozenset()
            continue
        try:
            effective = await getDataPermissionService().resolveEffective(
                session, user_id=actor.dbUserId, datasource_id=datasourceId
            )
        except Exception as exc:  # noqa: BLE001 - 授权不可读 ⇒ fail-closed
            logger.error(
                "建模候选授权解析失败（datasource=%s）：%s",
                datasourceId,
                exc,
                exc_info=True,
            )
            access[datasourceId] = frozenset()
            continue
        access[datasourceId] = (
            None if effective.fullAccess else frozenset(effective.tables)
        )
    return access


async def _visibleDocuments(
    session: AsyncSession, *, actor: CurrentUser
) -> frozenset[str]:
    """当前身份可见的**文档 id 集合**（密级 + 状态 + AI 上下文三道闸）。"""
    from app.domain.models import DocumentCatalog

    try:
        clearance = await buildClearanceFilter(session, actor)
    except Exception as exc:  # noqa: BLE001 - 密级不可读 ⇒ fail-closed
        logger.error("建模候选密级解析失败：%s", exc, exc_info=True)
        return frozenset()
    if not clearance:
        return frozenset()
    rows = (
        (
            await session.execute(
                select(
                    DocumentCatalog.document_id,
                    DocumentCatalog.status,
                    DocumentCatalog.security_level,
                    DocumentCatalog.ai_context_enabled,
                )
            )
        )
        .all()
    )
    visible: set[str] = set()
    for documentId, status, securityLevel, aiEnabled in rows:
        if str(status) not in ("ACTIVE", "DocumentStatus.ACTIVE"):
            continue
        if not aiEnabled:
            continue
        if str(securityLevel) not in {str(level) for level in clearance}:
            continue
        visible.add(str(documentId))
    return frozenset(visible)


__all__ = [
    "filterVisibleCandidates",
]
