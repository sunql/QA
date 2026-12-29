"""D01 · 角色/权限/数据域/撤权/回滚 实测（真实 API 链路，非 mock）。

用法
----
    # 需要先跑 provision_identities.py 与 provision_datasource.py
    python tools/verify_identity_matrix.py --base-url http://127.0.0.1:18001 \\
        --out-json deliverables/role-verification.json \\
        --out-csv deliverables/role-matrix.csv

做什么
------
1. **分别登录**每个验收身份（真 JWT + user_sessions），记录
   ``/auth/me``（角色/组织）、``/menu-config``（可见菜单码）、
   ``/datasources``（L0 可见业务源）、``/datasources/{id}/schemas``
   （L0 数据源守卫）、``/data-permissions/effective``（表级有效授权）。
2. **撤权**实测：管理员把采购角色的角色绑定摘掉 ⇒ 采购身份的菜单与数据源可见性
   立即收缩；随后 **回滚**（重新绑定）⇒ 恢复原状。
3. **数据授权撤权**实测：管理员删掉采购角色在该只读源上的表级授权 ⇒ 采购身份
   立刻取不到 schema；随后重建授权 ⇒ 恢复。

口径
----
- 全部走真实 HTTP + 真实 PG（隔离库），不 mock、不降级断言。
- 失败不吞：任一断言不成立 ⇒ 该项记 FAIL，整体退出码非 0。
- 输出不含口令/token（token 只在本进程内使用）。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))

from provision_identities import ApiClient  # noqa: E402  —— 同目录工具复用

IDENTITY_ENV = {
    "admin_a": "D01_PW_ADMIN_A",
    "admin_b": "D01_PW_ADMIN_B",
    "buyer_proc": "D01_PW_BUYER_PROC",
    "legal_proc": "D01_PW_LEGAL_PROC",
    "user_plain": "D01_PW_USER_PLAIN",
    "reviewer_b": "D01_PW_REVIEWER_B",
}


def _menuCodes(menuPayload: Any) -> list[str]:
    codes: list[str] = []

    def walk(nodes: Any) -> None:
        for node in nodes or []:
            code = node.get("code")
            if code:
                codes.append(code)
            walk(node.get("children"))

    if isinstance(menuPayload, dict):
        walk(menuPayload.get("sections"))
    return sorted(codes)


def _probeIdentity(baseUrl: str, username: str, password: str, datasourceId: int | None) -> dict[str, Any]:
    """登录并采集一个身份的全部可见性快照。"""
    client = ApiClient(baseUrl)
    client.login(username, password)
    me = client.get("/api/v1/auth/me")
    menuCodes = _menuCodes(client.get("/api/v1/menu-config"))
    datasources = client.get("/api/v1/datasources")
    dsNames = sorted(d.get("name") for d in datasources) if isinstance(datasources, list) else []

    effective: Any = None
    schemasState = "skipped"
    if datasourceId is not None:
        try:
            effective = client.get(f"/api/v1/data-permissions/effective?datasourceId={datasourceId}")
        except RuntimeError as exc:
            effective = {"error": str(exc)[:200]}
        # 真实读探针：内省会经 BusinessDbAdapter.execute_read_only ⇒ 命中
        # 数据访问守卫（L0 visible_roles + L1/L2 表级授权）。
        # ⚠️ 不能用 GET /schemas：MySQL 无多 schema 概念，该端点不触库 ⇒ 不落守卫。
        try:
            client.post(f"/api/v1/datasources/{datasourceId}/introspect", {})
            schemasState = "ALLOWED"
        except RuntimeError as exc:
            schemasState = f"DENIED:{exc}"[:200]

    return {
        "username": username,
        "roles": me.get("roles"),
        "organizations": me.get("organizations"),
        "menuCodes": menuCodes,
        "menuCount": len(menuCodes),
        "visibleDatasources": dsNames,
        "effectiveDataPermissions": effective,
        "datasourceSchemaAccess": schemasState,
    }


def _grantedTables(grantsFile: str | None, roleCode: str) -> list[str]:
    """从 ``datasource-matrix.json`` 取回该角色原本的表级授权清单（用于回滚）。"""
    if not grantsFile:
        return []
    path = Path(grantsFile)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    for grant in data.get("roleGrants", []):
        if grant.get("roleCode") == roleCode:
            return list(grant.get("tables") or [])
    return []


def _revokeUserRole(adminClient: ApiClient, userId: int) -> None:
    adminClient.put(f"/api/v1/users/{userId}/roles", {"roleIds": []})


def _restoreUserRole(adminClient: ApiClient, userId: int, roleId: int) -> None:
    adminClient.put(f"/api/v1/users/{userId}/roles", {"roleIds": [roleId]})


def _revokeTableGrant(adminClient: ApiClient, roleId: int, datasourceId: int) -> None:
    adminClient.put(
        f"/api/v1/data-permissions/roles/{roleId}",
        {"datasourceId": datasourceId, "fullAccess": False, "tables": []},
    )


def _restoreTableGrant(adminClient: ApiClient, roleId: int, datasourceId: int, tables: list[str]) -> None:
    adminClient.put(
        f"/api/v1/data-permissions/roles/{roleId}",
        {"datasourceId": datasourceId, "fullAccess": True, "tables": tables},
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="D01 角色/权限/撤权/回滚实测")
    parser.add_argument("--base-url", default=os.environ.get("D01_BASE_URL", "http://127.0.0.1:18001"))
    parser.add_argument("--datasource-id", type=int, default=None)
    parser.add_argument("--out-json", required=True)
    parser.add_argument("--out-csv", required=True)
    parser.add_argument("--grants-file", default=None, help="datasource-matrix.json（用于表级授权回滚）")
    args = parser.parse_args()

    missing = [alias for alias, env in IDENTITY_ENV.items() if not os.environ.get(env)]
    if missing:
        print(f"[D01] 缺少口令环境变量（别名）：{missing}", file=sys.stderr)
        return 2

    adminClient = ApiClient(args.base_url)
    adminClient.login("admin", os.environ["D01_ADMIN_PASSWORD"])

    roles = {r["code"]: int(r["id"]) for r in adminClient.get("/api/v1/roles")}
    users = {u["username"]: int(u["id"]) for u in adminClient.get("/api/v1/users")}

    # 1) 逐身份基线快照
    baseline: list[dict[str, Any]] = []
    for alias, env in IDENTITY_ENV.items():
        username = f"d01_{alias}"
        snapshot = _probeIdentity(args.base_url, username, os.environ[env], args.datasource_id)
        snapshot["alias"] = alias
        baseline.append(snapshot)

    checks: list[dict[str, Any]] = []

    def addCheck(name: str, expected: str, actual: str, passed: bool, note: str = "") -> None:
        checks.append(
            {
                "check": name,
                "expected": expected,
                "actual": actual,
                "result": "PASS" if passed else "FAIL",
                "note": note,
            }
        )

    byAlias = {row["alias"]: row for row in baseline}
    buyer = byAlias.get("buyer_proc", {})
    plain = byAlias.get("user_plain", {})
    legal = byAlias.get("legal_proc", {})
    reviewer = byAlias.get("reviewer_b", {})

    # 2) 角色可分别验证：菜单集合互不相同
    menuSets = {
        row["alias"]: tuple(c for c in row["menuCodes"] if c.startswith("item.")) for row in baseline
    }
    addCheck(
        "各角色菜单集合互不相同",
        "6 个身份至少 4 种不同菜单集合",
        f"不同集合数={len(set(menuSets.values()))}",
        len(set(menuSets.values())) >= 4,
        "组织级授权（ORG_MENU_GRANTS）差异的端到端验证",
    )
    plainItems = {c for c in plain.get("menuCodes", []) if c.startswith("item.")}
    addCheck(
        "普通角色菜单为最小集",
        "普通角色 item.* 仅 chat/home/profile",
        ",".join(sorted(plainItems)),
        plainItems <= {"item.chat", "item.home", "item.profile"},
        "普通角色不得代用管理员菜单",
    )
    reviewerItems = {c for c in reviewer.get("menuCodes", []) if c.startswith("item.")}
    addCheck(
        "受限复核员无用户/角色/菜单管理面",
        "不含 item.adminUsers/item.adminRoles/item.adminMenus",
        ",".join(sorted(reviewerItems)),
        not ({"item.adminUsers", "item.adminRoles", "item.adminMenus"} & reviewerItems),
        "技术意义上的责任分离对照位",
    )
    addCheck(
        "采购角色可见只读业务源",
        "d01_mysql_demo_ro 在可见列表内",
        ",".join(buyer.get("visibleDatasources", [])),
        "d01_mysql_demo_ro" in buyer.get("visibleDatasources", []),
        "visible_roles=d01_buyer_proc",
    )
    addCheck(
        "普通/法务/复核员不可见该业务源",
        "三者可见列表均不含 d01_mysql_demo_ro",
        f"plain={plain.get('visibleDatasources')} legal={legal.get('visibleDatasources')} reviewer={reviewer.get('visibleDatasources')}",
        not (
            {"d01_mysql_demo_ro"}
            & (set(plain.get("visibleDatasources", [])) | set(legal.get("visibleDatasources", [])) | set(reviewer.get("visibleDatasources", [])))
        ),
        "L0 可见性过滤（服务端按 roleCodes 过滤）",
    )

    # 3) 撤权 / 回滚实测（采购角色）
    #
    # ⚠️ 平台的有效权限 = USER ∪ ROLE ∪ ORGANIZATION 三维**并集**
    #    （``PermissionService.computeEffective``）。因此：
    #    - 只撤**角色**绑定，组织级授权仍在 ⇒ 菜单**不会**收缩（这是既有语义，不是缺陷）；
    #    - 真正让采购身份失权，需**同时**撤角色绑定与组织归属。
    #    本实测把两种情形都跑出来，作为下游 D03/D04 的撤权口径依据。
    revokeResults: list[dict[str, Any]] = []
    buyerUserId = users.get("d01_buyer_proc")
    buyerRoleId = roles.get("d01_buyer_proc")
    buyerOrgId = None
    for org in adminClient.get("/api/v1/organizations"):
        if org.get("code") == "d01_org_proc":
            buyerOrgId = int(org["id"])
    if buyerUserId and buyerRoleId:
        # R1：只撤角色
        _revokeUserRole(adminClient, buyerUserId)
        afterRoleRevoke = _probeIdentity(
            args.base_url, "d01_buyer_proc", os.environ["D01_PW_BUYER_PROC"], args.datasource_id
        )
        _restoreUserRole(adminClient, buyerUserId, buyerRoleId)

        addCheck(
            "只撤角色绑定时组织级授权仍然生效（并集语义）",
            f"撤角色后菜单仍为 {buyer.get('menuCount')} 项（组织授权未撤）",
            f"撤角色后 {afterRoleRevoke.get('menuCount')} 项",
            afterRoleRevoke.get("menuCount") == buyer.get("menuCount"),
            "有效权限 = USER ∪ ROLE ∪ ORGANIZATION 并集；撤权须同时撤组织归属",
        )

        # R2：撤角色 + 撤组织归属 ⇒ 真正失权
        #    （R1 已把角色加回来，这里要**再撤一次角色**，否则角色维度仍在生效）
        _revokeUserRole(adminClient, buyerUserId)
        if buyerOrgId:
            adminClient.put(f"/api/v1/users/{buyerUserId}/organizations", {"organizationIds": []})
        afterFullRevoke = _probeIdentity(
            args.base_url, "d01_buyer_proc", os.environ["D01_PW_BUYER_PROC"], args.datasource_id
        )
        # 回滚：角色 + 组织都恢复
        _restoreUserRole(adminClient, buyerUserId, buyerRoleId)
        if buyerOrgId:
            adminClient.put(f"/api/v1/users/{buyerUserId}/organizations", {"organizationIds": [buyerOrgId]})
        afterRestore = _probeIdentity(
            args.base_url, "d01_buyer_proc", os.environ["D01_PW_BUYER_PROC"], args.datasource_id
        )

        addCheck(
            "撤权（角色+组织）后采购身份菜单收缩",
            f"撤权前 {buyer.get('menuCount')} 项 → 撤权后应显著减少",
            f"撤权后 {afterFullRevoke.get('menuCount')} 项：{','.join(afterFullRevoke.get('menuCodes', []))}",
            afterFullRevoke.get("menuCount", 0) < buyer.get("menuCount", 0),
            "PUT /roles {roleIds:[]} + PUT /organizations {organizationIds:[]}",
        )
        addCheck(
            "撤权后采购身份看不到只读业务源",
            "撤权后可见列表不含 d01_mysql_demo_ro",
            ",".join(afterFullRevoke.get("visibleDatasources", [])),
            "d01_mysql_demo_ro" not in afterFullRevoke.get("visibleDatasources", []),
            "",
        )
        addCheck(
            "撤权后采购身份读业务源被拒",
            "datasourceSchemaAccess=DENIED",
            str(afterFullRevoke.get("datasourceSchemaAccess"))[:160],
            str(afterFullRevoke.get("datasourceSchemaAccess", "")).startswith("DENIED"),
            "L0 可见性 + L1/L2 表级授权双层守卫",
        )
        addCheck(
            "回滚后采购角色菜单恢复",
            f"恢复后菜单数回到 {buyer.get('menuCount')}",
            f"恢复后 {afterRestore.get('menuCount')} 项",
            afterRestore.get("menuCount") == buyer.get("menuCount"),
            "重新 PUT 回角色 id + 组织 id",
        )
        addCheck(
            "回滚后采购角色重新看到只读业务源",
            "可见列表含 d01_mysql_demo_ro",
            ",".join(afterRestore.get("visibleDatasources", [])),
            "d01_mysql_demo_ro" in afterRestore.get("visibleDatasources", []),
            "",
        )
        addCheck(
            "回滚后采购身份可重新读业务源",
            "datasourceSchemaAccess=ALLOWED",
            str(afterRestore.get("datasourceSchemaAccess"))[:160],
            str(afterRestore.get("datasourceSchemaAccess", "")).startswith("ALLOWED"),
            "撤权→回滚闭环",
        )
        revokeResults = [
            {"phase": "baseline", "snapshot": buyer},
            {"phase": "role_revoked_only", "snapshot": afterRoleRevoke},
            {"phase": "role_and_org_revoked", "snapshot": afterFullRevoke},
            {"phase": "restored", "snapshot": afterRestore},
        ]
    else:
        addCheck("撤权/回滚实测", "采购身份与角色存在", "缺失", False)

    # 4) 数据授权撤权 / 回滚（角色级表授权）
    grantResults: list[dict[str, Any]] = []
    grantedTables = _grantedTables(args.grants_file, "d01_buyer_proc")
    if buyerRoleId and args.datasource_id:
        _revokeTableGrant(adminClient, buyerRoleId, args.datasource_id)
        afterGrantRevoke = _probeIdentity(
            args.base_url, "d01_buyer_proc", os.environ["D01_PW_BUYER_PROC"], args.datasource_id
        )
        _restoreTableGrant(adminClient, buyerRoleId, args.datasource_id, grantedTables)
        afterGrantRestore = _probeIdentity(
            args.base_url, "d01_buyer_proc", os.environ["D01_PW_BUYER_PROC"], args.datasource_id
        )
        grantResults = [
            {"phase": "grant_revoked", "snapshot": afterGrantRevoke},
            {"phase": "grant_restored", "snapshot": afterGrantRestore},
        ]
        addCheck(
            "撤销表级授权后采购身份读业务源被拒",
            "datasourceSchemaAccess=DENIED",
            str(afterGrantRevoke.get("datasourceSchemaAccess"))[:160],
            str(afterGrantRevoke.get("datasourceSchemaAccess", "")).startswith("DENIED"),
            "表级授权撤销 ⇒ fail-closed",
        )
        addCheck(
            "恢复表级授权后采购身份可读业务源",
            "datasourceSchemaAccess=ALLOWED",
            str(afterGrantRestore.get("datasourceSchemaAccess"))[:160],
            str(afterGrantRestore.get("datasourceSchemaAccess", "")).startswith("ALLOWED"),
            "授权回滚闭环",
        )

    payload = {
        "tool": "D01 verify_identity_matrix",
        "baseUrl": args.base_url,
        "datasourceId": args.datasource_id,
        "baseline": baseline,
        "checks": checks,
        "revokeSequence": revokeResults,
        "grantRevokeSequence": grantResults,
        "summary": {
            "total": len(checks),
            "pass": sum(1 for c in checks if c["result"] == "PASS"),
            "fail": sum(1 for c in checks if c["result"] == "FAIL"),
        },
        "secretPolicy": "口令只经环境变量注入；输出不含口令/token",
    }
    jsonPath = Path(args.out_json)
    jsonPath.parent.mkdir(parents=True, exist_ok=True)
    jsonPath.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    csvPath = Path(args.out_csv)
    csvPath.parent.mkdir(parents=True, exist_ok=True)
    with csvPath.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "alias",
                "username",
                "roles",
                "organizations",
                "menuCount",
                "menuCodes",
                "visibleDatasources",
                "datasourceSchemaAccess",
                "effectiveDataPermissions",
            ]
        )
        for row in baseline:
            writer.writerow(
                [
                    row["alias"],
                    row["username"],
                    "|".join(row.get("roles") or []),
                    "|".join(row.get("organizations") or []),
                    row.get("menuCount"),
                    "|".join(row.get("menuCodes") or []),
                    "|".join(row.get("visibleDatasources") or []),
                    row.get("datasourceSchemaAccess"),
                    json.dumps(row.get("effectiveDataPermissions"), ensure_ascii=False)[:200],
                ]
            )

    print(json.dumps(payload["summary"], ensure_ascii=False))
    for check in checks:
        if check["result"] != "PASS":
            print(f"  FAIL {check['check']}: 期望={check['expected']} 实际={check['actual']}", file=sys.stderr)
    return 0 if payload["summary"]["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
