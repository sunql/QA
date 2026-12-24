"""数据 / 本体 / 知识**质量联查**端点（GOV-01 · V1.5.1 B 线第三批）。

端点
----
- ``GET  /api/v1/governance/quality/rules``      规则清单（七类 × 规则）；
- ``POST /api/v1/governance/quality/scan``        发起一次扫描（**admin**）；
- ``GET  /api/v1/governance/quality/issues``      问题台账（按可见范围裁剪）；
- ``GET  /api/v1/governance/quality/issues/{id}`` 单条问题（含事件流水）；
- ``POST /api/v1/governance/quality/issues/{id}/acknowledge``  认领 / 派单；
- ``POST /api/v1/governance/quality/issues/{id}/resolve``      提交整改；
- ``POST /api/v1/governance/quality/issues/{id}/recheck``      单条复检；
- ``GET  /api/v1/governance/quality/summary``     汇总（**计数按可见范围**）；
- ``GET  /api/v1/governance/quality/trend``       趋势（按可见范围）。

⚠️ **权限口径**
--------------
- **读**：登录即可，但**只返回当前用户可见的问题**（owner-based ACL，见
  ``visibility.py``）⇒ **计数与明细同尺**，无法用差分反推隐藏对象。
- **写**（扫描 / 认领 / 整改 / 复检）：**admin** ⇒ 治理写动作不外泄。

⚠️ **未运行 ≠ 零问题**
---------------------
``GET /summary`` 的 ``categoryStates`` 逐类给出
``OK``（跑了零问题）/ ``FINDINGS``（跑了有问题）/ ``NOT_RUN``（没跑）/
``ERROR``（跑了出错）—— **没跑绝不会被显示成「零问题」**。

⚠️ **不改其他线契约**：本组端点**只写** ``gov_quality_*`` 三张自有表
⇒ 不批量改业务数据；其他线的接口语义一字不动。
"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.gov_quality_schemas import (
    GovQualityCategoryRead,
    GovQualityIssueEventRead,
    GovQualityIssueRead,
    GovQualityRuleRead,
    GovQualityScanBatchRead,
    GovQualityScanResultRead,
    GovQualitySummaryRead,
    GovQualityTrendRead,
)
from app.services.gov_quality import queries, scanner
from app.services.gov_quality.gate import scanEnabled
from app.services.gov_quality.rule_catalog import CATEGORY_TITLES, RULES
from app.services.gov_quality.visibility import isVisible

router = APIRouter(prefix="/governance/quality", tags=["governance-quality"])


def _toIssueRead(issue) -> GovQualityIssueRead:  # noqa: ANN001 -- ORM 行
    """ORM 行 → DTO（含「跳回有权维护页」的路由）。"""
    from app.services.gov_quality.rule_catalog import RULES_BY_KEY

    spec = RULES_BY_KEY.get(issue.rule_key)
    return GovQualityIssueRead(
        id=issue.id,
        object_key=issue.object_key,
        object_kind=issue.object_kind,
        rule_key=issue.rule_key,
        category=issue.category,
        category_title=CATEGORY_TITLES.get(issue.category, issue.category),
        version_key=issue.version_key,
        severity=issue.severity,
        title=issue.title,
        status=issue.status,
        owner=issue.owner,
        responsible_user=issue.responsible_user,
        first_seen_at=issue.first_seen_at,
        last_seen_at=issue.last_seen_at,
        occurrence_count=issue.occurrence_count,
        first_batch_no=issue.first_batch_no,
        last_batch_no=issue.last_batch_no,
        closed_at=issue.closed_at,
        close_evidence=issue.close_evidence,
        evidence=issue.evidence,
        maintenance_path=spec.maintenancePath if spec else "",
    )


@router.get("/rules", response_model=list[GovQualityRuleRead])
async def readQualityRules(
    _user: CurrentUser = Depends(getCurrentUser),
) -> list[GovQualityRuleRead]:
    """**规则清单**（七类逐条；含证据字段名、版本键取法、责任取法、处置建议）。"""
    return [
        GovQualityRuleRead(
            key=rule.key,
            category=rule.category,
            category_title=rule.categoryTitle,
            title=rule.title,
            severity=rule.severity,
            object_kind=rule.objectKind,
            version_of=rule.versionOf,
            evidence_fields=list(rule.evidenceFields),
            owner_from=rule.ownerFrom,
            remediation=rule.remediation,
            maintenance_path=rule.maintenancePath,
        )
        for rule in RULES
    ]


@router.post("/scan", response_model=GovQualityScanResultRead)
async def runQualityScan(
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> GovQualityScanResultRead:
    """发起一次**全量扫描**。

    ⚠️ 扫描**只读业务表**、**只写** ``gov_quality_*`` 台账 ⇒ 不批量改业务数据。
    ⚠️ 重复扫描**不重复派发**（同一对象同规则同版本只留一条问题）。

    ⚠️ **开关关闭 ⇒ 404**（``ENABLE_GOV_QUALITY_SCAN``，默认关）：
    这就是 C08「**暂停新增扫描**」的机制 ⇒ **读端点照常** ⇒ 问题台账、
    历史批次与原报告**一律保留**（关闭只停「新增扫描」，不动既有台账）。
    """
    if not scanEnabled():
        raise HTTPException(
            status_code=404, detail="quality scan is disabled"
        )
    outcome = await scanner.runScan(session, actor=_admin.userId)
    return GovQualityScanResultRead(
        batch_no=outcome.batchNo,
        status=outcome.status,
        category_states=outcome.categoryStates,
        counts=outcome.counts,
        created=outcome.created,
        refreshed=outcome.refreshed,
        closed=outcome.closed,
        reopened=outcome.reopened,
    )


@router.get("/issues", response_model=list[GovQualityIssueRead])
async def listQualityIssues(
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    category: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[GovQualityIssueRead]:
    """问题台账（**只返回当前用户可见的**问题）。"""
    issues, _total = await queries.listIssues(
        session, user, category=category, status=status, limit=limit, offset=offset
    )
    return [_toIssueRead(issue) for issue in issues]


@router.get("/issues/{issueId}", response_model=GovQualityIssueRead)
async def readQualityIssue(
    issueId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> GovQualityIssueRead:
    """单条问题（不可见 ⇒ 404，不泄露存在性）。"""
    issue = await queries.getIssue(session, user, issueId)
    if issue is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="quality issue not found")
    return _toIssueRead(issue)


@router.get("/issues/{issueId}/events", response_model=list[GovQualityIssueEventRead])
async def readQualityIssueEvents(
    issueId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> list[GovQualityIssueEventRead]:
    """问题的**状态流水**（关闭有证明 + 复发可追溯的证据）。"""
    events = await queries.issueEvents(session, user, issueId)
    if events is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="quality issue not found")
    return [
        GovQualityIssueEventRead(
            id=event.id,
            issue_id=event.issue_id,
            event_type=event.event_type,
            batch_no=event.batch_no,
            actor=event.actor,
            detail=event.detail,
            created_time=event.created_time,
        )
        for event in events
    ]


@router.post("/issues/{issueId}/acknowledge", response_model=GovQualityIssueRead)
async def acknowledgeQualityIssue(
    issueId: int,
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    responsible_user: Annotated[str | None, Query(max_length=100)] = None,
    owner: Annotated[str | None, Query(max_length=100)] = None,
) -> GovQualityIssueRead:
    """**认领 / 派单**（挂责任人，状态转整改中）。"""
    issue = await scanner.acknowledgeIssue(
        session,
        issueId=issueId,
        actor=_admin.userId,
        responsibleUser=responsible_user,
        owner=owner,
    )
    return _toIssueRead(issue)


@router.post("/issues/{issueId}/resolve", response_model=GovQualityIssueRead)
async def resolveQualityIssue(
    issueId: int,
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    note: Annotated[str, Query(max_length=500)] = "",
) -> GovQualityIssueRead:
    """**提交整改**（状态转「已整改待复检」—— 关单只由复检发生）。"""
    issue = await scanner.resolveIssue(
        session, issueId=issueId, actor=_admin.userId, note=note
    )
    return _toIssueRead(issue)


@router.post("/issues/{issueId}/recheck", response_model=GovQualityIssueRead)
async def recheckQualityIssue(
    issueId: int,
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
) -> GovQualityIssueRead:
    """**单条复检**：仍命中 ⇒ 保持原状；不再命中 ⇒ 关单并写关闭证据。"""
    issue = await scanner.recheckIssue(session, issueId=issueId, actor=_admin.userId)
    return _toIssueRead(issue)


@router.get("/summary", response_model=GovQualitySummaryRead)
async def readQualitySummary(
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> GovQualitySummaryRead:
    """质量联查**汇总**。

    ⚠️ ``byCategory`` / ``byStatus`` 只统计**当前用户可见**的问题
    ⇒ 失权用户**无法用计数差分反推隐藏对象**。
    ⚠️ ``categoryStates`` 区分「未运行」与「零问题」。
    """
    byCategory, byStatus, categoryStates = await queries.summary(session, user)
    return GovQualitySummaryRead(
        total_visible=sum(byStatus.values()),
        by_category=byCategory,
        by_status=byStatus,
        category_states=categoryStates,
        categories=[
            GovQualityCategoryRead(
                category=item["category"],
                title=str(item["title"]),
                rule_count=int(item["ruleCount"]),
                rule_keys=list(item["ruleKeys"]),
            )
            for item in queries.categoryCatalog()
        ],
    )


@router.get("/trend", response_model=GovQualityTrendRead)
async def readQualityTrend(
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    days: Annotated[int, Query(ge=1, le=90)] = 14,
) -> GovQualityTrendRead:
    """质量**趋势**（近 N 天的新开 / 关单数，按可见范围裁剪）。"""
    dayList, opened, closed = await queries.trend(session, user, days=days)
    return GovQualityTrendRead(days=dayList, opened=opened, closed=closed)


@router.get("/batches", response_model=list[GovQualityScanBatchRead])
async def listQualityScanBatches(
    _admin: CurrentUser = Depends(requireAdmin),
    session: AsyncSession = Depends(getDb),
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[GovQualityScanBatchRead]:
    """最近的扫描批次（**逐类检查状态**：未运行 / 零问题 / 有问题 / 出错）。"""
    from sqlalchemy import select

    from app.domain.gov_quality_models import GovQualityScanBatch

    result = await session.execute(
        select(GovQualityScanBatch)
        .order_by(GovQualityScanBatch.id.desc())
        .limit(limit)
    )
    return [
        GovQualityScanBatchRead(
            batch_no=batch.batch_no,
            actor=batch.actor,
            started_at=batch.started_at,
            finished_at=batch.finished_at,
            status=batch.status,
            category_states=batch.category_states,
            issue_counts=batch.issue_counts,
        )
        for batch in result.scalars().all()
    ]
