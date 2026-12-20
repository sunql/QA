"""INDEX_ONLY 重建管线（批 3b Task 5）：REINDEX 只跑 INDEX 段。

**语义**（设计 §REINDEX：重建向量可沿用已确认解析结果）：``kind=INDEX_ONLY``
的 job 不再重跑解析——直接取目标版本**最新 READY parse_run** 的 DB blocks，
版本化切分 → embedding → v1 删旧写新 + v2 影子写 → 走发布链（与首次索引的
Worker INDEX 段同链），**不经 PARSE 段、不新建 parse_run**。

**形态定案**：``document_processing_job.kind`` 列（迁移 0191）区分两种消费
形态——``FULL`` = 完整管线（现状语义，``kind=REINDEX`` HTTP 请求原样保留，
既有审计链测试零断言改动）；``INDEX_ONLY`` = 本模块（HTTP ``kind=REINDEX_INDEX``
登记）。RETRY 保留行上 kind ⇒ 失败的 INDEX_ONLY 重试仍是 INDEX_ONLY。
Worker 领取后统一经 :func:`executeDocumentJobPipeline` 分派（本模块惰性导入
worker 内部件，避免顶层 import 环）。

**失败面**：无可用的 READY parse_run / 无版本行 / 块行缺失 ⇒ ``ValueError``
向上抛，Worker 按批 0 退避语义记账（与解析失败同路径）。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import (
    PARSE_STATUS_READY,
    DocumentBlock,
    DocumentParseRun,
)
from app.services.chunk_splitter import split_by_paragraphs
from app.services.document_catalog_snapshot import loadCatalogSnapshot
from app.services.document_parser import TextBlock

logger = logging.getLogger(__name__)

#: job.kind 取值（与迁移 0191 CHECK 逐字对称）
JOB_KIND_FULL = "FULL"
JOB_KIND_INDEX_ONLY = "INDEX_ONLY"


async def executeDocumentJobPipeline(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
    jobId: int,
    leaseToken: str,
    kind: str | None,
) -> Any:
    """Worker 领取后的管线分派入口：INDEX_ONLY 走本模块，其余走完整管线。

    ``kind=None``（异常领取快照）按 FULL 处理——完整管线是兼容基线。
    """

    from app.workers.document_worker import _executePipeline

    if kind == JOB_KIND_INDEX_ONLY:
        return await _executeIndexOnlyPipeline(
            session_factory, catalogId=catalogId, jobId=jobId, leaseToken=leaseToken
        )
    return await _executePipeline(session_factory, catalogId=catalogId, jobId=jobId, leaseToken=leaseToken)


async def _executeIndexOnlyPipeline(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
    jobId: int,
    leaseToken: str,
) -> Any:
    """INDEX_ONLY 主体：READY parse_run 的 DB blocks → 向量重建 → 发布链。

    与完整管线的 INDEX 段同链（``runIndexForVersion`` + 发布编排），差异只在
    前段：不读源、不解析、不落 parse_run/绘图/工簿——块行是不可变历史，
    直接从目标 parse_run 读回（``_loadBlocksAsTextBlocks`` 的映射与
    ``_persistParseRun`` 的落库口径逐字段互逆）。
    """

    from app.services.document_version_publish_gate import (
        gatedVersionPublish,
        runGatedIndexAndPublish,
    )
    from app.services.rag_service import _getEmbeddingService
    from app.workers.document_worker import (
        JobLeaseLost,
        PipelineResult,
        _assertLeaseHeld,
    )

    snapshot = await loadCatalogSnapshot(session_factory, catalogId)
    versionId = snapshot["version_id"]
    if versionId is None:
        raise ValueError(f"INDEX_ONLY 重建需要版本行（存量目录请走完整 REINDEX）：catalog_id={catalogId}")
    parseRun = await _latestReadyParseRun(session_factory, versionId=versionId)
    if parseRun is None:
        raise ValueError(f"该版本没有 READY 解析运行可重建（请走完整 REINDEX）：version_id={versionId}")
    blocks = await _loadBlocksAsTextBlocks(session_factory, parseRunId=parseRun.id)
    if not blocks:
        raise ValueError(f"解析运行无块行可重建：parse_run_id={parseRun.id}")

    # 切分 + embedding（长耗时 ⇒ 之后必须复检租约，与完整管线同守卫）
    chunks = split_by_paragraphs(blocks)
    if not chunks:
        raise ValueError(f"分块结果为空：parse_run_id={parseRun.id}")
    embeddingService = _getEmbeddingService()
    embeddings = [
        await embeddingService.generateEmbedding(
            chunk.text,
            purpose="document_reindex",
            sessionId=f"document-reindex:{catalogId}",
        )
        for chunk in chunks
    ]
    if len(embeddings) != len(chunks):
        raise ValueError(f"Embedding 数量不匹配：{len(embeddings)} vs {len(chunks)}")

    if not await _assertLeaseHeld(session_factory, jobId=jobId, leaseToken=leaseToken):
        raise JobLeaseLost(f"job={jobId} embedding 期间租约失效，跳过 Milvus 写入")

    # v1 删旧写新 + v2 影子写 + 发布链（未到生效时间 ⇒ 跳过 v1 且不切指针）
    # parseRunId = 目标 run：溯源沿用，不新建。
    gateResult = await runGatedIndexAndPublish(
        session_factory,
        jobId=jobId,
        snapshot=snapshot,
        chunks=chunks,
        embeddings=embeddings,
        parseRunId=parseRun.id,
        catalogId=catalogId,
    )
    # 到期由 INDEX_ONLY 补发布：此前全量管线在延后时调用过抽取会被服务内
    # NOT_PUBLISHED 跳过 ⇒ 这里必须在**真正发布**后补一次（CONTRACT/幂等
    # 守卫都在服务内；延后时不浪费 LLM 调用）。
    if gateResult["publishDue"]:
        from app.services.contract_clause_service import (
            runContractClauseExtractionGuarded,
        )

        await runContractClauseExtractionGuarded(session_factory, catalogId=catalogId)
    return PipelineResult(
        pageCount=parseRun.page_count,
        publish=gatedVersionPublish(
            snapshot, publishDue=gateResult["publishDue"]
        ),
    )


async def _latestReadyParseRun(
    session_factory: async_sessionmaker[AsyncSession], *, versionId: int
) -> DocumentParseRun | None:
    """该版本最新 **READY** parse_run（重建的块源；FAILED/PENDING 不可用作块源）。"""

    async with session_factory() as session:
        return (
            (
                await session.execute(
                    select(DocumentParseRun)
                    .where(
                        DocumentParseRun.version_id == versionId,
                        DocumentParseRun.quality_status == PARSE_STATUS_READY,
                    )
                    .order_by(DocumentParseRun.run_no.desc())
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )


async def _loadBlocksAsTextBlocks(
    session_factory: async_sessionmaker[AsyncSession], *, parseRunId: int
) -> list[TextBlock]:
    """DB 块行 → 内存 TextBlock（与 ``_persistParseRun`` 落库口径互逆）。

    定位符取自落库 locator JSON（``page``/``sectionName``/``paragraphNo``）；
    样板块**保留在列表里**（v1 切分与 v2 切分各自按 ``is_boilerplate`` 排除，
    两边过滤口径一致 ⇒ 对齐守卫成立）；bbox 未落库不还原（只影响落库时的
    locator 扩展键，不影响切分）。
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
    blocks: list[TextBlock] = []
    for row in rows:
        locator = row.locator if isinstance(row.locator, dict) else {}
        blocks.append(
            TextBlock(
                text=row.text or "",
                page_number=locator.get("page"),
                section_name=locator.get("sectionName"),
                paragraph_no=locator.get("paragraphNo"),
                block_type=row.block_type,
                table_data=row.table_data,
                is_boilerplate=row.is_boilerplate,
                section_path=row.section_path,
                locator=row.locator if isinstance(row.locator, dict) else None,
            )
        )
    return blocks
