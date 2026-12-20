"""Phase 5.2 RAG 服务（文档 → 分块 → 向量化 → Milvus）。

编排：解析文档 → 切分 chunk → 生成 embedding → 写入 Milvus document collection。
业务元数据写入 document_catalog 表（由 DocumentService 负责）。
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import date, datetime, timezone
from typing import Annotated, Any

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getDb  # noqa: F401
from app.domain.enums import DocumentSecurityLevel
from app.domain.schemas import DocumentCreate, DocumentUpdate
from app.domain.exceptions import ConflictError
from app.services.messages_zh import MSG_DOCUMENT_CONTENT_EXISTS
from app.services.document_parser import DocumentParserError, TextBlock, parse_document
from app.services.chunk_splitter import Chunk, split_by_paragraphs
from app.services.document_preview_kinds import kindFor
from app.services.citation_anchor import (
    normalizeBlockIds,
    normalizeParseRunId,
    normalizeVersionId,
)
from app.services.document_service import DocumentService
from app.services.model_gateway.embedding_identity import resolveCompatibleIndexRuns
from app.services.vector_similarity import distanceToSimilarity
from app.config import getSettings
from app.infrastructure.milvus_client import (
    insertDocumentChunks,
    searchDocumentChunks,
    searchDocumentChunksV2,
)
from app.infrastructure.object_storage import (
    ObjectStorageError,
    buildSourceObjectName,
    hashContent,
    putSourceObject,
)

logger = logging.getLogger(__name__)

# 向量化服务延迟导入（避免无 Milvus 时无法 import）
_embedding_service = None


def _getEmbeddingService():
    """返回 EmbeddingService 单例（懒初始化）。"""
    global _embedding_service
    if _embedding_service is None:
        from app.services.embedding_service import EmbeddingService
        _embedding_service = EmbeddingService()
    return _embedding_service


class RagError(Exception):
    """RAG 处理失败。"""
    pass


def _asDate(value: str | date | None) -> date | None:
    """``YYYY-MM-DD`` 字符串 → ``date``；空值/非法格式 ⇒ ``None``。

    版本行的 ``effective_at`` 是 Date 列，而同步上传接口的 ``effectiveDate``
    是查询参数（字符串）⇒ 落库前归一。非法值不抛（版本行是派生元数据，
    不该因一个日期格式问题把整次上传打挂）。
    """

    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _filterHitsByType(
    hits: list[dict],
    type_by_id: dict[str, str],
    document_type: str,
) -> list[dict]:
    """按 catalog 文档类型过滤 Milvus 命中行（大小写不敏感，不可变过滤）。

    类型未知（catalog 无该行）⇒ 丢弃：与知识检索链的 fail-closed 口径一致。
    """
    normalized = document_type.strip().upper()
    return [
        h for h in hits
        if type_by_id.get(h.get("document_id"), "").upper() == normalized
    ]


def _isCatalogVisible(catalog: Any) -> bool:
    """目录当前是否**可对外提供内容**（P0-02 T06）。

    - ``status`` 必须是 ``ACTIVE``（停用 / 归档 ⇒ 不可检索）；
    - ``ai_context_enabled`` 必须为真（关闭 AI 上下文 ⇒ 不可用于问答）。
    """
    statusValue = str(getattr(catalog.status, "value", catalog.status) or "").upper()
    if statusValue and statusValue != "ACTIVE":
        return False
    return bool(getattr(catalog, "ai_context_enabled", True))


def _filterHitsByCatalogVisibility(
    hits: list[dict],
    visible_by_id: dict[str, bool],
) -> tuple[list[dict], int]:
    """按**目录当前状态**过滤命中（P0-02 T06 治理读路径）。

    「停用」= 把 ``document_catalog.status`` 改成 ``EXPIRED`` / ``ARCHIVED``。
    此前**停用不影响检索**：RAG v1/v2 都不看 catalog.status ⇒ 已停用的文档
    仍能被检索到、命中内容照旧返回（state-map §11-13）。

    本函数按「**当前**是否可对外提供」判定：
    - ``status != ACTIVE`` ⇒ 停用/归档 ⇒ 丢弃；
    - ``ai_context_enabled == False`` ⇒ 关闭 AI 上下文 ⇒ 丢弃
      （与引用可见性 ``history_visibility`` 的口径一致）。

    ⚠️ ``visible_by_id`` 里**没有**的 document_id（目录行缺失 / 回填失败）⇒
    **保持原样**（v1 的既有降级口径：无法核验 ⇒ 不在此层收紧；
    v2 另有指针 fail-closed 兜底）。

    返回 ``(保留命中, 丢弃条数)``。
    """
    kept: list[dict] = []
    dropped = 0
    for hit in hits:
        visible = visible_by_id.get(hit.get("document_id"))
        if visible is False:
            dropped += 1
            continue
        kept.append(hit)
    return kept, dropped


def _filterHitsByPointer(
    hits: list[dict],
    pointer_by_id: dict[str, int | None],
) -> tuple[list[dict], int]:
    """v2 批次过滤（fail-closed）：命中 ``index_run_id`` 必须 == catalog 指针。

    批 3b Task 3 复审硬约束的检索侧语义：v2 集合按 run 写入、只增不清（旧
    WRITTEN 批在保留窗口内仍可被向量检索命中）⇒ 应用层按
    ``catalog.published_index_run_id`` 对账过滤：

    - 命中所属批次 != 该文档 catalog 指针（过期批次/候选 WRITTEN 批）⇒ 丢弃；
    - catalog 无该行 / 指针为 NULL（无已验证批次，存量目录）⇒ 丢弃——
      否则过期批次内容会漏进 v2 检索（v2 只信任「发布链放行」的批次）。

    返回（保留命中, 丢弃条数）——丢弃条数是 cutover 监控位（见
    ``RagService._searchDocumentsV2`` 的 warning）。
    """
    kept: list[dict] = []
    dropped = 0
    for hit in hits:
        pointer = pointer_by_id.get(hit.get("document_id"))
        if pointer is not None and hit.get("index_run_id") == pointer:
            kept.append(hit)
        else:
            dropped += 1
    return kept, dropped


class RagSourceStoreError(RagError):
    """源文件留存（对象存储）失败。

    与普通 ``RagError``（解析/分块/向量化失败，映射 422）区分：这是基础设施
    故障，API 层应映射 503 并给可行动提示，而不是 422 的「换文件/换格式」。
    """
    pass


class RagService:
    """RAG 全链路服务。"""

    def __init__(self) -> None:
        self._doc_svc = DocumentService()

    async def ingestDocument(
        self,
        session: AsyncSession,
        content: bytes,
        filename: str,
        mime_type: str,
        *,
        document_id: str | None = None,
        document_name: str | None = None,
        document_type: str = "OTHER",
        version: str = "v1.0",
        owner: str = "",
        effective_date: str | None = None,
        security_level: str = "L1",
        actor: CurrentUser,
        parsed_blocks: list[TextBlock] | None = None,
    ) -> dict:
        """文档入库全流程。

        1. 解析文本（返回带定位符的文本块）
        2. 源文件留存（对象存储，内容寻址）
        3. 切分 chunk
        4. 生成 embedding
        5. 写入 Milvus
        6. 写入 document_catalog（若 document_id 未存在）

        Args:
            session: DB session
            content: 文件字节
            filename: 原始文件名
            mime_type: MIME 类型
            document_id: 业务文档编号（不传则自动生成）
            document_name: 文档名
            document_type: 文档类型代码（字典 SSOT，如 "CONTRACT"/"SOP"）
            version: 版本
            owner: 责任部门/人
            effective_date: 生效日期 YYYY-MM-DD
            security_level: L1/L2/L3
            parsed_blocks: 已解析块（可选）。引擎对决走逐页路由时由调用方
                预解析后传入，跳过本函数的同步 ``parse_document``；其余
                调用方保持默认（行为逐字节不变）。

        Returns:
            {"document_id": ..., "chunks": 数量, "status": "ingested",
             "storage_url": ..., "content_hash": ...}

        Raises:
            RagError: 处理链中任何一步失败
        """
        # 1. 解析（未预解析时走现状同步路径）
        if parsed_blocks is None:
            try:
                blocks = await parse_document(content, mime_type, filename)
            except DocumentParserError as e:
                raise RagError(f"文档解析失败: {e}") from e
        else:
            blocks = list(parsed_blocks)

        # 1.1 批 4b：图片对象管线（PPTX 图片 / 独立图片文档；同步路径 PDF
        #     不走 sidecar ⇒ 无扫描页图片对象，与既有架构一致）。
        #     图片块须在空块检查前并入：纯图片文档的 parse 返回 []。
        #     管线自身失败只 warning（服务内处置）；但独立图片文档有图无文
        #     （通常是未配置 OCR 引擎）⇒ 明确可行动 422，而不是「内容为空」。
        from app.services.image_evidence_service import (
            SYNC_IMAGE_BUDGET_S,
            ImageDocWithoutTextError,
            runImagePipelineForDocument,
        )

        try:
            blocks, imagePlacements = await runImagePipelineForDocument(
                content=content, mimeType=mime_type, filename=filename,
                sidecarImages=[], blocks=blocks,
                settings=getSettings(), documentId=document_id,
                deadlineMonotonic=time.monotonic() + SYNC_IMAGE_BUDGET_S,
            )
        except ImageDocWithoutTextError as exc:
            raise RagError(str(exc)) from exc

        if not blocks:
            raise RagError("文档内容为空，无法入库")

        # 1.5 去重预检：content_hash 命中唯一索引 → 同一份文件已入库。
        # 必须在 MinIO（putSourceObject）与 Milvus（insertDocumentChunks）
        # 写入**之前**拦下 —— 否则源对象与 chunk 向量已落盘，但
        # document_catalog 插入被唯一索引拒绝，留下永久孤儿（且 409 里
        # 的 DOC-<uuid> 从没进过 catalog）。此处报**已存在**的那个文档编号。
        contentHash = hashContent(content)
        existing = await self._doc_svc.findByContentHash(session, contentHash)
        if existing is not None:
            raise ConflictError(
                MSG_DOCUMENT_CONTENT_EXISTS.format(
                    document_id=existing.document_id
                )
            )

        # 2. 源文件留存（内容寻址；失败必须显式，不得静默跳过）
        objectName = buildSourceObjectName(contentHash, filename)
        try:
            storageUrl = putSourceObject(objectName, content, mime_type)
        except ObjectStorageError as e:
            raise RagSourceStoreError(f"源文件存储失败: {e}") from e

        # 3. 分块
        chunks: list[Chunk] = split_by_paragraphs(blocks)
        if not chunks:
            raise RagError("分块结果为空")

        # 4. 生成 embedding（逐条调用 EmbeddingService.generateEmbedding）
        embedding_service = _getEmbeddingService()
        try:
            embeddings = [
                await embedding_service.generateEmbedding(
                    c.text, purpose="document_rag_index"
                )
                for c in chunks
            ]
        except Exception as e:
            raise RagError(f"Embedding 生成失败: {e}") from e

        if len(embeddings) != len(chunks):
            raise RagError(
                f"Embedding 数量不匹配: {len(embeddings)} vs {len(chunks)} chunks"
            )

        # 5. 写入 Milvus（v1 契约：新文档只插不删，记录逐字段不变）
        doc_id = document_id or f"DOC-{uuid.uuid4().hex[:12].upper()}"
        effective_str = effective_date or ""
        records: list[dict] = []
        for chunk, emb in zip(chunks, embeddings):
            records.append({
                "document_id": doc_id,
                "chunk_id": chunk.chunk_id,
                "chunk_text": chunk.text,
                "chunk_sequence": chunk.sequence,
                "effective_date": effective_str,
                "security_level": security_level,
                "page_number": chunk.metadata.get("page_number"),
                "section_name": chunk.metadata.get("section_name"),
                "paragraph_no": chunk.metadata.get("paragraph_no"),
                "embedding": emb,
            })

        # v1 写：同步契约「新文档只插不删」，记录逐字段不变（红线）。
        # 位置保持在 catalog 之前：Milvus 失败时不留「目录已建、向量未写」的
        # 半成品（内容哈希唯一索引会让重传撞 409，用户无法重试）。
        try:
            insertDocumentChunks(records)
        except Exception as e:
            raise RagError(f"Milvus 写入失败: {e}") from e

        # 6. 写入 document_catalog（幂等：若已存在则更新，否则创建）
        if not document_name:
            document_name = filename

        # 检查 document_id 是否已存在（通过 listDocuments 过滤）
        existing_docs = await self._doc_svc.listDocuments(session, document_type=document_type)
        existing_doc = next(
            (d for d in existing_docs if d.document_id == doc_id), None
        )

        if existing_doc is None:
            catalog = await self._doc_svc.createDocument(
                session,
                DocumentCreate(
                    document_id=doc_id,
                    document_name=document_name,
                    document_type=document_type,
                    version=version,
                    owner=owner,
                    effective_date=effective_date,
                    security_level=security_level,
                    storage_url=storageUrl,
                    content_hash=contentHash,
                    # 0163：原文阅览所需元数据（mime/size/预览类别）
                    mime_type=mime_type,
                    file_size=len(content),
                    preview_kind=kindFor(mime_type, filename),
                    vectorized_at=datetime.now(timezone.utc),
                ),
                actor=actor,
            )
        else:
            # 已存在：刷新真实存储信息。
            # 原实现写的是 f"milvus://{len(chunks)}_chunks" 这种假 URL，而且
            # 漏传了 actor —— updateDocument(session, id, dto, actor) 四个
            # 参数，只传三个必然 TypeError，又被下面的 except Exception: pass
            # 吞掉，所以这个分支在生产里从未真正生效过。两处一起修。
            catalog = await self._doc_svc.updateDocument(
                session,
                existing_doc.id,
                DocumentUpdate(
                    storage_url=storageUrl,
                    content_hash=contentHash,
                    mime_type=mime_type,
                    file_size=len(content),
                    preview_kind=kindFor(mime_type, filename),
                    vectorized_at=datetime.now(timezone.utc),
                ),
                actor=actor,
            )

        # 6.5 批 3b Task 8：同步路径**真链**——版本行 + parse_run + document_block
        #     ⇒ 版本化切分（block_ids 真链）⇒ v2 真链写 ⇒ 发布链 VERIFIED ⇒
        #     catalog 指针 ⇒ v2 态可检索。
        #     批 3a 的哨兵内联路径已下线：哨兵 run 被发布链防御拒绝 ⇒ 指针永远
        #     NULL ⇒ 同步上传的文档（含 A5 语料）在 v2 态永远检索不到。
        #     真链失败只 warning + 降级（v1 已写完，不阻塞上传）。
        from app.services.document_sync_index_service import (
            SyncVersionMeta,
            runSyncChainForCatalog,
        )

        await runSyncChainForCatalog(
            session,
            catalog=catalog,
            blocks=blocks,
            chunks=chunks,
            embeddings=embeddings,
            documentId=doc_id,
            effectiveDate=effective_str,
            securityLevel=security_level,
            version=SyncVersionMeta(
                label=version,
                sourceKey=storageUrl,
                sha256=contentHash,
                mimeType=mime_type,
                fileSize=len(content),
                effectiveAt=_asDate(effective_date),
                createdBy=getattr(actor, "userId", None),
            ),
            origin="SYNC",
            imagePlacements=imagePlacements,
        )

        logger.info(
            "RAG ingest done: doc=%s, filename=%s, chunks=%d",
            doc_id,
            filename,
            len(chunks),
        )
        return {
            "document_id": doc_id,
            "filename": filename,
            "chunks": len(chunks),
            "status": "ingested",
            "storage_url": storageUrl,
            "content_hash": contentHash,
            # 0163：原文阅览元数据（前端据此决定预览方式与体积展示）
            "mime_type": mime_type,
            "file_size": len(content),
            "preview_kind": kindFor(mime_type, filename),
            # 上传路径本身完成了向量化 ⇒ 目录页显示「已向量化」
            "vectorized_at": datetime.now(timezone.utc).isoformat(),
        }

    async def searchDocuments(
        self,
        query_text: str,
        *,
        security_level: str | None = None,
        user: CurrentUser | None = None,
        top_k: int = 5,
        session: AsyncSession | None = None,
        document_type: str | None = None,
        document_ids: list[str] | None = None,
    ) -> list[dict]:
        """语义检索文档 chunks。

        Args:
            query_text: 自然语言查询
            security_level: 可选，按单一安全等级过滤（向后兼容）
            user: 可选，当前用户身份（Task 4.3）；传入则自动应用密级过滤
            top_k: 返回数量
            session: DB session（可选，传入则按 document_id JOIN document_catalog
                     回填每条 hit 的 document_name；不传则仅返回 Milvus 字段）
            document_type: 可选，按文档类型过滤（字典统一后的类型口径，
                     大小写不敏感）。Milvus 不存业务维度 ⇒ 命中后按
                     document_catalog.document_type 过滤；仅 session 存在时可
                     过滤（无 session 无法核验类型，保持 Milvus 原样返回）。

                     ⚠️ fail-closed 语义：document_type 传入时若回填失败
                     （except 块，type_by_id 为空），**全部命中会被丢弃**——
                     类型无法核验即不放行，与知识检索链口径一致；不传
                     document_type 时回填失败只影响 name 回填（优雅降级）。
                     传了 document_type 但 session=None ⇒ 无法核验类型，
                     同样按上述边界处理（warning + 不过滤）。
            document_ids: 可选，**语料口径**限定（仅 A5 评估侧使用；生产检索
                     不传 ⇒ 行为与现状逐字一致）。非空时检索被限定在这批
                     document_id 内（Milvus 侧过滤）⇒ 共享集合里的非语料文档
                     不抢占 top-K 窗口 ⇒ 跨环境指标可比。详见
                     ``milvus_document_search._documentIdsExpr``。

            v2 开关（DOCUMENT_VECTOR_COLLECTION=v2）下走
            ``_searchDocumentsV2``：批次按 catalog.published_index_run_id
            过滤（指针 NULL ⇒ fail-closed 空结果），其余契约一致。

        Returns:
            匹配的 chunk 列表，含 document_id, chunk_text, chunk_sequence,
            distance, score；session 存在时还含 document_name（document_id 回退）。
            **v2 态**额外含 version_id/parse_run_id/block_ids（历史引用锚点）；
            v1 态 key 集合逐字不变。
        """
        embedding_service = _getEmbeddingService()
        try:
            query_emb = await embedding_service.generateEmbedding(
                query_text, purpose="document_rag_query"
            )
        except Exception as e:
            raise RagError(f"Query embedding 失败: {e}") from e

        # Task 4.3：密级过滤（用户身份透传时生效）
        clearance_levels: list[str] | None = None
        if user is not None and session is not None:
            from app.services.document_clearance import buildClearanceFilter

            clearance_levels = await buildClearanceFilter(session, user)

        # 批 3b 检索切换开关（DOCUMENT_VECTOR_COLLECTION=v1|v2，用户裁决直切）：
        # v2 ⇒ 版本化底座 + catalog.published_index_run_id 批次过滤（fail-closed）。
        # 下方 v1 代码是红线（现状逐字不动），分叉只在这一处提前 return。
        if getSettings().documentVectorCollection == "v2":
            return await self._searchDocumentsV2(
                query_emb,
                security_level=security_level,
                clearance_levels=clearance_levels,
                top_k=top_k,
                session=session,
                document_type=document_type,
                document_ids=document_ids,
            )

        searchKwargs: dict[str, Any] = {
            "securityLevel": security_level,
            "clearanceLevels": clearance_levels,
            "topK": top_k,
        }
        # 语料口径仅在显式传入时下推（None 不进 kwargs ⇒ v1 调用形态逐字不变）
        if document_ids is not None:
            searchKwargs["documentIds"] = document_ids
        hits = searchDocumentChunks(query_emb, **searchKwargs)
        if not hits:
            return []

        # 用 Milvus 命中 document_id 反查 document_catalog → document_name，
        # 前端 DocumentsPage 卡片标题需要；缺则降级回 document_id 本身。
        # 同一次 listDocuments 把 document_type 一并取回（类型过滤复用该查询）。
        name_by_id: dict[str, str] = {}
        type_by_id: dict[str, str] = {}
        visible_by_id: dict[str, bool] = {}
        if session is not None:
            unique_ids = list({h["document_id"] for h in hits if h.get("document_id")})
            try:
                rows = await self._doc_svc.listDocuments(
                    session, document_ids=unique_ids,
                )
                name_by_id = {r.document_id: r.document_name for r in rows}
                type_by_id = {
                    r.document_id: (r.document_type or "") for r in rows
                }
                visible_by_id = {
                    r.document_id: _isCatalogVisible(r) for r in rows
                }
            except Exception:
                # 回填失败不应阻塞响应：降级为只有 Milvus 字段
                logger.warning(
                    "searchDocuments: 回填 document_name 失败，仅返回 Milvus 字段",
                    exc_info=True,
                )

        # 按 document_type 过滤（字典统一后的类型口径）：
        # Milvus 不存业务维度 ⇒ 命中后按 document_catalog.document_type 过滤。
        # 过滤后不足 top_k 不回填（口径限制，见设计文档 §2.3）。
        # 目录状态复核（P0-02 T06）：停用/归档/关闭 AI 上下文的文档不再可检索。
        if visible_by_id:
            hits, _statusDropped = _filterHitsByCatalogVisibility(
                hits, visible_by_id
            )

        if document_type and session is not None:
            # type_by_id 为空（回填失败）⇒ 全部丢弃（fail-closed，见 docstring）
            hits = _filterHitsByType(hits, type_by_id, document_type)
        elif document_type and session is None:
            # 静默跳过降级为可见跳过：无 session 无法核验类型
            logger.warning(
                "searchDocuments: 传入 document_type=%s 但无 session，"
                "无法核验文档类型，跳过过滤（Milvus 原样返回）",
                document_type,
            )

        return [
            {
                "document_id": h["document_id"],
                "chunk_id": h["chunk_id"],
                "chunk_text": h["chunk_text"],
                "chunk_sequence": h["chunk_sequence"],
                "distance": h["distance"],
                # Milvus 用 L2 距离（越小越相似）；口径单源：services/vector_similarity.py。
                # DocumentsPage.tsx 直接读 item.score 渲染百分比，必须存在。
                "score": distanceToSimilarity(h["distance"]),
                "document_name": name_by_id.get(
                    h["document_id"], h["document_id"],
                ),
                # A5 评测需要定位符（pageHitRate）；哨兵值（-1 / ""）原样透传，
                # 由消费方解释。纯增量字段，既有前端只读其所需子集。
                "page_number": h.get("page_number"),
                "paragraph_no": h.get("paragraph_no"),
                "section_name": h.get("section_name"),
            }
            for h in hits
        ]

    async def _searchDocumentsV2(
        self,
        query_emb: list[float],
        *,
        security_level: str | None,
        clearance_levels: list[str] | None,
        top_k: int,
        session: AsyncSession | None,
        document_type: str | None,
        document_ids: list[str] | None = None,
    ) -> list[dict]:
        """v2 检索路径（DOCUMENT_VECTOR_COLLECTION=v2，批 3b Task 4）。

        与 v1 的契约差异（其余一致）：

        - ``searchDocumentChunksV2`` 全集合检索（密级 expr 同 v1 语义），
          命中后按 ``catalog.published_index_run_id`` 批次过滤
          （``_filterHitsByPointer``，fail-closed）；
        - **fail-closed 边界**：无 session（无法核验指针）、catalog 回填失败
          （指针未知）、指针 NULL / 无 catalog 行 / 过期批次 ⇒ 一律丢弃，
          宁空勿错——v2 只信任发布链放行的批次；
        - 批次过滤丢弃过多（保留数 < top_k 半数且有丢弃）⇒ warning 监控位
          （cutover 期观察「指针滞后/过期批次占窗口」的信号）；
        - 输出比 v1 多 ``index_run_id`` 一个溯源字段（纯增量，便于排查）；
        - 输出比 v1 多 ``version_id``/``parse_run_id``/``block_ids`` 三个**历史引用
          锚点**字段（版本 / 解析批次 / 块证据链；哨兵在此归一，``block_ids``
          逗号串 ⇒ 列表）。**v1 态返回项的 key 集合逐字不变**（批 3b 红线）。
        """
        v2SearchKwargs: dict[str, Any] = {
            "securityLevel": security_level,
            "clearanceLevels": clearance_levels,
            "topK": top_k,
        }
        if document_ids is not None:
            v2SearchKwargs["documentIds"] = document_ids
        hits = searchDocumentChunksV2(query_emb, **v2SearchKwargs)
        if not hits:
            return []

        name_by_id: dict[str, str] = {}
        type_by_id: dict[str, str] = {}
        pointer_by_id: dict[str, int | None] = {}
        visible_by_id: dict[str, bool] = {}
        if session is None:
            # 无法核验 published 指针 ⇒ fail-closed（与 3a「影子不承担检索」自洽：
            # 宁可空结果，不放过未对账批次的内容）
            logger.warning(
                "searchDocuments(v2): 无 session 无法核验 catalog 发布指针，"
                "fail-closed 返回空（命中 %d 条全部丢弃）",
                len(hits),
            )
            return []
        unique_ids = list({h["document_id"] for h in hits if h.get("document_id")})
        try:
            rows = await self._doc_svc.listDocuments(
                session, document_ids=unique_ids,
            )
            name_by_id = {r.document_id: r.document_name for r in rows}
            type_by_id = {
                r.document_id: (r.document_type or "") for r in rows
            }
            pointer_by_id = {
                r.document_id: r.published_index_run_id for r in rows
            }
            visible_by_id = {
                r.document_id: _isCatalogVisible(r) for r in rows
            }
        except Exception:
            # 回填失败 ⇒ 指针未知 ⇒ fail-closed（与 v1 的优雅降级不同：v2
            # 的批次对账是放行前提，不是装饰性回填）
            logger.warning(
                "searchDocuments(v2): catalog 回填失败，fail-closed 返回空"
                "（命中 %d 条全部丢弃）",
                len(hits),
                exc_info=True,
            )
            return []

        kept, dropped = _filterHitsByPointer(hits, pointer_by_id)
        # P1-07（T06）：Embedding 换版不混用 —— 已发布批次若是用**别的**
        # embedding 模型建的（记录在 document_index_run.embedding_model），
        # 其向量与当前查询向量不在同一空间 ⇒ 丢弃（fail-closed）。
        kept, embeddingDropped = await self._filterHitsByEmbeddingIdentity(
            session, kept, pointer_by_id,
        )
        dropped += embeddingDropped
        # 目录状态复核（P0-02 T06）：停用/归档/关闭 AI 上下文的文档不再可检索。
        kept, statusDropped = _filterHitsByCatalogVisibility(kept, visible_by_id)
        dropped += statusDropped
        if dropped and len(kept) < max(1, top_k // 2):
            logger.warning(
                "searchDocuments(v2): 批次过滤丢弃过多（kept=%d dropped=%d"
                " topK=%d）——疑似 catalog 指针滞后或过期批次占用检索窗口",
                len(kept),
                dropped,
                top_k,
            )

        if document_type:
            # type_by_id 为空（回填失败）⇒ 全部丢弃（fail-closed，同 v1 口径）
            kept = _filterHitsByType(kept, type_by_id, document_type)

        return [
            {
                "document_id": h["document_id"],
                "chunk_id": h["chunk_id"],
                "chunk_text": h["chunk_text"],
                "chunk_sequence": h["chunk_sequence"],
                "distance": h["distance"],
                # Milvus 用 L2 距离（越小越相似）；口径单源：services/vector_similarity.py。
                "score": distanceToSimilarity(h["distance"]),
                "document_name": name_by_id.get(
                    h["document_id"], h["document_id"],
                ),
                # A5 评测需要定位符（pageHitRate）；哨兵值（-1 / ""）原样透传。
                "page_number": h.get("page_number"),
                "paragraph_no": h.get("paragraph_no"),
                "section_name": h.get("section_name"),
                # v2 溯源（v1 无）：命中所属批次，cutover 期排查用
                "index_run_id": h.get("index_run_id"),
                # 历史引用锚点（v1 无版本维度 ⇒ 这三个字段只在 v2 态出现）：
                # 版本 id / 解析批次 id / 块证据链（逗号串 ⇒ 列表，空 ⇒ []）。
                # 这三个字段的哨兵（0 / ""）在此归一；页码/章节/段号**仍原样透传**
                # （批 3b 守卫钉死：检索层哨兵契约不变，由引用层解释）。
                "version_id": normalizeVersionId(h.get("version_id")),
                "parse_run_id": normalizeParseRunId(h.get("parse_run_id")),
                "block_ids": normalizeBlockIds(h.get("block_ids")),
            }
            for h in kept
        ]

    async def _filterHitsByEmbeddingIdentity(
        self,
        session: AsyncSession,
        hits: list[dict],
        pointer_by_id: dict[str, int | None],
    ) -> tuple[list[dict], int]:
        """P1-07（T06）：丢弃「用别的 embedding 模型建的」已发布批次。

        判定依据落在**数据**上：``document_index_run.embedding_model`` /
        ``embedding_dimension``（迁移 0214，写入侧记实际激活的 provider 模型）
        对比当前生效的 embedding 身份。向量空间不同 ⇒ 相似度无意义 ⇒ 丢弃。

        口径：批次未记录身份（存量 run，NULL）⇒ **放行**（未知 ≠ 不一致；
        直接拒绝会让存量索引在换版前就整体消失，比混用更糟）。
        重建债登记在 ``Harness/changes/2026-12-15-p1-07-batch2/summary.md``。
        """
        if not hits:
            return hits, 0
        pointerRunIds = {
            int(pointer)
            for pointer in pointer_by_id.values()
            if pointer is not None
        }
        if not pointerRunIds:
            return hits, 0
        compatibility = await resolveCompatibleIndexRuns(session, pointerRunIds)
        kept: list[dict] = []
        dropped = 0
        for hit in hits:
            runId = hit.get("index_run_id")
            verdict = compatibility.get(int(runId)) if runId is not None else None
            if verdict is not None and not verdict.isCompatible:
                dropped += 1
                logger.warning(
                    "searchDocuments(v2): 丢弃 embedding 身份不匹配的批次 "
                    "index_run_id=%s（%s，批次模型=%s，当前=%s）",
                    runId,
                    verdict.reason,
                    verdict.runModel,
                    verdict.currentModel,
                )
                continue
            kept.append(hit)
        return kept, dropped
