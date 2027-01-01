"""P1-08 · 统一解析：身份（DB 权威）→ 应用授权 → 命中版本 → 权限与资源交集。

安全边界：
- **禁止用前端传入的角色/组织作为授权依据**：身份每次从真实 DB 读取
  （``users`` / ``user_roles`` / ``user_organizations``），``CurrentUser`` 只用于
  定位 ``dbUserId``；
- 有效权限 = 当前 DB 身份角色 ∩ 应用清单 ``rolePolicy.allowedRoles`` ∩ 应用授权行，
  同时叠加应用状态、组织范围与清单引用资源的当前可用性；
- 解析结果包含命中版本快照（版本号/摘要/清单），供会话与运行固定；
- 灰度受众命中才走灰度候选；撤灰后仅稳定版。
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationGrant,
    AiApplicationVersion,
)
from app.domain.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from app.domain.models import Organization, User
from app.models.rbac import Role, UserOrganization, UserRole
from app.services.ai_application_manifest import (
    manifestDigest,
    manifestReferenceSummary,
    validateManifest,
)

MSG_APP_UNAVAILABLE = "应用不存在或无权访问"
MSG_IDENTITY_UNTRUSTED = "身份无效或未启用"


@dataclass(frozen=True)
class Identity:
    userId: str
    dbUserId: int
    roles: frozenset[str]
    organizations: frozenset[str]

    @property
    def isAdmin(self) -> bool:
        return "admin" in self.roles


@dataclass(frozen=True)
class ResolvedApplication:
    app: AiApplication
    version: AiApplicationVersion
    hitType: str
    manifest: dict[str, Any]
    manifestDigest: str
    identity: Identity
    effectiveRoles: tuple[str, ...]
    authorizedOrganizations: tuple[str, ...]
    toolNames: tuple[str, ...]
    citationSnapshotIds: tuple[str, ...]
    semanticReleaseVersion: str | None
    evaluationReportId: str | None


async def resolveIdentity(session: AsyncSession, user: CurrentUser) -> Identity:
    """从真实 DB 解析当前身份（不信任请求头里的角色/组织）。"""
    if user.dbUserId is None:
        raise PermissionDeniedError(MSG_IDENTITY_UNTRUSTED, details={"code": "IDENTITY_UNTRUSTED"})
    dbUser = await session.get(User, user.dbUserId)
    if dbUser is None or not dbUser.enabled:
        raise PermissionDeniedError(MSG_IDENTITY_UNTRUSTED, details={"code": "IDENTITY_UNTRUSTED"})
    roleRows = (
        await session.execute(
            select(Role.code)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == dbUser.id)
        )
    ).scalars().all()
    orgRows = (
        await session.execute(
            select(Organization.code)
            .join(UserOrganization, UserOrganization.organization_id == Organization.id)
            .where(UserOrganization.user_id == dbUser.id)
        )
    ).scalars().all()
    return Identity(
        userId=dbUser.username,
        dbUserId=dbUser.id,
        roles=frozenset(str(code) for code in roleRows if code),
        organizations=frozenset(str(code) for code in orgRows if code),
    )


async def requireApplicationAdmin(session: AsyncSession, user: CurrentUser) -> Identity:
    identity = await resolveIdentity(session, user)
    if not identity.isAdmin:
        raise PermissionDeniedError("需要管理员权限", details={"code": "APPLICATION_ADMIN_REQUIRED"})
    return identity


async def _loadApp(session: AsyncSession, appKey: str) -> AiApplication | None:
    return (
        await session.execute(select(AiApplication).where(AiApplication.app_key == appKey))
    ).scalars().first()


async def loadAppForAdmin(session: AsyncSession, appKey: str) -> AiApplication:
    app = await _loadApp(session, appKey)
    if app is None:
        raise NotFoundError("应用不存在")
    return app


async def _loadVersion(
    session: AsyncSession, versionId: int | None
) -> AiApplicationVersion | None:
    if versionId is None:
        return None
    return await session.get(AiApplicationVersion, versionId)


def _audienceMatches(audience: dict | None, identity: Identity) -> bool:
    if not isinstance(audience, dict):
        return False
    roles = set(audience.get("roles") or [])
    userIds = set(audience.get("userIds") or [])
    orgs = set(audience.get("organizations") or [])
    if identity.userId in userIds:
        return True
    return bool((identity.roles & roles) or (identity.organizations & orgs))


async def _loadGrants(session: AsyncSession, appId: int) -> list[AiApplicationGrant]:
    rows = (
        await session.execute(
            select(AiApplicationGrant).where(AiApplicationGrant.application_id == appId)
        )
    ).scalars().all()
    return list(rows)


def _grantMatches(grants: list[AiApplicationGrant], identity: Identity) -> bool:
    for grant in grants:
        if grant.permission != "READ":
            continue
        if grant.subject_type == "USER" and grant.subject_key == identity.userId:
            return True
        if grant.subject_type == "ROLE" and grant.subject_key in identity.roles:
            return True
        if grant.subject_type == "ORG" and grant.subject_key in identity.organizations:
            return True
    return False


def _policyCheck(
    manifest: dict[str, Any], identity: Identity
) -> tuple[bool, tuple[str, ...]]:
    policy = manifest.get("rolePolicy")
    if not isinstance(policy, dict):
        return False, ()
    allowed = {str(role) for role in (policy.get("allowedRoles") or []) if isinstance(role, str)}
    denied = {str(role) for role in (policy.get("deniedRoles") or []) if isinstance(role, str)}
    if identity.roles & denied:
        return False, ()
    effective = tuple(sorted(identity.roles & allowed))
    if not allowed or not effective:
        return False, ()
    return True, effective


def _authorizedOrganizations(app: AiApplication, identity: Identity) -> tuple[str, ...]:
    scope = identity.organizations
    if app.organization_scope:
        scope = frozenset(org for org in scope if org == app.organization_scope)
    return tuple(sorted(scope))


async def _assertResourcesAvailable(
    session: AsyncSession, app: AiApplication, version: AiApplicationVersion
) -> None:
    result = await validateManifest(session, app, version.manifest)
    if not result["valid"]:
        errors = [
            {"field": item["field"], "reason": item["reason"]}
            for item in result["errors"]
        ]
        raise ConflictError(
            "应用版本引用的资源当前不可用",
            details={"code": "VERSION_RESOURCES_UNAVAILABLE", "errors": errors},
        )


async def _resolveAuthorized(
    session: AsyncSession,
    app: AiApplication,
    version: AiApplicationVersion,
    hitType: str,
    identity: Identity,
    *,
    grants: list[AiApplicationGrant] | None = None,
) -> ResolvedApplication:
    # APP-02 目录批量预筛后传入已加载的授权行，避免逐卡重复查询；其他调用方保持原路径。
    if grants is None:
        grants = await _loadGrants(session, app.id)
    if not _grantMatches(grants, identity):
        raise PermissionDeniedError(MSG_APP_UNAVAILABLE, details={"code": "APPLICATION_NOT_AUTHORIZED"})
    ok, effectiveRoles = _policyCheck(version.manifest, identity)
    if not ok:
        raise PermissionDeniedError(MSG_APP_UNAVAILABLE, details={"code": "APPLICATION_NOT_AUTHORIZED"})
    orgs = _authorizedOrganizations(app, identity)
    if not orgs:
        raise PermissionDeniedError(MSG_APP_UNAVAILABLE, details={"code": "ORGANIZATION_OUT_OF_SCOPE"})
    await _assertResourcesAvailable(session, app, version)
    summary = manifestReferenceSummary(version.manifest)
    return ResolvedApplication(
        app=app,
        version=version,
        hitType=hitType,
        manifest=copy.deepcopy(version.manifest),
        manifestDigest=version.manifest_digest or manifestDigest(version.manifest),
        identity=identity,
        effectiveRoles=effectiveRoles,
        authorizedOrganizations=orgs,
        toolNames=tuple(summary["toolNames"]),
        citationSnapshotIds=tuple(summary["citationSnapshotIds"]),
        semanticReleaseVersion=summary["semanticReleaseVersion"],
        evaluationReportId=summary["evaluationReportId"],
    )


async def resolveApplication(
    session: AsyncSession,
    user: CurrentUser,
    appKey: str,
) -> ResolvedApplication:
    """入口统一解析：授权应用 + 命中版本（灰度受众优先，否则稳定活动版）。"""
    identity = await resolveIdentity(session, user)
    app = await _loadApp(session, appKey)
    if app is None:
        raise PermissionDeniedError(MSG_APP_UNAVAILABLE, details={"code": "APPLICATION_NOT_AUTHORIZED"})
    if app.status == "DISABLED":
        raise ConflictError("应用已停用", details={"code": "APP_DISABLED"})
    if app.status == "RETIRED":
        raise ConflictError("应用已退役", details={"code": "APP_RETIRED"})

    grayVersion = await _loadVersion(session, app.gray_version_id)
    if (
        grayVersion is not None
        and grayVersion.status == "GRAY"
        and _audienceMatches(app.gray_audience, identity)
    ):
        return await _resolveAuthorized(session, app, grayVersion, "GRAY", identity)

    activeVersion = await _loadVersion(session, app.active_version_id)
    if activeVersion is None or activeVersion.status not in ("PUBLISHED", "GRAY"):
        raise ConflictError("应用尚未发布可用版本", details={"code": "NO_ACTIVE_VERSION"})
    if activeVersion.status == "RETIRED":
        raise ConflictError("活动版本已退役", details={"code": "VERSION_RETIRED"})
    return await _resolveAuthorized(session, app, activeVersion, "STABLE", identity)


async def authorizePinnedVersion(
    session: AsyncSession,
    user: CurrentUser,
    appKey: str,
    version: AiApplicationVersion,
    *,
    requireActiveApp: bool = True,
) -> ResolvedApplication:
    """会话/运行恢复时重验当前权限与资源可用性（版本快照保持不变）。"""
    identity = await resolveIdentity(session, user)
    app = await _loadApp(session, appKey)
    if app is None or app.id != version.application_id:
        raise NotFoundError("资源不存在或无权访问")
    if requireActiveApp:
        if app.status == "DISABLED":
            raise ConflictError("应用已停用", details={"code": "APP_DISABLED"})
        if app.status == "RETIRED":
            raise ConflictError("应用已退役", details={"code": "APP_RETIRED"})
    if version.status == "RETIRED":
        raise ConflictError("版本已退役", details={"code": "VERSION_RETIRED"})
    hitType = "GRAY" if version.status == "GRAY" else "STABLE"
    return await _resolveAuthorized(session, app, version, hitType, identity)


async def assertApplicationAuthorized(
    session: AsyncSession,
    user: CurrentUser,
    appKey: str,
    version: AiApplicationVersion,
) -> tuple[Identity, AiApplication]:
    """**现行应用授权**重验（分析面 / 历史链接读取用；不重新执行应用）。

    判据与 ``resolveApplication`` / ``authorizePinnedVersion`` 的**授权段**一致：

    - 应用存在且未停用 / 未退役（停用/退役 ⇒ 409，与解析入口一致）；
    - 版本归属该应用且未退役；
    - 现行 DB 身份（角色）命中至少一条 READ 授权行；
    - 清单 ``rolePolicy`` 允许当前身份（无 ``rolePolicy`` ⇒ fail-closed 拒绝）。

    ⚠️ 不重跑 ``_assertResourcesAvailable``（不重新执行应用，只重鉴权）；组织范围
    仍由数据权限层在取数时叠加。撤授权后调用 ⇒ 403 ``APPLICATION_NOT_AUTHORIZED``。
    """
    identity = await resolveIdentity(session, user)
    app = await _loadApp(session, appKey)
    if app is None:
        raise PermissionDeniedError(
            MSG_APP_UNAVAILABLE, details={"code": "APPLICATION_NOT_AUTHORIZED"}
        )
    if app.status == "DISABLED":
        raise ConflictError("应用已停用", details={"code": "APP_DISABLED"})
    if app.status == "RETIRED":
        raise ConflictError("应用已退役", details={"code": "APP_RETIRED"})
    if version.application_id != app.id:
        raise NotFoundError(MSG_APP_UNAVAILABLE)
    if version.status == "RETIRED":
        raise ConflictError("版本已退役", details={"code": "VERSION_RETIRED"})
    grants = await _loadGrants(session, app.id)
    if not _grantMatches(grants, identity):
        raise PermissionDeniedError(
            MSG_APP_UNAVAILABLE, details={"code": "APPLICATION_NOT_AUTHORIZED"}
        )
    manifest = version.manifest if isinstance(version.manifest, dict) else {}
    ok, _effectiveRoles = _policyCheck(manifest, identity)
    if not ok:
        raise PermissionDeniedError(
            MSG_APP_UNAVAILABLE, details={"code": "APPLICATION_NOT_AUTHORIZED"}
        )
    return identity, app


def buildCacheKey(
    resolved: ResolvedApplication,
    filters: dict[str, Any],
    parameters: dict[str, Any],
) -> str:
    """结果缓存键：组织范围 + 应用 + 版本 + 摘要 + 有效权限角色 + 过滤/参数。"""
    import hashlib
    import json

    payload = {
        "organizations": list(resolved.authorizedOrganizations),
        "appKey": resolved.app.app_key,
        "versionId": resolved.version.id,
        "versionNo": resolved.version.version_no,
        "digest": resolved.manifestDigest,
        "roles": list(resolved.effectiveRoles),
        "principal": resolved.identity.userId,
        "filters": filters,
        "parameters": parameters,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
