"""Pydantic 请求/响应 Schema（DTO）。

约定：内部字段使用 snake_case（与 ORM 对齐），通过 alias_generator 输出 camelCase JSON，
匹配设计稿 API 契约（sessionId、modelName、tokenUsage 等）。
遵循不可变原则：所有 DTO 默认 frozen 风格，调用方不应修改响应 DTO。
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer, model_validator
from pydantic.alias_generators import to_camel

from app.domain.agent_vocabulary import (
    AGENT_DATA_DOMAINS,
    AGENT_DATA_LAYERS,
    normalizeAgentDomain,
)
from app.domain.enums import (
    TIME_GRAIN_VALUES,
    AgentPermission,
    AgentToolHandlerKind,
    AgentResponseLatency,
    AgentStatus,
    AgentTriggerType,
    BusinessObjectCode,
    ChartType,
    DataSourceType,
    DerivationType,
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
    MetricStatus,
    MetricType,
    ObjectType,
    RefreshFrequency,
    ReportTimeWindowType,
    RiskLevel,
    RuleType,
    RuleOperator,
    ScoreType,
    Severity,
    SourceSystem,
)
from app.domain.exceptions import ConfigError
from app.domain.export_limits import (
    CHART_IMAGE_DATA_URL_PREFIX,
    MAX_EXPORT_CHART_IMAGES,
    MAX_EXPORT_IMAGE_BYTES,
)
from app.domain.id_mapping import BUSINESS_OBJECT_MAX_LENGTH, EXTERNAL_ID_MAX_LENGTH
from app.domain.role_codes import parse_role_codes
from typing import Annotated, Any, Literal, Mapping
from pydantic import BeforeValidator

from app.services.business_object_registry import businessObjectRegistry
from app.services.dependency_status import (
    DEPENDENCY_STATUS_COMPLETE,
    DEPENDENCY_STATUS_NARROWED,
    DEPENDENCY_STATUS_UNKNOWN,
)
from app.services.data_domain_registry import dataDomainRegistry
from app.services.layer_rule_registry import layerRuleRegistry


def _validateBusinessObjectCode(code: str) -> str:
    """Runtime validation against business_object table via registry."""
    if not businessObjectRegistry.isValid(code):
        raise ValueError(f"Invalid business object code: {code!r}")
    return code


BusinessObjectCodeType = Annotated[str, BeforeValidator(_validateBusinessObjectCode)]


def _validateRelationEntityType(code: str) -> str:
    """文档关联的实体类型：业务对象码（注册表校验）**或**三类知识对象。

    知识对象（本体类/指标/属性）不在 ``business_object`` 注册表里——它们是
    治理元数据而非业务单据。一份制度/合同往往关联的是这类对象，而不是某个
    具体实体键（2026-11-22 用户反馈）。
    """
    from app.services.document_relation_targets import KNOWLEDGE_ENTITY_TYPES

    if code in KNOWLEDGE_ENTITY_TYPES:
        return code
    return _validateBusinessObjectCode(code)


RelationEntityType = Annotated[str, BeforeValidator(_validateRelationEntityType)]
"""Pydantic annotated type for dynamic BusinessObjectCode validation.

Replaces the hardcoded Literal. Validation is runtime against the business_object
table — adding new business objects requires no code change, only an INSERT.
"""

# format-only validator (no registry check) — used when creating NEW codes
def _validateBusinessObjectCodeFormat(code: str) -> str:
    """Format validation for new business object codes (registry check is done by DB constraint)."""
    if not code or len(code) > 20 or not code.isupper() or not code.replace("_", "").isalnum():
        raise ValueError(
            f"Invalid business object code format: {code!r}. "
            f"Must be uppercase alphanumeric (underscore allowed), max 20 chars."
        )
    return code


BusinessObjectCodeNew = Annotated[str, BeforeValidator(_validateBusinessObjectCodeFormat)]
"""Format-only validation for new business object codes in create payloads.

Unlike BusinessObjectCodeType, this does NOT check the registry — a code being
CREATED is by definition not yet in the registry. DB CHECK constraint (uppercase
VARCHAR(20)) enforces the rest.
"""


def _validateDataDomainCode(code: str) -> str:
    """Runtime validation against data_domain table via registry（仅 enabled 码）。"""
    if not dataDomainRegistry.isValid(code):
        raise ValueError(f"Invalid data domain code: {code!r}")
    return code


DataDomainCodeType = Annotated[str, BeforeValidator(_validateDataDomainCode)]
"""已存在且启用的数据域 code（feat-data-domain-layer）。

用于 BO 挂域、Agent dataDomains 等引用点；格式校验复用
`_validateBusinessObjectCodeFormat`（大写+字母数字+下划线，≤20），存在性由
dataDomainRegistry 保证。DataDomainCreate 自身的 code 用 format-only 版本
（create payload paradox：新域尚不在 registry）。
"""

from app.domain.error_messages import (
    MSG_SCHEMA_CHAT_AFFINITY,
    MSG_SCHEMA_CHAT_CHART_TYPE_EXPLICIT,
    MSG_SCHEMA_CHAT_CHART_TYPE_EXTRACTED,
    MSG_SCHEMA_CHAT_DATASOURCE_ID,
    MSG_SCHEMA_CHAT_DIMENSION,
    MSG_SCHEMA_CHAT_HISTORY,
    MSG_SCHEMA_CHAT_HISTORY_FIRST_TIME,
    MSG_SCHEMA_CHAT_HISTORY_LAST_ANSWER_PREVIEW,
    MSG_SCHEMA_CHAT_HISTORY_LAST_QUESTION,
    MSG_SCHEMA_CHAT_HISTORY_LAST_TIME,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_CHART_OPTION,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_CHART_TYPE,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_CONTENT,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_COUNT,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_CREATED_TIME,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_ID,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_INTERRUPTED,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_QUESTION,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_ROLE,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_SQL,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_TABLE_OPTION,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGE_VISUAL_RATIONALE,
    MSG_SCHEMA_CHAT_HISTORY_MESSAGES,
    MSG_SCHEMA_CHAT_HISTORY_SESSION_ID,
    MSG_SCHEMA_CHAT_EXPORT_CHART_IMAGE_PNG,
    MSG_SCHEMA_CHAT_EXPORT_CHART_MESSAGE_ID,
    MSG_SCHEMA_CHAT_EXPORT_CHART_STEP_INDEX,
    MSG_SCHEMA_CHAT_EXPORT_CHARTS,
    MSG_SCHEMA_CHAT_EXPORT_MESSAGE_ID,
    MSG_SCHEMA_CHAT_LOCKED_MODEL,
    MSG_SCHEMA_CHAT_METRIC,
    MSG_SCHEMA_CHAT_MODEL_ID,
    MSG_SCHEMA_CHAT_QUERY_ENTITIES,
    MSG_SCHEMA_CHAT_QUERY_PLAN,
    MSG_SCHEMA_CHAT_QUESTION,
    MSG_SCHEMA_CHAT_REMAINING_TURNS,
    MSG_SCHEMA_CHAT_SERVED_MODEL,
    MSG_SCHEMA_DATASOURCE_DATABASE,
    MSG_SCHEMA_DATASOURCE_NAME,
    MSG_SCHEMA_DATASOURCE_ORACLE_VERSION,
    MSG_SCHEMA_DQ_RULE_NAME,
    MSG_SCHEMA_DQ_RULE_CODE,
    MSG_SCHEMA_DQ_DATASOURCE_ID,
    MSG_SCHEMA_DQ_TARGET_TABLE,
    MSG_SCHEMA_DQ_TARGET_COLUMN,
    MSG_SCHEMA_DQ_RULE_TYPE,
    MSG_SCHEMA_DQ_RULE_EXPRESSION,
    MSG_SCHEMA_DQ_THRESHOLD,
    MSG_SCHEMA_DQ_SEVERITY,
    MSG_SCHEMA_DQ_IS_ENABLED,
    MSG_SCHEMA_DQ_VERSION,
    MSG_SCHEMA_DQ_OWNER,
    MSG_SCHEMA_DQ_DESCRIPTION,
    MSG_SCHEMA_DQ_CREATED_TIME,
    MSG_SCHEMA_DQ_UPDATED_TIME,
    MSG_SCHEMA_DQ_EVAL_RULE_ID,
    MSG_SCHEMA_DQ_EVAL_RULE_CODE,
    MSG_SCHEMA_DQ_EVAL_RULE_TYPE,
    MSG_SCHEMA_DQ_EVAL_DATASOURCE_ID,
    MSG_SCHEMA_DQ_EVAL_TOTAL_COUNT,
    MSG_SCHEMA_DQ_EVAL_PASSED_COUNT,
    MSG_SCHEMA_DQ_EVAL_PASS_RATE,
    MSG_SCHEMA_DQ_EVAL_STATUS,
    MSG_SCHEMA_DQ_EVAL_EVALUATED_AT,
    MSG_SCHEMA_DQ_EVAL_DURATION_MS,
    MSG_SCHEMA_DQ_EVAL_MESSAGE,
    MSG_SCHEMA_DQ_EVAL_RULE_IDS,
    MSG_SCHEMA_DQ_EVAL_RESULTS,
    MSG_SCHEMA_DQ_EVAL_SUMMARY_TOTAL,
    MSG_SCHEMA_DQ_EVAL_SUMMARY_PASSED,
    MSG_SCHEMA_DQ_SCORE_ID,
    MSG_SCHEMA_DQ_SCORE_TARGET_TABLE,
    MSG_SCHEMA_DQ_SCORE_TYPE,
    MSG_SCHEMA_DQ_SCORE_COMPLETENESS,
    MSG_SCHEMA_DQ_SCORE_VALIDITY,
    MSG_SCHEMA_DQ_SCORE_UNIQUENESS,
    MSG_SCHEMA_DQ_SCORE_CONSISTENCY,
    MSG_SCHEMA_DQ_SCORE_TIMELINESS,
    MSG_SCHEMA_DQ_SCORE_REFERENTIAL,
    MSG_SCHEMA_DQ_SCORE_OVERALL,
    MSG_SCHEMA_DQ_SCORE_EVALUATED_AT,
    MSG_SCHEMA_DQ_SCORE_DURATION_MS,
    MSG_SCHEMA_DQ_SCORE_RULES_COUNT,
    MSG_SCHEMA_DQ_SCORE_CREATED_TIME,
    MSG_SCHEMA_DQ_SCORE_UPDATED_TIME,
    MSG_SCHEMA_CHAT_DQ_BADGE_TARGET_TABLE,
    MSG_SCHEMA_CHAT_DQ_BADGE_OVERALL,
    MSG_SCHEMA_CHAT_DQ_BADGE_EVALUATED_AT,
    MSG_SCHEMA_CHAT_DQ_BADGE_RULES_COUNT,
    MSG_SCHEMA_CHAT_DQ_BADGE_EVALUATED,
    MSG_SCHEMA_CHAT_DQ_BADGES,
    MSG_SCHEMA_CHAT_SUPPLIER_360,
    MSG_SCHEMA_CHAT_AGENT_RUN,
    MSG_SCHEMA_CHAT_SUPPLIER_RISK,
    MSG_SCHEMA_GRAPH_HOP,
    MSG_SCHEMA_GRAPH_TRAVERSAL,
    MSG_SCHEMA_SCHEDULE_CRON,
    MSG_SCHEMA_SCHEDULE_INPUT,
    MSG_SCHEMA_DQ_COMPUTE_EVALUATED_RULES,
    MSG_SCHEMA_DQ_COMPUTE_SAVED_SCORES,
    MSG_SCHEMA_DQ_COMPUTE_DURATION_MS,
    MSG_SCHEMA_DQ_COMPUTE_SCORES,
    MSG_SCHEMA_AGENT_CODE,
    MSG_SCHEMA_AGENT_DATA_DOMAINS,
    MSG_SCHEMA_AGENT_DATA_LAYERS,
    MSG_SCHEMA_AGENT_DESCRIPTION,
    MSG_SCHEMA_AGENT_NAME,
    MSG_SCHEMA_AGENT_OWNER,
    MSG_SCHEMA_AGENT_POLICY_DATA_LAYER,
    MSG_SCHEMA_AGENT_POLICY_DATA_OBJECT,
    MSG_SCHEMA_AGENT_POLICY_NOTES,
    MSG_SCHEMA_AGENT_POLICY_PERMISSION,
    MSG_SCHEMA_AGENT_RESPONSE_LATENCY,
    MSG_SCHEMA_AGENT_RUN_INPUT,
    MSG_SCHEMA_AGENT_STATUS,
    MSG_SCHEMA_AGENT_TRIGGER_TYPE,
    MSG_SCHEMA_AGENT_VERSION,
    MSG_SCHEMA_ENTITY_MAPPING_CREATED_TIME,
    MSG_SCHEMA_ENTITY_MAPPING_EFFECTIVE_DATE,
    MSG_SCHEMA_ENTITY_MAPPING_ENTERPRISE_CODE,
    MSG_SCHEMA_ENTITY_MAPPING_ENTERPRISE_KEY,
    MSG_SCHEMA_ENTITY_MAPPING_ENTITY_TYPE,
    MSG_SCHEMA_ENTITY_MAPPING_EXPIRY_DATE,
    MSG_SCHEMA_ENTITY_MAPPING_MATCH_RULE,
    MSG_SCHEMA_ENTITY_MAPPING_NAME,
    MSG_SCHEMA_ENTITY_MAPPING_SOURCE_CODE,
    MSG_SCHEMA_ENTITY_MAPPING_SOURCE_KEY,
    MSG_SCHEMA_ENTITY_MAPPING_SOURCE_SYSTEM,
    MSG_SCHEMA_ENTITY_MAPPING_UPDATED_TIME,
    MSG_SCHEMA_DATASOURCE_ORACLE_VERSION_FULL,
    MSG_SCHEMA_DATASOURCE_PASSWORD_KEEP,
    MSG_SCHEMA_DATASOURCE_PASSWORD_PLAIN,
    MSG_SCHEMA_DATASOURCE_SCHEMA_CACHED_AT,
    MSG_SCHEMA_DATASOURCE_SCHEMA_TABLES,
    MSG_SCHEMA_EMBEDDING_PROVIDER_API_KEY,
    MSG_SCHEMA_EMBEDDING_PROVIDER_BASE_URL,
    MSG_SCHEMA_EMBEDDING_PROVIDER_DIMENSION,
    MSG_SCHEMA_EMBEDDING_PROVIDER_IS_ACTIVE,
    MSG_SCHEMA_EMBEDDING_PROVIDER_MODEL_NAME,
    MSG_SCHEMA_EMBEDDING_PROVIDER_NAME,
    MSG_SCHEMA_EMBEDDING_PROVIDER_TYPE,
    MSG_SCHEMA_MODEL_API_ENDPOINT,
    MSG_SCHEMA_MODEL_API_KEY,
    MSG_SCHEMA_MODEL_COST_INPUT,
    MSG_SCHEMA_MODEL_COST_OUTPUT,
    MSG_SCHEMA_MODEL_COST_THRESHOLD,
    MSG_SCHEMA_MODEL_IS_ACTIVE,
    MSG_SCHEMA_MODEL_MAX_INPUT_TOKENS,
    MSG_SCHEMA_MODEL_NAME,
    MSG_SCHEMA_MODEL_PROVIDER,
    MSG_SCHEMA_MODEL_WEIGHT,
    MSG_SCHEMA_QUERY_PLAN_FORMULA,
    MSG_SCHEMA_SIMILAR_QUESTION,
    MSG_SCHEMA_SIMILAR_SIMILARITY,
    MSG_SCHEMA_SIMILAR_SQL,
    MSG_SCHEMA_SIMILAR_SUGGESTIONS,
    MSG_SCHEMA_LINEAGE_CREATED_TIME,
    MSG_SCHEMA_LINEAGE_DESCRIPTION,
    MSG_SCHEMA_LINEAGE_IS_ACTIVE,
    MSG_SCHEMA_LINEAGE_OWNER,
    MSG_SCHEMA_LINEAGE_REFRESH_FREQ,
    MSG_SCHEMA_LINEAGE_SOURCE_FIELD,
    MSG_SCHEMA_LINEAGE_SOURCE_LAYER,
    MSG_SCHEMA_LINEAGE_SOURCE_OBJECT,
    MSG_SCHEMA_LINEAGE_SOURCE_SYSTEM,
    MSG_SCHEMA_LINEAGE_TARGET_FIELD,
    MSG_SCHEMA_LINEAGE_TARGET_LAYER,
    MSG_SCHEMA_LINEAGE_TARGET_OBJECT,
    MSG_SCHEMA_LINEAGE_TARGET_SYSTEM,
    MSG_SCHEMA_LINEAGE_TRANSFORMATION,
    MSG_SCHEMA_LINEAGE_UPDATED_TIME,
    MSG_SCHEMA_USAGE_BY_MODEL,
    MSG_SCHEMA_USAGE_LAST_QUESTION,
    MSG_SCHEMA_USAGE_TOTAL_COST,
    MSG_SCHEMA_USAGE_TOTAL_REQUESTS,
    MSG_SCHEMA_USAGE_TOTAL_SESSIONS,
    MSG_SCHEMA_USAGE_TOTAL_TOKENS,
    MSG_AGENT_DOMAIN_NOT_IN_VOCAB,
    MSG_AGENT_LAYER_NOT_IN_VOCAB,
    MSG_AGENT_TOOL_UNKNOWN,
    MSG_AGENT_TOOL_LAYER_MISMATCH,
)


class CamelModel(BaseModel):
    """所有 DTO 基类：snake_case 字段名 + camelCase JSON 别名。"""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
        protected_namespaces=(),
    )


# ---------------------------------------------------------------------------
# Phase 7 feat-agent-tool-binding：tool_name 跨字段一致性写时校验（Task 4）
# ---------------------------------------------------------------------------
#
# 设计原则：deny-by-default 从运行时移到配置面 —— Pydantic 在 DTO 边界拒绝
# 非法组合，service 层只接管合法写入。
# 共享逻辑同时被 AgentDefinitionCreate / AgentDefinitionUpdate 复用。
#
# 为什么不在模块顶层 import agent_tool_registry：agent_tools → services →
# schemas 形成循环依赖。此处用 TYPE_CHECKING 标注静态类型，运行时再延迟
# 导入避免循环；validator 仅在 Pydantic 实例化时触发，循环时机已解开。

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass  # 运行时无需类型标注，agent_tool_registry 仅在 validator 内引用


def _validateToolNameShared(v: str | None, info) -> str | None:
    """Create/Update 共用逻辑：tool_name 必须在 registry 中，
    且 agent.data_layers 必须完全覆盖 tool.data_layers。

    非法值抛 ValueError（Pydantic 422 拒绝）：
    - tool 未注册 → MSG_AGENT_TOOL_UNKNOWN
    - data_layers 未覆盖 → MSG_AGENT_TOOL_LAYER_MISMATCH
    """
    if v is None:
        return v
    # 延迟导入打破 schemas ↔ agent_tools ↔ services 循环依赖
    from app.services.agent_tool_config_registry import agent_tool_config_registry
    tool = agent_tool_config_registry.get(v)
    if tool is None:
        registered = ",".join(t.name for t in agent_tool_config_registry.all())
        raise ValueError(MSG_AGENT_TOOL_UNKNOWN.format(
            name=v, registered=registered,
        ))
    data_layers = info.data.get("data_layers") or []
    missing = [layer for layer in tool.data_layers if layer not in data_layers]
    if missing:
        raise ValueError(MSG_AGENT_TOOL_LAYER_MISMATCH.format(
            tool=v, missing=",".join(missing),
        ))
    return v


# ===== 模型配置 =====


class LlmConfigCreate(CamelModel):
    model_name: str = Field(..., min_length=1, max_length=50, description=MSG_SCHEMA_MODEL_NAME)
    provider: str = Field(..., description=MSG_SCHEMA_MODEL_PROVIDER)
    api_endpoint: str | None = Field(default=None, description=MSG_SCHEMA_MODEL_API_ENDPOINT)
    api_key: str | None = Field(default=None, description=MSG_SCHEMA_MODEL_API_KEY)
    cost_per_1k_input: Decimal = Field(default=Decimal("0"), ge=0, description=MSG_SCHEMA_MODEL_COST_INPUT)
    cost_per_1k_output: Decimal = Field(default=Decimal("0"), ge=0, description=MSG_SCHEMA_MODEL_COST_OUTPUT)
    max_input_tokens: int = Field(default=8000, ge=1, description=MSG_SCHEMA_MODEL_MAX_INPUT_TOKENS)
    weight: int = Field(default=10, ge=0, le=100, description=MSG_SCHEMA_MODEL_WEIGHT)
    cost_threshold: Decimal = Field(default=Decimal("0.05"), ge=0, description=MSG_SCHEMA_MODEL_COST_THRESHOLD)
    is_active: bool = Field(default=True, description=MSG_SCHEMA_MODEL_IS_ACTIVE)
    temperature: float | None = Field(default=None, description="模型 temperature 值，留空使用默认值 0.0")
    disable_thinking: bool = Field(
        default=False,
        description="关闭推理模型思维链（M3 支持；非推理模型传了也无害）",
    )
    capability_type: str = Field(
        default="chat",
        description=(
            "模型能力类型（P1-07）：chat / embedding / rerank / vision。"
            "路由契约「跨能力不得降级」的判据；默认 chat（存量行零行为变化）"
        ),
    )


class LlmConfigDefaults(CamelModel):
    """模型配置新建默认值（V1.4 D04.03）。

    唯一来源是 ``LlmConfigCreate`` 的字段默认值；前端新建页必须读取本响应，
    不得再在组件内硬编码（历史形态：前端 weight=1 / costThreshold=1 与后端
    10 / 0.05 不一致，新建即入熔断阈值 20 倍偏差）。
    """

    cost_per_1k_input: Decimal
    cost_per_1k_output: Decimal
    max_input_tokens: int
    weight: int
    cost_threshold: Decimal
    is_active: bool
    temperature: float | None = None
    disable_thinking: bool
    capability_type: str


def llmConfigDefaults() -> LlmConfigDefaults:
    """从 ``LlmConfigCreate`` 字段默认值构造唯一默认值集合（不复制常量）。"""
    fields = LlmConfigCreate.model_fields
    return LlmConfigDefaults(
        cost_per_1k_input=fields["cost_per_1k_input"].default,
        cost_per_1k_output=fields["cost_per_1k_output"].default,
        max_input_tokens=fields["max_input_tokens"].default,
        weight=fields["weight"].default,
        cost_threshold=fields["cost_threshold"].default,
        is_active=fields["is_active"].default,
        temperature=fields["temperature"].default,
        disable_thinking=fields["disable_thinking"].default,
        capability_type=fields["capability_type"].default,
    )


class LlmConfigUpdate(CamelModel):
    api_endpoint: str | None = None
    api_key: str | None = None
    cost_per_1k_input: Decimal | None = Field(default=None, ge=0)
    cost_per_1k_output: Decimal | None = Field(default=None, ge=0)
    max_input_tokens: int | None = Field(default=None, ge=1)
    weight: int | None = Field(default=None, ge=0, le=100)
    cost_threshold: Decimal | None = Field(default=None, ge=0)
    is_active: bool | None = None
    temperature: float | None = None
    # 走 exclude_unset 语义：显式传 false 会被 setattr 落库（取消勾选能生效）；
    # 不传该字段则不动原值（部分更新语义）。
    disable_thinking: bool | None = None
    capability_type: str | None = Field(
        default=None,
        description="模型能力类型（P1-07）：chat / embedding / rerank / vision",
    )


class LlmConfigRead(CamelModel):
    id: int
    model_name: str
    provider: str
    api_endpoint: str | None = None
    cost_per_1k_input: Decimal
    cost_per_1k_output: Decimal
    max_input_tokens: int
    weight: int
    cost_threshold: Decimal
    is_active: bool
    temperature: float | None = None
    disable_thinking: bool = False
    capability_type: str = "chat"
    created_time: datetime | None = None
    updated_time: datetime | None = None


# ===== Embedding 服务注册表 =====


class EmbeddingProviderCreate(CamelModel):
    name: str = Field(..., min_length=1, max_length=100, description=MSG_SCHEMA_EMBEDDING_PROVIDER_NAME)
    provider_type: str = Field(
        ..., min_length=1, max_length=30, description=MSG_SCHEMA_EMBEDDING_PROVIDER_TYPE
    )
    base_url: str = Field(..., min_length=1, max_length=255, description=MSG_SCHEMA_EMBEDDING_PROVIDER_BASE_URL)
    model_name: str = Field(
        ..., min_length=1, max_length=100, description=MSG_SCHEMA_EMBEDDING_PROVIDER_MODEL_NAME
    )
    api_key: str | None = Field(default=None, description=MSG_SCHEMA_EMBEDDING_PROVIDER_API_KEY)
    dimension: int = Field(default=1024, ge=1, description=MSG_SCHEMA_EMBEDDING_PROVIDER_DIMENSION)
    is_active: bool = Field(default=False, description=MSG_SCHEMA_EMBEDDING_PROVIDER_IS_ACTIVE)


class EmbeddingProviderUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    provider_type: str | None = Field(default=None, min_length=1, max_length=30)
    base_url: str | None = Field(default=None, min_length=1, max_length=255)
    model_name: str | None = Field(default=None, min_length=1, max_length=100)
    api_key: str | None = None
    dimension: int | None = Field(default=None, ge=1)
    is_active: bool | None = None


class EmbeddingProviderRead(CamelModel):
    id: int
    name: str
    provider_type: str
    base_url: str
    model_name: str
    dimension: int
    is_active: bool
    created_time: datetime | None = None
    updated_time: datetime | None = None


# ===== Token 消耗 =====


class SessionTokenUsageRead(CamelModel):
    id: int
    session_id: str
    model_name: str | None = None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost: Decimal
    request_time: datetime
    purpose: str | None = None
    # 成本口径（P1-2）：measured / estimated / unknown；NULL = 早期未标注行。
    cost_source: str | None = None


class ModelUsageStat(CamelModel):
    model_name: str
    requests: int
    total_tokens: int
    total_cost: Decimal


class TokenUsageSummary(CamelModel):
    session_id: str
    total_requests: int
    total_tokens: int
    total_cost: Decimal
    by_model: list[ModelUsageStat] = Field(default_factory=list, description=MSG_SCHEMA_USAGE_BY_MODEL)


class SessionListItem(CamelModel):
    """会话列表项（聚合统计 + 最近活动），用于用量看板。"""

    session_id: str
    total_requests: int
    total_tokens: int
    total_cost: Decimal
    first_request_time: datetime
    last_request_time: datetime
    last_question: str | None = Field(default=None, description=MSG_SCHEMA_USAGE_LAST_QUESTION)


class GlobalUsageSummary(CamelModel):
    """全局用量摘要（跨全部会话），用量看板顶部卡片数据源。"""

    total_sessions: int = Field(description=MSG_SCHEMA_USAGE_TOTAL_SESSIONS)
    total_requests: int = Field(description=MSG_SCHEMA_USAGE_TOTAL_REQUESTS)
    total_tokens: int = Field(description=MSG_SCHEMA_USAGE_TOTAL_TOKENS)
    total_cost: Decimal = Field(description=MSG_SCHEMA_USAGE_TOTAL_COST)


class DailyUsageTrend(CamelModel):
    """单日全局用量趋势点，按日期升序。"""

    date: date
    requests: int
    tokens: int
    cost: Decimal


class ModelUsageAggregate(CamelModel):
    """按模型汇总的全局用量（model_name 为空时归入 unknown）。"""

    model_name: str
    requests: int
    tokens: int
    cost: Decimal


# ===== 本体（Phase 2）=====


class OntologyClassCreate(CamelModel):
    class_name: str = Field(..., min_length=1, max_length=100)
    class_alias: str | None = Field(default=None, max_length=100)
    description: str | None = None
    source_table: str | None = Field(default=None, max_length=100)
    # 治理字段（Phase 3.4，采购域 Sheet 03 业务对象目录）
    object_type: ObjectType | None = Field(
        default=None, description="Master/Transaction/Reference/Event"
    )
    # 责任部门 / 责任人（V1.2 计划 §3.1）：存**稳定标识**
    # （organizations.code / users.username）⇒ 同名不同人不会被合并成一组。
    # ⚠️ 与 ``object_owner``（ACL 归属，服务端从 actor 部门派生）**不是一回事**。
    responsible_department: str | None = Field(default=None, max_length=100)
    responsible_user: str | None = Field(default=None, max_length=100)
    parent_class_id: int | None = None
    created_by: str | None = None


class OntologyClassUpdate(CamelModel):
    class_name: str | None = Field(default=None, max_length=100)
    class_alias: str | None = Field(default=None, max_length=100)
    description: str | None = None
    source_table: str | None = Field(default=None, max_length=100)
    object_type: ObjectType | None = Field(
        default=None, description="Master/Transaction/Reference/Event"
    )
    # 责任部门 / 责任人（V1.2 计划 §3.1）—— 可空；清空即「待维护」
    responsible_department: str | None = Field(default=None, max_length=100)
    responsible_user: str | None = Field(default=None, max_length=100)
    parent_class_id: int | None = None


_PROPERTY_DESCRIPTION_MAX = 500
_PROPERTY_ALIAS_MAX_ITEMS = 20
_PROPERTY_ALIAS_ITEM_MAX = 100


def _validateBusinessAliases(value: list[str] | None) -> list[str] | None:
    """业务别名数量/单项长度封顶：本体配置进 schema 文本，失控会撑爆 prompt。"""
    if value is None:
        return None
    if len(value) > _PROPERTY_ALIAS_MAX_ITEMS:
        raise ValueError(f"business_aliases 最多 {_PROPERTY_ALIAS_MAX_ITEMS} 项")
    for alias in value:
        if len(alias) > _PROPERTY_ALIAS_ITEM_MAX:
            raise ValueError(f"business_aliases 单项最长 {_PROPERTY_ALIAS_ITEM_MAX} 字符")
    return value


def _normalizeUnit(value: str | None) -> str | None:
    """空串/纯空白视作未定义（前端清空输入框会提交 ""）。"""
    if value is None:
        return None
    return value.strip() or None


class OntologyPropertyCreate(CamelModel):
    class_id: int
    property_name: str = Field(..., min_length=1, max_length=100)
    property_alias: str | None = Field(default=None, max_length=100)
    business_aliases: list[str] | None = Field(
        default=None, description="业务别名/同义词列表，如 [\"营业额\", \"收入\"]（2-2）"
    )
    description: str | None = Field(
        default=None, max_length=_PROPERTY_DESCRIPTION_MAX, description="列含义描述（2-2）"
    )
    data_type: str = Field(..., description="STRING|INT|DECIMAL|DATETIME|BOOLEAN")
    is_primary_key: bool = False
    is_foreign_key: bool = False
    ref_class_id: int | None = None
    source_column: str | None = Field(default=None, max_length=100)

    unit: str | None = Field(default=None, max_length=50)

    _check_aliases = field_validator("business_aliases")(_validateBusinessAliases)
    _check_unit = field_validator("unit")(_normalizeUnit)


class OntologyPropertyUpdate(CamelModel):
    property_name: str | None = Field(default=None, max_length=100)
    property_alias: str | None = Field(default=None, max_length=100)
    business_aliases: list[str] | None = None
    description: str | None = Field(default=None, max_length=_PROPERTY_DESCRIPTION_MAX)
    data_type: str | None = None
    is_primary_key: bool | None = None
    is_foreign_key: bool | None = None
    ref_class_id: int | None = None
    source_column: str | None = None
    unit: str | None = Field(default=None, max_length=50)
    # 值域：本体属性管理页可手动调整 LLM 采纳的值；
    # None 表示不修改；显式空数组 视作清空值域。
    allowed_values: list[str] | None = Field(default=None, max_length=50)
    # 约束字段（feat-ontology-property-constraints）：本体管理页可手工维护，
    # 也可被 LLM 采纳并沉淀。None = 不修改该字段；显式 false / "" 视作清空。
    is_not_null: bool | None = None
    min_value: str | None = Field(default=None, max_length=50)
    max_value: str | None = Field(default=None, max_length=50)
    regex_pattern: str | None = Field(default=None, max_length=255)

    _check_aliases = field_validator("business_aliases")(_validateBusinessAliases)
    _check_unit = field_validator("unit")(_normalizeUnit)

    @field_validator("allowed_values")
    @classmethod
    def _validateAllowedValuesNoQuotes(cls, v: list[str] | None) -> list[str] | None:
        """与 apply-suggestion 一致：禁止单引号（SQL 注入防护）。"""
        if v is None:
            return v
        for s in v:
            if "'" in s:
                raise ValueError("allowed_values must not contain single quote")
        return v

    @field_validator("regex_pattern")
    @classmethod
    def _validateRegexPattern(cls, v: str | None) -> str | None:
        """regex_pattern 必须能 compile；否则 service 层 catch 后 422。"""
        if v is None or v == "":
            return v
        import re
        try:
            re.compile(v)
        except re.error as e:
            raise ValueError(f"regex_pattern 编译失败：{e}") from e
        return v


_MEASURE_AGG_ALLOWED: frozenset[str] = frozenset(
    {"SUM", "COUNT", "AVG", "COUNT_DISTINCT"}
)


class MeasureSpecSchema(CamelModel):
    """结构化度量定义（numerator_measure / denominator_measure 共用形状）。

    agg：聚合函数（SUM / COUNT / AVG / COUNT_DISTINCT）。
    expr：表达式文本（列名或列名算术式），如 "ACTUAL_RECEIPT_DATE - PROMISED_DATE"。
    filter：过滤谓词（如 "IQCRESULT = 'FAIL'"），可为 None。
    class_id：源类 ID（JSON 内嵌引用，DB 无法加 FK；本 DTO **不做**存在性校验，
    悬空 id 由契约渲染降级为 class#{id}，回填脚本写库前才检查 role/class 归属）。
    class_alias：源类别名（人读，冗余存储便于 prompt 渲染）。
    """

    model_config = ConfigDict(extra="forbid")

    agg: str = Field(..., description="SUM|COUNT|AVG|COUNT_DISTINCT")
    expr: str | None = Field(default=None, max_length=1000)
    filter: str | None = Field(default=None, max_length=1000)
    class_id: int | None = None
    class_alias: str | None = Field(default=None, max_length=100)

    @field_validator("agg")
    @classmethod
    def _validateAgg(cls, value: str) -> str:
        token = value.strip().upper()
        if token not in _MEASURE_AGG_ALLOWED:
            raise ValueError(
                f"measure agg 非法：{value!r}；应为 {sorted(_MEASURE_AGG_ALLOWED)}"
            )
        return token


class OntologyMetricCreate(CamelModel):
    metric_name: str = Field(..., min_length=1, max_length=100)
    metric_alias: str | None = Field(default=None, max_length=100)
    formula: str = Field(..., description=MSG_SCHEMA_QUERY_PLAN_FORMULA)
    agg_function: str = Field(default="SUM", description="SUM|AVG|COUNT|MAX|MIN")
    target_class_id: int | None = None
    dimension_defaults: dict | None = None
    created_by: str | None = None
    # ── P1 指标技术形态 ────────────────────────────────────────────
    metric_type: MetricType = MetricType.MEASURE
    numerator_measure: MeasureSpecSchema | None = None
    denominator_measure: MeasureSpecSchema | None = None
    aggregation_order: MetricAggregationOrder | None = None
    grain_keys: list[str] | None = None
    filter_expression: str | None = Field(default=None, max_length=2000)
    status: MetricStatus = MetricStatus.DRAFT
    owner: str | None = Field(default=None, max_length=100)
    execution_source: MetricExecutionSource | None = None
    # ── P3 时间粒度（0143）─────────────────────────────────────────
    time_grain: str | None = Field(
        default=None,
        max_length=20,
        description="技术侧时间粒度：day|week|month|quarter|year（落库小写）",
    )
    time_column: str | None = Field(
        default=None, max_length=100, description="技术侧时间列（源类物理列名）"
    )

    @field_validator("time_grain")
    @classmethod
    def _validateTimeGrain(cls, value: str | None) -> str | None:
        return _checkTimeGrain(value)


class OntologyMetricUpdate(CamelModel):
    metric_name: str | None = Field(default=None, max_length=100)
    metric_alias: str | None = None
    formula: str | None = None
    agg_function: str | None = None
    target_class_id: int | None = None
    dimension_defaults: dict | None = None
    # ── P1 指标技术形态 ────────────────────────────────────────────
    metric_type: MetricType | None = None
    numerator_measure: MeasureSpecSchema | None = None
    denominator_measure: MeasureSpecSchema | None = None
    aggregation_order: MetricAggregationOrder | None = None
    grain_keys: list[str] | None = None
    filter_expression: str | None = Field(default=None, max_length=2000)
    status: MetricStatus | None = None
    owner: str | None = Field(default=None, max_length=100)
    execution_source: MetricExecutionSource | None = None
    # ── P3 时间粒度（0143）─────────────────────────────────────────
    time_grain: str | None = Field(
        default=None,
        max_length=20,
        description="技术侧时间粒度：day|week|month|quarter|year（显式 null = 清空）",
    )
    time_column: str | None = Field(
        default=None, max_length=100, description="技术侧时间列（显式 null = 清空）"
    )

    @field_validator("time_grain")
    @classmethod
    def _validateTimeGrain(cls, value: str | None) -> str | None:
        return _checkTimeGrain(value)


class OntologyClassRead(CamelModel):
    id: int
    class_name: str
    class_alias: str | None = None
    description: str | None = None
    source_table: str | None = None
    object_type: ObjectType | None = None
    # ACL 归属列（创建者部门）—— 非「责任部门」
    object_owner: str | None = None
    # 责任部门 / 责任人（V1.2 计划 §3.1）
    responsible_department: str | None = None
    responsible_user: str | None = None
    parent_class_id: int | None = None
    created_by: str | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None
    # 版本字段保留兼容（版本管理已移除，updateClass 不再递增）
    version: int = 1
    valid_from: datetime | None = None
    valid_to: datetime | None = None


class OntologyPropertyRead(CamelModel):
    id: int
    class_id: int
    property_name: str
    property_alias: str | None = None
    business_aliases: list[str] | None = None
    description: str | None = None
    data_type: str
    is_primary_key: bool
    is_foreign_key: bool
    ref_class_id: int | None = None
    source_column: str | None = None
    unit: str | None = None
    # 值域（LLM 采纳或人工填入）；null 表示未约束。
    # 暴露给本体属性管理页（让用户能看到「已沉淀」的值并手动修正）。
    allowed_values: list[str] | None = None
    # 约束字段（feat-ontology-property-constraints）：前端管理页展示 + wizard
    # 初始化 adoptedIds（persisted_property_ids）。
    is_not_null: bool | None = None
    min_value: str | None = None
    max_value: str | None = None
    regex_pattern: str | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None


class OntologyMetricRead(CamelModel):
    id: int
    metric_name: str
    metric_alias: str | None = None
    formula: str
    agg_function: str
    target_class_id: int | None = None
    dimension_defaults: dict | None = None
    created_by: str | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None
    # ── P1 指标技术形态 ────────────────────────────────────────────
    metric_type: MetricType = MetricType.MEASURE
    numerator_measure: dict | None = None
    denominator_measure: dict | None = None
    aggregation_order: MetricAggregationOrder | None = None
    grain_keys: list[str] | None = None
    filter_expression: str | None = None
    status: MetricStatus = MetricStatus.DRAFT
    owner: str | None = None
    execution_source: MetricExecutionSource | None = None
    # ── P3 时间粒度（0143）─────────────────────────────────────────
    time_grain: str | None = None
    time_column: str | None = None


# L1 语义匹配关键词的边界：条数 + 单项长度。
# 这些文本会被匹配器逐条归一化（NFKC → 小写 → 切分），而缓存是**进程级共享**的 ⇒
# 不设上限时任意一条超长关键词就会拖慢所有用户的每一次匹配（单行 CPU DoS）。
# KPI 建档不做 ACL（任何登录用户都能建），所以这条必须在系统边界上校验。
KPI_SEMANTIC_KEYWORDS_MAX_ITEMS = 50
KPI_SEMANTIC_KEYWORD_MAX_CHARS = 100


def _checkTimeGrain(value: str | None) -> str | None:
    """`time_grain` 写入边界守卫：大小写/空白不敏感，落库统一小写。

    DB 列是 VARCHAR(20) 而非 PG ENUM，值域由 `TimeGrain` / `TIME_GRAIN_VALUES`
    兜底（P3 D1）。非法值在该边界 fail-fast（⇒ 422），不写穿到列里。
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    if text not in TIME_GRAIN_VALUES:
        raise ValueError(
            f"time_grain 非法：{value!r}；应为 {sorted(TIME_GRAIN_VALUES)}"
        )
    return text


