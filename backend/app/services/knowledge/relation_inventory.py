"""P1-05 · 关系盘点（T01）。

盘点五个入口到**同一张生效表** ``document_entity_relation``：

====================  ==========================================  ===============
入口                  代码位置                                    是否需要审核
====================  ==========================================  ===============
关系维护（人工）      ``document_service.createRelation``          **否**
自动发现（高置信）    ``document_relation_extraction_service``     **否**
                      ``_writeAutoRelation``
人工确认（候选复核）  ``reviewRelationCandidate`` → ACCEPT         **是**
正式检索（消费）      ``knowledge/document_search.searchProcurementDocuments``  —— 读面
清理（文档删除）      ``document_service.deleteDocument``          ——
====================  ==========================================  ===============

⚠️ **来源不可分**（本包实测的结论）
----------------------------------
``document_entity_relation`` **没有来源列** ⇒ 一行生效关联无法区分它是
「人工建的」「高置信自动转正的」「候选复核 ACCEPT 的」。

唯一能**反推**出来的是「候选复核」：生效行与一条 ``ACCEPTED`` 候选三元组
逐字相同 ⇒ 判为 ``REVIEWED``；其余全部落进 ``UNATTRIBUTED`` 桶
（人工 ∪ 自动，**不可再分**）。

⇒ 这正是任务书点名的检查点「**不能单凭关系记录存在认定已批准**」的
可执行形态：**盘点表对每一行给出「来源可证 / 来源不可证」**，供审计面
使用；**不**把 ``UNATTRIBUTED`` 说成「已批准」。

本模块只读，不写任何表。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentEntityRelationCandidate
from app.domain.models import (
    BusinessObject,
    DocumentCatalog,
    DocumentEntityRelation,
    EntityMapping,
    OntologyClass,
    OntologyMetric,
    OntologyProperty,
)

from .relation_keys import (
    classifyEntityKey,
    isBusinessEntityType,
    isKnowledgeEntityType,
)

#: 来源桶（生效关联）。
SOURCE_REVIEWED = "REVIEWED"  # 有 ACCEPTED 候选可证 ⇒ 走过复核
SOURCE_UNATTRIBUTED = "UNATTRIBUTED"  # 无来源列 ⇒ 人工 ∪ 自动，不可分

#: 候选状态桶。
CANDIDATE_PENDING = "PENDING"
CANDIDATE_ACCEPTED = "ACCEPTED"
CANDIDATE_REJECTED = "REJECTED"

#: 异常种类。
ANOMALY_ORPHAN_DOCUMENT = "ORPHAN_DOCUMENT"  # 关联指向不存在的文档
ANOMALY_UNKNOWN_ENTITY_TYPE = "UNKNOWN_ENTITY_TYPE"  # 实体类型不在受支持域
ANOMALY_UNRESOLVED_ENTITY_KEY = "UNRESOLVED_ENTITY_KEY"  # 键在本体/主数据里找不到
ANOMALY_AMBIGUOUS_ENTITY_KEY = "AMBIGUOUS_ENTITY_KEY"  # 同号多归属 ⇒ 不可分辨
ANOMALY_CROSS_TYPE_SAME_KEY = "CROSS_TYPE_SAME_KEY"  # 同一键跨多个实体类型
ANOMALY_REJECTED_THEN_REQUEUED = "REJECTED_THEN_REQUEUED"  # 拒绝后同三元组重新进队
ANOMALY_CANDIDATE_ORPHAN_DOCUMENT = "CANDIDATE_ORPHAN_DOCUMENT"  # 候选指向已删文档


@dataclass(frozen=True, slots=True)
class RelationInventoryRow:
    """生效关联的一行盘点结果（不可变）。"""

    documentId: str
    entityType: str
    entityKey: str
    relationType: str
    #: 来源桶：``REVIEWED`` / ``UNATTRIBUTED``。
    source: str
    #: 来源是否**可证**（只有 ``REVIEWED`` 可证）。
    sourceProven: bool
    #: 键形态：``PLAIN`` / ``WITH_ORG`` / ``AMBIGUOUS``。
    keyForm: str
    #: 该行的异常种类（可多个，空元组 = 无异常）。
    anomalies: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RelationAnomaly:
    """一条异常明细（不可变）。"""

    kind: str
    detail: str
    documentId: str = ""
    entityType: str = ""
    entityKey: str = ""


@dataclass(frozen=True, slots=True)
class RelationInventory:
    """一次盘点的完整结果（不可变）。"""

    #: 生效关联行（按 id 升序）。
    rows: tuple[RelationInventoryRow, ...]
    #: 候选行计数：``{状态: 条数}``。
    candidateCounts: dict[str, int]
    #: 来源桶计数：``{来源: 条数}``。
    countsBySource: dict[str, int]
    #: 异常明细。
    anomalies: tuple[RelationAnomaly, ...] = ()
    #: 生效关联总数（对账用）。
    effectiveTotal: int = 0
    #: 候选总数（对账用）。
    candidateTotal: int = 0

    def countBySource(self, source: str) -> int:
        """某个来源桶的条数（未知桶返回 0）。"""
        return self.countsBySource.get(source, 0)

    def anomalyKinds(self) -> tuple[str, ...]:
        """出现过的异常种类（去重、排序）。"""
        return tuple(sorted({a.kind for a in self.anomalies}))


def _plain(value: object) -> str:
    """枚举 / 字符串统一取值（DB 行返回纯 ``str``）。"""
    inner = getattr(value, "value", value)
    return str(inner) if inner is not None else ""


async def _loadCatalogIds(session: AsyncSession) -> set[str]:
    rows = (await session.execute(select(DocumentCatalog.document_id))).all()
    return {str(row[0]) for row in rows}


async def _loadBusinessObjectCodes(session: AsyncSession) -> frozenset[str]:
    rows = (await session.execute(select(BusinessObject.code))).all()
    return frozenset(str(row[0]) for row in rows)


async def _loadEntityMappingIndex(
    session: AsyncSession,
) -> tuple[dict[str, tuple[str, ...]], dict[str, str]]:
    """读 ``entity_mapping`` ⇒ (语义键 → 归属源系统集合, 语义键 → 展示名)。

    ⚠️ 只收**业务对象码域**的行（``entity_type`` 已是业务对象码）。
    """
    rows = (
        await session.execute(
            select(
                EntityMapping.entity_type,
                EntityMapping.enterprise_code,
                EntityMapping.source_system,
                EntityMapping.name,
            )
        )
    ).all()
    owners: dict[str, set[str]] = {}
    names: dict[str, str] = {}
    for entityType, code, sourceSystem, name in rows:
        key = str(code or "")
        if not key:
            continue
        owners.setdefault(key, set()).add(_plain(sourceSystem))
        if name and key not in names:
            names[key] = str(name)
    return (
        {key: tuple(sorted(value)) for key, value in owners.items()},
        names,
    )


async def _loadKnowledgeKeys(
    session: AsyncSession,
) -> tuple[set[str], set[str], set[str]]:
    """读本体三表 ⇒ (类名集合, 指标名集合, ``类名.属性名`` 集合)。"""
    classRows = (await session.execute(select(OntologyClass.class_name))).all()
    metricRows = (await session.execute(select(OntologyMetric.metric_name))).all()
    propertyRows = (
        await session.execute(
            select(OntologyProperty.property_name, OntologyClass.class_name)
            .join(OntologyClass, OntologyClass.id == OntologyProperty.class_id)
        )
    ).all()
    return (
        {str(row[0]) for row in classRows},
        {str(row[0]) for row in metricRows},
        {f"{row[1]}.{row[0]}" for row in propertyRows},
    )


async def buildRelationInventory(
    session: AsyncSession,
) -> RelationInventory:
    """盘点生效关联 + 候选队列（只读）。

    Returns:
        `RelationInventory`。
    """
    catalogIds = await _loadCatalogIds(session)
    businessCodes = await _loadBusinessObjectCodes(session)
    ownersByKey, displayNames = await _loadEntityMappingIndex(session)
    classNames, metricNames, propertyKeys = await _loadKnowledgeKeys(session)

    relationRows = (
        (await session.execute(select(DocumentEntityRelation).order_by(DocumentEntityRelation.id)))
        .scalars()
        .all()
    )
    candidateRows = (
        (
            await session.execute(
                select(DocumentEntityRelationCandidate).order_by(
                    DocumentEntityRelationCandidate.id
                )
            )
        )
        .scalars()
        .all()
    )

    # 反推来源：ACCEPTED 候选三元组 ⇒ 该生效行走过复核。
    acceptedTriples = {
        (row.document_id, row.entity_type, row.entity_key, _plain(row.relation_type))
        for row in candidateRows
        if row.status == CANDIDATE_ACCEPTED
    }
    # 拒绝后重进队：同三元组既有 REJECTED 又有 PENDING。
    rejectedTriples = {
        (row.document_id, row.entity_type, row.entity_key, _plain(row.relation_type))
        for row in candidateRows
        if row.status == CANDIDATE_REJECTED
    }
    pendingTriples = {
        (row.document_id, row.entity_type, row.entity_key, _plain(row.relation_type))
        for row in candidateRows
        if row.status == CANDIDATE_PENDING
    }

    anomalies: list[RelationAnomaly] = []
    rows: list[RelationInventoryRow] = []
    countsBySource: dict[str, int] = {}
    keyTypes: dict[str, set[str]] = {}

    for row in relationRows:
        documentId = str(row.document_id)
        entityType = str(row.entity_type)
        entityKey = str(row.entity_key)
        relationType = _plain(row.relation_type)
        triple = (documentId, entityType, entityKey, relationType)
        source = SOURCE_REVIEWED if triple in acceptedTriples else SOURCE_UNATTRIBUTED
        countsBySource[source] = countsBySource.get(source, 0) + 1

        rowAnomalies: list[str] = []
        if documentId not in catalogIds:
            rowAnomalies.append(ANOMALY_ORPHAN_DOCUMENT)
            anomalies.append(
                RelationAnomaly(
                    kind=ANOMALY_ORPHAN_DOCUMENT,
                    detail=f"关联指向不存在的文档 {documentId}",
                    documentId=documentId,
                    entityType=entityType,
                    entityKey=entityKey,
                )
            )
        if not isBusinessEntityType(entityType) and not isKnowledgeEntityType(entityType):
            rowAnomalies.append(ANOMALY_UNKNOWN_ENTITY_TYPE)
            anomalies.append(
                RelationAnomaly(
                    kind=ANOMALY_UNKNOWN_ENTITY_TYPE,
                    detail=f"实体类型 {entityType} 不在受支持取值域内",
                    documentId=documentId,
                    entityType=entityType,
                    entityKey=entityKey,
                )
            )
        elif isBusinessEntityType(entityType):
            if entityType not in businessCodes:
                rowAnomalies.append(ANOMALY_UNRESOLVED_ENTITY_KEY)
                anomalies.append(
                    RelationAnomaly(
                        kind=ANOMALY_UNRESOLVED_ENTITY_KEY,
                        detail=(
                            f"业务对象码 {entityType} 不在 business_object 注册表内"
                        ),
                        documentId=documentId,
                        entityType=entityType,
                        entityKey=entityKey,
                    )
                )
            if entityKey not in ownersByKey:
                rowAnomalies.append(ANOMALY_UNRESOLVED_ENTITY_KEY)
                anomalies.append(
                    RelationAnomaly(
                        kind=ANOMALY_UNRESOLVED_ENTITY_KEY,
                        detail=f"实体键 {entityKey} 在 entity_mapping 内找不到",
                        documentId=documentId,
                        entityType=entityType,
                        entityKey=entityKey,
                    )
                )
        else:
            known = (
                entityKey in classNames
                if entityType == "ONTOLOGY_CLASS"
                else entityKey in metricNames
                if entityType == "ONTOLOGY_METRIC"
                else entityKey in propertyKeys
            )
            if not known:
                rowAnomalies.append(ANOMALY_UNRESOLVED_ENTITY_KEY)
                anomalies.append(
                    RelationAnomaly(
                        kind=ANOMALY_UNRESOLVED_ENTITY_KEY,
                        detail=f"本体键 {entityType}/{entityKey} 在本体表内找不到",
                        documentId=documentId,
                        entityType=entityType,
                        entityKey=entityKey,
                    )
                )

        keyForm = classifyEntityKey(
            entityKey, ownersByKey=ownersByKey if isBusinessEntityType(entityType) else None
        )
        if keyForm.form == "AMBIGUOUS":
            rowAnomalies.append(ANOMALY_AMBIGUOUS_ENTITY_KEY)
            anomalies.append(
                RelationAnomaly(
                    kind=ANOMALY_AMBIGUOUS_ENTITY_KEY,
                    detail=keyForm.note,
                    documentId=documentId,
                    entityType=entityType,
                    entityKey=entityKey,
                )
            )

        keyTypes.setdefault(entityKey, set()).add(entityType)
        rows.append(
            RelationInventoryRow(
                documentId=documentId,
                entityType=entityType,
                entityKey=entityKey,
                relationType=relationType,
                source=source,
                sourceProven=(source == SOURCE_REVIEWED),
                keyForm=keyForm.form,
                anomalies=tuple(rowAnomalies),
            )
        )

    # 跨类型同键
    for entityKey, types in sorted(keyTypes.items()):
        if len(types) >= 2:
            anomalies.append(
                RelationAnomaly(
                    kind=ANOMALY_CROSS_TYPE_SAME_KEY,
                    detail=(
                        f"同一键 {entityKey} 出现在多个实体类型：{', '.join(sorted(types))}"
                        " ⇒ 不按名称自动合并"
                    ),
                    entityKey=entityKey,
                )
            )

    # 拒绝后重进队
    for triple in sorted(rejectedTriples & pendingTriples):
        anomalies.append(
            RelationAnomaly(
                kind=ANOMALY_REJECTED_THEN_REQUEUED,
                detail=(
                    f"三元组 {triple[0]}/{triple[1]}/{triple[2]}/{triple[3]} "
                    "既有 REJECTED 又有 PENDING ⇒ 旧行可追溯但新旧行无关联键"
                ),
                documentId=triple[0],
                entityType=triple[1],
                entityKey=triple[2],
            )
        )

    # 候选指向已删文档
    for row in candidateRows:
        if str(row.document_id) not in catalogIds:
            anomalies.append(
                RelationAnomaly(
                    kind=ANOMALY_CANDIDATE_ORPHAN_DOCUMENT,
                    detail=(
                        f"候选 #{row.id} 指向已不存在的文档 {row.document_id}"
                        f"（状态 {row.status}）"
                    ),
                    documentId=str(row.document_id),
                    entityType=str(row.entity_type),
                    entityKey=str(row.entity_key),
                )
            )

    candidateCounts: dict[str, int] = {}
    for row in candidateRows:
        candidateCounts[row.status] = candidateCounts.get(row.status, 0) + 1

    return RelationInventory(
        rows=tuple(rows),
        candidateCounts=candidateCounts,
        countsBySource=countsBySource,
        anomalies=tuple(anomalies),
        effectiveTotal=len(rows),
        candidateTotal=len(candidateRows),
    )


__all__ = [
    "ANOMALY_AMBIGUOUS_ENTITY_KEY",
    "ANOMALY_CANDIDATE_ORPHAN_DOCUMENT",
    "ANOMALY_CROSS_TYPE_SAME_KEY",
    "ANOMALY_ORPHAN_DOCUMENT",
    "ANOMALY_REJECTED_THEN_REQUEUED",
    "ANOMALY_UNKNOWN_ENTITY_TYPE",
    "ANOMALY_UNRESOLVED_ENTITY_KEY",
    "CANDIDATE_ACCEPTED",
    "CANDIDATE_PENDING",
    "CANDIDATE_REJECTED",
    "SOURCE_REVIEWED",
    "SOURCE_UNATTRIBUTED",
    "RelationAnomaly",
    "RelationInventory",
    "RelationInventoryRow",
    "buildRelationInventory",
]
