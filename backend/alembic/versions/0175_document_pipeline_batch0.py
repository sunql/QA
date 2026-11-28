"""文档上传异步化底座（0175）：上传意图 + 处理任务。

- `document_upload_intent`：幂等与中断恢复——
  `(actor_scope, idempotency_key)` UNIQUE 为幂等的 DB 层兜底
  （并发同键第二次 INSERT 抛 IntegrityError，响亮失败而非重复入队）；
  `ck_document_intent_state` 钉住意图状态枚举。
- `document_processing_job`：持久化排队/租约/重试——
  **部分唯一索引** `uq_document_job_active_catalog`
  `(catalog_id) WHERE state IN ('QUEUED','LEASED','RUNNING')` 保证
  每 catalog 仅一个活动 job；`ix_document_job_claim` 支撑 Worker 领取扫描。
  ORM（`app/domain/document_pipeline_models.py`）与迁移必须双向一致
  （本仓 schema drift 已知坑）。
- 纯新建，零回填；downgrade drop 表（批 0 未上则无数据）。

Revision ID: 0175；down_revision: 0174（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0175"
down_revision = "0174"
branch_labels = None
depends_on = None

_INTENT_STATE_CHECK = "state IN ('RECEIVED','COMMITTED','FAILED')"
_JOB_STATE_CHECK = (
    "state IN ('QUEUED','LEASED','RUNNING','SUCCEEDED','FAILED')"
)
_JOB_STAGE_CHECK = "stage IN ('PARSE','INDEX')"
_JOB_ACTIVE_WHERE = "state IN ('QUEUED','LEASED','RUNNING')"


def upgrade() -> None:
    op.create_table(
        "document_upload_intent",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("actor_scope", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("request_fingerprint", sa.String(64), nullable=False),
        sa.Column("object_key", sa.String(512), nullable=False),
        sa.Column("state", sa.String(24), nullable=False, server_default="RECEIVED"),
        sa.Column("response_ref", JSONB, nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(_INTENT_STATE_CHECK, name="ck_document_intent_state"),
    )
    op.create_index(
        "uq_document_upload_intent_key", "document_upload_intent",
        ["actor_scope", "idempotency_key"], unique=True,
    )

    op.create_table(
        "document_processing_job",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("catalog_id", sa.BigInteger, nullable=False),
        sa.Column("stage", sa.String(24), nullable=False, server_default="PARSE"),
        sa.Column("state", sa.String(24), nullable=False, server_default="QUEUED"),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="0"),
        sa.Column("priority", sa.Integer, nullable=False, server_default="0"),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_token", sa.String(36), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column("page_count", sa.Integer, nullable=True),
        sa.Column("duration_ms", sa.Integer, nullable=True),
        sa.Column(
            "created_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["catalog_id"],
            ["document_catalog.id"],
            name="fk_document_job_catalog",
        ),
        sa.CheckConstraint(_JOB_STATE_CHECK, name="ck_document_job_state"),
        sa.CheckConstraint(_JOB_STAGE_CHECK, name="ck_document_job_stage"),
    )
    # ⚠️ 部分唯一索引（不是普通唯一索引）：每 catalog 至多一个活动 job。
    # 必须与 ORM `uq_document_job_active_catalog`（postgresql_where 同谓词）一致。
    op.create_index(
        "uq_document_job_active_catalog", "document_processing_job",
        ["catalog_id"], unique=True,
        postgresql_where=sa.text(_JOB_ACTIVE_WHERE),
    )
    op.create_index(
        "ix_document_job_claim", "document_processing_job",
        ["state", "next_run_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_document_job_claim", table_name="document_processing_job")
    op.drop_index("uq_document_job_active_catalog", table_name="document_processing_job")
    op.drop_table("document_processing_job")
    op.drop_index("uq_document_upload_intent_key", table_name="document_upload_intent")
    op.drop_table("document_upload_intent")