def _checkSemanticKeywords(value: list[str] | None) -> list[str] | None:
    """校验 KPI 语义关键词边界（Create/Update 共用，避免两处规则漂移）。"""
    if value is None:
        return None
    if len(value) > KPI_SEMANTIC_KEYWORDS_MAX_ITEMS:
        raise ValueError(
            f"semantic_keywords 最多 {KPI_SEMANTIC_KEYWORDS_MAX_ITEMS} 条"
        )
    for keyword in value:
        if len(keyword) > KPI_SEMANTIC_KEYWORD_MAX_CHARS:
            raise ValueError(
                "semantic_keywords 单项长度不得超过 "
                f"{KPI_SEMANTIC_KEYWORD_MAX_CHARS} 字"
            )
    return value


class KpiCatalogCreate(CamelModel):
    """KPI 业务目录创建请求（Phase 4.1）。

    kpi_code 唯一（DB 层 unique 约束兜底）。status 默认 DRAFT；version 默认 v1.0；
    revision_count 默认 0，PUT 时由 service 自增。
    """

    kpi_code: str = Field(..., min_length=1, max_length=50)
    kpi_name: str = Field(..., min_length=1, max_length=200)
    business_definition: str | None = Field(default=None, max_length=4000)
    formula: str | None = Field(default=None, max_length=4000)
    numerator: str | None = Field(default=None, max_length=1000)
    denominator: str | None = Field(default=None, max_length=1000)
    grain: str | None = Field(default=None, max_length=100)
    time_grain: str | None = Field(
        default=None,
        max_length=20,
        description="P3 时间粒度：day|week|month|quarter|year（大小写不敏感，落库小写）",
    )
    unit: str | None = Field(default=None, max_length=50)
    data_source: str | None = Field(default=None, max_length=200)
    owner: str | None = Field(default=None, max_length=100)
    version: str | None = Field(default=None, max_length=20)
    status: KpiStatus = KpiStatus.DRAFT
    datasource_id: int = Field(..., ge=1, description="绑定的业务数据源 ID（FK → data_source.id）")
    metric_id: int | None = None
    grain_keys: list[str] | None = Field(
        default=None, description="结构化粒度键（业务人员可填，词汇有限）"
    )
    numerator_columns: list[str] | None = Field(
        default=None, description="分子列名数组（治理侧声明，对账用）"
    )
    denominator_columns: list[str] | None = Field(
        default=None, description="分母列名数组（治理侧声明，对账用）"
    )
    created_by: str | None = Field(default=None, max_length=50)
    semantic_keywords: list[str] | None = Field(
        default=None,
        description="L1 语义匹配关键词（自动晋升时由 question 提取）",
    )
    match_threshold: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="匹配阈值，默认 0.75",
    )

    @field_validator("semantic_keywords")
    @classmethod
    def _validateSemanticKeywords(cls, value: list[str] | None) -> list[str] | None:
        return _checkSemanticKeywords(value)

    @field_validator("time_grain")
    @classmethod
    def _validateTimeGrain(cls, value: str | None) -> str | None:
        return _checkTimeGrain(value)


class KpiCatalogUpdate(CamelModel):
    """KPI 业务目录更新请求。

    全部字段可选；exclude_unset 模式下未传字段不动。显式传 null 清空（前端
    清空表单依赖此契约，与 Phase 3.4 object_type 同模式）。
    """

    kpi_code: str | None = Field(default=None, max_length=50)
    kpi_name: str | None = Field(default=None, max_length=200)
    business_definition: str | None = Field(default=None, max_length=4000)
    formula: str | None = Field(default=None, max_length=4000)
    numerator: str | None = Field(default=None, max_length=1000)
    denominator: str | None = Field(default=None, max_length=1000)
    grain: str | None = Field(default=None, max_length=100)
    time_grain: str | None = Field(
        default=None,
        max_length=20,
        description="P3 时间粒度：day|week|month|quarter|year（显式 null = 清空）",
    )
    unit: str | None = Field(default=None, max_length=50)
    data_source: str | None = Field(default=None, max_length=200)
    owner: str | None = Field(default=None, max_length=100)
    version: str | None = Field(default=None, max_length=20)
    status: KpiStatus | None = Field(default=None, description="KPI 状态；显式传 null 会被 422 拒绝（NOT NULL 约束）")
    datasource_id: int | None = Field(default=None, ge=1, description="重绑数据源；显式传 null 解绑")
    metric_id: int | None = None
    semantic_keywords: list[str] | None = Field(
        default=None, description="L1 语义匹配关键词"
    )
    match_threshold: float | None = Field(
        default=None, ge=0.0, le=1.0, description="匹配阈值，默认 0.75"
    )
    grain_keys: list[str] | None = None

    @field_validator("semantic_keywords")
    @classmethod
    def _validateSemanticKeywords(cls, value: list[str] | None) -> list[str] | None:
        return _checkSemanticKeywords(value)
    numerator_columns: list[str] | None = None
    denominator_columns: list[str] | None = None

    @field_validator("time_grain")
    @classmethod
    def _validateTimeGrain(cls, value: str | None) -> str | None:
        return _checkTimeGrain(value)


class KpiCatalogRead(CamelModel):
    id: int
    kpi_code: str
    kpi_name: str
    business_definition: str | None = None
    formula: str | None = None
    numerator: str | None = None
    denominator: str | None = None
    grain: str | None = None
    time_grain: str | None = None
    unit: str | None = None
    data_source: str | None = None
    datasource_id: int | None = None
    owner: str | None = None
    version: str
    revision_count: int
    status: KpiStatus
    metric_id: int | None = None
    semantic_keywords: list[str] | None = None
    match_threshold: float = 0.75
    grain_keys: list[str] | None = None
    numerator_columns: list[str] | None = None
    denominator_columns: list[str] | None = None
    created_by: str | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None


class KpiDatasourceSuggestionRead(CamelModel):
    """P1a：KPI → 数据源绑定建议（只读提示，永不自动写入）。"""

    datasource_id: int
    name: str
    score: float
    reasons: list[
        Literal[
            "legacy_name_exact",
            "legacy_name_fuzzy",
            "legacy_table_exact",
            "ontology_table",
        ]
    ]


class KpiDatasourceBulkBindItem(CamelModel):
    """P0：批量绑定一行（kpi_code → datasource_id）。"""

    kpi_code: str = Field(..., min_length=1, max_length=50)
    datasource_id: int = Field(..., ge=1)


class KpiDatasourceBulkBindResultRow(CamelModel):
    """逐行结果：bound（已写入）/ skipped（已是该数据源）/ failed。"""

    row: int
    kpi_code: str
    status: Literal["bound", "skipped", "failed"]
    kpi_id: int | None = None
    datasource_id: int | None = None
    reason: str | None = None
    error: str | None = None


class KpiDatasourceBulkBindResult(CamelModel):
    total: int
    bound: int
    skipped: int
    failed: int
    results: list[KpiDatasourceBulkBindResultRow]


# ---------------------------------------------------------------------------
# KPI 治理看板（P4b/P5 Task 5）：admin 只读聚合
#
# 形状契约见 docs/superpowers/specs/2026-11-14-kpi-p4b-p5-design.md §2.3。
# 所有外部计数（audit_log / Milvus / Neo4j）都是 best-effort：取数失败时字段
# 降级为 None / 0 并附错误串，绝不让看板整体 500。
# ---------------------------------------------------------------------------


class KpiGovernanceKpiCounts(CamelModel):
    """KPI 按状态分布；``total`` = ``by_status`` 各桶之和。"""

    total: int
    by_status: dict[str, int] = Field(default_factory=dict)


class KpiGovernanceMetricCounts(CamelModel):
    """指标按执行来源 / 状态分布。

    ``by_execution_source`` 把 NULL 或空串统一归入 ``NONE`` 桶：运行时对二者
    都判定为 ``execution_source_missing``，看板沿用同一口径、不为缺失值另造
    新桶。
    """

    total: int
    by_execution_source: dict[str, int] = Field(default_factory=dict)
    by_status: dict[str, int] = Field(default_factory=dict)


class KpiGovernanceReconcile(CamelModel):
    """近 ``window_days`` 天 KPI 口径对账统计（来自 audit_log，best-effort）。

    ``pass_count`` **不是通过率，且会严重低估真实 pass**：P1 起
    ``recordReconcileResult`` 只在 findings 非空时落审计（避免噪声）⇒
    **干净 pass 不落库**；但 ``reconcileMetric`` 的 verdict 只取层 2，
    层 1/3 mismatch 会并入 findings 并置 ``degraded=True``，因此
    **degraded pass 会以 verdict='pass', degraded=true 落库**。该字段只表示
    「窗口内实际落库的 pass 行数」——只有 degraded pass 会落库（干净 pass 从不落库）。
    """

    window_days: int
    mismatch_count: int = 0
    # 只统计实际落库的 pass 行；只有 degraded pass 落库，干净 pass 从不落库，不代表 pass rate。
    pass_count: int = 0
    unknown_count: int = 0
    # 窗口内最近一条 verdict='mismatch' 的时间；无则 None（序列化为 ISO 串）。
    last_mismatch_at: datetime | None = None
    # 查询失败时的短错误串；正常为 None（失败不 500）。
    reconcile_error: str | None = None


