"""APP-02 · 普通用户的已发布应用目录（R6）。

只列当前身份**实际可解析**的已发布应用（授权 ∩ 角色策略 ∩ 组织范围 ∩ 资源可用），
最小返回 appKey / appName / versionNo / 可公开说明（应用描述）。

查询效率：
- 身份只解析**一次**（``resolveIdentity``：users / user_roles / user_organizations）；
- 应用、灰度/稳定版本、授权行全部**批量**预筛（O(1) 查询），不逐卡重复加载身份；
- 通过预筛的候选复用 ``ai_application_resolution`` 的同一裁决（``_resolveAuthorized``
  ⇒ 授权 / 策略 / 组织 / 资源可用性与 resolve 完全一致），单应用领域异常隔离跳过；
  系统错误向上抛出（由 API 层显式报错，前端提示重试）。
- 分页与 total 只基于**获准结果**，未授权应用不进入计数。

不另建存储、不修改管理面权限、不暴露其他应用数量 / 完整清单 / 提示词 / 凭据 / 授权名单。
"""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationGrant,
    AiApplicationRun,
    AiApplicationSession,
    AiApplicationVersion,
)
from app.domain.ai_application_schemas import (
    MyAiApplicationItem,
    MyAiApplicationListRead,
    RunIndexItem,
    RunIndexRead,
    SessionIndexItem,
    SessionIndexRead,
)
from app.domain.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from app.services.ai_application_resolution import (
    Identity,
    ResolvedApplication,
    _audienceMatches,
    _authorizedOrganizations,
    _grantMatches,
    _policyCheck,
    _resolveAuthorized,
    authorizePinnedVersion,
    resolveApplication,
    resolveIdentity,
)
from app.services.ai_application_runtime import _loadSessionOwned

DEFAULT_LIMIT = 20
MAX_LIMIT = 100


async def _loadActiveApps(session: AsyncSession) -> list[AiApplication]:
    rows = (
        await session.execute(
            select(AiApplication)
            .where(AiApplication.status == "ACTIVE")
            .order_by(AiApplication.app_key.asc())
        )
    ).scalars().all()
    return list(rows)


async def _loadVersionsBatch(
    session: AsyncSession, apps: list[AiApplication]
) -> dict[int, AiApplicationVersion]:
    versionIds = {
        versionId
        for app in apps
        for versionId in (app.gray_version_id, app.active_version_id)
        if versionId is not None
    }
    if not versionIds:
        return {}
    rows = (
        await session.execute(
            select(AiApplicationVersion).where(AiApplicationVersion.id.in_(versionIds))
        )
    ).scalars().all()
    return {row.id: row for row in rows}


async def _loadGrantsBatch(
    session: AsyncSession, apps: list[AiApplication]
) -> dict[int, list[AiApplicationGrant]]:
    appIds = [app.id for app in apps]
    if not appIds:
        return {}
    rows = (
        await session.execute(
            select(AiApplicationGrant).where(
                AiApplicationGrant.application_id.in_(appIds)
            )
        )
    ).scalars().all()
    grouped: dict[int, list[AiApplicationGrant]] = defaultdict(list)
    for row in rows:
        grouped[row.application_id].append(row)
    return dict(grouped)


def _pickVersion(
    app: AiApplication,
    versions: dict[int, AiApplicationVersion],
    identity: Identity,
) -> tuple[AiApplicationVersion, str] | None:
    """与 ``resolveApplication`` 相同的版本命中规则（灰度受众优先，否则稳定版）。"""
    grayVersion = versions.get(app.gray_version_id) if app.gray_version_id else None
    if (
        grayVersion is not None
        and grayVersion.status == "GRAY"
        and _audienceMatches(app.gray_audience, identity)
    ):
        return grayVersion, "GRAY"
    activeVersion = versions.get(app.active_version_id) if app.active_version_id else None
    if activeVersion is None or activeVersion.status not in ("PUBLISHED", "GRAY"):
        return None
    return activeVersion, "STABLE"


def _prefilterApp(
    app: AiApplication,
    version: AiApplicationVersion,
    grants: list[AiApplicationGrant],
    identity: Identity,
) -> bool:
    """与解析裁决一致的纯内存预筛（不查库）。"""
    if not _grantMatches(grants, identity):
        return False
    ok, _ = _policyCheck(version.manifest, identity)
    if not ok:
        return False
    return bool(_authorizedOrganizations(app, identity))


def _toItem(resolved: ResolvedApplication) -> MyAiApplicationItem:
    return MyAiApplicationItem(
        app_key=resolved.app.app_key,
        app_name=resolved.app.name,
        version_no=resolved.version.version_no,
        description=resolved.app.description,
    )


