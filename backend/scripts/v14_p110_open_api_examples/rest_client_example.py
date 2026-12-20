#!/usr/bin/env python3
"""P1-10 · REST 只读客户端示例（T08 可执行示例；未连接真实双应用联调）。

从环境读取测试凭据（绝不打印令牌）：
- ``OPEN_API_BASE_URL``：服务地址（如 http://localhost:8000）
- ``OPEN_API_BEARER_TOKEN``：测试凭据（Bearer JWT）
- ``OPEN_API_APP_ID``：受托应用 id（如 app-procurement）
- ``OPEN_API_QUESTION``（可选）：问题，默认「哪些订单逾期？」
- ``OPEN_API_RUN_ID``（可选）：直接取证时的 runId
- ``OPEN_API_TIMEOUT_SECONDS``（可选）：HTTP 超时，默认 10

流程：初始化 → 查询 → 有 runId 时取证 → 错误处理。
退出码：0 成功；2 缺少必填配置；3 身份/握手被拒；4 查询业务拒绝；
        5 证据业务拒绝；6 传输/协议错误。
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
EXIT_QUERY_REJECTED = 4
EXIT_EVIDENCE_REJECTED = 5
EXIT_TRANSPORT = 6

_REDACT_FIELDS = frozenset({"authorization", "token", "secret", "password", "apiKey"})


def redactReceipt(value: Any) -> Any:
    """脱敏回执：递归丢弃凭据字段（绝不回显 Bearer/secret）。"""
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


def classifyErrorStatus(statusCode: int, stage: str) -> int:
    if statusCode in (401, 403, 404):
        return EXIT_AUTH
    if stage == "query":
        return EXIT_QUERY_REJECTED
    return EXIT_EVIDENCE_REJECTED


def _errorSummary(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except Exception:  # noqa: BLE001
        return {"status": response.status_code}
    details = body.get("details") if isinstance(body, dict) else None
    detail = body.get("detail") if isinstance(body, dict) else None
    summary: dict[str, Any] = {
        "status": response.status_code,
        "success": body.get("success") if isinstance(body, dict) else None,
        "error": body.get("error") if isinstance(body, dict) else None,
    }
    if isinstance(details, dict):
        summary["category"] = details.get("category")
        summary["code"] = details.get("code")
        summary["requestId"] = details.get("requestId")
    if isinstance(detail, dict):
        summary["code"] = summary.get("code") or detail.get("code")
    return redactReceipt(summary)


def _querySummary(body: dict[str, Any]) -> dict[str, Any]:
    facts = body.get("facts") or []
    return redactReceipt(
        {
            "outcome": body.get("outcome"),
            "appVersion": body.get("appVersion"),
            "executionId": body.get("executionId"),
            "runId": body.get("runId"),
            "requestId": body.get("requestId"),
            "factCount": len(facts),
            "facts": [
                {
                    "organization": f.get("organization"),
                    "rowKey": f.get("rowKey"),
                    "metric": f.get("metric"),
                    "value": f.get("value"),
                    "unit": f.get("unit"),
                    "citations": [
                        {
                            "versionId": c.get("versionId"),
                            "locator": c.get("locator"),
                        }
                        for c in (f.get("citations") or [])
                    ],
                }
                for f in facts
            ],
        }
    )


def _evidenceSummary(body: dict[str, Any]) -> dict[str, Any]:
    items = body.get("items") or []
    return redactReceipt(
        {
            "runId": body.get("runId"),
            "executionId": body.get("executionId"),
            "appVersion": body.get("appVersion"),
            "requestId": body.get("requestId"),
            "total": body.get("total"),
            "items": [
                {
                    "evidenceId": item.get("evidenceId"),
                    "versionId": item.get("versionId"),
                    "locator": item.get("locator"),
                    "sourceType": item.get("sourceType"),
                }
                for item in items
            ],
        }
    )


def main() -> int:
    baseUrl = os.environ.get("OPEN_API_BASE_URL", "").rstrip("/")
    token = os.environ.get("OPEN_API_BEARER_TOKEN", "")
    appId = os.environ.get("OPEN_API_APP_ID", "")
    if not baseUrl or not token or not appId:
        print(
            "[rest-example] 缺少 OPEN_API_BASE_URL / OPEN_API_BEARER_TOKEN / OPEN_API_APP_ID",
            file=sys.stderr,
        )
        return EXIT_CONFIG
    question = os.environ.get("OPEN_API_QUESTION", "哪些订单逾期？")
    runIdEnv = os.environ.get("OPEN_API_RUN_ID", "")
    timeoutSeconds = float(os.environ.get("OPEN_API_TIMEOUT_SECONDS", "10"))
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    with httpx.Client(timeout=timeoutSeconds) as client:
        # 1) 初始化：确认身份可被服务端解析（未授权时返回 401/403）
        try:
            health = client.get(f"{baseUrl}/api/v1/health")
        except httpx.HTTPError as exc:
            print(f"[rest-example] 传输错误: {type(exc).__name__}", file=sys.stderr)
            return EXIT_TRANSPORT
        print("[rest-example] init:", json.dumps({"health": health.status_code}))

        # 2) 查询
        try:
            queryResp = client.post(
                f"{baseUrl}/api/v1/open/apps/{appId}/query",
                headers=headers,
                json={"question": question},
            )
        except httpx.HTTPError as exc:
            print(f"[rest-example] 传输错误: {type(exc).__name__}", file=sys.stderr)
            return EXIT_TRANSPORT
        if queryResp.status_code != 200:
            print(
                "[rest-example] query rejected:",
                json.dumps(_errorSummary(queryResp), ensure_ascii=False),
            )
            return classifyErrorStatus(queryResp.status_code, "query")
        queryBody = queryResp.json()
        print(
            "[rest-example] query ok:",
            json.dumps(_querySummary(queryBody), ensure_ascii=False),
        )

        # 3) 取证（有 runId 时；每次重新鉴权）
        runId = runIdEnv or queryBody.get("runId")
        if runId:
            try:
                evResp = client.get(
                    f"{baseUrl}/api/v1/open/apps/{appId}/runs/{runId}/evidence",
                    headers={"Authorization": f"Bearer {token}"},
                    params={"limit": 5},
                )
            except httpx.HTTPError as exc:
                print(
                    f"[rest-example] 传输错误: {type(exc).__name__}", file=sys.stderr
                )
                return EXIT_TRANSPORT
            if evResp.status_code != 200:
                print(
                    "[rest-example] evidence rejected:",
                    json.dumps(_errorSummary(evResp), ensure_ascii=False),
                )
                return classifyErrorStatus(evResp.status_code, "evidence")
            print(
                "[rest-example] evidence ok:",
                json.dumps(_evidenceSummary(evResp.json()), ensure_ascii=False),
            )
        else:
            print("[rest-example] evidence skipped: no runId")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
