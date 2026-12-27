"""草稿 / 投影 的 REST 端点（V1.5 INT-02 · C 线 · 草稿隔离与发布恢复）。

路由前缀 ``/api/v1/knowledge-drafts``（挂载见 ``main.py`` / ``_testapp.py``）。

权限口径
--------
- **读**：登录即可（草稿内容本身是**候选**，不是生效数据）。
- **写**（建草稿 / 审批 / 驳回 / 发布 / 重放投影）：**admin**
  ⇒ 与既有本体治理写面（``/ontology``、``/object-workbench``）同一档。

⚠️ **不代签**：本组端点只提供机制与判据；「谁审批、谁发布」由角色决定，
端点本身不代替业务签署。

⚠️ **不改其他线的契约**：本组端点**不**改发布闸门 / 差异 / 影响面判定，
只**调用**它们（见 ``app/services/knowledge/draft_change_service.py``）。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.schemas.knowledge_draft import (
    DraftCreateRequest,
    DraftPreflightIssueRead,
    DraftPreflightRead,
    DraftPreflightRequest,
    DraftPublishRead,
    DraftPublishRequest,
    DraftRead,
    ProjectionRead,
    ProjectionReplayRequest,
)
from app.services.knowledge.draft_change_service import (
    DraftItemInput,
    draftChangeService,
)
from app.services.knowledge.draft_preflight import preflightItems
from app.services.knowledge.release_projection_service import (
    PROJECTION_TARGETS,
    listProjections,
    replayProjections,
)

router = APIRouter(tags=["knowledge-drafts"])


def _noStore(response: Response) -> None:
    """草稿与投影状态不进浏览器 / 代理缓存。"""
    response.headers["Cache-Control"] = "no-store"


@router.get("", response_model=list[DraftRead])
async def listKnowledgeDrafts(
    response: Response,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    releaseId: int | None = Query(
        default=None, ge=1, description="按发布产物 releaseId 精确过滤（先过滤再分页）"
    ),
    session: AsyncSession = Depends(getDb),
    _user: CurrentUser = Depends(getCurrentUser),
) -> list[DraftRead]:
    """列草稿组（按草稿键倒序；可选 releaseId 精确过滤 ⇒ 来源草稿反查）。"""
    _noStore(response)
    groups = await draftChangeService.listDrafts(
        session, limit=limit, offset=offset, releaseId=releaseId
    )
    return [DraftRead.model_validate(group.asJson()) for group in groups]


@router.post("", response_model=DraftRead, status_code=201)
async def createKnowledgeDraft(
    response: Response,
    payload: DraftCreateRequest,
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> DraftRead:
    """建一个草稿组（**不写生效表** ⇒ 生效数据不变）。"""
    _noStore(response)
    group = await draftChangeService.openDraft(
        session,
        draftKey=payload.draft_key,
        items=[
            DraftItemInput(
                kind=item.kind,
                operation=item.operation,
                targetId=item.target_id,
                payload=dict(item.payload),
            )
            for item in payload.items
        ],
        actor=user.userId,
    )
    return DraftRead.model_validate(group.asJson())


@router.post("/preflight", response_model=DraftPreflightRead)
async def preflightKnowledgeDraftItems(
    response: Response,
    payload: DraftPreflightRequest,
    draftKey: str | None = Query(
        default=None,
        min_length=1,
        max_length=64,
        description="可选：被预检的既有草稿键 ⇒ 排除该批次自身（避免自冲突误报）",
    ),
    session: AsyncSession = Depends(getDb),
    _user: CurrentUser = Depends(getCurrentUser),
) -> DraftPreflightRead:
    """统一预检（**零写入**；三个消费方同一问题码）。

    只读检查：载荷白名单 / 端点引用 / 关系类型 / 自环 / 三元组重复 /
    区间冲突 / 陈旧修订。与 ``openDraft`` 共用同一套校验口径。
    """
    _noStore(response)
    items = [
        DraftItemInput(
            kind=item.kind,
            operation=item.operation,
            targetId=item.target_id,
            payload=dict(item.payload),
        )
        for item in payload.items
    ]
    result = await preflightItems(
        session,
        items,
        baseDigests=[item.base_digest for item in payload.items],
        excludeDraftKey=draftKey,
    )
    return DraftPreflightRead(
        protocol_version=result.asJson()["protocolVersion"],
        ok=result.ok,
        issues=[
            DraftPreflightIssueRead(
                code=issue.code,
                message=issue.message,
                severity=issue.severity,
                field=issue.field,
                fix_hint=issue.fixHint,
                item_order=issue.itemOrder,
                target_kind=issue.targetKind,
                details=issue.details,
            )
            for issue in result.issues
        ],
    )


@router.get("/{draftKey}", response_model=DraftRead)
async def getKnowledgeDraft(
    response: Response,
    draftKey: str = Path(..., min_length=1, max_length=64),
    session: AsyncSession = Depends(getDb),
    _user: CurrentUser = Depends(getCurrentUser),
) -> DraftRead:
    """取一个草稿组（含每项的候选摘要与基线）。"""
    _noStore(response)
    group = await draftChangeService.getDraft(session, draftKey=draftKey)
    return DraftRead.model_validate(group.asJson())


@router.post("/{draftKey}/approve", response_model=DraftRead)
async def approveKnowledgeDraft(
    response: Response,
    draftKey: str = Path(..., min_length=1, max_length=64),
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> DraftRead:
    """审批：绑定**候选摘要** ⇒ 此后改动 ⇒ 旧批准失效。"""
    _noStore(response)
    group = await draftChangeService.approveDraft(
        session, draftKey=draftKey, actor=user.userId
    )
    return DraftRead.model_validate(group.asJson())


@router.post("/{draftKey}/reject", response_model=DraftRead)
async def rejectKnowledgeDraft(
    response: Response,
    draftKey: str = Path(..., min_length=1, max_length=64),
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> DraftRead:
    """驳回草稿（**历史保留**，不删）。"""
    _noStore(response)
    group = await draftChangeService.rejectDraft(
        session, draftKey=draftKey, actor=user.userId
    )
    return DraftRead.model_validate(group.asJson())


@router.post("/{draftKey}/revoke", response_model=DraftRead)
async def revokeKnowledgeDraft(
    response: Response,
    draftKey: str = Path(..., min_length=1, max_length=64),
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> DraftRead:
    """**批次撤销**：整批未发布草稿作废（REVOKED；保留行与审计，不删历史）。"""
    _noStore(response)
    group = await draftChangeService.revokeDraft(
        session, draftKey=draftKey, actor=user.userId
    )
    return DraftRead.model_validate(group.asJson())


@router.post("/{draftKey}/publish", response_model=DraftPublishRead)
async def publishKnowledgeDraft(
    response: Response,
    payload: DraftPublishRequest,
    draftKey: str = Path(..., min_length=1, max_length=64),
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
) -> DraftPublishRead:
    """**成组发布**：候选快照 → 校验 → 影响面 → 切换 → 记录投影。"""
    _noStore(response)
    result = await draftChangeService.publishDraft(
        session, draftKey=draftKey, version=payload.version, actor=user.userId
    )
    return DraftPublishRead.model_validate(result.asJson())


@router.get("/releases/{releaseId}/projections", response_model=list[ProjectionRead])
async def listReleaseProjections(
    response: Response,
    releaseId: int = Path(..., ge=1),
    session: AsyncSession = Depends(getDb),
    _user: CurrentUser = Depends(getCurrentUser),
) -> list[ProjectionRead]:
    """列一个权威版本的**投影状态**（按版本核对 ⇒ 滞后可查）。"""
    _noStore(response)
    rows = await listProjections(session, releaseId=releaseId)
    return [
        ProjectionRead(
            target=row.target,
            status=row.status,
            attempts=row.attempts,
            last_error=row.last_error,
            source_digest=row.source_digest,
            object_keys=list(row.object_keys or []),
        )
        for row in rows
    ]


@router.post("/releases/{releaseId}/projections/replay", response_model=list[ProjectionRead])
async def replayReleaseProjections(
    response: Response,
    releaseId: int = Path(..., ge=1),
    session: AsyncSession = Depends(getDb),
    user: CurrentUser = Depends(requireAdmin),
    payload: ProjectionReplayRequest | None = None,
) -> list[ProjectionRead]:
    """**重放投影**（失败可重放；按 manifest 核对 ⇒ 幂等、不重复）。"""
    _noStore(response)
    targets = tuple(payload.targets) if payload and payload.targets else PROJECTION_TARGETS
    unknown = sorted(set(targets) - set(PROJECTION_TARGETS))
    if unknown:
        from app.domain.exceptions import ValidationError

        raise ValidationError(f"未知的投影目标：{'、'.join(unknown)}")
    outcomes = await replayProjections(
        session, releaseId=releaseId, targets=targets
    )
    return [
        ProjectionRead(
            target=outcome.target,
            status=outcome.status,
            attempts=outcome.attempts,
            last_error=outcome.lastError,
            source_digest=outcome.sourceDigest,
            object_keys=list(outcome.objectKeys),
        )
        for outcome in outcomes
    ]
