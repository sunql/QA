"""Wiki 知识管理领域模型（feat-wiki-knowledge，Phase 8 M1）。

本模块承载「通用知识管理」的核心 4 张表：

- ``wiki_page``：知识条目本体（Markdown 正文 + 维度/结构阶段/自动分类元数据）
- ``knowledge_claim``：从 Page 抽取的事实原子（弱结构，可独立检索）
- ``evidence``：Claim 的证据 5 元组（来源/页码/小节/段落/原文）
- ``knowledge_relation``：Page ↔ Page / Class / Metric / Entity 的关系

设计约束：
- 分类不做「静默决定」：``auto_classification`` 存 LLM 建议，``dimension``
  是**可被业务专家覆盖**的生效值（写入前由 service 决定取建议还是取人工值）。
- 自动发现的关系**默认不生效**：``confirmed=False`` 的关系仅供审核，
  用户确认后才同步 Neo4j（避免误连污染图）。
- JSON 列用 ``JSON().with_variant(JSONB, 'postgresql')``，与 models.py 一致，
  保证 SQLite 单元测试与 PG 集成测试都能建表。

约定：ORM 列属性 snake_case（与 DB 列一致）；JSON 契约的 camelCase 由
Pydantic schema 的 alias_generator 负责。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.models import Base, BigIntFk, BigIntPk, TimestampMixin, _utcnow

# JSON 列的跨库写法：生产 PG 落 JSONB，SQLite 测试落 JSON
# （wiki_learning_models.py 复用此别名，避免两处各写一份 with_variant）
JsonColumn = JSON().with_variant(postgresql.JSONB(), "postgresql")

# 知识维度词表（机制 1 自动分类的输出域；业务专家可覆盖为其中之一）。
# 刻意用字符串而非 DB enum：新增维度不需改 schema，与 feature_rule_threshold
# 的 severity 同思路。
KNOWLEDGE_DIMENSIONS: tuple[str, ...] = (
    "OBJECT",    # 业务对象（对应 ontology_class）
    "RULE",      # 业务规则（准入/定价/审批/质量）
    "PROCESS",   # 管理流程（审批流 / SOP）
    "CONCEPT",   # 业务定义（术语 / 口径）
    "METRIC",    # 指标与其算法
    "POLICY",    # 制度 / 政策
    "DOCUMENT",  # 文档
    "FAQ",       # 问答
)

# Authority axis: L5 (highest) to L0 (lowest).
KNOWLEDGE_AUTHORITY_LEVELS: tuple[str, ...] = ("L5", "L4", "L3", "L2", "L1", "L0")
# Authority 归属部门（v3.1 §4.13 软约束）：前 9 个是常规组织归属，后 2 个是
# 软约束占位（INDUSTRY_STANDARD 外部权威 / CROSS_DOMAIN 跨部门共识）。
# authority_level L0-L5 表数据精度，本字段表组织归属 —— 双轴互不替代。
# 该列**不进入学习回路**（progressive_upgrader / claim_extractor 完全不引用），
# 仅供治理流程冲突仲裁与跨部门追溯。
KNOWLEDGE_AUTHORITY_DEPARTMENTS: tuple[str, ...] = (
    "SALES_MGMT",          # 销售管理部
    "FINANCE",             # 财务部
    "SCM",                 # 供应链/采购
    "QA",                  # 质量部
    "HR",                  # 人事
    "IT",                  # IT/技术
    "OPS",                 # 运营部
    "EXEC",                # 高管/决策层
    "LEGAL",               # 法务
    "INDUSTRY_STANDARD",   # 行业标准/外部权威
    "CROSS_DOMAIN",        # 跨部门共识
)
CLAIM_OBJECT_TYPES: tuple[str, ...] = ("PAGE", "ONTOLOGY_CLASS", "ONTOLOGY_METRIC", "ENTITY_MAPPING", "VALUE")
CLAIM_STATUSES: tuple[str, ...] = ("ACTIVE", "STALE")

# 知识条目生命周期状态。与 dimension 同理用白名单而非 DB enum：
# 状态轴是覆盖度/审核看板的聚合维度，脏值会污染统计。
WIKI_PAGE_STATUSES: tuple[str, ...] = (
    "DRAFT",      # 草稿
    "REVIEW",     # 待审
    "APPROVED",   # 已审
    "EFFECTIVE",  # 生效
    "EXPIRED",    # 失效
)

# 知识结构演进阶段（机制 5）：弱结构 → 半结构化 → 完全结构化
STRUCTURE_STAGES: tuple[str, ...] = (
    "MARKDOWN",           # Stage 1：纯自然语言
    "SEMI_STRUCTURED",    # Stage 2：补了部分结构化字段
    "FULLY_STRUCTURED",   # Stage 3：完整结构化，可执行/可同步
)

# 知识关系类型（Page → 目标）
RELATION_TYPES: tuple[str, ...] = (
    "REFERENCES",   # 引用
    "SUPERSEDES",   # 替代（新版本替换旧版本）
    "EXTENDS",      # 扩展
    "DESCRIBES",    # 描述（通常指向 ontology_class）
    "APPLIES_TO",   # 适用于
    "DEFINES",      # 定义（通常指向 ontology_metric）
    "AFFECTS",      # 影响（通常指向实体）
)

# 关系下游目标类型
RELATION_TARGET_TYPES: tuple[str, ...] = (
    "PAGE",
    "ONTOLOGY_CLASS",
    "ONTOLOGY_METRIC",
    "ENTITY_MAPPING",
)


class WikiPage(Base, TimestampMixin):
    """知识条目本体 —— Wiki 的核心表。

    业务专家只写 ``content``（Markdown），系统在摄取管线里自动补齐
    ``dimension`` / ``structure_stage`` / ``auto_classification``。
    其中 ``dimension`` 是**生效值**：默认取自动分类建议，业务专家可覆盖
    （覆盖动作写回 learning_feedback，见机制 1）。

    ``status`` 生命周期：DRAFT → REVIEW → APPROVED → EFFECTIVE → EXPIRED。
    ``authority_level`` 为 L0-L5 权威等级（方案 §Authority）。
    """

    __tablename__ = "wiki_page"
    __table_args__ = (
        UniqueConstraint("page_id", name="uq_wiki_page_page_id"),
        Index("ix_wiki_page_dimension_status", "dimension", "status"),
        Index("ix_wiki_page_structure_stage", "structure_stage"),
        Index("ix_wiki_page_content_hash", "content_hash"),
        Index("ix_wiki_page_category_id", "category_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    # 业务主键：由 service 生成的稳定可读 ID（如 RULE-SUPPLIER-QUALIFY-V3）
    page_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # 正文的 sha256（小写 64 位十六进制），与 document_catalog.content_hash 同口径。
    # 可空：0061 之前的历史行没有值，且 P1 不做回填 —— 代码必须在 NULL 时退化成
    # 「不可判定」而不是当成「内容相同」，见 wiki_import_service._importOne。
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # 机制 1 产物：生效维度（默认取 auto_classification 建议，可人工覆盖）
    dimension: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # 机制 5 产物：结构演进阶段
    structure_stage: Mapped[str] = mapped_column(
        String(20), nullable=False, default="MARKDOWN", server_default="MARKDOWN"
    )
    # 机制 1 原始输出：{"primary": "RULE", "confidence": 0.92, "alternatives": [...]}
    auto_classification: Mapped[dict[str, Any] | None] = mapped_column(
        JsonColumn, nullable=True
    )

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="DRAFT", server_default="DRAFT"
    )
    authority_level: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # v3.1 §4.13 治理：组织归属（11 部门枚举，NULL = 待治理流程推动）。
    # 与 authority_level 双轴并存：后者表数据精度，本字段表组织归属。
    # 该列不进学习回路，仅供治理流程追溯与冲突仲裁。
    authority_department: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
        comment="权威归属部门，11 部门枚举之一或 NULL（v3.1 §4.13 软约束；INDUSTRIES/OPS/INDUSTRY_STANDARD/CROSS_DOMAIN 覆盖跨域与外部权威场景）",
    )
    version: Mapped[str] = mapped_column(
        String(30), nullable=False, default="v1.0", server_default="v1.0"
    )

    # 溯源（M2）：本次知识经由哪个导入任务、实际由哪个模型处理。
    # processing_model_id 记录**实际生效**模型——fallback 降级命中时会与
    # task.selected_model_id 不同，这个差异刻意保留以便审计降级。
    imported_via_task_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey("wiki_import_task.id", ondelete="SET NULL"),
        nullable=True,
    )
    processing_model_id: Mapped[int | None] = mapped_column(
        BigIntFk, ForeignKey("llm_config.id"), nullable=True
    )

    created_by_user_id: Mapped[int | None] = mapped_column(BigIntFk, nullable=True)
    valid_from: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    valid_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # feat-wiki-category：page 归属分类（前端左树按它分组）。
    # 这里用 id 列直接指向 wiki_category.id（与 wiki_category.page_id 的
    # 「概览页」反向：一个是 page→category，一个 是 category→page）。
    category_id: Mapped[int | None] = mapped_column(
        BigIntFk, ForeignKey("wiki_category.id", ondelete="SET NULL"), nullable=True
    )

    claims: Mapped[list[KnowledgeClaim]] = relationship(
        back_populates="page",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="select",
    )

    def __repr__(self) -> str:
        return (
            f"<WikiPage id={self.id} page_id={self.page_id} "
            f"dim={self.dimension} stage={self.structure_stage} status={self.status}>"
        )


class WikiCategory(Base, TimestampMixin):
    """Wiki 知识条目分类目录（树形层级，feat-wiki-category）。

    设计要点：
    - 自引用树：``parent_id`` 指向同级 ``WikiCategory.id``。
    - ON DELETE SET NULL：删除父分类时子分类自动升级为根，避免雪崩。
    - ``sort_order`` 在同一 ``parent_id`` 下升序，决定 UI 渲染顺序。
      复合索引 ``(parent_id, sort_order)`` 让 tree 端点 O(log n) 取出子树。
    - ``page_id`` 是可选的「概览页」：分类可挂一篇 wiki_page 作为简介入口，
      实际业务页由 page 自己归属（一个 page 仍只挂一个 category_id）。
    - 业务专家通常不需要这个表——这是 admin 维护的目录结构。
    """

    __tablename__ = "wiki_category"
    __table_args__ = (
        Index("ix_wiki_category_parent_sort", "parent_id", "sort_order"),
        Index("ix_wiki_category_page", "page_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    parent_id: Mapped[int | None] = mapped_column(
        BigIntFk, ForeignKey("wiki_category.id", ondelete="SET NULL"), nullable=True
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    page_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("wiki_page.page_id", ondelete="SET NULL"), nullable=True
    )

    children: Mapped[list[WikiCategory]] = relationship(
        "WikiCategory",
        back_populates="parent",
        cascade="all",
        passive_deletes=True,
        lazy="select",
        order_by="WikiCategory.sort_order",
    )
    parent: Mapped[WikiCategory | None] = relationship(
        "WikiCategory",
        back_populates="children",
        remote_side="WikiCategory.id",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return (
            f"<WikiCategory id={self.id} name={self.name!r} "
            f"parent_id={self.parent_id} sort={self.sort_order}>"
        )


class KnowledgeClaim(Base):
    """从 Page 抽取的事实原子（弱结构）。

    一条 Claim = 一个可独立检索/独立引用的断言（如「注册资本 ≥ 1000 万」）。
    Claim 是 Page 与 Evidence 之间的桥梁：一个 Page 抽 N 条 Claim，
    一条 Claim 关联 M 条 Evidence（原文出处）。
    """

    __tablename__ = "knowledge_claim"
    __table_args__ = (
        Index("ix_knowledge_claim_page", "page_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    page_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("wiki_page.page_id", ondelete="CASCADE"),
        nullable=False,
    )
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    # FACT / DEFINITION / RULE / STATISTIC
    claim_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # Milvus 向量引用（知识条目嵌入的稳定 key）
    embedding_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    subject_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    predicate: Mapped[str | None] = mapped_column(String(100), nullable=True)
    object_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    object_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    # 0100：置信度等级（与 confidence 数值并存；NULL = 未评级）。
    # 必须声明，否则 alembic autogenerate 会把它当多余列 DROP。
    # comment 与迁移 0100 逐字一致，否则 autogenerate 提议 alter_column。
    confidence_level: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
        comment="离散置信度等级 HIGH/MEDIUM/LOW/REFUSE（v3.1 §12.2，读路径现算，此列留作缓存）",
    )
    authority_level: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # v3.1 §4.13 治理：组织归属（独立于 page 的 authority_department，claim 级记录
    # 便于按部门筛选冲突）。学习回路完全不引用本字段。
    authority_department: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
        comment="权威归属部门（同 wiki_page 字段；claim 级独立记录便于按部门筛冲突）",
    )
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # 源版本（v3.1 §4.14 运维约束 2「编译产物可追溯」）：claim 抽取时的
    # 源 Page 版本号；0099 只加列，存量行为 NULL 不回填。
    source_version: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        comment="源 Page 版本号（编译产物可追溯，v3.1 §4.14）",
    )
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    triple_stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="FALSE")
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    page: Mapped[WikiPage] = relationship(back_populates="claims")
    # lazy="selectin"：序列化 DTO 时同步预取证据，避免 async 上下文里
    # 触发惰性加载报 MissingGreenlet。
    evidences: Mapped[list[Evidence]] = relationship(
        back_populates="claim",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="select",
    )

    def __repr__(self) -> str:
        return f"<KnowledgeClaim id={self.id} page={self.page_id} type={self.claim_type}>"


class ClaimEvidence(Base):
    """结论 ↔ 证据 的**多对多**绑定（P1-03.T04 第二批）。

    为什么需要这张表：``Evidence.claim_id`` 是**单**外键 ⇒ 一个证据只能挂一个
    结论 ⇒ 「一条证据供多个结论」结构上做不到。而任务书 T04 的完成判据要求
    **一个结论可多证据、一条证据可供多个结论** ⇒ 关联必须落在独立表上。

    - ``role``：这条证据与该结论的关系（支持 / 给出数值 / 原文出处）；
    - 绑定**必须**过校验（见 ``app.services.claim_evidence_service``）：
      未知引用（结论/证据不存在）与伪造引用（角色与来源类型不相容、
      跨页出处）一律拒绝；
    - **兼容双读**：``Evidence.claim_id`` 保留（旧读者仍可用），本表是
      **权威**的多对多关系；两者不冲突（一个证据的 ``claim_id`` 视为
      「主结论」，本表是完整关系集）。
    """

    __tablename__ = "claim_evidence"
    __table_args__ = (
        UniqueConstraint(
            "claim_id", "evidence_id", name="uq_claim_evidence_pair"
        ),
        Index("ix_claim_evidence_evidence_id", "evidence_id"),
        Index("ix_claim_evidence_claim_id", "claim_id"),
        # P1-03.V1.3 A03（0218）：按执行号取「这次执行的逐结论证据映射」。
        Index(
            "ix_claim_evidence_execution_id",
            "execution_id",
            postgresql_where=text("execution_id IS NOT NULL"),
        ),
        # V1.4 A03（0220）：按会话取「这次问答的逐结论证据映射」。
        Index(
            "ix_claim_evidence_session_id",
            "session_id",
            postgresql_where=text("session_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    # V1.4 A03（0220）：**可空** —— 结论不一定来自 wiki 页。
    #
    # 存量语义（0211/0218）：绑定行 = 「wiki 结论 × 证据」，``claim_id`` 指向
    # ``knowledge_claim.id``。V1.4 把「结论」扩到**问答结论**（一次执行/一步
    # 产出的回答）—— 那种结论没有 wiki 页行可指 ⇒ ``claim_id`` 留 NULL，
    # 由 ``session_id`` + ``execution_id`` + ``step_id`` 定位。
    #
    # ⚠️ 读侧必须区分两种行：
    # - ``claim_id IS NOT NULL`` ⇒ wiki 结论（结论正文在 ``knowledge_claim``）；
    # - ``claim_id IS NULL`` ⇒ 问答结论（结论正文在 ``session_message``）。
    # **NULL 不是「没有结论」**，也不得被当成「结论缺失」而丢行。
    claim_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey("knowledge_claim.id", ondelete="CASCADE"),
        nullable=True,
    )
    #: V1.4 A03（0220）：问答会话 id（``claim_id IS NULL`` 时定位结论用）。
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("evidence.id", ondelete="CASCADE"),
        nullable=False,
    )
    #: 关系角色：SUPPORTS / QUANTIFIES / DERIVED_FROM。
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    # P1-03.V1.3 A03（0218）：**绑定发生时**的执行号 / 步骤号 ——
    #: 「数字结论」与「规则结论」按 (executionId, stepId) 关联的连接键。
    #: NULL = 未知（存量行 / 绑定时不在执行上下文中）⇒ 消费侧读作 unknown。
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    step_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class Evidence(Base):
    """Claim 的证据出处（M1' 扩展：新增 payload JSONB + session_id）。

    source_type/source_id 指向外部来源（文档目录 / 工单 / 邮件）；
    page_number/section_name/paragraph_no 为原文定位，便于回链与审计。
    M1' 新增 payload（SQL_QUERY / METRIC_RESULT 数据）与 session_id（chat session 关联）。
    """

    __tablename__ = "evidence"
    __table_args__ = (
        Index("ix_evidence_claim", "claim_id"),
        Index(
            "ix_evidence_session",
            "session_id",
            postgresql_where=text("session_id IS NOT NULL"),
        ),
        Index("ix_evidence_execution_id", "execution_id"),
        # P1-03.V1.3 A03（0218）：证据信封的版本/资产索引（部分索引，只索引
        # 已绑定信封的行 ⇒ 存量 NULL 行不占索引空间）。
        Index(
            "ix_evidence_version_id",
            "version_id",
            postgresql_where=text("version_id IS NOT NULL"),
        ),
        Index(
            "ix_evidence_asset_id",
            "asset_id",
            postgresql_where=text("asset_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    # 0098 放开 NOT NULL：SQL_QUERY 型自动证据创建时不挂 claim（蓝图 §5.7，
    # related_claim_ids 由上层填充）；Document 型写路径恒有 claim 不受影响。
    claim_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey("knowledge_claim.id", ondelete="CASCADE"),
        nullable=True,
    )
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    source_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    paragraph_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # P1-03.T03（0210）：**执行号** —— 证据 ↔ 执行 ↔ 回答的连接键。
    # 证据行在**执行时**落库（business_db_pool 成功后钩子），那时 assistant
    # 消息行还不存在 ⇒ 拿不到 message_id ⇒ 只能用执行号。
    # NULL = 未知（存量行 / 无执行）。
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    # ------------------------------------------------------------------
    # P1-03.V1.3 A03（0218）：**证据信封** —— 资产 / 版本 / 片段 / 原件指针 /
    # 步骤 / 定位符。存量行这 6 列恒 NULL = **未知**（不得默认「当前版」）。
    # ------------------------------------------------------------------
    #: 资产键：文档 ``document_catalog.document_id`` 或数据表资产键。
    asset_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    #: 版本：``document_version.id``（文档类证据）。
    version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: 片段：``document_block.block_id`` 或 chunk_id。
    segment_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    #: 原件指针**快照**（``document_version.source_key``）；不回查时也能说清
    #: 「当时指的那份原件是哪一份」⇒ 版本行被清理后仍可判定「已失效」。
    original_pointer: Mapped[str | None] = mapped_column(
        String(512), nullable=True
    )
    #: 执行内的**步骤** id（多步逐步关联；A03.01）。
    step_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 定位符：PDF 页号 + 页框 + 坐标系；Excel 页签 + 单元格范围 + 图片哈希 +
    #: 引用锚点；图像锚点。⚠️ 可空 JSONB 必须 ``none_as_null=True``。
    locator: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    claim: Mapped[KnowledgeClaim] = relationship(back_populates="evidences")

    def __repr__(self) -> str:
        return f"<Evidence id={self.id} claim={self.claim_id} src={self.source_type}>"


class KnowledgeRelation(Base):
    """知识关系：Page → (Page | OntologyClass | OntologyMetric | EntityMapping)。

    **确认机制**：机制 2 自动发现的关系以 ``confirmed=False`` 落库，
    仅作为「待审核候选」展示；业务专家确认后 ``confirmed=True`` 才同步 Neo4j。
    这条规则防止低置信度误连污染知识图谱。

    ``downstream_id`` 是**多态外键**（按 downstream_type 解释），刻意不做
    DB 级 FK —— 目标可能是 Neo4j 节点或 PG 表的业务键，与
    term_dictionary.mapped_class_name 同思路。
    """

    __tablename__ = "knowledge_relation"
    __table_args__ = (
        UniqueConstraint(
            "upstream_page_id", "downstream_type", "downstream_id", "relation_type",
            name="uq_knowledge_relation_triple",
        ),
        Index("ix_knowledge_relation_upstream", "upstream_page_id"),
        Index("ix_knowledge_relation_downstream", "downstream_type", "downstream_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    upstream_page_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("wiki_page.page_id", ondelete="CASCADE"),
        nullable=False,
    )
    downstream_type: Mapped[str] = mapped_column(String(30), nullable=False)
    downstream_id: Mapped[str] = mapped_column(String(128), nullable=False)
    relation_type: Mapped[str] = mapped_column(String(50), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    auto_detected: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # 打回时间戳（M4）。有值 = 业务专家否掉了这条候选。
    # 打回**不删行**：删了下次发现会重新算出同一条候选，用户得反复打回。
    # 三态 = (confirmed, rejected_at)：待审 (false, null) / 已确认 (true, null)
    # / 已打回 (false, 有值)。用时间戳而非布尔，非法态「既确认又打回」从
    # 类型上就不存在。
    rejected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    def __repr__(self) -> str:
        return (
            f"<KnowledgeRelation id={self.id} {self.upstream_page_id} "
            f"-{self.relation_type}-> {self.downstream_type}:{self.downstream_id} "
            f"confirmed={self.confirmed}>"
        )


class KnowledgeCommunity(Base):
    """Louvain 社区检测结果（Phase 2）。

    由 ``knowledge_graph.community.recomputeCommunities`` 全量重算：
    删旧写新，同事务。``community_key`` 是单次重算内的稳定序号
    （``C001``/``C002``...），跨次重算**不保证**与上次同一社区对应 —
    Louvain 的社区编号本身不稳定，跨次对齐是另一个问题（YAGNI，先不做）。

    ``top_pages`` 存 [{\"pageId\", \"title\", \"degree\"}]，按度数降序取前 5，
    给前端社区列表一个「这个社区大致讲什么」的锚点，不用 LLM 起名。
    """

    __tablename__ = "knowledge_community"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    community_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    cohesion_score: Mapped[float] = mapped_column(Numeric(4, 3), nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    top_pages: Mapped[list] = mapped_column(JsonColumn, nullable=False, default=list)
    # Phase 5.5：SPARSE_COMMUNITY gap 的语义描述（人工/LLM 建议后确认）。
    # ``name`` 是机器编号（C001/C002...），``topic`` 是给前端社区侧栏展示的
    # 主题描述——两者独立：编号保持稳定（重算时仍是 C001）便于前端 key，
    # 但每次人工重命名后是「同一个社区在不同语境下被叫做不同主题」。
    topic: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    members: Mapped[list[KnowledgeCommunityMember]] = relationship(
        back_populates="community",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="select",
    )

    def __repr__(self) -> str:
        return (
            f"<KnowledgeCommunity {self.community_key} pages={self.page_count} "
            f"cohesion={self.cohesion_score}>"
        )


class KnowledgeCommunityMember(Base):
    """社区成员关系：哪个 Page 属于哪个社区（一次重算一代）。"""

    __tablename__ = "knowledge_community_member"
    __table_args__ = (
        UniqueConstraint("community_id", "page_id", name="uq_community_member"),
        Index("ix_community_member_page", "page_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    community_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("knowledge_community.id", ondelete="CASCADE"),
        nullable=False,
    )
    page_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("wiki_page.page_id", ondelete="CASCADE"),
        nullable=False,
    )

    community: Mapped[KnowledgeCommunity] = relationship(back_populates="members")


__all__ = [
    "JsonColumn",
    "KNOWLEDGE_DIMENSIONS",
    "KNOWLEDGE_AUTHORITY_DEPARTMENTS",
    "WIKI_PAGE_STATUSES",
    "STRUCTURE_STAGES",
    "RELATION_TYPES",
    "RELATION_TARGET_TYPES",
    "WikiPage",
    "KnowledgeClaim",
    "Evidence",
    "KnowledgeRelation",
    "KnowledgeCommunity",
    "KnowledgeCommunityMember",
]
