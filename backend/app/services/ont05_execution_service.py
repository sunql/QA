"""ONT-05 沙箱执行服务（T05/T06：原子抢占、执行点重验、幂等、故障恢复）。

所有执行都只在隔离测试沙箱内写 ``ont05_simulation_result`` / ``ont05_sandbox_audit``；
真实业务表、工作流、outbox、队列与外发链**零触碰**。
"""

from __future__ import annotations

import asyncio
import inspect
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.domain.ont05_models import (
    Ont05Grant,
    Ont05Intent,
    Ont05Preview,
    Ont05Run,
    Ont05SimulationResult,
)
from app.schemas.ontology_actions import ActionDecisionRead, ActionExecuteRequest
from app.services import ont05_clock
from app.services.ont05_common import (
    ActorContext,
    appendRunEvent,
    assertActorStillAllowed,
    computeCurrentState,
    loadActorFresh,
    loadFreshOne,
    loadInstance,
    loadIntent,
    newId,
    normalizeCodes,
    normalizeQty,
    resolveCapabilityContext,
    writeAudit,
)
from app.services.ont05_policy import (
    COMMIT_WAIT_SECONDS,
    REASON_GRANT_EXPIRED,
    REASON_GRANT_MISMATCH,
    REASON_GRANT_NOT_APPROVED,
    REASON_GRANT_REJECTED,
    REASON_GRANT_REQUIRED,
    REASON_GRANT_REVOKED,
    REASON_INTENT_CONFLICT,
    REASON_OBJECT_CLOSED,
    REASON_OBJECT_REVISED,
    REASON_ROLE_REVOKED,
    REASON_TAMPERED_PARAMETER,
    REASON_VERSION_MISMATCH,
    assertSandboxEnabled,
    buildIntentSummary,
    canonicalParams,
    digestSummary,
    evaluateRule,
    readAvailableQty,
    redactRefs,
)
from app.services.ont05_simulation import simulationProcessor

#: 测试注入缝（仅进程内 monkeypatch；不经 API 暴露）。
CLAIM_BARRIER = None
TEST_AFTER_CLAIM_HOOK = None
TEST_AFTER_COMMIT_HOOK = None


def resetTestHooks() -> None:
    global CLAIM_BARRIER, TEST_AFTER_CLAIM_HOOK, TEST_AFTER_COMMIT_HOOK
    CLAIM_BARRIER = None
    TEST_AFTER_CLAIM_HOOK = None
    TEST_AFTER_COMMIT_HOOK = None


async def _maybeCall(hook, context: dict[str, Any] | None = None) -> None:
    if hook is None:
        return
    result = hook(context) if context is not None else hook()
    if inspect.isawaitable(result):
        await result


def _redacted(intent: Ont05Intent) -> dict:
    return redactRefs(
        organization=intent.organization_code,
        objectCode=intent.object_code,
        itemCode=intent.item_code,
        actor=intent.principal,
    )


def _existingResponse(intent: Ont05Intent) -> ActionDecisionRead:
    payload = intent.result_payload or {}
    expires = payload.get("expiresAt")
    expiresAt = None
    if isinstance(expires, str) and expires:
        expiresAt = datetime.fromisoformat(expires)
    summary = intent.intent_summary or {}
    return ActionDecisionRead(
        executionId=intent.execution_id,
        runId=intent.run_id or "",
        intentId=intent.intent_id,
        previewId=payload.get("previewId") or intent.preview_id,
        decision="SIMULATED",
        reasonCode=None,
        intentSummary=summary,
        versions=intent.versions or {},
        targetQty=float(intent.target_qty),
        ruleConclusion=summary.get("ruleConclusion"),
        failureReason=None,
        status="SIMULATED",
        expiresAt=expiresAt,
        grantId=intent.grant_id or payload.get("grantId"),
        simulationId=intent.simulation_id,
        draftId=None,
        businessTaskId=None,
        stepId=intent.step_id,
        attempt=intent.attempt or 0,
        organization=intent.organization_code,
    )


