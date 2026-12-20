"""P1-08 · AI 应用管理数据模型（V1.4 第六批）。

承载「应用稳定键 + 组织范围 + 不可变版本」以及运行期快照：

- ``ai_application``：应用头（稳定键、组织范围、状态、活动/灰度版本指针、乐观锁 revision）；
- ``ai_application_version``：不可变版本（父版本、version_no、清单 JSONB、清单摘要、
  校验状态与结果、发布/退役人时、变更原因）；
- ``ai_application_grant``：应用授权（角色/用户/组织 → READ）；
- ``ai_knowledge_snapshot``：知识快照引用（版本化条款/证据定位，VALID 才可用）；
- ``ai_application_eval_report``：评测报告（独立保存 candidate_digest，避免清单摘要自引用）；
- ``ai_application_dataset_row``：应用只读数据集（通用 dataset_key + org_code + JSONB payload，
  不按应用编码写特殊分支）；
- ``ai_application_session`` / ``ai_application_run``：会话与运行固定快照（app/version/digest/
  executionId/证据定位）；
- ``ai_application_gray_hit``：灰度命中记录（T08 导出）。

默认关闭由 ``ENABLE_AI_APPLICATIONS`` 开关承担；关闭时整组路由不注册（404）。
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntFk, BigIntPk


def _utcnow() -> datetime:
    return datetime.now(UTC)


class AiApplication(Base):
    """AI 应用头（稳定键 + 组织范围 + 状态 + 当前指针）。"""

    __tablename__ = "ai_application"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    app_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    organization_scope: Mapped[str | None] = mapped_column(String(64), nullable=True)
    owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")
    active_version_id: Mapped[int | None] = mapped_column(BigIntPk, nullable=True)
    gray_version_id: Mapped[int | None] = mapped_column(BigIntPk, nullable=True)
    gray_audience: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    disabled_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    retired_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("app_key", name="uq_ai_application_app_key"),
        Index("ix_ai_application_status", "status"),
        CheckConstraint(
            "status IN ('ACTIVE','DISABLED','RETIRED')",
            name="ck_ai_application_status",
        ),
        CheckConstraint("revision >= 1", name="ck_ai_application_revision"),
    )


class AiApplicationVersion(Base):
    """应用不可变版本（发布后不可原地改；复制草稿另起新行）。"""

    __tablename__ = "ai_application_version"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    application_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("ai_application.id", ondelete="CASCADE", name="fk_ai_application_version_app"),
        nullable=False,
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_version_id: Mapped[int | None] = mapped_column(
        BigIntPk,
        ForeignKey(
            "ai_application_version.id",
            ondelete="SET NULL",
            name="fk_ai_application_version_parent",
        ),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="DRAFT")
    manifest: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    manifest_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    validation_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="UNVALIDATED"
    )
    validated_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    validation_result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    change_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    retired_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    retired_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "application_id", "version_no", name="uq_ai_application_version_no"
        ),
        Index(
            "ix_ai_application_version_app_status",
            "application_id",
            "status",
        ),
        CheckConstraint(
            "status IN ('DRAFT','VALIDATED','GRAY','PUBLISHED','RETIRED')",
            name="ck_ai_application_version_status",
        ),
        CheckConstraint(
            "validation_status IN ('UNVALIDATED','VALID','INVALID')",
            name="ck_ai_application_version_validation_status",
        ),
        CheckConstraint(
            "manifest_digest ~ '^[0-9a-f]{64}$'",
            name="ck_ai_application_version_digest",
        ),
        CheckConstraint(
            "version_no >= 1 AND revision >= 1",
            name="ck_ai_application_version_number",
        ),
    )


class AiApplicationGrant(Base):
    """应用授权（主体类型：ROLE / USER / ORG）。"""

    __tablename__ = "ai_application_grant"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    application_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("ai_application.id", ondelete="CASCADE", name="fk_ai_application_grant_app"),
        nullable=False,
    )
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_key: Mapped[str] = mapped_column(String(128), nullable=False)
    permission: Mapped[str] = mapped_column(String(16), nullable=False, default="READ")
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "application_id",
            "subject_type",
            "subject_key",
            name="uq_ai_application_grant_subject",
        ),
        Index("ix_ai_application_grant_app", "application_id"),
        CheckConstraint(
            "subject_type IN ('ROLE','USER','ORG')",
            name="ck_ai_application_grant_subject_type",
        ),
        CheckConstraint(
            "permission IN ('READ')",
            name="ck_ai_application_grant_permission",
        ),
    )


class AiKnowledgeSnapshot(Base):
    """知识快照条目（版本化定位；仅 VALID 且未过期可用）。"""

    __tablename__ = "ai_knowledge_snapshot"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    snapshot_id: Mapped[str] = mapped_column(String(128), nullable=False)
    item_key: Mapped[str] = mapped_column(String(128), nullable=False)
    document_id: Mapped[str] = mapped_column(String(128), nullable=False)
    version_id: Mapped[str] = mapped_column(String(64), nullable=False)
    locator: Mapped[str] = mapped_column(String(256), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="VALID")
    effective_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "snapshot_id", "item_key", name="uq_ai_knowledge_snapshot_item"
        ),
        Index("ix_ai_knowledge_snapshot_lookup", "snapshot_id"),
        CheckConstraint(
            "status IN ('VALID','REVOKED','EXPIRED')",
            name="ck_ai_knowledge_snapshot_status",
        ),
    )


class AiApplicationEvalReport(Base):
    """评测报告引用（单独关联 candidate_digest，避免清单摘要自引用）。"""

    __tablename__ = "ai_application_eval_report"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    report_id: Mapped[str] = mapped_column(String(128), nullable=False)
    candidate_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="RECORDED")
    sample_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("report_id", name="uq_ai_application_eval_report_id"),
        CheckConstraint(
            "status IN ('RECORDED','APPROVED','REVOKED')",
            name="ck_ai_application_eval_report_status",
        ),
        CheckConstraint(
            "candidate_digest ~ '^[0-9a-f]{64}$'",
            name="ck_ai_application_eval_report_digest",
        ),
    )


class AiApplicationDatasetRow(Base):
    """应用只读数据集行（通用 key + 组织 + JSONB payload）。"""

    __tablename__ = "ai_application_dataset_row"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    dataset_key: Mapped[str] = mapped_column(String(128), nullable=False)
    org_code: Mapped[str] = mapped_column(String(64), nullable=False)
    row_key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "dataset_key", "org_code", "row_key", name="uq_ai_application_dataset_row"
        ),
        Index("ix_ai_application_dataset_lookup", "dataset_key", "org_code"),
    )


class AiApplicationSession(Base):
    """会话快照：固定 app/version/digest/主体/组织范围。"""

    __tablename__ = "ai_application_session"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(36), nullable=False)
    application_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("ai_application.id", ondelete="CASCADE", name="fk_ai_application_session_app"),
        nullable=False,
    )
    app_key: Mapped[str] = mapped_column(String(64), nullable=False)
    version_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey(
            "ai_application_version.id",
            ondelete="RESTRICT",
            name="fk_ai_application_session_version",
        ),
        nullable=False,
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    manifest_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    principal: Mapped[str] = mapped_column(String(128), nullable=False)
    roles_snapshot: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    org_scope: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    hit_type: Mapped[str] = mapped_column(String(16), nullable=False, default="STABLE")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("session_id", name="uq_ai_application_session_id"),
        Index("ix_ai_application_session_owner", "principal", "app_key"),
        Index("ix_ai_application_session_app", "application_id"),
        CheckConstraint(
            "status IN ('ACTIVE','CLOSED')",
            name="ck_ai_application_session_status",
        ),
        CheckConstraint(
            "hit_type IN ('STABLE','GRAY')",
            name="ck_ai_application_session_hit_type",
        ),
    )


class AiApplicationRun(Base):
    """应用运行记录：关联 appId/appVersion/digest/executionId/证据定位。"""

    __tablename__ = "ai_application_run"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    execution_id: Mapped[str] = mapped_column(String(64), nullable=False)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    application_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("ai_application.id", ondelete="CASCADE", name="fk_ai_application_run_app"),
        nullable=False,
    )
    app_key: Mapped[str] = mapped_column(String(64), nullable=False)
    version_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey(
            "ai_application_version.id",
            ondelete="RESTRICT",
            name="fk_ai_application_run_version",
        ),
        nullable=False,
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    manifest_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    principal: Mapped[str] = mapped_column(String(128), nullable=False)
    roles_snapshot: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    org_scope: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    question: Mapped[str | None] = mapped_column(Text, nullable=True)
    parameters: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="SUCCEEDED")
    result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    evidence_locator: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    finished_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("run_id", name="uq_ai_application_run_id"),
        Index("ix_ai_application_run_app_time", "application_id", "created_time"),
        Index("ix_ai_application_run_owner", "principal", "app_key"),
        CheckConstraint(
            "status IN ('QUEUED','RUNNING','SUCCEEDED','FAILED','PAUSED','CANCELLED')",
            name="ck_ai_application_run_status",
        ),
        CheckConstraint(
            "manifest_digest ~ '^[0-9a-f]{64}$'",
            name="ck_ai_application_run_digest",
        ),
    )


class AiApplicationGrayHit(Base):
    """灰度命中记录（T08 灰度命中导出）。"""

    __tablename__ = "ai_application_gray_hit"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    application_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("ai_application.id", ondelete="CASCADE", name="fk_ai_application_gray_hit_app"),
        nullable=False,
    )
    version_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey(
            "ai_application_version.id",
            ondelete="CASCADE",
            name="fk_ai_application_gray_hit_version",
        ),
        nullable=False,
    )
    principal: Mapped[str] = mapped_column(String(128), nullable=False)
    route: Mapped[str] = mapped_column(String(16), nullable=False)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    hit_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        Index("ix_ai_application_gray_hit_app_time", "application_id", "hit_time"),
        CheckConstraint(
            "route IN ('RESOLVE','SESSION','QUERY')",
            name="ck_ai_application_gray_hit_route",
        ),
    )
