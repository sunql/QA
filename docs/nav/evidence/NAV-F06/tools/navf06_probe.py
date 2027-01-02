#!/usr/bin/env python3
"""NAV-F06 · 导航/权限 API 探针（真实后端 8072 → 专用库 qa_metadata_test_navf06）。

只读探针：
- 各合成身份登录并 GET /api/v1/menu-config/navigation（导航叶快照）；
- GET /api/v1/menu-config（旧接口兼容叶集合）；
- 优先接口（V03/V07/V09/等）真实 HTTP 状态（不含响应正文，避免业务数据入证据）；
- 设计隐藏集合（menu-map.json）与存量有效隐藏集合（专用库 menu_config）双向差集。

口令仅从 NAVF06_PASSWORD_FILE 读取；连接串口令仅从 NAVF06_PG_PASSWORD 读取；不落盘。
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

API = os.environ.get("NAVF06_API_BASE", "http://127.0.0.1:8072/api/v1")
EVID = Path(
    os.environ.get(
        "NAVF06_EVIDENCE_DIR",
        str(Path(__file__).resolve().parents[1]),
    )
)
REPO = Path(__file__).resolve().parents[5]
PASSWORD = Path(os.environ.get("NAVF06_PASSWORD_FILE", "/tmp/navf06_pw")).read_text(encoding="utf8").strip()
PGPW = os.environ.get("NAVF06_PG_PASSWORD", "")
DSN = os.environ.get(
    "NAVF06_DSN",
    f"postgresql://qa_user:{PGPW}@localhost:5434/qa_metadata_test_navf06",
)

IDENTITIES = [
    "navf06_admin",
    "navf06_biz",
    "navf06_tech",
    "navf06_dual",
    "navf06_none",
    "navf06_po_chase",
    "navf06_po_design",
    "navf06_hidden_grant",
    "navf06_revoke",
]

API_PROBES = [
    ("V03", "GET", "/ai-applications"),
    ("V03", "GET", "/ai-applications/designer/catalog"),
    ("V07", "GET", "/procurement/chase/drafts"),
    ("V09", "GET", "/procurement/bindings"),
    ("V31", "GET", "/business-objects"),
    ("V30", "GET", "/data-domains"),
    ("V32", "GET", "/kpi-catalog"),
    ("V47", "GET", "/lineage/edges"),
    ("V36", "GET", "/ontology/canvas/tree"),
    ("V43", "GET", "/data-quality/rules"),
    ("V66", "GET", "/menu-config/admin"),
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
                return resp.status, raw[:120]
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, raw[:200]


def _summarize(body: object) -> str:
    if isinstance(body, dict) and "detail" in body:
        return str(body["detail"])[:160]
    if isinstance(body, list):
        return f"list({len(body)})"
    if isinstance(body, dict):
        return f"keys={list(body)[:6]}"
    return str(body)[:100]


def flatten_leaves(nav: dict) -> list[dict]:
    out: list[dict] = []
    for center in nav.get("centers") or []:
        for child in center.get("children") or []:
            if child.get("kind") == "page":
                out.append({"center": center["code"], "group": None, **child})
            else:
                for page in child.get("children") or []:
                    out.append(
                        {
                            "center": center["code"],
                            "group": child.get("code"),
                            "groupPerspectives": child.get("perspectives"),
                            **page,
                        }
                    )
    return out


async def db_snapshot() -> dict:
    conn = await asyncpg.connect(DSN)
    try:
        rows = await conn.fetch(
            "select id, code, path, visible, parent_id from menu_config order by id"
        )
        by_id = {r["id"]: r for r in rows}

        def effective_hidden(row) -> bool:
            cur = row
            while cur is not None:
                if cur["visible"] is False:
                    return True
                cur = by_id.get(cur["parent_id"]) if cur["parent_id"] else None
            return False

        menu_map = json.loads((REPO / "docs/nav/menu-map.json").read_text(encoding="utf8"))
        mm_items = {i["code"]: i for i in menu_map["items"]}
        retired_codes = {r["code"] for r in menu_map["retired"]}
        items = [r for r in rows if r["code"].startswith("item.")]
        leaves = {r["code"]: r for r in rows if r["path"]}
        live_hidden_all = sorted(c for c in leaves if effective_hidden(leaves[c]))
        live_hidden_canonical = sorted(
            c for c in mm_items if effective_hidden(leaves[c])
        )
        design_hidden = sorted(
            i["code"] for i in menu_map["items"] if i.get("hidden")
        )
        design_hidden_set = set(design_hidden)
        live_set = set(live_hidden_canonical)
        return {
            "database": await conn.fetchval("select current_database()"),
            "alembic": await conn.fetchval("select version_num from alembic_version limit 1"),
            "menuRows": len(rows),
            "menuVisibleFalse": sum(1 for r in rows if not r["visible"]),
            "menuItemRows": len(items),
            "canonicalItemCodes": len(mm_items),
            "retiredCodes": sorted(retired_codes),
            "selfHiddenItemCodes": sorted(r["code"] for r in items if not r["visible"]),
            "effectiveHiddenItemCodesAll": live_hidden_all,
            "effectiveHiddenItemCodesCanonical": live_hidden_canonical,
            "hiddenNonItemRows": sorted(
                r["code"] for r in rows if not r["visible"] and not r["code"].startswith("item.")
            ),
            "designHidden": design_hidden,
            "designHiddenCount": len(design_hidden),
            "stockHiddenCanonicalCount": len(live_hidden_canonical),
            "intersection": sorted(design_hidden_set & live_set),
            "designOnlyHidden": sorted(design_hidden_set - live_set),
            "stockOnlyHidden": sorted(live_set - design_hidden_set),
            "stockVisibleEffectiveLeaves": len(mm_items) - len(live_hidden_canonical),
            "designRetiredHidden": sorted(code for code in retired_codes if code in live_hidden_all),
            "roles": [r["code"] for r in await conn.fetch("select code from roles order by id")],
            "organizations": [r["code"] for r in await conn.fetch("select code from organizations order by id")],
        }
    finally:
        await conn.close()


def main() -> int:
    EVID.mkdir(parents=True, exist_ok=True)
    raw_dir = EVID / "raw"
    raw_dir.mkdir(exist_ok=True)

    snapshot: dict = {
        "schema": "navf06-nav-probe/v1",
        "capturedAt": datetime.now(timezone.utc).isoformat(),
        "apiBase": API,
        "tenant": "default",
        "stack": "frontend 5222 -> backend 8072 -> 5434/qa_metadata_test_navf06",
        "identities": {},
        "apiProbes": {},
    }

    tokens: dict[str, str | None] = {}
    for username in IDENTITIES:
        status, body = call("POST", "/auth/login", data={"username": username, "password": PASSWORD})
        token = body.get("accessToken") if isinstance(body, dict) else None
        tokens[username] = token
        if status != 200 or not token:
            snapshot["identities"][username] = {"loginStatus": status, "blocked": True}
            continue
        navStatus, nav = call("GET", "/menu-config/navigation", token)
        nav = nav if isinstance(nav, dict) else {}
        leaves = flatten_leaves(nav)
        codes = sorted({p["code"] for p in leaves})
        oldStatus, old = call("GET", "/menu-config", token)
        oldCodes: list[str] = []
        if isinstance(old, dict):
            def walk(nodes):
                for n in nodes or []:
                    if n.get("path"):
                        oldCodes.append(n.get("code"))
                    walk(n.get("children"))
            walk(old.get("sections"))
        snapshot["identities"][username] = {
            "loginStatus": status,
            "navStatus": navStatus,
            "centers": [
                {
                    "code": c.get("code"),
                    "perspectives": c.get("perspectives"),
                    "defaultPerspective": c.get("defaultPerspective"),
                    "groups": [g.get("code") for g in c.get("children") or [] if g.get("kind") == "group"],
                }
                for c in nav.get("centers") or []
            ],
            "utilityCodes": [p.get("code") for p in nav.get("utilities") or []],
            "leafRows": len(leaves),
            "uniqueLeafCodes": len(codes),
            "codes": codes,
            "leaves": [
                {
                    "center": p.get("center"),
                    "group": p.get("group"),
                    "code": p.get("code"),
                    "path": p.get("path"),
                    "placement": p.get("placement"),
                    "presentationId": p.get("presentationId"),
                    "canonical": p.get("canonical"),
                    "aliasOf": p.get("aliasOf"),
                    "flag": p.get("flag"),
                    "perspectives": [x.get("perspective") for x in p.get("presentations") or []],
                    "groupPerspectives": p.get("groupPerspectives"),
                }
                for p in leaves
            ],
            "warningsCount": len(nav.get("warnings") or []),
            "warningReasons": sorted({w.get("reason") for w in nav.get("warnings") or []}),
            "oldMenuStatus": oldStatus,
            "oldMenuCodes": sorted(set(c for c in oldCodes if c)),
        }
        (raw_dir / f"nav-{username}.json").write_text(
            json.dumps(nav, ensure_ascii=False, indent=1) + "\n", encoding="utf8"
        )

    for username in IDENTITIES:
        token = tokens.get(username)
        row = {}
        for vcode, method, path in API_PROBES:
            if token is None:
                row[f"{vcode} {method} {path}"] = {"status": None, "summary": "no-token"}
                continue
            status, body = call(method, path, token)
            row[f"{vcode} {method} {path}"] = {"status": status, "summary": _summarize(body)}
        snapshot["apiProbes"][username] = row

    snapshot["hiddenDiff"] = asyncio.run(db_snapshot())
    (EVID / "nav-probe.json").write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=1) + "\n", encoding="utf8"
    )
    (EVID / "hidden-diff.json").write_text(
        json.dumps(snapshot["hiddenDiff"], ensure_ascii=False, indent=1) + "\n", encoding="utf8"
    )
    hd = snapshot["hiddenDiff"]
    print(
        f"ok identities={len(snapshot['identities'])} designHidden={hd['designHiddenCount']} "
        f"stockHiddenCanonical={hd['stockHiddenCanonicalCount']} inter={len(hd['intersection'])} "
        f"designOnly={hd['designOnlyHidden']} stockOnly={len(hd['stockOnlyHidden'])}"
    )
    for username, info in snapshot["identities"].items():
        if "blocked" in info:
            print(f"  {username}: BLOCKED login={info['loginStatus']}")
        else:
            print(
                f"  {username}: nav={info['navStatus']} centers={len(info['centers'])} "
                f"codes={info['uniqueLeafCodes']} utility={info['utilityCodes']} "
                f"old={info['oldMenuStatus']}/{len(info['oldMenuCodes'])}"
            )
    for username in ("navf06_po_design", "navf06_po_chase", "navf06_none", "navf06_biz", "navf06_tech"):
        probes = snapshot["apiProbes"].get(username, {})
        print(f"  api[{username}]", {k.split(' ', 2)[0] + ' ' + k.split(' ', 2)[1] + ' ' + k.split(' ', 2)[2]: v["status"] for k, v in probes.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
