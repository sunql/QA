"""OPS-02 服务健康监控的响应 DTO。

字段形状的规则沿用既有 DTO 约定（:class:`app.domain.schemas.CamelModel`：
内部 snake_case、JSON camelCase；**无样本的比率/时间一律为 ``None``**，不返回 0
冒充）。
"""

from __future__ import annotations

from datetime import datetime

from app.domain.schemas import CamelModel


class OpsHealthProbeCatalogRead(CamelModel):
    """探针清单条目（交付物：探针清单 + 阈值来源）。"""

    key: str
    group: str
    required: bool
    timeout_seconds: float
    stale_after_seconds: int
    threshold: float | None
    threshold_unit: str
    threshold_source: str
    remediation: str
    owner: str
    description: str


class OpsHealthProbeRead(CamelModel):
    """单项探针的当前状态。"""

    key: str
    group: str
    required: bool
    status: str
    latency_ms: int | None
    value: float | None
    detail: str | None
    last_success_at: datetime | None
    sample_age_seconds: int | None
    is_stale: bool
    threshold: float | None
    threshold_unit: str
    threshold_source: str
    remediation: str
    owner: str
    description: str


class OpsHealthEpisodeRead(CamelModel):
    """一次故障周期（告警 + 恢复记录）。"""

    probe_key: str
    episode_no: int
    is_open: bool
    opened_at: datetime
    closed_at: datetime | None
    last_status: str | None
    last_detail: str | None
    alert_count: int
    recovery_count: int
    external_delivery_count: int
    alert_notified_at: datetime | None
    recovery_notified_at: datetime | None


class OpsHealthNotificationRead(CamelModel):
    """通知外发闸门状态。

    ``externalDeliveryCount`` 是**外发传输**次数；未获准外发 ⇒ 恒为 0。
    ``approvedChannels`` 是当前获准的通道名（当前为空）。
    """

    approved_channels: list[str]
    external_delivery_count: int


class OpsHealthReportRead(CamelModel):
    """服务健康报告（裸 DTO，无信封）。

    ``mode``：``live`` = 本次实时探测；``snapshot`` = 只读最近采样（页面刷新
    失败/历史过期时使用，此时失联探针显示 ``unknown`` 而非继续显示正常）。
    """

    generated_at: datetime
    mode: str
    site_status: str
    degraded_optional: list[str]
    probes: list[OpsHealthProbeRead]
    episodes: list[OpsHealthEpisodeRead]
    notification: OpsHealthNotificationRead
