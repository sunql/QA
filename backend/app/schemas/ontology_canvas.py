"""ONT-07 · 本体画布的 API 契约（多视图统一对象标识）。

约定
----
- **ORM/Pydantic 字段名 = snake_case**（与 DB 列及 JSON 契约一致，刻意偏离
  PEP 8 ⇒ 见 ``CLAUDE.md``「编码约定」）。
- 请求体 / 响应体用 **camelCase**（与前端既有契约一致）。
- 请求体**未知键一律拒绝**（``extra="forbid"``）：拼错的键若被静默忽略，
  评审看到的编辑意图就与提交者不一致。

**统一对象标识**
    视图之间（列表 / 卡片 / 层级树 / 画布）用**同一个** ``objectKey``
    （``"<kind>:<code>"``，见 ``app/services/ontology_object_key.py``）
    ⇒ 跨视图选中 / 撤销连线不再靠显示名匹配。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.domain.schemas import CamelModel

#: 画布编辑的种类（与 ``app/services/ontology_canvas_edit_service.py`` 同口径）。
EDIT_KIND_SET_PARENT = "SET_PARENT"
EDIT_KIND_SET_PROPERTY_REF = "SET_PROPERTY_REF"
EDIT_KIND_CREATE_RELATION = "CREATE_RELATION"
EDIT_KIND_DELETE_RELATION = "DELETE_RELATION"

#: 画布分组维度（类型 / 责任部门 / 责任人）。
CANVAS_DIMENSION_TYPE = "type"
CANVAS_DIMENSION_DEPARTMENT = "department"
CANVAS_DIMENSION_USER = "user"

#: 节点种类。
NODE_KIND_CLASS = "CLASS"
NODE_KIND_OBJECT = "OBJECT"

#: 边种类。
EDGE_KIND_INHERITANCE = "INHERITANCE"
EDGE_KIND_RELATION = "RELATION"
EDGE_KIND_JOIN = "JOIN"
EDGE_KIND_BINDING = "BINDING"


class CanvasEditCreate(CamelModel):
    """一次画布编辑（写前校验的输入）。

    ``sourceCode`` = **被改动的类编码**（``SET_PARENT`` / ``SET_PROPERTY_REF``
    的所属类；``CREATE_RELATION`` 的起点类）；``targetCode`` = 目标类编码
    （``SET_PARENT`` 的新父类 / ``SET_PROPERTY_REF`` 的被引用类 /
    ``CREATE_RELATION`` 的终点类）。

    ``baseDigest`` = 打开节点时读到的**基线摘要**（INT-02 ``base_digest``
    口径）⇒ 服务端复算不一致即判「过期修订」。
    """

    model_config = {"extra": "forbid"}

    kind: Literal[
        "SET_PARENT", "SET_PROPERTY_REF", "CREATE_RELATION", "DELETE_RELATION"
    ] = Field(..., description="编辑种类")
    source_code: str = Field(..., min_length=1, max_length=100)
    target_code: str | None = Field(default=None, max_length=100)
    property_code: str | None = Field(default=None, max_length=100)
    relation_type: str | None = Field(default=None, max_length=30)
    base_digest: str | None = Field(default=None, max_length=64)


class CanvasNodeRead(CamelModel):
    """画布节点（本体类 / 业务对象）。"""

    object_key: str
    kind: str
    code: str
    name: str | None = None
    source_table: str | None = None
    object_type: str | None = None
    parent_code: str | None = None
    property_count: int = 0
    reference_count: int = 0
    relation_count: int = 0
    missing_fields: list[str] = Field(default_factory=list)
    pending_maintenance: bool = False
    can_write: bool = False


class CanvasEdgeRead(CamelModel):
    """画布边。"""

    object_key: str
    kind: str
    source_key: str
    target_key: str
    label: str
    relation_type: str | None = None


class CanvasGroupRead(CamelModel):
    """画布分组（按类型 / 责任部门 / 责任人）。"""

    kind: str
    key: str | None = None
    label: str | None = None
    count: int = 0
    node_keys: list[str] = Field(default_factory=list)


class CanvasTreeNodeRead(CamelModel):
    """层级树节点（本体类父子链）。"""

    object_key: str
    code: str
    name: str | None = None
    pending_maintenance: bool = False
    children: list[CanvasTreeNodeRead] = Field(default_factory=list)


class CanvasGraphRead(CamelModel):
    """画布读模型（节点 + 边 + 分组 + 规模）。"""

    dimension: str
    nodes: list[CanvasNodeRead] = Field(default_factory=list)
    edges: list[CanvasEdgeRead] = Field(default_factory=list)
    groups: list[CanvasGroupRead] = Field(default_factory=list)
    node_count: int = 0
    edge_count: int = 0
    total_node_count: int = 0
    total_edge_count: int = 0


class CanvasListRead(CamelModel):
    """列表视图（统一对象标识 + 待维护标记）。"""

    nodes: list[CanvasNodeRead] = Field(default_factory=list)
    total: int = 0
    pending_count: int = 0


class CanvasCardRead(CamelModel):
    """卡片视图（分组 + 卡片成员）。"""

    dimension: str
    groups: list[CanvasGroupRead] = Field(default_factory=list)
    total: int = 0
    pending_count: int = 0


class CanvasTreeRead(CamelModel):
    """层级树视图。"""

    roots: list[CanvasTreeNodeRead] = Field(default_factory=list)
    total: int = 0


class CanvasNodeDetailRead(CamelModel):
    """节点详情（属性 + 物理映射 + 关联知识）。"""

    object_key: str
    code: str
    alias: str | None = None
    source_table: str | None = None
    object_type: str | None = None
    parent_code: str | None = None
    base_digest: str | None = None
    validity_at: datetime | None = None
    properties: list[dict[str, Any]] = Field(default_factory=list)
    joins: list[dict[str, Any]] = Field(default_factory=list)
    knowledge: list[dict[str, Any]] = Field(default_factory=list)


class CanvasIssueRead(CamelModel):
    """画布编辑问题（问题码与 ONT-09 模板预检同码 ⇒ 前端一套提示）。"""

    code: str
    message: str
    severity: Literal["error", "warning"] = "error"
    field: str | None = None
    fix_hint: str | None = None


class CanvasValidationRead(CamelModel):
    """一次编辑校验（写前）的结论。"""

    ok: bool
    issues: list[CanvasIssueRead] = Field(default_factory=list)
    affected_class_codes: list[str] = Field(default_factory=list)
    affected_edge_keys: list[str] = Field(default_factory=list)


class CanvasValidateRequest(CamelModel):
    """校验请求（**零写入**）。"""

    model_config = {"extra": "forbid"}

    edits: list[CanvasEditCreate] = Field(..., min_length=1, max_length=200)


class CanvasDraftRequest(CamelModel):
    """画布编辑提交请求（落 INT-02 草稿，**不写生效版**）。"""

    model_config = {"extra": "forbid"}

    draft_key: str = Field(..., min_length=1, max_length=64)
    edits: list[CanvasEditCreate] = Field(..., min_length=1, max_length=200)


class CanvasDraftRead(CamelModel):
    """画布编辑提交回执（草稿组读模型）。"""

    draft_key: str
    status: str
    base_release_id: int | None = None
    created_by: str
    items: list[dict[str, Any]] = Field(default_factory=list)


CanvasTreeNodeRead.model_rebuild()


__all__ = [
    "CANVAS_DIMENSION_DEPARTMENT",
    "CANVAS_DIMENSION_TYPE",
    "CANVAS_DIMENSION_USER",
    "EDIT_KIND_CREATE_RELATION",
    "EDIT_KIND_DELETE_RELATION",
    "EDIT_KIND_SET_PARENT",
    "EDIT_KIND_SET_PROPERTY_REF",
    "CanvasCardRead",
    "CanvasDraftRead",
    "CanvasDraftRequest",
    "CanvasEdgeRead",
    "CanvasEditCreate",
    "CanvasGraphRead",
    "CanvasGroupRead",
    "CanvasIssueRead",
    "CanvasListRead",
    "CanvasNodeDetailRead",
    "CanvasNodeRead",
    "CanvasTreeNodeRead",
    "CanvasTreeRead",
    "CanvasValidateRequest",
    "CanvasValidationRead",
]
