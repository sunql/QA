"""用量对账（P1-07 · D04.04）。

## 要对的是什么

D04.04：「**按 executionId 对照实际请求及 TokenUsageService**，Wiki 和向量既有
账本防重复。」

仓内的「用量」有**三个独立账本**（刻意分表，不是重复）：

| 账本 | 表 | 覆盖 |
|---|---|---|
| 会话账本 | ``session_token_usage`` | chat / nl2sql / 降级 / 失败留痕 / 报表 / 研究 … |
| Wiki 账本 | ``wiki_token_usage`` | wiki_qa / 学习链路 / wiki 向量同步 |
| 编排账本 | 编排用量表 | Agent 编排（run / step 级） |

**「防重复」的真实含义**不是「三张表不许有同样的数字」，而是：

1. **同一次调用不得被记两次** —— 一次 chat 的账本 token 之和必须等于响应里
   报告的 token 之和（不是它的 2 倍）；
2. **跨账本不得互相冒领** —— wiki / 向量的调用只进 wiki 账本，**不得**同时在
   会话账本里再记一行。

本模块提供对账的**纯函数**（便于单测）与**读侧**（按会话 / 执行号取行）。

## 执行号

``session_token_usage.execution_id``（迁移 0217）与
``session_message.execution_id`` / ``evidence.execution_id`` 同族（UUID）。
写入侧由 :meth:`app.services.token_usage_service.TokenUsageService.recordUsage`
自动从**当前执行上下文**取 ⇒ 同一轮里的多次调用归到同一把号。

⚠️ 可空是**正确**的：计划阶段的调用先于执行号建立 ⇒ 那几行本就**没有**执行号
⇒ 记 NULL 比编一个号更诚实（对账时归入「未归属执行」）。
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import SessionTokenUsage

#: 失败尝试留痕的 purpose 前缀（与 ``chat_constants.USAGE_PURPOSE_FAILED_PREFIX``
#: 同款口径：失败行的 token 是「已测得的」，不是成功调用的重复）。
FAILED_PURPOSE_PREFIX = "failed_"
#: 降级留痕的 purpose 前缀（失败尝试 + 成功尝试**分行**记 ⇒ 不是双计费）。
FALLBACK_PURPOSE_PREFIX = "fallback_"

#: 成本对账的容差（账本列是 ``Numeric(10, 6)`` ⇒ 舍入误差最多 1e-6）。
COST_TOLERANCE = Decimal("0.000001")


@dataclass(frozen=True)
class UsageReconciliation:
    """一次对账的结论（不可变）。"""

    #: 执行号（``None`` = 未归属执行的调用）。
    executionId: str | None
    #: 参与对账的行数。
    rowCount: int
    #: 账本 token 合计。
    totalTokens: int
    #: 账本成本合计。
    totalCost: Decimal
    #: 出现过的 purpose（排序后）。
    purposes: tuple[str, ...]
    #: 出现过的模型名（排序后）。
    models: tuple[str, ...]
    #: 失败/降级留痕行数（**不是**重复计费）。
    auditRowCount: int

    @property
    def successRowCount(self) -> int:
        """成功调用的行数（= 总行数 - 留痕行数）。"""
        return self.rowCount - self.auditRowCount


@dataclass(frozen=True)
class UsageDiff:
    """账本 vs 报告值的差异（不可变）。"""

    reportedTokens: int
    ledgerTokens: int
    reportedCost: Decimal
    ledgerCost: Decimal

    @property
    def tokenDelta(self) -> int:
        """账本 - 报告（0 = 一致；正数 = 账本多记（疑似双计费））。"""
        return self.ledgerTokens - self.reportedTokens

    @property
    def costDelta(self) -> Decimal:
        return self.ledgerCost - self.reportedCost

    @property
    def isConsistent(self) -> bool:
        """是否一致。

        token 必须**逐个**相等（差 1 个就是重复或漏记）；成本允许
        ``Numeric(10, 6)`` 的舍入误差（1e-6）。
        """
        return self.tokenDelta == 0 and abs(self.costDelta) <= COST_TOLERANCE


def _purposeOf(row: Any) -> str:
    return str(getattr(row, "purpose", None) or "")


def _isAuditRow(row: Any) -> bool:
    """该行是否是「失败 / 降级留痕」行（不是成功调用）。"""
    purpose = _purposeOf(row)
    return purpose.startswith(FAILED_PURPOSE_PREFIX) or purpose.startswith(
        FALLBACK_PURPOSE_PREFIX
    )


def reconcileUsageRows(rows: Iterable[Any]) -> UsageReconciliation:
    """把若干计量行归并成一份对账结论（**纯函数**）。

    入参可以是任意带 ``purpose`` / ``prompt_tokens`` / ``completion_tokens`` /
    ``cost`` / ``model_name`` / ``execution_id`` 属性的对象（ORM 行或替身）⇒
    单测不需要真实数据库。
    """
    materialized = list(rows)
    totalTokens = 0
    totalCost = Decimal("0")
    purposes: set[str] = set()
    models: set[str] = set()
    auditRows = 0
    for row in materialized:
        totalTokens += int(getattr(row, "prompt_tokens", 0) or 0) + int(
            getattr(row, "completion_tokens", 0) or 0
        )
        totalCost += Decimal(str(getattr(row, "cost", 0) or 0))
        purposes.add(_purposeOf(row))
        name = getattr(row, "model_name", None)
        if name:
            models.add(str(name))
        if _isAuditRow(row):
            auditRows += 1
    executionIds = {
        getattr(row, "execution_id", None) for row in materialized
    }
    executionIds.discard(None)
    executionId = str(next(iter(executionIds))) if len(executionIds) == 1 else None
    return UsageReconciliation(
        executionId=executionId,
        rowCount=len(materialized),
        totalTokens=totalTokens,
        totalCost=totalCost,
        purposes=tuple(sorted(p for p in purposes if p)),
        models=tuple(sorted(models)),
        auditRowCount=auditRows,
    )


def diffAgainstReported(
    rows: Iterable[Any],
    *,
    reportedTokens: int,
    reportedCost: Decimal,
) -> UsageDiff:
    """账本合计 vs 调用方报告值 的差异。

    「不重复计费」的可执行判据：``tokenDelta == 0`` ⇒ 账本与报告一致；
    ``tokenDelta > 0`` ⇒ 账本**多记**了（同一批 token 被记了两次）。
    """
    reconciliation = reconcileUsageRows(rows)
    return UsageDiff(
        reportedTokens=int(reportedTokens),
        ledgerTokens=reconciliation.totalTokens,
        reportedCost=Decimal(str(reportedCost)),
        ledgerCost=reconciliation.totalCost,
    )


async def loadUsageRows(
    session: AsyncSession,
    *,
    sessionId: str | None = None,
    executionId: uuid.UUID | str | None = None,
) -> list[SessionTokenUsage]:
    """按会话 / 执行号取计量行（按时间升序）。

    两个条件都不给 ⇒ 返回空列表（**不**全表扫：计量表会很大）。
    """
    if sessionId is None and executionId is None:
        return []
    stmt = select(SessionTokenUsage)
    if sessionId is not None:
        stmt = stmt.where(SessionTokenUsage.session_id == sessionId)
    if executionId is not None:
        normalized = (
            executionId
            if isinstance(executionId, uuid.UUID)
            else uuid.UUID(str(executionId))
        )
        stmt = stmt.where(SessionTokenUsage.execution_id == normalized)
    stmt = stmt.order_by(SessionTokenUsage.request_time, SessionTokenUsage.id)
    result = await session.execute(stmt)
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# V1.4 D04.05 / D04-C04：差异分类 + 供应商汇总对账（未计量 ≠ 无费用）
# ---------------------------------------------------------------------------

GAP_MATCH = "MATCH"
GAP_NO_CALL = "NO_CALL"
GAP_UNMETERED = "UNMETERED"
GAP_COST_UNKNOWN = "COST_UNKNOWN"
GAP_NO_COST_ZERO_PRICE = "NO_COST_ZERO_PRICE"
GAP_TOKEN_MISMATCH = "TOKEN_MISMATCH"

PROVIDER_MATCH = "MATCH"
PROVIDER_MISMATCH = "MISMATCH"
PROVIDER_UNKNOWN = "UNKNOWN"

_DEFAULT_OWNER = "入口负责人（平台/业务线）"
_DEFAULT_RECHECK = (
    "按 executionId 查 session_token_usage 明细并复跑对应入口定向测试"
)


@dataclass(frozen=True)
class UsageGapClassification:
    """一条用量差异的分类结论（不可变）。"""

    category: str
    reason: str
    owner: str
    recheckCommand: str
    rowCount: int
    totalTokens: int
    totalCost: Decimal
    costSources: tuple[str, ...]


def classifyUsageGap(
    rows: Iterable[Any],
    *,
    expectedCallCount: int = 0,
    reportedTokens: int | None = None,
    owner: str | None = None,
    recheckCommand: str | None = None,
) -> UsageGapClassification:
    """把账本行与预期调用对照，区分「未计量」与「无费用/成本未知」。

    - 无行 + 有预期调用 ⇒ ``UNMETERED``（**未落账**，不是 0 费用）；
    - 有行且成本 0 + ``cost_source=unknown`` ⇒ ``COST_UNKNOWN``（已计量但无单价，
      **不是**免费）；
    - 有行且成本 0 + ``cost_source=measured`` ⇒ ``NO_COST_ZERO_PRICE``（配置单价为 0
      ⇒ 真实无费用，与未计量分开）；
    - token 与报告值不一致 ⇒ ``TOKEN_MISMATCH``；
    - 其余 ⇒ ``MATCH``。
    """
    materialized = list(rows)
    reconciliation = reconcileUsageRows(materialized)
    sources = tuple(
        sorted(
            {
                str(getattr(row, "cost_source", None) or "unknown")
                for row in materialized
            }
        )
    )
    effectiveOwner = owner or _DEFAULT_OWNER
    effectiveRecheck = recheckCommand or _DEFAULT_RECHECK

    def _return(category: str, reason: str) -> UsageGapClassification:
        return UsageGapClassification(
            category=category,
            reason=reason,
            owner=effectiveOwner,
            recheckCommand=effectiveRecheck,
            rowCount=reconciliation.rowCount,
            totalTokens=reconciliation.totalTokens,
            totalCost=reconciliation.totalCost,
            costSources=sources,
        )

    if not materialized:
        if expectedCallCount > 0:
            return _return(
                GAP_UNMETERED,
                f"调用发生 {expectedCallCount} 次但无计量行（未落账，不等于 0 费用）",
            )
        return _return(GAP_NO_CALL, "无调用（不适用）")

    if reportedTokens is not None and reconciliation.totalTokens != int(reportedTokens):
        return _return(
            GAP_TOKEN_MISMATCH,
            f"账本 token={reconciliation.totalTokens} != 报告值 {int(reportedTokens)}",
        )

    if reconciliation.totalCost == 0:
        if sources == ("unknown",):
            return _return(
                GAP_COST_UNKNOWN,
                "已计量但无法定价（cost_source=unknown；不是免费）",
            )
        if "measured" in sources:
            return _return(
                GAP_NO_COST_ZERO_PRICE,
                "已计量且单价配置为 0（真实无费用）",
            )
        if "estimated" in sources:
            return _return(
                GAP_COST_UNKNOWN,
                "仅估算且成本为 0（口径 unknown）",
            )
        return _return(GAP_COST_UNKNOWN, "成本为 0 且来源未知")

    return _return(GAP_MATCH, "账本合计与报告值一致")


@dataclass(frozen=True)
class ProviderReconciliation:
    """供应商汇总 vs 平台账（不可变）。拿不到实际用量 ⇒ UNKNOWN，不写 0。"""

    provider: str
    platformTokens: int
    platformCost: Decimal
    providerTokens: int | None
    providerCost: Decimal | None
    status: str
    reason: str
    owner: str
    recheckCommand: str
    tokenDelta: int | None = None
    costDelta: Decimal | None = None


def reconcileProviderSummary(
    rows: Iterable[Any],
    *,
    providerSummary: dict[str, Any] | None = None,
    provider: str = "unknown",
    owner: str = "发布负责人 / 采购管理员",
    recheckCommand: str = (
        "从供应商控制台导出脱敏汇总（totalTokens/totalCost）后传入 providerSummary 复跑"
    ),
) -> ProviderReconciliation:
    """对照平台账与供应商汇总。

    ``providerSummary is None`` 或关键字段缺失/为 None ⇒ ``UNKNOWN``（**不写 0**）：
    未获得实际用量 ≠ 实际用量为 0。本函数不发起任何外部调用。
    """
    reconciliation = reconcileUsageRows(rows)
    base = dict(
        provider=provider,
        platformTokens=reconciliation.totalTokens,
        platformCost=reconciliation.totalCost,
        owner=owner,
        recheckCommand=recheckCommand,
    )
    if providerSummary is None:
        return ProviderReconciliation(
            **base,
            providerTokens=None,
            providerCost=None,
            status=PROVIDER_UNKNOWN,
            reason="未获得供应商实际用量汇总（未主动产生付费调用；无账单访问）",
        )

    rawTokens = providerSummary.get("totalTokens")
    rawCost = providerSummary.get("totalCost")
    if rawTokens is None or rawCost is None:
        return ProviderReconciliation(
            **base,
            providerTokens=None if rawTokens is None else int(rawTokens),
            providerCost=None if rawCost is None else Decimal(str(rawCost)),
            status=PROVIDER_UNKNOWN,
            reason="供应商汇总关键字段缺失（按 unknown 记录，不补 0）",
        )

    providerTokens = int(rawTokens)
    providerCost = Decimal(str(rawCost))
    tokenDelta = reconciliation.totalTokens - providerTokens
    costDelta = reconciliation.totalCost - providerCost
    matched = tokenDelta == 0 and abs(costDelta) <= COST_TOLERANCE
    return ProviderReconciliation(
        **base,
        providerTokens=providerTokens,
        providerCost=providerCost,
        status=PROVIDER_MATCH if matched else PROVIDER_MISMATCH,
        reason=("供应商汇总与平台账一致" if matched else "供应商汇总与平台账存在差异"),
        tokenDelta=tokenDelta,
        costDelta=costDelta,
    )


__all__ = [
    "FAILED_PURPOSE_PREFIX",
    "FALLBACK_PURPOSE_PREFIX",
    "GAP_COST_UNKNOWN",
    "GAP_MATCH",
    "GAP_NO_CALL",
    "GAP_NO_COST_ZERO_PRICE",
    "GAP_TOKEN_MISMATCH",
    "GAP_UNMETERED",
    "PROVIDER_MATCH",
    "PROVIDER_MISMATCH",
    "PROVIDER_UNKNOWN",
    "ProviderReconciliation",
    "UsageDiff",
    "UsageGapClassification",
    "UsageReconciliation",
    "classifyUsageGap",
    "diffAgainstReported",
    "loadUsageRows",
    "reconcileProviderSummary",
    "reconcileUsageRows",
]
