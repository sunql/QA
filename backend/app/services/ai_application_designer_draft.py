"""APP-01 · 设计器 · **预检 / 幂等草稿 / 版本反解**（写库侧）。

- ``previewDesignerManifest``：**不写库**的推导 + 校验（向导「下一步」的失效项定位）；
- ``saveDesignerDraft``：只落 DRAFT；**同配置幂等**（复用同一版本行，不重复建版本）；
- ``designerSelectionsForVersion``：清单 ⇒ 选择键（复制已发布版 / 恢复草稿的起点）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import AiApplication, AiApplicationVersion
from app.domain.ai_application_schemas import (
    AiAppDesignerDraftRequest,
    AiAppDesignerPreviewRequest,
    AiAppDesignerSelections,
)
from app.domain.exceptions import ConflictError, NotFoundError
from app.services.ai_application_designer import designerConfigDigest
from app.services.ai_application_designer_build import (
    buildDesignerManifest,
    selectionsFromManifest,
)
from app.services.ai_application_manifest import manifestDigest, validateManifest
from app.services.ai_application_resolution import requireApplicationAdmin
from app.services.ai_application_service import _versionToRead
from app.services.ai_application_state import _versionState
from app.services.outbox_service import OutboxService


async def _loadAppForDesign(session: AsyncSession, appKey: str) -> AiApplication:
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


async def previewDesignerManifest(
    session: AsyncSession,
    dto: AiAppDesignerPreviewRequest,
    actor: Any,
) -> dict[str, Any]:
    """推导清单并逐项校验（**不写库**）⇒ 向导「下一步」的失效项定位。"""
    await requireApplicationAdmin(session, actor)
    app = (
        await session.execute(
            select(AiApplication).where(AiApplication.app_key == dto.app_key)
        )
    ).scalars().first()
    if app is None:
        raise NotFoundError("应用不存在")
    manifest = await buildDesignerManifest(session, app, dto.selections)
    validation = await validateManifest(session, app, manifest)
    return {
        "manifest": manifest,
        "manifestDigest": validation["manifestDigest"],
        "candidateDigest": validation["candidateDigest"],
        "validation": validation,
    }


async def saveDesignerDraft(
    session: AsyncSession,
    dto: AiAppDesignerDraftRequest,
    actor: Any,
) -> Any:
    """保存向导草稿。

    - **幂等**：同一配置内容（去掉向导过程态）已存在 DRAFT 版本 ⇒ 复用该版本
      （只更新向导步骤），**不新建版本** ⇒ 重复保存不重复发布。
    - **并发**：应用级 ``expectedRevision`` + 行锁 ⇒ 冲突返回 409。
    """
    await requireApplicationAdmin(session, actor)
    app = await _loadAppForDesign(session, dto.app_key)
    if dto.expected_revision is not None and app.revision != dto.expected_revision:
        raise ConflictError(
            "修订号冲突，请刷新后重试",
            details={
                "code": "REVISION_CONFLICT",
                "currentRevision": app.revision,
                "expectedRevision": dto.expected_revision,
            },
        )
    manifest = await buildDesignerManifest(session, app, dto.selections)
    configDigest = designerConfigDigest(manifest)

    existing = (
        await session.execute(
            select(AiApplicationVersion).where(
                AiApplicationVersion.application_id == app.id,
                AiApplicationVersion.status == "DRAFT",
            )
        )
    ).scalars().all()
    for row in existing:
        if designerConfigDigest(row.manifest or {}) != configDigest:
            continue
        if (
            dto.expected_draft_revision is not None
            and row.revision != dto.expected_draft_revision
        ):
            raise ConflictError(
                "草稿修订号冲突，请刷新后重试",
                details={
                    "code": "REVISION_CONFLICT",
                    "currentRevision": row.revision,
                    "expectedRevision": dto.expected_draft_revision,
                },
            )
        before = _versionState(row)
        row.manifest = manifest
        row.manifest_digest = manifestDigest(manifest)
        row.validation_status = "UNVALIDATED"
        row.validated_digest = None
        row.validation_result = None
        row.status = "DRAFT"
        if dto.change_reason is not None:
            row.change_reason = dto.change_reason
        row.revision += 1
        row.updated_time = datetime.now(UTC)
        await session.flush()
        await _auditDraft(session, app, actor, "designer_draft_reused", before, row)
        await session.commit()
        return _versionToRead(row)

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
        parent_version_id=app.active_version_id,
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
    await _auditDraft(session, app, actor, "designer_draft_created", None, version)
    await session.commit()
    return _versionToRead(version)


async def _auditDraft(
    session: AsyncSession,
    app: AiApplication,
    actor: Any,
    action: str,
    before: dict[str, Any] | None,
    row: AiApplicationVersion,
) -> None:
    outbox = OutboxService()
    payload: dict[str, Any] = {
        "action": action,
        "before": before,
        "after": _versionState(row),
        "versionNo": row.version_no,
        "manifestDigest": row.manifest_digest,
    }
    await outbox.enqueue(
        session,
        event_type="ai_application_updated",
        entity_type="ai_application",
        entity_id=app.id,
        actor=actor.userId,
        actor_departments=tuple(actor.departments or []),
        payload=payload,
    )


async def designerSelectionsForVersion(
    session: AsyncSession,
    appKey: str,
    versionNo: int,
    actor: Any,
) -> AiAppDesignerSelections:
    """清单 → 选择键（复制已发布版 / 恢复草稿的起点）。"""
    await requireApplicationAdmin(session, actor)
    app = (
        await session.execute(
            select(AiApplication).where(AiApplication.app_key == appKey)
        )
    ).scalars().first()
    if app is None:
        raise NotFoundError("应用不存在")
    row = (
        await session.execute(
            select(AiApplicationVersion).where(
                AiApplicationVersion.application_id == app.id,
                AiApplicationVersion.version_no == versionNo,
            )
        )
    ).scalars().first()
    if row is None:
        raise NotFoundError("版本不存在")
    return selectionsFromManifest(row.manifest or {})
