"""ONT-07 · 本体画布**读模型**（节点 / 边 / 分组 / 层级树 / 右侧面板）。

一句话
------
「列表 / 卡片 / 层级树 / 画布」指向**同一个对象**（用**同一个键**，见
``ontology_object_key``）⇒ 跨视图选中、定位、撤销连线都按同一把键走。

⚠️ **可见集合口径**
- **本体类节点**：与本体列表 / 卡片视图**同一集合**（本体类读开放）⇒
  同一对象在任何视图都能定位（验收 C01）。
- **业务对象节点**：按 P0-01 目录范围收窄（``business_object_scope``）
  ⇒ 受限对象**连节点带绑定边一起消失**（不泄露"存在但看不到"）。

⚠️ **待维护标记**：缺项判定**直接复用**卡片视图的
``ontology_class_grouping_service.buildCards``（同一份 ``missing_fields``）
⇒ 画布与卡片视图的"待维护"口径**同一处**（不复制逻辑）。

⚠️ **分组口径**：按类型 / 责任部门 / 责任人三种维度，**直接复用**卡片视图的
``groupByType`` / ``groupByOwner`` ⇒ 同一维度在两个视图里落到同一组键
（部门为一级组、责任人为二级组）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import (
    BusinessObject,
    DocumentCatalog,
    DocumentEntityRelation,
    OntologyClass,
    OntologyJoin,
    OntologyProperty,
    OntologyRelation,
)
from app.services.ontology_class_grouping_service import (
    OntologyClassGroupingService,
    groupByOwner,
    groupByType,
)
from app.services.ontology_object_key import (
    bindingObjectKey,
    businessObjectKey,
    classObjectKey,
    inheritanceObjectKey,
    joinObjectKey,
    propertyObjectKey,
    relationObjectKey,
)

#: 节点种类。
NODE_KIND_CLASS = "CLASS"
NODE_KIND_OBJECT = "OBJECT"

#: 边种类。
EDGE_KIND_INHERITANCE = "INHERITANCE"
EDGE_KIND_RELATION = "RELATION"
EDGE_KIND_JOIN = "JOIN"
EDGE_KIND_BINDING = "BINDING"

#: 分组维度（类型 / 责任部门 / 责任人）。
GROUP_DIMENSION_TYPE = "type"
GROUP_DIMENSION_DEPARTMENT = "department"
GROUP_DIMENSION_USER = "user"

#: 允许的分组维度集合。
GROUP_DIMENSIONS = (
    GROUP_DIMENSION_TYPE,
    GROUP_DIMENSION_DEPARTMENT,
    GROUP_DIMENSION_USER,
)


@dataclass(frozen=True)
class CanvasNode:
    """画布节点（本体类 / 业务对象）。"""

    objectKey: str
    kind: str
    code: str
    name: str | None
    sourceTable: str | None = None
    objectType: str | None = None
    parentCode: str | None = None
    propertyCount: int = 0
    referenceCount: int = 0
    relationCount: int = 0
    missingFields: tuple[str, ...] = ()
    pendingMaintenance: bool = False
    canWrite: bool = False


@dataclass(frozen=True)
class CanvasEdge:
    """画布边。"""

    objectKey: str
    kind: str
    sourceKey: str
    targetKey: str
    label: str
    relationType: str | None = None


@dataclass(frozen=True)
class CanvasGroup:
    """画布分组（按类型 / 责任部门 / 责任人）。"""

    kind: str
    key: str | None
    label: str | None
    count: int = 0
    nodeKeys: tuple[str, ...] = ()


@dataclass(frozen=True)
class CanvasTreeNode:
    """层级树节点（本体类父子链）。"""

    objectKey: str
    code: str
    name: str | None = None
    pendingMaintenance: bool = False
    children: tuple[CanvasTreeNode, ...] = ()


@dataclass(frozen=True)
class CanvasGraph:
    """画布读模型（节点 + 边 + 分组 + 规模）。"""

    dimension: str = GROUP_DIMENSION_TYPE
    nodes: tuple[CanvasNode, ...] = ()
    edges: tuple[CanvasEdge, ...] = ()
    groups: tuple[CanvasGroup, ...] = ()
    nodeCount: int = 0
    edgeCount: int = 0
    totalNodeCount: int = 0
    totalEdgeCount: int = 0
    pendingCount: int = 0


@dataclass(frozen=True)
class CanvasNodeDetail:
    """画布右侧面板：属性 + 物理映射 + 关联知识。"""

    objectKey: str
    code: str
    alias: str | None = None
    sourceTable: str | None = None
    objectType: str | None = None
    parentCode: str | None = None
    #: 生效行摘要（INT-02 ``base_digest`` 口径）⇒ 前端带回给服务端做过期修订判定
    baseDigest: str | None = None
    properties: tuple[dict[str, Any], ...] = ()
    joins: tuple[dict[str, Any], ...] = ()
    knowledge: tuple[dict[str, Any], ...] = ()


class OntologyCanvasService:
    """画布读模型（多视图共用同一对象源）。"""

    def __init__(self) -> None:
        self._grouping = OntologyClassGroupingService()

    # ------------------------------------------------------------------
    # 画布
    # ------------------------------------------------------------------

    async def loadGraph(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        *,
        dimension: str = GROUP_DIMENSION_TYPE,
        onlyPending: bool = False,
        query: str | None = None,
        includeObjects: bool = True,
    ) -> CanvasGraph:
        """读画布。

        Args:
            dimension: 分组维度（``type`` / ``department`` / ``user``）。
            onlyPending: 只留「待维护」节点（缺属性或责任信息）。
            query: 搜索串（编码 / 别名 / 源表 / 描述，命中任一即可）。
            includeObjects: 是否带业务对象节点（按目录范围收窄）。

        Raises:
            ValueError: 未知分组维度。
        """
        if dimension not in GROUP_DIMENSIONS:
            raise ValueError(f"未知分组维度: {dimension!r}")
        classes = await self._grouping.listVisibleClasses(session)
        cards = await self._grouping.buildCards(session, classes)
        cardByClassId = {card.id: card for card in cards}
        counts = await self._classCounts(session, [cls.id for cls in classes])
        parentCodeById = _parentCodeMap(classes)

        visibleObjects = (
            await self._visibleObjects(session, actor)
            if includeObjects
            else ()
        )
        canWrite = isAdminActor(actor)
        #: 类 id → **类自身**编码（业务对象按 ``header_class_id`` 回查头类用）
        #: ⚠️ 与 ``parentCodeById``（类 id → **父类**编码）**不是一回事**：
        #: 业务对象的头类就是该对象**自己**的类 ⇒ 必须用自身编码。
        classCodeById = {cls.id: cls.class_name for cls in classes}

        classNodes: list[CanvasNode] = []
        for cls in classes:
            card = cardByClassId.get(cls.id)
            missing = tuple(card.missing_fields) if card is not None else ()
            classNodes.append(
                CanvasNode(
                    objectKey=classObjectKey(cls.class_name),
                    kind=NODE_KIND_CLASS,
                    code=cls.class_name,
                    name=cls.class_alias,
                    sourceTable=cls.source_table,
                    objectType=cls.object_type,
                    parentCode=parentCodeById.get(cls.id),
                    propertyCount=counts["properties"].get(cls.id, 0),
                    referenceCount=counts["references"].get(cls.id, 0),
                    relationCount=counts["relations"].get(cls.id, 0),
                    missingFields=missing,
                    pendingMaintenance=bool(missing),
                    canWrite=canWrite,
                )
            )
        objectNodesAll = self._objectNodes(
            visibleObjects, classCodeById, canWrite
        )
        objectNodes = [
            node for node in objectNodesAll if not query or _matchesQuery(node, query)
        ]

        visibleClassNodes = [
            node
            for node in classNodes
            if (not onlyPending or node.pendingMaintenance)
            and (not query or _matchesQuery(node, query))
        ]
        nodes = visibleClassNodes + objectNodes

        edges = await self._loadClassEdges(session, classes)
        edges.extend(self._objectEdges(visibleObjects, classCodeById))
        visibleKeys = {node.objectKey for node in nodes}
        edges = [
            edge
            for edge in edges
            if edge.sourceKey in visibleKeys and edge.targetKey in visibleKeys
        ]
        groups = self._groups(cards, visibleClassNodes, dimension)
        return CanvasGraph(
            dimension=dimension,
            nodes=tuple(nodes),
            edges=tuple(edges),
            groups=groups,
            nodeCount=len(nodes),
            edgeCount=len(edges),
            totalNodeCount=len(classNodes) + len(objectNodesAll),
            totalEdgeCount=len(edges),
            pendingCount=len([node for node in nodes if node.pendingMaintenance]),
        )

    async def loadList(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        *,
        query: str | None = None,
        includeObjects: bool = True,
    ) -> tuple[list[CanvasNode], int, int]:
        """列表视图（与画布**同一对象源** ⇒ 同一 ``objectKey``）。"""
        graph = await self.loadGraph(
            session,
            actor,
            dimension=GROUP_DIMENSION_TYPE,
            query=query,
            includeObjects=includeObjects,
        )
        return list(graph.nodes), graph.totalNodeCount, graph.pendingCount

    async def loadCards(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        *,
        dimension: str = GROUP_DIMENSION_TYPE,
    ) -> tuple[list[CanvasGroup], int, int]:
        """卡片视图（分组键与卡片视图**同一处**算出）。"""
        graph = await self.loadGraph(session, actor, dimension=dimension)
        return list(graph.groups), graph.totalNodeCount, graph.pendingCount

    async def loadTree(
        self, session: AsyncSession, actor: CurrentUser
    ) -> tuple[list[CanvasTreeNode], int]:
        """层级树视图（本体类父子链；与画布**同一对象键**）。"""
        classes = await self._grouping.listVisibleClasses(session)
        cards = await self._grouping.buildCards(session, classes)
        missingById = {card.id: tuple(card.missing_fields) for card in cards}
        childrenByParent: dict[int | None, list[OntologyClass]] = {}
        for cls in classes:
            childrenByParent.setdefault(cls.parent_class_id, []).append(cls)
        roots = _treeNodes(
            childrenByParent.get(None, []), childrenByParent, missingById
        )
        return roots, len(classes)

    async def loadNodeDetail(
        self, session: AsyncSession, actor: CurrentUser, code: str
    ) -> CanvasNodeDetail | None:
        """读画布右侧面板：属性 + 物理映射 + 关联知识。"""
        from app.services.knowledge.draft_change_service import effectiveDigest

        cls = (
            await session.execute(
                select(OntologyClass).where(
                    OntologyClass.class_name == code,
                    OntologyClass.valid_to.is_(None),
                )
            )
        ).scalars().first()
        if cls is None:
            return None
        parentCode = None
        if cls.parent_class_id is not None:
            parent = await session.get(OntologyClass, cls.parent_class_id)
            parentCode = parent.class_name if parent is not None else None
        return CanvasNodeDetail(
            objectKey=classObjectKey(cls.class_name),
            code=cls.class_name,
            alias=cls.class_alias,
            sourceTable=cls.source_table,
            objectType=cls.object_type,
            parentCode=parentCode,
            baseDigest=await effectiveDigest(
                session, kind="CLASS", targetId=cls.id
            ),
            properties=await self._propertyRows(session, cls),
            joins=await self._joinRows(session, cls),
            knowledge=await self._knowledgeRows(session, cls, actor),
        )

    # ------------------------------------------------------------------
    # 节点 / 边
    # ------------------------------------------------------------------

    def _objectNodes(
        self,
        visibleObjects: tuple[BusinessObject, ...],
        classCodeById: dict[int, str],
        canWrite: bool,
    ) -> list[CanvasNode]:
        """业务对象节点（受限对象整体不出现）。

        ⚠️ 头类回查用 ``classCodeById``（类 id → **自身**编码）⇒ 业务对象
        节点挂在**它自己的头类**上；用「类 id → 父类编码」的映射会把对象
        挂到**父类**上（甚至因父类为空而整个节点消失）。
        """
        nodes: list[CanvasNode] = []
        for obj in visibleObjects:
            if obj.header_class_id is None:
                continue
            headerCode = classCodeById.get(obj.header_class_id)
            if headerCode is None:
                continue
            nodes.append(
                CanvasNode(
                    objectKey=businessObjectKey(obj.code),
                    kind=NODE_KIND_OBJECT,
                    code=obj.code,
                    name=obj.name,
                    sourceTable=None,
                    objectType=None,
                    parentCode=headerCode,
                    propertyCount=0,
                    referenceCount=0,
                    relationCount=0,
                    missingFields=(),
                    pendingMaintenance=False,
                    canWrite=canWrite,
                )
            )
        return nodes

    async def _loadClassEdges(
        self, session: AsyncSession, classes: list[OntologyClass]
    ) -> list[CanvasEdge]:
        """本体类之间的三类边（继承 / 语义关系 / 物理映射）。"""
        byId = {cls.id: cls for cls in classes}
        edges: list[CanvasEdge] = []
        for cls in classes:
            parent = (
                byId.get(cls.parent_class_id)
                if cls.parent_class_id is not None
                else None
            )
            if parent is not None:
                edges.append(
                    CanvasEdge(
                        objectKey=inheritanceObjectKey(cls.class_name),
                        kind=EDGE_KIND_INHERITANCE,
                        sourceKey=classObjectKey(parent.class_name),
                        targetKey=classObjectKey(cls.class_name),
                        label=EDGE_KIND_INHERITANCE,
                    )
                )
        relations = list(
            (
                await session.execute(
                    select(OntologyRelation).order_by(OntologyRelation.id)
                )
            ).scalars().all()
        )
        for rel in relations:
            source = byId.get(rel.source_class_id)
            target = byId.get(rel.target_class_id)
            if source is None or target is None:
                continue
            edges.append(
                CanvasEdge(
                    objectKey=relationObjectKey(
                        source.class_name, rel.relation_type, target.class_name
                    ),
                    kind=EDGE_KIND_RELATION,
                    sourceKey=classObjectKey(source.class_name),
                    targetKey=classObjectKey(target.class_name),
                    label=rel.relation_type,
                    relationType=rel.relation_type,
                )
            )
        joins = list(
            (
                await session.execute(
                    select(OntologyJoin).order_by(OntologyJoin.id)
                )
            ).scalars().all()
        )
        for join in joins:
            source = byId.get(join.source_class_id)
            target = byId.get(join.target_class_id)
            if source is None or target is None:
                continue
            edges.append(
                CanvasEdge(
                    objectKey=joinObjectKey(join.join_key),
                    kind=EDGE_KIND_JOIN,
                    sourceKey=classObjectKey(source.class_name),
                    targetKey=classObjectKey(target.class_name),
                    label=join.relation_type or join.join_type,
                    relationType=join.relation_type,
                )
            )
        return edges

    def _objectEdges(
        self,
        visibleObjects: tuple[BusinessObject, ...],
        classCodeById: dict[int, str],
    ) -> list[CanvasEdge]:
        """业务对象 → 本体类的绑定边（**受限对象整体不出现**）。"""
        edges: list[CanvasEdge] = []
        for obj in visibleObjects:
            if obj.header_class_id is None:
                continue
            headerCode = classCodeById.get(obj.header_class_id)
            if headerCode is None:
                continue
            edges.append(
                CanvasEdge(
                    objectKey=bindingObjectKey(obj.code),
                    kind=EDGE_KIND_BINDING,
                    sourceKey=businessObjectKey(obj.code),
                    targetKey=classObjectKey(headerCode),
                    label=EDGE_KIND_BINDING,
                )
            )
        return edges

    # ------------------------------------------------------------------
    # 分组 / 树
    # ------------------------------------------------------------------

    def _groups(
        self,
        cards: list[Any],
        visibleClassNodes: list[CanvasNode],
        dimension: str,
    ) -> tuple[CanvasGroup, ...]:
        """按类型 / 责任部门 / 责任人分组（**复用卡片视图的分组函数**）。"""
        visibleCodes = {node.code for node in visibleClassNodes}
        visibleCards = [card for card in cards if card.class_name in visibleCodes]
        if not visibleCards:
            return ()
        if dimension == GROUP_DIMENSION_TYPE:
            entries = [
                (group.kind, group.key, group.label, group.class_ids)
                for group in groupByType(visibleCards)
            ]
        else:
            ownerGroups = groupByOwner(visibleCards)
            if dimension == GROUP_DIMENSION_DEPARTMENT:
                entries = [
                    (group.kind, group.key, group.label, group.class_ids)
                    for group in ownerGroups
                ]
            else:
                entries = [
                    (sub.kind, sub.key, sub.label, sub.class_ids)
                    for group in ownerGroups
                    for sub in group.subgroups
                ]
        codeById = {card.id: card.class_name for card in visibleCards}
        result: list[CanvasGroup] = []
        for kind, key, label, classIds in entries:
            nodeKeys = tuple(
                classObjectKey(codeById[classId])
                for classId in classIds
                if classId in codeById
            )
            result.append(
                CanvasGroup(
                    kind=kind,
                    key=key,
                    label=label,
                    count=len(nodeKeys),
                    nodeKeys=nodeKeys,
                )
            )
        return tuple(result)

    # ------------------------------------------------------------------
    # 业务对象可见范围
    # ------------------------------------------------------------------

    async def _visibleObjects(
        self, session: AsyncSession, actor: CurrentUser
    ) -> tuple[BusinessObject, ...]:
        """按 P0-01 目录范围解析业务对象可见集合。"""
        from app.services.business_object_scope import resolveObjectDirectoryScope

        objects = list(
            (
                await session.execute(
                    select(BusinessObject).order_by(BusinessObject.code)
                )
            ).scalars().all()
        )
        if not objects:
            return ()
        scope = await resolveObjectDirectoryScope(
            session, user=actor, objects=objects
        )
        return tuple(obj for obj in objects if obj.code in scope.visibleCodes)

    # ------------------------------------------------------------------
    # 计数 / 详情行
    # ------------------------------------------------------------------

    async def _classCounts(
        self, session: AsyncSession, classIds: list[int]
    ) -> dict[str, dict[int, int]]:
        """一次性算三类计数（避免 N+1）。"""
        if not classIds:
            return {"properties": {}, "references": {}, "relations": {}}
        propertyRows = (
            await session.execute(
                select(OntologyProperty.class_id, func.count(OntologyProperty.id))
                .where(OntologyProperty.class_id.in_(classIds))
                .group_by(OntologyProperty.class_id)
            )
        ).all()
        referenceRows = (
            await session.execute(
                select(OntologyProperty.ref_class_id, func.count(OntologyProperty.id))
                .where(OntologyProperty.ref_class_id.in_(classIds))
                .group_by(OntologyProperty.ref_class_id)
            )
        ).all()
        relationRows = (
            await session.execute(
                select(OntologyRelation.source_class_id, func.count(OntologyRelation.id))
                .where(OntologyRelation.source_class_id.in_(classIds))
                .group_by(OntologyRelation.source_class_id)
            )
        ).all()
        return {
            "properties": {row[0]: row[1] for row in propertyRows},
            "references": {
                row[0]: row[1] for row in referenceRows if row[0] is not None
            },
            "relations": {row[0]: row[1] for row in relationRows},
        }

    async def _propertyRows(
        self, session: AsyncSession, cls: OntologyClass
    ) -> tuple[dict[str, Any], ...]:
        from app.services.knowledge.draft_change_service import effectiveDigest

        properties = list(
            (
                await session.execute(
                    select(OntologyProperty)
                    .where(OntologyProperty.class_id == cls.id)
                    .order_by(OntologyProperty.property_name)
                )
            ).scalars().all()
        )
        refIds = {p.ref_class_id for p in properties if p.ref_class_id is not None}
        refCodes: dict[int, str] = {}
        if refIds:
            rows = (
                await session.execute(
                    select(OntologyClass.id, OntologyClass.class_name).where(
                        OntologyClass.id.in_(refIds)
                    )
                )
            ).all()
            refCodes = {row[0]: row[1] for row in rows}
        rows: list[dict[str, Any]] = []
        for prop in properties:
            rows.append(
                {
                    "objectKey": propertyObjectKey(cls.class_name, prop.property_name),
                    "code": prop.property_name,
                    "alias": prop.property_alias,
                    "dataType": prop.data_type,
                    "isPrimaryKey": bool(prop.is_primary_key),
                    "isForeignKey": bool(prop.is_foreign_key),
                    "sourceColumn": prop.source_column,
                    "refClassCode": refCodes.get(prop.ref_class_id)
                    if prop.ref_class_id is not None
                    else None,
                    "description": prop.description,
                    # 行摘要 ⇒ 前端改引用类时可带回归做「过期修订」判定
                    "baseDigest": await effectiveDigest(
                        session, kind="PROPERTY", targetId=prop.id
                    ),
                }
            )
        return tuple(rows)

    async def _joinRows(
        self, session: AsyncSession, cls: OntologyClass
    ) -> tuple[dict[str, Any], ...]:
        joins = list(
            (
                await session.execute(
                    select(OntologyJoin)
                    .where(
                        (OntologyJoin.source_class_id == cls.id)
                        | (OntologyJoin.target_class_id == cls.id)
                    )
                    .order_by(OntologyJoin.id)
                )
            ).scalars().all()
        )
        rows: list[dict[str, Any]] = []
        for join in joins:
            source = await session.get(OntologyClass, join.source_class_id)
            target = await session.get(OntologyClass, join.target_class_id)
            rows.append(
                {
                    "objectKey": joinObjectKey(join.join_key),
                    "sourceCode": source.class_name if source else None,
                    "targetCode": target.class_name if target else None,
                    "sourceColumns": list(join.source_columns or []),
                    "targetColumns": list(join.target_columns or []),
                    "joinType": join.join_type,
                    "relationType": join.relation_type,
                }
            )
        return tuple(rows)

    async def _knowledgeRows(
        self,
        session: AsyncSession,
        cls: OntologyClass,
        actor: CurrentUser,
    ) -> tuple[dict[str, Any], ...]:
        """该类关联的知识（文档）；按当前主体密级过滤 ⇒ 无权文档不出现。"""
        from app.services.document_clearance import buildClearanceFilter

        relations = list(
            (
                await session.execute(
                    select(DocumentEntityRelation)
                    .where(
                        DocumentEntityRelation.entity_type == "ONTOLOGY_CLASS",
                        DocumentEntityRelation.entity_key == cls.class_name,
                    )
                    .order_by(DocumentEntityRelation.id)
                )
            ).scalars().all()
        )
        if not relations:
            return ()
        documentIds = sorted({rel.document_id for rel in relations})
        documents = {
            row.document_id: row
            for row in (
                await session.execute(
                    select(DocumentCatalog).where(
                        DocumentCatalog.document_id.in_(documentIds)
                    )
                )
            ).scalars().all()
        }
        clearance = set(await buildClearanceFilter(session, actor))
        rows: list[dict[str, Any]] = []
        for rel in relations:
            document = documents.get(rel.document_id)
            if document is None or document.security_level not in clearance:
                continue
            rows.append(
                {
                    "documentId": document.document_id,
                    "title": document.title,
                    "documentType": document.document_type,
                    "relationType": str(rel.relation_type),
                }
            )
        return tuple(rows)


def isAdminActor(actor: CurrentUser) -> bool:
    """该主体能否走**治理写面**（与 ``requireAdmin`` 同一口径）。

    ⚠️ 只用于**展示**（节点上的 ``canWrite`` 提示）；真正的写入仍由
    ``requireAdmin`` 依赖判定 ⇒ 两者口径必须一致，否则出现
    「界面说能写、后端 403」的裂缝。
    """
    return "admin" in (actor.roles or ())


def _parentCodeMap(classes: list[OntologyClass]) -> dict[int, str | None]:
    """类 id → 父类编码（父类不存在 / 已删 ⇒ ``None``）。"""
    codeById = {cls.id: cls.class_name for cls in classes}
    return {
        cls.id: (
            codeById.get(cls.parent_class_id)
            if cls.parent_class_id is not None
            else None
        )
        for cls in classes
    }


def _treeNodes(
    children: list[OntologyClass],
    childrenByParent: dict[int | None, list[OntologyClass]],
    missingById: dict[int, tuple[str, ...]],
) -> list[CanvasTreeNode]:
    """递归组装层级树节点（父先子后）。"""
    nodes: list[CanvasTreeNode] = []
    for cls in sorted(children, key=lambda item: item.class_name):
        nodes.append(
            CanvasTreeNode(
                objectKey=classObjectKey(cls.class_name),
                code=cls.class_name,
                name=cls.class_alias,
                pendingMaintenance=bool(missingById.get(cls.id, ())),
                children=tuple(
                    _treeNodes(
                        childrenByParent.get(cls.id, []),
                        childrenByParent,
                        missingById,
                    )
                ),
            )
        )
    return nodes


def _matchesQuery(node: CanvasNode, query: str) -> bool:
    """搜索命中（编码 / 别名 / 源表，命中任一即可）。"""
    needle = query.strip().lower()
    if not needle:
        return True
    return any(
        needle in (value or "").lower()
        for value in (node.code, node.name, node.sourceTable)
    )


__all__ = [
    "CanvasEdge",
    "CanvasGraph",
    "CanvasGroup",
    "CanvasNode",
    "CanvasNodeDetail",
    "CanvasTreeNode",
    "EDGE_KIND_BINDING",
    "EDGE_KIND_INHERITANCE",
    "EDGE_KIND_JOIN",
    "EDGE_KIND_RELATION",
    "GROUP_DIMENSION_DEPARTMENT",
    "GROUP_DIMENSION_TYPE",
    "GROUP_DIMENSION_USER",
    "GROUP_DIMENSIONS",
    "NODE_KIND_CLASS",
    "NODE_KIND_OBJECT",
    "OntologyCanvasService",
    "isAdminActor",
]
