"""GOV-01 · 台账查询：明细、汇总、趋势、事件流水。

⚠️ **计数与明细同尺**
------------------
所有聚合都基于 :func:`gov_quality.visibility.visibleIssues` 返回的**可见集合**
⇒ 失权用户拿到的计数就是他能看到的条数 ⇒ **没有可差分的全量**。

⚠️ **未运行 ≠ 零问题**
---------------------
``categoryStates`` 来自**最近一次扫描批次**的逐类状态：
``OK``（跑了零问题）/ ``FINDINGS``（跑了有问题）/ ``NOT_RUN``（没跑）/
``ERROR``（跑了出错）。**从未扫描过** ⇒ 整份 ``categoryStates`` 为空 ⇒
前端显示「未检查」而不是「零问题」。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.gov_quality_models import (
    STATUS_CLOSED,
    GovQualityIssue,
    GovQualityIssueEvent,
    GovQualityScanBatch,
)

from .rule_catalog import CATEGORY_ORDER, CATEGORY_TITLES, rulesOfCategory
from .visibility import visibleIssues


async def listIssues(
    session: AsyncSession,
    user: CurrentUser,
    *,
    category: str | None = None,
    status: str | None = None,
    objectKey: str | None = None,
    versionKey: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[GovQualityIssue], int]:
    """列出**可见**问题（分页）+ 可见总数。

    ⚠️ 返回的 total 是**可见**总数（不是全库总数）⇒ 与明细一致、无差分。
    ``objectKey`` / ``versionKey`` 是回链定位的精确过滤（先可见性、后分页）。
    """
    issues = await visibleIssues(
        session,
        user,
        category=category,
        status=status,
        objectKey=objectKey,
        versionKey=versionKey,
    )
    total = len(issues)
    window = issues[offset : offset + max(limit, 0)]
    return window, total


async def getIssue(
    session: AsyncSession, user: CurrentUser, issueId: int
) -> GovQualityIssue | None:
    """取**可见**的单条问题（不可见 ⇒ ``None``，不泄露存在性）。"""
    issues = await visibleIssues(session, user)
    for issue in issues:
        if issue.id == issueId:
            return issue
    return None


async def issueEvents(
    session: AsyncSession, user: CurrentUser, issueId: int
) -> list[GovQualityIssueEvent] | None:
    """取**可见**问题的状态流水（不可见 ⇒ ``None``）。"""
    issue = await getIssue(session, user, issueId)
    if issue is None:
        return None
    result = await session.execute(
        select(GovQualityIssueEvent)
        .where(GovQualityIssueEvent.issue_id == issueId)
        .order_by(GovQualityIssueEvent.id)
    )
    return list(result.scalars().all())


async def latestScanBatch(
    session: AsyncSession,
) -> GovQualityScanBatch | None:
    """最近一次扫描批次（**从未扫描** ⇒ ``None``）。"""
    result = await session.execute(
        select(GovQualityScanBatch)
        .order_by(GovQualityScanBatch.id.desc())
        .limit(1)
    )
    return result.scalars().first()


async def summary(
    session: AsyncSession, user: CurrentUser
) -> tuple[dict[str, int], dict[str, int], dict[str, object]]:
    """汇总：按类别 / 按状态的**可见**计数 + 最近一次扫描的逐类状态。"""
    issues = await visibleIssues(session, user)
    byCategory: dict[str, int] = {}
    byStatus: dict[str, int] = {}
    for issue in issues:
        byCategory[issue.category] = byCategory.get(issue.category, 0) + 1
        byStatus[issue.status] = byStatus.get(issue.status, 0) + 1
    batch = await latestScanBatch(session)
    categoryStates: dict[str, object] = batch.category_states if batch else {}
    return byCategory, byStatus, categoryStates


async def trend(
    session: AsyncSession, user: CurrentUser, *, days: int = 14
) -> tuple[list[str], list[int], list[int]]:
    """近 N 天的**可见**问题趋势（每天新开 / 关单数）。

    ⚠️ 只统计可见集合 ⇒ 与汇总同尺。
    """
    issues = await visibleIssues(session, user)
    today = datetime.now(UTC).date()
    span = max(days, 1)
    dayList = [
        (today - timedelta(days=offset)).isoformat()
        for offset in range(span - 1, -1, -1)
    ]
    opened = {day: 0 for day in dayList}
    closed = {day: 0 for day in dayList}
    for issue in issues:
        firstDay = issue.first_seen_at.date().isoformat()
        if firstDay in opened:
            opened[firstDay] += 1
        if issue.status == STATUS_CLOSED and issue.closed_at is not None:
            closedDay = issue.closed_at.date().isoformat()
            if closedDay in closed:
                closed[closedDay] += 1
    return dayList, [opened[day] for day in dayList], [closed[day] for day in dayList]


def categoryCatalog() -> list[dict[str, object]]:
    """规则清单（逐类汇总）—— 归档「规则清单」交付物的数据源。"""
    return [
        {
            "category": category,
            "title": CATEGORY_TITLES.get(category, category),
            "ruleCount": len(rulesOfCategory(category)),
            "ruleKeys": tuple(rule.key for rule in rulesOfCategory(category)),
        }
        for category in CATEGORY_ORDER
    ]


__all__ = [
    "categoryCatalog",
    "getIssue",
    "issueEvents",
    "latestScanBatch",
    "listIssues",
    "summary",
    "trend",
]
