"""NL2SQL 术语字典 API。

术语（用户习惯用语 → 本体概念映射）的增删查：
- GET    /term-dictionary
- POST   /term-dictionary
- DELETE /term-dictionary/{id}

**候选 / 待审流程**（V1.4 缺口修复线 2 · ONT-06 缺口 C11）：
- POST   /term-dictionary/candidates        提交候选（待审，**不进 prompt**）
- GET    /term-dictionary/candidates        待审队列（可见）
- POST   /term-dictionary/{id}/confirm      授权确认（**默认关闭**）
- POST   /term-dictionary/{id}/reject       拒绝候选（**默认关闭**）
- POST   /term-dictionary/rollback          回滚到上一已发布版本（**默认关闭**）

⚠️ 「确认 / 拒绝 / 回滚」三个动作由 ``ENABLE_TERM_DICTIONARY_REVIEW`` 门控，
**默认关闭** ⇒ 「谁能确认」留给业务裁决（见本包归档的待裁决清单）。
本模块**不代签、不代发布**：没有任何自动确认路径。
"""

from __future__ import annotations

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.schemas import (
    TermDictionaryCandidateCreate,
    TermDictionaryConfirm,
    TermDictionaryCreate,
    TermDictionaryRead,
    TermDictionaryReject,
    TermDictionaryRollback,
)
from app.services.term_dictionary_service import TermDictionaryService

router = APIRouter(prefix="/term-dictionary", tags=["term-dictionary"], dependencies=[Depends(getCurrentUser)])
_termDictionaryService = TermDictionaryService()


@router.get("", response_model=list[TermDictionaryRead], status_code=status.HTTP_200_OK)
async def listTerms(db: AsyncSession = Depends(getDb)) -> list[TermDictionaryRead]:
    """列出**已发布**术语字典条目（= 进了 prompt 的那些）。

    未确认候选**不在这里**（普通用户看到候选会当成结论）⇒ 候选队列是
    admin 限定的独立读口（``GET /term-dictionary/candidates``）。
    """
    entities = await _termDictionaryService.listTerms(db)
    return [TermDictionaryRead.model_validate(e) for e in entities]


@router.post("", response_model=TermDictionaryRead, status_code=status.HTTP_201_CREATED)
async def createTerm(
    dto: TermDictionaryCreate,
    user: CurrentUser = Depends(requireAdmin),
    db: AsyncSession = Depends(getDb),
) -> TermDictionaryRead:
    """新增一条术语字典条目（created_by 取自当前用户，不信任客户端）。

    写入口限 admin：词条会原样进入 NL2SQL 计划 prompt，属治理数据。

    ⚠️ **既有语义不变**：本入口仍是「建了就生效」（直接发布）。
    是否把它降级为「建了也要审」属于治理裁决（待裁决项），本包不擅自改变。
    """
    entity = await _termDictionaryService.createTerm(db, dto, createdBy=user.userId)
    return TermDictionaryRead.model_validate(entity)


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def deleteTerm(
    id: int,
    _user: CurrentUser = Depends(requireAdmin),
    db: AsyncSession = Depends(getDb),
) -> None:
    """按 id 删除术语条目（限 admin）。"""
    await _termDictionaryService.deleteTerm(db, id)


# ---------------------------------------------------------------------------
# 候选 / 待审（V1.4 缺口修复线 2）
# ---------------------------------------------------------------------------


@router.get(
    "/candidates",
    response_model=list[TermDictionaryRead],
    status_code=status.HTTP_200_OK,
)
async def listCandidates(
    statusFilter: str | None = Query(
        default="PENDING_REVIEW",
        alias="status",
        description="按状态过滤；缺省只看待审候选",
    ),
    _user: CurrentUser = Depends(requireAdmin),
    db: AsyncSession = Depends(getDb),
) -> list[TermDictionaryRead]:
    """待审队列（**限 admin**）：未确认候选对普通用户不可见（会被当成结论）。

    读面按状态过滤 ⇒ 也可查历史（``REJECTED`` / ``SUPERSEDED`` / ``APPROVED``）。
    """
    entities = await _termDictionaryService.listByStatus(db, status=statusFilter)
    return [TermDictionaryRead.model_validate(e) for e in entities]


@router.post(
    "/candidates",
    response_model=TermDictionaryRead,
    status_code=status.HTTP_201_CREATED,
)
async def submitCandidate(
    dto: TermDictionaryCandidateCreate,
    user: CurrentUser = Depends(requireAdmin),
    db: AsyncSession = Depends(getDb),
) -> TermDictionaryRead:
    """提交**候选**（状态 ``PENDING_REVIEW``）：确认前**不进 NL2SQL prompt**。

    写入口限 admin（与既有直写入口同门禁）：候选属治理数据。
    """
    entity = await _termDictionaryService.submitCandidate(
        db,
        dto,
        submittedBy=user.userId,
        evaluationRef=dto.evaluation_ref,
    )
    return TermDictionaryRead.model_validate(entity)


@router.post("/{id}/confirm", response_model=TermDictionaryRead)
async def confirmCandidate(
    id: int,
    dto: TermDictionaryConfirm,
    user: CurrentUser = Depends(requireAdmin),
    db: AsyncSession = Depends(getDb),
) -> TermDictionaryRead:
    """授权确认候选 ⇒ 生效（**必须**绑定评测编号）。

    门控：``ENABLE_TERM_DICTIONARY_REVIEW``（**默认关闭**）⇒ 关闭时拒绝
    （入口留好但默认不开放）；「谁能确认」由业务裁决。
    """
    entity = await _termDictionaryService.confirmCandidate(
        db,
        id,
        reviewedBy=user.userId,
        evaluationRef=dto.evaluation_ref,
        note=dto.note,
    )
    return TermDictionaryRead.model_validate(entity)


@router.post("/{id}/reject", response_model=TermDictionaryRead)
async def rejectCandidate(
    id: int,
    dto: TermDictionaryReject,
    user: CurrentUser = Depends(requireAdmin),
    db: AsyncSession = Depends(getDb),
) -> TermDictionaryRead:
    """拒绝候选（状态 ``REJECTED``，永不进 prompt）。门控同确认入口。"""
    entity = await _termDictionaryService.rejectCandidate(
        db, id, reviewedBy=user.userId, note=dto.note
    )
    return TermDictionaryRead.model_validate(entity)


@router.post("/rollback", response_model=TermDictionaryRead)
async def rollbackTerm(
    dto: TermDictionaryRollback,
    user: CurrentUser = Depends(requireAdmin),
    db: AsyncSession = Depends(getDb),
) -> TermDictionaryRead:
    """回滚到上一已发布版本（当前版本置 ``SUPERSEDED``，上一版恢复生效）。"""
    entity = await _termDictionaryService.rollbackTerm(
        db, dto.term, reviewedBy=user.userId, note=dto.note
    )
    return TermDictionaryRead.model_validate(entity)
