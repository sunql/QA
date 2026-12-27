"""V1.5 C 线 · ONT-08 · AI 辅助本体建模的领域模型。

三张表
------
1. ``modeling_run``
   **一次建模提取运行**：记录**授权范围**（表 / 文档 / 版本）、模型与 prompt 版本、
   token / cost 计量、耗时与状态。

2. ``modeling_candidate``
   **一条建模候选**（对象 / 属性 / 主外键关系 / 术语别名 / 指标文档关联 /
   业务说明 / 规则候选）。每条都带**四件套溯源**：

   - ``source_refs``：**来源**（表列 / 文档片段的真实坐标）；
   - ``reason``：**理由**（为什么推荐它）；
   - ``conflicts``：**冲突**（与既有本体 / 授权边界的抵触点）；
   - ``similar_objects``：**相似对象**（可能重复的既有对象）。

   ⚠️ **不与既有本体表混放**：候选是「待审建议」，不是本体 ⇒ 独立命名空间
   （``modeling_*``）⇒ 避免「AI 建议被当成正式本体」。

3. ``modeling_candidate_event``
   **候选的处置流水**（提出 / 标无效 / 接受 / 修改 / 合并 / 驳回 / 作废 /
   重复提取）。⇒ **驳回历史可查**（ONT-08.C03 / C09）。

不变量
------
- **同版不重复**：``(scope_key, candidate_type, target_key)`` 唯一 ⇒ 同表同文档
  重复运行只**刷新**未决候选，不新增行（重复提取保留驳回历史）。
- **无来源不自动采纳**：``source_refs`` 为空的候选只能落 ``INVALID``；
  采纳入口对无来源候选一律拒绝。
- **人工接受只生成草稿**：候选落库时**不写任何生效表**；采纳只落草稿 / 审阅单。

⚠️ 与 ``app.domain.models`` 的 import 方向：本模块 import ``models``（取
``Base`` / ``BigIntPk`` / ``TimestampMixin``），**反向不 import** ⇒ 无环。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntFk, BigIntPk, TimestampMixin

_JSONB = postgresql.JSONB(astext_type=postgresql.TEXT())


def _utcnow() -> datetime:
    """时区感知的当前 UTC 时间（与 ``app.domain.models`` 同口径）。"""
    return datetime.now(UTC)

# ---------------------------------------------------------------------------
# 取值域
# ---------------------------------------------------------------------------

#: 运行状态机。
RUN_STATUS_PENDING = "PENDING"
RUN_STATUS_RUNNING = "RUNNING"
RUN_STATUS_SUCCEEDED = "SUCCEEDED"
RUN_STATUS_FAILED = "FAILED"
RUN_STATUS_VOID = "VOID"

RUN_STATUSES: tuple[str, ...] = (
    RUN_STATUS_PENDING,
    RUN_STATUS_RUNNING,
    RUN_STATUS_SUCCEEDED,
    RUN_STATUS_FAILED,
    RUN_STATUS_VOID,
)

#: 候选类型（七类推荐）。
CANDIDATE_TYPE_OBJECT = "OBJECT"
CANDIDATE_TYPE_PROPERTY = "PROPERTY"
CANDIDATE_TYPE_RELATION = "RELATION"
CANDIDATE_TYPE_TERM = "TERM"
CANDIDATE_TYPE_METRIC_LINK = "METRIC_LINK"
CANDIDATE_TYPE_DESCRIPTION = "DESCRIPTION"
CANDIDATE_TYPE_RULE = "RULE"

CANDIDATE_TYPES: tuple[str, ...] = (
    CANDIDATE_TYPE_OBJECT,
    CANDIDATE_TYPE_PROPERTY,
    CANDIDATE_TYPE_RELATION,
    CANDIDATE_TYPE_TERM,
    CANDIDATE_TYPE_METRIC_LINK,
    CANDIDATE_TYPE_DESCRIPTION,
    CANDIDATE_TYPE_RULE,
)

#: 候选状态机。
CANDIDATE_STATUS_PROPOSED = "PROPOSED"
CANDIDATE_STATUS_INVALID = "INVALID"
CANDIDATE_STATUS_ACCEPTED = "ACCEPTED"
CANDIDATE_STATUS_MODIFIED = "MODIFIED"
CANDIDATE_STATUS_MERGED = "MERGED"
CANDIDATE_STATUS_REJECTED = "REJECTED"
CANDIDATE_STATUS_VOID = "VOID"

CANDIDATE_STATUSES: tuple[str, ...] = (
    CANDIDATE_STATUS_PROPOSED,
    CANDIDATE_STATUS_INVALID,
    CANDIDATE_STATUS_ACCEPTED,
    CANDIDATE_STATUS_MODIFIED,
    CANDIDATE_STATUS_MERGED,
    CANDIDATE_STATUS_REJECTED,
    CANDIDATE_STATUS_VOID,
)

#: **已有人工决定**的状态 ⇒ 重复提取时**内容冻结**（决策所依据的内容不被改写）。
DECIDED_STATUSES: frozenset[str] = frozenset(
    {
        CANDIDATE_STATUS_ACCEPTED,
        CANDIDATE_STATUS_MODIFIED,
        CANDIDATE_STATUS_MERGED,
        CANDIDATE_STATUS_REJECTED,
        # 作废也是人工决定（按批作废）⇒ 重复提取不得复活。
        CANDIDATE_STATUS_VOID,
    }
)

#: 处置流水动作。
EVENT_PROPOSED = "PROPOSED"
EVENT_INVALID = "INVALID"
EVENT_ACCEPTED = "ACCEPTED"
EVENT_MODIFIED = "MODIFIED"
EVENT_MERGED = "MERGED"
EVENT_REJECTED = "REJECTED"
EVENT_VOID = "VOID"
EVENT_REEXTRACTED = "REEXTRACTED"

EVENT_ACTIONS: tuple[str, ...] = (
    EVENT_PROPOSED,
    EVENT_INVALID,
    EVENT_ACCEPTED,
    EVENT_MODIFIED,
    EVENT_MERGED,
    EVENT_REJECTED,
    EVENT_VOID,
    EVENT_REEXTRACTED,
)


class ModelingRun(Base, TimestampMixin):
    """一次建模提取运行。"""

    __tablename__ = "modeling_run"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','RUNNING','SUCCEEDED','FAILED','VOID')",
            name="ck_modeling_run_status",
        ),
        Index("ix_modeling_run_scope_created", "scope_key", "created_time"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: **版本口径键** = 授权范围（表 + 列 + 文档 + 版本）的摘要 ⇒ 同版判定用。
    scope_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=RUN_STATUS_PENDING
    )
    #: 参与的数据源 id（发现源）。
    source_ids: Mapped[list[Any]] = mapped_column(
        _JSONB, nullable=False, default=list
    )
    #: **实际使用**的表名（授权过滤后的子集；无权表**不入库** ⇒ 不泄露名称）。
    table_names: Mapped[list[Any]] = mapped_column(
        _JSONB, nullable=False, default=list
    )
    #: **实际使用**的文档 id（同样只留授权且未过期的）。
    document_ids: Mapped[list[Any]] = mapped_column(
        _JSONB, nullable=False, default=list
    )
    model_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0")
    )
    #: 本次提取耗时（毫秒）⇒ 效果基线的「耗时」口径。
    elapsed_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)


class ModelingCandidate(Base, TimestampMixin):
    """一条建模候选（含四件套溯源）。"""

    __tablename__ = "modeling_candidate"
    __table_args__ = (
        UniqueConstraint(
            "scope_key",
            "candidate_type",
            "target_key",
            name="uq_modeling_candidate_scope_type_target",
        ),
        CheckConstraint(
            "candidate_type IN ('OBJECT','PROPERTY','RELATION','TERM',"
            "'METRIC_LINK','DESCRIPTION','RULE')",
            name="ck_modeling_candidate_type",
        ),
        CheckConstraint(
            "status IN ('PROPOSED','INVALID','ACCEPTED','MODIFIED','MERGED',"
            "'REJECTED','VOID')",
            name="ck_modeling_candidate_status",
        ),
        Index("ix_modeling_candidate_run_id", "run_id"),
        Index("ix_modeling_candidate_scope_status", "scope_key", "status"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 最近一次产生 / 刷新该候选的运行。
    run_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("modeling_run.id", ondelete="CASCADE"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(64), nullable=False)
    candidate_type: Mapped[str] = mapped_column(String(20), nullable=False)
    #: 候选目标键（本体统一对象键：``class:`` / ``property:`` / ``relation:`` …）。
    target_key: Mapped[str] = mapped_column(String(160), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(_JSONB, nullable=False, default=dict)
    #: **理由**（为什么推荐）。
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: **来源**（表列 / 文档片段坐标）；为空 ⇒ 不得采纳。
    source_refs: Mapped[list[Any]] = mapped_column(
        _JSONB, nullable=False, default=list
    )
    #: **冲突**（与既有本体或授权边界的抵触点）。
    conflicts: Mapped[list[Any]] = mapped_column(
        _JSONB, nullable=False, default=list
    )
    #: **相似对象**（可能重复的既有对象）。
    similar_objects: Mapped[list[Any]] = mapped_column(
        _JSONB, nullable=False, default=list
    )
    confidence: Mapped[Decimal | None] = mapped_column(
        Numeric(4, 3), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=CANDIDATE_STATUS_PROPOSED
    )
    #: 无效原因（缺来源 / 字段越界 / 疑似脚本 …）。
    invalid_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: **目标草稿号**（INT-02 草稿键）/ 规则 code / 关联候选 id。
    draft_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 合并去向（``MERGED`` 时指向被并入的候选目标键）。
    merged_into: Mapped[str | None] = mapped_column(String(160), nullable=True)
    #: 重复提取计数（同一版被重新提取过几次）⇒ 佐证「重复运行不重复」。
    revision_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class ModelingCandidateEvent(Base):
    """候选的处置流水（驳回历史可查）。"""

    __tablename__ = "modeling_candidate_event"
    __table_args__ = (
        CheckConstraint(
            "action IN ('PROPOSED','INVALID','ACCEPTED','MODIFIED','MERGED',"
            "'REJECTED','VOID','REEXTRACTED')",
            name="ck_modeling_candidate_event_action",
        ),
        Index("ix_modeling_candidate_event_candidate_id", "candidate_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    candidate_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("modeling_candidate.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    draft_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 处置前的候选快照（前后对照用）。
    snapshot: Mapped[dict[str, Any]] = mapped_column(
        _JSONB, nullable=False, default=dict
    )
    created_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


__all__ = [
    "CANDIDATE_STATUSES",
    "CANDIDATE_TYPE_DESCRIPTION",
    "CANDIDATE_TYPE_METRIC_LINK",
    "CANDIDATE_TYPE_OBJECT",
    "CANDIDATE_TYPE_PROPERTY",
    "CANDIDATE_TYPE_RELATION",
    "CANDIDATE_TYPE_RULE",
    "CANDIDATE_TYPE_TERM",
    "CANDIDATE_TYPES",
    "DECIDED_STATUSES",
    "EVENT_ACTIONS",
    "ModelingCandidate",
    "ModelingCandidateEvent",
    "ModelingRun",
    "RUN_STATUSES",
]
