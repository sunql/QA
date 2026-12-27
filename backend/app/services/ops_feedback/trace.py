"""OPS-01 · V1.5.2 —— 反馈追踪标识（反馈 → 问题 → 原题，供 B4 回链）。

本模块给出一条反馈闭环案件的**脱敏关联键**：

- **题目键** ``sampleKey``（首次反馈执行号）与 `questionKey`（同名别名）——
  同一道题的修复重放沿用同一个键；
- **执行号** ``executionId`` / ``replayExecutionId`` 与应用运行号 ``runId``
  （``ai_application_run.run_id``，存在时）；
- **回答对象键** ``answerObjectKey = answer:<executionId>``——与 GOV-01
  ``object_key`` 同一 ``<kind>:<code>`` 格式，B4 可直接用它建/查问题；
- **已关联的问题号**：按 ``answer:<executionId>`` 查 ``gov_quality_issue``
  （GOV-01 台账）⇒ 反馈 → 问题；问题的证据里保留原执行号 ⇒ 问题 → 原题。

⚠️ **只读、脱敏**：本模块不写库，不返回任何正文 / 用户备注原文；仅供
admin-only 的闭环读面消费。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import AiApplicationRun
from app.domain.gov_quality_models import GovQualityIssue
from app.domain.ops_feedback_models import OpsFeedbackCase
from app.services.gov_quality.linkage import (
    buildBackLink,
    classifyIssueLink,
    executionVersionKey,
)
from app.services.gov_quality.object_key import answerObjectKey
from app.services.ops_metrics.facts import explicitDegradation

#: 追踪协议版本（交 B4 的标识契约版本）。
TRACE_PROTOCOL_VERSION = "ops01-feedback-trace/v1"

#: 前端导航路径（反馈所在页 / 质量台账页）。
FEEDBACK_PATH = "/retrieval-evals"
QUALITY_PATH = "/data-quality?tab=governanceQuality"


async def _loadRun(
    session: AsyncSession, executionId: str
) -> tuple[str | None, Any]:
    """按执行号取应用运行号与结果（没有应用运行 ⇒ ``(None, None)``）。"""
    row = (
        await session.execute(
            select(AiApplicationRun.run_id, AiApplicationRun.result)
            .where(AiApplicationRun.execution_id == executionId)
            .order_by(AiApplicationRun.id)
            .limit(1)
        )
    ).first()
    if row is None:
        return None, None
    return row[0], row[1]


async def _linkedIssues(
    session: AsyncSession,
    objectKey: str,
    *,
    executionId: str,
    caseId: int,
) -> list[dict[str, Any]]:
    """按回答对象键取相关问题（标识级，不含正文）。

    ⚠️ **同对象命中不证明因果**（V1.5.2 · B4 核对结论）：同对象键只说明
    「可能相关」；只有问题证据里**显式**写了该执行号 / 该案件号才算
    「经确认的整改关联」（判定复用 ``gov_quality.linkage.classifyIssueLink``，
    两端共用一把尺子）。``versionMatch`` 标出是否本次执行的答案版本
    ⇒ 同对象**另一版本**的问题只列为可能相关，不会被误挂。
    """
    rows = (
        (
            await session.execute(
                select(GovQualityIssue)
                .where(GovQualityIssue.object_key == objectKey)
                .order_by(GovQualityIssue.id)
            )
        )
        .scalars()
        .all()
    )
    linked: list[dict[str, Any]] = []
    for issue in rows:
        link = classifyIssueLink(
            issue,
            executionId=executionId,
            caseId=caseId,
            objectKey=objectKey,
        )
        linked.append(
            {
                "id": issue.id,
                "ruleKey": issue.rule_key,
                "status": issue.status,
                "title": issue.title,
                "versionKey": issue.version_key,
                "owner": issue.owner,
                "relation": link["relation"],
                "versionMatch": link["versionMatch"],
                "matchedBy": link["matchedBy"],
            }
        )
    return linked


async def buildCaseTrace(
    session: AsyncSession, case: OpsFeedbackCase
) -> dict[str, Any]:
    """构建一条案件的追踪负载（不可变新对象；脱敏）。"""
    runId, runResult = await _loadRun(session, case.execution_id)
    degradationKnown, degradationDegraded, reasons = explicitDegradation(runResult)
    objectKey = answerObjectKey(case.execution_id)
    linkedIssues = await _linkedIssues(
        session, objectKey, executionId=case.execution_id, caseId=case.id
    )
    return {
        "protocolVersion": TRACE_PROTOCOL_VERSION,
        "caseId": case.id,
        "state": case.state,
        "identifiers": {
            "sampleKey": case.sample_key,
            "questionKey": case.sample_key,
            "feedbackId": case.feedback_id,
            "executionId": case.execution_id,
            "sessionId": case.session_id,
            "runId": runId,
            "answerObjectKey": objectKey,
            "replayOfCaseId": case.replay_of_case_id,
            "replayExecutionId": case.replay_execution_id,
        },
        "attribution": {
            "attribution": case.attribution,
            "ownerPackage": case.owner_package,
            "firstFailureNote": case.first_failure_note,
        },
        "degradation": {
            "known": degradationKnown,
            "degraded": degradationDegraded if degradationKnown else None,
            "reasons": list(reasons),
        },
        "linkedIssues": linkedIssues,
        "navigation": {
            "feedbackPath": FEEDBACK_PATH,
            "qualityPath": QUALITY_PATH,
            "originalExecutionId": case.execution_id,
            # B4 回链参数（``gov01-quality-link/v1``；两端共用，由 B4 维护口径）。
            "backLink": buildBackLink(
                objectKey=objectKey,
                versionKey=executionVersionKey(case.execution_id),
                executionId=case.execution_id,
                caseId=case.id,
            ),
        },
    }


__all__ = [
    "FEEDBACK_PATH",
    "QUALITY_PATH",
    "TRACE_PROTOCOL_VERSION",
    "buildCaseTrace",
]
