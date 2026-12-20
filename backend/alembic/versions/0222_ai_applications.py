"""0222：P1-08 AI 应用管理 —— 应用清单/版本/授权/快照/运行/灰度表（V1.4 第六批）。

新增表（全部为应用管理面，默认关闭 ``ENABLE_AI_APPLICATIONS``）：

- ``ai_application``：应用头（稳定键、组织范围、状态、活动/灰度指针、revision 乐观锁）
- ``ai_application_version``：不可变版本（父版本、version_no、清单 JSONB、摘要、校验结果）
- ``ai_application_grant``：应用授权（角色/用户/组织）
- ``ai_knowledge_snapshot``：知识快照条目（版本化定位）
- ``ai_application_eval_report``：评测报告引用（独立 candidate_digest，避免摘要自引用）
- ``ai_application_dataset_row``：通用只读数据集行（dataset_key + org_code + JSONB）
- ``ai_application_session``：会话快照（app/version/digest/主体/组织）
- ``ai_application_run``：运行记录（app/version/digest/executionId/证据定位）
- ``ai_application_gray_hit``：灰度命中记录

零数据写入、可逆（downgrade 逆序 drop）。Revision ID: 0222；down_revision: "0221"。

Create Date: 2026-12-20
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0222"
down_revision = "0221"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_application",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("app_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("organization_scope", sa.String(length=64), nullable=True),
        sa.Column("owner", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("active_version_id", sa.BigInteger(), nullable=True),
        sa.Column("gray_version_id", sa.BigInteger(), nullable=True),
        sa.Column("gray_audience", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("disabled_reason", sa.String(length=256), nullable=True),
        sa.Column("retired_reason", sa.String(length=256), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("app_key", name="uq_ai_application_app_key"),
        sa.CheckConstraint(
            "status IN ('ACTIVE','DISABLED','RETIRED')",
            name="ck_ai_application_status",
        ),
        sa.CheckConstraint("revision >= 1", name="ck_ai_application_revision"),
    )
    op.create_index("ix_ai_application_status", "ai_application", ["status"])

    op.create_table(
        "ai_application_version",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("application_id", sa.BigInteger(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("parent_version_id", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("manifest_digest", sa.String(length=64), nullable=False),
        sa.Column("validation_status", sa.String(length=16), nullable=False),
        sa.Column("validated_digest", sa.String(length=64), nullable=True),
        sa.Column(
            "validation_result",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("published_by", sa.String(length=64), nullable=True),
        sa.Column("published_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_by", sa.String(length=64), nullable=True),
        sa.Column("retired_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["ai_application.id"],
            name="fk_ai_application_version_app",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parent_version_id"],
            ["ai_application_version.id"],
            name="fk_ai_application_version_parent",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "application_id", "version_no", name="uq_ai_application_version_no"
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT','VALIDATED','GRAY','PUBLISHED','RETIRED')",
            name="ck_ai_application_version_status",
        ),
        sa.CheckConstraint(
            "validation_status IN ('UNVALIDATED','VALID','INVALID')",
            name="ck_ai_application_version_validation_status",
        ),
        sa.CheckConstraint(
            "manifest_digest ~ '^[0-9a-f]{64}$'",
            name="ck_ai_application_version_digest",
        ),
        sa.CheckConstraint(
            "version_no >= 1 AND revision >= 1",
            name="ck_ai_application_version_number",
        ),
    )
    op.create_index(
        "ix_ai_application_version_app_status",
        "ai_application_version",
        ["application_id", "status"],
    )

    op.create_table(
        "ai_application_grant",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("application_id", sa.BigInteger(), nullable=False),
        sa.Column("subject_type", sa.String(length=16), nullable=False),
        sa.Column("subject_key", sa.String(length=128), nullable=False),
        sa.Column("permission", sa.String(length=16), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["ai_application.id"],
            name="fk_ai_application_grant_app",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "application_id",
            "subject_type",
            "subject_key",
            name="uq_ai_application_grant_subject",
        ),
        sa.CheckConstraint(
            "subject_type IN ('ROLE','USER','ORG')",
            name="ck_ai_application_grant_subject_type",
        ),
        sa.CheckConstraint(
            "permission IN ('READ')",
            name="ck_ai_application_grant_permission",
        ),
    )
    op.create_index(
        "ix_ai_application_grant_app", "ai_application_grant", ["application_id"]
    )

    op.create_table(
        "ai_knowledge_snapshot",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("snapshot_id", sa.String(length=128), nullable=False),
        sa.Column("item_key", sa.String(length=128), nullable=False),
        sa.Column("document_id", sa.String(length=128), nullable=False),
        sa.Column("version_id", sa.String(length=64), nullable=False),
        sa.Column("locator", sa.String(length=256), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "snapshot_id", "item_key", name="uq_ai_knowledge_snapshot_item"
        ),
        sa.CheckConstraint(
            "status IN ('VALID','REVOKED','EXPIRED')",
            name="ck_ai_knowledge_snapshot_status",
        ),
    )
    op.create_index(
        "ix_ai_knowledge_snapshot_lookup", "ai_knowledge_snapshot", ["snapshot_id"]
    )

    op.create_table(
        "ai_application_eval_report",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("report_id", sa.String(length=128), nullable=False),
        sa.Column("candidate_digest", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=True),
        sa.Column("approved_count", sa.Integer(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("report_id", name="uq_ai_application_eval_report_id"),
        sa.CheckConstraint(
            "status IN ('RECORDED','APPROVED','REVOKED')",
            name="ck_ai_application_eval_report_status",
        ),
        sa.CheckConstraint(
            "candidate_digest ~ '^[0-9a-f]{64}$'",
            name="ck_ai_application_eval_report_digest",
        ),
    )

    op.create_table(
        "ai_application_dataset_row",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("dataset_key", sa.String(length=128), nullable=False),
        sa.Column("org_code", sa.String(length=64), nullable=False),
        sa.Column("row_key", sa.String(length=128), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "dataset_key",
            "org_code",
            "row_key",
            name="uq_ai_application_dataset_row",
        ),
    )
    op.create_index(
        "ix_ai_application_dataset_lookup",
        "ai_application_dataset_row",
        ["dataset_key", "org_code"],
    )

    op.create_table(
        "ai_application_session",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("application_id", sa.BigInteger(), nullable=False),
        sa.Column("app_key", sa.String(length=64), nullable=False),
        sa.Column("version_id", sa.BigInteger(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("manifest_digest", sa.String(length=64), nullable=False),
        sa.Column("principal", sa.String(length=128), nullable=False),
        sa.Column("roles_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("org_scope", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("hit_type", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["ai_application.id"],
            name="fk_ai_application_session_app",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["ai_application_version.id"],
            name="fk_ai_application_session_version",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("session_id", name="uq_ai_application_session_id"),
        sa.CheckConstraint(
            "status IN ('ACTIVE','CLOSED')",
            name="ck_ai_application_session_status",
        ),
        sa.CheckConstraint(
            "hit_type IN ('STABLE','GRAY')",
            name="ck_ai_application_session_hit_type",
        ),
    )
    op.create_index(
        "ix_ai_application_session_owner",
        "ai_application_session",
        ["principal", "app_key"],
    )
    op.create_index(
        "ix_ai_application_session_app",
        "ai_application_session",
        ["application_id"],
    )

    op.create_table(
        "ai_application_run",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("execution_id", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=True),
        sa.Column("application_id", sa.BigInteger(), nullable=False),
        sa.Column("app_key", sa.String(length=64), nullable=False),
        sa.Column("version_id", sa.BigInteger(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("manifest_digest", sa.String(length=64), nullable=False),
        sa.Column("principal", sa.String(length=128), nullable=False),
        sa.Column("roles_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("org_scope", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("question", sa.Text(), nullable=True),
        sa.Column("parameters", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "evidence_locator",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("finished_time", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["ai_application.id"],
            name="fk_ai_application_run_app",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["ai_application_version.id"],
            name="fk_ai_application_run_version",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("run_id", name="uq_ai_application_run_id"),
        sa.CheckConstraint(
            "status IN ('QUEUED','RUNNING','SUCCEEDED','FAILED','PAUSED','CANCELLED')",
            name="ck_ai_application_run_status",
        ),
        sa.CheckConstraint(
            "manifest_digest ~ '^[0-9a-f]{64}$'",
            name="ck_ai_application_run_digest",
        ),
    )
    op.create_index(
        "ix_ai_application_run_app_time",
        "ai_application_run",
        ["application_id", "created_time"],
    )
    op.create_index(
        "ix_ai_application_run_owner",
        "ai_application_run",
        ["principal", "app_key"],
    )

    op.create_table(
        "ai_application_gray_hit",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("application_id", sa.BigInteger(), nullable=False),
        sa.Column("version_id", sa.BigInteger(), nullable=False),
        sa.Column("principal", sa.String(length=128), nullable=False),
        sa.Column("route", sa.String(length=16), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=True),
        sa.Column(
            "hit_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["ai_application.id"],
            name="fk_ai_application_gray_hit_app",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["ai_application_version.id"],
            name="fk_ai_application_gray_hit_version",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "route IN ('RESOLVE','SESSION','QUERY')",
            name="ck_ai_application_gray_hit_route",
        ),
    )
    op.create_index(
        "ix_ai_application_gray_hit_app_time",
        "ai_application_gray_hit",
        ["application_id", "hit_time"],
    )


def downgrade() -> None:
    op.drop_index("ix_ai_application_gray_hit_app_time", table_name="ai_application_gray_hit")
    op.drop_table("ai_application_gray_hit")
    op.drop_index("ix_ai_application_run_owner", table_name="ai_application_run")
    op.drop_index("ix_ai_application_run_app_time", table_name="ai_application_run")
    op.drop_table("ai_application_run")
    op.drop_index("ix_ai_application_session_app", table_name="ai_application_session")
    op.drop_index("ix_ai_application_session_owner", table_name="ai_application_session")
    op.drop_table("ai_application_session")
    op.drop_index("ix_ai_application_dataset_lookup", table_name="ai_application_dataset_row")
    op.drop_table("ai_application_dataset_row")
    op.drop_table("ai_application_eval_report")
    op.drop_index("ix_ai_knowledge_snapshot_lookup", table_name="ai_knowledge_snapshot")
    op.drop_table("ai_knowledge_snapshot")
    op.drop_index("ix_ai_application_grant_app", table_name="ai_application_grant")
    op.drop_table("ai_application_grant")
    op.drop_index(
        "ix_ai_application_version_app_status",
        table_name="ai_application_version",
    )
    op.drop_table("ai_application_version")
    op.drop_index("ix_ai_application_status", table_name="ai_application")
    op.drop_table("ai_application")
