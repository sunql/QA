"""GOV-01 · V1.5.2 —— 问题**详情上下文**（原运行 / 复检结果 / 反馈回链）。

给 ``GET /api/v1/governance/quality/issues/{issueId}`` 补齐 B4 主责要求的四件事：

1. **获准的原运行**：只从**显式标识**取（问题证据里的 ``executionId``，或
   ``answer:<executionId>`` 键且 ``ai_application_run`` **确实存在**该执行）——
   查不到就返回 ``None``，不拿 Wiki 结论键或对象名去猜运行；
2. **版本 / 责任人 / 原因**：版本 = 问题自身 ``version_key``；责任人 = 台账
   ``responsible_user``；原因 = 规则标题 + 处置建议（均标识级，不含正文）；
3. **复检结果**：从**事件流水**取最近一次复检结论（``NOT_HIT`` / ``STILL_HIT`` /
   ``NOT_RUN`` / ``ERROR``）；「未运行 / 出错」如实保留 ⇒ 不把未知当通过；
4. **反馈回链（admin-only）**：反馈闭环是 admin 治理面 ⇒ 只给 admin 返回
   ``feedbackLinks``；普通用户即便能看到问题也**拿不到**案件号 / 案件状态。

⚠️ **授权前置**：本模块只在调用方已确认「问题对当前用户可见」后调用；
不可见问题由 API 层 404，不进入本模块。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import AiApplicationRun
from app.domain.gov_quality_models import (
    EVENT_IN_PROGRESS,
    EVENT_RECHECK_CLOSED,
    EVENT_REOPENED,
    EVENT_REVIEWED,
    GovQualityIssue,
    GovQualityIssueEvent,
)
from app.domain.ops_feedback_models import OpsFeedbackCase

from .linkage import (
    answerExecutionId,
    classifyIssueLink,
    explicitExecutionId,
    issueBackLink,
)

#: 复检结论取值（**未知/出错单列**，不折成通过）。
RECHECK_NOT_HIT = "NOT_HIT"
RECHECK_STILL_HIT = "STILL_HIT"
RECHECK_NOT_RUN = "NOT_RUN"
RECHECK_ERROR = "ERROR"


async def _runByExecution(
    session: AsyncSession, executionId: str
) -> AiApplicationRun | None:
    """按执行号取**最新**一条应用运行记录（没有 ⇒ ``None``）。"""
    result = await session.execute(
        select(AiApplicationRun)
        .where(AiApplicationRun.execution_id == executionId)
        .order_by(AiApplicationRun.id.desc())
        .limit(1)
    )
    return result.scalars().first()


async def sourceRunForIssue(
    session: AsyncSession, issue: GovQualityIssue
) -> dict[str, Any] | None:
    """问题的**获准原运行**（标识级；无法确认 ⇒ ``None``，不伪造）。

    - 证据里显式写了执行号 ⇒ 以它为执行号（运行行不存在时 runId 留空）；
    - 否则若对象键是 ``answer:<code>`` 且 ``ai_application_run`` 有该执行号
      ⇒ 以它为执行号（**必须命中运行行**，避免把 Wiki 结论键误当执行号）。
    """
    executionId = explicitExecutionId(issue)
    run: AiApplicationRun | None = None
    if executionId is not None:
        run = await _runByExecution(session, executionId)
    else:
        candidate = answerExecutionId(issue.object_key)
        if candidate is not None:
            run = await _runByExecution(session, candidate)
            if run is not None:
                executionId = candidate
    if executionId is None:
        return None
    if run is None:
        return {
            "executionId": executionId,
            "runId": None,
            "appKey": None,
            "versionNo": None,
            "sessionId": None,
        }
    return {
        "executionId": executionId,
        "runId": run.run_id,
        "appKey": run.app_key,
        "versionNo": run.version_no,
        "sessionId": run.session_id,
    }


def _recheckOutcome(event: GovQualityIssueEvent) -> str | None:
    """事件 → 复检结论（不是复检事件 ⇒ ``None``）。"""
    detail = event.detail if isinstance(event.detail, dict) else {}
    if event.event_type == EVENT_RECHECK_CLOSED:
        return RECHECK_NOT_HIT
    if event.event_type == EVENT_REOPENED:
        return RECHECK_STILL_HIT
    if event.event_type == EVENT_IN_PROGRESS and detail.get("recheck") == "STILL_HIT":
        return RECHECK_STILL_HIT
    if event.event_type == EVENT_REVIEWED:
        value = detail.get("recheck")
        if value in (RECHECK_NOT_RUN, RECHECK_ERROR):
            return value
    return None


async def lastRecheckForIssue(
    session: AsyncSession, issueId: int
) -> dict[str, Any] | None:
    """最近一次**复检结论**（取事件流水里最新一条复检事件；没有 ⇒ ``None``）。"""
    result = await session.execute(
        select(GovQualityIssueEvent)
        .where(GovQualityIssueEvent.issue_id == issueId)
        .order_by(GovQualityIssueEvent.id)
    )
    latest: dict[str, Any] | None = None
    for event in result.scalars().all():
        outcome = _recheckOutcome(event)
        if outcome is None:
            continue
        latest = {
            "outcome": outcome,
            "eventType": event.event_type,
            "batchNo": event.batch_no,
            "actor": event.actor,
            "checkedAt": event.created_time,
        }
    return latest


async def feedbackLinksForIssue(
    session: AsyncSession,
    issue: GovQualityIssue,
    *,
    executionId: str | None,
) -> list[dict[str, Any]]:
    """问题 → 反馈案件回链（**仅 admin 调用**；按执行号精确匹配，不按标题）。"""
    if executionId is None:
        return []
    result = await session.execute(
        select(OpsFeedbackCase)
        .where(OpsFeedbackCase.execution_id == executionId)
        .order_by(OpsFeedbackCase.id)
    )
    links: list[dict[str, Any]] = []
    for case in result.scalars().all():
        classification = classifyIssueLink(
            issue,
            executionId=case.execution_id,
            caseId=case.id,
            objectKey=f"answer:{case.execution_id}",
        )
        links.append(
            {
                "caseId": case.id,
                "feedbackId": case.feedback_id,
                "executionId": case.execution_id,
                "state": case.state,
                "relation": classification["relation"],
                "versionMatch": classification["versionMatch"],
            }
        )
    return links


async def buildIssueContext(
    session: AsyncSession,
    issue: GovQualityIssue,
    *,
    isAdmin: bool,
) -> dict[str, Any]:
    """组装问题详情上下文（调用方须已通过可见性校验）。"""
    sourceRun = await sourceRunForIssue(session, issue)
    lastRecheck = await lastRecheckForIssue(session, issue.id)
    # 反馈回链用**候选执行号**（显式证据优先，其次 answer:<executionId> 对象键）：
    # 即使运行行缺失，只要反馈案件按精确执行号命中，admin 仍可回链（标识级）。
    candidateExecutionId = explicitExecutionId(issue) or answerExecutionId(
        issue.object_key
    )
    feedbackLinks = (
        await feedbackLinksForIssue(
            session,
            issue,
            executionId=candidateExecutionId,
        )
        if isAdmin
        else []
    )
    return {
        "sourceRun": sourceRun,
        "lastRecheck": lastRecheck,
        "feedbackLinks": feedbackLinks,
        "backLink": issueBackLink(issue),
    }


__all__ = [
    "RECHECK_ERROR",
    "RECHECK_NOT_HIT",
    "RECHECK_NOT_RUN",
    "RECHECK_STILL_HIT",
    "buildIssueContext",
    "feedbackLinksForIssue",
    "lastRecheckForIssue",
    "sourceRunForIssue",
]
