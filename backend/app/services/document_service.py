"""文档目录服务（Phase 5.1）。

DocumentCatalog + DocumentEntityRelation 的 CRUD。
document_id 业务唯一；storage_url / content_hash 可选（文件上传后续接入）。
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.contract_clause_models import ContractClauseCandidate
from app.domain.document_image_models import DocumentImageObject
from app.domain.document_pipeline_models import (
    DocumentBlock,
    DocumentEntityRelationCandidate,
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
from app.domain.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.domain.models import DocumentCatalog, DocumentEntityRelation
from app.domain.schemas import (
    DocEntityRelationCreate,
    DocEntityRelationUpdate,
    DocumentCreate,
    DocumentUpdate,
)
from app.services.audit_service import AuditService
from app.services.document_clearance import buildClearanceFilter
from app.services.knowledge.relation_validity import (
    RelationValidityWindow,
    intervalsOverlap,
    prepareRelationValidityWindow,
)
from app.services.messages_zh import (
    MSG_DOCUMENT_CONTENT_DUPLICATE,
    MSG_DOCUMENT_DELETE_FORBIDDEN,
    MSG_DOCUMENT_DUPLICATE,
    MSG_DOCUMENT_NOT_FOUND,
    MSG_DOCUMENT_REL_EXISTS,
    MSG_DOCUMENT_REL_INVALID_TARGET,
    MSG_DOCUMENT_REL_NOT_FOUND,
    MSG_DOCUMENT_REL_VALID_RANGE,
    MSG_DOCUMENT_REL_VALIDITY_OVERLAP,
    MSG_DRAFT_BLOCKS_DIRECT_WRITE,
)

logger = logging.getLogger(__name__)

if TYPE_CHECKING:  # pragma: no cover - 仅类型标注
    from app.services.knowledge.relation_access import RelationAccessScope

_audit = AuditService()

#: 与 ``app.dependencies.requireAdmin`` 同口径（B6 / V37）。
_ADMIN_ROLE = "admin"


def _requireAdminActor(actor: CurrentUser | None) -> None:
    """删除文档的服务层兜底授权（纵深防御，B6）。

    即使绕开 API 路由的 ``Depends(requireAdmin)`` 直接调 ``deleteDocument``，
    无身份（``actor=None``）或非 admin 也必须在任何副作用之前被拒绝。
    """
    if actor is None or _ADMIN_ROLE not in (getattr(actor, "roles", None) or ()):
        raise PermissionDeniedError(MSG_DOCUMENT_DELETE_FORBIDDEN)


async def _assertRelationDocumentVisible(
    session: AsyncSession,
    relation: DocumentEntityRelation,
    scope: RelationAccessScope | None,
) -> None:
    """写入口的文档可见性检查（``scope=None`` ⇒ 不检查，管理面内部调用不受影响）。

    ⚠️ 目的：任何登录用户都**不能**对**看不见的文档**新建 / 改 / 删关联
    （安全评审 H2：写面与读面必须同一口径）。
    """
    if scope is None:
        return
    from app.services.knowledge.relation_access import assertDocumentVisible

    await assertDocumentVisible(
        session, scope=scope, documentId=str(relation.document_id)
    )

_DEFAULT_LIMIT = 200
_MAX_LIMIT = 1000

#: v2 影子反查上限（对齐 ``milvus_client._MILVUS_QUERY_PAGE``；单个 document
#: 的 chunk 数远低于该值，单次 query 即可取全 run 清单）
_V2_SHADOW_QUERY_LIMIT = 16384

#: 删文档时清业务图孤儿（Contract 节点 + SIGNED 边）的开关（env 杀闸）。
#: 默认开 = 生产行为（文档没了，图里不能留着合同节点 = 悬空引用）。
#:
#: ⚠️ **调用时**读 env（不走 ``getSettings``）：``getSettings`` 是 ``lru_cache``，
#: 其 Settings 对象在测试 conftest 写 env **之前**就固化了 ⇒ 走 Settings 读不到
#: conftest 的覆盖值（实测：``KPI_SYNC_ENABLED=false`` 在设了
#: ``TEST_DATABASE_URL`` 时永远读不到）。照 ``chat_document_context._flagOn``
#: 的同款做法。
_GRAPH_CLEANUP_ENV = "DOCUMENT_GRAPH_CLEANUP_ENABLED"


def _graphCleanupEnabled() -> bool:
    """图侧清理开关（``DOCUMENT_GRAPH_CLEANUP_ENABLED``，默认开）。"""
    return os.environ.get(_GRAPH_CLEANUP_ENV, "1").strip().lower() not in {
        "0",
        "false",
        "no",
    }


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


async def _deleteGraphContracts(documentId: str) -> None:
    """删除该文档在 Neo4j 业务图的证据边与 Contract 锚点节点。

    图侧写路径复用既有实现（不新造客户端、不绕白名单）：

    - ``GraphRelationService.deleteEvidenceByDocument`` → 撤回该文档**全部版本**
      的 ``EVIDENCED_BY`` 边（逐边让事实 ``evidenceCount`` −1，归零删事实）⇒
      其他文档对同一事实的证据与事实节点本身保留（批 5a 多证据语义）；
    - ``GraphRelationService.deleteContractNodes`` → ``neo4j_client``
      ``deleteBusinessEntityNode``（label 走 ``BUSINESS_ENTITY_LABELS`` 白名单）。

    ‼️ **顺序是红线**：先撤证据、再删 Contract 锚点。Contract 节点用
    ``DETACH DELETE`` 删除，会连带清掉其上残余边；若先删锚点，证据边已随
    节点消失 ⇒ 事实计数永不回减、空事实无法回收（测试
    ``test_delete_document_withdraws_only_its_fact_evidence`` 锁定）。

    Contract 节点的 key / 证据边的 documentId == 文档业务编号 ⇒ 精确删除，
    不误删他人文档。文档私有 Clause 节点批 5a 起不再产生；批 5d 已删除遗留的
    ``deleteClauseNodes`` / ``listClauseNodes`` 原语。历史 Clause 节点**不会被自动重建
    为事实**；如需重新入图，必须重新走「候选复核 → ACCEPTED 发布」以生成
    事实节点与证据边（不存在 seedGraphRelations 之类的旁路重建）。

    Neo4j 驱动是同步 API ⇒ 用 ``asyncio.to_thread`` 包装，避免阻塞事件循环
    （照 graph_traversal_service 的同款约定）。

    **开关** ``DOCUMENT_GRAPH_CLEANUP_ENABLED``（默认开 = 生产行为）：
    关闭 ⇒ 完全不碰 Neo4j（直接返回）。

    ⚠️ 为什么读 ``os.environ`` 而不用 ``getSettings()``：**``getSettings`` 是
    ``lru_cache``**，其 Settings 对象在 ``app/tests/conftest.py`` 写 env **之前**
    就被固化（实测：``KPI_SYNC_ENABLED=false`` 在设了 ``TEST_DATABASE_URL`` 时
    永远读不到）。同理 Neo4j URI 隔离也靠 env + ``getSettings.cache_clear()``
    才生效 ⇒ 本开关必须**调用时**读 env 才可靠（照 chat_document_context 的
    ``_flagOn`` 同款做法）。

    ⚠️ **为什么需要这个开关**：unit/ 与 services/ 作用域没有 Neo4j 隔离夹具
    ⇒ 被测代码连的是 **app 侧配置**（``settings.neo4jUri`` 默认 =
    ``bolt://localhost:7687`` = 本机生产实例）。而 ``deleteDocument`` 现在会
    写图 ⇒ 不关就有「拿生产图谱当靶子删」的风险（2026-10-03 事故同款：
    夹具连测试实例、被测代码连生产）。integration/ 作用域用 per-test
    monkeypatch 打开（那里 app 侧 URI 已钉到测试实例，见 isolateNeo4jEnv）。

    失败由调用方兜住（warning 不阻塞 DB 删除）——本函数不吞异常。
    """
    if not _graphCleanupEnabled():
        logger.debug(
            "图侧清理开关关闭，跳过 Neo4j Contract 节点清理（document_id=%s）",
            documentId,
        )
        return

    from app.services.graph_relation_service import GraphRelationService

    service = GraphRelationService()
    # 顺序红线：证据边必须先于 Contract 锚点删除（见 docstring）。
    await asyncio.to_thread(service.deleteEvidenceByDocument, documentId)
    await asyncio.to_thread(service.deleteContractNodes, documentId)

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


# ---------------------------------------------------------------------------
# 关联有效期窗口（0225 写入口 · V1.4 关系有效期缺口）
# ---------------------------------------------------------------------------


def _prepareRelationWindow(
    *, validFrom: datetime | None, validTo: datetime | None
) -> RelationValidityWindow:
    """写入口的窗口归一 + 自洽校验（口径唯一定义在 ``knowledge.relation_validity``）。

    不自洽 ⇒ 抛 `ValidationError`（422）⇒ **先校验后写入**，
    错误可定位（不会变成 DB CHECK 报出来的 500 / 错位文案）。
    """
    window = prepareRelationValidityWindow(validFrom=validFrom, validTo=validTo)
    if not window.isValid:
        raise ValidationError(window.reason or MSG_DOCUMENT_REL_VALID_RANGE)
    return window


def _relationSnapshot(entity: DocumentEntityRelation) -> dict[str, Any]:
    """关联行的 JSON 安全快照（审计 before/after 用；datetime ⇒ ISO 串）。

    ``valid_from`` / ``valid_to`` **必带** ⇒ 有效期窗口的每一次变更都在
    审计里留痕（改前 / 改后）。
    """
    return {
        "documentId": entity.document_id,
        "entityType": entity.entity_type,
        "entityKey": entity.entity_key,
        "relationType": str(entity.relation_type),
        "validFrom": entity.valid_from.isoformat() if entity.valid_from else None,
        "validTo": entity.valid_to.isoformat() if entity.valid_to else None,
    }


async def _assertNoRelationWindowOverlap(
    session: AsyncSession,
    *,
    documentId: str,
    entityType: str,
    entityKey: str,
    relationType: Any,
    validFrom: datetime | None,
    validTo: datetime | None,
    excludeId: int | None = None,
) -> None:
    """**同一关系的区间冲突拒绝**（V1.5 INT-02）。

    0226 起 ``document_entity_relation`` 允许同一 (文档, 实体, 关系类型) 并存
    **多个不重叠**的有效期区间 ⇒ 「区间重叠」必须由写入口**显式**拒绝，
    不能靠唯一索引兜底（唯一索引只能挡「完全重复」）。

    ⚠️ **半开区间的「相接」不算冲突**：``[t1,t2)`` 与 ``[t2,t3)`` 是同一关系的
    两段**接续**有效期 ⇒ 允许共存（口径见 ``relation_validity``）。
    """
    statement = select(DocumentEntityRelation).where(
        DocumentEntityRelation.document_id == documentId,
        DocumentEntityRelation.entity_type == entityType,
        DocumentEntityRelation.entity_key == entityKey,
        DocumentEntityRelation.relation_type == relationType,
    )
    if excludeId is not None:
        statement = statement.where(DocumentEntityRelation.id != excludeId)
    siblings = (await session.execute(statement)).scalars().all()
    for sibling in siblings:
        if not intervalsOverlap(
            leftFrom=validFrom,
            leftTo=validTo,
            rightFrom=sibling.valid_from,
            rightTo=sibling.valid_to,
        ):
            continue
        bothUnbounded = (
            sibling.valid_from is None
            and sibling.valid_to is None
            and validFrom is None
            and validTo is None
        )
        if bothUnbounded:
            # 经典的「重复关联」⇒ 沿用既有文案（既有行为不变）。
            raise ConflictError(
                MSG_DOCUMENT_REL_EXISTS.format(
                    documentId=documentId,
                    entityType=entityType,
                    entityKey=entityKey,
                ),
                details={
                    "code": "RELATION_EXISTS",
                    "documentId": documentId,
                    "entityType": entityType,
                    "entityKey": entityKey,
                },
            )
        raise ConflictError(
            MSG_DOCUMENT_REL_VALIDITY_OVERLAP.format(
                documentId=documentId,
                entityType=entityType,
                entityKey=entityKey,
                existingFrom=(
                    sibling.valid_from.isoformat() if sibling.valid_from else "（无起点）"
                ),
                existingTo=(
                    sibling.valid_to.isoformat() if sibling.valid_to else "（长期有效）"
                ),
                newFrom=validFrom.isoformat() if validFrom else "（无起点）",
                newTo=validTo.isoformat() if validTo else "（长期有效）",
            ),
            details={
                "code": "RELATION_VALIDITY_OVERLAP",
                "documentId": documentId,
                "entityType": entityType,
                "entityKey": entityKey,
            },
        )


async def assertNoOpenRelationDraft(
    session: AsyncSession,
    *,
    documentId: str,
    entityType: str,
    entityKey: str,
    relationType: Any,
) -> None:
    """**旧写入口不得绕行草稿**（按**三元组身份**匹配，不按行 id）。

    新建关联时目标行还不存在 ⇒ 没有 id 可比 ⇒ 草稿项用
    ``payload.documentId/entityType/entityKey/relationType`` 记录**身份**，
    这里按身份匹配（未发布状态的草稿 ⇒ 409）。
    """
    from app.domain.knowledge_draft_models import KnowledgeDraftChange
    # 局部 import：`draft_change_service` 会拉入 semantic_* 一堆模块；本文件在
    # conftest 收集前 import 闭包里 ⇒ 顶层 import 会把它们全拖进闭包（触发
    # `test_ci_conftest_chain` 的 import 期钩子守卫）⇒ 只在调用时导入。
    from app.services.knowledge.draft_change_service import KIND_DOCUMENT_RELATION

    rows = (
        await session.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.target_kind == KIND_DOCUMENT_RELATION,
                KnowledgeDraftChange.status.in_(
                    ("DRAFT", "APPROVED", "PUBLISHING")
                ),
            )
        )
    ).scalars().all()
    for row in rows:
        payload = row.payload or {}
        if (
            payload.get("documentId") == documentId
            and payload.get("entityType") == entityType
            and payload.get("entityKey") == entityKey
            and str(payload.get("relationType")) == str(relationType)
        ):
            raise ConflictError(
                MSG_DRAFT_BLOCKS_DIRECT_WRITE.format(
                    kind=KIND_DOCUMENT_RELATION,
                    targetId=row.target_id if row.target_id is not None else "-",
                    draftKey=row.draft_key,
                ),
                details={
                    "code": "DRAFT_BLOCKS_DIRECT_WRITE",
                    "draftKey": row.draft_key,
                    "targetKind": KIND_DOCUMENT_RELATION,
                },
            )


def _relationWindowUpdates(
    dto: DocEntityRelationUpdate, entity: DocumentEntityRelation
) -> dict[str, datetime | None]:
    """更新 DTO → 有效期窗口增量（区分「没传」与「显式传 null」）。

    - 「没传」⇒ 不动窗口（键不出现 ⇒ 保持现值）；
    - 「显式传 ``null``**」⇒ 清空该端（= 退回无期限约束 = 恒有效）；
    - 校验按**改后**的完整窗口（只改一端时取另一端的现值）⇒ 422 可定位。
    """
    fields = set(dto.model_fields_set)
    if not fields & {"valid_from", "valid_to"}:
        return {}
    newFrom = dto.valid_from if "valid_from" in fields else entity.valid_from
    newTo = dto.valid_to if "valid_to" in fields else entity.valid_to
    window = _prepareRelationWindow(validFrom=newFrom, validTo=newTo)
    updates: dict[str, datetime | None] = {}
    if "valid_from" in fields:
        updates["valid_from"] = window.validFrom
    if "valid_to" in fields:
        updates["valid_to"] = window.validTo
    return updates


def _relationIntegrityError(exc: IntegrityError, dto: DocEntityRelationCreate) -> Exception:
    """把 DB IntegrityError 翻译成领域异常（唯一冲突 ⇒ 409；其它 ⇒ 422 + 日志）。"""
    if _isUniqueViolation(exc):
        return ConflictError(
            MSG_DOCUMENT_REL_EXISTS.format(
                documentId=dto.document_id,
                entityType=dto.entity_type,
                entityKey=dto.entity_key,
            )
        )
    logger.exception(
        "创建文档关联失败（非唯一冲突）: doc=%s type=%s key=%s",
        dto.document_id,
        dto.entity_type,
        dto.entity_key,
    )
    return ValidationError(MSG_DOCUMENT_REL_INVALID_TARGET)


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
        """删除文档：DB 行 + 关联（CASCADE）**+ Milvus 向量 chunk（v1 + v2 影子）**
        **+ 文档-实体关联行 + Neo4j 业务图孤儿 + 抽取候选行（批 4a）**。

        **授权（B6 / V37）**：仅 admin（路由层 ``requireAdmin`` + 服务层
        ``_requireAdminActor`` 兜底），并以调用方身份过密级闸
        （``getDocument(..., user=actor)``）——授权判定在任何副作用之前完成；
        被拒时原件、向量/图索引与元数据均不变。

        ⚠️ 向量必须一起删：只删 DB 行会让已删除文档的 chunk 继续被 RAG 检索到
        （知识泄漏 + 检索结果指向不存在的文档）。Milvus 不可用时**不阻断删除**
        （元数据是权威），但会记 ERROR 日志与审计标记 `vectorsDeleteFailed`。
        v2 影子按该文档全部 index_run 清（含 DB 无行的哨兵 run，批 3b Task 6）。

        ⚠️ 图侧孤儿同清（批 4a Task 1，既有缺陷修复）：删文档后图里若还留着
        该文档的 Contract 节点（key=document_id）与其 SIGNED 边，检索/推理会
        引用到已不存在的合同。Neo4j 不可用时**不阻断删除**（与 Milvus 同款
        影子侧失败语义：影子失败不毁主流程），记 warning + 审计标记
        `graphDeleteFailed`。
        """
        _requireAdminActor(actor)
        entity = await self.getDocument(session, id, user=actor)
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
        # 批 4a Task 1：图侧孤儿清理。与 Milvus 同款语义 —— **先清影子侧**：
        # 若后续 DB 删除失败，落差是「元数据在、图节点没了」（可重放
        # seedGraphRelations 重建），反之则是「元数据没了、图里还有合同」
        # （孤儿不可自动回收）。Neo4j 失败只 warning，不阻塞 DB 删除。
        graphDeleteFailed = False
        try:
            await _deleteGraphContracts(entity.document_id)
        except Exception:  # noqa: BLE001 - 图库不可用不阻断元数据删除
            graphDeleteFailed = True
            logger.warning(
                "删除文档时清理 Neo4j 业务图节点失败（document_id=%s，图谱可能残留孤儿节点）",
                entity.document_id,
                exc_info=True,
            )
        # 批 5b T5：解析产物对象回收（MinIO `documents/{catalog}/{version}/{run}/`）。
        # 与 Milvus / Neo4j 同款影子侧语义：失败只 warning + 审计标记
        # `_artifactsDeleteFailed`，**不阻塞** DB 删除（产物可按需重建，CLI rebuild）。
        artifactsDeleteFailed = False
        try:
            from app.infrastructure import database as dbModule
            from app.services.document_artifact_cleanup import deleteParseArtifacts

            await deleteParseArtifacts(
                dbModule.getSessionFactory(), catalogId=entity.id
            )
        except Exception:  # noqa: BLE001 - 对象存储不可用不阻断元数据删除
            artifactsDeleteFailed = True
            logger.warning(
                "删除文档时回收解析产物失败（document_id=%s，MinIO 可能残留产物）",
                entity.document_id,
                exc_info=True,
            )
        await _audit.record(
            session,
            entity_type="document_catalog",
            entity_id=entity.id,
            action="DELETE",
            actor=actor.userId,
            actor_departments=actor.departments,
            before=(
                {
                    **before_state,
                    **({"_vectorsDeleteFailed": True} if vectorsDeleteFailed else {}),
                    **({"_graphDeleteFailed": True} if graphDeleteFailed else {}),
                    **(
                        {"_artifactsDeleteFailed": True}
                        if artifactsDeleteFailed
                        else {}
                    ),
                }
            ),
            # DELETE 审计契约要求 after=None（test_document_audit 钉住）；
            # 向量/图谱/产物清理失败标记挂在 before 的 `_vectorsDeleteFailed` /
            # `_graphDeleteFailed` / `_artifactsDeleteFailed` 上，不破坏契约。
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
        # 批 4a Task 1：清文档-实体关联行（既有缺陷）。⚠️
        # `document_entity_relation.document_id` 存的是**业务编号**（DOC-xxx，
        # String(50)）—— 不是 `document_catalog.id`（自增 PK）⇒ 必须用
        # `entity.document_id` 比，拿 catalog.id 比会一行都删不掉。
        # 该表 0164 已去掉 entity_type 外键、无 FK 级联 ⇒ 删 catalog 不会带走
        # 关联行 ⇒ 不显式清就留下「文档已删、关联行还在」的孤儿（后续证据节点
        # 会按关联行反查文档 ⇒ 指向不存在的文档）。位置在版本行删除**之前**
        # （与既有删除序一致：子表先于父表）。
        await session.execute(
            delete(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == entity.document_id
            )
        )
        # P1-05 T01/T03：同批清**待复核候选队列**。⚠️
        # `document_entity_relation_candidate` 同样无 FK 到 `document_catalog`
        # （迁移 0200 建表时零外键）⇒ 删 catalog 不会带走候选行 ⇒ 不显式清
        # 就留下「文档已删、候选还在」的孤儿；而复核入口
        # （`reviewRelationCandidate` → `createRelation`）**不校验文档是否存在**
        # ⇒ 这条孤儿候选被复核通过后，会为**已不存在的文档**写出一条生效关联
        # （运行态出现指向空文档的关联）。位置紧随生效关联删除（同一事务）。
        await session.execute(
            delete(DocumentEntityRelationCandidate).where(
                DocumentEntityRelationCandidate.document_id == entity.document_id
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
        # 批 4b（0193）：图片对象表以 **RESTRICT FK** 挂 version/parse_run。
        # 不先清 ⇒ 删 parse_run/version 抛 FK 违规恒 500（Milvus 向量已销毁 ⇒
        # 半删除态）。⚠️ `version_id` 与 `catalog.id` 是不同序列 ⇒ 用
        # versionIds 子查询圈出待删版本，不能拿 entity.id 直比（0177/0188 同款坑）。
        await session.execute(
            delete(DocumentImageObject).where(
                DocumentImageObject.version_id.in_(versionIds)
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
        # 批 4a（0192）：抽取候选表以 **RESTRICT FK** 同时挂 catalog/version
        # （证据链不悬空）。不先清 ⇒ 删 version 行抛 FK 违规恒 500（Milvus
        # 向量已销毁 ⇒ 半删除态）。按 **catalog_id** 删最稳：两把 FK 都是
        # RESTRICT，且 catalog.id 直接可得（versionIds 是子查询；同 0177/0188
        # 的「version_id 与 catalog.id 是不同序列」坑，勿拿 entity.id 比 version_id）。
        await session.execute(
            delete(ContractClauseCandidate).where(
                ContractClauseCandidate.catalog_id == entity.id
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
        scope: RelationAccessScope | None = None,
    ) -> list[DocumentEntityRelation]:
        """按文档或实体查询关联记录。

        ⚠️ P1-05 T07：给了 ``scope`` ⇒ 走**授权关联查询**
        （对象权限 ∩ 文档权限），过滤发生在分页**之前** ⇒ 受限用户既看不到
        隐藏名称，也看不到隐藏**数量**。``scope=None`` ⇒ 原始读法（内部
        清理 / 管理面调用方仍用得到）。
        """
        limit = min(limit, _MAX_LIMIT)
        if scope is not None:
            from app.services.knowledge.relation_access import listAuthorizedRelations

            return list(
                await listAuthorizedRelations(
                    session,
                    scope=scope,
                    documentIds=None if document_id is None else (document_id,),
                    entityType=entity_type,
                    entityKey=entity_key,
                    limit=limit,
                    offset=offset,
                )
            )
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
        self,
        session: AsyncSession,
        id: int,
        scope: RelationAccessScope | None = None,
    ) -> DocumentEntityRelation:
        """按 id 取关联。

        ⚠️ 给了 ``scope`` ⇒ 走**授权关联查询**的口径（文档存在 + AI 上下文
        双闸 + 密级 + 可见业务对象码）⇒ 不在授权范围内的行按
        **404**（不是 403）返回 ⇒ **不确认该行是否存在**。
        """
        entity = await session.get(DocumentEntityRelation, id)
        if entity is None:
            raise NotFoundError(MSG_DOCUMENT_REL_NOT_FOUND.format(id=id))
        if scope is not None:
            from app.services.knowledge.relation_access import relationIsVisible

            if not await relationIsVisible(session, scope=scope, relationId=id):
                raise NotFoundError(MSG_DOCUMENT_REL_NOT_FOUND.format(id=id))
        return entity

    async def createRelation(
        self,
        session: AsyncSession,
        dto: DocEntityRelationCreate,
        scope: RelationAccessScope | None = None,
        actor: CurrentUser | None = None,
    ) -> DocumentEntityRelation:
        """创建文档-实体关联；重复（document_id + entity + relation_type）抛 ConflictError。

        ⚠️ P1-05 T03「统一服务端状态检查」：**同三元组仍有待复核（PENDING）
        候选时拒绝写入**（409）。此前人工维护入口可以绕过复核直接写生效表
        ⇒ 未审项对普通查询生效。复核入口（`reviewRelationCandidate`）在写
        生效表**之前**已把候选 CAS 成 ACCEPTED ⇒ 不受本守卫影响（幂等）。

        **有效期窗口（0225 写入口）**：`dto.valid_from` / `dto.valid_to` **可选**；
        不传 ⇒ 两列皆空 = 无期限约束 = 恒有效（= 既有行为，存量行零改写）；
        传了 ⇒ 写前按 DB CHECK 同口径校验（终点必须晚于起点 ⇒ 422）。
        """
        from app.services.knowledge.relation_access import assertNoPendingCandidate

        # V1.5 INT-02：**旧写入口不得绕行草稿**（同一三元组已有未发布草稿 ⇒ 409）。
        await assertNoOpenRelationDraft(
            session,
            documentId=dto.document_id,
            entityType=dto.entity_type,
            entityKey=dto.entity_key,
            relationType=dto.relation_type,
        )
        await _assertRelationDocumentVisible(
            session,
            DocumentEntityRelation(
                document_id=dto.document_id,
                entity_type=dto.entity_type,
                entity_key=dto.entity_key,
                relation_type=dto.relation_type,
            ),
            scope,
        )
        await assertNoPendingCandidate(
            session,
            documentId=dto.document_id,
            entityType=dto.entity_type,
            entityKey=dto.entity_key,
            relationType=dto.relation_type,
        )
        # ⚠️ **0226 起不再用「同三元组已存在」直接拒**：同一 (文档, 实体, 类型)
        # 现在**允许**并存多个**不重叠**的有效期区间 ⇒ 判据改为「新区间与既有
        # 区间是否重叠」（见 ``_assertNoRelationWindowOverlap``）。
        # 无期限（= 恒有效）的重复创建仍然 409（既有行为不变）。
        window = _prepareRelationWindow(
            validFrom=dto.valid_from, validTo=dto.valid_to
        )
        # V1.5 INT-02：同一关系的**区间冲突拒绝**（0226 起允许同一三元组并存
        # 多个不重叠区间 ⇒ 冲突必须由写入口显式拒绝，而不是靠唯一索引兜底）。
        await _assertNoRelationWindowOverlap(
            session,
            documentId=dto.document_id,
            entityType=dto.entity_type,
            entityKey=dto.entity_key,
            relationType=dto.relation_type,
            validFrom=window.validFrom,
            validTo=window.validTo,
        )
        entity = DocumentEntityRelation(
            document_id=dto.document_id,
            entity_type=dto.entity_type,
            entity_key=dto.entity_key,
            relation_type=dto.relation_type,
            valid_from=window.validFrom,
            valid_to=window.validTo,
        )
        session.add(entity)
        try:
            await session.flush()
        except IntegrityError as exc:
            await session.rollback()
            # **只有唯一冲突**才是「已存在」。其他约束（外键/CHECK）若也报
            # 「已存在」，会把真实原因藏起来（2026-11-22 实测：entity_type
            # 外键拦住 ONTOLOGY_CLASS，用户看到的是「关联已存在」）
            raise _relationIntegrityError(exc, dto) from exc
        await self._recordRelationWindowAudit(
            session, entity=entity, window=window, actor=actor
        )
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise _relationIntegrityError(exc, dto) from exc
        await session.refresh(entity)
        return entity

    async def _recordRelationWindowAudit(
        self,
        session: AsyncSession,
        *,
        entity: DocumentEntityRelation,
        window: RelationValidityWindow,
        actor: CurrentUser | None,
    ) -> None:
        """**带有效期窗口**建关联 ⇒ 留痕（复用既有 AuditService，不新建审计体系）。

        ⚠️ 只在**带窗口**时留痕：普通关联创建**零审计**是 C02 固化的现状
        （``test_v14_c02_review_paths_audit``）⇒ 不动既有行为；而「给一条
        关联设了期限」是治理事实（谁、何时、哪个窗口）⇒ 必须可追溯。
        审计与业务写入**同一事务**（``AuditService.record`` 不自行 commit）。
        """
        if window.isUnbounded:
            return
        await _audit.record(
            session,
            entity_type="document_entity_relation",
            entity_id=entity.id,
            action="CREATE",
            actor=getattr(actor, "userId", "system") if actor else "system",
            actor_departments=tuple(getattr(actor, "departments", ()) or ())
            if actor
            else (),
            after=_relationSnapshot(entity),
        )

    async def updateRelation(
        self,
        session: AsyncSession,
        id: int,
        dto: DocEntityRelationUpdate,
        actor: CurrentUser | None = None,
        scope: RelationAccessScope | None = None,
    ) -> DocumentEntityRelation:
        """更新关联（部分字段）。

        改 ``entity_type`` / ``entity_key`` 等价于「换关联目标」——仍受唯一约束
        约束（改成已存在的组合 ⇒ 409，而不是静默产生重复行）。

        **有效期窗口（0225 写入口）**：`valid_from` / `valid_to` 可选；
        - **不传** ⇒ 不动窗口；
        - **显式传 ``null``** ⇒ 清空该端（窗口退回「无期限约束」= 恒有效）；
        - 只改一端时按**改后**的完整窗口校验（终点必须晚于起点 ⇒ 422）。
        """
        entity = await self.getRelation(session, id, scope=scope)
        await _assertRelationDocumentVisible(session, entity, scope)
        # V1.5 INT-02：**旧写入口不得绕行草稿**（局部 import，见 assertNoOpenRelationDraft）。
        from app.services.knowledge.draft_change_service import (
            KIND_DOCUMENT_RELATION,
            assertNoOpenDraft,
        )

        await assertNoOpenDraft(
            session, kind=KIND_DOCUMENT_RELATION, targetId=id
        )
        updates = dto.model_dump(
            exclude_unset=True,
            exclude_none=True,
            # 窗口单独处理（要归一 + 支持「显式 null」），不走通用字段路径。
            exclude={"valid_from", "valid_to"},
        )
        windowUpdates = _relationWindowUpdates(dto, entity)
        if not updates and not windowUpdates:
            return entity
        # 区间冲突复核：按**改后**的身份与窗口判（改了 entity_key 也可能撞上
        # 别人的区间 ⇒ 不能只在改窗口时才查）。
        await _assertNoRelationWindowOverlap(
            session,
            documentId=updates.get("document_id", entity.document_id),
            entityType=updates.get("entity_type", entity.entity_type),
            entityKey=updates.get("entity_key", entity.entity_key),
            relationType=updates.get("relation_type", entity.relation_type),
            validFrom=windowUpdates.get("valid_from", entity.valid_from),
            validTo=windowUpdates.get("valid_to", entity.valid_to),
            excludeId=entity.id,
        )
        before = _relationSnapshot(entity)
        for key, value in updates.items():
            setattr(entity, key, value)
        for key, value in windowUpdates.items():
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
                after=_relationSnapshot(entity),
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
        self,
        session: AsyncSession,
        id: int,
        scope: RelationAccessScope | None = None,
    ) -> None:
        """删除关联；不存在（或不在授权范围内）抛 NotFoundError。

        ⚠️ 给了 ``scope`` ⇒ 目标文档必须对调用方**可见** ⇒ 否则任何登录用户
        都能删掉别人文档的关联（安全评审 H2）。
        """
        entity = await self.getRelation(session, id, scope=scope)
        await _assertRelationDocumentVisible(session, entity, scope)
        # V1.5 INT-02：**旧写入口不得绕行草稿**（局部 import，见 assertNoOpenRelationDraft）。
        from app.services.knowledge.draft_change_service import (
            KIND_DOCUMENT_RELATION,
            assertNoOpenDraft,
        )

        await assertNoOpenDraft(
            session, kind=KIND_DOCUMENT_RELATION, targetId=id
        )
        await session.delete(entity)
        await session.commit()
