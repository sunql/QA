#!/usr/bin/env python3
"""Q4-C01 · 真实 HTTP 请求/响应轨迹（脱敏；token 不回显）。

覆盖：真实登录 → 导航 → 列表（含 B02 发布状态）→ 详情 → 普通用户/无权对照。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = os.environ.get("Q4C01_API_BASE", "http://127.0.0.1:8041/api/v1")
PASSWORD = os.environ.get("Q4C01_PASSWORD", "")


def http(method: str, path: str, body=None, token=None):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, raw


def leaves(body):
    acc = []

    def walk(node):
        if node.get("kind") == "page":
            acc.append(node.get("code"))
        for child in node.get("children", []) or []:
            walk(child)

    for center in body.get("centers", []) or []:
        walk(center)
    return acc


def main() -> int:
    trace = {"capturedAt": datetime.now(timezone.utc).isoformat(), "base": BASE, "steps": []}
    tokens: dict[str, str] = {}
    for username in ("q4c01_admin", "q4c01_user", "q4c01_noauth"):
        status, body = http("POST", "/auth/login", {"username": username, "password": PASSWORD})
        step = {
            "step": f"login:{username}",
            "method": "POST",
            "path": "/auth/login",
            "requestBody": {"username": username, "password": "<redacted>"},
            "status": status,
            "response": {
                "tokenType": body.get("tokenType") if isinstance(body, dict) else None,
                "accessToken": "<redacted:JWT>",
                "expiresIn": body.get("expiresIn") if isinstance(body, dict) else None,
                "mustChangePassword": body.get("mustChangePassword") if isinstance(body, dict) else None,
                "user": body.get("user") if isinstance(body, dict) else body,
            },
        }
        trace["steps"].append(step)
        if status == 200:
            tokens[username] = body["accessToken"]
            s2, nav = http("GET", "/menu-config/navigation", token=tokens[username])
            lv = leaves(nav) if isinstance(nav, dict) else []
            trace["steps"].append(
                {
                    "step": f"nav:{username}",
                    "method": "GET",
                    "path": "/menu-config/navigation",
                    "status": s2,
                    "response": {
                        "centers": [c.get("code") for c in (nav.get("centers", []) if isinstance(nav, dict) else [])],
                        "sortOrders": [c.get("sortOrder") for c in (nav.get("centers", []) if isinstance(nav, dict) else [])],
                        "leafEntries": len(lv),
                        "distinctLeaves": len(set(lv)),
                        "utilities": [u.get("code") for u in (nav.get("utilities", []) or [])] if isinstance(nav, dict) else [],
                        "warnings": len(nav.get("warnings", []) or []) if isinstance(nav, dict) else None,
                    },
                }
            )
            s3, rows = http("GET", "/business-objects", token=tokens[username])
            trace["steps"].append(
                {
                    "step": f"list:{username}",
                    "method": "GET",
                    "path": "/business-objects",
                    "status": s3,
                    "response": {
                        "count": len(rows) if isinstance(rows, list) else None,
                        "b02": {
                            r["code"]: {
                                "publishStatus": r.get("publishStatus"),
                                "publishedReleaseId": r.get("publishedReleaseId"),
                                "publishedReleaseVersion": r.get("publishedReleaseVersion"),
                            }
                            for r in rows
                            if isinstance(r, dict) and str(r.get("code", "")).startswith("B02")
                        }
                        if isinstance(rows, list)
                        else None,
                    },
                }
            )
    # 详情（admin / user）
    for username in ("q4c01_admin", "q4c01_user", "q4c01_noauth"):
        token = tokens.get(username)
        if not token:
            continue
        s4, detail = http("GET", "/business-objects/B02OBJ01", token=token)
        trace["steps"].append(
            {
                "step": f"detail:B02OBJ01:{username}",
                "method": "GET",
                "path": "/business-objects/B02OBJ01",
                "status": s4,
                "response": {
                    "code": detail.get("code") if isinstance(detail, dict) else None,
                    "publishStatus": detail.get("publishStatus") if isinstance(detail, dict) else None,
                    "publishedReleaseVersion": detail.get("publishedReleaseVersion") if isinstance(detail, dict) else None,
                    "error": detail.get("error") if isinstance(detail, dict) else None,
                },
            }
        )
    print(json.dumps(trace, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
