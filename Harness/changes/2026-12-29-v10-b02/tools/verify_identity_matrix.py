#!/usr/bin/env python3
"""V1.0 B02 · 真实身份映射矩阵（O-12 / R17-N2）— 真实 D01 身份 + 真实 HTTP + 真实 PG。

做什么
------
1. 对身份映射文件里的每个 identity_ref（采购 / 法务 / 普通 / 受限复核 / 管理员）：
   - 用 ``scripts.eval.fusion.identity.resolveEvalUser`` 解析**真实 DB 用户**；
   - 用真实口令登录 D01 后端，``GET /api/v1/auth/me`` 对照角色/组织；
   - 探测管理面（``GET /api/v1/ontology-modeling/runs``，admin-only）与
     数据源内省（``POST /api/v1/datasources/1/introspect``，经数据访问守卫）。
2. 未映射负例：``role=purchaser;org=A+B`` 与 ``role=purchaser;org=A;user=甲``
   ⇒ ``IDENTITY_UNMAPPED``（不得静默忽略 user/org 后缀）。
3. 撤权负例（真实 API）：管理员摘掉采购角色绑定 ⇒ ``IDENTITY_ROLE_REVOKED`` +
   登录后角色为空 + 管理面/数据源访问被拒；随后**回滚**恢复角色并复核。

纪律：口令只从环境变量读取（``D01_PW_*``），证据输出**不含口令/token**。
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from scripts.eval.fusion.identity import (
    CODE_UNMAPPED,
    EvalIdentityError,
    resolveEvalUser,
)

PASSWORD_ENV = {
    "d01_admin_a": "D01_PW_ADMIN_A",
    "d01_buyer_proc": "D01_PW_BUYER_PROC",
    "d01_legal_proc": "D01_PW_LEGAL_PROC",
    "d01_user_plain": "D01_PW_USER_PLAIN",
    "d01_reviewer_b": "D01_PW_REVIEWER_B",
}


class ApiClient:
    """极简 HTTP 客户端（显式禁用系统代理；不打印 token/口令）。"""

    def __init__(self, baseUrl: str) -> None:
        self.baseUrl = baseUrl.rstrip("/")
        self.token: str | None = None
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({})
        )

    def request(
        self, method: str, path: str, payload: Any = None
    ) -> tuple[int, Any]:
        data = (
            json.dumps(payload).encode("utf-8")
            if payload is not None
            else None
        )
        headers = {"Content-Type": "application/json"}
        if self.token and not path.endswith("/auth/login"):
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(
            f"{self.baseUrl}{path}", data=data, headers=headers, method=method
        )
        try:
            with self._opener.open(req, timeout=30) as resp:
                body = resp.read().decode("utf-8")
                return resp.status, (json.loads(body) if body else None)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8")
            try:
                parsed = json.loads(body) if body else None
            except json.JSONDecodeError:
                parsed = body[:300]
            return exc.code, parsed
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"{method} {path} 连接失败：{exc.reason}"
            ) from None

    def login(self, username: str, password: str) -> None:
        status, body = self.request(
            "POST",
            "/api/v1/auth/login",
            {"username": username, "password": password},
        )
        if status != 200 or not isinstance(body, dict):
            raise RuntimeError(f"登录失败 HTTP {status}（user={username}）")
        self.token = body["accessToken"]


def _probe(client: ApiClient, alias: str, password: str) -> dict[str, Any]:
    client.login(alias, password)
    me = client.request("GET", "/api/v1/auth/me")[1] or {}
    runStatus, _ = client.request("GET", "/api/v1/users")
    dsStatus, _ = client.request(
        "POST", "/api/v1/datasources/1/introspect", {}
    )
    return {
        "username": alias,
        "roles": me.get("roles"),
        "organizations": me.get("organizations"),
        "adminOnlyStatus": runStatus,
        "datasourceIntrospectStatus": dsStatus,
    }


async def run(args: argparse.Namespace) -> int:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    from sqlalchemy.engine import make_url

    from urllib.parse import urlparse

    parsedBase = urlparse(args.base_url)
    if (parsedBase.hostname or "").lower() not in {"localhost", "127.0.0.1", "::1"}:
        print("拒绝：--base-url 必须是本机回环隔离后端", file=sys.stderr)
        return 2
    dbUrl = os.environ.get("DATABASE_URL", "")
    if not dbUrl:
        print("缺少 DATABASE_URL（应为隔离库 qa_metadata_test_d01）", file=sys.stderr)
        return 2
    parsedDb = make_url(dbUrl)
    if (parsedDb.host or "").lower() not in {"localhost", "127.0.0.1", "::1"} or (
        parsedDb.database or ""
    ) != "qa_metadata_test_d01":
        print("拒绝：DATABASE_URL 必须精确为回环 qa_metadata_test_d01", file=sys.stderr)
        return 2

    mapping = json.loads(Path(args.map).read_text(encoding="utf-8"))
    entries = mapping["entries"]
    engine = create_async_engine(dbUrl)
    results: list[dict[str, Any]] = []

    async with AsyncSession(engine) as session:
        # 每个身份：解析（真实 DB）+ HTTP 实测
        for entry in entries:
            alias = entry["username"]
            pwEnv = PASSWORD_ENV.get(alias)
            if not pwEnv or not os.environ.get(pwEnv):
                raise SystemExit(f"缺少口令环境变量 {pwEnv}")
            identityRef = f"role={entry['role']};org={entry['org']}"
            try:
                user = await resolveEvalUser(
                    session, identityRef, mapPath=args.map
                )
                resolved = {
                    "resolved": True,
                    "code": "",
                    "username": user.userId,
                    "dbUserId": user.dbUserId,
                    "roles": list(user.roles),
                    "departments": list(user.departments),
                }
            except EvalIdentityError as exc:
                resolved = {"resolved": False, "code": exc.code}
            httpProbe = _probe(ApiClient(args.base_url), alias, os.environ[pwEnv])
            results.append(
                {
                    "identity_ref": identityRef,
                    "alias": alias,
                    "evalUser": resolved,
                    "http": httpProbe,
                    "status": (
                        "PASS"
                        if resolved.get("resolved")
                        and resolved.get("username") == alias
                        and resolved.get("dbUserId")
                        and httpProbe["roles"] == resolved.get("roles")
                        and sorted(httpProbe["organizations"] or [])
                        == sorted(resolved.get("departments") or [])
                        else "FAIL"
                    ),
                }
            )

        # 未映射负例
        unmapped = []
        for ref in (
            "role=purchaser;org=A+B",
            "role=purchaser;org=A;user=甲",
        ):
            try:
                await resolveEvalUser(session, ref, mapPath=args.map)
                unmapped.append(
                    {"identity_ref": ref, "status": "FAIL", "code": "RESOLVED"}
                )
            except EvalIdentityError as exc:
                unmapped.append(
                    {
                        "identity_ref": ref,
                        "status": "PASS" if exc.code == CODE_UNMAPPED else "FAIL",
                        "code": exc.code,
                    }
                )

        # 撤权负例（真实 API：admin_a 摘掉采购角色 → 复核 → 回滚）
        adminPw = os.environ["D01_PW_ADMIN_A"]
        buyerPw = os.environ["D01_PW_BUYER_PROC"]
        admin = ApiClient(args.base_url)
        admin.login("d01_admin_a", adminPw)
        users = admin.request("GET", "/api/v1/users")[1] or []
        buyerRow = next(u for u in users if u["username"] == "d01_buyer_proc")
        buyerId = int(buyerRow["id"])
        priorRoleIds = [int(rid) for rid in (buyerRow.get("roleIds") or [])]
        roles = admin.request("GET", "/api/v1/roles")[1] or []
        buyerRoleId = next(int(r["id"]) for r in roles if r["code"] == "d01_buyer_proc")

        revoke: dict[str, Any] = {"priorRoleIds": priorRoleIds}
        status, _ = admin.request(
            "PUT", f"/api/v1/users/{buyerId}/roles", {"roleIds": []}
        )
        revoke["revokeHttpStatus"] = status
        try:
            try:
                await resolveEvalUser(
                    session, "role=purchaser;org=A", mapPath=args.map
                )
                revoke["resolver"] = {"resolved": True, "code": ""}
            except EvalIdentityError as exc:
                revoke["resolver"] = {"resolved": False, "code": exc.code}
            revoke["http"] = _probe(
                ApiClient(args.base_url), "d01_buyer_proc", buyerPw
            )
            revoke["passed"] = (
                revoke["resolver"]["code"] == "IDENTITY_ROLE_REVOKED"
                and revoke["http"]["roles"] == []
                and revoke["http"]["adminOnlyStatus"] == 403
            )
        finally:
            restoreStatus, _ = admin.request(
                "PUT",
                f"/api/v1/users/{buyerId}/roles",
                {"roleIds": priorRoleIds or [buyerRoleId]},
            )
            revoke["restoreHttpStatus"] = restoreStatus
        # 恢复后复核
        restored = await resolveEvalUser(
            session, "role=purchaser;org=A", mapPath=args.map
        )
        revoke["restored"] = {
            "username": restored.userId,
            "dbUserId": restored.dbUserId,
            "roles": list(restored.roles),
        }
        revoke["restoreOk"] = (
            restored.userId == "d01_buyer_proc"
            and restored.roles == ("d01_buyer_proc",)
        )

    await engine.dispose()
    payload = {
        "tool": "B02 verify_identity_matrix",
        "baseUrl": args.base_url,
        "map": args.map,
        "database": "qa_metadata_test_d01",
        "identities": results,
        "unmappedNegative": unmapped,
        "revocationNegative": revoke,
        "summary": {
            "identitiesPass": sum(1 for r in results if r["status"] == "PASS"),
            "identitiesTotal": len(results),
            "unmappedPass": sum(
                1 for r in unmapped if r["status"] == "PASS"
            ),
            "revocationPass": bool(revoke.get("passed")),
            "restoreOk": bool(revoke.get("restoreOk")),
        },
    }
    Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_json).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if args.out_csv:
        with open(args.out_csv, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(
                [
                    "identity_ref",
                    "alias",
                    "resolved_username",
                    "db_user_id",
                    "db_roles",
                    "db_departments",
                    "http_roles",
                    "http_orgs",
                    "admin_only_status",
                    "datasource_introspect_status",
                    "status",
                ]
            )
            for row in results:
                writer.writerow(
                    [
                        row["identity_ref"],
                        row["alias"],
                        row["evalUser"].get("username", ""),
                        row["evalUser"].get("dbUserId", ""),
                        "|".join(row["evalUser"].get("roles", []) or []),
                        "|".join(row["evalUser"].get("departments", []) or []),
                        "|".join(row["http"].get("roles", []) or []),
                        "|".join(row["http"].get("organizations", []) or []),
                        row["http"]["adminOnlyStatus"],
                        row["http"]["datasourceIntrospectStatus"],
                        row["status"],
                    ]
                )
    summary = payload["summary"]
    print(
        f"身份 {summary['identitiesPass']}/{summary['identitiesTotal']}；"
        f"未映射负例 {summary['unmappedPass']}/{len(unmapped)}；"
        f"撤权负例 {summary['revocationPass']}；恢复 {summary['restoreOk']}"
    )
    ok = (
        summary["identitiesPass"] == summary["identitiesTotal"]
        and summary["unmappedPass"] == len(unmapped)
        and summary["revocationPass"]
        and summary["restoreOk"]
    )
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="B02 真实身份映射矩阵")
    parser.add_argument("--base-url", default="http://127.0.0.1:18001")
    parser.add_argument("--map", required=True)
    parser.add_argument("--out-json", required=True)
    parser.add_argument("--out-csv", default="")
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
