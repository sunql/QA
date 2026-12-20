"""P1-08 应用状态流转（灰度/发布/停用/恢复/退役/回退；由 AiApplicationService 混入）。

所有切换使用行锁 + expectedRevision 原子切换，写审计并重验资源；失败不切流。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.ai_application_models import AiApplication, AiApplicationVersion
from app.domain.ai_application_schemas import (
    AiApplicationDisableRequest,
    AiApplicationExpectedRevision,
    AiApplicationGrayRequest,
    AiApplicationRetireRequest,
    AiApplicationRollbackRequest,
    AiApplicationVersionRetire,
    ApplicationRead,
)
from app.domain.exceptions import ConflictError, ValidationError
from app.services.ai_application_manifest import validateManifest
from app.services.ai_application_resolution import requireApplicationAdmin
from app.services.ai_application_runtime import invalidateApplicationCache
from app.services.ai_application_state import _appState, _assertRevision, _versionState


class AiApplicationTransitionMixin:
    """混入 AiApplicationService：复用 _lockApp/_loadVersion/_audit/_toRead。"""

    async def grayVersion(
        self,
        session: AsyncSession,
        appKey: str,
        versionNo: int,
        dto: AiApplicationGrayRequest,
        actor: CurrentUser,
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        _assertRevision(app, dto.expected_revision)
        if app.status != "ACTIVE":
            raise ConflictError("应用当前不可灰度", details={"code": "APP_NOT_ACTIVE"})
        version = await self._loadVersion(session, app.id, versionNo, lock=True)
        if version.status != "VALIDATED" or version.validation_status != "VALID" or (
            version.validated_digest != version.manifest_digest
        ):
            raise ConflictError(
                "只有校验通过且摘要匹配的版本可以灰度",
                details={"code": "VERSION_NOT_VALIDATED"},
            )
        result = await validateManifest(session, app, version.manifest)
        if not result["valid"]:
            raise ValidationError("清单校验未通过", details={"errors": result["errors"]})
        audience = dto.audience
        normalized = {
            "roles": sorted(set(audience.roles)),
            "userIds": sorted(set(audience.user_ids)),
            "organizations": sorted(set(audience.organizations)),
        }
        if not any(normalized.values()):
            raise ValidationError("灰度受众不能为空", details={"field": "audience"})
        before = _appState(app)
        versionBefore = _versionState(version)
        version.status = "GRAY"
        version.updated_time = datetime.now(UTC)
        app.gray_version_id = version.id
        app.gray_audience = normalized
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session,
            app,
            actor,
            action="gray",
            before=before,
            after=_appState(app),
            extra={"versionNo": version.version_no, "versionBefore": versionBefore},
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    async def withdrawGray(
        self,
        session: AsyncSession,
        appKey: str,
        dto: AiApplicationExpectedRevision,
        actor: CurrentUser,
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        _assertRevision(app, dto.expected_revision)
        if app.gray_version_id is None:
            raise ConflictError("当前没有灰度版本", details={"code": "NO_GRAY_VERSION"})
        gray = await session.get(AiApplicationVersion, app.gray_version_id)
        before = _appState(app)
        if gray is not None and gray.status == "GRAY":
            gray.status = "VALIDATED"
            gray.updated_time = datetime.now(UTC)
        app.gray_version_id = None
        app.gray_audience = None
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session,
            app,
            actor,
            action="gray_withdrawn",
            before=before,
            after=_appState(app),
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    async def publishVersion(
        self,
        session: AsyncSession,
        appKey: str,
        versionNo: int,
        dto: AiApplicationExpectedRevision,
        actor: CurrentUser,
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        _assertRevision(app, dto.expected_revision)
        if app.status != "ACTIVE":
            raise ConflictError("应用当前状态不可发布", details={"code": "APP_NOT_ACTIVE"})
        version = await self._loadVersion(session, app.id, versionNo, lock=True)
        if version.status not in ("VALIDATED", "GRAY"):
            raise ConflictError(
                "只有校验通过的草稿/灰度版本可以发布",
                details={"code": "VERSION_NOT_VALIDATED", "status": version.status},
            )
        if version.validation_status != "VALID" or version.validated_digest != version.manifest_digest:
            raise ConflictError(
                "版本校验已失效，请重新校验后再发布",
                details={"code": "VERSION_NOT_VALIDATED"},
            )
        result = await validateManifest(session, app, version.manifest)
        if not result["valid"]:
            raise ValidationError("清单校验未通过", details={"errors": result["errors"]})
        before = _appState(app)
        if app.gray_version_id == version.id:
            app.gray_version_id = None
            app.gray_audience = None
        version.status = "PUBLISHED"
        version.published_by = actor.userId
        version.published_time = datetime.now(UTC)
        version.updated_time = datetime.now(UTC)
        app.active_version_id = version.id
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session,
            app,
            actor,
            action="published",
            before=before,
            after=_appState(app),
            extra={"versionNo": version.version_no, "manifestDigest": version.manifest_digest},
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    async def disableApplication(
        self,
        session: AsyncSession,
        appKey: str,
        dto: AiApplicationDisableRequest,
        actor: CurrentUser,
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        _assertRevision(app, dto.expected_revision)
        if app.status != "ACTIVE":
            raise ConflictError("应用当前不是启用状态", details={"code": "APP_NOT_ACTIVE"})
        before = _appState(app)
        app.status = "DISABLED"
        app.disabled_reason = dto.reason
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session, app, actor, action="disabled", before=before, after=_appState(app)
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    async def enableApplication(
        self,
        session: AsyncSession,
        appKey: str,
        dto: AiApplicationExpectedRevision,
        actor: CurrentUser,
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        _assertRevision(app, dto.expected_revision)
        if app.status != "DISABLED":
            raise ConflictError("只有停用状态的应用可以恢复", details={"code": "APP_NOT_DISABLED"})
        if app.active_version_id is not None:
            active = await session.get(AiApplicationVersion, app.active_version_id)
            if active is not None and active.status != "RETIRED":
                result = await validateManifest(session, app, active.manifest)
                if not result["valid"]:
                    raise ConflictError(
                        "当前活动版本资源不可用，无法恢复",
                        details={"code": "VERSION_RESOURCES_UNAVAILABLE", "errors": result["errors"]},
                    )
        before = _appState(app)
        app.status = "ACTIVE"
        app.disabled_reason = None
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session, app, actor, action="enabled", before=before, after=_appState(app)
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    async def retireApplication(
        self,
        session: AsyncSession,
        appKey: str,
        dto: AiApplicationRetireRequest,
        actor: CurrentUser,
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        _assertRevision(app, dto.expected_revision)
        if app.status == "RETIRED":
            raise ConflictError("应用已退役", details={"code": "APP_RETIRED"})
        before = _appState(app)
        app.status = "RETIRED"
        app.retired_reason = dto.reason
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session, app, actor, action="retired", before=before, after=_appState(app)
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    async def retireVersion(
        self,
        session: AsyncSession,
        appKey: str,
        versionNo: int,
        dto: AiApplicationVersionRetire,
        actor: CurrentUser,
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        _assertRevision(app, dto.expected_revision)
        version = await self._loadVersion(session, app.id, versionNo, lock=True)
        if app.active_version_id == version.id:
            raise ConflictError("不能退役当前活动版本，请先回退或停用应用", details={"code": "VERSION_IS_ACTIVE"})
        before = _appState(app)
        versionBefore = _versionState(version)
        if app.gray_version_id == version.id:
            app.gray_version_id = None
            app.gray_audience = None
        version.status = "RETIRED"
        version.retired_by = actor.userId
        version.retired_time = datetime.now(UTC)
        version.updated_time = datetime.now(UTC)
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session,
            app,
            actor,
            action="version_retired",
            before=before,
            after=_appState(app),
            extra={"versionNo": versionNo, "versionBefore": versionBefore, "reason": dto.reason},
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    async def rollbackApplication(
        self,
        session: AsyncSession,
        appKey: str,
        dto: AiApplicationRollbackRequest,
        actor: CurrentUser,
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        _assertRevision(app, dto.expected_revision)
        if app.status != "ACTIVE":
            raise ConflictError("应用当前状态不可回退", details={"code": "APP_NOT_ACTIVE"})
        target = (
            await session.execute(
                select(AiApplicationVersion).where(
                    AiApplicationVersion.application_id == app.id,
                    AiApplicationVersion.version_no == dto.target_version_no,
                )
            )
        ).scalars().first()
        targetErrors: list[dict[str, Any]] = []
        targetValid = False
        if target is None:
            targetErrors = [{"field": "targetVersionNo", "reason": "ROLLBACK_TARGET_NOT_FOUND"}]
        elif target.status != "PUBLISHED":
            targetErrors = [{"field": "targetVersionNo", "reason": "ROLLBACK_TARGET_INVALID", "status": target.status}]
        else:
            result = await validateManifest(session, app, target.manifest)
            targetValid = result["valid"]
            if not targetValid:
                targetErrors = result["errors"]
        if not targetValid:
            await self._handleInvalidRollback(session, app, actor, targetErrors)
            # _handleInvalidRollback 总是抛异常（保持当前安全版或停用）
        before = _appState(app)
        app.active_version_id = target.id
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session,
            app,
            actor,
            action="rolled_back",
            before=before,
            after=_appState(app),
            extra={"targetVersionNo": target.version_no, "targetDigest": target.manifest_digest},
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    async def _handleInvalidRollback(
        self,
        session: AsyncSession,
        app: AiApplication,
        actor: CurrentUser,
        targetErrors: list[dict[str, Any]],
    ) -> None:
        """回退目标失效：当前安全版仍有效则保持当前版本，否则停用应用。"""
        current = (
            await session.get(AiApplicationVersion, app.active_version_id)
            if app.active_version_id is not None
            else None
        )
        currentVersionNo = current.version_no if current is not None else None
        currentValid = False
        if current is not None and current.status != "RETIRED":
            currentResult = await validateManifest(session, app, current.manifest)
            currentValid = bool(currentResult["valid"])
        if currentValid:
            await session.rollback()
            raise ConflictError(
                "回退目标版本已失效，保持当前安全版本",
                details={
                    "code": "ROLLBACK_TARGET_INVALID",
                    "currentVersionNo": currentVersionNo,
                    "errors": targetErrors,
                },
            )
        before = _appState(app)
        app.status = "DISABLED"
        app.disabled_reason = "ROLLBACK_TARGET_AND_CURRENT_INVALID"
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session,
            app,
            actor,
            action="rollback_disabled",
            before=before,
            after=_appState(app),
            extra={"errors": targetErrors},
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        raise ConflictError(
            "回退目标与当前版本均失效，应用已停用",
            details={
                "code": "ROLLBACK_DISABLED",
                "currentVersionNo": currentVersionNo,
                "errors": targetErrors,
            },
        )

    # ------------------------------------------------------------------
    # 历史 / 差异 / 预览
    # ------------------------------------------------------------------
