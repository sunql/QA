"""ONT-05 · 规则函数与动作绑定 —— 隔离沙箱数据模型（V1.4 第六批）。

**边界（任务书版本裁决）**：这些表只承载**隔离测试沙箱**的能力注册、对象绑定、
试算预览、沙箱授权凭据、幂等意图账本、模拟结果账本、运行时间线与隔离审计。
它们不写任何真实业务表（采购草稿 / 工作流 / outbox / 队列），也不产生外发。

默认关闭由 ``ENABLE_ONTOLOGY_ACTIONS`` 开关承担，非沙箱环境（APP_ENV != test
或数据库不是 ``qa_metadata_test*``）即使误开开关也会在服务入口被拒绝。
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntFk, BigIntPk


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Ont05Capability(Base):
    """已注册的规则 / 只读函数 / 受控动作（只允许内置白名单 handler）。"""

    __tablename__ = "ont05_capability"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    handler_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    params_schema: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="ENABLED"
    )
    disabled_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "kind", "name", "version", name="uq_ont05_capability_version"
        ),
        Index("ix_ont05_capability_kind_name", "kind", "name"),
        CheckConstraint(
            "kind IN ('RULE','FUNCTION','ACTION')",
            name="ck_ont05_capability_kind",
        ),
        CheckConstraint(
            "status IN ('ENABLED','DISABLED')",
            name="ck_ont05_capability_status",
        ),
        CheckConstraint("version >= 1", name="ck_ont05_capability_version"),
    )


class Ont05ObjectBinding(Base):
    """对象 ↔ 已注册能力绑定（乐观并发 revision；只引用注册项）。"""

    __tablename__ = "ont05_object_binding"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    object_code: Mapped[str] = mapped_column(String(20), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    capability_name: Mapped[str] = mapped_column(String(64), nullable=False)
    capability_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("ont05_capability.id", ondelete="RESTRICT"),
        nullable=False,
    )
    allowed_roles: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "object_code",
            "kind",
            "capability_name",
            name="uq_ont05_binding_object_kind_name",
        ),
        Index("ix_ont05_binding_capability", "capability_id"),
        CheckConstraint(
            "kind IN ('RULE','FUNCTION','ACTION')",
            name="ck_ont05_binding_kind",
        ),
        CheckConstraint("revision >= 1", name="ck_ont05_binding_revision"),
    )


class Ont05SandboxObject(Base):
    """隔离沙箱对象实例（组织 A/B 同号 X-01 的权威值来源）。"""

    __tablename__ = "ont05_sandbox_object"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    organization_code: Mapped[str] = mapped_column(String(64), nullable=False)
    object_code: Mapped[str] = mapped_column(String(20), nullable=False)
    item_code: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity: Mapped[float] = mapped_column(
        Numeric(18, 4), nullable=False, default=0
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="OPEN"
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "organization_code",
            "object_code",
            "item_code",
            name="uq_ont05_sandbox_object_identity",
        ),
        CheckConstraint(
            "status IN ('OPEN','CLOSED')",
            name="ck_ont05_sandbox_object_status",
        ),
        CheckConstraint(
            "revision >= 1", name="ck_ont05_sandbox_object_revision"
        ),
    )


class Ont05Preview(Base):
    """只读试算预览（不产生授权 / 模拟登记）。"""

    __tablename__ = "ont05_preview"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    preview_id: Mapped[str] = mapped_column(String(36), nullable=False)
    execution_id: Mapped[str] = mapped_column(String(36), nullable=False)
    intent_id: Mapped[str] = mapped_column(String(36), nullable=False)
    organization_code: Mapped[str] = mapped_column(String(64), nullable=False)
    operator: Mapped[str] = mapped_column(String(64), nullable=False)
    object_code: Mapped[str] = mapped_column(String(20), nullable=False)
    item_code: Mapped[str] = mapped_column(String(64), nullable=False)
    action_id: Mapped[str] = mapped_column(String(64), nullable=False)
    object_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    target_qty: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    requested_qty: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    canonical_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False)
    function_version: Mapped[int] = mapped_column(Integer, nullable=False)
    action_version: Mapped[int] = mapped_column(Integer, nullable=False)
    binding_version: Mapped[int] = mapped_column(Integer, nullable=False)
    rule_conclusion: Mapped[str] = mapped_column(String(16), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="VALID")
    intent_summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("preview_id", name="uq_ont05_preview_preview_id"),
        Index("ix_ont05_preview_intent", "intent_id"),
        Index(
            "ix_ont05_preview_object_status",
            "organization_code",
            "object_code",
            "item_code",
            "status",
        ),
        CheckConstraint(
            "rule_conclusion IN ('PASS','REJECT')",
            name="ck_ont05_preview_rule_conclusion",
        ),
        CheckConstraint(
            "status IN ('VALID','INVALIDATED','CONSUMED')",
            name="ck_ont05_preview_status",
        ),
    )


class Ont05Grant(Base):
    """沙箱授权凭据（独立授权员批准 / 拒绝 / 撤销；只存服务端可验证摘要）。"""

    __tablename__ = "ont05_grant"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    grant_id: Mapped[str] = mapped_column(String(36), nullable=False)
    organization_code: Mapped[str] = mapped_column(String(64), nullable=False)
    operator: Mapped[str] = mapped_column(String(64), nullable=False)
    approver: Mapped[str | None] = mapped_column(String(64), nullable=True)
    object_code: Mapped[str] = mapped_column(String(20), nullable=False)
    item_code: Mapped[str] = mapped_column(String(64), nullable=False)
    action_id: Mapped[str] = mapped_column(String(64), nullable=False)
    preview_id: Mapped[str] = mapped_column(String(36), nullable=False)
    intent_id: Mapped[str] = mapped_column(String(36), nullable=False)
    object_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    target_qty: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    canonical_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False)
    function_version: Mapped[int] = mapped_column(Integer, nullable=False)
    action_version: Mapped[int] = mapped_column(Integer, nullable=False)
    binding_version: Mapped[int] = mapped_column(Integer, nullable=False)
    tool_version: Mapped[int] = mapped_column(Integer, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    semantic_version: Mapped[str] = mapped_column(String(32), nullable=False)
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    decided_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)

    __table_args__ = (
        UniqueConstraint("grant_id", name="uq_ont05_grant_grant_id"),
        Index("ix_ont05_grant_intent", "intent_id"),
        Index("ix_ont05_grant_org_status", "organization_code", "status"),
        CheckConstraint(
            "status IN ('PENDING','APPROVED','REJECTED','REVOKED',"
            "'EXPIRED','STALE','CONSUMED')",
            name="ck_ont05_grant_status",
        ),
        CheckConstraint(
            "approver IS NULL OR approver <> operator",
            name="ck_ont05_grant_not_self",
        ),
    )


class Ont05Intent(Base):
    """幂等意图账本（服务端签发逻辑意图 id；唯一约束含组织/主体/动作/摘要）。"""

    __tablename__ = "ont05_intent"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    intent_id: Mapped[str] = mapped_column(String(36), nullable=False)
    execution_id: Mapped[str] = mapped_column(String(36), nullable=False)
    # V1.4 接线消费线（W3）：P1-06 执行上下文投影（服务端派生，不接受客户端入参）。
    step_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    preview_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    sandbox_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="ISOLATED_SANDBOX"
    )
    organization_code: Mapped[str] = mapped_column(String(64), nullable=False)
    principal: Mapped[str] = mapped_column(String(64), nullable=False)
    action_id: Mapped[str] = mapped_column(String(64), nullable=False)
    object_code: Mapped[str] = mapped_column(String(20), nullable=False)
    item_code: Mapped[str] = mapped_column(String(64), nullable=False)
    object_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    target_qty: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    canonical_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="DRAFT")
    simulation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    grant_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    claim_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    versions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    intent_summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    result_payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    committed_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("intent_id", name="uq_ont05_intent_intent_id"),
        UniqueConstraint(
            "idempotency_key", name="uq_ont05_intent_idempotency_key"
        ),
        # 任务书 T06 点名的唯一约束：沙箱 + 组织 + 主体 + 动作 + 规范摘要 +
        # 同一逻辑意图标识（不依赖 requestId）。
        UniqueConstraint(
            "sandbox_mode",
            "organization_code",
            "principal",
            "action_id",
            "canonical_digest",
            "intent_id",
            name="uq_ont05_intent_scope",
        ),
        Index("ix_ont05_intent_scope_lookup", "organization_code", "principal"),
        Index("ix_ont05_intent_run", "run_id"),
        CheckConstraint(
            "status IN ('DRAFT','CLAIMED','COMMITTED','BLOCKED','FAILED','FROZEN')",
            name="ck_ont05_intent_status",
        ),
    )


class Ont05SimulationResult(Base):
    """隔离测试账本：沙箱模拟结果（禁止写真实业务表）。"""

    __tablename__ = "ont05_simulation_result"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    simulation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    intent_id: Mapped[str] = mapped_column(String(36), nullable=False)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    organization_code: Mapped[str] = mapped_column(String(64), nullable=False)
    operator: Mapped[str] = mapped_column(String(64), nullable=False)
    object_code: Mapped[str] = mapped_column(String(20), nullable=False)
    item_code: Mapped[str] = mapped_column(String(64), nullable=False)
    action_id: Mapped[str] = mapped_column(String(64), nullable=False)
    target_qty: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    before_qty: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    after_qty: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="SIMULATED"
    )
    versions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    audit_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "simulation_id", name="uq_ont05_simulation_simulation_id"
        ),
        UniqueConstraint("intent_id", name="uq_ont05_simulation_intent"),
        CheckConstraint(
            "status IN ('SIMULATED')", name="ck_ont05_simulation_status"
        ),
    )


class Ont05Run(Base):
    """ONT-05 运行（按 runId 追踪唯一结果或失败原因）。"""

    __tablename__ = "ont05_run"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    intent_id: Mapped[str] = mapped_column(String(36), nullable=False)
    execution_id: Mapped[str] = mapped_column(String(36), nullable=False)
    # V1.4 接线消费线（W3）：P1-06 执行上下文投影（服务端派生，不接受客户端入参）。
    step_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    organization_code: Mapped[str] = mapped_column(String(64), nullable=False)
    operator: Mapped[str] = mapped_column(String(64), nullable=False)
    object_code: Mapped[str] = mapped_column(String(20), nullable=False)
    item_code: Mapped[str] = mapped_column(String(64), nullable=False)
    action_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="DRY_RUN")
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    finished_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("run_id", name="uq_ont05_run_run_id"),
        UniqueConstraint("intent_id", name="uq_ont05_run_intent"),
        Index("ix_ont05_run_org_time", "organization_code", "created_time"),
        CheckConstraint(
            "status IN ('DRY_RUN','PENDING_GRANT','GRANTED','REJECTED',"
            "'CLAIMED','SIMULATED','BLOCKED','FROZEN','FAILED')",
            name="ck_ont05_run_status",
        ),
    )


class Ont05RunEvent(Base):
    """运行时间线事件（脱敏标识 + 版本 + 原因）。"""

    __tablename__ = "ont05_run_event"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("ont05_run.run_id", ondelete="CASCADE"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    stage: Mapped[str] = mapped_column(String(16), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    versions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    redacted_refs: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("run_id", "seq", name="uq_ont05_run_event_seq"),
        CheckConstraint(
            "stage IN ('DRY_RUN','AUTHORIZE','EXECUTE','RECOVER','BLOCKED')",
            name="ck_ont05_run_event_stage",
        ),
        CheckConstraint(
            "outcome IN ('PASS','FAIL','INFO')",
            name="ck_ont05_run_event_outcome",
        ),
    )


class Ont05SandboxAudit(Base):
    """隔离测试审计（仅沙箱决策；不写真实 audit_log / audit_outbox）。"""

    __tablename__ = "ont05_sandbox_audit"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    organization_code: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        Index("ix_ont05_audit_org_time", "organization_code", "created_time"),
        CheckConstraint(
            "decision IN ('ALLOW','DENY')",
            name="ck_ont05_audit_decision",
        ),
    )
