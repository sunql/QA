"""批 0 两张新表的 ORM 契约：字段/约束/索引（防 schema drift）。

谓词文本/枚举串**逐字断言**（不只 is not None / 子串）：单侧改 predicate
（如漏掉 LEASED）是本批已点名的 drift 坑，任何一侧被改都必须有测试响。
"""

from __future__ import annotations

import sqlalchemy as sa

from app.api.v1.document_jobs import ACTIVE_JOB_STATES
from app.domain.document_pipeline_models import (
    ACTIVE_VERSION_STATES,
    VERSION_STATUS_PENDING,
    VERSION_STATUS_PUBLISHED,
    VERSION_STATUS_SUPERSEDED,
    DocumentBlock,
    DocumentParseRun,
    DocumentProcessingJob,
    DocumentUploadIntent,
    DocumentVersion,
    RetrievalEvalRun,
)

#: 部分唯一索引谓词（与迁移 0175 / test_orm_schema_ssot.py 同口径逐字一致）
_JOB_ACTIVE_PREDICATE = "state IN ('QUEUED','LEASED','RUNNING')"
_JOB_STATE_ENUM = "state IN ('QUEUED','LEASED','RUNNING','SUCCEEDED','FAILED')"
_INTENT_STATE_ENUM = "state IN ('RECEIVED','COMMITTED','FAILED')"
#: 版本部分唯一索引谓词（与迁移 0176 / test_orm_schema_ssot.py 同口径逐字一致）：
#: 只约束 PENDING；PUBLISHED 与 PENDING 并存是换版期间的合法状态。
_VERSION_PENDING_PREDICATE = "status = 'PENDING'"
_VERSION_STATE_ENUM = "status IN ('PENDING','PUBLISHED','SUPERSEDED')"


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


def test_active_job_states_match_partial_unique_predicate() -> None:
    """API 层的 ``ACTIVE_JOB_STATES`` 必须与部分唯一索引谓词**逐字一致**。

    二者漂移的后果是隐蔽的：API 用一套状态判「有没有活动任务」去重，
    DB 用另一套状态建唯一索引 ⇒ 出现「API 认为没活动任务、DB 却拒绝写入」
    的窗口（并发 500）或「API 以为有活动任务、实际没有」的错误去重。
    """
    assert list(ACTIVE_JOB_STATES) == ["QUEUED", "LEASED", "RUNNING"]
    assert (
        "state IN (" + ",".join(f"'{s}'" for s in ACTIVE_JOB_STATES) + ")"
    ) == _JOB_ACTIVE_PREDICATE, (
        "ACTIVE_JOB_STATES 与部分唯一索引谓词漂移："
        f"{ACTIVE_JOB_STATES!r} ⇒ {_JOB_ACTIVE_PREDICATE!r}"
    )


def test_document_version_model_fields_exist() -> None:
    """fail-fast：列名拼写错误在 ORM 元数据阶段暴露。"""
    cols = {c.name for c in DocumentVersion.__table__.columns}
    assert cols == {
        "id", "catalog_id", "version_no", "version_label", "source_key",
        "sha256", "mime_type", "file_size", "effective_at", "created_by",
        "status", "created_time", "updated_time",
    }


def test_document_version_active_partial_index_predicate() -> None:
    """部分唯一索引谓词必须与迁移逐字一致（仓库 drift 已知坑）。"""
    idx = next(i for i in DocumentVersion.__table__.indexes
               if i.name == "uq_document_version_active_catalog")
    dio = idx.dialect_options["postgresql"]
    assert str(dio["where"]) == _VERSION_PENDING_PREDICATE
    assert "PUBLISHED" not in str(dio["where"]), (
        "PUBLISHED 不得进谓词：换版期间旧 PUBLISHED 必须与新 PENDING 并存"
    )


def test_document_version_check_constraint_and_version_no_index() -> None:
    """状态机枚举 + (catalog_id, version_no) 唯一索引逐字钉住。"""
    assert str(_checkByName(DocumentVersion,
                            "ck_document_version_status").sqltext) == _VERSION_STATE_ENUM, (
        "version status CHECK 枚举串与契约不一致（ORM 侧）"
    )
    idx = next(i for i in DocumentVersion.__table__.indexes
               if i.name == "uq_document_version_no")
    assert idx.unique is True
    assert {c.name for c in idx.columns} == {"catalog_id", "version_no"}


def test_active_version_states_lookup_semantics() -> None:
    """``ACTIVE_VERSION_STATES`` 是**查询**语义（当前活动版本）。

    它**不**等于部分唯一索引谓词：索引只约束 PENDING（至多一个待发布），
    PUBLISHED 可与 PENDING 并存；应用用本元组查「活动版本」时可能同时命中
    两行（Task 5 快照必须优先 PENDING）。
    """
    assert ACTIVE_VERSION_STATES == (
        VERSION_STATUS_PENDING, VERSION_STATUS_PUBLISHED,
    )
    assert VERSION_STATUS_SUPERSEDED not in ACTIVE_VERSION_STATES
    assert _VERSION_PENDING_PREDICATE == "status = 'PENDING'"
    assert (
        ACTIVE_VERSION_STATES != (VERSION_STATUS_PENDING,)
    ), "查询语义需要看 PUBLISHED；只有索引谓词是 PENDING-only"


