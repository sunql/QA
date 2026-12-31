#!/usr/bin/env python3
"""Q4-D04 · 环境/导航快照（真实后端 8064 → 5434/qa_metadata_test_q4d04）。

只读：登录合成 admin（口令仅经本机临时文件）、GET 健康与导航接口、只读 SELECT 专用库计数。
输出：evidence/00-env-snapshot.json
"""
from __future__ import annotations

import json
import os
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("Q4D04_API_BASE", "http://127.0.0.1:8064/api/v1")
PW_FILE = Path(os.environ.get("Q4D04_PASSWORD_FILE", "/tmp/q4d04_pw"))
EVID = Path(os.environ.get("Q4D04_EVIDENCE_DIR", str(Path(__file__).resolve().parents[1] / "evidence")))
EVID.mkdir(parents=True, exist_ok=True)
DSN = os.environ.get(
    "Q4D04_PSQL_DSN",
    "postgresql://qa_user@127.0.0.1:5434/qa_metadata_test_q4d04",
)


def call(method: str, path: str, token: str | None = None, data: dict | None = None):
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
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()[:300]


def sql(query: str) -> str:
    r = subprocess.run(
        ["psql", DSN, "-At", "-c", query],
        env={**os.environ},
        capture_output=True,
        text=True,
        check=False,
    )
    return r.stdout.strip()


def flatten(nav: dict) -> list[dict]:
    out: list[dict] = []
    for center in nav.get("centers") or []:
        for child in center.get("children") or []:
            if child.get("kind") == "page":
                out.append({"center": center.get("code"), "code": child.get("code"), "path": child.get("path")})
            else:
                for page in child.get("children") or []:
                    out.append(
                        {
                            "center": center.get("code"),
                            "group": child.get("code"),
                            "code": page.get("code"),
                            "path": page.get("path"),
                        }
                    )
    return out


def main() -> int:
    pw = PW_FILE.read_text(encoding="utf8").strip()
    health = call("GET", "/health")
    login = call("POST", "/auth/login", data={"username": "q4d04_admin", "password": pw})
    token = login[1]["accessToken"] if login[0] == 200 else None
    nav_status, nav = call("GET", "/menu-config/navigation", token=token) if token else (None, None)
    leaves = flatten(nav) if isinstance(nav, dict) else []
    utilities = (nav or {}).get("utilities") or []
    out = {
        "schema": "q4d04-env/v1",
        "capturedAt": datetime.now(timezone.utc).isoformat(),
        "apiBase": API,
        "health": health,
        "db": {
            "dedicated": "5434/qa_metadata_test_q4d04",
            "alembic": sql("select version_num from alembic_version limit 1"),
            "tables": sql("select count(*) from information_schema.tables where table_schema='public'"),
            "menuConfig": sql("select count(*) from menu_config"),
            "menuHidden": sql("select count(*) from menu_config where visible=false"),
            "users": sql("select count(*) from users"),
            "roles": sql("select count(*) from roles"),
        },
        "shared5433": "只读 pg_dump + SELECT，零写入（未触碰）",
        "loginStatus": login[0],
        "nav": {
            "status": nav_status,
            "centers": len((nav or {}).get("centers") or []),
            "leafCount": len(leaves),
            "leaves": leaves,
            "utilities": utilities,
        },
    }
    (EVID / "00-env-snapshot.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"health={health[0]} login={login[0]} nav={nav_status} centers={out['nav']['centers']} leaves={len(leaves)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
