"""OPS-01 · V1.5.1 D 线 —— 反馈闭环的落库结构（迁移 0232）。

本包把 CHAT-01 落的 ``answer_feedback``（用户对一次执行的评价）接进
**运营闭环**：归因 → 争议裁定 → 题目审批 → 版本对比 → 修复重放 → 关闭。

## 两张表

- ``ops_feedback_case``：一条**题目样本**的当前状态（一个 case = 一个样本在
  一次执行上的反馈闭环）。
- ``ops_feedback_event``：**只增不改**的事件流水（归因 / 裁定 / 审批 / 重放 /
  关闭），用于「保留题目审批与重跑历史」。

## 关键约束（各有明确目的）

- **``sample_key`` = 题目键**：第一次反馈的执行号。**修复重放沿用同一个
  ``sample_key``** ⇒ 正式评分分母按 ``DISTINCT sample_key`` 计 ⇒
  **重放不重复入题**（G5 明确要求「不能把重复执行算新增题」）。
- **``(sample_key, execution_id)`` 唯一**：重复导入同一反馈（同一执行号）不会
  建出第二条 case ⇒ 反馈与用量都不重复累计（C09）。
- **状态机是单向推进**：``OPEN → ATTRIBUTED → ARBITRATED → APPROVED/REJECTED →
  CLOSED``；**重放不改原案件的状态**（原案件保持 APPROVED ⇒ 仍在正式分母里，
  重放本身是**新**案件，状态从 OPEN 起步）。
- **不存业务正文**：本表只存执行号、评分、原因码与运营备注 ⇒ 运营视图默认
  脱敏，且**不复制受限原文**。

⚠️ **ORM ⇄ 迁移 0232 逐字对称**：CHECK 表达式、列注释、索引名两边必须一致。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntPk, _utcnow

# ===== 状态 =====

STATE_OPEN = "OPEN"
STATE_ATTRIBUTED = "ATTRIBUTED"
STATE_ARBITRATED = "ARBITRATED"
STATE_APPROVED = "APPROVED"
STATE_REJECTED = "REJECTED"
STATE_CLOSED = "CLOSED"

CASE_STATES: tuple[str, ...] = (
    STATE_OPEN,
    STATE_ATTRIBUTED,
    STATE_ARBITRATED,
    STATE_APPROVED,
    STATE_REJECTED,
    STATE_CLOSED,
)

_STATE_CHECK = (
    "state IN ('OPEN','ATTRIBUTED','ARBITRATED','APPROVED','REJECTED',"
    "'CLOSED')"
)

# ===== 归因类别 =====

ATTR_RETRIEVAL = "RETRIEVAL"
ATTR_SQL_MAPPING = "SQL_MAPPING"
ATTR_PERMISSION = "PERMISSION"
ATTR_STALE_VERSION = "STALE_VERSION"
ATTR_DATA_QUALITY = "DATA_QUALITY"
ATTR_MODEL_ANSWER = "MODEL_ANSWER"
ATTR_OTHER = "OTHER"

ATTRIBUTIONS: tuple[str, ...] = (
    ATTR_RETRIEVAL,
    ATTR_SQL_MAPPING,
    ATTR_PERMISSION,
    ATTR_STALE_VERSION,
    ATTR_DATA_QUALITY,
    ATTR_MODEL_ANSWER,
    ATTR_OTHER,
)

_ATTRIBUTION_CHECK = (
    "attribution IS NULL OR attribution IN "
    "('RETRIEVAL','SQL_MAPPING','PERMISSION','STALE_VERSION',"
    "'DATA_QUALITY','MODEL_ANSWER','OTHER')"
)

# ===== 争议裁定结果 =====

ARB_UPHELD = "UPHELD"
ARB_PARTIAL = "PARTIAL"
ARB_DISMISSED = "DISMISSED"
ARB_DEFERRED = "DEFERRED"

ARBITRATIONS: tuple[str, ...] = (
    ARB_UPHELD,
    ARB_PARTIAL,
    ARB_DISMISSED,
    ARB_DEFERRED,
)

_ARBITRATION_CHECK = (
    "arbitration IS NULL OR arbitration IN "
    "('UPHELD','PARTIAL','DISMISSED','DEFERRED')"
)

# ===== 事件类型 =====

EVENT_INGESTED = "INGESTED"
EVENT_ATTRIBUTED = "ATTRIBUTED"
EVENT_ARBITRATED = "ARBITRATED"
EVENT_APPROVED = "APPROVED"
EVENT_REJECTED = "REJECTED"
EVENT_REPLAY_REGISTERED = "REPLAY_REGISTERED"
EVENT_CLOSED = "CLOSED"

EVENT_TYPES: tuple[str, ...] = (
    EVENT_INGESTED,
    EVENT_ATTRIBUTED,
    EVENT_ARBITRATED,
    EVENT_APPROVED,
    EVENT_REJECTED,
    EVENT_REPLAY_REGISTERED,
    EVENT_CLOSED,
)

_EVENT_CHECK = (
    "event_type IN ('INGESTED','ATTRIBUTED','ARBITRATED','APPROVED',"
    "'REJECTED','REPLAY_REGISTERED','CLOSED')"
)


class OpsFeedbackCase(Base):
    """一条反馈闭环案件（题目样本 × 执行）。"""

    __tablename__ = "ops_feedback_case"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 题目键 = 首次反馈的执行号（**修复重放沿用同一个键** ⇒ 不重复入题）。
    sample_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 本案对应的执行号（重放时是新执行号）。
    execution_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 会话 id（可空）。
    session_id: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 来源反馈行 id（``answer_feedback.id``；可空 = 手工登记的案件）。
    feedback_id: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    #: 评分（up / down，与反馈表同口径）。
    rating: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    #: 结构化原因码（可空，与反馈表同口径）。
    reason_code: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    #: 闭环状态。
    state: Mapped[str] = mapped_column(
        sa.String(24), nullable=False, default=STATE_OPEN
    )
    #: 归因类别（可空）。
    attribution: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    #: 归因说明（运营备注，不含业务原文）。
    attribution_note: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    #: 争议裁定结果（可空）。
    arbitration: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    #: 裁定说明（运营备注）。
    arbitration_note: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    #: 责任包（归因时登记 ⇒ 退化可追溯到责任方）。
    owner_package: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: **首个失败**说明（重放后仍保留 ⇒ 首个失败不被后续成功覆盖）。
    first_failure_note: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    #: 重放来源案件 id（本案是某案件的重放 ⇒ 可空）。
    replay_of_case_id: Mapped[int | None] = mapped_column(
        sa.BigInteger, nullable=True
    )
    #: 已登记的重放执行号（原始案件上记录 ⇒ 可空）。
    replay_execution_id: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 审批时间 / 关闭时间（可空）。
    approved_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    #: 最后一次操作人。
    actor: Mapped[str] = mapped_column(sa.String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    __table_args__ = (
        sa.CheckConstraint(_STATE_CHECK, name="ck_ops_feedback_case_state"),
        sa.CheckConstraint(
            _ATTRIBUTION_CHECK, name="ck_ops_feedback_case_attribution"
        ),
        sa.CheckConstraint(
            _ARBITRATION_CHECK, name="ck_ops_feedback_case_arbitration"
        ),
        sa.UniqueConstraint(
            "sample_key",
            "execution_id",
            name="uq_ops_feedback_case_sample_execution",
        ),
        sa.Index(
            "ix_ops_feedback_case_sample",
            "sample_key",
            "created_at",
        ),
        sa.Index(
            "ix_ops_feedback_case_state",
            "state",
            "created_at",
        ),
    )

    def toDict(self) -> dict[str, Any]:
        """读模型（不可变新对象；**不含任何正文**）。"""
        return {
            "id": self.id,
            "sampleKey": self.sample_key,
            "executionId": self.execution_id,
            "sessionId": self.session_id,
            "feedbackId": self.feedback_id,
            "rating": self.rating,
            "reasonCode": self.reason_code,
            "state": self.state,
            "attribution": self.attribution,
            "attributionNote": self.attribution_note,
            "arbitration": self.arbitration,
            "arbitrationNote": self.arbitration_note,
            "ownerPackage": self.owner_package,
            "firstFailureNote": self.first_failure_note,
            "replayOfCaseId": self.replay_of_case_id,
            "replayExecutionId": self.replay_execution_id,
            "approvedAt": self.approved_at.isoformat() if self.approved_at else None,
            "closedAt": self.closed_at.isoformat() if self.closed_at else None,
            "actor": self.actor,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
            "updatedAt": self.updated_at.isoformat() if self.updated_at else None,
        }


class OpsFeedbackEvent(Base):
    """反馈闭环事件（**只增不改**）。"""

    __tablename__ = "ops_feedback_event"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    event_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    actor: Mapped[str] = mapped_column(sa.String(100), nullable=False)
    #: 事件负载（摘要，不含业务原文）。
    payload: Mapped[dict[str, Any] | None] = mapped_column(
        sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=_utcnow
    )

    __table_args__ = (
        sa.CheckConstraint(_EVENT_CHECK, name="ck_ops_feedback_event_type"),
        sa.Index("ix_ops_feedback_event_case", "case_id", "created_at"),
    )

    def toDict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "caseId": self.case_id,
            "eventType": self.event_type,
            "actor": self.actor,
            "payload": self.payload,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
        }
