"""工具执行守卫（V1.4 P1-06）：统一超时边界。

所有工具 handler 调用点（编排执行器 ``invoke``、Agent 直调 runtime）共用本模块：

- 未声明 ``timeout_seconds`` ⇒ 直接调用（行为逐字不变，旧工具零影响）；
- 已声明 ⇒ ``asyncio.wait_for`` 限时；超时取消该次调用并把 ``TimeoutError``
  抛给调用方记录（编排 Runner 落 FAILED 步骤 + 清洗错误码；直调 API 记审计
  并返回友好 500），**不再继续调用后续步骤**。

本模块**不做**权限判定（权限在 ``prepare()`` 早期执行点）也不做 SQL 校验。
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.agent_tool_types import AgentTool, AgentToolContext, ToolResult

logger = logging.getLogger(__name__)


async def executeToolHandler(
    tool: AgentTool,
    session: AsyncSession,
    args: dict,
    context: AgentToolContext,
) -> ToolResult:
    """按 ``AgentTool.timeout_seconds`` 执行 handler（参数传新 dict 副本）。"""
    handlerArgs = dict(args)
    timeout = tool.timeout_seconds
    if timeout is None:
        return await tool.handler(session, handlerArgs, context)
    try:
        return await asyncio.wait_for(
            tool.handler(session, handlerArgs, context),
            timeout=float(timeout),
        )
    except TimeoutError:
        logger.warning(
            "tool handler timed out (tool=%s timeout=%.3fs)", tool.name, float(timeout)
        )
        raise
