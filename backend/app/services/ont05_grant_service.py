"""ONT-05 沙箱授权凭据服务（申请 / 独立批准 / 拒绝 / 撤销）。"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import ConflictError, NotFoundError, PermissionDeniedError
from app.domain.ont05_models import (
    Ont05Grant,
    Ont05Intent,
    Ont05Preview,
    Ont05Run,
)
from app.schemas.ontology_actions import (
    GrantCreateRequest,
    GrantDecisionRequest,
    GrantRead,
)
from app.services import ont05_clock
from app.services.ont05_common import (
    ActorContext,
    appendRunEvent,
    computeCurrentState,
    loadActorFresh,
    loadFreshOne,
    newId,
    requireApprover,
    requireRole,
    writeAudit,
)
from app.services.ont05_policy import (
    GRANT_TTL_SECONDS,
    REASON_GRANT_EXPIRED,
    REASON_GRANT_MISMATCH,
    REASON_GRANT_REJECTED,
    REASON_PREVIEW_STALE,
    REASON_ROLE_NOT_ALLOWED,
    REASON_SELF_APPROVAL,
    assertSandboxEnabled,
    redactRefs,
)


def _grantVersions(grant: Ont05Grant) -> dict:
    return {
        "ruleVersion": grant.rule_version,
        "functionVersion": grant.function_version,
        "actionVersion": grant.action_version,
        "toolVersion": grant.tool_version,
        "bindingVersion": grant.binding_version,
        "policyVersion": grant.policy_version,
        "semanticVersion": grant.semantic_version,
    }


def _grantRead(grant: Ont05Grant) -> GrantRead:
    return GrantRead(
        grantId=grant.grant_id,
        intentId=grant.intent_id,
        previewId=grant.preview_id,
        status=grant.status,
        operator=grant.operator,
        approver=grant.approver,
        expiresAt=grant.expires_at,
        createdTime=grant.created_time,
        decidedTime=grant.decided_time,
        revokedTime=grant.revoked_time,
        revokeReason=grant.revoke_reason,
        summary=grant.summary or {},
        versions=_grantVersions(grant),
    )


async def _ensureRunForIntent(
    session: AsyncSession, intent: Ont05Intent, *, now: datetime
) -> Ont05Run:
    run = await loadFreshOne(session, Ont05Run, Ont05Run.run_id == intent.run_id)
    if run is None:
        run = Ont05Run(
            run_id=intent.run_id,
            intent_id=intent.intent_id,
            execution_id=intent.execution_id,
            organization_code=intent.organization_code,
            operator=intent.principal,
            object_code=intent.object_code,
            item_code=intent.item_code,
            action_id=intent.action_id,
            status="PENDING_GRANT",
            created_time=now,
            updated_time=now,
        )
        session.add(run)
    return run


def _redactedForGrant(grant: Ont05Grant) -> dict:
    return redactRefs(
        organization=grant.organization_code,
        objectCode=grant.object_code,
        itemCode=grant.item_code,
        actor=grant.operator,
    )


class Ont05GrantService:
    """沙箱授权：摘要绑定组织/操作者/修订/目标/参数/规则/工具/策略版本。"""

    async def createGrant(
        self,
        session: AsyncSession,
        payload: GrantCreateRequest,
        currentUser: CurrentUser,
    ) -> GrantRead:
        assertSandboxEnabled()
        actor = await loadActorFresh(session, currentUser)
        preview = await loadFreshOne(
            session, Ont05Preview, Ont05Preview.preview_id == payload.preview_id
        )
        if preview is None:
            raise NotFoundError(
                "试算预览不存在", details={"code": "PREVIEW_NOT_FOUND"}
            )
        if preview.organization_code != actor.organization:
            raise NotFoundError(
                "试算预览不存在", details={"code": "PREVIEW_NOT_FOUND"}
            )
        if preview.operator != actor.username:
            raise PermissionDeniedError(
                "只能为自己发起的试算申请授权",
                details={"code": "PREVIEW_OWNER_MISMATCH"},
            )
        if preview.status != "VALID":
            raise ConflictError(
                "预览已失效，请重新试算",
                details={"code": REASON_PREVIEW_STALE},
            )
        intent = await loadFreshOne(
            session, Ont05Intent, Ont05Intent.intent_id == preview.intent_id
        )
        if intent is None:
            raise NotFoundError(
                "意图不存在", details={"code": "INTENT_NOT_FOUND"}
            )
        if (
            intent.organization_code != actor.organization
            or intent.principal != actor.username
            or intent.action_id != preview.action_id
        ):
            raise ConflictError(
                "预览与意图不匹配", details={"code": REASON_PREVIEW_STALE}
            )
        if intent.status != "DRAFT":
            raise ConflictError(
                "该意图当前不可申请新授权",
                details={"code": "INTENT_NOT_OPEN"},
            )
        params = (preview.intent_summary or {}).get("params", {})
        state = await computeCurrentState(
            session,
            organization=actor.organization,
            operator=actor.username,
            objectCode=preview.object_code,
            itemCode=preview.item_code,
            actionId=preview.action_id,
            params=params,
        )
        unavailable = state.ctx.unavailableReason()
        if unavailable is not None:
            raise ConflictError(
                "动作或其依赖能力当前不可用",
                details={"code": unavailable},
            )
        requireRole(
            actor,
            list(state.ctx.actionBinding.allowed_roles or []),
            reason=REASON_ROLE_NOT_ALLOWED,
        )
        if state.digest != preview.canonical_digest:
            preview.status = "INVALIDATED"
            await session.commit()
            raise ConflictError(
                "目标或版本已变化，请重新试算",
                details={"code": REASON_PREVIEW_STALE},
            )
        now = ont05_clock.now()
        versions = state.versions
        grant = Ont05Grant(
            grant_id=newId(),
            organization_code=actor.organization,
            operator=actor.username,
            approver=None,
            object_code=preview.object_code,
            item_code=preview.item_code,
            action_id=preview.action_id,
            preview_id=preview.preview_id,
            intent_id=intent.intent_id,
            object_revision=int(state.instance.revision),
            target_qty=state.authoritative,
            canonical_digest=state.digest,
            rule_version=int(versions["ruleVersion"]),
            function_version=int(versions["functionVersion"]),
            action_version=int(versions["actionVersion"]),
            binding_version=int(versions["bindingVersion"]),
            tool_version=int(versions["toolVersion"]),
            policy_version=str(versions["policyVersion"]),
            semantic_version=str(versions["semanticVersion"]),
            summary=state.summary,
            status="PENDING",
            expires_at=now + timedelta(seconds=GRANT_TTL_SECONDS),
            created_time=now,
        )
        session.add(grant)
        run = await _ensureRunForIntent(session, intent, now=now)
        if run.status in ("DRY_RUN", "PENDING_GRANT", "GRANTED"):
            run.status = "PENDING_GRANT"
            run.reason_code = None
            run.updated_time = now
        await appendRunEvent(
            session,
            runId=run.run_id,
            stage="AUTHORIZE",
            outcome="INFO",
            reasonCode="GRANT_REQUESTED",
            versions=_grantVersions(grant),
            redactedRefs=_redactedForGrant(grant),
            now=now,
        )
        await writeAudit(
            session,
            organization=actor.organization,
            actor=actor.username,
            action="GRANT_REQUESTED",
            resourceType="GRANT",
            resourceId=grant.grant_id,
            decision="ALLOW",
            detail={"intentId": intent.intent_id, "versions": _grantVersions(grant)},
        )
        await session.commit()
        return _grantRead(grant)

    async def approveGrant(
        self,
        session: AsyncSession,
        grantId: str,
        payload: GrantDecisionRequest,
        currentUser: CurrentUser,
    ) -> GrantRead:
        grant, actor = await self._prepareDecision(
            session, grantId, currentUser, requirePending=True
        )
        now = ont05_clock.now()
        if grant.expires_at <= now:
            grant.status = "EXPIRED"
            await session.commit()
            raise ConflictError(
                "授权已过期", details={"code": REASON_GRANT_EXPIRED}
            )
        params = (grant.summary or {}).get("params", {})
        state = await computeCurrentState(
            session,
            organization=grant.organization_code,
            operator=grant.operator,
            objectCode=grant.object_code,
            itemCode=grant.item_code,
            actionId=grant.action_id,
            params=params,
        )
        unavailable = state.ctx.unavailableReason()
        if unavailable is not None or state.digest != grant.canonical_digest:
            grant.status = "STALE"
            await session.commit()
            raise ConflictError(
                "授权依据已变化，请重新试算并授权",
                details={"code": unavailable or REASON_GRANT_MISMATCH},
            )
        grant.status = "APPROVED"
        grant.approver = actor.username
        grant.decided_time = now
        run = await loadFreshOne(
            session, Ont05Run, Ont05Run.run_id == (
                await self._runIdOfIntent(session, grant.intent_id)
            )
        )
        if run is not None:
            run.status = "GRANTED"
            run.reason_code = None
            run.updated_time = now
            await appendRunEvent(
                session,
                runId=run.run_id,
                stage="AUTHORIZE",
                outcome="PASS",
                reasonCode=None,
                versions=_grantVersions(grant),
                redactedRefs=_redactedForGrant(grant),
                now=now,
            )
        await writeAudit(
            session,
            organization=grant.organization_code,
            actor=actor.username,
            action="GRANT_APPROVED",
            resourceType="GRANT",
            resourceId=grant.grant_id,
            decision="ALLOW",
            detail={"intentId": grant.intent_id, "versions": _grantVersions(grant)},
        )
        await session.commit()
        return _grantRead(grant)

    async def rejectGrant(
        self,
        session: AsyncSession,
        grantId: str,
        payload: GrantDecisionRequest,
        currentUser: CurrentUser,
    ) -> GrantRead:
        grant, actor = await self._prepareDecision(
            session, grantId, currentUser, requirePending=True
        )
        now = ont05_clock.now()
        grant.status = "REJECTED"
        grant.approver = actor.username
        grant.decided_time = now
        run = await self._runForGrant(session, grant)
        if run is not None:
            run.status = "REJECTED"
            run.reason_code = REASON_GRANT_REJECTED
            run.updated_time = now
            run.finished_time = now
            await appendRunEvent(
                session,
                runId=run.run_id,
                stage="AUTHORIZE",
                outcome="FAIL",
                reasonCode=REASON_GRANT_REJECTED,
                versions=_grantVersions(grant),
                redactedRefs=_redactedForGrant(grant),
                now=now,
            )
        await writeAudit(
            session,
            organization=grant.organization_code,
            actor=actor.username,
            action="GRANT_REJECTED",
            resourceType="GRANT",
            resourceId=grant.grant_id,
            decision="DENY",
            reasonCode=REASON_GRANT_REJECTED,
            detail={"intentId": grant.intent_id},
        )
        await session.commit()
        return _grantRead(grant)

    async def revokeGrant(
        self,
        session: AsyncSession,
        grantId: str,
        payload: GrantDecisionRequest,
        currentUser: CurrentUser,
    ) -> GrantRead:
        assertSandboxEnabled()
        actor = await loadActorFresh(session, currentUser)
        grant = await loadFreshOne(
            session, Ont05Grant, Ont05Grant.grant_id == grantId, forUpdate=True
        )
        if grant is None or grant.organization_code != actor.organization:
            raise NotFoundError(
                "授权不存在", details={"code": "GRANT_NOT_FOUND"}
            )
        if actor.username == grant.operator:
            raise PermissionDeniedError(
                "操作者不能审批或撤销自己的授权",
                details={"code": REASON_SELF_APPROVAL},
            )
        requireApprover(actor)
        if grant.status != "APPROVED":
            raise ConflictError(
                "仅已批准的授权可撤销",
                details={"code": "GRANT_NOT_REVOCABLE"},
            )
        now = ont05_clock.now()
        grant.status = "REVOKED"
        grant.revoked_by = actor.username
        grant.revoked_time = now
        grant.revoke_reason = (payload.reason or "revoked").strip()[:128]
        run = await self._runForGrant(session, grant)
        if run is not None:
            await appendRunEvent(
                session,
                runId=run.run_id,
                stage="AUTHORIZE",
                outcome="FAIL",
                reasonCode="GRANT_REVOKED",
                versions=_grantVersions(grant),
                redactedRefs=_redactedForGrant(grant),
                now=now,
            )
            run.reason_code = "GRANT_REVOKED"
            run.updated_time = now
        await writeAudit(
            session,
            organization=grant.organization_code,
            actor=actor.username,
            action="GRANT_REVOKED",
            resourceType="GRANT",
            resourceId=grant.grant_id,
            decision="DENY",
            reasonCode="GRANT_REVOKED",
            detail={"intentId": grant.intent_id},
        )
        await session.commit()
        return _grantRead(grant)

    async def _prepareDecision(
        self,
        session: AsyncSession,
        grantId: str,
        currentUser: CurrentUser,
        *,
        requirePending: bool,
    ) -> tuple[Ont05Grant, ActorContext]:
        assertSandboxEnabled()
        actor = await loadActorFresh(session, currentUser)
        grant = await loadFreshOne(
            session, Ont05Grant, Ont05Grant.grant_id == grantId, forUpdate=True
        )
        if grant is None or grant.organization_code != actor.organization:
            raise NotFoundError(
                "授权不存在", details={"code": "GRANT_NOT_FOUND"}
            )
        if actor.username == grant.operator:
            raise PermissionDeniedError(
                "操作者不能审批自己的授权",
                details={"code": REASON_SELF_APPROVAL},
            )
        requireApprover(actor)
        if requirePending and grant.status != "PENDING":
            raise ConflictError(
                "授权不处于待审批状态",
                details={"code": "GRANT_NOT_PENDING"},
            )
        return grant, actor

    async def _runIdOfIntent(self, session: AsyncSession, intentId: str):
        intent = await loadFreshOne(
            session, Ont05Intent, Ont05Intent.intent_id == intentId
        )
        return intent.run_id if intent else None

    async def _runForGrant(self, session: AsyncSession, grant: Ont05Grant):
        runId = await self._runIdOfIntent(session, grant.intent_id)
        if not runId:
            return None
        return await loadFreshOne(session, Ont05Run, Ont05Run.run_id == runId)
