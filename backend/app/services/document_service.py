"""文档目录服务（Phase 5.1）。

DocumentCatalog + DocumentEntityRelation 的 CRUD。
document_id 业务唯一；storage_url / content_hash 可选（文件上传后续接入）。
"""

from __future__ import annotations

import logging

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.document_pipeline_models import (
    DocumentBlock,
    DocumentIndexRun,
    DocumentParseRun,
    DocumentProcessingJob,
    DocumentVersion,
    GraphicEvidence,
    GraphicRelation,
    InspectionItem,
    ProcessStep,
    WorkbookIssue,
)
from app.domain.enums import DocumentStatus
from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.domain.models import DocumentCatalog, DocumentEntityRelation
from app.domain.schemas import (
    DocEntityRelationCreate,
    DocEntityRelationRead,
    DocumentCreate,
    DocumentRead,
    DocumentUpdate,
)
from app.services.audit_service import AuditService
from app.services.document_clearance import buildClearanceFilter
from app.services.messages_zh import (
    MSG_DOCUMENT_CONTENT_DUPLICATE,
    MSG_DOCUMENT_DUPLICATE,
    MSG_DOCUMENT_NOT_FOUND,
    MSG_DOCUMENT_REL_EXISTS,
    MSG_DOCUMENT_REL_INVALID_TARGET,
    MSG_DOCUMENT_REL_INVALID_TARGET,
    MSG_DOCUMENT_REL_NOT_FOUND,
)

logger = logging.getLogger(__name__)

_audit = AuditService()

_DEFAULT_LIMIT = 200
_MAX_LIMIT = 1000

#: v2 影子反查上限（对齐 ``milvus_client._MILVUS_QUERY_PAGE``；单个 document
#: 的 chunk 数远低于该值，单次 query 即可取全 run 清单）
_V2_SHADOW_QUERY_LIMIT = 16384


def _deleteV2ShadowChunks(documentId: str) -> None:
    """删除该文档在 v2 影子集合的全部记录（按 index_run 逐批清，批 3b Task 6）。

    批 3a Task 8 冒烟挂账：删文档后 v2 影子按 run 悬挂（实测 42 条/文档），
    且内联哨兵 run（``version_id`` NULL）在 DB 侧无法追链。v2 集合的删除
    契约只到 run 级（``deleteDocumentChunksV2ByRun``）⇒ 以 ``document_id``
    直查 v2 反查全部 index_run（**含哨兵 run**——v2 记录带 document_id），
    逐 run 精确删除。调用方（``deleteDocument``）已包守卫：失败 warning +
    审计标记，不阻塞 DB 删除。

    终审 B1（纵深防御）：本函数自拼 ``document_id == "..."`` expr——即便
    调用方先经 ``deleteDocumentChunks``（其内部守卫先抛），此处仍独立过
    ``validateDocumentId`` 白名单，恶意 id 到不了 ``queryDocumentChunksV2``。
    """

    from app.infrastructure.milvus_client import (
        deleteDocumentChunksV2ByRun,
        queryDocumentChunksV2,
        validateDocumentId,
    )

    validateDocumentId(documentId)

    records = queryDocumentChunksV2(
        f'document_id == "{documentId}"',
        outputFields=["index_run_id"],
        limit=_V2_SHADOW_QUERY_LIMIT,
    )
    runIds = sorted(
        {
            int(record["index_run_id"])
            for record in records
            if record.get("index_run_id") is not None
        }
    )
    for runId in runIds:
        deleteDocumentChunksV2ByRun(runId)

# document_catalog 上两把「唯一锁」的约束名，用于在 IntegrityError 里区分**哪把
# 被撞了**。直接读 ``str(exc.orig)``：PG 唯一违例消息会带
# ``duplicate key value violates unique constraint "uq_..."``，约束名就在里面。
_UQ_DOCUMENT_ID = "uq_document_id"
_UQ_DOCUMENT_CONTENT_HASH = "uq_document_catalog_content_hash"


def _duplicateError(document_id: str) -> ConflictError:
    return ConflictError(MSG_DOCUMENT_DUPLICATE.format(document_id=document_id))


def _contentHashDuplicateError() -> ConflictError:
    return ConflictError(MSG_DOCUMENT_CONTENT_DUPLICATE)


