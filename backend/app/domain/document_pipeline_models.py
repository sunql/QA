"""文档上传异步化（批 0，0175）：上传意图 + 处理任务。

**业务语义**：上传 API 把请求**先落库再排队**——
- `document_upload_intent`：幂等与中断恢复。作用域内幂等键唯一
  （`(actor_scope, idempotency_key)` UNIQUE），重复上传返回首次结果而非重复入队；
  `response_ref` 存首次响应引用，中断后凭 intent 恢复。
- `document_processing_job`：持久化排队/租约/重试。部分唯一索引
  `(catalog_id) WHERE state IN ('QUEUED','LEASED','RUNNING')` 保证
  **每 catalog 仅一个活动 job**（实现 clarification：spec 的「同阶段仅一个
  活动任务」以「每 catalog 一个活动 job 行 + 行内 stage 可推进」落地）；
  租约（`lease_until`/`lease_token`）支撑 Worker 崩溃后的任务回收。

照 `procurement_chase_models.py` 的结构：继承 `TimestampMixin`
（`created_time`/`updated_time` 非空 + `_utcnow` 默认），主键用 `BigIntPk`
（生产 BigInteger，SQLite 测试回落 Integer 自增）。
"""

from __future__ import annotations

from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy import DateTime, Float, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntFk, BigIntPk, TimestampMixin

#: document_entity_relation_candidate（0200）CHECK 约束（迁移侧同字面量，SSOT 在此）
DOC_REL_CANDIDATE_STATUS_CHECK = "status IN ('PENDING','ACCEPTED','REJECTED')"
DOC_REL_CANDIDATE_CONFIDENCE_CHECK = "confidence >= 0 AND confidence <= 1"


