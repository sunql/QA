"""解析产物对象清理（批 5b T5）。

产物对象键：``documents/{catalogId}/{versionId}/{parseRunId}/...``——按 **文档私有**
的派生数据寻址（**不是**内容寻址：同一份原件的两次解析产生不同键）。

设计 §D7：产物是文档私有的派生数据 ⇒ **删文档必须回收**（否则 MinIO 里留下孤儿
对象，且 DB 行已删 ⇒ 无从对账）。本模块负责按 run 前缀回收。

失败语义（与 Milvus / Neo4j 同款影子侧语义）：对象存储不可用 ⇒ 抛错，由调用方
降级为 warning + 审计标记 ``_artifactsDeleteFailed``，**不阻塞 DB 删除**。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


async def deleteParseArtifacts(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
) -> int:
    """删除该文档**全部版本**的解析产物对象，返回删除对象数。

    Raises:
        ObjectStorageError: 对象存储不可用（调用方据此降级）。
    """
    from app.domain.document_pipeline_models import DocumentParseRun
    from app.infrastructure.object_storage import deleteObjectsByPrefix
    from app.services.document_artifact_service import artifactPrefix

    async with session_factory() as session:
        rows = list(
            (
                await session.execute(
                    select(
                        DocumentParseRun.version_id, DocumentParseRun.id
                    ).where(
                        DocumentParseRun.version_id.in_(
                            select(_versionIdColumn())
                            .where(_versionCatalogColumn() == catalogId)
                        )
                    )
                )
            ).all()
        )
    deleted = 0
    for versionId, parseRunId in rows:
        deleted += deleteObjectsByPrefix(
            # ⚠️ 必须带尾斜杠：否则 `documents/1/2/1` 会连带删
            # `documents/1/2/10/...`（其它 run 的产物 ⇒ 数据丢失）。
            f"{artifactPrefix(catalogId=catalogId, versionId=versionId, parseRunId=parseRunId)}/"
        )
    return deleted


def _versionIdColumn() -> Any:
    """``document_version.id`` 列（延迟 import 保持模块头轻）。"""
    from app.domain.document_pipeline_models import DocumentVersion

    return DocumentVersion.id


def _versionCatalogColumn() -> Any:
    """``document_version.catalog_id`` 列。"""
    from app.domain.document_pipeline_models import DocumentVersion

    return DocumentVersion.catalog_id
