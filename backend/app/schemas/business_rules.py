"""V1.5 B 线 · RULE-01 · 业务规则与决策表的 API 契约。

约定
----
- **ORM/Pydantic 字段名 = snake_case**（与 DB 列及 JSON 契约一致，刻意偏离
  PEP 8 ⇒ 见 ``CLAUDE.md``「编码约定」）。
- 请求体用 **camelCase 别名**；响应体用 camelCase。
- 载荷里的**未知键一律拒绝**（``extra="forbid"``）。

⚠️ ``definition`` 是**自由结构**（决策表定义），其合法性由
``app.services.business_rule.rule_model.parseTable`` 判定（字段授权、运算符
白名单、脚本表达式拒绝、重复与冲突）。这里**不**重复实现那套校验。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


def _toCamel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(part.capitalize() for part in rest)


class _CamelModel(BaseModel):
    """camelCase 别名的基类。"""

    model_config = ConfigDict(
        alias_generator=_toCamel,
        populate_by_name=True,
        extra="forbid",
    )


class RuleSetRead(_CamelModel):
    """规则集的一个版本。"""

    code: str
    version: int
    name: str
    domain: str
    status: str
    digest: str
    effective_from: date | None = None
    effective_to: date | None = None
    created_by: str
    approved_by: str | None = None
    published_by: str | None = None
    created_time: datetime
    updated_time: datetime
    definition: dict[str, Any]


class RuleSetCreateRequest(_CamelModel):
    """建草稿。"""

    definition: dict[str, Any] = Field(..., description="决策表定义（字段声明 + 决策行）")


class RuleSetUpdateRequest(_CamelModel):
    """编辑草稿。"""

    definition: dict[str, Any] = Field(..., description="决策表定义（字段声明 + 决策行）")


class PublishRequest(_CamelModel):
    """发布（可选有效期区间，左闭右开）。"""

    effective_from: date | None = Field(default=None, description="有效期起点")
    effective_to: date | None = Field(default=None, description="有效期终点（空 = 长期有效）")


class FactRead(_CamelModel):
    """一条事实（决策表的输入）。"""

    fact_id: str | None = Field(default=None, description="事实标识（回执里原样返回）")
    fields: dict[str, Any] = Field(default_factory=dict, description="字段值")


class EvaluateRequest(_CamelModel):
    """求值请求。"""

    version: int | None = Field(default=None, description="指定版本（默认当前生效版本）")
    facts: list[FactRead] = Field(default_factory=list, description="事实列表")


class EvaluateRead(_CamelModel):
    """单条事实的判定结果。"""

    fact_id: str | None = None
    conclusion: str
    rule_code: str
    rule_version: int
    explanation: str
    hit: dict[str, Any] | None = None
    matched_row_ids: list[str] = Field(default_factory=list)


class TrialRequest(_CamelModel):
    """试算 / 历史回放。"""

    version: int | None = Field(default=None, description="被试算的版本（默认当前生效版本）")
    compare_version: int | None = Field(
        default=None, description="对比版本（给定时返回逐事实结论差异）"
    )
    snapshot: dict[str, Any] = Field(..., description="输入快照（facts 数组 + asOfDate）")


class TrialRead(_CamelModel):
    """试算结果。"""

    rule_code: str
    rule_version: int
    snapshot_digest: str
    results: list[dict[str, Any]]
    diff: dict[str, Any] | None = None


class VersionDiffRead(_CamelModel):
    """版本结构差异。"""

    code: str
    from_version: int
    to_version: int
    table: dict[str, Any]
