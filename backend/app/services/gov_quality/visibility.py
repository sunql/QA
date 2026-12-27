"""GOV-01 · **可见范围**：计数与明细都按同一把尺子裁剪。

为什么「计数」也要收窄
----------------------
验收要求「**失权用户不能通过计数反推隐藏对象**」⇒ 只过滤明细是不够的：
若聚合数按全量算，明细按权限过滤，**差分**就能反推出被藏起来的对象
（知道总数与可见数 ⇒ 差 = 隐藏数）。

⇒ 本模块给出**唯一**的可见性判定（``visibleIssueIds`` / ``visibleIssues``），
**明细与计数都走它** ⇒ 计数永远只是「可见集合的计数」，没有可差分的全量。

可见性口径
----------
沿用仓内既有的 **owner-based ACL** 语义（``acl_service.AclService``）：

- **admin** ⇒ 全可见；
- **非 admin** ⇒ 可见 ``owner ∈ user.departments`` 的问题
  （``owner`` 是**责任归属**，与 ``ontology_class.object_owner`` 同口径）。

⚠️ **无归属的问题（``owner IS NULL``）**：只有 admin 可见。
非 admin 看到「owner 为空」的行 ⇒ 等于知道「有一条没人负责的问题」⇒
在 owner-based 口径下**不可见**（fail-closed）。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.gov_quality_models import GovQualityIssue


def isAdmin(user: CurrentUser) -> bool:
    """是否 admin（与仓内其它门禁同口径：``"admin" in user.roles``）。"""
    return "admin" in (user.roles or [])


def visibleIssueIds(user: CurrentUser, issues: list[GovQualityIssue]) -> set[int]:
    """按可见性裁剪问题集合，返回可见 id。

    ⚠️ **先过滤、后聚合** ⇒ 计数与明细天然一致（无差分泄露）。
    """
    if isAdmin(user):
        return {issue.id for issue in issues}
    departments = set(user.departments or ())
    return {
        issue.id
        for issue in issues
        if issue.owner and issue.owner in departments
    }


def isVisible(user: CurrentUser, issue: GovQualityIssue) -> bool:
    """单条问题是否可见（与批量口径**完全一致**）。"""
    if isAdmin(user):
        return True
    departments = set(user.departments or ())
    return bool(issue.owner and issue.owner in departments)


async def visibleIssues(
    session: AsyncSession,
    user: CurrentUser,
    *,
    category: str | None = None,
    status: str | None = None,
    objectKey: str | None = None,
    versionKey: str | None = None,
) -> list[GovQualityIssue]:
    """取**当前用户可见**的问题列表（明细层过滤）。

    ⚠️ 过滤在 **DB 查询里**先做（``owner IN departments``），不是查完再滤 ⇒
    分页总数也只反映可见集合。

    ⚠️ ``objectKey`` / ``versionKey`` 是**回链定位**过滤（V1.5.2）：
    只做精确匹配，且**与可见性同一条查询** ⇒ 无权对象不会因「查不到」或
    「查到了」泄露存在性（结果一律是空集 / 不被包含）。
    """
    stmt = select(GovQualityIssue)
    if category is not None:
        stmt = stmt.where(GovQualityIssue.category == category)
    if status is not None:
        stmt = stmt.where(GovQualityIssue.status == status)
    if objectKey is not None:
        stmt = stmt.where(GovQualityIssue.object_key == objectKey)
    if versionKey is not None:
        stmt = stmt.where(GovQualityIssue.version_key == versionKey)
    if not isAdmin(user):
        departments = list(user.departments or ())
        if not departments:
            # 无部门 ⇒ 看不到任何有归属的问题；无归属的也不给看 ⇒ 空集。
            return []
        stmt = stmt.where(GovQualityIssue.owner.in_(departments))
    result = await session.execute(stmt.order_by(GovQualityIssue.id))
    return list(result.scalars().all())


__all__ = [
    "isAdmin",
    "isVisible",
    "visibleIssueIds",
    "visibleIssues",
]
