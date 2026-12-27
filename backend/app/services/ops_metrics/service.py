"""OPS-01 · V1.5.1 D 线 —— AI 运营指标服务（读侧）。

职责：

- **权限范围解析**：admin 看全量；受限运营账号只看**自己名下**的执行
  （不扩权 ⇒ 跨组织明细对受限账号不可见）。
- **脱敏**：运营视图**默认脱敏** —— 本模块不返回任何正文 / 原文，只返回计数、
  耗时、模型、Token / 成本与执行号。
- **口径统一**：分母、去重键、失败分类全部来自 ``vocabulary.py``。

**默认脱敏的实现方式**：不是「前端不显示」，而是**服务端根本不下发**。
明细行只有结构化字段（``executionDetail``），没有 question / content / comment
字段 ⇒ 泄漏面在服务端就闭合。
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.ops_metrics.aggregate import (
    aggregate,
    classifyExecution,
    executionDetail,
)
from app.services.ops_metrics.facts import ExecutionFact, loadExecutionFacts
from app.services.ops_metrics.vocabulary import (
    DIMENSION_NONE,
    DIMENSIONS,
    METRIC_STATE_NO_DATA,
    METRIC_STATE_OK,
    metricDictionary,
)

#: 明细分页上限（服务端硬上限；与页面分页规范同量级）。
DETAIL_PAGE_MAX = 200

#: 明细默认页长。
DETAIL_PAGE_DEFAULT = 50


class OpsScope:
    """一次运营查询的**可见范围**（不可变）。"""

    __slots__ = ("is_admin", "user_ids", "application_ids", "version_nos")

    def __init__(
        self,
        *,
        is_admin: bool,
        user_ids: tuple[str, ...] | None = None,
        application_ids: tuple[int, ...] | None = None,
        version_nos: tuple[int, ...] | None = None,
    ) -> None:
        self.is_admin = is_admin
        self.user_ids = user_ids
        self.application_ids = application_ids
        self.version_nos = version_nos

    @classmethod
    def forUser(
        cls,
        user: Any,
        *,
        application_ids: tuple[int, ...] | None = None,
        version_nos: tuple[int, ...] | None = None,
    ) -> OpsScope:
        """按登录身份解析范围。

        - admin ⇒ 全量（``user_ids = None`` 表示不限用户）；
        - 非 admin ⇒ **仅本人**（``user_ids = (userId,)``）；userId 为空 ⇒
          看不到任何执行（**fail-closed**，不因缺身份而放行全量）。
        """
        roles = list(getattr(user, "roles", None) or [])
        if "admin" in roles:
            return cls(
                is_admin=True,
                application_ids=application_ids,
                version_nos=version_nos,
            )
        userId = str(getattr(user, "userId", "") or "")
        return cls(
            is_admin=False,
            user_ids=(userId,) if userId else (),
            application_ids=application_ids,
            version_nos=version_nos,
        )


def _parsePeriod(
    period_from: datetime | None,
    period_to: datetime | None,
) -> tuple[datetime | None, datetime | None]:
    """期间解析（起止都补齐到 UTC，避免跨时区口径漂移）。"""
    start = period_from.astimezone(UTC) if period_from else None
    end = period_to.astimezone(UTC) if period_to else None
    if start is not None and end is not None and start > end:
        raise ValueError("periodFrom 不能晚于 periodTo")
    return start, end


async def loadFacts(
    session: AsyncSession,
    scope: OpsScope,
    *,
    period_from: datetime | None = None,
    period_to: datetime | None = None,
    models: tuple[str, ...] | None = None,
) -> list[ExecutionFact]:
    """按范围读取执行事实（只读）。"""
    start, end = _parsePeriod(period_from, period_to)
    return await loadExecutionFacts(
        session,
        period_from=start,
        period_to=end,
        user_ids=scope.user_ids,
        application_ids=scope.application_ids,
        version_nos=scope.version_nos,
        models=models,
    )


def buildSummary(
    facts: list[ExecutionFact],
    *,
    dimension: str = DIMENSION_NONE,
) -> dict[str, Any]:
    """构建汇总负载（不可变新对象）。"""
    groups = aggregate(facts, dimension=dimension)
    return {
        "dimension": dimension,
        "generatedAt": datetime.now(UTC),
        "state": METRIC_STATE_OK if facts else METRIC_STATE_NO_DATA,
        "reason": None if facts else "NO_EXECUTION_IN_SCOPE",
        "executionCount": len(facts),
        "groups": [group.toDict() for group in groups],
        "metricDictionary": metricDictionary(),
    }


def buildExecutionList(
    facts: list[ExecutionFact],
    *,
    offset: int = 0,
    limit: int = DETAIL_PAGE_DEFAULT,
) -> dict[str, Any]:
    """构建执行明细分页负载（脱敏；可复算汇总）。"""
    ordered = sorted(
        facts,
        key=lambda fact: (
            fact.occurred_at is None,
            -(fact.occurred_at.timestamp() if fact.occurred_at else 0.0),
            fact.execution_id,
        ),
    )
    total = len(ordered)
    page = ordered[offset : offset + limit] if total else []
    return {
        "generatedAt": datetime.now(UTC),
        "state": METRIC_STATE_OK if total else METRIC_STATE_NO_DATA,
        "reason": None if total else "NO_EXECUTION_IN_SCOPE",
        "total": total,
        "offset": offset,
        "limit": limit,
        "rows": [
            executionDetail(fact, classification=classifyExecution(fact))
            for fact in page
        ],
    }


def buildExecutionCsv(
    facts: list[ExecutionFact],
    *,
    scopeLabel: str = "scoped",
) -> str:
    """构建**同权限**执行明细导出（CSV 文本；行与 ``/executions`` 同源同口径）。

    - 与页面同一套 :class:`OpsScope` + 同一份 ``executionDetail`` ⇒ 列与页面
      一致（含显式降级列）；**不含任何正文 / 原文**；
    - 用 ``csv.writer(lineterminator="\\n")``：默认 CRLF 会挂 ``git diff --check``。
    """
    ordered = sorted(
        facts,
        key=lambda fact: (
            fact.occurred_at is None,
            -(fact.occurred_at.timestamp() if fact.occurred_at else 0.0),
            fact.execution_id,
        ),
    )
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    columns = (
        "executionId",
        "runId",
        "sessionId",
        "userId",
        "occurredAt",
        "classification",
        "latencyMs",
        "hasSql",
        "hasCitations",
        "routingLayer",
        "semanticReleaseId",
        "applicationId",
        "appKey",
        "versionNo",
        "runStatus",
        "errorCode",
        "modelCallCount",
        "primaryModel",
        "totalTokens",
        "totalCost",
        "degraded",
        "degradationKnown",
        "degradationReasons",
    )
    writer.writerow(("scope", scopeLabel))
    writer.writerow(columns)
    for fact in ordered:
        row = executionDetail(fact, classification=classifyExecution(fact))
        writer.writerow(_exportRowValues(row, columns))
    return buffer.getvalue()


def _exportRowValues(row: dict[str, Any], columns: tuple[str, ...]) -> tuple[str, ...]:
    """把一行明细按列顺序转成 CSV 字符串元组（None ⇒ 空串；原因列表逗号拼接）。"""
    values: list[str] = []
    for column in columns:
        if column == "degradationReasons":
            values.append(",".join(row["degradationReasons"]))
            continue
        value = row.get(column)
        values.append("" if value is None else str(value))
    return tuple(values)


def normalizeDimension(dimension: str | None) -> str:
    """维度归一（未知维度 ⇒ 不分组；不抛错，避免运营误操作 500）。"""
    if dimension is None:
        return DIMENSION_NONE
    value = dimension.strip().lower()
    if value == DIMENSION_NONE:
        return DIMENSION_NONE
    return value if value in DIMENSIONS else DIMENSION_NONE


__all__ = [
    "DETAIL_PAGE_DEFAULT",
    "DETAIL_PAGE_MAX",
    "OpsScope",
    "buildExecutionCsv",
    "buildExecutionList",
    "buildSummary",
    "loadFacts",
    "normalizeDimension",
]
