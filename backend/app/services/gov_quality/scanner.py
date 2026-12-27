"""GOV-01 · **扫描编排**：去重、派发、复检关单、复发追溯。

一个批次做四件事
----------------
1. **按类跑检查**（``checks.runCategoryCheck``）⇒ 每类拿到
   ``OK / FINDINGS / NOT_RUN / ERROR`` 四态 + 发现列表。
2. **去重落账**：发现的去重键 = ``(object_key, rule_key, version_key)``
   ⇒ **同一对象同规则同版本重复扫描不产生第二条问题、也不重复派发**。
3. **复检关单**：本批次**跑过**的类别里，上次报过、这次没再报的问题
   ⇒ 关单（``CLOSED``）并写**关闭证据**（批次号 + 类别 + 规则）。
4. **复发追溯**：已关单的问题再次命中 ⇒ **重开**（``OPEN``）并写
   ``REOPENED`` 事件 ⇒ **前序历史保留**（事件流水只追加）。

⚠️ **超时不记零**
----------------
某类检查 ``NOT_RUN`` / ``ERROR`` ⇒ 该类的问题**既不关单也不刷新**
（本批次没查 ⇒ 无从判断它是否已修复）⇒ 「问题」与「未知」严格分开。

⚠️ **只写自己的台账
------------------
本模块只写 ``gov_quality_*`` 三张表 ⇒ **不批量改业务数据**（T08 要求）。

⚠️ **只保存必要标识
------------------
落账时 ``evidence`` 直接来自检查器的**标识级**证据 ⇒ 不复制受限正文。
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import NotFoundError, ValidationError
from app.domain.gov_quality_models import (
    EVENT_ACKNOWLEDGED,
    EVENT_DETECTED,
    EVENT_IN_PROGRESS,
    EVENT_RECHECK_CLOSED,
    EVENT_REOPENED,
    EVENT_RESOLVED,
    EVENT_REVIEWED,
    SCAN_COMPLETED,
    SCAN_FAILED,
    SCAN_PARTIAL,
    STATUS_CLOSED,
    STATUS_IN_PROGRESS,
    STATUS_OPEN,
    STATUS_RESOLVED,
    GovQualityIssue,
    GovQualityIssueEvent,
    GovQualityScanBatch,
)
from app.domain.ops_feedback_models import OpsFeedbackCase

from .checks import CategoryResult, Finding, runCategoryCheck
from .linkage import (
    executionVersionKey,
    explicitCaseId,
    explicitExecutionId,
)
from .rule_catalog import (
    CATEGORY_ORDER,
    CHECK_STATE_ERROR,
    CHECK_STATE_FINDINGS,
    CHECK_STATE_NOT_RUN,
    CHECK_STATE_OK,
    RULE_CATEGORY_BY_KEY,
    RULES_BY_KEY,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ScanOutcome:
    """一次扫描的**结果摘要**（不可变）。"""

    batchNo: str
    status: str
    categoryStates: dict[str, dict[str, Any]]
    counts: dict[str, int]

    @property
    def created(self) -> int:
        """本批次**新建**的问题数（= 派发数）。"""
        return int(self.counts.get("created", 0))

    @property
    def refreshed(self) -> int:
        """本批次**重复命中**（未新建）的问题数。"""
        return int(self.counts.get("refreshed", 0))

    @property
    def closed(self) -> int:
        """本批次**复检关单**的问题数。"""
        return int(self.counts.get("closed", 0))

    @property
    def reopened(self) -> int:
        """本批次**复发重开**的问题数。"""
        return int(self.counts.get("reopened", 0))


def newBatchNo(now: datetime | None = None) -> str:
    """生成批次号（``GOV-<日期>-<短随机>``）。

    ⚠️ 含随机段 ⇒ **同一天多次扫描不撞号**（批次号是台账里的引用键）。
    """
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%d")
    return f"GOV-{stamp}-{uuid.uuid4().hex[:6]}"


def _dedupKey(finding: Finding) -> tuple[str, str, str]:
    """发现的去重键（对象 + 规则 + 版本）。"""
    return (finding.objectKey, finding.ruleKey, finding.versionKey)


async def runScan(
    session: AsyncSession,
    *,
    actor: str,
    categories: Iterable[str] | None = None,
) -> ScanOutcome:
    """跑一次**全量（或指定类别）扫描**并落账。"""
    batchNo = newBatchNo()
    wanted = tuple(categories) if categories is not None else CATEGORY_ORDER

    categoryResults: list[CategoryResult] = []
    for category in wanted:
        categoryResults.append(await runCategoryCheck(session, category))

    counts = await _applyFindings(
        session, batchNo=batchNo, actor=actor, results=categoryResults
    )

    status = _batchStatus(categoryResults)
    categoryStates = {
        result.category: {
            "state": result.state,
            "issueCount": result.issueCount,
            "detail": result.detail,
        }
        for result in categoryResults
    }
    session.add(
        GovQualityScanBatch(
            batch_no=batchNo,
            actor=actor,
            started_at=datetime.now(UTC),
            finished_at=datetime.now(UTC),
            status=status,
            category_states=categoryStates,
            issue_counts=counts,
        )
    )
    await session.commit()
    return ScanOutcome(
        batchNo=batchNo,
        status=status,
        categoryStates=categoryStates,
        counts=counts,
    )


def _batchStatus(results: list[CategoryResult]) -> str:
    """批次终态：任一类出错 ⇒ ``PARTIAL``；全错 ⇒ ``FAILED``。"""
    states = {result.state for result in results}
    if not states:
        return SCAN_FAILED
    if states <= {CHECK_STATE_ERROR}:
        return SCAN_FAILED
    if states & {CHECK_STATE_ERROR, CHECK_STATE_NOT_RUN}:
        return SCAN_PARTIAL
    return SCAN_COMPLETED


async def _applyFindings(
    session: AsyncSession,
    *,
    batchNo: str,
    actor: str,
    results: list[CategoryResult],
) -> dict[str, int]:
    """把发现落账 + 关单 + 复发重开，返回对账计数。"""
    counts = {"created": 0, "refreshed": 0, "closed": 0, "reopened": 0}

    # 本批次**跑过**的类别（⇒ 其问题可判「是否已修复」）。
    ranCategories = {
        result.category
        for result in results
        if result.state in (CHECK_STATE_OK, CHECK_STATE_FINDINGS)
    }

    foundKeys: set[tuple[str, str, str]] = set()
    findingsByKey: dict[tuple[str, str, str], Finding] = {}
    for result in results:
        if result.state != CHECK_STATE_FINDINGS:
            continue
        for finding in result.findings:
            key = _dedupKey(finding)
            foundKeys.add(key)
            findingsByKey.setdefault(key, finding)

    # 现有问题：逐条对齐（新建 / 刷新 / 关单 / 重开）。
    #
    # ⚠️ **必须取全部问题（含已关单的）**：去重键 ``(object, rule, version)``
    # 上有**唯一约束** ⇒ 若只取「未关闭」的，已关单的问题复发时会**撞唯一约束**
    # （而不是「重开」）⇒ 取全量才能把复发变成「重开 + 留痕」。
    existing = await _allIssues(session)
    existingByKey = {
        (issue.object_key, issue.rule_key, issue.version_key): issue
        for issue in existing
    }

    for key, finding in findingsByKey.items():
        issue = existingByKey.get(key)
        if issue is None:
            await _createIssue(session, batchNo=batchNo, actor=actor, finding=finding)
            counts["created"] += 1
            continue
        if issue.status == STATUS_CLOSED:
            # 复发：重开并留痕（前序事件仍在流水里）。
            issue.status = STATUS_OPEN
            issue.last_seen_at = datetime.now(UTC)
            issue.last_batch_no = batchNo
            issue.occurrence_count += 1
            issue.closed_at = None
            issue.close_evidence = None
            session.add(
                GovQualityIssueEvent(
                    issue_id=issue.id,
                    event_type=EVENT_REOPENED,
                    batch_no=batchNo,
                    actor=actor,
                    detail={"ruleKey": finding.ruleKey, "objectKey": finding.objectKey},
                )
            )
            counts["reopened"] += 1
            continue
        # 重复命中：**不新建、不重复派发**，只刷新最近命中时间。
        issue.last_seen_at = datetime.now(UTC)
        issue.last_batch_no = batchNo
        issue.occurrence_count += 1
        counts["refreshed"] += 1

    # 关单：本批次跑过、但这次没再报的问题 ⇒ 已修复 ⇒ 复检通过。
    for key, issue in existingByKey.items():
        if key in foundKeys:
            continue
        if issue.status == STATUS_CLOSED:
            continue  # 已关单的不重复关单
        category = RULE_CATEGORY_BY_KEY.get(issue.rule_key)
        if category is None or category not in ranCategories:
            # 本类没跑（或跑失败）⇒ **不记零、不关单**。
            continue
        issue.status = STATUS_CLOSED
        issue.closed_at = datetime.now(UTC)
        issue.close_evidence = {
            "batchNo": batchNo,
            "category": category,
            "ruleKey": issue.rule_key,
            "objectKey": issue.object_key,
            "versionKey": issue.version_key,
            "checkedAt": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        session.add(
            GovQualityIssueEvent(
                issue_id=issue.id,
                event_type=EVENT_RECHECK_CLOSED,
                batch_no=batchNo,
                actor=actor,
                detail=issue.close_evidence,
            )
        )
        counts["closed"] += 1

    await session.flush()
    return counts


async def _createIssue(
    session: AsyncSession,
    *,
    batchNo: str,
    actor: str,
    finding: Finding,
) -> GovQualityIssue:
    """新建问题 + 写 ``DETECTED`` 事件（= **派发**，只发生一次）。"""
    spec = RULES_BY_KEY.get(finding.ruleKey)
    now = datetime.now(UTC)
    issue = GovQualityIssue(
        object_key=finding.objectKey,
        object_kind=spec.objectKind if spec else "unknown",
        rule_key=finding.ruleKey,
        category=spec.category if spec else "unknown",
        version_key=finding.versionKey,
        severity=spec.severity if spec else "MEDIUM",
        title=spec.title if spec else finding.ruleKey,
        owner=finding.owner,
        responsible_user=finding.responsibleUser,
        status=STATUS_OPEN,
        first_seen_at=now,
        last_seen_at=now,
        occurrence_count=1,
        first_batch_no=batchNo,
        last_batch_no=batchNo,
        evidence=finding.evidence,
    )
    session.add(issue)
    await session.flush()
    session.add(
        GovQualityIssueEvent(
            issue_id=issue.id,
            event_type=EVENT_DETECTED,
            batch_no=batchNo,
            actor=actor,
            detail={"ruleKey": finding.ruleKey, "objectKey": finding.objectKey},
        )
    )
    return issue


async def _allIssues(session: AsyncSession) -> list[GovQualityIssue]:
    """取**全部**问题（含已关单）—— 复发比对要看到已关单的行。

    ⚠️ 关单判定只看「本批次跑过、且这次没再报」的**未关闭**问题；
    已关单的问题再次命中时走「重开」分支（不是再关一次）。
    """
    result = await session.execute(select(GovQualityIssue))
    return list(result.scalars().all())


async def acknowledgeIssue(
    session: AsyncSession,
    *,
    issueId: int,
    actor: str,
    responsibleUser: str | None = None,
    owner: str | None = None,
) -> GovQualityIssue:
    """**认领 / 派单**：挂责任人 + 状态转 ``IN_PROGRESS``。

    ⚠️ 认领是**写动作** ⇒ 调用方必须先过 ACL（见 ``api`` 层）。
    """
    issue = await _issueById(session, issueId)
    issue.status = STATUS_IN_PROGRESS
    if responsibleUser:
        issue.responsible_user = responsibleUser
    if owner:
        issue.owner = owner
    session.add(
        GovQualityIssueEvent(
            issue_id=issue.id,
            event_type=EVENT_ACKNOWLEDGED,
            actor=actor,
            detail={
                "responsibleUser": issue.responsible_user,
                "owner": issue.owner,
            },
        )
    )
    await session.commit()
    return issue


async def resolveIssue(
    session: AsyncSession,
    *,
    issueId: int,
    actor: str,
    note: str = "",
) -> GovQualityIssue:
    """**提交整改**：状态转 ``RESOLVED``（待复检）。

    ⚠️ ``RESOLVED`` **不等于** ``CLOSED`` —— 关单只由**复检**（扫描不再命中）
    发生 ⇒ 「整改」与「复检通过」两件事在台账上分得开。
    """
    issue = await _issueById(session, issueId)
    issue.status = STATUS_RESOLVED
    session.add(
        GovQualityIssueEvent(
            issue_id=issue.id,
            event_type=EVENT_RESOLVED,
            actor=actor,
            detail={"note": note[:500]} if note else None,
        )
    )
    await session.commit()
    return issue


async def recheckIssue(
    session: AsyncSession,
    *,
    issueId: int,
    actor: str,
) -> GovQualityIssue:
    """**单条复检**：重跑该问题所属类别的检查，只看这条问题是否仍命中。

    - 仍命中 ⇒ 状态不变（记一条 ``RECHECKED`` 事件留痕）；
    - 不再命中 ⇒ 关单并写关闭证据（与批次复检同一口径）。

    ⚠️ 本类检查若 ``NOT_RUN`` / ``ERROR`` ⇒ **不关单**（超时不记零）。
    """
    issue = await _issueById(session, issueId)
    category = RULE_CATEGORY_BY_KEY.get(issue.rule_key)
    if category is None:
        raise ValueError(f"unknown rule key: {issue.rule_key}")
    result = await runCategoryCheck(session, category)
    if result.state not in (CHECK_STATE_OK, CHECK_STATE_FINDINGS):
        # 未运行 / 出错 ⇒ 无从判断 ⇒ **保持原状**（不记零、不关单）。
        # 记一条 ``REVIEWED`` 事件留痕（「复检尝试过，但本类不可用」）。
        session.add(
            GovQualityIssueEvent(
                issue_id=issue.id,
                event_type=EVENT_REVIEWED,
                actor=actor,
                detail={"recheck": result.state, "category": category},
            )
        )
        await session.commit()
        return issue
    stillHit = any(
        (finding.objectKey, finding.ruleKey, finding.versionKey)
        == (issue.object_key, issue.rule_key, issue.version_key)
        for finding in result.findings
    )
    if stillHit:
        issue.last_seen_at = datetime.now(UTC)
        if issue.status == STATUS_CLOSED:
            # **复发**（关单后再次命中）⇒ 重开并留痕（前序历史保留）。
            # ⚠️ 与批次扫描口径一致（``_applyFindings`` 的重开分支）：状态回
            # ``OPEN``、清掉关闭时间与关闭证据、命中次数 +1、写 ``REOPENED``。
            issue.status = STATUS_OPEN
            issue.closed_at = None
            issue.close_evidence = None
            issue.occurrence_count += 1
            session.add(
                GovQualityIssueEvent(
                    issue_id=issue.id,
                    event_type=EVENT_REOPENED,
                    actor=actor,
                    detail={
                        "recheck": "STILL_HIT",
                        "category": category,
                        "ruleKey": issue.rule_key,
                        "objectKey": issue.object_key,
                    },
                )
            )
        else:
            # ⚠️ 「已整改待复检」（``RESOLVED``）复检仍命中 ⇒ **退回整改中**：
            # 整改未通过复检不得停在「待复检」（V1.5.2 L3.04「仍错保持开放」）。
            if issue.status == STATUS_RESOLVED:
                issue.status = STATUS_IN_PROGRESS
            session.add(
                GovQualityIssueEvent(
                    issue_id=issue.id,
                    event_type=EVENT_IN_PROGRESS,
                    actor=actor,
                    detail={"recheck": "STILL_HIT", "category": category},
                )
            )
    else:
        issue.status = STATUS_CLOSED
        issue.closed_at = datetime.now(UTC)
        issue.close_evidence = {
            "recheck": "NOT_HIT",
            "category": category,
            "ruleKey": issue.rule_key,
            "objectKey": issue.object_key,
            "versionKey": issue.version_key,
            "checkedAt": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        session.add(
            GovQualityIssueEvent(
                issue_id=issue.id,
                event_type=EVENT_RECHECK_CLOSED,
                actor=actor,
                detail=issue.close_evidence,
            )
        )
    await session.commit()
    return issue


async def confirmIssueLink(
    session: AsyncSession,
    *,
    issueId: int,
    actor: str,
    caseId: int,
    executionId: str | None = None,
) -> GovQualityIssue:
    """**人工确认整改关联**（admin）：把问题显式绑定到可核的反馈案件。

    ⚠️ 只接受**可核**的关联：
    - 反馈案件必须存在；
    - 显式执行号（若有）必须与案件执行号一致；
    - 问题对象键（``answer:<executionId>``）或显式执行号必须命中案件执行；
    - 问题版本键必须等于该执行的答案版本（``versionMatch``）。
    任一不满足 ⇒ ``404`` / ``422``，**不误配、不写证据**。

    ⚠️ 只写 ``gov_quality_issue.evidence`` 的**新 dict 副本**（显式执行号 / 案件号 /
    确认人 / 确认时间）+ 追加 ``REVIEWED`` 事件（``detail.linkConfirm``）；
    **不改问题状态**、不删历史；重复确认幂等（不重复写事件）。
    """
    issue = await session.get(GovQualityIssue, issueId)
    if issue is None:
        raise NotFoundError(f"质量问题不存在：{issueId}")
    case = await session.get(OpsFeedbackCase, caseId)
    if case is None:
        raise NotFoundError(f"反馈案件不存在：{caseId}")
    normalizedExec = executionId.strip() if isinstance(executionId, str) else None
    if normalizedExec and normalizedExec != case.execution_id:
        raise ValidationError(
            "执行号与反馈案件不一致，不能确认整改关联",
            details={"code": "LINK_EXECUTION_MISMATCH", "caseId": caseId},
        )
    relatedExec = explicitExecutionId(issue)
    if relatedExec is not None and relatedExec != case.execution_id:
        raise ValidationError(
            "问题证据里的执行号与反馈案件不一致，不能确认整改关联",
            details={"code": "LINK_EXECUTION_MISMATCH", "caseId": caseId},
        )
    if (
        issue.object_key != f"answer:{case.execution_id}"
        and relatedExec != case.execution_id
    ):
        raise ValidationError(
            "问题与反馈案件不是同一对象，不能确认整改关联",
            details={"code": "LINK_OBJECT_MISMATCH", "caseId": caseId},
        )
    if issue.version_key not in (
        executionVersionKey(case.execution_id),
        case.execution_id,
    ):
        raise ValidationError(
            "问题版本与本次执行不一致，不能确认整改关联",
            details={"code": "LINK_VERSION_MISMATCH", "caseId": caseId},
        )
    alreadyConfirmed = (
        relatedExec == case.execution_id
        and explicitCaseId(issue) == case.id
    )
    if not alreadyConfirmed:
        existingEvidence = issue.evidence if isinstance(issue.evidence, dict) else {}
        issue.evidence = {
            **existingEvidence,
            "executionId": case.execution_id,
            "feedbackCaseId": case.id,
            "linkConfirmedBy": actor,
            "linkConfirmedAt": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        session.add(
            GovQualityIssueEvent(
                issue_id=issue.id,
                event_type=EVENT_REVIEWED,
                batch_no=None,
                actor=actor,
                detail={
                    "linkConfirm": {
                        "caseId": case.id,
                        "executionId": case.execution_id,
                        "versionKey": issue.version_key,
                        "versionMatch": True,
                    }
                },
            )
        )
    await session.commit()
    return issue


async def _issueById(session: AsyncSession, issueId: int) -> GovQualityIssue:
    """按 id 取问题（不存在 ⇒ ``ValueError``）。"""
    issue = await session.get(GovQualityIssue, issueId)
    if issue is None:
        raise ValueError(f"issue not found: {issueId}")
    return issue


__all__ = [
    "ScanOutcome",
    "acknowledgeIssue",
    "confirmIssueLink",
    "newBatchNo",
    "recheckIssue",
    "resolveIssue",
    "runScan",
]
