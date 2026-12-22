"""0226：V1.5 INT-02 · 草稿隔离层 + 关系有效期区间 + 投影按版本核对。

背景
----
INT-02（V1.5 C 线 · 知识与本体）的主责是**草稿隔离**与**发布恢复**。
本迁移只补**技术底座**，不代签、不发布、不改任何生效数据：

1. ``knowledge_draft_change``（**草稿层**）
   -----------------------------------------
   此前本体治理表（``ontology_class`` / ``ontology_property`` …）**没有草稿 /
   生效版分离**：写入口（``updateField`` / 旧 API / 导入 / 候选采纳）直写治理表，
   而治理表又直接喂给向量索引与图投影 ⇒ **未发布的编辑会立刻污染检索面**。

   本表承载「**候选变更**」：草稿**不写**生效表 ⇒ 编辑草稿期间生效对象、
   生效快照（``semantic_release`` ACTIVE）、向量索引与图投影**全部不变**。
   - ``draft_key``：成组发布的分组键（同组 = 一次成组发布）；
   - ``base_digest``：**生效行摘要**（并发控制；发布时复算，不一致 ⇒ 陈旧拒绝）；
   - ``base_release_id``：**草稿指向的发布基线**（发布时与当前 ACTIVE 比对，
     漂移 ⇒ 拒绝 ⇒ 「草稿指向发布基线」）；
   - ``candidate_digest``：**候选摘要**（审批时写入并绑定；审批后改动 ⇒ 摘要
     不符 ⇒ 旧批准失效 ⇒ 必须重新确认）。

2. ``release_projection_state``（**投影按版本核对 + 可重放**）
   ------------------------------------------------------
   成组发布切换的是**权威版本**（``semantic_release`` 的 ACTIVE 快照）；
   工作副本物化、文档关联落库、图投影（Neo4j）、向量索引（Milvus）是**投影**：
   - 按 ``(release_id, target)`` 记录**该版本的**投影状态；
   - 失败记 ``FAILED`` + 原因 ⇒ **可重放**；
   - 重放按 ``manifest_hash`` 核对 ⇒ 幂等、**不重复**。

3. ``document_entity_relation``：**放宽唯一索引**（让「同一关系多个不重叠区间」
   可表达）
   -------------------------------------------------------------------------
   0225 给关联加了 ``valid_from`` / ``valid_to``，但唯一索引
   ``uq_doc_rel_document_entity`` 仍锁死「每 (文档, 实体, 关系类型) 只有一行」
   ⇒ **区间冲突根本表达不出来**（要表达「2020-2024 有效、2024-2026 有效」就得
   插第二行 ⇒ 被唯一索引挡住）。

   ⇒ 唯一索引降级为**普通索引** ``ix_doc_rel_document_entity``，并补一条
   **部分唯一索引** ``uq_doc_rel_unbounded``（``WHERE valid_from IS NULL AND
   valid_to IS NULL``）：**保住存量行的不变量**（「每个键至多一条无期限关联」=
   0225 之前的语义 ⇒ 存量行零改写、既有重复创建仍然 409）。
   区间**冲突拒绝**由写入口负责（应用层 + 事务级 advisory lock 串行化，
   见 ``app/services/knowledge/relation_validity.py`` 与
   ``app/services/document_service.py``）。

⚠️ **存量行零改写**：本迁移只改索引与加表，**不 UPDATE 任何既有行**。

⚠️ **迁移号编排**：``0225`` 是当前唯一 head（#274 关系有效期）⇒ 本迁移
``down_revision = "0225"`` ⇒ 链为 ``0226 → 0225 → 0224 → …``（单 head）。

downgrade
---------
逆序：删新表 ⇒ 还原唯一索引。
⚠️ **不静默删数据**：还原 ``uq_doc_rel_document_entity``（全键唯一）时，若
库里已存在「同一键多条关联」（即本迁移放开的场景）⇒ PG 直接建索引失败 ⇒
**响亮失败**，需要业务先裁决保留哪一条（与 0224 的做法一致）。
新表里的草稿行在 downgrade 时会随表删除 ⇒ **回退前须先导出草稿**。

Revision ID: 0226；down_revision: "0225"

Create Date: 2026-12-22
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0226"
down_revision = "0225"
branch_labels = None
depends_on = None

_RELATION_TABLE = "document_entity_relation"
_RELATION_UNIQUE_INDEX = "uq_doc_rel_document_entity"
_RELATION_INDEX = "ix_doc_rel_document_entity"
_RELATION_UNBOUNDED_INDEX = "uq_doc_rel_unbounded"

_DRAFT_TABLE = "knowledge_draft_change"
_PROJECTION_TABLE = "release_projection_state"

_JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1) 关联唯一索引放宽（让「同一关系多个不重叠区间」可表达）
    # ------------------------------------------------------------------
    op.drop_index(_RELATION_UNIQUE_INDEX, table_name=_RELATION_TABLE)
    op.create_index(
        _RELATION_INDEX,
        _RELATION_TABLE,
        ["document_id", "entity_type", "entity_key", "relation_type"],
        unique=False,
    )
    # 存量不变量：「每个键至多一条**无期限**关联」（0225 之前的语义）。
    op.create_index(
        _RELATION_UNBOUNDED_INDEX,
        _RELATION_TABLE,
        ["document_id", "entity_type", "entity_key", "relation_type"],
        unique=True,
        postgresql_where=sa.text("valid_from IS NULL AND valid_to IS NULL"),
    )

    # ------------------------------------------------------------------
    # 2) 草稿层
    # ------------------------------------------------------------------
    op.create_table(
        _DRAFT_TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "draft_key",
            sa.String(length=64),
            nullable=False,
            comment="成组发布的分组键（同组 = 一次成组发布）",
        ),
        sa.Column(
            "item_order",
            sa.Integer(),
            nullable=False,
            comment="组内顺序（保证成组发布的确定性）",
        ),
        sa.Column(
            "target_kind",
            sa.String(length=24),
            nullable=False,
            comment="变更对象类型：PROPERTY / CLASS / DOCUMENT_RELATION",
        ),
        sa.Column(
            "target_id",
            sa.BigInteger(),
            nullable=True,
            comment="生效行 id（CREATE 时可空）",
        ),
        sa.Column(
            "operation",
            sa.String(length=16),
            nullable=False,
            comment="变更类型：CREATE / UPDATE / DELETE",
        ),
        sa.Column(
            "payload",
            _JSONB,
            nullable=False,
            comment="候选内容（草稿**不**写生效表）",
        ),
        sa.Column(
            "base_digest",
            sa.String(length=64),
            nullable=False,
            comment="生效行摘要（并发控制；发布时复算，不一致 ⇒ 陈旧拒绝）",
        ),
        sa.Column(
            "base_release_id",
            sa.BigInteger(),
            nullable=True,
            comment="草稿指向的发布基线（semantic_release.id）",
        ),
        sa.Column(
            "candidate_digest",
            sa.String(length=64),
            nullable=True,
            comment="候选摘要（审批时绑定；审批后改动 ⇒ 旧批准失效）",
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'DRAFT'"),
            comment="DRAFT / APPROVED / PUBLISHING / REJECTED / PUBLISHED",
        ),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("reviewed_by", sa.String(length=64), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["base_release_id"],
            ["semantic_release.id"],
            ondelete="RESTRICT",
            name="fk_knowledge_draft_change_base_release",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('DRAFT','APPROVED','PUBLISHING','REJECTED','PUBLISHED')",
            name="ck_knowledge_draft_change_status",
        ),
        sa.CheckConstraint(
            "target_kind IN ('PROPERTY','CLASS','DOCUMENT_RELATION')",
            name="ck_knowledge_draft_change_target_kind",
        ),
        sa.CheckConstraint(
            "operation IN ('CREATE','UPDATE','DELETE')",
            name="ck_knowledge_draft_change_operation",
        ),
        sa.CheckConstraint(
            "base_digest ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_draft_change_base_digest",
        ),
        sa.CheckConstraint(
            "candidate_digest IS NULL OR candidate_digest ~ '^[0-9a-f]{64}$'",
            name="ck_knowledge_draft_change_candidate_digest",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'",
            name="ck_knowledge_draft_change_payload_is_object",
        ),
        sa.CheckConstraint(
            "item_order >= 1",
            name="ck_knowledge_draft_change_item_order",
        ),
    )
    op.create_index(
        "ix_knowledge_draft_change_group",
        _DRAFT_TABLE,
        ["draft_key", "item_order"],
        unique=True,
    )
    op.create_index(
        "ix_knowledge_draft_change_target",
        _DRAFT_TABLE,
        ["target_kind", "target_id"],
    )
    op.create_index(
        "ix_knowledge_draft_change_status",
        _DRAFT_TABLE,
        ["status"],
    )
    op.create_index(
        "ix_knowledge_draft_change_base_release",
        _DRAFT_TABLE,
        ["base_release_id"],
    )

    # ------------------------------------------------------------------
    # 3) 投影状态（按版本核对 + 可重放）
    # ------------------------------------------------------------------
    op.create_table(
        _PROJECTION_TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "release_id",
            sa.BigInteger(),
            nullable=False,
            comment="权威版本（semantic_release.id）",
        ),
        sa.Column(
            "target",
            sa.String(length=24),
            nullable=False,
            comment="投影目标：DOCUMENT_RELATION / GRAPH / VECTOR",
        ),
        sa.Column(
            "manifest_hash",
            sa.String(length=64),
            nullable=False,
            comment="该版本的 manifest 哈希（重放时核对 ⇒ 幂等、不重复）",
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'PENDING'"),
            comment="PENDING / OK / FAILED",
        ),
        sa.Column(
            "attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
            comment="已尝试次数（重放计数）",
        ),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["release_id"],
            ["semantic_release.id"],
            ondelete="RESTRICT",
            name="fk_release_projection_state_release",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "release_id",
            "target",
            name="uq_release_projection_state_release_target",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','OK','FAILED')",
            name="ck_release_projection_state_status",
        ),
        sa.CheckConstraint(
            "target IN ('DOCUMENT_RELATION','GRAPH','VECTOR')",
            name="ck_release_projection_state_target",
        ),
        sa.CheckConstraint(
            "manifest_hash ~ '^[0-9a-f]{64}$'",
            name="ck_release_projection_state_manifest_hash",
        ),
        sa.CheckConstraint(
            "attempts >= 0",
            name="ck_release_projection_state_attempts",
        ),
    )
    op.create_index(
        "ix_release_projection_state_status",
        _PROJECTION_TABLE,
        ["status"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_release_projection_state_status", table_name=_PROJECTION_TABLE
    )
    op.drop_table(_PROJECTION_TABLE)

    op.drop_index("ix_knowledge_draft_change_base_release", table_name=_DRAFT_TABLE)
    op.drop_index("ix_knowledge_draft_change_status", table_name=_DRAFT_TABLE)
    op.drop_index("ix_knowledge_draft_change_target", table_name=_DRAFT_TABLE)
    op.drop_index("ix_knowledge_draft_change_group", table_name=_DRAFT_TABLE)
    op.drop_table(_DRAFT_TABLE)

    op.drop_index(_RELATION_UNBOUNDED_INDEX, table_name=_RELATION_TABLE)
    op.drop_index(_RELATION_INDEX, table_name=_RELATION_TABLE)
    # ⚠️ **不静默删数据**：若库里已存在「同一键多条关联」（本迁移放开的场景），
    # 还原全键唯一索引会因重复而失败 ⇒ PG 直接报错（响亮失败），
    # 需要业务先裁决保留哪一条（与 0224 的做法一致）。
    op.create_index(
        _RELATION_UNIQUE_INDEX,
        _RELATION_TABLE,
        ["document_id", "entity_type", "entity_key", "relation_type"],
        unique=True,
    )
