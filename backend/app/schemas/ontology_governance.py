"""本体治理面板 DTO（ONT-03 · V1.4 T02/T03/T04）。

⚠️ **敏感字段的口径**（任务书 T02 完成判据）：
「非管理员**不获取**草稿备注、提交人和内部检查详情」。

⇒ 本 DTO **根本不含**备注 / 提交人 / 内部检查结论这三类字段：
即使管理员调用也拿不到（面板只负责「在哪看」，不负责「搬运审核细节」）。
管理员**额外**能拿到的是「责任人身份」（`owner`）——那是待办分派必需的。
非管理员只拿到 ``ownerState``（是否已指定责任人），拿不到身份本身。

⇒ 「不复制审批表」：面板返回的是**引用**（kind + id + 稳定键 + 跳转路径），
审批记录本身仍在 ``discovery_review`` / ``semantic_release_check`` /
``audit_log`` 里，面板**不复制**、不缓存、不落表。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.domain.schemas import CamelModel

# ---- 待办种类（机器可读） ----
TODO_DISCOVERY_CANDIDATE = "DISCOVERY_CANDIDATE"
TODO_RELATION_REVIEW = "RELATION_REVIEW"
TODO_PROPOSAL_REVIEW = "PROPOSAL_REVIEW"
TODO_RELEASE_VALIDATION = "RELEASE_VALIDATION"

#: 责任人状态。
OWNER_ASSIGNED = "ASSIGNED"
OWNER_PENDING_MAINTAINANCE = "PENDING_MAINTAINANCE"


class GovernanceTodoRead(CamelModel):
    """一条治理待办（**引用**，不是审批记录的副本）。"""

    #: 种类（机器可读，见模块常量）。
    kind: str
    #: 稳定键 = ``kind:id`` ⇒ 同来源同记录只出现一次（去重口径）。
    stable_key: str
    #: 记录主键（跳回原审批页用）。
    record_id: int
    #: 标题（人类可读）。
    title: str
    #: 当前状态（原表的 status 字面量）。
    status: str
    #: 来源系统（``discovery`` / ``release`` / ``document``）。
    source: str
    #: 跳转路径（前端路由 + 查询参数）。
    href: str
    #: 是否已指定责任人。
    owner_state: str = OWNER_PENDING_MAINTAINANCE
    #: 责任人身份 —— **仅管理员可见**（非管理员为 None）。
    owner: str | None = None
    updated_time: datetime | None = None


class GovernanceChangeRead(CamelModel):
    """一条版本差异（结构化，机器可读）。"""

    kind: str
    severity: str
    risk_level: str
    section: str
    target: str
    field: str | None = None
    before: object | None = None
    after: object | None = None


class GovernanceDiffRead(CamelModel):
    """生效快照 vs 候选的差异（**按对象作用域收窄**）。"""

    baseline_release_id: int | None = None
    baseline_version: str | None = None
    candidate_release_id: int | None = None
    candidate_version: str | None = None
    candidate_status: str | None = None
    change_count: int = 0
    breaking_count: int = 0
    additive_count: int = 0
    cosmetic_count: int = 0
    has_breaking_changes: bool = False
    overall_risk_level: str = "INFO"
    covered_sections: list[str] = Field(default_factory=list)
    uncovered_sections: list[str] = Field(default_factory=list)
    partial: bool = False
    changes: list[GovernanceChangeRead] = Field(default_factory=list)
    #: 「已核验无影响 / 未完成 / 已裁剪 / 超时 / 阻断」的**口径说明**。
    note: str = ""


class GovernanceImpactItemRead(CamelModel):
    """一条下游影响（**服务端已裁剪**）。"""

    kind: str
    key: str
    label: str
    path: str
    class_names: list[str] = Field(default_factory=list)


class GovernanceImpactRead(CamelModel):
    """发布影响面核验结果。"""

    state: str
    blocks_activation: bool = False
    covered_dimensions: list[str] = Field(default_factory=list)
    pending_dimensions: list[str] = Field(default_factory=list)
    items: list[GovernanceImpactItemRead] = Field(default_factory=list)
    #: 被服务端裁剪掉的条目数（**不是**「没有影响」）。
    redacted_count: int = 0
    detail: str = ""


class GovernancePanelRead(CamelModel):
    """对象工作台的治理面板读模型（一个对象一次装配）。"""

    code: str
    #: 服务端判定的能力位（前端据此隐藏按钮，**不代替授权**）。
    can_maintain: bool = False
    #: 面板是否启用（开关关闭时前端直接回落原工作台）。
    enabled: bool = True
    todos: list[GovernanceTodoRead] = Field(default_factory=list)
    diff: GovernanceDiffRead | None = None
    impact: GovernanceImpactRead | None = None
    #: 覆盖度披露（哪些维度已核验、哪些尚未核验）。
    coverage_note: str = ""
