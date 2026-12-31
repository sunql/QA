#!/usr/bin/env python3
"""Q4-C06 · API 探针（真实后端 8063 → 5434/qa_metadata_test_q4c06，只读为主）。

输出：
- evidence/01-nav-snapshot.json : 3 身份导航快照（centers/leaves/utilities/warnings）
- evidence/02-probes.json       : 目标 API 状态矩阵 + 隐藏叶口径 + 脱敏/越权负面用例
"""
from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import asyncpg

API = os.environ.get("Q4C06_API_BASE", "http://127.0.0.1:8063/api/v1")
PW = Path(os.environ.get("Q4C06_PASSWORD_FILE", "/tmp/q4c06_pw")).read_text(encoding="utf8").strip()
EVID = Path(
    os.environ.get(
        "Q4C06_EVIDENCE_DIR",
        str(Path(__file__).resolve().parents[1] / "evidence"),
    )
)
EVID.mkdir(parents=True, exist_ok=True)

IDENTITIES = ["q4c06_admin", "q4c06_ops", "q4c06_noauth"]

C06_MENU_CODES = [
    "item.workflowDefinitions",
    "item.workflowInstances",
    "item.workflowApprovals",
    "item.datasource",
    "item.dictionaryConfig",
    "item.adminSystemConfig",
    "item.models",
    "item.embeddings",
    "item.adminTools",
    "item.graph",
    "item.vectors",
    "item.status",
    "item.usage",
    "item.opsDashboard",
    "item.adminAudit",
    "item.adminOrganizations",
    "item.adminUsers",
    "item.adminRoles",
    "item.adminMenus",
    "item.profile",
    "item.changePassword",
]


def call(method: str, path: str, token: str | None = None, data: dict | None = None) -> tuple[int, object, str]:
    req = urllib.request.Request(API + path, method=method)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, body, timeout=45) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, (json.loads(raw) if raw else None), raw
            except Exception:
                return resp.status, raw[:200], raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, (json.loads(raw) if raw else None), raw
        except Exception:
            return exc.code, raw[:300], raw


def login(username: str) -> str:
    status, body, _ = call("POST", "/auth/login", data={"username": username, "password": PW})
    if status != 200:
        raise SystemExit(f"login failed {username}: {status}")
    return body["accessToken"]


def flatten_leaves(nav: dict) -> list[dict]:
    out: list[dict] = []
    for center in nav.get("centers") or []:
        for child in center.get("children") or []:
            if child.get("kind") == "page":
                out.append({"center": center["code"], **child})
            else:
                for page in child.get("children") or []:
                    out.append({"center": center["code"], "group": child.get("code"), **page})
    return out


def summarize(body: object, raw: str) -> str:
    if isinstance(body, dict) and "detail" in body:
        return str(body["detail"])[:160]
    if isinstance(body, list):
        return f"list({len(body)})"
    if isinstance(body, dict):
        return f"keys={list(body)[:6]}"
    return str(body)[:80]


