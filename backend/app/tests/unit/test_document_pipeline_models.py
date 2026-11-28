"""批 0 两张新表的 ORM 契约：字段/约束/索引（防 schema drift）。

谓词文本/枚举串**逐字断言**（不只 is not None / 子串）：单侧改 predicate
（如漏掉 LEASED）是本批已点名的 drift 坑，任何一侧被改都必须有测试响。
"""

from __future__ import annotations

import sqlalchemy as sa

from app.domain.document_pipeline_models import (
    DocumentProcessingJob,
    DocumentUploadIntent,
)

#: 部分唯一索引谓词（与迁移 0175 / test_orm_schema_ssot.py 同口径逐字一致）
_JOB_ACTIVE_PREDICATE = "state IN ('QUEUED','LEASED','RUNNING')"
_JOB_STATE_ENUM = "state IN ('QUEUED','LEASED','RUNNING','SUCCEEDED','FAILED')"
_INTENT_STATE_ENUM = "state IN ('RECEIVED','COMMITTED','FAILED')"


def _columns(model) -> dict[str, sa.Column]:
    return {c.name: c for c in model.__table__.columns}


def _checkByName(model, name: str) -> sa.CheckConstraint:
    checks = [c for c in model.__table__.constraints
              if isinstance(c, sa.CheckConstraint) and c.name == name]
    assert checks, f"缺少 CHECK 约束 {name}"
    return checks[0]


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
    # 意图状态枚举逐字钉住（与迁移 0175 的 ck_document_intent_state 同串）
    assert str(_checkByName(DocumentUploadIntent,
                            "ck_document_intent_state").sqltext) == _INTENT_STATE_ENUM, (
        "intent state CHECK 枚举串与契约不一致（ORM 侧）"
    )


def test_job_partial_unique_index_one_active_per_catalog() -> None:
    cols = _columns(DocumentProcessingJob)
    for name in ("catalog_id", "stage", "state", "attempt", "priority",
                 "next_run_at", "lease_until", "lease_token",
                 "error_code", "error_message", "page_count", "duration_ms"):
        assert name in cols, f"缺字段 {name}"
    # 按名取（仓内口径 test_orm_schema_ssot.py：dialect_options，而非 getattr）；
    # 未来新增第二个部分唯一索引不会静默换对象
    idx = next((i for i in DocumentProcessingJob.__table__.indexes
                if i.name == "uq_document_job_active_catalog"), None)
    assert idx is not None, "必须有 uq_document_job_active_catalog（每 catalog 一个活动 job）"
    assert idx.unique is True, "uq_document_job_active_catalog 必须是 unique"
    assert {c.name for c in idx.columns} == {"catalog_id"}
    # 谓词文本逐字比对（is not None 只能发现谓词被删，发现不了被改）
    where = idx.dialect_options["postgresql"].get("where")
    assert where is not None, "缺 postgresql_where 谓词"
    assert str(where) == _JOB_ACTIVE_PREDICATE, (
        f"部分唯一索引谓词与迁移不一致：{str(where)!r} != {_JOB_ACTIVE_PREDICATE!r}"
    )


def test_job_state_check_constraint() -> None:
    # 枚举串逐字比对（子串断言会被截断枚举绕过，如漏 LEASED）
    assert str(_checkByName(DocumentProcessingJob,
                            "ck_document_job_state").sqltext) == _JOB_STATE_ENUM, (
        "job state CHECK 枚举串与契约不一致（ORM 侧）"
    )
    assert str(_checkByName(DocumentProcessingJob,
                            "ck_document_job_stage").sqltext) == "stage IN ('PARSE','INDEX')", (
        "job stage CHECK 枚举串与契约不一致（ORM 侧）"
    )