# ---------------------------------------------------------------------------
# 批 2a（0177）：解析运行清单 + 解析块行
# ---------------------------------------------------------------------------


def test_document_parse_run_fields_exist() -> None:
    cols = {c.name for c in DocumentParseRun.__table__.columns}
    assert cols == {
        "id", "version_id", "run_no", "parser_name", "parser_config_hash",
        "schema_version", "block_count", "page_count", "quality_status",
        "supersedes_id", "error_code", "error_message", "engine",
        "per_page_summary", "created_time", "updated_time",
    }


def test_document_block_fields_exist() -> None:
    cols = {c.name for c in DocumentBlock.__table__.columns}
    assert cols == {
        "id", "parse_run_id", "block_no", "block_id", "block_type",
        "text", "original_text", "locator", "section_path",
        "is_boilerplate", "table_data",
        "revision", "review_status", "reviewed_by", "reviewed_at",
        "created_time", "updated_time",
    }


def test_document_block_unique_constraints() -> None:
    names = {i.name for i in DocumentBlock.__table__.indexes if i.unique}
    assert "uq_document_block_no" in names
    assert "uq_document_block_block_id" in names


# ---------------------------------------------------------------------------
# 批 2b-i（0179）：块样板标记/表格结构 + run 引擎维度
# ---------------------------------------------------------------------------

#: block_type 枚举（与迁移 0179 的 ck_document_block_type 同串，逐字钉住）
_BLOCK_TYPE_ENUM = "block_type IN ('text','table','table_row')"


def test_document_block_engine_columns_exist() -> None:
    cols = {c.name for c in DocumentBlock.__table__.columns}
    assert {"is_boilerplate", "table_data"} <= cols


def test_document_parse_run_engine_column() -> None:
    assert "engine" in {c.name for c in DocumentParseRun.__table__.columns}


def test_document_parse_run_per_page_summary_column() -> None:
    """0180：逐页 sourceMethod 证据（JSONB 可空，none_as_null 规则）。"""
    cols = _columns(DocumentParseRun)
    assert "per_page_summary" in cols
    assert cols["per_page_summary"].nullable is True
    assert cols["per_page_summary"].type.__class__.__name__ == "JSONB"
    assert cols["per_page_summary"].type.none_as_null is True


def test_block_type_check_includes_table_types() -> None:
    checks = [c.sqltext for c in DocumentBlock.__table__.constraints
              if isinstance(c, sa.CheckConstraint)]
    assert any("table_row" in str(sql) for sql in checks)
    # 逐字钉住（子串断言发现不了枚举被截断，如漏掉 table_row）
    assert str(_checkByName(DocumentBlock,
                            "ck_document_block_type").sqltext) == _BLOCK_TYPE_ENUM, (
        "block_type CHECK 枚举串与迁移 0179 契约不一致（ORM 侧）"
    )


def test_document_block_engine_columns_contract() -> None:
    """可空性契约：is_boilerplate 非空（服务端默认 false）；table_data 可空。"""
    cols = _columns(DocumentBlock)
    assert cols["is_boilerplate"].nullable is False
    assert cols["is_boilerplate"].server_default is not None
    assert "false" in str(cols["is_boilerplate"].server_default.arg)
    assert cols["table_data"].nullable is True
    assert cols["table_data"].type.__class__.__name__ == "JSONB"
    # 可空 JSONB 规则：none_as_null=True，否则 None 落 JSON null 而非 SQL NULL
    assert cols["table_data"].type.none_as_null is True
    assert _columns(DocumentParseRun)["engine"].nullable is True



# ---------------------------------------------------------------------------
# A5（0178）：检索评估运行快照
# ---------------------------------------------------------------------------


def test_retrieval_eval_run_fields_exist() -> None:
    """列名集合逐字钉住（fail-fast：拼写错误在 ORM 元数据阶段暴露）。"""
    cols = {c.name for c in RetrievalEvalRun.__table__.columns}
    assert cols == {
        "id", "run_at", "golden_version", "git_sha", "case_count",
        "corpus_doc_count", "metrics", "passed", "failures", "duration_ms",
        "engine", "created_time", "updated_time",
    }


def test_retrieval_eval_run_nullability_contract() -> None:
    """可空性契约：git_sha/failures/engine 可空，其余快照字段必填（0178 + 0181）。"""
    cols = _columns(RetrievalEvalRun)
    nullableNames = {name for name, col in cols.items() if col.nullable}
    assert nullableNames == {"git_sha", "failures", "engine"}, (
        f"可空列集合与契约不一致：{sorted(nullableNames)}"
    )
    assert not cols["metrics"].nullable, "metrics 必填（一次运行必有指标快照）"
    assert not cols["passed"].nullable, "passed 必填（门槛判定结果）"