def main() -> int:
    tokens = {u: login(u) for u in IDENTITIES}
    nav_snapshot = {}
    for u, token in tokens.items():
        status, nav, _ = call("GET", "/menu-config/navigation", token)
        nav = nav or {}
        leaves = flatten_leaves(nav)
        codes = sorted({p["code"] for p in leaves})
        nav_snapshot[u] = {
            "status": status,
            "centers": [c["code"] for c in (nav.get("centers") or [])],
            "centerLeafRows": len(leaves),
            "uniqueLeafCodes": len(codes),
            "leafCodes": codes,
            "c06LeafCodesPresent": [c for c in C06_MENU_CODES if c in codes],
            "c06LeafCodesAbsent": [c for c in C06_MENU_CODES if c not in codes],
            "utilities": [p.get("code") for p in (nav.get("utilities") or [])],
            "warningsCount": len(nav.get("warnings") or []),
            "warningReasons": sorted({w.get("reason") for w in (nav.get("warnings") or [])}),
        }

    checks = [
        # 配置运维（V48–V61）
        ("GET", "/datasources?activeOnly=false"),
        ("GET", "/datasources/1"),
        ("GET", "/models?activeOnly=false"),
        ("GET", "/models/defaults"),
        ("GET", "/embedding-providers"),
        ("GET", "/admin/system-config"),
        ("GET", "/agent-tools"),
        ("GET", "/dictionaries/DOCUMENT_TYPE/items?includeDisabled=true"),
        ("GET", "/workflow/definitions"),
        ("GET", "/workflow/admin/definitions?limit=5&offset=0"),
        ("GET", "/workflow/instances?limit=5&offset=0"),
        ("GET", "/workflow/approvals?limit=5&offset=0"),
        ("GET", "/system/status"),
        ("GET", "/system/graph/nodes?label=Class&search="),
        ("GET", "/system/vectors/stats"),
        ("GET", "/system/vectors/embeddings"),
        ("GET", "/sessions"),
        ("GET", "/sessions/usage/global"),
        ("GET", "/sessions/usage/daily"),
        ("GET", "/sessions/usage/by-model"),
        ("GET", "/ops-metrics/summary?dimension=model"),
        ("GET", "/ops-dashboard/summary?windowHours=24"),
        # 安全 / 系统管理（V62–V68 / V72）
        ("GET", "/audit?limit=5&offset=0"),
        ("GET", "/audit/1"),
        ("GET", "/organizations"),
        ("GET", "/organizations/tree"),
        ("GET", "/users"),
        ("GET", "/roles"),
        ("GET", "/roles/1/permissions"),
        ("GET", "/organizations/1/permissions"),
        ("GET", "/menu-config/admin"),
        ("GET", "/menu-config/tree"),
        ("GET", "/users/1/effective-permissions"),
        ("GET", "/auth/me"),
    ]
    probes: dict[str, dict] = {}
    secret_hits: list[dict] = []
    for u, token in tokens.items():
        row = {}
        for method, path in checks:
            status, body, raw = call(method, path, token)
            row[f"{method} {path}"] = {"status": status, "summary": summarize(body, raw)}
            if PW in raw:
                secret_hits.append({"user": u, "path": path, "where": "response"})
        probes[u] = row

    # ── 脱敏负面用例：数据源测试连接失败，错误消息不得回显口令 ──────────────
    leak_checks = {}
    for u in ("q4c06_admin", "q4c06_ops"):
        status, body, raw = call(
            "POST",
            "/datasources/test",
            tokens[u],
            data={
                "type": "postgresql",
                "host": "localhost",
                "port": 1,
                "databaseName": "nope",
                "username": "qa_user",
                "password": PW,
            },
        )
        message = (body or {}).get("message", "") if isinstance(body, dict) else ""
        leak_checks[f"{u} POST /datasources/test"] = {
            "status": status,
            "message": str(message)[:240],
            "passwordInResponse": PW in raw,
        }
        if PW in raw:
            secret_hits.append({"user": u, "path": "/datasources/test", "where": "response"})

    # ── 脱敏核对：敏感字段（password/api_key/secret）是否出现在响应体字段中 ──
    sensitive_field_scan = {}
    for u in ("q4c06_admin", "q4c06_ops"):
        for path in [
            "/datasources?activeOnly=false",
            "/models?activeOnly=false",
            "/embedding-providers",
            "/system/status",
            "/admin/system-config",
        ]:
            status, body, raw = call("GET", path, tokens[u])
            keys: list[str] = []
            def walk(obj: object) -> None:
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        kl = k.lower()
                        if (
                            "password" in kl
                            or "api_key" in kl
                            or "apikey" in kl
                            or "secret" in kl
                            or kl in ("token", "access_token", "refresh_token")
                        ):
                            keys.append(k)
                        walk(v)
                elif isinstance(obj, list):
                    for it in obj[:3]:
                        walk(it)
            walk(body)
            sensitive_field_scan[f"{u} GET {path}"] = {
                "status": status,
                "sensitiveKeys": sorted(set(keys)),
            }

    async def menu_stats() -> dict:
        conn = await asyncpg.connect(
            f"postgresql://qa_user:{os.environ.get('Q4C06_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_q4c06"
        )
        try:
            total = await conn.fetchval("select count(*) from menu_config")
            hidden = await conn.fetch("select code from menu_config where visible=false order by code")
            centers = await conn.fetchval("select count(*) from menu_config where code like 'center.%'")
            groups = await conn.fetchval("select count(*) from menu_config where code like 'group.%'")
            items = await conn.fetchval("select count(*) from menu_config where code like 'item.%'")
            c06_visible = await conn.fetch(
                "select code, visible from menu_config where code = any($1::text[]) order by code",
                C06_MENU_CODES,
            )
            return {
                "menuConfigRows": total,
                "centers": centers,
                "groups": groups,
                "items": items,
                "visibleFalse": len(hidden),
                "hiddenCodes": [r["code"] for r in hidden],
                "c06MenuVisibility": {r["code"]: r["visible"] for r in c06_visible},
            }
        finally:
            await conn.close()

    stats = asyncio.run(menu_stats())

    admin_nav = nav_snapshot["q4c06_admin"]
    hidden_codes = stats["hiddenCodes"]
    visible_leaf_codes = admin_nav["leafCodes"]
    hidden_absent = [c for c in hidden_codes if c.startswith("item.") and c not in visible_leaf_codes]

    out = {
        "capturedAt": datetime.now(timezone.utc).isoformat(),
        "stack": {"frontend": "http://127.0.0.1:5213", "backend": API, "db": "5434/qa_metadata_test_q4c06"},
        "menuStats": stats,
        "adminVisibleUniqueLeafCodes": len(visible_leaf_codes),
        "hiddenItemCodesAbsentFromAdminNav": hidden_absent,
        "c06MenuVisibility": stats["c06MenuVisibility"],
        "secretHits": secret_hits,
        "datasourceTestLeakChecks": leak_checks,
        "sensitiveFieldScan": sensitive_field_scan,
        "probes": probes,
    }
    (EVID / "01-nav-snapshot.json").write_text(
        json.dumps(nav_snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    (EVID / "02-probes.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(json.dumps({
        "nav": {k: v["uniqueLeafCodes"] for k, v in nav_snapshot.items()},
        "visibleUnique": len(visible_leaf_codes),
        "hiddenAbsent": len(hidden_absent),
        "secretHits": len(secret_hits),
        "leakChecks": leak_checks,
        "sensitiveFieldScan": sensitive_field_scan,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
