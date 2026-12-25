"""P1-08 · AI 应用管理服务（应用清单、版本冻结、状态流转、授权、审计、差异）。

状态机（版本）：DRAFT → VALIDATED → GRAY → PUBLISHED；任一阶段可 RETIRED。
应用头状态：ACTIVE → DISABLED → ACTIVE（恢复）/ RETIRED。

并发切换：所有指针/状态迁移使用行锁 + ``expectedRevision`` 乐观锁；冲突返回 409
（``details.code = REVISION_CONFLICT``，附 ``currentRevision``）。发布/灰度/回退/
恢复都在服务端重新校验清单引用资源与当前身份权限；失败不切流。
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationGrant,
    AiApplicationVersion,
)
from app.domain.ai_application_schemas import (
    AiApplicationCreate,
    AiApplicationGrantCreate,
    AiApplicationUpdate,
    AiApplicationVersionCreate,
    AiApplicationVersionUpdate,
    ApplicationRead,
    ApplicationSummaryRead,
    AuditEntryRead,
    DiffChangeRead,
    GrantRead,
    ValidationResultRead,
    VersionDiffRead,
    VersionRead,
)
from app.domain.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from app.domain.models import AuditOutbox, Organization
from app.services.ai_application_manifest import (
    candidateDigest,
    diffManifests,
    manifestDigest,
    validateManifest,
)
from app.services.ai_application_resolution import (
    requireApplicationAdmin,
)
from app.services.ai_application_runtime import invalidateApplicationCache
from app.services.ai_application_state import (
    _appState,
    _iso,
    _versionState,
)
from app.services.ai_application_transition_service import AiApplicationTransitionMixin
from app.services.outbox_service import OutboxService


def _versionToRead(row: AiApplicationVersion) -> VersionRead:
    return VersionRead(
        id=row.id,
        version_no=row.version_no,
        parent_version_id=row.parent_version_id,
        status=row.status,
        manifest=copy.deepcopy(row.manifest or {}),
        manifest_digest=row.manifest_digest,
        validation_status=row.validation_status,
        validated_digest=row.validated_digest,
        validation_result=copy.deepcopy(row.validation_result),
        change_reason=row.change_reason,
        created_by=row.created_by,
        created_time=_iso(row.created_time) or "",
        published_by=row.published_by,
        published_time=_iso(row.published_time),
        retired_by=row.retired_by,
        retired_time=_iso(row.retired_time),
        revision=row.revision,
    )


def _grantToRead(row: AiApplicationGrant) -> GrantRead:
    return GrantRead(
        id=row.id,
        subject_type=row.subject_type,
        subject_key=row.subject_key,
        permission=row.permission,
        created_by=row.created_by,
        created_time=_iso(row.created_time) or "",
    )


class AiApplicationService(AiApplicationTransitionMixin):
    """应用管理写/读服务（全部管理端点要求 DB 级 admin）。"""

    def __init__(self, *, outbox: OutboxService | None = None) -> None:
        self._outbox = outbox or OutboxService()

    async def _audit(
        self,
        session: AsyncSession,
        app: AiApplication,
        actor: CurrentUser,
        *,
        action: str,
        before: dict[str, Any] | None,
        after: dict[str, Any] | None,
        eventAction: str = "updated",
        extra: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "action": action,
            "before": before,
            "after": after,
            **(extra or {}),
        }
        await self._outbox.enqueue(
            session,
            event_type=f"ai_application_{eventAction}",
            entity_type="ai_application",
            entity_id=app.id,
            actor=actor.userId,
            actor_departments=tuple(actor.departments or []),
            payload=payload,
        )

    async def _lockApp(self, session: AsyncSession, appKey: str) -> AiApplication:
        app = (
            await session.execute(
                select(AiApplication)
                .where(AiApplication.app_key == appKey)
                .with_for_update()
            )
        ).scalars().first()
        if app is None:
            raise NotFoundError("应用不存在")
        return app

    async def _loadVersion(
        self, session: AsyncSession, appId: int, versionNo: int, *, lock: bool = False
    ) -> AiApplicationVersion:
        stmt = select(AiApplicationVersion).where(
            AiApplicationVersion.application_id == appId,
            AiApplicationVersion.version_no == versionNo,
        )
        if lock:
            stmt = stmt.with_for_update()
        row = (await session.execute(stmt)).scalars().first()
        if row is None:
            raise NotFoundError("版本不存在")
        return row

    async def _versions(self, session: AsyncSession, appId: int) -> list[AiApplicationVersion]:
        rows = (
            await session.execute(
                select(AiApplicationVersion)
                .where(AiApplicationVersion.application_id == appId)
                .order_by(AiApplicationVersion.version_no)
            )
        ).scalars().all()
        return list(rows)

    async def _grants(self, session: AsyncSession, appId: int) -> list[AiApplicationGrant]:
        rows = (
            await session.execute(
                select(AiApplicationGrant)
                .where(AiApplicationGrant.application_id == appId)
                .order_by(AiApplicationGrant.id)
            )
        ).scalars().all()
        return list(rows)

    async def _toSummary(
        self, session: AsyncSession, app: AiApplication
    ) -> ApplicationSummaryRead:
        versions = await self._versions(session, app.id)
        byId = {row.id: row for row in versions}
        active = byId.get(app.active_version_id)
        gray = byId.get(app.gray_version_id)
        latest = versions[-1] if versions else None
        return ApplicationSummaryRead(
            app_key=app.app_key,
            name=app.name,
            description=app.description,
            organization_scope=app.organization_scope,
            owner=app.owner,
            status=app.status,
            disabled_reason=app.disabled_reason,
            retired_reason=app.retired_reason,
            revision=app.revision,
            active_version_no=active.version_no if active else None,
            gray_version_no=gray.version_no if gray else None,
            gray_audience=copy.deepcopy(app.gray_audience),
            latest_version_no=latest.version_no if latest else None,
            latest_validation_status=latest.validation_status if latest else None,
            created_time=_iso(app.created_time) or "",
            updated_time=_iso(app.updated_time),
        )

    async def _toRead(
        self, session: AsyncSession, app: AiApplication
    ) -> ApplicationRead:
        versions = await self._versions(session, app.id)
        grants = await self._grants(session, app.id)
        summary = await self._toSummary(session, app)
        return ApplicationRead(
            **summary.model_dump(),
            versions=[_versionToRead(row) for row in versions],
            grants=[_grantToRead(row) for row in grants],
        )

    # ------------------------------------------------------------------
    # 应用 / 授权
    # ------------------------------------------------------------------

    async def createApplication(
        self, session: AsyncSession, dto: AiApplicationCreate, actor: CurrentUser
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        if dto.organization_scope is not None:
            org = (
                await session.execute(
                    select(Organization).where(Organization.code == dto.organization_scope)
                )
            ).scalars().first()
            if org is None:
                raise ValidationError(
                    f"组织 {dto.organization_scope} 不存在",
                    details={"field": "organizationScope"},
                )
        app = AiApplication(
            app_key=dto.app_key,
            name=dto.name,
            description=dto.description,
            organization_scope=dto.organization_scope,
            owner=dto.owner,
            status="ACTIVE",
            revision=1,
            created_by=actor.userId,
            created_time=datetime.now(UTC),
        )
        session.add(app)
        try:
            await session.flush()
        except IntegrityError as exc:
            await session.rollback()
            raise ConflictError("应用稳定键已存在", details={"code": "APP_KEY_EXISTS"}) from exc
        await self._audit(
            session,
            app,
            actor,
            action="created",
            before=None,
            after=_appState(app),
            eventAction="created",
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    async def listApplications(
        self, session: AsyncSession, actor: CurrentUser
    ) -> list[ApplicationSummaryRead]:
        await requireApplicationAdmin(session, actor)
        apps = (
            await session.execute(select(AiApplication).order_by(AiApplication.app_key))
        ).scalars().all()
        return [await self._toSummary(session, app) for app in apps]

    async def updateApplication(
        self, session: AsyncSession, appKey: str, dto: AiApplicationUpdate, actor: CurrentUser
    ) -> ApplicationRead:
        """更新应用元信息（负责人 / 组织范围 / 名称 / 描述）。

        - **校验口径与创建一致**：组织必须已登记（不存在 ⇒ 422）。
        - **字段语义**：**未提供**的字段保持原值；**显式传 null** ⇒ 清空该字段
          （用 ``model_fields_set`` 区分「没传」与「传了 null」—— 否则 null 会被
          静默忽略 ⇒ 前端「清空」按钮假成功）。
        - **不静默打断在跑的应用**：改组织范围会让已生效版本的清单与应用不一致
          （``ORG_SCOPE_MISMATCH`` ⇒ 每次解析都 409）⇒ 这种情形**直接 409 拦住**，
          而不是让线上只读应用当场失效。
        - 修订号递增 + 审计留痕（与其它管理动作同一口径）；**无变化不写库**。
        """
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        if dto.expected_revision is not None and app.revision != dto.expected_revision:
            raise ConflictError(
                "修订号冲突，请刷新后重试",
                details={
                    "code": "REVISION_CONFLICT",
                    "currentRevision": app.revision,
                    "expectedRevision": dto.expected_revision,
                },
            )
        provided = set(dto.model_fields_set)
        if "organization_scope" in provided and dto.organization_scope is not None:
            org = (
                await session.execute(
                    select(Organization).where(Organization.code == dto.organization_scope)
                )
            ).scalars().first()
            if org is None:
                raise ValidationError(
                    f"组织 {dto.organization_scope} 不存在",
                    details={"field": "organizationScope"},
                )
        await self._assertOrgScopeChangeIsSafe(session, app, dto, provided)
        before = _appState(app)
        if not self._applyMetadataUpdate(app, dto, provided):
            return await self._toRead(session, app)
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session, app, actor, action="updated", before=before, after=_appState(app)
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    @staticmethod
    def _applyMetadataUpdate(
        app: AiApplication, dto: AiApplicationUpdate, provided: set[str]
    ) -> bool:
        """把请求里**提供过的**字段写到应用行上（显式 null ⇒ 清空）。

        返回「是否真的发生了变化」⇒ 无变化时不写库、不写审计、不递增修订号。
        """
        changed = False
        for field in ("name", "description", "owner", "organization_scope"):
            if field not in provided:
                continue
            value = getattr(dto, field)
            if getattr(app, field) == value:
                continue
            setattr(app, field, value)
            changed = True
        return changed

    async def _assertOrgScopeChangeIsSafe(
        self,
        session: AsyncSession,
        app: AiApplication,
        dto: AiApplicationUpdate,
        provided: set[str],
    ) -> None:
        """改组织范围**不得静默打断已生效版本**。

        清单里的 ``organizationScope`` 是**建清单时**从应用推导的 ⇒ 改应用的组织范围
        会让既有版本的清单与应用不一致（``ORG_SCOPE_MISMATCH``）⇒ 每次解析都 409
        ⇒ 线上只读应用当场不可用。

        ⇒ 命中这种情形时**直接 409 拦住**并说明原因（宁可显式拒绝，也不静默打断）。
        """
        if "organization_scope" not in provided:
            return
        newScope = dto.organization_scope
        if newScope == app.organization_scope:
            return
        for versionId in (app.active_version_id, app.gray_version_id):
            if versionId is None:
                continue
            version = await session.get(AiApplicationVersion, versionId)
            if version is None:
                continue
            declared = (version.manifest or {}).get("organizationScope")
            if declared is not None and declared != newScope:
                raise ConflictError(
                    "改组织范围会使当前生效版本失效（清单 organizationScope 与应用不一致）",
                    details={
                        "code": "ACTIVE_VERSION_ORG_SCOPE_MISMATCH",
                        "versionNo": version.version_no,
                    },
                )

    async def getApplication(
        self, session: AsyncSession, appKey: str, actor: CurrentUser
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        app = (
            await session.execute(select(AiApplication).where(AiApplication.app_key == appKey))
        ).scalars().first()
        if app is None:
            raise NotFoundError("应用不存在")
        return await self._toRead(session, app)

    async def addGrant(
        self,
        session: AsyncSession,
        appKey: str,
        dto: AiApplicationGrantCreate,
        actor: CurrentUser,
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        before = _appState(app)
        grant = AiApplicationGrant(
            application_id=app.id,
            subject_type=dto.subject_type,
            subject_key=dto.subject_key.strip(),
            permission=dto.permission,
            created_by=actor.userId,
            created_time=datetime.now(UTC),
        )
        session.add(grant)
        try:
            await session.flush()
        except IntegrityError as exc:
            await session.rollback()
            raise ConflictError("该主体已存在应用授权", details={"code": "GRANT_EXISTS"}) from exc
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await self._audit(
            session,
            app,
            actor,
            action="grant_added",
            before=before,
            after=_appState(app),
            extra={"grant": _grantToRead(grant).model_dump()},
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    async def removeGrant(
        self,
        session: AsyncSession,
        appKey: str,
        grantId: int,
        actor: CurrentUser,
    ) -> ApplicationRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        before = _appState(app)
        grant = (
            await session.execute(
                select(AiApplicationGrant).where(
                    AiApplicationGrant.id == grantId,
                    AiApplicationGrant.application_id == app.id,
                )
            )
        ).scalars().first()
        if grant is None:
            raise NotFoundError("授权不存在")
        grantSnapshot = _grantToRead(grant).model_dump()
        await session.delete(grant)
        await session.flush()
        app.revision += 1
        app.updated_by = actor.userId
        app.updated_time = datetime.now(UTC)
        await self._audit(
            session,
            app,
            actor,
            action="grant_removed",
            before=before,
            after=_appState(app),
            extra={"grant": grantSnapshot},
        )
        await session.commit()
        invalidateApplicationCache(app.app_key)
        return await self._toRead(session, app)

    # ------------------------------------------------------------------
    # 版本草稿 / 编辑 / 校验
    # ------------------------------------------------------------------

    async def createVersion(
        self,
        session: AsyncSession,
        appKey: str,
        dto: AiApplicationVersionCreate,
        actor: CurrentUser,
    ) -> VersionRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        source: AiApplicationVersion | None = None
        if dto.source_version_id is not None:
            source = await session.get(AiApplicationVersion, dto.source_version_id)
            if source is None or source.application_id != app.id:
                raise NotFoundError("源版本不存在")
        if dto.manifest is not None:
            manifest = copy.deepcopy(dto.manifest)
        elif source is not None:
            manifest = copy.deepcopy(source.manifest or {})
        else:
            raise ValidationError("必须提供 manifest 或 sourceVersionId", details={"field": "manifest"})
        currentMax = (
            await session.execute(
                select(func.coalesce(func.max(AiApplicationVersion.version_no), 0)).where(
                    AiApplicationVersion.application_id == app.id
                )
            )
        ).scalar_one()
        version = AiApplicationVersion(
            application_id=app.id,
            version_no=int(currentMax) + 1,
            parent_version_id=source.id if source is not None else app.active_version_id,
            status="DRAFT",
            manifest=manifest,
            manifest_digest=manifestDigest(manifest),
            validation_status="UNVALIDATED",
            change_reason=dto.change_reason,
            created_by=actor.userId,
            revision=1,
            created_time=datetime.now(UTC),
        )
        session.add(version)
        await session.flush()
        await self._audit(
            session,
            app,
            actor,
            action="version_created",
            before=None,
            after=_versionState(version),
            extra={"sourceVersionId": source.id if source is not None else None},
        )
        await session.commit()
        return _versionToRead(version)

    async def updateVersion(
        self,
        session: AsyncSession,
        appKey: str,
        versionNo: int,
        dto: AiApplicationVersionUpdate,
        actor: CurrentUser,
    ) -> VersionRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        version = await self._loadVersion(session, app.id, versionNo, lock=True)
        if version.status not in ("DRAFT", "VALIDATED"):
            raise ConflictError(
                "已发布/灰度/退役版本不可原地修改，请复制草稿",
                details={"code": "VERSION_IMMUTABLE", "status": version.status},
            )
        if dto.expected_revision is not None and dto.expected_revision != version.revision:
            raise ConflictError(
                "版本修订号冲突，请刷新后重试",
                details={
                    "code": "REVISION_CONFLICT",
                    "currentRevision": version.revision,
                    "expectedRevision": dto.expected_revision,
                },
            )
        before = _versionState(version)
        manifest = copy.deepcopy(dto.manifest)
        version.manifest = manifest
        version.manifest_digest = manifestDigest(manifest)
        version.status = "DRAFT"
        version.validation_status = "UNVALIDATED"
        version.validated_digest = None
        version.validation_result = None
        if dto.change_reason is not None:
            version.change_reason = dto.change_reason
        version.revision += 1
        version.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session,
            app,
            actor,
            action="version_edited",
            before=before,
            after=_versionState(version),
            extra={"versionNo": version.version_no},
        )
        await session.commit()
        return _versionToRead(version)

    async def validateVersion(
        self,
        session: AsyncSession,
        appKey: str,
        versionNo: int,
        actor: CurrentUser,
    ) -> ValidationResultRead:
        await requireApplicationAdmin(session, actor)
        app = await self._lockApp(session, appKey)
        version = await self._loadVersion(session, app.id, versionNo, lock=True)
        if version.status not in ("DRAFT", "VALIDATED"):
            raise ConflictError(
                "当前状态不可重新校验（已灰度/发布/退役）",
                details={"code": "VERSION_IMMUTABLE", "status": version.status},
            )
        before = _versionState(version)
        result = await validateManifest(session, app, version.manifest)
        version.validation_result = result
        version.validated_digest = result["manifestDigest"] if result["valid"] else None
        version.validation_status = "VALID" if result["valid"] else "INVALID"
        version.status = "VALIDATED" if result["valid"] else "DRAFT"
        version.revision += 1
        version.updated_time = datetime.now(UTC)
        await session.flush()
        await self._audit(
            session,
            app,
            actor,
            action="version_validated",
            before=before,
            after=_versionState(version),
            extra={
                "versionNo": version.version_no,
                "valid": result["valid"],
                "errors": result["errors"],
            },
        )
        await session.commit()
        return ValidationResultRead(**result)

    # ------------------------------------------------------------------
    # 灰度 / 发布 / 停用 / 退役 / 回退
    # ------------------------------------------------------------------

    async def listHistory(
        self,
        session: AsyncSession,
        appKey: str,
        actor: CurrentUser,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AuditEntryRead]:
        await requireApplicationAdmin(session, actor)
        app = (
            await session.execute(select(AiApplication).where(AiApplication.app_key == appKey))
        ).scalars().first()
        if app is None:
            raise NotFoundError("应用不存在")
        rows = (
            await session.execute(
                select(AuditOutbox)
                .where(
                    AuditOutbox.entity_type == "ai_application",
                    AuditOutbox.entity_id == app.id,
                )
                .order_by(AuditOutbox.id.desc())
                .limit(max(1, min(limit, 200)))
                .offset(max(0, offset))
            )
        ).scalars().all()
        return [
            AuditEntryRead(
                id=row.id,
                event_type=row.event_type,
                action=str((row.payload or {}).get("action") or ""),
                actor=row.actor,
                created_at=_iso(row.created_at) or "",
                payload=copy.deepcopy(row.payload or {}),
            )
            for row in rows
        ]

    async def getVersionDiff(
        self,
        session: AsyncSession,
        appKey: str,
        fromVersionNo: int,
        toVersionNo: int,
        actor: CurrentUser,
    ) -> VersionDiffRead:
        await requireApplicationAdmin(session, actor)
        app = (
            await session.execute(select(AiApplication).where(AiApplication.app_key == appKey))
        ).scalars().first()
        if app is None:
            raise NotFoundError("应用不存在")
        left = await self._loadVersion(session, app.id, fromVersionNo)
        right = await self._loadVersion(session, app.id, toVersionNo)
        changes = diffManifests(left.manifest or {}, right.manifest or {})
        return VersionDiffRead(
            from_version_no=left.version_no,
            to_version_no=right.version_no,
            from_digest=left.manifest_digest,
            to_digest=right.manifest_digest,
            changes=[DiffChangeRead(**change) for change in changes],
        )

    async def validatePreview(
        self,
        session: AsyncSession,
        appKey: str,
        manifest: dict[str, Any],
        actor: CurrentUser,
    ) -> tuple[dict[str, Any], AiApplication]:
        await requireApplicationAdmin(session, actor)
        app = (
            await session.execute(select(AiApplication).where(AiApplication.app_key == appKey))
        ).scalars().first()
        if app is None:
            app = AiApplication(
                app_key=appKey,
                name=appKey,
                organization_scope=manifest.get("organizationScope"),
                status="ACTIVE",
                revision=1,
                created_by=actor.userId,
            )
        return await validateManifest(session, app, manifest), app

    async def previewCandidateDigest(self, manifest: dict[str, Any]) -> str:
        return candidateDigest(manifest)