"""v2 存量回填脚本（批 3a Task 7）——从 DB blocks 重嵌入写 v2 影子集合。

背景：v2 影子写（``document_embeddings_v2`` + ``document_index_run`` 记账）
在批 3a 才上线，**存量文档**（批 2a 之后入库、有 parse_run + blocks，但在
Worker 影子写之前索引）没有 v2 数据。本脚本按用户裁决的回填策略补齐：

- 逐 catalog：有 parse_run（READY）+ blocks ⇒ 读块 → 版本化切分
  （``document_backfill_service.runBackfillV2`` 编排：落 index_run → 批量
  embedding → 写 v2，**只写 v2 不碰 v1**）；
- 无 parse_run / 无 blocks（批 2a 前入库）⇒ 记「待补解析」清单跳过
  （这些文档需先重走解析管线，回填无源可切）；
- 幂等（两层）：按 version 已有**真链** WRITTEN index_run 跳过（不重复建
  run；``parse_run_id IS NOT NULL``——内联哨兵 run 不算已回填，批 3b I3，
  存在哨兵的版本照常重嵌入并以 ``skipped_sentinel_run`` 记账）；
  v2 侧 ``insertDocumentChunksV2`` 按 ``vector_id`` upsert 天然幂等（Task 4）；
- embedding 走既有 provider（``EmbeddingService.embedWithUsage`` 批量）；
  失败 ⇒ index_run 终态 FAILED（``INDEX_V2_EMBED_FAILED``）+ 计入 failed，
  重跑取新 run_no 自愈。

用法（在 ``backend/`` 下，使用项目 venv）：

    python -m scripts.backfill_document_embeddings_v2 [--dry-run] [--catalog-id N]

退出码：0 全部处理 / 1 有失败 / 2 无候选（目录集合为空）。

形态参照 ``scripts/eval/sample_report.py``（``_loadLocalEnv``）与
``scripts/seed_document_type_dictionary.py``（幂等语义 + RuntimeError fail-fast）。
编排逻辑**零复制**：复用 ``document_index_service`` 的共享件
（``splitAndOpenIndexRun``——内聚 ``_loadSplitSources``/``splitIntoVersionedChunks``/
``_openIndexRun``——与 ``shadowWriteV2``，批 3b Task 1 起公开命名），
经公开入口 ``runBackfillV2``（``document_backfill_service``）消费。
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)

_SCRIPT_DIR = Path(__file__).resolve().parent
# 脚本在 backend/scripts/ 下 ⇒ backend 根是上一级（parents[1] 是仓库根，
# .env 在仓库根不存在 ⇒ 加载静默 no-op —— 终审修复轮 F3 修正）。
_BACKEND_ROOT = _SCRIPT_DIR.parent

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_NO_CANDIDATES = 2

#: 「待补解析」原因码（pending 清单 reason 字段）
REASON_NO_PUBLISHED_VERSION = "no_published_version"
REASON_NO_PARSE_RUN = "no_parse_run"
REASON_NO_BLOCKS = "no_blocks"
#: 哨兵 WRITTEN run 记账原因码（批 3b I3）：内联批次（parse_run_id NULL）
#: 不作为幂等凭据 ⇒ 被「跳过」的是**哨兵行**（不作已回填证据），该版本照常
#: 走真链重嵌入；条目进 ``BackfillOutcome.sentinelSuperseded`` 供摘要可观测。
REASON_SKIPPED_SENTINEL_RUN = "skipped_sentinel_run"

_EMBEDDING_PROGRESS_EVERY = 20  # 每处理 N 个目录打一条进度日志


@dataclass(frozen=True)
class PendingEntry:
    """待补解析清单条目（无 parse_run / 无 blocks，回填无源可切）。

    ``reason`` 亦承载哨兵接替记账（``skipped_sentinel_run``，进
    ``sentinelSuperseded``）——同款三元组形状，不另设 dataclass。
    """

    catalogId: int
    documentId: str
    reason: str


@dataclass(frozen=True)
class FailedEntry:
    """回填失败条目（embedding 异常 / v2 写失败；index_run 已落终态）。"""

    catalogId: int
    documentId: str
    error: str


@dataclass(frozen=True)
class Candidate:
    """可回填目录：已发布版本 + READY parse_run（blocks 在切分段读）。"""

    catalogId: int
    documentId: str
    versionId: int
    parseRunId: int
    effectiveDate: str
    securityLevel: str


@dataclass(frozen=True)
class BackfillOutcome:
    """一次回填运行的统计（``runBackfill`` 返回值）。"""

    scanned: int = 0
    #: 成功回填（v2Status == WRITTEN）的目录数
    processed: int = 0
    #: 本次写入 v2 的分片总数
    writtenChunks: int = 0
    #: 已有 WRITTEN run ⇒ 幂等跳过的目录数
    skippedWritten: int = 0
    #: 存在哨兵 WRITTEN run（parse_run_id NULL）而被真链回填接替的目录清单
    #: （reason=``skipped_sentinel_run``；哨兵行不作幂等凭据——批 3b I3）
    sentinelSuperseded: tuple[PendingEntry, ...] = ()
    #: dry-run 模式下「将会回填」的目录数（不写任何数据）
    wouldBackfill: int = 0
    dryRun: bool = False
    pending: tuple[PendingEntry, ...] = ()
    failed: tuple[FailedEntry, ...] = ()


def resolveExitCode(outcome: BackfillOutcome) -> int:
    """退出码映射：无候选 2 / 有失败 1 / 全部处理（含待补+跳过）0。"""

    if outcome.scanned == 0:
        return EXIT_NO_CANDIDATES
    if outcome.failed:
        return EXIT_FAILED
    return EXIT_OK


# ---------------------------------------------------------------------------
# 候选解析
# ---------------------------------------------------------------------------


async def _loadCatalogs(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int | None,
) -> list[Any]:
    """回填范围目录清单（按 id 升序）；``catalogId`` 非空 ⇒ 只取该目录。

    只取 ``ai_context_enabled=True``（Task 7 修复轮 1）：关闭 AI 上下文的
    文档永不参与检索/注入，为其烧 embedding 额度是纯浪费。**scanned 口径
    随之收窄**：``BackfillOutcome.scanned`` 计的是过滤后的目录数——全部
    目录都被关闭 ⇒ ``scanned=0`` ⇒ 退出码 2（无候选），语义一致。
    """

    from app.domain.models import DocumentCatalog

    async with session_factory() as session:
        stmt = (
            select(DocumentCatalog)
            .where(DocumentCatalog.ai_context_enabled.is_(True))
            .order_by(DocumentCatalog.id)
        )
        if catalogId is not None:
            stmt = stmt.where(DocumentCatalog.id == catalogId)
        return list((await session.execute(stmt)).scalars().all())


async def _latestReadyParseRunId(
    session_factory: async_sessionmaker[AsyncSession], *, versionId: int
) -> int | None:
    """该版本最新 READY parse_run 的 id（无 READY run ⇒ None）。"""

    from app.domain.document_pipeline_models import PARSE_STATUS_READY, DocumentParseRun

    async with session_factory() as session:
        runId = (
            (
                await session.execute(
                    select(DocumentParseRun.id)
                    .where(
                        DocumentParseRun.version_id == versionId,
                        DocumentParseRun.quality_status == PARSE_STATUS_READY,
                    )
                    .order_by(DocumentParseRun.run_no.desc())
                    .limit(1)
                )
            )
            .scalar_one_or_none()
        )
    return runId


async def _hasBlocks(
    session_factory: async_sessionmaker[AsyncSession], *, parseRunId: int
) -> bool:
    """该 parse_run 是否至少有一个落库块（批 2a 前入库的 run 无块）。"""

    from app.domain.document_pipeline_models import DocumentBlock

    async with session_factory() as session:
        blockId = (
            (
                await session.execute(
                    select(DocumentBlock.id)
                    .where(DocumentBlock.parse_run_id == parseRunId)
                    .limit(1)
                )
            )
            .scalar_one_or_none()
        )
    return blockId is not None


async def _resolveCandidate(
    session_factory: async_sessionmaker[AsyncSession], catalog: Any
) -> Candidate | PendingEntry:
    """逐 catalog 判定：可回填 Candidate / 待补 PendingEntry。"""

    if catalog.published_version_id is None:
        return PendingEntry(
            catalogId=catalog.id,
            documentId=catalog.document_id,
            reason=REASON_NO_PUBLISHED_VERSION,
        )
    parseRunId = await _latestReadyParseRunId(
        session_factory, versionId=catalog.published_version_id
    )
    if parseRunId is None:
        return PendingEntry(
            catalogId=catalog.id,
            documentId=catalog.document_id,
            reason=REASON_NO_PARSE_RUN,
        )
    if not await _hasBlocks(session_factory, parseRunId=parseRunId):
        return PendingEntry(
            catalogId=catalog.id,
            documentId=catalog.document_id,
            reason=REASON_NO_BLOCKS,
        )
    return Candidate(
        catalogId=catalog.id,
        documentId=catalog.document_id,
        versionId=catalog.published_version_id,
        parseRunId=parseRunId,
        effectiveDate=(
            catalog.effective_date.isoformat() if catalog.effective_date else ""
        ),
        securityLevel=str(
            getattr(catalog.security_level, "value", catalog.security_level)
        ),
    )


# ---------------------------------------------------------------------------
# 回填执行
# ---------------------------------------------------------------------------


async def _hasWrittenRun(
    session_factory: async_sessionmaker[AsyncSession], *, versionId: int
) -> bool:
    """该版本是否已有**真链** WRITTEN index_run（幂等跳过的判定谓词）。

    批 3b I3：谓词加 ``parse_run_id IS NOT NULL``——内联哨兵 run（手动向
    化路径落的 NULL 行，3a Task 6）**不算已回填**：哨兵批次无 DB blocks
    可溯源，且发布链对哨兵防御拒绝（``parse_run_id`` 0/NULL ⇒ FAILED），
    永远发布不出去；留着它当幂等凭据会让版本永远进不了真链。
    """

    from app.domain.document_pipeline_models import (
        INDEX_RUN_STATE_WRITTEN,
        DocumentIndexRun,
    )

    async with session_factory() as session:
        runId = (
            (
                await session.execute(
                    select(DocumentIndexRun.id)
                    .where(
                        DocumentIndexRun.version_id == versionId,
                        DocumentIndexRun.state == INDEX_RUN_STATE_WRITTEN,
                        DocumentIndexRun.parse_run_id.is_not(None),
                    )
                    .limit(1)
                )
            )
            .scalar_one_or_none()
        )
    return runId is not None


async def _hasSentinelWrittenRun(
    session_factory: async_sessionmaker[AsyncSession], *, versionId: int
) -> bool:
    """该版本是否已有哨兵 WRITTEN run（``parse_run_id IS NULL``）。

    只用于 ``sentinelSuperseded`` 记账（可观测性），不影响回填决策——
    哨兵在场 ⇒ 照常走真链重嵌入（见 ``_hasWrittenRun`` docstring）。
    """

    from app.domain.document_pipeline_models import (
        INDEX_RUN_STATE_WRITTEN,
        DocumentIndexRun,
    )

    async with session_factory() as session:
        runId = (
            (
                await session.execute(
                    select(DocumentIndexRun.id)
                    .where(
                        DocumentIndexRun.version_id == versionId,
                        DocumentIndexRun.state == INDEX_RUN_STATE_WRITTEN,
                        DocumentIndexRun.parse_run_id.is_(None),
                    )
                    .limit(1)
                )
            )
            .scalar_one_or_none()
        )
    return runId is not None


async def _backfillOne(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    candidate: Candidate,
    embedTexts: Callable[[list[str]], Awaitable[list[Any]]],
    origin: str,
) -> tuple[bool, int, str | None]:
    """单目录回填（``runBackfillV2`` 编排）；返回 ``(成功, 写入分片数, 错误)``。

    embedding 异常在编排内已把 index_run 落 FAILED 后重抛；v2 写失败由
    ``shadowWriteV2`` 内部落 FAILED（返回 v2Status=FAILED 不抛）。
    """

    from app.services.document_backfill_service import runBackfillV2
    from app.services.document_index_service import V2_STATUS_WRITTEN

    try:
        result = await runBackfillV2(
            session_factory,
            documentId=candidate.documentId,
            versionId=candidate.versionId,
            parseRunId=candidate.parseRunId,
            effectiveDate=candidate.effectiveDate,
            securityLevel=candidate.securityLevel,
            embedTexts=embedTexts,
            origin=origin,
        )
    except Exception as exc:  # noqa: BLE001 —— 单目录失败不中断整批
        logger.warning(
            "回填失败：catalog=%s document=%s version=%s err=%r",
            candidate.catalogId,
            candidate.documentId,
            candidate.versionId,
            exc,
        )
        return False, 0, repr(exc)
    if result["v2Status"] != V2_STATUS_WRITTEN:
        return False, 0, f"v2Status={result['v2Status']}"
    return True, int(result["writtenCount"]), None


async def _backfillCandidates(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    candidates: list[Candidate],
    embedTexts: Callable[[list[str]], Awaitable[list[Any]]],
    origin: str,
) -> tuple[int, int, list[FailedEntry]]:
    """对已解析候选逐个回填；返回 ``(processed, writtenChunks, failed)``。

    单目录失败不中断整批（失败计入返回的 ``failed`` 清单）。
    """

    processed = 0
    writtenChunks = 0
    failed: list[FailedEntry] = []
    for index, candidate in enumerate(candidates, start=1):
        ok, written, error = await _backfillOne(
            session_factory, candidate=candidate, embedTexts=embedTexts, origin=origin
        )
        if ok:
            processed += 1
            writtenChunks += written
        else:
            failed.append(
                FailedEntry(
                    catalogId=candidate.catalogId,
                    documentId=candidate.documentId,
                    error=error or "unknown",
                )
            )
        if index % _EMBEDDING_PROGRESS_EVERY == 0:
            logger.info(
                "回填进度：%d/%d（成功 %d / 失败 %d）",
                index, len(candidates), processed, len(failed),
            )
    return processed, writtenChunks, failed


async def _splitCandidates(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    catalogs: list[Any],
) -> tuple[list[PendingEntry], list[Candidate], int, list[PendingEntry]]:
    """逐 catalog 判定：返回（待补清单, 可回填候选, 幂等跳过数, 哨兵接替清单）。

    WRITTEN 查询在 dry-run 也执行——统计口径与实跑一致（「将会回填」不含
    已有真链 WRITTEN run 的目录），只差最后不执行写入。哨兵 WRITTEN run
    （parse_run_id NULL）不算已回填 ⇒ 存在哨兵的版本照常回填，哨兵被接替
    并以 ``skipped_sentinel_run`` 独立记账（批 3b I3）。
    """

    pending: list[PendingEntry] = []
    candidates: list[Candidate] = []
    skippedWritten = 0
    sentinelSuperseded: list[PendingEntry] = []
    for catalog in catalogs:
        resolved = await _resolveCandidate(session_factory, catalog)
        if isinstance(resolved, PendingEntry):
            pending.append(resolved)
        elif await _hasWrittenRun(session_factory, versionId=resolved.versionId):
            skippedWritten += 1
        else:
            if await _hasSentinelWrittenRun(
                session_factory, versionId=resolved.versionId
            ):
                sentinelSuperseded.append(
                    PendingEntry(
                        catalogId=catalog.id,
                        documentId=catalog.document_id,
                        reason=REASON_SKIPPED_SENTINEL_RUN,
                    )
                )
            candidates.append(resolved)
    return pending, candidates, skippedWritten, sentinelSuperseded


async def runBackfill(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    embedTexts: Callable[[list[str]], Awaitable[list[Any]]],
    catalogId: int | None = None,
    dryRun: bool = False,
    origin: str = "BACKFILL",
) -> BackfillOutcome:
    """回填主函数：逐目录判定候选 →（幂等跳过 / dry-run 统计 / 回填）→ 统计。

    ``embedTexts`` 注入 embedding（CLI 走既有 provider；测试打桩）。
    单目录失败不中断整批（失败计入 ``outcome.failed``）。
    """

    catalogs = await _loadCatalogs(session_factory, catalogId=catalogId)
    pending, candidates, skippedWritten, sentinelSuperseded = await _splitCandidates(
        session_factory, catalogs=catalogs
    )
    processed = writtenChunks = 0
    failed: list[FailedEntry] = []
    if dryRun:
        # dry-run：可回填候选数即「将会回填」数（已剔除 WRITTEN 跳过 + 待补）
        wouldBackfill = len(candidates)
    else:
        wouldBackfill = 0
        processed, writtenChunks, failed = await _backfillCandidates(
            session_factory, candidates=candidates, embedTexts=embedTexts, origin=origin
        )
    return BackfillOutcome(
        scanned=len(catalogs),
        processed=processed,
        writtenChunks=writtenChunks,
        skippedWritten=skippedWritten,
        sentinelSuperseded=tuple(sentinelSuperseded),
        wouldBackfill=wouldBackfill,
        dryRun=dryRun,
        pending=tuple(pending),
        failed=tuple(failed),
    )


# ---------------------------------------------------------------------------
# CLI（真实 embedding provider + 本地 .env）
# ---------------------------------------------------------------------------


def _loadLocalEnv() -> None:
    """本地直跑时加载 ``backend/.env``（不覆盖已有环境变量）。

    embedding provider / Milvus 配置经 pydantic Settings / os.environ 读取；
    容器内环境变量已存在，``override=False`` 保证不覆盖。
    """

    envPath = _BACKEND_ROOT / ".env"
    if not envPath.is_file():
        return
    from dotenv import load_dotenv

    load_dotenv(envPath, override=False)


async def _defaultEmbedTexts(texts: list[str]) -> list[list[float]]:
    """CLI 默认 embedding：既有 provider 批量嵌入（``embedWithUsage``）。"""

    from app.services.rag_service import _getEmbeddingService

    service = _getEmbeddingService()
    vectors, promptTokens, modelName = await service.embedWithUsage(texts)
    logger.info(
        "backfill embedding：texts=%d promptTokens=%s model=%s",
        len(texts),
        promptTokens,
        modelName,
    )
    return [list(vector) for vector in vectors]


def _printOutcome(outcome: BackfillOutcome) -> None:
    """人读摘要（stdout；待补/失败清单逐条列出）。"""

    mode = "DRY-RUN" if outcome.dryRun else "RUN"
    print(f"[{mode}] scanned={outcome.scanned} processed={outcome.processed} "
          f"writtenChunks={outcome.writtenChunks} "
          f"skippedWritten={outcome.skippedWritten} "
          f"sentinelSuperseded={len(outcome.sentinelSuperseded)} "
          f"wouldBackfill={outcome.wouldBackfill} "
          f"pending={len(outcome.pending)} failed={len(outcome.failed)}")
    for entry in outcome.pending:
        print(f"  PENDING catalog={entry.catalogId} document={entry.documentId} "
              f"reason={entry.reason}")
    for entry in outcome.sentinelSuperseded:
        print(f"  SENTINEL catalog={entry.catalogId} document={entry.documentId} "
              f"reason={entry.reason}")
    for entry in outcome.failed:
        print(f"  FAILED  catalog={entry.catalogId} document={entry.documentId} "
              f"error={entry.error}")


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="v2 存量回填：从 DB blocks 重嵌入写 document_embeddings_v2"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="只统计候选，不写 index_run / v2"
    )
    parser.add_argument(
        "--catalog-id", type=int, default=None, help="只回填指定 catalog（表主键 id）"
    )
    return parser


async def _run(args: argparse.Namespace) -> int:
    from app.infrastructure.database import getSessionFactory

    outcome = await runBackfill(
        getSessionFactory(),
        embedTexts=_defaultEmbedTexts,
        catalogId=args.catalog_id,
        dryRun=args.dry_run,
    )
    _printOutcome(outcome)
    return resolveExitCode(outcome)


def main(argv: list[str] | None = None) -> int:
    """CLI 入口（``python -m scripts.backfill_document_embeddings_v2``）。"""

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    _loadLocalEnv()
    args = _buildParser().parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
