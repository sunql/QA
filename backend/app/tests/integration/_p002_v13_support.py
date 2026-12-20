"""P0-02 V1.3（B01）共享夹具：**真实 Milvus v2 集合**上的发布/恢复取证。

## 为什么需要它

V1.2 批次（P0-02 batch1）的验收全部跑在**集合替身**上
（``_p002_support.V2Store``：内存列表 + 生产同款过滤函数）⇒
「真实向量在真实集合里的可见性 / topK / 归属对账」**未被证**（该批
``summary.md`` §未解除阻塞 #1 明确登记为未执行）。

本模块提供 V1.3 补齐所需的**真实环境件**：

- **隔离**：Milvus 逻辑库由 ``MILVUS_TEST_DB_NAME`` 指定（仓内
  ``app/tests/milvus_isolation.py::guardIsolatedDatabase`` 在默认库
  ``default`` 上直接拒绝破坏性清理）⇒ 本包的 drop/create 只发生在
  专用测试库里，**不动本地开发库**；
- **确定性向量**：本地 embedding 服务（ollama）不在运行 ⇒ 用
  **哈希向量器**合成确定性 1024 维向量（同一文本 ⇒ 同一向量；共享
  词元的文本 ⇒ 高相似）。⚠️ 这是**合成向量**，不是 bge-m3 的真实
  语义向量 ⇒ 向量空间与模型语义的结论记为**外部待验**（见
  ``verification.md``）；本包要证的是「集合 / 指针 / 归属 / topK
  的机械口径」，不依赖语义质量；
- **证据落盘**：`P002_V13_EVIDENCE_DIR`` 指向的目录（可选）⇒ 把
  实测的 topK / 指针 / 归属读数写成 CSV（``topk.csv`` 等），
  **避免人工誊抄数值**。

⚠️ 本模块**不是**测试文件（无 ``test_`` 前缀）⇒ 不进 CI 分片、不被收集。
"""

from __future__ import annotations

import csv
import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: 向量维度（与 ``milvus_client._DIM`` 同款：bge-m3 1024 维）。
EMBED_DIM = 1024

#: 唯一检索标记前缀（与 V1.2 的 ``P002`` 同族但独立 ⇒ 两批证据可区分）。
MARKER_PREFIX = "P002V13"

#: 证据目录（可选）：未设 ⇒ 只在断言里校验，不落盘。
EVIDENCE_DIR_ENV = "P002_V13_EVIDENCE_DIR"


def markerFor(runTag: str, seq: int) -> str:
    """唯一检索标记（``runTag`` 区分批次，``seq`` 区分块）。"""
    return f"{MARKER_PREFIX}-{runTag}-{seq:04d}"


def markerText(runTag: str, seq: int) -> str:
    """带标记的正文（检索命中后可逐字断言是哪一条）。"""
    return f"{markerFor(runTag, seq)} 供应商 {seq} 号的到货明细 逾期两行共六十件"


def markersIn(text: str) -> tuple[str, ...]:
    """抽出正文里的全部唯一标记（按出现顺序）。"""
    return tuple(re.findall(rf"{MARKER_PREFIX}-[A-Za-z0-9]+-\d{{4}}", text or ""))


def syntheticEmbedding(text: str, *, dim: int = EMBED_DIM) -> list[float]:
    """确定性哈希向量器（字符 n-gram 计数 + L2 归一）。

    - 同一文本 ⇒ 同一向量（可复现、可断言）；
    - 词元重叠越多 ⇒ 向量越接近（⇒ 「旧版高相似」场景可构造）；
    - 维度恒为 :data:`EMBED_DIM`（与集合 schema 一致）。

    ⚠️ **不是真实语义向量**：本地 embedding 服务（ollama）未运行 ⇒
    「真实模型下的召回质量」不在本包结论内。
    """
    vector = [0.0] * dim
    normalized = (text or "").strip()
    if not normalized:
        vector[0] = 1.0
        return vector
    # 字符 bigram + 整词 ⇒ 中文按字切，英文按词切，两种文本都能给出稳定刻度。
    tokens: list[str] = [normalized]
    tokens.extend(normalized[i : i + 2] for i in range(len(normalized) - 1))
    tokens.extend(re.findall(r"[A-Za-z0-9_]+", normalized))
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[bucket] += sign
    norm = sum(value * value for value in vector) ** 0.5
    if norm <= 0:
        vector[0] = 1.0
        return vector
    return [value / norm for value in vector]


