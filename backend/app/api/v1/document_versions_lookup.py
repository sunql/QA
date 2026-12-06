"""文档版本 API 的**定位件**（版本归属 + 解析运行定位）。

从 ``document_versions.py`` 抽出：产物读取端点（``document_artifacts``）与
版本/块端点共用**同两条规则** ⇒ 单一事实源，不能各写一份（两份实现会漂移：
服务层改了约束、这里没改 ⇒ 越权窗口）。

- ``loadVersionForCatalog``：版本归属（跨目录 ⇒ 404，不泄露他人版本）；
- ``resolveParseRun``：解析运行定位（缺省最新 READY run；显式 runId 必须
  属于该版本）。
"""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import (
    PARSE_STATUS_READY,
    DocumentParseRun,
    DocumentVersion,
)

_MSG_VERSION_NOT_FOUND = "版本不存在"
_MSG_RUN_NOT_FOUND = "解析运行不存在"


async def loadVersionForCatalog(
    session: AsyncSession, catalogId: int, versionId: int
) -> DocumentVersion:
    """取版本行并校验归属：查不到或属于别的 catalog ⇒ 404（不泄露跨目录版本）。

    **归属规则单一事实源**在服务层 ``document_source_service
    .resolveVersionForCatalog``（WHERE 同时带 ``id`` + ``catalog_id``）——
    本函数只做「None ⇒ 404」的 HTTP 语义包装，不重复实现归属判定
    （两份实现会漂移：服务层改了约束、这里没改 ⇒ 越权窗口）。
    """
    from app.services.document_source_service import resolveVersionForCatalog

    version = await resolveVersionForCatalog(session, catalogId, versionId)
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=_MSG_VERSION_NOT_FOUND,
        )
    return version


async def resolveParseRun(
    session: AsyncSession, versionId: int, runId: int | None
) -> DocumentParseRun:
    """解析目标 run：显式 runId 优先（任意状态）；否则该版本最新 READY run。

    runId 必须属于该版本（跨版本引用按不存在处理）；既无 READY 又未指定 ⇒ 404。
    """
    if runId is not None:
        run = await session.get(DocumentParseRun, runId)
        if run is None or run.version_id != versionId:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=_MSG_RUN_NOT_FOUND,
            )
        return run

    run = (
        await session.execute(
            select(DocumentParseRun)
            .where(
                DocumentParseRun.version_id == versionId,
                DocumentParseRun.quality_status == PARSE_STATUS_READY,
            )
            .order_by(DocumentParseRun.run_no.desc())
            .limit(1)
        )
    ).scalars().first()
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=_MSG_RUN_NOT_FOUND,
        )
    return run