class KpiGovernanceSyncHealth(CamelModel):
    """KPI 三库同步健康快照（PG / Milvus / Neo4j）。"""

    # PG 口径的已发布 KPI 数；同步健康整段失败时为 None。
    published_kpi_count: int | None = None
    milvus_kpi_count: int | None = None
    # 显式 alias：`to_camel` 对「数字后紧跟小写字母」会拆词
    # （neo4j_kpi_count → neo4JKpiCount），与设计稿/前端契约的
    # `neo4jKpiCount` 不符 ⇒ 必须钉住。
    neo4j_kpi_count: int | None = Field(
        default=None, alias="neo4jKpiCount"
    )
    # KPI 总数（来自 kpi_catalog，与三库取数是否成功无关）。
    kpi_total: int
    # 外部计数失败 / 整段失败时的短错误串；正常为 None。
    sync_health_error: str | None = None


class KpiGovernanceGates(CamelModel):
    """治理闸门开关快照（与运行时读取同源，未硬编码开关名）。"""

    publish_gate_enabled: bool
    tier_a_enabled: bool
    sync_enabled: bool


class KpiGovernanceRuntimeReason(CamelModel):
    """窗口内一条降级原因及其出现次数。"""

    reason: str
    count: int


class KpiGovernanceRuntime(CamelModel):
    """近 ``window_days`` 天 KPI 运行时分布（来自 ``kpi_runtime_event`` 审计流）。

    - ``by_tier``：实际服务的执行层（A / B / C / LEGACY）。Tier A 执行失败
      降级到 B 时按 **B** 记（看板不把降级掩盖成 A）。
    - ``degraded_reasons``：窗口内各降级原因计数，按次数倒序取前 N。
    - ``hit_rate``：``total / chat_answers`` —— KPI 执行路由问句占全部回答的
      比例（近似命中率；精确命中率口径见 50 条回归集，不在此处）。分母为 0
      时为 null。
    """

    window_days: int
    total: int
    by_tier: dict[str, int] = Field(default_factory=dict)
    degraded_reasons: list[KpiGovernanceRuntimeReason] = Field(
        default_factory=list
    )
    chat_answers: int = 0
    hit_rate: float | None = None
    runtime_error: str | None = None


class KpiGovernanceSummary(CamelModel):
    """治理看板聚合响应（admin only，只读）。"""

    kpis: KpiGovernanceKpiCounts
    metrics: KpiGovernanceMetricCounts
    reconcile: KpiGovernanceReconcile
    runtime: KpiGovernanceRuntime
    sync_health: KpiGovernanceSyncHealth
    gates: KpiGovernanceGates
    generated_at: datetime


class FeatureDefinitionCreate(CamelModel):
    """AI 特征定义创建请求（Phase 4.3）。

    owner 不在 DTO 中：由 actor.departments[0] 派生（entity_mapping 同模式），
    防止 client 任意声明 owner 越权。calculation_logic 必须是读业务库的单条
    只读 SELECT（service 层 _assert_read_only 校验）。
    """

    feature_name: str = Field(..., min_length=1, max_length=100)
    feature_alias: str | None = Field(default=None, max_length=200)
    feature_definition: str | None = Field(default=None, max_length=8000)
    entity_type: BusinessObjectCodeType
    calculation_logic: str = Field(..., min_length=1, max_length=8000)
    window_size: str | None = Field(default=None, max_length=20)
    refresh_frequency: FeatureRefreshFrequency = FeatureRefreshFrequency.DAILY
    unit: str | None = Field(default=None, max_length=50)
    version: str | None = Field(default=None, max_length=20)
    status: FeatureStatus = FeatureStatus.DRAFT
    is_enabled: bool = True
    datasource_id: int = Field(..., gt=0)


class FeatureDefinitionUpdate(CamelModel):
    """AI 特征定义更新请求。

    全部字段可选；exclude_unset 模式下未传字段不动。非空列传 null 视为不动
    （entity_mapping 的 _NON_NULL_UPDATE_FIELDS 同模式）。owner 不可改（不在 DTO）。
    """

    feature_name: str | None = Field(default=None, min_length=1, max_length=100)
    feature_alias: str | None = Field(default=None, max_length=200)
    feature_definition: str | None = Field(default=None, max_length=8000)
    entity_type: BusinessObjectCodeType | None = None
    calculation_logic: str | None = Field(default=None, min_length=1, max_length=8000)
    window_size: str | None = Field(default=None, max_length=20)
    refresh_frequency: FeatureRefreshFrequency | None = None
    unit: str | None = Field(default=None, max_length=50)
    version: str | None = Field(default=None, max_length=20)
    status: FeatureStatus | None = None
    is_enabled: bool | None = None
    datasource_id: int | None = Field(default=None, gt=0)


class FeatureDefinitionRead(CamelModel):
    id: int
    feature_name: str
    feature_alias: str | None = None
    feature_definition: str | None = None
    entity_type: BusinessObjectCodeType
    calculation_logic: str
    window_size: str | None = None
    refresh_frequency: FeatureRefreshFrequency
    unit: str | None = None
    owner: str | None = None
    version: str
    status: FeatureStatus
    is_enabled: bool
    datasource_id: int
    created_by: str | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None


class FeatureValueRead(CamelModel):
    """特征值读 DTO（Phase 4.3）。value / value_text 至少一者非空。"""

    id: int
    feature_id: int
    entity_key: str
    value: Decimal | None = None
    value_text: str | None = None
    valid_at: date
    computed_at: datetime


class FeatureQueryResponse(CamelModel):
    """按 feature_name 在线查询响应（Phase 4.4，外部消费契约）。

    valid_at 为实际返回值的有效期（请求缺省时为该特征最新窗口；
    无任何值时为占位今日 + 空 values，前端渲染空态）。
    """

    feature_name: str
    entity_type: BusinessObjectCodeType
    unit: str | None = None
    valid_at: date
    values: list[FeatureValueRead] = Field(default_factory=list)


# ===========================================================================
# Phase 5.3: Supplier 360° ADS 视图 DTO
# ===========================================================================


class Supplier360Profile(CamelModel):
    """供应商 360° 主数据块（Phase 5.3）。

    来源：entity_mapping.enterprise_code (e.g. SUP000001) + 各源系统 source_code。
    supplier_name（2026-11-25）：entity_mapping.name（MDM 全名）——前端结果卡
    头部展示「供应商 编码（企业键 …）+ 名称 + 分析结论」用。
    """

    enterprise_key: int = Field(..., description="企业统一代理键（MDM 主数据）")
    enterprise_code: str = Field(..., description="企业统一编码（如 SUP000001）")
    entity_type: BusinessObjectCodeType
    supplier_name: str | None = Field(default=None, description="供应商名称（MDM 全名，可空）")


class Supplier360Kpi(CamelModel):
    """单个特征 KPI 卡片（Phase 5.3）。

    对应 SUPPLIER_OTD_3M / SUPPLIER_DEFECT_RATE_3M / SUPPLIER_PRICE_VARIANCE_3M /
    SUPPLIER_RISK_SCORE 四类。value/value_text 至少一者非空（与 FeatureValueRead
    一致）；latest 为 false 表示特征已定义但尚无最新值（前端应展示「暂无数据」态）。
    """

    feature_name: str = Field(..., description="特征名（来自 feature_definition）")
    feature_alias: str | None = None
    value: Decimal | None = None
    value_text: str | None = None
    unit: str | None = None
    valid_at: date | None = None
    computed_at: datetime | None = None
    latest: bool = Field(default=False, description="True=已取到最新值，False=特征无值")


class Supplier360EntityCode(CamelModel):
    """供应商跨系统编码（Phase 5.3）。"""

    source_system: str
    source_code: str
    source_key: str
    match_rule: str


class Supplier360Read(CamelModel):
    """供应商 360° 视图响应（Phase 5.3，外部消费契约）。

    设计原则（plan §5.3）：
    - 不建新表，**实时聚合** entity_mapping + feature_value + （未来）DW ADS view
    - 任意子模块失败不影响整体响应（log warn + 该字段空值返回，前端按字段渲染）
    - kpis 默认拉 4 个 SUPPLIER 特征最新值；空值即「暂无数据」，不报错
    - entity_codes 来自 entity_mapping；为空表示该 supplier 尚未建立跨系统映射
    """

    profile: Supplier360Profile
    entity_codes: list[Supplier360EntityCode] = Field(default_factory=list)
    kpis: list[Supplier360Kpi] = Field(default_factory=list)
    fetched_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="后端聚合时间；前端可用作缓存命中判断",
    )


# ===========================================================================
# Phase 5.4: Supplier Risk Agent DTO
# ===========================================================================


class SupplierRiskKpiContribution(CamelModel):
    """单个 feature 在风险评估中的贡献度（Phase 5.4）。

    一一映射 supplier 360° 的 DEFAULT_SUPPLIER_FEATURES。passed=False 表示
    该 feature 触发违规（如 OTD < 阈值、DEFECT_RATE > 阈值）；note 给出
    「85% 低于阈值 90%」类的人类可读描述。
    """

    feature_name: str
    feature_alias: str | None = None
    value: str | None = None  # Decimal → string
    unit: str | None = None
    threshold: str | None = None  # 该 feature 在风险规则中的阈值
    passed: bool = Field(default=True, description="True=未触发违规，False=触发")
    note: str | None = None


class SupplierRiskRead(CamelModel):
    """供应商风险评估响应（Phase 5.4，外部消费契约）。

    设计原则（plan §5.4）：
    - 复用 Supplier360Profile（profile 来源不变；风险 Agent 不另查主数据）
    - 主路径：RISK_SCORE（0-1，越高越优）→ 直接映射 High/Medium/Low
    - Fallback：其他 3 个 feature 违规计数（≥2 → Medium，3 → High）
    - risk_points：默认 LLM 生成（自然语言 1-2 句）；LLM 不可用降级到模板
    - recommended_actions：按等级静态生成（不调 LLM，保持响应稳定）
    """

    profile: Supplier360Profile
    level: RiskLevel
    level_source: str = Field(
        ..., description="risk_score / fallback_composite / unknown"
    )
    contributions: list[SupplierRiskKpiContribution] = Field(default_factory=list)
    risk_points: str | None = None
    risk_points_source: str = Field(default="llm", description="llm / fallback_template")
    recommended_actions: list[str] = Field(default_factory=list)
    tokens_used: int = Field(default=0, ge=0, description="LLM 调用 token 数；fallback=0")
    prompt_tokens: int = Field(default=0, ge=0, description="LLM 调用 prompt token 数；fallback=0")
    completion_tokens: int = Field(default=0, ge=0, description="LLM 调用 completion token 数；fallback=0")
    cost: float = Field(default=0.0, ge=0.0, description="LLM 调用成本（USD，按 model config 单价）；fallback=0")
    llm_model_name: str | None = None
    fetched_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="后端聚合时间",
    )


class GraphTraversalHop(CamelModel):
    """一跳遍历记录（Phase 6.3，外部消费契约）。

    对应 ``traverseBusinessGraph`` 返回行：depth = 1..maxHops，
    起点固定为遍历起始实体（variable-length path 的每条行按末边展开）。
    """

    depth: int = Field(..., ge=1, description=MSG_SCHEMA_GRAPH_HOP)
    from_key: str
    from_code: str
    from_name: str | None = None
    from_type: str
    rel_type: str
    to_key: str
    to_code: str
    to_name: str | None = None
    to_type: str


class GraphTraversalRead(CamelModel):
    """多跳推理结果（Phase 6.3，外部消费契约）。

    - start：遍历起点（entityType + key，来自用户问句或 API 参数）
    - maxHops：实际遍历深度上限（1..5）
    - hops：逐跳展开的可达链（已按深度 + 终点 key 排序，不含起始节点自身）
    - reachableTypes：去重后的可达实体类型集合（快速摘要，前端徽标用）
    """

    start_key: str
    start_type: str
    max_hops: int = Field(..., ge=1)
    hops: list[GraphTraversalHop] = Field(default_factory=list)
    reachable_types: list[str] = Field(default_factory=list)
    fetched_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="遍历执行时间",
    )


class FeatureComputeResult(CamelModel):
    """单特征计算结果（Phase 4.3）。rows = 落库/覆盖的特征值行数。"""

    feature_id: int
    rows: int


class FeatureComputeBatchResult(CamelModel):
    """批量计算汇总（Phase 4.3）。"""

    results: list[FeatureComputeResult]
    total_rows: int


class OntologyJoinCreate(CamelModel):
    model_config = ConfigDict(extra="forbid")

    source_class_id: int
    source_columns: list[str] = Field(..., min_length=1)
    target_class_id: int
    target_columns: list[str] = Field(..., min_length=1)
    join_type: str = Field(default="INNER", max_length=10)
    relation_type: str = Field(default="business", max_length=20)
    description: str | None = Field(default=None, max_length=1000)


class OntologyJoinRead(CamelModel):
    id: int
    source_class_id: int
    source_columns: list[str]
    target_class_id: int
    target_columns: list[str]
    join_type: str
    relation_type: str
    description: str | None = None
    join_key: str
    created_by: str | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None


class OntologyJoinUpdate(CamelModel):
    join_type: str | None = None
    relation_type: str | None = None
    description: str | None = None


class OntologyRelationCreate(CamelModel):
    """创建本体「类 × 类」语义关系。relation_type 取值由 service 校验 ClassRelationType。"""

    model_config = ConfigDict(extra="forbid")

    source_class_id: int
    target_class_id: int
    relation_type: str = Field(..., max_length=30)
    description: str | None = Field(default=None, max_length=1000)


class OntologyRelationRead(CamelModel):
    id: int
    source_class_id: int
    target_class_id: int
    relation_type: str
    description: str | None = None
    created_by: str | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None


class RelationBackfillResult(CamelModel):
    """一键补关系结果：join 全量入图数 + X3 外键 ref_class_id 补全数。"""

    synced_joins: int
    backfilled_references: int


# ===== Ontology Batch Relation Engine（通用批量关系引擎） =====

# 冲突策略：skip=已存在则跳过；overwrite=已存在则覆盖可更新字段（源/目标/列是身份）
OnConflictPolicy = Literal["skip", "overwrite"]


class InferredJoin(CamelModel):
    """共享列推断出的 join 候选（落库前只读描述；来源区分命名约定/共享列）。"""

    source_class_id: int
    source_class_name: str
    source_columns: list[str]
    target_class_id: int
    target_class_name: str
    target_columns: list[str]
    relation_type: str = "foreign_key"
    inferred_by: str = "name_convention"  # name_convention | shared_column


class RelationManifest(CamelModel):
    """批量关系清单：joins + relations（与单条创建 schema 一一对应）。"""

    model_config = ConfigDict(extra="forbid")

    joins: list[OntologyJoinCreate] = Field(default_factory=list)
    relations: list[OntologyRelationCreate] = Field(default_factory=list)


class BatchRowError(CamelModel):
    """清单单行的错误（index 为该清单内 0-based 行序；message 为原因）。"""

    index: int
    message: str


class BatchCounts(CamelModel):
    """join/relations 批量应用计数（含行级错误，不 fail-fast）。"""

    created: int = 0
    skipped: int = 0
    overwritten: int = 0
    errors: list[BatchRowError] = Field(default_factory=list)


class GraphSyncResult(CamelModel):
    """syncGraph 本体入图统计（Neo4j 节点/边数）。"""

    classes: int = 0
    properties: int = 0
    has_property_edges: int = 0
    reference_edges: int = 0


class BatchRelationRequest(CamelModel):
    """批量关系引擎请求：可任选其一或多个动作；对已存在关系可选覆盖/跳过。"""

    model_config = ConfigDict(extra="forbid")

    sync_graph: bool = False
    infer_joins: bool = False
    apply_manifest: bool = False
    on_conflict: OnConflictPolicy = "skip"
    manifest: RelationManifest | None = None

    @model_validator(mode="after")
    def _validateAtLeastOneAction(self) -> BatchRelationRequest:
        if not (self.sync_graph or self.infer_joins or self.apply_manifest):
            raise ValueError(
                "batch requires at least one action: syncGraph | inferJoins | applyManifest"
            )
        if self.apply_manifest and self.manifest is None:
            raise ValueError("applyManifest requires a non-null manifest")
        return self


class BatchRelationResult(CamelModel):
    """批量关系引擎结果（执行或只读预览共用；不可变计数，Neo4j 失败不阻断 PG）。

    warnings（导入闸门，2026-09-18 孤岛事故产物）：批量执行后扫描出的
    「有 FK 语义列但零 JOIN 边」类清单——不阻断，提示补边。
    """

    sync_graph: GraphSyncResult | None = None
    inferred_joins: list[InferredJoin] = Field(default_factory=list)
    joins: BatchCounts = Field(default_factory=BatchCounts)
    relations: BatchCounts = Field(default_factory=BatchCounts)
    warnings: list[str] = Field(default_factory=list)


class IsolatedClass(CamelModel):
    """零 JOIN 边的本体类（孤岛），标注数仓分层与 FK 语义列。"""

    class_id: int
    class_name: str
    source_table: str | None
    layer: str
    fk_like_columns: list[str] = Field(default_factory=list)


class DeadEdge(CamelModel):
    """值域探针判定为死的 JOIN 边（重叠率 0，含任一侧空列）。"""

    join_id: int
    join_index: int
    source_class: str
    source_column: str
    target_class: str
    target_column: str
    overlap_ratio: float
    source_distinct: int
    target_distinct: int


class JoinHealthReport(CamelModel):
    """GET /ontology/health/joins 报告：孤岛清单 +（可选）死边清单。"""

    total_classes: int
    total_joins: int
    isolated: list[IsolatedClass] = Field(default_factory=list)
    dead_edges: list[DeadEdge] | None = None


class OntologyCsvParseResult(CamelModel):
    """CSV 清单解析结果：manifest（按类名反解 id）+ 行级错误（Excel 友好）。"""

    manifest: RelationManifest = Field(default_factory=RelationManifest)
    errors: list[BatchRowError] = Field(default_factory=list)


class OntologySearchResult(CamelModel):
    id: int
    type: str = Field(..., description="class|property|metric")
    name: str
    alias: str | None = None
    description: str | None = None
    score: float


# ===== DataSource (Phase 3) =====


def _normalizeRoleCodesShared(v: object) -> object:
    """``visible_roles`` 归一（**读路径专用**）：逗号串 → 列表；``None`` / 已是 list 原样放行。

    为什么需要这道归一（**读路径会炸**）：ORM 列 ``data_source.visible_roles``
    是**逗号串**（VARCHAR(512)，与 ``menu_config.roles`` 同构），而 DTO 声明的是
    ``list[str]``。读路径 ``DataSourceRead.model_validate(orm)`` 拿到的就是那个
    字符串 ⇒ pydantic v2 不接受 ``str → list`` ⇒ 一旦有行非 NULL，数据源
    列表/详情接口就 500（``Input should be a valid list``）。

    ⚠️ **只用于读路径**（``DataSourceRead``）。写路径（``DataSourceCreate`` /
    ``DataSourceUpdate``）**只收数组** —— 收逗号串会让 OpenAPI 声明的
    ``array`` 与实际接受的 ``string`` 不一致，且 ``""`` 会被 split 成 ``[]``
    ⇒ 落库 NULL = **全员可见**（静默放大权限）。写路径见 ``_rejectRoleCodesString``。

    写路径方向相反：JSON 进来的是数组，落库要逗号串 ⇒ 由 service 层用
    ``join_role_codes`` 转（见 ``datasource_service.create/update``）。
    """
    if isinstance(v, str):
        return parse_role_codes(v)
    return v


def _rejectRoleCodesString(v: object) -> object:
    """写路径守卫：``visibleRoles`` **只接受数组**，收到逗号串直接报错。

    为什么不给写路径也做 str→list 归一（2026-12-08 批 6 T3 收口）：
    - OpenAPI 声明的是 ``array`` ⇒ 收 string 属于**契约外输入**；
    - 归一会让 ``""`` 变成 ``[]`` ⇒ 落库 NULL ⇒ **全员可见** —— 一个拼写错误
      直接放大成权限放大（静默、且方向危险）。

    ⇒ 明确 422 + 清晰文案，把「逗号串」的用法挡在边界上。
    """
    if isinstance(v, str):
        raise ValueError(
            "visibleRoles 必须是角色码数组（如 [\"admin\", \"buyer\"]），"
            "不接受逗号分隔字符串"
        )
    return v


class DataSourceCreate(CamelModel):
    name: str = Field(..., min_length=1, max_length=100, description=MSG_SCHEMA_DATASOURCE_NAME)
    type: DataSourceType = Field(..., description="mysql | postgresql | oracle")
    host: str = Field(..., min_length=1, max_length=255)
    port: int = Field(..., ge=1, le=65535)
    database_name: str = Field(..., min_length=1, max_length=100, description=MSG_SCHEMA_DATASOURCE_DATABASE)
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, description=MSG_SCHEMA_DATASOURCE_PASSWORD_PLAIN)
    description: str | None = None
    is_active: bool = True
    is_default: bool = False
    # Oracle 版本，用于确定 SQL 分页语法；None 表示由系统自动判断（默认 12c 及以上用 FETCH FIRST）
    oracle_version: str | None = Field(default=None, description=MSG_SCHEMA_DATASOURCE_ORACLE_VERSION_FULL)
    visible_roles: list[str] | None = Field(
        default=None,
        description="可见角色码列表；None/空 = 全员可见；admin 恒可见全部",
    )

    @field_validator("visible_roles", mode="before")
    @classmethod
    def _rejectVisibleRolesString(cls, v):
        return _rejectRoleCodesString(v)


class DataSourceUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    type: DataSourceType | None = None
    host: str | None = Field(default=None, min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    database_name: str | None = Field(default=None, min_length=1, max_length=100)
    username: str | None = Field(default=None, min_length=1, max_length=100)
    password: str | None = Field(default=None, description=MSG_SCHEMA_DATASOURCE_PASSWORD_KEEP)
    description: str | None = None
    is_active: bool | None = None
    is_default: bool | None = None
    oracle_version: str | None = Field(default=None, description=MSG_SCHEMA_DATASOURCE_ORACLE_VERSION)
    visible_roles: list[str] | None = Field(
        default=None,
        description="可见角色码列表；None/空 = 全员可见；admin 恒可见全部",
    )

    @field_validator("visible_roles", mode="before")
    @classmethod
    def _rejectVisibleRolesString(cls, v):
        return _rejectRoleCodesString(v)


class DataSourceRead(CamelModel):
    id: int
    name: str
    type: DataSourceType
    host: str
    port: int
    database_name: str
    username: str
    description: str | None = None
    is_active: bool
    is_default: bool
    oracle_version: str | None = Field(default=None, description=MSG_SCHEMA_DATASOURCE_ORACLE_VERSION)
    visible_roles: list[str] | None = Field(
        default=None,
        description="可见角色码列表；None/空 = 全员可见；admin 恒可见全部",
    )
    table_acl_enabled: bool = Field(
        default=False,
        description="表级权限开关（0201）；true ⇒ 按 data_permission_grant 过滤",
    )

    @field_validator("visible_roles", mode="before")
    @classmethod
    def _normalizeVisibleRoles(cls, v):
        return _normalizeRoleCodesShared(v)

    @field_validator("table_acl_enabled", mode="before")
    @classmethod
    def _defaultTableAclEnabled(cls, v):
        """ORM 属性为 None ⇒ 按 DB 的 ``NOT NULL DEFAULT false`` 读作 False。

        ⚠️ 为什么需要：SQLAlchemy 的列默认值在 **flush 时**才落到实例上 ⇒
        内存里刚 new 出来（尚未 flush）的 ``DataSource`` 实例上，
        ``table_acl_enabled`` 是 **None**（不是 False）。而 pydantic 的
        ``Field(default=False)`` 只在属性**缺失**时生效，属性**存在且为 None**
        会直接报 ``bool_type`` 校验错 ⇒ 读路径 500。

        DB 侧该列是 ``NOT NULL DEFAULT false``（0201 迁移）⇒ 库里的行永远不是
        NULL ⇒ 「读到 None」只可能来自未 flush 的内存对象 ⇒ 按 DB 默认读作
        False 与库口径完全一致（不是把 None 猜成 True —— 那会让 ACL 意外收紧）。
        """
        return False if v is None else v

    created_by: str | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None


class DataSourceTestRequest(CamelModel):
    type: DataSourceType
    host: str = Field(..., min_length=1, max_length=255)
    port: int = Field(..., ge=1, le=65535)
    database_name: str = Field(..., min_length=1, max_length=100)
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1)


