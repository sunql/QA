"""P1-05 · 图投影对账与补偿重放测试（T05）。

真实 PostgreSQL + 真实 Neo4j（``TEST_NEO4J_URI`` 指向的独立实例，
由 ``integration/conftest.py`` 的 ``isolateNeo4jEnv`` 钉住）。

覆盖：
- **C07** 图同步中断后恢复并重放 ⇒ 最终对账一致；**期间不返回已撤销边**；
- **C08** 撤销后旧事件迟到 ⇒ 不会复活历史关联；
- **禁止全量清库重建**：补偿走**增量**（逐条补边 / 撤边），不调
  ``resetGraph`` / ``deleteBusinessGraph``。

⚠️ **本文件是新增 integration 测试文件 ⇒ 合并后必须重算 CI 基线**
（integration 分片按「排序后下标 mod 4」切 ⇒ 加文件会让后续文件轮转一位）。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import MatchRule, SourceSystem
from app.domain.models import (
    BusinessObject,
    DataDomain,
    DocumentCatalog,
    DocumentEntityRelation,
    EntityMapping,
)
from app.infrastructure import neo4j_client as neo4j
from app.services.knowledge.relation_access import resolveEffectiveRelations
from app.services.knowledge.relation_reconcile import (
    STATE_MATCHED,
    STATE_MISSING_IN_GRAPH,
    buildProjectionPlan,
    replayDocumentRelations,
)

pytestmark = pytest.mark.asyncio

_SUPPLIER_KEY = "SUP-P105-RECON"
_DOCUMENT_ID = "DOC-P105-RECON"


async def _seedContract(dbSession: AsyncSession) -> None:
    """补齐一份「供应商 + 文档 + 生效关联」。"""
    domain = (
        await dbSession.execute(
            select(DataDomain).where(DataDomain.code == "PROCUREMENT")
        )
    ).scalar_one_or_none()
    if domain is None:
        dbSession.add(DataDomain(code="PROCUREMENT", name="采购域", enabled=True))
        await dbSession.flush()
    exists = (
        await dbSession.execute(
            select(BusinessObject).where(BusinessObject.code == "SUPPLIER")
        )
    ).scalar_one_or_none()
    if exists is None:
        dbSession.add(
            BusinessObject(
                code="SUPPLIER", name="供应商", primary_domain_id="PROCUREMENT"
            )
        )
        await dbSession.flush()
    mapping = (
        await dbSession.execute(
            select(EntityMapping).where(
                EntityMapping.entity_type == "SUPPLIER",
                EntityMapping.enterprise_code == _SUPPLIER_KEY,
            )
        )
    ).scalar_one_or_none()
    if mapping is None:
        dbSession.add(
            EntityMapping(
                entity_type="SUPPLIER",
                enterprise_key=900001,
                enterprise_code=_SUPPLIER_KEY,
                source_system=SourceSystem.ERP,
                source_key=_SUPPLIER_KEY,
                source_code=_SUPPLIER_KEY,
                match_rule=MatchRule.MDM_MASTER,
                name="对账供应商",
            )
        )
    dbSession.add(
        DocumentCatalog(
            document_id=_DOCUMENT_ID,
            document_name="对账合同",
            document_type="CONTRACT",
            security_level="L1",
            ai_context_enabled=True,
        )
    )
    dbSession.add(
        DocumentEntityRelation(
            document_id=_DOCUMENT_ID,
            entity_type="SUPPLIER",
            entity_key=_SUPPLIER_KEY,
            relation_type="CONTRACT",
        )
    )
    await dbSession.commit()


def _cleanupGraph() -> None:
    """清掉本用例写的业务图节点（BusinessEntity 子图不在通用清理范围内）。"""
    neo4j.deleteBusinessEntityNode("Contract", _DOCUMENT_ID)
    neo4j.deleteBusinessEntityNode("Supplier", _SUPPLIER_KEY)


def _signedEdges() -> list[dict[str, Any]]:
    snapshot = neo4j.getBusinessGraphSnapshot()
    return [
        edge
        for edge in snapshot.get("edges", [])
        if edge.get("relType") == "SIGNED" and edge.get("toKey") == _DOCUMENT_ID
    ]


# ---------------------------------------------------------------------------
# C07 · 对账一致 + 期间不返回已撤销边
# ---------------------------------------------------------------------------


async def test_c07_replay_reconciles_and_never_returns_revoked(
    dbSession: AsyncSession, client: Any
) -> None:
    """C07：PG 提交后图服务中断 ⇒ 重放补偿到一致；期间查询不返回已撤销边。"""
    _cleanupGraph()
    try:
        await _seedContract(dbSession)
        # 供应商端点节点在图上（否则补边会因两端 MATCH 不到而静默丢失）
        neo4j.upsertBusinessEntityNode(
            label="Supplier",
            key=_SUPPLIER_KEY,
            code=_SUPPLIER_KEY,
            name="对账供应商",
            source="entity_mapping",
        )

        # 1) 权威有、图上没有 ⇒ 缺边
        plan = await buildProjectionPlan(dbSession, documentIds=(_DOCUMENT_ID,))
        states = {row.state for row in plan}
        assert STATE_MISSING_IN_GRAPH in states, f"对账未发现缺边：{plan}"
        assert not _signedEdges()

        # 2) 预演不写图
        dry = await replayDocumentRelations(
            dbSession, documentIds=(_DOCUMENT_ID,), dryRun=True
        )
        assert dry.linked == 1
        assert dry.dryRun is True
        assert not _signedEdges(), "预演不得改数据"

        # 3) 实际补偿 ⇒ 对账一致
        replayed = await replayDocumentRelations(
            dbSession, documentIds=(_DOCUMENT_ID,), dryRun=False
        )
        assert replayed.linked == 1
        assert replayed.failed == 0
        assert len(_signedEdges()) == 1, "补偿后应有 SIGNED 边"

        after = await buildProjectionPlan(dbSession, documentIds=(_DOCUMENT_ID,))
        assert {row.state for row in after} == {STATE_MATCHED}, after

        # 4) 撤销关联（PG 权威）⇒ 图侧滞后
        await dbSession.execute(
            delete(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == _DOCUMENT_ID
            )
        )
        await dbSession.commit()

        # 期间（图还没跟上）：当前查询**不得**返回已撤销的关联
        effective = await resolveEffectiveRelations(
            dbSession, documentIds=(_DOCUMENT_ID,)
        )
        assert effective.get(_DOCUMENT_ID, ()) == (), "已撤销关联不得进正式依据"
        assert len(_signedEdges()) == 1, "此时图侧仍是旧状态（滞后）"

        # 5) 再补偿 ⇒ 撤边（只撤边、保留节点）
        second = await replayDocumentRelations(
            dbSession, documentIds=(_DOCUMENT_ID,), dryRun=False
        )
        assert second.unlinked == 1
        assert not _signedEdges(), "撤销后必须撤边"

        final = await buildProjectionPlan(dbSession, documentIds=(_DOCUMENT_ID,))
        assert not [row for row in final if row.state != STATE_MATCHED], final
    finally:
        _cleanupGraph()


# ---------------------------------------------------------------------------
# C08 · 迟到事件不复活已撤销边
# ---------------------------------------------------------------------------


async def test_c08_late_replay_does_not_revive_revoked_edge(
    dbSession: AsyncSession, client: Any
) -> None:
    """C08：撤销后旧事件迟到重放 ⇒ **不会复活**历史关联。

    口径：补偿由 **PG 权威**推导（不是事件回放）⇒ PG 里那行没了，计划里就
    没有它 ⇒ 任何一次重放都不会重建那条边。
    """
    _cleanupGraph()
    try:
        await _seedContract(dbSession)
        neo4j.upsertBusinessEntityNode(
            label="Supplier",
            key=_SUPPLIER_KEY,
            code=_SUPPLIER_KEY,
            name="对账供应商",
            source="entity_mapping",
        )
        await replayDocumentRelations(
            dbSession, documentIds=(_DOCUMENT_ID,), dryRun=False
        )
        assert len(_signedEdges()) == 1

        # 撤销
        await dbSession.execute(
            delete(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == _DOCUMENT_ID
            )
        )
        await dbSession.commit()
        await replayDocumentRelations(
            dbSession, documentIds=(_DOCUMENT_ID,), dryRun=False
        )
        assert not _signedEdges()

        # 「迟到的旧事件」再来一次重放
        late = await replayDocumentRelations(
            dbSession, documentIds=(_DOCUMENT_ID,), dryRun=False
        )
        assert late.linked == 0, "迟到事件不得复活已撤销的边"
        assert late.unlinked == 0
        assert not _signedEdges(), "历史关联不得被复活"
    finally:
        _cleanupGraph()


# ---------------------------------------------------------------------------
# 禁止全量清库重建
# ---------------------------------------------------------------------------


async def test_c07_replay_is_incremental_not_full_rebuild(
    dbSession: AsyncSession, client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """禁止全量清库重建：补偿过程**不得**触发 ``resetGraph`` / 全图清空。"""
    _cleanupGraph()
    calls: list[str] = []

    def _boom(name: str) -> Any:
        def _inner(*_args: Any, **_kwargs: Any) -> Any:
            calls.append(name)
            raise AssertionError(f"补偿路径不得调用全量重建：{name}")

        return _inner

    monkeypatch.setattr(
        "app.services.graph_relation_service.GraphRelationService.resetGraph",
        _boom("resetGraph"),
    )
    monkeypatch.setattr(
        neo4j, "deleteBusinessGraph", _boom("deleteBusinessGraph")
    )
    try:
        await _seedContract(dbSession)
        neo4j.upsertBusinessEntityNode(
            label="Supplier",
            key=_SUPPLIER_KEY,
            code=_SUPPLIER_KEY,
            name="对账供应商",
            source="entity_mapping",
        )
        result = await replayDocumentRelations(
            dbSession, documentIds=(_DOCUMENT_ID,), dryRun=False
        )
        assert result.linked == 1
        assert calls == [], f"补偿路径触发了全量重建：{calls}"
    finally:
        _cleanupGraph()


# ---------------------------------------------------------------------------
# M4 · 同步 Neo4j 调用不得阻塞事件循环
# ---------------------------------------------------------------------------


async def test_m4_replay_offloads_sync_neo4j_calls_to_worker_thread(
    dbSession: AsyncSession, client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M4：Neo4j 客户端是同步驱动 ⇒ 补偿（补边 / 撤边）必须放线程池。"""
    import threading

    _cleanupGraph()
    loopThreadId = threading.get_ident()
    callThreadIds: list[int] = []
    originalUpsert = neo4j.upsertBusinessEntityNode
    originalLink = neo4j.linkBusinessRelation
    originalDelete = neo4j.deleteBusinessRelation

    def _wrappedUpsert(*args: Any, **kwargs: Any) -> Any:
        callThreadIds.append(threading.get_ident())
        return originalUpsert(*args, **kwargs)

    def _wrappedLink(*args: Any, **kwargs: Any) -> Any:
        callThreadIds.append(threading.get_ident())
        return originalLink(*args, **kwargs)

    def _wrappedDelete(*args: Any, **kwargs: Any) -> Any:
        callThreadIds.append(threading.get_ident())
        return originalDelete(*args, **kwargs)

    try:
        await _seedContract(dbSession)
        originalUpsert(
            label="Supplier",
            key=_SUPPLIER_KEY,
            code=_SUPPLIER_KEY,
            name="对账供应商",
            source="entity_mapping",
        )
        monkeypatch.setattr(neo4j, "upsertBusinessEntityNode", _wrappedUpsert)
        monkeypatch.setattr(neo4j, "linkBusinessRelation", _wrappedLink)
        monkeypatch.setattr(neo4j, "deleteBusinessRelation", _wrappedDelete)

        replayed = await replayDocumentRelations(
            dbSession, documentIds=(_DOCUMENT_ID,), dryRun=False
        )
        assert replayed.linked == 1
        assert len(callThreadIds) >= 2, "补边路径应实际调用图写入"
        assert all(tid != loopThreadId for tid in callThreadIds), (
            "补边路径的同步 Neo4j 调用必须在工作线程执行（不得阻塞事件循环）"
        )

        # 撤回路径同样走线程池（只删边）
        await dbSession.execute(
            delete(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == _DOCUMENT_ID
            )
        )
        await dbSession.commit()
        callThreadIds.clear()
        replayedDelete = await replayDocumentRelations(
            dbSession, documentIds=(_DOCUMENT_ID,), dryRun=False
        )
        assert replayedDelete.unlinked == 1
        assert callThreadIds, "撤边路径应实际调用 deleteBusinessRelation"
        assert all(tid != loopThreadId for tid in callThreadIds), (
            "撤边路径的同步 Neo4j 调用必须在工作线程执行（不得阻塞事件循环）"
        )
    finally:
        _cleanupGraph()
