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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntFk, BigIntPk, TimestampMixin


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
        # ⚠️ **部分唯一索引**（不是普通索引）：每 catalog 至多一个活动 job。
        # ORM 与迁移 0175 必须双向一致（本仓 schema drift 已知坑）——
        # 漏掉任一侧 ⇒ drift 误报或 autogenerate 提议 DROP。
        sa.Index(
            "uq_document_job_active_catalog", "catalog_id", unique=True,
            postgresql_where=sa.text("state IN ('QUEUED','LEASED','RUNNING')"),
        ),
        # Worker 领取扫描：按 state + 到期时间取下一批
        sa.Index("ix_document_job_claim", "state", "next_run_at"),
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
#: 块类型（CHECK 与迁移 0179 逐字一致）：text = 普通文本；table = 表格结构块
#: （`table_data` 存行列/表头）；table_row = 表格行级化文本块（供向量检索）。
BLOCK_TYPE_TEXT = "text"
BLOCK_TYPE_TABLE = "table"
BLOCK_TYPE_TABLE_ROW = "table_row"
BLOCK_TYPE_CHECK = "block_type IN ('text','table','table_row')"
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
        sa.CheckConstraint(
            "quality_status IN ('PENDING','READY','FAILED')",
            name="ck_document_parse_run_status",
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
