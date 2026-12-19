"""P1-05 · C3 影响分析测试（T06）。

真实 PostgreSQL（``db_session`` 夹具）+ 真实数据库对象。覆盖：

- **C09** 修改承诺交期并加入环路 ⇒ 三项预置下游全命中 + 遍历终止；
- **C10** 无影响与查询超时分别执行 ⇒ 明确区分空集与未知；
- **C11** 受限用户看不到隐藏名称或数量（权限裁剪）。

⚠️ 本文件在 ``unit/`` ⇒ CI unit 分片是路径哈希 ⇒ **不需重算 CI 基线**。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import AgentResponseLatency, AgentTriggerType
from app.domain.models import (
    AgentDefinition,
    AgentToolConfig,
    BusinessObject,
    DataDomain,
    DocumentCatalog,
    DocumentEntityRelation,
    KpiCatalog,
    OntologyClass,
    OntologyMetric,
    OntologyProperty,
)
from app.services.knowledge.relation_access import RelationAccessScope
from app.services.knowledge.relation_impact import (
    BLOCK_PERMISSION_TRIMMED,
    BLOCK_TIMEOUT,
    COMPLETE,
    NODE_APPLICATION,
    NODE_CHECKLIST,
    NODE_DOCUMENT,
    NODE_KPI,
    NODE_METRIC,
    PARTIAL,
    TIMEOUT,
    ZERO_IMPACT,
    analyzeImpact,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
async def _isolatedDatabase(pg_client: Any) -> None:
    """每个用例前清库（``pg_client`` 夹具已做 TRUNCATE + 建 API 应用）。

    ⚠️ ``db_session`` 夹具**不**清库 ⇒ 不挂 ``pg_client`` 就会有跨用例残留
    （本文件的依赖图是全局唯一的 ⇒ 残留会污染计数与「无下游」判定）。
    """
    return None


#: 公共夹具里的三个预置下游（任务书 §2「公共夹具」）。
_CLASS_NAME = "PURCHASE_ORDER_LINE"
_PROPERTY_KEY = "PURCHASE_ORDER_LINE.PROMISED_DELIVERY_DATE"
_METRIC_NAME = "OVERDUE_ROWS"
_KPI_CODE = "OVERDUE_ROW_COUNT"
_AGENT_CODE = "PROCUREMENT_ASSISTANT"
_DOCUMENT_ID = "DOC-P105-IMPACT"
_BO_CODE = "PURCHASE_ORDER"


async def _seedImpactGraph(dbSession: AsyncSession) -> None:
    """补齐一条完整的依赖链：字段 → 类 → 指标 → KPI / 文档 / 应用。"""
    domain = DataDomain(code="PROCUREMENT", name="采购域", enabled=True)
    dbSession.add(domain)
    await dbSession.flush()

    ontologyClass = OntologyClass(class_name=_CLASS_NAME, source_table="DWD_PO_LINE")
    dbSession.add(ontologyClass)
    await dbSession.flush()

    dbSession.add(
        OntologyProperty(
            class_id=ontologyClass.id,
            property_name="PROMISED_DELIVERY_DATE",
            property_alias="承诺交期",
            data_type="DATE",
        )
    )
    metric = OntologyMetric(
        metric_name=_METRIC_NAME,
        metric_alias="逾期行数",
        formula="count(1)",
        agg_function="COUNT",
        target_class_id=ontologyClass.id,
    )
    dbSession.add(metric)
    await dbSession.flush()

    dbSession.add(
        KpiCatalog(
            kpi_code=_KPI_CODE,
            kpi_name="逾期行数",
            metric_id=metric.id,
            version="v1.0",
            revision_count=1,
        )
    )
    dbSession.add(
        BusinessObject(
            code=_BO_CODE,
            name="采购订单",
            header_class_id=ontologyClass.id,
            primary_domain_id="PROCUREMENT",
        )
    )
    dbSession.add(
        DocumentCatalog(
            document_id=_DOCUMENT_ID,
            document_name="采购订单管理制度",
            document_type="CONTRACT",
            security_level="L1",
            ai_context_enabled=True,
        )
    )
    dbSession.add(
        DocumentEntityRelation(
            document_id=_DOCUMENT_ID,
            entity_type="ONTOLOGY_CLASS",
            entity_key=_CLASS_NAME,
            relation_type="CONTRACT",
        )
    )
    dbSession.add(
        AgentToolConfig(
            name="delivery_tracking",
            description="催交跟踪",
            data_object=_BO_CODE,
            data_layers=["DWS"],
            handler_kind="BUILTIN",
            handler_ref="deliveryTrackingQueryHandler",
        )
    )
    dbSession.add(
        AgentDefinition(
            agent_code=_AGENT_CODE,
            agent_name="采购助手",
            trigger_type=AgentTriggerType.USER_QUESTION,
            response_latency=AgentResponseLatency.REALTIME,
            data_domains=["PROCUREMENT"],
            data_layers=["DWS"],
            status="active",
            version="v1.0",
            tool_name="delivery_tracking",
        )
    )
    await dbSession.commit()


def _limitedScope() -> RelationAccessScope:
    """受限身份口径（非 admin、密级上限 L1）。"""
    return RelationAccessScope(
        visibleEntityTypes=frozenset(),
        maxSecurityLevel="L1",
        isAdmin=False,
        registryLoaded=False,
    )


# ---------------------------------------------------------------------------
# C09 · 三项预置下游全命中 + 遍历终止
# ---------------------------------------------------------------------------


async def test_c09_three_preset_downstreams_all_hit(db_session: AsyncSession) -> None:
    """C09：改承诺交期 ⇒ 逾期行数指标 / 催交清单 / 采购助手**全命中**。"""
    await _seedImpactGraph(db_session)

    analysis = await analyzeImpact(
        db_session,
        entityType="ONTOLOGY_PROPERTY",
        entityKey=_PROPERTY_KEY,
        changedField="PROMISED_DELIVERY_DATE",
    )

    kinds = {path.impactKind for path in analysis.paths}
    assert NODE_METRIC in kinds, "逾期行数指标未命中"
    assert NODE_CHECKLIST in kinds, "催交清单未命中"
    assert NODE_APPLICATION in kinds, "采购助手未命中"
    assert NODE_DOCUMENT in kinds, "文档下游未命中"
    assert NODE_KPI in kinds, "KPI 下游未命中"

    metricPath = next(p for p in analysis.paths if p.impactKind == NODE_METRIC)
    assert metricPath.targetId == _METRIC_NAME
    agentPath = next(p for p in analysis.paths if p.impactKind == NODE_APPLICATION)
    assert agentPath.targetId == _AGENT_CODE

    # 逐条路径：至少有一条路径把字段连到指标
    assert any(
        len(path.steps) >= 2 and path.steps[0] == _PROPERTY_KEY
        for path in analysis.paths
    ), f"路径未从起点字段展开：{analysis.paths}"

    # 完整性：催交清单是「明确登记的依赖」⇒ 上限 PARTIAL
    assert analysis.completeness == PARTIAL, analysis.completeness
    assert analysis.blockingReasons, "登记依赖必须留阻断原因"


async def test_c09_cycle_terminates(db_session: AsyncSession) -> None:
    """C09：类 ↔ 指标成环 ⇒ 遍历**终止**（不无限展开）。"""
    await _seedImpactGraph(db_session)

    analysis = await analyzeImpact(
        db_session,
        entityType="ONTOLOGY_CLASS",
        entityKey=_CLASS_NAME,
        timeoutSeconds=10.0,
    )
    assert analysis.completeness in (COMPLETE, PARTIAL)
    assert analysis.visitedNodes < 100, f"环路未收敛：{analysis.visitedNodes}"
    pathIds = [path.pathId for path in analysis.paths]
    assert len(pathIds) == len(set(pathIds)), "同一目标不得产生重复路径"


async def test_c09_revision_set_and_recheck_token(db_session: AsyncSession) -> None:
    """C09：依赖修订集合 + 重验凭据（同一输入 + 同一核对时点 ⇒ 同一 token）。"""
    await _seedImpactGraph(db_session)
    checkpoint = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)

    first = await analyzeImpact(
        db_session,
        entityType="ONTOLOGY_PROPERTY",
        entityKey=_PROPERTY_KEY,
        baseline="base-v1",
        candidate="cand-v2",
        checkpointAt=checkpoint,
    )
    second = await analyzeImpact(
        db_session,
        entityType="ONTOLOGY_PROPERTY",
        entityKey=_PROPERTY_KEY,
        baseline="base-v1",
        candidate="cand-v2",
        checkpointAt=checkpoint,
    )
    assert first.recheckToken == second.recheckToken, "重验凭据必须可复现"
    assert first.recheckToken.startswith("p105-c3-")
    assert first.revisionSet, "依赖修订集合不能为空"
    assert first.revisionSet == tuple(sorted(first.revisionSet)), "修订集合须有序"

    other = await analyzeImpact(
        db_session,
        entityType="ONTOLOGY_PROPERTY",
        entityKey=_PROPERTY_KEY,
        baseline="base-v1",
        candidate="cand-v3",
        checkpointAt=checkpoint,
    )
    assert other.recheckToken != first.recheckToken, "候选变化 ⇒ 凭据变化"


# ---------------------------------------------------------------------------
# C10 · 空集与超时严格区分
# ---------------------------------------------------------------------------


async def test_c10_verified_zero_impact(db_session: AsyncSession) -> None:
    """C10：确实无下游 ⇒ 「已验证零影响」（不是未知）。"""
    db_session.add(
        OntologyClass(class_name="ISOLATED_CLASS", source_table="T_ISOLATED")
    )
    await db_session.commit()

    analysis = await analyzeImpact(
        db_session, entityType="ONTOLOGY_CLASS", entityKey="ISOLATED_CLASS"
    )
    assert analysis.completeness == ZERO_IMPACT, analysis.completeness
    assert analysis.verifiedZeroImpact is True
    assert analysis.visibleCount() == 0
    assert BLOCK_TIMEOUT not in analysis.blockingReasons


async def test_c10_timeout_is_not_zero_impact(db_session: AsyncSession) -> None:
    """C10：遍历超时 ⇒ 明确标 TIMEOUT，**不返回假零**。"""
    await _seedImpactGraph(db_session)

    analysis = await analyzeImpact(
        db_session,
        entityType="ONTOLOGY_PROPERTY",
        entityKey=_PROPERTY_KEY,
        timeoutSeconds=0.0,
    )
    assert analysis.completeness == TIMEOUT, analysis.completeness
    assert analysis.verifiedZeroImpact is False, "超时不是零影响"
    assert BLOCK_TIMEOUT in analysis.blockingReasons


async def test_c10_node_budget_exhausted_is_not_zero(db_session: AsyncSession) -> None:
    """C10：节点预算耗尽 ⇒ 标 TIMEOUT（不是零影响）。"""
    await _seedImpactGraph(db_session)

    analysis = await analyzeImpact(
        db_session,
        entityType="ONTOLOGY_PROPERTY",
        entityKey=_PROPERTY_KEY,
        maxNodes=1,
    )
    assert analysis.completeness == TIMEOUT
    assert analysis.verifiedZeroImpact is False


# ---------------------------------------------------------------------------
# C11 · 权限裁剪
# ---------------------------------------------------------------------------


async def test_c11_permission_trimmed_hides_name_and_count(db_session: AsyncSession) -> None:
    """C11：受限用户看不到被裁剪的下游**名称与数量**。"""
    await _seedImpactGraph(db_session)
    # 把文档升到 L3 ⇒ 受限（L1）身份不可见
    catalog = (
        await db_session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == _DOCUMENT_ID
            )
        )
    ).scalar_one()
    catalog.security_level = "L3"
    # 同一隐藏文档经**两条边**（类 + 指标）可达 ⇒ 裁剪计数必须按节点去重
    # （否则按边重复扣减会泄漏/误报隐藏数量 ⇒ 安全评审 L1）
    db_session.add(
        DocumentEntityRelation(
            document_id=_DOCUMENT_ID,
            entity_type="ONTOLOGY_METRIC",
            entity_key=_METRIC_NAME,
            relation_type="CONTRACT",
        )
    )
    await db_session.commit()

    analysis = await analyzeImpact(
        db_session,
        entityType="ONTOLOGY_PROPERTY",
        entityKey=_PROPERTY_KEY,
        scope=_limitedScope(),
    )
    documentPaths = [p for p in analysis.paths if p.impactKind == NODE_DOCUMENT]
    assert not documentPaths, "被裁剪的文档不得出现在可见影响项里"
    assert BLOCK_PERMISSION_TRIMMED in analysis.blockingReasons
    assert analysis.verifiedZeroImpact is False, "被裁剪 ≠ 已验证零影响"
    for path in analysis.paths:
        assert path.targetLabel, "可见项必须有标签"

    admin = await analyzeImpact(
        db_session,
        entityType="ONTOLOGY_PROPERTY",
        entityKey=_PROPERTY_KEY,
    )
    assert analysis.visitedNodes == admin.visitedNodes - 1, (
        "visitedNodes 不得含被裁剪节点（且按节点去重，不按路径重复扣减）"
    )


async def test_h1_impact_document_edge_uses_registry_for_runtime_type(
    db_session: AsyncSession,
) -> None:
    """H1：影响图的文档边也要按**注册表**识别业务对象类型（不得用写死枚举）。

    ``QUOT`` 是运行时注册的业务对象码（不在硬编码 ``BUSINESS_ENTITY_TYPES``）。
    """
    await _seedImpactGraph(db_session)
    db_session.add(
        BusinessObject(
            code="QUOT",
            name="报价单",
            primary_domain_id="PROCUREMENT",
        )
    )
    db_session.add(
        DocumentCatalog(
            document_id="DOC-QUOT",
            document_name="报价管理制度",
            document_type="CONTRACT",
            security_level="L1",
            ai_context_enabled=True,
        )
    )
    db_session.add(
        DocumentEntityRelation(
            document_id="DOC-QUOT",
            entity_type="QUOT",
            entity_key="QUOT-001",
            relation_type="CONTRACT",
        )
    )
    await db_session.commit()

    analysis = await analyzeImpact(
        db_session,
        entityType="QUOT",
        entityKey="QUOT",
    )
    assert any(
        path.impactKind == NODE_DOCUMENT and path.targetId == "DOC-QUOT"
        for path in analysis.paths
    ), "注册表内的业务对象类型（QUOT）的文档下游必须入图"


async def test_c11_admin_sees_document_downstream(db_session: AsyncSession) -> None:
    """C11 对照：admin 口径可见该文档下游。"""
    await _seedImpactGraph(db_session)
    catalog = (
        await db_session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == _DOCUMENT_ID
            )
        )
    ).scalar_one()
    catalog.security_level = "L3"
    await db_session.commit()

    adminScope = RelationAccessScope(
        visibleEntityTypes=frozenset(),
        maxSecurityLevel="L3",
        isAdmin=True,
        registryLoaded=True,
    )
    analysis = await analyzeImpact(
        db_session,
        entityType="ONTOLOGY_PROPERTY",
        entityKey=_PROPERTY_KEY,
        scope=adminScope,
    )
    documentPaths = [p for p in analysis.paths if p.impactKind == NODE_DOCUMENT]
    assert documentPaths, "admin 可见该文档下游"
    assert documentPaths[0].targetId == _DOCUMENT_ID
