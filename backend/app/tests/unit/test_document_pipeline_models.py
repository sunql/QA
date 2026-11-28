"""批 0 两张新表的 ORM 契约：字段/约束/索引（防 schema drift）。"""

from __future__ import annotations

import sqlalchemy as sa

from app.domain.document_pipeline_models import (
    DocumentProcessingJob,
    DocumentUploadIntent,
)


def _columns(model) -> dict[str, sa.Column]:
    return {c.name: c for c in model.__table__.columns}


def test_intent_columns_and_unique_constraint() -> None:
    cols = _columns(DocumentUploadIntent)
    for name in ("actor_scope", "idempotency_key", "request_fingerprint",
                 "object_key", "state", "expires_at"):
        assert name in cols, f"缺字段 {name}"
    uniques = [i for i in DocumentUploadIntent.__table__.indexes
               if getattr(i, "unique", False)]
    scoped = [i for i in uniques
              if {c.name for c in i.columns} == {"actor_scope", "idempotency_key"}]
    assert scoped, "必须有 (actor_scope, idempotency_key) 唯一索引"


def test_job_partial_unique_index_one_active_per_catalog() -> None:
    cols = _columns(DocumentProcessingJob)
    for name in ("catalog_id", "stage", "state", "attempt", "priority",
                 "next_run_at", "lease_until", "lease_token",
                 "error_code", "error_message", "page_count", "duration_ms"):
        assert name in cols, f"缺字段 {name}"
    # 仓内取谓词的口径（test_orm_schema_ssot.py）：dialect_options，而非 getattr
    partials = [i for i in DocumentProcessingJob.__table__.indexes
                if getattr(i, "unique", False)
                and i.dialect_options["postgresql"].get("where") is not None]
    assert partials, "必须有部分唯一索引（每 catalog 一个活动 job）"
    idx = partials[0]
    assert {c.name for c in idx.columns} == {"catalog_id"}


def test_job_state_check_constraint() -> None:
    checks = [c for c in DocumentProcessingJob.__table__.constraints
              if isinstance(c, sa.CheckConstraint)]
    assert any("state" in str(c.sqltext) and "QUEUED" in str(c.sqltext)
               for c in checks), "state 需要 CHECK 约束钉住枚举"
