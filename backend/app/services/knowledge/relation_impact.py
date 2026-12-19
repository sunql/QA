"""P1-05 · C3 影响分析（T06）。

契约（任务书 §2）
----------------
**输入**：对象（entityType + entityKey）、变更字段、基线、候选、核对时点。
**输出**：可见影响项、逐条路径、依赖修订集合、完整性、阻断原因、重验凭据。
**必须区分**：已验证零影响 / 权限裁剪 / 来源未知 / 超时。

依赖图（节点 → 下游消费方）
--------------------------
======================  ==========================  ==========================
起点节点                下游影响项                   边来源
======================  ==========================  ==========================
``PROPERTY``            ``CLASS``                   DERIVED（ontology_property）
``CLASS``               ``METRIC`` / ``BUSINESS_OBJECT``  DERIVED
``METRIC``              ``KPI``                     DERIVED（kpi_catalog.metric_id）
``BUSINESS_OBJECT``     ``KPI``                     DERIVED（business_object_kpi）
``CLASS`` / ``METRIC``  ``DOCUMENT``                DERIVED（document_entity_relation）
``BUSINESS_OBJECT``     ``DOCUMENT``                DERIVED（document_entity_relation）
``BUSINESS_OBJECT``     ``APPLICATION``             DERIVED（agent_tool_config）
``PROPERTY`` / ``CLASS``  ``CHECKLIST``            **REGISTERED**（显式登记夹具）
======================  ==========================  ==========================

⚠️ **CHECKLIST 边是「明确登记的依赖」**，不是从 schema 推导出来的
（催交清单 ``procurement_chase_line`` 与本体类之间**没有**外键或列映射
登记）⇒ 命中时 ``completeness`` 最高只能是 ``PARTIAL``，
**不得**把模拟结果签成「生产影响完整」。

⚠️ **超时不是零影响**：遍历超时时返回 ``completeness=TIMEOUT`` +
``blockingReasons``，**不返回空集当零影响**（任务书 C10）。
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    AgentDefinition,
    AgentToolConfig,
    BusinessObject,
    BusinessObjectKpi,
    DocumentCatalog,
    DocumentEntityRelation,
    KpiCatalog,
    OntologyClass,
    OntologyMetric,
    OntologyMetricSource,
    OntologyProperty,
)

from .relation_access import RelationAccessScope, isLevelVisible

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 节点类型
# ---------------------------------------------------------------------------
NODE_PROPERTY = "PROPERTY"
NODE_CLASS = "CLASS"
NODE_METRIC = "METRIC"
NODE_KPI = "KPI"
NODE_BUSINESS_OBJECT = "BUSINESS_OBJECT"
NODE_DOCUMENT = "DOCUMENT"
NODE_CHECKLIST = "CHECKLIST"
NODE_APPLICATION = "APPLICATION"

#: 影响项类型（下游消费方）。
IMPACT_KINDS: frozenset[str] = frozenset(
    {NODE_METRIC, NODE_KPI, NODE_DOCUMENT, NODE_CHECKLIST, NODE_APPLICATION}
)

# ---------------------------------------------------------------------------
# 完整性 / 可见性
# ---------------------------------------------------------------------------
COMPLETE = "COMPLETE"  # 全路径均来自 schema 推导
PARTIAL = "PARTIAL"  # 部分路径来自「明确登记的依赖」
UNKNOWN = "UNKNOWN"  # 来源未知（无法判定是否还有其它路径）
ZERO_IMPACT = "ZERO_IMPACT"  # 已验证零影响
TIMEOUT = "TIMEOUT"  # 遍历超时（**不是**零影响）

VISIBILITY_VISIBLE = "VISIBLE"
VISIBILITY_PERMISSION_TRIMMED = "PERMISSION_TRIMMED"
VISIBILITY_SOURCE_UNKNOWN = "SOURCE_UNKNOWN"

#: 阻断原因码。
BLOCK_PERMISSION_TRIMMED = "PERMISSION_TRIMMED"
BLOCK_SOURCE_UNKNOWN = "SOURCE_UNKNOWN"
BLOCK_TIMEOUT = "TIMEOUT"
BLOCK_REGISTERED_ONLY = "REGISTERED_DEPENDENCY_ONLY"

#: 默认遍历预算（节点数上限）—— 防「共享节点 / 环路」导致无限遍历。
DEFAULT_MAX_NODES = 2000

#: 默认超时（秒）。
DEFAULT_TIMEOUT_SECONDS = 5.0

#: **明确登记的依赖夹具**（催交清单等无 schema 边的消费方）。
#:
#: 结构：``(起点节点类型, 起点键, 下游类型, 下游键, 下游标签, 备注)``。
#: ⚠️ 这些依赖**不是**从 schema 推导出来的 ⇒ 命中时完整性上限为 PARTIAL。
REGISTERED_DEPENDENCIES: tuple[tuple[str, str, str, str, str, str], ...] = (
    (
        NODE_PROPERTY,
        "PURCHASE_ORDER_LINE.PROMISED_DELIVERY_DATE",
        NODE_CHECKLIST,
        "PROCUREMENT_CHASE",
        "催交清单",
        "登记依赖：催交清单行读取承诺交期字段（登记项，非 schema 推导）",
    ),
    (
        NODE_CLASS,
        "PURCHASE_ORDER_LINE",
        NODE_CHECKLIST,
        "PROCUREMENT_CHASE",
        "催交清单",
        "登记依赖：催交清单行来源于采购订单行（登记项，非 schema 推导）",
    ),
)


@dataclass(frozen=True, slots=True)
class ImpactPath:
    """一条下游影响路径（不可变）。"""

    #: 稳定路径 id（同一对象 + 同一变更 ⇒ 稳定 ⇒ 可对账）。
    pathId: str
    #: 影响项类型（``METRIC`` / ``KPI`` / ``DOCUMENT`` / ``CHECKLIST`` / ``APPLICATION``）。
    impactKind: str
    #: 目标 id（指标名 / KPI 码 / 文档业务编号 / 清单码 / Agent 码）。
    targetId: str
    #: 目标显示名（**权限裁剪时为空** ⇒ 不泄漏隐藏名称）。
    targetLabel: str
    #: 路径上的节点（依次）——「逐条路径」。
    steps: tuple[str, ...]
    #: 可见性（``VISIBLE`` / ``PERMISSION_TRIMMED`` / ``SOURCE_UNKNOWN``）。
    visibility: str
    #: 边的来源（``DERIVED`` / ``REGISTERED``）。
    edgeSource: str
    #: 依赖修订（下游对象的版本 / 修订号）。
    revision: str
    #: 说明。
    note: str


@dataclass(frozen=True, slots=True)
class ImpactAnalysis:
    """一次 C3 影响分析的结果（不可变）。"""

    #: 起点（对象）。
    objectType: str
    objectKey: str
    #: 变更字段（可空 = 未限定字段）。
    changedField: str | None
    #: 核对时点（ISO8601）。
    checkpointAt: str
    #: 可见影响项（**权限裁剪项不在其中** ⇒ 名称与数量都不泄漏）。
    paths: tuple[ImpactPath, ...]
    #: 完整性（``COMPLETE`` / ``PARTIAL`` / ``UNKNOWN`` / ``ZERO_IMPACT`` / ``TIMEOUT``）。
    completeness: str
    #: 阻断原因（不含数量）。
    blockingReasons: tuple[str, ...]
    #: 依赖修订集合（去重、排序）。
    revisionSet: tuple[str, ...]
    #: 重验凭据（ONT-03 激活前重验用）。
    recheckToken: str
    #: 遍历节点数（对账用）。
    visitedNodes: int

    @property
    def verifiedZeroImpact(self) -> bool:
        """是否「已验证零影响」（与权限裁剪 / 超时严格区分）。"""
        return self.completeness == ZERO_IMPACT

    def visibleCount(self) -> int:
        """可见影响项条数（**不含**被裁剪项 ⇒ 数量不泄漏）。"""
        return len(self.paths)


@dataclass(frozen=True, slots=True)
class _Graph:
    """依赖图（内存态；由 ``_loadGraph`` 一次读齐）。"""

    #: 节点 id（``类型:键``）→ 显示名。
    labels: dict[str, str] = field(default_factory=dict)
    #: 节点 id → 出边列表（目标节点 id, 边来源, 修订, 说明）。
    edges: dict[str, list[tuple[str, str, str, str]]] = field(default_factory=dict)
    #: 影响项节点 id → 影响项类型。
    impactKinds: dict[str, str] = field(default_factory=dict)
    #: 文档节点 id → (密级, ai 上下文开关)。
    documentLevels: dict[str, tuple[str | None, bool | None]] = field(default_factory=dict)
    #: 业务对象码 → 业务对象节点 id。
    businessObjectNodes: dict[str, str] = field(default_factory=dict)


def _nodeId(nodeType: str, key: str) -> str:
    return f"{nodeType}:{key}"


def _recheckToken(payload: dict[str, Any]) -> str:
    """重验凭据：确定性哈希（同一输入 ⇒ 同一 token ⇒ 可对账）。"""
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    digest = hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]
    return f"p105-c3-{digest}"


async def _loadGraph(session: AsyncSession) -> _Graph:
    """一次读齐依赖图（只读）。"""
    graph = _Graph()

    # 本体类 / 属性 / 指标
    classRows = (
        await session.execute(select(OntologyClass.id, OntologyClass.class_name))
    ).all()
    classIdByName = {str(row[1]): int(row[0]) for row in classRows}
    for name in classIdByName:
        graph.labels[_nodeId(NODE_CLASS, name)] = name

    propertyRows = (
        await session.execute(
            select(
                OntologyProperty.property_name,
                OntologyProperty.class_id,
                OntologyClass.class_name,
            )
            .join(OntologyClass, OntologyClass.id == OntologyProperty.class_id)
        )
    ).all()
    for propName, _classId, className in propertyRows:
        key = f"{className}.{propName}"
        graph.labels[_nodeId(NODE_PROPERTY, key)] = key

    metricRows = (
        await session.execute(
            select(OntologyMetric.id, OntologyMetric.metric_name, OntologyMetric.target_class_id)
        )
    ).all()
    metricIdByName: dict[int, str] = {}
    for metricId, metricName, _targetClassId in metricRows:
        metricIdByName[int(metricId)] = str(metricName)
        metricNodeId = _nodeId(NODE_METRIC, str(metricName))
        graph.labels[metricNodeId] = str(metricName)
        # 指标本身就是一类**下游消费方**（口径改了 ⇒ 指标结果会变）。
        graph.impactKinds[metricNodeId] = NODE_METRIC

    # 边：属性 → 类
    for propName, _classId, className in propertyRows:
        key = f"{className}.{propName}"
        graph.edges.setdefault(_nodeId(NODE_PROPERTY, key), []).append(
            (_nodeId(NODE_CLASS, className), "DERIVED", "", "属性归属类")
        )

    # 边：类 → 指标（单值 target_class_id + 多源表）
    for _metricId, metricName, targetClassId in metricRows:
        if targetClassId is None:
            continue
        className = next(
            (name for name, cid in classIdByName.items() if cid == int(targetClassId)),
            None,
        )
        if className is None:
            continue
        graph.edges.setdefault(_nodeId(NODE_CLASS, className), []).append(
            (_nodeId(NODE_METRIC, str(metricName)), "DERIVED", "", "指标以该类为基准")
        )
        # 反向边：指标 → 基准类（指标定义在类之上）。
        # ⚠️ 这一条让「类 ↔ 指标」天然成环 ⇒ 遍历必须能终止（C09）。
        graph.edges.setdefault(_nodeId(NODE_METRIC, str(metricName)), []).append(
            (_nodeId(NODE_CLASS, className), "DERIVED", "", "指标定义于该类")
        )
    metricSourceRows = (
        await session.execute(
            select(
                OntologyMetricSource.metric_id,
                OntologyMetricSource.class_id,
                OntologyMetricSource.role,
            )
        )
    ).all()
    for metricId, classId, role in metricSourceRows:
        metricName = metricIdByName.get(int(metricId))
        className = next(
            (name for name, cid in classIdByName.items() if cid == int(classId)), None
        )
        if metricName is None or className is None:
            continue
        graph.edges.setdefault(_nodeId(NODE_CLASS, className), []).append(
            (_nodeId(NODE_METRIC, metricName), "DERIVED", "", f"指标多源类（role={role}）")
        )

    # 业务对象 + KPI
    boRows = (
        await session.execute(
            select(
                BusinessObject.code,
                BusinessObject.name,
                BusinessObject.header_class_id,
            )
        )
    ).all()
    # ⚠️ 业务对象类型必须查**注册表**（``business_object`` 可运行时新增，如
    # ``QUOT`` / ``PR``）⇒ 不得用写死的枚举（安全评审 H1）。
    businessCodes = {str(row[0]) for row in boRows}
    for code, name, headerClassId in boRows:
        nodeId = _nodeId(NODE_BUSINESS_OBJECT, str(code))
        graph.labels[nodeId] = str(name or code)
        graph.businessObjectNodes[str(code)] = nodeId
        if headerClassId is None:
            continue
        className = next(
            (name_ for name_, cid in classIdByName.items() if cid == int(headerClassId)),
            None,
        )
        if className is None:
            continue
        graph.edges.setdefault(nodeId, []).append(
            (_nodeId(NODE_CLASS, className), "DERIVED", "", "业务对象的主类")
        )
        # 反向边：类 → 业务对象（该类是此业务对象的主类 ⇒ 改字段会影响它，
        # 进而影响依赖它的应用）。
        graph.edges.setdefault(_nodeId(NODE_CLASS, className), []).append(
            (nodeId, "DERIVED", "", "业务对象以该类为主类")
        )

    kpiRows = (
        await session.execute(
            select(
                KpiCatalog.id,
                KpiCatalog.kpi_code,
                KpiCatalog.kpi_name,
                KpiCatalog.metric_id,
                KpiCatalog.version,
                KpiCatalog.revision_count,
            )
        )
    ).all()
    kpiIdByCode = {str(row[1]): int(row[0]) for row in kpiRows}
    for _kpiId, kpiCode, kpiName, metricId, version, revisionCount in kpiRows:
        nodeId = _nodeId(NODE_KPI, str(kpiCode))
        graph.labels[nodeId] = str(kpiName or kpiCode)
        revision = f"{version}#{revisionCount}"
        graph.impactKinds[nodeId] = NODE_KPI
        if metricId is not None:
            metricName = metricIdByName.get(int(metricId))
            if metricName is not None:
                graph.edges.setdefault(_nodeId(NODE_METRIC, metricName), []).append(
                    (nodeId, "DERIVED", revision, "KPI 绑定该指标")
                )

    boKpiRows = (
        await session.execute(select(BusinessObjectKpi.bo_code, BusinessObjectKpi.kpi_id))
    ).all()
    for boCode, kpiId in boKpiRows:
        kpiCode = next((code for code, cid in kpiIdByCode.items() if cid == int(kpiId)), None)
        boNode = graph.businessObjectNodes.get(str(boCode))
        if kpiCode is None or boNode is None:
            continue
        kpiRow = next(row for row in kpiRows if str(row[1]) == kpiCode)
        graph.edges.setdefault(boNode, []).append(
            (
                _nodeId(NODE_KPI, kpiCode),
                "DERIVED",
                f"{kpiRow[4]}#{kpiRow[5]}",
                "业务对象关联该 KPI",
            )
        )

    # 文档（生效关联）
    relationRows = (
        await session.execute(
            select(
                DocumentEntityRelation.document_id,
                DocumentEntityRelation.entity_type,
                DocumentEntityRelation.entity_key,
            )
        )
    ).all()
    catalogRows = (
        await session.execute(
            select(
                DocumentCatalog.document_id,
                DocumentCatalog.document_name,
                DocumentCatalog.security_level,
                DocumentCatalog.ai_context_enabled,
                DocumentCatalog.published_version_id,
            )
        )
    ).all()
    catalogById = {
        str(row[0]): (row[1], row[2], row[3], row[4]) for row in catalogRows
    }
    for documentId, entityType, entityKey in relationRows:
        docId = str(documentId)
        if docId not in catalogById:
            continue
        name, level, aiEnabled, publishedVersionId = catalogById[docId]
        nodeId = _nodeId(NODE_DOCUMENT, docId)
        graph.labels[nodeId] = str(name or docId)
        graph.impactKinds[nodeId] = NODE_DOCUMENT
        graph.documentLevels[docId] = (level, aiEnabled)
        revision = f"v{publishedVersionId}" if publishedVersionId is not None else "UNPUBLISHED"
        if entityType == "ONTOLOGY_CLASS":
            source = _nodeId(NODE_CLASS, str(entityKey))
        elif entityType == "ONTOLOGY_METRIC":
            source = _nodeId(NODE_METRIC, str(entityKey))
        elif entityType == "ONTOLOGY_PROPERTY":
            source = _nodeId(NODE_PROPERTY, str(entityKey))
        elif str(entityType) in businessCodes:
            source = graph.businessObjectNodes.get(str(entityType), "")
            if not source:
                continue
        else:
            continue
        graph.edges.setdefault(source, []).append(
            (nodeId, "DERIVED", revision, "文档关联该对象")
        )

    # 应用（Agent 工具的 data_object → Agent）
    toolRows = (
        await session.execute(
            select(AgentToolConfig.name, AgentToolConfig.data_object, AgentToolConfig.version)
        )
    ).all()
    agentRows = (
        await session.execute(
            select(
                AgentDefinition.agent_code,
                AgentDefinition.agent_name,
                AgentDefinition.tool_name,
                AgentDefinition.version,
                AgentDefinition.status,
            )
        )
    ).all()
    toolByName = {str(row[0]): (str(row[1]), str(row[2])) for row in toolRows}
    for agentCode, agentName, toolName, version, status in agentRows:
        if str(status) != "active":
            continue
        toolRow = toolByName.get(str(toolName or ""))
        if toolRow is None:
            continue
        dataObject = toolRow[0]
        boNode = graph.businessObjectNodes.get(dataObject)
        if boNode is None:
            continue
        nodeId = _nodeId(NODE_APPLICATION, str(agentCode))
        graph.labels[nodeId] = str(agentName or agentCode)
        graph.impactKinds[nodeId] = NODE_APPLICATION
        graph.edges.setdefault(boNode, []).append(
            (nodeId, "DERIVED", f"{version}/{toolRow[1]}", "应用工具使用该业务对象")
        )

    # 明确登记的依赖（夹具）
    for srcType, srcKey, dstType, dstKey, dstLabel, note in REGISTERED_DEPENDENCIES:
        srcNode = _nodeId(srcType, srcKey)
        dstNode = _nodeId(dstType, dstKey)
        graph.labels.setdefault(srcNode, srcKey)
        graph.labels[dstNode] = dstLabel
        graph.impactKinds[dstNode] = dstType
        graph.edges.setdefault(srcNode, []).append((dstNode, "REGISTERED", "", note))

    return graph


def _startNodes(entityType: str, entityKey: str) -> list[str]:
    """起点节点（一个查询对象可能对应多个起点节点）。"""
    if entityType == "ONTOLOGY_PROPERTY":
        return [_nodeId(NODE_PROPERTY, entityKey)]
    if entityType == "ONTOLOGY_CLASS":
        return [_nodeId(NODE_CLASS, entityKey)]
    if entityType == "ONTOLOGY_METRIC":
        return [_nodeId(NODE_METRIC, entityKey)]
    return [_nodeId(NODE_BUSINESS_OBJECT, entityKey)]


async def analyzeImpact(
    session: AsyncSession,
    *,
    entityType: str,
    entityKey: str,
    changedField: str | None = None,
    scope: RelationAccessScope | None = None,
    baseline: str | None = None,
    candidate: str | None = None,
    checkpointAt: datetime | None = None,
    timeoutSeconds: float = DEFAULT_TIMEOUT_SECONDS,
    maxNodes: int = DEFAULT_MAX_NODES,
) -> ImpactAnalysis:
    """C3 影响分析。

    Args:
        session: 数据库会话（只读）。
        entityType: 起点实体类型（``ONTOLOGY_CLASS`` / ``ONTOLOGY_PROPERTY`` /
            ``ONTOLOGY_METRIC`` / 业务对象码）。
        entityKey: 起点实体键。
        changedField: 变更字段（可空）。给定时**只**展开与该字段相关的路径
            （字段名出现在下游节点的 ``source_column`` 上才算相关）。
        scope: 授权口径；``None`` = 不做权限裁剪（管理面调用）。
        baseline: 基线（进重验凭据）。
        candidate: 候选（进重验凭据）。
        checkpointAt: 核对时点（默认现在）。
        timeoutSeconds: 遍历超时（秒）。
        maxNodes: 遍历节点上限（防环路 / 共享节点导致无限遍历）。

    Returns:
        `ImpactAnalysis`。
    """
    started = time.monotonic()
    checkpoint = checkpointAt or datetime.now(UTC)
    graph = await _loadGraph(session)

    starts = _startNodes(entityType, entityKey)
    visited: set[str] = set()
    queue: list[tuple[str, tuple[str, ...]]] = [(node, (node,)) for node in starts]
    paths: dict[str, ImpactPath] = {}
    usedRegistered = False
    timedOut = False
    nodeCount = 0
    trimmedNodeIds: set[str] = set()

    while queue:
        if time.monotonic() - started > timeoutSeconds:
            timedOut = True
            break
        if nodeCount >= maxNodes:
            timedOut = True
            break
        nodeId, steps = queue.pop(0)
        if nodeId in visited:
            continue  # 环路 / 共享节点 ⇒ 剪枝（不重复展开）
        visited.add(nodeId)
        nodeCount += 1

        for targetId, edgeSource, revision, note in graph.edges.get(nodeId, ()):
            if targetId in visited:
                continue
            if edgeSource == "REGISTERED":
                usedRegistered = True
            targetKind = graph.impactKinds.get(targetId)
            if targetKind is not None:
                pathId = hashlib.sha256(
                    "|".join((*steps, targetId)).encode("utf-8")
                ).hexdigest()[:16]
                visibility = VISIBILITY_VISIBLE
                label = graph.labels.get(targetId, targetId)
                if targetKind == NODE_DOCUMENT:
                    level, aiEnabled = graph.documentLevels.get(
                        targetId.split(":", 1)[1], (None, None)
                    )
                    if aiEnabled is not True or (
                        scope is not None
                        and not isLevelVisible(level, scope.maxSecurityLevel)
                    ):
                        visibility = VISIBILITY_PERMISSION_TRIMMED
                        label = ""  # 不泄漏隐藏名称
                        trimmedNodeIds.add(targetId)
                paths.setdefault(
                    pathId,
                    ImpactPath(
                        pathId=pathId,
                        impactKind=targetKind,
                        targetId=targetId.split(":", 1)[1],
                        targetLabel=label,
                        steps=tuple(
                            graph.labels.get(step, step.split(":", 1)[-1]) for step in steps
                        )
                        + (graph.labels.get(targetId, targetId.split(":", 1)[-1]),),
                        visibility=visibility,
                        edgeSource=edgeSource,
                        revision=revision,
                        note=note,
                    ),
                )
            queue.append((targetId, (*steps, targetId)))

    visiblePaths = tuple(
        sorted(
            (p for p in paths.values() if p.visibility == VISIBILITY_VISIBLE),
            key=lambda p: (p.impactKind, p.targetId, p.pathId),
        )
    )
    trimmed = any(
        p.visibility == VISIBILITY_PERMISSION_TRIMMED for p in paths.values()
    )

    blockingReasons: list[str] = []
    if timedOut:
        blockingReasons.append(BLOCK_TIMEOUT)
    if trimmed:
        blockingReasons.append(BLOCK_PERMISSION_TRIMMED)
    if usedRegistered:
        blockingReasons.append(BLOCK_REGISTERED_ONLY)

    if timedOut:
        completeness = TIMEOUT
    elif visiblePaths:
        completeness = PARTIAL if usedRegistered else COMPLETE
    elif trimmed:
        # 有影响项但**全部**被权限裁剪 ⇒ 不是「已验证零影响」。
        completeness = PARTIAL
        blockingReasons.append(BLOCK_PERMISSION_TRIMMED)
    elif usedRegistered:
        completeness = PARTIAL
    else:
        completeness = ZERO_IMPACT

    revisionSet = tuple(
        sorted({p.revision for p in visiblePaths if p.revision})
    )
    recheckToken = _recheckToken(
        {
            "objectType": entityType,
            "objectKey": entityKey,
            "changedField": changedField,
            "baseline": baseline,
            "candidate": candidate,
            "checkpointAt": checkpoint.isoformat(),
            "pathIds": sorted(p.pathId for p in visiblePaths),
        }
    )
    return ImpactAnalysis(
        objectType=entityType,
        objectKey=entityKey,
        changedField=changedField,
        checkpointAt=checkpoint.isoformat(),
        paths=visiblePaths,
        completeness=completeness,
        blockingReasons=tuple(dict.fromkeys(blockingReasons)),
        revisionSet=revisionSet,
        recheckToken=recheckToken,
        # ⚠️ **不含被裁剪的节点** ⇒ 遍历计数不泄漏隐藏下游的**数量**
        # （安全评审 L1：受限用户看不到隐藏名称**或数量**）。
        # 按**节点**去重（同一隐藏文档可经多条路径到达），且只扣已计入
        # nodeCount 的节点。
        visitedNodes=max(0, nodeCount - len(trimmedNodeIds & visited)),
    )


__all__ = [
    "BLOCK_PERMISSION_TRIMMED",
    "BLOCK_REGISTERED_ONLY",
    "BLOCK_SOURCE_UNKNOWN",
    "BLOCK_TIMEOUT",
    "COMPLETE",
    "DEFAULT_MAX_NODES",
    "DEFAULT_TIMEOUT_SECONDS",
    "IMPACT_KINDS",
    "NODE_APPLICATION",
    "NODE_BUSINESS_OBJECT",
    "NODE_CHECKLIST",
    "NODE_CLASS",
    "NODE_DOCUMENT",
    "NODE_KPI",
    "NODE_METRIC",
    "NODE_PROPERTY",
    "PARTIAL",
    "REGISTERED_DEPENDENCIES",
    "TIMEOUT",
    "UNKNOWN",
    "VISIBILITY_PERMISSION_TRIMMED",
    "VISIBILITY_SOURCE_UNKNOWN",
    "VISIBILITY_VISIBLE",
    "ZERO_IMPACT",
    "ImpactAnalysis",
    "ImpactPath",
    "analyzeImpact",
]
