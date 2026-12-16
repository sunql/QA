"""对象工作台 DTO（ONT-02）。

以**业务对象**为中心聚合本体上下文：主类 + 明确绑定的关联类 + 字段 + 指标 +
Join + 语义关系 + 能力位。写入侧带 ``expectedRevision``（乐观并发的比较条件）。

口径冻结见 ``Harness/changes/2026-12-15-ont-02-batch2/design.md``。

⚠️ **共享类不提供写面**：本体表没有草稿/生效版分离（``ontology_class`` /
``ontology_property`` 是唯一真源），编辑被多对象共享的类会直接污染生效版 ⇒
服务端按「影响对象数」判定并拒绝写入（``SHARED_FIELD_BLOCKED``），前端只能
受控跳转到原入口（``/ontology``）。这是 T06「若写入会污染生效版则禁用新入口」
的落地。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.domain.schemas import CamelModel

#: 冲突原因码（前端据此区分「并发冲突」与「共享字段禁写」）。
CONFLICT_CODE_REVISION = "REVISION_CONFLICT"
CONFLICT_CODE_SHARED_FIELD = "SHARED_FIELD_BLOCKED"


class ObjectWorkbenchClass(CamelModel):
    """工作台里出现的一个本体类（主类或明确绑定的关联类）。"""

    id: int
    class_name: str
    class_alias: str | None = None
    #: ``HEADER`` = 对象头表类；``RELATED`` = 明确绑定的关联类（按绑定展示，不按同名推断）。
    role: str
    source_table: str | None = None
    object_type: str | None = None
    object_owner: str | None = None
    version: int = 1
    updated_time: datetime | None = None
    #: 该类被多少个业务对象引用（≥2 ⇒ 共享类 ⇒ 禁写）。
    shared_with_count: int = 1
    shared: bool = False
    #: 共享时列出受影响对象 code（空 ⇒ 本对象独占）。
    impact_object_codes: list[str] = Field(default_factory=list)


class ObjectWorkbenchField(CamelModel):
    """工作台字段（业务名 + 技术标识 + 单位 + 值域 + 来源 + 空值）。"""

    id: int
    class_id: int
    class_name: str
    #: 业务名（``property_alias``；为空时前端回落到技术标识）。
    business_name: str | None = None
    #: 技术标识（``property_name``）——与旧页签读同一个字段标识。
    technical_name: str
    data_type: str
    unit: str | None = None
    allowed_values: list[str] | None = None
    #: 来源：物理表 + 源列。
    source: str | None = None
    source_column: str | None = None
    is_nullable: bool = True
    is_primary_key: bool = False
    is_foreign_key: bool = False
    ref_class_id: int | None = None
    description: str | None = None
    #: 字段内容摘要（乐观并发比较条件）。
    revision: str
    #: 该字段是否可在本工作台写入（独占类 + 维护权限）。
    editable: bool = False
    #: 共享类 ⇒ 受影响对象 code（前端提示「修改共享字段会影响哪些对象」）。
    impact_object_codes: list[str] = Field(default_factory=list)


class ObjectWorkbenchKpiOption(CamelModel):
    """可关联的**业务指标**（KPI 目录口径 + 是否已关联到本对象）。"""

    id: int
    kpi_code: str
    kpi_name: str
    business_definition: str | None = None
    unit: str | None = None
    grain: str | None = None
    datasource_id: int | None = None
    status: str | None = None
    owner: str | None = None
    #: 是否已显式关联到本对象（business_object_kpi）。
    attached: bool = False


class ObjectWorkbenchKpiAttach(CamelModel):
    """关联业务指标请求体（``kpiIds`` 为空 ⇒ 无操作，幂等）。"""

    kpi_ids: list[int] = Field(default_factory=list)


class ObjectWorkbenchKpi(CamelModel):
    """工作台读模型里的业务指标（KPI 目录口径）。"""

    id: int
    kpi_code: str
    kpi_name: str
    business_definition: str | None = None
    formula: str | None = None
    numerator: str | None = None
    denominator: str | None = None
    grain: str | None = None
    unit: str | None = None
    data_source: str | None = None
    status: str | None = None
    owner: str | None = None


class ObjectWorkbenchJoin(CamelModel):
    """作用域内的**可执行** Join（``ontology_join`` 是运行时 JOIN 唯一真源）。"""

    id: int
    source_class_id: int
    #: 源类名（**服务端解析**：另一侧常在对象作用域之外，前端自查会查不到）
    source_class_name: str | None = None
    source_columns: list[str]
    target_class_id: int
    target_class_name: str | None = None
    target_columns: list[str]
    join_type: str
    relation_type: str
    description: str | None = None


class ObjectWorkbenchRelation(CamelModel):
    """作用域内的语义关系（类 × 类业务语义，**本身不产生 SQL**）。"""

    id: int
    source_class_id: int
    #: 源类名（**服务端解析**：另一侧常在对象作用域之外，前端自查会查不到）
    source_class_name: str | None = None
    target_class_id: int
    target_class_name: str | None = None
    relation_type: str
    description: str | None = None
    #: 是否有对应的可执行 Join；False ⇒ 未验证关系，不产生 SQL。
    has_executable_join: bool = False


class ObjectWorkbenchSibling(CamelModel):
    """左侧同域导航条目。"""

    code: str
    name: str
    header_class_id: int | None = None
    #: ``SAME_DOMAIN`` = 仅与当前对象同主数据域；``RELATED`` = 与当前对象共享作用域内的类。
    #: （当前对象自己**不在**该列表里 —— 页头已展示，重复出现会被读成「对象重合」。）
    relation: str = "SELF"


class ObjectWorkbenchCapabilities(CamelModel):
    """服务端判定的能力位（前端据此隐藏/解释禁用，前端过滤不代替授权）。"""

    can_edit_fields: bool = False
    can_query_instances: bool = False
    can_publish: bool = False
    #: 不可用原因（人类可读，直接进 UI）。
    reasons: list[str] = Field(default_factory=list)


class ObjectWorkbenchRead(CamelModel):
    """对象工作台读模型。"""

    code: str
    name: str
    description: str | None = None
    primary_domain_id: str
    attached_domain_ids: list[str] = Field(default_factory=list)
    graph_label: str | None = None
    header_class_id: int | None = None
    #: 是否已绑定主类（空绑定 ⇒ 禁查实例 / 禁发布）。
    bound: bool = False
    #: 对象级 revision（头类 + 全部字段摘要的聚合）。
    revision: str
    updated_time: datetime | None = None
    classes: list[ObjectWorkbenchClass] = Field(default_factory=list)
    fields: list[ObjectWorkbenchField] = Field(default_factory=list)
    kpis: list[ObjectWorkbenchKpi] = Field(default_factory=list)
    joins: list[ObjectWorkbenchJoin] = Field(default_factory=list)
    relations: list[ObjectWorkbenchRelation] = Field(default_factory=list)
    siblings: list[ObjectWorkbenchSibling] = Field(default_factory=list)
    capabilities: ObjectWorkbenchCapabilities = Field(
        default_factory=ObjectWorkbenchCapabilities
    )


class ObjectFieldUpdate(CamelModel):
    """字段写入请求（乐观并发）。"""

    #: 客户端读到的字段 revision；与服务端当前值不一致 ⇒ 409 冲突。
    expected_revision: str = Field(min_length=1, max_length=64)
    business_name: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    unit: str | None = Field(default=None, max_length=50)
    allowed_values: list[str] | None = Field(default=None)
    source_column: str | None = Field(default=None, max_length=100)
    data_type: str | None = Field(default=None, max_length=20)


class ObjectFieldUpdateResult(CamelModel):
    """字段写入成功后的回执（含新 revision）。"""

    field: ObjectWorkbenchField
    revision: str


class ObjectModelingCheck(CamelModel):
    """建模向导第 1 步「查重」结果。"""

    #: 已被占用的对象 code。
    duplicate_codes: list[str] = Field(default_factory=list)
    #: 已被占用的本体类名。
    duplicate_class_names: list[str] = Field(default_factory=list)
    #: 建议的未占用对象 code（重名提醒可复用的候选）。
    suggested_code: str | None = None
