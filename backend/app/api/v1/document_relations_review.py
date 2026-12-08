"""文档↔本体自动关联的待复核 API（admin）。

前缀 ``/api/v1/document-relations-review``：

| 方法 | 路径 | 门禁 |
|---|---|---|
| GET  | ``/`` | ``getAdminOnlyActor`` |
| POST | ``/extract?catalogId=`` | ``getAdminOnlyActor``（LLM 不可用 ⇒ 503） |
| POST | ``/{candidateId}/review`` | ``getAdminOnlyActor``（决策 = 发布事实） |

路由是薄壳，编排见 ``app.services.document_relation_extraction_service``。
"""

from __future__ import annotations

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.dependencies import (
    CurrentUser,
    getAdminOnlyActor,
    getDb,
    getSessionFactoryDep,
)
from app.domain.schemas import (
    CandidateReviewRequest,
    DocEntityRelationCandidateRead,
)
from app.services.document_relation_extraction_service import (
    extractAndRouteRelations,
    listRelationCandidates,
    reviewRelationCandidate,
)

router = APIRouter(prefix="/document-relations-review", tags=["document-relations-review"])

CandidateStatus = Literal["PENDING", "ACCEPTED", "REJECTED"]


@router.get("", response_model=list[DocEntityRelationCandidateRead])
async def listCandidates(
    status: CandidateStatus | None = Query(
        default=None, description="PENDING / ACCEPTED / REJECTED"
    ),
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
) -> list[DocEntityRelationCandidateRead]:
    """待复核候选列表（admin）；省略 status = 全量。"""
    rows = await listRelationCandidates(session, status=status)
    return [DocEntityRelationCandidateRead.model_validate(row) for row in rows]


@router.post("/extract")
async def extractRelations(
    catalogId: int = Query(..., ge=1),
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    sessionFactory: async_sessionmaker[AsyncSession] = Depends(getSessionFactoryDep),
) -> dict[str, int]:
    """手动触发一次抽取（便于运营补跑 / 联调；worker 侧自动挂点同语义）。

    LLM 客户端由 service 解析：不可用 ⇒ ``LLMUnavailableError``（HTTP 503）。
    """
    return await extractAndRouteRelations(
        sessionFactory,
        catalogId=catalogId,
        extractedBy=_admin.userId,
    )


@router.post("/{candidateId}/review", response_model=DocEntityRelationCandidateRead)
async def reviewCandidate(
    candidateId: int,
    body: CandidateReviewRequest,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
) -> DocEntityRelationCandidateRead:
    """复核：accept=True ⇒ 写生效关联并转正；False ⇒ 否决。"""
    row = await reviewRelationCandidate(
        session,
        candidateId=candidateId,
        accept=body.accept,
        reviewerId=_admin.userId,
    )
    return DocEntityRelationCandidateRead.model_validate(row)
