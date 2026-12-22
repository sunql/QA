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
    BusinessObjectKpi,
    KpiCatalog,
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
    ObjectWorkbenchKpi,
    ObjectWorkbenchKpiOption,
    ObjectWorkbenchCapabilities,
    ObjectWorkbenchClass,
    ObjectWorkbenchField,
    ObjectWorkbenchJoin,
    ObjectWorkbenchRead,
    ObjectWorkbenchRelation,
    ObjectWorkbenchSibling,
)
from app.services.messages_zh import (
    MSG_OBJECT_WORKBENCH_KPI_NOT_FOUND,
    MSG_OBJECT_WORKBENCH_KPI_NOT_LINKED,
    MSG_BUSINESS_OBJECT_NOT_FOUND,
    MSG_ONTOLOGY_PROPERTY_NOT_FOUND,
)
from app.services.knowledge.draft_change_service import (
    KIND_PROPERTY,
    assertNoOpenDraft,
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


def classNameOf(graph: "_ObjectGraph", classId: int | None) -> str | None:
    """类 id → 类名（读模型带名，前端不必自查）。

    ⚠️ 关系的**另一侧常在对象作用域之外** ⇒ 只用「作用域内的类」去查会得到空
    （2026-12-15 本地反馈：源类/目标类一边有值一边显示「-」）。
    这里用**全量活跃类表**解析。
    """
    if classId is None:
        return None
    cls = graph.classes.get(classId)
    return cls.class_name if cls is not None else None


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
        metrics = await self._buildKpis(session, code)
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
            kpis=metrics,
            joins=joins,
            relations=relations,
            siblings=self._buildSiblings(graph, code, scope),
            capabilities=capabilities,
        )

    # ------------------------------------------------------------------
    # 业务能力：指标挂载（ONT-02）
    # ------------------------------------------------------------------

    async def listKpiOptions(
        self,
        session: AsyncSession,
        code: str,
    ) -> list[ObjectWorkbenchKpiOption]:
        """可关联的**业务指标**清单（KPI 目录口径 + 是否已关联到本对象）。

        SSOT = ``kpi_catalog``（业务定义 / 分子分母 / 粒度 / 数据来源…）；
        ``ontology_metric`` 只是本体侧镜像 ⇒ **不作为业务能力的数据源**。
        """
        obj = await session.get(BusinessObject, code)
        if obj is None:
            raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
        kpis = tuple(
            (
                await session.execute(
                    select(KpiCatalog).order_by(KpiCatalog.id)
                )
            ).scalars().all()
        )
        attached = set(
            (
                await session.execute(
                    select(BusinessObjectKpi.kpi_id).where(
                        BusinessObjectKpi.bo_code == code
                    )
                )
            ).scalars().all()
        )
        return [
            ObjectWorkbenchKpiOption(
                id=kpi.id,
                kpi_code=kpi.kpi_code,
                kpi_name=kpi.kpi_name,
                business_definition=kpi.business_definition,
                unit=kpi.unit,
                grain=kpi.grain,
                datasource_id=kpi.datasource_id,
                status=kpi.status,
                owner=kpi.owner,
                attached=kpi.id in attached,
            )
            for kpi in kpis
        ]

    async def attachKpis(
        self,
        session: AsyncSession,
        *,
        code: str,
        kpiIds: list[int],
        actor: str | None,
    ) -> list[int]:
        """把**业务指标（KPI 目录）**关联到业务对象（幂等：已关联的跳过）。

        指标必须存在 ⇒ 否则 404（不静默建幽灵关联）。
        """
        obj = await session.get(BusinessObject, code)
        if obj is None:
            raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
        wanted = sorted({int(kpiId) for kpiId in kpiIds})
        if not wanted:
            return []
        existing = set(
            (
                await session.execute(
                    select(KpiCatalog.id).where(KpiCatalog.id.in_(wanted))
                )
            ).scalars().all()
        )
        missing = [kpiId for kpiId in wanted if kpiId not in existing]
        if missing:
            raise NotFoundError(
                MSG_OBJECT_WORKBENCH_KPI_NOT_FOUND.format(
                    ids="、".join(str(i) for i in missing)
                )
            )
        already = set(
            (
                await session.execute(
                    select(BusinessObjectKpi.kpi_id).where(
                        BusinessObjectKpi.bo_code == code
                    )
                )
            ).scalars().all()
        )
        added: list[int] = []
        for kpiId in wanted:
            if kpiId in already:
                continue
            session.add(
                BusinessObjectKpi(
                    bo_code=code,
                    kpi_id=kpiId,
                    created_by=actor,
                )
            )
            added.append(kpiId)
        if added:
            await session.commit()
        return added

    async def detachKpi(
        self,
        session: AsyncSession,
        *,
        code: str,
        kpiId: int,
    ) -> bool:
        """取消关联（未关联 ⇒ 404）。"""
        obj = await session.get(BusinessObject, code)
        if obj is None:
            raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
        link = (
            await session.execute(
                select(BusinessObjectKpi).where(
                    BusinessObjectKpi.bo_code == code,
                    BusinessObjectKpi.kpi_id == kpiId,
                )
            )
        ).scalar_one_or_none()
        if link is None:
            raise NotFoundError(
                MSG_OBJECT_WORKBENCH_KPI_NOT_LINKED.format(code=code, kpiId=kpiId)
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
        """字段写入（乐观并发 + 共享字段禁写）。

        ⚠️ **V1.5 INT-02 · 草稿隔离**：该属性已有**未发布草稿**时 ⇒ 409
        （旧写入口不得绕行草稿流程）。没有草稿时行为**逐条不变**。
        """
        await assertNoOpenDraft(session, kind=KIND_PROPERTY, targetId=propertyId)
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
                        BusinessObjectKpi.bo_code,
                        BusinessObjectKpi.kpi_id,
                    ).order_by(
                        BusinessObjectKpi.bo_code,
                        BusinessObjectKpi.kpi_id,
                    )
                )
            ).all()
        )
        attachedMetrics: dict[str, set[int]] = defaultdict(set)
        for boCode, kpiId in metricLinks:
            attachedMetrics[boCode].add(kpiId)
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

    async def _buildKpis(
        self,
        session: AsyncSession,
        code: str,
    ) -> list[ObjectWorkbenchKpi]:
        """对象关联的**业务指标**（KPI 目录口径）。

        SSOT = ``kpi_catalog``；``ontology_metric`` 只是本体侧镜像 ⇒ 不作数据源。
        本期口径 = **显式关联**（``business_object_kpi``）——
        「按本体作用域自动带出」那一套（ontology_metric 的 target_class / metric_source 推导）
        尚未迁移到 KPI 目录（KPI 目录与本体类无直接字段对应）⇒ 登记为后置项。
        """
        rows = tuple(
            (
                await session.execute(
                    select(BusinessObjectKpi, KpiCatalog)
                    .join(KpiCatalog, KpiCatalog.id == BusinessObjectKpi.kpi_id)
                    .where(BusinessObjectKpi.bo_code == code)
                    .order_by(KpiCatalog.id)
                )
            ).all()
        )
        return [
            ObjectWorkbenchKpi(
                id=kpi.id,
                kpi_code=kpi.kpi_code,
                kpi_name=kpi.kpi_name,
                business_definition=kpi.business_definition,
                formula=kpi.formula,
                numerator=kpi.numerator,
                denominator=kpi.denominator,
                grain=kpi.grain,
                unit=kpi.unit,
                data_source=kpi.data_source,
                status=kpi.status,
                owner=kpi.owner,
            )
            for _link, kpi in rows
        ]

    @staticmethod
    def _buildJoins(
        graph: _ObjectGraph, scope: frozenset[int]
    ) -> list[ObjectWorkbenchJoin]:
        return [
            ObjectWorkbenchJoin(
                id=join.id,
                source_class_id=join.source_class_id,
                source_class_name=classNameOf(graph, join.source_class_id),
                source_columns=list(join.source_columns or []),
                target_class_id=join.target_class_id,
                target_class_name=classNameOf(graph, join.target_class_id),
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
                    source_class_name=classNameOf(graph, relation.source_class_id),
                    target_class_id=relation.target_class_id,
                    target_class_name=classNameOf(graph, relation.target_class_id),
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
