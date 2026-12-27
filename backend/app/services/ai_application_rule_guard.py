"""APP-01 · 应用引用**决策表（RULE-01）**的统一判定闸。

为什么单独成文件
----------------
设计器推导（向导「下一步」预检）与发布前的清单校验**必须同一判定**：
预检放行、发布拦下 ⇒ 用户填完才炸（违反《界面可用性与可理解性规范》）。
⇒ 两条路径都调本模块。

判定口径（与 B 线 RULE-01 交接契约一致）
----------------------------------------
1. **状态**：只有当前已发布（``status=PUBLISHED``）的版本可被应用引用。
   - ``ARCHIVED``（退役）⇒ ``RULE_RETIRED``：旧草稿 / 旧审批**不得**直接发布；
   - ``DRAFT`` / ``APPROVED`` ⇒ ``RULE_NOT_PUBLISHED``（尚未发布）。
2. **有效期**（左闭右开，与 ``business_rule_registry.resolve`` 同一口径）：
   - ``effective_to`` 已到（含当天）⇒ ``RULE_EXPIRED``（已过期）；
   - ``effective_from`` 未到 ⇒ ``RULE_NOT_EFFECTIVE``（尚未生效）。

⚠️ 本模块**只读**：不写规则表、不改任何生效版。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.business_rule_models import BusinessRuleSet
from app.services.ai_application_issues import (
    REASON_RULE_EXPIRED,
    REASON_RULE_NOT_EFFECTIVE,
    REASON_RULE_NOT_PUBLISHED,
    REASON_RULE_RETIRED,
    Issue,
    makeIssue,
)

#: 规则集状态（与 ``business_rule_models`` 的常量同名值，避免循环 import）。
STATUS_PUBLISHED = "PUBLISHED"
STATUS_ARCHIVED = "ARCHIVED"

#: 原因码常量在 ``ai_application_issues`` 定义（本模块 import 后直接使用），
#: 避免「判定处」与「修复入口文案」两处各写一份字面量而漂移。

#: 目录用的有效期状态取值。
VALIDITY_OK = "OK"
VALIDITY_EXPIRED = "EXPIRED"
VALIDITY_NOT_EFFECTIVE = "NOT_EFFECTIVE"


@dataclass(frozen=True)
class RuleReferenceProblem:
    """引用决策表的问题（原因码 + 中文说明）。"""

    reason: str
    message: str


def today() -> date:
    """判定基准日（**UTC**）。

    ⚠️ 必须**全仓库一把尺**：目录（界面预选）与发布（服务端拦截）若用不同的
    「今天」（本地时区 vs UTC），在跨日窗口会各说各话 ⇒ 出现「界面允许选、
    发布却拦下」或反之。故此处统一取 UTC 日期，与目录侧同源。
    """
    return datetime.now(UTC).date()


def ruleReferenceProblem(
    row: Any,
    *,
    at: date | None = None,
) -> RuleReferenceProblem | None:
    """判定某个规则版本**能否被应用引用**；可引用时返回 ``None``。

    ⚠️ 形如 ``BusinessRuleSet`` 的行**必须**带全部字段（``status`` /
    ``effective_from`` / ``effective_to``）；形状不符直接抛 ``AttributeError``
    ⇒ **fail loud**（不静默把「缺字段」当成「长期有效」）。
    """
    currentDay = at or today()
    code = row.code
    version = row.version
    status = row.status
    if status == STATUS_ARCHIVED:
        return RuleReferenceProblem(
            REASON_RULE_RETIRED,
            f"决策表 {code}@{version} 已退役（归档）⇒ 旧草稿与旧审批不得直接发布，请改选当前已发布版本",
        )
    if status != STATUS_PUBLISHED:
        return RuleReferenceProblem(
            REASON_RULE_NOT_PUBLISHED,
            f"决策表 {code}@{version} 当前状态 {status} 未发布",
        )
    validity = ruleValidityState(row, at=currentDay)
    if validity == VALIDITY_EXPIRED:
        effectiveTo = row.effective_to
        return RuleReferenceProblem(
            REASON_RULE_EXPIRED,
            f"决策表 {code}@{version} 已于 {effectiveTo.isoformat()} 过期（有效期左闭右开）",
        )
    if validity == VALIDITY_NOT_EFFECTIVE:
        effectiveFrom = row.effective_from
        return RuleReferenceProblem(
            REASON_RULE_NOT_EFFECTIVE,
            f"决策表 {code}@{version} 自 {effectiveFrom.isoformat()} 起生效，当前尚未生效",
        )
    return None


def ruleValidityState(row: Any, *, at: date | None = None) -> str:
    """规则版本的**有效期**状态：``OK`` / ``EXPIRED`` / ``NOT_EFFECTIVE``。

    左闭右开：``effective_from <= at < effective_to`` 为有效（空边界 = 长期有效）。
    """
    currentDay = at or today()
    effectiveFrom = row.effective_from
    effectiveTo = row.effective_to
    if effectiveTo is not None and currentDay >= effectiveTo:
        return VALIDITY_EXPIRED
    if effectiveFrom is not None and currentDay < effectiveFrom:
        return VALIDITY_NOT_EFFECTIVE
    return VALIDITY_OK


def ruleCatalogFlags(row: Any, *, at: date | None = None) -> dict[str, Any]:
    """目录项的**提示标记**（供界面说明；不改变发布判定本身）。

    - ``effectiveFrom`` / ``effectiveTo``：ISO 日期或 ``None``（长期有效）；
    - ``retired``：已退役（归档）⇒ 不可选；
    - ``expired``：已过有效期 ⇒ 不可选；
    - ``notYetEffective``：尚未到生效日 ⇒ 不可选。
    """
    currentDay = at or today()
    effectiveFrom = row.effective_from
    effectiveTo = row.effective_to
    status = row.status
    validity = ruleValidityState(row, at=currentDay)
    retired = status == STATUS_ARCHIVED
    return {
        "effectiveFrom": effectiveFrom.isoformat() if effectiveFrom is not None else None,
        "effectiveTo": effectiveTo.isoformat() if effectiveTo is not None else None,
        "retired": retired,
        # 退役规则已由「已退役」说明，不再叠加有效期标记（避免出现「已退役 · 已过期」）。
        "expired": (not retired) and validity == VALIDITY_EXPIRED,
        "notYetEffective": (not retired) and validity == VALIDITY_NOT_EFFECTIVE,
    }


async def validateRuleReferences(
    session: AsyncSession,
    items: list[Any],
    errors: list[Issue],
) -> None:
    """校验清单的**规则引用项**（发布前的清单校验侧入口）。

    只读引用：``{code, version}``；规则集必须存在、**当前已发布**且在有效期内
    （退役 / 过期 / 尚未生效一律拦下 ⇒ 旧审批不得直接发布）。

    ⚠️ 判定口径与设计器预检**共用** ``ruleReferenceProblem``（同一把尺）。
    """
    for index, item in enumerate(items):
        base = f"rules.items[{index}]"
        if not isinstance(item, dict):
            errors.append(makeIssue(base, "RULE_NOT_FOUND", "规则引用必须为对象"))
            continue
        code = item.get("code")
        version = item.get("version")
        if not isinstance(code, str) or not code:
            errors.append(makeIssue(f"{base}.code", "RULE_NOT_FOUND", "规则编码缺失"))
            continue
        if not isinstance(version, int) or version < 1:
            errors.append(
                makeIssue(
                    f"{base}.version",
                    "RULE_VERSION_MISMATCH",
                    "规则版本必须为正整数",
                )
            )
            continue
        row = (
            await session.execute(
                select(BusinessRuleSet).where(
                    BusinessRuleSet.code == code,
                    BusinessRuleSet.version == version,
                )
            )
        ).scalars().first()
        if row is None:
            errors.append(
                makeIssue(f"{base}.code", "RULE_NOT_FOUND", f"决策表 {code}@{version} 不存在")
            )
            continue
        problem = ruleReferenceProblem(row)
        if problem is not None:
            errors.append(makeIssue(f"{base}.code", problem.reason, problem.message))
