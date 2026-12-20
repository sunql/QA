"""C4 受控查询契约（P1-04 · V1.4「运行态语义编译」）。

本模块是 C4 的**唯一契约面**：输入 DTO、输出 DTO、稳定原因码与错误类型。
口径（详见 ``Harness/changes/2026-12-20-v14-p104/C4-contract.md``）：

- **结构化输入**：对象 code、受控条件、维度、指标、粒度、时间窗、分页、
  实例引用、语义版本钉住（可选）；**不接收任意 SQL / 数据源覆盖 / 角色覆盖**
  （请求 DTO 一律 ``extra="forbid"``，多传字段在 400/422 边界即被拒）。
- **服务端确定授权**：调用方身份、可见组织、允许来源由服务端从
  ``CurrentUser`` 与发布绑定解析；请求里的 ``orgCodes`` / ``source`` 只能
  **收窄**，不能扩权（越权 ⇒ fail-closed + 稳定原因码）。
- **语义版本**：复用 ONT-03 的 ``semantic_release`` 发布版本（releaseId /
  version / manifestHash / schemaVersion / baseReleaseId），**不新建第二套版本
  体系**；未发布 / 已失效（非 ACTIVE）的版本不进入运行态编译。
- **输出**：结果行（执行层按同一 DTO 回填）、粒度、单位、过滤、时间窗、
  语义版本标识、可回查的实例引用（rowKey 含来源 + 组织 + 业务键）；
  不返回 SQL 文本、凭据或连接地址。

稳定原因码（跨层契约，勿随意改名）：

=============================  =============================================
code                           含义
=============================  =============================================
``c4_invalid_request``          请求结构不合法（重复项 / 超限）
``c4_object_not_found``         发布快照里没有该业务对象
``c4_object_not_queryable``     对象未绑头类 / 头类无源表 / 主域未启用
``c4_property_not_in_class``    属性不属于对象头类（含继承链）
``c4_property_not_bound``       属性在发布绑定里没有物理列
``c4_dimension_invalid``        维度列表非法（空项 / 重复 / 超限）
``c4_condition_invalid``        受控条件形态非法（算子 / 值形状）
``c4_condition_value_invalid``  条件值违反属性约束（值域 / 范围 / 正则 / 类型）
``c4_metric_not_found``         指标不在发布快照里
``c4_metric_class_mismatch``    指标锚定类与对象类无关联（非法关联）
``c4_grain_unsupported``        粒度不支持或与时间属性组合非法
``c4_grain_property_invalid``   粒度时间属性不存在 / 非时间类型
``c4_time_window_invalid``      时间窗非法（格式 / 上下界 / 互斥）
``c4_time_property_invalid``    时间字段不存在 / 非时间类型 / 无法解析
``c4_pagination_invalid``       分页非法或无法构造稳定排序
``c4_instance_key_incomplete``  实例键缺少必需键 / 组织键冲突
``c4_instance_key_ambiguous``   绑定无法区分同号行（缺组织键或键列）
``c4_source_not_allowed``       请求声明的来源不是服务端解析出的允许来源
``c4_source_not_bound``         对象头类无已确认生效的 BASE 源绑定
``c4_source_ambiguous``         同一类存在多条 BASE 源绑定（口径不唯一）
``c4_source_unavailable``       发布绑定的数据源在当前环境不存在 / 停用
``c4_source_forbidden``         数据源对当前主体不可见
``c4_acl_unavailable``          授权判定不可用（fail-closed）
``c4_release_unavailable``      当前没有可用的 ACTIVE 语义发布
``c4_release_not_found``        钉住的语义发布不存在
``c4_release_version_invalid``  钉住的发布 id 非法
``c4_release_version_ambiguous``按版本号命中多条发布（无法唯一确定）
``c4_release_version_mismatch`` releaseId 与 semanticVersion 指向不同发布
``c4_release_inactive``         钉住的发布不是 ACTIVE（草稿 / 待激活 / 已归档）
``c4_release_domain_mismatch``  发布域与对象域不一致
``c4_release_integrity_failed`` 快照完整性校验失败（哈希 / 体量 / 形态）
``c4_subject_unresolved``       主体不可解析（缺少 userId）
``c4_object_forbidden``         主体无权查询该对象头表
``c4_column_forbidden``         请求引用了无权列（不返回受限列名与值）
``c4_org_forbidden``            请求组织超出主体可见组织范围
=============================  =============================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import ConfigDict, Field

from app.domain.exceptions import (
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.domain.schemas import CamelModel

#: 契约版本号（形状变更时递增）。
C4_CONTRACT_VERSION = "p1-04/c4/v1"

# ── 稳定原因码 ────────────────────────────────────────────────────────────
C4_REASON_INVALID_REQUEST = "c4_invalid_request"
C4_REASON_OBJECT_NOT_FOUND = "c4_object_not_found"
C4_REASON_OBJECT_NOT_QUERYABLE = "c4_object_not_queryable"
C4_REASON_PROPERTY_NOT_IN_CLASS = "c4_property_not_in_class"
C4_REASON_PROPERTY_NOT_BOUND = "c4_property_not_bound"
C4_REASON_DIMENSION_INVALID = "c4_dimension_invalid"
C4_REASON_CONDITION_INVALID = "c4_condition_invalid"
C4_REASON_CONDITION_VALUE_INVALID = "c4_condition_value_invalid"
C4_REASON_METRIC_NOT_FOUND = "c4_metric_not_found"
C4_REASON_METRIC_CLASS_MISMATCH = "c4_metric_class_mismatch"
C4_REASON_GRAIN_UNSUPPORTED = "c4_grain_unsupported"
C4_REASON_GRAIN_PROPERTY_INVALID = "c4_grain_property_invalid"
C4_REASON_TIME_WINDOW_INVALID = "c4_time_window_invalid"
C4_REASON_TIME_PROPERTY_INVALID = "c4_time_property_invalid"
C4_REASON_PAGINATION_INVALID = "c4_pagination_invalid"
C4_REASON_INSTANCE_KEY_INCOMPLETE = "c4_instance_key_incomplete"
C4_REASON_INSTANCE_KEY_AMBIGUOUS = "c4_instance_key_ambiguous"
C4_REASON_SOURCE_NOT_ALLOWED = "c4_source_not_allowed"
C4_REASON_SOURCE_NOT_BOUND = "c4_source_not_bound"
C4_REASON_SOURCE_AMBIGUOUS = "c4_source_ambiguous"
C4_REASON_SOURCE_UNAVAILABLE = "c4_source_unavailable"
C4_REASON_SOURCE_FORBIDDEN = "c4_source_forbidden"
C4_REASON_ACL_UNAVAILABLE = "c4_acl_unavailable"
C4_REASON_RELEASE_UNAVAILABLE = "c4_release_unavailable"
C4_REASON_RELEASE_NOT_FOUND = "c4_release_not_found"
C4_REASON_RELEASE_VERSION_INVALID = "c4_release_version_invalid"
C4_REASON_RELEASE_VERSION_AMBIGUOUS = "c4_release_version_ambiguous"
C4_REASON_RELEASE_VERSION_MISMATCH = "c4_release_version_mismatch"
C4_REASON_RELEASE_INACTIVE = "c4_release_inactive"
C4_REASON_RELEASE_DOMAIN_MISMATCH = "c4_release_domain_mismatch"
C4_REASON_RELEASE_INTEGRITY_FAILED = "c4_release_integrity_failed"
C4_REASON_SUBJECT_UNRESOLVED = "c4_subject_unresolved"
C4_REASON_OBJECT_FORBIDDEN = "c4_object_forbidden"
C4_REASON_COLUMN_FORBIDDEN = "c4_column_forbidden"
C4_REASON_ORG_FORBIDDEN = "c4_org_forbidden"

# ── 边界常量 ──────────────────────────────────────────────────────────────
C4_MAX_CONDITIONS = 50
C4_MAX_DIMENSIONS = 20
C4_MAX_METRICS = 20
C4_DEFAULT_PAGE_SIZE = 20
C4_MAX_PAGE_SIZE = 200
C4_MAX_OFFSET = 1_000_000
C4_MAX_KEY_PROPERTIES = 8
C4_TIME_MONTHS_MIN = 1
C4_TIME_MONTHS_MAX = 36
C4_TIME_BOUNDARY = "LEFT_CLOSED_RIGHT_OPEN"

C4_OPERATORS: tuple[str, ...] = (
    "EQ",
    "NE",
    "IN",
    "NOT_IN",
    "GT",
    "GTE",
    "LT",
    "LTE",
    "BETWEEN",
    "LIKE",
    "CONTAINS",
    "IS_NULL",
    "IS_NOT_NULL",
)

C4_GRAIN_UNITS: tuple[str, ...] = (
    "NONE",
    "DAY",
    "WEEK",
    "MONTH",
    "QUARTER",
    "YEAR",
)

#: 组织属性候选名（与 ONT-04 受控查询底座 / pending_delivery 口径对齐）。
C4_ORG_PROPERTY_CANDIDATES: tuple[str, ...] = (
    "ORG_CODE",
    "COMPANY_CODE",
    "ORGANIZATION_CODE",
    "PUR_ORG_CODE",
    "PUR_SITE_CODE",
    "SITE_CODE",
    "FACTORY_CODE",
)

#: 数值型 dataType 关键字（用于条件值约束校验）。
C4_NUMERIC_TYPE_KEYWORDS: tuple[str, ...] = (
    "INT",
    "NUMERIC",
    "DECIMAL",
    "NUMBER",
    "FLOAT",
    "DOUBLE",
    "REAL",
)


def isTemporalDataType(dataType: Any) -> bool:
    """dataType 是否时间类型（DATE / DATETIME / TIMESTAMP 系列）。"""
    if not isinstance(dataType, str):
        return False
    normalized = dataType.strip().upper()
    return normalized.startswith("DATE") or normalized.startswith("TIMESTAMP")


def isNumericDataType(dataType: Any) -> bool:
    if not isinstance(dataType, str):
        return False
    normalized = dataType.strip().upper()
    return any(keyword in normalized for keyword in C4_NUMERIC_TYPE_KEYWORDS)


# ── 错误类型（按类别映射 HTTP 状态码） ────────────────────────────────────


class ControlledQueryInvalidError(ValidationError):
    """输入 / 语义关联非法 ⇒ 422（``details.code`` = 稳定原因码）。"""

    def __init__(self, code: str, message: str, *, field: str | None = None) -> None:
        details: dict[str, Any] = {"code": code}
        if field is not None:
            details["field"] = field
        super().__init__(message, details=details)
        self.code = code


class ControlledQueryForbiddenError(PermissionDeniedError):
    """越权 / 主体不可解析 ⇒ 403（消息不含受限列名或数据）。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message, details={"code": code})
        self.code = code