class DocumentUploadIntent(Base, TimestampMixin):
    """上传意图（幂等入口：同一作用域同一幂等键只入队一次）。"""

    __tablename__ = "document_upload_intent"
    __table_args__ = (
        # ⚠️ **UNIQUE**（不是普通索引）：幂等的 DB 层兜底——并发同键第二次
        # INSERT 直接抛 IntegrityError（响亮失败），而不是重复入队。
        sa.Index(
            "uq_document_upload_intent_key",
            "actor_scope", "idempotency_key", unique=True,
        ),
        # ③ upload-async 端点会推进意图状态机（受理→提交/失败），
        # CHECK 钉住枚举（与 job 表的 ck_document_job_state 对称）。
        sa.CheckConstraint(
            "state IN ('RECEIVED','COMMITTED','FAILED')",
            name="ck_document_intent_state",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 调用方作用域（租户/模块隔离幂等键，避免跨域键冲突）
    actor_scope: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 调用方幂等键（同 scope 内唯一）
    idempotency_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 请求指纹（内容哈希等，用于检测同键不同内容的语义冲突）
    request_fingerprint: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 对象存储键（上传文件落点）
    object_key: Mapped[str] = mapped_column(sa.String(512), nullable=False)
    #: 意图状态（RECEIVED = 已受理；后续由 ③ upload-async 端点推进）
    state: Mapped[str] = mapped_column(sa.String(24), nullable=False, default="RECEIVED")
    #: 首次响应引用（JSONB；重复请求原样返回）
    response_ref: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    #: 意图过期时间（过期后同键可重新发起）
    expires_at: Mapped[sa.DateTime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )


class DocumentProcessingJob(Base, TimestampMixin):
    """处理任务（持久化队列行：排队/租约/重试，每 catalog 仅一个活动 job）。"""

    __tablename__ = "document_processing_job"
    __table_args__ = (
        sa.CheckConstraint(
            "state IN ('QUEUED','LEASED','RUNNING','SUCCEEDED','FAILED')",
            name="ck_document_job_state",
        ),
        sa.CheckConstraint(
            "stage IN ('PARSE','INDEX')",
            name="ck_document_job_stage",
        ),
        # kind 两值 CHECK 与迁移 0191 逐字对称（0188/0190 同款坑）
        sa.CheckConstraint(
            "kind IN ('FULL','INDEX_ONLY')",
            name="ck_document_job_kind",
        ),
        # ⚠️ **部分唯一索引**（不是普通索引）：每 catalog 至多一个活动 job。
        # ORM 与迁移 0175 必须双向一致（本仓 schema drift 已知坑）——
        # 漏掉任一侧 ⇒ drift 误报或 autogenerate 提议 DROP。
        sa.Index(
            "uq_document_job_active_catalog", "catalog_id", unique=True,
            postgresql_where=sa.text("state IN ('QUEUED','LEASED','RUNNING')"),
        ),
        # Worker 领取扫描：按 state + 到期时间取下一批
        sa.Index("ix_document_job_claim", "state", "next_run_at"),
        # ── 批 5c（0197）：运行看板索引 ──────────────────────────────
        # 看板的六块查询都按「时间窗口 + 分组维度」打在 job 表上，故建 6 条索引。
        # ORM 与迁移 0197 必须**逐条对称**（名 + 列序）：漏任一侧 ⇒
        # drift 误报 / autogenerate 提议 DROP（本仓已知坑）。
        # 终态时间：看板窗口按 `finished_at` 落窗（半开区间 [since, until)）。
        # ⚠️ **部分索引**（0198）：只覆盖有终态时间的行，谓词文本与迁移 0198
        # **逐字一致**（本仓 schema drift 已知坑）。
        sa.Index(
            "ix_document_job_finished_at",
            "finished_at",
            postgresql_where=sa.text("finished_at IS NOT NULL"),
        ),
        # 首次领取时间：队列等待 = `first_started_at - created_time`
        sa.Index("ix_document_job_first_started_at", "first_started_at"),
        # 当前 attempt 开始时间：阶段耗时基准（parse/index/jobTotal）
        sa.Index("ix_document_job_attempt_started_at", "attempt_started_at"),
        # 分组维度：按 stage + kind 拆分队列/失败率/耗时
        sa.Index("ix_document_job_state_stage", "state", "stage"),
        sa.Index("ix_document_job_kind_stage", "kind", "stage"),
        # 入队时间（列名沿用仓内 TimestampMixin 的 `created_time`；
        # 索引名按看板口径叫 created_at）：看板「最老排队时长」扫描
        sa.Index("ix_document_job_created_at", "created_time"),
        sa.ForeignKeyConstraint(
            ["catalog_id"],
            ["document_catalog.id"],
            name="fk_document_job_catalog",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 所属文档目录行（document_catalog.id）；FK 列按仓内惯例用 BigIntFk（语义命名）
    catalog_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 处理阶段（行内推进：PARSE → INDEX）
    stage: Mapped[str] = mapped_column(sa.String(24), nullable=False, default="PARSE")
    #: 任务类型（批 3b Task 5，0191）：FULL = 完整管线（PARSE→INDEX）；
    #: INDEX_ONLY = 只跑 INDEX 段（沿用目标 parse_run 的 DB blocks，不新建 parse_run）。
    kind: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default="FULL", server_default="FULL"
    )
    #: 任务状态（QUEUED/LEASED/RUNNING 为活动态，受部分唯一索引约束）
    state: Mapped[str] = mapped_column(sa.String(24), nullable=False, default="QUEUED")
    #: 重试次数（0 = 首次）
    attempt: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    #: 优先级（越大越先；默认 0）
    priority: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    #: 下次可领取时间（重试退避）
    next_run_at: Mapped[sa.DateTime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False
    )
    #: 租约到期时间（到期未完成 ⇒ 任务可被重新领取）
    lease_until: Mapped[sa.DateTime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    #: 租约令牌（Worker 持有；续租/完成须携带，防误释放他人租约）
    lease_token: Mapped[str | None] = mapped_column(sa.String(36), nullable=True)
    #: 失败码（终态 FAILED 时落）
    error_code: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 失败详情（服务端排障用）
    error_message: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    #: 解析出的页数（观测用）
    page_count: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    #: 处理耗时毫秒（观测用）
    duration_ms: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    # ── 批 5c（0197）：运行看板观测时间戳 ────────────────────────────
    #: 首次被 Worker 领取的时间（看板：队列等待 = first_started_at - created_time）。
    #: 历史行没有该值 ⇒ 留空，看板以 dataNotes 计数，**不用 0 冒充**。
    first_started_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    #: 当前 attempt 的开始时间（看板：阶段耗时基准 = 阶段结束 - attempt_started_at）
    attempt_started_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    #: 终态时间（SUCCEEDED / 终态 FAILED；看板窗口按它落）
    finished_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )


#: 版本状态机常量（CHECK 与迁移 0176 逐字一致）。
VERSION_STATUS_PENDING = "PENDING"
VERSION_STATUS_PUBLISHED = "PUBLISHED"
VERSION_STATUS_SUPERSEDED = "SUPERSEDED"

#: 活动版本状态（PENDING/PUBLISHED）：供**查询**「当前活动版本」用（换版登记
#: 让位 + Worker 发布快照）。注意：部分唯一索引
#: ``uq_document_version_active_catalog`` 只约束 **PENDING**（每 catalog 至多
#: 一个待发布版本）；PUBLISHED 不在谓词内 ⇒ 换版期间旧 PUBLISHED 与新 PENDING
#: 并存（检索在原子切换前继续命旧版本）。「换版进行中不能再换」由活动 **job**
#: 检查承担，不由版本索引承担。
ACTIVE_VERSION_STATES: tuple[str, ...] = ("PENDING", "PUBLISHED")


class DocumentVersion(Base, TimestampMixin):
    """文档业务版本（批 1）。

    一行 = 目录的一个业务版本原件。``source_key`` 存 ``s3://<bucket>/<object>``
    完整 URL（与 ``document_catalog.storage_url`` 同形状，``readSourceBytes``
    直接消费）。状态机 PENDING → PUBLISHED → SUPERSEDED：
    换版登记 PENDING，Worker 成功后同事务切换为 PUBLISHED 并把旧 PUBLISHED
    置 SUPERSEDED；catalog.published_version_id 是发布指针，
    catalog 旧文件字段全部为投影（发布时刷新）。
    """

    __tablename__ = "document_version"

    __table_args__ = (
        # 每目录至多一个 **PENDING** 版本——换版登记时旧 PUBLISHED 与新
        # PENDING 必须并存（原子发布切换的前提）；PUBLISHED 不在谓词内。
        # 「换版进行中不能再换」由活动 job 检查承担（批 0
        # uq_document_job_active_catalog 同构）。ORM 与迁移双向一致。
        sa.Index(
            "uq_document_version_active_catalog",
            "catalog_id",
            unique=True,
            postgresql_where=sa.text(
                "status = 'PENDING'"
            ),
        ),
        sa.Index("uq_document_version_no", "catalog_id", "version_no", unique=True),
        sa.CheckConstraint(
            "status IN ('PENDING','PUBLISHED','SUPERSEDED')",
            name="ck_document_version_status",
        ),
        sa.ForeignKeyConstraint(
            ["catalog_id"],
            ["document_catalog.id"],
            name="fk_document_version_catalog",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    catalog_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    version_no: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    version_label: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    source_key: Mapped[str] = mapped_column(sa.String(512), nullable=False)
    sha256: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(sa.String(120), nullable=True)
    file_size: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)
    effective_at: Mapped[date | None] = mapped_column(sa.Date, nullable=True)
    created_by: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=VERSION_STATUS_PENDING
    )


#: 解析运行状态机常量（CHECK 与迁移 0177 逐字一致）。
PARSE_STATUS_PENDING = "PENDING"
PARSE_STATUS_READY = "READY"
PARSE_STATUS_FAILED = "FAILED"
#: 块类型（CHECK 与迁移 0193 逐字一致）：text = 普通文本；table = 表格结构块
#: （`table_data` 存行列/表头）；table_row = 表格行级化文本块（供向量检索）；
#: image = 图片 OCR 文本块（批 4b，0193 扩值）。
BLOCK_TYPE_TEXT = "text"
BLOCK_TYPE_TABLE = "table"
BLOCK_TYPE_TABLE_ROW = "table_row"
BLOCK_TYPE_IMAGE = "image"
BLOCK_TYPE_CHECK = "block_type IN ('text','table','table_row','image')"
#: 复核状态机常量（CHECK 与迁移 0177 逐字一致）
REVIEW_STATUS_AUTO = "AUTO"
REVIEW_STATUS_CONFIRMED = "CONFIRMED"
REVIEW_STATUS_CORRECTED = "CORRECTED"


class DocumentParseRun(Base, TimestampMixin):
    """解析运行清单（批 2a）：一次解析 = 一行，REINDEX 产生新 run。

    supersedes_id 指向该版本**当前最新 run（任意状态，含 FAILED）**——审计链不断。
    quality_status: PENDING（解析中）→ READY（落块完成）/ FAILED。
    """

    __tablename__ = "document_parse_run"

    __table_args__ = (
        sa.Index("uq_document_parse_run_no", "version_id", "run_no", unique=True),
        # 批 5c（0198）：看板 parse 耗时查询按 created_time 扫时间窗。
        # ORM 与迁移 0198 双向一致（本仓 schema drift 已知坑）。
        sa.Index("ix_document_parse_run_created_at", "created_time"),
        sa.CheckConstraint(
            "quality_status IN ('PENDING','READY','FAILED')",
            name="ck_document_parse_run_status",
        ),
        # 批 5b（0196）：产物清单指针成对 + 哈希形态 + coverage 必须是对象。
        # ⚠️ SQL 文本与迁移 0196 **逐字一致**（本仓 schema drift 已知坑）。
        sa.CheckConstraint(
            "(artifact_key IS NULL) = (artifact_hash IS NULL)",
            name="ck_document_parse_run_artifact_pair",
        ),
        sa.CheckConstraint(
            "artifact_hash IS NULL OR artifact_hash ~ '^[0-9a-f]{64}$'",
            name="ck_document_parse_run_artifact_hash",
        ),
        sa.CheckConstraint(
            "coverage IS NULL OR jsonb_typeof(coverage) = 'object'",
            name="ck_document_parse_run_coverage",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_document_parse_run_version",
        ),
        # 自引用：新 run 记下被它取代的上一 run（含 FAILED），审计链不断
        sa.ForeignKeyConstraint(
            ["supersedes_id"],
            ["document_parse_run.id"],
            name="fk_document_parse_run_supersedes",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    run_no: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    parser_name: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    parser_config_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    schema_version: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1)
    block_count: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    page_count: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    quality_status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=PARSE_STATUS_PENDING
    )
    supersedes_id: Mapped[int | None] = mapped_column(BigIntFk, nullable=True)
    error_code: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    #: 解析引擎维度（docling/paddle/...；None = 旧路径未走 sidecar）
    engine: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    #: 逐页解析来源证据（Task 3 的 ``perPage``：page/sourceMethod/chars/ms）。
    #: 对决统计区分「路由目标」与「引擎实际调用」；现状路径为 SQL NULL。
    #: ⚠️ 可空 JSONB 必须 `none_as_null=True`（仓库规则，见 table_data 注释）。
    per_page_summary: Mapped[list | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    #: 批 5b：产物清单对象键（`documents/{catalogId}/{versionId}/{parseRunId}/manifest.json`）；
    #: NULL = 旧 run 或产物写入失败。
    artifact_key: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    #: 批 5b：`manifest.json` 存储字节的 SHA-256（小写十六进制）；与 artifact_key 同生同灭。
    artifact_hash: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 批 5b：解析覆盖统计（解析时点算一次，复核不重算）。
    #: ⚠️ 可空 JSONB 必须 `none_as_null=True`（仓库规则，见 table_data 注释）。
    coverage: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )


class DocumentBlock(Base, TimestampMixin):
    """解析块行（批 2a）：统一 JSON 的 DB 形态，复核修订的本体。

    text = 当前文本（修正后为新文本）；original_text = 初始识别文本（不可变）。
    revision 为复核 CAS 版本号（CORRECT +1，CONFIRM 不变）。
    """

    __tablename__ = "document_block"

    __table_args__ = (
        sa.Index("uq_document_block_no", "parse_run_id", "block_no", unique=True),
        sa.Index("uq_document_block_block_id", "parse_run_id", "block_id", unique=True),
        sa.Index("ix_document_block_review", "parse_run_id", "review_status"),
        sa.CheckConstraint(
            BLOCK_TYPE_CHECK, name="ck_document_block_type"
        ),
        sa.CheckConstraint(
            "review_status IN ('AUTO','CONFIRMED','CORRECTED')",
            name="ck_document_block_review_status",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_document_block_run",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    parse_run_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    block_no: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    block_id: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    block_type: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=BLOCK_TYPE_TEXT
    )
    text: Mapped[str] = mapped_column(sa.Text, nullable=False)
    original_text: Mapped[str] = mapped_column(sa.Text, nullable=False)
    locator: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    section_path: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    #: B3 页眉/页脚重复样板标记（跨页重复 >60% 且页首/尾 10% 且 <80 字符）。
    #: **不删除**该块，只在切分时排除。server_default 保证存量/直插行回退为 false。
    is_boilerplate: Mapped[bool] = mapped_column(
        sa.Boolean,
        nullable=False,
        default=False,
        server_default=sa.text("false"),
        comment="B3 页眉/页脚重复样板（不删除，切分排除）",
    )
    #: B2 表格双表征的结构化数据（行列/表头/单元格）；非表格块为 NULL。
    #: ⚠️ 可空 JSONB 必须 `none_as_null=True`：否则 Python None 被序列化成 JSON
    #: `null` 而非 SQL NULL，`WHERE table_data IS NULL` 查不到行（Task 4 的 B2
    #: 提取器对「识别到表格但未解析成功」会合法产出 None）。
    table_data: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    revision: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    review_status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=REVIEW_STATUS_AUTO
    )
    reviewed_by: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )


class RetrievalEvalRun(Base, TimestampMixin):
    """检索评估运行快照（A5）。

    一行 = 一次 run_eval 的结果；golden 集与语料是仓内 JSON/文件（SSOT），
    本表只存快照与门槛判定，供只读页展示与两次运行对比。
    """

    __tablename__ = "retrieval_eval_run"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 本次运行开始时间（timestamptz，与仓内快照列同口径）
    run_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False
    )
    #: golden 集版本号（仓内 golden JSON 自带版本，随用例集变更递增）
    golden_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    #: 运行时代码版本（可空：本地未提交树/无 git 环境）
    git_sha: Mapped[str | None] = mapped_column(sa.String(40), nullable=True)
    #: 本次评估用例数
    case_count: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    #: 本次评估语料文档数
    corpus_doc_count: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    #: 四项指标快照（JSONB：指标名 → 值）
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False)
    #: 门槛判定结果（全部指标达标才为 true）
    passed: Mapped[bool] = mapped_column(sa.Boolean, nullable=False)
    #: 失败明细（JSONB：未达标指标/失败用例；全达标时为 NULL）
    failures: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    #: 运行耗时毫秒（观测用）
    duration_ms: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    #: 引擎对决维度（docling/paddle）；A5 原 golden 回归为 NULL
    engine: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)


