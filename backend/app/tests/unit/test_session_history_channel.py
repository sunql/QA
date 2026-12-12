"""session_history_service.channel 过滤测试。"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.session_history_service import SessionHistoryService


@pytest.mark.asyncio
async def test_listChatSessions_filters_by_channel() -> None:
    """channel='doc_qa' 时主聚合 SQL 必须含 channel='doc_qa' 过滤。

    ⚠️ 必须传 ``viewerUserId``（P0-08 起）：不传身份时服务层走 fail-closed
    分支（``WHERE false``），而 **SQLAlchemy 的 ``and_()`` 会短路布尔常量**
    ⇒ 编译结果只剩 ``WHERE false``、channel 过滤被优化掉 ⇒ 本断言看不到它。
    传了身份才走真实查询形状。
    """
    svc = SessionHistoryService()
    session = MagicMock()
    session.execute = AsyncMock(
        return_value=MagicMock(scalars=lambda: MagicMock(all=lambda: []))
    )

    await svc.listChatSessions(
        session, limit=10, offset=0, channel="doc_qa", viewerUserId="u-1"
    )

    # 取首次 session.execute 调用 —— 主聚合 SELECT 是带 channel 过滤的那条；
    # 后续 _buildLastMessageContentMap 调用不带 channel（按 session_ids IN 过滤）。
    stmt = session.execute.call_args_list[0].args[0]
    compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
    assert "channel = 'doc_qa'" in compiled
    # P0-08：归属过滤同样在 WHERE 里（分页/计数之前）
    assert "user_id = 'u-1'" in compiled


@pytest.mark.asyncio
async def test_listChatSessions_default_channel_is_chat() -> None:
    """未传 channel 时默认 'chat'（向后兼容既有聊天行为）。"""
    svc = SessionHistoryService()
    session = MagicMock()
    session.execute = AsyncMock(
        return_value=MagicMock(scalars=lambda: MagicMock(all=lambda: []))
    )

    await svc.listChatSessions(session, limit=10, offset=0, viewerUserId="u-1")

    stmt = session.execute.call_args_list[0].args[0]
    compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
    assert "channel = 'chat'" in compiled


@pytest.mark.asyncio
async def test_listChatSessions_without_identity_returns_empty() -> None:
    """无身份 ⇒ fail-closed 空集（P0-08）：不传 viewer 时不得返回任何会话。

    这是**有意**的收紧 —— 此前无身份等于「全量可读」，拿到 sessionId 就能
    读别人的标题/费用。用 ``WHERE false`` 而不是哨兵用户名，避免撞上真实用户。
    """
    svc = SessionHistoryService()
    session = MagicMock()
    session.execute = AsyncMock(
        return_value=MagicMock(scalars=lambda: MagicMock(all=lambda: []))
    )

    result = await svc.listChatSessions(session, limit=10, offset=0)

    assert result == []
    stmt = session.execute.call_args_list[0].args[0]
    compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
    assert "WHERE false" in compiled
