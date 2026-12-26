"""V1.5 INT-02 · **草稿层**与**投影状态**的领域模型。

为什么单独一个模块
------------------
本包（INT-02）新增两张表，都属于「**发布隔离**」这一族：

- ``knowledge_draft_change``：**候选变更**（草稿）。草稿**不写**生效表 ⇒
  编辑草稿期间，生效对象 / 生效快照（``semantic_release`` ACTIVE）/ 向量索引 /
  图投影**全部不变**。
- ``release_projection_state``：**投影状态**（按权威版本核对 + 可重放）。

放独立模块而不是塞进 ``app/domain/models.py``：
``models.py`` 已 2500+ 行（接近仓库 800 行/文件的软上限，虽然历史上破过），
而这两张表**只服务 INT-02** ⇒ 独立模块让「谁拥有这张表」一眼可见。

⚠️ 与 ``app.domain.models`` 的 import 方向：本模块 import ``models``（取
``Base`` / ``BigIntPk`` / ``TimestampMixin``），**反向不 import** ⇒ 无环。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sa_text
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntFk, BigIntPk, TimestampMixin

_JSONB = postgresql.JSONB(astext_type=postgresql.TEXT())


class KnowledgeDraftChange(Base, TimestampMixin):
    """一条**候选变更**（草稿项）。

    核心不变量
    ----------
    1. **草稿不写生效表** ⇒ 生效对象 / 生效快照 / 投影**在编辑期间不变**；
    2. ``base_digest`` = 生效行摘要 ⇒ **并发控制**（发布时复算，不一致 ⇒
       陈旧 ⇒ 拒绝）；
    3. ``base_release_id`` = **草稿指向的发布基线** ⇒ 发布时与当前 ACTIVE
       比对，漂移 ⇒ 拒绝（「旧批准覆盖新基线」）；
    4. ``candidate_digest`` = **候选摘要**（审批时绑定）⇒ 审批后改动 ⇒ 摘要
       不符 ⇒ **旧批准失效**，必须重新确认。

    ⚠️ **修订号只用于并发控制**：``base_digest`` 是并发令牌，**不是**版本号；
    版本身份由 ``semantic_release.version`` 承担。
    """

    __tablename__ = "knowledge_draft_change"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 成组发布的分组键（同组 = 一次成组发布）。
    draft_key: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="成组发布的分组键（同组 = 一次成组发布）",
    )
    #: 组内顺序（保证成组发布的确定性）。
    item_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="组内顺序（保证成组发布的确定性）",
    )
    #: 变更对象类型：PROPERTY / CLASS / DOCUMENT_RELATION / SEMANTIC_RELATION。
    target_kind: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        comment="变更对象类型：PROPERTY / CLASS / DOCUMENT_RELATION / SEMANTIC_RELATION",
    )
    #: 生效行 id（CREATE 时可空）。
    target_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        nullable=True,
        comment="生效行 id（CREATE 时可空）",
    )
    #: 变更类型：CREATE / UPDATE / DELETE。
    operation: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="变更类型：CREATE / UPDATE / DELETE",
    )
    #: 候选内容（草稿**不**写生效表）。
    payload: Mapped[dict[str, Any]] = mapped_column(
        _JSONB,
        nullable=False,
        comment="候选内容（草稿**不**写生效表）",
    )
    #: 生效行摘要（并发控制）。
    base_digest: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="生效行摘要（并发控制；发布时复算，不一致 ⇒ 陈旧拒绝）",
    )
    #: 草稿指向的发布基线（``semantic_release.id``）。
    base_release_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey(
            "semantic_release.id",
            ondelete="RESTRICT",
            name="fk_knowledge_draft_change_base_release",
        ),
        nullable=True,
        comment="草稿指向的发布基线（semantic_release.id）",
    )
    #: 候选摘要（审批时绑定；审批后改动 ⇒ 旧批准失效）。
    candidate_digest: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="候选摘要（审批时绑定；审批后改动 ⇒ 旧批准失效）",
    )
    #: 草稿发布后归属的权威版本（``semantic_release.id``）。
    #:
    #: ⚠️ **不是** ``base_release_id``：``base_release_id`` 是打开草稿时的基线，
    #: 本列是**发布产物**；重放投影时按本列回查该版本绑定的草稿项。
    release_id: Mapped[int | None] = mapped_column(
        BigIntFk,
        ForeignKey(
            "semantic_release.id",
            ondelete="RESTRICT",
            name="fk_knowledge_draft_change_release",
        ),
        nullable=True,
        comment="发布后归属的权威版本（semantic_release.id）",
    )
    #: DRAFT / APPROVED / REJECTED / PUBLISHED / REVOKED。
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="DRAFT",
        server_default=sa_text("'DRAFT'"),
        comment="DRAFT / APPROVED / PUBLISHING / REJECTED / PUBLISHED / REVOKED",
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        Index("ix_knowledge_draft_change_group", "draft_key", "item_order", unique=True),
        Index("ix_knowledge_draft_change_target", "target_kind", "target_id"),
        Index("ix_knowledge_draft_change_status", "status"),
        Index("ix_knowledge_draft_change_base_release", "base_release_id"),
        Index("ix_knowledge_draft_change_release", "release_id"),
        CheckConstraint(
            "status IN ('DRAFT','APPROVED','PUBLISHING','REJECTED','PUBLISHED','REVOKED')",
            name="ck_knowledge_draft_change_status",
        ),
        CheckConstraint(
            "target_kind IN ('PROPERTY','CLASS','DOCUMENT_RELATION','SEMANTIC_RELATION')",
            name="ck_knowledge_draft_change_target_kind",
        ),
        CheckConstraint(
            "operation IN ('CREATE','UPDATE','DELETE')",
            name="ck_knowledge_draft_change_operation",
        ),
        CheckConstraint(
            "base_digest ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_draft_change_base_digest",
        ),
        CheckConstraint(
            "candidate_digest IS NULL OR candidate_digest ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_draft_change_candidate_digest",
        ),
        CheckConstraint(
            "jsonb_typeof(payload) = 'object'",
            name="ck_knowledge_draft_change_payload_is_object",
        ),
        CheckConstraint(
            "item_order >= 1", name="ck_knowledge_draft_change_item_order"
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<KnowledgeDraftChange id={self.id} key={self.draft_key!r} "
            f"kind={self.target_kind} status={self.status}>"
        )


class ReleaseProjectionState(Base, TimestampMixin):
    """一个**权威版本**的一条**投影**的状态（按版本核对 + 可重放）。

    投影目标
    --------
    - ``DOCUMENT_RELATION``：草稿里的**文档关联**变更落到生效关联表；
    - ``GRAPH``：图投影（Neo4j）；
    - ``VECTOR``：向量索引（Milvus）。

    语义
    ----
    - 权威版本 = ``semantic_release`` 的 ACTIVE 快照；**切换是原子的**；
    - 投影是**派生**的 ⇒ 失败**不阻塞**切换，但必须**可查**（``FAILED`` +
      ``last_error``）且**可重放**；
    - 重放按 ``manifest_hash`` 核对 ⇒ 幂等 ⇒ **不重复**。
    """

    __tablename__ = "release_projection_state"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 权威版本（``semantic_release.id``）。
    release_id: Mapped[int] = mapped_column(
        BigIntFk,
        ForeignKey(
            "semantic_release.id",
            ondelete="RESTRICT",
            name="fk_release_projection_state_release",
        ),
        nullable=False,
        comment="权威版本（semantic_release.id）",
    )
    #: 投影目标。
    target: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        comment="投影目标：DOCUMENT_RELATION / SEMANTIC_RELATION / GRAPH / VECTOR",
    )
    #: 该版本的 manifest 哈希（重放时核对 ⇒ 幂等、不重复）。
    manifest_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="该版本的 manifest 哈希（重放时核对 ⇒ 幂等、不重复）",
    )
    #: 投影**源摘要**（对账用：关系投影 = 草稿项规范化摘要；图/向量 = manifest_hash）。
    source_digest: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="投影源摘要（对账用：对象键 + 源摘要）",
    )
    #: 投影**对象键**列表（对账用；按对象键逐项核对）。
    object_keys: Mapped[list[str] | None] = mapped_column(
        _JSONB,
        nullable=True,
        comment="投影对象键列表（对账用）",
    )
    #: PENDING / OK / FAILED。
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="PENDING",
        server_default=sa_text("'PENDING'"),
        comment="PENDING / OK / FAILED",
    )
    #: 已尝试次数（重放计数）。
    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=sa_text("0"),
        comment="已尝试次数（重放计数）",
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_release_projection_state_status", "status"),
        UniqueConstraint(
            "release_id",
            "target",
            name="uq_release_projection_state_release_target",
        ),
        CheckConstraint(
            "status IN ('PENDING','OK','FAILED')",
            name="ck_release_projection_state_status",
        ),
        CheckConstraint(
            "target IN ('DOCUMENT_RELATION','SEMANTIC_RELATION','GRAPH','VECTOR')",
            name="ck_release_projection_state_target",
        ),
        CheckConstraint(
            "manifest_hash ~ '^[0-9a-f]{64}$'",
            name="ck_release_projection_state_manifest_hash",
        ),
        CheckConstraint(
            "source_digest IS NULL OR source_digest ~ '^[0-9a-f]{64}$'",
            name="ck_release_projection_state_source_digest",
        ),
        CheckConstraint(
            "object_keys IS NULL OR jsonb_typeof(object_keys) = 'array'",
            name="ck_release_projection_state_object_keys",
        ),
        CheckConstraint(
            "attempts >= 0", name="ck_release_projection_state_attempts"
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<ReleaseProjectionState release={self.release_id} "
            f"target={self.target} status={self.status}>"
        )