class SyntheticEmbeddingService:
    """``EmbeddingService`` 替身（**只**产出确定性合成向量）。

    形状与生产 ``EmbeddingService`` 一致：``generateEmbedding(text) -> list[float]``。
    """

    def __init__(self, *, dim: int = EMBED_DIM) -> None:
        self.dim = dim
        self.calls: list[str] = []

    async def generateEmbedding(self, text: str, **_kw)-> list[float]:
        self.calls.append(text)
        return syntheticEmbedding(text, dim=self.dim)


def installSyntheticEmbedding(monkeypatch: Any) -> SyntheticEmbeddingService:
    """把 RAG 检索侧的 embedding 服务钉成合成向量服务。"""
    import app.services.rag_service as ragModule

    service = SyntheticEmbeddingService()
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: service)
    return service


# ---------------------------------------------------------------------------
# 真实 Milvus 件
# ---------------------------------------------------------------------------


def ensureRealV2Collection() -> None:
    """确保**隔离库**里的 v2 集合存在（幂等；默认库下会被闸门拦下）。"""
    from app.infrastructure.milvus_client import ensureDocumentCollectionV2

    ensureDocumentCollectionV2()


def realV2DatabaseName() -> str:
    """本轮使用的 Milvus 逻辑库名（**测试隔离库**，非 ``default``）。

    取值口径 = ``getSettings().milvusDbName``（本地为 ``qa_v13b01``，CI 为
    ``qa_ci``）⇒ 与 ``app/tests/conftest.py`` 的 ``MILVUS_TEST_DB_NAME`` 一致。
    """
    from app.config import getSettings

    return getSettings().milvusDbName or "default"


def resetRealV2Collection() -> None:
    """删除并重建**测试隔离库**里的 v2 集合（每例一次 ⇒ 用例间零残留）。

    为什么每例要重建：integration 每例 TRUNCATE（含 ``RESTART IDENTITY``）⇒
    ``document_index_run.id`` 每例从 1 重排 ⇒ 而 Milvus 行**跨例存活** ⇒
    上一例的 ``index_run_id == 1`` 的行会被本例的对账查询（``index_run_id == N``）
    命中 ⇒ 条数 / 归属对账被污染。生产不存在这个问题（``document_index_run.id``
    是全局序列，跨事务唯一）⇒ 这是**测试基础设施**层面的隔离需求。

    ⚠️ ``guardIsolatedDatabase`` 先过闸：默认库 ``default``（本地开发库 /
    线上库所在处）直接抛错 ⇒ 物理上不可能删到它的集合。
    """
    from pymilvus import Collection, utility

    from app.infrastructure.milvus_client import (
        _connAlias,
        _connect,
        ensureDocumentCollectionV2,
        getDbName,
    )
    from app.infrastructure.milvus_collections import (
        DOCUMENT_EMBEDDINGS_V2_COLLECTION,
    )
    from app.tests.milvus_isolation import ensureIsolatedDatabase, guardIsolatedDatabase

    guardIsolatedDatabase()
    ensureIsolatedDatabase(getDbName())
    _connect()
    if utility.has_collection(
        DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias()
    ):
        Collection(
            DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias()
        ).drop()
    ensureDocumentCollectionV2()


def realV2Rows(expr: str, *, limit: int = 64) -> list[dict[str, Any]]:
    """按标量表达式直查**真实** v2 集合。"""
    from app.infrastructure.milvus_client import queryDocumentChunksV2

    return queryDocumentChunksV2(
        expr,
        outputFields=[
            "vector_id",
            "document_id",
            "version_id",
            "index_run_id",
            "parse_run_id",
            "chunk_id",
            "chunk_text",
            "chunk_sequence",
            "page_number",
        ],
        limit=limit,
    )


def realV2Search(
    queryText: str, *, topK: int = 5, documentIds: list[str] | None = None
) -> list[dict[str, Any]]:
    """在**真实** v2 集合上做向量检索（生产同款 ``searchDocumentChunksV2``）。"""
    from app.infrastructure.milvus_client import searchDocumentChunksV2

    return searchDocumentChunksV2(
        syntheticEmbedding(queryText),
        topK=topK,
        documentIds=documentIds,
    )


