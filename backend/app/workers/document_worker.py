"""文档处理 Worker（批 0）：领取 → 提交租约 → 事务外执行 → 按令牌落终态。

与 ``workflow_worker`` 的差别（设计稿 §6.2）：

- 领取后**立即 commit 租约**（长耗时解析 / embedding / Milvus 写入不占事务与行锁）；
- 阶段推进与终态更新都按 ``lease_token`` + ``LEASED`` 条件 ⇒ 过期执行者的产物
  （SUCCEEDED 终态、``document_catalog.vectorized_at``）不会被采纳；
- 失败 ``attempt + 1``：未到上限回 QUEUED 并按 ``60s × 2^attempt`` 退避；到上限 FAILED。

**执行管线为何不直接调 ``RagService.ingestDocument``**（先核对真实代码后的偏离）：

``ingestDocument`` 是「上传即入库」的一体化入口 —— 它先 ``findByContentHash`` 去重、
再**新建** ``document_catalog``。而本批 ``upload-async``（Task 3）在受理时就已**同事务**
建好 catalog 行（``vectorized_at=None`` 待 Worker 回填），同一份文件的内容哈希必然命中
那行 ⇒ ``ingestDocument`` 一开始就抛 ``ConflictError``，管线根本走不到 Milvus。
因此 Worker 执行的是「对**已存在** catalog 的原文做 parse → chunk → embed → Milvus 写入」，
即设计稿「处理管线（批 0 = 现有逻辑搬运）」中 ``catalog 更新`` 那一段，
复用与 ``vectorize_document_service`` 相同的底层原子步骤（``parse_document`` /
``split_by_paragraphs`` / ``_getEmbeddingService`` / Milvus 删旧插新）。
``vectorized_at`` 的回填放在 ``finishJob`` 的租约守卫事务里（而不是执行阶段直接 commit），
这样「过期执行者产物拒绝」对 catalog 状态同样成立。

**降级**：Worker **不检查** ``documentAsyncEnabled`` —— 开关只拦新入口，已受理的任务必须消费。

独立进程启动（``main.py`` 启动链**不含** Worker）：

    python -m app.workers.document_worker
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import getSettings
from app.domain.document_pipeline_models import (
    ACTIVE_VERSION_STATES,
    VERSION_STATUS_PENDING,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PipelineResult:
    """执行管线产物：解析页数 + 发布切换所需的版本快照值。

    ``publish`` 为 ``None`` 表示本次索引**不应**做发布切换（无版本行，
    或该版本已不是 PENDING）。字段全部取自执行开始时的快照 ⇒ 发布的是
    **本次真的读了原件的那一行**，不是完成时的「当前版本」。
    """

    pageCount: int | None
    publish: dict[str, Any] | None

#: 租约时长（秒）：10 分钟内未完成视为执行者死亡，任务可被重新领取。
LEASE_SECONDS = 600
#: 重试上限：``attempt >= MAX_ATTEMPTS`` ⇒ FAILED 终态（仅经 RETRY 接口重置）。
MAX_ATTEMPTS = 3
#: 退避基数（秒）：``next_run_at = now + RETRY_BASE_SECONDS × 2^attempt``。
RETRY_BASE_SECONDS = 60
#: 失败码（终态/回队统一落库，服务端排障用）。
ERROR_CODE_PIPELINE = "DOCUMENT_PIPELINE_FAILED"

#: 块行分批插入大小（每批 flush 一次，避免一次 add 巨量对象）。
_BLOCK_INSERT_BATCH = 500
#: 解析产物落盘失败码（记在 parse_run 行，与 job 的 DOCUMENT_PIPELINE_FAILED 区分）。
ERROR_CODE_PARSE_PERSIST = "PARSE_PERSIST_FAILED"
#: 解析器形状标记：与切分实现源码一起进指纹，形状变化 ⇒ 指纹变化。
_PARSER_CONFIG_MARKER = "text-blocks-v1"

#: Excel 双格式（批 2b-iii-a）：PARSE 段需同时提取绘图/媒体。
_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_XLS_MIME = "application/vnd.ms-excel"

# ---------------------------------------------------------------------------
# 领取
# ---------------------------------------------------------------------------

_CLAIM_SQL = text(
    """
