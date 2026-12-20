"""ONT-05 只读试算服务（T04：无授权、无模拟登记、无真实副作用）。"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import ConflictError
from app.domain.ont05_models import (
    Ont05Intent,
    Ont05Preview,
    Ont05Run,
)
from app.schemas.ontology_actions import ActionDecisionRead, ActionDryRunRequest
from app.services import ont05_clock
from app.services.ont05_common import (
    appendRunEvent,
    loadActorFresh,
    loadInstance,
    newId,
    normalizeCodes,
    normalizeQty,
    requireRole,
    resolveCapabilityContext,
)
from app.services.ont05_execution_context import (
    Ont05ExecutionIdentity,
    currentOnt05ExecutionIdentity,
)
from app.services.ont05_policy import (
    PREVIEW_TTL_SECONDS,
    REASON_ROLE_NOT_ALLOWED,
    REASON_TAMPERED_PARAMETER,
    REASON_VERSION_MISMATCH,
    SANDBOX_MODE,
    assertSandboxEnabled,
    buildIntentSummary,
    canonicalParams,
    computeIdempotencyKey,
    digestSummary,
    evaluateRule,
    readAvailableQty,
    redactRefs,
)


def _decision(
    *,
    executionId: str,
    runId: str,
    intentId: str,
    previewId: str,
    decision: str,
    reasonCode: str | None,
    summary: dict,
    versions: dict,
    targetQty: Decimal,
    ruleConclusion: str,
    status: str,
    expiresAt,
    stepId: str | None = None,
    attempt: int = 0,
    organization: str | None = None,
) -> ActionDecisionRead:
    return ActionDecisionRead(
        executionId=executionId,
        runId=runId,
        intentId=intentId,
        previewId=previewId,
        decision=decision,
        reasonCode=reasonCode,
        intentSummary=summary,
        versions=versions,
        targetQty=float(targetQty),
        ruleConclusion=ruleConclusion,
        failureReason=reasonCode,
        status=status,
        expiresAt=expiresAt,
        grantId=None,
        simulationId=None,
        stepId=stepId,
        attempt=attempt,
        organization=organization,
    )


async def _invalidateStalePreviews(
    session: AsyncSession,
    *,
    organization: str,
    objectCode: str,
    itemCode: str,
    actionId: str,
    currentDigest: str,
) -> None:
    rows = list(
        (
            await session.execute(
                select(Ont05Preview)
                .where(
                    Ont05Preview.organization_code == organization,
                    Ont05Preview.object_code == objectCode,
                    Ont05Preview.item_code == itemCode,
                    Ont05Preview.action_id == actionId,
                    Ont05Preview.status == "VALID",
                    Ont05Preview.canonical_digest != currentDigest,
                )
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        row.status = "INVALIDATED"


async def _findOrCreateIntent(
    session: AsyncSession,
    *,
    actorName: str,
    organization: str,
    objectCode: str,
    itemCode: str,
    actionId: str,
    objectRevision: int,
    targetQty: Decimal,
    digest: str,
    versions: dict,
    summary: dict,
    now,
    identity: Ont05ExecutionIdentity | None = None,
) -> Ont05Intent:
    existing = (
        await session.execute(
            select(Ont05Intent)
            .where(
                Ont05Intent.sandbox_mode == SANDBOX_MODE,
                Ont05Intent.organization_code == organization,
                Ont05Intent.principal == actorName,
                Ont05Intent.action_id == actionId,
                Ont05Intent.canonical_digest == digest,
                Ont05Intent.status == "DRAFT",
            )
            .order_by(Ont05Intent.id.desc())
            .limit(1)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    intentIdStr = newId()
    # 执行号取 A02 执行上下文（接线点 W3）；无上下文时新生成一个。
    executionId = (identity.executionId if identity else None) or newId()
    runId = newId()
    idempotencyKey = computeIdempotencyKey(
        organization=organization,
        principal=actorName,
        actionId=actionId,
        canonicalDigest=digest,
        intentId=intentIdStr,
    )
    intent = Ont05Intent(
        intent_id=intentIdStr,
        execution_id=executionId,
        step_id=identity.stepId if identity else None,
        attempt=identity.attempt if identity else 0,
        run_id=runId,
        sandbox_mode=SANDBOX_MODE,
        organization_code=organization,
        principal=actorName,
        action_id=actionId,
        object_code=objectCode,
        item_code=itemCode,
        object_revision=objectRevision,
        target_qty=targetQty,
        canonical_digest=digest,
        idempotency_key=idempotencyKey,
        status="DRAFT",
        versions=versions,
        intent_summary=summary,
        created_time=now,
        updated_time=now,
    )
    session.add(intent)
    await session.flush()
    return intent


async def _ensureRun(
    session: AsyncSession,
    intent: Ont05Intent,
    *,
    organization: str,
    actorName: str,
    now,
) -> Ont05Run:
    run = (
        await session.execute(
            select(Ont05Run)
            .where(Ont05Run.run_id == intent.run_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if run is None:
        run = Ont05Run(
            run_id=intent.run_id,
            intent_id=intent.intent_id,
            execution_id=intent.execution_id,
            step_id=intent.step_id,
            attempt=intent.attempt or 0,
            organization_code=organization,
            operator=actorName,
            object_code=intent.object_code,
            item_code=intent.item_code,
            action_id=intent.action_id,
            status="DRY_RUN",
            created_time=now,
            updated_time=now,
        )
        session.add(run)
    return run


class Ont05DryRunService:
    """只读试算：解析身份/组织 → 只读函数 → 规则 → 权威预览。"""

    async def dryRun(
        self,
        session: AsyncSession,
        payload: ActionDryRunRequest,
        currentUser: CurrentUser,
    ) -> ActionDecisionRead:
        assertSandboxEnabled()
        actor = await loadActorFresh(session, currentUser)
        identity = currentOnt05ExecutionIdentity()
        objectCode, itemCode, actionId = normalizeCodes(
            objectCode=payload.object_code,
            itemCode=payload.item_code,
            actionId=payload.action_id,
        )
        instance = await loadInstance(
            session,
            organization=actor.organization,
            objectCode=objectCode,
            itemCode=itemCode,
        )
        ctx = await resolveCapabilityContext(
            session, objectCode=objectCode, actionId=actionId
        )
        reason = ctx.unavailableReason()
        if reason is not None:
            raise ConflictError(
                "动作或其依赖能力当前不可用",
                details={"code": reason},
            )
        requireRole(
            actor,
            list(ctx.actionBinding.allowed_roles or []),
            reason=REASON_ROLE_NOT_ALLOWED,
        )
        if (
            payload.binding_version is not None
            and payload.binding_version != ctx.actionBinding.revision
        ):
            raise ConflictError(
                "绑定版本已变化，请刷新",
                details={"code": REASON_VERSION_MISMATCH},
            )
        if (
            payload.tool_version is not None
            and payload.tool_version != ctx.actionCapability.version
        ):
            raise ConflictError(
                "工具版本已变化，请刷新",
                details={"code": REASON_VERSION_MISMATCH},
            )
        params = canonicalParams(
            payload.params, ctx.actionCapability.params_schema or {}
        )
        authoritative = readAvailableQty(instance.quantity)
        if "quantity" in params:
            requested = Decimal(params["quantity"])
            if requested != authoritative:
                raise ConflictError(
                    "参数与权威值不一致（篡改拒绝）",
                    details={"code": REASON_TAMPERED_PARAMETER},
                )
        conclusion, ruleReason = evaluateRule(
            instance.quantity, instance.status
        )
        versions = ctx.versions()
        summary = buildIntentSummary(
            organization=actor.organization,
            operator=actor.username,
            objectCode=objectCode,
            itemCode=itemCode,
            objectRevision=int(instance.revision),
            targetQty=authoritative,
            params=params,
            versions=versions,
            ruleConclusion=conclusion,
        )
        digest = digestSummary(summary)
        now = ont05_clock.now()
        await _invalidateStalePreviews(
            session,
            organization=actor.organization,
            objectCode=objectCode,
            itemCode=itemCode,
            actionId=actionId,
            currentDigest=digest,
        )
        intent = await _findOrCreateIntent(
            session,
            actorName=actor.username,
            organization=actor.organization,
            objectCode=objectCode,
            itemCode=itemCode,
            actionId=actionId,
            objectRevision=int(instance.revision),
            targetQty=authoritative,
            digest=digest,
            versions=versions,
            summary=summary,
            now=now,
            identity=identity,
        )
        previewIdStr = newId()
        preview = Ont05Preview(
            preview_id=previewIdStr,
            execution_id=intent.execution_id,
            intent_id=intent.intent_id,
            organization_code=actor.organization,
            operator=actor.username,
            object_code=objectCode,
            item_code=itemCode,
            action_id=actionId,
            object_revision=int(instance.revision),
            target_qty=authoritative,
            requested_qty=normalizeQty(
                params.get("quantity", authoritative)
            ),
            canonical_digest=digest,
            rule_version=int(ctx.ruleCapability.version),
            function_version=int(ctx.functionCapability.version),
            action_version=int(ctx.actionCapability.version),
            binding_version=int(ctx.actionBinding.revision),
            rule_conclusion=conclusion,
            failure_reason=ruleReason,
            status="VALID" if conclusion == "PASS" else "INVALIDATED",
            intent_summary=summary,
            created_time=now,
            expires_at=now + timedelta(seconds=PREVIEW_TTL_SECONDS),
        )
        session.add(preview)
        intent.preview_id = previewIdStr
        intent.updated_time = now
        run = await _ensureRun(
            session,
            intent,
            organization=actor.organization,
            actorName=actor.username,
            now=now,
        )
        redacted = redactRefs(
            organization=actor.organization,
            objectCode=objectCode,
            itemCode=itemCode,
            actor=actor.username,
        )
        if conclusion == "PASS":
            run.status = "DRY_RUN"
            run.reason_code = None
            await appendRunEvent(
                session,
                runId=run.run_id,
                stage="DRY_RUN",
                outcome="PASS",
                reasonCode=None,
                versions=versions,
                redactedRefs=redacted,
                now=now,
            )
        else:
            run.status = "BLOCKED"
            run.reason_code = ruleReason
            run.finished_time = now
            await appendRunEvent(
                session,
                runId=run.run_id,
                stage="BLOCKED",
                outcome="FAIL",
                reasonCode=ruleReason,
                versions=versions,
                redactedRefs=redacted,
                now=now,
            )
        run.updated_time = now
        await session.commit()
        return _decision(
            executionId=intent.execution_id,
            runId=run.run_id,
            intentId=intent.intent_id,
            previewId=previewIdStr,
            decision="ALLOW" if conclusion == "PASS" else "REJECTED",
            reasonCode=ruleReason,
            summary=summary,
            versions=versions,
            targetQty=authoritative,
            ruleConclusion=conclusion,
            status=preview.status,
            expiresAt=preview.expires_at,
            stepId=intent.step_id,
            attempt=intent.attempt or 0,
            organization=actor.organization,
        )