class ControlledQueryConflictError(ConflictError):
    """语义版本状态冲突（未发布 / 非 ACTIVE / 域不匹配）⇒ 409。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message, details={"code": code})
        self.code = code


class ControlledQueryNotFoundError(NotFoundError):
    """钉住的语义发布不存在 ⇒ 404。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message, details={"code": code})
        self.code = code


class ControlledQueryUnavailableError(DomainError):
    """授权判定 / 数据源 / 快照完整性不可用 ⇒ 503（fail-closed）。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message, details={"code": code})
        self.code = code


# ── 服务端解析出的调用方作用域（不经请求体传入） ──────────────────────────


@dataclass(frozen=True, slots=True)
class ActorScope:
    """服务端从 CurrentUser 推导出的授权口径（不可变）。"""

    subject: str
    userId: int | None
    roleCodes: tuple[str, ...]
    departmentCodes: tuple[str, ...]
    isAdmin: bool


# ── 输入 DTO ──────────────────────────────────────────────────────────────


class ControlledCondition(CamelModel):
    """一条受控过滤条件（结构化，不接受自由 SQL 片段）。"""

    model_config = ConfigDict(extra="forbid")

    property: str = ""
    operator: str = ""
    value: Any = None
    values: list[Any] = Field(default_factory=list)


class ControlledGrain(CamelModel):
    """粒度：时间粒度 + 时间属性。"""

    model_config = ConfigDict(extra="forbid")

    time_unit: str = "NONE"
    time_property: str | None = None


class ControlledTimeWindow(CamelModel):
    """时间窗：显式 ``[dateFrom, dateTo)`` 或 ``monthsBack``（二选一）。"""

    model_config = ConfigDict(extra="forbid")

    property: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    months_back: int | None = None


class ControlledPagination(CamelModel):
    """分页参数（稳定排序由编译结果给出）。"""

    model_config = ConfigDict(extra="forbid")

    limit: int = C4_DEFAULT_PAGE_SIZE
    offset: int = 0


class ControlledInstanceRef(CamelModel):
    """实例引用输入：组织 code + 业务键字典（逻辑键含来源 + 组织）。"""

    model_config = ConfigDict(extra="forbid")

    org_code: str = ""
    key: dict[str, Any] = Field(default_factory=dict)


class ControlledQueryRequest(CamelModel):
    """C4 受控查询契约的输入面。

    ⚠️ ``extra="forbid"``：任意 SQL（``sql``/``rawSql``/``where``）、数据源
    覆盖（``datasourceId``）、角色伪造（``roles``/``userId``）在请求边界即被
    422 拒绝（不静默丢弃）。
    """

    model_config = ConfigDict(extra="forbid")

    object_code: str = ""
    conditions: list[ControlledCondition] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    grain: ControlledGrain = Field(default_factory=ControlledGrain)
    time_window: ControlledTimeWindow | None = None
    pagination: ControlledPagination = Field(default_factory=ControlledPagination)
    instance_ref: ControlledInstanceRef | None = None
    org_codes: list[str] = Field(default_factory=list)
    source: str | None = None
    #: 语义版本钉住（可选；两者都给时必须指向同一发布）。
    semantic_version: str | None = None
    release_id: int | None = None


# ── 输出 DTO ──────────────────────────────────────────────────────────────


class ControlledFilterRead(CamelModel):
    """规范化后的过滤条件。"""

    property: str
    operator: str
    value: Any = None
    values: list[Any] = Field(default_factory=list)


class ControlledMetricRead(CamelModel):
    """被选指标的契约视图（不含 SQL / 物理列）。"""

    metric_name: str
    metric_alias: str | None = None
    metric_type: str | None = None
    agg_function: str | None = None
    unit: str | None = None
    grain_keys: list[str] = Field(default_factory=list)
    kpi_codes: list[str] = Field(default_factory=list)


class ControlledSourceRead(CamelModel):
    """服务端解析出的允许来源（逻辑标识，不含主机 / 凭据 / 物理列）。"""

    source_key: str
    datasource_name: str
    binding_role: str


class ControlledGrainRead(CamelModel):
    time_unit: str
    time_property: str | None = None


class ControlledTimeWindowRead(CamelModel):
    property: str
    date_from: str
    date_to: str
    boundary: str = C4_TIME_BOUNDARY


class ControlledPaginationRead(CamelModel):
    limit: int
    offset: int
    next_offset: int
    order_by: list[str] = Field(default_factory=list)


class ControlledInstanceRefRead(CamelModel):
    """可回查的实例引用（逻辑键含来源 + 组织 + 业务键）。"""

    source_key: str
    org_code: str
    key: dict[str, Any] = Field(default_factory=dict)
    row_key: str


class ControlledInstanceKeyContract(CamelModel):
    """行级实例引用的键契约（执行层据此为每行生成 ``instanceRef``）。"""

    org_property: str | None = None
    key_properties: list[str] = Field(default_factory=list)
    row_key_format: str = "<sourceKey>|org=<orgCode>|<key>=<value>&..."


class ControlledQueryPlanRead(CamelModel):
    """C4 编译结果（``POST /api/v1/semantic/query/plan`` 的响应）。

    ``rows`` / ``total`` 在编译端点为空 / ``null``；授权查询服务执行同一份
    编译结果后按本 DTO 回填（每行带可回查的 ``instanceRef``）。
    """

    contract_version: str = C4_CONTRACT_VERSION
    object_code: str
    object_name: str | None = None
    header_class_name: str
    # —— 语义版本标识（复用 ONT-03 发布版本，不另建版本体系）——
    semantic_version: str
    semantic_release_id: int
    semantic_manifest_hash: str
    semantic_schema_version: str
    semantic_release_domain: str | None = None
    semantic_release_status: str
    semantic_base_release_id: int | None = None
    # —— 服务端确定的来源 ——
    source: ControlledSourceRead
    # —— 查询语义 ——
    dimensions: list[str] = Field(default_factory=list)
    metrics: list[ControlledMetricRead] = Field(default_factory=list)
    filters: list[ControlledFilterRead] = Field(default_factory=list)
    effective_org_codes: list[str] | None = None
    grain: ControlledGrainRead
    time_window: ControlledTimeWindowRead | None = None
    pagination: ControlledPaginationRead
    instance_ref: ControlledInstanceRefRead | None = None
    instance_key_contract: ControlledInstanceKeyContract
    unit: str | None = None
    masked_properties: list[str] = Field(default_factory=list)
    query_hash: str
    # —— 结果（编译端点为空；执行服务按同一 DTO 回填）——
    rows: list[dict[str, Any]] = Field(default_factory=list)
    total: int | None = None
