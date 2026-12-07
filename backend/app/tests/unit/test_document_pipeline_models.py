"""批 0 两张新表的 ORM 契约：字段/约束/索引（防 schema drift）。

谓词文本/枚举串**逐字断言**（不只 is not None / 子串）：单侧改 predicate
（如漏掉 LEASED）是本批已点名的 drift 坑，任何一侧被改都必须有测试响。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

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
    GraphicEvidence,
    GraphicRelation,
    InspectionItem,
    ProcessStep,
    RetrievalEvalRun,
    WorkbookIssue,
    WorkbookTemplate,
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


def test_job_columns_exact_set() -> None:
    """job 表列集合**逐字钉住**（fail-fast：列名拼写错误在 ORM 元数据阶段暴露）。

    批 5c T1（0197）加了三个时间戳列；本断言同时挡住「加了列忘了同步」
    与「列名拼错」两类漂移。DB 侧的同一份契约在
    `app/tests/integration/test_document_pipeline_models.py`（真实 PG）。
    """
    cols = {c.name for c in DocumentProcessingJob.__table__.columns}
    assert cols == {
        "id", "catalog_id", "stage", "kind", "state", "attempt", "priority",
        "next_run_at", "lease_until", "lease_token",
        "error_code", "error_message", "page_count", "duration_ms",
        "first_started_at", "attempt_started_at", "finished_at",
        "created_time", "updated_time",
    }


def test_job_time_columns_nullable() -> None:
    """0197 的三个时间戳列必须可空（历史行没有取值 ⇒ 落空，不是默认 0）。"""
    cols = _columns(DocumentProcessingJob)
    for name in ("first_started_at", "attempt_started_at", "finished_at"):
        assert cols[name].nullable is True, f"{name} 必须可空"
        assert cols[name].type.__class__.__name__ == "DateTime"
        assert cols[name].type.timezone is True, f"{name} 必须是 timestamptz"


def test_job_dashboard_indexes_declared() -> None:
    """批 5c 的六个看板索引必须在 ORM 侧声明（名 + 列序逐条比对）。

    ORM 与迁移 0197 必须**双向一致**：漏一侧 ⇒ drift 误报 / autogenerate 提议 DROP。
    """
    expected = {
        "ix_document_job_finished_at": ("finished_at",),
        "ix_document_job_first_started_at": ("first_started_at",),
        "ix_document_job_attempt_started_at": ("attempt_started_at",),
        "ix_document_job_state_stage": ("state", "stage"),
        "ix_document_job_kind_stage": ("kind", "stage"),
        "ix_document_job_created_at": ("created_time",),
    }
    declared = {
        index.name: tuple(c.name for c in index.columns)
        for index in DocumentProcessingJob.__table__.indexes
    }
    for name, columns in expected.items():
        assert name in declared, f"ORM 缺看板索引 {name}"
        assert declared[name] == columns, (
            f"{name} 列序与契约不一致：{declared[name]} != {columns}"
        )


def test_job_partial_unique_index_one_active_per_catalog() -> None:
    cols = _columns(DocumentProcessingJob)
    for name in ("catalog_id", "stage", "state", "attempt", "priority",
                 "next_run_at", "lease_until", "lease_token",
                 "error_code", "error_message", "page_count", "duration_ms",
                 # 批 5c T1（0197）：看板观测时间戳
                 "first_started_at", "attempt_started_at", "finished_at"):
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
        "per_page_summary", "artifact_key", "artifact_hash", "coverage",
        "created_time", "updated_time",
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

#: block_type 枚举（与迁移 0193 的 ck_document_block_type 同串，逐字钉住）
_BLOCK_TYPE_ENUM = "block_type IN ('text','table','table_row','image')"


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
        "block_type CHECK 枚举串与迁移 0193 契约不一致（ORM 侧）"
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


# ---------------------------------------------------------------------------
# 批 2b-iii-a（0182/0183）：Excel 作业指导书四契约表
# ---------------------------------------------------------------------------

#: 枚举串逐字钉住（与迁移 0182/0183 的 CHECK 同串）
_ANCHOR_TYPE_ENUM = "anchor_type IN ('one_cell','two_cell','absolute')"
_EVIDENCE_SOURCE_ENUM = "source_type IN ('native_xlsx','converted_xls','ocr')"
_EVIDENCE_STATUS_ENUM = "confirmation_status IN ('AUTO','CONFIRMED','REJECTED')"
_RELATION_REVIEW_ENUM = "review_status IN ('CANDIDATE','CONFIRMED','REJECTED')"

#: 四表共有的「挂 version/parse_run」FK（RESTRICT + 命名）
_RESTRICT = "RESTRICT"


def _foreignKeys(model) -> dict[str, sa.ForeignKeyConstraint]:
    return {
        c.name: c for c in model.__table__.constraints
        if isinstance(c, sa.ForeignKeyConstraint) and c.name
    }


def _assertRestrictFk(model, name: str, target: str) -> None:
    fk = _foreignKeys(model)[name]
    assert fk.ondelete == _RESTRICT, f"{name} 必须 ON DELETE RESTRICT"
    assert {e.column.table.name for e in fk.elements} == {target}, (
        f"{name} 目标表必须是 {target}"
    )


def test_graphic_evidence_fields_exist() -> None:
    cols = {c.name for c in GraphicEvidence.__table__.columns}
    assert cols == {
        "id", "version_id", "parse_run_id", "sheet_name", "cell_range",
        "object_id", "anchor_type", "page_coords", "object_role",
        "extracted_text", "media_key", "preview_key", "source_type",
        "confirmation_status", "media_sha256", "media_size",
        "created_time", "updated_time",
    }


def test_graphic_evidence_checks_defaults_and_jsonb() -> None:
    """锚点/来源/确认状态 CHECK 逐字钉住；page_coords 可空 JSONB + none_as_null。"""
    assert str(_checkByName(GraphicEvidence,
                            "ck_graphic_evidence_anchor_type").sqltext) == (
        _ANCHOR_TYPE_ENUM
    ), "anchor_type CHECK 枚举串与契约不一致（ORM 侧）"
    assert str(_checkByName(GraphicEvidence,
                            "ck_graphic_evidence_source_type").sqltext) == (
        _EVIDENCE_SOURCE_ENUM
    ), "source_type CHECK 枚举串与契约不一致（ORM 侧）"
    assert str(_checkByName(GraphicEvidence,
                            "ck_graphic_evidence_confirmation").sqltext) == (
        _EVIDENCE_STATUS_ENUM
    ), "confirmation_status CHECK 枚举串与契约不一致（ORM 侧）"

    cols = _columns(GraphicEvidence)
    assert cols["confirmation_status"].default.arg == "AUTO", (
        "confirmation_status 默认 AUTO（复核状态机归 2b-iii-b）"
    )
    assert cols["page_coords"].nullable is True
    assert cols["page_coords"].type.__class__.__name__ == "JSONB"
    # 可空 JSONB 规则：none_as_null=True，否则 None 落 JSON null 而非 SQL NULL
    assert cols["page_coords"].type.none_as_null is True


def test_graphic_evidence_extracted_text_column() -> None:
    """0184：形状文字/OCR 文本落 ``extracted_text``（可空 Text），不塞 page_coords。"""
    cols = _columns(GraphicEvidence)
    assert "extracted_text" in cols, "graphic_evidence 必须有 extracted_text 列"
    assert cols["extracted_text"].nullable is True
    assert cols["extracted_text"].type.__class__.__name__ == "Text"


def test_graphic_evidence_restrict_fks() -> None:
    _assertRestrictFk(GraphicEvidence, "fk_graphic_evidence_version", "document_version")
    _assertRestrictFk(GraphicEvidence, "fk_graphic_evidence_parse_run", "document_parse_run")


def test_graphic_relation_fields_exist() -> None:
    cols = {c.name for c in GraphicRelation.__table__.columns}
    assert cols == {
        "id", "version_id", "parse_run_id", "step_block_id", "figure_no",
        "evidence_id", "role", "match_basis", "review_status",
        "created_time", "updated_time",
    }


def test_graphic_relation_checks_and_default() -> None:
    assert str(_checkByName(GraphicRelation,
                            "ck_graphic_relation_review_status").sqltext) == (
        _RELATION_REVIEW_ENUM
    ), "review_status CHECK 枚举串与契约不一致（ORM 侧）"
    cols = _columns(GraphicRelation)
    assert cols["review_status"].default.arg == "CANDIDATE", (
        "review_status 默认 CANDIDATE（候选不参与问答）"
    )


def test_graphic_relation_restrict_fks() -> None:
    _assertRestrictFk(GraphicRelation, "fk_graphic_relation_version", "document_version")
    _assertRestrictFk(GraphicRelation, "fk_graphic_relation_parse_run", "document_parse_run")
    _assertRestrictFk(GraphicRelation, "fk_graphic_relation_step_block", "document_block")
    _assertRestrictFk(GraphicRelation, "fk_graphic_relation_evidence", "graphic_evidence")


def test_process_step_fields_exist() -> None:
    """工序及工步：原始值与规范化值双列（V0.2 §5）。"""
    cols = {c.name for c in ProcessStep.__table__.columns}
    assert cols == {
        "id", "version_id", "parse_run_id", "step_block_id",
        "process_name", "process_name_raw",
        "prev_process", "prev_process_raw",
        "next_process", "next_process_raw",
        "step_text", "step_text_normalized",
        "equipment", "equipment_raw",
        "material", "material_raw",
        "parameter", "parameter_raw",
        "control_point", "control_point_raw",
        "warning", "warning_raw",
        "created_time", "updated_time",
    }


def test_process_step_restrict_fks() -> None:
    _assertRestrictFk(ProcessStep, "fk_process_step_version", "document_version")
    _assertRestrictFk(ProcessStep, "fk_process_step_parse_run", "document_parse_run")
    _assertRestrictFk(ProcessStep, "fk_process_step_block", "document_block")


def test_inspection_item_fields_exist() -> None:
    cols = {c.name for c in InspectionItem.__table__.columns}
    assert cols == {
        "id", "version_id", "parse_run_id", "process_step_id",
        "item_name", "characteristic_symbol", "method", "sample_size",
        "frequency", "responsible_role", "reaction_plan",
        "record_requirement", "created_time", "updated_time",
    }


def test_inspection_item_restrict_fks() -> None:
    _assertRestrictFk(InspectionItem, "fk_inspection_item_version", "document_version")
    _assertRestrictFk(InspectionItem, "fk_inspection_item_parse_run", "document_parse_run")
    _assertRestrictFk(InspectionItem, "fk_inspection_item_process_step", "process_step")


# ---------------------------------------------------------------------------
# 批 2b-iii-b（0185）：声明式模板配置 + 问题代码
# ---------------------------------------------------------------------------

_WORKBOOK_ISSUE_ENUM = (
    "issue_code IN ('MISSING_FIELD','IMAGE_MISMATCH','PARAM_CONFLICT',"
    "'POSSIBLE_MISSING_PAGE','DUPLICATE_PAGE','UNKNOWN_TEMPLATE')"
)
_WORKBOOK_REVIEW_ENUM = "review_status IN ('OPEN','RESOLVED')"


def test_workbook_template_fields_exist() -> None:
    """声明式模板配置：字段集与 spec §数据模型逐字一致。"""
    cols = {c.name for c in WorkbookTemplate.__table__.columns}
    assert cols == {
        "id", "template_key", "template_name", "locate_phrases",
        "column_map", "step_band_rule", "figure_pattern", "enabled",
        "created_time", "updated_time",
    }


def test_workbook_template_key_unique_and_jsonb_rules() -> None:
    """template_key 必须 UNIQUE（新车间版式 = 加配置不改代码）。

    JSONB：locate_phrases 非空；column_map/step_band_rule 可空且
    none_as_null=True（本批占位 {"version": 1}，内部结构 2b-iii 后续按
    真实样本迭代，不在这批定死）。
    """
    table = WorkbookTemplate.__table__
    keyIdx = next(
        (i for i in table.indexes
         if i.unique and {c.name for c in i.columns} == {"template_key"}),
        None,
    )
    assert keyIdx is not None, "template_key 必须 UNIQUE"
    cols = _columns(WorkbookTemplate)
    assert cols["enabled"].default.arg is True, "enabled 默认 True（参与亲和度打分）"
    assert cols["locate_phrases"].nullable is False
    assert cols["locate_phrases"].type.__class__.__name__ == "JSONB"
    for name in ("column_map", "step_band_rule"):
        assert cols[name].nullable is True, f"{name} 可空（本批占位）"
        assert cols[name].type.none_as_null is True, f"{name} 必须 none_as_null=True"


def test_workbook_issue_fields_checks_and_jsonb() -> None:
    """问题代码表：CHECK 枚举逐字钉住 + detail 可空 JSONB none_as_null。"""
    cols = {c.name for c in WorkbookIssue.__table__.columns}
    assert cols == {
        "id", "version_id", "parse_run_id", "block_id", "issue_code",
        "detail", "review_status", "created_time", "updated_time",
    }
    assert str(_checkByName(WorkbookIssue,
                            "ck_workbook_issue_code").sqltext) == (
        _WORKBOOK_ISSUE_ENUM
    ), "issue_code CHECK 枚举串与契约不一致（ORM 侧）"
    assert str(_checkByName(WorkbookIssue,
                            "ck_workbook_issue_review_status").sqltext) == (
        _WORKBOOK_REVIEW_ENUM
    ), "review_status CHECK 枚举串与契约不一致（ORM 侧）"
    cols2 = _columns(WorkbookIssue)
    assert cols2["review_status"].default.arg == "OPEN", "review_status 默认 OPEN"
    assert cols2["block_id"].nullable is True, "block_id 可空（run 级问题不挂块）"
    assert cols2["detail"].nullable is True
    assert cols2["detail"].type.none_as_null is True, "detail 必须 none_as_null=True"


def test_workbook_issue_restrict_fks() -> None:
    _assertRestrictFk(WorkbookIssue, "fk_workbook_issue_version", "document_version")
    _assertRestrictFk(WorkbookIssue, "fk_workbook_issue_parse_run", "document_parse_run")
    _assertRestrictFk(WorkbookIssue, "fk_workbook_issue_block", "document_block")


# ---------------------------------------------------------------------------
# 批 5b（0196）：产物清单指针 + coverage
# ---------------------------------------------------------------------------

#: 与迁移 0196 逐字一致的三个 CHECK（子串断言发现不了被截断/被改写）
_ARTIFACT_PAIR_CHECK = "(artifact_key IS NULL) = (artifact_hash IS NULL)"
_ARTIFACT_HASH_CHECK = "artifact_hash IS NULL OR artifact_hash ~ '^[0-9a-f]{64}$'"
_COVERAGE_CHECK = "coverage IS NULL OR jsonb_typeof(coverage) = 'object'"

#: 迁移 0196 的模块名（用 importlib 按路径加载：alembic/versions 不是包）
_ARTIFACT_MIGRATION_STEM = "0196_document_parse_artifact_manifest"
_MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "alembic" / "versions"


def _loadArtifactMigration():
    """按路径加载迁移 0196 模块（alembic/versions 不是包 ⇒ 不能 import）。"""
    path = _MIGRATIONS_DIR / f"{_ARTIFACT_MIGRATION_STEM}.py"
    assert path.exists(), f"迁移文件不存在：{path}"
    spec = importlib.util.spec_from_file_location(
        f"_mig_{_ARTIFACT_MIGRATION_STEM}", path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _migrationArtifactChecks() -> dict[str, str]:
    """录下迁移 `upgrade()` 实际发给 `alembic.op` 的三个 CHECK（名 → SQL 文本）。"""
    module = _loadArtifactMigration()
    calls: list[tuple] = []

    class _FakeOp:
        def create_check_constraint(self, name, tableName, sqltext, **kwargs):
            calls.append((name, tableName, str(sqltext)))

        def __getattr__(self, name):
            def _unexpected(*args, **kwargs):
                calls.append((name, *args))

            return _unexpected

    original = module.op
    module.op = _FakeOp()
    try:
        module.upgrade()
    finally:
        module.op = original
    return {
        name: sqltext
        for name, _table, sqltext in calls
        if name.startswith("ck_document_parse_run_artifact")
        or name == "ck_document_parse_run_coverage"
    }


def test_document_parse_run_artifact_columns_contract() -> None:
    """0196：三列可空 + 长度 + coverage 的 none_as_null 仓库规则。"""
    cols = _columns(DocumentParseRun)
    assert cols["artifact_key"].nullable is True
    assert cols["artifact_key"].type.__class__.__name__ == "String"
    assert cols["artifact_key"].type.length == 512
    assert cols["artifact_hash"].nullable is True
    assert cols["artifact_hash"].type.length == 64
    assert cols["coverage"].nullable is True
    assert cols["coverage"].type.__class__.__name__ == "JSONB"
    assert cols["coverage"].type.none_as_null is True


def test_document_parse_run_artifact_check_constraints() -> None:
    """三个 CHECK 与迁移 0196 逐字一致（防 schema drift）。"""
    assert str(
        _checkByName(DocumentParseRun, "ck_document_parse_run_artifact_pair").sqltext
    ) == _ARTIFACT_PAIR_CHECK
    assert str(
        _checkByName(DocumentParseRun, "ck_document_parse_run_artifact_hash").sqltext
    ) == _ARTIFACT_HASH_CHECK
    assert str(
        _checkByName(DocumentParseRun, "ck_document_parse_run_coverage").sqltext
    ) == _COVERAGE_CHECK


def test_document_parse_run_artifact_checks_match_migration() -> None:
    """ORM 侧 CHECK ⇄ **迁移 0196 实际发出的** CHECK 逐字一致。

    为什么单测兜这一层（`alembic check` 兜不住）：alembic 比 CHECK 约束**只比名
    不比式** ⇒ 改了迁移侧（或 ORM 侧）的表达式，`alembic check` 依然报
    「No new upgrade operations detected」= 假绿。本仓先例见
    `test_discovery_models.py::test_迁移check表达式与orm逐字一致`。

    少了这一层，测试文件里硬写的第三份常量就只是「和 ORM 比」⇒ 迁移侧单方面
    漂移时无人报警。
    """
    migrationChecks = _migrationArtifactChecks()
    assert set(migrationChecks) == {
        "ck_document_parse_run_artifact_pair",
        "ck_document_parse_run_artifact_hash",
        "ck_document_parse_run_coverage",
    }, "迁移 0196 必须建出三个 CHECK 约束"
    for name, expression in migrationChecks.items():
        assert str(_checkByName(DocumentParseRun, name).sqltext) == expression, (
            f"CHECK 表达式 ORM ⇄ 迁移 0196 不一致：{name}"
        )