def _stateResponse(intent: Ont05Intent, *, decision: str) -> ActionDecisionRead:
    summary = intent.intent_summary or {}
    return ActionDecisionRead(
        executionId=intent.execution_id,
        runId=intent.run_id or "",
        intentId=intent.intent_id,
        previewId=intent.preview_id,
        decision=decision,
        reasonCode=intent.reason_code,
        intentSummary=summary,
        versions=intent.versions or {},
        targetQty=float(intent.target_qty),
        ruleConclusion=summary.get("ruleConclusion"),
        failureReason=intent.reason_code,
        status=intent.status,
        expiresAt=None,
        grantId=intent.grant_id,
        simulationId=intent.simulation_id,
        draftId=None,
        businessTaskId=None,
        stepId=intent.step_id,
        attempt=intent.attempt or 0,
        organization=intent.organization_code,
    )


def _conflict(reasonCode: str, intent: Ont05Intent) -> ConflictError:
    return ConflictError(
        "沙箱执行被拒绝",
        details={
            "code": reasonCode,
            "decision": "REJECTED",
            "intentId": intent.intent_id,
            "runId": intent.run_id,
            "executionId": intent.execution_id,
        },
    )


@dataclass(frozen=True)
class _Precheck:
    intent: Ont05Intent
    instance: Any
    ctx: Any
    params: dict[str, Any]
    grantId: str | None


