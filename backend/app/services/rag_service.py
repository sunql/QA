"""Phase 5.2 RAG 服务（文档 → 分块 → 向量化 → Milvus）。

编排：解析文档 → 切分 chunk → 生成 embedding → 写入 Milvus document collection。
业务元数据写入 document_catalog 表（由 DocumentService 负责）。
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Annotated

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
from app.services.document_service import DocumentService
from app.services.vector_similarity import distanceToSimilarity
from app.infrastructure.milvus_client import insertDocumentChunks, searchDocumentChunks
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
            embeddings = [await embedding_service.generateEmbedding(c.text) for c in chunks]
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

        from app.infrastructure import database as dbModule
        from app.services.document_index_service import runIndexInline

        def writeV1() -> None:
            try:
                insertDocumentChunks(records)
            except Exception as e:
                raise RagError(f"Milvus 写入失败: {e}") from e

        # 批 3a Task 6：写入走 index 编排——v1 只插不删原样保留在闭包里，
        # 另落 index_run + v2 影子写。哨兵溯源：同步上传不建版本行/parse_run
        # （内存解析直切无 DB blocks）⇒ v2 记录 version_id=0/parse_run_id=0/
        # block_ids=""，DB index_run 行 version_id/parse_run_id=NULL。
        await runIndexInline(
            dbModule.getSessionFactory(),
            writeV1=writeV1,
            documentId=doc_id,
            effectiveDate=effective_str,
            securityLevel=security_level,
            blocks=blocks,
            chunks=chunks,
            embeddings=embeddings,
            versionId=None,
            origin="SYNC",
        )

        # 6. 写入 document_catalog（幂等：若已存在则更新，否则创建）
        if not document_name:
            document_name = filename

        # 检查 document_id 是否已存在（通过 listDocuments 过滤）
        existing_docs = await self._doc_svc.listDocuments(session, document_type=document_type)
        existing_doc = next(
            (d for d in existing_docs if d.document_id == doc_id), None
        )

        if existing_doc is None:
            await self._doc_svc.createDocument(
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
            await self._doc_svc.updateDocument(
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

        Returns:
            匹配的 chunk 列表，含 document_id, chunk_text, chunk_sequence,
            distance, score；session 存在时还含 document_name（document_id 回退）。
        """
        embedding_service = _getEmbeddingService()
        try:
            query_emb = await embedding_service.generateEmbedding(query_text)
        except Exception as e:
            raise RagError(f"Query embedding 失败: {e}") from e

        # Task 4.3：密级过滤（用户身份透传时生效）
        clearance_levels: list[str] | None = None
        if user is not None and session is not None:
            from app.services.document_clearance import buildClearanceFilter

            clearance_levels = await buildClearanceFilter(session, user)

        hits = searchDocumentChunks(
            query_emb,
            securityLevel=security_level,
            clearanceLevels=clearance_levels,
            topK=top_k,
        )
        if not hits:
            return []

        # 用 Milvus 命中 document_id 反查 document_catalog → document_name，
        # 前端 DocumentsPage 卡片标题需要；缺则降级回 document_id 本身。
        # 同一次 listDocuments 把 document_type 一并取回（类型过滤复用该查询）。
        name_by_id: dict[str, str] = {}
        type_by_id: dict[str, str] = {}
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
            except Exception:
                # 回填失败不应阻塞响应：降级为只有 Milvus 字段
                logger.warning(
                    "searchDocuments: 回填 document_name 失败，仅返回 Milvus 字段",
                    exc_info=True,
                )

        # 按 document_type 过滤（字典统一后的类型口径）：
        # Milvus 不存业务维度 ⇒ 命中后按 document_catalog.document_type 过滤。
        # 过滤后不足 top_k 不回填（口径限制，见设计文档 §2.3）。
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