def purgeRealV2ByDocument(documentId: str) -> int:
    """按 document_id 清掉真实集合里的行（返回删除前命中行数）。

    走集合句柄直删（生产删除面只按 run / document 两条路，本函数是
    **测试清理**用途 ⇒ 不复用生产 API，避免把清理语义混进发布语义）。
    """
    from pymilvus import Collection

    from app.infrastructure.milvus_client import _connAlias, ensureDocumentCollectionV2
    from app.infrastructure.milvus_collections import (
        DOCUMENT_EMBEDDINGS_V2_COLLECTION,
    )

    ensureDocumentCollectionV2()
    collection = Collection(DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias())
    before = len(
        collection.query(
            expr=f'document_id == "{documentId}"',
            output_fields=["vector_id"],
            limit=1024,
        )
    )
    collection.delete(f'document_id == "{documentId}"')
    collection.flush()
    return before


def writeEvidenceCsv(fileName: str, header: list[str], rows: list[list[Any]]) -> str | None:
    """把证据写进 ``P002_V13_EVIDENCE_DIR``（未设 ⇒ 跳过，返回 None）。"""
    rawDir = os.environ.get(EVIDENCE_DIR_ENV)
    if not rawDir:
        return None
    directory = Path(rawDir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / fileName
    with target.open("w", encoding="utf-8", newline="") as handle:
        # ⚠️ ``lineterminator="\n"``：csv 默认写 CRLF ⇒ 落进 git 后
        # ``git diff --check`` 报「trailing whitespace」（每个行尾多一个 \r）。
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    return str(target)


# ---------------------------------------------------------------------------
# PG 侧真实行件（catalog / version / parse_run / index_run）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RealChain:
    """一次「指针 + 真实可见集合 + 批次账面」的读数快照。"""

    catalogId: int
    documentId: str
    pointerRunId: int | None
    pointerVersionId: int | None
    runIds: tuple[int, ...]
    visibleChunkIds: tuple[str, ...]
    visibleRunIds: tuple[int, ...]


async def readRealChain(
    session: Any, *, catalogId: int, topK: int = 20
) -> RealChain:
    """读指针 + **真实**检索可见集合（走生产同款过滤 ``_filterHitsByPointer``）。

    可见集合口径：真实集合全量检索（topK）→ 按 ``catalog.published_index_run_id``
    过滤 ⇒ 与生产 ``rag_service._searchDocumentsV2`` 的批次口径逐字一致。
    """
    from sqlalchemy import select

    from app.domain.document_index_models import DocumentIndexRun
    from app.domain.models import DocumentCatalog
    from app.services.rag_service import _filterHitsByPointer

    catalog = await session.get(DocumentCatalog, catalogId)
    assert catalog is not None
    await session.refresh(catalog)
    runRows = (
        (
            await session.execute(
                select(DocumentIndexRun).order_by(DocumentIndexRun.id.asc())
            )
        )
        .scalars()
        .all()
    )
    hits = realV2Search("", topK=topK)
    pointerById = {catalog.document_id: catalog.published_index_run_id}
    kept, _dropped = _filterHitsByPointer(hits, pointerById)
    return RealChain(
        catalogId=catalogId,
        documentId=catalog.document_id,
        pointerRunId=catalog.published_index_run_id,
        pointerVersionId=catalog.published_version_id,
        runIds=tuple(int(run.id) for run in runRows),
        visibleChunkIds=tuple(
            sorted(str(row.get("chunk_id")) for row in kept)
        ),
        visibleRunIds=tuple(
            sorted({int(row.get("index_run_id")) for row in kept})
        ),
    )


async def insertIndexRun(
    session: Any,
    *,
    versionId: int,
    parseRunId: int,
    runNo: int,
    expectedCount: int,
    state: str = "WRITTEN",
    embeddingModel: str | None = None,
    embeddingDimension: int | None = None,
) -> int:
    """落一行 index_run（生产同形字段；``embedding_*`` 为 0214 身份列）。

    ``embedding_model`` / ``embedding_dimension`` **缺省取当前生效身份**
    （env 默认）⇒ 批次行与生产同形（可被「换版不混用」判定放行）；
    显式传值 ⇒ 用来造「模型/维度已变」的隔离场景。
    """
    from app.config import getSettings
    from app.domain.document_index_models import DocumentIndexRun

    settings = getSettings()
    run = DocumentIndexRun(
        version_id=versionId,
        parse_run_id=parseRunId,
        run_no=runNo,
        model_id=settings.embeddingModel,
        chunk_profile="p002-v13-profile",
        expected_count=expectedCount,
        written_count=expectedCount if state != "WRITING" else 0,
        state=state,
        embedding_model=(
            embeddingModel if embeddingModel is not None else settings.embeddingModel
        ),
        embedding_dimension=(
            embeddingDimension
            if embeddingDimension is not None
            else settings.embeddingDimension
        ),
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    return int(run.id)


async def insertParseRun(session: Any, *, versionId: int) -> int:
    """落一行 parse_run（``document_index_run.parse_run_id`` 的 FK 目标）。"""
    from sqlalchemy import select

    from app.domain.document_pipeline_models import DocumentParseRun

    existing = (
        await session.execute(
            select(DocumentParseRun).where(DocumentParseRun.version_id == versionId)
        )
    ).scalars().first()
    if existing is not None:
        return int(existing.id)
    parseRun = DocumentParseRun(
        version_id=versionId,
        run_no=1,
        parser_name="p002-v13-support",
        parser_config_hash="p002-v13-hash",
        quality_status="READY",
    )
    session.add(parseRun)
    await session.commit()
    await session.refresh(parseRun)
    return int(parseRun.id)


async def insertCatalogVersion(
    session: Any,
    *,
    documentId: str,
    documentName: str,
    versionNo: int = 1,
    versionLabel: str = "v1.0",
    status: str = "PUBLISHED",
    aiContextEnabled: bool = True,
) -> tuple[int, int]:
    """落「目录 + 版本」两行，返回 ``(catalogId, versionId)``。"""
    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import DocumentCatalog

    catalog = DocumentCatalog(
        document_id=documentId,
        document_name=documentName,
        document_type="SOP",
        ai_context_enabled=aiContextEnabled,
        status="ACTIVE",
    )
    session.add(catalog)
    await session.commit()
    await session.refresh(catalog)
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=versionNo,
        version_label=versionLabel,
        source_key=f"s3://qa-knowledge-sources/{documentName}",
        status=status,
    )
    session.add(version)
    await session.commit()
    await session.refresh(version)
    return int(catalog.id), int(version.id)


async def addVersionToCatalog(
    session: Any,
    *,
    catalogId: int,
    versionNo: int,
    versionLabel: str,
    status: str = "PUBLISHED",
) -> int:
    """给既有目录**追加一个版本**（换版 B）⇒ 返回新 version id。

    ⚠️ 指针 CAS 的版本守卫取 ``MAX(document_version.id)`` ⇒ 新版本 id 必须更大
    （追加 ⇒ 自增 ⇒ 天然满足）。
    """
    from app.domain.document_pipeline_models import DocumentVersion

    version = DocumentVersion(
        catalog_id=catalogId,
        version_no=versionNo,
        version_label=versionLabel,
        source_key=f"s3://qa-knowledge-sources/{versionLabel}",
        status=status,
    )
    session.add(version)
    await session.commit()
    await session.refresh(version)
    return int(version.id)


def buildRealV2Records(
    *,
    indexRunId: int,
    documentId: str,
    versionId: int,
    parseRunId: int,
    runNo: int,
    runTag: str,
    count: int,
    overrideDocumentId: str | None = None,
    overrideVersionId: int | None = None,
    extraRows: int = 0,
) -> list[dict[str, Any]]:
    """构造**生产同形**的 v2 记录（15 字段；chunk_id 走稳定口径）。

    - ``overrideDocumentId`` / ``overrideVersionId`` ⇒ 造归属污染候选；
    - ``extraRows`` ⇒ 造「多出片段」（重复块）场景。
    """
    from app.services.chunk_splitter import VersionedChunk

    records: list[dict[str, Any]] = []
    total = count + extraRows
    for seq in range(1, total + 1):
        chunkId = f"v{versionId}r{runNo}s{seq:04d}"
        versioned = VersionedChunk(
            chunk_id=chunkId,
            text=markerText(runTag, seq),
            sequence=seq,
            block_ids=(f"blk-{runTag}-{seq:04d}",),
            page_number=seq,
            section_name=f"章节{seq}",
            paragraph_no=seq,
        )
        records.append(
            {
                "vector_id": f"i{indexRunId}s{seq:04d}",
                "document_id": overrideDocumentId or documentId,
                "version_id": (
                    overrideVersionId if overrideVersionId is not None else versionId
                ),
                "index_run_id": indexRunId,
                "parse_run_id": parseRunId,
                "block_ids": ",".join(versioned.block_ids),
                "chunk_id": chunkId,
                "chunk_text": versioned.text,
                "chunk_sequence": seq,
                "effective_date": "",
                "security_level": "",
                "page_number": versioned.page_number,
                "section_name": versioned.section_name,
                "paragraph_no": versioned.paragraph_no,
                "embedding": syntheticEmbedding(versioned.text),
            }
        )
    return records
