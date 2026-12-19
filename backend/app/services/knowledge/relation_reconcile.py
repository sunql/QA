"""P1-05 · 权威库 ↔ 图投影的对账与补偿重放（T05）。

现状（实测，基线 ``12077da8``）
------------------------------
- **PG 是权威**（``document_entity_relation`` 是生效关联的唯一事实）；
- **Neo4j 是投影**：``Supplier-SIGNED->Contract`` 边**只**由
  ``scripts/seed_graph_relations.py`` → ``GraphRelationService.seedGraphRelations``
  写出（**全量**重建，无单文档增量入口）；仓内**没有** outbox / 事件表
  ⇒ 「提交后可靠重放」缺失（``kpi_vector_graph_sync`` 的注释也明写
  「无 outbox / 可靠队列 ⇒ 同步一律 best-effort」）；
- 文档删除时图侧会清（``document_service._deleteGraphContracts``），
  但**关系行被删**（人工撤销 / 更新改目标）时**图侧不会跟着变** ⇒ 投影漂移。

本模块补的是**对账 + 增量补偿**，不是「全量清库重建」：

1. `buildProjectionPlan`：把 PG 权威状态与图投影**逐条**比对，产出
   ``MATCHED`` / ``MISSING_IN_GRAPH`` / ``ORPHAN_IN_GRAPH``；
2. `replayDocumentRelations`：按**计划**做**增量**补偿（补边 / 撤边），
   **不**调 `resetGraph` / `deleteBusinessGraph`；
3. 重放**由 PG 推导**（不是事件回放）⇒ **迟到的事件不会复活已撤销的边**
   （C08）：PG 里那行没了 ⇒ 计划里就没有它 ⇒ 重放不会重建。

⚠️ 「图延迟时当前查询仍排除失效关系」是**架构属性**：普通查询读的是 PG
（``knowledge/document_search`` → ``relation_access.resolveEffectiveRelations``），
不是图 ⇒ 图慢不影响查询口径。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import DocumentCatalog, DocumentEntityRelation, EntityMapping

logger = logging.getLogger(__name__)

#: 投影状态。
STATE_MATCHED = "MATCHED"
STATE_MISSING_IN_GRAPH = "MISSING_IN_GRAPH"
STATE_ORPHAN_IN_GRAPH = "ORPHAN_IN_GRAPH"
STATE_GRAPH_NODE_MISSING = "GRAPH_NODE_MISSING"  # 供应商端点节点不在图里

#: 图上的边类型（Supplier 签的合同）。
REL_SIGNED = "SIGNED"

#: 合同锚点节点的 label / 端点 label。
LABEL_CONTRACT = "Contract"
LABEL_SUPPLIER = "Supplier"

#: 边的来源标记（与 ``seedGraphRelations`` 保持一致 ⇒ 可去重）。
EDGE_SOURCE = "document_entity_relation"


@dataclass(frozen=True, slots=True)
class ProjectionRow:
    """一条对账结果（不可变）。"""

    documentId: str
    entityType: str
    entityKey: str
    state: str
    note: str


@dataclass(frozen=True, slots=True)
class ReplayResult:
    """一次补偿重放的结果（不可变）。"""

    #: 重放前后的对账明细。
    rows: tuple[ProjectionRow, ...]
    #: 补上的边数。
    linked: int
    #: 撤掉的边数。
    unlinked: int
    #: 跳过的条数（端点节点不在图里等）。
    skipped: int
    #: 失败条数（异常）。
    failed: int
    #: 是否只做了预演（未写图）。
    dryRun: bool

    def countsByState(self) -> dict[str, int]:
        """按状态计数（对账用）。"""
        counts: dict[str, int] = {}
        for row in self.rows:
            counts[row.state] = counts.get(row.state, 0) + 1
        return counts


async def _authoritativePairs(
    session: AsyncSession, documentIds: tuple[str, ...] | None
) -> dict[str, set[str]]:
    """PG 权威：``documentId → {entityKey}``（只取 SUPPLIER 域，与图投影同口径）。"""
    stmt = select(
        DocumentEntityRelation.document_id, DocumentEntityRelation.entity_key
    ).where(DocumentEntityRelation.entity_type == "SUPPLIER")
    if documentIds is not None:
        if not documentIds:
            return {}
        stmt = stmt.where(DocumentEntityRelation.document_id.in_(documentIds))
    rows = (await session.execute(stmt)).all()
    result: dict[str, set[str]] = {}
    for documentId, entityKey in rows:
        result.setdefault(str(documentId), set()).add(str(entityKey))
    return result


async def _existingDocuments(
    session: AsyncSession, documentIds: tuple[str, ...] | None
) -> set[str]:
    stmt = select(DocumentCatalog.document_id)
    if documentIds is not None:
        if not documentIds:
            return set()
        stmt = stmt.where(DocumentCatalog.document_id.in_(documentIds))
    return {str(row[0]) for row in (await session.execute(stmt)).all()}


def _graphSignedPairs(snapshot: dict[str, Any]) -> dict[str, set[str]]:
    """图投影：``documentId → {supplierKey}``（只取 SIGNED 边）。"""
    result: dict[str, set[str]] = {}
    for edge in snapshot.get("edges", []) or []:
        if not isinstance(edge, dict):
            continue
        if str(edge.get("relType")) != REL_SIGNED:
            continue
        toType = str(edge.get("toType") or "")
        if toType != LABEL_CONTRACT:
            continue
        result.setdefault(str(edge.get("toKey") or ""), set()).add(
            str(edge.get("fromKey") or "")
        )
    return result


def _graphSupplierKeys(snapshot: dict[str, Any]) -> set[str]:
    """图上的 Supplier 端点节点 key 集合（补边时两端必须都在）。"""
    keys: set[str] = set()
    for node in snapshot.get("nodes", []) or []:
        if not isinstance(node, dict):
            continue
        if str(node.get("entityType") or "") == LABEL_SUPPLIER:
            keys.add(str(node.get("key") or ""))
    return keys


async def buildProjectionPlan(
    session: AsyncSession,
    *,
    documentIds: tuple[str, ...] | None = None,
    snapshot: dict[str, Any] | None = None,
) -> tuple[ProjectionRow, ...]:
    """比对 PG 权威与图投影，产出对账明细（**只读**）。

    Args:
        session: 数据库会话。
        documentIds: 限定文档；``None`` = 全量。
        snapshot: 图快照（注入点；缺省实时读 Neo4j）。

    Returns:
        `ProjectionRow` 序列（确定性排序）。
    """
    from app.infrastructure import neo4j_client as neo4j

    if snapshot is None:
        snapshot = neo4j.getBusinessGraphSnapshot()
    authoritative = await _authoritativePairs(session, documentIds)
    catalogIds = await _existingDocuments(session, documentIds)
    projected = _graphSignedPairs(snapshot)
    supplierKeys = _graphSupplierKeys(snapshot)

    rows: list[ProjectionRow] = []
    allDocuments = set(authoritative) | set(projected)
    for documentId in sorted(allDocuments):
        wanted = authoritative.get(documentId, set())
        actual = projected.get(documentId, set())
        if documentId not in catalogIds:
            # 文档已删 ⇒ 图上的 Contract/SIGNED 应已被清理链回收；残留即孤儿。
            for supplierKey in sorted(actual):
                rows.append(
                    ProjectionRow(
                        documentId=documentId,
                        entityType="SUPPLIER",
                        entityKey=supplierKey,
                        state=STATE_ORPHAN_IN_GRAPH,
                        note="文档已不存在 ⇒ 图上仍有 SIGNED 边（应随删文档链回收）",
                    )
                )
            continue
        for supplierKey in sorted(wanted - actual):
            state = (
                STATE_GRAPH_NODE_MISSING
                if supplierKey not in supplierKeys
                else STATE_MISSING_IN_GRAPH
            )
            note = (
                "图上缺 SIGNED 边（供应商端点节点不在图里 ⇒ 需先补主数据节点）"
                if state == STATE_GRAPH_NODE_MISSING
                else "图上缺 SIGNED 边（PG 已生效、图未投影）"
            )
            rows.append(
                ProjectionRow(
                    documentId=documentId,
                    entityType="SUPPLIER",
                    entityKey=supplierKey,
                    state=state,
                    note=note,
                )
            )
        for supplierKey in sorted(actual - wanted):
            rows.append(
                ProjectionRow(
                    documentId=documentId,
                    entityType="SUPPLIER",
                    entityKey=supplierKey,
                    state=STATE_ORPHAN_IN_GRAPH,
                    note="PG 已无该关联（被撤销/改目标）⇒ 图上是孤儿边",
                )
            )
        for supplierKey in sorted(wanted & actual):
            rows.append(
                ProjectionRow(
                    documentId=documentId,
                    entityType="SUPPLIER",
                    entityKey=supplierKey,
                    state=STATE_MATCHED,
                    note="权威与投影一致",
                )
            )
    return tuple(rows)


async def replayDocumentRelations(
    session: AsyncSession,
    *,
    documentIds: tuple[str, ...] | None = None,
    dryRun: bool = True,
    snapshot: dict[str, Any] | None = None,
) -> ReplayResult:
    """按对账计划做**增量**补偿重放（**不**全量清库重建）。

    - ``MISSING_IN_GRAPH`` ⇒ 补 Contract 锚点节点 + ``SIGNED`` 边；
    - ``ORPHAN_IN_GRAPH`` ⇒ **只撤边**（保留 Contract 节点：文档还在）；
    - ``GRAPH_NODE_MISSING`` ⇒ 跳过（供应商主数据节点不在图里 ⇒ 补了也会
      因两端 MATCH 不到而静默丢失 ⇒ 属主数据补齐范围，不在本包职责）。

    Args:
        session: 数据库会话。
        documentIds: 限定文档；``None`` = 全量。
        dryRun: ``True`` = **只预演不写图**（默认；生产调用须显式 ``False``）。
        snapshot: 图快照（注入点）。

    Returns:
        `ReplayResult`。
    """
    from app.infrastructure import neo4j_client as neo4j

    rows = await buildProjectionPlan(
        session, documentIds=documentIds, snapshot=snapshot
    )
    linked = unlinked = skipped = failed = 0
    for row in rows:
        if row.state == STATE_MATCHED:
            continue
        if row.state == STATE_GRAPH_NODE_MISSING:
            skipped += 1
            continue
        if dryRun:
            if row.state == STATE_MISSING_IN_GRAPH:
                linked += 1
            else:
                unlinked += 1
            continue
        try:
            if row.state == STATE_MISSING_IN_GRAPH:
                documentName = row.documentId
                # ⚠️ Neo4j 客户端是**同步**驱动 ⇒ 必须放线程池，否则整次
                # 补偿会把事件循环卡住（安全评审 M4）。
                await asyncio.to_thread(
                    neo4j.upsertBusinessEntityNode,
                    label=LABEL_CONTRACT,
                    key=row.documentId,
                    code=row.documentId,
                    name=documentName,
                    source="document_catalog",
                )
                await asyncio.to_thread(
                    neo4j.linkBusinessRelation,
                    relType=REL_SIGNED,
                    fromLabel=LABEL_SUPPLIER,
                    fromKey=row.entityKey,
                    toLabel=LABEL_CONTRACT,
                    toKey=row.documentId,
                    properties={"source": EDGE_SOURCE},
                )
                linked += 1
            else:
                await asyncio.to_thread(
                    neo4j.deleteBusinessRelation,
                    relType=REL_SIGNED,
                    fromLabel=LABEL_SUPPLIER,
                    fromKey=row.entityKey,
                    toLabel=LABEL_CONTRACT,
                    toKey=row.documentId,
                )
                unlinked += 1
        except Exception as exc:  # noqa: BLE001 —— 单条失败不拖垮整次重放
            failed += 1
            logger.warning(
                "图投影补偿失败 document=%s supplier=%s state=%s err=%s",
                row.documentId,
                row.entityKey,
                row.state,
                exc,
                exc_info=True,
            )
    return ReplayResult(
        rows=rows,
        linked=linked,
        unlinked=unlinked,
        skipped=skipped,
        failed=failed,
        dryRun=dryRun,
    )


async def supplierGraphNodeKeys(session: AsyncSession) -> set[str]:
    """PG 侧供应商主数据的企业编码集合（图上 Supplier 节点应对齐它）。"""
    rows = (
        await session.execute(
            select(EntityMapping.enterprise_code).where(
                EntityMapping.entity_type == "SUPPLIER"
            )
        )
    ).all()
    return {str(row[0]) for row in rows}


__all__ = [
    "EDGE_SOURCE",
    "LABEL_CONTRACT",
    "LABEL_SUPPLIER",
    "REL_SIGNED",
    "STATE_GRAPH_NODE_MISSING",
    "STATE_MATCHED",
    "STATE_MISSING_IN_GRAPH",
    "STATE_ORPHAN_IN_GRAPH",
    "ProjectionRow",
    "ReplayResult",
    "buildProjectionPlan",
    "replayDocumentRelations",
    "supplierGraphNodeKeys",
]
