"""存量回填编排（批 3a Task 7 段落；批 3b Task 1 自 ``document_index_service`` 迁出）。

回填**只写 v2**（无 v1）：存量 v1 向量已在库，只补 v2 影子。本模块持有
**回填独有件**——公开入口 ``runBackfillV2``（签名与 3a 一致）、embedding 段
``_embedBackfillChunks`` 与失败码 ``ERROR_CODE_V2_EMBED_FAILED``；
**三路径共享核**仍留在 ``document_index_service``（前置段
``splitAndOpenIndexRun`` / 影子写 ``shadowWriteV2`` / 记账
``markIndexRunFailed``，跨模块复用已提升公开命名），本模块 import 复用，
编排逻辑零复制。

调用方：``scripts/backfill_document_embeddings_v2.py``——import 路径随本
迁移同步（公开入口签名不变）。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.chunk_splitter import VersionedChunk
from app.services.document_index_service import (
    markIndexRunFailed,
    shadowWriteV2,
    splitAndOpenIndexRun,
)

#: 回填 embedding 段失败码（provider 异常 / 数量不齐）
ERROR_CODE_V2_EMBED_FAILED = "INDEX_V2_EMBED_FAILED"


async def runBackfillV2(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    documentId: str,
    versionId: int,
    parseRunId: int,
    effectiveDate: str,
    securityLevel: str,
    embedTexts: Callable[[list[str]], Awaitable[list[Any]]],
    origin: str = "BACKFILL",
) -> dict[str, Any]:
    """存量回填（批 3a Task 7）：DB blocks 重切 → 重嵌入 → **只写 v2**。

    回填**不写 v1**（存量 v1 向量已在库，只补 v2 影子）；embedding 由调用方
    以 ``embedTexts`` 注入（脚本走既有 provider，测试打桩），失败 ⇒
    ``INDEX_V2_EMBED_FAILED`` 终态 + 重抛（重跑取新 run_no 自愈）。
    ``chunks=versionedChunks``：回填无独立 v1 切分产物，版本化分片即唯一
    切分结果 ⇒ 对齐守卫恒过、embedding 按分片文本逐位生成。
    返回 ``{"indexRunId", "writtenCount", "v2Status"}``（同 runIndexForVersion）。
    """

    indexRunId, versionedChunks = await splitAndOpenIndexRun(
        session_factory, versionId=versionId, parseRunId=parseRunId
    )
    embeddings = await _embedBackfillChunks(
        session_factory,
        indexRunId=indexRunId,
        versionedChunks=versionedChunks,
        embedTexts=embedTexts,
    )
    snapshot = {
        "document_id": documentId,
        "version_id": versionId,
        "effective_date": effectiveDate,
        "security_level": securityLevel,
    }
    written, status = await shadowWriteV2(
        session_factory,
        origin=origin,
        snapshot=snapshot,
        chunks=versionedChunks,
        embeddings=embeddings,
        versionedChunks=versionedChunks,
        indexRunId=indexRunId,
        parseRunId=parseRunId,
    )
    return {"indexRunId": indexRunId, "writtenCount": written, "v2Status": status}


async def _embedBackfillChunks(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    indexRunId: int,
    versionedChunks: list[VersionedChunk],
    embedTexts: Callable[[list[str]], Awaitable[list[Any]]],
) -> list[Any]:
    """回填 embedding 段：批量嵌入分片文本；异常/数量不齐 ⇒ FAILED + 重抛。"""

    try:
        embeddings = await embedTexts([chunk.text for chunk in versionedChunks])
    except Exception:
        await markIndexRunFailed(
            session_factory,
            indexRunId=indexRunId,
            errorCode=ERROR_CODE_V2_EMBED_FAILED,
        )
        raise
    if len(embeddings) != len(versionedChunks):
        await markIndexRunFailed(
            session_factory,
            indexRunId=indexRunId,
            errorCode=ERROR_CODE_V2_EMBED_FAILED,
        )
        raise ValueError(
            f"回填 embedding 数量不齐：chunks={len(versionedChunks)} "
            f"embeddings={len(embeddings)}"
        )
    return embeddings