# ---------------------------------------------------------------------------
# 批 2b-iii-a（0182/0183）：Excel 作业指导书四契约表
#
# 四表全部以 RESTRICT FK 挂 ``document_version`` / ``document_parse_run``：
# 删除序红线（批 2a）——新表必须先于 version 删除，否则 FK 拒绝删除。
# 表间依赖序：graphic_relation → graphic_evidence / document_block；
# inspection_item → process_step。未来删除 document_version 时的完整顺序
# （含既有批 2a 两跳）：
# inspection_item → process_step → graphic_relation → graphic_evidence →
# document_block → document_parse_run → document_version
# （见迁移 0182/0183 docstring）。
# ---------------------------------------------------------------------------

#: 绘图锚点类型（CHECK 与迁移 0182 逐字一致）
GRAPHIC_ANCHOR_ONE_CELL = "one_cell"
GRAPHIC_ANCHOR_TWO_CELL = "two_cell"
GRAPHIC_ANCHOR_ABSOLUTE = "absolute"
GRAPHIC_ANCHOR_CHECK = "anchor_type IN ('one_cell','two_cell','absolute')"
#: 绘图证据来源（CHECK 与迁移 0182 逐字一致）
GRAPHIC_SOURCE_NATIVE_XLSX = "native_xlsx"
GRAPHIC_SOURCE_CONVERTED_XLS = "converted_xls"
GRAPHIC_SOURCE_OCR = "ocr"
GRAPHIC_SOURCE_CHECK = "source_type IN ('native_xlsx','converted_xls','ocr')"
#: 证据确认状态（全枚举一次钉住：2b-iii-b 复核状态机直接扩展使用，
#: 避免届时再加迁移改 CHECK）
GRAPHIC_EVIDENCE_AUTO = "AUTO"
GRAPHIC_EVIDENCE_CONFIRMED = "CONFIRMED"
GRAPHIC_EVIDENCE_REJECTED = "REJECTED"
GRAPHIC_EVIDENCE_CHECK = "confirmation_status IN ('AUTO','CONFIRMED','REJECTED')"
#: 图文关系复核状态（CHECK 与迁移 0183 逐字一致）
GRAPHIC_RELATION_CANDIDATE = "CANDIDATE"
GRAPHIC_RELATION_CONFIRMED = "CONFIRMED"
GRAPHIC_RELATION_REJECTED = "REJECTED"
GRAPHIC_RELATION_CHECK = "review_status IN ('CANDIDATE','CONFIRMED','REJECTED')"