class DataSourceTestResponse(CamelModel):
    success: bool
    message: str
    # 服务端版本（best-effort 探测，如 "19.0.0.0.0" / "8.0.46"）；连接失败或驱动
    # 未回填时为 None。落库策略见 DataSourceService.create/update（只在为空时填充）。
    server_version: str | None = None


# ===== Schema 自动发现（Phase 5.7）=====


class ColumnSchemaRead(CamelModel):
    column_name: str
    data_type: str
    # 必填：nullable 缺失说明数据字典返回形状异常，fail-fast 而非静默默认
    nullable: bool
    # 字段注释（feat-ontology-import-comment）：Oracle ALL_COL_COMMENTS、PG pg_description、
    # MySQL information_schema.columns.column_comment。无注释时为 None，老 schema_cache JSON
    # 缺该字段自动取默认值（None），向后兼容。导入时作为 ontology_property.description
    # 的最高优先级来源（高于 LLM 增强）。
    comment: str | None = None
    # 列精度 / 长度（WP-ONT-AI A2a，L-9）：`data_type` 只带**类型名**（"NUMBER" /
    # "VARCHAR"）⇒ NUMBER(10,2) 与 NUMBER(10,4)、VARCHAR(10) 与 VARCHAR(50) 在旧口径下
    # **不可区分** ⇒ 采集出的快照逐字相同 ⇒ 内容哈希相同 ⇒ 发现引擎看不见「精度 / 长度
    # 变了」这类变更。三个字段各自独立（**不拼进 data_type**）⇒ 可分别判「类型变了」
    # 与「精度变了」。采集不到时为 None（老 schema_cache JSON 缺该键自动取默认值 ⇒
    # 向后兼容；0 与「未定义」语义不同 ⇒ 不用 0 兜底）。
    numeric_precision: int | None = None
    numeric_scale: int | None = None
    character_max_length: int | None = None


class ForeignKeySchemaRead(CamelModel):
    column_name: str
    ref_table: str
    ref_column: str


class TableSchemaRead(CamelModel):
    table_name: str
    owner: str = ""
    columns: list[ColumnSchemaRead] = Field(default_factory=list)
    primary_keys: list[str] = Field(default_factory=list)
    foreign_keys: list[ForeignKeySchemaRead] = Field(default_factory=list)
    # 表注释（feat-ontology-import-comment）：Oracle ALL_TAB_COMMENTS、PG pg_description、
    # MySQL information_schema.tables.table_comment。无注释时为 None。导入时作为
    # ontology_class.description 的最高优先级来源（高于 LLM 增强）。
    comment: str | None = None


class SchemaIntrospectResponse(CamelModel):
    tables: list[TableSchemaRead] = Field(default_factory=list, description=MSG_SCHEMA_DATASOURCE_SCHEMA_TABLES)
    cached_at: datetime = Field(..., description=MSG_SCHEMA_DATASOURCE_SCHEMA_CACHED_AT)


# ===== 本地导入规则（local import）=====

# 默认表名黑名单：排除日志表与临时表（匹配 tmp_/temp_ 前缀另行由 include_temp_tables 控制）。
DEFAULT_TABLE_NAME_BLACKLIST_PATTERNS: list[str] = [r"^log$", r"^log_", r"_log$"]

# 表名黑名单正则防护上限：封顶数量与单项长度，避免恶意 pattern 撑爆正则求值（ReDoS）。
_NAME_BLACKLIST_MAX_PATTERNS = 20
_NAME_BLACKLIST_PATTERN_MAX_LEN = 100


def _validateNameBlacklistPatterns(value: list[str]) -> list[str]:
    """校验表名黑名单正则：数量/长度封顶 + re.compile 合法性（防 ReDoS 与 500）。

    该字段由客户端经 ImportPreviewRequest.rules.tableFilter 直接提供，
    非法 pattern 在 DTO 边界即抛 ConfigError（→ HTTP 400），不流入规则引擎。
    """
    if len(value) > _NAME_BLACKLIST_MAX_PATTERNS:
        raise ConfigError(f"name_blacklist_patterns 最多 {_NAME_BLACKLIST_MAX_PATTERNS} 项")
    for pattern in value:
        if len(pattern) > _NAME_BLACKLIST_PATTERN_MAX_LEN:
            raise ConfigError(
                f"name_blacklist_patterns 单项最长 {_NAME_BLACKLIST_PATTERN_MAX_LEN} 字符"
            )
        try:
            re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            raise ConfigError(f"表名黑名单正则非法: {pattern!r}（{exc}）") from exc
    return value

# 默认类型映射：key 为规范化后的 DB 类型（大写、无参数），value 为 DataType 枚举值。
DEFAULT_TYPE_MAPPINGS: dict[str, str] = {
    "NUMBER(p=0,s=0)": "INT",
    "NUMBER": "DECIMAL",
    "INT": "INT",
    "INTEGER": "INT",
    "BIGINT": "INT",
    "SMALLINT": "INT",
    "TINYINT": "INT",
    "DECIMAL": "DECIMAL",
    "NUMERIC": "DECIMAL",
    "FLOAT": "DECIMAL",
    "DOUBLE": "DECIMAL",
    "REAL": "DECIMAL",
    "VARCHAR": "STRING",
    "VARCHAR2": "STRING",
    "NVARCHAR": "STRING",
    "NCHAR": "STRING",
    "CHAR": "STRING",
    "TEXT": "STRING",
    "CLOB": "STRING",
    "DATE": "DATETIME",
    "TIMESTAMP": "DATETIME",
    "DATETIME": "DATETIME",
    "BOOLEAN": "BOOLEAN",
    "BOOL": "BOOLEAN",
    "BIT": "BOOLEAN",
}


class TableFilterRules(CamelModel):
    """导入时的表过滤规则。"""

    # 是否包含临时表（tmp_/temp_/# 前缀）；默认 False 即排除。
    include_temp_tables: bool = False
    # 表名黑名单正则（大小写不敏感，re.search 语义）。
    #
    # 由客户端经 ImportPreviewRequest.rules.tableFilter 提供；缺省时回落到
    # DEFAULT_TABLE_NAME_BLACKLIST_PATTERNS。ReDoS 防护：字段校验器
    # _validateNameBlacklistPatterns 在 DTO 边界封顶数量/长度并做 re.compile 校验，
    # 非法 pattern 直接 400 拒绝，避免灾难性回溯与未捕获 re.error 导致的 500。
    name_blacklist_patterns: list[str] = Field(
        default_factory=lambda: list(DEFAULT_TABLE_NAME_BLACKLIST_PATTERNS)
    )

    _check_blacklist = field_validator("name_blacklist_patterns")(_validateNameBlacklistPatterns)


class TypeMappingRules(CamelModel):
    """导入时的 DB 类型 -> DataType 映射规则。"""

    # 规范化后的 DB 类型（大写、无参数）-> DataType 枚举值。
    mappings: dict[str, str] = Field(default_factory=lambda: dict(DEFAULT_TYPE_MAPPINGS))


class LlmEnhanceOptions(CamelModel):
    """本地导入时 LLM 语义增强选项。"""

    generate_aliases: bool = True
    generate_descriptions: bool = True
    detect_enums: bool = True
    suggest_filters: bool = True


class JoinInferenceRules(CamelModel):
    """关联关系推断开关。

    - infer_declared_fk：按数据字典声明的外键生成 join（PG/MySQL/Oracle 声明 FK）。
    - infer_name_convention：按列名约定推断 Sage X3（THBI）引用边。THBI 不声明
      任何 FK/PK 约束，schema 缓存 primary_keys/foreign_keys 为空，只有列名约定
      能还原主数据/单据头引用（ITMREF_0 → ITMMASTER 等）。对无约定列的小写库
      无匹配，保持空。注册表见 services/join_inference.py。
    """

    infer_declared_fk: bool = True
    infer_name_convention: bool = True


class ImportRuleConfig(CamelModel):
    """本地导入规则配置：表过滤 + 类型映射 + LLM 增强 + 关联推断。"""

    table_filter: TableFilterRules = Field(default_factory=TableFilterRules)
    type_mapping: TypeMappingRules = Field(default_factory=TypeMappingRules)
    llm_enhance_options: LlmEnhanceOptions = Field(default_factory=LlmEnhanceOptions)
    join_inference: JoinInferenceRules = Field(default_factory=JoinInferenceRules)


class ConflictType(StrEnum):
    """导入冲突类型：类（表级）或属性（列级）。

    CLASS_TOMBSTONED（fix-class-tombstone-restore）：同名软删除墓碑占位。
    预览期显式提示用户先到本体管理页恢复；执行期仍由 createClass 的占名
    校验兜底（避免同名双活类）。
    """

    CLASS = "class"
    PROPERTY = "property"
    CLASS_TOMBSTONED = "class_tombstoned"


class ImportConflict(CamelModel):
    """本地导入时，建议的类/属性与既有本体的冲突。"""

    type: ConflictType = Field(..., description="冲突类型：class | property | class_tombstoned")
    # 类冲突时 source_table 恒为**提议的那张表**（= 冲突落点，前端据此定位要禁勾/提示的行），
    # 而 existing_name 是**占用者**的类名（可能与 proposed_name 不同：唯一约束只认 class_name）。
    source_table: str | None = Field(default=None, description="冲突涉及的源表名（类冲突=提议的那张表）")
    source_column: str | None = Field(default=None, description="冲突涉及的源列名（仅属性冲突）")
    existing_id: int = Field(..., description="既有本体类/属性的 id")
    existing_name: str | None = Field(default=None, description="既有本体类/属性名称")
    proposed_name: str | None = Field(default=None, description="建议的类/属性名称")
    # 仅 CLASS_TOMBSTONED 时填充：墓碑的 valid_to 时间戳，方便前端渲染「已于 X 软删除」
    existing_valid_to: datetime | None = Field(default=None, description="既有本体类的 valid_to（仅墓碑冲突）")
    # fix-import-tombstone-name-guard：**类名**被占（True）还是仅源表相同（False）。
    # True ⇒ createClass 必然拒（它只按 class_name 判重，活类/墓碑一视同仁）
    #        ⇒ 前端必须禁勾并说明；False ⇒ 类名没被占 ⇒ 导入其实能成功 ⇒ 只提示不禁勾。
    # ⚠️ 活类占名同样禁勾：只按「冲突类型是不是墓碑」判定会漏掉活类占名，
    #    那一行注定在执行期失败，却要等失败才知道。
    # ⚠️ 缺省取 **None（三态）而非 False**：若某个 producer 忘了填这个字段，
    #    False 会被前端读成「仅撞表 ⇒ 类名没被占」⇒ 文案说错（「同源表有软删除类」）
    #    ⇒ None 走「未判定」文案（需在执行期确认）⇒ **fail-safe**。
    name_collision: bool | None = Field(
        default=None,
        description="冲突是否源于类名被占（True）还是仅源表相同（False）；None = 未判定",
    )
    # 处置动作：skip（默认，保留既有）| overwrite（覆盖）| rename（改名新建）
    action: str = "skip"


class ProposedProperty(CamelModel):
    """本地导入建议的属性。"""

    source_column: str
    property_name: str
    property_alias: str | None = None
    description: str | None = None
    data_type: str
    is_primary_key: bool = False
    is_foreign_key: bool = False
    enum_values: list[str] | None = None


class ProposedClass(CamelModel):
    """本地导入建议的类。"""

    source_table: str
    class_name: str
    class_alias: str | None = None
    description: str | None = None
    properties: list[ProposedProperty] = Field(default_factory=list)
    is_selected: bool = True


class ProposedJoin(CamelModel):
    """本地导入建议的关联关系。"""

    source_table: str
    source_columns: list[str]
    target_table: str
    target_columns: list[str]
    join_type: str = "INNER"
    relation_type: str = "foreign_key"
    is_selected: bool = True
    # 推断来源，供前端预览标注：declared_fk | name_convention；旧响应为 None。
    inferred_by: str | None = Field(
        default=None,
        description="关联推断来源：declared_fk（声明外键）| name_convention（列名约定）",
    )


class ImportPreviewRequest(CamelModel):
    """本地导入预览请求。"""

    rules: ImportRuleConfig = Field(default_factory=ImportRuleConfig)
    # 表名白名单：非空时预览只返回命中该列表的表（用于超大 schema 分批导入）。
    # 与 rules.table_filter 是 AND 关系：先按规则过滤，再仅保留白名单命中的表。
    selected_tables: list[str] | None = None
    # 可选：按表限制参与导入的属性列子集 {表名: [列名]}；省略表示全列。
    # 单表「只导入部分属性」场景用（列名匹配大小写不敏感，未知列忽略）。
    selected_columns: dict[str, list[str]] | None = Field(
        default=None,
        description="按表限制预览的属性列子集，如 {\"PORDERQ\": [\"POHNUM_0\", \"QTYUOM_0\"]}",
    )
    # 可选：内省目标 Oracle owner 命名空间（如 THBI）；缺省取连接用户默认 owner。
    # 仅影响表来源（schema 缓存键）；本体 source_table 仍存裸表名。
    # 字段名取 schema_name 避免与 BaseModel/CamelModel 的 schema 属性冲突；
    # JSON 契约仍为 schema（显式 alias 覆盖 camelCase 生成器）。
    schema_name: str | None = Field(
        default=None,
        alias="schema",
        description="要预览的 Oracle owner 命名空间（如 THBI）；缺省连接用户默认 owner",
    )


class FilterSuggestions(CamelModel):
    """本地导入的表过滤建议。"""

    recommended_blacklist_patterns: list[str] = Field(default_factory=list)
    excluded_tables: list[str] = Field(default_factory=list)


class LlmUsageInfo(CamelModel):
    """本地导入 LLM 用量信息。"""

    model_name: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0


class ImportPreviewResponse(CamelModel):
    """本地导入预览响应。"""

    datasource_id: int
    proposed_classes: list[ProposedClass] = Field(default_factory=list)
    proposed_joins: list[ProposedJoin] = Field(default_factory=list)
    conflicts: list[ImportConflict] = Field(default_factory=list)
    filter_suggestions: FilterSuggestions = Field(default_factory=FilterSuggestions)
    llm_usage: LlmUsageInfo = Field(default_factory=LlmUsageInfo)


class ConflictResolution(CamelModel):
    """本地导入冲突处置。"""

    type: str
    existing_id: int
    action: str  # skip | overwrite | rename
    new_name: str | None = None


class ImportExecuteRequest(CamelModel):
    """本地导入执行请求。"""

    confirmed_classes: list[ProposedClass]
    confirmed_joins: list[ProposedJoin]
    conflict_resolutions: list[ConflictResolution] = Field(default_factory=list)
    sync_embeddings: bool = True


class ImportErrorInfo(CamelModel):
    """本地导入执行错误项。"""

    type: str
    name: str
    message: str


class ImportExecuteResponse(CamelModel):
    """本地导入执行响应。"""

    success: bool = True
    created_classes: int = 0
    created_properties: int = 0
    created_joins: int = 0
    skipped_conflicts: int = 0
    overwritten_conflicts: int = 0
    errors: list[ImportErrorInfo] = Field(default_factory=list)


class MissingColumnRead(CamelModel):
    """本体系引用的、在当前数据源实际 schema 中已不存在的字段。"""

    table: str = Field(..., description="本体系引用的表（source_table）")
    column: str = Field(..., description="本体系引用的列（source_column）")


class OntologyDriftReport(CamelModel):
    """本体表/列 vs 数据源 schema 缓存的漂移报告（2-4）。

    表本身缺失时只计入 missing_tables，不重复计入 missing_columns；
    missing_columns 仅针对"表存在但列缺失"。schema_cached=false 表示尚未 introspect，
    报告为空不代表干净（无实际 schema 可对照）。
    """

    datasource_id: int = Field(..., description="数据源 id")
    has_drift: bool = Field(..., description="是否存在表/列漂移")
    schema_cached: bool = Field(..., description="该数据源是否已有 schema 缓存可对照")
    checked_tables: int = Field(..., description="被校验的本体系引用表数量（有 source_table 的类）")
    missing_tables: list[str] = Field(default_factory=list, description="已不存在的表")
    missing_columns: list[MissingColumnRead] = Field(default_factory=list, description="已不存在的字段")


# ===== NL2SQL 术语字典 =====


class TermDictionaryCreate(CamelModel):
    term: str = Field(..., min_length=1, max_length=100)
    # 词条全文会注入每个用户每次 NL2SQL 计划的 prompt（无分页、无截断），
    # 限长防止存储型 DoS / prompt 膨胀。
    definition: str = Field(..., min_length=1, max_length=2000)
    mapped_class_name: str | None = Field(default=None, max_length=100)
    mapped_property_name: str | None = Field(default=None, max_length=100)
    formula_hint: str | None = Field(default=None, max_length=2000)


class TermDictionaryCandidateCreate(TermDictionaryCreate):
    """**候选**提交（待审）：确认前**不进 prompt**。

    ``evaluation_ref`` 是候选提出的**评测依据**（如 ONT-06 的 C11 用例编号），
    可空（确认发布时另需绑定发布侧的评测编号）。
    """

    evaluation_ref: str | None = Field(default=None, max_length=128)


class TermDictionaryConfirm(CamelModel):
    """授权确认（发布）：**必须**绑定评测编号（发布与评测留痕同生）。"""

    evaluation_ref: str = Field(..., min_length=1, max_length=128)
    note: str | None = Field(default=None, max_length=2000)


class TermDictionaryReject(CamelModel):
    """拒绝候选（附说明）。"""

    note: str | None = Field(default=None, max_length=2000)


class TermDictionaryRollback(CamelModel):
    """回滚到上一已发布版本（附说明）。"""

    term: str = Field(..., min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=2000)


class TermDictionaryRead(CamelModel):
    id: int
    term: str
    definition: str
    mapped_class_name: str | None = None
    mapped_property_name: str | None = None
    formula_hint: str | None = None
    created_by: str | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None
    # 治理字段（迁移 0224）：状态机 / 版本 / 生效窗口 / 评测编号 / 留痕。
    status: str = "APPROVED"
    version: int = 1
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    evaluation_ref: str | None = None
    submitted_by: str | None = None
    submitted_at: datetime | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    superseded_by_id: int | None = None


# ===== Chat / NL2SQL (Phase 4) =====


class HistoryMessage(CamelModel):
    """历史对话消息（客户端回传最近若干轮）。"""

    role: str = Field(..., description="user | assistant")
    content: str


class ChatRequest(CamelModel):
    sessionId: str = Field(..., min_length=1, max_length=64)
    question: str = Field(..., min_length=1, max_length=2000)
    datasourceId: int
    history: list[HistoryMessage] = Field(default_factory=list, description=MSG_SCHEMA_CHAT_HISTORY)
    # 指定使用的模型 ID；None 表示自动（由 router 根据问题内容路由）
    modelId: int | None = Field(default=None, description=MSG_SCHEMA_CHAT_MODEL_ID)
    # 用户显式指定的图表类型；None 表示由系统按数据形状自动推荐
    chartType: ChartType | None = Field(default=None, description=MSG_SCHEMA_CHAT_CHART_TYPE_EXPLICIT)
    # 续跑（spec §7）：非空时执行链路复用这个 run 而不是新建（Task 7 的路由填）。
    # 起始步不从这里传 —— 唯一事实来源是 multi_step_run.current_step_idx。
    #
    # 类型钉成 `uuid.UUID` 而非 `str`：这是**公开入参**，非 UUID 形态必须在边界被
    # Pydantic 拦成 422，不能漏到服务层再抛未捕获的 ValueError(500)。
    # `_beginRunForRequest` 另有一层领域 ValidationError 兜底（纵深防御）。
    resumeRunId: uuid.UUID | None = Field(default=None, description="续跑：复用既有的 multi-step run")


class DocQaRequest(CamelModel):
    """文档问答请求（与 ChatRequest 解耦）。"""

    session_id: str = Field(..., min_length=1, max_length=64)
    question: str = Field(..., min_length=1)
    top_k: int = Field(default=8, ge=1, le=20)
    security_level: str | None = None
    document_type: str | None = None
    model_id: int | None = None


class ExtractedEntities(CamelModel):
    """从用户问题中抽取的结构化查询实体（best-effort，任一字段可为空）。"""

    dimension: str | None = Field(default=None, description=MSG_SCHEMA_CHAT_DIMENSION)
    metric: str | None = Field(default=None, description=MSG_SCHEMA_CHAT_METRIC)
    chartType: ChartType | None = Field(default=None, description=MSG_SCHEMA_CHAT_CHART_TYPE_EXTRACTED)


class StepResultRead(CamelModel):
    """多步查询中单个子步骤的执行结果（响应 + 流式事件共享）。"""

    step_index: int
    description: str
    sub_question: str
    sql: str | None = None
    data: list[dict] | None = None
    summary: str = ""
    error: str | None = None
    # 该步自己的图（决策引擎按该步的 plan/列/数据选出）；失败步骤为 None。
    # 与 ChatResponse.chartType/chartOption 同口径（CamelModel 出 chartType/chartOption）。
    chart_type: ChartType | None = None
    chart_option: dict | None = None
    # 该步的 NL2SQL 查询计划（供前端 QueryPlanCard 渲染）；失败/汇总步骤为 None。
    query_plan: dict | None = None
    # 可视化输出策略：图之外的明细表负载 + 为什么这么画的判断依据（前端 i18n）。
    # 失败步骤为 None；visual_rationale 形状 {"code": str, "params": dict}，
    # params.kind 是枚举真值（如 "bar"），不是 "ChartType.BAR"。
    table_option: dict | None = None
    visual_rationale: dict | None = None


class AgentSuggestion(CamelModel):
    """Chat 未指名 Agent 建议卡片（Phase 7 G4）。

    中置信（0.4 ≤ confidence < 0.7）语义路由命中时，随 QUERY/NEW_QUERY 响应
    附带，前端渲染「建议使用 X Agent」卡片；高置信（≥ 0.7）直接 AGENT_RUN，
    不附带此字段。
    """

    recommended_agent_code: str
    confidence: float
    reason: str


@dataclass(frozen=True)
class SemanticState:
    """通道 1 规则抽取的语义快照（v3.1 A7 级联架构契约，B5 依赖）。

    B5 继承逻辑只读本字段，不再散读 IntentResult。v1 只搬运 classifyResult
    已抽取的字段（metric/dimension/chartType）；time/filters v1 规则不抽取，
    留 None 容器位，B5 Memory Phase A 补全继承规则时扩展并定类型。

    ruleConfidence 口径（与 agent_routing_service.keywordConfidence 同公式）：
    - 1.0（RULE_CONFIDENCE_EXACT）：确定性规则命中，命中即定论的拦截分支
      （斜杠指令 / 闲聊 / 澄清 / 领域命令 / 供应商 360 / 风险 / 图推理 /
      AGENT_RUN / REFINE）。AGENT_RUN 统一记 1.0：路由决策一旦产出即定论
      （显式指名是最高优先级信号；语义路由高置信触发也已越过高置信门槛），
      通道 2 不会再对拦截类意图升级。
    - min(1.0, 抽取实体数 × 0.4)：QUERY / NEW_QUERY / FOLLOW_UP 按规则实际
      抽取到的实体（dimension/metric/chartType）计数。
    - 0.0（RULE_CONFIDENCE_FALLBACK）：完全默认回退（查询家族无任何抽取
      证据），是通道 2（LLM 兜底）未来的升级候选。

    注意：suggested_agent.confidence 是 Agent 路由证据强度，不属于意图分类
    置信度，不并入本字段。
    """

    metric: str | None
    dimension: str | None
    chartType: ChartType | None
    # v1 恒 None，占位（B5 Memory Phase A 扩展时定类型）
    time: str | None = None
    filters: Mapping[str, str] | None = None
    ruleConfidence: float = 0.0