UPDATE document_processing_job
SET state = 'LEASED', lease_token = :token, lease_until = :until
WHERE id = (
  SELECT id FROM document_processing_job
  WHERE (state = 'QUEUED' AND next_run_at <= :now)
     OR (state = 'LEASED' AND lease_until IS NOT NULL AND lease_until < :now)
  ORDER BY priority DESC, next_run_at
  LIMIT 1
  FOR UPDATE SKIP LOCKED
)
RETURNING id, catalog_id, stage, attempt, lease_token
"""
)


async def claimNextJob(session: AsyncSession, *, now: datetime) -> dict | None:
    """原子领取一个到期任务（``FOR UPDATE SKIP LOCKED``）；空队列返回 ``None``。

    可领取 = ``QUEUED`` 且已到 ``next_run_at`` **或** ``LEASED`` 但租约已过期
    （后者支撑崩溃/超时的任务回收）。返回领取快照（含新 ``lease_token``）；
    **调用方负责立即 commit** —— 租约落库后长耗时执行在事务外进行。

    注：job 表无 owner 列（迁移 0175 未建），`workerId` 不落库 —— 领取快照里
    有 ``lease_token`` 已足以按令牌守卫；worker 身份只用于进程日志上下文。
    """

    until = now + timedelta(seconds=LEASE_SECONDS)
    row = (
        await session.execute(
            _CLAIM_SQL,
            {"token": uuid.uuid4().hex, "until": until, "now": now},
        )
    ).mappings().first()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# 阶段推进
# -------------------------------------------------------------------

_ADVANCE_STAGE_SQL = text(
    """
UPDATE document_processing_job
SET stage = :stage
WHERE id = :id AND lease_token = :token AND state = 'LEASED'
RETURNING id
"""
)


async def advanceJobStage(
    session: AsyncSession, *, jobId: int, leaseToken: str, stage: str
) -> bool:
    """按租约令牌推进阶段（PARSE → INDEX 等）；租约已失效 ⇒ ``False``。"""

    row = (
        await session.execute(
            _ADVANCE_STAGE_SQL,
            {"stage": stage, "id": jobId, "token": leaseToken},
        )
    ).scalar_one_or_none()
    await session.commit()
    return row is not None


# ---------------------------------------------------------------------------
# 落终态 / 回队
# ---------------------------------------------------------------------------

_SUCCEED_SQL = text(
    """
UPDATE document_processing_job
SET state = 'SUCCEEDED', stage = 'INDEX', lease_token = NULL, lease_until = NULL,
    page_count = :pages, duration_ms = :duration, error_code = NULL, error_message = NULL
WHERE id = :id AND lease_token = :token AND state = 'LEASED'
RETURNING catalog_id
"""
)

_FAIL_SQL = text(
    """
UPDATE document_processing_job
SET attempt = attempt + 1,
    state = CASE WHEN attempt + 1 >= :max_attempts THEN 'FAILED' ELSE 'QUEUED' END,
    next_run_at = CASE
        WHEN attempt + 1 >= :max_attempts THEN next_run_at
        ELSE CAST(:now AS timestamptz) + make_interval(
            secs => (:retry_base * power(2, attempt + 1))::double precision
        )
    END,
    error_code = :code, error_message = :message,
    lease_token = NULL, lease_until = NULL
WHERE id = :id AND lease_token = :token AND state = 'LEASED'
RETURNING id
"""
)

_MARK_VECTORIZED_SQL = text(
    """
UPDATE document_catalog
SET vectorized_at = :now
WHERE id = :catalog_id
"""
)

# --- 发布切换（Task 5）：三语句与 ``_SUCCEED_SQL`` / ``_MARK_VECTORIZED_SQL``
#     同一事务 ⇒ 旧版本让位、新版本生效、catalog 投影刷新不可分割。
#
# CAS 顺序：先 PENDING→PUBLISHED（0 行 ⇒ 整体空转），再 SUPERSEDED 旧行，
# 最后刷新 catalog 投影。先发布后让位在同一事务内不可观测（PUBLISHED 没有
# 部分唯一索引，不会撞约束）；反过来「先让位后发布」在并发/迟到执行者下
# 会把现行版本先打掉，即使 CAS 0 行也已造成无 PUBLISHED 的中间态。
_PUBLISH_VERSION_SQL = text(
    """
UPDATE document_version
SET status = 'PUBLISHED'
WHERE id = :version_id AND status = 'PENDING'
RETURNING id
"""
)

_SUPERSEDE_OLD_VERSIONS_SQL = text(
    """
UPDATE document_version
SET status = 'SUPERSEDED'
WHERE catalog_id = :catalog_id
  AND status = 'PUBLISHED'
  AND id <> :version_id
"""
)

_SYNC_CATALOG_PROJECTION_SQL = text(
    """
UPDATE document_catalog
SET published_version_id = :version_id,
    version = :version_label,
    storage_url = :source_url,
    content_hash = :sha256,
    effective_date = :effective_at,
    mime_type = :mime_type,
    file_size = :file_size,
    vectorized_at = :now