#: 问题代码（批 2b-iii-b，CHECK 与迁移 0185 逐字一致；全枚举一次钉死）
WORKBOOK_ISSUE_MISSING_FIELD = "MISSING_FIELD"
WORKBOOK_ISSUE_IMAGE_MISMATCH = "IMAGE_MISMATCH"
WORKBOOK_ISSUE_PARAM_CONFLICT = "PARAM_CONFLICT"
WORKBOOK_ISSUE_POSSIBLE_MISSING_PAGE = "POSSIBLE_MISSING_PAGE"
WORKBOOK_ISSUE_DUPLICATE_PAGE = "DUPLICATE_PAGE"
#: 版式识别失败/低置信（0186）：run 级问题（block_id=NULL），
#: Task 5 复核页据此提示人工重选模板。
WORKBOOK_ISSUE_UNKNOWN_TEMPLATE = "UNKNOWN_TEMPLATE"
WORKBOOK_ISSUE_CHECK = (
    "issue_code IN ('MISSING_FIELD','IMAGE_MISMATCH','PARAM_CONFLICT',"
    "'POSSIBLE_MISSING_PAGE','DUPLICATE_PAGE','UNKNOWN_TEMPLATE')"
)
#: 问题复核状态（OPEN 待处理 / RESOLVED 已解决）
WORKBOOK_REVIEW_OPEN = "OPEN"
WORKBOOK_REVIEW_RESOLVED = "RESOLVED"
WORKBOOK_REVIEW_CHECK = "review_status IN ('OPEN','RESOLVED')"