class ClassRecallInfo(CamelModel):
    """类召回诊断（每次 QUERY 附带；前端据此在截断/降级时向用户提示）。

    mode:
      - recall:   纯向量召回（无邻居可扩边）
      - expanded: 召回 + JOIN 目录 1-hop 扩边
      - fallback: 检索不可用/无命中，回退到「ODS 过滤 + 层优先排序 + 上限截断」后的类集
                  （H5 起降级路径同样受裁剪约束，故 truncated 在 fallback 下同样有意义）
      - rescue:   向量命中给不出可用类时，由关键词锚定接管选表（锚定窄窗，
                  2026-11-19 Gap B）；锚定证据不足或候选集未按数据源收窄时
                  仍回落 fallback，不会误收窄
    truncated: 类集达到 system_config.CLASS_FILTER_MAX_CLASSES 上限被截断，
    可能存在相关表未进入本次 schema。
    hitCount: 候选类数（截断前口径：向量命中 + 关键词锚定新增 + 维度词 DIM
    补拉）⇒ 纯向量命中数 ≈ hitCount - anchoredCount（维度词 DIM 补拉时该差值
    会偏大，纯向量命中数恒 ≤ 该差值）。
    datasourceFiltered/datasourceFilterSkipped/anchoredCount：见
    Harness/changes/2026-11-19-recall-datasource-filter-anchor/design.md。
    详见 Harness/wiki/nl2sql-engine.md「类召回窗口与规模化风险」。
    tableAclFiltered/tableAclSkipped（2026-12-09 P4 纵深第二层）：按用户有效
    授权表集过滤本体类后的披露 —— 被滤类数 / 跳过原因（no_datasource |
    acl_disabled | acl_unavailable）。⚠️ 本层**不是安全边界**：越权执行由执行层
    守卫兜底，披露只解释候选集是否被收窄。
    """

    mode: str
    hitCount: int = 0
    classCount: int = 0
    truncated: bool = False
    # 2026-11-19 数据源过滤+锚定披露：跨源类被滤数量 / 跳过原因(no_datasource|no_cache)
    # / 锚定纳入数量。默认值 = 未启用，wire 向后兼容。
    datasourceFiltered: int = 0
    datasourceFilterSkipped: str | None = None
    anchoredCount: int = 0
    # 2026-12-09 表级权限（P4）召回层过滤披露：被授权表集滤掉的类数 / 跳过原因
    # (no_datasource|acl_disabled|acl_unavailable)。默认值 = 未启用，wire 向后兼容。
    tableAclFiltered: int = 0
    tableAclSkipped: str | None = None


class HypothesisRead(CamelModel):
    """分析假设读模型（v3.1 B6 / 蓝图 §5.6「可能原因」区块）。

    verification_sql 只读展示：前端「验证」按钮把它作为用户问题重新走
    既有 QUERY 链路（SQL Guard 自然生效），本 DTO 不携带任何执行入口。
    """

    id: int
    statement: str
    driver: str | None = None
    verification_sql: str
    turn_question: str | None = None
    created_time: datetime | None = None
    # P1-5：自动验证状态（用户点「验证」按钮后由后端落库）
    verification_status: str | None = None
    support_count: int | None = None
    rows_sample: list[dict[str, Any]] | None = None


class ChatResponse(CamelModel):
    answer: str
    intent: str = Field(
        ...,
        description="query | chitchat | refine | follow_up | new_query | clarify | define | map | metric | multi_step",
    )
    sql: str | None = None
    queryPlan: dict | None = Field(
        default=None, description=MSG_SCHEMA_CHAT_QUERY_PLAN
    )
    chartType: ChartType | None = None
    chartOption: dict | None = None
    # 可视化输出策略：图之外的明细表负载 + 为什么这么画的判断依据（前端 i18n）。
    # 仅单步查询路径填值（与 steps[0] 同口径）；其余意图为 None。visual_rationale
    # 形状 {"code": str, "params": dict}，params.kind 是枚举真值（如 "bar"）。
    table_option: dict | None = None
    visual_rationale: dict | None = None
    data: list[dict] | None = None
    tokensUsed: int = 0
    cost: float = 0.0
    modelName: str | None = Field(
        default=None, description=MSG_SCHEMA_CHAT_SERVED_MODEL
    )
    # P1-01：执行号（本轮数据执行的身份）—— 与证据链同一把号（见
    # execution_recorder.beginExecution）。**本轮无数据执行时为 None**
    # （闲聊 / 定义 / 澄清等零执行意图）。
    # 作用：让调用方能把「一条回答」与「它的证据 / 步骤 / 消息行」对上号
    # （此前只有服务端内部知道执行号，外部无从关联）。
    execution_id: str | None = None

    @field_validator("execution_id", mode="before")
    @classmethod
    def _coerceExecutionId(cls, value: object) -> object:
        """执行号统一成字符串。

        ⚠️ 多步路径的执行号是 **UUID 对象**（= 编排 run id），单步是 UUID 的
        str ⇒ 不归一的话，同一字段会出现两种类型（pydantic 序列化告警，
        前端拿到的类型也不稳）。
        """
        if value is None or isinstance(value, str):
            return value
        return str(value)
    # P2 Tier A：执行分层与降级原因（观测字段；不改变前端既有渲染分支）。
    execution_tier: str | None = Field(
        default=None, description="KPI 执行分层：A | B | C | LEGACY"
    )
    degraded_reason: str | None = Field(
        default=None, description="未走 Tier A 的原因码（设计 §6）"
    )
    extractedEntities: ExtractedEntities | None = Field(
        default=None, description=MSG_SCHEMA_CHAT_QUERY_ENTITIES
    )
    # 会话亲和性（Phase 7）：仅在 turnCount < N 且 priorModelId 有值时返回；解锁/闲聊/领域命令为 None
    affinityStatus: AffinityStatus | None = Field(
        default=None,
        description=MSG_SCHEMA_CHAT_AFFINITY,
    )
    # 多步查询：各子步骤执行结果（仅 intent=multi_step 时填充；单步查询为 None）
    steps: list[StepResultRead] | None = Field(
        default=None,
        description="多步查询各子步骤执行结果",
    )
    # L4 执行轨迹（2026-10-31）：仅 L4 answered / max_iterations 时填充；
    # 其余意图为 None（前端据此不渲染 AgentTraceCard）。
    agent_trace: dict | None = Field(
        default=None,
        description="L4 执行轨迹快照（工具名/参数摘要/计数/耗时/状态）",
    )
    # 2026-10-31（分节报告）：多步最终回答的结构化分块。chart 块只带 stepIndex，
    # 图负载复用 steps[i]，不重复下发。仅多步聚合/降级收尾填充；其余意图为 None。
    report_sections: list[dict] | None = Field(
        default=None,
        description="多步报告分块：{kind:'text',content} | {kind:'chart',stepIndex,title}",
    )
    # Phase 1.4 数据可信度 badge：每张 selectedClass 对应一条；无 selectedClasses 或
    # DQ 服务降级时为 None；存在 selectedClasses 但部分表未评估时，相应 badge 的
    # evaluated=False、其余分数字段全 None。
    data_quality: list[DataQualityBadge] | None = Field(
        default=None,
        description=MSG_SCHEMA_CHAT_DQ_BADGES,
    )
    # Phase 5.3：供应商 360° 视图（仅 intent=supplier_360 时填充；前端按字段存在性路由）
    supplier360: Supplier360Read | None = Field(
        default=None,
        description=MSG_SCHEMA_CHAT_SUPPLIER_360,
    )
    # Phase 5.4：供应商风险 Agent（仅 intent=supplier_risk 时填充；前端按字段存在性路由）
    supplier_risk: SupplierRiskRead | None = Field(
        default=None,
        description=MSG_SCHEMA_CHAT_SUPPLIER_RISK,
    )
    # Phase 6.3：知识图谱多跳推理（仅 intent=graph_reasoning 时填充；前端按字段存在性路由）
    graph_traversal: GraphTraversalRead | None = Field(
        default=None,
        description=MSG_SCHEMA_GRAPH_TRAVERSAL,
    )
    # Phase 6.4：Agent 运行时执行结果（仅 intent=agent_run 时填充；前端按字段存在性路由）
    agent_run: AgentRunRead | None = Field(
        default=None,
        description=MSG_SCHEMA_CHAT_AGENT_RUN,
    )
    # 类召回诊断（2026-09-16）：仅 QUERY/NEW_QUERY/multi_step 填充；其余意图为 None
    classRecall: ClassRecallInfo | None = Field(
        default=None,
        description=(
            "类召回诊断：mode(recall|expanded|fallback)/hitCount/classCount/truncated"
            "/datasourceFiltered/datasourceFilterSkipped/anchoredCount"
        ),
    )
    # Phase 7 G4：未指名 Agent 语义路由建议卡片（仅中置信命中时随 QUERY/NEW_QUERY
    # 附带；高置信直接 intent=agent_run，低置信无此字段；前端按字段存在性渲染）
    suggested_agent: AgentSuggestion | None = Field(
        default=None,
        description="中置信语义路由建议卡片：推荐执行某个 Agent（推荐编码 + 置信度 + 理由）",
    )
    # Phase 1.4：L1 KPI 语义匹配命中结果（仅 intent=l1_match 时填充；前端按字段存在性渲染）
    kpi_code: str | None = Field(
        default=None,
        description="L1 命中的 KPI code",
    )
    kpi_name: str | None = Field(
        default=None,
        description="L1 命中的 KPI 名称",
    )
    confidence: float | None = Field(
        default=None,
        description="L1 匹配置信度（精确 alias=1.0，关键词 Jaccard∈(0,1]）",
    )
    match_method: str | None = Field(
        default=None,
        description="L1 命中路径：exact_code | keyword | containment（诊断可解释性）",
    )
    # v3.1 B6（M7 Hypothesis Hook）：「可能原因」假设（仅触发词表 + 本轮有数据时
    # 填充；流式路径不随 SSE 下发，前端经 GET /chat/sessions/{id}/hypotheses 读取）
    hypotheses: list[HypothesisRead] | None = Field(
        default=None,
        description="M7 假设后处理：≤3 条可能解释（statement + driver + 验证 SQL）",
    )
    # CHAT-02 V1.5.2：分析目标（`chat02-target/v1`）—— 可下钻的 KPI 回答由服务端
    # 给出；缺省（非 KPI / 无对象挂载）时**不序列化该键**（保持旧事件形状不变；
    # P1-01 基线锚点不因新增可选字段而变）。
    analysis_target: dict | None = Field(
        default=None,
        description="分析目标 chat02-target/v1（KPI 回答可下钻时给出）",
    )

    @model_serializer(mode="wrap")
    def _dropEmptyAnalysisTarget(self, handler: Any) -> Any:
        data = handler(self)
        if isinstance(data, dict):
            if data.get("analysisTarget") is None:
                data.pop("analysisTarget", None)
            if data.get("analysis_target") is None:
                data.pop("analysis_target", None)
        return data


class DataQualityBadge(CamelModel):
    """Chat UI 数据可信度 badge（精简版，不暴露 6 维明细）。

    与 DataQualityScoreRead 的关系：
    - DataQualityScoreRead 是后端 /scores 接口的完整历史记录（含 id、6 维、duration）。
    - DataQualityBadge 是 chat 流式响应中嵌入的精简版（仅 overall_score + 时间戳），
      避免 chat payload 膨胀；明细按需前端拉 /scores?table=X。
    """

    target_table: str = Field(..., description=MSG_SCHEMA_CHAT_DQ_BADGE_TARGET_TABLE)
    overall_score: Decimal | None = Field(
        default=None, description=MSG_SCHEMA_CHAT_DQ_BADGE_OVERALL
    )
    evaluated_at: datetime | None = Field(
        default=None, description=MSG_SCHEMA_CHAT_DQ_BADGE_EVALUATED_AT
    )
    rules_count: int | None = Field(
        default=None, description=MSG_SCHEMA_CHAT_DQ_BADGE_RULES_COUNT
    )
    evaluated: bool = Field(
        ..., description=MSG_SCHEMA_CHAT_DQ_BADGE_EVALUATED
    )


class AffinityStatus(CamelModel):
    """会话亲和性：前 N 轮锁定的模型名 + 剩余轮数。

    前端根据此状态渲染 badge（🔒 锁定 X · 剩 N 轮）。
    """

    lockedModel: str = Field(..., description=MSG_SCHEMA_CHAT_LOCKED_MODEL)
    remainingTurns: int = Field(..., ge=0, description=MSG_SCHEMA_CHAT_REMAINING_TURNS)


# ===== 相似问答建议（Phase 5）=====


class QuerySuggestRequest(CamelModel):
    question: str = Field(..., min_length=1, max_length=2000, description=MSG_SCHEMA_CHAT_QUESTION)
    datasourceId: int | None = Field(default=None, description=MSG_SCHEMA_CHAT_DATASOURCE_ID)


class SimilarQuery(CamelModel):
    question: str = Field(..., description=MSG_SCHEMA_SIMILAR_QUESTION)
    sql: str | None = Field(default=None, description=MSG_SCHEMA_SIMILAR_SQL)
    similarity: float = Field(default=0.0, description=MSG_SCHEMA_SIMILAR_SIMILARITY)
    # P0-08：命中来源会话 id，仅服务端用于归属过滤，**不参与序列化**
    # （exclude=True）—— 不把内部 sessionId 暴露给 /suggest 的调用方。
    session_id: str | None = Field(
        default=None, exclude=True, repr=False, description="命中来源会话（服务端内部）"
    )


class QuerySuggestResponse(CamelModel):
    suggestions: list[SimilarQuery] = Field(default_factory=list, description=MSG_SCHEMA_SIMILAR_SUGGESTIONS)


class HealthResponse(CamelModel):
    status: str = "ok"
    version: str
    app_env: str


# ===== 服务状态监控 =====


class ServiceStatus(CamelModel):
    """单个依赖服务的健康状态（服务状态看板的数据项）。

    status 取值：up | down | not_configured（仅 embedding 可能出现未配置）。
    endpoint 为已脱敏端点（数据库隐藏密码、Neo4j 去除内嵌凭据）。
    """

    name: str = Field(..., description="postgresql | neo4j | milvus | embedding")
    status: str = Field(..., description="up | down | not_configured")
    latency_ms: int | None = Field(default=None, description="探测往返耗时（毫秒）")
    endpoint: str | None = Field(default=None, description="已脱敏的端点")
    detail: str | None = Field(default=None, description="down 时的错误信息")


class ServiceStatusResponse(CamelModel):
    """全部依赖服务的状态汇总。注意顶层不使用 success 字段，避免前端信封误解析。"""

    services: list[ServiceStatus] = Field(default_factory=list)
    checked_at: datetime = Field(..., description="探测完成时间")


class ErrorResponse(CamelModel):
    success: bool = False
    error: str
    detail: str | None = None
    # Phase 6.5：结构化错误数据（如供应商名歧义候选列表）；仅部分 ValidationError 携带
    details: dict | None = None


# ===== 聊天会话历史（右侧历史面板）=====


class ChatSessionListItem(CamelModel):
    """聊天语义会话列表项（按 session_message 聚合）。

    与 SessionListItem（用量看板）解耦：前者按业务消息维度聚合，后者按 Token 流水。
    """

    session_id: str = Field(..., description=MSG_SCHEMA_CHAT_HISTORY_SESSION_ID)
    first_time: datetime = Field(..., description=MSG_SCHEMA_CHAT_HISTORY_FIRST_TIME)
    last_time: datetime = Field(..., description=MSG_SCHEMA_CHAT_HISTORY_LAST_TIME)
    message_count: int = Field(..., ge=0, description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_COUNT)
    last_question: str | None = Field(default=None, description=MSG_SCHEMA_CHAT_HISTORY_LAST_QUESTION)
    last_answer_preview: str | None = Field(
        default=None, description=MSG_SCHEMA_CHAT_HISTORY_LAST_ANSWER_PREVIEW
    )


class ChatMessageRead(CamelModel):
    """单条历史消息（user + assistant 共享），按时间正序返回。

    不复用 StepResultRead：后者粒度为子步骤（含 step_index/description/sub_question），
    本 DTO 是完整对话流中的单条消息。
    """

    id: int = Field(..., description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_ID)
    role: str = Field(..., description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_ROLE)
    content: str = Field(..., description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_CONTENT)
    question: str | None = Field(default=None, description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_QUESTION)
    sql: str | None = Field(default=None, description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_SQL)
    created_time: datetime = Field(..., description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_CREATED_TIME)
    interrupted: bool = Field(
        default=False, description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_INTERRUPTED
    )
    # 0105（图表进最终报告）：历史回放也要能显示图 —— 图此前只活在实时响应里，
    # 刷新后整体消失。前端 `chatStore.toChatMessage` 把这两个字段映射进 `ChatMessage`，
    # 并过一遍 `normalizeChartType` 白名单（未知类型静默置 null 是既有契约）。
    chart_type: str | None = Field(
        default=None, description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_CHART_TYPE
    )
    chart_option: dict | None = Field(
        default=None, description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_CHART_OPTION
    )
    # 0107（可视化输出策略）：回放也要能拿到图之外的明细表 + 判断依据。与
    # chart_type 同口径 —— 存的就是列里的原始 dict，裸 dict 透传（不引入新枚举
    # 包装）；无负载/存量行为 None。前端 `chatStore.toChatMessage` 照此映射。
    table_option: dict | None = Field(
        default=None, description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_TABLE_OPTION
    )
    visual_rationale: dict | None = Field(
        default=None, description=MSG_SCHEMA_CHAT_HISTORY_MESSAGE_VISUAL_RATIONALE
    )
    # 历史回放计划卡（2026-10-31）：单步顶层 NL2SQL 计划 + 多步/单步回放快照。
    # 前端 `chatStore.toChatMessage` 映射为 message.queryPlan / message.steps
    # （status 过白名单收窄），据此还原 查询计划卡 与 分析计划卡。
    # 存量行与不带计划的路径两列为 NULL → 前端照「无卡」渲染。
    query_plan: dict | None = Field(
        default=None,
        description="单步消息的顶层 NL2SQL 查询计划（历史回放用）",
    )
    steps_snapshot: list[dict] | None = Field(
        default=None,
        description="多步/单步消息的回放快照（历史回放用，形状对齐前端 MultiStepStep）",
    )
    # L4 执行轨迹（2026-10-31）：工具调用轨迹快照（只含摘要/计数/耗时/状态）。
    # 仅 L4 answered / max_iterations 的消息有值；其余路径为 None → 前端无卡。
    agent_trace: dict | None = Field(
        default=None,
        description="L4 执行轨迹快照（历史回放用，形状见 l4_trace.buildTrace）",
    )
    # 2026-10-31（分节报告）：回放时由 content + steps_snapshot 现算，不落库。
    # 存量行、非多步行、无可图步骤 → None（前端走旧渲染）。
    report_sections: list[dict] | None = Field(
        default=None,
        description="多步最终回答的分节块（历史回放现算）",
    )
    # P1-03.T01（0209）：执行时的权限判定指纹（SHA-256[:16]）。NULL = 未知
    # （存量行 / 无身份路径 / 无数据执行的回答）。历史回放的 J03 消费侧据此与
    # **当前**指纹比对：不一致 ⇒ 行/列/脱敏已收窄 ⇒ 旧聚合值不得继续展示。
    # 仅 chat 渠道的数据查询 assistant 行有值；前端不消费（纯服务端判据）。
    policy_fingerprint: str | None = Field(
        default=None,
        description="执行时权限判定指纹（历史回放 J03 判据，前端不消费）",
    )
    # P1-03.T02：数据依赖范围状态（complete / narrowed / unknown）。
    # unknown = 执行时范围不可知或当前范围重算不出 ⇒ **不可证**（显式标记，
    # 不改变放行行为）；None = 该消息没有可核对的数据依赖。
    # ⚠️ 本字段描述**数据范围状态**，**不是可见性**——被隔离的消息同样可能
    # 带 ``complete``（例如因文档引用失权而隔离）。纯服务端判据。
    # 词汇表用 ``Literal`` 钉住：状态词只能来自 dependency_status 的三个常量，
    # 拼错在**构造时**就报错，而不是静默序列化出去。
    policy_status: Literal[
        DEPENDENCY_STATUS_COMPLETE,
        DEPENDENCY_STATUS_NARROWED,
        DEPENDENCY_STATUS_UNKNOWN,
    ] | None = Field(
        default=None,
        description=(
            "数据依赖范围状态（complete/narrowed/unknown；unknown=不可证；"
            "≠可见性；前端不消费）"
        ),
    )
    # 2026-12-04（历史引用锁定版本 + 位置）：doc_qa / wiki_qa 回答的引用 chunks JSON
    # 随行带出，历史回放才能还原引用卡片（此前只活在实时 SSE 帧里，切走再切回整段
    # 引用消失）。
    #
    # **裸 dict 透传**（不另建引用 DTO）：落库的 JSON 已是**引用契约本体** ——
    # 键为 snake_case 原字段（document_id/chunk_text/score…）+ camelCase 锚点字段
    # （versionId/parseRunId/pageNumber/sectionName/paragraphNo/blockIds），与实时
    # SSE 的 citations 帧**逐字同源**。重定义模型会改键名 ⇒ 回放与实时两处渲染分叉。
    #
    # 该列**仅问答渠道的 assistant 行有值**（0047 起写）；chat 行与 user 行恒 NULL
    # ⇒ 前端按「有 citations 才渲染引用卡片」处理。
    citations: list[dict] | None = Field(
        default=None,
        description="问答渠道回答的引用列表（历史回放用；chat 行恒 null）",
    )
    # CHAT-02 V1.5.2：历史恢复的分析目标（`chat02-target/v1`；服务端据执行号 +
    # METRIC_RESULT 证据重建）。缺目标给显式 unavailableReason；本就没有对象级
    # 目标的普通 NL2SQL/闲聊行恒 null。
    analysis_target: dict | None = Field(
        default=None,
        description="分析目标 chat02-target/v1（历史回放用；缺省 = 该行无对象级目标）",
    )


class SessionMessagesResponse(CamelModel):
    """会话消息流响应包装：包含 session_id 便于前端切换时校验。"""

    session_id: str = Field(..., description=MSG_SCHEMA_CHAT_HISTORY_SESSION_ID)
    messages: list[ChatMessageRead] = Field(
        default_factory=list, description=MSG_SCHEMA_CHAT_HISTORY_MESSAGES
    )


class SessionForkResponse(CamelModel):
    """复制会话的结果（P0-09 T03）：新会话 id + 源会话 id + 复制的消息条数。"""

    session_id: str
    source_session_id: str
    copied_messages: int


# 单张位图的字符上限 = base64(解码后字节上限) + data URL 前缀 + 余量。解析阶段先
# 挡住超大请求体；service 仍按**解码后**字节与像素做权威校验。
_MAX_EXPORT_IMAGE_PNG_CHARS = (
    MAX_EXPORT_IMAGE_BYTES * 4 // 3 + len(CHART_IMAGE_DATA_URL_PREFIX) + 4
)


class ChatExportChartImage(CamelModel):
    """导出时前端回传的一张图表位图（0105，图表进最终报告）。

    ECharts 只能在浏览器里渲染，服务端重画会是第二套渲染器（与前端必然长得不一样）。
    所以由前端用已经渲染好的同一份 option 离屏导出 PNG 回传 —— 像素级一致、零新依赖。
    """

    message_id: int = Field(..., ge=1, description=MSG_SCHEMA_CHAT_EXPORT_CHART_MESSAGE_ID)
    # 2026-10-31（分节插图）：多步消息的图按步骤归属。缺省 = 该轮顶层图
    # （0105 行为不变）。键变为 (messageId, stepIndex)。
    step_index: int | None = Field(
        default=None, ge=0, description=MSG_SCHEMA_CHAT_EXPORT_CHART_STEP_INDEX
    )
    image_png: str = Field(
        ...,
        max_length=_MAX_EXPORT_IMAGE_PNG_CHARS,
        description=MSG_SCHEMA_CHAT_EXPORT_CHART_IMAGE_PNG,
    )


class ChatExportRequest(CamelModel):
    """导出 PDF 的请求体（0105：导出端点由 GET 改为 POST）。

    ``charts`` 缺省为空列表 ⇒ 等价于旧行为（PDF 里图表回落占位框）—— 图缺失
    **不影响导出本身的成败**：导出是主功能，图是增强。
    """

    message_id: int | None = Field(
        default=None, ge=1, description=MSG_SCHEMA_CHAT_EXPORT_MESSAGE_ID
    )
    charts: list[ChatExportChartImage] = Field(
        default_factory=list,
        max_length=MAX_EXPORT_CHART_IMAGES,
        description=MSG_SCHEMA_CHAT_EXPORT_CHARTS,
    )


# ===== 数据质量规则（Phase 1.1） =====


