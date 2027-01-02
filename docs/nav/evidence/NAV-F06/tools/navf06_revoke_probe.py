#!/usr/bin/env python3
"""NAV-F06 · 撤权刷新核验（仅写专用库 qa_metadata_test_navf06 的 permission_grant 一行）。

步骤：
1. navf06_revoke 登录，GET /menu-config/navigation → 记录撤权前叶码（预期 3 个：chat / businessObjects / kpiCatalog）。
2. 在专用库删除该用户对 item.businessObjects 的直授（仅本库；断言库名）。
3. 同一 JWT 再次 GET /menu-config/navigation（不重新登录）→ 预期立即不含 item.businessObjects（2 个叶码）。
4. GET /menu-config（旧接口）同样不含；GET /business-objects → 返回空列表（对象授权 fail-closed）。
5. 记录结果到 evidence/revocation.json（不含口令/token）。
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
EVID = Path(os.environ.get("NAVF06_EVIDENCE_DIR", "/tmp"))
PASSWORD = Path(os.environ.get("NAVF06_PASSWORD_FILE", "/tmp/navf06_pw")).read_text(encoding="utf8").strip()
PGPW = os.environ.get("NAVF06_PG_PASSWORD", "")
DSN = os.environ.get(
    "NAVF06_DSN",
    f"postgresql://qa_user:{PGPW}@localhost:5434/qa_metadata_test_navf06",
)
USERNAME = "navf06_revoke"
REVOKE_CODE = "item.businessObjects"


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
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, raw[:200]


def nav_codes(nav: dict) -> list[str]:
    codes: set[str] = set()
    for center in nav.get("centers") or []:
        for child in center.get("children") or []:
            if child.get("kind") == "page":
                codes.add(child.get("code"))
            else:
                for page in child.get("children") or []:
                    codes.add(page.get("code"))
    for page in nav.get("utilities") or []:
        codes.add(page.get("code"))
    return sorted(c for c in codes if c)


def old_codes(old: dict) -> list[str]:
    out: set[str] = set()

    def walk(nodes):
        for n in nodes or []:
            if n.get("path"):
                out.add(n.get("code"))
            walk(n.get("children"))

    walk((old or {}).get("sections"))
    return sorted(c for c in out if c)


async def main() -> int:
    assert "qa_metadata_test_navf06" in DSN, "DSN 必须指向专用库 navf06"
    result: dict = {
        "schema": "navf06-revoke/v1",
        "capturedAt": datetime.now(timezone.utc).isoformat(),
        "identity": USERNAME,
        "revokedMenuCode": REVOKE_CODE,
        "steps": {},
    }
    status, body = call("POST", "/auth/login", data={"username": USERNAME, "password": PASSWORD})
    token = body["accessToken"] if status == 200 else None
    if not token:
        result["blocked"] = f"login failed {status}"
        (EVID / "revocation.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
        print("BLOCKED login", status)
        return 1
    s1, nav1 = call("GET", "/menu-config/navigation", token)
    old1 = call("GET", "/menu-config", token)[1]
    result["steps"]["before"] = {
        "navStatus": s1,
        "navCodes": nav_codes(nav1 if isinstance(nav1, dict) else {}),
        "oldMenuCodes": old_codes(old1 if isinstance(old1, dict) else {}),
    }
    conn = await asyncpg.connect(DSN)
    try:
        uid = await conn.fetchval("select id from users where username=$1", USERNAME)
        deleted = await conn.execute(
            "delete from permission_grant where subject_type='USER' and subject_id=$1 and menu_code=$2",
            uid,
            REVOKE_CODE,
        )
        result["steps"]["revokeDb"] = {"userId": uid, "deleteResult": str(deleted)}
        s2, nav2 = call("GET", "/menu-config/navigation", token)
        old2 = call("GET", "/menu-config", token)[1]
        s3, body3 = call("GET", "/business-objects", token)
        result["steps"]["after"] = {
            "navStatus": s2,
            "navCodes": nav_codes(nav2 if isinstance(nav2, dict) else {}),
            "oldMenuCodes": old_codes(old2 if isinstance(old2, dict) else {}),
            "businessObjectsApiStatus": s3,
            "businessObjectsSummary": f"list({len(body3)})" if isinstance(body3, list) else str(body3)[:120],
        }
        # 复原授权（仅本库；保证身份可重复使用）
        await conn.execute(
            "insert into permission_grant (subject_type, subject_id, menu_code) values ('USER', $1, $2) on conflict do nothing",
            uid,
            REVOKE_CODE,
        )
        restored = await conn.fetchval(
            "select count(*) from permission_grant where subject_type='USER' and subject_id=$1 and menu_code=$2",
            uid,
            REVOKE_CODE,
        )
        result["steps"]["restore"] = {"grantRowCount": restored}
    finally:
        await conn.close()
    result["verdict"] = (
        REVOKE_CODE not in result["steps"]["after"]["navCodes"]
        and REVOKE_CODE in result["steps"]["before"]["navCodes"]
    )
    (EVID / "revocation.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
    print(json.dumps({"before": result["steps"]["before"]["navCodes"], "after": result["steps"]["after"]["navCodes"], "verdict": result["verdict"]}, ensure_ascii=False))
    return 0 if result["verdict"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
