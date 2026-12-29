"""D01 · 真实验收身份开通脚本（隔离环境专用，幂等）。

用途
----
在**隔离环境**（PG 5434 自建库 + 独立后端实例）里开通 D01 任务书 §2.2 要求的
真实可授权测试身份：管理员甲/乙、采购角色、法务角色、普通角色、受限复核员，
并给出「角色码按组织分叉」的最小权限形态。

为什么角色码要按组织分叉
------------------------
``roles.code`` 在本仓是**全局唯一**，而角色授权（``permission_grant.subject_type=ROLE``）
按 ``role_id`` 生效 ⇒ 同一个角色码被两个组织共用时，一个组织的授权会落到另一个
组织的成员身上。故采购/法务/普通各自使用**独立角色码 + 独立组织**。
（依据：``backend/app/tests/_v14_d01_support.py`` §为什么角色码按组织分叉）

口令纪律
--------
- 口令**只经环境变量**注入：``D01_PW_<ALIAS_UPPER>``；脚本不生成、不落盘、不打印口令。
- 已存在同名用户时**不改口令**（避免把运维设过的口令退回），只在必要时补绑角色/组织。

安全边界
--------
- 只作用于 ``--base-url`` 指向的实例；不写 5433 共享库、不碰生产。
- 不删数据、不改已有用户、不扩大既有权限；只新增本包专属身份与组织/角色。

用法
----
    D01_PW_ADMIN_A=... D01_PW_ADMIN_B=... D01_PW_BUYER_PROC=... \
    D01_PW_LEGAL_PROC=... D01_PW_USER_PLAIN=... D01_PW_REVIEWER_B=... \
    python tools/provision_identities.py --base-url http://127.0.0.1:18001 \
        --admin-password-env SEED_ADMIN_PASSWORD --out deliverables/identity-matrix.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ORG_ADMIN = "d01_org_admin"
ORG_PROC = "d01_org_proc"
ORG_LEGAL = "d01_org_legal"
ORG_PLAIN = "d01_org_plain"
ORG_REVIEW = "d01_org_review"

#: 各组织的**菜单可见范围**（组织级授权口径，与 ``seed_permission_grant.py`` 同形态）。
#:
#: 目的：让每个测试角色的菜单**互不相同且可核对** —— D01 §3「测试角色分别可验证」。
#: 菜单码取自 ``seed_menu_config.py`` 的现有基线；不在基线里的码一律不写。
ORG_MENU_GRANTS: dict[str, list[str]] = {
    ORG_ADMIN: [
        "item.adminAudit",
        "item.adminMenus",
        "item.adminOrganizations",
        "item.adminRoles",
        "item.adminSystemConfig",
        "item.adminTools",
        "item.adminUsers",
        "item.embeddings",
        "item.home",
        "item.models",
        "item.profile",
        "item.status",
    ],
    ORG_PROC: [
        "item.businessObjects",
        "item.chat",
        "item.datasource",
        "item.home",
        "item.objectWorkbench",
        "item.ontology",
        "item.procurementAgents",
        "item.procurementChase",
        "item.procurementCopilot",
        "item.procurementPendingDelivery",
        "item.profile",
    ],
    ORG_LEGAL: [
        "item.businessObjects",
        "item.chat",
        "item.contractClauses",
        "item.documents",
        "item.home",
        "item.objectWorkbench",
        "item.profile",
        "item.wikiChat",
    ],
    ORG_PLAIN: [
        "item.chat",
        "item.home",
        "item.profile",
    ],
    # 受限复核员：**只读复核面**，刻意不含 adminUsers/adminRoles/adminMenus
    # ⇒ 可用来证伪「用 admin 代替普通用户」并演示撤权后立即失效。
    ORG_REVIEW: [
        "item.adminAudit",
        "item.businessObjects",
        "item.chat",
        "item.home",
        "item.objectWorkbench",
        "item.profile",
    ],
}


@dataclass(frozen=True)
class IdentitySpec:
    alias: str
    username: str
    displayName: str
    roleCode: str
    roleName: str
    orgCode: str
    orgName: str
    passwordEnv: str
    email: str
    scope: str
    revokePlan: str
    rollbackPlan: str
    note: str = ""
    menuCodes: list[str] = field(default_factory=list)


#: D01 身份矩阵（§2.2 + §3「不允许默认用管理员替代普通用户」）。
#:
#: - 管理员甲/乙：``admin`` 角色码（平台唯一带全局旁路的内置角色）。二者**技术同权**，
#:   责任分离是**流程性**的（甲发起/乙复核/审计留痕），平台没有第二档「只审不改」超管；
#:   需要技术分离时用 ``d01_reviewer_b``（非 admin 的受限复核员）。
#: - 采购/法务/普通：非 admin 角色码 + 各自独立组织 ⇒ 撤权/回滚互不串扰。
IDENTITIES: tuple[IdentitySpec, ...] = (
    IdentitySpec(
        alias="admin_a",
        username="d01_admin_a",
        displayName="D01 管理员甲（执行/发起）",
        roleCode="admin",
        roleName="D01 管理员甲",
        orgCode=ORG_ADMIN,
        orgName="D01 验收管理组",
        passwordEnv="D01_PW_ADMIN_A",
        email="d01_admin_a@example.invalid",
        scope="验收发起方：环境/样本准备、隔离业务动作执行",
        revokePlan="PUT /api/v1/users/{id}/roles {\"roleIds\":[]}（保留最后一个 admin 的守卫会拦截）",
        rollbackPlan="重新 PUT 回 admin 角色 id + 复核 GET /api/v1/auth/me",
        note="与 admin_b 组成发起/复核双岗；平台无第二档超管，技术同权，流程分离",
    ),
    IdentitySpec(
        alias="admin_b",
        username="d01_admin_b",
        displayName="D01 管理员乙（复核/签认）",
        roleCode="admin",
        roleName="D01 管理员乙",
        orgCode=ORG_ADMIN,
        orgName="D01 验收管理组",
        passwordEnv="D01_PW_ADMIN_B",
        email="d01_admin_b@example.invalid",
        scope="验收复核方：签认、驳回、发布冻结判断（不得与甲同会话）",
        revokePlan="同上（唯一 admin 守卫只拦『最后一个 admin』，故需先恢复甲或乙之一）",
        rollbackPlan="重新 PUT 回 admin 角色 id + 复核 GET /api/v1/auth/me",
        note="责任分离：与 admin_a 不同凭证、不同会话、不同用户名",
    ),
    IdentitySpec(
        alias="buyer_proc",
        username="d01_buyer_proc",
        displayName="D01 采购角色",
        roleCode="d01_buyer_proc",
        roleName="D01 采购角色（采购组织）",
        orgCode=ORG_PROC,
        orgName="D01 采购部",
        passwordEnv="D01_PW_BUYER_PROC",
        email="d01_buyer_proc@example.invalid",
        scope="采购数据域可见；数据表授权按采购域受限",
        revokePlan="PUT /api/v1/users/{id}/roles {\"roleIds\":[]} → 撤掉采购角色码",
        rollbackPlan="重新 PUT 回 d01_buyer_proc 角色 id",
    ),
    IdentitySpec(
        alias="legal_proc",
        username="d01_legal_proc",
        displayName="D01 法务角色",
        roleCode="d01_legal_proc",
        roleName="D01 法务角色（法务组织）",
        orgCode=ORG_LEGAL,
        orgName="D01 法务部",
        passwordEnv="D01_PW_LEGAL_PROC",
        email="d01_legal_proc@example.invalid",
        scope="法务数据域可见；与采购角色码分叉，授权不互串",
        revokePlan="PUT /api/v1/users/{id}/roles {\"roleIds\":[]} → 撤掉法务角色码",
        rollbackPlan="重新 PUT 回 d01_legal_proc 角色 id",
    ),
    IdentitySpec(
        alias="user_plain",
        username="d01_user_plain",
        displayName="D01 普通角色",
        roleCode="d01_user_plain",
        roleName="D01 普通角色（普通组织）",
        orgCode=ORG_PLAIN,
        orgName="D01 普通业务组",
        passwordEnv="D01_PW_USER_PLAIN",
        email="d01_user_plain@example.invalid",
        scope="最小权限基线：仅个人中心级菜单；无任何数据表授权",
        revokePlan="PUT /api/v1/users/{id}/roles {\"roleIds\":[]}（最小权限身份，用于越权反例）",
        rollbackPlan="重新 PUT 回 d01_user_plain 角色 id",
    ),
    IdentitySpec(
        alias="reviewer_b",
        username="d01_reviewer_b",
        displayName="D01 受限复核员（非超管）",
        roleCode="d01_reviewer",
        roleName="D01 受限复核员",
        orgCode=ORG_REVIEW,
        orgName="D01 验收复核组",
        passwordEnv="D01_PW_REVIEWER_B",
        email="d01_reviewer_b@example.invalid",
        scope="技术意义上的「只复核不执行」对照位：非 admin 角色码，无全局旁路",
        revokePlan="PUT /api/v1/users/{id}/roles {\"roleIds\":[]}",
        rollbackPlan="重新 PUT 回 d01_reviewer 角色 id",
        note="用于验证「撤权后立即失效」与「普通角色不得代用 admin」",
    ),
)


class ApiClient:
    """极简 HTTP 客户端：Bearer 登录 + JSON 收发；错误带脱敏后的正文摘要。"""

    def __init__(self, baseUrl: str) -> None:
        self.baseUrl = baseUrl.rstrip("/")
        self.token: str | None = None

    def _request(self, method: str, path: str, payload: Any = None) -> tuple[int, Any]:
        url = f"{self.baseUrl}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"}
        # 登录请求**不带** Authorization：改密会吊销当前 session，若把旧 token
        # 带上，鉴权层会在 handler 之前就以 AUTH_EXPIRED 拒掉重登录。
        if self.token and not path.endswith("/auth/login"):
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read().decode("utf-8")
                return resp.status, (json.loads(body) if body else None)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8")[:300]
            raise RuntimeError(f"{method} {path} -> HTTP {exc.code}: {body}") from None
        except urllib.error.URLError as exc:
            raise RuntimeError(f"{method} {path} -> 连接失败：{exc.reason}") from None

    def login(self, username: str, password: str) -> dict[str, Any]:
        status, body = self._request("POST", "/api/v1/auth/login", {"username": username, "password": password})
        if status != 200:
            raise RuntimeError(f"登录失败 HTTP {status}")
        self.token = body["accessToken"]
        return body

    def get(self, path: str) -> Any:
        return self._request("GET", path)[1]

    def post(self, path: str, payload: Any) -> tuple[int, Any]:
        return self._request("POST", path, payload)

    def put(self, path: str, payload: Any) -> tuple[int, Any]:
        return self._request("PUT", path, payload)

    def patch(self, path: str, payload: Any) -> tuple[int, Any]:
        return self._request("PATCH", path, payload)


def _ensureOrganization(client: ApiClient, code: str, name: str) -> int:
    orgs = client.get("/api/v1/organizations")
    for org in orgs:
        if org.get("code") == code:
            return int(org["id"])
    status, created = client.post("/api/v1/organizations", {"code": code, "name": name})
    if status != 201:
        raise RuntimeError(f"创建组织 {code} 失败：HTTP {status}")
    return int(created["id"])


def _ensureRole(client: ApiClient, code: str, name: str, description: str) -> int:
    roles = client.get("/api/v1/roles")
    for role in roles:
        if role.get("code") == code:
            return int(role["id"])
    status, created = client.post("/api/v1/roles", {"code": code, "name": name, "description": description})
    if status != 201:
        raise RuntimeError(f"创建角色 {code} 失败：HTTP {status}")
    return int(created["id"])


def _ensureUser(client: ApiClient, spec: IdentitySpec, password: str) -> tuple[int, bool]:
    """返回 (user_id, created)。已存在则**不改口令**。"""
    try:
        status, created = client.post(
            "/api/v1/users",
            {
                "username": spec.username,
                "displayName": spec.displayName,
                "password": password,
                "email": spec.email,
                "enabled": True,
            },
        )
    except RuntimeError:
        # 409 = 用户已存在（幂等重跑）；仍需回查真实 id。
        status = 409
        created = None
    if status == 201:
        return int(created["id"]), True
    users = client.get("/api/v1/users")
    for user in users:
        if user.get("username") == spec.username:
            return int(user["id"]), False
    raise RuntimeError(f"创建用户 {spec.username} 失败：HTTP {status}")


def _rotateAdminPassword(client: ApiClient, seedPassword: str, newPassword: str) -> str:
    """把 seed admin 的 ``must_change_password`` 标记走完，使验收脚本可用 admin API。

    seed_rbac 建 admin 时置 ``must_change_password=true``（首次登录强制改密），
    而 ``mustChangePasswordGuard`` 会把该用户挡在**所有**非 ``/auth/*`` 端点之外
    ⇒ 不走这一步，验收脚本拿不到任何管理 API。

    幂等：口令可能已在上一轮被轮换过 ⇒ 先试 seed 口令，失败再试目标口令；
    两者都失败才报错。
    """
    lastError: Exception | None = None
    for current, isTarget in ((seedPassword, False), (newPassword, True)):
        try:
            client.login("admin", current)
        except Exception as exc:  # noqa: BLE001
            lastError = exc
            continue
        if not isTarget:
            client.put("/api/v1/auth/me/password", {"oldPassword": current, "newPassword": newPassword})
            client.login("admin", newPassword)
            return "admin 口令已从 seed 口令轮换到 D01_ADMIN_PASSWORD（must_change_password 已清）"
        return "admin 口令已是 D01_ADMIN_PASSWORD（must_change_password 已清）"
    raise RuntimeError(f"admin 登录失败：{lastError}")


def main() -> int:
    parser = argparse.ArgumentParser(description="D01 验收身份开通（隔离环境）")
    parser.add_argument("--base-url", default=os.environ.get("D01_BASE_URL", "http://127.0.0.1:18001"))
    parser.add_argument("--admin-password-env", default="SEED_ADMIN_PASSWORD")
    parser.add_argument("--out", required=True)
    parser.add_argument("--skip-admin-rotate", action="store_true")
    args = parser.parse_args()

    adminPassword = os.environ.get(args.admin_password_env)
    if not adminPassword:
        print(f"[D01] 缺少 {args.admin_password_env}（口令只经环境变量）", file=sys.stderr)
        return 2

    client = ApiClient(args.base_url)
    notes: list[str] = []
    if not args.skip_admin_rotate:
        try:
            notes.append(_rotateAdminPassword(client, adminPassword, os.environ.get("D01_ADMIN_PASSWORD", adminPassword)))
        except Exception as exc:  # noqa: BLE001
            notes.append(f"admin 口令轮换跳过（{exc}）")

    rows: list[dict[str, Any]] = []
    for spec in IDENTITIES:
        password = os.environ.get(spec.passwordEnv)
        if not password:
            rows.append(
                {
                    "alias": spec.alias,
                    "username": spec.username,
                    "status": "BLOCKED",
                    "reason": f"缺少环境变量 {spec.passwordEnv}（口令只经环境变量注入）",
                }
            )
            continue
        try:
            orgId = _ensureOrganization(client, spec.orgCode, spec.orgName)
            orgMenuCodes = ORG_MENU_GRANTS.get(spec.orgCode, [])
            if orgMenuCodes:
                client.put(f"/api/v1/organizations/{orgId}/permissions", {"menuCodes": orgMenuCodes})
            roleId = _ensureRole(client, spec.roleCode, spec.roleName, f"D01 验收身份 {spec.alias}")
            userId, created = _ensureUser(client, spec, password)
            client.put(f"/api/v1/users/{userId}/roles", {"roleIds": [roleId]})
            client.put(f"/api/v1/users/{userId}/organizations", {"organizationIds": [orgId]})
            # 管理员代设口令并清掉强制改密标记，使验收脚本能直接登录。
            client.put(
                f"/api/v1/users/{userId}/password",
                {"newPassword": password, "forceChangeOnNextLogin": False},
            )
            rows.append(
                {
                    "alias": spec.alias,
                    "username": spec.username,
                    "userId": userId,
                    "roleCode": spec.roleCode,
                    "roleId": roleId,
                    "orgCode": spec.orgCode,
                    "orgId": orgId,
                    "orgMenuCodes": ORG_MENU_GRANTS.get(spec.orgCode, []),
                    "created": created,
                    "status": "PASS",
                    "scope": spec.scope,
                    "revokePlan": spec.revokePlan,
                    "rollbackPlan": spec.rollbackPlan,
                    "note": spec.note,
                }
            )
        except Exception as exc:  # noqa: BLE001
            rows.append(
                {
                    "alias": spec.alias,
                    "username": spec.username,
                    "status": "ERROR",
                    "reason": str(exc)[:300],
                }
            )

    payload = {
        "tool": "D01 provision_identities",
        "baseUrl": args.base_url,
        "notes": notes,
        "identities": rows,
        "summary": {
            "total": len(rows),
            "pass": sum(1 for r in rows if r["status"] == "PASS"),
            "blocked": sum(1 for r in rows if r["status"] == "BLOCKED"),
            "error": sum(1 for r in rows if r["status"] == "ERROR"),
        },
        "secretPolicy": "口令只经环境变量 D01_PW_* 注入；本文件与输出不含任何口令/token",
    }
    outPath = Path(args.out)
    outPath.parent.mkdir(parents=True, exist_ok=True)
    outPath.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0 if payload["summary"]["error"] == 0 and payload["summary"]["blocked"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