WHERE id = :catalog_id
  AND EXISTS (
      SELECT 1 FROM document_version v
      WHERE v.id = :version_id AND v.status = 'PUBLISHED'
  )
"""
)


async def _applyVersionPublish(
    session: AsyncSession,
    *,
    catalogId: int,
    versionPublish: dict[str, Any],
    now: datetime,
) -> None:
    """原子发布切换（调用方保证与终态写同一事务）。

    PENDING→PUBLISHED 的 CAS 返回 0 行 ⇒ 该版本已不是待发布（被并发/迟到
    执行者先发布，或快照已过期）⇒ **整体空转**：不 SUPERSEDED 现行版本、
    不刷新 catalog 投影。``EXISTS`` 谓词是第二道保险（只有发布成功的指针
    才刷新投影）。
    """

    versionId = versionPublish["version_id"]
    flipped = (
        await session.execute(
            _PUBLISH_VERSION_SQL, {"version_id": versionId}
        )
    ).first()
    if flipped is None:
        return
    await session.execute(
        _SUPERSEDE_OLD_VERSIONS_SQL,
        {"catalog_id": catalogId, "version_id": versionId},
    )
    await session.execute(
        _SYNC_CATALOG_PROJECTION_SQL,
        {
            "catalog_id": catalogId,
            "version_id": versionId,
            "version_label": versionPublish.get("version_label"),
            "source_url": versionPublish.get("source_url"),
            "sha256": versionPublish.get("sha256"),
            "effective_at": versionPublish.get("effective_at"),
            "mime_type": versionPublish.get("mime_type"),
            "file_size": versionPublish.get("file_size"),
            "now": now,
        },
    )


async def finishJob(
    session: AsyncSession,
    *,
    jobId: int,
    leaseToken: str,
    ok: bool,
    now: datetime,
    errorCode: str | None = None,
    errorMessage: str | None = None,
    pageCount: int | None = None,
    durationMs: int | None = None,
    versionPublish: dict[str, Any] | None = None,
) -> bool:
    """按 ``lease_token`` + ``LEASED`` 条件落终态 / 回队；返回 False ⇒ 租约已过期。

    - ``ok``：job → SUCCEEDED，**同一事务**回填 ``document_catalog.vectorized_at``
      并在 ``versionPublish`` 非空时完成**原子发布切换**（旧 PUBLISHED →
      SUPERSEDED、PENDING → PUBLISHED、catalog 指针 + 投影 + vectorized_at）。
      全部只在租约守卫命中时发生 ⇒ 过期执行者的产物（终态、vectorized_at、
      发布切换）被一起丢弃。
    - ``versionPublish``：执行开始时快照里的待发布版本（``None`` ⇒ 不做切换：
      无版本行，或该版本已是 PUBLISHED）。PENDING→PUBLISHED 用 CAS 谓词，
      0 行即整体空转（并发/迟到执行者不得覆盖别人的发布）。
    - 失败：``attempt + 1`` → ``attempt >= MAX_ATTEMPTS`` 置 FAILED，否则回 QUEUED
      并按 ``60s × 2^attempt`` 推 ``next_run_at``。
    """

    if ok:
        row = (
            await session.execute(
                _SUCCEED_SQL,
                {
                    "pages": pageCount,
                    "duration": durationMs,
                    "id": jobId,
                    "token": leaseToken,
                },
            )
        ).first()
        if row is None:
            await session.rollback()
            return False
        catalogId = row.catalog_id
        await session.execute(
            _MARK_VECTORIZED_SQL, {"now": now, "catalog_id": catalogId}
        )
        if versionPublish is not None:
            await _applyVersionPublish(
                session, catalogId=catalogId, versionPublish=versionPublish, now=now
            )
        await session.commit()
        return True

    row = (
        await session.execute(
            _FAIL_SQL,
            {
                "max_attempts": MAX_ATTEMPTS,
                "retry_base": RETRY_BASE_SECONDS,
                "now": now,
                "code": errorCode,
                "message": (errorMessage or "")[:500],
                "id": jobId,
                "token": leaseToken,
            },
        )
    ).first()
    await session.commit()
    return row is not None


# ---------------------------------------------------------------------------
# 执行（事务外）
# ---------------------------------------------------------------------------


class JobLeaseLost(Exception):
    """执行中租约被他人接管（reclaim）：中止本执行者、不落任何终态。"""


_LEASE_CHECK_SQL = text(
    "SELECT state, lease_token FROM document_processing_job WHERE id = :id"
)


async def _assertLeaseHeld(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    jobId: int,
    leaseToken: str,
) -> bool:
    """写入向量前按 ``lease_token + LEASED`` 复检租约。

    embedding 是长耗时步骤：10 分钟租约可能在此期间过期并被接管。若不在此
    复检，旧执行者仍会执行 ``query → delete → insert``；两执行者若都在对方插入前
    query 为空 ⇒ 各自 insert ⇒ ``document_embeddings`` 出现重复 chunk（终态虽被
    finishJob 拒绝，重复向量却留到下次重建）。⇒ 仍持有有效租约才写 Milvus。
    """

    async with session_factory() as session:
        row = (
            await session.execute(_LEASE_CHECK_SQL, {"id": jobId})
        ).mappings().first()
    return (
        row is not None
        and row["state"] == "LEASED"
        and row["lease_token"] == leaseToken
    )


async def _loadCatalogSnapshot(
    session_factory: async_sessionmaker[AsyncSession], catalogId: int
) -> dict[str, Any]:
    """只读加载 catalog + 活动版本字段快照（会话关闭后仍可用；不改实体）。

    活动版本 = ``PENDING`` / ``PUBLISHED`` 中**优先 PENDING**的行：迁移 0176
    的部分唯一索引只约束 PENDING ⇒ 换版期间旧 PUBLISHED 与新 PENDING 并存，
    而 PENDING 才是本次正在索引的版本。没有版本行的存量目录 ⇒ 版本键全
    ``None``，``source_url`` 回落 ``catalog.storage_url``（旧行为不变）。
    """

    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import DocumentCatalog

    async with session_factory() as session:
        catalog = await session.get(DocumentCatalog, catalogId)
        if catalog is None:
            raise ValueError(f"catalog 行不存在：id={catalogId}")
        version = (
            await session.execute(
                select(DocumentVersion)
                .where(
                    DocumentVersion.catalog_id == catalogId,
                    DocumentVersion.status.in_(ACTIVE_VERSION_STATES),
                )
                # PENDING（正在索引/待发布）优先于 PUBLISHED（仍在服务）；
                # 同 catalog 至多一个 PENDING（部分唯一索引）⇒ 结果确定。
                .order_by(
                    case((DocumentVersion.status == VERSION_STATUS_PENDING, 0), else_=1)
                )
                .limit(1)
            )
        ).scalars().first()
        return {
            "storage_url": catalog.storage_url,
            "document_id": catalog.document_id,
            "document_name": catalog.document_name,
            "mime_type": catalog.mime_type or "application/octet-stream",
            "effective_date": (
                catalog.effective_date.isoformat() if catalog.effective_date else ""
            ),
            "security_level": str(
                getattr(catalog.security_level, "value", catalog.security_level)
            ),
            # --- 批 1（Task 5）：活动版本（读源 + 发布切换的参数来源） ---
            "version_id": version.id if version else None,
            "version_status": version.status if version else None,
            "version_label": version.version_label if version else None,
            #: 读源指针：活动版本原件；无版本行回落 storage_url。
            "source_url": (
                version.source_key
                if version and version.source_key
                else catalog.storage_url
            ),
            "version_sha256": version.sha256 if version else None,
            "version_effective_at": version.effective_at if version else None,
            "version_mime_type": version.mime_type if version else None,
            "version_file_size": version.file_size if version else None,
        }


def _buildChunkRecords(
    *,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
) -> list[dict[str, Any]]:
    """chunk + embedding → Milvus 记录（与 ``vectorize_document_service`` 同形状）。"""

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


def _buildVersionPublish(snapshot: dict[str, Any]) -> dict[str, Any] | None:
    """快照 → 发布切换参数；非 PENDING 版本 ⇒ ``None``（跳过切换）。

    REINDEX 已 PUBLISHED 版本时不跑发布 SQL（CAS 本会空转，显式跳过更清楚；
    ``vectorized_at`` 仍由 ``finishJob`` 刷新）。
    """

    if (
        snapshot.get("version_id") is None
        or snapshot.get("version_status") != VERSION_STATUS_PENDING
    ):
        return None
    return {
        "version_id": snapshot["version_id"],
        "version_label": snapshot["version_label"],
        "source_url": snapshot["source_url"],
        "sha256": snapshot["version_sha256"],
        "effective_at": snapshot["version_effective_at"],
        "mime_type": snapshot["version_mime_type"],
        "file_size": snapshot["version_file_size"],
    }


def _parseConfigHash() -> str:
    """解析/切分配置指纹：``split_by_paragraphs`` 源码 + 形状标记的 SHA-256。

    用 ``inspect.getsource`` 而不是常量拼接：切分实现或其默认参数（500/50）
    改动时指纹随之变化 ⇒ 沉在 DB 的 run 行能据此判断「这批产物是哪套切分
    配置出的」。批 2a 恒为 ``text-blocks`` 形状。
    """

    import hashlib
    import inspect

    from app.services.chunk_splitter import split_by_paragraphs

    source = inspect.getsource(split_by_paragraphs) + _PARSER_CONFIG_MARKER
    return hashlib.sha256(source.encode()).hexdigest()[:64]


async def _persistParseRun(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    blocks: list[Any],
    pageCount: int | None,
    parserConfigHash: str,
    engine: str | None = None,
    perPage: list[dict] | None = None,
) -> Any:
    """同版本内追加一次解析运行：run 行 + 分批块行（supersedes 审计链）。

    ``run_no`` = 该版本最新 ``run_no`` + 1；``supersedes_id`` 指向最新 run
    （**任意状态，含 FAILED**）⇒ REINDEX / 重试都在链上追加，不覆盖历史。
    run 行先以 PENDING **提交**（拿到 id，并让异常路径有行可标 FAILED），
    块行分批写入后同事务置 READY。

    ``perPage``：逐页来源证据（``RoutedParseResult.perPage``）；空列表 / None
    ⇒ SQL NULL（现状路径没有逐页证据，不冒充）。

    失败契约：异常路径下先 rollback 半途块行 → 按 id 重查 run 的真实状态。
    **只有重查结果为 PENDING 才置 FAILED**（带 error 详情）→ commit → 重抛，
    让 Worker 的批 0 退避接手（job 仍停在 PARSE，可整体重跑）。

    **模糊提交守卫**：若 READY 事务已在服务端落地、仅客户端 commit 抛错，
    重查会看到 READY + 已提交块行 ⇒ 保留 READY（产物是好的），不得降级成
    FAILED —— 否则违反「FAILED run 无块行」的分支不变式。重查为空时记警告
    （无行可标，且不掩盖原始异常）。
    """

    from app.domain.document_pipeline_models import (
        BLOCK_TYPE_TEXT,
        PARSE_STATUS_FAILED,
        PARSE_STATUS_PENDING,
        PARSE_STATUS_READY,
        DocumentBlock,
        DocumentParseRun,
    )

    async with session_factory() as session:
        latest = (
            await session.execute(
                select(DocumentParseRun)
                .where(DocumentParseRun.version_id == versionId)
                .order_by(DocumentParseRun.run_no.desc())
                .limit(1)
            )
        ).scalars().first()
        run = DocumentParseRun(
            version_id=versionId,
            run_no=(latest.run_no + 1) if latest else 1,
            parser_name="text-blocks",
            parser_config_hash=parserConfigHash,
            schema_version=1,
            quality_status=PARSE_STATUS_PENDING,
            supersedes_id=latest.id if latest else None,
            # 批 2b-i：解析引擎维度（None = 现状路径未走 sidecar；
            # PARSE_ENGINE_NAME = 路由成功；tesseract_fallback = 降级）。
            engine=engine,
            # 批 2b-i Task 4：逐页 sourceMethod 证据（对决统计用；空 ⇒ NULL）。
            per_page_summary=perPage or None,
        )
        session.add(run)
        try:
            await session.flush()
            runId = run.id
            runNo = run.run_no
            # 先提交 PENDING run：异常路径才有「已插入的行」可置 FAILED。
            await session.commit()
        except Exception:
            await session.rollback()
            raise

        try:
            for start in range(0, len(blocks), _BLOCK_INSERT_BATCH):
                for offset, textBlock in enumerate(
                    blocks[start : start + _BLOCK_INSERT_BATCH], start=start
                ):
                    locator: dict[str, Any] = {
                        "page": textBlock.page_number,
                        "paragraphNo": textBlock.paragraph_no,
                        "sectionName": textBlock.section_name,
                    }
                    bbox = getattr(textBlock, "bbox", None)
                    if bbox is not None:
                        # 统一 JSON 扩展：引擎可提供时归一化区域即可见；
                        # 文字层块无 bbox ⇒ 保持批 2a 的 locator 形状（不加键）。
                        locator["pdfRegion"] = [float(value) for value in bbox]
                    # 批 2b-ii XLSX/XLS：适配器给出的单元格定位（sheet/
                    # cellRange/rowStart/rowEnd/visible/printArea）**并入**
                    # 同一 locator JSONB，与 page/paragraphNo/sectionName（批 2a）
                    # 及 pdfRegion（批 2b-i）共存，不自成一层。
                    blockLocator = getattr(textBlock, "locator", None)
                    if isinstance(blockLocator, dict):
                        locator.update(blockLocator)
                    session.add(
                        DocumentBlock(
                            parse_run_id=runId,
                            block_no=offset + 1,
                            block_id=f"b_{runNo}_{offset + 1:04d}",
                            block_type=getattr(
                                textBlock, "block_type", BLOCK_TYPE_TEXT
                            ),
                            text=textBlock.text,
                            original_text=textBlock.text,
                            locator=locator,
                            # 批 2b-ii：DOCX 适配器给出多级标题路径时原样落库；
                            # 其余格式无 section_path ⇒ 保持批 2a 的单级语义。
                            section_path=(
                                list(textBlock.section_path)
                                if getattr(textBlock, "section_path", None)
                                else ([textBlock.section_name]
                                      if textBlock.section_name
                                      else None)
                            ),
                            # B3：样板块不删除，标记后供切分排除 / UI 灰显。
                            is_boilerplate=bool(
                                getattr(textBlock, "is_boilerplate", False)
                            ),
                            # B2：表格结构（非表格块为 NULL，none_as_null 保证 SQL NULL）。
                            table_data=getattr(textBlock, "table_data", None),
                        )
                    )
                await session.flush()
            run.block_count = len(blocks)
            run.page_count = pageCount
            run.quality_status = PARSE_STATUS_READY
            await session.commit()
            return run
        except Exception as exc:
            await session.rollback()
            persisted = (
                await session.execute(
                    select(DocumentParseRun)
                    .where(DocumentParseRun.id == runId)
                    .execution_options(populate_existing=True)
                )
            ).scalars().first()
            if persisted is None:
                logger.warning(
                    "解析 run 重查为空，无法标记失败：runId=%s versionId=%s err=%r",
                    runId,
                    versionId,
                    exc,
                )
            elif persisted.quality_status != PARSE_STATUS_PENDING:
                # 模糊提交：READY（含已提交块行）已在服务端落地，客户端才抛错。
                # 产物是好的 ⇒ 保留 READY，禁止降级成 FAILED（FAILED run 无块行）。
                logger.warning(
                    "解析 run 已是 %s，跳过降级 FAILED：runId=%s versionId=%s",
                    persisted.quality_status,
                    runId,
                    versionId,
                )
            else:
                persisted.quality_status = PARSE_STATUS_FAILED
                persisted.error_code = ERROR_CODE_PARSE_PERSIST
                persisted.error_message = str(exc)[:500]
                await session.commit()
            raise


def _spreadsheetSourceType(mimeType: str | None, filename: str) -> str | None:
    """Spreadsheet → ``graphic_evidence.source_type``；非 Excel ⇒ ``None``。

    xlsx（OOXML）走 ``native_xlsx``；xls（BIFF8）在本批先按 ``converted_xls``
    分支接入——真实转换由 sidecar（Task 4）完成，转换件仍走同一提取器。
    后缀兜底：mime 常被上传端报成 octet-stream，扩展名才是稳定信号。
    """
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if mimeType == _XLSX_MIME or extension == "xlsx":
        return "native_xlsx"
    if mimeType == _XLS_MIME or extension == "xls":
        return "converted_xls"
    return None


async def _persistSpreadsheetGraphics(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    parseRunId: int,
    content: bytes,
    mimeType: str | None,
    filename: str,
) -> None:
    """Excel PARSE 段：提取绘图对象/媒体并落成 ``graphic_evidence``（短事务）。

    提取逻辑在 ``drawing_extractor``、落表/存储逻辑在 ``graphic_persistence``
    —— 本函数只是 Worker 侧的接线，避免把绘图解析塞进 900 行的 worker。
    预算读 ``parseMedia*`` 配置；预算超限/坏包均转 warning（不阻塞解析）。
    """
    sourceType = _spreadsheetSourceType(mimeType, filename)
    if sourceType is None:
        return

    from app.services.drawing_extractor import extractDrawings
    from app.services.graphic_persistence import persistGraphics

    settings = getSettings()
    extraction = extractDrawings(
        content,
        maxObjects=settings.parseMediaMaxObjects,
        maxTotalBytes=settings.parseMediaTotalMaxBytes,
        maxSingleBytes=settings.parseMediaSingleMaxBytes,
    )
    for warning in extraction.warnings:
        logger.warning("绘图提取 (%s)：%s", filename, warning)
    if not extraction.graphics:
        return

    async with session_factory() as session:
        count = await persistGraphics(
            session,
            versionId=versionId,
            parseRunId=parseRunId,
            extraction=extraction,
            sourceType=sourceType,
        )
    logger.info(
        "绘图证据落表 (%s)：%s 行（媒体 %s 个）",
        filename,
        count,
        len(extraction.media),
    )


async def _executePipeline(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
    jobId: int,
    leaseToken: str,
) -> PipelineResult:
    """对已登记 catalog 的**活动版本**原件执行 parse → chunk → embed → Milvus 写入。

    读源用快照的 ``source_url``（活动版本 ``source_key``，无版本行回落
    ``storage_url``）；Milvus 记录形状不变（记录里本就不含存储指针）。

    **不在这里 commit catalog**：``vectorized_at`` 与发布切换都在 ``finishJob``
    的租约守卫事务里完成。返回 ``PipelineResult``（页数 + 发布参数快照）。
    """

    from app.infrastructure.milvus_client import (
        deleteDocumentChunks,
        insertDocumentChunks,
        queryDocumentChunks,
    )
    from app.services.chunk_splitter import split_by_paragraphs
    from app.services.document_boilerplate import markBoilerplate
    from app.services.document_parser import parsePdfRouted
    from app.services.document_source_service import (
        filenameFromStorageUrl,
        readSourceBytes,
    )
    from app.services.document_table_blocks import expandTableRows
    from app.services.rag_service import _getEmbeddingService

    snapshot = await _loadCatalogSnapshot(session_factory, catalogId)
    content = await readSourceBytes(snapshot["source_url"])
    if content is None:
        raise ValueError(f"源文件缺失或不可读（catalog_id={catalogId}）")
    filename = filenameFromStorageUrl(
        snapshot["source_url"] or "", snapshot["document_name"]
    )

    # 1) 解析 + 推进 PARSE → INDEX（租约守卫；失守即中止，不落任何状态）。
    #    PARSE_ENGINE_URL 空 ⇒ parsePdfRouted 委托现状 parse_document（块级等价）；
    #    非空 ⇒ 逐页路由（文字层直抽 + 无文字页 sidecar OCR + 不可达降级）。
    routed = await parsePdfRouted(content, snapshot["mime_type"], filename)
    # B3（落块前）：页眉/页脚样板块打标（不删除；切分时排除）。
    blocks = markBoilerplate(routed.blocks)
    # B2：table 块保留结构 + 展开行级化文本块（供向量检索）。
    blocks = expandTableRows(blocks)
    if not blocks:
        raise ValueError(f"文档解析结果为空：{filename}")
    for warning in routed.warnings:
        logger.warning("parse routing (%s)：%s", filename, warning)
    pageCount = max(
        (b.page_number for b in blocks if b.page_number is not None), default=None
    )

    # 1.5) 解析产物落盘（批 2a）：run 行 + 分批块行（独立短事务）。
    #     必须在 advanceJobStage **之前**：落盘失败 ⇒ job 仍停在 PARSE，
    #     批 0 退避重跑整条管线（而不是卡在 INDEX 又没块）。
    #     无版本行的存量目录（version_id NULL）跳过：没有可挂载的版本。
    if snapshot["version_id"] is not None:
        parseRun = await _persistParseRun(
            session_factory,
            versionId=snapshot["version_id"],
            blocks=blocks,
            pageCount=pageCount,
            parserConfigHash=_parseConfigHash(),
            engine=routed.engineUsed,
            perPage=routed.perPage,
        )
        # 批 2b-iii-a：Excel 绘图/媒体证据（run 已落库 ⇒ 有 parse_run_id 可挂）。
        await _persistSpreadsheetGraphics(
            session_factory,
            versionId=snapshot["version_id"],
            parseRunId=parseRun.id,
            content=content,
            mimeType=snapshot["mime_type"],
            filename=filename,
        )

    async with session_factory() as session:
        advanced = await advanceJobStage(
            session, jobId=jobId, leaseToken=leaseToken, stage="INDEX"
        )
    if not advanced:
        raise JobLeaseLost(f"job={jobId} 租约已失效，放弃推进")

    # 2) 切块 + embedding（长耗时 ⇒ 之后必须复检租约）
    chunks = split_by_paragraphs(blocks)
    if not chunks:
        raise ValueError(f"分块结果为空：{filename}")
    embeddingService = _getEmbeddingService()
    embeddings = [
        await embeddingService.generateEmbedding(chunk.text) for chunk in chunks
    ]
    if len(embeddings) != len(chunks):
        raise ValueError(
            f"Embedding 数量不匹配：{len(embeddings)} vs {len(chunks)}"
        )

    # 3) 写 Milvus 前复检租约（防 embedding 期间被接管 ⇒ 双写重复 chunk）
    if not await _assertLeaseHeld(
        session_factory, jobId=jobId, leaseToken=leaseToken
    ):
        raise JobLeaseLost(f"job={jobId} embedding 期间租约失效，跳过 Milvus 写入")

    # 4) 幂等：先删旧向量再插（同 document_id），删旧放在最后（失败不半途）
    records = _buildChunkRecords(
        snapshot=snapshot, chunks=chunks, embeddings=embeddings
    )
    if queryDocumentChunks(snapshot["document_id"]):
        deleteDocumentChunks(snapshot["document_id"])
    insertDocumentChunks(records)

    return PipelineResult(
        pageCount=pageCount, publish=_buildVersionPublish(snapshot)
    )


# ---------------------------------------------------------------------------
# 主循环
# ---------------------------------------------------------------------------


async def runOnce(
    session_factory: async_sessionmaker[AsyncSession], *, workerId: str
) -> str:
    """领取 → 提交租约 → 事务外执行 → 按令牌落终态。返回动作摘要。

    返回值：``idle``（空队列）/ ``succeeded`` / ``failed`` / ``lease_lost``。
    """

    now = datetime.now(UTC)
    async with session_factory() as session:
        claimed = await claimNextJob(session, now=now)
        # 立即提交租约：长耗时执行期间不得持有事务与行锁。
        await session.commit()
    if claimed is None:
        return "idle"

    jobId = claimed["id"]
    logger.info("worker %s 领取 document job %s", workerId, jobId)
    leaseToken = claimed["lease_token"]
    started = datetime.now(UTC)
    pageCount: int | None = None
    versionPublish: dict[str, Any] | None = None
    errorCode: str | None = None
    errorMessage: str | None = None
    ok = False
    try:
        pipeline = await _executePipeline(
            session_factory,
            catalogId=claimed["catalog_id"],
            jobId=jobId,
            leaseToken=leaseToken,
        )
        pageCount = pipeline.pageCount
        versionPublish = pipeline.publish
        ok = True
    except JobLeaseLost:
        # 控制流：租约已被他人接管 ⇒ 不落终态（否则会把他人任务回队/判失败）。
        logger.info("document job %s 租约失效，本执行者放弃", jobId)
        return "lease_lost"
    except Exception as exc:  # noqa: BLE001 —— Worker 边界兜住并按令牌落失败
        logger.exception("document job %s 执行失败", jobId)
        errorCode = ERROR_CODE_PIPELINE
        errorMessage = str(exc)[:500]

    durationMs = int((datetime.now(UTC) - started).total_seconds() * 1000)
    async with session_factory() as session:
        accepted = await finishJob(
            session,
            jobId=jobId,
            leaseToken=leaseToken,
            ok=ok,
            now=datetime.now(UTC),
            errorCode=errorCode,
            errorMessage=errorMessage,
            pageCount=pageCount,
            durationMs=durationMs,
            versionPublish=versionPublish,
        )
    if not accepted:
        logger.warning("document job %s 租约过期，产物丢弃", jobId)
        return "lease_lost"
    return "succeeded" if ok else "failed"


def registerSignalHandlers(requestStop: Any) -> None:
    """注册 SIGTERM / SIGINT -> 优雅停机（仅主线程可用；测试里静默跳过）。"""

    def _handler(signum: int, frame: Any) -> None:
        logging.getLogger(__name__).info("收到信号 %s，准备停机", signum)
        requestStop()

    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(ValueError, OSError):
            signal.signal(sig, _handler)


async def main() -> None:
    """进程入口：``python -m app.workers.document_worker``（独立容器，不随 API 启动）。"""

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    from app.infrastructure.database import getSessionFactory

    settings = getSettings()
    workerId = f"doc-worker-{uuid.uuid4().hex[:8]}"
    factory = getSessionFactory()
    pollSeconds = settings.documentWorkerPollSeconds
    stopEvent = asyncio.Event()
    registerSignalHandlers(stopEvent.set)
    logger.info(
        "document worker 启动 workerId=%s poll=%ss", workerId, pollSeconds
    )
    try:
        while not stopEvent.is_set():
            try:
                result = await runOnce(factory, workerId=workerId)
            except Exception:  # noqa: BLE001 —— 单轮故障隔离，继续下一轮
                logger.exception("document worker 本轮失败，下轮重试")
                result = "error"
            if stopEvent.is_set():
                break
            wait = 0 if result != "idle" else pollSeconds
            # 用 stopEvent 打断 sleep ⇒ SIGTERM 能及时停机（不必等满一个轮询周期）。
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stopEvent.wait(), timeout=wait)
    finally:
        logger.info("document worker 已停止 workerId=%s", workerId)


if __name__ == "__main__":
    asyncio.run(main())
