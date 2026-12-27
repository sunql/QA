"""P1-08 · AI 应用管理 DTO（V1.4 第六批）。

请求体统一 ``extra="forbid"``：禁止前端传入 ``roles`` / ``userId`` / ``sql`` /
``toolUrl`` 等授权字段（出现即 422）。组织筛选（``filters.organizationCodes``）
只允许在服务端解析的授权组织范围内收窄，**绝不作为授权依据**。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import ConfigDict, Field, field_validator

from app.domain.schemas import CamelModel

APP_KEY_PATTERN = r"^[a-z0-9][a-z0-9_-]{1,63}$"
MAX_QUESTION_LENGTH = 2000
MAX_FILTER_VALUES = 20
MAX_FILTER_VALUE_LENGTH = 64


class AiApplicationCreate(CamelModel):
    model_config = ConfigDict(extra="forbid")

    app_key: str = Field(pattern=APP_KEY_PATTERN)
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    organization_scope: str | None = Field(default=None, max_length=64)
    owner: str | None = Field(default=None, max_length=128)


class AiApplicationUpdate(CamelModel):
    """更新应用元信息（负责人 / 组织范围 / 名称 / 描述）。

    ⚠️ **未提供的字段保持原值**（不做部分清空）⇒ 清空组织范围请显式传
    ``organizationScope: null``。
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    organization_scope: str | None = Field(default=None, max_length=64)
    owner: str | None = Field(default=None, max_length=128)
    #: 乐观锁（与其它管理动作同口径）：提供时必须与应用当前修订号一致，否则 409。
    expected_revision: int | None = Field(default=None, ge=1)


class AiApplicationGrantCreate(CamelModel):
    model_config = ConfigDict(extra="forbid")

    subject_type: Literal["ROLE", "USER", "ORG"]
    subject_key: str = Field(min_length=1, max_length=128)
    permission: Literal["READ"] = "READ"


class AiApplicationVersionCreate(CamelModel):
    model_config = ConfigDict(extra="forbid")

    manifest: dict[str, Any] | None = None
    change_reason: str | None = Field(default=None, max_length=2000)
    source_version_id: int | None = Field(default=None, ge=1)


class AiApplicationVersionUpdate(CamelModel):
    model_config = ConfigDict(extra="forbid")

    manifest: dict[str, Any]
    change_reason: str | None = Field(default=None, max_length=2000)
    expected_revision: int | None = Field(default=None, ge=1)


class AiApplicationVersionRetire(CamelModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=256)


class AiApplicationExpectedRevision(CamelModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)


class AiApplicationGrayAudience(CamelModel):
    model_config = ConfigDict(extra="forbid")

    roles: list[str] = Field(default_factory=list, max_length=50)
    user_ids: list[str] = Field(default_factory=list, max_length=50)
    organizations: list[str] = Field(default_factory=list, max_length=50)


class AiApplicationGrayRequest(CamelModel):
    model_config = ConfigDict(extra="forbid")

    audience: AiApplicationGrayAudience
    expected_revision: int = Field(ge=1)


class AiApplicationRollbackRequest(CamelModel):
    model_config = ConfigDict(extra="forbid")

    target_version_no: int = Field(ge=1)
    expected_revision: int = Field(ge=1)


class AiApplicationDisableRequest(CamelModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=256)


class AiApplicationRetireRequest(CamelModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=256)


class AiApplicationQueryFilters(CamelModel):
    model_config = ConfigDict(extra="forbid")

    organization_codes: list[str] = Field(default_factory=list)
    supplier_keys: list[str] = Field(default_factory=list)
    period: str | None = Field(default=None, max_length=32)
    site_code: str | None = Field(default=None, max_length=64)
    unit: str | None = Field(default=None, max_length=32)

    @field_validator("organization_codes", "supplier_keys")
    @classmethod
    def _validateList(cls, value: list[str]) -> list[str]:
        if len(value) > MAX_FILTER_VALUES:
            raise ValueError(f"筛选值最多 {MAX_FILTER_VALUES} 个")
        cleaned: list[str] = []
        for item in value:
            text = str(item).strip()
            if not text or len(text) > MAX_FILTER_VALUE_LENGTH:
                raise ValueError("筛选值不能为空且长度不得超过上限")
            cleaned.append(text)
        return cleaned


class AiApplicationQueryRequest(CamelModel):
    model_config = ConfigDict(extra="forbid")

    question: str | None = Field(default=None, max_length=MAX_QUESTION_LENGTH)
    parameters: dict[str, Any] = Field(default_factory=dict)
    filters: AiApplicationQueryFilters = Field(default_factory=AiApplicationQueryFilters)
    session_id: str | None = Field(default=None, max_length=36)


