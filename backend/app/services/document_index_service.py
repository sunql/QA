"""文档向量索引编排（批 3a）：v1 删旧写新照旧 + v2 影子写。

三条 v1 写入路径共用本编排：

- **Worker INDEX**（``runIndexForVersion``）：DB blocks 溯源（真实 version/parse_run/index_run 全链）；
- **同步上传 / 手动向量化**（批 3b Task 8 起走**真链**）：``document_sync_index_service`` 落 ``document_version`` + ``document_parse_run`` + ``document_block`` 后，经本模块的共享核（``openShadowRunGuarded`` / ``shadowWriteV2Guarded``）写 v2 并接发布链 ⇒ catalog 指针前进 ⇒ v2 态可检索。⚠️ 批 3a 的内联哨兵路径（``runIndexInline``：内存解析直切、无 DB 块 ⇒ ``parse_run_id=0``/``version_id=0``/``block_ids=""``）**已移除**：哨兵 run 被发布链防御拒绝（``ERROR_CODE_PUBLISH_SENTINEL_REJECTED``）⇒ 指针永远 NULL ⇒ v2 态永远检索不到（A5 语料即由此路径入库）。存量哨兵 run 行的防御仍在发布链保留；
- **存量回填**（只写 v2，无 v1）：``document_backfill_service.runBackfillV2``（批 3b Task 1 迁出；共享核 ``splitAndOpenIndexRun``/``shadowWriteV2``/``markIndexRunFailed`` 仍由本模块提供）。

- **v1 契约逐字段不变**：记录构造（``buildV1ChunkRecords``）与「先删后写」顺序原样自 ``document_worker`` 迁入 —— 检索 / A5 / 密级链零变化；各路径的 v1 写由调用方自己按既有契约调用（同步路径「只插不删」、手动路径「先删后写」），编排只负责 v2 侧；
- **v2 影子写**：``splitIntoVersionedChunks``（新口径 chunk_id + block_ids 证据链）→ 落 ``document_index_run``（PENDING → WRITING → WRITTEN / FAILED）→ ``insertDocumentChunksV2``（确定性 vector_id，按 run 幂等）。v2 失败只落 FAILED + warning，**不阻塞 v1**（影子可重建）——含**前置段**（切分/落 run 的 DB 异常）：降级跳过 v2，v1 热路径零注入；
- 无版本行的存量目录（Worker 路径）：无 parse_run / index_run 可挂 ⇒ 跳过 v2（v1 照旧）。
- **悬挂清扫**（批 3b Task 6）：新 run 开启（``_openIndexRun``）时同版本遗留
  PENDING/WRITING 行统一标 FAILED（``INDEX_RUN_STALE_SUCCEDDED``，best-effort）——
  不扫全表（孤儿 sweep 归运维）；编排体 ``sweepStaleIndexRuns`` 住发布模块（红线）。

**embedding 复用**：v2 分片来自同源块重切（Worker 路径为 DB 块镜像、同步路径为同源块落库后重切），切分边界一致 ⇒ v1 已生成的 embeddings 按位复用（同文本重嵌入是纯浪费）。``_buildV2Records`` 以「数量一致 + 逐片文本相等」守卫这条隐含契约，不对齐宁可影子 FAILED，不写错位向量。

Milvus 函数与切分器**调用点经模块属性访问**（worker 同款）：测试对 ``milvus_client`` / ``chunk_splitter`` 模块属性的 monkeypatch 在调用时才解析，patch 语义与迁移前一致。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import getSettings
from app.domain.document_index_models import (
    INDEX_RUN_STATE_FAILED,
    INDEX_RUN_STATE_PENDING,
    INDEX_RUN_STATE_WRITING,
    INDEX_RUN_STATE_WRITTEN,
    DocumentIndexRun,
)
from app.domain.document_pipeline_models import DocumentBlock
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
#: v2 记录构造非 ValueError 异常失败码（构造守卫 Exception 分支）
ERROR_CODE_V2_RECORD_BUILD_FAILED = "INDEX_V2_RECORD_BUILD_FAILED"

#: runIndexForVersion 返回的 v2Status 取值（``SKIPPED`` = 无版本行，未建 index_run）
V2_STATUS_WRITTEN = "WRITTEN"
V2_STATUS_FAILED = "FAILED"
V2_STATUS_SKIPPED = "SKIPPED"

#: 哨兵 parse_run_id（v2 记录侧，Milvus INT64 媒介）：无 DB parse_run 可挂。
#: ⚠️ 批 3b Task 8 起**不再产出**该哨兵（同步路径改走真链）；常量保留供
#: 发布链防御（哨兵 run 拒绝发布）与存量哨兵行识别使用。
SENTINEL_PARSE_RUN_ID = 0


async def runIndexForVersion(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    jobId: int,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
    parseRunId: int | None = None,
    writeV1: bool = True,
) -> dict[str, Any]:
    """v1 删旧写新（契约不变）+ v2 影子写（按 index_run 批次记账）。

    ``snapshot`` 需含 document_id/version_id/effective_date/security_level；``chunks``/``embeddings`` 逐位对齐（v2 复用该向量）；``parseRunId=None``（无版本行）⇒ 跳过 v2。返回 ``{"indexRunId", "writtenCount", "v2Status"}``，``writtenCount`` 是 v2 写入条数（对账分子；SKIPPED/FAILED 为 0）。

    ``writeV1=False``（生效时间闸门，未到期版本）⇒ 跳过 v1 删旧写新（v1 集合
    无版本维度，提前写会立刻替换在服务旧版）；v2 影子写与记账照常。
    """

    versionId = snapshot.get("version_id")
    hasVersion = versionId is not None and parseRunId is not None

    indexRunId: int | None = None
    versionedChunks: list[VersionedChunk] = []
    if hasVersion:
        indexRunId, versionedChunks = await openShadowRunGuarded(
            session_factory, origin=jobId, versionId=versionId, parseRunId=parseRunId
        )
        # 前置段异常已降级（warning + 无 run 可继续）⇒ 本次按 SKIPPED 处理，
        # v1 热路径照常执行——影子失败绝不注入 v1。
        hasVersion = indexRunId is not None

    try:
        if writeV1:
            _writeV1(snapshot=snapshot, chunks=chunks, embeddings=embeddings)
    except Exception:
        if indexRunId is not None:
            await markIndexRunFailed(
                session_factory, indexRunId=indexRunId, errorCode=ERROR_CODE_V1_WRITE
            )
        raise

    if not hasVersion:
        return {"indexRunId": None, "writtenCount": 0, "v2Status": V2_STATUS_SKIPPED}

    written, status = await shadowWriteV2Guarded(
        session_factory,
        origin=jobId, snapshot=snapshot, chunks=chunks, embeddings=embeddings,
        versionedChunks=versionedChunks, indexRunId=indexRunId, parseRunId=parseRunId,
    )
    return {"indexRunId": indexRunId, "writtenCount": written, "v2Status": status}


async def shadowWriteV2Guarded(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    origin: Any,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
    versionedChunks: list[VersionedChunk],
    indexRunId: int,
    parseRunId: int,
) -> tuple[int, str]:
    """``shadowWriteV2`` 外层守卫：**收尾记账再抛 ⇒ 降级 FAILED，不回灌 v1**。

    v1 已写成功后，记账层（WRITTEN 落账 / FAILED 标记 / 构造守卫非 ValueError 分支）的二次异常只 warning + ``v2Status=FAILED``——账面停在 WRITING（被吞异常的可观测终态），v1 结果照常返回（影子红线）。
    """

    try:
        return await shadowWriteV2(
            session_factory,
            origin=origin, snapshot=snapshot, chunks=chunks, embeddings=embeddings,
            versionedChunks=versionedChunks, indexRunId=indexRunId, parseRunId=parseRunId,
        )
    except Exception as exc:  # noqa: BLE001 —— 记账抖动绝不置 job 失败退避
        logger.warning(
            "v2 影子收尾异常，降级 FAILED（v1 照常）：indexRunId=%s origin=%s err=%r",
            indexRunId,
            origin,
            exc,
        )
        return 0, V2_STATUS_FAILED


# ---------------------------------------------------------------------------
# 影子前置段共享件（Worker / 同步真链 / 回填三路径）
# ---------------------------------------------------------------------------


async def splitAndOpenIndexRun(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    parseRunId: int,
) -> tuple[int, list[VersionedChunk]]:
    """前置段共享件：DB 块重切 + 落 index_run（split→open 同序两调用单点化）。

    Worker 影子路径（``openShadowRunGuarded`` 包降级）与回填路径（``document_backfill_service.runBackfillV2`` 直接消费，**异常不降级**——回填没有 v1 热路径要保护，前置失败直接上抛、脚本计入 failed）共用本序。跨模块共享件 ⇒ 公开命名（批 3b Task 1）。
    """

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

    ⚠️ v1 契约逐字段不变（批 3a 红线）：chunk_id 仍是旧口径 ``chunk-{seq}``、字段集合 10 键、sequence 从 0 起 —— 检索/A5/密级链消费这份形状，v2 溯源字段不得混入。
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
    """v1 写入：幂等先删旧向量再插（同 document_id）。

    删旧是**写入前的最后一步**（紧贴 insert；块构建/查重失败都发生在删除
    之前 ⇒ 中途失败不会把文档变成搜不到）。终审 M-3 措辞订正：「删旧放在
    最后」易读成「删除是流程终点」，实义是「删除推迟到 insert 之前」。
    """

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

    页码/章节/段号取自落库 locator JSON（``_persistParseRun`` 写入的 ``page``/``sectionName``/``paragraphNo``），与内存块同源同值。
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


async def openShadowRunGuarded(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    origin: Any,
    versionId: int,
    parseRunId: int,
) -> tuple[int | None, list[VersionedChunk]]:
    """影子前置段（读块切分 + 落 index_run）；**任何异常降级为跳过 v2**。

    DB 抖动 / 切分 bug / ``(version_id, run_no)`` UNIQUE 撞车等都会在这里被拦下：warning + 返回 ``(None, [])`` ⇒ 调用方按 SKIPPED 处理、v1 照旧——影子前置失败**绝不注入 v1 热路径**（批 3a 红线）。行已建而未达 WRITING 的形态由 ``_openIndexRun`` 内部 best-effort 标 FAILED；行未持久化的形态无行可标，仅本处 warning（不掩盖原始异常）。
    """

    try:
        # split → open run 两调用与回填路径同序同参（Task 7 修复轮 1 单点化：
        # 委托 `splitAndOpenIndexRun`，降级语义只包在本守卫层）
        indexRunId, versionedChunks = await splitAndOpenIndexRun(
            session_factory, versionId=versionId, parseRunId=parseRunId
        )
        return indexRunId, versionedChunks
    except Exception as exc:  # noqa: BLE001 —— 影子前置失败必须与 v1 隔离
        logger.warning(
            "v2 前置段失败，本次跳过影子写（v1 照旧）：origin=%s versionId=%s"
            " parseRunId=%s err=%r",
            origin,
            versionId,
            parseRunId,
            exc,
        )
        return None, []


async def _latestRunNo(
    session_factory: async_sessionmaker[AsyncSession], *, versionId: int | None
) -> int:
    """该版本最新 index run 的 ``run_no``（无行为 0）。

    ``versionId=None``（哨兵 run，迁移 0189）按 ``version_id IS NULL`` 取全局哨兵序列——UNIQUE 索引对 NULL 天然放行，这里取号只为 chunk_id 可区分，不承担幂等职责。
    """

    async with session_factory() as session:
        stmt = (
            select(DocumentIndexRun.run_no)
            .order_by(DocumentIndexRun.run_no.desc())
            .limit(1)
        )
        stmt = stmt.where(
            DocumentIndexRun.version_id.is_(None)
            if versionId is None
            else DocumentIndexRun.version_id == versionId
        )
        latest = (await session.execute(stmt)).scalar_one_or_none()
    return latest or 0


async def _splitVersionedChunks(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    parseRunId: int,
) -> tuple[list[VersionedChunk], int]:
    """DB 块 → 版本化切分；返回（分片, 本次 index run 的 run_no）。

    ``run_no`` = 该版本最新 index run + 1（与 ``_persistParseRun`` 同款追加语义）；chunk_id 新口径 ``v{vid}r{runNo}s{seq:04d}`` 绑定它。
    """

    from app.services import chunk_splitter

    runNo = await _latestRunNo(session_factory, versionId=versionId) + 1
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

    if len(versionedChunks) != len(chunks) or len(versionedChunks) != len(embeddings):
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


def _normalizedBlockIds(blockIds: tuple[str, ...]) -> str:
    """block_ids join 归一：**无任何非空 id**（多空块聚合产纯逗号）⇒ 空哨兵 ``""``。

    三处声明的哨兵契约统一（chunk_splitter / milvus_client / 本模块）：``""`` = 无 DB 块证据——``(",").join(["", ""])`` 之类纯逗号结果不得冒充哨兵；3b 消费方判「内联/同步路径哨兵」以 ``parse_run_id == 0`` 优先。
    """

    joined = ",".join(blockIds)
    return "" if not any(blockIds) else joined


def _buildV2Records(
    *,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
    versionedChunks: list[VersionedChunk],
    indexRunId: int,
    parseRunId: int,
) -> list[dict[str, Any]]:
    """v2 记录构造（15 字段对齐 ``insertDocumentChunksV2`` 契约；block_ids 归一）。"""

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
            "block_ids": _normalizedBlockIds(versioned.block_ids),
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
    origin: Any,
    indexRunId: int,
    errorCode: str,
    exc: Exception | None,
) -> tuple[int, str]:
    """影子失败统一出口：warning + index_run FAILED，不阻塞 v1。"""

    logger.warning(
        "v2 影子写失败（不阻塞 v1）：indexRunId=%s origin=%s code=%s err=%r",
        indexRunId,
        origin,
        errorCode,
        exc,
    )
    await markIndexRunFailed(
        session_factory, indexRunId=indexRunId, errorCode=errorCode
    )
    return 0, V2_STATUS_FAILED


async def _buildV2RecordsGuarded(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    origin: Any,
    indexRunId: int,
    recordKwargs: dict[str, Any],
) -> list[dict[str, Any]] | None:
    """构造 v2 记录；构造异常（对齐守卫 / 其他）⇒ 落 FAILED 并返回 ``None``。"""

    try:
        return _buildV2Records(indexRunId=indexRunId, **recordKwargs)
    except ValueError as exc:
        await _failV2(
            session_factory,
            origin=origin,
            indexRunId=indexRunId,
            errorCode=ERROR_CODE_V2_CHUNK_MISALIGN,
            exc=exc,
        )
        return None
    except Exception as exc:  # noqa: BLE001 —— 非 ValueError 构造异常同样降级
        await _failV2(
            session_factory,
            origin=origin,
            indexRunId=indexRunId,
            errorCode=ERROR_CODE_V2_RECORD_BUILD_FAILED,
            exc=exc,
        )
        return None


async def shadowWriteV2(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    origin: Any,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
    versionedChunks: list[VersionedChunk],
    indexRunId: int,
    parseRunId: int,
) -> tuple[int, str]:
    """v2 影子写：失败落 FAILED + warning，**不阻塞 v1**（异常不向上抛）。

    ``parseRunId`` 传真值（Worker / 同步真链 / 回填三路径的 DB parse_run id）
    ⇒ v2 记录带真溯源。传哨兵 0 仅用于**存量**哨兵批次的兼容识别（批 3b
    Task 8 起不再新产哨兵——同步路径已改走真链，见模块 docstring）。
    """

    from functools import partial

    from app.infrastructure.milvus_client import insertDocumentChunksV2

    fail = partial(_failV2, session_factory, origin=origin, indexRunId=indexRunId)
    records = await _buildV2RecordsGuarded(
        session_factory,
        origin=origin,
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
    versionId: int | None,
    parseRunId: int | None,
    runNo: int,
    expectedCount: int,
) -> int:
    """落 index_run：PENDING 先提交拿 id，再独立事务置 WRITING（两态可观测）。

    ``versionId/parseRunId`` 传 ``None`` 即内联路径哨兵 run（迁移 0189）。WRITING 落定失败 / PENDING 模糊提交 ⇒ best-effort 标 FAILED 后重抛；id 未知（行未持久化）由调用方降级兜底。
    """

    if versionId is not None:
        # 新 run 开启前清扫同版本悬挂行（Worker/内联/回填三路径共经本口；
        # sweepStaleIndexRuns 实现住发布模块——本文件 800 行红线，文件尾 re-export）
        await sweepStaleIndexRuns(session_factory, versionId=versionId)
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
            # best-effort：markIndexRunFailed 自身只 warning 不抛（终审修复轮）。
            await markIndexRunFailed(
                session_factory,
                indexRunId=runId,
                errorCode=ERROR_CODE_V2_PREP_FAILED,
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


async def markIndexRunFailed(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    indexRunId: int,
    errorCode: str,
) -> None:
    """终态 FAILED + error_code；**best-effort**：行不存在或 DB 抖动只 warning。

    标记动作自身绝不抛（标记失败只 warning）——调用方多在「已有原始异常待重抛 / 影子收尾」的路径上，二次异常会掩盖真相或回灌 v1 热路径。
    """

    try:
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
    except Exception as exc:  # noqa: BLE001 —— 标记失败只 warning，不掩盖原始异常
        logger.warning(
            "index_run 标 FAILED 失败（best-effort）：id=%s code=%s err=%r",
            indexRunId,
            errorCode,
            exc,
        )


def _chunkProfile() -> str:
    """切分配置指纹（调用点经模块属性访问，保持 monkeypatch 语义）。"""

    from app.services import chunk_splitter

    return chunk_splitter.parseConfigHash()



# ---------------------------------------------------------------------------
# 发布链（批 3b Task 3）：兼容 re-export
# ---------------------------------------------------------------------------

# 发布编排独立成模块（本文件守 ≤800 红线，批 3b Task 1 裁决口径）；此处
# re-export 保持 brief 口径的消费面（`from app.services.document_index_service
# import verifyAndPublishIndexRun`）不变。编排体见
# `app/services/document_index_publish_service.py`。
from app.services.document_index_publish_service import (  # noqa: E402, F401
    ERROR_CODE_INDEX_RUN_STALE,
    ERROR_CODE_PUBLISH_RECONCILE_ERROR,
    ERROR_CODE_PUBLISH_RECONCILE_MISMATCH,
    ERROR_CODE_PUBLISH_SENTINEL_REJECTED,
    RECONCILE_ATTEMPTS,
    RECONCILE_RETRY_INTERVAL_SECONDS,
    RETAINED_VERIFIED_RUNS,
    sweepStaleIndexRuns,
    verifyAndPublishIndexRun,
)