class GraphicEvidence(Base, TimestampMixin):
    """绘图及证据（Excel 作业指导书，批 2b-iii-a）。

    一行 = 一次「媒体放置」（V0.2 FX11：媒体可复用，同一图片多处放置分别
    记录——故 ``media_key``/``media_sha256`` 允许跨行重复）。仅媒体对象由
    绘图提取器本批直接填充；``object_role`` 本批只记 raw 推断，精化归
    2b-iii-b。``page_coords`` 存 DrawingML 对象偏移/页面坐标原值 + 归一化
    （JSONB 可空，``none_as_null=True`` 保证 None 落 SQL NULL）。
    """

    __tablename__ = "graphic_evidence"

    __table_args__ = (
        sa.CheckConstraint(GRAPHIC_ANCHOR_CHECK, name="ck_graphic_evidence_anchor_type"),
        sa.CheckConstraint(GRAPHIC_SOURCE_CHECK, name="ck_graphic_evidence_source_type"),
        sa.CheckConstraint(
            GRAPHIC_EVIDENCE_CHECK, name="ck_graphic_evidence_confirmation",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_graphic_evidence_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_graphic_evidence_parse_run",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    parse_run_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 工作表身份（页号语义 = 工作表序号，非打印页）
    sheet_name: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    #: 锚点单元格区间（如 D8:E12 / oneCellAnchor 的 from 单元格）
    cell_range: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: DrawingML 对象 ID
    object_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 锚点类型：one_cell / two_cell / absolute
    anchor_type: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: 对象偏移/页面坐标（EMU 原值 + 归一化；可空 JSONB，none_as_null）
    page_coords: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    #: 推断角色（照片/示意图/标注/箭头……2b-iii-b 精化，本批记 raw）
    object_role: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    #: 图形文字（DrawingML ``a:t`` 片段拼接）或 OCR 文本（0184 补列）；
    #: 两者都无时 NULL。**不塞 page_coords**——坐标 JSONB 不是文本落点。
    extracted_text: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    #: MinIO 原媒体 key（SHA-256 哈希命名）；纯形状/连线无媒体时为 NULL
    media_key: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    #: 预览 key（可空）
    preview_key: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    #: 来源类型：native_xlsx / converted_xls / ocr
    source_type: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    #: 确认状态（本批恒 AUTO；复核状态机归 2b-iii-b）
    confirmation_status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=GRAPHIC_EVIDENCE_AUTO
    )
    #: 媒体完整性（无媒体对象为 NULL）
    media_sha256: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    media_size: Mapped[int | None] = mapped_column(sa.BigInteger, nullable=True)


class GraphicRelation(Base, TimestampMixin):
    """图文关系（多对多，建表；2b-iii-b 填充匹配算法）。

    ``step_block_id`` 指向步骤块，``evidence_id`` 指向绘图证据；同一图号/
    同一媒体哈希可多行存在（V0.2：重复图号或媒体哈希均可存在）。
    ``review_status`` 候选（CANDIDATE）不参与问答，确认/拒绝归 2b-iii-b。
    """

    __tablename__ = "graphic_relation"

    __table_args__ = (
        sa.CheckConstraint(GRAPHIC_RELATION_CHECK, name="ck_graphic_relation_review_status"),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_graphic_relation_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_graphic_relation_parse_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["step_block_id"],
            ["document_block.id"],
            name="fk_graphic_relation_step_block",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["graphic_evidence.id"],
            name="fk_graphic_relation_evidence",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    parse_run_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 步骤块（document_block.id）
    step_block_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 图号（图1..图8，V0.2 样本语义；按空间位置匹配时可空）
    figure_no: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    #: 绘图证据（graphic_evidence.id）
    evidence_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 关联角色（2b-iii-b 填）
    role: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    #: 匹配依据（空间位置/标签/图号——2b-iii-b 填）
    match_basis: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    #: 复核状态：CANDIDATE（候选不参与问答）/ CONFIRMED / REJECTED
    review_status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=GRAPHIC_RELATION_CANDIDATE
    )


class ProcessStep(Base, TimestampMixin):
    """工序及工步（建表；2b-iii-b 填充）。

    V0.2 §5「保留原始值及任何规范化值」：每类语义字段成对出现
    （``*_raw`` 原文 + 无后缀规范化值）。``step_block_id`` 指向步骤原文块；
    工序级记录（无具体步骤块）可为 NULL。
    """

    __tablename__ = "process_step"

    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_process_step_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_process_step_parse_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["step_block_id"],
            ["document_block.id"],
            name="fk_process_step_block",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    parse_run_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 步骤原文块（document_block.id）；工序级记录可为 NULL
    step_block_id: Mapped[int | None] = mapped_column(BigIntFk, nullable=True)
    #: 工序名称（规范化值 / 原文）
    process_name: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    process_name_raw: Mapped[str | None] = mapped_column(sa.String(256), nullable=True)
    #: 上工序（规范化值 / 原文）
    prev_process: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    prev_process_raw: Mapped[str | None] = mapped_column(sa.String(256), nullable=True)
    #: 下工序（规范化值 / 原文）
    next_process: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    next_process_raw: Mapped[str | None] = mapped_column(sa.String(256), nullable=True)
    #: 步骤原文 / 规范化文本
    step_text: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    step_text_normalized: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    #: 设备（规范化值 / 原文）
    equipment: Mapped[str | None] = mapped_column(sa.String(256), nullable=True)
    equipment_raw: Mapped[str | None] = mapped_column(sa.String(256), nullable=True)
    #: 物料（规范化值 / 原文）
    material: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    material_raw: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    #: 参数（规范化值 / 原文）
    parameter: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    parameter_raw: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    #: 控制点（规范化值 / 原文）
    control_point: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    control_point_raw: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    #: 警示（规范化值 / 原文）
    warning: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    warning_raw: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)


