"""Chat 逻辑请求幂等（V1.3 · A02 · P1-01）。

口径：
- **逻辑请求** = ``sessionId`` + ``Idempotency-Key``（可选 header，≤128 字符）；
  确定性派生执行号（``execution_context.deterministicExecutionId``）；
- **一次尝试** = 同逻辑请求内的一次执行尝试（重试由 ``attemptKey`` 区分，
  不改执行号）。

重复投递同逻辑请求：
- 已有 assistant 行（``session_message`` 的 ``(session_id, execution_id)`` 唯一键）
  ⇒ 直接回放首次结果（同步：完整 ``ChatResponse``；流式：token + done），
  **不重复调用模型、不重复写消息 / 查询状态 / 证据**；
- 没有 ⇒ 正常执行；执行完成后由唯一键 + 落库前查重双保险。

⚠️ 不带 ``Idempotency-Key`` 的请求完全走旧语义（重试 = 新一轮、新执行号），
基线（重试后消息 4 条 / 新执行号）逐字不变。
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import IntentType
from app.domain.models import SessionMessage
from app.domain.schemas import ChatResponse
from app.services.stream_events import EVENT_DONE, EVENT_META, EVENT_TOKEN, StreamEvent

logger = logging.getLogger(__name__)

IDEMPOTENCY_KEY_HEADER = "Idempotency-Key"
MAX_IDEMPOTENCY_KEY_LEN = 128


def normalizeIdempotencyKey(raw: str | None) -> str | None:
    """header 归一：去空白；空 ⇒ None；超长 ⇒ 截断前的非法输入由调用方拒绝。"""
    if raw is None:
        return None
    key = raw.strip()
    if not key:
        return None
    return key[:MAX_IDEMPOTENCY_KEY_LEN]


async def findAssistantMessage(
    session: AsyncSession, *, sessionId: str, executionId: uuid.UUID
) -> SessionMessage | None:
    """按 (session_id, execution_id) 找已落库的 chat assistant 行。"""
    stmt = (
        select(SessionMessage)
        .where(
            SessionMessage.session_id == sessionId,
            SessionMessage.role == "assistant",
            SessionMessage.channel == "chat",
            SessionMessage.execution_id == executionId,
        )
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


def buildSyncReplay(row: SessionMessage, executionId: uuid.UUID) -> ChatResponse:
    """同步入口的幂等回放（不调模型、不写库）。"""
    return ChatResponse(
        answer=row.content,
        intent=(
            IntentType.QUERY.value if row.sql_generated else IntentType.CHITCHAT.value
        ),
        sql=row.sql_generated,
        execution_id=str(executionId),
        tokensUsed=0,
        cost=float(row.token_cost_usd or 0.0),
        modelName=None,
    )


def buildStreamReplay(
    row: SessionMessage, executionId: uuid.UUID
) -> list[StreamEvent]:
    """流式入口的幂等回放（token + done；不调模型、不写库）。"""
    intent = IntentType.QUERY.value if row.sql_generated else IntentType.CHITCHAT.value
    return [
        StreamEvent(EVENT_META, {"intent": intent, "idempotentReplay": True}),
        StreamEvent(EVENT_TOKEN, {"content": row.content}),
        StreamEvent(
            EVENT_DONE,
            {
                "tokensUsed": 0,
                "cost": float(row.token_cost_usd or 0.0),
                "modelName": None,
                "executionId": str(executionId),
                "idempotentReplay": True,
            },
        ),
    ]


def summarizeReplay(row: SessionMessage) -> dict[str, Any]:
    """日志用摘要（不含正文）。"""
    return {
        "executionId": str(row.execution_id) if row.execution_id else None,
        "answerLength": len(row.content or ""),
        "hasSql": bool(row.sql_generated),
    }


__all__ = [
    "IDEMPOTENCY_KEY_HEADER",
    "MAX_IDEMPOTENCY_KEY_LEN",
    "buildStreamReplay",
    "buildSyncReplay",
    "findAssistantMessage",
    "normalizeIdempotencyKey",
    "summarizeReplay",
]
