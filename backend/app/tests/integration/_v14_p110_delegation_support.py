"""P1-10 委托授权集成夹具（真实 PostgreSQL；**非** ``test_`` 前缀 ⇒ 不进 CI 分片）。

夹具内容：
- P1-08 身份世界（组织 / 角色 / 用户 / 语义发布 / 对象 / 指标 / 知识快照 /
  只读工具 / 模型 / 评测报告 / 只读数据集）—— 复用 ``_v14_p108_support``，
  **不复制** P1-08 的清单/授权逻辑；
- 两个**受托应用**（采购只读 / 生产计划达成率）：应用头 + 已发布版本 + 角色授权行，
  直接落 ``ai_application`` / ``ai_application_version`` / ``ai_application_grant``
  真实表（授权行的唯一权威来源仍是 P1-08 的表，本夹具**不新建表**）；
- 最终用户的**真实 Bearer 凭据**（``users`` + ``user_sessions`` + HS256 签名）。

隔离端口替身 :class:`RecordingOpenApiPort` 只记录调用并返回**固定事实**，
不触达任何真实外部系统、不产生真实业务写入。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationGrant,
    AiApplicationVersion,
)
from app.domain.open_api_schemas import (
    OpenCitation,
    OpenEvidenceItem,
    OpenFact,
)
from app.models.rbac import User, UserSession
from app.services.ai_application_manifest import manifestDigest
from app.services.jwt_codec import sign_jwt
from app.services.open_api_adapter import (
    OpenDomainEvidenceResult,
    OpenDomainQueryResult,
)
from app.tests.integration._v14_p108_support import (
    PROC_APP,
    PROD_APP,
    ROLE_PROC,
    ROLE_PROD,
    seedIdentityWorld,
)

#: 审计事件类型（委托决策）
DELEGATION_EVENT = "open_api_delegation_created"


async def _publishApp(
    session: AsyncSession,
    *,
    appKey: str,
    manifest: dict[str, Any],
    organizationScope: str | None,
    grantRole: str,
    versionNo: int = 1,
) -> AiApplication:
    """落一个「已发布 + 已授权」的受托应用（真实表，真实约束）。"""
    app = (
        await session.execute(
            select(AiApplication).where(AiApplication.app_key == appKey)
        )
    ).scalars().first()
    if app is None:
        app = AiApplication(
            app_key=appKey,
            name=appKey,
            organization_scope=organizationScope,
            status="ACTIVE",
            revision=1,
            created_by="p108-admin",
        )
        session.add(app)
        await session.flush()
    digest = manifestDigest(manifest)
    version = AiApplicationVersion(
        application_id=app.id,
        version_no=versionNo,
        status="PUBLISHED",
        manifest=manifest,
        manifest_digest=digest,
        validation_status="VALID",
        validated_digest=digest,
        published_by="p108-admin",
        published_time=datetime.now(UTC),
        revision=1,
    )
    session.add(version)
    await session.flush()
    app.active_version_id = version.id
    app.gray_version_id = None
    session.add(
        AiApplicationGrant(
            application_id=app.id,
            subject_type="ROLE",
            subject_key=grantRole,
            permission="READ",
            created_by="p108-admin",
        )
    )
    await session.commit()
    return app


async def seedDelegationWorld(session: AsyncSession) -> dict[str, Any]:
    """身份世界 + 两个受托应用（采购 / 生产）。"""
    world = await seedIdentityWorld(session)
    procApp = await _publishApp(
        session,
        appKey=PROC_APP,
        manifest=world["procManifest"],
        organizationScope=None,
        grantRole=ROLE_PROC,
    )
    prodApp = await _publishApp(
        session,
        appKey=PROD_APP,
        manifest=world["prodManifest"],
        organizationScope="PLANT",
        grantRole=ROLE_PROD,
    )
    return {**world, "procApp": procApp, "prodApp": prodApp}


async def bearerTokenFor(session: AsyncSession, user: User) -> str:
    """为既有 DB 用户签发**真实** Bearer 凭据（会话行落 ``user_sessions``）。"""
    token, jti, expiresAt = sign_jwt(user_id=user.id, username=user.username)
    session.add(
        UserSession(
            jti=jti,
            user_id=user.id,
            issued_at=datetime.now(UTC),
            expires_at=expiresAt,
        )
    )
    await session.commit()
    return token


class RecordingOpenApiPort:
    """隔离领域端口替身：记录调用并返回固定事实（零真实业务写入）。"""

    def __init__(self) -> None:
        self.queryCalls: list[dict[str, Any]] = []
        self.evidenceCalls: list[dict[str, Any]] = []
        self.evidenceRunIdOverride: str | None = None

    async def executeQuery(self, principal, **kwargs):
        self.queryCalls.append({"principal": principal, **kwargs})
        fact = OpenFact(
            organization="A",
            row_key="PO01-10",
            metric="overdue_open_qty",
            value=30,
            unit="件",
            citations=[OpenCitation(document_id="DOC-1", version_id="v1", locator="p1")],
        )
        return OpenDomainQueryResult(
            answer="A 组织逾期 1 行共 30 件",
            facts=(fact,),
            execution_id="exec-1",
            run_id="run-1",
        )

    async def loadEvidence(self, principal, **kwargs):
        self.evidenceCalls.append({"principal": principal, **kwargs})
        return OpenDomainEvidenceResult(
            run_id=self.evidenceRunIdOverride or kwargs["runId"],
            execution_id=kwargs.get("executionId") or "exec-1",
            items=(
                OpenEvidenceItem(
                    evidence_id="ev-1",
                    document_id="DOC-1",
                    version_id="v1",
                    locator="p1",
                    source_type="document",
                ),
            ),
            total=1,
        )


__all__ = [
    "DELEGATION_EVENT",
    "RecordingOpenApiPort",
    "bearerTokenFor",
    "seedDelegationWorld",
]