def _isUniqueViolation(error: IntegrityError) -> bool:
    """Postgres 唯一冲突判定（23505 / UniqueViolation）。"""
    text = str(getattr(error, "orig", error))
    return "23505" in text or "duplicate key value" in text.lower()


def _entity_to_dict(entity: DocumentCatalog) -> dict:
    """Serialize DocumentCatalog ORM object for audit before/after snapshots."""
    return {
        "id": entity.id,
        "document_id": entity.document_id,
        "document_name": entity.document_name,
        # 字典统一后 document_type 恒为 str（DTO/ORM 注解已放开枚举）
        "document_type": entity.document_type,
        "version": entity.version,
        "status": entity.status.value if hasattr(entity.status, "value") else entity.status,
        "owner": entity.owner,
        "effective_date": str(entity.effective_date) if entity.effective_date else None,
        "security_level": entity.security_level.value if hasattr(entity.security_level, "value") else entity.security_level,
        "storage_url": entity.storage_url,
        "content_hash": entity.content_hash,
    }


class DocumentService:
    """文档目录 CRUD。"""

    async def listDocuments(
        self,
        session: AsyncSession,
        *,
        user: CurrentUser | None = None,
        document_type: str | None = None,
        security_level: str | None = None,
        status: DocumentStatus | None = None,
        document_ids: list[str] | None = None,
        limit: int = _DEFAULT_LIMIT,
        offset: int = 0,
    ) -> list[DocumentCatalog]:
        """列表查询，支持按类型/安全等级/状态/业务编号过滤，并应用密级过滤。"""
        limit = min(limit, _MAX_LIMIT)
        # 最新在前：上传成功后回到列表第一页就能看到（否则新文档排在最后一页）。
        stmt = select(DocumentCatalog).order_by(DocumentCatalog.id.desc())

        # 密级过滤（Task 4.4）
        if user is not None:
            clearance_levels = await buildClearanceFilter(session, user)
            stmt = stmt.where(DocumentCatalog.security_level.in_(clearance_levels))

        if document_type is not None:
            stmt = stmt.where(DocumentCatalog.document_type == document_type)
        if security_level is not None:
            stmt = stmt.where(DocumentCatalog.security_level == security_level)
        if status is not None:
            stmt = stmt.where(DocumentCatalog.status == status)
        if document_ids is not None:
            # 用于 RAG 语义检索结果回填 document_name 时按 ID 精确匹配
            if not document_ids:
                # 空列表直接返回，避免 IN () 语法错误
                return []
            stmt = stmt.where(DocumentCatalog.document_id.in_(document_ids))
        stmt = stmt.limit(limit).offset(offset)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def getDocument(
        self,
        session: AsyncSession,
        id: int,
        user: CurrentUser | None = None,
    ) -> DocumentCatalog:
        entity = await session.get(DocumentCatalog, id)
        if entity is None:
            raise NotFoundError(MSG_DOCUMENT_NOT_FOUND.format(id=id))

        # 密级过滤（Task 4.4）：用户无权查看该密级 → 403
        if user is not None:
            clearance_levels = await buildClearanceFilter(session, user)
            # security_level 在 DB 中存为 string（L1/L2/L3），直接比较字符串
            entity_level = (
                entity.security_level.value
                if hasattr(entity.security_level, "value")
                else str(entity.security_level)
            )
            if entity_level not in clearance_levels:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="您无权查看此文档",
                )

        return entity

    async def getDocumentByCode(
        self,
        session: AsyncSession,
        documentId: str,
        user: CurrentUser | None = None,
    ) -> DocumentCatalog:
        """按**业务编号**（DOC-xxx）取文档；不存在抛 NotFoundError。

        采购知识检索的证据里 ``sourceRef.documentId`` 存的是业务编号（可读、可
        引用），而列表主键是自增 id ⇒ 证据要回溯原件时需要按编号再查一次。
        密级闸与 ``getDocument`` 同口径。
        """
        entity = (
            await session.execute(
                select(DocumentCatalog).where(
                    DocumentCatalog.document_id == documentId
                )
            )
        ).scalars().first()
        if entity is None:
            raise NotFoundError(MSG_DOCUMENT_NOT_FOUND.format(id=documentId))
        if user is not None:
            clearance_levels = await buildClearanceFilter(session, user)
            entity_level = (
                entity.security_level.value
                if hasattr(entity.security_level, "value")
                else str(entity.security_level)
            )
            if entity_level not in clearance_levels:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="您无权查看此文档",
                )
        return entity

    async def findByContentHash(
        self, session: AsyncSession, content_hash: str
    ) -> DocumentCatalog | None:
        """按 content_hash 查找文档；无则返回 None。

        供 RAG 入库做「同一文件已入库」预检 —— 在写入 MinIO/Milvus **之前**
        就拦截重复内容，避免留下孤儿对象（见 rag_service.ingestDocument）。
        """
        stmt = select(DocumentCatalog).where(
            DocumentCatalog.content_hash == content_hash
        )
        return (await session.execute(stmt)).scalars().first()

    async def createDocument(
        self,
        session: AsyncSession,
        dto: DocumentCreate,
        actor: CurrentUser,
    ) -> DocumentCatalog:
        """创建文档；重复 document_id 抛 ConflictError（DB 唯一索引兜底 race）。"""
        existing = await session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == dto.document_id
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise _duplicateError(dto.document_id)
        entity = DocumentCatalog(
            document_id=dto.document_id,
            document_name=dto.document_name,
            document_type=dto.document_type,
            version=dto.version,
            status=DocumentStatus.ACTIVE,
            owner=dto.owner,
            effective_date=dto.effective_date,
            security_level=dto.security_level,
            storage_url=dto.storage_url,
            content_hash=dto.content_hash,
            mime_type=dto.mime_type,
            file_size=dto.file_size,
            preview_kind=dto.preview_kind,
            vectorized_at=dto.vectorized_at,
        )
        session.add(entity)
        try:
            await session.flush()
        except IntegrityError as exc:
            await session.rollback()
            if _UQ_DOCUMENT_CONTENT_HASH in str(exc.orig):
                # content_hash 撞唯一索引：同一份文件已经入库。必须报**这个**
                # 冲突而不是复用 document_id 重复的错误 —— 否则运维会以为是
                # 「编号重复」去换编号，实则「文件内容重复」该去换文件/别再传。
                raise _contentHashDuplicateError() from exc
            if _UQ_DOCUMENT_ID in str(exc.orig):
                # 竞态：SELECT 之后、INSERT 之前另一个事务插入了同一 document_id。
                raise _duplicateError(dto.document_id) from exc
            raise
        await _audit.record(
            session,
            entity_type="document_catalog",
            entity_id=entity.id,
            action="CREATE",
            actor=actor.userId,
            actor_departments=actor.departments,
            after=_entity_to_dict(entity),
        )
        await session.commit()
        await session.refresh(entity)
        return entity

    async def updateDocument(
        self,
        session: AsyncSession,
        id: int,
        dto: DocumentUpdate,
        actor: CurrentUser,
    ) -> DocumentCatalog:
        """更新文档；不存在抛 NotFoundError；content_hash 撞唯一索引抛 ConflictError。"""
        entity = await self.getDocument(session, id)
        before_state = _entity_to_dict(entity)
        updates = dto.model_dump(exclude_unset=True)
        for key, value in updates.items():
            setattr(entity, key, value)
        await _audit.record(
            session,
            entity_type="document_catalog",
            entity_id=entity.id,
            action="UPDATE",
            actor=actor.userId,
            actor_departments=actor.departments,
            before=before_state,
            after=_entity_to_dict(entity),
        )
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            if _UQ_DOCUMENT_CONTENT_HASH in str(exc.orig):
                # 客户端把 content_hash 改成已存在的值（直接 PUT 或经 re-upload 路径）
                # → 撞唯一索引。诚实报内容冲突，而不是让 500 冒到客户端。
                raise _contentHashDuplicateError() from exc
            raise
        await session.refresh(entity)
        return entity

    async def deleteDocument(
        self, session: AsyncSession, id: int, actor: CurrentUser
    ) -> None:
        """删除文档：DB 行 + 关联（CASCADE）**+ Milvus 向量 chunk（v1 + v2 影子）**。

        ⚠️ 向量必须一起删：只删 DB 行会让已删除文档的 chunk 继续被 RAG 检索到
        （知识泄漏 + 检索结果指向不存在的文档）。Milvus 不可用时**不阻断删除**
        （元数据是权威），但会记 ERROR 日志与审计标记 `vectorsDeleteFailed`。
        v2 影子按该文档全部 index_run 清（含 DB 无行的哨兵 run，批 3b Task 6）。
        """
        entity = await self.getDocument(session, id)
        before_state = _entity_to_dict(entity)
        vectorsDeleteFailed = False
        try:
            from app.infrastructure.milvus_client import deleteDocumentChunks

            deleteDocumentChunks(entity.document_id)
            # 批 3b Task 6：v2 影子同清（按该文档全部 index_run，含哨兵 run）。
            # 与 v1 同守卫：Milvus 失败只标记不阻塞 DB 删除（媒体失败语义）。
            _deleteV2ShadowChunks(entity.document_id)
        except Exception:  # noqa: BLE001 - 向量库不可用不阻断元数据删除
            vectorsDeleteFailed = True
            logger.exception(
                "删除文档时清理 Milvus 向量失败（document_id=%s，向量可能残留）",
                entity.document_id,
            )
        await _audit.record(
            session,
            entity_type="document_catalog",
            entity_id=entity.id,
            action="DELETE",
            actor=actor.userId,
            actor_departments=actor.departments,
            before=(
                {**before_state, "_vectorsDeleteFailed": True}
                if vectorsDeleteFailed
                else before_state
            ),
            # DELETE 审计契约要求 after=None（test_document_audit 钉住）；
            # 向量清理失败标记挂在 before 的 `_vectorsDeleteFailed` 上，不破坏契约。
        )
        # ⚠️ 必须先清发布指针再删版本行：`document_catalog.published_version_id`
        # → `document_version.id` 的 FK 是 **NO ACTION**（0176）。catalog 指针仍
        # 指向待删版本行时，DELETE document_version 会抛 FK 违规恒 500 —— 而
        # Milvus 向量已在上面被销毁（又是半删除态）。存量目录几乎都有指针
        # （0176 回填 storage_url 的目录 / ARCHIVE_ONLY 即时置位 / Worker 发布置位），
        # 故必须在同一事务内先置 NULL。会话 autoflush=False：Core UPDATE 立即命中
        # DB，先于下面的 DELETE。
        await session.execute(
            update(DocumentCatalog)
            .where(DocumentCatalog.id == entity.id)
            .values(published_version_id=None)
        )
        # ⚠️ 必须先清 job 行再删 catalog：`document_processing_job.catalog_id`
        # → `document_catalog.id` 的 FK 是 **RESTRICT**（无 ondelete，0175 迁移）。
        # 直接删 catalog 会抛 FK 违规恒 500 —— 而 Milvus 向量已在上面被销毁，
        # 留下「向量没了、元数据还在、重试永远失败」的半删除态。
        # 放在同一事务、catalog delete 之前；intent 表不 FK 绑定 catalog，保留不动
        # （保留期清理是 parked 项 M2）。
        await session.execute(
            delete(DocumentProcessingJob).where(
                DocumentProcessingJob.catalog_id == entity.id
            )
        )
        # 批 2a：解析产物级联删。⚠️ `version_id` 是 `document_version` 的 PK（与
        # `catalog.id` 是**不同序列**！）⇒ 必须先解析出该 catalog 的全部版本 id，
        # 再按其删块与 run；直接拿 `version_id == entity.id` 比是错的（会漏删、
        # 留 FK 违约）。顺序：先 block（依赖 run）再 run（依赖 version）——
        # `document_parse_run.version_id` 与 `document_block.parse_run_id` 均为
        # RESTRICT FK（0177），必须在本事务内先于版本行清掉，否则删版本行抛 FK
        # 违规恒 500（Milvus 向量已销毁 ⇒ 又是半删除态）。MinIO 源对象同样不动。
        versionIds = select(DocumentVersion.id).where(
            DocumentVersion.catalog_id == entity.id
        )
        # 批 2b-iii-a：四张作业指导书契约表全部以 **RESTRICT FK** 挂
        # version/parse_run（graphic_relation 还挂 document_block 与
        # graphic_evidence；inspection_item 挂 process_step）。首次写入证据后，
        # 本函数必须先按**完整删除序**清掉它们，否则删 block/run/version 会
        # 抛 FK 违规恒 500（Milvus 向量已销毁 ⇒ 半删除态）。顺序：
        #   workbook_issue → inspection_item → process_step →
        #   graphic_relation → graphic_evidence → document_index_run →
        #   document_block → document_parse_run → document_version。
        # 子先于父：issue/relation 依赖 block（run 级 issue 依赖 run/version）；
        # inspection 依赖 process；relation 还依赖 evidence；index_run（批 3a）
        # 依赖 version/parse_run。
        await session.execute(
            delete(WorkbookIssue).where(
                WorkbookIssue.version_id.in_(versionIds)
            )
        )
        await session.execute(
            delete(InspectionItem).where(
                InspectionItem.version_id.in_(versionIds)
            )
        )
        await session.execute(
            delete(ProcessStep).where(ProcessStep.version_id.in_(versionIds))
        )
        await session.execute(
            delete(GraphicRelation).where(
                GraphicRelation.version_id.in_(versionIds)
            )
        )
        await session.execute(
            delete(GraphicEvidence).where(
                GraphicEvidence.version_id.in_(versionIds)
            )
        )
        # 批 3b（0190）：catalog.published_index_run_id → document_index_run.id
        # 的 FK 是 **RESTRICT**。删 index_run 前必须先清所有指着待删 run 的
        # 指针（照上面 published_version_id 先清先例）——否则删 run 抛 FK 违规
        # 恒 500（Milvus 向量已销毁 ⇒ 半删除态）。指针引用的是 index_run.id，
        # 与 catalog.id 是独立序列 ⇒ 用**子查询**圈出待删 run 集合，不能拿
        # entity.id 直比（version_id 同款坑）。
        await session.execute(
            update(DocumentCatalog)
            .where(
                DocumentCatalog.published_index_run_id.in_(
                    select(DocumentIndexRun.id).where(
                        DocumentIndexRun.version_id.in_(versionIds)
                    )
                )
            )
            .values(published_index_run_id=None)
        )
        # 批 3a：向量索引批次行同样以 **RESTRICT FK** 挂 version/parse_run
        # （0188）。不先清 ⇒ 删 parse_run/version 抛 FK 违规恒 500（Milvus
        # 向量已销毁 ⇒ 半删除态）。与 catalog.id 是独立序列的坑同理：
        # version_id 必须 from 子查询 versionIds，不能拿 entity.id 直比。
        await session.execute(
            delete(DocumentIndexRun).where(
                DocumentIndexRun.version_id.in_(versionIds)
            )
        )
        await session.execute(
            delete(DocumentBlock).where(
                DocumentBlock.parse_run_id.in_(
                    select(DocumentParseRun.id).where(
                        DocumentParseRun.version_id.in_(versionIds)
                    )
                )
            )
        )
        await session.execute(
            delete(DocumentParseRun).where(
                DocumentParseRun.version_id.in_(versionIds)
            )
        )
        # 版本行连带删（含历史版本）。⚠️ MinIO 源对象**不动**：内容寻址全局共享，
        # 可能被其他文档引用（差距分析 #2 红线）。与 job 行同理，`document_version`
        # .catalog_id → `document_catalog`.id 的 FK 是 RESTRICT（无 ondelete），
        # 必须在 catalog delete 之前、同一事务内清掉，否则 500 半删除态。
        await session.execute(
            delete(DocumentVersion).where(
                DocumentVersion.catalog_id == entity.id
            )
        )
        await session.delete(entity)
        await session.commit()

    # -------------------------------------------------------------------------
    # DocumentEntityRelation
    # -------------------------------------------------------------------------

    async def listRelations(
        self,
        session: AsyncSession,
        *,
        document_id: str | None = None,
        entity_type: str | None = None,
        entity_key: str | None = None,
        limit: int = _DEFAULT_LIMIT,
        offset: int = 0,
    ) -> list[DocumentEntityRelation]:
        """按文档或实体查询关联记录。"""
        limit = min(limit, _MAX_LIMIT)
        stmt = select(DocumentEntityRelation).order_by(DocumentEntityRelation.id)
        if document_id is not None:
            stmt = stmt.where(DocumentEntityRelation.document_id == document_id)
        if entity_type is not None:
            stmt = stmt.where(DocumentEntityRelation.entity_type == entity_type)
        if entity_key is not None:
            stmt = stmt.where(DocumentEntityRelation.entity_key == entity_key)
        stmt = stmt.limit(limit).offset(offset)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def getRelation(
        self, session: AsyncSession, id: int
    ) -> DocumentEntityRelation:
        entity = await session.get(DocumentEntityRelation, id)
        if entity is None:
            raise NotFoundError(MSG_DOCUMENT_REL_NOT_FOUND.format(id=id))
        return entity

    async def createRelation(
        self,
        session: AsyncSession,
        dto: DocEntityRelationCreate,
    ) -> DocumentEntityRelation:
        """创建文档-实体关联；重复（document_id + entity + relation_type）抛 ConflictError。"""
        existing = await session.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == dto.document_id,
                DocumentEntityRelation.entity_type == dto.entity_type,
                DocumentEntityRelation.entity_key == dto.entity_key,
                DocumentEntityRelation.relation_type == dto.relation_type,
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise ConflictError(
                MSG_DOCUMENT_REL_EXISTS.format(
                    documentId=dto.document_id,
                    entityType=dto.entity_type,
                    entityKey=dto.entity_key,
                )
            )
        entity = DocumentEntityRelation(
            document_id=dto.document_id,
            entity_type=dto.entity_type,
            entity_key=dto.entity_key,
            relation_type=dto.relation_type,
        )
        session.add(entity)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            # **只有唯一冲突**才是「已存在」。其他约束（外键/CHECK）若也报
            # 「已存在」，会把真实原因藏起来（2026-11-22 实测：entity_type
            # 外键拦住 ONTOLOGY_CLASS，用户看到的是「关联已存在」）
            if _isUniqueViolation(exc):
                raise ConflictError(
                    MSG_DOCUMENT_REL_EXISTS.format(
                        documentId=dto.document_id,
                        entityType=dto.entity_type,
                        entityKey=dto.entity_key,
                    )
                ) from exc
            logger.exception(
                "创建文档关联失败（非唯一冲突）: doc=%s type=%s key=%s",
                dto.document_id,
                dto.entity_type,
                dto.entity_key,
            )
            raise ValidationError(MSG_DOCUMENT_REL_INVALID_TARGET) from exc
        await session.refresh(entity)
        return entity

    async def updateRelation(
        self,
        session: AsyncSession,
        id: int,
        dto: "DocEntityRelationUpdate",
        actor: CurrentUser | None = None,
    ) -> DocumentEntityRelation:
        """更新关联（部分字段）。

        改 ``entity_type`` / ``entity_key`` 等价于「换关联目标」——仍受唯一约束
        约束（改成已存在的组合 ⇒ 409，而不是静默产生重复行）。
        """
        entity = await self.getRelation(session, id)
        updates = dto.model_dump(exclude_unset=True, exclude_none=True)
        if not updates:
            return entity
        before = {
            "documentId": entity.document_id,
            "entityType": entity.entity_type,
            "entityKey": entity.entity_key,
            "relationType": str(entity.relation_type),
        }
        for key, value in updates.items():
            setattr(entity, key, value)
        # rollback 会把 ORM 实例**全部 expire**，之后读属性会触发同步懒加载 ⇒
        # async 上下文里爆 MissingGreenlet。冲突信息必须在回滚**之前**取好。
        conflictDocumentId = entity.document_id
        conflictEntityType = entity.entity_type
        conflictEntityKey = entity.entity_key
        try:
            # ⚠️ 审计写入会 flush ⇒ 唯一冲突可能在**这里**就抛出（早于 commit）。
            # 放在 try 内才能被翻译成 409，否则冒成 500（2026-11-22 实测）。
            await _audit.record(
                session,
                entity_type="document_entity_relation",
                entity_id=entity.id,
                action="UPDATE",
                actor=getattr(actor, "userId", "system") if actor else "system",
                actor_departments=tuple(getattr(actor, "departments", ()) or ())
                if actor
                else (),
                before=before,
                after={
                    "documentId": entity.document_id,
                    "entityType": entity.entity_type,
                    "entityKey": entity.entity_key,
                    "relationType": str(entity.relation_type),
                },
            )
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            if _isUniqueViolation(exc):
                raise ConflictError(
                    MSG_DOCUMENT_REL_EXISTS.format(
                        documentId=conflictDocumentId,
                        entityType=conflictEntityType,
                        entityKey=conflictEntityKey,
                    )
                ) from exc
            logger.exception("更新文档关联失败（非唯一冲突）: id=%s", id)
            raise ValidationError(MSG_DOCUMENT_REL_INVALID_TARGET) from exc
        await session.refresh(entity)
        return entity

    async def deleteRelation(
        self, session: AsyncSession, id: int
    ) -> None:
        """删除关联；不存在抛 NotFoundError。"""
        entity = await self.getRelation(session, id)
        await session.delete(entity)
        await session.commit()
