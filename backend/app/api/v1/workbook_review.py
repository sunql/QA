"""作业指导书复核 API（批 2b-iii-b Task 5）。

挂在 ``/api/v1/documents``（与 ``document_versions`` 同 prefix / 同 tags /
同依赖；``{catalogId:int}`` 比 documents 的 ``{documentKey}`` 更精确，注册
顺序保持一致）。四个端点对应 spec §复核 API：

  GET  /{catalogId:int}/workbook/review
       复核包（版式重识别 + 问题 + 图文关系 + 绘图证据；密级 ACL）
  POST /{catalogId:int}/workbook/review/relations/{relationId:int}/decision
       关系决策（CONFIRM/REJECT，CAS 409，确认链同步 evidence；admin）
  POST /{catalogId:int}/workbook/review/issues/{issueId:int}/resolve
       问题关闭（OPEN → RESOLVED；admin）
  POST /{catalogId:int}/workbook/reassign-template
       人工指定版式后重跑关联（清旧 CANDIDATE 重生成；admin）

路由是薄壳：ACL 校验（``getDocument`` 密级 / ``requireAdmin`` 写面）后把
业务交给 ``app.services.workbook_review``。响应一律 camelCase。

边界：**CANDIDATE 关系不参与 2b-iii-c 的 Milvus 片段生成（仅 CONFIRMED 进入）**。
"""

from __future__ import annotations

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。
from typing import Literal

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.documents import getDocumentService
from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.schemas import CamelModel
from app.services.document_service import DocumentService
from app.services.workbook_review import (
    decideRelation,
    listReviewBundle,
    reassignTemplate,
    resolveIssue,
)

router = APIRouter()


class _DecisionRequest(CamelModel):
    """关系决策请求体。

    ``expectedRevision`` 可选（spec §复核 API）：GET bundle 返回的乐观版本号
    （``graphic_relation.updated_time`` 微秒时间戳）。携带则 CAS，过期 ⇒ 409。
    """

    action: Literal["CONFIRM", "REJECT"]
    expected_revision: int | None = None


class _ReassignRequest(CamelModel):
    template_key: str


@router.get(
    "/{catalogId:int}/workbook/review",
    summary="作业指导书复核包（模板/问题/关系/证据）",
)
async def getWorkbookReview(
    catalogId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """返回当前发布版本最新 READY run 的复核包（查看 = 密级权限）。

    404：目录不存在 / 无可用版本 / 尚无 READY 解析 run；403：无密级权限。
    ``template`` 由 ``identifyTemplate`` 对 run 的网格块**重新识别**得到
    （Task 4 未持久化 template_key）；未命中返回 null，前端按
    ``templateStatus`` + ``templateCandidates`` 提示人工重选。
    """
    catalog = await service.getDocument(session, catalogId, user=user)
    return await listReviewBundle(session, catalog)


@router.post(
    "/{catalogId:int}/workbook/review/relations/{relationId:int}/decision",
    summary="图文关系决策（CONFIRM/REJECT + CAS + 确认链）",
)
async def decideWorkbookRelation(
    catalogId: int,
    relationId: int,
    payload: _DecisionRequest,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """单事务：关系状态 + 对应 ``graphic_evidence.confirmation_status``。

    - ``expectedRevision`` 与当前乐观版本不符 ⇒ 409（防盲写/丢更新）；
    - CONFIRM ⇒ 证据 CONFIRMED；REJECT ⇒ 证据 REJECTED；
    - 已终态不可改判 ⇒ 409；重复同动作幂等 200；
    - 关系不属于当前 run/版本 ⇒ 404。
    """
    catalog = await service.getDocument(session, catalogId, user=admin)
    return await decideRelation(
        session,
        catalog,
        relationId,
        action=payload.action,
        expectedRevision=payload.expected_revision,
    )


@router.post(
    "/{catalogId:int}/workbook/review/issues/{issueId:int}/resolve",
    status_code=status.HTTP_200_OK,
    summary="关闭问题代码（OPEN → RESOLVED）",
)
async def resolveWorkbookIssue(
    catalogId: int,
    issueId: int,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """人工核对后关闭问题代码；重复调用幂等；不属当前 run/版本 ⇒ 404。"""
    catalog = await service.getDocument(session, catalogId, user=admin)
    return await resolveIssue(session, catalog, issueId)


@router.post(
    "/{catalogId:int}/workbook/reassign-template",
    summary="人工指定版式重跑关联（清旧 CANDIDATE，保留 CONFIRMED/RESOLVED）",
)
async def reassignWorkbookTemplate(
    catalogId: int,
    payload: _ReassignRequest,
    admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> dict:
    """按 ``templateKey`` 对当前 run 的网格重跑关联；未知模板 ⇒ 400。"""
    catalog = await service.getDocument(session, catalogId, user=admin)
    return await reassignTemplate(
        session, catalog, templateKey=payload.template_key
    )
