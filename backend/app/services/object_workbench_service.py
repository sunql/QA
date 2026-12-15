"""对象工作台服务（ONT-02）。

以业务对象（``business_object.code``）为中心装配本体上下文：

- **作用域（scope）** = 头表类 ∪ 明确绑定的关联类（一跳：Join / 语义关系 / 外键引用）。
  共享类按**绑定**展示，不按同名推断。
- **共享判定** = 落在该类作用域内的业务对象数 ≥ 2 ⇒ 共享类 ⇒ **禁写**
  （本体表无草稿/生效版分离，写入会污染生效版 ⇒ T06「禁用新入口」）。
- **版本隔离** = 字段内容摘要（revision）+ 行锁（``SELECT ... FOR UPDATE``）的
  乐观并发；比对不通过 ⇒ 409 冲突并回传服务端当前值（前端保留后提交者输入）。

写入复用 ``OntologyService.updateProperty``（唯一写路径：审计 + 图/向量同步），
**不在组件内二次发同步请求**。
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.domain.models import (
    BusinessObject,
    BusinessObjectDomain,
    BusinessObjectMetric,
    OntologyClass,
    OntologyJoin,
    OntologyMetric,
    OntologyMetricSource,
    OntologyProperty,
    OntologyRelation,
)
from app.domain.schemas import OntologyPropertyUpdate
from app.schemas.object_workbench import (
    CONFLICT_CODE_REVISION,
    CONFLICT_CODE_SHARED_FIELD,
    ObjectFieldUpdate,
    ObjectFieldUpdateResult,
    ObjectModelingCheck,
    ObjectWorkbenchMetricOption,
    ObjectWorkbenchCapabilities,
    ObjectWorkbenchClass,
    ObjectWorkbenchField,
    ObjectWorkbenchJoin,
    ObjectWorkbenchMetric,
    ObjectWorkbenchRead,
    ObjectWorkbenchRelation,
    ObjectWorkbenchSibling,
)
from app.services.messages_zh import (
    MSG_OBJECT_WORKBENCH_METRIC_NOT_FOUND,
    MSG_OBJECT_WORKBENCH_METRIC_NOT_LINKED,
    MSG_BUSINESS_OBJECT_NOT_FOUND,
    MSG_ONTOLOGY_PROPERTY_NOT_FOUND,
)
from app.services.object_workbench_access import resolveObjectTableAccess
from app.services.ontology_service import OntologyService

#: 作用域内类的角色。
ROLE_HEADER = "HEADER"
ROLE_RELATED = "RELATED"

#: 工作台可写字段 → 本体属性列的映射（只暴露低风险展示字段，不动键与外键标志）。
_FIELD_UPDATE_MAP = {
    "business_name": "property_alias",
    "description": "description",
    "unit": "unit",
    "allowed_values": "allowed_values",
    "source_column": "source_column",
    "data_type": "data_type",
}


@dataclass(frozen=True)
class _ObjectGraph:
    """一次装配所需的本体图快照（不可变）。"""

    objects: tuple[BusinessObject, ...]
    classes: dict[int, OntologyClass]
    properties: tuple[OntologyProperty, ...]
    joins: tuple[OntologyJoin, ...]
    relations: tuple[OntologyRelation, ...]
    metrics: tuple[OntologyMetric, ...]
    metricSources: tuple[OntologyMetricSource, ...]
    attachedDomains: dict[str, list[str]]
    #: 对象 code → 作用域内的类 id 集合。
    scopes: dict[str, frozenset[int]]
    #: 类 id → 作用域覆盖它的对象 code 集合（共享判定）。
    owners: dict[int, frozenset[str]]
    #: 对象 code → **显式挂载**的指标 id 集合（business_object_metric）。
    attachedMetrics: dict[str, frozenset[int]] = field(default_factory=dict)


def _fieldRevision(prop: OntologyProperty) -> str:
    """字段内容摘要（乐观并发比较条件）。

    含 ``updated_time`` ⇒ 任何列变更都会改变摘要 ⇒ 摘要即版本标识。
    """
    payload = {
        "id": prop.id,
        "classId": prop.class_id,
        "propertyName": prop.property_name,
        "propertyAlias": prop.property_alias,
        "description": prop.description,
        "dataType": prop.data_type,
        "unit": prop.unit,
        "allowedValues": prop.allowed_values,
        "sourceColumn": prop.source_column,
        "isPrimaryKey": prop.is_primary_key,
        "isForeignKey": prop.is_foreign_key,
        "refClassId": prop.ref_class_id,
        "updatedTime": prop.updated_time.isoformat() if prop.updated_time else None,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _objectRevision(headerClassId: int | None, fieldRevisions: list[str]) -> str:
    """对象级 revision（头类 + 全部字段摘要的聚合）。"""
    raw = json.dumps(
        {"headerClassId": headerClassId, "fields": sorted(fieldRevisions)},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class ObjectWorkbenchService:
    """对象工作台读模型 + 字段写入（乐观并发）。"""

    def __init__(self, ontologyService: OntologyService | None = None) -> None:
        self._ontologyService = ontologyService or OntologyService()

    # ------------------------------------------------------------------
    # 读
    # ------------------------------------------------------------------

    async def buildWorkbench(
        self,
        session: AsyncSession,
        code: str,
        *,
        userId: int | None,
        canMaintain: bool,
    ) -> ObjectWorkbenchRead:
        """装配对象工作台读模型。"""
        graph = await self._loadGraph(session)
        obj = next((o for o in graph.objects if o.code == code), None)
        if obj is None:
            raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
        scope = graph.scopes.get(code, frozenset())
        headerClass = graph.classes.get(obj.header_class_id) if obj.header_class_id else None
        classes = self._buildClasses(graph, scope, headerClass)
        fields = self._buildFields(graph, scope, canMaintain=canMaintain)
        metrics = self._buildMetrics(
            graph,
            scope,
            attachedMetricIds=graph.attachedMetrics.get(code, frozenset()),
        )
        joins = self._buildJoins(graph, scope)
        relations = self._buildRelations(graph, scope, joins)
        capabilities = await self._buildCapabilities(
            session, headerClass=headerClass, userId=userId, fields=fields
        )
        return ObjectWorkbenchRead(
            code=obj.code,
            name=obj.name,
            description=obj.description,
            primary_domain_id=obj.primary_domain_id,
            attached_domain_ids=graph.attachedDomains.get(obj.code, []),
            graph_label=obj.graph_label,
            header_class_id=obj.header_class_id,
            bound=headerClass is not None,
            revision=_objectRevision(
                obj.header_class_id, [f.revision for f in fields]
            ),
            updated_time=obj.updated_time,
            classes=classes,
            fields=fields,
            metrics=metrics,
            joins=joins,
            relations=relations,
            siblings=self._buildSiblings(graph, code, scope),
            capabilities=capabilities,
        )

    # ------------------------------------------------------------------
    # 业务能力：指标挂载（ONT-02）
    # ------------------------------------------------------------------

    async def listMetricOptions(
        self,
        session: AsyncSession,
        code: str,
    ) -> list[ObjectWorkbenchMetricOption]:
        """可挂载指标清单（全部指标 + 是否已挂到本对象）。

        指标本体口径不动（``ontology_metric`` 仍是 SSOT）；本表只记「哪个对象挂了
        哪个指标」这层**显式挂载**。
        """
        obj = await session.get(BusinessObject, code)
        if obj is None:
            raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
        metrics = tuple(
            (
                await session.execute(
                    select(OntologyMetric).order_by(OntologyMetric.id)
                )
            ).scalars().all()
        )
        attached = set(
            (
                await session.execute(
                    select(BusinessObjectMetric.metric_id).where(
                        BusinessObjectMetric.bo_code == code
                    )
                )
            ).scalars().all()
        )
        return [
            ObjectWorkbenchMetricOption(
                id=metric.id,
                metric_name=metric.metric_name,
                metric_alias=metric.metric_alias,
                agg_function=metric.agg_function,
                target_class_id=metric.target_class_id,
                status=metric.status,
                attached=metric.id in attached,
            )
            for metric in metrics
        ]

    async def attachMetrics(
        self,
        session: AsyncSession,
        *,
        code: str,
        metricIds: list[int],
        actor: str | None,
    ) -> list[int]:
        """把指标**挂载**到业务对象（幂等：已挂载的跳过）。

        指标必须存在 ⇒ 否则 404（不静默建幽灵挂载）。
        """
        obj = await session.get(BusinessObject, code)
        if obj is None:
            raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
        wanted = sorted({int(metricId) for metricId in metricIds})
        if not wanted:
            return []
        existing = set(
            (
                await session.execute(
                    select(OntologyMetric.id).where(OntologyMetric.id.in_(wanted))
                )
            ).scalars().all()
        )
        missing = [metricId for metricId in wanted if metricId not in existing]
        if missing:
            raise NotFoundError(
                MSG_OBJECT_WORKBENCH_METRIC_NOT_FOUND.format(ids="、".join(str(i) for i in missing))
            )
        already = set(
            (
                await session.execute(
                    select(BusinessObjectMetric.metric_id).where(
                        BusinessObjectMetric.bo_code == code
                    )
                )
            ).scalars().all()
        )
        added: list[int] = []
        for metricId in wanted:
            if metricId in already:
                continue
            session.add(
                BusinessObjectMetric(
                    bo_code=code,
                    metric_id=metricId,
                    created_by=actor,
                )
            )
            added.append(metricId)
        if added:
            await session.commit()
        return added

    async def detachMetric(
        self,
        session: AsyncSession,
        *,
        code: str,
        metricId: int,
    ) -> bool:
        """取消挂载（不存在 ⇒ 404，幂等语义见返回 False）。"""
        obj = await session.get(BusinessObject, code)
        if obj is None:
            raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
        link = (
            await session.execute(
                select(BusinessObjectMetric).where(
                    BusinessObjectMetric.bo_code == code,
                    BusinessObjectMetric.metric_id == metricId,
                )
            )
        ).scalar_one_or_none()
        if link is None:
            raise NotFoundError(
                MSG_OBJECT_WORKBENCH_METRIC_NOT_LINKED.format(
                    code=code, metricId=metricId
                )
            )
        await session.delete(link)
        await session.commit()
        return True

    async def checkModelingDuplicates(
        self,
        session: AsyncSession,
        *,
        code: str | None,
        className: str | None,
    ) -> ObjectModelingCheck:
        """建模向导第 1 步「查重」：对象 code 与本体类名是否已被占用。"""
        objects = (
            await session.execute(select(BusinessObject.code))
        ).scalars().all()
        existingCodes = {str(c) for c in objects}
        duplicateCodes = (
            [code] if code and code.upper() in existingCodes else []
        )
        duplicateClassNames: list[str] = []
        if className:
            rows = (
                await session.execute(
                    select(OntologyClass.class_name).where(
                        OntologyClass.class_name == className
                    )
                )
            ).scalars().all()
            duplicateClassNames = [className] if rows else []
        return ObjectModelingCheck(
            duplicate_codes=duplicateCodes,
            duplicate_class_names=duplicateClassNames,
            suggested_code=self._suggestCode(code, existingCodes),
        )

    @staticmethod
    def _suggestCode(code: str | None, existingCodes: set[str]) -> str | None:
        """重名时给一个未占用的候选 code（重名提醒可复用）。"""
        if not code:
            return None
        if code.upper() not in existingCodes:
            return code
        for suffix in range(2, 100):
            candidate = f"{code}_{suffix}"
            if candidate.upper() not in existingCodes:
                return candidate
        return None

    # ------------------------------------------------------------------
    # 写
    # ------------------------------------------------------------------

    async def updateField(
        self,
        session: AsyncSession,
        code: str,
        propertyId: int,
        dto: ObjectFieldUpdate,
        *,
        actor: str,
    ) -> ObjectFieldUpdateResult:
        """字段写入（乐观并发 + 共享字段禁写）。"""
        graph = await self._loadGraph(session)
        obj = next((o for o in graph.objects if o.code == code), None)
        if obj is None:
            raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
        scope = graph.scopes.get(code, frozenset())
        # 行锁：并发提交者串行化 ⇒ 「只有符合原版本者成功」
        prop = await session.get(
            OntologyProperty, propertyId, with_for_update=True
        )
        if prop is None:
            raise NotFoundError(
                MSG_ONTOLOGY_PROPERTY_NOT_FOUND.format(id=propertyId)
            )
        if prop.class_id not in scope:
            raise ValidationError("字段不在该对象的绑定作用域内")
        currentRevision = _fieldRevision(prop)
        if currentRevision != dto.expected_revision:
            raise ConflictError(
                "字段已被他人修改，请复核后再提交",
                details={
                    "code": CONFLICT_CODE_REVISION,
                    "expectedRevision": dto.expected_revision,
                    "currentRevision": currentRevision,
                    "current": self._fieldReadModel(
                        prop, graph, canMaintain=False
                    ).model_dump(by_alias=True),
                },
            )
        impact = sorted(graph.owners.get(prop.class_id, frozenset()))
        if len(impact) > 1:
            raise ConflictError(
                "该字段所属类被多个业务对象共享，缺少版本隔离，禁止在此写入",
                details={
                    "code": CONFLICT_CODE_SHARED_FIELD,
                    "impactObjectCodes": impact,
                    "currentRevision": currentRevision,
                },
            )
        updates = dto.model_dump(exclude_unset=True)
        mapped = {
            _FIELD_UPDATE_MAP[key]: value
            for key, value in updates.items()
            if key in _FIELD_UPDATE_MAP
        }
        if mapped:
            await self._ontologyService.updateProperty(
                session,
                propertyId,
                OntologyPropertyUpdate(**mapped),
                actor=actor,
            )
            prop = await session.get(OntologyProperty, propertyId)
            assert prop is not None  # noqa: S101 - 刚更新完，行必然存在
        field = self._fieldReadModel(prop, graph, canMaintain=True)
        return ObjectFieldUpdateResult(field=field, revision=field.revision)

    # ------------------------------------------------------------------
    # 装配零件
    # ------------------------------------------------------------------

    async def _loadGraph(self, session: AsyncSession) -> _ObjectGraph:
        objects = tuple(
            (
                await session.execute(
                    select(BusinessObject).order_by(BusinessObject.code)
                )
            ).scalars().all()
        )
        classRows = (
            await session.execute(
                select(OntologyClass).where(OntologyClass.valid_to.is_(None))
            )
        ).scalars().all()
        classes = {row.id: row for row in classRows}
        properties = tuple(
            (
                await session.execute(
                    select(OntologyProperty).order_by(OntologyProperty.id)
                )
            ).scalars().all()
        )
        joins = tuple(
            (
                await session.execute(select(OntologyJoin).order_by(OntologyJoin.id))
            ).scalars().all()
        )
        relations = tuple(
            (
                await session.execute(
                    select(OntologyRelation).order_by(OntologyRelation.id)
                )
            ).scalars().all()
        )
        metrics = tuple(
            (
                await session.execute(
                    select(OntologyMetric).order_by(OntologyMetric.id)
                )
            ).scalars().all()
        )
        metricSources = tuple(
            (
                await session.execute(
                    select(OntologyMetricSource).order_by(OntologyMetricSource.id)
                )
            ).scalars().all()
        )
        domainRows = (
            await session.execute(
                select(
                    BusinessObjectDomain.bo_code,
                    BusinessObjectDomain.domain_id,
                ).order_by(
                    BusinessObjectDomain.bo_code,
                    BusinessObjectDomain.domain_id,
                )
            )
        ).all()
        attachedDomains: dict[str, list[str]] = defaultdict(list)
        for boCode, domainId in domainRows:
            attachedDomains[boCode].append(domainId)
        metricLinks = tuple(
            (
                await session.execute(
                    select(
                        BusinessObjectMetric.bo_code,
                        BusinessObjectMetric.metric_id,
                    ).order_by(
                        BusinessObjectMetric.bo_code,
                        BusinessObjectMetric.metric_id,
                    )
                )
            ).all()
        )
        attachedMetrics: dict[str, set[int]] = defaultdict(set)
        for boCode, metricId in metricLinks:
            attachedMetrics[boCode].add(metricId)
        scopes = self._computeScopes(objects, joins, relations, properties)
        owners = self._computeOwners(scopes)
        return _ObjectGraph(
            objects=objects,
            classes=classes,
            properties=properties,
            joins=joins,
            relations=relations,
            metrics=metrics,
            metricSources=metricSources,
            attachedDomains=dict(attachedDomains),
            scopes=scopes,
            owners=owners,
            attachedMetrics={code: frozenset(ids) for code, ids in attachedMetrics.items()},
        )

    @staticmethod
    def _computeScopes(
        objects: tuple[BusinessObject, ...],
        joins: tuple[OntologyJoin, ...],
        relations: tuple[OntologyRelation, ...],
        properties: tuple[OntologyProperty, ...],
    ) -> dict[str, frozenset[int]]:
        """对象作用域 = 头表类 ∪ 明确绑定的关联类（一跳）。"""
        related: dict[int, set[int]] = defaultdict(set)
        for join in joins:
            related[join.source_class_id].add(join.target_class_id)
            related[join.target_class_id].add(join.source_class_id)
        for relation in relations:
            related[relation.source_class_id].add(relation.target_class_id)
            related[relation.target_class_id].add(relation.source_class_id)
        for prop in properties:
            if prop.ref_class_id:
                related[prop.class_id].add(prop.ref_class_id)
                related[prop.ref_class_id].add(prop.class_id)
        scopes: dict[str, frozenset[int]] = {}
        for obj in objects:
            if obj.header_class_id is None:
                scopes[obj.code] = frozenset()
                continue
            scope = {obj.header_class_id}
            scope |= related.get(obj.header_class_id, set())
            scopes[obj.code] = frozenset(scope)
        return scopes

    @staticmethod
    def _computeOwners(
        scopes: dict[str, frozenset[int]]
    ) -> dict[int, frozenset[str]]:
        """类 id → 作用域覆盖它的对象 code 集合。"""
        owners: dict[int, set[str]] = defaultdict(set)
        for code, scope in scopes.items():
            for classId in scope:
                owners[classId].add(code)
        return {classId: frozenset(codes) for classId, codes in owners.items()}

    def _buildClasses(
        self,
        graph: _ObjectGraph,
        scope: frozenset[int],
        headerClass: OntologyClass | None,
    ) -> list[ObjectWorkbenchClass]:
        ordered = sorted(scope, key=lambda cid: (cid != headerClass.id if headerClass else True, cid))
        result: list[ObjectWorkbenchClass] = []
        for classId in ordered:
            cls = graph.classes.get(classId)
            if cls is None:
                continue
            owners = sorted(graph.owners.get(classId, frozenset()))
            result.append(
                ObjectWorkbenchClass(
                    id=cls.id,
                    class_name=cls.class_name,
                    class_alias=cls.class_alias,
                    role=(
                        ROLE_HEADER
                        if headerClass is not None and cls.id == headerClass.id
                        else ROLE_RELATED
                    ),
                    source_table=cls.source_table,
                    object_type=cls.object_type,
                    object_owner=cls.object_owner,
                    version=cls.version,
                    updated_time=cls.updated_time,
                    shared_with_count=len(owners),
                    shared=len(owners) > 1,
                    impact_object_codes=owners,
                )
            )
        return result

    def _buildFields(
        self,
        graph: _ObjectGraph,
        scope: frozenset[int],
        *,
        canMaintain: bool,
    ) -> list[ObjectWorkbenchField]:
        result: list[ObjectWorkbenchField] = []
        for prop in graph.properties:
            if prop.class_id not in scope:
                continue
            result.append(self._fieldReadModel(prop, graph, canMaintain=canMaintain))
        return result

    def _fieldReadModel(
        self,
        prop: OntologyProperty,
        graph: _ObjectGraph,
        *,
        canMaintain: bool,
    ) -> ObjectWorkbenchField:
        cls = graph.classes.get(prop.class_id)
        owners = sorted(graph.owners.get(prop.class_id, frozenset()))
        source = None
        if cls is not None and cls.source_table:
            source = (
                f"{cls.source_table}.{prop.source_column}"
                if prop.source_column
                else cls.source_table
            )
        elif prop.source_column:
            source = prop.source_column
        return ObjectWorkbenchField(
            id=prop.id,
            class_id=prop.class_id,
            class_name=cls.class_name if cls else f"ID:{prop.class_id}",
            business_name=prop.property_alias,
            technical_name=prop.property_name,
            data_type=prop.data_type,
            unit=prop.unit,
            allowed_values=list(prop.allowed_values) if prop.allowed_values else None,
            source=source,
            source_column=prop.source_column,
            is_nullable=not bool(prop.is_not_null),
            is_primary_key=prop.is_primary_key,
            is_foreign_key=prop.is_foreign_key,
            ref_class_id=prop.ref_class_id,
            description=prop.description,
            revision=_fieldRevision(prop),
            editable=canMaintain and len(owners) <= 1,
            impact_object_codes=owners if len(owners) > 1 else [],
        )

    @staticmethod
    def _buildMetrics(
        graph: _ObjectGraph,
        scope: frozenset[int],
        *,
        attachedMetricIds: frozenset[int] = frozenset(),
    ) -> list[ObjectWorkbenchMetric]:
        """对象可用的指标 = **推导**（目标类/多源落在作用域内）∪ **显式挂载**。

        显式挂载来自 ``business_object_metric``（用户挑的指标）⇒ 推导口径之外
        也能把指标挂到对象上（ONT-02 业务能力区）。
        """
        sourceClasses: dict[int, set[int]] = defaultdict(set)
        for link in graph.metricSources:
            sourceClasses[link.metric_id].add(link.class_id)
        result: list[ObjectWorkbenchMetric] = []
        for metric in graph.metrics:
            inScope = metric.target_class_id in scope
            if not inScope and sourceClasses.get(metric.id, set()) & scope:
                inScope = True
            if not inScope and metric.id not in attachedMetricIds:
                continue
            result.append(
                ObjectWorkbenchMetric(
                    id=metric.id,
                    metric_name=metric.metric_name,
                    metric_alias=metric.metric_alias,
                    formula=metric.formula,
                    agg_function=metric.agg_function,
                    target_class_id=metric.target_class_id,
                    status=metric.status,
                    owner=metric.owner,
                )
            )
        return result

    @staticmethod
    def _buildJoins(
        graph: _ObjectGraph, scope: frozenset[int]
    ) -> list[ObjectWorkbenchJoin]:
        return [
            ObjectWorkbenchJoin(
                id=join.id,
                source_class_id=join.source_class_id,
                source_columns=list(join.source_columns or []),
                target_class_id=join.target_class_id,
                target_columns=list(join.target_columns or []),
                join_type=join.join_type,
                relation_type=join.relation_type,
                description=join.description,
            )
            for join in graph.joins
            if join.source_class_id in scope or join.target_class_id in scope
        ]

    @staticmethod
    def _buildRelations(
        graph: _ObjectGraph,
        scope: frozenset[int],
        joins: list[ObjectWorkbenchJoin],
    ) -> list[ObjectWorkbenchRelation]:
        joinPairs = {
            (join.source_class_id, join.target_class_id) for join in joins
        }
        result: list[ObjectWorkbenchRelation] = []
        for relation in graph.relations:
            if (
                relation.source_class_id not in scope
                and relation.target_class_id not in scope
            ):
                continue
            pair = (relation.source_class_id, relation.target_class_id)
            reverse = (relation.target_class_id, relation.source_class_id)
            result.append(
                ObjectWorkbenchRelation(
                    id=relation.id,
                    source_class_id=relation.source_class_id,
                    target_class_id=relation.target_class_id,
                    relation_type=str(relation.relation_type),
                    description=relation.description,
                    has_executable_join=pair in joinPairs or reverse in joinPairs,
                )
            )
        return result

    @staticmethod
    def _buildSiblings(
        graph: _ObjectGraph, code: str, scope: frozenset[int]
    ) -> list[ObjectWorkbenchSibling]:
        current = next((o for o in graph.objects if o.code == code), None)
        if current is None:
            return []
        # ⚠️ **不含当前对象自己**：它在页头已展示，重复出现在导航里会被读成
        # 「两个对象重合在一起」（2026-12-15 本地反馈）。
        # ⚠️ relation 三态必须分清（此前同域对象也标 SELF ⇒ 与「当前对象」混淆）：
        #   SAME_DOMAIN = 仅同主数据域；RELATED = 与当前对象共享作用域内的类。
        siblings: list[ObjectWorkbenchSibling] = []
        for obj in graph.objects:
            if obj.code == code:
                continue
            sameDomain = obj.primary_domain_id == current.primary_domain_id
            sharesClass = bool(graph.scopes.get(obj.code, frozenset()) & scope)
            if not sameDomain and not sharesClass:
                continue
            siblings.append(
                ObjectWorkbenchSibling(
                    code=obj.code,
                    name=obj.name,
                    header_class_id=obj.header_class_id,
                    relation="RELATED" if sharesClass else "SAME_DOMAIN",
                )
            )
        return siblings

    async def _buildCapabilities(
        self,
        session: AsyncSession,
        *,
        headerClass: OntologyClass | None,
        userId: int | None,
        fields: list[ObjectWorkbenchField],
    ) -> ObjectWorkbenchCapabilities:
        reasons: list[str] = []
        access = await resolveObjectTableAccess(
            session, headerClass=headerClass, userId=userId
        )
        if not access.allowed and access.reason:
            reasons.append(access.reason)
        if headerClass is None:
            reasons.append("对象未绑定主类：不可发布")
        editable = [f for f in fields if f.editable]
        if not editable and fields:
            reasons.append("字段所属类被其他对象共享，缺少版本隔离，只能在原入口维护")
        return ObjectWorkbenchCapabilities(
            can_edit_fields=bool(editable),
            can_query_instances=access.allowed,
            can_publish=headerClass is not None,
            reasons=reasons,
        )
