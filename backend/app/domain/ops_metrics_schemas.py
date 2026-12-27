"""OPS-01 · V1.5.1 D 线 —— AI 运营指标的响应 DTO。

字段形状沿用既有约定（:class:`app.domain.schemas.CamelModel`：内部 snake_case、
JSON camelCase；**无数据的比率一律 ``None``**，不返回 0 冒充）。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.domain.schemas import CamelModel


class OpsMetricEntryRead(CamelModel):
    """一条指标。

    ``state``：``OK`` = 有分母且已算出；``NO_DATA`` = 分母为 0 ⇒ ``value`` 必为
    ``None``（运营视图据此显示「无数据」而不是 0%）。
    """

    key: str
    label: str
    numerator: int | None
    denominator: int | None
    value: float | None
    unit: str | None
    state: str


class OpsMetricsGroupRead(CamelModel):
    """一个维度分组的聚合结果。"""

    dimension: str
    dimension_value: str | None = None
    execution_count: int
    metrics: list[OpsMetricEntryRead]


class OpsMetricsSummaryRead(CamelModel):
    """运营指标汇总（按维度分组）。

    ``state``：``OK`` = 有执行；``NO_DATA`` = 范围内没有执行（零分母 ⇒ 无数据）。
    """

    dimension: str
    generated_at: datetime
    state: str
    reason: str | None = None
    execution_count: int
    groups: list[OpsMetricsGroupRead]
    metric_dictionary: list[dict]


class OpsExecutionDetailRead(CamelModel):
    """单条执行明细（**脱敏**：不含任何正文 / 原文）。"""

    execution_id: str
    run_id: str | None = None
    session_id: str | None = None
    user_id: str | None = None
    occurred_at: datetime | None = None
    classification: str
    latency_ms: int | None = None
    has_sql: bool
    has_citations: bool
    routing_layer: str | None = None
    semantic_release_id: int | None = None
    application_id: int | None = None
    app_key: str | None = None
    version_no: int | None = None
    run_status: str | None = None
    error_code: str | None = None
    model_call_count: int
    primary_model: str
    total_tokens: int
    total_cost: str
    #: 显式降级口径：``degraded`` 在缺契约（历史未知）时为 ``None``。
    degraded: bool | None = None
    degradation_known: bool = False
    degradation_reasons: list[str] = Field(default_factory=list)


class OpsExecutionListRead(CamelModel):
    """执行明细分页结果（明细可复算汇总）。"""

    generated_at: datetime
    state: str
    reason: str | None = None
    total: int
    offset: int
    limit: int
    rows: list[OpsExecutionDetailRead]
