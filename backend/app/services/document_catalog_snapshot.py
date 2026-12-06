"""目录 + 活动版本的只读快照（Worker 解析 / 发布切换的参数来源）。

**为什么独立成模块**：快照加载是**纯读**（不改实体、会话关闭后仍可用），
被 Worker 完整管线与 ``document_reindex_service``（INDEX_ONLY 重建）共用 ⇒
放在 ``document_worker`` 里既让 Worker 文件超 800 行上限，又逼着 service 反向
import worker（``document_reindex_service`` → ``app.workers.document_worker``）。

**活动版本的选择** = ``PENDING`` / ``PUBLISHED`` 中**优先 PENDING** 的行：
迁移 0176 的部分唯一索引只约束 PENDING ⇒ 换版期间旧 PUBLISHED 与新 PENDING
并存，而 PENDING 才是本次正在索引的版本。没有版本行的存量目录 ⇒ 版本键全
``None``，``source_url`` 回落 ``catalog.storage_url``（旧行为不变）。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import (
    ACTIVE_VERSION_STATES,
    VERSION_STATUS_PENDING,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog


async def loadCatalogSnapshot(
    session_factory: async_sessionmaker[AsyncSession], catalogId: int
) -> dict[str, Any]:
    """只读加载 catalog + 活动版本字段快照（会话关闭后仍可用；不改实体）。

    活动版本 = ``PENDING`` / ``PUBLISHED`` 中**优先 PENDING**的行（见模块
    docstring）。没有版本行的存量目录 ⇒ 版本键全 ``None``，``source_url``
    回落 ``catalog.storage_url``（旧行为不变）。
    """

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
        return _buildSnapshot(catalog=catalog, version=version)


def _buildSnapshot(catalog: Any, version: Any) -> dict[str, Any]:
    """catalog 行 + 版本行 → 快照字典（纯映射，便于单测）。"""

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
            version.source_key if version and version.source_key else catalog.storage_url
        ),
        "version_sha256": version.sha256 if version else None,
        "version_effective_at": version.effective_at if version else None,
        "version_mime_type": version.mime_type if version else None,
        "version_file_size": version.file_size if version else None,
    }
