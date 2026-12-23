"""V1.5 B 线 · RULE-01 · 业务规则与决策表的领域模型。

两张表
------
1. ``business_rule_set``
   **一个决策表的一个版本**。版本身份 = ``(code, version)``；状态机
   ``DRAFT → APPROVED → PUBLISHED → ARCHIVED``。

   不变量
   ------
   - **草稿不写生效版**：编辑草稿只改 ``DRAFT`` 行，``PUBLISHED`` 行**不可变**；
   - **审批绑定摘要**：``approved_digest`` 记下审批时的定义摘要 ⇒ 审批后再改
     ⇒ 摘要不符 ⇒ **旧批准失效**（必须重新确认）；
   - **发布前闸门**：重复行 / 同级冲突 / 区间重叠一律阻止发布；
   - **有效期区间**：``effective_from`` / ``effective_to`` 左闭右开，空终点 = 长期有效。

2. ``business_rule_trial_run``
   **试算 / 历史回放**的留痕（只写本表 ⇒ **无业务副作用**）。

⚠️ 与 ``app.domain.models`` 的 import 方向：本模块 import ``models``（取
``Base`` / ``BigIntPk`` / ``TimestampMixin``），**反向不 import** ⇒ 无环。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sa_text
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntPk, TimestampMixin

_JSONB = postgresql.JSONB(astext_type=postgresql.TEXT())

#: 规则集状态机取值。
STATUS_DRAFT = "DRAFT"
STATUS_APPROVED = "APPROVED"
STATUS_PUBLISHED = "PUBLISHED"
STATUS_ARCHIVED = "ARCHIVED"

RULE_SET_STATUSES: tuple[str, ...] = (
    STATUS_DRAFT,
    STATUS_APPROVED,
    STATUS_PUBLISHED,
    STATUS_ARCHIVED,
)

#: 「未发布」= 仍然占着 ``code`` 的草稿状态（⇒ 同一 code 只允许一个在途草稿）。
OPEN_STATUSES: tuple[str, ...] = (STATUS_DRAFT, STATUS_APPROVED)


class BusinessRuleSet(Base, TimestampMixin):
    """一个决策表的一个版本。"""

    __tablename__ = "business_rule_set"
    __table_args__ = (
        UniqueConstraint("code", "version", name="uq_business_rule_set_code_version"),
        CheckConstraint(
            "status IN ('DRAFT','APPROVED','PUBLISHED','ARCHIVED')",
            name="ck_business_rule_set_status",
        ),
        CheckConstraint(
            "version > 0",
            name="ck_business_rule_set_version_positive",
        ),
        Index(
            "ix_business_rule_set_code_status",
            "code",
            "status",
            "effective_from",
            "effective_to",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 规则集编码（同一 code 的多个 version 是同一张逻辑规则的演进）。
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    #: 版本号（同一 code 递增；发布身份 = ``(code, version)``）。
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=sa_text("1")
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    #: 领域（决定可用字段目录）。
    domain: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=STATUS_DRAFT,
        server_default=sa_text("'DRAFT'"),
    )
    #: 决策表定义（字段声明 + 决策行）。
    definition: Mapped[dict[str, Any]] = mapped_column(_JSONB, nullable=False)
    #: 定义摘要（canonical JSON 的 sha256）：审批绑定 / 发布复核用。
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    #: 审批时绑定的摘要（发布时复核 ⇒ 审批后改动 ⇒ 旧批准失效）。
    approved_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return (
            f"<BusinessRuleSet code={self.code} version={self.version} "
            f"status={self.status}>"
        )


class BusinessRuleTrialRun(Base):
    """一次试算 / 历史回放的留痕（**只写本表** ⇒ 无业务副作用）。"""

    __tablename__ = "business_rule_trial_run"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_business_rule_trial_run_run_id"),
        CheckConstraint(
            "rule_version > 0",
            name="ck_business_rule_trial_run_version_positive",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False)
    #: 输入快照的摘要（同一快照 ⇒ 同一摘要 ⇒ 可复现）。
    snapshot_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    #: 试算结果（结论 + 命中解释 + 差异）。
    result: Mapped[dict[str, Any]] = mapped_column(_JSONB, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=sa_text("now()")
    )

    def __repr__(self) -> str:
        return (
            f"<BusinessRuleTrialRun run_id={self.run_id} "
            f"rule={self.rule_code}@{self.rule_version}>"
        )
