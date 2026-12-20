"""ONT-05 运行追踪与中断恢复（T07：脱敏时间线 + 复查撤销 / 禁用）。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import NotFoundError, PermissionDeniedError
from app.domain.ont05_models import (
    Ont05Grant,
    Ont05Intent,
    Ont05Preview,
    Ont05Run,
    Ont05RunEvent,
)
from app.schemas.ontology_actions import RunDetailRead, RunEventRead
from app.services import ont05_clock
from app.services.ont05_common import (
    ActorContext,
    appendRunEvent,
    assertActorStillAllowed,
    loadActorFresh,
    loadFreshOne,
    loadInstance,
    loadRun,
    normalizeQty,
    resolveCapabilityContext,
    writeAudit,
)
from app.services.ont05_policy import (
    REASON_GRANT_EXPIRED,
    REASON_GRANT_MISMATCH,
    REASON_GRANT_NOT_APPROVED,
    REASON_GRANT_REJECTED,
    REASON_GRANT_REVOKED,
    REASON_OBJECT_CLOSED,
    REASON_OBJECT_REVISED,
    REASON_STATE_UNVERIFIABLE,
    REASON_VERSION_MISMATCH,
    assertSandboxEnabled,
    buildIntentSummary,
    digestSummary,
    evaluateRule,
    readAvailableQty,
    redactRefs,
)


async def _buildDetail(session: AsyncSession, run: Ont05Run) -> RunDetailRead:
    intent = await loadFreshOne(
        session, Ont05Intent, Ont05Intent.intent_id == run.intent_id
    )
    events = list(
        (
            await session.execute(
                select(Ont05RunEvent)
                .where(Ont05RunEvent.run_id == run.run_id)
                .order_by(Ont05RunEvent.seq)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    return RunDetailRead(
        runId=run.run_id,
        intentId=run.intent_id,
        executionId=run.execution_id,
        stepId=run.step_id,
        attempt=run.attempt or 0,
        organization=run.organization_code,
        status=run.status,
        reasonCode=run.reason_code,
        simulationId=intent.simulation_id if intent else None,
        grantId=intent.grant_id if intent else None,
        versions=(intent.versions or {}) if intent else {},
        events=[
            RunEventRead(
                seq=event.seq,
                stage=event.stage,
                outcome=event.outcome,
                reasonCode=event.reason_code,
                versions=event.versions or {},
                redactedRefs=event.redacted_refs or {},
                createdTime=event.created_time,
            )
            for event in events
        ],
        createdTime=run.created_time,
        updatedTime=run.updated_time,
        finishedTime=run.finished_time,
    )


class Ont05RunService:
    """按 runId 追溯唯一结果 / 失败原因；恢复未决请求（绝不盲重试）。"""

    async def getRunDetail(
        self, session: AsyncSession, runId: str, currentUser: CurrentUser
    ) -> RunDetailRead:
        assertSandboxEnabled()
        actor = await loadActorFresh(session, currentUser)
        run = await loadRun(session, runId)
        if run.organization_code != actor.organization:
            raise NotFoundError(
                "运行不存在", details={"code": "RUN_NOT_FOUND"}
            )
        return await _buildDetail(session, run)

    async def recover(
        self, session: AsyncSession, runId: str, currentUser: CurrentUser
    ) -> RunDetailRead:
        assertSandboxEnabled()
        actor = await loadActorFresh(session, currentUser)
        run = await loadRun(session, runId)
        if run.organization_code != actor.organization:
            raise NotFoundError(
                "运行不存在", details={"code": "RUN_NOT_FOUND"}
            )
        if (
            actor.username != run.operator
            and "admin" not in actor.roles
            and "ONT05_APPROVER" not in actor.roles
        ):
            raise PermissionDeniedError(
                "无权恢复该运行", details={"code": "RUN_FORBIDDEN"}
            )
        intent = await loadFreshOne(
            session, Ont05Intent, Ont05Intent.intent_id == run.intent_id,
            forUpdate=True,
        )
        if intent is None:
            raise NotFoundError("运行不存在", details={"code": "RUN_NOT_FOUND"})
        if intent.status != "CLAIMED":
            return await _buildDetail(session, run)
        reason = await self._recoverClaimed(session, run, intent, actor)
        now = ont05_clock.now()
        redacted = redactRefs(
            organization=run.organization_code,
            objectCode=run.object_code,
            itemCode=run.item_code,
            actor=actor.username,
        )
        if reason.casefold() == REASON_STATE_UNVERIFIABLE.casefold():
            intent.status = "FROZEN"
            run.status = "FROZEN"
        else:
            intent.status = "BLOCKED"
            run.status = "BLOCKED"
        intent.reason_code = reason
        intent.error_message = reason
        intent.updated_time = now
        run.reason_code = reason
        run.updated_time = now
        run.finished_time = now
        await appendRunEvent(
            session,
            runId=run.run_id,
            stage="RECOVER",
            outcome="FAIL",
            reasonCode=reason,
            versions=intent.versions or {},
            redactedRefs=redacted,
            now=now,
        )
        await writeAudit(
            session,
            organization=run.organization_code,
            actor=actor.username,
            action="RUN_RECOVERED",
            resourceType="RUN",
            resourceId=run.run_id,
            decision="DENY",
            reasonCode=reason,
            detail={"intentId": intent.intent_id, "versions": intent.versions or {}},
        )
        await session.commit()
        return await _buildDetail(session, run)

    async def _recoverClaimed(
        self,
        session: AsyncSession,
        run: Ont05Run,
        intent: Ont05Intent,
        actor: ActorContext,
    ) -> str:
        """返回阻断/冻结原因；任何情况下都不调用模拟处理器。"""
        ctx = await resolveCapabilityContext(
            session, objectCode=intent.object_code, actionId=intent.action_id
        )
        unavailable = ctx.unavailableReason()
        if unavailable is not None:
            return unavailable
        try:
            await assertActorStillAllowed(
                session,
                dbUserId=actor.dbUserId,
                expectedUsername=actor.username,
                expectedOrganization=actor.organization,
                allowedRoles=list(ctx.actionBinding.allowed_roles or []),
            )
        except PermissionDeniedError as exc:
            return str((exc.details or {}).get("code") or "ROLE_REVOKED")
        if not intent.grant_id:
            return REASON_GRANT_MISMATCH
        grant = await loadFreshOne(
            session, Ont05Grant, Ont05Grant.grant_id == intent.grant_id,
            forUpdate=True,
        )
        if grant is None or grant.organization_code != run.organization_code:
            return REASON_GRANT_MISMATCH
        if grant.canonical_digest != intent.canonical_digest:
            return REASON_GRANT_MISMATCH
        if grant.status == "REVOKED":
            return REASON_GRANT_REVOKED
        if grant.status == "REJECTED":
            return REASON_GRANT_REJECTED
        if grant.status == "EXPIRED" or grant.expires_at <= ont05_clock.now():
            grant.status = "EXPIRED"
            return REASON_GRANT_EXPIRED
        if grant.status != "APPROVED":
            return REASON_GRANT_NOT_APPROVED
        instance = await loadInstance(
            session,
            organization=intent.organization_code,
            objectCode=intent.object_code,
            itemCode=intent.item_code,
            forUpdate=True,
        )
        if instance.status != "OPEN":
            return REASON_OBJECT_CLOSED
        if int(instance.revision) != int(intent.object_revision):
            return REASON_OBJECT_REVISED
        authoritative = readAvailableQty(instance.quantity)
        if normalizeQty(authoritative) != normalizeQty(intent.target_qty):
            return REASON_OBJECT_REVISED
        versions = ctx.versions()
        if (
            grant.rule_version != versions["ruleVersion"]
            or grant.function_version != versions["functionVersion"]
            or grant.action_version != versions["actionVersion"]
            or grant.binding_version != versions["bindingVersion"]
            or grant.tool_version != versions["toolVersion"]
        ):
            return REASON_VERSION_MISMATCH
        conclusion, ruleReason = evaluateRule(instance.quantity, instance.status)
        if conclusion != "PASS":
            return ruleReason or "RULE_REJECTED"
        params = (intent.intent_summary or {}).get("params", {})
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
            return REASON_VERSION_MISMATCH
        # 授权与状态仍有效，但无法证明处理器是否已执行 ⇒ 冻结待核查（绝不盲重试）。
        if intent.preview_id:
            preview = await loadFreshOne(
                session, Ont05Preview, Ont05Preview.preview_id == intent.preview_id
            )
            if preview is not None and preview.status == "VALID":
                preview.status = "INVALIDATED"
        return REASON_STATE_UNVERIFIABLE
