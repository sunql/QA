"""回答反馈 API（CHAT-01 · V1.5.1 A 线）。

- ``POST /api/v1/answer-feedback``：提交一条反馈（**必须带 executionId**）

本包只负责「反馈入口关联 ``executionId`` 交 OPS-01」：

- **执行号必填**：没有执行号的轮次（闲聊 / 零执行意图）前端不显示反馈入口，
  服务端也拒绝提交 —— 否则反馈无法回溯到「哪一次执行」；
- **身份服务端派生**：``actor`` 取 ``CurrentUser``，不接受请求体里的用户标识；
- **只增不改**：反馈是用户对**当时那次执行**的评价，修订它等于伪造历史 ⇒
  没有 update / delete 端点；
- **不落业务原文**：``comment`` 是用户输入，前端提示不要粘贴敏感内容；
  本表也不复制回答正文。

OPS-01（D 线）消费这张表：按 ``execution_id`` 关联评测结果与用量。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.answer_feedback_models import (
    MAX_COMMENT_LENGTH,
    RATING_DOWN,
    RATING_UP,
    REASON_CODES,
    AnswerFeedback,
)
from app.domain.exceptions import ValidationError
from app.domain.schemas import CamelModel
from app.infrastructure.rate_limit import limiter, rateLimitValue

router = APIRouter(prefix="/answer-feedback", tags=["answer-feedback"])

#: 反馈提交限流（领域:动作 常量，不用 URL 路径）。
ANSWER_FEEDBACK_LIMIT = "20/minute"
ANSWER_FEEDBACK_LIMIT_SCOPE = "answer:feedback"

#: 执行号长度上限（与表列宽一致）。
MAX_EXECUTION_ID_LENGTH = 64


class AnswerFeedbackRequest(CamelModel):
    """提交一条反馈（``extra="forbid"`` ⇒ 未知字段直接 422）。"""

    model_config = {"extra": "forbid"}

    execution_id: str = Field(
        ..., min_length=1, max_length=MAX_EXECUTION_ID_LENGTH
    )
    session_id: str | None = Field(default=None, max_length=64)
    message_id: int | None = Field(default=None, ge=1)
    rating: str = Field(..., description="up | down")
    reason_code: str | None = Field(default=None, description="结构化原因码")
    comment: str | None = Field(default=None, max_length=MAX_COMMENT_LENGTH)


class AnswerFeedbackRead(CamelModel):
    """反馈提交结果（回显执行号，便于前端确认挂对了执行）。"""

    id: int
    execution_id: str
    rating: str
    reason_code: str | None = None
    created_at: str


@router.post(
    "",
    response_model=AnswerFeedbackRead,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(rateLimitValue)
async def submitAnswerFeedback(
    request: Request,
    body: AnswerFeedbackRequest,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> AnswerFeedbackRead:
    """提交一条回答反馈（必须关联一次执行）。"""
    rating = body.rating.strip().lower()
    if rating not in (RATING_UP, RATING_DOWN):
        raise ValidationError(f"rating 必须是 {RATING_UP} 或 {RATING_DOWN}")
    reason = body.reason_code.strip().upper() if body.reason_code else None
    if reason is not None and reason not in REASON_CODES:
        raise ValidationError(f"reason_code 必须是 {', '.join(REASON_CODES)} 之一")

    actor = str(getattr(user, "userId", "") or "")
    row = AnswerFeedback(
        execution_id=body.execution_id.strip(),
        session_id=body.session_id,
        message_id=body.message_id,
        rating=rating,
        reason_code=reason,
        comment=(body.comment or "").strip() or None,
        actor=actor[:100],
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return AnswerFeedbackRead(
        id=row.id,
        execution_id=row.execution_id,
        rating=row.rating,
        reason_code=row.reason_code,
        created_at=row.created_at.isoformat() if row.created_at else "",
    )
