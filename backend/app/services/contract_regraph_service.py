"""REGRAPH：从当前发布版本的 ACCEPTED 条款候选重放图谱证据（批 5d T3）。

**为什么不做成 job**：``document_processing_job.kind`` CHECK 只有
``('FULL','INDEX_ONLY')``，扩值要动迁移 + Worker 分派 + stage 语义；而本动作
幂等、秒级、无解析/无向量 ⇒ 同步管理端点更直接。

**唯一写路径**：复用批 5a 的 ``buildFactGraphPayload`` / ``publishFactToGraph``。
不得另写 Cypher 旁路 —— 否则事实键、证据边锚点、补偿语义都会与复核发布漂移。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.contract_clause_models import (
    CANDIDATE_STATUS_ACCEPTED,
    ContractClauseCandidate,
)
from app.domain.document_pipeline_models import DocumentVersion
from app.domain.exceptions import NotFoundError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RebuildResult:
    """一次重建的回执（同一文档 + 同一版本重复调用计数不变）。"""

    rebuilt_facts: int
    rebuilt_edges: int
    skipped: int


async def _loadAcceptedCandidates(
    session: AsyncSession, catalog: Any, versionId: int
) -> list[ContractClauseCandidate]:
    """只取当前发布版本、且已 ACCEPTED 的候选（确定性 id 升序）。"""
    return (
        (
            await session.execute(
                select(ContractClauseCandidate)
                .where(
                    ContractClauseCandidate.catalog_id == catalog.id,
                    ContractClauseCandidate.version_id == versionId,
                    ContractClauseCandidate.status == CANDIDATE_STATUS_ACCEPTED,
                )
                .order_by(ContractClauseCandidate.id.asc())
            )
        )
        .scalars()
        .all()
    )


async def _publishCandidate(catalog: Any, candidate: ContractClauseCandidate) -> str:
    """单条候选走批 5a 入图路径，返回事实键（失败向上抛给编排层计 skipped）。"""
    from app.services.contract_graph_service import (
        buildFactGraphPayload,
        publishFactToGraph,
    )

    payload = buildFactGraphPayload(
        candidate,
        documentId=catalog.document_id,
        documentName=catalog.document_name,
        documentType=catalog.document_type,
    )
    await publishFactToGraph(payload)
    return payload.factKey


async def rebuildDocumentFacts(session: AsyncSession, catalog: Any) -> RebuildResult:
    """按当前发布版本 ACCEPTED 候选重建 Contract 锚点 + Fact + 证据边。

    - 只取 ``catalog.published_version_id``（换版中的 PENDING 不算当前发布版本）；
    - 只取 ``status='ACCEPTED'``（REJECTED / NEEDS_EVIDENCE 永不入图）；
    - ``rebuilt_facts`` = 成功写入的**不同 factKey** 数；
      ``rebuiltEdges`` = 同文档同版本每个事实一条证据边 ⇒ 同值；
    - 单条失败跳过并 warning（``skipped++``），继续其余；
    - **不 commit DB**（本服务只读候选表，没有任何 DB 写）。
    """
    if catalog.published_version_id is None:
        raise NotFoundError(
            f"文档 {catalog.document_id} 没有发布版本，无可重建的事实来源"
        )
    version = await session.get(DocumentVersion, catalog.published_version_id)
    if version is None or version.catalog_id != catalog.id:
        raise NotFoundError(f"文档 {catalog.document_id} 的发布版本指针无效")

    candidates = await _loadAcceptedCandidates(session, catalog, version.id)

    factKeys: set[str] = set()
    skipped = 0
    for candidate in candidates:
        try:
            factKeys.add(await _publishCandidate(catalog, candidate))
        except Exception as exc:  # noqa: BLE001 - 单条失败跳过，不拖垮整次重建
            skipped += 1
            logger.warning(
                "REGRAPH 单条失败已跳过：candidate_id=%s document=%s err=%s",
                candidate.id,
                catalog.document_id,
                exc,
                exc_info=True,
            )

    return RebuildResult(
        rebuilt_facts=len(factKeys),
        rebuilt_edges=len(factKeys),
        skipped=skipped,
    )
