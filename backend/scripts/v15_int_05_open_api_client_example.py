#!/usr/bin/env python3
"""INT-05 · 开放 REST/MCP 双端一致性客户端示例（可执行 SDK 样例 + 脱敏回执）。

同一凭据、同一应用分别走 **REST** 与 **MCP** 两端，比对
「行键 / 指标 / 数值 / 单位 / 引用版本 / 应用版本」⇒ 三端（含内部入口）
口径一致性的**外部可复核**证据。

环境变量（**绝不打印令牌**）：
- ``OPEN_API_BASE_URL``：服务地址（默认 http://localhost:8000）
- ``OPEN_API_BEARER_TOKEN``：真实 Bearer 凭据（服务端校验过的最终用户）
- ``OPEN_API_APP_ID``：受托应用 id（如 procurement-readonly）
- ``OPEN_API_QUESTION``（可选）：问题，默认「哪些订单逾期？」
- ``OPEN_API_FILTERS``（可选）：JSON 筛选对象，默认 ``{}``
- ``OPEN_API_TIMEOUT_SECONDS``（可选）：默认 10

退出码：0 两端一致且取证成功；2 缺少必填配置；3 身份/握手被拒；
        4 业务拒绝（查询或取证）；5 传输/协议错误；6 两端口径不一致。
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

import httpx

EXIT_OK = 0
EXIT_CONFIG = 2
EXIT_AUTH = 3
EXIT_REJECTED = 4
EXIT_TRANSPORT = 5
EXIT_MISMATCH = 6

_REDACT_FIELDS = frozenset({"authorization", "token", "secret", "password", "apiKey"})


def redactReceipt(value: Any) -> Any:
    """脱敏回执：递归丢弃凭据字段（绝不回显 Bearer / secret）。"""
    if isinstance(value, dict):
        return {
            key: ("***" if key.lower() in _REDACT_FIELDS else redactReceipt(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redactReceipt(item) for item in value]
    if isinstance(value, str) and value.lower().startswith("bearer "):
        return "Bearer ***"
    return value


def factTuples(payload: dict[str, Any]) -> list[tuple[Any, ...]]:
    """事实 → 可比较元组（行键 / 指标 / 数值 / 单位）。"""
    return sorted(
        (
            fact.get("rowKey"),
            fact.get("metric"),
            str(fact.get("value")),
            fact.get("unit"),
        )
        for fact in (payload.get("facts") or [])
    )


def citationTuples(payload: dict[str, Any]) -> list[tuple[Any, ...]]:
    """引用 → 可比较元组（文档 / 版本 / 定位）。"""
    return sorted(
        (item.get("documentId"), item.get("versionId"), item.get("locator"))
        for item in (payload.get("citations") or [])
    )


def summarize(payload: dict[str, Any]) -> dict[str, Any]:
    return redactReceipt(
        {
            "outcome": payload.get("outcome"),
            "appVersion": payload.get("appVersion"),
            "runId": payload.get("runId"),
            "executionId": payload.get("executionId"),
            "requestId": payload.get("requestId"),
            "factCount": len(payload.get("facts") or []),
            "facts": [
                {
                    "organization": fact.get("organization"),
                    "rowKey": fact.get("rowKey"),
                    "metric": fact.get("metric"),
                    "value": fact.get("value"),
                    "unit": fact.get("unit"),
                }
                for fact in (payload.get("facts") or [])
            ],
            "citations": [
                {
                    "documentId": item.get("documentId"),
                    "versionId": item.get("versionId"),
                    "locator": item.get("locator"),
                }
                for item in (payload.get("citations") or [])
            ],
        }
    )


def errorSummary(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except Exception:  # noqa: BLE001
        return {"status": response.status_code}
    details = body.get("details") if isinstance(body, dict) else None
    summary: dict[str, Any] = {
        "status": response.status_code,
        "success": body.get("success") if isinstance(body, dict) else None,
        "error": body.get("error") if isinstance(body, dict) else None,
    }
    if isinstance(details, dict):
        summary["category"] = details.get("category")
        summary["code"] = details.get("code")
        summary["requestId"] = details.get("requestId")
    return redactReceipt(summary)


def restQuery(
    client: httpx.Client, baseUrl: str, token: str, appId: str, body: dict[str, Any]
) -> httpx.Response:
    return client.post(
        f"{baseUrl}/api/v1/open/apps/{appId}/query",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json=body,
    )


def mcpAppQuery(
    client: httpx.Client, baseUrl: str, token: str, appId: str, body: dict[str, Any]
) -> tuple[int, Any]:
    """MCP 端 ``app_query``（streamable-http JSON-RPC）。"""
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    initialize = client.post(
        f"{baseUrl}/mcp/",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "v15-int05-example", "version": "1"},
            },
        },
    )
    if initialize.status_code != 200:
        return initialize.status_code, None
    sessionId = initialize.headers.get("mcp-session-id")
    callHeaders = dict(headers)
    if sessionId:
        callHeaders["mcp-session-id"] = sessionId
    called = client.post(
        f"{baseUrl}/mcp/",
        headers=callHeaders,
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "app_query",
                "arguments": {
                    "app_id": appId,
                    "question": body.get("question", ""),
                    "filters": body.get("filters") or {},
                },
            },
        },
    )
    if called.status_code != 200:
        return called.status_code, None
    return 200, _parseRpc(called)


def _parseRpc(response: httpx.Response) -> Any:
    contentType = response.headers.get("content-type", "")
    if "text/event-stream" in contentType:
        for line in response.text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
        raise ValueError("SSE 响应里没有 data 行")
    return response.json()


def main() -> int:
    baseUrl = os.environ.get("OPEN_API_BASE_URL", "http://localhost:8000").rstrip("/")
    token = os.environ.get("OPEN_API_BEARER_TOKEN", "")
    appId = os.environ.get("OPEN_API_APP_ID", "")
    if not token or not appId:
        print(
            "[int05-example] 缺少 OPEN_API_BEARER_TOKEN / OPEN_API_APP_ID",
            file=sys.stderr,
        )
        return EXIT_CONFIG
    question = os.environ.get("OPEN_API_QUESTION", "哪些订单逾期？")
    try:
        filters = json.loads(os.environ.get("OPEN_API_FILTERS", "{}"))
    except json.JSONDecodeError:
        print("[int05-example] OPEN_API_FILTERS 不是合法 JSON", file=sys.stderr)
        return EXIT_CONFIG
    timeoutSeconds = float(os.environ.get("OPEN_API_TIMEOUT_SECONDS", "10"))
    body = {"question": question, "filters": filters}

    with httpx.Client(timeout=timeoutSeconds) as client:
        try:
            restResp = restQuery(client, baseUrl, token, appId, body)
            mcpStatus, mcpPayload = mcpAppQuery(client, baseUrl, token, appId, body)
        except (httpx.HTTPError, ValueError) as exc:
            print(f"[int05-example] 传输错误: {type(exc).__name__}", file=sys.stderr)
            return EXIT_TRANSPORT

        if restResp.status_code != 200:
            print(
                "[int05-example] REST query rejected:",
                json.dumps(errorSummary(restResp), ensure_ascii=False),
            )
            return EXIT_AUTH if restResp.status_code in (401, 403, 404) else EXIT_REJECTED
        restBody = restResp.json()
        print(
            "[int05-example] REST receipt:",
            json.dumps(summarize(restBody), ensure_ascii=False),
        )

        if mcpStatus != 200:
            print(f"[int05-example] MCP 握手/调用被拒: HTTP {mcpStatus}", file=sys.stderr)
            return EXIT_AUTH if mcpStatus in (401, 403, 404) else EXIT_REJECTED
        mcpResult = (mcpPayload or {}).get("result") or {}
        if mcpResult.get("isError") is True:
            print(
                "[int05-example] MCP 工具业务拒绝:",
                json.dumps(
                    redactReceipt({"text": (mcpResult.get("content") or [{}])[0].get("text")}),
                    ensure_ascii=False,
                ),
            )
            return EXIT_REJECTED
        mcpBody = json.loads((mcpResult.get("content") or [{}])[0].get("text") or "{}")
        print(
            "[int05-example] MCP receipt:",
            json.dumps(summarize(mcpBody), ensure_ascii=False),
        )

        sameFacts = factTuples(restBody) == factTuples(mcpBody)
        sameCitations = citationTuples(restBody) == citationTuples(mcpBody)
        sameVersion = restBody.get("appVersion") == mcpBody.get("appVersion")
        verdict = {
            "factsEqual": sameFacts,
            "citationsEqual": sameCitations,
            "appVersionEqual": sameVersion,
            "restAppVersion": restBody.get("appVersion"),
            "mcpAppVersion": mcpBody.get("appVersion"),
        }
        print("[int05-example] consistency:", json.dumps(verdict, ensure_ascii=False))
        if not (sameFacts and sameCitations and sameVersion):
            return EXIT_MISMATCH

        runId = restBody.get("runId")
        if runId:
            try:
                evResp = client.get(
                    f"{baseUrl}/api/v1/open/apps/{appId}/runs/{runId}/evidence",
                    headers={"Authorization": f"Bearer {token}"},
                    params={"limit": 20},
                )
            except httpx.HTTPError as exc:
                print(f"[int05-example] 传输错误: {type(exc).__name__}", file=sys.stderr)
                return EXIT_TRANSPORT
            if evResp.status_code != 200:
                print(
                    "[int05-example] evidence rejected:",
                    json.dumps(errorSummary(evResp), ensure_ascii=False),
                )
                return EXIT_REJECTED
            print(
                "[int05-example] evidence receipt:",
                json.dumps(redactReceipt(evResp.json()), ensure_ascii=False),
            )
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
