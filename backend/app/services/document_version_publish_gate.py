"""生效时间闸门（交付 3 缺项）：未到 ``effective_at`` 的版本不替换在服务版本。

- 判定是纯函数（``isVersionPublishDue``）；
- ``gatedVersionPublish``：Worker 完成时的版本切换参数（未到期 ⇒ ``None``，
  ``finishJob`` 既有语义即「不切换」）；
- ``runGatedIndexAndPublish``：索引 + 发布链的薄编排——未到期时**跳过 v1 删旧写新**
  且**只把 v2 run 置 VERIFIED、不切指针**（v1 集合无版本维度，提前写会立刻替换旧版）。

不 gate 同步上传路径（legacy 即时发布语义）。
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def todayUtc() -> date:
    """当前 UTC 日期（唯一时钟口径）。"""
    return datetime.now(UTC).date()


def isVersionPublishDue(effectiveAt: date | None, *, today: date) -> bool:
    """``effective_at`` 为空或 ≤ today ⇒ 可发布。"""
    return effectiveAt is None or effectiveAt <= today


def gatedVersionPublish(
    snapshot: dict[str, Any], *, publishDue: bool | None = None
) -> dict[str, Any] | None:
    """快照 → 版本切换参数；未到期或非 PENDING ⇒ ``None``。

    ``publishDue`` 显式传入时**不再重算时钟**——Worker 必须复用
    ``runGatedIndexAndPublish`` 的判定，否则跨 UTC 午夜会出现「v1/指针未切但
    版本已切」的不一致（到期判定算两次）。``None`` ⇒ 现算（保持其它调用方）。
    """
    from app.workers.document_worker import _buildVersionPublish

    if publishDue is None:
        publishDue = isVersionPublishDue(
            snapshot.get("version_effective_at"), today=todayUtc()
        )
    if not publishDue:
        return None
    return _buildVersionPublish(snapshot)


async def runGatedIndexAndPublish(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    jobId: int,
    snapshot: dict[str, Any],
    chunks: list[Any],
    embeddings: list[Any],
    parseRunId: int | None,
    catalogId: int,
) -> dict[str, Any]:
    """索引 + 发布链（完整管线与 INDEX_ONLY 管线共用）。

    未到期：``writeV1=False``（v1 集合保持旧版）+ ``deferPointer=True``（run 仍
    VERIFIED，指针不动）。绝不抛（与既有发布链同失败面）。
    """
    from app.services.document_index_publish_service import verifyAndPublishIndexRun
    from app.services.document_index_service import (
        V2_STATUS_WRITTEN,
        runIndexForVersion,
    )

    publishDue = isVersionPublishDue(
        snapshot.get("version_effective_at"), today=todayUtc()
    )
    indexResult = await runIndexForVersion(
        session_factory,
        jobId=jobId,
        snapshot=snapshot,
        chunks=chunks,
        embeddings=embeddings,
        parseRunId=parseRunId,
        writeV1=publishDue,
    )
    published = False
    deferred = False
    if indexResult["v2Status"] == V2_STATUS_WRITTEN:
        publishResult = await verifyAndPublishIndexRun(
            session_factory,
            indexRunId=indexResult["indexRunId"],
            catalogId=catalogId,
            deferPointer=not publishDue,
        )
        published = bool(publishResult.get("published"))
        deferred = bool(publishResult.get("deferred"))
    if not publishDue:
        logger.info(
            "版本未到生效时间，延后发布：catalog_id=%s version_id=%s effective_at=%s",
            catalogId,
            snapshot.get("version_id"),
            snapshot.get("version_effective_at"),
        )
    return {
        **indexResult,
        "published": published,
        "deferred": deferred,
        "publishDue": publishDue,
    }