class InspectionItem(Base, TimestampMixin):
    """检验项（建表；2b-iii-b 填充）。父工步 → ``process_step``。"""

    __tablename__ = "inspection_item"

    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_inspection_item_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_inspection_item_parse_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["process_step_id"],
            ["process_step.id"],
            name="fk_inspection_item_process_step",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    parse_run_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 父工步（process_step.id）
    process_step_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 检验项目
    item_name: Mapped[str] = mapped_column(sa.String(256), nullable=False)
    #: 特性符号（如 CTQ 标记）
    characteristic_symbol: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    #: 检验方法
    method: Mapped[str | None] = mapped_column(sa.String(256), nullable=True)
    #: 样本量（原样文本：容量往往带单位）
    sample_size: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 频次
    frequency: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 责任角色
    responsible_role: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 反应计划
    reaction_plan: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    #: 记录要求
    record_requirement: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)


class WorkbookTemplate(Base, TimestampMixin):
    """声明式模板配置（批 2b-iii-b，0185）。

    一行 = 一种作业指导书版式（stamping 冲压 / injection 注塑 /
    assembly_packaging 装配包装）。匹配 = 表头词组命中打分
    （``locate_phrases``）；新车间版式 = 加配置不改代码（spec §模板机制）。
    ``column_map``（列名 → 契约字段映射）/``step_band_rule``（行带定义）
    的内部结构**本批不定死**：落 ``{"version": 1}`` 占位，2b-iii 后续按
    真实样本迭代（语义由 Task 3 关联层解释）。
    """

    __tablename__ = "workbook_template"

    __table_args__ = (
        sa.Index("uq_workbook_template_key", "template_key", unique=True),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 版式键（stamping / injection / assembly_packaging；UNIQUE）
    template_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    #: 显示名（冲压 / 注塑 / 装配包装）
    template_name: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    #: 定位词组列表（表头命中打分用；非空 JSONB）
    locate_phrases: Mapped[list] = mapped_column(JSONB, nullable=False)
    #: 列名 → 契约字段映射（含容量/频次拆分规则；可空 JSONB 占位，
    #: none_as_null 保证 None 落 SQL NULL）
    column_map: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    #: 行带定义（步骤编号列 + 合并范围 → 父工步行带；可空 JSONB 占位）
    step_band_rule: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    #: 图号正则（默认 ``图\d+``；可空——新版式可自定义）
    figure_pattern: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    #: 亲和度打分参与开关（默认参与）
    enabled: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=True
    )


