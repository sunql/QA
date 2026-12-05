"""Neo4j 图数据库客户端。

负责：连接管理、节点 CRUD（CQL）、关系维护。

连接参数从 app.config.getSettings().neo4j* 读取。
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import urlparse, urlunparse

from neo4j import Driver, GraphDatabase

from app.config import getSettings
from app.domain.enums import ClassRelationType
from app.domain.graph_allowlist import (
    BUSINESS_ENTITY_LABELS,
    BUSINESS_RELATION_TYPES,
    FACT_LABELS,
    FACT_RELATION_TYPES,
)

logger = logging.getLogger(__name__)

# 仅允许删除这些已知 label（deleteNode 通过字符串拼接 label，必须白名单防注入）
_ALLOWED_LABELS = frozenset({"Class", "Property", "Metric", "KpiCatalog"})

# =============================================================================
# 业务实体子图（Phase 6.2 feat-semantic-relations）
# =============================================================================
#
# 业务实体 label / 关系类型白名单住在 `app.domain.graph_allowlist`（单选事实源）：
# 发布校验码 `GRF-001` 也要用它们，而校验模块不该反向 import 基础设施层。
# 这里 re-export，历史调用方（`from app.infrastructure.neo4j_client import
# BUSINESS_ENTITY_LABELS`）不受影响。

# 多跳遍历上限（Phase 6.3）：防止无界 variable-length path 拖垮图库。
# 业务链路语义上限为 5 跳（Supplier->Material<-PO->GR->IQC->NCR）。
_MAX_TRAVERSAL_HOPS = 5

# 单次遍历返回的路径数上限（feat-business-graph-backfill）：demo 图无此担忧，
# 真实采购数据入图后百万级边下 variable-length path 可能展开数十万行，
# 无上限会把图库和 API 一起拖垮。CQL 里以 LIMIT $pathLimit 参数化消费。
_MAX_TRAVERSAL_PATHS = 1_000

# 批量写分批大小（feat-business-graph-backfill）：UNWIND 每批参数行数。
# 真实采购数据规模（35 万供应对 / 92 万 CONTAINS 行）下平衡单事务内存与往返次数。
_BUSINESS_BATCH_SIZE = 10_000


# 本体「类 × 类」语义关系类型（Phase 5.6 关系重构）：直接由 ClassRelationType 枚举派生，
# 枚举是词表单点事实（service 侧 _CLASS_RELATION_VALUES 同源），不会手写漂移。
# 由用户在本体页「语义关系」Tab 显式声明，Neo4j (:Class)-[:{TYPE}]->(:Class) 为镜像。
# 与 JOIN 边区分：JOIN 是 ontology_join（按列配对 NL2SQL）的入图边，走 linkClassJoin，
# 不在此白名单内。CQL 关系类型不可参数化，白名单防注入。
CLASS_RELATION_TYPES = frozenset(rel.value for rel in ClassRelationType)


def _assertBusinessLabel(label: str) -> None:
    """业务节点 label 白名单校验（CQL 拼接前置防御）。"""
    if label not in BUSINESS_ENTITY_LABELS:
        raise ValueError(f"Invalid business entity label: {label!r}")


def _assertBusinessRelation(relType: str) -> None:
    """业务关系类型白名单校验（CQL 拼接前置防御）。"""
    if relType not in BUSINESS_RELATION_TYPES:
        raise ValueError(f"Invalid business relation type: {relType!r}")


def _assertClassRelation(relType: str) -> None:
    """类级语义关系类型白名单校验（CQL 拼接前置防御）。"""
    if relType not in CLASS_RELATION_TYPES:
        raise ValueError(f"Invalid class relation type: {relType!r}")


def _sanitizeUri(uri: str) -> str:
    """去除 URI 中可能内嵌的凭据，避免密码写入日志。"""
    parsed = urlparse(uri)
    if parsed.username is None and parsed.password is None:
        return uri
    netloc = parsed.hostname or ""
    if parsed.port:
        netloc += f":{parsed.port}"
    return urlunparse(parsed._replace(netloc=netloc))


def _getDriver() -> Driver:
    settings = getSettings()
    return GraphDatabase.driver(
        settings.neo4jUri,
        auth=(settings.neo4jUser, settings.neo4jPassword),
        # 过滤 INFORMATION 级通知（如 MATCH 双模式触发的 cartesian product 提示），
        # 保留 WARNING/ERROR，避免 seed 同步时刷屏
        notifications_min_severity="WARNING",
    )


_DRIVER: Driver | None = None


def getDriver() -> Driver:
    global _DRIVER  # noqa: PLW0603
    if _DRIVER is None:
        _DRIVER = _getDriver()
        logger.info("Neo4j driver created: %s", _sanitizeUri(getSettings().neo4jUri))
    return _DRIVER


def closeDriver() -> None:
    global _DRIVER  # noqa: PLW0603
    if _DRIVER is not None:
        _DRIVER.close()
        _DRIVER = None
        logger.info("Neo4j driver closed")


# =============================================================================
# Node operations
# =============================================================================


def getClassIds() -> set[str]:
    """读全部 Class 节点 unified_id（对账用：COALESCE 兼容旧节点 id 属性）。

    迁移期间节点可能仅有旧 id 属性（INTEGER）或新 unified_id 属性（STRING）；
    COALESCE(unified_id, toString(id)) 两列均兼容。迁移完成后统一只有 unified_id。
    """
    driver = getDriver()
    with driver.session() as session:
        return {
            str(record["uid"])
            for record in session.run(
                "MATCH (c:Class) RETURN COALESCE(c.unified_id, toString(c.id)) AS uid"
            )
        }


def getPropertyIds() -> set[str]:
    """读全部 Property 节点 unified_id（对账用）。兼容旧节点 id 属性。"""
    driver = getDriver()
    with driver.session() as session:
        return {
            str(record["uid"])
            for record in session.run(
                "MATCH (p:Property) RETURN COALESCE(p.unified_id, toString(p.id)) AS uid"
            )
        }


def getMetricIds() -> set[str]:
    """读全部 Metric 节点 unified_id（对账用）。兼容旧节点 id 属性。"""
    driver = getDriver()
    with driver.session() as session:
        return {
            str(record["uid"])
            for record in session.run(
                "MATCH (m:Metric) RETURN COALESCE(m.unified_id, toString(m.id)) AS uid"
            )
        }


def getKpiCatalogIds() -> set[str]:
    """读全部 KpiCatalog 节点 unified_id（对账用）。兼容旧节点 id 属性。"""
    driver = getDriver()
    with driver.session() as session:
        return {
            str(record["uid"])
            for record in session.run(
                "MATCH (k:KpiCatalog) RETURN COALESCE(k.unified_id, toString(k.id)) AS uid"
            )
        }


def getJoinPairs() -> set[tuple[str, str]]:
    """读全部 JOIN 边 (sourceUid, targetUid)（对账用；COALESCE 兼容旧节点 id 属性）。"""
    driver = getDriver()
    with driver.session() as session:
        return {
            (str(record["sourceUid"]), str(record["targetUid"]))
            for record in session.run(
                "MATCH (a:Class)-[:JOIN]->(b:Class) "
                "RETURN COALESCE(a.unified_id, toString(a.id)) AS sourceUid, "
                "       COALESCE(b.unified_id, toString(b.id)) AS targetUid"
            )
        }


def getRelationTriples() -> set[tuple[str, str, str]]:
    """读全部语义关系边 (sourceUid, targetUid, relType)（对账用）。COALESCE 兼容旧节点。"""
    driver = getDriver()
    with driver.session() as session:
        return {
            (str(record["sourceUid"]), str(record["targetUid"]), record["relType"])
            for record in session.run(
                "MATCH (a:Class)-[r]->(b:Class) "
                "WHERE type(r) <> 'JOIN' "
                "RETURN COALESCE(a.unified_id, toString(a.id)) AS sourceUid, "
                "       COALESCE(b.unified_id, toString(b.id)) AS targetUid, "
                "       type(r) AS relType"
            )
        }


def deleteNode(label: str, unified_id: str) -> int:
    """删除指定 label 和 unified_id 的节点（同时删除关联关系）。返回删除的节点数。

    label 必须来自 _ALLOWED_LABELS 白名单（CQL 标签不可参数化，需防御性校验）。
    """
    if label not in _ALLOWED_LABELS:
        raise ValueError(f"Invalid label: {label}")
    driver = getDriver()
    cql = f"""
        MATCH (n:{label} {{unified_id: $unified_id}})
        DETACH DELETE n
        RETURN count(n) AS deleted
    """
    with driver.session() as session:
        [record] = session.run(cql, unified_id=unified_id)
        return int(record["deleted"])


# =============================================================================
# Upsert operations（幂等：建则建、有则改；seed 与 update 共用）
# =============================================================================


def upsertClassNode(
    unified_id: str, name: str, alias: str | None, description: str | None, sourceTable: str | None
) -> None:
    """按 unified_id 幂等创建/更新 Class 节点属性。"""
    driver = getDriver()
    cql = """
        MERGE (c:Class {unified_id: $unified_id})
        SET c.name = $name, c.alias = $alias,
            c.description = $description, c.sourceTable = $sourceTable
        RETURN c
    """
    with driver.session() as session:
        session.run(
            cql, unified_id=unified_id, name=name, alias=alias, description=description, sourceTable=sourceTable
        )


def upsertPropertyNode(
    unified_id: str,
    name: str,
    alias: str | None,
    dataType: str,
    sourceColumn: str | None,
    isPrimaryKey: bool,
    isForeignKey: bool,
) -> None:
    """按 unified_id 幂等创建/更新 Property 节点属性。"""
    driver = getDriver()
    cql = """
        MERGE (p:Property {unified_id: $unified_id})
        SET p.name = $name, p.alias = $alias,
            p.dataType = $dataType, p.sourceColumn = $sourceColumn,
            p.isPrimaryKey = $isPrimaryKey, p.isForeignKey = $isForeignKey
        RETURN p
    """
    with driver.session() as session:
        session.run(
            cql,
            unified_id=unified_id, name=name, alias=alias, dataType=dataType,
            sourceColumn=sourceColumn, isPrimaryKey=isPrimaryKey, isForeignKey=isForeignKey,
        )


def upsertMetricNode(
    unified_id: str,
    name: str,
    alias: str | None,
    formula: str,
    aggFunction: str,
) -> None:
    """按 unified_id 幂等创建/更新 Metric 节点属性。"""
    driver = getDriver()
    cql = """
        MERGE (m:Metric {unified_id: $unified_id})
        SET m.name = $name, m.alias = $alias,
            m.formula = $formula, m.aggFunction = $aggFunction
        RETURN m
    """
    with driver.session() as session:
        session.run(cql, unified_id=unified_id, name=name, alias=alias, formula=formula, aggFunction=aggFunction)


def upsertKpiCatalogNode(
    unified_id: str,
    code: str,
    name: str | None,
    status: str,
    owner: str | None,
    unit: str | None,
) -> None:
    """按 unified_id 幂等创建/更新 KpiCatalog 节点属性。

    D3 语义：KPI 向量只为 PUBLISHED 建，但**图节点全状态都保留** —— DRAFT /
    DEPRECATED 同样建节点，status 属性原地更新，故用 MERGE 而非 CREATE。
    """
    driver = getDriver()
    cql = """
        MERGE (k:KpiCatalog {unified_id: $unified_id})
        SET k.code = $code, k.name = $name, k.status = $status,
            k.owner = $owner, k.unit = $unit
        RETURN k
    """
    with driver.session() as session:
        session.run(
            cql, unified_id=unified_id, code=code, name=name,
            status=status, owner=owner, unit=unit,
        )


# =============================================================================
# Relationship operations
# =============================================================================


def linkClassHasProperty(classUid: str, propertyUid: str) -> None:
    """Class -[:HAS_PROPERTY]-> Property（按 unified_id 匹配）。"""
    driver = getDriver()
    cql = """
        MATCH (c:Class {unified_id: $classUid}), (p:Property {unified_id: $propertyUid})
        MERGE (c)-[:HAS_PROPERTY]->(p)
    """
    with driver.session() as session:
        session.run(cql, classUid=classUid, propertyUid=propertyUid)


def linkPropertyReferences(propertyUid: str, refClassUid: str) -> None:
    """Property -[:REFERENCES]-> Class（按 unified_id 匹配）。"""
    driver = getDriver()
    cql = """
        MATCH (p:Property {unified_id: $propertyUid}), (c:Class {unified_id: $refClassUid})
        MERGE (p)-[:REFERENCES]->(c)
    """
    with driver.session() as session:
        session.run(cql, propertyUid=propertyUid, refClassUid=refClassUid)


def linkMetricDerivedFrom(metricUid: str, classUid: str) -> None:
    """Metric -[:DERIVED_FROM]-> Class（按 unified_id 匹配）。"""
    driver = getDriver()
    cql = """
        MATCH (m:Metric {unified_id: $metricUid}), (c:Class {unified_id: $classUid})
        MERGE (m)-[:DERIVED_FROM]->(c)
    """
    with driver.session() as session:
        session.run(cql, metricUid=metricUid, classUid=classUid)


def linkKpiMeasuredBy(kpiUid: str, metricUid: str) -> None:
    """KpiCatalog -[:MEASURED_BY]-> Metric（按 unified_id 匹配；MERGE 幂等）。

    两端节点须已存在（MATCH 而非 MERGE 建节点），与 linkMetricDerivedFrom 同款。

    **只加不删**：KPI 的 metric_id 变更后旧边会残留 ⇒ 需要「边集合精确等于
    当前 metric_id」的语义请用 setKpiMeasuredBy（对账/补边场景仍用本函数）。
    """
    driver = getDriver()
    cql = """
        MATCH (k:KpiCatalog {unified_id: $kpiUid}), (m:Metric {unified_id: $metricUid})
        MERGE (k)-[:MEASURED_BY]->(m)
    """
    with driver.session() as session:
        session.run(cql, kpiUid=kpiUid, metricUid=metricUid)


def _setKpiMeasuredByTx(
    tx: Any, kpiUid: str, metricUid: str | None
) -> tuple[bool, bool]:
    """事务内：删旧 MEASURED_BY 边 → 按目标 metric 建边。

    返回 ``(kpiExists, metricLinked)``：
    - ``kpiExists``：KPI 节点在图里（不在 ⇒ 静默无操作，文档约定）；
    - ``metricLinked``：目标 metric 命中并建了边（未命中 ⇒ 边未建成，需告警）。

    三条语句（探测 KPI 存在性 / 删旧边 / 建新边）**必须**在同一个事务里：
    分两次 auto-commit 时，中途失败会留下「边被删掉却没建回来」的半应用状态，
    而本仓 D4 不允许 outbox / 重试队列 ⇒ 错状态会静默留存。
    """
    kpiRecord = tx.run(
        "MATCH (k:KpiCatalog {unified_id: $kpiUid}) RETURN count(k) AS cnt",
        kpiUid=kpiUid,
    ).single()
    kpiExists = bool(kpiRecord and kpiRecord["cnt"])
    tx.run(
        "MATCH (k:KpiCatalog {unified_id: $kpiUid})-[r:MEASURED_BY]->() DELETE r",
        kpiUid=kpiUid,
    )
    if metricUid is None:
        return kpiExists, False
    linkRecord = tx.run(
        "MATCH (k:KpiCatalog {unified_id: $kpiUid}), "
        "(m:Metric {unified_id: $metricUid}) MERGE (k)-[:MEASURED_BY]->(m) "
        "RETURN m.unified_id AS metricUid",
        kpiUid=kpiUid,
        metricUid=metricUid,
    ).single()
    return kpiExists, linkRecord is not None


def setKpiMeasuredBy(kpiUid: str, metricUid: str | None) -> None:
    """把 KPI 节点的 MEASURED_BY 边集合置为恰好一条（或零条）。

    metricUid 为 None ⇒ 删除该 KPI 节点现有的全部 MEASURED_BY 边、不建新边；
    否则 ⇒ 先删旧边，再按 metricUid MERGE 一条新边。
    KPI 节点不存在时静默无操作（MATCH 不命中 ⇒ 无语句效果）。

    为什么不用 linkKpiMeasuredBy（只加不删）：KPI 的 metric_id 从 A 改到 B（或
    被清空）后，旧边仍在 ⇒ 图里出现「同一 KPI 被两个指标测量」的自相矛盾数据，
    而图是喂给 LLM 的语义源，错的边会被当成事实讲出来。故写路径必须
    「先删后建」，边集合与 PG 的 metric_id 精确一致。

    metric 端用 MATCH（而非 MERGE 建节点）⇒ 指标节点尚未入图时不凭空造点，
    与 linkKpiMeasuredBy / reconcile* 系列同款约束。

    事务语义：删边与建边在**同一个显式事务**（``session.execute_write`` 托管
    事务，自带瞬时错误重试；本操作幂等 ⇒ 重试安全）⇒ 要么都生效、要么都不生效。

    可观测性：KPI 在图里但目标 metric 不在 ⇒ 记 warning（KPI uid + metric uid），
    「metric 尚未入图 ⇒ 边未建立」不能无声消失（对账/reconcile 事后补边）。
    """
    driver = getDriver()
    with driver.session() as session:
        kpiExists, metricLinked = session.execute_write(
            _setKpiMeasuredByTx, kpiUid, metricUid
        )
    if kpiExists and metricUid is not None and not metricLinked:
        logger.warning(
            "KPI 图节点存在但目标指标尚未入图，MEASURED_BY 边未建立 kpiUid=%s metricUid=%s",
            kpiUid,
            metricUid,
        )


def reconcilePropertyReferences(propertyUid: str, refClassUid: str | None) -> None:
    """重建 Property -[:REFERENCES]-> Class 关系为最新状态。

    refClassUid 为 None 时仅删除旧关系（外键取消）。
    """
    driver = getDriver()
    with driver.session() as session:
        session.run(
            "MATCH (p:Property {unified_id: $uid})-[r:REFERENCES]->() DELETE r", uid=propertyUid
        )
        if refClassUid:
            session.run(
                "MATCH (p:Property {unified_id: $puid}), (c:Class {unified_id: $cuid}) MERGE (p)-[:REFERENCES]->(c)",
                puid=propertyUid,
                cuid=refClassUid,
            )


def reconcileMetricDerivedFrom(metricUid: str, targetClassUid: str | None) -> None:
    """重建 Metric -[:DERIVED_FROM]-> Class 关系为最新状态。

    targetClassUid 为 None 时仅删除旧关系（指标不再关联类）。
    """
    driver = getDriver()
    with driver.session() as session:
        session.run(
            "MATCH (m:Metric {unified_id: $uid})-[r:DERIVED_FROM]->() DELETE r", uid=metricUid
        )
        if targetClassUid:
            session.run(
                "MATCH (m:Metric {unified_id: $muid}), (c:Class {unified_id: $cuid}) MERGE (m)-[:DERIVED_FROM]->(c)",
                muid=metricUid,
                cuid=targetClassUid,
            )


def reconcileClassSubclassOf(classUid: str, parentClassUid: str | None) -> None:
    """重建 Class -[:SUBCLASS_OF]-> Class 继承关系为最新状态。

    parentClassUid 为 None 时仅删除旧继承边（取消继承）；
    否则先删除旧边再 MERGE 新边，保证 parent_class_id 单值语义。
    """
    driver = getDriver()
    with driver.session() as session:
        session.run(
            "MATCH (c:Class {unified_id: $uid})-[r:SUBCLASS_OF]->() DELETE r", uid=classUid
        )
        if parentClassUid:
            session.run(
                "MATCH (c:Class {unified_id: $cuid}), (p:Class {unified_id: $puid}) "
                "MERGE (c)-[:SUBCLASS_OF]->(p)",
                cuid=classUid,
                puid=parentClassUid,
            )


def detectInheritanceCycle(classUid: str, newParentUid: str) -> bool:
    """检测将 classUid 的父类设为 newParentUid 是否会形成继承环。

    判据：newParentUid 已是 classUid 的后代（存在
    ``(newParentUid)-[:SUBCLASS_OF*]->(classUid)`` 路径），此时再建立
    ``classUid -> newParentUid`` 的边会闭合为环。``classUid == newParentUid`` 视为自环。
    """
    if classUid == newParentUid:
        return True
    driver = getDriver()
    cql = """
        MATCH (candidate:Class {unified_id: $newParentUid})-[:SUBCLASS_OF*]->(ancestor:Class {unified_id: $classUid})
        RETURN count(ancestor) > 0 AS hasCycle
    """
    with driver.session() as session:
        [record] = session.run(cql, classUid=classUid, newParentUid=newParentUid)
        return bool(record["hasCycle"])


def linkClassJoin(sourceClassUid: str, targetClassUid: str) -> None:
    """Class -[:JOIN]-> Class（按 unified_id 匹配）。"""
    driver = getDriver()
    cql = """
        MATCH (a:Class {unified_id: $sourceUid}), (b:Class {unified_id: $targetUid})
        MERGE (a)-[:JOIN]->(b)
    """
    with driver.session() as session:
        session.run(cql, sourceUid=sourceClassUid, targetUid=targetClassUid)


def deleteClassJoin(sourceClassUid: str, targetClassUid: str) -> None:
    """删除 Class -[:JOIN]-> Class 边（对应 ontology_join 行删除）。"""
    driver = getDriver()
    cql = """
        MATCH (a:Class {unified_id: $sourceUid})-[r:JOIN]->(b:Class {unified_id: $targetUid})
        DELETE r
    """
    with driver.session() as session:
        session.run(cql, sourceUid=sourceClassUid, targetUid=targetClassUid)


def linkClassRelation(sourceClassUid: str, targetClassUid: str, relType: str) -> None:
    """Class -[:relType]-> Class（按 unified_id 匹配）。"""
    _assertClassRelation(relType)
    driver = getDriver()
    cql = f"""
        MATCH (a:Class {{unified_id: $sourceUid}}), (b:Class {{unified_id: $targetUid}})
        MERGE (a)-[:{relType}]->(b)
    """
    with driver.session() as session:
        session.run(cql, sourceUid=sourceClassUid, targetUid=targetClassUid)


def deleteClassRelation(sourceClassUid: str, targetClassUid: str, relType: str) -> None:
    """删除 Class -[:relType]-> Class 边（对应 ontology_relation 行删除）。"""
    _assertClassRelation(relType)
    driver = getDriver()
    cql = f"""
        MATCH (a:Class {{unified_id: $sourceUid}})-[r:{relType}]->(b:Class {{unified_id: $targetUid}})
        DELETE r
    """
    with driver.session() as session:
        session.run(cql, sourceUid=sourceClassUid, targetUid=targetClassUid)


def syncOntologyNodes(
    classes: list[dict[str, Any]],
    properties: list[dict[str, Any]],
) -> dict[str, int]:
    """把 PG 本体全量 upsert 入 Neo4j（幂等「本体入图」对账，供批量关系引擎 syncGraph）。

    输入约定（由调用方从 PG 组装 + 经 id_mapping 解析出 unified_id）：
    - classes:   {"unifiedId","name","alias","description","sourceTable"}
    - properties:{"unifiedId","classUid","name","alias","dataType","sourceColumn",
                  "isPrimaryKey","isForeignKey","refClassUid"(可空)}

    **键一律用 unified_id**：本函数曾按旧 `id` 属性 MERGE，而 upsertClassNode 等
    写路径已改按 unified_id —— 两者并存会写出**同一实体的两套节点**（图里出现
    「重影类」，且新读路径看不见旧那套）。见
    Harness/changes/fix-m0-graph-key-consistency。

    同一连接内分 4 段 UNWIND + MERGE，分别 upsert (:Class)/(:Property) 节点、
    (:Class)-[:HAS_PROPERTY]->(:Property) 与 (:Property)-[:REFERENCES]->(:Class)
    （refClassUid 非空才建）。幂等：重复调用仅对已存在节点 SET、不新增。

    返回本次处理行数计数 {"classes","properties","has_property_edges","reference_edges"}；
    失败由调用方 fail-open（_logNeo4jFailure），本函数不吞异常。
    """
    driver = getDriver()
    classRows = [c for c in classes if c.get("unifiedId") is not None]
    propRows = [
        p
        for p in properties
        if p.get("unifiedId") is not None and p.get("classUid") is not None
    ]
    refRows = [
        {"propertyUid": p["unifiedId"], "refClassUid": p["refClassUid"]}
        for p in propRows
        if p.get("refClassUid") is not None
    ]
    statements = [
        (
            """
            UNWIND $rows AS r
            MERGE (c:Class {unified_id: r.unifiedId})
            SET c.name = r.name, c.alias = r.alias,
                c.description = r.description, c.sourceTable = r.sourceTable
            """,
            classRows,
        ),
        (
            """
            UNWIND $rows AS r
            MERGE (p:Property {unified_id: r.unifiedId})
            SET p.name = r.name, p.alias = r.alias, p.dataType = r.dataType,
                p.sourceColumn = r.sourceColumn,
                p.isPrimaryKey = r.isPrimaryKey, p.isForeignKey = r.isForeignKey
            """,
            propRows,
        ),
        (
            """
            UNWIND $rows AS r
            MATCH (c:Class {unified_id: r.classUid}), (p:Property {unified_id: r.unifiedId})
            MERGE (c)-[:HAS_PROPERTY]->(p)
            """,
            propRows,
        ),
        (
            """
            UNWIND $rows AS r
            MATCH (p:Property {unified_id: r.propertyUid}), (c:Class {unified_id: r.refClassUid})
            MERGE (p)-[:REFERENCES]->(c)
            """,
            refRows,
        ),
    ]
    with driver.session() as session:
        for cql, rows in statements:
            session.run(cql, rows=rows)
    return {
        "classes": len(classRows),
        "properties": len(propRows),
        "has_property_edges": len(propRows),
        "reference_edges": len(refRows),
    }


# =============================================================================
# Graph query helpers
# =============================================================================


def getClassWithProperties(classUid: str) -> dict[str, Any] | None:
    """查询 Class 及其直接关联的 Property 列表（按 unified_id）。"""
    driver = getDriver()
    cql = """
        MATCH (c:Class {unified_id: $uid})-[:HAS_PROPERTY]->(p:Property)
        RETURN c, collect(p) AS properties
    """
    with driver.session() as session:
        results = list(session.run(cql, uid=classUid))
        if not results:
            return None
        record = results[0]
        return {
            "class": dict(record["c"]),
            "properties": [dict(p) for p in record["properties"]],
        }


def getAllClassNodes() -> list[dict[str, Any]]:
    """返回所有 Class 节点。"""
    driver = getDriver()
    cql = "MATCH (c:Class) RETURN c ORDER BY c.name"
    with driver.session() as session:
        return [dict(r["c"]) for r in session.run(cql)]


def listNodesByLabel(label: str) -> list[dict[str, Any]]:
    """返回指定 label 的所有节点（Class | Property | Metric | KpiCatalog），按 name 排序。"""
    if label not in _ALLOWED_LABELS:
        raise ValueError(f"Invalid label: {label!r}")
    driver = getDriver()
    cql = f"MATCH (n:{label}) RETURN n ORDER BY n.name"
    with driver.session() as session:
        return [dict(r["n"]) for r in session.run(cql)]


def getNodeRelationships(label: str, unifiedId: str) -> list[dict[str, Any]]:
    """返回指定节点的出边（任意方向），含 relType / targetUid / targetName / targetLabel。

    按 **unified_id** 匹配：M0 起写路径（upsertClassNode 等）一律以 unified_id 为
    节点主键，此处若仍按旧 `id` 属性匹配则**永不命中**，表现为 HTTP 200 + 空数组
    （见 Harness/changes/fix-m0-graph-key-consistency）。
    """
    if label not in _ALLOWED_LABELS:
        raise ValueError(f"Invalid label: {label!r}")
    driver = getDriver()
    cql = f"""
        MATCH (n:{label} {{unified_id: $unifiedId}})-[r]-(related)
        RETURN type(r) AS relType,
               related.unified_id AS targetUid,
               related.name AS targetName,
               labels(related)[0] AS targetLabel
    """
    with driver.session() as session:
        return [dict(r) for r in session.run(cql, unifiedId=unifiedId)]


# =============================================================================
# Business entity graph operations（Phase 6.2，幂等 MERGE）
# =============================================================================


def upsertBusinessEntityNode(
    label: str,
    key: str,
    code: str,
    name: str | None,
    source: str,
    properties: dict[str, Any] | None = None,
) -> None:
    """按 key 幂等创建/更新业务实体节点（BusinessEntity + 具体类型双 label）。

    - key：实体唯一键（entity_mapping 的 enterprise_key 字符串化 / Contract 的 document_id）
    - code：业务编码（SUP000001 / RM-STEEL-001 / PO202608001 …）
    - source：来源标记（entity_mapping | sheet16_demo | document_catalog），便于溯源
    - properties：可选节点附加属性（批 4a Clause 锚点：versionId/pageNumber/…）。
      ``None``（默认）⇒ 行为与历史调用方完全一致；值为 ``None`` 的属性按
      Cypher 语义等同于删除该属性（空锚点不落脏值）。
    """
    _assertBusinessLabel(label)
    driver = getDriver()
    baseCql = f"""
        MERGE (b:BusinessEntity:{label} {{key: $key}})
        SET b.code = $code, b.name = $name, b.entityType = $label, b.source = $source
    """
    cql = (
        baseCql + "\n        RETURN b"
        if properties is None
        else baseCql + ", b += $props\n        RETURN b"
    )
    params: dict[str, Any] = {
        "key": key,
        "code": code,
        "name": name,
        "label": label,
        "source": source,
    }
    if properties is not None:
        params["props"] = properties
    with driver.session() as session:
        session.run(cql, **params)


#: 批 4a 合同条款证据节点 label（BUSINESS_ENTITY_LABELS 白名单内）。
_CLAUSE_LABEL = "Clause"

#: 条款节点单次读取上限（防无界全表扫描拖垮图库）。
_MAX_CLAUSE_LIST_LIMIT = 1_000


def listClauseNodes(limit: int = 500) -> list[dict[str, Any]]:
    """读取 Clause 证据节点及其锚点属性（批 4a Task 6：GRAPH 路条款证据）。

    只读；label 固定为白名单内的 ``Clause``，``limit`` 参数化并夹在
    ``1.._MAX_CLAUSE_LIST_LIMIT``（防无界返回）。返回每行的属性子集
    （key/name/code/documentId/versionId/pageNumber/blockIds/clauseType/
    amount/date/counterparty）——正是引用回溯所需的图侧锚点。
    """
    _assertBusinessLabel(_CLAUSE_LABEL)
    bounded = max(1, min(int(limit), _MAX_CLAUSE_LIST_LIMIT))
    driver = getDriver()
    cql = f"""
        MATCH (c:BusinessEntity:{_CLAUSE_LABEL})
        RETURN c.key AS key, c.name AS name, c.code AS code,
               c.documentId AS documentId, c.versionId AS versionId,
               c.pageNumber AS pageNumber, c.blockIds AS blockIds,
               c.clauseType AS clauseType, c.amount AS amount,
               c.date AS date, c.counterparty AS counterparty
        LIMIT $limit
    """
    with driver.session() as session:
        return [dict(record) for record in session.run(cql, limit=bounded)]


def deleteClauseNodesByDocumentId(documentId: str) -> int:
    """按 ``documentId`` 属性删除该文档的全部 Clause 节点（DETACH DELETE）。

    ``documentId`` 是**业务编号**（与 Contract 节点 key 同源），不是 catalog
    自增 id。DETACH DELETE 连带 ``Contract-[HAS_CLAUSE]->Clause`` 边 ⇒
    删文档后证据节点/关系零残留。返回被删除节点数（0 = 幂等）。
    """
    _assertBusinessLabel(_CLAUSE_LABEL)
    if not isinstance(documentId, str) or not documentId.strip():
        raise ValueError("documentId must be a non-empty string")
    driver = getDriver()
    cql = f"""
        MATCH (c:BusinessEntity:{_CLAUSE_LABEL} {{documentId: $documentId}})
        DETACH DELETE c
        RETURN count(c) AS deleted
    """
    with driver.session() as session:
        [record] = session.run(cql, documentId=documentId)
        return int(record["deleted"])


def getBusinessEntityNode(label: str, key: str) -> dict[str, Any] | None:
    """按 label + key 读取业务实体节点全部属性（不存在返回 ``None``）。

    label 走 ``BUSINESS_ENTITY_LABELS`` 白名单（CQL 标签不可参数化）。
    返回 dict 含 key/code/name/entityType/source 及全部附加属性，供测试与
    后续图遍历（批 4a Task 6）读取用户级证据锚点。
    """
    _assertBusinessLabel(label)
    driver = getDriver()
    cql = f"""
        MATCH (b:BusinessEntity:{label} {{key: $key}})
        RETURN properties(b) AS props
    """
    with driver.session() as session:
        record = session.run(cql, key=key).single()
    if record is None:
        return None
    return dict(record["props"])


def linkBusinessRelation(
    relType: str,
    fromLabel: str,
    fromKey: str,
    toLabel: str,
    toKey: str,
    properties: dict[str, Any] | None = None,
) -> None:
    """幂等创建业务实体间关系边（MERGE，含可选边属性）。

    两端节点须已存在（MATCH 而非 MERGE，防止边写入悄悄创建孤立节点）。
    relType / fromLabel / toLabel 均经白名单校验后拼入 CQL。
    """
    _assertBusinessRelation(relType)
    _assertBusinessLabel(fromLabel)
    _assertBusinessLabel(toLabel)
    driver = getDriver()
    props = properties or {}
    cql = f"""
        MATCH (a:BusinessEntity:{fromLabel} {{key: $fromKey}}),
              (b:BusinessEntity:{toLabel} {{key: $toKey}})
        MERGE (a)-[r:{relType}]->(b)
        SET r += $props
    """
    with driver.session() as session:
        session.run(
            cql, fromKey=fromKey, toKey=toKey, props=props
        )


def ensureBusinessKeyIndex() -> None:
    """确保 BusinessEntity(key) 索引存在（幂等，schema 级操作）。

    MERGE/MATCH on key 无索引会退化成 label 扫描——批量写 10k 行/批 ×
    全 label 扫描是 O(n²)（2026-10-25 dev 回填实测：无索引时节点写入
    逐步变慢）。写路径与遍历起点校验全部受益。
    """
    driver = getDriver()
    with driver.session() as session:
        session.run(
            "CREATE INDEX business_entity_key IF NOT EXISTS "
            "FOR (b:BusinessEntity) ON (b.key)"
        )


def upsertBusinessEntityNodes(label: str, rows: list[dict[str, Any]]) -> int:
    """批量幂等创建/更新业务实体节点（UNWIND 分批，返回触及节点数）。

    真实采购数据规模（~51 万节点）下，逐节点单 session MERGE（
    upsertBusinessEntityNode）每次调用一次 round-trip，会是几十小时级灾难；
    批量版单事务吞 `_BUSINESS_BATCH_SIZE` 行。同步驱动调用方需自行
    ``asyncio.to_thread`` 包装（同 upsertBusinessEntityNode 的约定）。
    写前必须先 ensureBusinessKeyIndex（applyGraphPlan 已接线）。

    - label：白名单校验（同单条版）
    - rows：[{"key", "code", "name", "source"}]，key 必填非空；name/code/source
      可为 None —— CQL 用 COALESCE 保留图内已有值（重放不回清 enrichment）
    """
    _assertBusinessLabel(label)
    for row in rows:
        if not str(row.get("key") or "").strip():
            raise ValueError("rows 每项必须含非空 key")
    if not rows:
        return 0
    driver = getDriver()
    cql = f"""
        UNWIND $rows AS row
        MERGE (b:BusinessEntity:{label} {{key: row.key}})
        SET b.code = COALESCE(row.code, b.code),
            b.name = COALESCE(row.name, b.name),
            b.entityType = $label,
            b.source = COALESCE(row.source, b.source)
        RETURN count(b) AS cnt
    """
    written = 0
    with driver.session() as session:
        for i in range(0, len(rows), _BUSINESS_BATCH_SIZE):
            summary = session.run(
                cql, rows=rows[i : i + _BUSINESS_BATCH_SIZE], label=label
            ).single()
            written += summary["cnt"] if summary else 0
    return written


def linkBusinessRelations(
    relType: str,
    fromLabel: str,
    toLabel: str,
    pairs: list[dict[str, Any]],
) -> int:
    """批量幂等创建业务关系边（UNWIND 分批，返回触及边数）。

    语义同 linkBusinessRelation：两端节点必须已存在（MATCH 非 MERGE，
    防边写入悄悄创建孤立节点），重放不产生重复边。调用方需自行
    ``asyncio.to_thread`` 包装。
    """
    _assertBusinessRelation(relType)
    _assertBusinessLabel(fromLabel)
    _assertBusinessLabel(toLabel)
    for pair in pairs:
        if not str(pair.get("fromKey") or "").strip() or not str(
            pair.get("toKey") or ""
        ).strip():
            raise ValueError("pairs 每项必须含非空 fromKey/toKey")
    if not pairs:
        return 0
    driver = getDriver()
    cql = f"""
        UNWIND $pairs AS pair
        MATCH (a:BusinessEntity:{fromLabel} {{key: pair.fromKey}}),
              (b:BusinessEntity:{toLabel} {{key: pair.toKey}})
        MERGE (a)-[r:{relType}]->(b)
        RETURN count(r) AS cnt
    """
    written = 0
    with driver.session() as session:
        for i in range(0, len(pairs), _BUSINESS_BATCH_SIZE):
            summary = session.run(
                cql, pairs=pairs[i : i + _BUSINESS_BATCH_SIZE]
            ).single()
            written += summary["cnt"] if summary else 0
    return written


def deleteBusinessGraph() -> int:
    """清空业务实体子图（含全部边）**与 Fact 事实节点**。本体节点不受影响。

    供 seed 重放、运维重置与测试隔离使用；BusinessEntity 主 label 保证删除
    范围封闭。``Fact`` 不在 ``BusinessEntity`` 主 label 下 ⇒ 必须单独
    ``MATCH (f:Fact) DETACH DELETE``，否则重置后留下无锚点的幽灵事实。

    返回被删除的 BusinessEntity 节点数（Fact 不计入该返回值）。
    """
    driver = getDriver()
    cql = """
        MATCH (b:BusinessEntity)
        DETACH DELETE b
        RETURN count(b) AS deleted
    """
    cqlFacts = f"""
        MATCH (f:{_FACT_LABEL})
        DETACH DELETE f
        RETURN count(f) AS deleted
    """
    with driver.session() as session:
        [record] = session.run(cql)
        session.run(cqlFacts)
        return int(record["deleted"])


def deleteBusinessEntityNode(label: str, key: str) -> int:
    """按 label + key 删除业务实体节点（**DETACH DELETE** ⇒ 连带其全部关系）。

    label 走 ``BUSINESS_ENTITY_LABELS`` 白名单（CQL 标签不可参数化，防注入）——
    与 ``upsertBusinessEntityNode`` / ``linkBusinessRelation`` 同一套白名单。

    用途：删文档时清该文档在业务子图里的 Contract 节点（连带其 SIGNED 边），
    避免留下「文档已删、图里还有合同」的孤儿（批 4a Task 1）。

    返回被删除的节点数（0 = 图里本就没有该节点，幂等）。
    """
    _assertBusinessLabel(label)
    driver = getDriver()
    cql = f"""
        MATCH (b:BusinessEntity:{label} {{key: $key}})
        DETACH DELETE b
        RETURN count(b) AS deleted
    """
    with driver.session() as session:
        [record] = session.run(cql, key=key)
        return int(record["deleted"])


def countBusinessNodes() -> int:
    """业务实体节点总数（含 Contract 等文档实体）。"""
    driver = getDriver()
    with driver.session() as session:
        [record] = session.run("MATCH (b:BusinessEntity) RETURN count(b) AS cnt")
        return int(record["cnt"])


def countBusinessRelations() -> int:
    """业务实体间关系边总数（任意 BusinessEntity 节点间的边）。"""
    driver = getDriver()
    cql = """
        MATCH (:BusinessEntity)-[r]->(:BusinessEntity)
        RETURN count(r) AS cnt
    """
    with driver.session() as session:
        [record] = session.run(cql)
        return int(record["cnt"])


def getBusinessGraphSnapshot() -> dict[str, Any]:
    """业务关系图快照：节点（label/key/code/name）+ 边（relType/from/to）。

    供 seed 校验、前端图渲染（后续 Phase）与 6.3 图遍历 API 预研使用。
    """
    driver = getDriver()
    nodesCql = """
        MATCH (b:BusinessEntity)
        RETURN b.key AS key, b.code AS code, b.name AS name,
               b.entityType AS entityType, b.source AS source,
               labels(b) AS labels
        ORDER BY b.entityType, b.code
    """
    edgesCql = """
        MATCH (a:BusinessEntity)-[r]->(b:BusinessEntity)
        RETURN a.key AS fromKey, a.entityType AS fromType,
               type(r) AS relType,
               b.key AS toKey, b.entityType AS toType,
               properties(r) AS properties
        ORDER BY type(r), a.key
    """
    with driver.session() as session:
        nodes = [dict(r) for r in session.run(nodesCql)]
        edges = [dict(r) for r in session.run(edgesCql)]
        return {"nodes": nodes, "edges": edges}


def isNeo4jAvailable() -> bool:
    """探测 Neo4j 连接是否可用（供集成测试按需跳过，避免 CI 无图库时阻断）。"""
    try:
        driver = getDriver()
        with driver.session() as session:
            session.run("RETURN 1")
        return True
    except Exception:  # noqa: BLE001 - 探测语义：任何连接异常都视为不可用
        logger.warning("Neo4j unavailable, business graph tests will be skipped")
        return False


def traverseBusinessGraph(
    startLabel: str,
    startKey: str,
    maxHops: int,
) -> list[dict[str, Any]]:
    """从起始业务实体做多跳遍历（方向不限），返回逐跳展开的可达链。

    每行一条 (深度, 末边起点, 末边关系, 终点)，from→relType→to 是真实边：
    - depth：1..maxHops（起始节点自身不返回）
    - from*：**末边（rels[-1]）的真实前驱节点**（= nodes(path)[-2]）。
      depth=1 时即起始节点；depth≥2 时为路径中间节点（如 S→M→PO 行的
      from=Material、rel=CONTAINS、to=PurchaseOrder）。
    - to*：可达终点节点 key / code / name / entityType
    - relType：末边关系类型（白名单内的 7 种业务关系）

    用 variable-length path ``[*1..N]``（由 maxHops 拼入 CQL 前强制
    ``1 <= maxHops <= _MAX_TRAVERSAL_HOPS``，防无界遍历）。
    遍历会展开所有方向（-），符合业务推理语义（如从物料反查供应商）。
    结果行数以 ``LIMIT $pathLimit``（_MAX_TRAVERSAL_PATHS）封顶——
    真实采购数据入图后百万级边，深度遍历可能展开数十万路径，必须封顶。
    """
    _assertBusinessLabel(startLabel)
    if not 1 <= maxHops <= _MAX_TRAVERSAL_HOPS:
        raise ValueError(
            f"maxHops must be in [1, {_MAX_TRAVERSAL_HOPS}], got {maxHops}"
        )
    driver = getDriver()
    cql = f"""
        MATCH path = (start:BusinessEntity:{startLabel} {{key: $key}})
              -[rels*1..{maxHops}]-(end:BusinessEntity)
        WHERE start <> end
        WITH start, end, rels, nodes(path) AS pathNodes, size(rels) AS depth
        ORDER BY depth, end.key
        RETURN depth,
               pathNodes[-2].key AS fromKey, pathNodes[-2].code AS fromCode,
               pathNodes[-2].name AS fromName, pathNodes[-2].entityType AS fromType,
               type(rels[-1]) AS relType,
               end.key AS toKey, end.code AS toCode,
               end.name AS toName, end.entityType AS toType
        LIMIT $pathLimit
    """
    with driver.session() as session:
        return [            {
                "depth": r["depth"],
                "fromKey": r["fromKey"],
                "fromCode": r["fromCode"],
                "fromName": r["fromName"],
                "fromType": r["fromType"],
                "relType": r["relType"],
                "toKey": r["toKey"],
                "toCode": r["toCode"],
                "toName": r["toName"],
                "toType": r["toType"],
            }
            for r in session.run(cql, key=startKey, pathLimit=_MAX_TRAVERSAL_PATHS)
        ]


async def findSuppliersOfMaterialAsync(
    materialKey: str, limit: int = 20
) -> list[dict[str, Any]]:
    """``findSuppliersOfMaterial`` 的异步包装（对齐模块 asyncio.to_thread 模式）。"""
    return await asyncio.to_thread(findSuppliersOfMaterial, materialKey, limit)


def findSuppliersOfMaterial(materialKey: str, limit: int = 20) -> list[dict[str, Any]]:
    """Material → SUPPLIES → Supplier 反查（M3-1 supplier_search 工具的图路）。

    方向：Supplier-SUPPLIES->Material（BUSINESS_RELATION_TYPES 白名单内）。
    只读；materialKey 不存在 ⇒ 空列表（调用方自行区分「无此物料」与「无供应商」）。
    """
    _assertBusinessLabel("Supplier")
    # Phase 4.4 起物料节点的 label 是 **ItemMaster**（"Material" 已不在白名单，
    # 传进来直接 ValueError）。2026-11-21 实测：写死 "Material" ⇒ supplier_search
    # 的 materialKey 路**必然** TOOL_EXECUTION_FAILED。
    _assertBusinessLabel("ItemMaster")
    driver = getDriver()
    cql = """
        MATCH (s:BusinessEntity:Supplier)-[:SUPPLIES]->(m:BusinessEntity:ItemMaster {key: $key})
        RETURN s.key AS key, s.code AS code, s.name AS name
        ORDER BY s.key
        LIMIT $limit
    """
    with driver.session() as session:
        records = list(session.run(cql, key=materialKey, limit=limit))
        return [dict(r) for r in records]


def getBusinessNode(label: str, key: str) -> dict[str, Any] | None:
    """查询单个业务实体节点属性（不存在返回 None）。"""
    _assertBusinessLabel(label)
    driver = getDriver()
    cql = f"""
        MATCH (b:BusinessEntity:{label} {{key: $key}})
        RETURN b.key AS key, b.code AS code, b.name AS name,
               b.entityType AS entityType, b.source AS source, labels(b) AS labels
    """
    with driver.session() as session:
        records = list(session.run(cql, key=key))
        return dict(records[0]) if records else None


# =============================================================================
# Fact graph operations（批 5a：多证据 / 撤回语义）
# =============================================================================
#
# 模型：(:Contract {key: document_id})-[EVIDENCED_BY {documentId, versionId,
#       pageNumber, blockIds, evidenceHash}]->(:Fact {key: factKey, ...})。
# 事实节点跨文档共享；证据边按 (documentId, versionId) 唯一（同文档多版本各自
# 留证据）；证据边承载文档锚点 ⇒ 撤回一份文档只删该文档的证据边。
# label / 关系类型走 domain 白名单（CQL 不可参数化）。

_FACT_LABEL = "Fact"
_EVIDENCE_REL = "EVIDENCED_BY"
_MAX_FACT_LIST_LIMIT = 500

#: 证据边必含的文档维度锚点（缺一即拒绝写入，防 T5 拿到 null 引用）。
_REQUIRED_EVIDENCE_KEYS = (
    "documentId",
    "versionId",
    "pageNumber",
    "blockIds",
    "evidenceHash",
)


def _assertFactLabel(label: str) -> None:
    """事实节点 label 白名单校验（CQL 拼接前置防御）。"""
    if label not in FACT_LABELS:
        raise ValueError(f"label {label!r} not in FACT_LABELS")


def _assertFactRelation(relType: str) -> None:
    """事实证据关系类型白名单校验（CQL 拼接前置防御）。"""
    if relType not in FACT_RELATION_TYPES:
        raise ValueError(f"relation {relType!r} not in FACT_RELATION_TYPES")


def _validateEvidenceKeys(evidence: dict[str, Any]) -> None:
    """证据必须携带全部文档维度锚点（缺失 ⇒ 引用无法回溯，拒绝写入）。"""
    if not isinstance(evidence, dict):
        raise ValueError("evidence must be a dict")
    missing = [key for key in _REQUIRED_EVIDENCE_KEYS if key not in evidence]
    if missing:
        raise ValueError(f"evidence missing required keys: {missing}")


def ensureFactKeyConstraint() -> None:
    """确保 Fact(key) 唯一约束存在（幂等，schema 级操作）。

    ``IF NOT EXISTS`` ⇒ 重复调用无副作用。建约束失败（如权限/旧版本）只记
    warning，不阻断入图写路径（T3 调用；图写入本身仍可用 MERGE 保持幂等）。
    """
    _assertFactLabel(_FACT_LABEL)
    driver = getDriver()
    cql = (
        f"CREATE CONSTRAINT fact_key_unique IF NOT EXISTS "
        f"FOR (f:{_FACT_LABEL}) REQUIRE f.key IS UNIQUE"
    )
    try:
        with driver.session() as session:
            session.run(cql)
    except Exception as exc:  # noqa: BLE001 - 约束创建失败不得阻断图写
        logger.warning("Fact(key) 唯一约束创建失败（继续）：%s", exc)


def upsertFactNode(
    factKey: str, *, name: str | None, factType: str,
    properties: dict[str, Any] | None = None,
) -> None:
    """按 factKey 幂等创建事实节点（MERGE + ``ON CREATE SET``）。

    属性只在**首次创建**时写入：后续发布的候选不得改写既有事实的
    name/factType/clauseType/amount/date/counterparty（事实是跨文档共享的
    稳定业务语义；冲突只观测、不仲裁）。属性为 None 时行为与既有节点一致。
    """
    _assertFactLabel(_FACT_LABEL)
    driver = getDriver()
    cql = f"""
        MERGE (f:{_FACT_LABEL} {{key: $key}})
        ON CREATE SET f.name = $name, f.factType = $factType, f += $props
        RETURN f
    """
    with driver.session() as session:
        session.run(cql, key=factKey, name=name, factType=factType, props=properties or {})


def linkFactEvidence(
    factKey: str, *, documentId: str, documentLabel: str, documentKey: str,
    evidence: dict[str, Any],
) -> None:
    """写证据边（文档 → 事实）并把事实的 ``evidenceCount`` +1。

    证据边按 **(documentId, versionId)** 唯一（同文档多版本各自留证据；
    旧版候选晚确认不会回写新版锚点）。边属性承载文档维度锚点
    （documentId/versionId/pageNumber/blockIds/evidenceHash）。计数用
    「边新建才 +1」语义 ⇒ 同文档同版本重复发布不重复计数。
    """
    _assertFactLabel(_FACT_LABEL)
    _assertFactRelation(_EVIDENCE_REL)
    _assertBusinessLabel(documentLabel)
    _validateEvidenceKeys(evidence)
    versionId = evidence["versionId"]
    driver = getDriver()
    cql = f"""
        MERGE (d:BusinessEntity:{documentLabel} {{key: $documentKey}})
        MERGE (f:{_FACT_LABEL} {{key: $factKey}})
        MERGE (d)-[e:{_EVIDENCE_REL} {{documentId: $documentId, versionId: $versionId}}]->(f)
        ON CREATE SET f.evidenceCount = coalesce(f.evidenceCount, 0) + 1
        SET e += $evidence, e.documentId = $documentId, e.versionId = $versionId
        RETURN f
    """
    with driver.session() as session:
        session.run(
            cql, factKey=factKey, documentKey=documentKey, documentId=documentId,
            versionId=versionId, evidence=evidence or {},
        )


def getFactEvidence(
    factKey: str, *, documentId: str, versionId: int | str
) -> dict | None:
    """读单条证据边属性（None = 该 (文档, 版本) 尚未给此事实作证）。

    用于写前探测「本次是否新增证据边」，供精确补偿决策。
    """
    _assertFactLabel(_FACT_LABEL)
    _assertFactRelation(_EVIDENCE_REL)
    driver = getDriver()
    cql = f"""
        MATCH (d)-[e:{_EVIDENCE_REL} {{documentId: $documentId, versionId: $versionId}}]->(f:{_FACT_LABEL} {{key: $factKey}})
        RETURN e.documentId AS documentId, e.versionId AS versionId,
               e.pageNumber AS pageNumber, e.blockIds AS blockIds,
               e.evidenceHash AS evidenceHash
    """
    with driver.session() as session:
        record = session.run(
            cql, factKey=factKey, documentId=documentId, versionId=versionId
        ).single()
        return dict(record) if record else None


def deleteFactEvidence(
    factKey: str, *, documentId: str, versionId: int | str
) -> int:
    """删单条证据边 + 事实计数 −1；归零删事实（``deleteEvidenceByDocument`` 的单边版）。

    幂等：边不存在 ⇒ 无副作用、不抛、计数不变负。返回被删除的**事实节点数**
    （0 = 事实仍有其他证据；1 = 计数归零、事实已删），与
    ``deleteEvidenceByDocument`` 的返回口径一致。
    """
    _assertFactLabel(_FACT_LABEL)
    _assertFactRelation(_EVIDENCE_REL)
    driver = getDriver()
    cql = f"""
        MATCH (d)-[e:{_EVIDENCE_REL} {{documentId: $documentId, versionId: $versionId}}]->(f:{_FACT_LABEL} {{key: $factKey}})
        WITH f, collect(e) AS removedEdges
        WITH f, removedEdges, size(removedEdges) AS removed
        FOREACH (edge IN removedEdges | DELETE edge)
        SET f.evidenceCount = coalesce(f.evidenceCount, 0) - removed
        WITH f
        WHERE coalesce(f.evidenceCount, 0) <= 0
        DETACH DELETE f
        RETURN count(DISTINCT f) AS deletedFacts
    """
    with driver.session() as session:
        record = session.run(
            cql, factKey=factKey, documentId=documentId, versionId=versionId
        ).single()
        return int(record["deletedFacts"]) if record else 0


def deleteEvidenceByDocument(documentId: str) -> int:
    """撤回一份文档的证据：删该文档的 EVIDENCED_BY 边，事实计数 −1，归零删事实。

    幂等：重复调用不再改变计数（不会变负）。
    """
    _assertFactLabel(_FACT_LABEL)
    _assertFactRelation(_EVIDENCE_REL)
    if not isinstance(documentId, str) or not documentId.strip():
        raise ValueError("documentId must be a non-empty string")
    driver = getDriver()
    cql = f"""
        MATCH (d)-[e:{_EVIDENCE_REL}]->(f:{_FACT_LABEL})
        WHERE e.documentId = $documentId
        WITH d, e, f, count(e) AS removed
        DELETE e
        SET f.evidenceCount = coalesce(f.evidenceCount, 0) - removed
        WITH f
        WHERE coalesce(f.evidenceCount, 0) <= 0
        DETACH DELETE f
        RETURN count(DISTINCT f) AS deletedFacts
    """
    with driver.session() as session:
        record = session.run(cql, documentId=documentId).single()
        return int(record["deletedFacts"]) if record else 0


def listFacts(limit: int = 500) -> list[dict]:
    """读事实节点及其证据列表（每行 = 一个事实 + evidence 列表）。

    每条证据边除文档维度锚点（documentId/versionId/pageNumber/blockIds/
    evidenceHash）外，还带回**文档维度的内容属性**（title/clauseType/amount/
    date/counterparty）——供 GRAPH 路按可访问证据取标题/摘要，避免跨密级
    泄漏首个发布文档的属性。旧边没有这些属性时为 None（读取侧仅对真 legacy
    边回落事实节点）。

    只返回**至少有一条证据**的事实（``evidenceCount > 0``），零证据的幽灵
    事实不得进入检索；``ORDER BY f.key`` 保证结果确定。
    """
    _assertFactLabel(_FACT_LABEL)
    _assertFactRelation(_EVIDENCE_REL)
    bounded = max(1, min(int(limit), _MAX_FACT_LIST_LIMIT))
    driver = getDriver()
    cql = f"""
        MATCH (f:{_FACT_LABEL})
        WHERE f.evidenceCount > 0
        OPTIONAL MATCH (d)-[e:{_EVIDENCE_REL}]->(f)
        WITH f, [ev IN collect({{documentId: e.documentId, versionId: e.versionId,
                                 pageNumber: e.pageNumber, blockIds: e.blockIds,
                                 evidenceHash: e.evidenceHash,
                                 title: e.title, clauseType: e.clauseType,
                                 amount: e.amount, date: e.date,
                                 counterparty: e.counterparty}})
                 WHERE ev.documentId IS NOT NULL] AS evidences
        RETURN f.key AS key, f.name AS name, f.factType AS factType,
               f.clauseType AS clauseType, f.amount AS amount,
               f.date AS date, f.counterparty AS counterparty,
               f.evidenceCount AS evidenceCount, evidences
        ORDER BY f.key
        LIMIT $limit
    """
    with driver.session() as session:
        return [dict(record) for record in session.run(cql, limit=bounded)]


def deleteFactNode(factKey: str) -> int:
    """删除单个事实节点（DETACH DELETE，连带其证据边）；返回删除数（补偿用）。"""
    _assertFactLabel(_FACT_LABEL)
    driver = getDriver()
    cql = f"""
        MATCH (f:{_FACT_LABEL} {{key: $key}})
        DETACH DELETE f
        RETURN count(f) AS deleted
    """
    with driver.session() as session:
        record = session.run(cql, key=factKey).single()
        return int(record["deleted"]) if record else 0


def getFactNode(factKey: str) -> dict | None:
    """按 factKey 读事实节点属性（None = 不存在）。"""
    _assertFactLabel(_FACT_LABEL)
    driver = getDriver()
    cql = f"""
        MATCH (f:{_FACT_LABEL} {{key: $key}})
        RETURN f.key AS key, f.name AS name, f.factType AS factType,
               f.clauseType AS clauseType, f.amount AS amount,
               f.date AS date, f.counterparty AS counterparty,
               f.evidenceCount AS evidenceCount
    """
    with driver.session() as session:
        record = session.run(cql, key=factKey).single()
        return dict(record) if record else None
