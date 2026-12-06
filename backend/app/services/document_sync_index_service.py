"""同步路径真链化（批 3b Task 8）：同步上传 / 手动向量化 → 真链 → 发布链 → 指针。

**背景（用户裁决的根因）**：批 3a 的两条同步路径（``POST /upload`` 与手动
向量化）走 ``runIndexInline``——内存解析直切、**不落** ``document_block``、
**不建** ``document_parse_run`` ⇒ v2 侧只产出**哨兵 run**（parse_run_id=NULL /
version_id=NULL、``block_ids=""``）。发布链对哨兵 run **防御拒绝**
（``ERROR_CODE_PUBLISH_SENTINEL_REJECTED``）⇒ ``catalog.published_index_run_id``
永远 NULL ⇒ 检索 v2 态按指针 fail-closed ⇒ **同步上传的文档在 v2 态永远检索不到**
（A5 语料 55 篇 DOC-EVAL-* 正是经 ``ingestDocument`` 入库 ⇒ v2 态必然全空）。

**本模块的裁决落地**：同步路径也落**真链**（与 Worker INDEX 同构）——

```
document_version（有原件的目录都有版本行）
  → document_parse_run + document_block（落块口径与 Worker 逐字一致）
  → 版本化切分（DB 块重切 ⇒ chunk_id 新口径 + block_ids 真链）
  → v2 真链写（真 version_id / parse_run_id / block_ids）
  → 发布链 verifyAndPublishIndexRun ⇒ VERIFIED
  → catalog.published_index_run_id 指针 CAS ⇒ v2 态可检索
```

**复用既有共享核（不复制第二份）**：
``document_parse_persistence.persistParseRun``（Worker 落块口径的提取件）、
``document_index_service.openShadowRunGuarded`` / ``shadowWriteV2Guarded``
（切分 + 落 run + v2 写）、
``document_index_publish_service.verifyAndPublishIndexRun``（对账 → VERIFIED
→ 指针 CAS → 保留 2 清理）。

**失败面**：真链任一段失败（DB 抖动 / Milvus 不可达 / 对账不齐）⇒ warning +
降级返回，**绝不阻塞 v1**（v1 是现行检索担当，真链可重建）——与批 3a 影子
红线同款。**不绕开发布链守卫**：哨兵守卫原样保留（它防的是真缺陷），
本模块的职责是让同步路径**产出真链**而不是躲开守卫。

**时序偏离（相对 Worker INDEX）**：Worker 是「落 parse_run → v1 写 → v2 写」，
本模块是「v1 写（调用方原位）→ 落 parse_run → v2 写」。原因是同步上传的
``document_catalog`` 行在 **v1 写之后**才建（先建目录再写向量会让 Milvus
失败留下「目录已建、向量未写」的半成品，且内容哈希唯一索引会让重传撞
409）⇒ 版本行/parse_run 只能落在目录之后。影响：parse_run 落盘失败时
v1 向量已写（v1 仍可检索，真链缺失）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import (
    VERSION_STATUS_PUBLISHED,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.services.document_index_service import (
    V2_STATUS_FAILED,
    V2_STATUS_SKIPPED,
    V2_STATUS_WRITTEN,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SyncVersionMeta:
    """同步路径要落的版本行元数据（不可变；字段名与 ``document_version`` 列对应）。

    打包成一个冻结对象而不是八个关键字参数：调用点读起来是「一次上传的版本
    元信息」，且新增字段不炸调用点（默认值兜底）。
    """

    label: str = "v1.0"
    sourceKey: str | None = None
    sha256: str | None = None
    mimeType: str | None = None
    fileSize: int | None = None
    effectiveAt: date | None = None
    createdBy: str | None = None


def _isSha256Decoupled(
    versionSha256: str | None, expectedHash: str | None
) -> bool:
    """版本行 sha256 与当前内容哈希**都存在且不等** ⇒ 脱钩（真链不可用）。

    任一侧缺失 ⇒ **不判脱钩**（无证据即无「不符」，不因信息缺失把可用路径
    一刀切掉——版本行 sha256 为 NULL 的存量行仍可复用）。
    """

    if not versionSha256 or not expectedHash:
        return False
    return versionSha256 != expectedHash


async def ensureSyncVersion(
    session: AsyncSession,
    *,
    catalog: DocumentCatalog,
    meta: SyncVersionMeta | None = None,
) -> int | None:
    """确保目录有版本行；返回 ``version_id``（恒等于该目录 ``MAX(version.id)``）。

    ⚠️ 返回 ``None`` = **本批不可用真链**（sha256 脱钩，见下）——调用方必须
    整链跳过（不落 parse_run / 不写 v2 / 不发布），不得当成「无版本行」再建。

    **复用口径**：已有版本行 ⇒ 复用**最新**一行（id 最大）。复用**那一刻**
    ``version_id ≡ MAX(document_version.id)``（发布链指针 CAS 的版本守卫条件）
    ⇒ 守卫**放行**（哨兵路径的病灶：指针永远 NULL ⇒ v2 态永远检索不到）。
    ⚠️ **放行 ≠ 归属精确**：换版窗口内复用的是那个 PENDING 版本行（它就是
    MAX(id)）⇒ 批次版本归属变粗（内容真正不符者由 sha256 脱钩守卫拦下）；
    ⚠️ CAS 恒假的情形是「**复用（并落批次）之后又新增了版本行**」⇒ 批次仍
    VERIFIED 但 ``published=False``（指针不前进，失败安全；监控位可见）。

    **sha256 脱钩守卫（fail-safe）**：复用分支里若该版本行的 ``sha256`` 与
    **当前目录内容的哈希**都存在且**不一致** ⇒ 返回 ``None``（调用方**不落**
    parse_run / 不写真链，只 warning + 跳过）。理由：版本行描述 FILE_A 而块
    却是 FILE_B ⇒ 证据链断裂；且 Worker 按活动版本 ``source_key`` 读源 ⇒
    后续 REINDEX 会读回 FILE_A 而指针仍放行 FILE_B ⇒ **v2 已发布内容静默回退**。
    宁可不发布，也不发布与版本元数据不符的批次。
    ⚠️ **不就地改写复用行的 source_key/sha256**——那会反向污染异步换版的
    PENDING 版本（把新版本行的 source_key 改成旧文件），比现状更糟。

    **无版本行 ⇒ 建一行** ``version_no=1`` 的 ``PUBLISHED`` 版本并立设
    ``catalog.published_version_id``（同 ``upload-async`` 的 ARCHIVE_ONLY
    口径：业务版本即生效；同时满足批 1 的「有原件的目录都有版本行」不变量）。
    存量目录（有原件、指针为空）补指针时同样复用最新版本行。
    """

    meta = meta or SyncVersionMeta()
    latest = (
        (
            await session.execute(
                select(DocumentVersion)
                .where(DocumentVersion.catalog_id == catalog.id)
                .order_by(DocumentVersion.id.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    if latest is not None:
        expectedHash = meta.sha256 or catalog.content_hash
        if _isSha256Decoupled(latest.sha256, expectedHash):
            logger.warning(
                "同步路径真链跳过：复用版本行 sha256 与当前内容哈希脱钩"
                "（versionId=%s versionSha256=%s contentHash=%s）——不落"
                " parse_run/不发布批次（宁可不发布，也不发布与版本元数据不符的批次）",
                latest.id,
                latest.sha256,
                expectedHash,
            )
            return None
        if catalog.published_version_id is None:
            catalog.published_version_id = latest.id
            await session.commit()
        return latest.id

    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label=(meta.label or "v1.0")[:20],
        # source_key NOT NULL ⇒ 兜底一个可解释的伪键（无原件的目录本不该有版本行）
        source_key=(
            meta.sourceKey or catalog.storage_url or f"sync://{catalog.document_id}"
        ),
        sha256=meta.sha256,
        mime_type=meta.mimeType,
        file_size=meta.fileSize,
        effective_at=meta.effectiveAt,
        created_by=meta.createdBy,
        status=VERSION_STATUS_PUBLISHED,
    )
    session.add(version)
    await session.flush()
    catalog.published_version_id = version.id
    await session.commit()
    return version.id


async def persistSyncParseRun(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    blocks: list[Any],
    catalogId: int | None = None,
    sourceKey: str | None = None,
    sourceSha256: str | None = None,
) -> int:
    """落真链 ``document_parse_run`` + ``document_block``；返回 parse_run_id。

    落块口径与 Worker **同一份实现**（``document_parse_persistence``，批 3b
    Task 8 提取）——块行是版本化切分 ``block_ids`` 证据链的载体，「照抄第二份」
    迟早漂移。``page_count`` 取块内最大页码（同 Worker 口径）。

    **批 5b**：``catalogId`` 给了才写产物（manifest.json / parse.json）并回填三列
    （设计 §D4）；同步路径**不重读原件字节**⇒ ``source.verified`` 记 null
    （不冒充已验证），``source.sha256`` 记版本行登记值。
    """

    from app.services.chunk_splitter import parseConfigHash
    from app.services.document_parse_persistence import persistParseRun

    pageCount = max(
        (
            pageNumber
            for pageNumber in (getattr(b, "page_number", None) for b in blocks)
            if pageNumber is not None
        ),
        default=None,
    )
    run = await persistParseRun(
        session_factory,
        versionId=versionId,
        blocks=blocks,
        pageCount=pageCount,
        parserConfigHash=parseConfigHash(),
        catalogId=catalogId,
        sourceKey=sourceKey,
        sourceSha256=sourceSha256,
        # 同步路径不在持久化时重读原件字节 ⇒ 无从回验 ⇒ null（设计 §D4）。
        sourceVerified=None,
    )
    return run.id


async def runSyncIndexChain(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    documentId: str,
    effectiveDate: str,
    securityLevel: str,
    versionId: int,
    parseRunId: int,
    catalogId: int,
    chunks: list[Any],
    embeddings: list[Any],
    origin: str = "SYNC",
) -> dict[str, Any]:
    """真链索引段：DB 块重切 → 落 index_run → v2 真链写 → 发布链 → 指针。

    复用 ``document_index_service`` 的共享核（``openShadowRunGuarded`` 切分 +
    落 run、``shadowWriteV2Guarded`` 写 v2）与 ``document_index_publish_service``
    的 ``verifyAndPublishIndexRun``（对账 → VERIFIED → 指针 CAS → 保留 2 清理）
    ——**不复制第二份**编排。

    返回 ``{"indexRunId", "writtenCount", "v2Status", "published"}``；
    **绝不抛**（真链失败不阻塞 v1 已完成的同步流；影子可重建）。
    """

    from app.services.document_index_service import (
        openShadowRunGuarded,
        shadowWriteV2Guarded,
    )

    indexRunId, versionedChunks = await openShadowRunGuarded(
        session_factory,
        origin=origin,
        versionId=versionId,
        parseRunId=parseRunId,
    )
    if indexRunId is None:
        # 前置段异常已降级（warning + 无 run 可继续）⇒ 本次按 SKIPPED 处理
        return {
            "indexRunId": None,
            "writtenCount": 0,
            "v2Status": V2_STATUS_SKIPPED,
            "published": False,
        }

    snapshot = {
        "document_id": documentId,
        "version_id": versionId,
        "effective_date": effectiveDate,
        "security_level": securityLevel,
    }
    written, status = await shadowWriteV2Guarded(
        session_factory,
        origin=origin,
        snapshot=snapshot,
        chunks=chunks,
        embeddings=embeddings,
        versionedChunks=versionedChunks,
        indexRunId=indexRunId,
        parseRunId=parseRunId,
    )
    published = await _publishIfWritten(
        session_factory,
        indexRunId=indexRunId,
        catalogId=catalogId,
        status=status,
    )
    return {
        "indexRunId": indexRunId,
        "writtenCount": written,
        "v2Status": status,
        "published": published,
    }


async def _publishIfWritten(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    indexRunId: int,
    catalogId: int,
    status: str,
) -> bool:
    """v2 写成功 ⇒ 接发布链（对账 → VERIFIED → 指针 CAS）；返回指针是否前进。

    发布链自身全守卫（绝不抛）；``published=False`` 表示指针未前进（目录已切
    其他版本 / 指针被更新批次占用）——批次仍 VERIFIED 可查。
    """

    from app.services.document_index_publish_service import verifyAndPublishIndexRun

    if status != V2_STATUS_WRITTEN:
        return False
    publishResult = await verifyAndPublishIndexRun(
        session_factory, indexRunId=indexRunId, catalogId=catalogId
    )
    return bool(publishResult.get("published"))


async def runSyncChainForCatalog(
    session: AsyncSession,
    *,
    catalog: DocumentCatalog,
    blocks: list[Any],
    chunks: list[Any],
    embeddings: list[Any],
    documentId: str,
    effectiveDate: str,
    securityLevel: str,
    version: SyncVersionMeta | None = None,
    origin: str = "SYNC",
    imagePlacements: list[Any] | None = None,
) -> dict[str, Any]:
    """同步路径真链总入口：版本行 → parse_run+blocks → v2 真链写 → 发布链。

    **绝不抛**：任一段失败只 warning + 降级返回——v1（现行检索担当）已写完，
    真链可重建（与批 3a 影子红线同款失败面）。失败时回滚调用方 session，
    避免半途失败的事务污染后续逻辑。

    **sha256 脱钩 ⇒ 整链跳过**（``ensureSyncVersion`` 返回 ``None``）：不落
    parse_run、不写 v2、不发布——宁可不发布，也不发布与版本元数据不符的批次
    （详见 ``ensureSyncVersion`` docstring）。
    """

    from app.infrastructure import database as dbModule

    try:
        versionId = await ensureSyncVersion(session, catalog=catalog, meta=version)
        if versionId is None:
            return {
                "indexRunId": None,
                "writtenCount": 0,
                "v2Status": V2_STATUS_SKIPPED,
                "published": False,
            }
        sessionFactory = dbModule.getSessionFactory()
        # 批 5b：产物清单的落盘上下文。⚠️ 原件元信息取**版本行真身**
        # （``ensureSyncVersion`` 可能复用既有版本行，其 source_key/sha256 与
        # 入参 meta 未必相同 ⇒ 读行才是准的）。
        versionRow = await session.get(DocumentVersion, versionId)
        parseRunId = await persistSyncParseRun(
            sessionFactory,
            versionId=versionId,
            blocks=blocks,
            catalogId=catalog.id,
            sourceKey=versionRow.source_key if versionRow else None,
            sourceSha256=versionRow.sha256 if versionRow else None,
        )
        # 批 4b：图片对象落表（块行已就绪，按 locator 回填 block_id）。
        # 失败只 warning：图片证据可重建，不得阻塞 v1/v2 索引链。
        if imagePlacements:
            from app.services.image_evidence_service import persistImageObjects

            try:
                await persistImageObjects(
                    sessionFactory, parseRunId=parseRunId,
                    versionId=versionId, placements=imagePlacements,
                )
            except Exception:  # noqa: BLE001 —— 落表失败不阻塞索引
                logger.warning(
                    "同步路径图片对象落表失败（文档继续）", exc_info=True
                )
        return await runSyncIndexChain(
            sessionFactory,
            documentId=documentId,
            effectiveDate=effectiveDate,
            securityLevel=securityLevel,
            versionId=versionId,
            parseRunId=parseRunId,
            catalogId=catalog.id,
            chunks=chunks,
            embeddings=embeddings,
            origin=origin,
        )
    except Exception as exc:  # noqa: BLE001 —— 真链失败不阻塞 v1 已完成的同步流
        logger.warning(
            "同步路径真链失败（v1 照常，不阻塞上传/向量化）：origin=%s"
            " document=%s err=%r",
            origin,
            documentId,
            exc,
            exc_info=True,
        )
        try:
            await session.rollback()
        except Exception:  # noqa: BLE001 —— 回滚失败不掩盖原始异常
            logger.warning("真链失败后的 session 回滚也失败（best-effort）")
        return {
            "indexRunId": None,
            "writtenCount": 0,
            "v2Status": V2_STATUS_FAILED,
            "published": False,
        }
