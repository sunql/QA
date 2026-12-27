"""草稿 / 投影 的 API 契约（V1.5 INT-02）。

约定
----
- **ORM/Pydantic 字段名 = snake_case**（与 DB 列及 JSON 契约一致，刻意偏离
  PEP 8 ⇒ 见 ``CLAUDE.md``「编码约定」）。
- 请求体用 **camelCase 别名**（与前端既有契约一致）；响应体用 camelCase。
- 载荷里的**未知键一律拒绝**（``extra="forbid"``）：拼错的键若被静默忽略，
  评审看到的快照就会与提交者想改的东西不一致。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

#: 变更对象类型。
KIND_PROPERTY = "PROPERTY"
KIND_CLASS = "CLASS"
KIND_DOCUMENT_RELATION = "DOCUMENT_RELATION"
KIND_SEMANTIC_RELATION = "SEMANTIC_RELATION"

#: 变更类型。
OPERATION_CREATE = "CREATE"
OPERATION_UPDATE = "UPDATE"
OPERATION_DELETE = "DELETE"


class _CamelModel(BaseModel):
    """camelCase 别名的基类。"""

    model_config = ConfigDict(
        alias_generator=lambda name: _toCamel(name),
        populate_by_name=True,
        extra="forbid",
    )


def _toCamel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(part.capitalize() for part in rest)


class DraftItemCreate(_CamelModel):
    """一条草稿项（创建）。"""

    kind: str = Field(
        ...,
        description=(
            "PROPERTY / CLASS / DOCUMENT_RELATION / SEMANTIC_RELATION"
            "（DOCUMENT_RELATION 是文档知识关联，不等于语义连线）"
        ),
    )
    operation: str = Field(..., description="CREATE / UPDATE / DELETE")
    target_id: int | None = Field(default=None, description="生效行 id（CREATE 时可空）")
    payload: dict[str, Any] = Field(default_factory=dict, description="候选内容")


class DraftPreflightItemCreate(_CamelModel):
    """统一预检的一条草稿项（可带 ``baseDigest`` 做过期修订判定）。"""

    kind: str = Field(..., description="PROPERTY / CLASS / DOCUMENT_RELATION / SEMANTIC_RELATION")
    operation: str = Field(..., description="CREATE / UPDATE / DELETE")
    target_id: int | None = Field(default=None, description="生效行 id（CREATE 时可空）")
    payload: dict[str, Any] = Field(default_factory=dict, description="候选内容")
    base_digest: str | None = Field(
        default=None, max_length=64, description="打开时的基线摘要（过期修订判定）"
    )


class DraftPreflightRequest(_CamelModel):
    """统一预检请求（**零写入**）。"""

    items: list[DraftPreflightItemCreate] = Field(..., min_length=1, max_length=200)


class DraftPreflightIssueRead(_CamelModel):
    """统一预检的一条问题（与画布 / 模板预检同形）。"""

    code: str
    message: str
    severity: str = "error"
    field: str | None = None
    fix_hint: str | None = None
    item_order: int | None = None
    target_kind: str | None = None
    details: dict[str, Any] | None = None


class DraftPreflightRead(_CamelModel):
    """统一预检结果。"""

    protocol_version: str
    ok: bool
    issues: list[DraftPreflightIssueRead] = Field(default_factory=list)


class DraftCreateRequest(_CamelModel):
    """建草稿（成组）的请求体。"""

    draft_key: str = Field(..., min_length=1, max_length=64)
    items: list[DraftItemCreate] = Field(..., min_length=1, max_length=200)


class DraftItemRead(_CamelModel):
    """一条草稿项（读）。"""

    id: int
    item_order: int
    kind: str
    operation: str
    target_id: int | None
    payload: dict[str, Any]
    base_digest: str
    base_release_id: int | None
    candidate_digest: str | None
    status: str
    created_by: str
    reviewed_by: str | None
    published_at: datetime | None


class DraftRead(_CamelModel):
    """一个草稿组（读）。

    新增字段全部**可空/有默认值** ⇒ 旧 JSON（不含这些键）仍能通过严格校验
    （``extra="forbid"`` + 缺省），新增响应字段只增不改。
    """

    draft_key: str
    status: str
    base_release_id: int | None
    created_by: str
    items: list[DraftItemRead]
    release_id: int | None = Field(
        default=None,
        description="发布产物的权威版本 id（组内一致的真实归属；未发布/历史未记录 ⇒ null）",
    )
    release_id_conflict: bool = Field(
        default=False,
        description="组内发布归属不一致（多值或空值混存）⇒ 告警、不自动挑选",
    )
    created_time: datetime | None = Field(default=None, description="草稿组创建时间")
    source_type: str | None = Field(
        default=None,
        description="可核实来源类型：AI_MODELING / TEMPLATE_IMPORT；无记录 ⇒ null（不按键前缀推断）",
    )
    source_ref: str | None = Field(
        default=None, description="来源业务键（如 candidate:<id> / previewDigest）"
    )


class DraftPublishRequest(_CamelModel):
    """成组发布的请求体。"""

    version: str = Field(..., min_length=1, max_length=32)


class ProjectionRead(_CamelModel):
    """一条投影状态（读）。

    ⚠️ ``attempts`` / ``last_error`` **有默认值** ⇒ 发布回执里只给
    ``{target, status}`` 的精简投影列表也能通过校验（详细状态用投影查询端点取）。
    """

    target: str
    status: str
    attempts: int = 0
    last_error: str | None = None
    source_digest: str | None = None
    object_keys: list[str] = Field(default_factory=list)


class DraftPublishRead(_CamelModel):
    """成组发布的结果。"""

    draft_key: str
    release_id: int
    version: str
    manifest_hash: str
    previous_release_id: int | None
    projections: list[ProjectionRead]


class ProjectionReplayRequest(_CamelModel):
    """重放投影的请求体（缺省 = 全部目标）。"""

    targets: list[str] | None = Field(default=None)


__all__ = [
    "KIND_CLASS",
    "KIND_DOCUMENT_RELATION",
    "KIND_PROPERTY",
    "KIND_SEMANTIC_RELATION",
    "OPERATION_CREATE",
    "OPERATION_DELETE",
    "OPERATION_UPDATE",
    "DraftCreateRequest",
    "DraftItemCreate",
    "DraftItemRead",
    "DraftPreflightIssueRead",
    "DraftPreflightItemCreate",
    "DraftPreflightRead",
    "DraftPreflightRequest",
    "DraftPublishRead",
    "DraftPublishRequest",
    "DraftRead",
    "ProjectionRead",
    "ProjectionReplayRequest",
]