class WorkbookIssue(Base, TimestampMixin):
    """问题代码（批 2b-iii-b，0185；Worker 管线落行，复核页逐条 RESOLVED）。

    一行 = 一个解析问题（缺字段 / 图文不匹配 / 参数冲突 / 疑似缺页 /
    重复页）。``block_id`` 可空：run 级问题（如缺页）不挂具体块。
    ``detail`` 存问题描述/位置/冲突值（可空 JSONB，none_as_null）。
    """

    __tablename__ = "workbook_issue"

    __table_args__ = (
        sa.CheckConstraint(WORKBOOK_ISSUE_CHECK, name="ck_workbook_issue_code"),
        sa.CheckConstraint(
            WORKBOOK_REVIEW_CHECK, name="ck_workbook_issue_review_status",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_workbook_issue_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_workbook_issue_parse_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["block_id"],
            ["document_block.id"],
            name="fk_workbook_issue_block",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    parse_run_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    #: 关联的问题块（document_block.id）；run 级问题为 NULL
    block_id: Mapped[int | None] = mapped_column(BigIntFk, nullable=True)
    #: 问题代码（CHECK 五类）
    issue_code: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    #: 问题描述/位置/冲突值（可空 JSONB，none_as_null）
    detail: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    #: 复核状态：OPEN（待处理）/ RESOLVED（已解决）
    review_status: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=WORKBOOK_REVIEW_OPEN
    )


# ---------------------------------------------------------------------------
# 批 3a（0188）：document_index_run —— 批 3b Task 1 迁至 document_index_models
#
# ORM 类与 INDEX_RUN_STATE_* 常量迁出（本文件瘦身为文档域大文件，≤800 行
# 台账）；**原位 re-export** 保 import 兼容（测试/服务/脚本的原 import 路径
# ``from app.domain.document_pipeline_models import DocumentIndexRun`` 不变）。
#
# ⚠️ 照 ``app/models/dictionary_models.py`` 先例 **import 模块不取类名**：
# document_index_models 反过来 ``from app.domain.models import Base, ...`` ⇒
# 若它先于本模块被 import（环上取类名）会撞「partially initialized module」；
# 模块 import 走 sys.modules 回退，任何 import 顺序都成立。兼容名经模块级
# ``__getattr__``（PEP 562）**延迟解析**——即便未来出现「先 import
# document_index_models」的顺序（它触发 models.py → 本模块 → 回头取
# index_models 的类名会撞半初始化），`from 本模块 import DocumentIndexRun`
# 也发生在整条 import 链完成后，届时延迟取名必成。
#
# Base.metadata 注册链不变：models.py → 本模块 → document_index_models
# （drift 工具只认 domain models 的 Base.metadata）。
# ---------------------------------------------------------------------------
from app.domain import document_index_models as _document_index_models  # noqa: E402,F401

#: 兼容 re-export 白名单：document_index_models 迁出后原路径仍可取的名字。
#: ⚠️ 显式名单而非透传 getattr——拼错的名字在这里直接 AttributeError，
#: 不会漏到 index_models 里撞出语义无关的真身（批 3b Task 1 审查 F1）。
_INDEX_MODEL_EXPORTS = frozenset({
    "DocumentIndexRun",
    "INDEX_RUN_STATE_PENDING",
    "INDEX_RUN_STATE_WRITING",
    "INDEX_RUN_STATE_WRITTEN",
    "INDEX_RUN_STATE_VERIFIED",
    "INDEX_RUN_STATE_RETIRED",
    "INDEX_RUN_STATE_FAILED",
    "INDEX_RUN_STATE_CHECK",
})


def __getattr__(name: str):
    """兼容 re-export：DocumentIndexRun / INDEX_RUN_STATE_*（迁出后原路径可用）。"""

    if name in _INDEX_MODEL_EXPORTS:
        return getattr(_document_index_models, name)
    raise AttributeError(
        f"module {__name__!r} has no attribute {name!r}"
        f"（index run 相关名仅白名单 {sorted(_INDEX_MODEL_EXPORTS)} 可经此兼容路径取，"
        "新代码请直连 app.domain.document_index_models）"
    )


# ---------------------------------------------------------------------------
# 0200：document_entity_relation_candidate —— 文档↔本体自动关联的待复核队列
# ---------------------------------------------------------------------------

class DocumentEntityRelationCandidate(Base, TimestampMixin):
    """文档↔本体自动关联的待复核队列（低置信分流）。

    与 ``document_entity_relation``（生效关联）同构但独立：低置信候选**不参与**
    检索定位，人工 ACCEPT 后才转正（写生效表 + 本行置 ACCEPTED）。
    """

    __tablename__ = "document_entity_relation_candidate"

    __table_args__ = (
        sa.Index(
            "uq_doc_rel_candidate_pending",
            "document_id", "entity_type", "entity_key",
            unique=True,
            postgresql_where=sa.text("status = 'PENDING'"),
        ),
        sa.Index("ix_doc_rel_candidate_status", "status"),
        sa.CheckConstraint(
            DOC_REL_CANDIDATE_STATUS_CHECK, name="ck_doc_rel_candidate_status"
        ),
        sa.CheckConstraint(
            DOC_REL_CANDIDATE_CONFIDENCE_CHECK, name="ck_doc_rel_candidate_confidence"
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    entity_key: Mapped[str] = mapped_column(String(100), nullable=False)
    relation_type: Mapped[str] = mapped_column(
        String(30), nullable=False, default="OTHER"
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    extracted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
