"""V1.0 B02 · 融合评测**真实授权身份**解析（R17-N2 / O-12）。

## 背景

V1.5.2 R17 的 ``v15_runner_docs._evalUser`` 固定构造
``CurrentUser(roles=("purchaser",), dbUserId=0)``：

- 8 道名册题 ``identity_ref=role=legal;org=A`` 实际仍以 purchaser 身份执行
  （R17-N2）；
- ``dbUserId=0`` 不是库里的真实用户 ⇒ 密级 / L3 ACL / 组织归属 / 撤权
  都没有走**真实授权面**（O-12）。

## 口径

- **只按显式映射 + DB 真实用户/角色/组织**构造 ``CurrentUser``；
- **不伪造、不提升**：先在 DB 核对 ``user_roles → roles.code`` 与
  ``user_organizations → organizations.code`` 确实授予了 mapping 声明的
  ``roleCode`` / ``orgCode``（不一致即 fail-closed），再以**最小权限投影**
  只把声明的 ``roleCode`` / ``orgCode`` 带入评测 ``CurrentUser``（不携带
  未声明的额外角色/组织，避免多角色用户被隐式提权）；
- **fail-closed**：映射文件缺失 / 身份未映射 / 用户不存在 / 用户停用 /
  角色被撤 / 组织不匹配 ⇒ 抛 :class:`EvalIdentityError`（带明确 code），
  调用方必须记 BLOCKED / 拒绝，不得当「空数据」或成功记录；
- **映射文件只含用户名与组织码**（不含口令、密钥、token）。

## 映射文件形状（``V15_EVAL_IDENTITY_MAP`` 或 ``--identity-map``）

```json
{
  "schemaVersion": "v10-b02/1.0",
  "environment": "d01-isolated-qa_metadata_test_d01",
  "entries": [
    {
      "role": "purchaser",
      "org": "A",
      "user": "",
      "username": "d01_buyer_proc",
      "roleCode": "d01_buyer_proc",
      "orgCode": "d01_org_proc"
    }
  ]
}
```

匹配规则：

- ``identity_ref`` 带 ``user=`` ⇒ 必须存在**精确**（role + org + user）条目；
- ``identity_ref`` 不带 ``user=`` ⇒ 匹配 ``user=""`` 的（role + org）条目；
- 任何未命中 / 多条命中 ⇒ ``IDENTITY_UNMAPPED`` / ``IDENTITY_MAP_INVALID``。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from scripts.eval.fusion.association import Identity, parseIdentity

__all__ = [
    "IDENTITY_MAP_ENV",
    "EvalIdentityError",
    "IdentityBinding",
    "loadIdentityMap",
    "parseIdentityMap",
    "matchIdentityBinding",
    "resolveEvalUser",
]

#: 环境变量名（值 = 映射文件路径；仓外/证据目录均可，不含密钥）。
IDENTITY_MAP_ENV = "V15_EVAL_IDENTITY_MAP"

_IDENTITY_MAP_SCHEMA = "v10-b02/1.0"

#: 错误码（稳定，供证据/交接引用）。
CODE_MAP_MISSING = "IDENTITY_MAP_MISSING"
CODE_MAP_INVALID = "IDENTITY_MAP_INVALID"
CODE_UNMAPPED = "IDENTITY_UNMAPPED"
CODE_USER_MISSING = "IDENTITY_USER_MISSING"
CODE_USER_DISABLED = "IDENTITY_USER_DISABLED"
CODE_ROLE_REVOKED = "IDENTITY_ROLE_REVOKED"
CODE_ORG_MISMATCH = "IDENTITY_ORG_MISMATCH"


class EvalIdentityError(RuntimeError):
    """评测身份无法解析（fail-closed，禁止回退到伪造身份）。"""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


@dataclass(frozen=True, slots=True)
class IdentityBinding:
    """一条身份映射（role/org/user → 真实用户名 + 期望角色/组织码）。"""

    role: str
    org: str
    user: str
    username: str
    roleCode: str
    orgCode: str


def _requiredText(raw: object, field: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise EvalIdentityError(
            CODE_MAP_INVALID, f"映射条目缺非空字符串字段 {field!r}"
        )
    return raw.strip()


def loadIdentityMap(path: str | None = None) -> tuple[IdentityBinding, ...]:
    """读取身份映射文件；未配置 / 不存在 / 形状非法 ⇒ fail-closed。"""
    target = (path or os.environ.get(IDENTITY_MAP_ENV, "") or "").strip()
    if not target:
        raise EvalIdentityError(
            CODE_MAP_MISSING,
            f"未提供身份映射（--identity-map 或 {IDENTITY_MAP_ENV}）",
        )
    filePath = Path(target)
    if not filePath.is_file():
        raise EvalIdentityError(CODE_MAP_MISSING, f"身份映射文件不存在：{target}")
    try:
        payload = json.loads(filePath.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EvalIdentityError(
            CODE_MAP_INVALID, f"身份映射解析失败：{type(exc).__name__}"
        ) from exc
    return parseIdentityMap(payload)


def parseIdentityMap(payload: object) -> tuple[IdentityBinding, ...]:
    """校验并解析映射对象（纯函数；文件读取与测试共用）。"""
    if not isinstance(payload, dict):
        raise EvalIdentityError(CODE_MAP_INVALID, "映射顶层必须是对象")
    if payload.get("schemaVersion") != _IDENTITY_MAP_SCHEMA:
        raise EvalIdentityError(
            CODE_MAP_INVALID,
            f"schemaVersion 必须为 {_IDENTITY_MAP_SCHEMA!r}",
        )
    rawEntries = payload.get("entries")
    if not isinstance(rawEntries, list) or not rawEntries:
        raise EvalIdentityError(CODE_MAP_INVALID, "entries 必须是非空数组")
    entries: list[IdentityBinding] = []
    seen: set[tuple[str, str, str]] = set()
    for index, raw in enumerate(rawEntries):
        if not isinstance(raw, dict):
            raise EvalIdentityError(CODE_MAP_INVALID, f"entries[{index}] 必须是对象")
        binding = IdentityBinding(
            role=_requiredText(raw.get("role"), f"entries[{index}].role"),
            org=_requiredText(raw.get("org"), f"entries[{index}].org"),
            user=str(raw.get("user") or "").strip(),
            username=_requiredText(raw.get("username"), f"entries[{index}].username"),
            roleCode=_requiredText(raw.get("roleCode"), f"entries[{index}].roleCode"),
            orgCode=_requiredText(raw.get("orgCode"), f"entries[{index}].orgCode"),
        )
        key = (binding.role, binding.org, binding.user)
        if key in seen:
            raise EvalIdentityError(
                CODE_MAP_INVALID,
                f"重复映射键 role={binding.role};org={binding.org};user={binding.user}",
            )
        seen.add(key)
        entries.append(binding)
    return tuple(entries)


def matchIdentityBinding(
    identity: Identity, entries: tuple[IdentityBinding, ...]
) -> IdentityBinding:
    """按 ``identity_ref`` 精确匹配映射条目；未命中 / 多命中 ⇒ fail-closed。"""
    matches = [
        entry
        for entry in entries
        if entry.role == identity.role
        and entry.org == identity.org
        and entry.user == identity.user
    ]
    if not matches:
        raise EvalIdentityError(
            CODE_UNMAPPED,
            f"identity_ref={identity.text()} 无真实授权映射"
            "（未映射不得回退伪造身份）",
        )
    if len(matches) > 1:
        raise EvalIdentityError(
            CODE_MAP_INVALID,
            f"identity_ref={identity.text()} 命中多条映射",
        )
    return matches[0]


async def _resolveRealUser(
    session: AsyncSession, binding: IdentityBinding
) -> Any:
    """从真实 DB 读取用户 / 角色 / 组织（只读；不改写、不提升）。"""
    from app.domain.models import Organization, Role, User, UserOrganization, UserRole

    user = (
        await session.execute(select(User).where(User.username == binding.username))
    ).scalar_one_or_none()
    if user is None:
        raise EvalIdentityError(
            CODE_USER_MISSING, f"映射用户不存在：{binding.username}"
        )
    if not user.enabled:
        raise EvalIdentityError(
            CODE_USER_DISABLED, f"映射用户已停用：{binding.username}"
        )
    roleCodes = tuple(
        sorted(
            set(
                (
                    await session.execute(
                        select(Role.code)
                        .join(UserRole, UserRole.role_id == Role.id)
                        .where(UserRole.user_id == user.id)
                    )
                )
                .scalars()
                .all()
            )
        )
    )
    orgCodes = tuple(
        sorted(
            set(
                (
                    await session.execute(
                        select(Organization.code)
                        .join(
                            UserOrganization,
                            UserOrganization.organization_id == Organization.id,
                        )
                        .where(UserOrganization.user_id == user.id)
                    )
                )
                .scalars()
                .all()
            )
        )
    )
    if not roleCodes:
        raise EvalIdentityError(
            CODE_ROLE_REVOKED, f"用户无任何角色（已撤权）：{binding.username}"
        )
    if binding.roleCode not in roleCodes:
        raise EvalIdentityError(
            CODE_ROLE_REVOKED,
            f"期望角色 {binding.roleCode!r} 未授予用户 {binding.username}"
            f"（当前角色：{list(roleCodes)}）",
        )
    if binding.orgCode not in orgCodes:
        raise EvalIdentityError(
            CODE_ORG_MISMATCH,
            f"期望组织 {binding.orgCode!r} 不属于用户 {binding.username}"
            f"（当前组织：{list(orgCodes)}）",
        )
    return user, roleCodes, orgCodes


async def resolveEvalUser(
    session: AsyncSession,
    identityRef: str,
    *,
    mapPath: str | None = None,
    mapData: object = None,
    bindings: tuple[IdentityBinding, ...] | None = None,
) -> Any:
    """按 ``identity_ref`` 解析**真实授权用户**（返回生产 ``CurrentUser``）。

    任何一步失败都抛 :class:`EvalIdentityError`（fail-closed）。
    """
    from app.dependencies import CurrentUser

    if bindings is not None:
        entries = bindings
    elif mapData is not None:
        entries = parseIdentityMap(mapData)
    else:
        entries = loadIdentityMap(mapPath)
    identity = parseIdentity(identityRef)
    if not identity.role or not identity.org:
        raise EvalIdentityError(
            CODE_UNMAPPED,
            f"identity_ref 缺 role/org：{identityRef!r}",
        )
    binding = matchIdentityBinding(identity, entries)
    user, roleCodes, orgCodes = await _resolveRealUser(session, binding)
    # 最小权限投影：DB 已核对 binding.roleCode/orgCode 确实真实授予该用户；
    # 只把声明角色/组织带入评测身份，避免多角色用户（如额外带 admin）被
    # 隐式提权（identity_ref 声明什么，评测身份就只拥有什么）。
    return CurrentUser(
        userId=user.username,
        tenantId="default",
        roles=(binding.roleCode,),
        departments=(binding.orgCode,),
        dbUserId=user.id,
        jti=None,
        tokenExp=None,
    )