class Ont05ExecutionService:
    """沙箱执行：抢占 → 核验授权 → 模拟登记 → 关联运行。"""

    async def execute(
        self,
        session: AsyncSession,
        payload: ActionExecuteRequest,
        currentUser: CurrentUser,
    ) -> ActionDecisionRead:
        assertSandboxEnabled()
        actor = await loadActorFresh(session, currentUser)
        objectCode, itemCode, actionId = normalizeCodes(
            objectCode=payload.object_code,
            itemCode=payload.item_code,
            actionId=payload.action_id,
        )
        intent = await loadIntent(session, payload.intent_id)
        self._assertOwnership(intent, actor)
        await self._precheckRequest(
            session, intent, actor, payload,
            objectCode=objectCode, itemCode=itemCode, actionId=actionId,
        )
        if intent.status == "COMMITTED":
            return _existingResponse(intent)
        if intent.status in ("BLOCKED", "FROZEN", "FAILED"):
            raise _conflict(intent.reason_code or intent.status, intent)
        if intent.status == "CLAIMED":
            return await self._awaitCommit(session, intent)
        pre = await self._buildPrecheck(session, intent, actor, payload)
        claimed = await self._atomicClaim(session, pre)
        if not claimed:
            return await self._handleClaimLoser(session, intent)
        await _maybeCall(
            TEST_AFTER_CLAIM_HOOK,
            {
                "intentId": intent.intent_id,
                "runId": intent.run_id,
                "grantId": pre.grantId,
            },
        )
        return await self._finalize(
            session, intent, actor, pre.grantId or "", pre.params
        )

    async def getExecution(
        self,
        session: AsyncSession,
        intentId: str,
        currentUser: CurrentUser,
    ) -> ActionDecisionRead:
        assertSandboxEnabled()
        actor = await loadActorFresh(session, currentUser)
        intent = await loadIntent(session, intentId)
        self._assertOwnership(intent, actor)
        if intent.status == "COMMITTED":
            return _existingResponse(intent)
        decision = "REJECTED" if intent.status in ("BLOCKED", "FROZEN", "FAILED") else "PENDING"
        return _stateResponse(intent, decision=decision)

    def _assertOwnership(self, intent: Ont05Intent, actor: ActorContext) -> None:
        if intent.organization_code != actor.organization:
            raise NotFoundError(
                "运行不存在", details={"code": "RUN_NOT_FOUND"}
            )
        if intent.principal != actor.username:
            raise PermissionDeniedError(
                "无权访问他人的运行", details={"code": "INTENT_FORBIDDEN"}
            )

    async def _precheckRequest(
        self,
        session: AsyncSession,
        intent: Ont05Intent,
        actor: ActorContext,
        payload: ActionExecuteRequest,
        *,
        objectCode: str,
        itemCode: str,
        actionId: str,
    ) -> None:
        if (
            objectCode != intent.object_code
            or itemCode != intent.item_code
            or actionId != intent.action_id
        ):
            await self._recordDenied(
                session, intent, REASON_INTENT_CONFLICT, actor,
                blockIntent=False,
            )
            raise _conflict(REASON_INTENT_CONFLICT, intent)
        if not payload.grant_handles:
            raise ValidationError(
                "缺少授权句柄", details={"code": REASON_GRANT_REQUIRED}
            )
        handles = list(dict.fromkeys(payload.grant_handles))
        if len(handles) != 1:
            raise ValidationError(
                "单个动作只接受一个授权句柄",
                details={"code": "MULTI_GRANT_UNSUPPORTED"},
            )
        ctx = await resolveCapabilityContext(
            session, objectCode=intent.object_code, actionId=intent.action_id
        )
        try:
            canonical = canonicalParams(
                payload.params, ctx.actionCapability.params_schema or {}
            )
        except ValidationError as exc:
            if exc.details and exc.details.get("code") == "INVALID_PARAMETER":
                await self._recordDenied(
                    session, intent, REASON_TAMPERED_PARAMETER, actor,
                    blockIntent=False,
                )
            raise
        storedParams = (intent.intent_summary or {}).get("params", {})
        if canonical != storedParams:
            await self._recordDenied(
                session, intent, REASON_INTENT_CONFLICT, actor,
                blockIntent=False,
            )
            raise _conflict(REASON_INTENT_CONFLICT, intent)
        if (
            payload.binding_version is not None
            and payload.binding_version != ctx.actionBinding.revision
        ):
            await self._recordDenied(
                session, intent, REASON_VERSION_MISMATCH, actor,
                blockIntent=True, staleGrantId=handles[0],
                invalidatePreview=True,
            )
            raise _conflict(REASON_VERSION_MISMATCH, intent)
        if (
            payload.tool_version is not None
            and payload.tool_version != ctx.actionCapability.version
        ):
            await self._recordDenied(
                session, intent, REASON_VERSION_MISMATCH, actor,
                blockIntent=True, staleGrantId=handles[0],
                invalidatePreview=True,
            )
            raise _conflict(REASON_VERSION_MISMATCH, intent)
        instance = await loadInstance(
            session,
            organization=intent.organization_code,
            objectCode=intent.object_code,
            itemCode=intent.item_code,
        )
        if normalizeQty(instance.quantity) != normalizeQty(intent.target_qty):
            await self._recordDenied(
                session, intent, REASON_OBJECT_REVISED, actor,
                blockIntent=True, staleGrantId=handles[0],
                invalidatePreview=True,
            )
            raise _conflict(REASON_OBJECT_REVISED, intent)
        if instance.status != "OPEN":
            await self._recordDenied(
                session, intent, REASON_OBJECT_CLOSED, actor,
                blockIntent=True, staleGrantId=handles[0],
                invalidatePreview=True,
            )
            raise _conflict(REASON_OBJECT_CLOSED, intent)
        if int(instance.revision) != int(intent.object_revision):
            await self._recordDenied(
                session, intent, REASON_OBJECT_REVISED, actor,
                blockIntent=True, staleGrantId=handles[0],
                invalidatePreview=True,
            )
            raise _conflict(REASON_OBJECT_REVISED, intent)
        state = await computeCurrentState(
            session,
            organization=intent.organization_code,
            operator=intent.principal,
            objectCode=intent.object_code,
            itemCode=intent.item_code,
            actionId=intent.action_id,
            params=storedParams,
        )
        if state.digest != intent.canonical_digest:
            await self._recordDenied(
                session, intent, REASON_VERSION_MISMATCH, actor,
                blockIntent=True, staleGrantId=handles[0],
                invalidatePreview=True,
            )
            raise _conflict(REASON_VERSION_MISMATCH, intent)

    async def _recordDenied(
        self,
        session: AsyncSession,
        intent: Ont05Intent,
        reasonCode: str,
        actor: ActorContext,
        *,
        blockIntent: bool,
        staleGrantId: str | None = None,
        invalidatePreview: bool = False,
    ) -> None:
        now = ont05_clock.now()
        if blockIntent:
            intent.status = "BLOCKED"
            intent.reason_code = reasonCode
            intent.error_message = reasonCode
            intent.updated_time = now
        if invalidatePreview and intent.preview_id:
            preview = await loadFreshOne(
                session, Ont05Preview, Ont05Preview.preview_id == intent.preview_id
            )
            if preview is not None and preview.status == "VALID":
                preview.status = "INVALIDATED"
        if staleGrantId:
            grant = await loadFreshOne(
                session, Ont05Grant, Ont05Grant.grant_id == staleGrantId
            )
            if grant is not None and grant.status in ("APPROVED", "PENDING"):
                grant.status = "STALE"
        run = await loadFreshOne(
            session, Ont05Run, Ont05Run.run_id == intent.run_id
        )
        if run is not None:
            if blockIntent:
                run.status = "BLOCKED"
                run.finished_time = now
            run.reason_code = reasonCode
            run.updated_time = now
            await appendRunEvent(
                session,
                runId=run.run_id,
                stage="BLOCKED",
                outcome="FAIL",
                reasonCode=reasonCode,
                versions=intent.versions or {},
                redactedRefs=_redacted(intent),
                now=now,
            )
        await writeAudit(
            session,
            organization=intent.organization_code,
            actor=actor.username,
            action="EXECUTE_DENIED",
            resourceType="INTENT",
            resourceId=intent.intent_id,
            decision="DENY",
            reasonCode=reasonCode,
            detail={"versions": intent.versions or {}},
        )
        await session.commit()

    async def _buildPrecheck(
        self,
        session: AsyncSession,
        intent: Ont05Intent,
        actor: ActorContext,
        payload: ActionExecuteRequest,
    ) -> _Precheck:
        ctx = await resolveCapabilityContext(
            session, objectCode=intent.object_code, actionId=intent.action_id
        )
        instance = await loadInstance(
            session,
            organization=intent.organization_code,
            objectCode=intent.object_code,
            itemCode=intent.item_code,
        )
        storedParams = (intent.intent_summary or {}).get("params", {})
        return _Precheck(
            intent=intent,
            instance=instance,
            ctx=ctx,
            params=storedParams,
            grantId=payload.grant_handles[0],
        )

    async def _atomicClaim(
        self, session: AsyncSession, pre: _Precheck
    ) -> bool:
        await _maybeCall(CLAIM_BARRIER)
        intent = pre.intent
        now = ont05_clock.now()
        token = newId()
        result = await session.execute(
            update(Ont05Intent)
            .where(
                Ont05Intent.intent_id == intent.intent_id,
                Ont05Intent.status == "DRAFT",
            )
            .values(
                status="CLAIMED",
                claim_token=token,
                grant_id=pre.grantId,
                updated_time=now,
            )
            .returning(Ont05Intent.id)
        )
        claimedId = result.scalar_one_or_none()
        if claimedId is None:
            await session.commit()
            return False
        run = await loadFreshOne(
            session, Ont05Run, Ont05Run.run_id == intent.run_id, forUpdate=True
        )
        if run is not None:
            run.status = "CLAIMED"
            run.reason_code = None
            run.updated_time = now
            await appendRunEvent(
                session,
                runId=run.run_id,
                stage="EXECUTE",
                outcome="INFO",
                reasonCode="CLAIMED",
                versions=intent.versions or {},
                redactedRefs=_redacted(intent),
                now=now,
            )
        await session.commit()
        return True

    async def _handleClaimLoser(
        self, session: AsyncSession, intent: Ont05Intent
    ) -> ActionDecisionRead:
        return await self._awaitCommit(session, intent)

    async def _awaitCommit(
        self, session: AsyncSession, intent: Ont05Intent
    ) -> ActionDecisionRead:
        attempts = max(1, int(COMMIT_WAIT_SECONDS / 0.02))
        for _ in range(attempts):
            await session.commit()
            row = await loadIntent(session, intent.intent_id)
            if row.status == "COMMITTED":
                return _existingResponse(row)
            if row.status in ("BLOCKED", "FROZEN", "FAILED"):
                raise _conflict(row.reason_code or row.status, row)
            if row.status == "DRAFT":
                raise ConflictError(
                    "意图状态异常", details={"code": "INTENT_STATE_INVALID"}
                )
            await asyncio.sleep(0.02)
        raise ConflictError(
            "执行仍在处理中，请稍后按原意图查询",
            details={"code": "EXECUTION_IN_PROGRESS", "intentId": intent.intent_id},
        )

    async def _finalize(
        self,
        session: AsyncSession,
        intent: Ont05Intent,
        actor: ActorContext,
        grantId: str,
        params: dict[str, Any],
    ) -> ActionDecisionRead:
        now = ont05_clock.now()
        freshIntent = await loadFreshOne(
            session, Ont05Intent, Ont05Intent.intent_id == intent.intent_id,
            forUpdate=True,
        )
        if freshIntent is None or freshIntent.status != "CLAIMED":
            raise ConflictError(
                "意图抢占状态已变化", details={"code": "INTENT_STATE_INVALID"}
            )
        instance = await loadInstance(
            session,
            organization=freshIntent.organization_code,
            objectCode=freshIntent.object_code,
            itemCode=freshIntent.item_code,
            forUpdate=True,
        )
        ctx = await resolveCapabilityContext(
            session,
            objectCode=freshIntent.object_code,
            actionId=freshIntent.action_id,
        )
        unavailable = ctx.unavailableReason()
        if unavailable is not None:
            await self._blockClaimed(
                session, freshIntent, unavailable, actor, now=now
            )
        try:
            await assertActorStillAllowed(
                session,
                dbUserId=actor.dbUserId,
                expectedUsername=actor.username,
                expectedOrganization=actor.organization,
                allowedRoles=list(ctx.actionBinding.allowed_roles or []),
            )
        except PermissionDeniedError as exc:
            reason = (exc.details or {}).get("code", REASON_ROLE_REVOKED)
            await self._blockClaimed(
                session, freshIntent, str(reason), actor, now=now
            )
        reason, grant = await self._verifyGrantAndState(
            session,
            freshIntent,
            ctx,
            instance,
            grantId,
            params,
            now,
        )
        if reason is not None:
            await self._blockClaimed(
                session,
                freshIntent,
                reason,
                actor,
                now=now,
                grant=grant,
                grantStatus="STALE" if reason not in (
                    REASON_GRANT_EXPIRED, REASON_GRANT_REVOKED, REASON_GRANT_REJECTED
                ) else None,
            )
        assert grant is not None  # noqa: S101 - _verifyGrantAndState 成功必返回 grant
        return await self._commitSimulation(
            session, freshIntent, actor, grant, instance, ctx, now
        )

    async def _verifyGrantAndState(
        self,
        session: AsyncSession,
        intent: Ont05Intent,
        ctx: Any,
        instance: Any,
        grantId: str,
        params: dict[str, Any],
        now: datetime,
    ) -> tuple[str | None, Ont05Grant | None]:
        grant = await loadFreshOne(
            session, Ont05Grant, Ont05Grant.grant_id == grantId, forUpdate=True
        )
        if grant is None or grant.organization_code != intent.organization_code:
            return REASON_GRANT_MISMATCH, None
        if grant.operator != intent.principal or grant.intent_id != intent.intent_id:
            return REASON_GRANT_MISMATCH, grant
        if grant.canonical_digest != intent.canonical_digest:
            return REASON_GRANT_MISMATCH, grant
        statusReason = self._grantStatusReason(grant)
        if statusReason is not None:
            return statusReason, grant
        if grant.approver is None or grant.approver == grant.operator:
            return REASON_GRANT_MISMATCH, grant
        if grant.expires_at <= now:
            grant.status = "EXPIRED"
            return REASON_GRANT_EXPIRED, grant
        if (
            normalizeQty(grant.target_qty) != normalizeQty(intent.target_qty)
            or int(grant.object_revision) != int(intent.object_revision)
        ):
            return REASON_GRANT_MISMATCH, grant
        versions = ctx.versions()
        if (
            grant.rule_version != versions["ruleVersion"]
            or grant.function_version != versions["functionVersion"]
            or grant.action_version != versions["actionVersion"]
            or grant.binding_version != versions["bindingVersion"]
            or grant.tool_version != versions["toolVersion"]
        ):
            return REASON_VERSION_MISMATCH, grant
        if int(instance.revision) != int(intent.object_revision):
            return REASON_OBJECT_REVISED, grant
        if instance.status != "OPEN":
            return REASON_OBJECT_CLOSED, grant
        authoritative = readAvailableQty(instance.quantity)
        if authoritative != normalizeQty(intent.target_qty):
            return REASON_OBJECT_REVISED, grant
        conclusion, ruleReason = evaluateRule(instance.quantity, instance.status)
        if conclusion != "PASS":
            return ruleReason or "RULE_REJECTED", grant
        summary = buildIntentSummary(
            organization=intent.organization_code,
            operator=intent.principal,
            objectCode=intent.object_code,
            itemCode=intent.item_code,
            objectRevision=int(instance.revision),
            targetQty=authoritative,
            params=params,
            versions=versions,
            ruleConclusion=conclusion,
        )
        if digestSummary(summary) != intent.canonical_digest:
            return REASON_VERSION_MISMATCH, grant
        return None, grant

    @staticmethod
    def _grantStatusReason(grant: Ont05Grant) -> str | None:
        if grant.status == "APPROVED":
            return None
        if grant.status == "REVOKED":
            return REASON_GRANT_REVOKED
        if grant.status == "REJECTED":
            return REASON_GRANT_REJECTED
        if grant.status == "EXPIRED":
            return REASON_GRANT_EXPIRED
        if grant.status in ("PENDING", "CONSUMED"):
            return REASON_GRANT_NOT_APPROVED
        if grant.status == "STALE":
            return REASON_GRANT_MISMATCH
        return REASON_GRANT_MISMATCH

    async def _blockClaimed(
        self,
        session: AsyncSession,
        intent: Ont05Intent,
        reasonCode: str,
        actor: ActorContext,
        *,
        now: datetime,
        grant: Ont05Grant | None = None,
        grantStatus: str | None = None,
    ) -> None:
        intent.status = "BLOCKED"
        intent.reason_code = reasonCode
        intent.error_message = reasonCode
        intent.updated_time = now
        if grant is not None and grantStatus:
            grant.status = grantStatus
        if intent.preview_id:
            preview = await loadFreshOne(
                session, Ont05Preview, Ont05Preview.preview_id == intent.preview_id
            )
            if preview is not None and preview.status == "VALID":
                preview.status = "INVALIDATED"
        run = await loadFreshOne(
            session, Ont05Run, Ont05Run.run_id == intent.run_id
        )
        if run is not None:
            run.status = "BLOCKED"
            run.reason_code = reasonCode
            run.updated_time = now
            run.finished_time = now
            await appendRunEvent(
                session,
                runId=run.run_id,
                stage="BLOCKED",
                outcome="FAIL",
                reasonCode=reasonCode,
                versions=intent.versions or {},
                redactedRefs=_redacted(intent),
                now=now,
            )
        await writeAudit(
            session,
            organization=intent.organization_code,
            actor=actor.username,
            action="EXECUTE_BLOCKED",
            resourceType="INTENT",
            resourceId=intent.intent_id,
            decision="DENY",
            reasonCode=reasonCode,
            detail={"versions": intent.versions or {}},
        )
        await session.commit()
        raise _conflict(reasonCode, intent)

    async def _commitSimulation(
        self,
        session: AsyncSession,
        intent: Ont05Intent,
        actor: ActorContext,
        grant: Ont05Grant,
        instance: Any,
        ctx: Any,
        now: datetime,
    ) -> ActionDecisionRead:
        simulationId = newId()
        targetQty = normalizeQty(intent.target_qty)
        outcome = await simulationProcessor.register(
            beforeQty=normalizeQty(instance.quantity),
            targetQty=targetQty,
            simulationId=simulationId,
        )
        redacted = _redacted(intent)
        versions = ctx.versions()
        session.add(
            Ont05SimulationResult(
                simulation_id=simulationId,
                intent_id=intent.intent_id,
                run_id=intent.run_id or "",
                organization_code=intent.organization_code,
                operator=intent.principal,
                object_code=intent.object_code,
                item_code=intent.item_code,
                action_id=intent.action_id,
                target_qty=targetQty,
                before_qty=outcome.before_qty,
                after_qty=outcome.after_qty,
                status=outcome.status,
                versions=versions,
                audit_ref=outcome.audit_ref,
                created_time=now,
            )
        )
        run = await loadFreshOne(
            session, Ont05Run, Ont05Run.run_id == intent.run_id
        )
        if run is not None:
            run.status = "SIMULATED"
            run.reason_code = None
            run.updated_time = now
            run.finished_time = now
            await appendRunEvent(
                session,
                runId=run.run_id,
                stage="EXECUTE",
                outcome="PASS",
                reasonCode=None,
                versions=versions,
                redactedRefs=redacted,
                now=now,
            )
        await writeAudit(
            session,
            organization=intent.organization_code,
            actor=actor.username,
            action="SIMULATION_COMMITTED",
            resourceType="SIMULATION",
            resourceId=simulationId,
            decision="ALLOW",
            detail={
                "intentId": intent.intent_id,
                "runId": intent.run_id,
                "versions": versions,
                "auditRef": outcome.audit_ref,
            },
        )
        resultPayload = {
            "executionId": intent.execution_id,
            "runId": intent.run_id,
            "intentId": intent.intent_id,
            "previewId": grant.preview_id,
            "grantId": grant.grant_id,
            "simulationId": simulationId,
            "decision": "SIMULATED",
            "reasonCode": None,
            "status": "SIMULATED",
            "targetQty": float(targetQty),
            "intentSummary": intent.intent_summary or {},
            "versions": versions,
            "expiresAt": grant.expires_at.isoformat(),
            "draftId": None,
            "businessTaskId": None,
        }
        intent.status = "COMMITTED"
        intent.simulation_id = simulationId
        intent.grant_id = grant.grant_id
        intent.result_payload = resultPayload
        intent.reason_code = None
        intent.error_message = None
        intent.committed_time = now
        intent.updated_time = now
        grant.status = "CONSUMED"
        preview = await loadFreshOne(
            session, Ont05Preview, Ont05Preview.preview_id == grant.preview_id
        )
        if preview is not None:
            preview.status = "CONSUMED"
        await session.commit()
        await _maybeCall(
            TEST_AFTER_COMMIT_HOOK,
            {
                "intentId": intent.intent_id,
                "runId": intent.run_id,
                "simulationId": simulationId,
            },
        )
        return _existingResponse(intent)
