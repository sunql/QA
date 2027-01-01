#!/usr/bin/env python3
"""Q4-C05 · API 探针（真实后端 8062 → 5434/qa_metadata_test_q4c05，只读）。

输出：
- evidence/01-nav-snapshot.json : 3 身份导航快照（centers/leaves/utilities/warnings）
- evidence/02-probes.json       : 目标 API 状态矩阵（200/403/404 等）+ 隐藏叶口径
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

API = os.environ.get("Q4C05_API_BASE", "http://127.0.0.1:8062/api/v1")
PW = Path(os.environ.get("Q4C05_PASSWORD_FILE", "/tmp/q4c05_pw")).read_text(encoding="utf8").strip()
EVID = Path(
    os.environ.get(
        "Q4C05_EVIDENCE_DIR",
        str(Path(__file__).resolve().parents[1] / "evidence"),
    )
)
EVID.mkdir(parents=True, exist_ok=True)

IDENTITIES = ["q4c05_admin", "q4c05_know", "q4c05_noauth"]

C05_MENU_CODES = [
    "item.chat",
    "item.home",
    "item.documents",
    "item.wikiPages",
    "item.wikiChat",
    "item.wikiCategories",
    "item.wikiLinks",
    "item.wikiGraph",
    "item.documentRelationReview",
    "item.retrievalEval",
    "item.wikiConflicts",
    "item.wikiSuggestions",
    "item.wikiCoverage",
    "item.wikiImport",
    "item.contractClauses",
]


def call(method: str, path: str, token: str | None = None, data: dict | None = None) -> tuple[int, object]:
    req = urllib.request.Request(API + path, method=method)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, body, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, (json.loads(raw) if raw else None)
            except Exception:
                return resp.status, raw[:200]
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, (json.loads(raw) if raw else None)
        except Exception:
            return exc.code, raw[:300]


def login(username: str) -> str:
    status, body = call("POST", "/auth/login", data={"username": username, "password": PW})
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


def main() -> int:
    tokens = {u: login(u) for u in IDENTITIES}
    nav_snapshot = {}
    for u, token in tokens.items():
        status, nav = call("GET", "/menu-config/navigation", token)
        nav = nav or {}
        leaves = flatten_leaves(nav)
        codes = sorted({p["code"] for p in leaves})
        nav_snapshot[u] = {
            "status": status,
            "centers": [c["code"] for c in (nav.get("centers") or [])],
            "centerLeafRows": len(leaves),
            "uniqueLeafCodes": len(codes),
            "leafCodes": codes,
            "c05LeafCodesPresent": [c for c in C05_MENU_CODES if c in codes],
            "c05LeafCodesAbsent": [c for c in C05_MENU_CODES if c not in codes],
            "utilities": [p.get("code") for p in (nav.get("utilities") or [])],
            "warningsCount": len(nav.get("warnings") or []),
            "warningReasons": sorted({w.get("reason") for w in (nav.get("warnings") or [])}),
        }

    checks = [
        ("GET", "/documents?limit=5&offset=0"),
        ("GET", "/documents/1"),
        ("GET", "/documents/1/preview?html=1"),
        ("GET", "/documents/1/preview/anchor?blockIds=b_1_0000"),
        ("GET", "/documents/1/versions"),
        # 版本切换受控：同文档正确版本 200；跨文档 versionId 404
        ("GET", "/documents/SAMPLE-EVAL-001/preview?html=1&versionId=20"),
        ("GET", "/documents/SAMPLE-EVAL-001/preview?html=1&versionId=21"),
        # 撤权受控：L2 文档对默认密级（L0/L1）身份 403，admin 200
        ("GET", "/documents/288/preview?html=1"),
        # 合成会话归属（V01/V71 用）
        ("GET", "/sessions/q4c05-chat-001/messages?limit=20&tail=true"),
        ("GET", "/wiki/pages?limit=5&offset=0"),
        ("GET", "/wiki/categories/tree"),
        ("GET", "/admin/wiki-links?limit=5&offset=0"),
        ("GET", "/wiki/graph/view"),
        ("GET", "/wiki/graph/insights"),
        ("GET", "/document-relations-review?limit=5&offset=0"),
        ("GET", "/retrieval-evals?limit=5"),
        ("GET", "/wiki/conflicts?limit=5&offset=0"),
        ("GET", "/wiki/suggestions?limit=5&offset=0"),
        ("GET", "/wiki/coverage/overview"),
        ("GET", "/wiki/import/models"),
        ("GET", "/wiki/import/tasks?limit=5&offset=0"),
        ("GET", "/contract-clauses?limit=5&offset=0"),
        ("GET", "/models?activeOnly=true"),
        ("GET", "/answer-samples/capabilities"),
    ]
    probes: dict[str, dict] = {}
    for u, token in tokens.items():
        row = {}
        for method, path in checks:
            status, body = call(method, path, token)
            if isinstance(body, dict) and "detail" in body:
                summary = str(body["detail"])[:160]
            elif isinstance(body, list):
                summary = f"list({len(body)})"
            elif isinstance(body, dict):
                summary = f"keys={list(body)[:6]}"
            else:
                summary = str(body)[:80]
            row[f"{method} {path}"] = {"status": status, "summary": summary}
        probes[u] = row

    async def menu_stats() -> dict:
        conn = await asyncpg.connect(
            f"postgresql://qa_user:{os.environ.get('Q4C05_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_q4c05"
        )
        try:
            total = await conn.fetchval("select count(*) from menu_config")
            hidden = await conn.fetch("select code from menu_config where visible=false order by code")
            centers = await conn.fetchval("select count(*) from menu_config where code like 'center.%'")
            groups = await conn.fetchval("select count(*) from menu_config where code like 'group.%'")
            items = await conn.fetchval("select count(*) from menu_config where code like 'item.%'")
            c05_visible = await conn.fetch(
                "select code, visible from menu_config where code = any($1::text[]) order by code",
                C05_MENU_CODES,
            )
            return {
                "menuConfigRows": total,
                "centers": centers,
                "groups": groups,
                "items": items,
                "visibleFalse": len(hidden),
                "hiddenCodes": [r["code"] for r in hidden],
                "c05MenuVisibility": {r["code"]: r["visible"] for r in c05_visible},
            }
        finally:
            await conn.close()

    stats = asyncio.run(menu_stats())

    admin_nav = nav_snapshot["q4c05_admin"]
    hidden_codes = stats["hiddenCodes"]
    visible_leaf_codes = admin_nav["leafCodes"]
    hidden_absent = [c for c in hidden_codes if c.startswith("item.") and c not in visible_leaf_codes]

    out = {
        "capturedAt": datetime.now(timezone.utc).isoformat(),
        "stack": {"frontend": "http://127.0.0.1:5212", "backend": API, "db": "5434/qa_metadata_test_q4c05"},
        "menuStats": stats,
        "adminVisibleUniqueLeafCodes": len(visible_leaf_codes),
        "hiddenItemCodesAbsentFromAdminNav": hidden_absent,
        "c05MenuVisibility": stats["c05MenuVisibility"],
        "probes": probes,
    }
    (EVID / "01-nav-snapshot.json").write_text(
        json.dumps(nav_snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    (EVID / "02-probes.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(json.dumps({"nav": {k: v["uniqueLeafCodes"] for k, v in nav_snapshot.items()}, "menu": stats, "visibleUnique": len(visible_leaf_codes), "hiddenAbsent": len(hidden_absent)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