class DataQualityRuleCreate(CamelModel):
    """创建数据质量规则的请求体。"""

    rule_name: str = Field(..., min_length=1, max_length=100, description=MSG_SCHEMA_DQ_RULE_NAME)
    rule_code: str = Field(
        ...,
        min_length=1,
        max_length=100,
        # feat-rule-batch-create：MU-DQ-CLASS-YYYYMMDD-NNNNN 编码含连字符，
        # 原 ^[A-Z][A-Z0-9_]*$ 拒绝 -。放开到允许连字符；下划线/纯字母编码仍合法。
        pattern=r"^[A-Z][A-Z0-9_-]*$",
        description=MSG_SCHEMA_DQ_RULE_CODE,
    )
    datasource_id: int = Field(..., gt=0, description=MSG_SCHEMA_DQ_DATASOURCE_ID)
    target_table: str = Field(..., min_length=1, max_length=100, description=MSG_SCHEMA_DQ_TARGET_TABLE)
    target_column: str | None = Field(default=None, max_length=100, description=MSG_SCHEMA_DQ_TARGET_COLUMN)
    rule_type: RuleType = Field(..., description=MSG_SCHEMA_DQ_RULE_TYPE)
    rule_expression: str | None = Field(default=None, description=MSG_SCHEMA_DQ_RULE_EXPRESSION)
    threshold: Decimal = Field(default=Decimal("95.00"), ge=0, le=100, description=MSG_SCHEMA_DQ_THRESHOLD)
    severity: Severity = Field(default=Severity.MEDIUM, description=MSG_SCHEMA_DQ_SEVERITY)
    is_enabled: bool = Field(default=True, description=MSG_SCHEMA_DQ_IS_ENABLED)
    version: str = Field(default="v1.0", max_length=20, description=MSG_SCHEMA_DQ_VERSION)
    description: str | None = Field(default=None, description=MSG_SCHEMA_DQ_DESCRIPTION)


class DataQualityRuleUpdate(CamelModel):
    """更新数据质量规则的请求体。rule_code 不允许修改。"""

    rule_name: str | None = Field(default=None, min_length=1, max_length=100)
    datasource_id: int | None = Field(default=None, gt=0)
    target_table: str | None = Field(default=None, min_length=1, max_length=100)
    target_column: str | None = Field(default=None, max_length=100)
    rule_type: RuleType | None = None
    rule_expression: str | None = None
    threshold: Decimal | None = Field(default=None, ge=0, le=100)
    severity: Severity | None = None
    is_enabled: bool | None = None
    version: str | None = Field(default=None, max_length=20)
    description: str | None = None


class DataQualityRuleRead(CamelModel):
    """数据质量规则响应。"""

    id: int
    rule_name: str
    rule_code: str
    datasource_id: int
    target_table: str
    target_column: str | None = None
    rule_type: RuleType
    rule_expression: str | None = None
    threshold: Decimal
    severity: Severity
    is_enabled: bool
    version: str
    owner: str | None = None
    description: str | None = None
    source_class_id: int | None = None
    source_property_id: int | None = None
    derivation_type: DerivationType
    created_time: datetime | None = None
    updated_time: datetime | None = None


# ===== Phase 1.2 数据质量评估执行 =====


class EvaluationResult(CamelModel):
    """单条规则的评估结果。

    status=PASS 时表示 pass_rate ≥ rule.threshold；FAIL 反之。
    message 包含错误信息（如 SQL 校验失败、目标表不存在等）。
    """

    rule_id: int = Field(..., description=MSG_SCHEMA_DQ_EVAL_RULE_ID)
    rule_code: str = Field(..., description=MSG_SCHEMA_DQ_EVAL_RULE_CODE)
    # feat-report-rules-zh-name (2026-09-15)：前端报告「规则明细」表展示给业务用户，
    # 用 rule_name（业务可读名）而非 rule_code（系统唯一码）；severity 让严重级别列不再永远空。
    # 两个字段都 optional，避免破坏旧客户端（早期 evaluator 不带这俩字段）。
    rule_name: str | None = Field(default=None, description="规则名称（业务可读）")
    severity: str | None = Field(default=None, description="严重级别（HIGH/MEDIUM/LOW/INFO）")
    rule_type: RuleType = Field(..., description=MSG_SCHEMA_DQ_EVAL_RULE_TYPE)
    datasource_id: int | None = Field(default=None, description=MSG_SCHEMA_DQ_EVAL_DATASOURCE_ID)
    total_count: int = Field(default=0, ge=0, description=MSG_SCHEMA_DQ_EVAL_TOTAL_COUNT)
    passed_count: int = Field(default=0, ge=0, description=MSG_SCHEMA_DQ_EVAL_PASSED_COUNT)
    pass_rate: float = Field(default=0.0, ge=0.0, description=MSG_SCHEMA_DQ_EVAL_PASS_RATE)
    status: str = Field(default="FAIL", description=MSG_SCHEMA_DQ_EVAL_STATUS)
    evaluated_at: datetime = Field(..., description=MSG_SCHEMA_DQ_EVAL_EVALUATED_AT)
    duration_ms: int = Field(default=0, ge=0, description=MSG_SCHEMA_DQ_EVAL_DURATION_MS)
    message: str | None = Field(default=None, description=MSG_SCHEMA_DQ_EVAL_MESSAGE)


class EvaluateBatchRequest(CamelModel):
    """批量评估请求体。"""

    rule_ids: list[int] = Field(default_factory=list, description=MSG_SCHEMA_DQ_EVAL_RULE_IDS)


class EvaluateBatchResponse(CamelModel):
    """批量评估响应：results + summary。"""

    results: list[EvaluationResult] = Field(
        default_factory=list, description=MSG_SCHEMA_DQ_EVAL_RESULTS
    )
    summary_total: int = Field(default=0, ge=0, description=MSG_SCHEMA_DQ_EVAL_SUMMARY_TOTAL)
    summary_passed: int = Field(default=0, ge=0, description=MSG_SCHEMA_DQ_EVAL_SUMMARY_PASSED)


# ===== Phase 1.3 数据质量评分 =====


class DataQualityScoreRead(CamelModel):
    """数据质量评分响应（一条历史记录）。"""

    id: int = Field(..., description=MSG_SCHEMA_DQ_SCORE_ID)
    target_table: str = Field(..., description=MSG_SCHEMA_DQ_SCORE_TARGET_TABLE)
    score_type: ScoreType = Field(..., description=MSG_SCHEMA_DQ_SCORE_TYPE)
    completeness_score: Decimal | None = Field(
        default=None, description=MSG_SCHEMA_DQ_SCORE_COMPLETENESS
    )
    validity_score: Decimal | None = Field(
        default=None, description=MSG_SCHEMA_DQ_SCORE_VALIDITY
    )
    uniqueness_score: Decimal | None = Field(
        default=None, description=MSG_SCHEMA_DQ_SCORE_UNIQUENESS
    )
    consistency_score: Decimal | None = Field(
        default=None, description=MSG_SCHEMA_DQ_SCORE_CONSISTENCY
    )
    timeliness_score: Decimal | None = Field(
        default=None, description=MSG_SCHEMA_DQ_SCORE_TIMELINESS
    )
    referential_score: Decimal | None = Field(
        default=None, description=MSG_SCHEMA_DQ_SCORE_REFERENTIAL
    )
    overall_score: Decimal = Field(..., description=MSG_SCHEMA_DQ_SCORE_OVERALL)
    evaluated_at: datetime = Field(..., description=MSG_SCHEMA_DQ_SCORE_EVALUATED_AT)
    evaluation_duration_ms: int = Field(
        default=0, ge=0, description=MSG_SCHEMA_DQ_SCORE_DURATION_MS
    )
    rules_count: int = Field(default=0, ge=0, description=MSG_SCHEMA_DQ_SCORE_RULES_COUNT)
    created_time: datetime | None = Field(
        default=None, description=MSG_SCHEMA_DQ_SCORE_CREATED_TIME
    )
    updated_time: datetime | None = Field(
        default=None, description=MSG_SCHEMA_DQ_SCORE_UPDATED_TIME
    )


class ComputeScoresResponse(CamelModel):
    """触发 compute 后的响应：聚合结果 + 落库条数 + 总耗时。"""

    evaluated_rules: int = Field(
        default=0, ge=0, description=MSG_SCHEMA_DQ_COMPUTE_EVALUATED_RULES
    )
    saved_scores: int = Field(
        default=0, ge=0, description=MSG_SCHEMA_DQ_COMPUTE_SAVED_SCORES
    )
    duration_ms: int = Field(default=0, ge=0, description=MSG_SCHEMA_DQ_COMPUTE_DURATION_MS)
    scores: list[DataQualityScoreRead] = Field(
        default_factory=list, description=MSG_SCHEMA_DQ_COMPUTE_SCORES
    )


class ComputeScoresRequest(CamelModel):
    """计算评分请求（feat-dq-scores-scope，2026-09-15；feat-dq-scores-multiselect）。

    三个 scope 字段全 optional；不传 = 现有全量行为。
    target_tables 与 rule_types 支持多选（list），多条用 IN 组合；
    与 datasource_id（仍单选）AND 组合。
    scope 命中 0 条规则时直接返回空响应、不写库、不写 GLOBAL。

    字段优先级：
    - target_tables 非空 ⇒ IN；target_tables 为 None/空 ⇒ 全表（向后兼容）
    - rule_types 非空 ⇒ IN；rule_types 为 None/空 ⇒ 全规则类型
    """

    datasource_id: int | None = Field(
        default=None, gt=0, description=MSG_SCHEMA_DQ_DATASOURCE_ID
    )
    target_tables: list[str] | None = Field(
        default=None,
        description="多选目标表（feat-dq-scores-multiselect，2026-09-15）。",
    )
    rule_types: list[RuleType] | None = Field(
        default=None,
        description="多选规则类型枚举（feat-dq-scores-multiselect，2026-09-15）。",
    )


# ===== 数据血缘（Phase 2.1）=====


class LineageEdgeCreate(CamelModel):
    """创建数据血缘边的请求体。

    source_field / target_field 可空（表级血缘）；不为空时表示字段级血缘。
    """

    source_layer: LineageLayer = Field(..., description=MSG_SCHEMA_LINEAGE_SOURCE_LAYER)
    source_system: str = Field(
        ..., min_length=1, max_length=100, description=MSG_SCHEMA_LINEAGE_SOURCE_SYSTEM
    )
    source_object: str = Field(
        ..., min_length=1, max_length=100, description=MSG_SCHEMA_LINEAGE_SOURCE_OBJECT
    )
    source_field: str | None = Field(
        default=None, max_length=100, description=MSG_SCHEMA_LINEAGE_SOURCE_FIELD
    )
    target_layer: LineageLayer = Field(..., description=MSG_SCHEMA_LINEAGE_TARGET_LAYER)
    target_system: str = Field(
        ..., min_length=1, max_length=100, description=MSG_SCHEMA_LINEAGE_TARGET_SYSTEM
    )
    target_object: str = Field(
        ..., min_length=1, max_length=100, description=MSG_SCHEMA_LINEAGE_TARGET_OBJECT
    )
    target_field: str | None = Field(
        default=None, max_length=100, description=MSG_SCHEMA_LINEAGE_TARGET_FIELD
    )
    transformation_rule: str | None = Field(
        default=None, description=MSG_SCHEMA_LINEAGE_TRANSFORMATION
    )
    refresh_frequency: RefreshFrequency = Field(
        default=RefreshFrequency.DAILY, description=MSG_SCHEMA_LINEAGE_REFRESH_FREQ
    )
    owner: str | None = Field(default=None, max_length=100, description=MSG_SCHEMA_LINEAGE_OWNER)
    description: str | None = Field(default=None, description=MSG_SCHEMA_LINEAGE_DESCRIPTION)


class LineageEdgeUpdate(CamelModel):
    """更新血缘边的请求体。所有字段可选，None 视为不动。"""

    transformation_rule: str | None = Field(default=None)
    refresh_frequency: RefreshFrequency | None = Field(default=None)
    owner: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None)
    is_active: bool | None = Field(default=None)


class LineageEdgeRead(CamelModel):
    """血缘边响应。"""

    id: int
    source_layer: LineageLayer
    source_system: str
    source_object: str
    source_field: str | None = None
    target_layer: LineageLayer
    target_system: str
    target_object: str
    target_field: str | None = None
    transformation_rule: str | None = None
    refresh_frequency: RefreshFrequency
    owner: str | None = None
    description: str | None = None
    is_active: bool
    created_time: datetime | None = Field(default=None, description=MSG_SCHEMA_LINEAGE_CREATED_TIME)
    updated_time: datetime | None = Field(default=None, description=MSG_SCHEMA_LINEAGE_UPDATED_TIME)


class LineageExtractResult(CamelModel):
    """自动抽取血缘的结果。

    来源与 scripts/lineage_auto_extract.py 一致（OntologyJoin + OntologyMetric.formula
    + schema introspection）；created = 本次实际写入 data_lineage 的新增边数
    （幂等：重复调用返回 0）。
    """

    created: int = Field(..., description="本次实际写入 data_lineage 的新增血缘边数")


# ===== 跨系统编码映射（Phase 3.1）=====


class EntityMappingCreate(CamelModel):
    """创建跨系统编码映射的请求体。

    enterprise_key / enterprise_code 为企业侧统一标识；source_key / source_code
    为源系统侧原始标识。同一 (entity_type, enterprise_key, source_system) 不允许重复。
    """

    entity_type: BusinessObjectCodeType = Field(..., description=MSG_SCHEMA_ENTITY_MAPPING_ENTITY_TYPE)
    enterprise_key: int = Field(
        ...,
        gt=0,
        le=2**63 - 1,
        description=MSG_SCHEMA_ENTITY_MAPPING_ENTERPRISE_KEY,
    )
    enterprise_code: str = Field(
        ..., min_length=1, max_length=100, description=MSG_SCHEMA_ENTITY_MAPPING_ENTERPRISE_CODE
    )
    source_system: SourceSystem = Field(
        ..., description=MSG_SCHEMA_ENTITY_MAPPING_SOURCE_SYSTEM
    )
    source_key: str = Field(
        ..., min_length=1, max_length=100, description=MSG_SCHEMA_ENTITY_MAPPING_SOURCE_KEY
    )
    source_code: str = Field(
        ..., min_length=1, max_length=100, description=MSG_SCHEMA_ENTITY_MAPPING_SOURCE_CODE
    )
    match_rule: MatchRule = Field(
        default=MatchRule.MAPPING, description=MSG_SCHEMA_ENTITY_MAPPING_MATCH_RULE
    )
    effective_date: date | None = Field(
        default=None, description=MSG_SCHEMA_ENTITY_MAPPING_EFFECTIVE_DATE
    )
    expiry_date: date | None = Field(
        default=None, description=MSG_SCHEMA_ENTITY_MAPPING_EXPIRY_DATE
    )
    # Phase 6.x：业务名（供应商 supplier_name / 物料 description_1-3 拼接），仅展示用。
    # 单条 create 一直未对外暴露，bulk 导入需要这个字段（运营按 CSV 录实体名）。
    name: str | None = Field(
        default=None, max_length=200, description=MSG_SCHEMA_ENTITY_MAPPING_NAME
    )


class EntityMappingUpdate(CamelModel):
    """更新编码映射的请求体。所有字段可选，None 视为不动。

    非空列（enterprise_code / source_key / source_code / match_rule）不接受
    空串（min_length=1）且不可置 None；日期列允许显式 null 以清除。
    """

    enterprise_code: str | None = Field(default=None, min_length=1, max_length=100)
    source_key: str | None = Field(default=None, min_length=1, max_length=100)
    source_code: str | None = Field(default=None, min_length=1, max_length=100)
    match_rule: MatchRule | None = Field(default=None)
    effective_date: date | None = Field(default=None)
    expiry_date: date | None = Field(default=None)


class EntityMappingRead(CamelModel):
    """编码映射响应。"""

    id: int
    entity_type: BusinessObjectCodeType
    enterprise_key: int
    enterprise_code: str
    source_system: SourceSystem
    source_key: str
    source_code: str
    match_rule: MatchRule
    effective_date: date | None = None
    expiry_date: date | None = None
    owner: str | None = None
    name: str | None = None
    created_time: datetime | None = Field(
        default=None, description=MSG_SCHEMA_ENTITY_MAPPING_CREATED_TIME
    )
    updated_time: datetime | None = Field(
        default=None, description=MSG_SCHEMA_ENTITY_MAPPING_UPDATED_TIME
    )


class EntityMappingPage(CamelModel):
    """编码映射分页响应（fix-entity-mapping-page-pagination 2026-10-24）。

    rows 为当前页 EntityMappingRead 列表，total 为满足过滤条件的总条数
    （独立于 limit/offset，前端用于分页渲染）。

    替代「裸 list[EntityMappingRead]」响应：生产 entity_mapping 已 35 万行
    （THBI 同步），前端原页面无分页控件 + 后端默认 limit=200，永远只显示
    前 200 行。范式与 AuditLogPage 一致（feat-audit-history-api Task 1）。
    """
    rows: list["EntityMappingRead"]
    total: int


class EntityMappingBulkImportItem(CamelModel):
    """批量导入单行请求 DTO（feat-entity-mapping-bulk-import 2026-09-16）。

    与 EntityMappingCreate 的差异：
    - enterprise_key 可省略（默认 0 表示「按 enterprise_code + entity_type 派生」）；
      这是 bulk 的核心简化（前端不用算 SHA-256 + offset）。
    - 单条 create 仍走 EntityMappingCreate（强制 enterprise_key 必填非零，
      防止「前端误填 0 静默派生错 key」）。
    """

    entity_type: BusinessObjectCodeType
    enterprise_key: int = Field(default=0, ge=0, le=2**63 - 1)
    enterprise_code: str = Field(..., min_length=1, max_length=100)
    source_system: SourceSystem
    source_key: str = Field(..., min_length=1, max_length=100)
    source_code: str = Field(..., min_length=1, max_length=100)
    match_rule: MatchRule = Field(default=MatchRule.MAPPING)
    effective_date: date | None = None
    expiry_date: date | None = None
    name: str | None = Field(default=None, max_length=200)


class EntityMappingBulkResultRow(CamelModel):
    """批量导入单行结果。

    row: 1-based 行号（含表头），便于用户对照原始 CSV
    status: inserted / updated / skipped / failed
    changed_fields: 当 status=updated 时填，其它为空
    """

    row: int
    status: Literal["inserted", "updated", "skipped", "failed"]
    entity_type: BusinessObjectCodeType | None = None
    enterprise_code: str | None = None
    id: int | None = None
    changed_fields: list[str] | None = None
    reason: str | None = None
    error: str | None = None


class EntityMappingBulkResult(CamelModel):
    """批量导入聚合结果。"""

    total: int
    inserted: int
    updated: int
    skipped: int
    failed: int
    results: list[EntityMappingBulkResultRow]


class EntityMappingSearchHit(CamelModel):
    """编码映射搜索结果（Phase 6.x AutoComplete 用）。

    比 EntityMappingRead 轻量：仅含 AutoComplete 下拉需要展示 + 解析的字段，
    不暴露 source_key/match_rule/owner/有效期 等治理字段（防止 PII / 越权侧信道）。
    """

    id: int
    entity_type: BusinessObjectCodeType
    enterprise_key: int
    enterprise_code: str
    source_system: SourceSystem
    source_code: str
    # Phase 6.x 扩展：业务名（供应商 supplier_name / 物料 description_1），下拉直接展示
    name: str | None = None


# ---------------------------------------------------------------------------
# Phase 4.5: audit_log 查询 API
# ---------------------------------------------------------------------------


class AuditLogRead(CamelModel):
    """audit_log 单条记录响应（Phase 4.5 治理 API）。"""
    id: int
    entity_type: str
    # DB 列 audit_log.entity_id 可空（research_checkpoint 等无整数主键的实体写 NULL）
    # ⇒ 响应必须允许 null，否则整页分页响应 500（V62 审计安全）。
    entity_id: int | None = None
    action: str
    actor: str
    actor_departments: str | None = None
    before_json: dict | None = None
    after_json: dict | None = None
    created_at: datetime


class AuditLogPage(CamelModel):
    """审计日志分页响应（feat-audit-history-api Task 1）。

    rows 为当前页 AuditLogRead 列表，total 为满足过滤条件的总条数
    （独立于 limit/offset，前端用于分页渲染）。

    替代 Phase 4.5 的「裸 list[AuditLogRead]」响应，避免前端拉全表
    后再客户端分页（N+1 风险 + 大结果集 JSON 序列化成本）。
    """
    rows: list["AuditLogRead"]
    total: int


# ---------------------------------------------------------------------------
# Phase 4.5: history 回放 API
# ---------------------------------------------------------------------------


class KpiCatalogHistoryRead(CamelModel):
    """KPI 历史快照记录（Phase 4.5 回放 API）。"""
    id: int
    kpi_id: int | None = None  # FK ON DELETE SET NULL
    revision: int
    snapshot_json: dict
    changed_by: str | None = None
    changed_at: datetime


# ---------------------------------------------------------------------------
# Phase 1 Task 1.6: KPI Catalog Search
# ---------------------------------------------------------------------------


class KpiSearchHit(CamelModel):
    """KPI 搜索命中结果（Phase 1.6）。

    仅含前端 AutoComplete 下拉需要展示的字段，不暴露 formula / owner 等治理字段。
    """

    kpi_code: str
    kpi_name: str
    confidence: float


class KpiSearchResponse(CamelModel):
    """KPI 搜索响应 envelope。"""

    query: str
    results: list[KpiSearchHit]


class FeatureDefinitionHistoryRead(CamelModel):
    """FeatureDefinition 历史快照记录（Phase 4.5 回放 API）。"""
    id: int
    feature_id: int | None = None  # FK ON DELETE SET NULL
    snapshot_json: dict
    changed_by: str | None = None
    changed_at: datetime


# ---------------------------------------------------------------------------
# Phase 5.1: Document Catalog
# ---------------------------------------------------------------------------

#: document_id 白名单 SSOT（终审 B1：Milvus expr 注入防线）。Milvus 的
#: ``deleteDocumentChunks`` / ``queryDocumentChunks`` 等用 ``document_id == "..."``
#: 字符串拼接 expr——id 含引号可闭合表达式注入额外过滤条件（如反查并整批删除
#: 全 L1 向量）。写入端（本 pattern + ``upload-async`` Form 校验）与读删端
#: （``milvus_document_search.validateDocumentId``）同源这一条正则。
#: 字符集字母/数字/./_/-：与存量 76 行 document_catalog 全量兼容
#: （2026-12-04 实测 ``bool_and(document_id ~ pattern) = t``，max length 21）。
#: ⚠️ 锚定 ``^...$``：pydantic 的 ``pattern`` 约束按 search 语义匹配，不锚定
#: 会被「前缀合法 + 后半段注入」的部分匹配绕过。
DOCUMENT_ID_PATTERN = r"^[A-Za-z0-9._-]{1,50}$"
DOCUMENT_ID_RE = re.compile(DOCUMENT_ID_PATTERN)


class DocumentCreate(CamelModel):
    """创建文档的请求体（Phase 5.1）。"""
    document_id: str = Field(
        ..., min_length=1, max_length=50, pattern=DOCUMENT_ID_PATTERN,
        description="业务唯一文档编号（如 DOC-2026-001）；白名单见 DOCUMENT_ID_PATTERN"
                    "（Milvus expr 注入防线，终审 B1）",
    )
    document_name: str = Field(..., min_length=1, max_length=255)
    # 文档类型 SSOT = 字典表（system_dictionary_item / DOCUMENT_TYPE）；
    # 这里只做长度校验，合法性由应用层查字典（upload-async 写入门）。
    document_type: str = Field(
        default="CONTRACT", min_length=1, max_length=30,
    )
    version: str = Field(default="v1.0", max_length=20)
    owner: str | None = Field(default=None, max_length=100)
    effective_date: date | None = Field(default=None)
    security_level: DocumentSecurityLevel = Field(default=DocumentSecurityLevel.L1)
    storage_url: str | None = Field(default=None, max_length=512)
    content_hash: str | None = Field(default=None, max_length=64)
    # --- 0163：原文阅览所需元数据 ---
    mime_type: str | None = Field(default=None, max_length=120)
    file_size: int | None = Field(default=None, ge=0)
    preview_kind: str | None = Field(default=None, max_length=20)
    vectorized_at: datetime | None = None


class DocumentUpdate(CamelModel):
    """更新文档的请求体（Phase 5.1）。所有字段可选。"""
    document_name: str | None = Field(default=None, max_length=255)
    document_type: str | None = Field(default=None, min_length=1, max_length=30)
    version: str | None = Field(default=None, max_length=20)
    status: DocumentStatus | None = Field(default=None)
    owner: str | None = Field(default=None, max_length=100)
    effective_date: date | None = Field(default=None)
    security_level: DocumentSecurityLevel | None = Field(default=None)
    storage_url: str | None = Field(default=None, max_length=512)
    content_hash: str | None = Field(default=None, max_length=64)
    mime_type: str | None = Field(default=None, max_length=120)
    file_size: int | None = Field(default=None, ge=0)
    preview_kind: str | None = Field(default=None, max_length=20)
    vectorized_at: datetime | None = None
    # --- 0165：AI 上下文开关（人工）---
    ai_context_enabled: bool | None = None
    ai_context_note: str | None = Field(default=None, max_length=200)