class AiApplicationToolGuardRequest(CamelModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class ProcurementMigrationPreviewRequest(CamelModel):
    model_config = ConfigDict(extra="forbid")

    manifest: dict[str, Any]
    app_key: str | None = Field(default=None, pattern=APP_KEY_PATTERN)


class ProcurementMigrationImportRequest(CamelModel):
    model_config = ConfigDict(extra="forbid")

    app_key: str = Field(pattern=APP_KEY_PATTERN)
    name: str = Field(default="采购只读应用", min_length=1, max_length=128)
    manifest: dict[str, Any]
    change_reason: str | None = Field(default=None, max_length=2000)
    organization_scope: str | None = Field(default=None, max_length=64)
    owner: str | None = Field(default=None, max_length=128)


# ---------------------------------------------------------------------------
# 读模型
# ---------------------------------------------------------------------------


class ValidationIssueRead(CamelModel):
    field: str
    reason: str
    message: str
    fix_entry: str
    #: ``INCOMPLETE`` = 待维护（还没填，不阻断向导推进）；``INVALID`` = 硬错误。
    severity: str = "INVALID"


class ValidationResultRead(CamelModel):
    valid: bool
    manifest_digest: str
    candidate_digest: str
    checked_at: str
    errors: list[ValidationIssueRead] = Field(default_factory=list)
    warnings: list[ValidationIssueRead] = Field(default_factory=list)


class GrantRead(CamelModel):
    id: int
    subject_type: str
    subject_key: str
    permission: str
    created_by: str | None = None
    created_time: str


class VersionRead(CamelModel):
    id: int
    version_no: int
    parent_version_id: int | None = None
    status: str
    manifest: dict[str, Any]
    manifest_digest: str
    validation_status: str
    validated_digest: str | None = None
    validation_result: dict[str, Any] | None = None
    change_reason: str | None = None
    created_by: str | None = None
    created_time: str
    published_by: str | None = None
    published_time: str | None = None
    retired_by: str | None = None
    retired_time: str | None = None
    revision: int


class ApplicationSummaryRead(CamelModel):
    app_key: str
    name: str
    description: str | None = None
    organization_scope: str | None = None
    owner: str | None = None
    status: str
    disabled_reason: str | None = None
    retired_reason: str | None = None
    revision: int
    active_version_no: int | None = None
    gray_version_no: int | None = None
    gray_audience: dict[str, Any] | None = None
    latest_version_no: int | None = None
    latest_validation_status: str | None = None
    created_time: str
    updated_time: str | None = None


class ApplicationRead(ApplicationSummaryRead):
    versions: list[VersionRead] = Field(default_factory=list)
    grants: list[GrantRead] = Field(default_factory=list)


class DiffChangeRead(CamelModel):
    path: str
    before: Any = None
    after: Any = None


class VersionDiffRead(CamelModel):
    from_version_no: int
    to_version_no: int
    from_digest: str
    to_digest: str
    changes: list[DiffChangeRead] = Field(default_factory=list)


class AuditEntryRead(CamelModel):
    id: int
    event_type: str
    action: str
    actor: str
    created_at: str
    payload: dict[str, Any] = Field(default_factory=dict)


class MyAiApplicationItem(CamelModel):
    """普通用户应用卡片（APP-02 · R6 最小返回：稳定键 / 名称 / 版本号 / 可公开说明）。"""

    app_key: str
    app_name: str
    version_no: int
    description: str | None = None


class MyAiApplicationListRead(CamelModel):
    """我的应用目录（分页与 total 只基于获准结果）。"""

    items: list[MyAiApplicationItem] = Field(default_factory=list)
    total: int = 0
    limit: int
    offset: int


class SessionIndexItem(CamelModel):
    """本人应用会话索引项（仅必要标识与时间）。"""

    session_id: str
    app_key: str
    version_no: int
    hit_type: str
    status: str
    created_time: str


class SessionIndexRead(CamelModel):
    items: list[SessionIndexItem] = Field(default_factory=list)
    total: int = 0
    limit: int
    offset: int


class RunIndexItem(CamelModel):
    """本人会话内运行索引项（仅必要标识与时间；问题原文由 RunRead 详情返回）。"""

    run_id: str
    execution_id: str
    version_no: int
    status: str
    created_time: str
    finished_time: str | None = None


class RunIndexRead(CamelModel):
    items: list[RunIndexItem] = Field(default_factory=list)
    total: int = 0
    limit: int
    offset: int


class ResolveRead(CamelModel):
    app_key: str
    app_name: str
    version_no: int
    manifest_digest: str
    hit_type: str
    status: str
    effective_roles: list[str] = Field(default_factory=list)
    authorized_organizations: list[str] = Field(default_factory=list)
    semantic_release_version: str | None = None
    tool_names: list[str] = Field(default_factory=list)
    citation_ids: list[str] = Field(default_factory=list)
    evaluation_report_id: str | None = None


class SessionCreateRead(CamelModel):
    session_id: str
    app_key: str
    version_no: int
    manifest_digest: str
    hit_type: str
    principal: str
    roles: list[str] = Field(default_factory=list)
    organizations: list[str] = Field(default_factory=list)
    status: str
    created_time: str


class RunRead(CamelModel):
    run_id: str
    execution_id: str
    session_id: str | None = None
    app_key: str
    version_no: int
    manifest_digest: str
    status: str
    #: 原始问题（可为空；旧运行无问题文本时不伪造，APP-02 恢复用）。
    question: str | None = None
    result: dict[str, Any] | None = None
    evidence_locator: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_time: str
    finished_time: str | None = None
    resumed: bool = False


class CitationRead(CamelModel):
    citation_id: str
    snapshot_id: str
    document_id: str
    version_id: str
    locator: str
    text: str


class EvidenceRead(CamelModel):
    run_id: str
    execution_id: str
    app_key: str
    version_no: int
    manifest_digest: str
    evidence_locator: dict[str, Any] = Field(default_factory=dict)
    citations: list[CitationRead] = Field(default_factory=list)


class ToolGuardRead(CamelModel):
    decision: str
    tool_name: str
    tool_version: int | None = None
    reason_code: str | None = None


class ProcurementBlockedToolRead(CamelModel):
    name: str
    reason: str


class ProcurementExportPreviewRead(CamelModel):
    manifest_digest: str
    read_only_tools: list[dict[str, Any]] = Field(default_factory=list)
    blocked_tools: list[ProcurementBlockedToolRead] = Field(default_factory=list)
    blocked_categories: list[str] = Field(default_factory=list)
    empty_sections: list[str] = Field(default_factory=list)
    legacy_counts: dict[str, int] = Field(default_factory=dict)


class ProcurementExportRead(CamelModel):
    manifest: dict[str, Any]
    manifest_digest: str
    preview: ProcurementExportPreviewRead


class ProcurementPreviewRead(CamelModel):
    manifest_digest: str
    validation: ValidationResultRead
    diff: VersionDiffRead | None = None
    blocked_tools: list[ProcurementBlockedToolRead] = Field(default_factory=list)


class ProcurementImportRead(CamelModel):
    app_key: str
    version_no: int
    created: bool
    status: str
    manifest_digest: str
    validation: ValidationResultRead


# ---------------------------------------------------------------------------
# APP-01 · 低代码应用设计器（八步向导）
# ---------------------------------------------------------------------------


class AiAppDesignerMetricSelection(CamelModel):
    """指标选择（版本缺省 = 取该编码最新已发布版本）。"""

    model_config = ConfigDict(extra="forbid")

    metric_code: str = Field(min_length=1, max_length=64)
    version: str | None = Field(default=None, max_length=64)


class AiAppDesignerSelections(CamelModel):
    """向导选择键（**只允许选择键**；版本/摘要/口径等一律服务端推导）。

    ``extra="forbid"`` ⇒ 前端粘贴 ``sql`` / ``connectionString`` / ``toolUrl``
    之类的越界字段直接 422，不会进入清单。
    """

    model_config = ConfigDict(extra="forbid")

    release_id: int | None = Field(default=None, ge=1)
    object_codes: list[str] = Field(default_factory=list, max_length=50)
    metrics: list[AiAppDesignerMetricSelection] = Field(default_factory=list, max_length=50)
    snapshot_ids: list[str] = Field(default_factory=list, max_length=50)
    model_config_id: int | None = Field(default=None, ge=1)
    prompt_template_id: str | None = Field(default=None, max_length=128)
    prompt_version: int = Field(default=1, ge=1, le=1000)
    prompt_content: str | None = Field(default=None, max_length=8000)
    tool_names: list[str] = Field(default_factory=list, max_length=50)
    allowed_roles: list[str] = Field(default_factory=list, max_length=50)
    rule_code: str | None = Field(default=None, max_length=64)
    rule_version: int | None = Field(default=None, ge=1)
    query_kind: Literal["OVERDUE_OPEN_LINES", "RATIO_AGGREGATE"] | None = None
    query_metric_code: str | None = Field(default=None, max_length=64)
    dataset: str | None = Field(default=None, max_length=128)
    default_as_of_date: str | None = Field(default=None, max_length=10)
    numerator_metric: str | None = Field(default=None, max_length=64)
    denominator_metric: str | None = Field(default=None, max_length=64)
    evaluation_report_id: str | None = Field(default=None, max_length=128)
    step: str | None = Field(default=None, max_length=32)


class AiAppDesignerReleaseItem(CamelModel):
    release_id: int
    version: str
    manifest_hash: str
    status: str
    label: str


class AiAppDesignerObjectItem(CamelModel):
    object_code: str
    name: str
    version: int
    domain: str
    label: str


class AiAppDesignerMetricItem(CamelModel):
    metric_code: str
    version: str
    name: str
    unit: str | None = None
    label: str


class AiAppDesignerSnapshotItem(CamelModel):
    snapshot_id: str
    item_count: int
    snapshot_digest: str
    expired: bool
    label: str


class AiAppDesignerModelItem(CamelModel):
    model_config_id: int
    model_name: str
    provider: str
    capability_type: str
    label: str


class AiAppDesignerToolItem(CamelModel):
    name: str
    version: int
    description: str | None = None
    label: str


class AiAppDesignerRoleItem(CamelModel):
    role_code: str
    name: str
    label: str


class AiAppDesignerRuleItem(CamelModel):
    code: str
    version: int
    name: str
    status: str
    label: str
    #: 有效期起点 / 终点（ISO 日期；空 = 长期有效，左闭右开）。
    effective_from: str | None = None
    effective_to: str | None = None
    #: 已退役（归档）⇒ 不可选。
    retired: bool = False
    #: 已过有效期 ⇒ 不可选。
    expired: bool = False
    #: 尚未到生效日 ⇒ 不可选。
    not_yet_effective: bool = False


class AiAppDesignerDatasetItem(CamelModel):
    dataset_key: str
    label: str


class AiAppDesignerCatalogRead(CamelModel):
    """获准资源目录（只列**已发布 / 已启用 / 只读白名单内**的可选项）。"""

    steps: list[str] = Field(default_factory=list)
    query_kinds: list[str] = Field(default_factory=list)
    semantic_releases: list[AiAppDesignerReleaseItem] = Field(default_factory=list)
    objects: list[AiAppDesignerObjectItem] = Field(default_factory=list)
    metrics: list[AiAppDesignerMetricItem] = Field(default_factory=list)
    knowledge_snapshots: list[AiAppDesignerSnapshotItem] = Field(default_factory=list)
    model_configs: list[AiAppDesignerModelItem] = Field(default_factory=list)
    tools: list[AiAppDesignerToolItem] = Field(default_factory=list)
    roles: list[AiAppDesignerRoleItem] = Field(default_factory=list)
    rules: list[AiAppDesignerRuleItem] = Field(default_factory=list)
    datasets: list[AiAppDesignerDatasetItem] = Field(default_factory=list)


class AiAppDesignerPreviewRequest(CamelModel):
    """推导清单并校验（不写库）。"""

    model_config = ConfigDict(extra="forbid")

    app_key: str = Field(pattern=APP_KEY_PATTERN)
    selections: AiAppDesignerSelections


class AiAppDesignerDraftRequest(CamelModel):
    """保存向导草稿（幂等：同配置不重复建版本）。"""

    model_config = ConfigDict(extra="forbid")

    app_key: str = Field(pattern=APP_KEY_PATTERN)
    selections: AiAppDesignerSelections
    change_reason: str | None = Field(default=None, max_length=2000)
    expected_revision: int | None = Field(default=None, ge=1)
    expected_draft_revision: int | None = Field(default=None, ge=1)


class AiAppDesignerManifestRead(CamelModel):
    manifest: dict[str, Any]
    manifest_digest: str
    candidate_digest: str
    validation: ValidationResultRead


class AiAppDesignerSelectionsRead(CamelModel):
    app_key: str
    version_no: int
    selections: AiAppDesignerSelections


class AiApplicationDatasetRefreshRequest(CamelModel):
    """数据集源刷新请求（仅 admin；sourceTable 为受控 SELECT 源表）。"""

    model_config = ConfigDict(extra="forbid")

    source_table: str = Field(min_length=3, max_length=128)
    source_version: str | None = Field(default=None, max_length=64)


class DatasetRefreshRecordRead(CamelModel):
    """数据集刷新记录（数据集来源、版本、运行号与时间）。"""

    dataset_key: str
    run_no: int
    source_table: str
    source_version: str
    refreshed_at: str
    actor: str
    organizations: list[str] = Field(default_factory=list)
    row_count: int
    added: int = 0
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    source_digest: str