async def _resolveAuthorizedApps(
    session: AsyncSession, identity: Identity
) -> list[ResolvedApplication]:
    """预筛 + 逐应用复用同一解析裁决（单应用领域异常隔离）。"""
    apps = await _loadActiveApps(session)
    if not apps:
        return []
    versions = await _loadVersionsBatch(session, apps)
    grantsByApp = await _loadGrantsBatch(session, apps)

    authorized: list[ResolvedApplication] = []
    for app in apps:
        picked = _pickVersion(app, versions, identity)
        if picked is None:
            continue
        version, hitType = picked
        grants = grantsByApp.get(app.id, [])
        if not _prefilterApp(app, version, grants, identity):
            continue
        try:
            resolved = await _resolveAuthorized(
                session, app, version, hitType, identity, grants=grants
            )
        except (PermissionDeniedError, ConflictError, NotFoundError):
            # 单应用领域异常隔离：该应用不进入目录，其余应用照常返回。
            continue
        authorized.append(resolved)
    return authorized


async def listMyApplications(
    session: AsyncSession,
    user: CurrentUser,
    *,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> MyAiApplicationListRead:
    identity = await resolveIdentity(session, user)
    items = [_toItem(resolved) for resolved in await _resolveAuthorizedApps(session, identity)]
    total = len(items)
    page = items[offset : offset + limit]
    return MyAiApplicationListRead(
        items=page, total=total, limit=limit, offset=offset
    )


def _sessionToIndex(row: AiApplicationSession) -> SessionIndexItem:
    created = row.created_time.isoformat() if row.created_time else ""
    return SessionIndexItem(
        session_id=row.session_id,
        app_key=row.app_key,
        version_no=row.version_no,
        hit_type=row.hit_type,
        status=row.status,
        created_time=created,
    )


def _runToIndex(row: AiApplicationRun) -> RunIndexItem:
    return RunIndexItem(
        run_id=row.run_id,
        execution_id=row.execution_id,
        version_no=row.version_no,
        status=row.status,
        created_time=row.created_time.isoformat() if row.created_time else "",
        finished_time=row.finished_time.isoformat() if row.finished_time else None,
    )


async def listSessionsForIdentity(
    session: AsyncSession,
    user: CurrentUser,
    appKey: str,
    *,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> SessionIndexRead:
    """本人 + 当前应用范围内的会话分页索引（仅必要标识与时间）。

    先走 ``resolveApplication`` 重验当前权限/应用状态/资源可用性（撤权/停用即拒绝），
    再按 ``principal = 当前 DB 身份`` 收窄，绝不跨用户或跨应用。
    """
    resolved = await resolveApplication(session, user, appKey)
    owner = resolved.identity.userId
    conditions = (
        AiApplicationSession.app_key == appKey,
        AiApplicationSession.principal == owner,
    )
    totalCount = (
        await session.execute(
            select(func.count()).select_from(AiApplicationSession).where(*conditions)
        )
    ).scalar_one()
    rows = (
        await session.execute(
            select(AiApplicationSession)
            .where(*conditions)
            .order_by(
                AiApplicationSession.created_time.desc(),
                AiApplicationSession.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return SessionIndexRead(
        items=[_sessionToIndex(row) for row in rows],
        total=int(totalCount),
        limit=limit,
        offset=offset,
    )


async def listRunsForOwnerSession(
    session: AsyncSession,
    user: CurrentUser,
    appKey: str,
    sessionId: str,
    *,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> RunIndexRead:
    """本人会话内的运行分页索引（重验会话归属、应用/版本权限与资源）。

    仅返回必要标识与时间；问题原文由 ``GET /runs/{runId}``（RunRead.question）返回，
    旧运行缺问题文本时为空（前端明确提示、不伪造）。
    """
    row = await _loadSessionOwned(session, user, appKey, sessionId)
    version = await session.get(AiApplicationVersion, row.version_id)
    if version is None:
        raise NotFoundError("资源不存在或无权访问")
    await authorizePinnedVersion(session, user, appKey, version)
    conditions = (
        AiApplicationRun.session_id == sessionId,
        AiApplicationRun.app_key == appKey,
        AiApplicationRun.principal == row.principal,
    )
    totalCount = (
        await session.execute(
            select(func.count()).select_from(AiApplicationRun).where(*conditions)
        )
    ).scalar_one()
    runs = (
        await session.execute(
            select(AiApplicationRun)
            .where(*conditions)
            .order_by(
                AiApplicationRun.created_time.asc(),
                AiApplicationRun.id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return RunIndexRead(
        items=[_runToIndex(run) for run in runs],
        total=int(totalCount),
        limit=limit,
        offset=offset,
    )
