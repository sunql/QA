"""ONT-07 · 画布**节点详情**（右侧面板：属性 / 物理映射 / 关联知识）。

一句话
------
「点开画布上的一个对象 ⇒ 右侧看到它的属性、物理映射与关联知识」——
面板里的**基线摘要**（INT-02 ``base_digest`` 口径）是「过期修订」判定的
**唯一**输入 ⇒ 前端原样带回，服务端复算比对。

⚠️ **为什么单独成文件**：画布读模型（``ontology_canvas_service``）关心
「有哪些对象 / 哪些边」，节点详情关心「这一个对象是什么」⇒ 两种关注点、
两种查询 ⇒ 分文件（两个文件都 **< 800 行**）。

⚠️ **与画布同一把对象键**：``objectKey`` 仍由 ``ontology_object_key`` 产出
（本体类用**稳定编码**，不用数据库 id）⇒ 详情面板与画布节点恒指同一对象。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import (
    DocumentCatalog,
    DocumentEntityRelation,
    OntologyClass,
    OntologyJoin,
    OntologyProperty,
)
from app.services.ontology_object_key import (
    classObjectKey,
    joinObjectKey,
    propertyObjectKey,
)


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
    #: 本次读取实际采用的业务时点（``validityAt``；未启用为 ``None``）
    validityAt: datetime | None = None
    properties: tuple[dict[str, Any], ...] = ()
    joins: tuple[dict[str, Any], ...] = ()
    knowledge: tuple[dict[str, Any], ...] = ()



class OntologyCanvasDetailService:
    """节点详情读模型（属性 / 物理映射 / 关联知识 + 基线摘要）。"""

    async def loadDetail(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        code: str,
        *,
        validityAt: datetime | None = None,
    ) -> CanvasNodeDetail | None:
        """读节点详情；类不存在或已软删 ⇒ ``None``。

        ``validityAt``（V1.5.2 R3）：请求业务时点。显式给出（或 ``canvas`` 入口在
        ``KNOWLEDGE_RELATION_VALIDITY_ENTRIES`` 内）⇒ 关联知识行按**同一套**
        关联有效期 / 文档状态 / 生效日 / 未决候选口径收窄（与查询、问答引用一致）；
        未给出且入口未开 ⇒ 旧行为（不启用有效期过滤）。
        """
        from app.services.knowledge.draft_change_service import effectiveDigest
        from app.services.knowledge.validity_time import requestValidityAt

        moment = requestValidityAt("canvas", validityAt)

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
            validityAt=moment,
            properties=await self._propertyRows(session, cls),
            joins=await self._joinRows(session, cls),
            knowledge=await self._knowledgeRows(session, cls, actor, moment),
        )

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
        validityAt: datetime | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """该类关联的知识（文档）；密级 + （启用时）有效期口径收窄。

        有效期口径（R3）与 `document_search` / `object_knowledge` 同源：
        关联自身窗口用 ``resolveEffectiveRelations(validityAt=...)``（含未决候选
        排除），文档状态 ACTIVE / 生效日 / AI 上下文开关按同一文档闸判定。
        """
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
        effectivePairs, businessDate = await _validityFilter(
            session, documentIds, validityAt
        )
        rows: list[dict[str, Any]] = []
        for rel in relations:
            document = documents.get(rel.document_id)
            if document is None or document.security_level not in clearance:
                continue
            if validityAt is not None:
                if not _documentVisibleAt(document, businessDate):
                    continue
                if (
                    str(rel.entity_type).upper(),
                    str(rel.entity_key).upper(),
                ) not in effectivePairs.get(document.document_id, set()):
                    continue
            rows.append(
                {
                    "documentId": document.document_id,
                    # ⚠️ 列名是 ``document_name``（``DocumentCatalog`` **没有**
                    # ``title`` 属性）——此前误写 ``document.title`` ⇒
                    # AttributeError ⇒ **500**（2026-12-26 用户实测）。
                    "title": document.document_name,
                    "documentType": document.document_type,
                    "relationType": str(rel.relation_type),
                }
            )
        return tuple(rows)


async def _validityFilter(
    session: AsyncSession,
    documentIds: list[str],
    validityAt: datetime | None,
) -> tuple[dict[str, set[tuple[str, str]]], date | None]:
    """按统一有效期口径解析生效关联对集合（``validityAt=None`` ⇒ 不启用）。"""
    if validityAt is None:
        return {}, None
    from app.services.knowledge.relation_access import resolveEffectiveRelations
    from app.services.knowledge.validity_time import businessDateOf

    resolved = await resolveEffectiveRelations(
        session, documentIds=documentIds, validityAt=validityAt
    )
    return (
        {docId: set(pairs) for docId, pairs in resolved.items()},
        businessDateOf(validityAt),
    )


def _documentVisibleAt(document: DocumentCatalog, businessDate: date | None) -> bool:
    """文档级可见性（与 ``filterDocumentHits`` / 对象知识同一套闸）。"""
    status = str(getattr(document.status, "value", document.status) or "")
    if status != "ACTIVE" or not getattr(document, "ai_context_enabled", True):
        return False
    effectiveDate = document.effective_date
    return (
        businessDate is None
        or effectiveDate is None
        or effectiveDate <= businessDate
    )


__all__ = [
    "CanvasNodeDetail",
    "OntologyCanvasDetailService",
]
