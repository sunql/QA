"""公共示例副本（P0-08 T05 / C06）。

把一条会话复制为**独立**的公共示例：

- 新 sessionId（``public-<uuid>``），与原会话 id 无任何可反查关系；
- 内容脱敏：不复制 citations（文档/分片地址）、图表/表格/计划/执行轨迹
  （可能含内部 id 或业务数据），正文中的 URL 与 source sessionId 替换为占位；
- 不复制 ``session_query_state`` —— 公共示例没有可与原件共享的追问上下文。

副本登记 ``session_ownership.is_public=True`` ⇒ 任意登录用户可读；因为
副本只有脱敏内容、且不携带原件引用，读副本无法反查原件。
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import SessionMessage
from app.services.session_ownership_service import SOURCE_PUBLIC, claimSessionOwnership

#: 公共示例的归属哨兵（不是真实用户；仅用于登记表 + 消息行非空约束）。
PUBLIC_EXAMPLE_OWNER = "public-example"

_URL_PATTERN = re.compile(r"https?://[^\s)\]\"']+", re.IGNORECASE)

_REDACTED_URL = "[链接已移除]"


def _redactContent(content: str, sourceSessionId: str) -> str:
    """正文脱敏：移除 URL 与源 sessionId 引用。"""
    redacted = _URL_PATTERN.sub(_REDACTED_URL, content or "")
    return redacted.replace(sourceSessionId, "[源会话已移除]")


async def createPublicExample(
    session: AsyncSession,
    *,
    sourceSessionId: str,
    createdBy: str | None = None,
) -> dict[str, object]:
    """从源会话生成公共示例副本，返回新 sessionId 与复制计数。

    ``session_ownership`` 登记走独立短会话（``claimSessionOwnership``）；
    消息副本写调用方会话，由调用方 commit。源会话不存在（无消息）时返回
    0 条并仍创建空公共示例（调用方可据此判 404）。
    """
    sourceRows = (
        await session.execute(
            select(SessionMessage)
            .where(SessionMessage.session_id == sourceSessionId)
            .order_by(SessionMessage.id.asc())
        )
    ).scalars().all()

    publicSessionId = f"public-{uuid.uuid4().hex[:24]}"
    now = datetime.now(UTC)
    copied = 0
    for row in sourceRows:
        session.add(
            SessionMessage(
                session_id=publicSessionId,
                role=row.role,
                content=_redactContent(row.content, sourceSessionId),
                # 公共示例不保留可反查原件的任何引用/内部负载。
                question=(
                    _redactContent(row.question, sourceSessionId)
                    if row.question is not None
                    else None
                ),
                sql_generated=None,
                channel=row.channel,
                citations=None,
                user_id=PUBLIC_EXAMPLE_OWNER,
                interrupted=False,
                chart_type=None,
                chart_option=None,
                table_option=None,
                visual_rationale=None,
                query_plan=None,
                steps_snapshot=None,
                agent_trace=None,
                created_time=now,
                updated_time=now,
            )
        )
        copied += 1

    await claimSessionOwnership(
        publicSessionId,
        PUBLIC_EXAMPLE_OWNER,
        source=SOURCE_PUBLIC,
        isPublic=True,
    )
    await session.commit()
    return {
        "sourceSessionId": sourceSessionId,
        "publicSessionId": publicSessionId,
        "copiedMessages": copied,
        "createdBy": createdBy,
    }
