"""P1-08 应用状态辅助（共享于管理服务与状态流转 Mixin）。"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from app.domain.ai_application_models import AiApplication, AiApplicationVersion
from app.domain.exceptions import ConflictError


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _appState(app: AiApplication) -> dict[str, Any]:
    return {
        "appKey": app.app_key,
        "name": app.name,
        "organizationScope": app.organization_scope,
        "owner": app.owner,
        "status": app.status,
        "activeVersionId": app.active_version_id,
        "grayVersionId": app.gray_version_id,
        "grayAudience": copy.deepcopy(app.gray_audience),
        "disabledReason": app.disabled_reason,
        "retiredReason": app.retired_reason,
        "revision": app.revision,
    }


def _versionState(row: AiApplicationVersion) -> dict[str, Any]:
    return {
        "versionNo": row.version_no,
        "status": row.status,
        "manifestDigest": row.manifest_digest,
        "validationStatus": row.validation_status,
        "validatedDigest": row.validated_digest,
        "revision": row.revision,
        "publishedBy": row.published_by,
        "changeReason": row.change_reason,
    }


def _assertRevision(app: AiApplication, expected: int, *, field: str = "expectedRevision") -> None:
    if app.revision != expected:
        raise ConflictError(
            "修订号冲突，请刷新后重试",
            details={
                "code": "REVISION_CONFLICT",
                "currentRevision": app.revision,
                "expectedRevision": expected,
            },
        )

