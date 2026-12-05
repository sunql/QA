"""合同条款候选复核 REST 端点（批 4a Task 5）。

前缀 ``/api/v1/contract-clauses``：

| 方法 | 路径 | 门禁 |
|---|---|---|
| GET  | ``/`` | ``requireAdmin``（未确认结论，普通用户不得当事实消费） |
| POST | ``/{candidateId}/review`` | ``getAdminOnlyActor``（决策 = 发布事实） |

确认（ACCEPT）先写图再落 DB（fail-closed：图写失败 ⇒ 保持未决策）；
拒绝（REJECT）只更 DB，永不入图。路由是薄壳，编排在
``app.services.contract_clause_service.reviewContractClauseCandidate``。
"""

from __future__ import annotations

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。
from typing import Literal

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getAdminOnlyActor, getDb, requireAdmin
from app.domain.contract_clause_models import ContractClauseCandidate
from app.domain.contract_clause_schemas import (
    ContractClauseCandidatePage,
    ContractClauseCandidateRead,
    ContractClauseReviewRequest,
)
from app.services.contract_clause_service import reviewContractClauseCandidate

router = APIRouter(prefix="/contract-clauses")

#: 列表单页上限（防一次拉爆）。
_MAX_PAGE = 200

#: 候选五态（与 ORM/迁移 0192 CHECK 一致）；非枚举值 ⇒ 422，不静默返回空页。
ClauseCandidateStatus = Literal[
    "CANDIDATE", "NEEDS_EVIDENCE", "ACCEPTED", "REJECTED", "MERGED"
]


def _noStore(response: Response) -> None:
    """候选是未确认结论，不进浏览器与代理缓存。"""
    response.headers["Cache-Control"] = "no-store"


def _candidateRead(row: ContractClauseCandidate) -> ContractClauseCandidateRead:
    return ContractClauseCandidateRead.model_validate(row)


@router.get("", response_model=ContractClauseCandidatePage)
async def listContractClauses(
    response: Response,
    status: ClauseCandidateStatus | None = Query(
        default=None, description="CANDIDATE / NEEDS_EVIDENCE / ACCEPTED / REJECTED / MERGED"
    ),
    catalogId: int | None = Query(default=None, ge=1),
    versionId: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=_MAX_PAGE),
    offset: int = Query(default=0, ge=0),
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> ContractClauseCandidatePage:
    """候选分页（admin）；支持按状态 / 文档 / 版本过滤。"""
    _noStore(response)
    conditions = []
    if status:
        conditions.append(ContractClauseCandidate.status == status)
    if catalogId is not None:
        conditions.append(ContractClauseCandidate.catalog_id == catalogId)
    if versionId is not None:
        conditions.append(ContractClauseCandidate.version_id == versionId)
    total = int(
        await session.scalar(
            select(func.count()).select_from(ContractClauseCandidate).where(*conditions)
        )
        or 0
    )
    rows = (
        await session.execute(
            select(ContractClauseCandidate)
            .where(*conditions)
            .order_by(ContractClauseCandidate.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return ContractClauseCandidatePage(rows=[_candidateRead(row) for row in rows], total=total)


@router.post("/{candidateId}/review", response_model=ContractClauseCandidateRead)
async def reviewContractClause(
    response: Response,
    payload: ContractClauseReviewRequest,
    candidateId: int = Path(..., ge=1),
    admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
) -> ContractClauseCandidateRead:
    """复核决策（ACCEPT 发布入图 / REJECT 不入图；四眼 + 终态不可逆）。"""
    _noStore(response)
    candidate = await reviewContractClauseCandidate(
        session,
        candidateId=candidateId,
        decision=payload.decision,
        reviewerId=admin.userId,
        note=payload.note,
        reviewerDepartments=admin.departments,
    )
    return _candidateRead(candidate)