class DocumentRead(CamelModel):
    """文档响应（Phase 5.1）。"""
    id: int
    document_id: str
    document_name: str
    # 读视图用 str：库里可能存在字典运行时新增（枚举没有）的类型，
    # 枚举注解会让 model_validate 抛 ValueError（整页 500）。
    document_type: str
    version: str
    status: DocumentStatus
    owner: str | None = None
    effective_date: date | None = None
    security_level: DocumentSecurityLevel
    storage_url: str | None = None
    content_hash: str | None = None
    mime_type: str | None = None
    file_size: int | None = None
    preview_kind: str | None = None
    vectorized_at: datetime | None = None
    ai_context_enabled: bool = True
    ai_context_note: str | None = None
    created_time: datetime
    updated_time: datetime


class DocumentImageObjectRead(CamelModel):
    """文档图片对象（批 4b T6）：引用卡片「含图」用。

    ``media_url`` 仅在图片字节可用（``media_key`` 非空）时给出——前端不能裸
    ``<img src>``（端点要 Bearer），要走 :func:`fetchImageBlob` 取 blob。
    """

    id: int
    page_number: int
    source_kind: str
    bbox: list[float] | None = None
    ocr_text: str | None = None
    media_url: str | None = None


class DocumentImageListRead(CamelModel):
    """版本内的图片对象列表（``id`` 升序，顺序稳定便于前端取首页图）。"""

    images: list[DocumentImageObjectRead] = Field(default_factory=list)


class DocumentPreviewAnchorRead(CamelModel):
    """引用块 → 预览 HTML 锚点（PDF/图片永远返回空数组）。

    V1.4 A03.02：新增 ``locator``（**加性**）—— 块级定位符
    （Excel：页签 + 单元格范围 + 行/列起止；文本：页码 + 章节 + 段号）。
    PDF 的**页框 + 坐标系**不在这里（PDF 无 ``blk-*`` 锚点 ⇒ 本端点对 PDF
    仍返回空数组），PDF 页框走**证据信封**的 ``locator``
    （``GET /api/v1/evidences/{id}/target``）。
    """

    block_id: str
    anchor_id: str
    page: int | None = None
    section_name: str | None = None
    paragraph_no: int | None = None
    text_excerpt: str
    #: V1.4 A03.02：块级定位符（加性；取不到就是空 dict，不猜）。
    locator: dict | None = None


class DocumentGraphRebuildRead(CamelModel):
    """REGRAPH 回执：同文档同发布版本重复调用计数不增（幂等 MERGE）。"""

    rebuilt_facts: int
    rebuilt_edges: int
    skipped: int


class DocumentJobCreate(CamelModel):
    """文档处理任务操作请求（批 0 + 批 3b Task 5）。

    - ``RETRY``：把最新失败任务置回 ``QUEUED`` 且 **``attempt`` 归零**
      （归零才能重新走满 3 次退避阶梯——见 ``document_jobs._retryFailedJob``）；
    - ``REINDEX``：重新登记一个完整处理任务（目录须存在；FULL 形态，重跑
      解析 + 索引，批 2a 审计链语义不变）；
    - ``REINDEX_INDEX``（批 3b Task 5）：只跑 INDEX 段——沿用目标 READY
      parse_run 的 DB blocks 重建向量，不重新解析/不新建 parse_run，
      随后走与首次索引一致的发布链（见 ``document_reindex_service``）。

    批 0 的幂等以「同 catalog 已有活动任务即复用」实现，
    ``idempotency_key`` 仅作请求契约预留，不参与去重。
    """
    kind: Literal["RETRY", "REINDEX", "REINDEX_INDEX"]
    idempotency_key: str | None = Field(default=None, max_length=64)


class DocumentIndexRollbackCreate(CamelModel):
    """v2 批次回退请求体（批 3b Task 5）。

    ``target_index_run_id`` 缺省（None）= 回退到上一 VERIFIED 批次（当前
    指针之外的最近一个）；显式指定须为该目录的 VERIFIED 批次（RETIRED
    批次数据已删，不可复活 ⇒ 409）。
    """
    target_index_run_id: int | None = None


class DocEntityRelationCreate(CamelModel):
    """创建文档-实体关联的请求体（Phase 5.1 + entity_key VARCHAR）。

    ``valid_from`` / ``valid_to`` = 关联**自身**的有效期窗口（0225 写入口，
    V1.4 关系有效期缺口）：**可选**。
    - 不传（两者皆空）⇒ 无期限约束 = 恒有效 ⇒ 与 0225 之前**逐条一致**
      （存量行零改写、既有调用方零影响）；
    - 窗口口径唯一定义在 ``app/services/knowledge/relation_validity.py``
      （写侧校验 + 读侧判定共用一份）。

    ⚠️ naive 时刻（JSON 不带时区偏移）按 **UTC** 归一（写入口统一处理）。
    """
    document_id: str = Field(..., min_length=1, max_length=50)
    entity_type: RelationEntityType = Field(...)
    entity_key: str = Field(..., min_length=1, max_length=100)
    relation_type: DocEntityRelationType = Field(default=DocEntityRelationType.CONTRACT)
    valid_from: datetime | None = Field(
        default=None,
        description="关联有效期起点（不传 = 无起点 / 恒有效窗口）",
    )
    valid_to: datetime | None = Field(
        default=None,
        description="关联有效期终点（不传 = 无终点 / 恒有效窗口）",
    )


class DocEntityRelationUpdate(CamelModel):
    """更新文档-实体关联（所有字段可选，只改传了的）。

    ``valid_from`` / ``valid_to`` = 关联**自身**的有效期窗口（0225 写入口）：
    - **不传** ⇒ 不动窗口；
    - **显式传 ``null``** ⇒ **清空**该端（窗口退回「无期限约束」= 恒有效）；
    - 只改一端时按**改后**的完整窗口校验（终点必须晚于起点）。

    ⚠️ 与其它可选字段不同：``entity_type`` 等传 ``null`` 等于「不改」，
    而窗口的 ``null`` 有明确语义（清空）⇒ service 层按 ``model_fields_set``
    区分「没传」与「显式传 null」。
    """

    entity_type: RelationEntityType | None = Field(default=None)
    entity_key: str | None = Field(default=None, min_length=1, max_length=100)
    relation_type: DocEntityRelationType | None = Field(default=None)
    valid_from: datetime | None = Field(
        default=None, description="关联有效期起点（显式传 null = 清空）"
    )
    valid_to: datetime | None = Field(
        default=None, description="关联有效期终点（显式传 null = 清空）"
    )


class DocEntityRelationRead(CamelModel):
    """文档-实体关联响应（Phase 5.1 + entity_key VARCHAR）。"""
    id: int
    document_id: str
    entity_type: RelationEntityType
    entity_key: str
    relation_type: DocEntityRelationType
    valid_from: datetime | None = None
    valid_to: datetime | None = None


class DocEntityRelationCandidateRead(CamelModel):
    """待复核关联候选响应（0200）。

    ``entity_type`` 用 str 而非注册表校验类型：候选择优来自 LLM 抽取，
    读面不应因业务对象注册表未 warmUp 或历史数据而 500。
    """
    id: int
    document_id: str
    entity_type: str
    entity_key: str
    relation_type: str
    confidence: float
    reason: str | None = None
    status: str
    extracted_by: str | None = None
    reviewed_by: str | None = None
    reviewed_time: datetime | None = None


class CandidateReviewRequest(CamelModel):
    """复核决策：accept=True 转正，False 否决。"""
    accept: bool


def _normalizeDataLayer(value: str | None) -> str | None:
    """data_layer 边界归一化：strip + upper，空串 → None 通配。

    工具声明规范大写层（DIM/DWD/FEATURE…）。大小写/空白不一致会静默 fail-closed
    （看似授权实则分层匹配失败 → 403，难排查），故在写入边界统一后再比较。
    """
    if value is None:
        return None
    normalized = value.strip().upper()
    return normalized or None


def _normalizeDataObject(value: str | None) -> str:
    """data_object 边界归一化：strip + upper；空串/None → ValueError（Pydantic 422）。

    与 _normalizeDataLayer 区别：data_object 不允许 None（ACL 主体必填），
    空串/纯空白视同未提供。
    """
    if value is None:
        raise ValueError("data_object 不能为空")
    normalized = value.strip().upper()
    if not normalized:
        raise ValueError("data_object 不能为空字符串")
    return normalized


class AgentAccessPolicyCreate(CamelModel):
    """创建 Agent 访问策略请求（Phase 6.1）。"""

    data_object: str = Field(..., min_length=1, max_length=128)
    permission: AgentPermission = Field(default=AgentPermission.READ)
    data_layer: str | None = Field(
        default=None, max_length=32, description="数据层（DIM/DWD/FEATURE…；None=跨层通配）"
    )
    notes: str | None = Field(default=None, max_length=2000)

    # data_object 必须与 data_layer 一样在边界归一化：运行时按
    # ``p.data_object == tool.data_object`` **精确比对**（工具侧的值已在
    # AgentToolAssembly.assemble 归一为 strip+upper）。少这一步，管理员填
    # "supplier " 会存成原样、策略永不命中，而写入本身毫无报错 —— 授权静默
    # 失效，最终表现成 403。AgentToolConfigCreate 早就有这个校验器，此处补齐。
    _check_data_object = field_validator("data_object")(_normalizeDataObject)
    _check_data_layer = field_validator("data_layer")(_normalizeDataLayer)


class AgentAccessPolicyUpdate(CamelModel):
    """更新 Agent 访问策略请求（Phase 6.1）。"""

    permission: AgentPermission | None = None
    data_layer: str | None = Field(
        default=None, max_length=32, description="数据层（DIM/DWD/FEATURE…；None=跨层通配）"
    )
    notes: str | None = Field(default=None, max_length=2000)

    _check_data_layer = field_validator("data_layer")(_normalizeDataLayer)


class AgentAccessPolicyRead(CamelModel):
    """Agent 访问策略响应（Phase 6.1）。"""

    id: int
    data_object: str
    permission: AgentPermission
    data_layer: str | None = None
    notes: str | None = None
    created_time: datetime | None = None


def _allowedAgentDomains() -> tuple[str, ...]:
    """域词表当前合法值（feat-data-domain-layer：SSOT 已迁 DB）。

    dataDomainRegistry 已 warmUp → DB enabled 集（管理端可动态加域）；
    未 warmUp（单测/极早期启动）→ AGENT_DATA_DOMAINS 常量 fallback。
    **授权词表语义不变**：两个来源都是闭合集合，绝不允许未加载即放行。
    """
    if dataDomainRegistry.isWarmedUp():
        return tuple(sorted(dataDomainRegistry.getEnabled()))
    return AGENT_DATA_DOMAINS


def _allowedAgentLayers() -> tuple[str, ...]:
    """层词表当前合法值（feat-data-domain-layer 方案 2：SSOT 已迁 DB）。

    layerRuleRegistry 已 warmUp → data_layer_rule 全部 enabled 层（含 FEATURE
    手工声明层）；未 warmUp → AGENT_DATA_LAYERS 常量 fallback。
    """
    if layerRuleRegistry.isWarmedUp():
        return layerRuleRegistry.distinctLayers()
    return AGENT_DATA_LAYERS


def _vocabCheckDomains(values: list[str]) -> list[str]:
    """域归一化 + 词表校验 + 去重保序；非法值抛 ValueError（Pydantic 422）。"""
    allowed = _allowedAgentDomains()
    normalized = [normalizeAgentDomain(x) for x in values]
    rejected = [x for x in normalized if x not in allowed]
    if rejected:
        raise ValueError(MSG_AGENT_DOMAIN_NOT_IN_VOCAB.format(
            value=",".join(rejected), allowed=",".join(allowed)
        ))
    seen: set[str] = set()
    deduped: list[str] = []
    for x in normalized:
        if x not in seen:
            seen.add(x); deduped.append(x)
    return deduped


def _vocabCheckLayers(values: list[str]) -> list[str]:
    """层归一化 + 词表校验 + 去重保序；复用既有 `_normalizeDataLayer`（None → None 会被过滤）。"""
    allowed = _allowedAgentLayers()
    normalized = [n for n in (_normalizeDataLayer(x) for x in values if x is not None) if n]
    rejected = [x for x in normalized if x not in allowed]
    if rejected:
        raise ValueError(MSG_AGENT_LAYER_NOT_IN_VOCAB.format(
            value=",".join(rejected), allowed=",".join(allowed)
        ))
    seen: set[str] = set()
    deduped: list[str] = []
    for x in normalized:
        if x not in seen:
            seen.add(x); deduped.append(x)
    return deduped


class AgentDefinitionCreate(CamelModel):
    """创建 Agent 注册请求（Phase 6.1）。

    owner 不在 DTO 中：由 actor.departments[0] 派生（entity_mapping 同模式），
    防止 client 任意声明 owner 越权；actor.departments 为空 → owner=None →
    仅 admin 可改。
    """

    agent_code: str = Field(
        ...,
        min_length=1,
        max_length=64,
        pattern=r"^[A-Z][A-Z0-9_]*$",
        description=MSG_SCHEMA_AGENT_CODE,
    )
    agent_name: str = Field(..., min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=8000)
    trigger_type: AgentTriggerType = Field(default=AgentTriggerType.USER_QUESTION)
    response_latency: AgentResponseLatency = Field(
        default=AgentResponseLatency.REALTIME
    )
    data_domains: list[str] = Field(default_factory=list)
    data_layers: list[str] = Field(default_factory=list)
    status: AgentStatus = Field(default=AgentStatus.DRAFT)
    version: str | None = Field(default=None, max_length=32)
    tool_name: str | None = Field(default=None, max_length=64)
    tool_name_updated_at: datetime | None = Field(default=None)
    policies: list[AgentAccessPolicyCreate] = Field(default_factory=list)

    _check_domains = field_validator("data_domains")(_vocabCheckDomains)
    _check_layers = field_validator("data_layers")(_vocabCheckLayers)

    @field_validator("tool_name")
    @classmethod
    def _validateToolName(cls, v, info):
        return _validateToolNameShared(v, info)


