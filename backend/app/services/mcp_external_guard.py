"""外部 MCP 只读守卫（P1-10 · T05）。

在 fastmcp 的组件中间件层，对**外部 HTTP/SSE**（``/mcp/``）请求强制执行：
1. ``tools/list`` 只返回 ``EXTERNAL_MCP_ALLOWED_TOOLS``（已批准只读工具）；
2. ``tools/call`` 对未列入白名单的工具（含两个 Wiki 写工具）直接拒绝——
   **不进 handler、不触发任何 DB 写入**，协议层表现为工具业务拒绝（``isError``）；
3. stdio 与进程内直接调用（无 HTTP 请求上下文）保持原有 10 个工具与写能力，
   不改变既有内部路径与测试。

默认不开放：写工具、预览工具（LLM 调用）与未知工具一律不在外部白名单。
"""

from __future__ import annotations

from collections.abc import Sequence

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import Tool

from app.api.mcp_auth import isExternalMcpRequest
from app.services.open_api_errors import (
    ErrorCategory,
    OpenApiException,
    OpenApiFailure,
    toMcpToolError,
)
from app.services.open_api_registry import (
    isExternalMcpToolAllowed,
)

MCP_TOOL_NOT_ALLOWED_MESSAGE = "该工具未对外部客户端开放"


def _deniedError(toolName: str) -> ToolError:
    failure = OpenApiFailure(
        category=ErrorCategory.SCOPE_INSUFFICIENT,
        code="MCP_TOOL_NOT_ALLOWED",
        httpStatus=403,
        message=MCP_TOOL_NOT_ALLOWED_MESSAGE,
    )
    return toMcpToolError(OpenApiException(failure))


class ExternalMcpReadOnlyGuard(Middleware):
    """外部 MCP 面的只读过滤与调用前独立校验。"""

    async def on_list_tools(
        self,
        context: MiddlewareContext[object],
        call_next: CallNext[object, Sequence[Tool]],
    ) -> Sequence[Tool]:
        tools = await call_next(context)
        if not isExternalMcpRequest():
            return tools
        return [tool for tool in tools if isExternalMcpToolAllowed(tool.name)]

    async def on_call_tool(
        self,
        context: MiddlewareContext[object],
        call_next: CallNext[object, Tool],
    ) -> Tool:
        message = getattr(context, "message", None)
        toolName = getattr(message, "name", "") or ""
        if isExternalMcpRequest() and not isExternalMcpToolAllowed(toolName):
            raise _deniedError(toolName)
        return await call_next(context)


__all__ = ["ExternalMcpReadOnlyGuard", "MCP_TOOL_NOT_ALLOWED_MESSAGE"]
