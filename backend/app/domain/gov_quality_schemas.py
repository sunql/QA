"""GOV-01 · 质量联查的响应 DTO（裸 DTO，无信封）。

⚠️ **只暴露标识级信息**：对象键 / 规则键 / 版本键 / 计数 / 状态码 ——
**不含任何受限正文**（文档正文 / 回答正文 / 指标公式）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from app.domain.schemas import CamelModel


class GovQualityRuleRead(CamelModel):
    """一条规则的清单条目（**规则清单**交付物）。"""

    key: str
    category: str
    category_title: str
    title: str
    severity: str
    object_kind: str
    version_of: str
    evidence_fields: list[str]
    owner_from: str
    remediation: str
    maintenance_path: str


class GovQualityCategoryRead(CamelModel):
    """一类规则的汇总。"""

    category: str
    title: str
    rule_count: int
    rule_keys: list[str]


class GovQualitySourceRunRead(CamelModel):
    """问题的**获准原运行**（标识级；无法确认 ⇒ 整个字段为 ``None``）。"""

    execution_id: str
    run_id: str | None = None
    app_key: str | None = None
    version_no: int | None = None
    session_id: str | None = None


class GovQualityRecheckRead(CamelModel):
    """最近一次**复检结论**。

    ⚠️ ``NOT_RUN`` / ``ERROR`` 如实保留 ⇒ **未知不被当成通过**。
    """

    outcome: str
    event_type: str
    batch_no: str | None = None
    actor: str | None = None
    checked_at: datetime | None = None


class GovQualityFeedbackLinkRead(CamelModel):
    """问题 → 反馈案件回链（**仅 admin** 返回）。"""

    case_id: int
    feedback_id: int | None = None
    execution_id: str
    state: str
    relation: str
    version_match: bool


class GovQualityBackLinkRead(CamelModel):
    """B4 回链参数（反馈页 ↔ 质量页共用的 ``gov01-quality-link/v1``）。"""

    protocol_version: str
    object_key: str
    version_key: str
    execution_id: str | None = None
    case_id: int | None = None
    issue_id: int | None = None
    path: str


class GovQualityIssueRead(CamelModel):
    """一条质量问题（当前状态）。"""

    id: int
    object_key: str
    object_kind: str
    rule_key: str
    category: str
    category_title: str
    version_key: str
    severity: str
    title: str
    status: str
    owner: str | None
    responsible_user: str | None
    first_seen_at: datetime
    last_seen_at: datetime
    occurrence_count: int
    first_batch_no: str
    last_batch_no: str
    closed_at: datetime | None
    close_evidence: dict[str, Any] | None
    evidence: dict[str, Any] | None
    #: 「跳回有权维护页」的目标路由（空 = 无对应维护页）。
    maintenance_path: str
    #: 处置建议（规则清单里的处置方向；= 问题「原因 / 怎么办」的标识级说明）。
    remediation: str = ""
    #: **获准的原运行**（仅详情端点填充；列表端点保持 ``None``）。
    source_run: GovQualitySourceRunRead | None = None
    #: 最近一次**复检结果**（仅详情端点填充）。
    last_recheck: GovQualityRecheckRead | None = None
    #: 反馈案件回链（**仅 admin**；普通用户恒为空列表）。
    feedback_links: list[GovQualityFeedbackLinkRead] = Field(default_factory=list)
    #: 回链参数（对象键 / 版本键 / 问题号；两端共用 ``gov01-quality-link/v1``）。
    back_link: GovQualityBackLinkRead | None = None


class GovQualityIssueEventRead(CamelModel):
    """一条问题事件（状态流水）。"""

    id: int
    issue_id: int
    event_type: str
    batch_no: str | None
    actor: str
    detail: dict[str, Any] | None
    created_time: datetime


class GovQualityScanBatchRead(CamelModel):
    """一次扫描批次（**未运行 vs 零问题** 的载体）。"""

    batch_no: str
    actor: str
    started_at: datetime
    finished_at: datetime | None
    status: str
    category_states: dict[str, Any]
    issue_counts: dict[str, Any]


class GovQualityScanResultRead(CamelModel):
    """一次扫描的返回值。"""

    batch_no: str
    status: str
    category_states: dict[str, Any]
    counts: dict[str, int]
    created: int
    refreshed: int
    closed: int
    reopened: int


class GovQualitySummaryRead(CamelModel):
    """质量联查汇总（**计数按可见范围裁剪**）。

    ⚠️ ``byCategory`` / ``byStatus`` 全部只统计**当前用户可见**的问题 ⇒
    失权用户无法用计数差分反推隐藏对象。
    """

    total_visible: int
    by_category: dict[str, int]
    by_status: dict[str, int]
    #: 逐类**检查状态**（``OK`` / ``FINDINGS`` / ``NOT_RUN`` / ``ERROR``）——
    #: 「检查未运行」与「零问题」在此**分开显示**。
    category_states: dict[str, Any]
    #: 规则清单（本次可见范围无关 —— 规则定义本身是公开口径）。
    categories: list[GovQualityCategoryRead]


class GovQualityTrendRead(CamelModel):
    """质量趋势（按天的**可见**问题数）。"""

    days: list[str]
    opened: list[int]
    closed: list[int]
