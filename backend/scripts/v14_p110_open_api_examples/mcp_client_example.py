#!/usr/bin/env python3
"""P1-10 · MCP 只读客户端示例（T08 可执行示例；未接真实双应用联调）。

从环境读取测试凭据（绝不打印令牌）：
- ``MCP_BASE_URL``：MCP 端点（默认 http://localhost:8000/mcp/，注意尾斜杠）
- ``MCP_BEARER_TOKEN``：测试凭据（Bearer JWT）
- ``MCP_TOOL``（可选）：只读工具名，默认 ``wiki_status``
- ``MCP_TOOL_ARGS``（可选）：JSON 参数对象，默认 ``{}``
- ``MCP_TIMEOUT_SECONDS``（可选）：默认 10

流程：initialize → notifications/initialized → tools/list（校验外部无 Wiki 写工具）
→ tools/call → 错误处理。
区分握手失败（HTTP 401/403/404）与工具业务拒绝（``result.isError=true``）。
退出码：0 成功；2 缺少必填配置；3 握手/鉴权被拒；4 工具业务拒绝；5 协议/传输错误。
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

import httpx

EXIT_OK = 0
EXIT_CONFIG = 2
EXIT_HANDSHAKE = 3
EXIT_TOOL_REJECTED = 4
EXIT_PROTOCOL = 5

_WRITE_TOOLS = {"wiki_update_dimension", "wiki_update_community_topic"}
_INITIALIZE_PARAMS = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "v14-p110-mcp-example", "version": "1"},
}


def parseRpcResponse(response: httpx.Response) -> Any:
    if "text/event-stream" in response.headers.get("content-type", ""):
        for line in response.text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
        raise ValueError("SSE 响应缺少 data 行")
    return response.json()


def redactSummary(payload: Any) -> Any:
    if isinstance(payload, dict):
        out = {}
        for key, value in payload.items():
            if key.lower() in {"authorization", "token", "secret", "password"}:
                out[key] = "***"
            elif key in {"content"} and isinstance(value, list):
                out[key] = {"contentBlocks": len(value)}
            elif key in {"answer", "content", "snippet"}:
                out[key] = "***"
            else:
                out[key] = redactSummary(value)
        return out
    if isinstance(payload, list):
        return [redactSummary(item) for item in payload]
    return payload


def main() -> int:
    baseUrl = os.environ.get("MCP_BASE_URL", "http://localhost:8000/mcp/")
    token = os.environ.get("MCP_BEARER_TOKEN", "")
    if not token:
        print("[mcp-example] 缺少 MCP_BEARER_TOKEN", file=sys.stderr)
        return EXIT_CONFIG
    toolName = os.environ.get("MCP_TOOL", "wiki_status")
    try:
        toolArgs = json.loads(os.environ.get("MCP_TOOL_ARGS", "{}"))
    except json.JSONDecodeError:
        print("[mcp-example] MCP_TOOL_ARGS 不是合法 JSON", file=sys.stderr)
        return EXIT_CONFIG
    timeoutSeconds = float(os.environ.get("MCP_TIMEOUT_SECONDS", "10"))
    if toolName in _WRITE_TOOLS:
        print("[mcp-example] 示例只演示只读工具；外部写工具不可用", file=sys.stderr)
        return EXIT_CONFIG

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {token}",
    }

    with httpx.Client(timeout=timeoutSeconds) as client:
        try:
            initResp = client.post(
                baseUrl,
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": _INITIALIZE_PARAMS,
                },
            )
        except httpx.HTTPError as exc:
            print(f"[mcp-example] 传输错误: {type(exc).__name__}", file=sys.stderr)
            return EXIT_PROTOCOL
        if initResp.status_code != 200:
            print(
                "[mcp-example] handshake rejected:",
                json.dumps({"status": initResp.status_code}),
            )
            return EXIT_HANDSHAKE
        sessionId = initResp.headers.get("mcp-session-id")
        if not sessionId:
            print("[mcp-example] 握手响应缺少 mcp-session-id", file=sys.stderr)
            return EXIT_PROTOCOL
        print("[mcp-example] initialized:", json.dumps({"hasSession": True}))

        sessionHeaders = {**headers, "mcp-session-id": sessionId}
        try:
            client.post(
                baseUrl,
                headers=sessionHeaders,
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            )
            listResp = client.post(
                baseUrl,
                headers=sessionHeaders,
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            )
        except httpx.HTTPError as exc:
            print(f"[mcp-example] 传输错误: {type(exc).__name__}", file=sys.stderr)
            return EXIT_PROTOCOL
        if listResp.status_code != 200:
            print(
                "[mcp-example] tools/list rejected:",
                json.dumps({"status": listResp.status_code}),
            )
            return EXIT_HANDSHAKE
        listBody = parseRpcResponse(listResp)
        toolNames = sorted(
            t.get("name", "") for t in listBody.get("result", {}).get("tools", [])
        )
        print(
            "[mcp-example] tools/list:",
            json.dumps(
                {
                    "count": len(toolNames),
                    "hasWikiWriteTools": bool(_WRITE_TOOLS & set(toolNames)),
                }
            ),
        )

        try:
            callResp = client.post(
                baseUrl,
                headers=sessionHeaders,
                json={
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": toolName, "arguments": toolArgs},
                },
            )
        except httpx.HTTPError as exc:
            print(f"[mcp-example] 传输错误: {type(exc).__name__}", file=sys.stderr)
            return EXIT_PROTOCOL
        if callResp.status_code != 200:
            print(
                "[mcp-example] tools/call handshake rejected:",
                json.dumps({"status": callResp.status_code}),
            )
            return EXIT_HANDSHAKE
        callBody = parseRpcResponse(callResp)
        if "error" in callBody and "result" not in callBody:
            print(
                "[mcp-example] protocol error:",
                json.dumps(redactSummary(callBody.get("error", {}))),
            )
            return EXIT_PROTOCOL
        result = callBody.get("result", {})
        if result.get("isError") is True:
            text = ""
            content = result.get("content") or []
            if content and isinstance(content[0], dict):
                text = str(content[0].get("text") or "")
            category = text[1 : text.index("]")] if text.startswith("[") and "]" in text else None
            print(
                "[mcp-example] tool rejected:",
                json.dumps({"isError": True, "category": category}),
            )
            return EXIT_TOOL_REJECTED
        summary = {"isError": False, "tool": toolName, "contentSummary": redactSummary(result)}
        print("[mcp-example] call ok:", json.dumps(summary, ensure_ascii=False)[:400])
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
