"""文档向量索引编排（批 3a Task 5）：v1 删旧写新照旧 + v2 影子写。

Worker INDEX 段（后续 Task 6 的手动向量化/同步上传路径）共用本编排：

- **v1 契约逐字段不变**：记录构造（``buildV1ChunkRecords``）与「先删后写」
  顺序原样自 ``document_worker`` 迁入 —— 检索 / A5 / 密级链零变化；
- **v2 影子写**：读 DB 块（按 parse_run，order by block_no）→
  ``splitIntoVersionedChunks``（新口径 chunk_id + block_ids 证据链）→ 落
  ``document_index_run``（PENDING → WRITING → WRITTEN / FAILED）→
  ``insertDocumentChunksV2``（确定性 vector_id，按 run 幂等）。
  v2 失败只落 FAILED + warning，**不阻塞 v1**（影子可重建）——含**前置段**
  （读块/切分/落 run 的 DB 异常）：降级跳过 v2，v1 热路径零注入；
- 无版本行的存量目录：无 parse_run / index_run 可挂 ⇒ 跳过 v2（v1 照旧）。

**embedding 复用**：v2 分片来自 DB 块重切，而 DB 块就是 worker 内存块的
落库镜像（同文本同序同定位符）⇒ 切分边界一致 ⇒ v1 已生成的 embeddings
按位复用（同文本重嵌入是纯浪费）。``_buildV2Records`` 以「数量一致 +
逐片文本相等」守卫这条隐含契约，不对齐宁可影子 FAILED，不写错位向量。

Milvus 函数与切分器**调用点经模块属性访问**（worker 同款）：测试对
``milvus_client`` / ``chunk_splitter`` 模块属性的 monkeypatch 在调用时才
解析，patch 语义与迁移前一致。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import getSettings
from app.domain.document_pipeline_models import (
    INDEX_RUN_STATE_FAILED,
    INDEX_RUN_STATE_PENDING,
    INDEX_RUN_STATE_WRITING,
    INDEX_RUN_STATE_WRITTEN,
    DocumentBlock,
    DocumentIndexRun,
)
from app.services.chunk_splitter import SplitSource, VersionedChunk

logger = logging.getLogger(__name__)

#: v2 影子写失败码（index_run.error_code；与 job 级 DOCUMENT_PIPELINE_FAILED 区分）
ERROR_CODE_V2_SHADOW_WRITE = "INDEX_V2_SHADOW_WRITE_FAILED"
#: v1 写入失败码（v1 失败会向上抛给 Worker 走批 0 退避，但 index_run 不留悬挂 WRITING）
ERROR_CODE_V1_WRITE = "INDEX_V1_WRITE_FAILED"
#: v2/v1 切分对齐守卫失败码
ERROR_CODE_V2_CHUNK_MISALIGN = "INDEX_V2_CHUNK_MISALIGNED"
#: 写后对账（written ≠ expected）失败码
ERROR_CODE_V2_RECONCILE = "INDEX_V2_RECONCILE_MISMATCH"
#: 影子前置段失败码（读块/切分/落 run 异常；行已建时落，未建只 warning）
ERROR_CODE_V2_PREP_FAILED = "INDEX_V2_PREP_FAILED"

#: runIndexForVersion 返回的 v2Status 取值（``SKIPPED`` = 无版本行，未建 index_run）
V2_STATUS_WRITTEN = "WRITTEN"
V2_STATUS_FAILED = "FAILED"
V2_STATUS_SKIPPED = "SKIPPED"


async def runIndexForVersion(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    jobId: int,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
    parseRunId: int | None = None,
) -> dict[str, Any]:
    """v1 删旧写新（契约不变）+ v2 影子写（按 index_run 批次记账）。

    参数：``snapshot`` 需含 ``document_id``/``version_id``/``effective_date``/
    ``security_level``；``chunks``/``embeddings`` 是 v1 路径产物且逐位对齐
    （v2 复用该向量）；``parseRunId=None``（无版本行存量目录）⇒ 跳过 v2。

    返回 ``{"indexRunId", "writtenCount", "v2Status"}``，``writtenCount``
    是 **v2** 写入条数（对账分子；SKIPPED/FAILED 为 0）。
    """

    versionId = snapshot.get("version_id")
    hasVersion = versionId is not None and parseRunId is not None

    indexRunId: int | None = None
    versionedChunks: list[VersionedChunk] = []
    if hasVersion:
        indexRunId, versionedChunks = await _openShadowRunGuarded(
            session_factory, jobId=jobId, versionId=versionId, parseRunId=parseRunId
        )
        # 前置段异常已降级（warning + 无 run 可继续）⇒ 本次按 SKIPPED 处理，
        # v1 热路径照常执行——影子失败绝不注入 v1。
        hasVersion = indexRunId is not None

    try:
        _writeV1(snapshot=snapshot, chunks=chunks, embeddings=embeddings)
    except Exception:
        if indexRunId is not None:
            await _markIndexRunFailed(
                session_factory, indexRunId=indexRunId, errorCode=ERROR_CODE_V1_WRITE
            )
        raise

    if not hasVersion:
        return {"indexRunId": None, "writtenCount": 0, "v2Status": V2_STATUS_SKIPPED}

    written, status = await _shadowWriteV2(
        session_factory,
        jobId=jobId, snapshot=snapshot, chunks=chunks, embeddings=embeddings,
        versionedChunks=versionedChunks, indexRunId=indexRunId, parseRunId=parseRunId,
    )
    return {"indexRunId": indexRunId, "writtenCount": written, "v2Status": status}


# ---------------------------------------------------------------------------
# v1（契约原样迁入，不改一字段）
# ---------------------------------------------------------------------------


def buildV1ChunkRecords(
    *,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
) -> list[dict[str, Any]]:
    """chunk + embedding → Milvus 记录（与 ``vectorize_document_service`` 同形状）。

    ⚠️ v1 契约逐字段不变（批 3a 红线）：chunk_id 仍是旧口径
    ``chunk-{seq}``、字段集合 10 键、sequence 从 0 起 —— 检索/A5/密级链
    消费这份形状，v2 溯源字段不得混入。
    """

    return [
        {
            "document_id": snapshot["document_id"],
            "chunk_id": chunk.chunk_id,
            "chunk_text": chunk.text,
            "chunk_sequence": chunk.sequence,
            "effective_date": snapshot["effective_date"],
            "security_level": snapshot["security_level"],
            "page_number": chunk.metadata.get("page_number"),
            "section_name": chunk.metadata.get("section_name"),
            "paragraph_no": chunk.metadata.get("paragraph_no"),
            "embedding": embedding,
        }
        for chunk, embedding in zip(chunks, embeddings, strict=True)
    ]


def _writeV1(
    *, snapshot: dict[str, Any], chunks: list[Any], embeddings: list[Any]
) -> int:
    """v1 写入：幂等先删旧向量再插（同 document_id），删旧放在最后（失败不半途）。"""

    from app.infrastructure.milvus_client import (
        deleteDocumentChunks,
        insertDocumentChunks,
        queryDocumentChunks,
    )

    records = buildV1ChunkRecords(
        snapshot=snapshot, chunks=chunks, embeddings=embeddings
    )
    if queryDocumentChunks(snapshot["document_id"]):
        deleteDocumentChunks(snapshot["document_id"])
    insertDocumentChunks(records)
    return len(records)


# ---------------------------------------------------------------------------
# v2 影子写
# ---------------------------------------------------------------------------


async def _loadSplitSources(
    session_factory: async_sessionmaker[AsyncSession], *, parseRunId: int
) -> list[SplitSource]:
    """读 DB 块（order by block_no）映射切分输入；样板块在映射前过滤。

    页码/章节/段号取自落库 locator JSON（``_persistParseRun`` 写入的
    ``page``/``sectionName``/``paragraphNo``），与内存块同源同值。
    """

    async with session_factory() as session:
        rows = (
            (
                await session.execute(
                    select(DocumentBlock)
                    .where(DocumentBlock.parse_run_id == parseRunId)
                    .order_by(DocumentBlock.block_no)
                )
            )
            .scalars()
            .all()
        )
    sources: list[SplitSource] = []
    for row in rows:
        if row.is_boilerplate:
            continue
        locator = row.locator if isinstance(row.locator, dict) else {}
        sources.append(
            SplitSource(
                block_id=row.block_id or "",
                text=row.text or "",
                page_number=locator.get("page"),
                section_name=locator.get("sectionName"),
                paragraph_no=locator.get("paragraphNo"),
            )
        )
    return sources


async def _openShadowRunGuarded(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    jobId: int,
    versionId: int,
    parseRunId: int,
) -> tuple[int | None, list[VersionedChunk]]:
    """影子前置段（读块切分 + 落 index_run）；**任何异常降级为跳过 v2**。

    DB 抖动 / 切分 bug / ``(version_id, run_no)`` UNIQUE 撞车等都会在这里
    被拦下：warning + 返回 ``(None, [])`` ⇒ 调用方按 SKIPPED 处理、v1 照旧
    ——影子前置失败**绝不注入 v1 热路径**（批 3a 红线）。行已建而未达
    WRITING 的形态由 ``_openIndexRun`` 内部 best-effort 标 FAILED；行未
    持久化的形态无行可标，仅本处 warning（不掩盖原始异常）。
    """

    try:
        versionedChunks, runNo = await _splitVersionedChunks(
            session_factory, versionId=versionId, parseRunId=parseRunId
        )
        indexRunId = await _openIndexRun(
            session_factory,
            versionId=versionId,
            parseRunId=parseRunId,
            runNo=runNo,
            expectedCount=len(versionedChunks),
        )
        return indexRunId, versionedChunks
    except Exception as exc:  # noqa: BLE001 —— 影子前置失败必须与 v1 隔离
        logger.warning(
            "v2 前置段失败，本次跳过影子写（v1 照旧）：job=%s versionId=%s"
            " parseRunId=%s err=%r",
            jobId,
            versionId,
            parseRunId,
            exc,
        )
        return None, []


async def _splitVersionedChunks(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    parseRunId: int,
) -> tuple[list[VersionedChunk], int]:
    """DB 块 → 版本化切分；返回（分片, 本次 index run 的 run_no）。

    ``run_no`` = 该版本最新 index run + 1（与 ``_persistParseRun`` 同款
    追加语义）；chunk_id 新口径 ``v{vid}r{runNo}s{seq:04d}`` 绑定它。
    """

    from app.services import chunk_splitter

    async with session_factory() as session:
        latest = (
            (
                await session.execute(
                    select(DocumentIndexRun)
                    .where(DocumentIndexRun.version_id == versionId)
                    .order_by(DocumentIndexRun.run_no.desc())
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )
    runNo = (latest.run_no + 1) if latest else 1
    sources = await _loadSplitSources(session_factory, parseRunId=parseRunId)
    chunks = chunk_splitter.splitIntoVersionedChunks(
        sources, versionId=versionId, runNo=runNo
    )
    return chunks, runNo


def _assertChunksAligned(
    *,
    chunks: list[Any],
    embeddings: list[Any],
    versionedChunks: list[VersionedChunk],
) -> None:
    """对齐守卫：数量一致且逐片文本相等才允许复用 v1 embedding。

    违反即 ``ValueError``（调用方转 index_run FAILED，不写错位向量）。
    """

    if (
        len(versionedChunks) != len(chunks)
        or len(versionedChunks) != len(embeddings)
    ):
        raise ValueError(
            f"v2/v1 切分数量不对齐：v2={len(versionedChunks)} "
            f"v1={len(chunks)} embeddings={len(embeddings)}"
        )
    for versioned, v1Chunk in zip(versionedChunks, chunks, strict=True):
        if versioned.text != v1Chunk.text:
            raise ValueError(
                f"v2/v1 切分文本不对齐：seq={versioned.sequence} "
                f"v2={versioned.text[:50]!r} v1={v1Chunk.text[:50]!r}"
            )


def _buildV2Records(
    *,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
    versionedChunks: list[VersionedChunk],
    indexRunId: int,
    parseRunId: int,
) -> list[dict[str, Any]]:
    """v2 记录构造（15 字段对齐 ``insertDocumentChunksV2`` 契约）。"""

    _assertChunksAligned(
        chunks=chunks, embeddings=embeddings, versionedChunks=versionedChunks
    )
    return [
        {
            "vector_id": f"i{indexRunId}s{versioned.sequence:04d}",
            "document_id": snapshot["document_id"],
            "version_id": snapshot["version_id"],
            "index_run_id": indexRunId,
            "parse_run_id": parseRunId,
            "block_ids": ",".join(versioned.block_ids),
            "chunk_id": versioned.chunk_id,
            "chunk_text": versioned.text,
            "chunk_sequence": versioned.sequence,
            "effective_date": snapshot["effective_date"],
            "security_level": snapshot["security_level"],
            "page_number": versioned.page_number,
            "section_name": versioned.section_name,
            "paragraph_no": versioned.paragraph_no,
            "embedding": embedding,
        }
        for versioned, _v1Chunk, embedding in zip(
            versionedChunks, chunks, embeddings, strict=True
        )
    ]


async def _failV2(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    jobId: int,
    indexRunId: int,
    errorCode: str,
    exc: Exception | None,
) -> tuple[int, str]:
    """影子失败统一出口：warning + index_run FAILED，不阻塞 v1。"""

    logger.warning(
        "v2 影子写失败（不阻塞 v1）：indexRunId=%s job=%s code=%s err=%r",
        indexRunId,
        jobId,
        errorCode,
        exc,
    )
    await _markIndexRunFailed(
        session_factory, indexRunId=indexRunId, errorCode=errorCode
    )
    return 0, V2_STATUS_FAILED


async def _buildV2RecordsGuarded(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    jobId: int,
    indexRunId: int,
    recordKwargs: dict[str, Any],
) -> list[dict[str, Any]] | None:
    """构造 v2 记录；对齐守卫失败 ⇒ 落 FAILED 并返回 ``None``（影子不阻塞）。"""

    try:
        return _buildV2Records(indexRunId=indexRunId, **recordKwargs)
    except ValueError as exc:
        await _failV2(
            session_factory,
            jobId=jobId,
            indexRunId=indexRunId,
            errorCode=ERROR_CODE_V2_CHUNK_MISALIGN,
            exc=exc,
        )
        return None


async def _shadowWriteV2(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    jobId: int,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
    versionedChunks: list[VersionedChunk],
    indexRunId: int,
    parseRunId: int,
) -> tuple[int, str]:
    """v2 影子写：失败落 FAILED + warning，**不阻塞 v1**（异常不向上抛）。"""

    from functools import partial

    from app.infrastructure.milvus_client import insertDocumentChunksV2

    fail = partial(_failV2, session_factory, jobId=jobId, indexRunId=indexRunId)
    records = await _buildV2RecordsGuarded(
        session_factory,
        jobId=jobId,
        indexRunId=indexRunId,
        recordKwargs={
            "snapshot": snapshot,
            "chunks": chunks,
            "embeddings": embeddings,
            "versionedChunks": versionedChunks,
            "parseRunId": parseRunId,
        },
    )
    if records is None:
        return 0, V2_STATUS_FAILED

    try:
        written = insertDocumentChunksV2(records)
    except Exception as exc:  # noqa: BLE001 —— 影子写失败必须与 v1 隔离
        return await fail(errorCode=ERROR_CODE_V2_SHADOW_WRITE, exc=exc)

    if written != len(records):
        return await fail(errorCode=ERROR_CODE_V2_RECONCILE)
    await _completeIndexRun(
        session_factory, indexRunId=indexRunId, writtenCount=written
    )
    return written, V2_STATUS_WRITTEN


# ---------------------------------------------------------------------------
# index_run 记账
# ---------------------------------------------------------------------------


async def _openIndexRun(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    parseRunId: int,
    runNo: int,
    expectedCount: int,
) -> int:
    """落 index_run：PENDING 先提交拿 id，再独立事务置 WRITING（两态可观测）。

    WRITING 落定失败 / PENDING 模糊提交 ⇒ best-effort 标 FAILED（id 已知就
    标，不留悬挂）后重抛原始异常；id 未知（行未持久化）由调用方降级兜底。
    """

    runId: int | None = None
    try:
        async with session_factory() as session:
            run = DocumentIndexRun(
                version_id=versionId, parse_run_id=parseRunId, run_no=runNo,
                model_id=getSettings().embeddingModel, chunk_profile=_chunkProfile(),
                expected_count=expectedCount, written_count=0,
                state=INDEX_RUN_STATE_PENDING,
            )
            session.add(run)
            await session.flush()
            runId = run.id
            await session.commit()
        async with session_factory() as session:
            run = await session.get(DocumentIndexRun, runId)
            if run is None:
                raise RuntimeError(f"index_run PENDING 重查为空：id={runId}")
            run.state = INDEX_RUN_STATE_WRITING
            await session.commit()
        return runId
    except Exception:
        if runId is not None:
            try:
                await _markIndexRunFailed(
                    session_factory,
                    indexRunId=runId,
                    errorCode=ERROR_CODE_V2_PREP_FAILED,
                )
            except Exception as markExc:  # noqa: BLE001 —— 不掩盖原始异常
                logger.warning(
                    "index_run 标 FAILED 失败（不掩盖原始异常）：id=%s err=%r",
                    runId,
                    markExc,
                )
        raise


async def _completeIndexRun(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    indexRunId: int,
    writtenCount: int,
) -> None:
    """对账通过 ⇒ WRITTEN + written_count 落值。"""

    async with session_factory() as session:
        run = await session.get(DocumentIndexRun, indexRunId)
        if run is None:
            logger.warning("index_run 重查为空，无法落 WRITTEN：id=%s", indexRunId)
            return
        run.state = INDEX_RUN_STATE_WRITTEN
        run.written_count = writtenCount
        await session.commit()


async def _markIndexRunFailed(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    indexRunId: int,
    errorCode: str,
) -> None:
    """终态 FAILED + error_code；行不存在只记警告（不掩盖原始失败）。"""

    async with session_factory() as session:
        run = await session.get(DocumentIndexRun, indexRunId)
        if run is None:
            logger.warning(
                "index_run 重查为空，无法标记失败：id=%s code=%s",
                indexRunId,
                errorCode,
            )
            return
        run.state = INDEX_RUN_STATE_FAILED
        run.error_code = errorCode
        await session.commit()


def _chunkProfile() -> str:
    """切分配置指纹（调用点经模块属性访问，保持 monkeypatch 语义）。"""

    from app.services import chunk_splitter

    return chunk_splitter.parseConfigHash()
