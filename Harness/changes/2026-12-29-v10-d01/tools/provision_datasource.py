"""D01 · 隔离环境业务数据源登记 + 数据域授权（真实只读，不写业务库）。

用途
----
给 D01 隔离环境登记一个**真实可连、只读、最小权限**的业务数据源，让验收身份
（采购/法务/普通）能拿到**真实的**数据权限与撤权/回滚证据，而不是 mock。

选型
----
用本机 compose 里的 MySQL demo 实例（``qa-mysql-demo`` / ``wms_demo``），
配合 ``scripts/db-readonly-account-setup.sql`` 的 MySQL 段开通的 ``qa_readonly``
账号：库侧 ``GRANT SELECT`` + ``REVOKE INSERT/UPDATE/DELETE/CREATE/DROP/ALTER``。
⇒ 应用侧即使有漏过，**库侧**仍拒绝写（纵深防御的最后一层）。

真实业务库（THBI Oracle / SRM MySQL）**不在本脚本范围**：它们的最小权限只读账号
尚未由 DBA 开通（见 ``deliverables/approval-checklist.csv`` 的 A-06/A-07），
未获授权前不连接、不复制凭据。

口径
----
- 数据源 ``visible_roles`` 限定为采购角色 ⇒ 法务/普通/复核员在 L0 就看不到
  （反例：普通角色不得代用采购身份）。
- 表级授权走 ``table_acl_enabled=true`` + ``legacy`` 口径（裸表名），
  采购给全量、法务给子集、普通不给。

口令纪律：MySQL 只读账号口令**只经环境变量** ``D01_MYSQL_RO_PASSWORD`` 注入，
脚本不生成、不落盘、不打印；落库时按平台口径 Fernet 加密。

用法
----
    D01_MYSQL_RO_PASSWORD=... python tools/provision_datasource.py \\
        --base-url http://127.0.0.1:18001 --out deliverables/datasource-matrix.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))

from provision_identities import ApiClient  # noqa: E402  —— 同目录工具复用

DATASOURCE_NAME = "d01_mysql_demo_ro"

#: 角色 → 表级授权口径（``fullAccess=false`` 且 ``tables`` 为空 ⇒ 无授权 ⇒ fail-closed）。
#: ``scope="all"``  给全量表；``scope="subset"`` 只给第一张表（子集可见性反例）。
ROLE_TABLE_GRANTS: dict[str, dict[str, Any]] = {
    "d01_buyer_proc": {"fullAccess": True, "scope": "all"},
    "d01_legal_proc": {"fullAccess": False, "scope": "subset"},
}


def _tablesInSchema(host: str, port: int, user: str, password: str, schema: str) -> list[str]:
    """只读列出 schema 下的表名（SELECT information_schema）。"""
    import aiomysql

    async def _run() -> list[str]:
        conn = await aiomysql.connect(
            host=host, port=port, user=user, password=password, db=schema, autocommit=True
        )
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    "select table_name from information_schema.tables where table_schema=%s order by table_name",
                    (schema,),
                )
                return [row[0] for row in await cur.fetchall()]
        finally:
            conn.close()

    return asyncio_run(_run())


def asyncio_run(coro: Any) -> Any:
    import asyncio

    return asyncio.run(coro)


def main() -> int:
    parser = argparse.ArgumentParser(description="D01 隔离环境业务数据源登记 + 数据域授权")
    parser.add_argument("--base-url", default=os.environ.get("D01_BASE_URL", "http://127.0.0.1:18001"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--host", default=os.environ.get("D01_MYSQL_RO_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("D01_MYSQL_RO_PORT", "3306")))
    parser.add_argument("--schema", default=os.environ.get("D01_MYSQL_RO_SCHEMA", "wms_demo"))
    parser.add_argument("--user", default=os.environ.get("D01_MYSQL_RO_USER", "qa_readonly"))
    args = parser.parse_args()

    password = os.environ.get("D01_MYSQL_RO_PASSWORD")
    if not password:
        print("[D01] 缺少 D01_MYSQL_RO_PASSWORD（口令只经环境变量注入）", file=sys.stderr)
        return 2

    client = ApiClient(args.base_url)
    adminPassword = os.environ.get("D01_ADMIN_PASSWORD") or os.environ.get("SEED_ADMIN_PASSWORD")
    if not adminPassword:
        print("[D01] 缺少 D01_ADMIN_PASSWORD（口令只经环境变量注入）", file=sys.stderr)
        return 2
    client.login("admin", adminPassword)

    tables = _tablesInSchema(args.host, args.port, args.user, password, args.schema)

    # 1) 登记/更新数据源（口令按平台口径 Fernet 加密后落库）
    existing = client.get("/api/v1/datasources")
    match = [d for d in existing if d.get("name") == DATASOURCE_NAME]
    if match:
        datasourceId = int(match[0]["id"])
        datasourceState = "reused"
        client.put(
            f"/api/v1/datasources/{datasourceId}",
            {
                "host": args.host,
                "port": args.port,
                "databaseName": args.schema,
                "username": args.user,
                "password": password,
                "description": "D01 隔离验收用只读业务源（库侧 qa_readonly；仅本地 demo 实例）",
                "visibleRoles": ["d01_buyer_proc"],
                "isActive": True,
                "isDefault": False,
            },
        )
    else:
        status, created = client.post(
            "/api/v1/datasources",
            {
                "name": DATASOURCE_NAME,
                "type": "mysql",
                "host": args.host,
                "port": args.port,
                "databaseName": args.schema,
                "username": args.user,
                "password": password,
                "description": "D01 隔离验收用只读业务源（库侧 qa_readonly；仅本地 demo 实例）",
                "isActive": True,
                "isDefault": False,
                "visibleRoles": ["d01_buyer_proc"],
            },
        )
        if status != 201:
            print(f"[D01] 数据源登记失败：HTTP {status} {created}", file=sys.stderr)
            return 1
        datasourceId = int(created["id"])
        datasourceState = "created"

    # 1b) 打开表级权限开关（``table_acl_enabled``）。
    #
    # ⚠️ 数据源默认 **关闭** 表级开关 ⇒ 关闭时执行层不做任何表级校验
    #    （``GET /data-permissions/effective`` 直接返回 fullAccess=true）。
    #    要让「表级撤权」可测，必须显式打开；关闭即为回滚手段之一。
    client.patch(f"/api/v1/datasources/{datasourceId}/table-acl", {"enabled": True})

    # 2) 内省（写 schema_cache）—— 表级授权要求「数据源已有 schema 缓存」，
    #    否则 fail-closed 拒绝授权（这是既有守卫，不是本包的临时限制）。
    introspectState = "skipped"
    try:
        code, body = client.post(f"/api/v1/datasources/{datasourceId}/introspect", {})
        introspectState = "PASS" if code in (200, 201) else f"ERROR:{code}"
    except RuntimeError as exc:
        introspectState = f"ERROR:{exc}"

    # 3) 表级数据权限：采购全量；法务给子集；普通/复核员不给
    roles = {r["code"]: int(r["id"]) for r in client.get("/api/v1/roles")}
    grants: list[dict[str, Any]] = []
    for roleCode, spec in ROLE_TABLE_GRANTS.items():
        roleId = roles.get(roleCode)
        if roleId is None:
            grants.append({"roleCode": roleCode, "status": "BLOCKED", "reason": f"角色 {roleCode} 不存在"})
            continue
        if spec["scope"] == "all":
            grantedTables = tables
        elif spec["scope"] == "subset":
            grantedTables = tables[:1]
        else:
            grantedTables = []
        payload = {
            "datasourceId": datasourceId,
            "fullAccess": spec["fullAccess"],
            "tables": grantedTables,
        }
        code, body = client.put(f"/api/v1/data-permissions/roles/{roleId}", payload)
        grants.append(
            {
                "roleCode": roleCode,
                "roleId": roleId,
                "fullAccess": spec["fullAccess"],
                "scope": spec["scope"],
                "tables": grantedTables,
                "status": "PASS" if code in (200, 204) else "ERROR",
                "httpStatus": code,
                "detail": None if code in (200, 204) else str(body)[:200],
            }
        )

    payload = {
        "tool": "D01 provision_datasource",
        "datasource": {
            "name": DATASOURCE_NAME,
            "id": datasourceId,
            "state": datasourceState,
            "type": "mysql",
            "host": args.host,
            "port": args.port,
            "database": args.schema,
            "username": args.user,
            "visibleRoles": ["d01_buyer_proc"],
            "tableAclEnabled": True,
            "tableAclAssetMode": "legacy",
            "tablesInSchema": tables,
        },
        "introspect": introspectState,
        "roleGrants": grants,
        "negativeCases": [
            {"roleCode": "d01_user_plain", "expected": "L0 不可见（visible_roles 不含）"},
            {"roleCode": "d01_reviewer", "expected": "L0 不可见（visible_roles 不含）"},
            {"roleCode": "d01_legal_proc", "expected": "L0 不可见；即便绕过 L0 也无表级授权"},
        ],
        "secretPolicy": "只读账号口令只经 D01_MYSQL_RO_PASSWORD 注入；落库密文为 Fernet；本文件不含明文",
    }
    outPath = Path(args.out)
    outPath.parent.mkdir(parents=True, exist_ok=True)
    outPath.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"datasourceId": datasourceId, "state": datasourceState,
                      "grants": [g["status"] for g in grants]}, ensure_ascii=False))
    return 0 if all(g["status"] == "PASS" for g in grants) else 1


if __name__ == "__main__":
    sys.exit(main())
