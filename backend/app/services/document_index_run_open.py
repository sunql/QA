"""index_run 的「开启段」（切分 + 开批次 + 撞车重试）。

**为什么独立成模块**（P0-02 T03）：``document_index_service`` 守 ≤800 行红线
（批 3b Task 1 裁决），而 P0-02 又给它加了 CAS / 撞车重试 / 状态读数 ⇒ 把
「开批次」这一自足的关注点整体搬到这里，原文件回到红线内。

本模块的职责：
- 读 DB 块 → 版本化切分（``chunk_splitter.splitIntoVersionedChunks``）；
- 落一行 ``document_index_run``（PENDING → WRITING）；
- ``run_no`` 撞车（UNIQUE）时**重取号重试**，而不是整批丢弃；
- 供诊断用的 index_run 状态读数。

⚠️ **chunk_id 口径**（与对账共用）：``v{versionId}r{runNo}s{seq:04d}``，seq 从 1 起
⇒ 批次行上的 ``version_id`` + ``run_no`` + ``expected_count`` **完全决定**该批应
有的 chunk_id 集合（发布链的对账据此逐条比对）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import getSettings
from app.domain.document_index_models import (
    INDEX_RUN_STATE_PENDING,
    INDEX_RUN_STATE_WRITING,
    DocumentIndexRun,
)
from app.domain.document_pipeline_models import DocumentBlock
from app.services.chunk_splitter import SplitSource, VersionedChunk
from app.services.model_gateway.embedding_identity import (
    resolveCurrentEmbeddingIdentity,
)

logger = logging.getLogger(__name__)

#: ``run_no`` 撞车（UNIQUE）时的重取号重试上限（P0-02 T03）。
_RUN_NO_COLLISION_RETRIES = 3

#: v2 影子写失败码（开 run 阶段用；与 index_service 的同名常量同值）。
ERROR_CODE_V2_PREP_FAILED = "INDEX_V2_PREP_FAILED"

#: 悬挂清扫终态码（与发布模块同值；用于「只复活被清扫误杀的批次」判定）。
ERROR_CODE_INDEX_RUN_STALE = "INDEX_RUN_STALE_SUCCEDDED"


def _chunkProfileOf() -> str:
    """切分配置指纹（与 ``document_index_service._chunkProfile`` 同源实现）。

    这里不 import 那个模块（会形成循环）⇒ 复制一份 3 行实现；改动时两处同步。
    """
    from app.services import chunk_splitter

    return chunk_splitter.parseConfigHash()


async def splitAndOpenIndexRun(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    parseRunId: int,
) -> tuple[int, list[VersionedChunk]]:
    """前置段共享件：DB 块重切 + 落 index_run（split→open 同序两调用单点化）。

    Worker 影子路径（``openShadowRunGuarded`` 包降级）与回填路径（``document_backfill_service.runBackfillV2`` 直接消费，**异常不降级**——回填没有 v1 热路径要保护，前置失败直接上抛、脚本计入 failed）共用本序。跨模块共享件 ⇒ 公开命名（批 3b Task 1）。

    **P0-02 T03：``run_no`` 撞车时重取号重试**（而不是整批丢弃）。``run_no`` 是
    「读最大值 + 1」的读后写 ⇒ 两个并发开启者可能取到同一个号（UNIQUE 撞车）。
    原行为：撞车即整批失败（Worker 降级 SKIPPED / 回填计 failed）⇒ **一次
    并发就把这一批索引整个丢掉**。现行为：撞 UNIQUE ⇒ 重取号重试（上限
    :data:`_RUN_NO_COLLISION_RETRIES` 次），只有连续撞车才上抛。
    """

    lastError: Exception | None = None
    for _attempt in range(1, _RUN_NO_COLLISION_RETRIES + 1):
        versionedChunks, runNo = await _splitVersionedChunks(
            session_factory, versionId=versionId, parseRunId=parseRunId
        )
        try:
            indexRunId = await _openIndexRun(
                session_factory,
                versionId=versionId,
                parseRunId=parseRunId,
                runNo=runNo,
                expectedCount=len(versionedChunks),
            )
            return indexRunId, versionedChunks
        except IntegrityError as exc:
            # 只在 **UNIQUE 撞车**（run_no 已被别人取走）时重试；其它完整性错误
            # （如 FK 失效）重试无意义 ⇒ 直接上抛。
            if not _isRunNoCollision(exc):
                raise
            lastError = exc
            logger.warning(
                "index_run run_no 撞车（并发开启），重取号重试：versionId=%s runNo=%s",
                versionId,
                runNo,
            )
    assert lastError is not None
    raise lastError


# ---------------------------------------------------------------------------
# v1（契约原样迁入，不改一字段）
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







def _isRunNoCollision(exc: IntegrityError) -> bool:
    """该完整性错误是否为 ``(version_id, run_no)`` UNIQUE 撞车。

    只认两种形态：PostgreSQL 的 ``duplicate key value violates unique constraint
    "uq_document_index_run_no"`` 与 SQLite 的 ``UNIQUE constraint failed:
    document_index_run.version_id, document_index_run.run_no``。
    """
    message = str(getattr(exc, "orig", exc)).lower()
    return (
        "uq_document_index_run_no" in message
        or (
            "unique constraint failed" in message
            and "run_no" in message
        )
    )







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
        # 清扫实现住发布模块（惰性 import：发布模块文件尾再 import 本模块 ⇒ 顶层会成环）
        from app.services.document_index_publish_service import sweepStaleIndexRuns

        await sweepStaleIndexRuns(session_factory, versionId=versionId)
    runId: int | None = None
    try:
        async with session_factory() as session:
            # P1-07（T06）：记录**实际激活的** embedding 模型身份。此前
            # ``model_id`` 填的是 env 默认模型名，不是真正建向量时用的模型
            # ⇒ 索引行无法判定归属哪个模型，换版后旧索引会被静默混用。
            embeddingIdentity = await resolveCurrentEmbeddingIdentity(session)
            run = DocumentIndexRun(
                version_id=versionId, parse_run_id=parseRunId, run_no=runNo,
                model_id=getSettings().embeddingModel, chunk_profile=_chunkProfileOf(),
                expected_count=expectedCount, written_count=0,
                state=INDEX_RUN_STATE_PENDING,
                embedding_model=embeddingIdentity.modelName,
                embedding_dimension=embeddingIdentity.dimension,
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
            from app.services.document_index_service import markIndexRunFailed

            await markIndexRunFailed(
                session_factory,
                indexRunId=runId,
                errorCode=ERROR_CODE_V2_PREP_FAILED,
            )
        raise


@dataclass(frozen=True)
class _RunStateView:
    """index_run 的状态投影（诊断用）。"""

    state: str | None
    errorCode: str | None


async def readRunState(
    session: AsyncSession, indexRunId: int
) -> _RunStateView:
    """读 index_run 的当前 state/error_code（诊断用）。"""
    row = (
        await session.execute(
            select(DocumentIndexRun.state, DocumentIndexRun.error_code).where(
                DocumentIndexRun.id == indexRunId
            )
        )
    ).first()
    if row is None:
        return _RunStateView(state=None, errorCode=None)
    return _RunStateView(state=row[0], errorCode=row[1])


