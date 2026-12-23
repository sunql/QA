"""探针结果与运行上下文（OPS-02）。

``ProbeOutcome`` 是**唯一**的探针返回形状：状态（五态）+ 可选耗时、
可选观测值、可选脱敏详情。探针**不得**抛异常给调用方 —— 异常在
:mod:`app.services.ops_health.probes` 的运行器里被收敛成 ``abnormal``。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.ops_health.vocabulary import STATUS_NORMAL


@dataclass(frozen=True)
class ProbeOutcome:
    """单项探针的结果（不可变）。"""

    status: str
    latencyMs: int | None = None
    detail: str | None = None
    value: float | None = None

    @staticmethod
    def normal(detail: str | None = None, *, latencyMs: int | None = None, value: float | None = None) -> ProbeOutcome:
        """正常结果。"""
        return ProbeOutcome(
            status=STATUS_NORMAL, latencyMs=latencyMs, detail=detail, value=value
        )


@dataclass
class ProbeContext:
    """探针运行上下文（会话工厂 + 时钟）。"""

    sessionFactory: async_sessionmaker[AsyncSession] | None = None
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    disabledProbes: frozenset[str] = field(default_factory=frozenset)
