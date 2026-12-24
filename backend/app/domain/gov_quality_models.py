"""GOV-01 · **数据、本体与知识质量联查**的持久化模型（V1.5.1 B 线第三批）。

三张表
------
``gov_quality_scan_batch``
    一次**扫描批次**一行：批次号、起止、发起人、终态、**逐类检查状态**
    （``category_states`` JSONB）。它是「**检查未运行**与**零问题**分开显示」
    的唯一依据 —— 只看问题表无法区分「该类跑了且零问题」与「该类根本没跑」。

``gov_quality_issue``
    一行 = **一个对象在一个规则上的一个版本**上的质量问题（SSOT 问题台账）。
    去重键 = ``(object_key, rule_key, version_key)`` ⇒ **同一对象同规则同版本
    重复扫描不产生第二条问题、也不重复派发**。

    ⚠️ **只保存必要标识**：对象键 / 规则键 / 版本键 / 责任归属 / 证据标识
    （类名、文档 id、规则码……）。**不复制任何受限原文**（文档正文、答案正文、
    指标公式等一律不入库）。

``gov_quality_issue_event``
    问题**状态流水**（追加写）：发现 / 认领 / 整改 / 复检关闭 / 复发。
    ⇒ 「**关闭有证明**」与「**问题复发可追溯**」的证据来源。

⚠️ **ORM ⇄ 迁移 0231 逐字对称**：CHECK 表达式、约束名、索引名两边必须一致
（守卫 ``test_orm_check_constraints`` 断言 DB 有 ⇒ ORM 必须声明，
否则 alembic autogenerate 会提议 DROP）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Index,
    UniqueConstraint,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntPk, TimestampMixin, _utcnow

#: 问题状态取值（CHECK 与迁移 0231 逐字一致）。
STATUS_OPEN = "OPEN"  # 待处理
STATUS_IN_PROGRESS = "IN_PROGRESS"  # 整改中
STATUS_RESOLVED = "RESOLVED"  # 已整改、待复检
STATUS_CLOSED = "CLOSED"  # 复检通过、已关闭
ISSUE_STATUS_CHECK = (
    "status IN ('OPEN','IN_PROGRESS','RESOLVED','CLOSED')"
)

#: 严重度取值（CHECK 与迁移 0231 逐字一致）。
SEVERITY_HIGH = "HIGH"
SEVERITY_MEDIUM = "MEDIUM"
SEVERITY_LOW = "LOW"
SEVERITY_INFO = "INFO"
ISSUE_SEVERITY_CHECK = "severity IN ('HIGH','MEDIUM','LOW','INFO')"

#: 事件类型取值（CHECK 与迁移 0231 逐字一致）。
EVENT_DETECTED = "DETECTED"  # 首次发现（= 派发）
EVENT_ACKNOWLEDGED = "ACKNOWLEDGED"  # 认领 / 派单
EVENT_IN_PROGRESS = "IN_PROGRESS"  # 整改中
EVENT_RESOLVED = "RESOLVED"  # 提交整改、待复检
EVENT_RECHECK_CLOSED = "RECHECK_CLOSED"  # 复检通过、关闭
EVENT_REOPENED = "REOPENED"  # 复发（关闭后再次命中）
EVENT_REVIEWED = "REVIEWED"  # 人工复检结论（备注证据）
ISSUE_EVENT_TYPE_CHECK = (
    "event_type IN ('DETECTED','ACKNOWLEDGED','IN_PROGRESS','RESOLVED',"
    "'RECHECK_CLOSED','REOPENED','REVIEWED')"
)

#: 扫描终态（CHECK 与迁移 0231 逐字一致）。
SCAN_COMPLETED = "COMPLETED"  # 全部检查类都跑完
SCAN_PARTIAL = "PARTIAL"  # 部分检查类未跑 / 出错
SCAN_FAILED = "FAILED"  # 批次级失败
SCAN_STATUS_CHECK = "status IN ('COMPLETED','PARTIAL','FAILED')"


class GovQualityScanBatch(Base):
    """一次**扫描批次**（趋势与「未运行 vs 零问题」的依据）。"""

    __tablename__ = "gov_quality_scan_batch"
    __table_args__ = (
        CheckConstraint(SCAN_STATUS_CHECK, name="ck_gov_quality_scan_batch_status"),
        Index("ix_gov_quality_scan_batch_started", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 批次号（对外可引用的稳定标识，形如 ``GOV-20261224-3f9a``）。
    batch_no: Mapped[str] = mapped_column(sa.String(64), nullable=False, unique=True)
    #: 发起人（userId 字符串；``system`` 表示定时/批量触发）。
    actor: Mapped[str] = mapped_column(sa.String(100), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=_utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(
        sa.String(16),
        nullable=False,
        default=SCAN_COMPLETED,
        comment="COMPLETED / PARTIAL / FAILED",
    )
    #: 逐类检查状态：``{category: {"state": "OK|FINDINGS|NOT_RUN|ERROR",
    #: "issueCount": n, "detail": "..."}}``。
    #:
    #: ⚠️ ``state`` 的四态就是「未运行 vs 零问题」的分离点：
    #: ``OK`` = 跑了且零问题；``FINDINGS`` = 跑了且有问题；``NOT_RUN`` = 前提
    #: 不具备（未启用/无依赖）⇒ **不得记零**；``ERROR`` = 出错/超时 ⇒ 同样不记零。
    category_states: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=False,
        default=dict,
        server_default=sa.text("'{}'::jsonb"),
        comment=(
            "逐类检查状态：{category: {state: OK|FINDINGS|NOT_RUN|ERROR, "
            "issueCount, detail}}"
        ),
    )
    #: 本批次的问题对账：``{"created": n, "updated": n, "closed": n, "reopened": n}``。
    issue_counts: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=False,
        default=dict,
        server_default=sa.text("'{}'::jsonb"),
        comment="本批次问题对账：{created, updated, closed, reopened}",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<GovQualityScanBatch batch={self.batch_no!r} status={self.status!r}>"


class GovQualityIssue(Base):
    """一条**质量问题**（对象 × 规则 × 版本）的当前状态。"""

    __tablename__ = "gov_quality_issue"
    __table_args__ = (
        CheckConstraint(ISSUE_STATUS_CHECK, name="ck_gov_quality_issue_status"),
        CheckConstraint(ISSUE_SEVERITY_CHECK, name="ck_gov_quality_issue_severity"),
        UniqueConstraint(
            "object_key",
            "rule_key",
            "version_key",
            name="uq_gov_quality_issue_object_rule_version",
        ),
        Index("ix_gov_quality_issue_status", "status"),
        Index("ix_gov_quality_issue_category", "category"),
        Index("ix_gov_quality_issue_owner", "owner"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: **统一对象标识**（ONT-07 的 ``ontology_object_key`` 口径；文档/指标/回答
    #: 三类由 GOV-01 在同一格式下补齐，见 ``services/gov_quality/object_key.py``）。
    object_key: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    #: 对象种类（class / business / property / join / relation / document /
    #: metric / answer）—— 与 ``object_key`` 的前缀一一对应。
    object_kind: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    #: 规则键（规则清单里的稳定 key）。
    rule_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 问题类别（七类之一，见 ``services/gov_quality/rule_catalog.py``）。
    category: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    #: **版本键**：问题所依据的**对象版本**（类版本 / 文档版本标签 / 指标状态版本…）。
    #: 同一对象同一规则**版本变了** ⇒ 是新问题（新行），旧行由复检关闭。
    version_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    severity: Mapped[str] = mapped_column(
        sa.String(10),
        nullable=False,
        default=SEVERITY_MEDIUM,
        comment="HIGH / MEDIUM / LOW / INFO",
    )
    #: 问题标题（**模板拼装**，不含受限原文）。
    title: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    #: 责任归属（部门 code，ACL 口径）—— 非空 ⇒ 该部门成员可见。
    owner: Mapped[str | None] = mapped_column(sa.String(100), nullable=True)
    #: 责任人（用户名；可空 = 待认领）。
    responsible_user: Mapped[str | None] = mapped_column(sa.String(100), nullable=True)
    status: Mapped[str] = mapped_column(
        sa.String(16),
        nullable=False,
        default=STATUS_OPEN,
        comment="OPEN / IN_PROGRESS / RESOLVED / CLOSED",
    )
    #: 首次发现时间。
    first_seen_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=_utcnow
    )
    #: 最近一次命中时间（重复扫描只更新它，**不新建行**）。
    last_seen_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=_utcnow
    )
    #: 命中次数（同一对象同一规则被命中的累计次数；复发时 +1）。
    occurrence_count: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=1, server_default=sa.text("1")
    )
    #: 首次发现的批次号（派发凭据 ⇒ 证明「没有重复派发」）。
    first_batch_no: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 最近一次命中的批次号。
    last_batch_no: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 关闭时间（复检通过时写）。
    closed_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    #: 关闭证据（**标识级**：复检批次号、命中的检查类、结论）—— 不含正文。
    close_evidence: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    #: 命中证据（标识级：涉及的规则码 / 文档 id / 指标名……）。
    evidence: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        onupdate=_utcnow,
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<GovQualityIssue {self.rule_key}@{self.object_key} "
            f"status={self.status!r} occ={self.occurrence_count}>"
        )


class GovQualityIssueEvent(Base, TimestampMixin):
    """问题**状态流水**（追加写）：关闭有证明 + 复发可追溯。"""

    __tablename__ = "gov_quality_issue_event"
    __table_args__ = (
        CheckConstraint(
            ISSUE_EVENT_TYPE_CHECK, name="ck_gov_quality_issue_event_type"
        ),
        Index("ix_gov_quality_issue_event_issue", "issue_id", "created_time"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    issue_id: Mapped[int] = mapped_column(
        BigIntPk,
        sa.ForeignKey(
            "gov_quality_issue.id", ondelete="CASCADE", name="fk_gov_quality_event_issue"
        ),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    #: 触发该事件的批次号（复检关闭 / 复发都指回具体批次 ⇒ 证据可追）。
    batch_no: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 操作人（userId 字符串）。
    actor: Mapped[str] = mapped_column(sa.String(100), nullable=False)
    #: 备注 / 证据（**标识级**，不含受限原文）。
    detail: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<GovQualityIssueEvent issue={self.issue_id} type={self.event_type!r}>"
        )
