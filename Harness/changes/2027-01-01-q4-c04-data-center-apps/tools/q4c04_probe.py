#!/usr/bin/env python3
"""Q4-C04 · API 探针（真实后端 8061 → 5434/qa_metadata_test_q4c04，只读）。

输出：
- evidence/01-nav-snapshot.json : 8 身份导航快照（centers/leaves/utilities/warnings）
- evidence/02-probes.json       : 目标 API 状态矩阵（200/403/422 等）+ 隐藏叶口径
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("Q4C04_API_BASE", "http://127.0.0.1:8061/api/v1")
PW = Path(os.environ.get("Q4C04_PASSWORD_FILE", "/tmp/q4c04_pw")).read_text(encoding="utf8").strip()
EVID = Path(
    os.environ.get(
        "Q4C04_EVIDENCE_DIR",
        str(Path(__file__).resolve().parents[1] / "evidence"),
    )
)
EVID.mkdir(parents=True, exist_ok=True)

IDENTITIES = [
    "q4c04_admin",
    "q4c04_data",
    "q4c04_biz",
    "q4c04_tech",
    "q4c04_po_run",
    "q4c04_po_chase",
    "q4c04_po_design",
    "q4c04_noauth",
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
            raw = resp.read().decode()
            try:
                return resp.status, (json.loads(raw) if raw else None)
            except Exception:
                return resp.status, raw[:200]
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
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
            "workspaceLeafCodes": sorted({p["code"] for p in leaves if p.get("placement") == "workspace"}),
            "utilities": [p.get("code") for p in (nav.get("utilities") or [])],
            "warningsCount": len(nav.get("warnings") or []),
            "warningReasons": sorted({w.get("reason") for w in (nav.get("warnings") or [])}),
        }

    # 目标 API 状态矩阵
    checks = [
        ("GET", "/ai-applications", None),
        ("GET", "/ai-applications/001", None),
        ("GET", "/ai-applications/designer/catalog", None),
        ("GET", "/procurement/copilot/scenarios", None),
        ("GET", "/procurement/agents/catalog", None),
        ("GET", "/procurement/pending-delivery/lines?monthsBack=12&offset=0&limit=20", None),
        ("GET", "/procurement/pending-delivery/sites", None),
        ("GET", "/business-objects", None),
        ("GET", "/object-workbench/PO", None),
        ("GET", "/kpi-catalog", None),
        ("GET", "/ontology/canvas/tree", None),
        ("GET", "/ontology/canvas/list", None),
        ("GET", "/lineage/edges", None),
        ("GET", "/data-permissions/feature-access?datasourceId=1", None),
    ]
    probes: dict[str, dict] = {}
    for u, token in tokens.items():
        row = {}
        for method, path, data in checks:
            status, body = call(method, path, token, data)
            if isinstance(body, dict) and "detail" in body:
                summary = str(body["detail"])[:160]
            elif isinstance(body, list):
                summary = f"list({len(body)})"
            elif isinstance(body, dict):
                if "features" in body:
                    summary = str(
                        [
                            {"code": f.get("code"), "allowed": f.get("allowed"), "missingTables": f.get("missingTables")}
                            for f in body["features"]
                        ]
                    )
                else:
                    summary = f"keys={list(body)[:6]}"
            else:
                summary = str(body)[:80]
            row[f"{method} {path}"] = {"status": status, "summary": summary}
        probes[u] = row

    # 存量口径（菜单行数 / 隐藏叶 / admin 可见叶）
    # 由导航快照与 menu_config 直读（via 5434，只读）
    import asyncpg

    async def menu_stats() -> dict:
        conn = await asyncpg.connect(
            f"postgresql://qa_user:{os.environ.get('Q4C04_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_q4c04"
        )
        try:
            total = await conn.fetchval("select count(*) from menu_config")
            hidden = await conn.fetch("select code from menu_config where visible=false order by code")
            centers = await conn.fetchval("select count(*) from menu_config where code like 'center.%'")
            groups = await conn.fetchval("select count(*) from menu_config where code like 'group.%'")
            items = await conn.fetchval("select count(*) from menu_config where code like 'item.%'")
            return {
                "menuConfigRows": total,
                "centers": centers,
                "groups": groups,
                "items": items,
                "visibleFalse": len(hidden),
                "hiddenCodes": [r["code"] for r in hidden],
            }
        finally:
            await conn.close()

    import asyncio

    stats = asyncio.run(menu_stats())

    admin_nav = nav_snapshot["q4c04_admin"]
    hidden_codes = stats["hiddenCodes"]
    visible_leaf_codes = admin_nav["leafCodes"]
    hidden_absent = [c for c in hidden_codes if c.startswith("item.") and c not in visible_leaf_codes]

    out = {
        "capturedAt": datetime.now(timezone.utc).isoformat(),
        "stack": {"frontend": "http://127.0.0.1:5211", "backend": API, "db": "5434/qa_metadata_test_q4c04"},
        "menuStats": stats,
        "adminVisibleUniqueLeafCodes": len(visible_leaf_codes),
        "hiddenItemCodesAbsentFromAdminNav": hidden_absent,
        "probes": probes,
    }
    (EVID / "01-nav-snapshot.json").write_text(
        json.dumps(nav_snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    (EVID / "02-probes.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(json.dumps({"nav": {k: v["uniqueLeafCodes"] for k, v in nav_snapshot.items()}, "menu": stats, "visibleUnique": len(visible_leaf_codes), "hiddenAbsent": hidden_absent}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
