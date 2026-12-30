"""SQLAlchemy 领域模型。

Phase 1 包含 llm_config 与 session_token_usage。
后续 Phase 会追加 ontology_*、data_source、session_context 等表。

约定：ORM 列属性使用 snake_case，与设计稿 SQL 列名（model_name、session_id 等）对齐。
JSON 契约的 camelCase 由 Pydantic schema 的 alias_generator 负责。

CHECK 约束约定：本文件里每一条 `CheckConstraint` 都是**迁移已经建在 DB 上的约束**
（ORM 侧漏声明 ⇒ `alembic autogenerate` 会反过来提议 `drop_constraint` 把数据校验删掉）。
表达式照抄 `pg_get_constraintdef` 的实测定义，并由
`app/tests/unit/test_orm_check_constraints.py` 做 PG 规范化逐字节比对
（alembic 1.19.1 只比 CHECK 约束的名字、不比表达式 ⇒ 表达式写错它不会报）。
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text as sa_text,
)
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.domain.enums import (
    AgentPermission,
    AgentResponseLatency,
    AgentStatus,
    AgentTriggerType,
    ClassRelationType,
    DataSourceType,
    DocumentSecurityLevel,
    DocumentStatus,
    DocEntityRelationType,
    FeatureRefreshFrequency,
    FeatureStatus,
    KpiStatus,
    LineageLayer,
    MatchRule,
    MetricAggregationOrder,
    MetricExecutionSource,
    MetricSourceRole,
    MetricStatus,
    MetricType,
    RefreshFrequency,
    ReportTimeWindowType,
    RuleOperator,
    RuleType,
    ScoreType,
    Severity,
    SourceSystem,
)


def _utcnow() -> datetime:
    """时区感知的当前 UTC 时间（替代已弃用的 datetime.utcnow）。"""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""

    pass


# 跨库主键类型：生产用 BigInteger，SQLite 测试用 Integer 以支持自增
BigIntPk = BigInteger().with_variant(Integer, "sqlite")
BigIntFk = BigInteger().with_variant(Integer, "sqlite")


class TimestampMixin:
    """公共时间戳字段。"""

    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class LlmConfig(Base, TimestampMixin):
    """模型配置表 - 对应设计稿 llm_config。"""

    __tablename__ = "llm_config"

    __table_args__ = (
        # 0214：能力取值域。ORM 与迁移必须双向一致（本仓 schema drift 已知坑）。
        CheckConstraint(
            "capability_type IN ('chat', 'embedding', 'rerank', 'vision')",
            name="ck_llm_config_capability_type",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    model_name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    api_endpoint: Mapped[str | None] = mapped_column(String(255), nullable=True)
    api_key_encrypted: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cost_per_1k_input: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), nullable=False, default=Decimal("0")
    )
    cost_per_1k_output: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), nullable=False, default=Decimal("0")
    )
    max_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=8000)
    weight: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    cost_threshold: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), nullable=False, default=Decimal("0.05")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    temperature: Mapped[float | None] = mapped_column(sa.Float(), nullable=True)
    # 关闭推理模型思维链（M3 支持，M2.x 传了也无害）。推理模型 91% 的 token 花在
    # <think> 上，会挤爆计划阶段 2048 的预算 ⇒ 解析失败。由 OpenAiClient 转成
    # extra_body.thinking.type=disabled 透传（见 openai_client）。
    disable_thinking: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    #: 模型**能力类型**（P1-07 模型网关；迁移 0214）。取值见
    #: ``app.domain.enums.ModelCapability``。
    #:
    #: 路由契约「跨能力不得降级」的**数据判据**：Chat 请求的候选池只含
    #: ``chat``/``vision`` 能力行；``embedding``/``rerank`` 行永远不会被选中，
    #: 也不会成为降级候选。
    #:
    #: ⚠️ 默认 ``chat`` ⇒ 存量行**零行为变化**（迁移即等价于"全部是对话模型"）。
    capability_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="chat", server_default="chat"
    )

    usages: Mapped[list[SessionTokenUsage]] = relationship(
        back_populates="model", lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<LlmConfig id={self.id} name={self.model_name} provider={self.provider}>"


class SessionTokenUsage(Base):
    """会话 Token 消耗流水表 - 对应设计稿 session_token_usage。"""

    __tablename__ = "session_token_usage"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    model_config_id: Mapped[int | None] = mapped_column(
        BigIntFk, ForeignKey("llm_config.id"), nullable=True
    )
    model_name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False, default=Decimal("0"))
    request_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    purpose: Mapped[str | None] = mapped_column(String(50), nullable=True)
    cost_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # P1-2：成本来源（"measured" 真实 token / "estimated" 估算 / "unknown" 兜底）
    # P1-07 · D04.04：本次调用所属的**执行号**（与 session_message.execution_id /
    # evidence.execution_id 同族的 UUID 连接键）。可空 = 该次调用发生在执行号
    # 建立之前（如计划阶段）或不在执行上下文中 ⇒ 不编造号。
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )

    model: Mapped[LlmConfig | None] = relationship(back_populates="usages", lazy="selectin")

    __table_args__ = (
        Index("idx_session_time", "session_id", "request_time"),
        Index("idx_model_time", "model_config_id", "request_time"),
        Index("idx_session_usage_execution", "execution_id"),
    )

    def __repr__(self) -> str:
        return (
            f"<SessionTokenUsage id={self.id} session={self.session_id} "
            f"model={self.model_name} total={self.total_tokens} cost={self.cost}>"
        )


class EmbeddingProvider(Base, TimestampMixin):
    """Embedding 模型服务注册表 - 记录可用的 embedding 服务与当前激活项。

    单活互斥：is_active 同一时刻至多一行 True（由 service 层维护）。
    """

    __tablename__ = "embedding_provider"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    provider_type: Mapped[str] = mapped_column(String(30), nullable=False)
    base_url: Mapped[str] = mapped_column(String(255), nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    api_key_encrypted: Mapped[str | None] = mapped_column(String(512), nullable=True)
    dimension: Mapped[int] = mapped_column(Integer, nullable=False, default=1024)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    __table_args__ = (
        # 0014 迁移：partial unique —— 只有 is_active 为真的行才参与唯一性。
        Index(
            "uq_embedding_provider_active",
            "is_active",
            unique=True,
            postgresql_where=sa_text("is_active"),
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<EmbeddingProvider id={self.id} name={self.name} "
            f"type={self.provider_type} model={self.model_name} active={self.is_active}>"
        )


__all__ = [
    "Base",
    "TimestampMixin",
    "LlmConfig",
    "SessionTokenUsage",
    "EmbeddingProvider",
    "OntologyClass",
    "OntologyProperty",
    "OntologyMetric",
    "OntologyJoin",
    "DataSource",
    "SessionMessage",
    "SchemaCache",
    "SessionQueryState",
    "SessionOwnership",
    "SessionOwnershipBackfillBatch",
    "SessionOwnershipBackfillItem",
    "DataQualityRule",
    "DataQualityScore",
    "FeatureRule",
    "FeatureRuleThreshold",
]


# =============================================================================
# Phase 2: Ontology
# =============================================================================


class OntologyClass(Base, TimestampMixin):
    """本体类定义表。

    版本管理（Phase 6，已移除）：updateClass 现为原地 UPDATE，主键 id 稳定，
    不再产生新版本行。version/validFrom/validTo 列保留兼容：
    - createClass 起始 version=1, validFrom=now(), validTo=None。
    - deleteClass 软删除：valid_to 设为 now()（墓碑），listClasses 默认过滤。
    - 历史版本行由一次性脚本折叠清理，本表正常情况下每 class_name 仅一行。
    """

    __tablename__ = "ontology_class"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    # class_name 不再 unique：同名可有多版本；唯一性由业务层在 (class_name, version) 上保证
    class_name: Mapped[str] = mapped_column(String(100), nullable=False)
    class_alias: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_table: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # 治理字段（Phase 3.4，采购域 Sheet 03 业务对象目录）
    object_type: Mapped[str | None] = mapped_column(
        String(20), nullable=True, comment="Master/Transaction/Reference/Event"
    )
    # ⚠️ **object_owner 不是「责任部门/人」**：它是 **ACL 归属字段** ——
    # 创建时由服务端从 actor.departments[0] 派生（DTO 不接受客户端传入），
    # 并被 AclService.assertCanModify 用作「owner ∈ user.departments ⇒ 可改」的
    # 判定依据。把维护元数据塞进来 = 改一次责任人就改了权限。
    object_owner: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="ACL 归属（创建者部门），非维护元数据"
    )
    # 责任部门 / 责任人（V1.2 计划 §3.1 类卡片视图）：存**稳定标识**
    # （organizations.code / users.username），显示名由服务端解析。
    # 两者皆可空 ⇒ 存量类保持「待维护」（不猜、不回填）。
    responsible_department: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="责任部门（organizations.code）"
    )
    responsible_user: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="责任人（users.username）"
    )
    parent_class_id: Mapped[int | None] = mapped_column(
        BigIntFk, ForeignKey("ontology_class.id"), nullable=True
    )
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # 版本与有效时间窗
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    valid_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    valid_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    parent: Mapped[OntologyClass | None] = relationship(
        back_populates="children", remote_side=[id], lazy="selectin"
    )
    children: Mapped[list[OntologyClass]] = relationship(
        back_populates="parent",
        foreign_keys=[parent_class_id],
        lazy="selectin",
    )
    properties: Mapped[list[OntologyProperty]] = relationship(
        back_populates="ontology_class",
        primaryjoin="OntologyClass.id == OntologyProperty.class_id",
        lazy="selectin",
        cascade="all, delete-orphan",
    )
    metrics: Mapped[list[OntologyMetric]] = relationship(
        back_populates="target_class", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("class_name", "version", name="uq_ontology_class_name_version"),
        Index("ix_ontology_class_valid_to", "valid_to"),
        Index("idx_class_name", "class_name"),
    )

    def __repr__(self) -> str:
        return (
            f"<OntologyClass id={self.id} name={self.class_name} version={self.version}>"
        )


class OntologyProperty(Base, TimestampMixin):
    """本体属性定义表。"""

    __tablename__ = "ontology_property"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    class_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("ontology_class.id"), nullable=False
    )
    property_name: Mapped[str] = mapped_column(String(100), nullable=False)
    property_alias: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # 2-2：业务别名（同义词列表，如 ["营业额", "收入"]）与列描述，供 schema 文本消歧缩写列名
    business_aliases: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_type: Mapped[str] = mapped_column(String(20), nullable=False)
    is_primary_key: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_foreign_key: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ref_class_id: Mapped[int | None] = mapped_column(
        BigIntFk, ForeignKey("ontology_class.id"), nullable=True
    )
    source_column: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # 字段单位（2026-11-01）：chat 输出把单位并入表头/图例（「收货数量（件）」）。
    # 可空 = 未定义；解析层据此产出「未定义单位」治理提示。
    unit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # 值域型字典（feat-dq-rule-auto-generation）：LLM 建议确认后沉淀于此，
    # 推导引擎据此生成 VALIDITY 规则（表引用型字典仍走 ref_class_id）
    allowed_values: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    # 约束字段（feat-ontology-property-constraints，migration 0071）：
    # None = 未约束；is_not_null=True 推导 COMPLETENESS 规则，min/max 推导 RANGE，
    # regex_pattern 推导 PATTERN。此前仅 migration + schema 落地、ORM 类漏提交
    # （eval-report zombie 同款），读写路径整体 AttributeError。
    is_not_null: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    min_value: Mapped[str | None] = mapped_column(String(50), nullable=True)
    max_value: Mapped[str | None] = mapped_column(String(50), nullable=True)
    regex_pattern: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Relationships
    ontology_class: Mapped[OntologyClass] = relationship(
        back_populates="properties",
        foreign_keys=[class_id],
        lazy="selectin",
    )
    ref_class: Mapped[OntologyClass | None] = relationship(
        primaryjoin="OntologyProperty.ref_class_id == OntologyClass.id",
        lazy="selectin",
    )

    __table_args__ = (
        UniqueConstraint("class_id", "property_name", name="uq_class_property"),
        Index("idx_property_class", "class_id"),
    )

    def __repr__(self) -> str:
        return f"<OntologyProperty id={self.id} name={self.property_name}>"


class OntologyMetric(Base, TimestampMixin):
    """本体指标定义表。"""

    __tablename__ = "ontology_metric"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    metric_name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    metric_alias: Mapped[str | None] = mapped_column(String(100), nullable=True)
    formula: Mapped[str] = mapped_column(Text, nullable=False)
    agg_function: Mapped[str] = mapped_column(String(20), nullable=False, default="SUM")
    target_class_id: Mapped[int | None] = mapped_column(
        BigIntFk, ForeignKey("ontology_class.id"), nullable=True
    )
    dimension_defaults: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # ── P1 指标技术形态（结构化轨道 = 真相）────────────────────────────
    metric_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=MetricType.MEASURE.value,
        server_default=MetricType.MEASURE.value,
    )
    numerator_measure: Mapped[dict | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    denominator_measure: Mapped[dict | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    aggregation_order: Mapped[str | None] = mapped_column(String(24), nullable=True)
    grain_keys: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    filter_expression: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── P1 管理性（发布闸门落点）──────────────────────────────────────
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=MetricStatus.DRAFT.value,
        server_default=MetricStatus.DRAFT.value,
    )
    owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    execution_source: Mapped[str | None] = mapped_column(String(16), nullable=True)

    # ── P3 时间粒度（0143）：口径粒度 + 源类日期列 ───────────────────
    time_grain: Mapped[str | None] = mapped_column(
        String(20), nullable=True, comment="0143，P3 时间粒度"
    )
    time_column: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="0143，P3 时间粒度"
    )

    # Relationships
    target_class: Mapped[OntologyClass | None] = relationship(
        back_populates="metrics", lazy="selectin"
    )

    __table_args__ = (
        Index("idx_metric_class", "target_class_id"),
    )

    def __repr__(self) -> str:
        return f"<OntologyMetric id={self.id} name={self.metric_name}>"


class OntologyMetricSource(Base):
    """本体指标的多源类映射（M:N）。

    `ontology_metric.target_class_id`（单值 FK）保留不动 —— 语义 = role=BASE
    的那个类；但 9/12 条真实 KPI 跨 2–3 张表，单值 FK 表达不了 ⇒ 新表为权威。
    role 必填：「这个类在口径里扮演什么角色」正是当前完全缺失的信息。
    """

    __tablename__ = "ontology_metric_source"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    metric_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("ontology_metric.id", ondelete="CASCADE"),
        nullable=False,
    )
    class_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("ontology_class.id", ondelete="RESTRICT"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)

    __table_args__ = (
        # 0137 迁移建的是**唯一约束**（不是唯一索引）⇒ ORM 侧用 UniqueConstraint。
        UniqueConstraint("metric_id", "class_id", "role", name="uq_metric_source_triple"),
        Index("ix_metric_source_class_id", "class_id"),
    )

    def __repr__(self) -> str:
        return f"<OntologyMetricSource metric_id={self.metric_id} class_id={self.class_id} role={self.role}>"


class KpiCatalog(Base, TimestampMixin):
    """KPI 业务目录（Phase 4.1）。

    业务视角的 KPI 治理元数据，与 ontology_metric 并存：
    - ontology_metric：技术形态（formula/agg_function/target_class_id），
      供 NL2SQL 生成 SQL 使用
    - kpi_catalog：业务视角（VERSION/OWNER/UNIT/GRAIN/NUMERATOR/DENOMINATOR），
      供治理、展示、可信度评估使用

    两表通过 metric_id 弱关联（nullable FK），KPI 可先于 metric 存在
    （业务定义先行，技术实现后置）。不进 Neo4j / Milvus（治理层不入向量检索）。
    """

    __tablename__ = "kpi_catalog"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    kpi_code: Mapped[str] = mapped_column(String(50), nullable=False)
    kpi_name: Mapped[str] = mapped_column(String(200), nullable=False)
    business_definition: Mapped[str | None] = mapped_column(Text, nullable=True)
    formula: Mapped[str | None] = mapped_column(Text, nullable=True)
    numerator: Mapped[str | None] = mapped_column(Text, nullable=True)
    denominator: Mapped[str | None] = mapped_column(Text, nullable=True)
    grain: Mapped[str | None] = mapped_column(String(100), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    data_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    datasource_id: Mapped[int | None] = mapped_column(
        # 0132（F2 §4.5）：SET NULL → RESTRICT，与 migration 保持一致。
        # 删数据源前须先解绑 KPI（服务层 409 守卫 + DB 约束双保险）。
        BigIntFk,
        ForeignKey("data_source.id", ondelete="RESTRICT"),
        nullable=True,
    )
    owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    version: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="v1.0"
    )
    revision_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=KpiStatus.DRAFT.value
    )
    metric_id: Mapped[int | None] = mapped_column(
        BigIntFk, ForeignKey("ontology_metric.id"), nullable=True
    )
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Phase 1 L1 语义匹配层字段
    semantic_keywords: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(64)), nullable=True
    )
    match_threshold: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("0.75")
    )

    # ── P1 治理侧结构化字段（让对账从「中文 vs 结构」降级为「列集合比对」）──
    grain_keys: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    numerator_columns: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    denominator_columns: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )

    # ── P3 时间粒度（0143）：治理侧显式声明口径粒度 ──────────────────
    time_grain: Mapped[str | None] = mapped_column(
        String(20), nullable=True, comment="0143，P3 时间粒度"
    )

    # Relationships
    metric: Mapped[OntologyMetric | None] = relationship(
        "OntologyMetric", lazy="selectin"
    )

    __table_args__ = (
        # DB 侧是命名唯一索引 uq_kpi_catalog_code（0023 create_index(unique=True)），
        # ORM 原用列级 unique=True（生成无名 UniqueConstraint）⇒ alembic 提议重建。
        Index("uq_kpi_catalog_code", "kpi_code", unique=True),
        Index("ix_kpi_catalog_owner", "owner"),
        Index("ix_kpi_catalog_status", "status"),
        # 0050 迁移：ARRAY 列的 GIN 索引（默认 array_ops）。
        Index(
            "ix_kpi_catalog_semantic_keywords",
            "semantic_keywords",
            postgresql_using="gin",
        ),
        CheckConstraint(
            "status IN ('DRAFT','PUBLISHED','DEPRECATED')",
            name="ck_kpi_catalog_status",
        ),
    )

    def __repr__(self) -> str:
        return f"<KpiCatalog id={self.id} code={self.kpi_code} status={self.status}>"


class DataLayerRule(Base, TimestampMixin):
    """数据层规则（feat-data-domain-layer 方案 2）。

    Agent 数据层词表 + 表名前缀识别的 DB SSOT。pattern 非空 = 前缀规则
    （priority 小者先匹配，ODS_DIM_ 必须先于 ODS_）；pattern 为空 = 手工
    声明层（如 FEATURE，不可由表名前缀探测）。datasource_type 预留按源类型
    分默认规则，NULL = 全类型通用。
    """

    __tablename__ = "data_layer_rule"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    layer: Mapped[str] = mapped_column(String(20), nullable=False)
    pattern: Mapped[str | None] = mapped_column(String(100), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    datasource_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (
        # 0134 迁移：两条 partial unique —— 手工规则（pattern 为空）全局唯一，
        # 模式规则（pattern 非空）在同一 layer 内唯一。
        Index(
            "uq_layer_rule_manual",
            "layer",
            unique=True,
            postgresql_where=sa_text("pattern IS NULL"),
        ),
        Index(
            "uq_layer_rule_pattern",
            "layer",
            "pattern",
            unique=True,
            postgresql_where=sa_text("pattern IS NOT NULL"),
        ),
    )

    def __repr__(self) -> str:
        return f"<DataLayerRule layer={self.layer} pattern={self.pattern}>"


class BusinessObject(Base, TimestampMixin):
    """业务对象注册表 SSOT（Phase 4）。

    feat-data-domain-layer（0133）：header_class_id 收紧 NOT NULL + 唯一索引
    （一个本体类只允许被一个 BO 作 header）；primary_domain_id 必填——
    「有且只有一个主域」由 NOT NULL 列天然保证，附域走 BusinessObjectDomain。
    """

    __tablename__ = "business_object"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    # 0213（ONT-01）：放开可空 —— 未绑类对象（如质量异常 NCR）允许存在，
    # 目录展示为「待完善」。唯一索引仍在（PG 把 NULL 视为互不相等）。
    header_class_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey("ontology_class.id", ondelete="RESTRICT"),
        nullable=True,
    )
    primary_domain_id: Mapped[str] = mapped_column(
        ForeignKey("data_domain.code", ondelete="RESTRICT"),
        nullable=False,
    )
    graph_label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # --- 0234（UI-B03）：发布指针 ---
    #: 该对象**已发布**的语义发布（``semantic_release.id``）；NULL = 从未发布。
    #:
    #: - **由发布写路径写入**（``SemanticReleaseService.activate`` 成功时按该
    #:   发布的 manifest 把本指针落到对象上）⇒ 读侧**只读指针 + 该发布的既有
    #:   状态**，**不**在读取时推导「对象是否出现在 ACTIVE manifest 里」
    #:   （那条路既会漏也会留：发布后才建的对象不在快照里、已删对象仍在历史
    #:   快照里）。
    #: - FK **RESTRICT** ⇒ 已被对象引用的发布行不能被删。
    #: - **不回填**（照迁移 0219 ``semantic_release.base_release_id`` 同款口径）：
    #:   存量行恒 NULL = **未知**，消费侧必须把 NULL 读作 unknown，不得默认通过。
    published_release_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey(
            "semantic_release.id",
            ondelete="RESTRICT",
            name="fk_business_object_published_release",
        ),
        nullable=True,
        comment="已发布语义发布指针（semantic_release.id；NULL=从未发布）",
    )

    __table_args__ = (
        Index("ix_business_object_header_class", "header_class_id"),
        Index("ix_business_object_published_release", "published_release_id"),
        # 0133 迁移建的是 CREATE UNIQUE INDEX（非唯一约束）⇒ 用 Index(unique=True)。
        Index(
            "uq_business_object_header_class",
            "header_class_id",
            unique=True,
        ),
        CheckConstraint(
            "code = upper(code)",
            name="ck_business_object_code_upper",
        ),
    )

    def __repr__(self) -> str:
        return f"<BusinessObject code={self.code} name={self.name}>"


class BusinessObjectReleasePublication(Base):
    """业务对象 ↔ **语义发布** 覆盖关系（0235 · B01-F1 修 D-B01-01）。

    ## 为什么要有这张表

    0234 的 ``business_object.published_release_id`` 是**单指针**：一个对象只能记
    「一个」发布。但 ``semantic_release`` 的作用域是**全局或某个域**，且
    ``_lockActivesInScope`` 只归档**同作用域**的 ACTIVE ⇒ **全局与各域可以同时有
    ACTIVE 发布覆盖同一个对象**（5433 实测：三作用域交叠）。

    单指针「后写者赢」⇒ 后激活的域发布覆盖全局指针；它归档后对象派生
    ``ARCHIVED``，**尽管其它作用域仍有 ACTIVE 发布覆盖它** ⇒ 卡片误显示「已归档」。

    已登记设计里的 B2（加一列 ``published_domain_release_id``）**装不下两个域**：
    ASSET 与 PROCUREMENT 会互相覆盖那一列 ⇒ 全局归档后，仍 ACTIVE 的那个域
    不在任何指针里 ⇒ 仍然误报。本表按 (对象, 发布) 逐行记录 ⇒ 任意多个作用域
    都如实。

    ## 口径

    - **写路径**：``SemanticReleaseService.activate`` 成功时，把该发布 manifest
      覆盖到的对象逐个 ``INSERT … ON CONFLICT DO NOTHING``（重复激活幂等）。
    - **读路径**：**存在 ACTIVE 覆盖 ⇒ ``PUBLISHED``**；否则按既有映射派生
      （见 ``business_object_publish.resolvePublishInfos``）⇒ **仍 ≤ 1 条 SQL**。
    - **不回填**：存量行恒空 = **未知**（不是「未发布」也不是「已发布」）。
      **禁止**按 ``manifest_json`` 成员关系回填（既会漏也会留）。
    - **FK RESTRICT**（两侧）⇒ 已被引用的发布行/对象行不能被删。
    """

    __tablename__ = "business_object_release_publication"

    bo_code: Mapped[str] = mapped_column(
        String(20),
        ForeignKey(
            "business_object.code",
            ondelete="RESTRICT",
            name="fk_bo_release_publication_bo",
        ),
        primary_key=True,
    )
    release_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey(
            "semantic_release.id",
            ondelete="RESTRICT",
            name="fk_bo_release_publication_release",
        ),
        primary_key=True,
    )
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )

    __table_args__ = (
        Index("ix_bo_release_publication_release", "release_id"),
        # ⚠️ 与迁移 0235 的 comment **逐字一致**（不一致 ⇒ alembic check 报红）。
        {
            "comment": (
                "业务对象被哪些语义发布覆盖（每作用域一行；空=从未发布/未知）"
            )
        },
    )

    def __repr__(self) -> str:
        return (
            f"<BusinessObjectReleasePublication bo={self.bo_code} "
            f"release={self.release_id}>"
        )


class DataDomain(Base, TimestampMixin):
    """企业数据域基础数据（feat-data-domain-layer 方案 1）。

    Agent 授权域词表的 DB SSOT（迁移自 agent_vocabulary.AGENT_DATA_DOMAINS 常量，
    常量降级为 registry 未 warmUp 时的 fallback）。主管理组织来自组织管理；
    覆盖度域轴（class_domain_mapping）是独立分类轴，与本表无关。
    """

    __tablename__ = "data_domain"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    primary_org_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)

    def __repr__(self) -> str:
        return f"<DataDomain code={self.code} name={self.name}>"


class BusinessObjectDomain(Base):
    """业务对象附域关联（feat-data-domain-layer 方案 1）。

    主域在 business_object.primary_domain_id；本表只存附域（服务层校验
    domain_id ≠ primary_domain_id）。双 FK CASCADE：BO 或域删除时联动清理。
    """

    __tablename__ = "business_object_domain"

    bo_code: Mapped[str] = mapped_column(
        ForeignKey("business_object.code", ondelete="CASCADE"),
        primary_key=True,
    )
    domain_id: Mapped[str] = mapped_column(
        ForeignKey("data_domain.code", ondelete="CASCADE"),
        primary_key=True,
    )

    def __repr__(self) -> str:
        return f"<BusinessObjectDomain bo={self.bo_code} domain={self.domain_id}>"


class BusinessObjectKpi(Base, TimestampMixin):
    """业务对象 ↔ **业务指标（KPI 目录）** 显式关联（ONT-02 业务能力区）。

    口径 SSOT = ``kpi_catalog``（业务定义 / 分子分母 / 粒度 / 数据来源…），
    ``ontology_metric`` 只是本体侧镜像 ⇒ 本表指向 **KPI 目录**。
    纯关联表，不改 KPI 目录口径。
    """

    __tablename__ = "business_object_kpi"

    __table_args__ = (
        # 反查（按业务指标找关联了哪些对象）—— 与迁移 0215 的索引同名
        Index("ix_business_object_kpi_kpi", "kpi_id"),
    )

    bo_code: Mapped[str] = mapped_column(
        ForeignKey("business_object.code", ondelete="CASCADE"),
        primary_key=True,
    )
    kpi_id: Mapped[int] = mapped_column(
        ForeignKey("kpi_catalog.id", ondelete="CASCADE"),
        primary_key=True,
    )
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)

    def __repr__(self) -> str:
        return f"<BusinessObjectKpi bo={self.bo_code} kpi={self.kpi_id}>"


class FeatureDefinition(Base, TimestampMixin):
    """AI 特征定义（Phase 4.3）。

    一行 = 一个特征的定义（名称/实体类型/计算逻辑/刷新频率/状态等）。
    calculation_logic 是「读业务库的单条只读 SELECT」，由 service 层在
    创建/更新时经 _assert_read_only 校验，计算时 execute_read_only 二次校验。

    entity_key 用 VARCHAR 业务编码（供应商 Q630、物料 RM-STEEL-001），
    故 feature_value.entity_key 也是 VARCHAR 而非 BIGINT 代理键（见 SSOT §2）。

    owner 由 actor.departments[0] 派生（entity_mapping 同模式），不接受 client
    body 声明，防止越权。不进 Neo4j / Milvus（预计算快照，不参与本体检索）。
    """

    __tablename__ = "feature_definition"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    feature_name: Mapped[str] = mapped_column(String(100), nullable=False)
    feature_alias: Mapped[str | None] = mapped_column(String(200), nullable=True)
    feature_definition: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 0164：**去掉外键** —— 关联目标不只有业务对象码，还包括知识对象
    # （ONTOLOGY_CLASS / ONTOLOGY_METRIC / ONTOLOGY_PROPERTY）。
    # 合法性由应用层校验（schemas._validateRelationEntityType）。
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    calculation_logic: Mapped[str] = mapped_column(Text, nullable=False)
    window_size: Mapped[str | None] = mapped_column(String(20), nullable=True)
    refresh_frequency: Mapped[FeatureRefreshFrequency] = mapped_column(
        String(20), nullable=False, default=FeatureRefreshFrequency.DAILY
    )
    unit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    version: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="v1.0"
    )
    status: Mapped[FeatureStatus] = mapped_column(
        String(20), nullable=False, default=FeatureStatus.DRAFT
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    datasource_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("data_source.id"), nullable=False
    )
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Relationships
    values: Mapped[list[FeatureValue]] = relationship(
        back_populates="feature",
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        # DB 侧是命名唯一索引 uq_feature_definition_name（0027 create_index(unique=True)），
        # ORM 原用列级 unique=True（生成无名 UniqueConstraint）⇒ alembic 提议重建。
        Index("uq_feature_definition_name", "feature_name", unique=True),
        Index("ix_feature_definition_datasource", "datasource_id"),
        Index("ix_feature_definition_owner", "owner"),
        Index("ix_feature_definition_status", "status"),
        CheckConstraint(
            "status IN ('DRAFT','ACTIVE','DEPRECATED')",
            name="ck_feature_definition_status",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<FeatureDefinition id={self.id} name={self.feature_name} "
            f"status={self.status}>"
        )


class FeatureValue(Base):
    """AI 特征值（Phase 4.3）。

    一行 = 一个特征在某个实体（entity_key）某个有效期（valid_at）的预计算值。
    value（数值）+ value_text（文本逃生口）至少一者非空。
    unique (feature_id, entity_key, valid_at) 保证同窗口重算覆盖旧值（幂等）。

    刻意不继承 TimestampMixin：computed_at 已承载时间戳语义（计算时刻），
    created_time/updated_time 冗余，且迁移 0027 未建这两列（见 SSOT §2）。
    """

    __tablename__ = "feature_value"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    feature_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("feature_definition.id", ondelete="CASCADE"), nullable=False
    )
    entity_key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[Decimal | None] = mapped_column(Numeric(38, 10), nullable=True)
    value_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    valid_at: Mapped[date] = mapped_column(Date, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    # Relationships
    feature: Mapped[FeatureDefinition] = relationship(back_populates="values")

    __table_args__ = (
        # DB 侧是唯一索引（0027 op.create_index(unique=True)），非约束 ⇒ 同形声明。
        Index(
            "uq_feature_value_dedup",
            "feature_id",
            "entity_key",
            "valid_at",
            unique=True,
        ),
        Index("ix_feature_value_feature_id", "feature_id"),
        CheckConstraint(
            "value IS NOT NULL OR value_text IS NOT NULL",
            name="ck_feature_value_not_both_null",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<FeatureValue id={self.id} feature={self.feature_id} "
            f"entity={self.entity_key} valid_at={self.valid_at}>"
        )


class FeatureDefinitionHistory(Base):
    """FeatureDefinition 变更历史（Phase 4.5 治理加固）。

    一行 = 某次变更的完整快照。feature_id FK ON DELETE SET NULL：
    删除特征时历史保留，仅 feature_id 置 NULL。不可变（仅 INSERT）。

    与 KpiCatalogHistory 同模式，与 audit_log 的区别见 history_service.py。
    """

    __tablename__ = "feature_definition_history"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    feature_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("feature_definition.id", ondelete="SET NULL"),
        nullable=True,
    )
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        postgresql.JSONB, nullable=False
    )
    changed_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    __table_args__ = (
        # DB 实际是 (feature_id, changed_at DESC)（0028）；普通列声明会被 alembic
        # 判成 changed index ⇒ 提议 drop+create。表达式形式与仓库既有惯例一致
        # （见 mcp_models.py）。
        Index(
            "ix_feature_def_history_feature_changed",
            "feature_id",
            sa_text("changed_at DESC"),
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<FeatureDefinitionHistory id={self.id} feature_id={self.feature_id} "
            f"by {self.changed_by}>"
        )


class AuditOutbox(Base):
    """审计 Outbox（feat-audit-outbox，Phase 4.5 扩展）。

    业务事务与审计写入解耦：业务 service 在同一事务内 enqueue 一行，
    独立 worker 进程轮询本表写 audit_log / *_history。审计失败不回滚业务。

    - event_type：'<entity>_<created|updated|deleted>'，worker 据此路由
    - entity_id 可空：DELETE 后业务行可能已不存在，审计仍需记录实体 id
    - payload：{before, after}（与 AuditLog.record 的参数同构）
    - attempts / last_error：worker 处理失败计数；attempts >= 5 停止重试（毒丸防护）
    - processed_at：NULL = pending；worker 处理成功后置 now()
    """

    __tablename__ = "audit_outbox"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    actor_departments: Mapped[list[str] | None] = mapped_column(
        postgresql.JSONB, nullable=True
    )
    payload: Mapped[dict[str, Any]] = mapped_column(postgresql.JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index(
            "ix_audit_outbox_pending",
            "created_at",
            postgresql_where=sa_text("processed_at IS NULL"),
        ),
        Index(
            "ix_audit_outbox_processed",
            "processed_at",
            postgresql_where=sa_text("processed_at IS NOT NULL"),
        ),
        CheckConstraint(
            "attempts >= 0",
            name="ck_audit_outbox_attempts_nonneg",
        ),
    )

    def __repr__(self) -> str:
        status = "pending" if self.processed_at is None else "processed"
        return (
            f"<AuditOutbox id={self.id} {self.event_type} "
            f"{self.entity_type}/{self.entity_id} [{status}] attempts={self.attempts}>"
        )


class OntologyJoin(Base, TimestampMixin):
    """本体关联关系目录表：运行时 JOIN 生成的唯一真源。

    每条记录是一条 join 边，由 (source_class_id, source_columns) →
    (target_class_id, target_columns) 描述，多列按顺序一一配对（source_columns[i]
    对应 target_columns[i]）。相比外键标志，它显式给出目标列，修复了"源列名 ≠
    目标主键名"导致 JOIN 接错的根因，也能表达无外键标志的跨单据业务流转关系。

    relation_type 标注来源：foreign_key（种子物化自外键标志）| business（curated
    业务流转）。join_key 为幂等去重键（列按配对顺序拼接），跨 PG/SQLite 均可比较。
    PG 为 SSOT：除 NL2SQL 消费外，Phase 5.6 起同步 (:Class)-[:JOIN]->(:Class)
    镜像边（join 入图，Neo4j 失败不阻断 PG）。
    """

    __tablename__ = "ontology_join"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    source_class_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("ontology_class.id"), nullable=False
    )
    source_columns: Mapped[list[str]] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False
    )
    target_class_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("ontology_class.id"), nullable=False
    )
    target_columns: Mapped[list[str]] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False
    )
    join_type: Mapped[str] = mapped_column(String(10), nullable=False, default="INNER")
    relation_type: Mapped[str] = mapped_column(String(20), nullable=False, default="business")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    join_key: Mapped[str] = mapped_column(String(300), nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint("join_key", name="uq_ontology_join_key"),
        Index("idx_join_source_class", "source_class_id"),
        Index("idx_join_target_class", "target_class_id"),
    )

    def __repr__(self) -> str:
        return (
            f"<OntologyJoin id={self.id} {self.source_class_id}->{self.target_class_id} "
            f"type={self.join_type}>"
        )


class OntologyRelation(Base, TimestampMixin):
    """本体「类 × 类」语义关系表（Phase 5.6 关系重构）。

    一行 = 用户显式声明的 (source_class_id → target_class_id × relation_type)
    方向性语义关系（如 PRECEIPT-SUPPLIES->BPARTNER）。PG 为 SSOT（audit + 可列出），
    Neo4j 同步 (:Class)-[:{relation_type}]->(:Class) 镜像边（失败不阻断 PG）。

    与 ontology_join 的分工：join 是按列配对的 NL2SQL JOIN 目录（source_columns /
    target_columns / join_key，relation_type 仅标注来源）；本表是类级业务语义，
    无列、无 join_key，按 (source, target, relation_type) 三元组去重。
    """

    __tablename__ = "ontology_relation"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    source_class_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("ontology_class.id"), nullable=False
    )
    target_class_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("ontology_class.id"), nullable=False
    )
    relation_type: Mapped[ClassRelationType] = mapped_column(
        String(30), nullable=False
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "source_class_id", "target_class_id", "relation_type",
            name="uq_ontology_relation_triple",
        ),
        Index("idx_relation_source_class", "source_class_id"),
        Index("idx_relation_target_class", "target_class_id"),
    )

    def __repr__(self) -> str:
        return (
            f"<OntologyRelation id={self.id} "
            f"{self.source_class_id}-[{self.relation_type}]->{self.target_class_id}>"
        )


# =============================================================================
# Phase 3: DataSource
# =============================================================================


class DataSource(Base, TimestampMixin):
    """业务数据源配置表 - 对应设计稿 data_source。

    密码以 Fernet 加密存储于 password_encrypted，读 DTO 永不返回明文/密文。
    """

    __tablename__ = "data_source"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    type: Mapped[DataSourceType] = mapped_column(String(20), nullable=False)
    host: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    database_name: Mapped[str] = mapped_column(String(100), nullable=False)
    username: Mapped[str] = mapped_column(String(100), nullable=False)
    password_encrypted: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # Oracle 版本用于 NL2SQL 分页语法判断；11g 用 ROWNUM，12c+ 用 FETCH FIRST
    oracle_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    #: 可见角色（逗号分隔角色码）。**NULL/空 = 全员可见**（向后兼容存量）；
    #: admin 恒看全部（判定时短路，不受本列限制）。
    visible_roles: Mapped[str | None] = mapped_column(String(512), nullable=True)
    #: 表级数据权限开关（0201）。false（默认）⇒ 完全现行行为；true ⇒ fail-closed，
    #: 无授权行的用户不能查该源任何表。灰度用，关掉即回滚（无需发版）。
    table_acl_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa.false()
    )
    #: 表级权限的**判���口径**（0206，P0-01 统一数据权限）。
    #:
    #: - ``legacy``（默认）⇒ 旧裸名口径（``data_permission_grant``）——
    #:   存量行为**逐字不变**，零回归风险；
    #: - ``asset`` ⇒ 结构化资产键口径（``data_permission_asset_grant``）——
    #:   区分同名的不同 owner 表，并支持行/列策略。
    #:
    #: 灰度：按源逐个切换（任务书 §T08）；回滚：切回 ``legacy`` 即恢复旧口径
    #: （授权数据不动，无需发版）。
    table_acl_asset_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="legacy", server_default="legacy"
    )

    __table_args__ = (
        UniqueConstraint("name", name="uq_datasource_name"),
        Index("idx_datasource_default", "is_default"),
        Index("idx_datasource_name", "name"),
    )

    def __repr__(self) -> str:
        return f"<DataSource id={self.id} name={self.name} type={self.type}>"


class DataPermissionGrant(Base, TimestampMixin):
    """数据权限授予（多态主体，与 ``PermissionGrant`` 同构）。

    粒度：主体 → 数据源 → 表。``subject_id`` 为对应主体表 PK（无物理 FK，
    多态引用，service 层校验合法性 —— 与 ``permission_grant`` 同惯例）。
    ``table_name`` 存**归一后**的大写裸名（见 ``services/data_table_keys.py``）；
    NULL 表示该数据源**全表**授权。

    ⚠️ PG 的普通 UNIQUE 把 NULL 视为互不相等 ⇒ ``(subject, ds, NULL)`` 可重复
    插入。故用部分唯一索引 ``uq_data_permission_scope_null`` 补齐全表授权的幂等。
    """

    __tablename__ = "data_permission_grant"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    datasource_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("data_source.id", ondelete="CASCADE"), nullable=False
    )
    table_name: Mapped[str | None] = mapped_column(String(128), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "subject_type", "subject_id", "datasource_id", "table_name",
            name="uq_data_permission_scope",
        ),
        Index(
            "uq_data_permission_scope_null",
            "subject_type", "subject_id", "datasource_id",
            unique=True,
            postgresql_where=sa_text("table_name IS NULL"),
        ),
        CheckConstraint(
            "subject_type IN ('USER', 'ROLE', 'ORGANIZATION')",
            name="ck_data_permission_subject_type",
        ),
        Index("ix_data_permission_ds", "datasource_id"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<DataPermissionGrant id={self.id} "
            f"{self.subject_type}:{self.subject_id} ds={self.datasource_id} "
            f"table={self.table_name!r}>"
        )


class DataPermissionAssetGrant(Base, TimestampMixin):
    """**结构化**资产授权（0206；P0-01 统一数据权限）。

    粒度：主体 → 数据源 → **资产键**。与 ``DataPermissionGrant``（旧裸名口径）
    并存：新口径以本表为准，旧表在迁移完成前继续生效（见
    ``Harness/changes/2026-12-12-p001-phase-a/``）。

    - ``asset_key``：规范资产键（``v1:类型:库:owner:对象名``，见
      ``services/data_asset_key.canonicalAssetKey``）。
      **NULL ⇒ 该主体对该数据源全表授权**（对齐旧表 ``table_name IS NULL``）。
    - ``owner_name`` / ``object_name`` / ``object_type``：资产键的结构化分片
      （权威值是 ``asset_key``；分片便于按 owner 直接查询与审计）。
    - ``row_predicate``：行级谓词（``{"column","operator","values","source"}``）。
      **只允许列名 + 绑定值**，不允许自由 SQL 片段（否则等于开 SQL 注入面）。
    - ``allowed_columns`` / ``masked_columns``：列级策略（NULL ⇒ 不限制）。
    """

    __tablename__ = "data_permission_asset_grant"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    datasource_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("data_source.id", ondelete="CASCADE"), nullable=False
    )
    asset_key: Mapped[str | None] = mapped_column(String(320), nullable=True)
    object_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="UNKNOWN", server_default="UNKNOWN"
    )
    owner_name: Mapped[str] = mapped_column(
        String(128), nullable=False, default="", server_default=""
    )
    object_name: Mapped[str] = mapped_column(
        String(128), nullable=False, default="", server_default=""
    )
    row_predicate: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    allowed_columns: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    masked_columns: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "subject_type IN ('USER', 'ROLE', 'ORGANIZATION')",
            name="ck_data_permission_asset_subject_type",
        ),
        Index("ix_data_permission_asset_ds", "datasource_id"),
        Index(
            "uq_data_permission_asset_scope",
            "subject_type", "subject_id", "datasource_id", "asset_key",
            unique=True,
            postgresql_where=sa_text("asset_key IS NOT NULL"),
        ),
        Index(
            "uq_data_permission_asset_scope_null",
            "subject_type", "subject_id", "datasource_id",
            unique=True,
            postgresql_where=sa_text("asset_key IS NULL"),
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<DataPermissionAssetGrant id={self.id} "
            f"{self.subject_type}:{self.subject_id} ds={self.datasource_id} "
            f"asset={self.asset_key!r}>"
        )


class DataPermissionAssetClaim(Base, TimestampMixin):
    """**待认领**台账（0206）：旧裸名授权迁移时无法唯一消歧的行。

    迁移规则（任务书 §T04）：旧裸名**唯一匹配** ⇒ 直接转成结构化授权；
    **零匹配或多匹配** ⇒ 落本表（``reason`` = ``zero_match`` / ``multi_match``），
    **不写入授权表** ⇒ 该授权在新口径下不放行（歧义不扩权、未映射受限对象拒绝）。

    责任人认领（``status='claimed'``）后由授权写面显式补一条结构化授权。
    """

    __tablename__ = "data_permission_asset_claim"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    datasource_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("data_source.id", ondelete="CASCADE"), nullable=False
    )
    legacy_name: Mapped[str] = mapped_column(String(128), nullable=False)
    reason: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unknown", server_default="unknown"
    )
    candidates: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )

    __table_args__ = (
        CheckConstraint(
            "subject_type IN ('USER', 'ROLE', 'ORGANIZATION')",
            name="ck_data_permission_asset_claim_subject_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'claimed', 'dropped')",
            name="ck_data_permission_asset_claim_status",
        ),
        Index(
            "ix_data_permission_asset_claim_scope",
            "datasource_id", "subject_type", "subject_id",
        ),
        Index(
            "uq_data_permission_asset_claim",
            "subject_type", "subject_id", "datasource_id", "legacy_name",
            unique=True,
            postgresql_where=sa_text("status = 'pending'"),
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<DataPermissionAssetClaim id={self.id} "
            f"{self.subject_type}:{self.subject_id} ds={self.datasource_id} "
            f"legacy={self.legacy_name!r} reason={self.reason!r}>"
        )


class PermissionPolicyVersion(Base):
    """统一权限策略版本（0207；P0-07 权限撤销与缓存）。

    单调递增的**权威版本**，用于跨进程比较「缓存是否已过期」：

    - ``scope_key='global'`` —— 统一权限版本（本批口径；分域优化另行评审）；
    - ``scope_key='datasource:<id>'`` —— 按源版本行（为后续分域优化预留）。

    版本递增发生在**调用方事务内**（``INSERT .. ON CONFLICT DO UPDATE ..
    RETURNING``），因此事务回滚不会推进版本；``pg_notify`` 同为事务性，
    回滚也不会广播。测试夹具 TRUNCATE 全表后种子行会消失 ⇒ 运行时代码把
    「无行」视为版本 0，并在下一次递增时自愈插入。
    """

    __tablename__ = "permission_policy_version"

    scope_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=sa_text("0")
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        server_default=sa_text("now()"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<PermissionPolicyVersion scope={self.scope_key!r} v={self.version}>"


class PdfExportSeq(Base):
    """PDF 导出文件名的每日流水计数（0203）。

    一行 = 一天（``seq_date`` 主键），``last_seq`` = 当天已发出的最大流水号。
    导出端点用 ``INSERT .. ON CONFLICT DO UPDATE .. RETURNING`` 原子取号，
    天然实现「每天从 0001 起」（新日期 = 新行 = 从 1 开始）。
    """

    __tablename__ = "pdf_export_seq"

    seq_date: Mapped[date] = mapped_column(sa.Date, primary_key=True)
    last_seq: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default=sa.text("0"))

    def __repr__(self) -> str:  # pragma: no cover
        return f"<PdfExportSeq date={self.seq_date} last_seq={self.last_seq}>"


# =============================================================================
# Phase 5: Session Context
# =============================================================================


class SessionMessage(Base, TimestampMixin):
    """会话消息持久化表。

    role 取值：user / assistant。question 与 sql_generated 仅在 assistant 侧回填。
    channel（0047）：chat / doc_qa 渠道隔离。
    citations（0047）：仅 doc_qa 的 assistant 行填引用 chunks JSON；chat 恒 NULL。
    user_id（0047）：doc_qa ownership 守卫必填；chat 存量行 NULL，新行 API 层透传。
    读取按 (session_id, created_time) 索引，保留最近 N 轮作为上下文。
    """

    __tablename__ = "session_message"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    question: Mapped[str | None] = mapped_column(Text, nullable=True)
    sql_generated: Mapped[str | None] = mapped_column(Text, nullable=True)
    channel: Mapped[str] = mapped_column(String(16), default="chat", nullable=False)
    citations: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=True,
    )
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    routing_layer: Mapped[str | None] = mapped_column(String(10), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    token_cost_usd: Mapped[float | None] = mapped_column(sa.Float(), nullable=True)
    # interrupted（0085，H4）：assistant 行是否由「客户端断连兜底」写入。
    # 内容可能是半截回答（也可能一个 token 都没产出，见 MSG_STREAM_INTERRUPTED_EMPTY）
    # ⇒ 历史面板据此渲染「（已中断）」，下游不得把它当完整回答消费。
    interrupted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa.text("false")
    )
    # chart_type / chart_option（0105，图表进最终报告）：该轮回答的图表负载。
    # 服务端只发结构不含颜色（决策 6），颜色由前端主题层补 —— 故存的就是线上
    # `chartOption` 契约同一份结构（TABLE 为 {columns, rows}、KPI 为 {kpi: {...}}）。
    # 历史回放与 PDF 导出都从这两列取值：图不能只活在实时响应里。
    chart_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    chart_option: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=True,
    )
    # table_option / visual_rationale（0107，可视化输出策略）：图之外的明细表负载 +
    # 为什么这么画的判断依据。TABLE/KPI 不附第二份表故 table_option 为 NULL；
    # visual_rationale 形状 {"code": str, "params": dict}（params.kind 是枚举真值）。
    # 历史回放与 PDF 导出要能离线重建这两份负载，不能只活在实时响应里。
    table_option: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=True,
    )
    visual_rationale: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=True,
    )
    # query_plan / steps_snapshot（2026-10-31，历史回放计划卡）：回放时还原
    # 查询计划卡（QueryPlanCard）与分析计划卡（MultiStepPlanCard）。
    # query_plan：单步消息顶层 NL2SQL 计划（plan.to_dict()，与 `plan` SSE 事件同一份）；
    # 多步消息恒 NULL（多步的计划卡在 steps_snapshot 里逐步承载）。
    # steps_snapshot：回放快照（buildStepsSnapshot / buildSingleStepSnapshot 构造，
    # 形状对齐前端 MultiStepStep，camelCase）—— 计划步序 + DB 终态 + 执行产物定格，
    # 与 multi_step_run/step 表（续跑 SSOT）解耦；`data` 有意不进快照。
    query_plan: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=True,
    )
    steps_snapshot: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=True,
    )
    # agent_trace（2026-10-31，L4 执行轨迹卡）：L4 Agent Loop 的工具调用轨迹快照
    # （工具名 / 参数摘要 / 返回计数 / 耗时 / 成败），由 l4_trace.buildTrace 构造。
    # 只含摘要，**不含 rows / 工具结果原文**；仅 answered / max_iterations 的 L4
    # 消息落值，其余路径（L1/L2/L3、闲聊、降级）恒 NULL → 前端无卡。
    agent_trace: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=True,
    )
    # ===== 依赖快照（P1-03.T01，0209）：执行时的权限判定指纹 =====
    # 三个列**全部可空**：NULL = 未知（存量行 / 无身份路径 / 闲聊等无 SQL 执行的
    # 回答）⇒ 消费侧按「无法判定 J03」处理。写入点唯一：执行守卫 asset 模式判定
    # 通过处经 ContextVar 传递，`chat_context._storeSessionMessages` 落库。
    # fingerprint 口径见 `data_permission_contract.computePolicyVersion`
    # （数据源 + 资产集合 + 行/列/脱敏策略的 SHA-256[:16]）；policy_version 是
    # P0-07 的单调计数（`permission_policy_version`），两者**分开保存**——
    # 版本变化 ⇒ 重算当前指纹再比对，旧指纹不作为放行凭证（任务书 §3.1）。
    policy_fingerprint: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    policy_version: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    policy_assets: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"),
        nullable=True,
    )
    # P1-03.T03（0210）：**执行号** —— 该回答对应的执行标识。
    # 单步回答 = 执行时自建的 UUID；多步回答 = ``multi_step_run.id``。
    # 它是「证据 ↔ 回答」的连接键（证据行在**执行时**落库，那时还没有
    # message_id ⇒ 只能用执行号）。NULL = 未知（存量行 / 无执行）。
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    # P1-03.T04（0212）：**本体发布号**（语义发布 id）—— 该回答的 schema/本体
    # 文本实际用到的发布（``_SqlOutcome.semanticReleaseId``）。
    # 注意：``session_query_state.semantic_release_id`` 是「下一轮要钉住的版本」
    # （每轮覆写）⇒ 不是逐条回答的快照。
    # NULL = 未知（没走快照 / 降级直读 / 存量行），不回填。
    semantic_release_id: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )

    __table_args__ = (
        Index("idx_session_msg_time", "session_id", "created_time"),
        Index("idx_session_msg_channel_time", "channel", "session_id", "created_time"),
        Index("idx_session_msg_user_channel_time", "user_id", "channel", "created_time"),
        # 同一执行只落一条 assistant 行 ⇒ 重复投递幂等（T06）。
        # ⚠️ PG 的 UNIQUE 把 NULL 视为互不相等 ⇒ 存量行（NULL）不受约束影响。
        UniqueConstraint(
            "session_id", "execution_id", name="uq_session_message_session_execution"
        ),
    )

    def __repr__(self) -> str:
        return f"<SessionMessage id={self.id} session={self.session_id} role={self.role} channel={self.channel}>"


class SchemaCache(Base, TimestampMixin):
    """业务数据源 schema 缓存表（5.7，schema 作用域化）。

    每个 (datasource_id, schema_name) 唯一：一个数据源可按 Oracle owner 拆成多份
    schema 缓存（每份 schema_data 只含该 owner 下的表）。非 Oracle 数据源
    schema_name 恒为 ''（连接默认，保持单份语义）。schema_data 为结构化表清单
    （JSON，生产 PG 落 JSONB），schema_version 为内容 MD5。
    """

    __tablename__ = "schema_cache"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    datasource_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("data_source.id"), nullable=False
    )
    # Oracle owner 命名空间（如 ZJTH/THBI）；非 Oracle 存 ''（连接默认）
    schema_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    schema_data: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False
    )
    schema_version: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "datasource_id", "schema_name", name="uq_schema_cache_datasource_schema"
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<SchemaCache id={self.id} datasource_id={self.datasource_id} "
            f"schema_name={self.schema_name!r} version={self.schema_version}>"
        )


class SessionQueryState(Base, TimestampMixin):
    """会话级查询状态表（ReAct 多轮 + P0-3 数据源/用户绑定三元）。

    P0-3：每条 state 绑定 (user_id, datasource_id, session_id) 三元，
    避免切换数据源后用错 state / 跨用户窃取上下文。
    NULL 列兼容历史无 scope 的旧行。

    M4（方案 A，0131 迁移）：user_id = -1 是墓碑值，把 P0-3 前的 NULL 行 UPDATE 为 -1，
    表示「归属未明的遗留桶，禁止读」。读侧统一 `WHERE user_id != -1` 排除。
    M5（0129 is_stub 列）：写侧在 userId is None 时设 is_stub=True，读侧 `WHERE is_stub=false`
    排除 stub 行 —— 真正兜底的是这条 SQL。排序键 `is_stub` 的方向与直觉相反：
    `_stateRowRank` 返回 `row.is_stub` 而 `_selectStateRow` 取 `max()`，bool 里
    `True=1 > False=0`，故排序**优先选 stub 行**。读侧无碍（stub 行被 SQL 先排掉）；
    匿名隔离**不靠**这个排序键，靠的是 `_loadQueryState` 与 `_saveQueryState`
    两侧在 `userId is None` 时各自追加的 `user_id IS NULL` 过滤（2026-10-22 收紧，
    读侧后补）—— 候选集在进入排序前就只剩匿名桶，排序键只决定同桶内部的 tiebreak。
    别把这行键「修正」成 `not is_stub`，那会造成跨用户上下文污染。详见
    `chat_context._stateRowRank` docstring。

    注意：**不要**以为 0131 造的墓碑会被标成 is_stub=True。迁移链是
    0127→0129→0130→0131，0129 里那句 `UPDATE ... SET is_stub=true WHERE user_id=-1`
    跑在 0131 造出 -1 行之前，一行都没命中；墓碑保持 is_stub=False。
    排除墓碑的唯一有效手段是 `user_id != -1`（读侧 chat_context.py:582 /
    写侧 :625）。没有补回填迁移：is_stub 的消费点只关心 stub 行，无人依赖墓碑的
    is_stub 值，补迁移修不了任何行为。
    """

    __tablename__ = "session_query_state"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # P0-3 新增（NULL 兼容历史）
    datasource_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    schema_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
        comment="P0-3 归属用户 ID；-1 = 墓碑（P0-3 前遗留 NULL 行），读取侧 WHERE user_id != -1 排除",
    )
    datasource_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # M5：stub 行标记；userId is None 时写 True，读侧排除
    is_stub: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sa.text("false"),
    )
    # 原字段
    last_question: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_plan: Mapped[dict[str, Any] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    last_sql: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_result_columns: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    turn_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    recent_rounds: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True
    )
    # 该列在 DB 上是 `json`（migration 0101 建列时用了 JSON），不是 JSONB；
    # 同表的 last_result_columns / recent_rounds 才是 JSONB。ORM 原声明
    # with_variant(JSONB) ⇒ alembic 报 type change。这里按 DB 实际声明
    # `postgresql.JSON`，零 DDL。
    # P1-03.T03（0210）：最后一轮的**执行时权限指纹** ⇒ 续问路径
    # （``stateForPrompt`` 的 last_sql 兜底 / recent_rounds）也能判收窄。
    # NULL = 未知（存量行 / 无数据执行）。
    policy_fingerprint: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )
    # P1-03.T03（0210）：最后一轮的**执行号**（与 session_message.execution_id 同族）。
    last_execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    inheritance_snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        postgresql.JSON,
        nullable=True,
        comment="B5 字段继承快照：inherited_metric / inherited_time / inherited_filters / inheritance_confidence（v3.1 §15.3）",
    )
    # P2 D16（0144 迁移）：**本会话当前钉住的那一版语义发布（下一轮要用的）**。
    # NULL = 没钉住 ⇒ 下一轮照旧取当前 ACTIVE，行为与今天一致（存量旧行天然 NULL）。
    # 不 NULL = 下一轮**钉住**那一版 ⇒ 同一请求重放读到同一发布、同一口径
    # （发布中途上位不会把进行中的会话口径改掉）。
    # 写侧三态：给了 id ⇒ 覆盖；None 且本轮没失效 ⇒ 保留；None 且本轮
    # **钉住失效**（那一版被删 / id 非法 / 完整性失败 / 版本不符 / 陈旧）⇒ 清空
    # ⇒ 下一轮回到当前 ACTIVE（死钉自愈）。
    semantic_release_id: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="0144，P2 D16：本会话当前钉住的语义发布 id（NULL = 未钉住；下一轮要用的那版）",
    )

    __table_args__ = (
        Index("ix_session_query_state_last_execution_id", "last_execution_id"),
        UniqueConstraint("user_id", "datasource_id", "session_id",
                         name="uq_session_query_state_scope"),
        Index("ix_session_query_state_user_datasource",
              "user_id", "datasource_id"),
    )

    def __repr__(self) -> str:
        return f"<SessionQueryState session={self.session_id} turn={self.turn_count}>"


class SessionOwnership(Base, TimestampMixin):
    """会话归属登记表（P0-08，0205 迁移）。

    会话归属的**显式登记**，与 ``session_message.user_id`` 互补：
    - 新会话由写入口原子认领（``INSERT .. ON CONFLICT DO NOTHING``），
      并发访问同一 sessionId 只会产生一个归属；
    - 存量历史会话由回填批次登记（``source='backfill'``），支持按批次回退；
    - 公共示例副本 ``is_public=True``：独立 sessionId + 脱敏内容，不共享原件。

    ``change_version``：每次归属变更 +1。回填/回退都以「读取时的版本 =
    回退时的版本」作为条件更新依据，期间发生过人工修订的行不会被覆盖。

    读侧优先级：登记表 > ``session_message.user_id`` 并集。二者冲突时按
    归属冲突拒绝（详见 ``session_ownership_service``）。
    """

    __tablename__ = "session_ownership"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    #: claim（写入口认领）/ backfill（批次回填）/ public（公共示例副本）/
    #: fork（用户主动复制出的个人副本，P0-09 T03）
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="claim"
    )
    is_public: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sa.text("false")
    )
    change_version: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default="1"
    )

    __table_args__ = (
        Index("ix_session_ownership_user", "user_id"),
        CheckConstraint(
            "source IN ('claim','backfill','public','fork')",
            name="ck_session_ownership_source",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<SessionOwnership session={self.session_id} "
            f"user={self.user_id} source={self.source} public={self.is_public}>"
        )


class SessionOwnershipBackfillBatch(Base):
    """归属回填批次台账（P0-08 T04/T08）。

    一行 = 一次 dry-run / apply / rollback 运行。``counts`` 记互斥分类计数
    （personal / organization / public / unknown / conflict）与写入结果。
    """

    __tablename__ = "session_ownership_backfill_batch"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    batch_id: Mapped[str] = mapped_column(String(36), nullable=False)
    #: dry_run / apply / rollback
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    operator: Mapped[str | None] = mapped_column(String(100), nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    counts: Mapped[dict[str, Any]] = mapped_column(
        postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    __table_args__ = (
        UniqueConstraint(
            "batch_id", name="uq_session_ownership_backfill_batch"
        ),
        CheckConstraint(
            "mode IN ('dry_run','apply','rollback')",
            name="ck_session_ownership_backfill_mode",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<SessionOwnershipBackfillBatch {self.batch_id} mode={self.mode}>"


class SessionOwnershipBackfillItem(Base):
    """归属回填逐会话明细（P0-08 T04/T08）。

    ``previous_user_id`` / ``change_version_before`` 是**回退依据**；
    ``assigned_user_id`` / ``change_version_after`` 是本次写入结果。
    回退时若登记表当前版本 ≠ ``change_version_after`` ⇒ 期间被人工修订，
    该行标 ``status='conflict'`` 留复核，不覆盖。
    """

    __tablename__ = "session_ownership_backfill_item"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    batch_id: Mapped[str] = mapped_column(String(36), nullable=False)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    classification: Mapped[str] = mapped_column(String(16), nullable=False)
    previous_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assigned_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    audit_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    change_version_before: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )
    change_version_after: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )
    #: applied / skipped / reverted / conflict
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    applied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "batch_id",
            "session_id",
            name="uq_session_ownership_backfill_item_batch_session",
        ),
        Index("ix_session_ownership_backfill_item_batch", "batch_id"),
        Index("ix_session_ownership_backfill_item_session", "session_id"),
        CheckConstraint(
            "classification IN ('personal','organization','public','unknown','conflict')",
            name="ck_session_ownership_backfill_classification",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<SessionOwnershipBackfillItem {self.batch_id}/{self.session_id} "
            f"{self.classification}/{self.status}>"
        )


class TermDictionary(Base, TimestampMixin):
    """NL2SQL 术语字典表：用户习惯用语到本体概念的可编辑映射。

    用户在对答中发现 LLM 误解某术语（如"实际到货""订的数量""占比"）时，可将该
    术语的真实含义、映射的本体类/属性、以及结构性提示（如占比公式）录入此表；
    计划阶段将其渲染进 prompt，帮助 LLM 下次正确理解。

    mapped_class_name / mapped_property_name 用普通字符串引用 class_name /
    property_name（class_name 因版本化不唯一，故不做 FK），与 QueryPlan.selectedClasses 一致。

    **候选 / 待审状态机**（V1.4 缺口修复线 2 · 迁移 0224）：
    词条不再只有「建了就生效」一条路 —— ``status`` 区分
    ``PENDING_REVIEW``（候选，**不进 prompt**）/ ``APPROVED``（已确认，进 prompt）/
    ``REJECTED`` / ``SUPERSEDED``；``version`` + ``(term, version)`` 唯一键让
    **历史版本并存**（回滚 = 顶替当前版本、恢复上一版）；
    ``effective_from/to`` 是生效窗口；``evaluation_ref`` 绑定**评测编号**
    （发布必须有评测留痕）。
    存量行一律 ``APPROVED`` / ``version=1`` ⇒ **旧语义不变**。
    """

    __tablename__ = "term_dictionary"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    term: Mapped[str] = mapped_column(String(100), nullable=False)
    definition: Mapped[str] = mapped_column(Text, nullable=False)
    mapped_class_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    mapped_property_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    formula_hint: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 治理字段（0224）：状态机 + 版本 + 生效窗口 + 评测编号 + 留痕。
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="APPROVED",
        server_default=sa_text("'APPROVED'"),
        comment="术语状态：APPROVED/PENDING_REVIEW/REJECTED/SUPERSEDED",
    )
    version: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=1, server_default=sa_text("1"),
        comment="同一术语的版本号（唯一键含版本 ⇒ 可并存历史版本）",
    )
    effective_from: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="生效起始时刻（NULL = 立即生效）"
    )
    effective_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="生效截止时刻（NULL = 仍在生效；非空 = 已失效/被顶替）"
    )
    evaluation_ref: Mapped[str | None] = mapped_column(
        String(128), nullable=True, comment="评测编号（确认发布时必填：发布必须有评测留痕）"
    )
    submitted_by: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="候选提交人"
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="候选提交时刻"
    )
    reviewed_by: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="授权确认人（谁有权确认 = 待业务裁决）"
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="授权确认时刻"
    )
    review_note: Mapped[str | None] = mapped_column(
        Text(), nullable=True, comment="确认 / 拒绝 / 回滚的说明"
    )
    superseded_by_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey("term_dictionary.id", ondelete="SET NULL"),
        nullable=True,
        comment="顶替本版本的新版本 id（回滚链）",
    )

    __table_args__ = (
        UniqueConstraint("term", "version", name="uq_term_dictionary_term_version"),
        CheckConstraint(
            "status IN ('APPROVED','PENDING_REVIEW','REJECTED','SUPERSEDED')",
            name="ck_term_dictionary_status",
        ),
        CheckConstraint("version >= 1", name="ck_term_dictionary_version"),
        CheckConstraint(
            "reviewed_by IS NULL OR reviewed_at IS NOT NULL",
            name="ck_term_dictionary_reviewed",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_from IS NULL "
            "OR effective_to > effective_from",
            name="ck_term_dictionary_effective_range",
        ),
        CheckConstraint(
            "status <> 'PENDING_REVIEW' OR submitted_at IS NOT NULL",
            name="ck_term_dictionary_pending_review",
        ),
    )

    def __repr__(self) -> str:
        return f"<TermDictionary id={self.id} term={self.term}>"


class AnalysisHypothesis(Base, TimestampMixin):
    """分析假设表（v3.1 B6 / 蓝图 §5.6「可能原因」区块）。

    数据查询完成后可选触发的假设后处理产物：每行一条「可能解释」假设，
    含 schema driver（列名/指标名）与只读验证 SQL。

    verification_sql 只存储不执行——执行走用户显式发起的既有 QUERY 链路
    （SQL Guard 自然生效），存储前仅做轻量只读静态校验。
    """

    __tablename__ = "analysis_hypothesis"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    driver: Mapped[str | None] = mapped_column(String(200), nullable=True)
    verification_sql: Mapped[str] = mapped_column(Text, nullable=False)
    # 触发该假设的用户问题（追溯）
    turn_question: Mapped[str | None] = mapped_column(Text, nullable=True)
    # P1-5：用户点「验证」按钮后的自动验证结果（不自动执行，按用户触发 QUERY 链路）
    verification_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    support_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rows_sample: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB, nullable=True
    )

    __table_args__ = (
        Index("ix_analysis_hypothesis_session_id", "session_id"),
    )

    def __repr__(self) -> str:
        return f"<AnalysisHypothesis id={self.id} session={self.session_id}>"


# =============================================================================
# Phase 1.1: Data Quality Rule
# =============================================================================


class DataQualityRule(Base, TimestampMixin):
    """数据质量规则定义表。

    一行 = 一条可执行的规则，覆盖 5 种 rule_type 维度（COMPLETENESS / VALIDITY /
    UNIQUENESS / CONSISTENCY / REFERENTIAL），TIMELINESS 留 Phase 2 血缘模块。
    rule_code 业务唯一；rule_expression 为文本表达式（如 "ORDER_QTY > 0"），
    threshold DECIMAL(5,2) 表示通过率阈值（0-100）；is_enabled 软启用开关；
    severity 分级（HIGH/MEDIUM/LOW/INFO）。version 为治理版本（不参与 NL2SQL）。

    datasource_id 关联 data_source，决定评估执行时的业务库连接。Phase 1.2 引入
    （迁移 0018 追加），由评估 dispatcher 通过 business_db_pool.get_adapter 复用。

    评估执行与评分由 Phase 1.2 / 1.3 通过外部 evaluator 调用实现；本表仅承载
    规则定义本身的 CRUD。
    """

    __tablename__ = "data_quality_rule"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    rule_name: Mapped[str] = mapped_column(String(100), nullable=False)
    rule_code: Mapped[str] = mapped_column(String(100), nullable=False)
    datasource_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    target_table: Mapped[str] = mapped_column(String(100), nullable=False)
    target_column: Mapped[str | None] = mapped_column(String(100), nullable=True)
    rule_type: Mapped[RuleType] = mapped_column(String(20), nullable=False)
    rule_expression: Mapped[str | None] = mapped_column(Text, nullable=True)
    # feat-dq-rule-params v1：结构化规则参数；与 rule_expression 二选一（NULL=自定义模式）。
    # 写时由 data_quality_rule_params_service 编译填值；evaluator 不读此列。
    rule_params: Mapped[dict[str, Any] | None] = mapped_column(
        postgresql.JSONB(astext_type=sa.Text()),
        nullable=True,
        comment="结构化规则参数；NULL=自定义SQL模式(legacy)，非NULL=结构化模式",
    )
    threshold: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("95.00")
    )
    severity: Mapped[Severity] = mapped_column(
        String(10), nullable=False, default=Severity.MEDIUM
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    version: Mapped[str] = mapped_column(String(20), nullable=False, default="v1.0")
    owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 溯源（feat-dq-rule-auto-generation）：自动生成规则标记来源；
    # 存量/手工规则 derivation_type='MANUAL'。
    # source_class_id / source_property_id 故意不做 FK：业务上允许来源类/属性被删除后
    # 仍保留规则历史，避免 RESTRICT/SET NULL 语义与治理流程冲突（brief 指定软引用）。
    source_class_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source_property_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    derivation_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="MANUAL"
    )

    __table_args__ = (
        UniqueConstraint("rule_code", name="uq_data_quality_rule_code"),
        Index("ix_data_quality_rule_table", "target_table"),
        Index("ix_data_quality_rule_type", "rule_type"),
        Index("ix_data_quality_rule_enabled", "is_enabled"),
        Index("ix_data_quality_rule_datasource", "datasource_id"),
        Index("ix_dq_rule_source_class", "source_class_id"),
        ForeignKeyConstraint(
            ["datasource_id"],
            ["data_source.id"],
            name="fk_data_quality_rule_datasource",
            ondelete="RESTRICT",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<DataQualityRule id={self.id} code={self.rule_code} "
            f"type={self.rule_type} enabled={self.is_enabled}>"
        )


# =============================================================================
# Phase 1.3: Data Quality Score
# =============================================================================


class DataQualityScore(Base, TimestampMixin):
    """数据质量评分历史表。

    一次 compute 写 N 条 score：每个 target_table 一条 TABLE 记录 + 一条 GLOBAL
    记录（target_table='*'）。6 维评分中 completeness/validity/uniqueness/
    consistency/referential 由 Phase 1.2 evaluator 实际填充；timeliness 暂为
    NULL（Phase 2 血缘模块补 ETL 时间字段后再算）。

    overall_score = 6 维非 NULL 分量的算术平均（分子维度数 = sum(dim != NULL)）。
    维度缺失时不拉低整体分，避免单维度未实现就把整体分打到 0。
    """

    __tablename__ = "data_quality_score"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    target_table: Mapped[str] = mapped_column(String(100), nullable=False)
    score_type: Mapped[ScoreType] = mapped_column(
        String(10), nullable=False, default=ScoreType.TABLE
    )
    completeness_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    validity_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    uniqueness_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    consistency_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    timeliness_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    referential_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    overall_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    evaluation_duration_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    rules_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        CheckConstraint(
            "score_type IN ('TABLE', 'GLOBAL')",
            name="ck_data_quality_score_type",
        ),
        Index(
            "ix_data_quality_score_lookup",
            "target_table",
            "score_type",
            "evaluated_at",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<DataQualityScore id={self.id} target_table={self.target_table} "
            f"score_type={self.score_type} overall={self.overall_score}>"
        )


# =============================================================================
# Phase 2.1: Data Lineage
# =============================================================================


class DataLineage(Base, TimestampMixin):
    """数据血缘边表。

    一行 = 一条「上游对象/字段 → 下游对象/字段」血缘边，覆盖 7 层模型：
    SOURCE_SYSTEM / ODS / DWD / DWS / ADS / KPI / AI。

    表级血缘：source_field / target_field 留空，仅描述 table → table 流向。
    字段级血缘：source_field / target_field 必填，描述字段 → 字段映射。
    同一上下游 (source_layer, source_system, source_object, source_field,
    target_layer, target_system, target_object, target_field) 不允许重复：
    由唯一约束 uq_data_lineage_edge 保护，service 层抛 ValidationError。

    transformation_rule 是自然语言描述（如「标准化 + 代理键」「CDC 原样接入」），
    Phase 2.2 自动提取脚本会从 ontology formula 推断；本期为人工录入字段。
    refresh_frequency 描述 ETL 刷新节奏（REALTIME/HOURLY/DAILY/WEEKLY），
    与 Phase 1.3 TIMELINESS 评分计算互为输入。
    is_active=false 表示软删除（保留审计与历史可视化追溯）。
    """

    __tablename__ = "data_lineage"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    source_layer: Mapped[LineageLayer] = mapped_column(String(20), nullable=False)
    source_system: Mapped[str] = mapped_column(String(100), nullable=False)
    source_object: Mapped[str] = mapped_column(String(100), nullable=False)
    source_field: Mapped[str | None] = mapped_column(String(100), nullable=True)
    target_layer: Mapped[LineageLayer] = mapped_column(String(20), nullable=False)
    target_system: Mapped[str] = mapped_column(String(100), nullable=False)
    target_object: Mapped[str] = mapped_column(String(100), nullable=False)
    target_field: Mapped[str | None] = mapped_column(String(100), nullable=True)
    transformation_rule: Mapped[str | None] = mapped_column(Text, nullable=True)
    refresh_frequency: Mapped[RefreshFrequency] = mapped_column(
        String(20), nullable=False, default=RefreshFrequency.DAILY
    )
    owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    __table_args__ = (
        # 同上下游 + 字段组合唯一；表级血缘 source/target_field 同时为 NULL 时
        # 唯一约束在 PG 视为「(..., NULL) 与 (..., NULL) 不冲突」（SQL 标准语义）。
        # 因此 service 层在创建时主动查重；DB 约束作为兜底，防止 race condition。
        # DB 侧是唯一索引（0020 op.create_index(unique=True)），非约束 ⇒ 同形声明。
        Index(
            "uq_data_lineage_edge",
            "source_layer",
            "source_system",
            "source_object",
            "source_field",
            "target_layer",
            "target_system",
            "target_object",
            "target_field",
            unique=True,
        ),
        Index("ix_data_lineage_source", "source_layer", "source_system", "source_object"),
        Index("ix_data_lineage_target", "target_layer", "target_system", "target_object"),
        Index("ix_data_lineage_active", "is_active"),
        CheckConstraint(
            "source_layer IN ('SOURCE_SYSTEM','ODS','DWD','DWS','ADS','KPI','AI')",
            name="ck_data_lineage_source_layer",
        ),
        CheckConstraint(
            "target_layer IN ('SOURCE_SYSTEM','ODS','DWD','DWS','ADS','KPI','AI')",
            name="ck_data_lineage_target_layer",
        ),
        CheckConstraint(
            "refresh_frequency IN ('REALTIME','HOURLY','DAILY','WEEKLY')",
            name="ck_data_lineage_refresh_frequency",
        ),
    )

    def __repr__(self) -> str:
        src = f"{self.source_layer.value}.{self.source_object}"
        if self.source_field:
            src += f".{self.source_field}"
        tgt = f"{self.target_layer.value}.{self.target_object}"
        if self.target_field:
            tgt += f".{self.target_field}"
        return f"<DataLineage id={self.id} {src} -> {tgt}>"


# =============================================================================
# Phase 3.1: Entity Mapping（跨系统编码映射）
# =============================================================================


class EntityMapping(Base, TimestampMixin):
    """跨系统编码映射表。

    一行 = 一个企业实体（SUPPLIER/MATERIAL/PO/GR/IQC/NCR）在某个源系统
    （ERP/SRM/QMS/MDM/PLM）中的原始编码到企业统一代理键 / 统一编码的映射。

    企业侧标识：
      enterprise_key   — 企业统一代理键（BIGINT，MDM 主数据）
      enterprise_code  — 企业统一编码（可读，如 SUP000001）
    源系统侧标识：
      source_key       — 源系统原始 key（如 ERP 的 V000001）
      source_code      — 源系统原始编码
      match_rule       — 匹配规则（MDM_MASTER/BUSINESS_KEY/MAPPING）

    effective_date / expiry_date 描述映射有效期；expiry_date 为空表示长期有效。
    同一 (entity_type, enterprise_key, source_system) 只允许一条映射：
    由唯一约束 uq_entity_mapping_entity_source 保护，service 层抛 ValidationError。
    """

    __tablename__ = "entity_mapping"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    # 0164：**去掉外键** —— 关联目标不只有业务对象码，还包括知识对象
    # （ONTOLOGY_CLASS / ONTOLOGY_METRIC / ONTOLOGY_PROPERTY）。
    # 合法性由应用层校验（schemas._validateRelationEntityType）。
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    enterprise_key: Mapped[int] = mapped_column(BigInteger, nullable=False)
    enterprise_code: Mapped[str] = mapped_column(String(100), nullable=False)
    source_system: Mapped[SourceSystem] = mapped_column(String(20), nullable=False)
    source_key: Mapped[str] = mapped_column(String(100), nullable=False)
    source_code: Mapped[str] = mapped_column(String(100), nullable=False)
    match_rule: Mapped[MatchRule] = mapped_column(
        String(20), nullable=False, default=MatchRule.MAPPING
    )
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # 治理字段（Phase 4.5 扩展：3 张表 owner-based ACL）
    owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Phase 6.x：业务名（供应商 supplier_name / 物料 description_1-3 拼接），仅供展示
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    __table_args__ = (
        # 同一实体 + 同一源系统只允许一条映射；三列均非空，DB 约束即完整兜底。
        # DB 侧是唯一索引（0021 op.create_index(unique=True)），非约束 ⇒ 同形声明。
        Index(
            "uq_entity_mapping_entity_source",
            "entity_type",
            "enterprise_key",
            "source_system",
            unique=True,
        ),
        Index("ix_entity_mapping_enterprise_key", "enterprise_key"),
        Index("ix_entity_mapping_source", "entity_type", "source_system", "source_key"),
        Index("ix_entity_mapping_owner", "owner"),
        Index("ix_entity_mapping_enterprise_code", "entity_type", "enterprise_code"),
        Index(
            "ix_entity_mapping_source_code",
            "entity_type",
            "source_system",
            "source_code",
        ),
        # 0086 迁移用裸 SQL 建：GIN + gin_trgm_ops + 仅 SUPPLIER 的 partial 索引。
        Index(
            "idx_entity_mapping_supplier_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
            postgresql_where=sa_text("entity_type = 'SUPPLIER'"),
        ),
        CheckConstraint(
            "entity_type IN ('SUPPLIER','MATERIAL','PO','GR','IQC','NCR')",
            name="ck_entity_mapping_entity_type",
        ),
        CheckConstraint(
            "source_system IN ('ERP','SRM','QMS','MDM','PLM')",
            name="ck_entity_mapping_source_system",
        ),
        CheckConstraint(
            "match_rule IN ('MDM_MASTER','BUSINESS_KEY','MAPPING')",
            name="ck_entity_mapping_match_rule",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<EntityMapping id={self.id} "
            f"{self.entity_type} key={self.enterprise_key} "
            f"via {self.source_system.value}/{self.source_key}>"
        )


class AuditLog(Base):
    """通用审计日志（Phase 4.5，遗留 #68）。

    一行 = 一个实体的一次变更。不可变（仅 INSERT，不 UPDATE / DELETE），
    由 service 层纪律保证；DB 无 trigger 拦截「UPDATE/DELETE by app」，
    因为应用层从不发出这类 SQL。

    action ∈ {'CREATE', 'UPDATE', 'DELETE', 'RESTORE', 'REUSE'}：
        CREATE：after_json 必有，before_json 为空
        UPDATE：before_json + after_json 双端
        REUSE：内容寻址复用既有行（**没有新建**），after_json 记复用事实
    entity_type / entity_id 用 VARCHAR(50)/BIGINT 而非 FK 关联，保留
    对任意实体类型（kpi_catalog / ontology_class / data_quality_rule /
    entity_mapping ...）的扩展性。

    entity_id 与 entity_id_str 二选一：业务 PK 是 int → entity_id；是 UUID
    → entity_id_str（如 research_checkpoint.id）。两列并存由应用层按
    entity_type 路由。entity_id 自 0117 起允许 NULL，仅 UUID 实体不填。

    actor / actor_departments 来自 CurrentUser：actor=userId（X-User-Id），
    actor_departments=',' 拼接的部门（X-User-Departments），便于审计查询
    「哪个部门改了什么」。
    """

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    entity_id_str: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    actor: Mapped[str] = mapped_column(String(100), nullable=False)
    actor_departments: Mapped[str | None] = mapped_column(String(500), nullable=True)
    before_json: Mapped[dict[str, Any] | None] = mapped_column(
        postgresql.JSONB, nullable=True
    )
    after_json: Mapped[dict[str, Any] | None] = mapped_column(
        postgresql.JSONB, nullable=True
    )
    # 不复用 TimestampMixin（它包含 created_time/updated_time，
    # 本表无 updated_time，且语义是「事件发生时间」更直白）
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    # Outbox 幂等键（feat-audit-outbox）：worker 写入时填 outbox 行 id，
    # 唯一 partial index 兜底「同一 outbox 行至多一条 audit_log」。
    # 直接 record() 的旧路径（业务同事务）不填，保持 NULL。
    outbox_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    __table_args__ = (
        CheckConstraint(
            # 'RESTORE' 是 DB 上的既有取值（ORM 漏写 ⇒ 表达式与 DB 不一致，
            # 且 alembic 不比较 CHECK 表达式 ⇒ 只会静默漂移）。
            # P5 的 7 个动作（迁移 0152 同步放宽 DB 侧）：
            # APPROVE / REJECT / COMPENSATE / WORKFLOW_SUBMIT /
            # WORKFLOW_APPROVAL_REQUESTED / WORKFLOW_TIMEOUT / WORKFLOW_CANCEL。
            "action IN ('CREATE','UPDATE','DELETE','RESTORE','REUSE',"
            "'auth.login','auth.login_failed','auth.logout',"
            "'auth.password_changed','user.password_reset',"
            "'APPROVE','REJECT','COMPENSATE','WORKFLOW_SUBMIT',"
            "'WORKFLOW_APPROVAL_REQUESTED','WORKFLOW_TIMEOUT',"
            "'WORKFLOW_CANCEL','SESSION_ACCESS')",
            name="ck_audit_log_action",
        ),
        # DB 实际是 (entity_type, entity_id, created_at DESC) / (actor, created_at DESC)
        # （0024 用 sa.text(...) 建）；普通列声明会被 alembic 判成 changed index。
        Index(
            "ix_audit_log_entity",
            "entity_type",
            "entity_id",
            sa_text("created_at DESC"),
        ),
        Index("ix_audit_log_actor", "actor", sa_text("created_at DESC")),
        Index(
            "ix_audit_log_outbox",
            "outbox_id",
            unique=True,
            postgresql_where=sa_text("outbox_id IS NOT NULL"),
        ),
        Index("idx_audit_log_actor", "actor"),
        Index("idx_audit_log_created_at", "created_at"),
    )

    def __repr__(self) -> str:
        return (
            f"<AuditLog id={self.id} {self.action} "
            f"{self.entity_type}/{self.entity_id} by {self.actor}>"
        )


class KpiCatalogHistory(Base):
    """KPI Catalog 变更历史（Phase 4.5，遗留 #68）。

    一行 = KPI 在某个 revision 的完整快照。revision 与 kpi_catalog.revision_count
    对齐：service.updateKpi 在 PUT 成功后 +1 revision_count，并写入本表 snapshot
    （包含新 revision_count）。kpi_id FK ON DELETE SET NULL：删除 KPI 时历史保留，
    仅 kpi_id 置 NULL；不让「删除」级联清空历史。

    不可变（仅 INSERT），与 audit_log 一致。
    """

    __tablename__ = "kpi_catalog_history"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    kpi_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("kpi_catalog.id", ondelete="SET NULL"),
        nullable=True,
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        postgresql.JSONB, nullable=False
    )
    changed_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    __table_args__ = (
        # DB 实际是 (kpi_id, revision DESC)（0024）；普通列声明会被 alembic
        # 判成 changed index ⇒ 提议 drop+create。
        Index(
            "ix_kpi_history_kpi_revision",
            "kpi_id",
            sa_text("revision DESC"),
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<KpiCatalogHistory id={self.id} kpi_id={self.kpi_id} "
            f"revision={self.revision} by {self.changed_by}>"
        )


# ---------------------------------------------------------------------------
# Phase 5.1: Document Catalog
# ---------------------------------------------------------------------------


class DocumentCatalog(Base, TimestampMixin):
    """文档目录表（Phase 5.1）。

    存储文档元数据：合同/8D报告/审核报告/规格书/SOP 等。
    document_id 业务唯一；security_level 控制向量检索权限（L1/L2/L3）。
    storage_url 指向文件存储地址（本地路径或 S3/OSS URL）。
    content_hash 用于完整性校验（MD5/SHA-256）。
    """

    __tablename__ = "document_catalog"
    __table_args__ = (
        # 0061 迁移建的是 CREATE UNIQUE INDEX（非唯一约束），故用 Index(unique=True)
        # 而非 UniqueConstraint —— 保持 ORM 与迁移生成的 DDL 形状一致。
        Index("uq_document_catalog_content_hash", "content_hash", unique=True),
        Index("ix_document_catalog_entity", "document_id"),
        Index("ix_document_catalog_security", "security_level"),
        Index("ix_document_catalog_type", "document_type"),
        CheckConstraint(
            "security_level IN ('L1','L2','L3')",
            name="ck_document_security_level",
        ),
        CheckConstraint(
            "status IN ('ACTIVE','EXPIRED','ARCHIVED')",
            name="ck_document_status",
        ),
        # 0163：预览类别（TEXT/MARKDOWN/HTML/PDF/OFFICE/IMAGE）——
        # 落库而非每次推断：推断规则会变，落库后已入库文档的呈现不变。
        CheckConstraint(
            "preview_kind IS NULL OR preview_kind IN "
            "('TEXT','MARKDOWN','HTML','PDF','OFFICE','IMAGE')",
            name="ck_document_preview_kind",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    document_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # str 而非枚举注解：字典运行时新增的类型（枚举没有）也要能读，
    # 枚举注解会在读取时做枚举转换抛 ValueError（整页 500）。
    document_type: Mapped[str] = mapped_column(String(30), nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False, default="v1.0")
    status: Mapped[DocumentStatus] = mapped_column(String(20), nullable=False, default=DocumentStatus.ACTIVE)
    owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    security_level: Mapped[DocumentSecurityLevel] = mapped_column(
        String(10), nullable=False, default=DocumentSecurityLevel.L1
    )
    storage_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # --- 0163：原文阅览 / 向量化状态所需元数据 ---
    #: 上传时的真实 MIME（wiki 侧也要记；缺失则按扩展名推断）
    mime_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    #: 字节数（前端显示体积）
    file_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    #: 预览类别（见 services/document_preview_kinds）
    preview_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)
    #: 最近一次向量化的完成时间（NULL = 未向量化；目录页据此显示状态，
    #: 避免 N 行文档 = N 次 Milvus 查询）
    vectorized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # --- 0165：AI 上下文开关（**人工**判定，不做自动质量判罚）---
    #: False ⇒ 不参与知识检索 / LLM 注入（运营在文档中心关掉不可信的文档）
    ai_context_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=sa.true()
    )
    #: 为什么关（给下一个人看；可空）
    ai_context_note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # --- 批 1（0176）：发布指针 ---
    #: 当前已发布版本（document_version.id）；NULL = 尚未发布/无原件。
    #: catalog 的 version/storage_url/content_hash 等旧字段保留为**兼容投影**
    #: （发布时刷新），检索与列表零改动。
    published_version_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        # use_alter：document_version 与 document_catalog 互相引用（版本行 FK 回
        # catalog、catalog 指针 FK 回版本行）——不标记会让 SQLAlchemy 表排序陷入
        # 无法解析的循环（alembic 已对既有 research/wiki 环告警，勿再扩大它）。
        ForeignKey(
            "document_version.id",
            name="fk_document_catalog_published_version",
            use_alter=True,
        ),
        nullable=True,
    )
    # --- 批 3b（0190）：发布批次指针 ---
    #: 当前生效向量批次（document_index_run.id）；NULL = 尚无已验证批次（兼容
    #: 存量）。与 published_version_id 并存：版本指针管原件/元数据投影，批次
    #: 指针管 v2 检索的权威过滤（命中后按此对账，批 3b 设计 §检索切换语义）。
    #: FK **RESTRICT**：删 index_run 前必须先清本指针（deleteDocument 级联序
    #: 已补，照 published_version_id 先清先例）。
    published_index_run_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        # use_alter：document_index_run → document_version → document_catalog
        # 回指本表（catalog → index_run → version → catalog 成环）——不标记会
        # 让 SQLAlchemy 表排序陷入无法解析的循环（同 published_version_id）。
        ForeignKey(
            "document_index_run.id",
            name="fk_document_catalog_published_index_run",
            ondelete="RESTRICT",
            use_alter=True,
        ),
        nullable=True,
    )

    def __repr__(self) -> str:
        return (
            f"<DocumentCatalog id={self.id} document_id={self.document_id} "
            f"name={self.document_name} type={self.document_type}>"
        )


class DocumentEntityRelation(Base):
    """文档-实体多对多关联表（Phase 5.1）。

    一行 = 一个（文档 × 业务实体 × 关系类型）三元组。
    用于：RAG 检索时按实体权限过滤 + 「某供应商有哪些合同」类查询。
    唯一约束防止重复关联。

    **有效期窗口（0225 · ONT-04 关系有效期缺口）**
    ------------------------------------------
    ``valid_from`` / ``valid_to`` 让**关联自身**携带有效期 ⇒ 不再只能靠
    文档状态 / 生效日间接推导（口径见
    ``app/services/knowledge/relation_validity.py``，本包唯一判定入口）：

    - ``valid_from IS NULL`` ⇒ 立即生效（无起点）；
    - ``valid_to IS NULL`` ⇒ 长期有效（无终点）；
    - **两者皆空 ⇒ 恒有效** ⇒ 存量行**零改写**、读侧行为与 0225 之前逐条一致；
    - ``valid_to < now()`` ⇒ 已过期；
    - ``valid_from > now()`` ⇒ 尚未生效。
    """

    __tablename__ = "document_entity_relation"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(50), nullable=False)
    # 0164：**去掉外键** —— 关联目标不只有业务对象码，还包括知识对象
    # （ONTOLOGY_CLASS / ONTOLOGY_METRIC / ONTOLOGY_PROPERTY）。
    # 合法性由应用层校验（schemas._validateRelationEntityType）。
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    entity_key: Mapped[str] = mapped_column(String(100), nullable=False)
    relation_type: Mapped[DocEntityRelationType] = mapped_column(
        String(30), nullable=False
    )
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    # 0225：**关联自身的有效期窗口**（可空 ⇒ 存量行 = 无期限约束 = 恒有效）。
    # 判定口径唯一定义在 ``app/services/knowledge/relation_validity.py``。
    valid_from: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="关联有效期起点（NULL = 立即生效 / 无起点）",
    )
    valid_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="关联有效期终点（NULL = 长期有效 / 无终点）",
    )

    __table_args__ = (
        # 0164：补回唯一性（0030 建过、0042 重建列时丢掉了）。
        # ⚠️ **0226（V1.5 INT-02）放宽**：唯一索引降级为**普通索引** ⇒
        # 同一 (文档, 实体, 关系类型) 可以并存**多个不重叠的有效期区间**
        # （「2020-2024 有效、2024-2026 有效」需要两行才表达得了）。
        # 存量不变量由 `uq_doc_rel_unbounded` 保住：每个键**至多一条无期限关联**
        # （= 0225 之前的语义 ⇒ 存量行零改写、既有重复创建仍然 409）。
        # 区间**冲突**由写入口拒绝（应用层 + 事务级 advisory lock）。
        Index(
            "ix_doc_rel_document_entity",
            "document_id",
            "entity_type",
            "entity_key",
            "relation_type",
        ),
        Index(
            "uq_doc_rel_unbounded",
            "document_id",
            "entity_type",
            "entity_key",
            "relation_type",
            unique=True,
            postgresql_where=sa_text("valid_from IS NULL AND valid_to IS NULL"),
        ),
        Index("ix_doc_rel_entity", "entity_type", "entity_key"),
        Index("ix_doc_rel_document", "document_id"),
        CheckConstraint(
            "length(entity_key) > 0",
            name="ck_doc_rel_entity_key_nonempty",
        ),
        # 0225：窗口自洽（起点不晚于终点）。两列皆空 / 单边为空都合法
        # （= 无起点 / 无终点）⇒ 只有**都给出**时才比较。
        CheckConstraint(
            "valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from",
            name="ck_doc_rel_valid_range",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<DocumentEntityRelation id={self.id} doc={self.document_id} "
            f"entity={self.entity_type}/{self.entity_key}>"
        )


class AgentDefinition(Base, TimestampMixin):
    """AI Agent 注册表（Phase 6.1）。

    存储可被 Agent Runtime 调度的所有 Agent 的元数据。
    agent_code 业务唯一（如 SUPPLIER_RISK_AGENT），用于路由识别。
    data_domains / data_layers 是 JSONB 数组，描述 Agent 关注的业务域
    （如 ["PROCUREMENT"]）与数据层（如 ["FEATURE", "DWS"]）。

    status 治理：active 运行时可用；deprecated 仅供历史溯源。
    """

    __tablename__ = "agent_definition"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    agent_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    agent_name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    trigger_type: Mapped[AgentTriggerType] = mapped_column(
        String(30), nullable=False, default=AgentTriggerType.USER_QUESTION
    )
    response_latency: Mapped[AgentResponseLatency] = mapped_column(
        String(30), nullable=False, default=AgentResponseLatency.REALTIME
    )
    data_domains: Mapped[list[str]] = mapped_column(
        postgresql.JSONB, nullable=False, default=list
    )
    data_layers: Mapped[list[str]] = mapped_column(
        postgresql.JSONB, nullable=False, default=list
    )
    status: Mapped[AgentStatus] = mapped_column(
        String(20), nullable=False, default=AgentStatus.DRAFT
    )
    owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    version: Mapped[str] = mapped_column(
        String(32), nullable=False, default="v1.0"
    )
    tool_name: Mapped[str | None] = mapped_column(
        String(64), nullable=True,
        doc="绑定的工具名；None = 未绑定（不可运行）",
    )
    tool_name_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
        doc="tool_name 上次更新时间（用于审计）",
    )

    policies: Mapped[list["AgentAccessPolicy"]] = relationship(
        back_populates="agent",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __table_args__ = (
        Index("ix_agent_definition_owner", "owner"),
        Index("ix_agent_definition_status", "status"),
        CheckConstraint(
            "status IN ('active','draft','deprecated')",
            name="ck_agent_status",
        ),
        CheckConstraint(
            "response_latency IN ('realtime','batch')",
            name="ck_agent_response_latency",
        ),
        CheckConstraint(
            "trigger_type IN ('user_question','scheduled','event')",
            name="ck_agent_trigger_type",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<AgentDefinition id={self.id} code={self.agent_code} "
            f"status={self.status}>"
        )


class AgentAccessPolicy(Base):
    """Agent 数据访问策略表（Phase 6.1）。

    一行 = 一个（Agent × 数据对象 × 数据层）的访问权限。
    data_object（如 SUPPLIER / PURCHASE_ORDER / MATERIAL）；data_layer
    可空（None = 跨层通用策略）。

    唯一约束：同一 Agent 对同一 (data_object, data_layer) 至多一条策略。
    与 AgentDefinition 一对多；删除 Agent 时级联清理（FK ondelete CASCADE）。
    """

    __tablename__ = "agent_access_policy"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("agent_definition.id", ondelete="CASCADE"),
        nullable=False,
    )
    data_object: Mapped[str] = mapped_column(String(128), nullable=False)
    permission: Mapped[AgentPermission] = mapped_column(
        String(30), nullable=False, default=AgentPermission.READ
    )
    data_layer: Mapped[str | None] = mapped_column(String(32), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    agent: Mapped[AgentDefinition] = relationship(back_populates="policies")

    __table_args__ = (
        UniqueConstraint(
            "agent_id", "data_object", "data_layer",
            name="uq_agent_policy_object_layer",
        ),
        Index("ix_agent_policy_agent", "agent_id"),
        Index("ix_agent_policy_object", "data_object", "data_layer"),
        CheckConstraint(
            "permission IN ('read','masked_read','forbidden','forbidden_write')",
            name="ck_agent_permission",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<AgentAccessPolicy id={self.id} agent_id={self.agent_id} "
            f"object={self.data_object} layer={self.data_layer} "
            f"permission={self.permission}>"
        )


class AgentSchedule(Base, TimestampMixin):
    """Agent 定时调度（Phase 7 G5 feat-agent-scheduler）。

    一行 = 一个 cron 调度：到点由独立 worker 进程（app.workers.agent_scheduler_worker）
    触发 AgentRuntimeService.run。PG 表即事实源（next_run_at 落库，worker 轮询到期行）。

    cron_expression：5 位（分 时 日 月 周）或 6 位（含秒）标准 cron。
    params：JSONB，params.input 为传给 Agent 的自然语言输入。
    next_run_at：worker claim 时条件 UPDATE 前移（防并发双跑）；到点即 last_run_at 置当前。

    与 AgentDefinition 一对多；删除 Agent 时级联清理（FK ondelete CASCADE）。
    """

    __tablename__ = "agent_schedule"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    agent_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("agent_definition.id", ondelete="CASCADE"),
        nullable=False,
    )
    cron_expression: Mapped[str] = mapped_column(String(64), nullable=False)
    params: Mapped[dict] = mapped_column(
        postgresql.JSONB, nullable=False, default=dict
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=sa.text("true")
    )
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    next_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: **执行身份**（数据表权限分支 0202）：定时作业以该用户身份执行 ⇒
    #: 表级 ACL（L1）与数据源可见性（L0）对定时任务同样生效。
    #: NULL = 没有可还原的身份 ⇒ 调度器**跳过**该次执行并告警
    #: （不放行：system 作用域会跳过 L0+L1 全部守卫）。
    #: 用户被删 ⇒ ON DELETE SET NULL ⇒ 同样落到「跳过」。
    user_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        Index("ix_agent_schedule_next_run", "is_active", "next_run_at"),
        Index("ix_agent_schedule_agent", "agent_id"),
    )

    def __repr__(self) -> str:
        return (
            f"<AgentSchedule id={self.id} agent_id={self.agent_id} "
            f"cron={self.cron_expression} active={self.is_active}>"
        )


class AgentRunLog(Base):
    """Agent 定时调度执行记录（Phase 7 G5）。

    每次 schedule 触发写一行：结果（answer/error）+ Token 计量（tokens_used/cost）
    + 归属（actor=scheduler:{schedule_id}）。满足「运行结果与 token 消耗写入 DB」。

    不复用 TimestampMixin：语义是「事件发生时间」更直白（started_at/finished_at），
    与 SessionTokenUsage 的 created_time 风格一致。删除 schedule 保留历史
    （FK ondelete SET NULL → schedule_id 可空）。
    """

    __tablename__ = "agent_run_log"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    schedule_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey("agent_schedule.id", ondelete="SET NULL"),
        nullable=True,
    )
    agent_code: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # success / error
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    tokens_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost: Mapped[Decimal] = mapped_column(
        Numeric(14, 6), nullable=False, default=Decimal("0")
    )
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
    finished_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    __table_args__ = (
        Index("ix_agent_run_log_schedule", "schedule_id"),
        Index("ix_agent_run_log_agent", "agent_code", "started_at"),
        CheckConstraint(
            "status IN ('success','error')",
            name="ck_agent_run_log_status",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<AgentRunLog id={self.id} schedule={self.schedule_id} "
            f"agent={self.agent_code} status={self.status}>"
        )


class AgentToolConfig(Base):
    """Agent工具配置表（feat-agent-tool-config-db, 2026-09-03）。

    元数据 SSOT：业务人员通过 /admin/tools UI CRUD；handler 引擎在代码。
    name 与 AgentDefinition.tool_name 形成 FK-by-name 引用，**不可改**。
    handler_kind 用 CHECK 约束兜底（service 层校验之外）。
    """

    __tablename__ = "agent_tool_config"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False,
        doc="工具名（小写+下划线；与 AgentDefinition.tool_name 对齐；创建后不可改）")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_object: Mapped[str] = mapped_column(String(128), nullable=False,
        doc="ACL 主体；写入时 _normalizeDataObject trim+upper")
    data_layers: Mapped[list] = mapped_column(postgresql.JSONB, nullable=False, default=list)
    input_schema: Mapped[dict] = mapped_column(postgresql.JSONB, nullable=False, default=dict,
        doc="JSON Schema（v1 仅展示；未来 LLM function-calling 复用）")
    handler_kind: Mapped[str] = mapped_column(String(30), nullable=False,
        doc="枚举: BUILTIN | NL2SQL（CHECK 约束兜底）")
    handler_ref: Mapped[str] = mapped_column(String(64), nullable=False,
        doc="按 handler_kind 白名单校验")
    arg_extractor_kind: Mapped[str] = mapped_column(String(64), nullable=False, default="supplier_key")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=sa.text("true"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1,
        doc="乐观锁；每次 UPDATE +1")
    created_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "handler_kind IN ('BUILTIN','NL2SQL')",
            name="ck_agent_tool_config_handler_kind",
        ),
        Index("ix_agent_tool_config_enabled", "enabled"),
        Index("ix_agent_tool_config_data_object", "data_object"),
    )

    def __repr__(self) -> str:
        return f"<AgentToolConfig id={self.id} name={self.name} handler_kind={self.handler_kind}>"


# =============================================================================
# Phase 5.4: Feature Rule Config
# =============================================================================


class FeatureRule(Base, TimestampMixin):
    """Feature 规则元数据（spec §5.1）。

    一行 = 一个 Feature 的启用规则头档，关联 data_object / data_layer /
    target_level 构成唯一作用域 + code。
    thresholds 关联多条阈值档（1:N），FK ON DELETE CASCADE。
    """

    __tablename__ = "feature_rule"
    __table_args__ = (
        UniqueConstraint(
            "data_object", "data_layer", "target_level", "code",
            name="uq_feature_rule_scope_code",
        ),
        Index(
            "ix_feature_rule_scope_enabled",
            "data_object", "data_layer", "target_level", "enabled",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    data_object: Mapped[str] = mapped_column(String(64), nullable=False)
    data_layer: Mapped[str] = mapped_column(String(16), nullable=False)
    target_level: Mapped[str] = mapped_column(String(16), nullable=False)
    feature_name: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=sa_text("true")
    )
    priority: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100, server_default=sa_text("100")
    )
    policy_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=sa_text("1")
    )
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=sa_text("now()")
    )
    updated_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    thresholds: Mapped[list["FeatureRuleThreshold"]] = relationship(
        back_populates="rule",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return (
            f"<FeatureRule id={self.id} code={self.code} "
            f"feature={self.feature_name} enabled={self.enabled}>"
        )


class FeatureRuleThreshold(Base):
    """单条阈值档位（spec §5.2）。

    一行 = (rule_id, severity) 组合的一条阈值规则，描述单个 severity
    档位的运算符 + 阈值 + 单位。severity 用字符串而非 Severity 枚举（灵活
    扩展新档位不需改 schema）。
    """

    __tablename__ = "feature_rule_threshold"
    __table_args__ = (
        UniqueConstraint(
            "rule_id", "severity",
            name="uq_feature_rule_threshold_rule_severity",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    rule_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey("feature_rule.id", ondelete="CASCADE"),
        nullable=False,
    )
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    operator: Mapped[str] = mapped_column(String(16), nullable=False)
    threshold_value: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    threshold_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=sa_text("1")
    )

    rule: Mapped["FeatureRule"] = relationship(back_populates="thresholds")

    def __repr__(self) -> str:
        return (
            f"<FeatureRuleThreshold id={self.id} rule_id={self.rule_id} "
            f"severity={self.severity} op={self.operator} val={self.threshold_value}>"
        )


# =============================================================================
# Phase 7c: In-App Messages (feat-dq-evaluation-report)
# =============================================================================


class InAppMessage(Base):
    """站内消息收件箱。

    一行 = 一条发给某 user_id 的通知。scheduler 跑出报告后给收件人发
    「报告已生成」提醒；前端 MessageBell 30s 轮询 unread-count + 列表。

    recipient 与 user.user_id 对齐；按 user 隔离读取，跨用户不可见。
    created_at 客户端默认 UTC now()（service 层显式传）；read_at 非空 = 已读。
    """

    __tablename__ = "in_app_message"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    recipient: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    link_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False,
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    __table_args__ = (
        Index("ix_in_app_message_recipient", "recipient"),
        Index(
            "ix_in_app_message_unread",
            "recipient", "read_at",
            postgresql_where=sa_text("read_at IS NULL"),
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<InAppMessage id={self.id} recipient={self.recipient!r} "
            f"title={self.title!r} read={self.read_at is not None}>"
        )


# =============================================================================
# Phase 5.4/Phase 9: 数据质量评估报告（feat-dq-evaluation-report + progress）
#
# 历史背景：alembic 0072 创建 4 张表（evaluation_report / violation_sample /
# schedule / share）；0074 扩 status CheckConstraint + 加 progress 列。ORM 类
# 一直未合入 models.py，导致 backend 容器中 evaluation_report_service /
# data_quality_violation_sample_service / 等模块从 import 阶段就失败，
# evaluation_report.router 始终未被 main.py include。本块一次性补齐 4 个类，
# 与 alembic 0072+0074 完全对齐（DDL 已固化）。
# =============================================================================


class EvaluationReport(Base, TimestampMixin):
    """数据质量评估报告主表。

    - 配置 + 快照合一：class_ids/rule_ids/time_window 为配置列；snapshot 为
      评估完成后的结构化结果（含 per-rule 命中数、KPI、维度分布等）。
    - status 6 值 CheckConstraint：DRAFT / PUBLISHED / PENDING / RUNNING /
      COMPLETED / FAILED（feat-dq-evaluation-report-progress 扩 4 值）。
    - 软删：deleted_at 非空表示已删除；列表查询过滤 deleted_at IS NULL。
    - progress：异步化阶段写入（0074 新列），存 {stage, completed, total,
      current_rule_id, current_rule_code, message, started_at, finished_at}。
    """

    __tablename__ = "evaluation_report"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # DB 列实为 jsonb（server_default '::jsonb'）；必须声明 postgresql.JSONB
    # —— 泛型 JSON 的 .contains() 退化为字符串 LIKE，PG 上直接报
    # `operator does not exist: jsonb ~~ text`（evaluation_report 过滤曾因此 500）
    class_ids: Mapped[list[Any]] = mapped_column(
        postgresql.JSONB, nullable=False, server_default=sa_text("'[]'::jsonb")
    )
    rule_ids: Mapped[list[Any]] = mapped_column(
        postgresql.JSONB, nullable=False, server_default=sa_text("'[]'::jsonb")
    )
    time_window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    time_window_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=sa_text("'PUBLISHED'")
    )
    tags: Mapped[list[Any]] = mapped_column(
        postgresql.JSONB, nullable=False, server_default=sa_text("'[]'::jsonb")
    )
    snapshot: Mapped[dict[str, Any]] = mapped_column(
        postgresql.JSONB, nullable=False, server_default=sa_text("'{}'::jsonb")
    )
    snapshot_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=sa_text("1")
    )
    owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_by: Mapped[str] = mapped_column(String(50), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    progress: Mapped[dict[str, Any] | None] = mapped_column(
        postgresql.JSONB, nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT','PUBLISHED','PENDING','RUNNING','COMPLETED','FAILED')",
            name="ck_evaluation_report_status",
        ),
        Index("ix_evaluation_report_class_gin", "class_ids", postgresql_using="gin"),
        Index("ix_evaluation_report_rule_gin", "rule_ids", postgresql_using="gin"),
        Index("ix_evaluation_report_created_by", "created_by"),
        Index(
            "ix_evaluation_report_status_running",
            "status",
            postgresql_where=sa_text("status = 'RUNNING'"),
        ),
        Index("ix_evaluation_report_window", "time_window_end"),
    )

    def __repr__(self) -> str:
        return (
            f"<EvaluationReport id={self.id} name={self.name!r} "
            f"status={self.status!r}>"
        )


class DataQualityViolationSample(Base):
    """评估违规样本（feat-dq-evaluation-report，Phase 4）。

    - 一份报告的每条规则最多落 1 行（按 report_id + rule_id 逻辑去重）；样本
      内容存 sample_pk_values（list[{pk: ...}]）。
    - sampling_error 非空时表示采样失败，前端在违规样本表显式提示「采样失败: ...」。
    - FK ON DELETE CASCADE：报告硬删时样本自动清。
    """

    __tablename__ = "data_quality_violation_sample"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("evaluation_report.id", ondelete="CASCADE"), nullable=False
    )
    rule_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    datasource_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    target_table: Mapped[str] = mapped_column(String(100), nullable=False)
    target_column: Mapped[str | None] = mapped_column(String(100), nullable=True)
    total_violations: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False)
    # 0141：DB 列类型由 jsonb 改为 json ⇒ 默认值也必须写成 '[]'::json，
    # 否则 PG 报 "default for column cannot be cast automatically to type json"。
    sample_pk_values: Mapped[list[Any]] = mapped_column(
        JSON, nullable=False, server_default=sa_text("'[]'::json")
    )
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    sampling_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_dq_violation_sample_report_rule", "report_id", "rule_id"),
        Index("ix_dq_violation_sample_table", "target_table"),
    )

    def __repr__(self) -> str:
        return (
            f"<DataQualityViolationSample id={self.id} report_id={self.report_id} "
            f"rule_id={self.rule_id} samples={self.sample_size}>"
        )


class EvaluationReportSchedule(Base, TimestampMixin):
    """评估报告定时生成配置（feat-dq-evaluation-report Phase 6）。

    - cron_expression：标准 5 字段 cron（"分 时 日 月 周"），由 scheduler worker
      定期扫描 next_run_at <= now() 的行触发。
    - time_window_type CheckConstraint：LAST_7D / LAST_30D / LAST_RUN 三选一，
      决定单次生成报告时 time_window_start/end 的取法。
    - last_report_id FK ON DELETE SET NULL：报告删除不影响 schedule 配置。
    - 部分索引 ix_evaluation_report_schedule_due：WHERE enabled=true 用于
      worker 轮询扫描，避免扫描已禁用行。
    """

    __tablename__ = "evaluation_report_schedule"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    cron_expression: Mapped[str] = mapped_column(String(100), nullable=False)
    # DB 列实为 jsonb（server_default '::jsonb'）；必须声明 postgresql.JSONB
    # —— 泛型 JSON 的 .contains() 退化为字符串 LIKE，PG 上直接报
    # `operator does not exist: jsonb ~~ text`（evaluation_report 过滤曾因此 500）
    class_ids: Mapped[list[Any]] = mapped_column(
        postgresql.JSONB, nullable=False, server_default=sa_text("'[]'::jsonb")
    )
    rule_ids: Mapped[list[Any]] = mapped_column(
        postgresql.JSONB, nullable=False, server_default=sa_text("'[]'::jsonb")
    )
    time_window_type: Mapped[str] = mapped_column(String(32), nullable=False)
    recipients: Mapped[list[Any]] = mapped_column(
        postgresql.JSONB, nullable=False, server_default=sa_text("'[]'::jsonb")
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sa_text("true")
    )
    next_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_report_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey("evaluation_report.id", ondelete="SET NULL"),
        nullable=True,
    )
    owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_by: Mapped[str] = mapped_column(String(50), nullable=False)

    __table_args__ = (
        CheckConstraint(
            # IN 列表从 ReportTimeWindowType 枚举派生，避免加第四个值时漏改 schema / ORM / scheduler / models 四处。
            (
                "time_window_type IN ("
                + ",".join(f"'{t.value}'" for t in ReportTimeWindowType)
                + ")"
            ),
            name="ck_evaluation_report_schedule_window",
        ),
        Index(
            "ix_evaluation_report_schedule_due",
            "next_run_at",
            postgresql_where=sa_text("enabled = true"),
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<EvaluationReportSchedule id={self.id} name={self.name!r} "
            f"enabled={self.enabled}>"
        )


class EvaluationReportShare(Base):
    """评估报告分享链接 token 表（feat-dq-evaluation-report Phase 5）。

    - share_token：UUID 唯一，由 /reports/{id}/shares POST 生成，附在 URL 中
      给非登录用户访问（公开分享页 DataQualityReportPublicSharePage）。
    - expires_at：链接过期时间，过期后查询直接 404。
    - access_count：访问计数（每次公开分享页渲染 +1）。
    - FK ON DELETE CASCADE：报告硬删时分享 token 自动失效。
    """

    __tablename__ = "evaluation_report_share"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("evaluation_report.id", ondelete="CASCADE"), nullable=False
    )
    share_token: Mapped[str] = mapped_column(
        postgresql.UUID(as_uuid=False), nullable=False, unique=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    access_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=sa_text("0")
    )
    created_by: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    __table_args__ = (
        Index("ix_evaluation_report_share_expires", "expires_at"),
        UniqueConstraint("share_token", name="uq_evaluation_report_share_token"),
    )

    def __repr__(self) -> str:
        return (
            f"<EvaluationReportShare id={self.id} report_id={self.report_id} "
            f"token={self.share_token!r}>"
        )


# =============================================================================
# M0 Unified ID（v3.1 架构升级，alembic 0097）
# =============================================================================


class IdMapping(Base):
    """统一 ID 映射中枢（v3.1 M0-P0.1）。

    一行 = 一个业务对象在三个存储引擎中的 ID 映射：
      unified_id：主键，格式 "obj:{business_object}:{external_id}"
      PG / Neo4j / Milvus 三列存储各引擎中的真实 ID（M0-P0.2/P0.3 逐步填充）

    唯一约束：(business_object, external_id)
    """

    __tablename__ = "id_mapping"

    unified_id: Mapped[str] = mapped_column(
        String(128), primary_key=True,
    )
    business_object: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    # PG 侧
    pg_table: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pg_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Neo4j 侧
    neo4j_node_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Milvus 侧
    milvus_collection: Mapped[str | None] = mapped_column(String(64), nullable=True)
    milvus_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # 时间戳
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow,
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow,
    )

    __table_args__ = (
        # DB 侧是**唯一索引**（0097 用 op.create_index(unique=True) 建），不是约束；
        # ORM 侧必须同形声明为 Index(unique=True)。声明成 UniqueConstraint 会让
        # alembic 提议 DROP INDEX + ADD CONSTRAINT，而 0097 的 downgrade 已有
        # op.drop_index(<同名>) ⇒ 回滚会报 index does not exist（§11.4 陷阱 1）。
        Index(
            "uq_id_mapping_bo_ext",
            "business_object", "external_id",
            unique=True,
        ),
        Index("ix_id_mapping_bo", "business_object"),
        Index("ix_id_mapping_pg_table", "pg_table"),
    )

    def __repr__(self) -> str:
        return f"<IdMapping unified_id={self.unified_id}>"


# Re-export Wiki 覆盖度表（0059 = M7 机制 6：class→域映射 + 覆盖度矩阵）。
# 与 wiki_learning_models 分文件同理由：覆盖度是**派生快照**，生命周期与
# 知识本体/管线表都不同（可整体重算、可清空重建）。
from app.domain.wiki_coverage_models import (  # noqa: E402,F401
    ClassDomainMapping,
    CoverageCell,
)

# Re-export Wiki 学习管线表（0054 = M2 导入/计量，0055 = M3 反馈事件流，
# 0057 = M5 机制 3/4 的冲突与结构化建议，0058 = M6 机制 5 的结构化产物）。
from app.domain.wiki_learning_models import (  # noqa: E402,F401
    KnowledgeConflict,
    LearningFeedback,
    ProcessWorkflow,
    StructureSuggestion,
    WikiImportTask,
    WikiRuleExecutable,
    WikiTokenUsage,
)

# Re-export P3 批量编译器台账表（0063）。
from app.domain.wiki_compile_models import (  # noqa: E402,F401
    WikiCompileItem,
    WikiCompileTask,
)

# ---------------------------------------------------------------------------
# L3 ACL 白名单（Task 4.1：audit-fx-4.1）
# L3 机密文档的访问控制白名单：user_id + resource_pattern 模糊匹配。
# granted_by / granted_at 记录授权人 & 时间（不可变日志）。
# ---------------------------------------------------------------------------


class L3Acl(Base):
    """L3 机密文档访问控制白名单。

    L3 机密文档的访问规则：
    - user 在 l3_acl 表中（user_id + resource_pattern 匹配）OR
    - user 角色含 compliance_officer

    resource_pattern 支持 SQL LIKE 模糊匹配（如 ``dataset:*``）。
    """

    __tablename__ = "l3_acl"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    resource_pattern: Mapped[str] = mapped_column(String(255))  # 模糊匹配
    granted_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # DB 是 timestamptz NOT NULL（0122 建表）；Mapped[datetime] 默认推导为无时区
    # DateTime ⇒ alembic 报 type change。显式声明 timezone=True 对齐 DB（零 DDL），
    # NOT NULL 由 0141 迁移补上（表在生产同构库上 0 行）。
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )

    # 注：`user_id` 上的 `mapped_column(index=True)` 已经生成同名索引
    # `ix_l3_acl_user_id`；这里不再重复声明 `Index("ix_l3_acl_user_id", "user_id")`
    # —— 重复声明会让 create_all 发出两条同名 CREATE INDEX（PG 直接报错）。


# Re-export Wiki 知识管理 4 表（0053 migration，Phase 8 M1）。同样为了让
# Schema drift 校验与 alembic autogenerate 看到这些表；wiki 模型独立成文件
# 是为了避免本文件继续膨胀（已 1700+ 行）。
from app.domain.wiki_models import (  # noqa: E402,F401
    Evidence,
    KnowledgeClaim,
    KnowledgeRelation,
    WikiPage,
)

# Re-export MenuConfig so Alembic autogenerate picks it up.
from app.models.menu_config import MenuConfig  # noqa: E402,F401

# Re-export RBAC identity models so Alembic autogenerate picks them up.
from app.models.rbac import (  # noqa: E402,F401
    ADMIN_ROLE_CODE,
    GRANT_SUBJECT_TYPES,
    Organization,
    PermissionGrant,
    Role,
    User,
    UserOrganization,
    UserRole,
)

# Re-export SystemConfig 运行时 KV 表（0052 migration）。ORM 模型主要给
# Schema drift 校验（main.py lifespan）和 alembic autogenerate 用，service 层
# 仍走 text() 直查以保持零业务耦合 + 失败安全。
from app.models.system_config import SystemConfig  # noqa: E402,F401

# OPS-02（V1.5.1 D 线）：服务健康采样 + 告警周期两张表（0229 迁移）。
# ORM 模型主要给 Schema drift 校验与 alembic autogenerate 用；service 层
# 走 text() 直查，保持零业务耦合 + 失败安全。
from app.models.service_health import (  # noqa: E402,F401
    ServiceHealthAlertEpisode,
    ServiceHealthProbeSample,
)


# =============================================================================
# feat-wiki-ontology-link：wiki ↔ ontology 链接 + NL2SQL 规则注入埋点
# =============================================================================


class WikiOntologyLink(Base):
    """Wiki 知识条目 ↔ 本体类/属性的多对多链接（feat-wiki-ontology-link，Task 1）。

    一行 = "某个 wiki 页面（或 page 下某 chunk）说明某个 ontology class/property/metric"。

    关键约束：
    - ``revoked_time IS NULL`` 视为活动关系；撤销（软删）后再插相同 key 走
      partial unique + 撤销复活，必须重建一行而不是原地 UPDATE（保持活动历史
      可追溯）。
    - ``chunk_id`` 可空：NULL = page 级语义；非空 = chunk 级定位。
    - ``ontology_type`` 由 ``chk_link_type`` CHECK 约束为 'class'/'property'/'metric' 三选一
      （迁移 0106 放开；与 ``OntologyMetric`` 对应）；仍与 ontology_class.id /
      ontology_property.id / ontology_metric.id 没有 FK（本体类属性可任意修改
      / 重命名，硬 FK 会拖累回滚）。Service 层在写入时校验目标存在。

    表与索引设计严格对齐 alembic migration 0091。三 partial 索引都
    ``WHERE revoked_time IS NULL``，撤销记录不占主键空间、不参与去重。
    """

    __tablename__ = "wiki_ontology_link"
    __table_args__ = (
        Index(
            "ix_wol_ontology",
            "ontology_type",
            "ontology_id",
            postgresql_where=sa_text("revoked_time IS NULL"),
        ),
        Index(
            "ix_wol_page",
            "page_id",
            postgresql_where=sa_text("revoked_time IS NULL"),
        ),
        Index(
            "uq_wol_active",
            "page_id",
            sa_text("COALESCE(chunk_id, '')"),
            "ontology_type",
            "ontology_id",
            unique=True,
            postgresql_where=sa_text("revoked_time IS NULL"),
        ),
        CheckConstraint(
            "ontology_type IN ('class','property','metric')",
            name="chk_link_type",
        ),
        CheckConstraint(
            "weight >= 0 AND weight <= 1",
            name="chk_link_weight",
        ),
        CheckConstraint(
            "chunk_id IS NULL OR length(chunk_id) <= 64",
            name="chk_link_granularity",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    page_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("wiki_page.page_id", ondelete="CASCADE"),
        nullable=False,
    )
    chunk_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ontology_type: Mapped[str] = mapped_column(String(16), nullable=False)
    ontology_id: Mapped[int] = mapped_column(BigIntPk, nullable=False)
    weight: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, default=Decimal("1.00")
    )
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_by: Mapped[int] = mapped_column(BigIntPk, nullable=False)
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    revoked_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    def __repr__(self) -> str:
        return (
            f"<WikiOntologyLink page={self.page_id} chunk={self.chunk_id} "
            f"{self.ontology_type}#id={self.ontology_id} weight={self.weight}>"
        )


class Nl2sqlWikiTrace(Base):
    """NL2SQL 调用注入 wiki ontology 规则的埋点行（feat-wiki-ontology-link，Task 1）。

    一行 = 一次 NL2SQL 生成中某条 ontology 业务规则被注入 prompt 的事实。

    设计意图：
    - 无 FK 指向 wiki_page/ontology_*：trace 是 snapshot，源被删后仍要留账供
      归因分析。Service 层在写入时校验目标存在，但不强制 DB 级 FK（已在 review
      中记下：本体表删除需走软删路径，不会物理删除）。
    - ``(session_id, created_at)`` 复合索引供会话回放 + 窗口聚合（最近 N 天）。
    - ``created_at`` 不走 TimestampMixin：trace 是只写一行的事实记录，没有
      updated_time 语义（一旦写入不再修改）。

    表与索引严格对齐 alembic migration 0091。
    """

    __tablename__ = "nl2sql_wiki_trace"
    __table_args__ = (
        Index("ix_nlwt_session", "session_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    ontology_type: Mapped[str] = mapped_column(String(16), nullable=False)
    ontology_id: Mapped[int] = mapped_column(BigIntPk, nullable=False)
    page_id: Mapped[str] = mapped_column(String(64), nullable=False)
    chunk_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_position: Mapped[str] = mapped_column(String(32), nullable=False)
    injected_chars: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(5, 3), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    def __repr__(self) -> str:
        return (
            f"<Nl2sqlWikiTrace session={self.session_id} "
            f"{self.ontology_type}#id={self.ontology_id} page={self.page_id}>"
        )


# =============================================================================
# M4 Report 模板（A8 / v3.1 蓝图 §5.8）
# =============================================================================


class ReportInstance(Base, TimestampMixin):
    """模板化报告实例（A8 / 蓝图 §5.8 Report Agent → 模板渲染）。

    - 模板存代码不存库（report_templates/ 包），本表只存渲染产物
    - sections JSONB = 渲染后的分节数据（绑定结果，非 SQL 执行路径）
    - summary = 恰好 ≤1 次 LLM 的自然语言总结（逐行带 [事实]/[推断]/[假设] 前缀）
    - 状态机 PENDING_REVIEW → APPROVED / REJECTED（强制人审，蓝图 §21）
    """

    __tablename__ = "report_instance"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    template_code: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    params: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    sections: Mapped[list] = mapped_column(JSONB, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="PENDING_REVIEW"
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        Index("ix_report_instance_status", "status"),
        Index("ix_report_instance_created_by", "created_by"),
    )

    def __repr__(self) -> str:
        return (
            f"<ReportInstance id={self.id} template={self.template_code} "
            f"status={self.status}>"
        )


from app.domain import agent_orchestration_models as _agent_orchestration_models  # noqa: E402,F401

# Re-export 研究线 / 多步 / 图谱洞察 / MCP 调用日志表（0067、0084、0111–0138）。
# 与上面那些 re-export 同理由：**Schema drift 校验与 alembic autogenerate 都靠
# Base.metadata 看见这些表**。漏掉任何一个的后果分两种：
# - 独立 CLI（`python -m app.infrastructure.schema_drift`）只 import 本模块
#   ⇒ 该模块的表在 CLI 下全部不可见，被误报成 `extra_table`；
#   应用进程只会丢失「别处也没被 import」的模块
#   （改前只有 `mcp_call_log`）；
# - `alembic autogenerate` 看不见 ⇒ 反过来提议 DROP 这些表。
from app.domain import mcp_models as _mcp_models  # noqa: E402,F401
from app.domain import multi_step_models as _multi_step_models  # noqa: E402,F401
from app.domain import research_models as _research_models  # noqa: E402,F401
from app.domain import wiki_graph_insight as _wiki_graph_insight  # noqa: E402,F401
from app.domain import semantic_release_models as _semantic_release_models  # noqa: E402,F401

# 本体发现域（WP-ONT-AI A1，0146）：`discovery_source` / `metadata_snapshot`。
# 同理由——**Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表**，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
from app.domain import discovery_models as _discovery_models  # noqa: E402,F401

# 本体发现流水线（WP-ONT-AI A2 / G3，0166）：`discovery_run` / `discovery_profile` /
# `discovery_candidate` / `discovery_finding` / `discovery_proposal` / `discovery_review`。
# 同理由——**Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表**，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
from app.domain import discovery_pipeline_models as _discovery_pipeline_models  # noqa: E402,F401

# P5 工作流域（0149–0151）：`workflow_definition` / `workflow_instance` /
# `workflow_step` / `business_command` / `approval_task` / `workflow_outbox`。
# 同理由——**Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表**，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
from app.domain import workflow_models as _workflow_models  # noqa: E402,F401

# 采购域源绑定（M1-1.1，0154）：`procurement_source_binding` /
# `procurement_property_binding`。同理由——**Schema drift 校验与 alembic autogenerate
# 都靠 Base.metadata 看见这些表**，漏 import ⇒ 被误报成 `extra_table`（drift）
# 或被 autogenerate 提议 DROP。
from app.domain import procurement_binding_models as _procurement_binding_models  # noqa: E402,F401

# 发布校验结论（M1-1.2，0155）：`semantic_release_check`。同理由——
# **Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表**，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
from app.domain import semantic_release_check_models as _semantic_release_check_models  # noqa: E402,F401

# M5-1：询价草稿 ORM（0160）——导入让 alembic autogenerate 可见
from app.domain.procurement_rfq_models import ProcurementRfqDecision, ProcurementRfqDraft  # noqa: F401,E402
# 催货单 ORM（feat/delivery-chase-closed-loop，0172）—— 同上，否则 drift 会报 extra_table
from app.domain.procurement_chase_models import (  # noqa: F401,E402
    ProcurementChaseDecision,
    ProcurementChaseDraft,
    ProcurementChaseLine,
)
from app.domain.procurement_copilot_models import (  # noqa: F401,E402
    ProcurementCopilotConversation,
    ProcurementCopilotTurn,
)

# P4 场景配置化（0170）：copilot_scenario——导入让 alembic autogenerate 可见
from app.domain.copilot_scenario_models import CopilotScenario  # noqa: F401,E402

# 文档上传异步化（批 0，0175）：`document_upload_intent` / `document_processing_job`。
# 同理由——**Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表**，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
from app.domain import document_pipeline_models as _document_pipeline_models  # noqa: E402,F401

# 批 4b（0193）：`document_image_object`——图片对象（字节指针 + OCR 结果）。
# 同理由——**Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表**，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
from app.domain import document_image_models as _document_image_models  # noqa: E402,F401

# 批 4a 图谱试点（0192）：`contract_clause_candidate`——抽取候选域。
# 同理由——**Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表**，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
from app.domain import contract_clause_models as _contract_clause_models  # noqa: E402,F401

# CHAT-01（0227）：`answer_feedback`——回答反馈（执行号 → 用户评价）。
# 同理由——**Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这张表**，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
from app.domain import answer_feedback_models as _answer_feedback_models  # noqa: E402,F401

# 通用字典配置（0187）：`system_dictionary` / `system_dictionary_item`。
# 同理由——**Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表**，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
#
# ⚠️ 这里 import **模块**而不是类名：`app/models/dictionary_models.py` 反过来
# `from app.domain.models import Base, ...` ⇒ 若先 import 那个模块，环上取名会撞
# 「partially initialized module」。import 模块（不取名）时 CPython 走
# sys.modules 回退 ⇒ 两种 import 顺序都成立。
from app.models import dictionary_models as _dictionary_models  # noqa: E402,F401

# 批 6 默认首页（0199）：`user_menu_favorite`——用户收藏的菜单项。
# 同理由——**Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这张表**，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
#
# ⚠️ 同样 import **模块**而不是类名：`app/models/home_favorite.py` 反过来
# `from app.domain.models import Base, ...` ⇒ 环上取名会撞
# 「partially initialized module」。import 模块（不取名）时 CPython 走
# sys.modules 回退 ⇒ 两种 import 顺序都成立。
from app.models import home_favorite as _home_favorite  # noqa: E402,F401

# ONT-05 规则函数与动作绑定（0221）：`ont05_*` 隔离沙箱表。
# 同理由——**Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表**，
# 漏 import ⇒ 被误报成 `extra_table`（drift）或被 autogenerate 提议 DROP。
from app.domain import ont05_models as _ont05_models  # noqa: E402,F401

# P1-08 AI 应用管理（0222）：`ai_application*` / `ai_knowledge_snapshot` 表。
# 同理由——Schema drift 与 alembic autogenerate 都靠 Base.metadata 看见这些表。
from app.domain import ai_application_models as _ai_application_models  # noqa: E402,F401

# V1.5 INT-02（0226）：`knowledge_draft_change` / `release_projection_state`
# —— **草稿隔离层**与**投影按版本核对**。
# 同理由——Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表，
# 漏 import ⇒ 被误报成 extra_table（drift）或被 autogenerate 提议 DROP。
from app.domain import knowledge_draft_models as _knowledge_draft_models  # noqa: E402,F401

# V1.5 RULE-01（0228）：`business_rule_set` / `business_rule_trial_run`
# —— **版本化决策表**与**试算留痕**。
# 同理由——Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表，
# 漏 import ⇒ 被误报成 extra_table（drift）或被 autogenerate 提议 DROP。
from app.domain import business_rule_models as _business_rule_models  # noqa: E402,F401

# V1.5 ONT-08（0230）：`modeling_run` / `modeling_candidate` /
# `modeling_candidate_event` —— **AI 辅助本体建模的候选与处置流水**。
#
# ⚠️ **独立命名空间**（`modeling_*`）：候选是「待审建议」，
# **既不是**发现域（`discovery_*`）**也不是**正式本体表（`ontology_*`）
# ⇒ 混进任一都会造成「AI 建议被当成正式本体」。
# 同理由——Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表，
# 漏 import ⇒ 被误报成 extra_table（drift）或被 autogenerate 提议 DROP。
from app.domain import (  # noqa: E402,F401
    ontology_modeling_models as _ontology_modeling_models,
)

# V1.5.1 GOV-01（0231）：`gov_quality_scan_batch` / `gov_quality_issue` /
# `gov_quality_issue_event` —— **数据 / 本体 / 知识质量联查**的问题台账。
#
# ⚠️ **独立命名空间**（`gov_quality_*`）：质量问题是「跨域治理台账」，
# 既不是数据质量规则（`data_quality_rule`）也不是本体表（`ontology_*`）
# ⇒ 混进任一都会造成「跨域问题被当成某一域的对象」。
# 同理由——Schema drift 校验与 alembic autogenerate 都靠 Base.metadata 看见这些表，
# 漏 import ⇒ 被误报成 extra_table（drift）或被 autogenerate 提议 DROP。
from app.domain import gov_quality_models as _gov_quality_models  # noqa: E402,F401
