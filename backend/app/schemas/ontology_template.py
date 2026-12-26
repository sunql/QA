"""ONT-09 行业模板与导入预检的版本化 DTO（camelCase JSON 契约）。

版本化结构 ``ont-template/v1``：
- 模板身份用**稳定编码**：类 ``code`` ⇔ ``ontology_class.class_name``；
  属性 ``(classCode, code)`` ⇔ ``(class_name, property_name)``；
  join 身份 = 两端类编码 + 列配对；relation 身份 = 两端类编码 + relationType。
- 模板**不携带数据库 id**（跨环境 id 不可通约），导出/预检/后续草稿写入都按编码锚定。
- 属性 ``constraints`` 对应既有 ``ontology_property`` 约束列（is_not_null /
  min_value / max_value / regex_pattern / allowed_values）。
- 责任归属：``responsibleDepartment`` / ``responsibleUser`` 是维护元数据；
  ``object_owner`` 是 ACL 归属列，**不进模板**（避免导出泄漏 ACL，且由服务端派生）。

所有预检接口只读：``writesPerformed`` 恒为 0；批量确认（``POST
/ontology/import/apply``）消费统一草稿服务（INT-02），**只生成草稿**，
审批发布前生效版不变。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from app.domain.schemas import CamelModel


class TemplateIssue(CamelModel):
    """行列/字段级错误或告警（文件 → sheet → 行 → 列 → 字段 → 修复提示）。"""

    severity: Literal["error", "warning"] = "error"
    code: str
    message: str
    fix_hint: str | None = None
    file: str | None = None
    sheet: str | None = None
    row: int | None = None
    column: str | None = None
    field: str | None = None
    path: str | None = None
    value: str | None = None


class TemplateConstraints(CamelModel):
    """属性约束（与 ontology_property 约束列一一对应）。"""

    not_null: bool | None = None
    min: str | None = None
    max: str | None = None
    pattern: str | None = None
    allowed_values: list[str] | None = None


class TemplateClass(CamelModel):
    """模板类定义（code 为稳定编码 = ontology_class.class_name）。"""

    code: str
    alias: str | None = None
    description: str | None = None
    source_table: str | None = None
    object_type: str | None = None
    parent_code: str | None = None
    responsible_department: str | None = None
    responsible_user: str | None = None


class TemplateProperty(CamelModel):
    """模板属性定义（(classCode, code) 为稳定编码）。"""

    class_code: str
    code: str
    alias: str | None = None
    description: str | None = None
    data_type: str
    is_primary_key: bool | None = None
    is_foreign_key: bool | None = None
    ref_class_code: str | None = None
    source_column: str | None = None
    unit: str | None = None
    business_aliases: list[str] | None = None
    constraints: TemplateConstraints | None = None


class TemplateJoin(CamelModel):
    """模板 JOIN 映射（两端类编码 + 列配对）。"""

    code: str | None = None
    source_class_code: str
    source_columns: list[str]
    target_class_code: str
    target_columns: list[str]
    join_type: str = "INNER"
    relation_type: str = "foreign_key"
    description: str | None = None


class TemplateRelation(CamelModel):
    """模板类级语义关系（三元组）。"""

    code: str | None = None
    source_class_code: str
    target_class_code: str
    relation_type: str
    description: str | None = None


class OntologyTemplate(CamelModel):
    """版本化行业模板 / 导出文档（JSON 契约 = Excel 各 sheet 的规范投影）。"""

    schema_version: str
    template_code: str
    template_name: str | None = None
    template_version: str
    description: str | None = None
    classes: list[TemplateClass] = Field(default_factory=list)
    properties: list[TemplateProperty] = Field(default_factory=list)
    joins: list[TemplateJoin] = Field(default_factory=list)
    relations: list[TemplateRelation] = Field(default_factory=list)


class OntologyTemplateSummary(CamelModel):
    """内置模板目录条目的概要（列表接口用）。"""

    template_code: str
    template_name: str
    template_version: str
    schema_version: str
    description: str | None = None
    class_count: int
    property_count: int
    join_count: int
    relation_count: int


class TemplateChangeField(CamelModel):
    """预览中单个字段的 before/after 差异。"""

    field: str
    before: Any | None = None
    after: Any | None = None


class TemplateChangeItem(CamelModel):
    """预览中的单个对象条目（新增 / 修改 / 冲突 / 无变化）。"""

    entity_type: Literal["class", "property", "join", "relation"]
    code: str
    status: Literal["added", "modified", "conflict", "unchanged"]
    sheet: str | None = None
    row: int | None = None
    fields: list[TemplateChangeField] = Field(default_factory=list)
    reason: str | None = None
    fix_hint: str | None = None
    depends_on: list[str] = Field(default_factory=list)


class TemplateDiffCounts(CamelModel):
    """单实体类型的差异计数。"""

    added: int = 0
    modified: int = 0
    conflict: int = 0
    unchanged: int = 0
    total: int = 0


class TemplateDeletionPolicy(CamelModel):
    """缺行不删策略：默认不因模板缺行删除既有对象。"""

    policy: Literal["none"] = "none"
    would_delete: int = 0
    existing_not_in_template: dict[str, int] = Field(default_factory=dict)


class TemplateApplyInfo(CamelModel):
    """批量确认（草稿写入）的可用性说明。"""

    available: bool = True
    target: Literal["draft"] = "draft"
    blocker: str | None = None
    message: str = "批量确认仅生成草稿：审批发布前生效版不变"


class TemplatePreviewResult(CamelModel):
    """导入预检结果（只读；errors 存在时不计算差异，writesPerformed 恒为 0）。

    确认前绑定三件事实：``baseReleaseId``（基线号）、``inputDigest``（输入摘要）、
    ``previewDigest``（预览摘要，含差异/基线/输入）⇒ ``apply`` 时原样传回并重验。
    """

    protocol_version: str = "v152-int02/1.0"
    schema_version: str | None = None
    template_code: str | None = None
    template_version: str | None = None
    dry_run: bool = True
    writes_performed: int = 0
    has_errors: bool = False
    diff_skipped: bool = False
    issues: list[TemplateIssue] = Field(default_factory=list)
    error_count: int = 0
    warning_count: int = 0
    summary: dict[str, TemplateDiffCounts] = Field(default_factory=dict)
    changes: list[TemplateChangeItem] = Field(default_factory=list)
    resolved_order: list[str] = Field(default_factory=list)
    deletion: TemplateDeletionPolicy = Field(default_factory=TemplateDeletionPolicy)
    apply: TemplateApplyInfo = Field(default_factory=TemplateApplyInfo)
    base_release_id: int | None = None
    input_digest: str | None = None
    preview_digest: str | None = None


class OntologyImportApplyRequest(CamelModel):
    """批量确认请求（JSON 模板；**只生成草稿**）。

    ``inputDigest`` / ``previewDigest`` / ``baseReleaseId`` 必须来自同一次
    ``POST /ontology/import/preview`` 的响应 ⇒ 模板内容被改、基线或生效数据
    变化都会被服务端复算拒绝。
    """

    template: dict[str, Any] = Field(..., description="已确认的 ont-template/v1 模板")
    input_digest: str | None = Field(
        default=None,
        max_length=64,
        description="预览响应 inputDigest（非法模板预览为 null ⇒ 由服务端校验报错）",
    )
    preview_digest: str | None = Field(
        default=None,
        max_length=64,
        description="预览响应 previewDigest（非法模板预览为 null）",
    )
    base_release_id: int | None = Field(
        ..., description="预览时的基线发布号（无 ACTIVE 发布时为 null）"
    )
    draft_key: str | None = Field(default=None, min_length=1, max_length=64)


class OntologyImportApplyResult(CamelModel):
    """批量确认结果（草稿回执；重复提交返回同一批次）。"""

    protocol_version: str = "v152-int02/1.0"
    draft_key: str | None = None
    status: str
    created: bool = False
    idempotent: bool = False
    base_release_id: int | None = None
    input_digest: str
    preview_digest: str
    item_count: int = 0
    items_by_kind: dict[str, int] = Field(default_factory=dict)
    summary: dict[str, TemplateDiffCounts] = Field(default_factory=dict)
    release_id: int | None = None
    message: str | None = None