class AgentDefinitionUpdate(CamelModel):
    """更新 Agent 注册请求（Phase 6.1）。

    全部字段可选；exclude_unset 模式下未传字段不动。policies 不在此处更新
    （走独立 /policies 子端点，便于事务粒度更细）。
    """

    agent_name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=8000)
    trigger_type: AgentTriggerType | None = None
    response_latency: AgentResponseLatency | None = None
    data_domains: list[str] | None = None
    data_layers: list[str] | None = None
    status: AgentStatus | None = None
    version: str | None = Field(default=None, max_length=32)
    tool_name: str | None = Field(default=None, max_length=64)
    tool_name_updated_at: datetime | None = Field(default=None)

    @field_validator("data_domains")
    @classmethod
    def _check_domains_update(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        return _vocabCheckDomains(v)

    @field_validator("data_layers")
    @classmethod
    def _check_layers_update(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        return _vocabCheckLayers(v)

    @field_validator("tool_name")
    @classmethod
    def _validateToolName(cls, v, info):
        return _validateToolNameShared(v, info)


class AgentDefinitionRead(CamelModel):
    """Agent 注册响应（Phase 6.1）。

    Phase 6.4 扩展：新增 ``runnable`` 派生字段（SSOT），表示该 Agent
    是否可通过 ``POST /agents/{code}/run`` 调用。判定：
    ``status == ACTIVE and cache has tool_name binding``。
    仅注册元数据、未绑定工具的 Agent（如 SUPPLIER_OTD_REPORT /
    PROCUREMENT_COPILOT）即使 status=active，runnable=False。
    """

    id: int
    agent_code: str
    agent_name: str
    description: str | None = None
    trigger_type: AgentTriggerType
    response_latency: AgentResponseLatency
    data_domains: list[str]
    data_layers: list[str]
    status: AgentStatus
    owner: str | None = None
    version: str
    policies: list[AgentAccessPolicyRead] = Field(default_factory=list)
    updated_time: datetime | None = None
    created_time: datetime
    tool_name: str | None = None
    tool_name_updated_at: datetime | None = None
    runnable: bool = False


class AgentToolOption(CamelModel):
    """Agent 可绑定工具的展示选项（Phase 7 feat-agent-tool-binding Task 5）。

    来自 ``agent_tool_registry.all()``；前端 tool 下拉数据源。
    ``data_object`` / ``data_layers`` 用于前端预校验（tool 选择后必须覆盖 tool 层）。
    """

    name: str
    description: str
    data_object: str
    data_layers: list[str]


class AgentOptionsRead(CamelModel):
    """Agent 编辑选项下拉数据（Phase 7 feat-agent-vocabulary + Task 5 tool binding）。

    返回 ``AGENT_DATA_DOMAINS`` / ``AGENT_DATA_LAYERS`` 词表常量 +
    ``agent_tool_registry.all()`` 工具列表（按 name 排序），由
    ``app.domain.agent_vocabulary`` / ``app.services.agent_tools`` 模块分别提供。
    字段名 ``domains`` / ``layers`` 是顶层 options，不带 ``data_`` 前缀
    （避免与嵌套在 AgentDefinition 内的 data_domains/data_layers 混淆）。
    前端 useAgentOptions() 拉一次缓存；同时下发 tool 选项，避免前端再请求
    /agent-tools 单独接口。
    """

    domains: list[str]
    layers: list[str]
    tools: list[AgentToolOption] = Field(default_factory=list)


class AgentRunRequest(CamelModel):
    """Agent 运行请求（POST /agents/{code}/run，Phase 6.4）。"""

    input: str = Field(
        ...,
        min_length=1,
        max_length=4000,
        description=MSG_SCHEMA_AGENT_RUN_INPUT,
    )


class AgentRunRead(CamelModel):
    """Agent 运行时执行结果（Phase 6.4 feat-agent-runtime-mvp）。

    run() 成功时返回；失败（Agent 不存在 / 不可运行 / 策略拦截 / 参数缺失）
    抛领域异常（404 / 409 / 403 / 422），由全局 DomainError handler 映射。
    result 为 Tool 原始输出（JSON-serializable）；answer 为人类可读回答。
    """

    agent_code: str
    agent_name: str
    agent_owner: str | None = None
    tool: str
    result: dict
    answer: str
    # P1-01（V1.3 切片三）：执行号 —— Agent **直调**入口与编排入口同名同义
    # （多步的执行号 = 编排 run id）。直调自己建一把号，并让工具执行产生的
    # 证据行挂同一把号（同一执行上下文取号，不重复创建）。
    execution_id: str | None = None
    # D08（V1.4 FIX-04）：执行时核验过的 agent_tool_config.version 快照 ——
    # 与执行上下文里的 tool_invocation 证据同源（V9「当前状态证据」的可观测面）。
    tool_version: int | None = None
    tokens_used: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0
    llm_model_name: str | None = None
    executed_at: datetime


class AgentScheduleCreate(CamelModel):
    """创建 Agent 定时调度（POST /agents/{code}/schedules，Phase 7 G5）。"""

    cron_expression: str = Field(
        ...,
        min_length=1,
        max_length=64,
        description=MSG_SCHEMA_SCHEDULE_CRON,
    )
    params: dict = Field(
        default_factory=dict,
        description=MSG_SCHEMA_SCHEDULE_INPUT,
    )
    user_id: int | None = Field(
        default=None,
        description=(
            "执行身份（users.id）：定时作业以该用户身份执行 ⇒ 表级 ACL 对定时任务"
            "同样生效；不传 = 创建者本人（0202）"
        ),
    )


class AgentScheduleRead(CamelModel):
    """Agent 定时调度（Phase 7 G5）。"""

    id: int
    agent_code: str
    cron_expression: str
    params: dict
    is_active: bool
    last_run_at: datetime | None = None
    next_run_at: datetime | None = None
    #: 执行身份（users.id）；None = 没有可还原身份 ⇒ 该调度会被跳过（0202）
    user_id: int | None = None
    created_time: datetime
    updated_time: datetime


class AgentRunLogRead(CamelModel):
    """Agent 定时调度执行记录（Phase 7 G5）。"""

    id: int
    schedule_id: int | None = None
    agent_code: str
    status: str
    answer: str | None = None
    error: str | None = None
    tokens_used: int = 0
    cost: float = 0.0
    actor: str
    started_at: datetime
    finished_at: datetime


# ---------------------------------------------------------------------------
# AgentToolConfig DTOs (feat-agent-tool-config-db, 2026-09-03)
# ---------------------------------------------------------------------------


class _UnsetType:
    """「未提供」哨兵值（区分 PATCH 语义中的「字段未传」与「显式置空/默认值」）。

    模式参考 entity_mapping_service / kpi_catalog_service 的 PATCH DTO：
    - 默认值 = UNSET（未提供 → 跳过）
    - 显式赋 None = 清除（仅 nullable 字段允许）
    - 显式赋非 None = 更新
    """

    __slots__ = ()

    def __repr__(self) -> str:
        return "UNSET"

    @classmethod
    def __get_pydantic_core_schema__(cls, source_type, handler):
        from pydantic_core import core_schema

        return core_schema.no_info_plain_validator_function(
            lambda v: v, serialization=core_schema.plain_serializer_function_ser_schema(lambda _: None)
        )


UNSET: _UnsetType = _UnsetType()


class AgentToolConfigBase(CamelModel):
    """Agent 工具配置基础字段（Create/Read 共享；Update 由 UnsetType 区分「未提供」）。"""

    description: str | None = Field(default=None, max_length=2000)
    data_object: str = Field(min_length=1, max_length=128)
    data_layers: list[str] = Field(default_factory=list)
    input_schema: dict = Field(default_factory=dict)
    handler_kind: AgentToolHandlerKind
    handler_ref: str = Field(min_length=1, max_length=64)
    arg_extractor_kind: str = Field(default="supplier_key", max_length=64)


class AgentToolConfigCreate(AgentToolConfigBase):
    """创建 Agent 工具配置请求。"""

    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")

    _check_data_object = field_validator("data_object")(_normalizeDataObject)


class AgentToolConfigUpdate(CamelModel):
    """更新 Agent 工具配置请求（PATCH 语义；name 不可改，version 必传用于乐观锁）。"""

    description: _UnsetType | str | None = UNSET
    data_object: _UnsetType | str = UNSET
    data_layers: _UnsetType | list[str] = UNSET
    input_schema: _UnsetType | dict = UNSET
    handler_kind: _UnsetType | AgentToolHandlerKind = UNSET
    handler_ref: _UnsetType | str = UNSET
    arg_extractor_kind: _UnsetType | str = UNSET
    enabled: _UnsetType | bool = UNSET
    version: int  # required for optimistic lock

    @field_validator("data_object")
    @classmethod
    def _v_data_object(cls, v):
        if isinstance(v, _UnsetType):
            return v
        return _normalizeDataObject(v)


class AgentToolConfigRead(AgentToolConfigBase):
    """Agent 工具配置响应。"""

    id: int
    name: str
    version: int
    enabled: bool
    created_time: datetime
    updated_time: datetime | None


# ===== 业务对象注册表（Phase 4.4） =====


class BusinessObjectCreate(CamelModel):
    """创建业务对象 (Phase 4.4；feat-data-domain-layer 收紧 header/主域必填)."""

    code: BusinessObjectCodeNew = Field(...)
    name: str = Field(..., min_length=1, max_length=100)
    # 0133 起收紧为必填（规则①）：无本体类的 BO 无法参与图谱与问答
    header_class_id: int | None = Field(default=None)
    graph_label: str | None = Field(default=None, max_length=100)
    # 规则②：主域必填且唯一（附域经 attachedDomainIds）；必须为已启用的域
    primary_domain_id: DataDomainCodeType = Field(...)
    attached_domain_ids: list[DataDomainCodeType] = Field(default_factory=list)
    description: str | None = Field(default=None, max_length=4000)


class BusinessObjectUpdate(CamelModel):
    """更新业务对象 (code 不可改)."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    header_class_id: int | None = None
    graph_label: str | None = Field(default=None, max_length=100)
    primary_domain_id: DataDomainCodeType | None = None
    attached_domain_ids: list[DataDomainCodeType] | None = None
    description: str | None = Field(default=None, max_length=4000)


class BusinessObjectRead(CamelModel):
    """业务对象响应。

    created_time / updated_time 允许缺省（与 LlmConfigRead 同模式）：DTO 也用于
    未落库的构造场景，时间戳由 TimestampMixin 在持久化时补齐。

    **责任归属（UI-B03 · V1.3）**：四列皆可空，来源是**头表类**
    （``header_class_id`` → ``ontology_class``）的维护元数据
    ``responsible_department`` / ``responsible_user``，显示名由服务端解析
    （``organizations.name`` / ``users.display_name``）。口径与本体类卡片视图
    （V1.2 §3.1）一致 ⇒ 标识解析不到实体时**显示名为空**（未建立关联 = 未填）。

    ⚠️ **不是** ``ontology_class.object_owner``：那是 ACL 归属（创建者部门），
    把它当「责任人」等于让「改责任人」变成「改权限」。

    ⚠️ **发布状态（UI-B03 · 迁移 0234）**：来自**权威发布指针**
    ``business_object.published_release_id`` → ``semantic_release.status``。
    指针由**发布写路径**（``SemanticReleaseService.activate`` / 回滚副本激活）
    写入，读侧**只读指针** ⇒ **不**用「对象是否出现在 ACTIVE manifest 里」
    推导（那条路既会漏也会留）。``publish_status`` 取值由
    ``semantic_release.status`` **映射**而来（不新造生命周期）：

    - ``ACTIVE`` → ``PUBLISHED``（已发布）
    - ``ARCHIVED`` → ``ARCHIVED``（已归档）
    - ``VALIDATED`` → ``PENDING``、``DRAFT`` → ``DRAFT``（兜底，实际不可达）
    - 指针为空 → ``None``（**未知**：不回落成「已发布」）

    完整映射表见 ``app/services/business_object_publish.py``。
    """

    code: BusinessObjectCodeType
    name: str
    header_class_id: int | None = None
    primary_domain_id: str
    attached_domain_ids: list[str] = Field(default_factory=list)
    graph_label: str | None = None
    description: str | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None
    responsible_department: str | None = None
    responsible_department_name: str | None = None
    responsible_user: str | None = None
    responsible_user_name: str | None = None
    #: 对外发布状态（PUBLISHED / ARCHIVED / DRAFT / PENDING / None=未知）
    publish_status: str | None = None
    #: 权威发布指针（semantic_release.id）
    published_release_id: int | None = None
    #: 发布版本号（semantic_release.version，展示用）
    published_release_version: str | None = None


class DataDomainCreate(CamelModel):
    """创建数据域（feat-data-domain-layer 方案 1）。"""

    # create payload paradox 同 BO：format-only，存在性由 DB PK 约束兜底
    code: BusinessObjectCodeNew = Field(...)
    name: str = Field(..., min_length=1, max_length=100)
    primary_org_id: int | None = None
    description: str | None = Field(default=None, max_length=4000)
    enabled: bool = True


class DataDomainUpdate(CamelModel):
    """更新数据域（code 不可改）。"""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    primary_org_id: int | None = None
    description: str | None = Field(default=None, max_length=4000)
    enabled: bool | None = None


class DataDomainRead(CamelModel):
    """数据域响应（含主管理组织名称，供管理页直显）。"""

    code: str
    name: str
    primary_org_id: int | None = None
    primary_org_name: str | None = None
    description: str | None = None
    enabled: bool = True
    created_time: datetime | None = None
    updated_time: datetime | None = None


class DataLayerCountRead(CamelModel):
    """单层数据表计数（feat-data-domain-layer 方案 2）。"""

    layer: str
    table_count: int


class DataSourceLayersRead(CamelModel):
    """按数据源探测的数据层分布（cache-only；miss 时 fromCache=false）。"""

    datasource_id: int
    schema_name: str
    from_cache: bool
    total_tables: int = 0
    unknown_tables: int = 0
    layers: list[DataLayerCountRead] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# feat-feature-rule-config (Phase 9): Feature Rule DTOs (spec §9.1)
# ---------------------------------------------------------------------------


class FeatureRuleThresholdRead(CamelModel):
    severity: Severity
    operator: RuleOperator
    threshold_value: Decimal
    unit: str | None
    threshold_order: int


class FeatureRuleThresholdCreate(CamelModel):
    severity: Severity
    operator: RuleOperator
    threshold_value: Decimal
    unit: str | None = None
    threshold_order: int = 1


class FeatureRuleThresholdSuggestion(CamelModel):
    """parse-description LLM 输出（spec §7.1 + §9.1）。"""

    feature_name: str
    severity: Severity
    operator: RuleOperator
    threshold_value: Decimal
    unit: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str


class FeatureRuleRead(CamelModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    data_object: str
    data_layer: str
    target_level: str
    feature_name: str
    enabled: bool
    priority: int
    policy_description: str | None
    version: int
    thresholds: list[FeatureRuleThresholdRead]
    created_time: datetime
    updated_time: datetime | None


class FeatureRuleCreate(CamelModel):
    code: str = Field(min_length=1, max_length=64)
    data_object: str
    data_layer: str
    target_level: str
    feature_name: str
    enabled: bool = True
    priority: int = 100
    policy_description: str | None = None
    thresholds: list[FeatureRuleThresholdCreate] = Field(min_length=1)

    @field_validator("thresholds")
    @classmethod
    def _uniqueSeverities(cls, v: list[FeatureRuleThresholdCreate]) -> list[FeatureRuleThresholdCreate]:
        sevs = [t.severity.value for t in v]
        if len(sevs) != len(set(sevs)):
            raise ValueError("thresholds 内 severity 必须唯一")
        return v


class FeatureRuleUpdate(CamelModel):
    """code / data_object / data_layer / target_level / feature_name 不可变。"""

    enabled: bool | _UnsetType = UNSET
    priority: int | _UnsetType = UNSET
    policy_description: str | _UnsetType | None = UNSET
    thresholds: list[FeatureRuleThresholdCreate] | _UnsetType = UNSET
    version: int  # 必填，乐观锁


class FeatureRuleParseDescriptionRequest(CamelModel):
    data_object: str
    data_layer: str
    target_level: str
    natural_language: str = Field(min_length=10, max_length=4000)


class FeatureRuleParseDescriptionResponse(CamelModel):
    suggested_thresholds: list[FeatureRuleThresholdSuggestion]
    reasoning: str
    overall_confidence: float = Field(ge=0.0, le=1.0)
    warnings: list[str]


# ===========================================================================
# 数据质量规则自动生成（dq-rule-auto-generation Task 4）
# ===========================================================================


class GeneratePreviewRequest(CamelModel):
    class_id: int = Field(..., gt=0)
    datasource_id: int = Field(..., gt=0)


class RuleSuggestionRead(CamelModel):
    rule_code: str
    rule_name: str
    rule_type: RuleType
    target_table: str
    target_column: str | None = None
    rule_expression: str | None = None
    threshold: Decimal
    severity: Severity
    derivation_type: DerivationType
    source_property_id: int | None = None
    source_class_id: int | None = None
    confidence: str
    status: str  # NEW / EXISTS
    reason: str


class BlockedPropertyRead(CamelModel):
    property_name: str
    reason: str


class GeneratePreviewResponse(CamelModel):
    class_id: int
    class_name: str
    source_table: str | None = None
    datasource_id: int
    suggestions: list[RuleSuggestionRead] = Field(default_factory=list)
    blocked: list[BlockedPropertyRead] = Field(default_factory=list)


# ===========================================================================
# 数据质量规则自动生成 confirm（dq-rule-auto-generation Task 5）
# ===========================================================================


class GenerateRuleItem(CamelModel):
    """confirm 请求中单条规则条目。"""

    rule_code: str = Field(
        ...,
        min_length=1,
        max_length=100,
        pattern=r"^[A-Z][A-Z0-9_]*$",
    )
    rule_name: str = Field(..., min_length=1, max_length=100)
    target_table: str = Field(..., min_length=1, max_length=100)
    target_column: str | None = Field(default=None, max_length=100)
    rule_type: RuleType
    rule_expression: str | None = None
    threshold: Decimal = Field(default=Decimal("95.00"), ge=0, le=100)
    severity: Severity = Severity.MEDIUM
    source_class_id: int | None = None
    source_property_id: int | None = None
    derivation_type: DerivationType = DerivationType.MANUAL
    description: str | None = None


class GenerateConfirmRequest(CamelModel):
    """confirm 批量写入请求。"""

    datasource_id: int = Field(..., gt=0)
    rules: list[GenerateRuleItem] = Field(..., min_length=1, max_length=500)


class GenerateConfirmResponse(CamelModel):
    """confirm 批量写入响应。"""

    created: list[DataQualityRuleRead] = Field(default_factory=list)
    skipped_codes: list[str] = Field(default_factory=list)


# ===========================================================================
# 数据质量规则自动生成 LLM advisory（dq-rule-auto-generation Task 6）
# ===========================================================================


class ParseDescriptionsRequest(CamelModel):
    """parse-descriptions 请求：给定本体类，让 LLM 从属性描述中提取候选约束。"""

    class_id: int = Field(..., gt=0)
    # 可选 LLM 模型配置 id（前端 modelId）；None 走默认 OPENAI_API_KEY env 路径。
    # 序列化时通过 to_camel alias 输出 modelId（前端约定）。
    model_id: int | None = Field(default=None, gt=0, alias="modelId")


class PropertyConstraintSuggestionRead(CamelModel):
    """LLM 返回的单条候选约束建议。"""

    property_id: int
    property_name: str
    kind: str  # allowed_values | not_null | range | pattern
    values: list[str] | None = None
    # range / pattern 专用字段；allowed_values / not_null 时为 None。
    min_value: str | None = None
    max_value: str | None = None
    regex_pattern: str | None = None
    confidence: float
    rationale: str


class ParseDescriptionsResponse(CamelModel):
    """parse-descriptions 响应。"""

    suggestions: list[PropertyConstraintSuggestionRead] = Field(default_factory=list)
    # 当前类下，已在 ontology_property.allowed_values 写入值的 propertyId 列表；
    # 前端用它初始化 LlmPanel.adoptedIds，让刷新页面也保持已采纳状态。
    persisted_property_ids: list[int] = Field(default_factory=list)


class ApplySuggestionRequest(CamelModel):
    """apply-suggestion 请求：按 kind 派发写入 ontology_property。

    仅 kind 命中的字段会被 service 写入；其它字段即便传也忽略。
    kind 取值：
    - allowed_values → allowed_values 列表
    - not_null       → 仅写 is_not_null=true
    - range          → min_value + max_value 同时存在
    - pattern        → regex_pattern
    """

    property_id: int = Field(..., gt=0)
    # 默认 allowed_values 兼容旧 client（feat-ontology-property-constraints 之前
    # 的 client 只传 propertyId + allowedValues）。whitelist 在 _validateKind。
    kind: str = Field(
        default="allowed_values",
        description="allowed_values | not_null | range | pattern",
    )
    allowed_values: list[str] | None = Field(default=None, min_length=1, max_length=50)
    min_value: str | None = Field(default=None, max_length=50)
    max_value: str | None = Field(default=None, max_length=50)
    regex_pattern: str | None = Field(default=None, max_length=255)

    @field_validator("kind")
    @classmethod
    def _validateKind(cls, v: str) -> str:
        allowed = {"allowed_values", "not_null", "range", "pattern"}
        if v not in allowed:
            raise ValueError(f"kind 必须是 {sorted(allowed)} 之一")
        return v

    @field_validator("regex_pattern")
    @classmethod
    def _validateRegexPattern(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return v
        import re
        try:
            re.compile(v)
        except re.error as e:
            raise ValueError(f"regex_pattern 编译失败：{e}") from e
        return v

    @field_validator("allowed_values")
    @classmethod
    def _validateAllowedValuesNoQuotes(cls, v: list[str] | None) -> list[str] | None:
        """与 OntologyPropertyUpdate 一致：禁止单引号（SQL 注入防护）。"""
        if v is None:
            return v
        for s in v:
            if "'" in s:
                raise ValueError("allowed_values must not contain single quote")
        return v


class ApplySuggestionResponse(CamelModel):
    """apply-suggestion 响应：回写当前所有约束字段，client 可据此刷新。"""

    property_id: int
    kind: str
    allowed_values: list[str] | None = None
    is_not_null: bool | None = None
    min_value: str | None = None
    max_value: str | None = None
    regex_pattern: str | None = None


class DatasourceOption(CamelModel):
    """数据源下拉选项（仅 id + name，轻量）。"""

    id: int
    name: str


class ClassOption(CamelModel):
    """本体类下拉选项（id + class_name 轻量）。"""

    id: int
    class_name: str


class RuleOptionsRead(CamelModel):
    """GET /data-quality/rules/options 响应：规则列表筛选下拉的所有可选值。

    - ruleNames：data_quality_rule 中已用过的 rule_name DISTINCT
    - datasourceIds：active 数据源全量
    - targetTables：data_quality_rule 中已用过的 target_table DISTINCT
    - severities：静态全集（HIGH/MEDIUM/LOW/INFO）
    - classOptions：active 本体类全量（class_name 去重过滤场景下拉）
    """

    rule_names: list[str] = Field(default_factory=list)
    datasource_ids: list[DatasourceOption] = Field(default_factory=list)
    target_tables: list[str] = Field(default_factory=list)
    severities: list[str] = Field(default_factory=list)
    class_options: list[ClassOption] = Field(default_factory=list)


class NextRuleCodeRead(CamelModel):
    """GET /data-quality/rules/next-code 响应（feat-rule-batch-create）。

    前端批量新建向导用：选完类后异步拿建议编码（前端只展示，**不实际占用**）。
    后端在 createRule() 时按 DB 真实 MAX+1 二次校验防并发冲突。
    """

    code: str
    seq: int


class SystemConfigRead(CamelModel):
    """system_config 单行读视图（feat-system-config-admin）。

    key 是不可变主键；value 是可编辑字段；description 是元数据（创建时写入，UI 只读）。
    updated_time 由 DB DEFAULT NOW() 自动维护（每次 UPDATE 也由 ORM 自动刷新）。
    """

    key: str
    value: str | None
    description: str | None
    updated_time: datetime


class SystemConfigUpdate(CamelModel):
    """system_config 更新 payload：仅 value 字段可改。

    - key：URL path param 单独传；payload 不重（防 mass-assignment 改主键）。
    - description：元数据，本计划不允许通过 admin API 改（需 DDL 同步才能让种子和
      UI 一致；见后续 SSOT 治理）。
    - value：必填字段（即便清空也要显式传 None 而非省略；用 min_length=0 允许空串）。
    """

    value: str | None = Field(default=None, max_length=4096)


#: system_config.key 的合法形态：字母开头，仅字母/数字/下划线/点/连字符，≤ 64 字符（DB VARCHAR(64)）。
SYSTEM_CONFIG_KEY_PATTERN = r"^[A-Za-z][A-Za-z0-9_.-]*$"


class SystemConfigCreate(CamelModel):
    """system_config 新增 payload（方案 A：admin UI 可新增配置项）。

    - key：必填主键；创建后不可改（改 key = 删旧建新，不做）。
    - value：可选，省略/空串语义由调用方决定（None = 未配置），最长 4096。
    - description：可选说明，最长 512。
    """

    key: str = Field(min_length=1, max_length=64, pattern=SYSTEM_CONFIG_KEY_PATTERN)
    value: str | None = Field(default=None, max_length=4096)
    description: str | None = Field(default=None, max_length=512)


class BrandingRead(CamelModel):
    """品牌配置读视图（feat-configurable-brand）。

    字段来自 `system_config` 的 4 个品牌键（见 `app/services/branding_service.py`），
    JSON 用 camelCase（`brandName` / `brandNameEn` / `brandShortName` / `brandTitle`）。
    """

    brand_name: str
    brand_name_en: str
    brand_short_name: str
    brand_title: str


# ===========================================================================
# Phase 1.5: Evaluation Report (feat-dq-evaluation-report)
# ===========================================================================


class EvaluationReportCreate(CamelModel):
    """创建评估报告请求。

    class_ids / rule_ids 至少各 1 个（联合约束在 service 层做，因为需要查 DB 验证
    id 真实存在 + 启用）。time_window 必填：开始 ≤ 结束；与 evaluator 的 WHERE
    子句配合（Phase 2 改造）。
    """

    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = Field(default=None)
    class_ids: list[int] = Field(..., min_length=1)
    rule_ids: list[int] = Field(..., min_length=1)
    time_window_start: datetime
    time_window_end: datetime
    tags: list[str] = Field(default_factory=list)
    status: str = Field(default="PUBLISHED")

    @field_validator("status")
    @classmethod
    def _validate_status(cls, v: str) -> str:
        if v not in {"DRAFT", "PUBLISHED"}:
            raise ValueError(f"unsupported status: {v}")
        return v

    @field_validator("time_window_end")
    @classmethod
    def _validate_window(cls, v: datetime, info) -> datetime:
        start = info.data.get("time_window_start")
        if start is not None and v < start:
            raise ValueError("time_window_end must be >= time_window_start")
        return v


class EvaluationReportUpdate(CamelModel):
    """更新报告元数据（仅 name/description/tags/status 可改，class/rule/window 不可改）。

    修改 class/rule/window 必须走 regenerate_snapshot（重新评估并替换 snapshot）。
    """

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None)
    tags: list[str] | None = Field(default=None)
    status: str | None = Field(default=None)

    @field_validator("status")
    @classmethod
    def _validate_status(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if v not in {"DRAFT", "PUBLISHED"}:
            raise ValueError(f"unsupported status: {v}")
        return v


class EvaluationReportProgress(CamelModel):
    """异步评估进度（feat-dq-evaluation-report-progress，2026-09-15）。

    字段语义：
    - stage: "PENDING" | "RUNNING" | "COMPLETED" | "FAILED"
    - completed / total: 已完成规则数 / 总规则数；total=0 表示尚未开始
    - current_rule_id / current_rule_code: 当前正在评估的规则（用于 UI 提示）
    - message: 失败原因或阶段性文字
    - started_at / finished_at: ISO datetime
    """

    stage: str = "PENDING"
    completed: int = 0
    total: int = 0
    current_rule_id: int | None = None
    current_rule_code: str | None = None
    message: str | None = None
    started_at: str | None = None
    finished_at: str | None = None


class EvaluationReportRead(CamelModel):
    """评估报告读模型：含完整 snapshot。

    snapshot 字段直接渲染，详情页零延迟。前端按 snapshot.schema_version 分支渲染。
    progress 字段在异步评估场景下非空；前端轮询 progress 字段拿到当前阶段。
    """

    id: int
    name: str
    description: str | None
    class_ids: list[int]
    rule_ids: list[int]
    time_window_start: datetime
    time_window_end: datetime
    status: str
    tags: list[str]
    snapshot: dict[str, Any]
    snapshot_version: int
    progress: EvaluationReportProgress | None = None
    owner: str | None
    created_by: str
    created_time: datetime
    updated_time: datetime
    deleted_at: datetime | None


class EvaluationReportListRead(CamelModel):
    """报告列表分页响应（不含 snapshot，省带宽）。"""

    rows: list[EvaluationReportRead]
    total: int


class ViolationSampleRead(CamelModel):
    """违规样本读模型。

    feat-sampling-error-visible (2026-09-15)：加 samplingError 字段。
    None = 采样成功或 0 命中；非 None = 异常文本（≤500 chars），前端在 PK 列显式
    提示「采样失败: <msg>」。
    """

    id: int
    report_id: int
    rule_id: int
    datasource_id: int
    target_table: str
    target_column: str | None
    total_violations: int
    sample_size: int
    sample_pk_values: list[dict[str, Any]]
    sampling_error: str | None = None
    captured_at: datetime


class RuleDeltaRead(CamelModel):
    """对比两份报告时，单规则的差异。"""

    rule_id: int
    rule_code: str
    pass_rate_left: float | None
    pass_rate_right: float | None
    delta: float | None
    status_change: str  # "IMPROVED" | "REGRESSED" | "UNCHANGED" | "ADDED" | "REMOVED"


class DimensionDeltaRead(CamelModel):
    """对比两份报告时，单维度的差异。"""

    name: str  # completeness/validity/...
    left: float | None
    right: float | None
    delta: float | None


class EvaluationReportCompareRead(CamelModel):
    """对比两份报告的完整响应。"""

    left_id: int
    right_id: int
    overall_left: float | None
    overall_right: float | None
    overall_delta: float | None
    dimension_deltas: list[DimensionDeltaRead]
    rule_deltas: list[RuleDeltaRead]
    rules_in_left_only: list[int]
    rules_in_right_only: list[int]


class EvaluationReportShareCreate(CamelModel):
    """创建分享 token 请求。"""

    expires_in_days: int = Field(default=7, ge=1, le=30)


class EvaluationReportShareRead(CamelModel):
    """分享 token 读模型（创建时返回 token + url；解析时返回 report）。"""

    id: int
    report_id: int
    share_token: str
    share_url: str | None = None  # 仅创建时返回；解析时为 None
    expires_at: datetime
    access_count: int
    created_by: str
    created_at: datetime


class EvaluationReportScheduleCreate(CamelModel):
    """创建定时报告配置。"""

    name: str = Field(..., min_length=1, max_length=200)
    cron_expression: str = Field(..., min_length=1, max_length=100)
    class_ids: list[int] = Field(..., min_length=1)
    rule_ids: list[int] = Field(..., min_length=1)
    time_window_type: ReportTimeWindowType
    recipients: list[str] = Field(default_factory=list)  # user_id[]
    enabled: bool = Field(default=True)

    @field_validator("time_window_type", mode="before")
    @classmethod
    def _coerce_window_type(cls, v: Any) -> ReportTimeWindowType:
        # 入参可能是 ORM Enum 实例 / 字符串，统一走枚举校验：
        # schema 接受 3 个枚举值（LAST_7D / LAST_30D / LAST_RUN），
        # 不再裸定义字符串集合（避免加第四个值时漏改）。
        try:
            return ReportTimeWindowType(v)
        except ValueError as e:
            raise ValueError(f"unsupported time_window_type: {v}") from e


class EvaluationReportScheduleUpdate(CamelModel):
    """更新定时配置（cron / enabled / recipients 等可改；class/rule/window_type 不允许改，要重建）。"""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    cron_expression: str | None = Field(default=None, min_length=1, max_length=100)
    recipients: list[str] | None = Field(default=None)
    enabled: bool | None = Field(default=None)


class EvaluationReportScheduleRead(CamelModel):
    """定时配置读模型。"""

    id: int
    name: str
    cron_expression: str
    class_ids: list[int]
    rule_ids: list[int]
    time_window_type: str
    recipients: list[str]
    enabled: bool
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_report_id: int | None
    owner: str | None
    created_by: str
    created_time: datetime
    updated_time: datetime


# =============================================================================
# Wiki ↔ Ontology Link（feat-wiki-ontology-link）
# =============================================================================


class WikiLinkOut(BaseModel):
    id: int
    page_id: str
    chunk_id: str | None
    ontology_type: str
    ontology_id: int
    # 本体对象名（列表展示用）。对象已删/不存在时为 None，前端回退显示 ID。
    ontology_name: str | None = None
    ontology_alias: str | None = None
    weight: float
    note: str | None
    created_by: int
    revoked_time: datetime | None


class WikiLinkableTargetOut(BaseModel):
    id: int
    type: str  # 'class' | 'property' | 'metric'
    name: str
    alias: str | None
    description: str | None


# =============================================================================
# M0 Unified ID（v3.1 架构升级）
# =============================================================================


class IdMappingCreate(CamelModel):
    """创建 id_mapping 的请求体。

    **刻意不接受跨库落点**（``pgTable`` / ``pgId`` / ``neo4jNodeId`` /
    ``milvusCollection`` / ``milvusId``）：这三库列是三库对齐的**结论**，不是
    调用方可声明的输入。若允许传入，回填会按「``milvus_id IS NULL`` = 尚未同步」
    筛选，被乐观写死的行会被跳过 —— 向量/节点从未创建，行却声称已同步，形成
    静默的三库漂移。

    ``extra="forbid"``：传了就是 422 显式报错，而不是静默丢弃（静默丢弃会让
    调用方以为自己写的指针生效了）。服务端需要写 PG 落点时，走
    ``IdMappingService.register(..., pg_table=, pg_id=)`` 显式关键字参数。
    """

    model_config = ConfigDict(extra="forbid")

    # 宽度上限与 `id_mapping` 列宽同源（`app.domain.id_mapping`），避免两处漂移
    business_object: str = Field(..., min_length=1, max_length=BUSINESS_OBJECT_MAX_LENGTH)
    external_id: str = Field(..., min_length=1, max_length=EXTERNAL_ID_MAX_LENGTH)


class IdMappingUpdate(CamelModel):
    """更新 id_mapping 的请求体（partial）。"""
    pg_table: str | None = Field(default=None, max_length=64)
    pg_id: str | None = Field(default=None, max_length=128)
    neo4j_node_id: str | None = Field(default=None, max_length=128)
    milvus_collection: str | None = Field(default=None, max_length=64)
    milvus_id: str | None = Field(default=None, max_length=128)


class IdMappingRead(CamelModel):
    """id_mapping 响应体。"""
    unified_id: str
    business_object: str
    external_id: str
    pg_table: str | None
    pg_id: str | None
    neo4j_node_id: str | None
    milvus_collection: str | None
    milvus_id: str | None
    created_time: datetime
    updated_time: datetime
