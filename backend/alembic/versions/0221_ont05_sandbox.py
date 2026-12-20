"""0221：ONT-05 规则函数与动作绑定 —— 隔离沙箱表（V1.4 第六批）。

新增表（全部为**隔离测试沙箱**专用，禁止写真实业务表 / 外发）：

- ``ont05_capability``：已注册的规则 / 只读函数 / 受控动作（版本化，白名单 handler）
- ``ont05_object_binding``：对象 ↔ 能力绑定（revision 乐观并发）
- ``ont05_sandbox_object``：沙箱对象实例（组织 A/B 同号 X-01 的权威值）
- ``ont05_preview``：只读试算预览
- ``ont05_grant``：沙箱授权凭据（独立授权员批准/拒绝/撤销）
- ``ont05_intent``：幂等意图账本（服务端签发意图 id + 唯一约束）
- ``ont05_simulation_result``：隔离模拟结果账本
- ``ont05_run`` / ``ont05_run_event``：运行与脱敏时间线
- ``ont05_sandbox_audit``：隔离审计（不写 audit_log / audit_outbox）

零数据写入、可逆（downgrade 逆序 drop）。Revision ID: 0221；down_revision: "0220"。

Create Date: 2026-12-20
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0221"
down_revision = "0220"
branch_labels = None
depends_on = None


def _timestamps(*, updated: bool = True) -> list[sa.Column]:
    cols = [
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        )
    ]
    if updated:
        cols.append(
            sa.Column(
                "updated_time",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            )
        )
    return cols


def upgrade() -> None:
    op.create_table(
        "ont05_capability",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("handler_ref", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "params_schema",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("disabled_reason", sa.String(length=128), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "kind", "name", "version", name="uq_ont05_capability_version"
        ),
        sa.CheckConstraint(
            "kind IN ('RULE','FUNCTION','ACTION')",
            name="ck_ont05_capability_kind",
        ),
        sa.CheckConstraint(
            "status IN ('ENABLED','DISABLED')",
            name="ck_ont05_capability_status",
        ),
        sa.CheckConstraint("version >= 1", name="ck_ont05_capability_version"),
    )
    op.create_index(
        "ix_ont05_capability_kind_name",
        "ont05_capability",
        ["kind", "name"],
    )

    op.create_table(
        "ont05_object_binding",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("object_code", sa.String(length=20), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("capability_name", sa.String(length=64), nullable=False),
        sa.Column("capability_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "allowed_roles",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["capability_id"],
            ["ont05_capability.id"],
            name="fk_ont05_binding_capability",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "object_code",
            "kind",
            "capability_name",
            name="uq_ont05_binding_object_kind_name",
        ),
        sa.CheckConstraint(
            "kind IN ('RULE','FUNCTION','ACTION')",
            name="ck_ont05_binding_kind",
        ),
        sa.CheckConstraint("revision >= 1", name="ck_ont05_binding_revision"),
    )
    op.create_index(
        "ix_ont05_binding_capability",
        "ont05_object_binding",
        ["capability_id"],
    )

    op.create_table(
        "ont05_sandbox_object",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("organization_code", sa.String(length=64), nullable=False),
        sa.Column("object_code", sa.String(length=20), nullable=False),
        sa.Column("item_code", sa.String(length=64), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_code",
            "object_code",
            "item_code",
            name="uq_ont05_sandbox_object_identity",
        ),
        sa.CheckConstraint(
            "status IN ('OPEN','CLOSED')",
            name="ck_ont05_sandbox_object_status",
        ),
        sa.CheckConstraint(
            "revision >= 1", name="ck_ont05_sandbox_object_revision"
        ),
    )

    op.create_table(
        "ont05_preview",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("preview_id", sa.String(length=36), nullable=False),
        sa.Column("execution_id", sa.String(length=36), nullable=False),
        sa.Column("intent_id", sa.String(length=36), nullable=False),
        sa.Column("organization_code", sa.String(length=64), nullable=False),
        sa.Column("operator", sa.String(length=64), nullable=False),
        sa.Column("object_code", sa.String(length=20), nullable=False),
        sa.Column("item_code", sa.String(length=64), nullable=False),
        sa.Column("action_id", sa.String(length=64), nullable=False),
        sa.Column("object_revision", sa.Integer(), nullable=False),
        sa.Column("target_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("requested_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("canonical_digest", sa.String(length=64), nullable=False),
        sa.Column("rule_version", sa.Integer(), nullable=False),
        sa.Column("function_version", sa.Integer(), nullable=False),
        sa.Column("action_version", sa.Integer(), nullable=False),
        sa.Column("binding_version", sa.Integer(), nullable=False),
        sa.Column("rule_conclusion", sa.String(length=16), nullable=False),
        sa.Column("failure_reason", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "intent_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("preview_id", name="uq_ont05_preview_preview_id"),
        sa.CheckConstraint(
            "rule_conclusion IN ('PASS','REJECT')",
            name="ck_ont05_preview_rule_conclusion",
        ),
        sa.CheckConstraint(
            "status IN ('VALID','INVALIDATED','CONSUMED')",
            name="ck_ont05_preview_status",
        ),
    )
    op.create_index("ix_ont05_preview_intent", "ont05_preview", ["intent_id"])
    op.create_index(
        "ix_ont05_preview_object_status",
        "ont05_preview",
        ["organization_code", "object_code", "item_code", "status"],
    )

    op.create_table(
        "ont05_grant",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("grant_id", sa.String(length=36), nullable=False),
        sa.Column("organization_code", sa.String(length=64), nullable=False),
        sa.Column("operator", sa.String(length=64), nullable=False),
        sa.Column("approver", sa.String(length=64), nullable=True),
        sa.Column("object_code", sa.String(length=20), nullable=False),
        sa.Column("item_code", sa.String(length=64), nullable=False),
        sa.Column("action_id", sa.String(length=64), nullable=False),
        sa.Column("preview_id", sa.String(length=36), nullable=False),
        sa.Column("intent_id", sa.String(length=36), nullable=False),
        sa.Column("object_revision", sa.Integer(), nullable=False),
        sa.Column("target_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("canonical_digest", sa.String(length=64), nullable=False),
        sa.Column("rule_version", sa.Integer(), nullable=False),
        sa.Column("function_version", sa.Integer(), nullable=False),
        sa.Column("action_version", sa.Integer(), nullable=False),
        sa.Column("binding_version", sa.Integer(), nullable=False),
        sa.Column("tool_version", sa.Integer(), nullable=False),
        sa.Column("policy_version", sa.String(length=32), nullable=False),
        sa.Column("semantic_version", sa.String(length=32), nullable=False),
        sa.Column(
            "summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("decided_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.String(length=64), nullable=True),
        sa.Column("revoke_reason", sa.String(length=128), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("grant_id", name="uq_ont05_grant_grant_id"),
        sa.CheckConstraint(
            "status IN ('PENDING','APPROVED','REJECTED','REVOKED',"
            "'EXPIRED','STALE','CONSUMED')",
            name="ck_ont05_grant_status",
        ),
        sa.CheckConstraint(
            "approver IS NULL OR approver <> operator",
            name="ck_ont05_grant_not_self",
        ),
    )
    op.create_index("ix_ont05_grant_intent", "ont05_grant", ["intent_id"])
    op.create_index(
        "ix_ont05_grant_org_status",
        "ont05_grant",
        ["organization_code", "status"],
    )

    op.create_table(
        "ont05_intent",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("intent_id", sa.String(length=36), nullable=False),
        sa.Column("execution_id", sa.String(length=36), nullable=False),
        sa.Column("preview_id", sa.String(length=36), nullable=True),
        sa.Column("run_id", sa.String(length=36), nullable=True),
        sa.Column("sandbox_mode", sa.String(length=32), nullable=False),
        sa.Column("organization_code", sa.String(length=64), nullable=False),
        sa.Column("principal", sa.String(length=64), nullable=False),
        sa.Column("action_id", sa.String(length=64), nullable=False),
        sa.Column("object_code", sa.String(length=20), nullable=False),
        sa.Column("item_code", sa.String(length=64), nullable=False),
        sa.Column("object_revision", sa.Integer(), nullable=False),
        sa.Column("target_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("canonical_digest", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("simulation_id", sa.String(length=36), nullable=True),
        sa.Column("grant_id", sa.String(length=36), nullable=True),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column("claim_token", sa.String(length=64), nullable=True),
        sa.Column(
            "versions", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "intent_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "result_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("committed_time", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("intent_id", name="uq_ont05_intent_intent_id"),
        sa.UniqueConstraint(
            "idempotency_key", name="uq_ont05_intent_idempotency_key"
        ),
        sa.UniqueConstraint(
            "sandbox_mode",
            "organization_code",
            "principal",
            "action_id",
            "canonical_digest",
            "intent_id",
            name="uq_ont05_intent_scope",
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT','CLAIMED','COMMITTED','BLOCKED','FAILED','FROZEN')",
            name="ck_ont05_intent_status",
        ),
    )
    op.create_index(
        "ix_ont05_intent_scope_lookup",
        "ont05_intent",
        ["organization_code", "principal"],
    )
    op.create_index("ix_ont05_intent_run", "ont05_intent", ["run_id"])

    op.create_table(
        "ont05_simulation_result",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("simulation_id", sa.String(length=36), nullable=False),
        sa.Column("intent_id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("organization_code", sa.String(length=64), nullable=False),
        sa.Column("operator", sa.String(length=64), nullable=False),
        sa.Column("object_code", sa.String(length=20), nullable=False),
        sa.Column("item_code", sa.String(length=64), nullable=False),
        sa.Column("action_id", sa.String(length=64), nullable=False),
        sa.Column("target_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("before_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("after_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "versions", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("audit_ref", sa.String(length=64), nullable=False),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "simulation_id", name="uq_ont05_simulation_simulation_id"
        ),
        sa.UniqueConstraint("intent_id", name="uq_ont05_simulation_intent"),
        sa.CheckConstraint(
            "status IN ('SIMULATED')", name="ck_ont05_simulation_status"
        ),
    )

    op.create_table(
        "ont05_run",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("intent_id", sa.String(length=36), nullable=False),
        sa.Column("execution_id", sa.String(length=36), nullable=False),
        sa.Column("organization_code", sa.String(length=64), nullable=False),
        sa.Column("operator", sa.String(length=64), nullable=False),
        sa.Column("object_code", sa.String(length=20), nullable=False),
        sa.Column("item_code", sa.String(length=64), nullable=False),
        sa.Column("action_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        *_timestamps(),
        sa.Column("finished_time", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", name="uq_ont05_run_run_id"),
        sa.UniqueConstraint("intent_id", name="uq_ont05_run_intent"),
        sa.CheckConstraint(
            "status IN ('DRY_RUN','PENDING_GRANT','GRANTED','REJECTED',"
            "'CLAIMED','SIMULATED','BLOCKED','FROZEN','FAILED')",
            name="ck_ont05_run_status",
        ),
    )
    op.create_index(
        "ix_ont05_run_org_time",
        "ont05_run",
        ["organization_code", "created_time"],
    )

    op.create_table(
        "ont05_run_event",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column(
            "versions", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "redacted_refs",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["ont05_run.run_id"],
            name="fk_ont05_run_event_run",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("run_id", "seq", name="uq_ont05_run_event_seq"),
        sa.CheckConstraint(
            "stage IN ('DRY_RUN','AUTHORIZE','EXECUTE','RECOVER','BLOCKED')",
            name="ck_ont05_run_event_stage",
        ),
        sa.CheckConstraint(
            "outcome IN ('PASS','FAIL','INFO')",
            name="ck_ont05_run_event_outcome",
        ),
    )

    op.create_table(
        "ont05_sandbox_audit",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("organization_code", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("resource_type", sa.String(length=32), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column(
            "detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "decision IN ('ALLOW','DENY')", name="ck_ont05_audit_decision"
        ),
    )
    op.create_index(
        "ix_ont05_audit_org_time",
        "ont05_sandbox_audit",
        ["organization_code", "created_time"],
    )


def downgrade() -> None:
    op.drop_index("ix_ont05_audit_org_time", table_name="ont05_sandbox_audit")
    op.drop_table("ont05_sandbox_audit")
    op.drop_table("ont05_run_event")
    op.drop_index("ix_ont05_run_org_time", table_name="ont05_run")
    op.drop_table("ont05_run")
    op.drop_table("ont05_simulation_result")
    op.drop_index("ix_ont05_intent_run", table_name="ont05_intent")
    op.drop_index("ix_ont05_intent_scope_lookup", table_name="ont05_intent")
    op.drop_table("ont05_intent")
    op.drop_index("ix_ont05_grant_org_status", table_name="ont05_grant")
    op.drop_index("ix_ont05_grant_intent", table_name="ont05_grant")
    op.drop_table("ont05_grant")
    op.drop_index("ix_ont05_preview_object_status", table_name="ont05_preview")
    op.drop_index("ix_ont05_preview_intent", table_name="ont05_preview")
    op.drop_table("ont05_preview")
    op.drop_table("ont05_sandbox_object")
    op.drop_index("ix_ont05_binding_capability", table_name="ont05_object_binding")
    op.drop_table("ont05_object_binding")
    op.drop_index("ix_ont05_capability_kind_name", table_name="ont05_capability")
    op.drop_table("ont05_capability")
