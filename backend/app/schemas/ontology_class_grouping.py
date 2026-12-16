"""本体类**卡片视图**的分组读模型（V1.2 计划 §3.1）。

口径要点：

- **组标题不落在服务端**：服务端只给 ``kind``（语义种类）+ ``key``（稳定标识），
  展示文案由前端按 i18n 渲染（``pendingType`` / ``pendingDepartment`` /
  ``pendingUser`` 这类「待维护」标题必须有中英文两份 ⇒ 不能写死中文）。
- **分组键用标识不用名字**（计划：「按稳定标识分组，避免同名合并」）⇒
  ``key`` 是 ``organizations.code`` / ``users.username``；显示名另给 ``label``。
- **未填 = 三种情况**：空值、空白字符串、**标识解析不到**（未建立关联）
  ⇒ 都判为「待维护」（计划原文规则）。
"""

from __future__ import annotations

from pydantic import Field

from app.domain.schemas import CamelModel

#: 分组维度
GROUP_DIMENSION_TYPE = "type"
GROUP_DIMENSION_OWNER = "owner"

#: 组 kind（前端据此选标题与样式）
GROUP_KIND_TYPE = "type"
GROUP_KIND_PENDING_TYPE = "pendingType"
GROUP_KIND_DEPARTMENT = "department"
GROUP_KIND_PENDING_DEPARTMENT = "pendingDepartment"
#: 二级组 kind（责任维度：部门内按责任人）
GROUP_KIND_USER = "user"
GROUP_KIND_PENDING_USER = "pendingUser"

#: 缺项标记（计划：「逐项列出缺失内容」）
MISSING_OBJECT_TYPE = "objectType"
MISSING_DEPARTMENT = "department"
MISSING_USER = "user"


class OntologyClassCard(CamelModel):
    """卡片数据（一个类一张卡）。"""

    id: int
    class_name: str
    class_alias: str | None = None
    # 与列表视图**同一套筛选字段**（类名/别名/源表/描述）⇒ 卡片视图沿用当前筛选
    source_table: str | None = None
    description: str | None = None
    object_type: str | None = None
    responsible_department: str | None = None
    responsible_department_name: str | None = None
    responsible_user: str | None = None
    responsible_user_name: str | None = None
    #: 缺项清单（去重后每个类至多三项，按「类型 → 部门 → 责任人」顺序）
    missing_fields: list[str] = Field(default_factory=list)


class OntologyClassSubGroup(CamelModel):
    """二级组（责任维度：部门内的责任人分组）。"""

    kind: str
    key: str | None = None
    label: str | None = None
    count: int
    class_ids: list[int] = Field(default_factory=list)


class OntologyClassGroup(CamelModel):
    """一级组（类型组 / 部门组）。"""

    kind: str
    key: str | None = None
    label: str | None = None
    count: int
    class_ids: list[int] = Field(default_factory=list)
    subgroups: list[OntologyClassSubGroup] = Field(default_factory=list)


class OntologyClassGroupingRead(CamelModel):
    """卡片视图分组结果（一次调用给全量：分组 + 计数 + 卡片数据）。"""

    dimension: str
    #: 授权范围内可见的类总数
    total: int
    #: **去重后**的待维护类数（同一类缺多项只计一次）
    pending_count: int
    groups: list[OntologyClassGroup] = Field(default_factory=list)
    classes: list[OntologyClassCard] = Field(default_factory=list)
