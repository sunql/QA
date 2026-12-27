"""ONT-08 · AI 辅助本体建模的 API 契约。

约定
----
- **ORM/Pydantic 字段名 = snake_case**（与 DB 列及 JSON 契约一致，刻意偏离
  PEP 8 ⇒ 见 ``CLAUDE.md``「编码约定」）。
- 请求体 / 响应体用 **camelCase**（与前端既有契约一致）。
- 请求体**未知键一律拒绝**（``extra="forbid"``）。

⚠️ **候选溯源只带坐标**（表 / 列 / 文档 id + 版本）⇒ 响应里**没有**受限原文。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.domain.schemas import CamelModel

#: 候选类型（与 ``modeling_candidate.candidate_type`` 同口径）。
CANDIDATE_TYPE_OBJECT = "OBJECT"
CANDIDATE_TYPE_PROPERTY = "PROPERTY"
CANDIDATE_TYPE_RELATION = "RELATION"
CANDIDATE_TYPE_TERM = "TERM"
CANDIDATE_TYPE_METRIC_LINK = "METRIC_LINK"
CANDIDATE_TYPE_DESCRIPTION = "DESCRIPTION"
CANDIDATE_TYPE_RULE = "RULE"

CandidateType = Literal[
    "OBJECT",
    "PROPERTY",
    "RELATION",
    "TERM",
    "METRIC_LINK",
    "DESCRIPTION",
    "RULE",
]

#: 候选状态。
CANDIDATE_STATUS_PROPOSED = "PROPOSED"
CANDIDATE_STATUS_INVALID = "INVALID"
CANDIDATE_STATUS_ACCEPTED = "ACCEPTED"
CANDIDATE_STATUS_MODIFIED = "MODIFIED"
CANDIDATE_STATUS_MERGED = "MERGED"
CANDIDATE_STATUS_REJECTED = "REJECTED"
CANDIDATE_STATUS_VOID = "VOID"

CandidateStatus = Literal[
    "PROPOSED",
    "INVALID",
    "ACCEPTED",
    "MODIFIED",
    "MERGED",
    "REJECTED",
    "VOID",
]


class ModelingRunCreate(CamelModel):
    """发起一次建模提取（**按授权选表和文档**）。"""

    model_config = {"extra": "forbid"}

    source_id: int = Field(..., description="发现源 id（决定数据源 ⇒ 表授权口径）")
    table_names: list[str] | None = Field(
        default=None, description="期望建模的表（省略 ⇒ 全部有权表）"
    )
    document_ids: list[str] | None = Field(
        default=None, description="期望建模的文档（省略 ⇒ 不带文档）"
    )
    model_id: int | None = Field(
        default=None, description="钉模型（省略 ⇒ 用当前启用模型）"
    )


class ModelingRunRead(CamelModel):
    """一次建模运行的读模型。"""

    id: int
    scope_key: str
    status: str
    source_ids: list[Any] = Field(default_factory=list)
    table_names: list[Any] = Field(default_factory=list)
    document_ids: list[Any] = Field(default_factory=list)
    model_version: str | None = None
    prompt_version: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0
    elapsed_ms: int = 0
    error_detail: str | None = None
    created_by: str | None = None
    created_time: datetime | None = None


class ModelingCandidateRead(CamelModel):
    """一条候选的读模型（含**四件套溯源**）。"""

    id: int
    run_id: int
    scope_key: str
    candidate_type: str
    target_key: str
    payload: dict[str, Any] = Field(default_factory=dict)
    #: **理由**（为什么提它）。
    reason: str = ""
    #: **来源**（坐标；无原文）。
    source_refs: list[Any] = Field(default_factory=list)
    #: **冲突**（与既有本体 / 授权边界的抵触）。
    conflicts: list[Any] = Field(default_factory=list)
    #: **相似对象**（可能重复的既有对象）。
    similar_objects: list[Any] = Field(default_factory=list)
    confidence: float | None = None
    status: str
    invalid_reason: str | None = None
    decision_note: str | None = None
    decided_by: str | None = None
    decided_time: datetime | None = None
    #: 目标草稿号（接受后 ⇒ **只生成草稿**，生效版不变）。
    draft_ref: str | None = None
    merged_into: str | None = None
    revision_count: int = 1


class ModelingCandidateEventRead(CamelModel):
    """一条处置流水（**驳回历史可查**）。"""

    id: int
    candidate_id: int
    action: str
    actor: str
    note: str | None = None
    draft_ref: str | None = None
    snapshot: dict[str, Any] = Field(default_factory=dict)
    created_time: datetime | None = None


class CandidateAcceptRequest(CamelModel):
    """接受一条候选（**只生成草稿**）。"""

    model_config = {"extra": "forbid"}

    note: str | None = Field(default=None, max_length=2000)


class CandidateModifyRequest(CamelModel):
    """修改候选载荷后接受（仍**只生成草稿**）。"""

    model_config = {"extra": "forbid"}

    payload_patch: dict[str, Any] = Field(
        ..., description="要合并进候选载荷的字段（顶层浅合并）"
    )
    note: str | None = Field(default=None, max_length=2000)


class CandidateMergeRequest(CamelModel):
    """把候选合并到另一个目标键（重复对象 ⇒ 合并，不新增）。"""

    model_config = {"extra": "forbid"}

    merged_into_key: str = Field(..., min_length=1, max_length=160)
    note: str | None = Field(default=None, max_length=2000)


class CandidateRejectRequest(CamelModel):
    """驳回一条候选（**保留历史**）。"""

    model_config = {"extra": "forbid"}

    note: str | None = Field(default=None, max_length=2000)


class CandidateReviewRead(CamelModel):
    """一次处置的结果。"""

    candidate_id: int
    status: str
    draft_ref: str | None = None
    note: str | None = None


class CandidateVoidRequest(CamelModel):
    """**按批作废**未发布候选（已决候选跳过 ⇒ 保留人工决定）。"""

    model_config = {"extra": "forbid"}

    candidate_ids: list[int] = Field(
        ..., min_length=1, max_length=200, description="要作废的候选 id 列表"
    )
    note: str | None = Field(default=None, max_length=2000)


class CandidateVoidRead(CamelModel):
    """批量作废结果（作废的 / 跳过的）。"""

    voided_ids: list[int] = Field(default_factory=list)
    skipped_ids: list[int] = Field(default_factory=list)


class BaselineTypeMetricsRead(CamelModel):
    """按类型拆分的基线指标。"""

    candidate_type: str
    recommended: int
    correct: int
    missed: int
    false_positive: int


class BaselineMetricsRead(CamelModel):
    """效果基线结论（**全部数字可复算**）。"""

    truth_version: str
    scope_note: str = ""
    by_type: list[BaselineTypeMetricsRead] = Field(default_factory=list)
    total_recommended: int = 0
    total_correct: int = 0
    total_missed: int = 0
    total_false_positive: int = 0
    decided: int = 0
    adopted: int = 0
    adoption_rate: float | None = None
    elapsed_ms: int = 0


__all__ = [
    "BaselineMetricsRead",
    "BaselineTypeMetricsRead",
    "CANDIDATE_STATUS_ACCEPTED",
    "CANDIDATE_STATUS_INVALID",
    "CANDIDATE_STATUS_MERGED",
    "CANDIDATE_STATUS_MODIFIED",
    "CANDIDATE_STATUS_PROPOSED",
    "CANDIDATE_STATUS_REJECTED",
    "CANDIDATE_STATUS_VOID",
    "CANDIDATE_TYPE_DESCRIPTION",
    "CANDIDATE_TYPE_METRIC_LINK",
    "CANDIDATE_TYPE_OBJECT",
    "CANDIDATE_TYPE_PROPERTY",
    "CANDIDATE_TYPE_RELATION",
    "CANDIDATE_TYPE_RULE",
    "CANDIDATE_TYPE_TERM",
    "CandidateAcceptRequest",
    "CandidateMergeRequest",
    "CandidateModifyRequest",
    "CandidateRejectRequest",
    "CandidateReviewRead",
    "CandidateVoidRead",
    "CandidateVoidRequest",
    "CandidateStatus",
    "CandidateType",
    "ModelingCandidateEventRead",
    "ModelingCandidateRead",
    "ModelingRunCreate",
    "ModelingRunRead",
]
