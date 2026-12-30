"""M2-3 采购文档检索（设计稿 §8.3 `POST /procurement/knowledge/documents/search`）。

**复用既有检索与密级闸**：`RagService.searchDocuments`（Milvus chunk 检索 +
Task 4.3 密级过滤经 user 透传 + catalog 回填）；本模块只做**编排放大**：

1. 取回 chunks 后按 catalog 全行核验：**无 catalog 行 ⇒ 丢弃**（密级/有效期
   无法核验 ⇒ fail-closed，对齐「检索不返回未完成版本」）；非 ACTIVE 丢弃；
2. 过滤：documentTypes（catalog 类型）/ entityKeys（`TYPE:KEY` 形式，命中
   `document_entity_relation` 任一即保留）/ effectiveAt（生效期未知=保留）；
   **V1.5.2 INT-01**：关联自身有效期按请求业务时点 ``validityAt`` 判定 ——
   `relationsByDoc` 取数时即带 ``validityAt`` ⇒ 过期 / 尚未生效的关联**同时**
   不参与 ``entityKeys`` 过滤与证据的 ``related_entities`` 回填；``None`` ⇒
   保持旧行为（不启用有效期过滤）；
3. **M2-1 契约回填**：`security.level`（catalog 密级）/ `sourceRef.documentId` /
   `validAt`（catalog 生效日）/ `confidence`（1 - distance）；
   **C03（O-5/O-10）**：`ref` 页级优先（命中带页码 ⇒ `DOC#p{page}`，未知 ⇒
   文档级），`sourceRef` 回填 `page`/`chunkId` + 版本维度
   `versionId`/`parseRunId`/`blockIds`（v1 保持 `None`/`()` = 版本未知）；
   空文本命中（解析失败 / 空文档）直接剔除；
4. **provenance**：`source=LIVE`——文档不在本体发布面，但 `catalog.version`
   持久可溯（与治理表「原地 UPDATE 无版本可引」不同，引用可信）。

已知限制（登记）：Milvus 侧不支持按文档类型/实体过滤 ⇒ 先按 topK 取回后
内存过滤，过滤后条数可能少于 topK（先取后滤的固有形态）。
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DocumentStatus
from app.domain.knowledge_schemas import (
    KNOWLEDGE_CHANNEL_RAG,
    KNOWLEDGE_SOURCE_LIVE,
    KnowledgeEntityHintRead,
    KnowledgeEvidenceRead,
    KnowledgeEvidenceSecurity,
    KnowledgeEvidenceSourceRef,
)
from app.domain.models import DocumentCatalog
from app.services.citation_anchor import (
    normalizeBlockIds,
    normalizePageNumber,
    normalizeParseRunId,
    normalizeVersionId,
)
from app.services.rag_service import RagService

logger = logging.getLogger(__name__)

#: chunk 文本进 snippet 的上限（对齐 RAG 路的 MAX_SNIPPET_LENGTH 口径）。
MAX_SNIPPET_LENGTH = 300

#: 页级引用锚点的分隔符（与题库 ``citation_locator`` / ``DOC#p1`` 口径一致）。
PAGE_ANCHOR_SEPARATOR = "#p"


def _enumValue(value: object) -> str:
    """枚举/字符串统一取值。

    ⚠️ **DB 行返回的是纯 str**（SQLAlchemy String 列不还原 Enum），而单测里
    手工构造的 ORM 对象常带 Enum ⇒ 直接 `.value` 在真实链路上必炸
    （2026-11-21 实测：documents/search 500 `'str' object has no attribute 'value'`）。
    """
    inner = getattr(value, "value", value)
    return str(inner)


def _clip(text: str) -> str:
    return text if len(text) <= MAX_SNIPPET_LENGTH else text[:MAX_SNIPPET_LENGTH] + "…"


def _anchorRef(documentId: str, page: int | None) -> str:
    """引用锚点（**页级**优先；页码未知 ⇒ 文档级，不猜页）。

    口径与题库 ``citation_locator`` 一致（``DOC-EVAL-001#p1``）：
    有页码 ⇒ ``{documentId}#p{page}``；无页码（v1 哨兵 ``-1`` / 缺失）⇒
    仅 ``{documentId}``（明确是文档级，而非编一个页码）。
    """
    if page is None:
        return documentId
    return f"{documentId}{PAGE_ANCHOR_SEPARATOR}{page}"


def _chunkIdOf(hit: dict[str, Any]) -> str | None:
    """命中行里的 chunk id（空串/非字符串 ⇒ ``None``）。"""
    value = hit.get("chunk_id")
    if not isinstance(value, str):
        return None
    trimmed = value.strip()
    return trimmed or None


def _snippetOf(hit: dict[str, Any]) -> str | None:
    """空文本（解析失败 / 空文档）⇒ ``None``，**不**产出空串假证据。"""
    text = hit.get("chunk_text")
    if not isinstance(text, str) or not text.strip():
        return None
    return _clip(text)


def _narrowByEntityType(
    relationsByDoc: dict[str, set[tuple[str, str]]],
    scope: Any,
) -> dict[str, set[tuple[str, str]]]:
    """按授权口径收窄关联集合（**纯函数**）。

    判定口径来自 ``relation_access.RelationAccessScope``（**查注册表**）⇒
    不再依赖写死的实体类型枚举（安全评审 H1：``business_object.code`` 可
    运行时创建 ⇒ 写死枚举会让枚举外的业务对象类型**无条件放行**）。
    """
    narrowed: dict[str, set[tuple[str, str]]] = {}
    for documentId, pairs in relationsByDoc.items():
        kept = {
            (entityType, entityKey)
            for entityType, entityKey in pairs
            if scope.allowsEntityType(entityType)
        }
        if kept:
            narrowed[documentId] = kept
    return narrowed


async def _resolveAccessScope(
    session: AsyncSession,
    user: Any,
    explicit: Sequence[str] | None,
) -> Any:
    """解析授权口径（``relation_access.RelationAccessScope``）。

    - ``explicit`` 给定 ⇒ 调用方已有可见业务对象码集合 ⇒ 按它构造口径；
    - 否则按调用方身份推导（``deriveRelationAccessScope``）；
    - **推导失败 ⇒ fail-closed**（构造一个「什么都不可见」的口径）——
      「接口失败不扩大范围」。

    Returns:
        `RelationAccessScope`；``None`` ⇒ 不收窄（admin / 口径不可判定，
        见 L-P105-1）。
    """
    from app.services.knowledge.relation_access import (
        RelationAccessScope,
        deriveRelationAccessScope,
    )

    if explicit is not None:
        codes = frozenset(str(code) for code in explicit)
        return RelationAccessScope(
            visibleEntityTypes=codes,
            maxSecurityLevel="L3",
            isAdmin=False,
            registryLoaded=True,
            registryEntityTypes=codes,
        )
    try:
        scope = await deriveRelationAccessScope(session, user)
    except Exception:  # noqa: BLE001 —— 权限推导失败不得扩大范围
        logger.warning("文档检索：可见业务对象推导失败 ⇒ fail-closed 收窄", exc_info=True)
        return RelationAccessScope(
            visibleEntityTypes=frozenset(),
            maxSecurityLevel="L1",
            isAdmin=False,
            registryLoaded=True,
            registryEntityTypes=frozenset(),
        )
    if scope.isAdmin or not scope.registryLoaded:
        return None
    return scope


def filterDocumentHits(
    hits: list[dict[str, Any]],
    catalogById: dict[str, DocumentCatalog],
    relationsByDoc: dict[str, set[tuple[str, str]]],
    *,
    documentTypes: list[str] | None,
    entityKeys: list[str] | None,
    effectiveAt: date | None,
) -> list[dict[str, Any]]:
    """编排放大过滤（纯函数，返回新列表）：见模块 docstring。"""
    requestedTypes = {t.upper() for t in (documentTypes or []) if t}
    requestedEntities = {
        tuple(part.strip().upper() for part in ek.split(":", 1))
        for ek in (entityKeys or [])
        if ek and ":" in ek
    }
    kept: list[dict[str, Any]] = []
    for hit in hits:
        catalog = catalogById.get(hit.get("document_id") or "")
        if catalog is None:
            continue  # fail-closed：密级/有效期无法核验
        if catalog.status != DocumentStatus.ACTIVE:
            continue  # 过期/归档版本不返回
        # 空文本/解析失败 ⇒ 无可用正文 ⇒ 不产出证据/引用
        # （仅对**显式空文本**判定：缺键的极简替身保持旧行为，不误杀）
        if "chunk_text" in hit and not str(hit.get("chunk_text") or "").strip():
            continue
        if requestedTypes and _enumValue(catalog.document_type).upper() not in requestedTypes:
            continue
        if requestedEntities:
            rels = relationsByDoc.get(catalog.document_id, set())
            if not (rels & requestedEntities):
                continue
        if (
            effectiveAt is not None
            and catalog.effective_date is not None
            and catalog.effective_date > effectiveAt
        ):
            continue  # 未来生效 ⇒ 剔除；生效期未知 ⇒ 保留（无法判定不误杀）
        kept.append(hit)
    return kept


def buildDocumentEvidence(
    hit: dict[str, Any],
    catalog: DocumentCatalog,
    relatedEntities: tuple[tuple[str, str], ...] = (),
) -> KnowledgeEvidenceRead:
    """chunk 命中 + catalog 全行 → M2-1 契约证据（security/sourceRef/validAt 回填）。

    C03 引用/版本契约：
    - ``ref`` **页级优先**（命中带 ``page_number`` ⇒ ``DOC#p{page}``；哨兵
      ``-1`` / 缺失 ⇒ 文档级 ``DOC``，不猜页）；
    - ``sourceRef`` 回填 ``page`` / ``chunkId``（I2-B 既有字段）+ 版本维度
      ``versionId`` / ``parseRunId`` / ``blockIds``（v2 检索带版本时；v1 保持
      ``None``/``()`` = 版本未知，**不回落最新版**）；
    - 空文本 ⇒ ``snippet=None``（不产出空串假正文）。
    """
    distance = hit.get("distance")
    confidence = (
        round(max(0.0, min(1.0, 1.0 - float(distance))), 4)
        if isinstance(distance, (int, float))
        else None
    )
    validAt = (
        datetime(catalog.effective_date.year, catalog.effective_date.month,
                 catalog.effective_date.day)
        if catalog.effective_date is not None
        else None
    )
    page = normalizePageNumber(hit.get("page_number"))
    return KnowledgeEvidenceRead(
        channel=KNOWLEDGE_CHANNEL_RAG,
        kind="DOCUMENT",
        ref=_anchorRef(catalog.document_id, page),
        title=catalog.document_name,
        snippet=_snippetOf(hit),
        release_id=None,
        release_version=None,
        source=KNOWLEDGE_SOURCE_LIVE,
        confidence=confidence,
        valid_at=validAt,
        security=KnowledgeEvidenceSecurity(
            level=_enumValue(catalog.security_level),
            scope=(),
        ),
        # 文档关联的业务/知识对象（LLM 据此知道这份文档说的是哪个对象）
        related_entities=tuple(
            KnowledgeEntityHintRead(type=entityType, code=entityKey)
            for entityType, entityKey in relatedEntities
        ),
        source_ref=KnowledgeEvidenceSourceRef(
            system=None,
            object=None,
            record_key=None,
            document_id=catalog.document_id,
            query_id=None,
            page=page,
            chunk_id=_chunkIdOf(hit),
            version_id=normalizeVersionId(hit.get("version_id")),
            parse_run_id=normalizeParseRunId(hit.get("parse_run_id")),
            block_ids=tuple(normalizeBlockIds(hit.get("block_ids"))),
        ),
    )


async def searchProcurementDocuments(
    session: AsyncSession,
    user: Any,
    *,
    query: str,
    documentTypes: list[str] | None = None,
    entityKeys: list[str] | None = None,
    effectiveAt: date | None = None,
    validityAt: datetime | None = None,
    topK: int = 5,
    searchFn: Callable[..., Awaitable[list[dict]]] | None = None,
    visibleEntityTypes: Sequence[str] | None = None,
) -> list[KnowledgeEvidenceRead]:
    """文档检索编排：RagService 检索（含密级闸）→ 编排过滤 → M2-1 契约证据。

    `searchFn` 为测试注入点（默认 `RagService().searchDocuments`）。

    `validityAt`：请求业务时点（UTC 带时区）。给出 ⇒ 关联有效期判定按该时刻
    （过期 / 尚未生效的关联既不参与 `entityKeys` 过滤，也不回填
    `related_entities`）；``None`` ⇒ 不启用有效期过滤（旧行为逐字不变）。

    ⚠️ P1-05 T07「对象权限 ∩ 文档权限」：**关联摘要也受授权收窄**。
    此前 ``related_entities`` 会把该文档的**全部**关联对象回填进证据
    （含调用方无权看的业务对象码）⇒ 缩权用户仍能读到越权的对象名。
    现在：业务对象码域的关联按 ``visibleEntityTypes`` 收窄；知识对象域
    （本体类 / 指标 / 属性）由发布面治理，不受业务对象码域收窄。

    ``visibleEntityTypes=None`` ⇒ **由本函数按调用方身份自行推导**
    （工作台 / Chat / Agent 三个消费方共用本函数 ⇒ 同身份同版本必得同结果）。
    推导失败 ⇒ fail-closed（不扩大范围）。
    """
    if not query.strip():
        return []
    search = searchFn if searchFn is not None else RagService().searchDocuments
    try:
        hits = await search(
            query, user=user, session=session, top_k=max(1, min(topK, 50))
        )
    except Exception:
        logger.warning("文档检索失败（RAG 链路异常）⇒ 空结果不阻断", exc_info=True)
        return []
    if not hits:
        return []

    uniqueIds = list({h.get("document_id") for h in hits if h.get("document_id")})
    catalogRows = (
        await session.execute(
            select(DocumentCatalog).where(DocumentCatalog.document_id.in_(uniqueIds))
        )
    ).scalars().all()
    catalogById = {row.document_id: row for row in catalogRows}
    relationsByDoc: dict[str, set[tuple[str, str]]] = {}
    # 关联**总是**加载：既用于 entityKeys 过滤，也回填证据的 related_entities
    # （否则关联只存不用——LLM 拿不到「这份文档讲的是哪个对象」）。
    # ⚠️ 走**统一生效口径**（`resolveEffectiveRelations`）⇒ 排除「文档已删」
    # 与「同三元组仍有未决候选」的行 ⇒ 未审 / 已拒项不进正式依据。
    if uniqueIds:
        from app.services.knowledge.relation_access import resolveEffectiveRelations
        from app.services.knowledge.relation_validity import asUtc

        # 请求业务时点（V1.5.2 INT-01）：给出 ⇒ 只取该时刻有效期内关联
        # （同一份 relationsByDoc 同时驱动 entityKeys 过滤与 related_entities 回填）；
        # None ⇒ 旧行为（不启用有效期过滤）。
        moment = None if validityAt is None else asUtc(validityAt)
        relationsByDoc = {
            documentId: set(pairs)
            for documentId, pairs in (
                await resolveEffectiveRelations(
                    session, documentIds=uniqueIds, validityAt=moment
                )
            ).items()
        }
        accessScope = await _resolveAccessScope(session, user, visibleEntityTypes)
        # ⚠️ 收窄**只用于「关联摘要」的展示**（`related_entities`）——不用于
        # `filterDocumentHits` 的 `entityKeys` 过滤：
        # A01 的 HIGH-2 设计是「**域闸只作用于本体路**，文档路按既有文档级
        # 密级闸放行」（见 test_v13_a01_entry_cases.test_domainWithoutPrimaryOrgDoesNotReturnEmpty
        # 与 test_v14_a01_role_boundary.test_noneProfileSubjectStillSeesDocumentsInDocumentLayer）
        # ⇒ 若把收窄后的关系也交给过滤，知识域为空（域无主组织 / 零授权）时
        # `entityKeys` 命中会被整体返空 —— 与上述设计相悖（2026-12-20 CI 实测 2 红）。
        # P1-05 T07 的诉求是「关联摘要没有旁路」（此前 related_entities 会把该文档
        # 的全部关联对象回填进证据，含调用方无权看的业务对象码）⇒ 展示侧收窄即可。
        displayRelationsByDoc = (
            _narrowByEntityType(relationsByDoc, accessScope)
            if accessScope is not None
            else relationsByDoc
        )

    # AI 上下文开关（0165，**人工**）：运营关掉的文档不参与检索。
    # 为什么是人工：自动判乱码实测反复误判（中文文档里的编码会让"大写词比例"
    # 冲到 90%+）⇒ 决定权交给运营，脚本只作提示。
    catalogById = {
        docId: row
        for docId, row in catalogById.items()
        if getattr(row, "ai_context_enabled", True)
    }
    hits = [hit for hit in hits if hit.get("document_id") in catalogById]

    kept = filterDocumentHits(
        hits,
        catalogById,
        relationsByDoc,
        documentTypes=documentTypes,
        entityKeys=entityKeys,
        effectiveAt=effectiveAt,
    )
    return [
        buildDocumentEvidence(
            hit,
            catalogById[hit["document_id"]],
            tuple(sorted(displayRelationsByDoc.get(hit["document_id"], set()))),
        )
        for hit in kept
    ]
