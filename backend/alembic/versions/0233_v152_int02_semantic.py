"""0233：V1.5.2 INT-02 · 语义关系草稿类型 + 批次撤销 + 投影源摘要。

不重复新增 0226、不修改已执行迁移；本迁移只在末尾追加：

1. ``knowledge_draft_change``
   - ``target_kind`` 允许 ``SEMANTIC_RELATION``（本体「类 × 类」语义关系，
     **不是** ``DOCUMENT_RELATION`` 文档知识关联）；
   - ``status`` 允许 ``REVOKED``（批次撤销；未发布草稿整批作废，**不删历史**）；
   - 新列 ``release_id``（发布后归属的权威版本 ⇒ 投影重放按版本回查草稿项）。
2. ``release_projection_state``
   - ``target`` 允许 ``SEMANTIC_RELATION``（语义关系落库投影）；
   - 新列 ``source_digest`` / ``object_keys``（按对象键 + 源摘要对账）。

⚠️ 存量行零改写：只改 CHECK / 加可空列。
⚠️ downgrade 不静默删数据：若已存在 ``SEMANTIC_RELATION`` / ``REVOKED`` 行，
还原旧 CHECK 时 PG 会响亮失败（需先导出 / 业务裁决）。

Revision ID: 0233；down_revision: "0232"

Create Date: 2026-12-27
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0233"
down_revision = "0232"
branch_labels = None
depends_on = None

_DRAFT_TABLE = "knowledge_draft_change"
_PROJECTION_TABLE = "release_projection_state"
_JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.drop_constraint(
        "ck_knowledge_draft_change_status", _DRAFT_TABLE, type_="check"
    )
    op.create_check_constraint(
        "ck_knowledge_draft_change_status",
        _DRAFT_TABLE,
        "status IN ('DRAFT','APPROVED','PUBLISHING','REJECTED','PUBLISHED','REVOKED')",
    )
    op.drop_constraint(
        "ck_knowledge_draft_change_target_kind", _DRAFT_TABLE, type_="check"
    )
    op.create_check_constraint(
        "ck_knowledge_draft_change_target_kind",
        _DRAFT_TABLE,
        "target_kind IN ('PROPERTY','CLASS','DOCUMENT_RELATION','SEMANTIC_RELATION')",
    )
    op.add_column(
        _DRAFT_TABLE,
        sa.Column(
            "release_id",
            sa.BigInteger(),
            nullable=True,
            comment="发布后归属的权威版本（semantic_release.id）",
        ),
    )
    op.create_foreign_key(
        "fk_knowledge_draft_change_release",
        _DRAFT_TABLE,
        "semantic_release",
        ["release_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_knowledge_draft_change_release", _DRAFT_TABLE, ["release_id"]
    )
    op.alter_column(
        _DRAFT_TABLE,
        "target_kind",
        comment="变更对象类型：PROPERTY / CLASS / DOCUMENT_RELATION / SEMANTIC_RELATION",
        existing_type=sa.String(length=24),
    )
    op.alter_column(
        _DRAFT_TABLE,
        "status",
        comment="DRAFT / APPROVED / PUBLISHING / REJECTED / PUBLISHED / REVOKED",
        existing_type=sa.String(length=16),
    )

    op.drop_constraint(
        "ck_release_projection_state_target", _PROJECTION_TABLE, type_="check"
    )
    op.create_check_constraint(
        "ck_release_projection_state_target",
        _PROJECTION_TABLE,
        "target IN ('DOCUMENT_RELATION','SEMANTIC_RELATION','GRAPH','VECTOR')",
    )
    op.add_column(
        _PROJECTION_TABLE,
        sa.Column(
            "source_digest",
            sa.String(length=64),
            nullable=True,
            comment="投影源摘要（对账用：对象键 + 源摘要）",
        ),
    )
    op.add_column(
        _PROJECTION_TABLE,
        sa.Column(
            "object_keys",
            _JSONB,
            nullable=True,
            comment="投影对象键列表（对账用）",
        ),
    )
    op.create_check_constraint(
        "ck_release_projection_state_source_digest",
        _PROJECTION_TABLE,
        "source_digest IS NULL OR source_digest ~ '^[0-9a-f]{64}$'",
    )
    op.create_check_constraint(
        "ck_release_projection_state_object_keys",
        _PROJECTION_TABLE,
        "object_keys IS NULL OR jsonb_typeof(object_keys) = 'array'",
    )
    op.alter_column(
        _PROJECTION_TABLE,
        "target",
        comment="投影目标：DOCUMENT_RELATION / SEMANTIC_RELATION / GRAPH / VECTOR",
        existing_type=sa.String(length=24),
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_release_projection_state_object_keys", _PROJECTION_TABLE, type_="check"
    )
    op.drop_constraint(
        "ck_release_projection_state_source_digest", _PROJECTION_TABLE, type_="check"
    )
    op.drop_column(_PROJECTION_TABLE, "object_keys")
    op.drop_column(_PROJECTION_TABLE, "source_digest")
    op.drop_constraint(
        "ck_release_projection_state_target", _PROJECTION_TABLE, type_="check"
    )
    op.create_check_constraint(
        "ck_release_projection_state_target",
        _PROJECTION_TABLE,
        "target IN ('DOCUMENT_RELATION','GRAPH','VECTOR')",
    )
    op.alter_column(
        _PROJECTION_TABLE,
        "target",
        comment="投影目标：DOCUMENT_RELATION / GRAPH / VECTOR",
        existing_type=sa.String(length=24),
    )

    op.drop_index("ix_knowledge_draft_change_release", table_name=_DRAFT_TABLE)
    op.drop_constraint(
        "fk_knowledge_draft_change_release", _DRAFT_TABLE, type_="foreignkey"
    )
    op.drop_column(_DRAFT_TABLE, "release_id")
    op.drop_constraint(
        "ck_knowledge_draft_change_target_kind", _DRAFT_TABLE, type_="check"
    )
    op.create_check_constraint(
        "ck_knowledge_draft_change_target_kind",
        _DRAFT_TABLE,
        "target_kind IN ('PROPERTY','CLASS','DOCUMENT_RELATION')",
    )
    op.drop_constraint(
        "ck_knowledge_draft_change_status", _DRAFT_TABLE, type_="check"
    )
    op.create_check_constraint(
        "ck_knowledge_draft_change_status",
        _DRAFT_TABLE,
        "status IN ('DRAFT','APPROVED','PUBLISHING','REJECTED','PUBLISHED')",
    )
    op.alter_column(
        _DRAFT_TABLE,
        "target_kind",
        comment="变更对象类型：PROPERTY / CLASS / DOCUMENT_RELATION",
        existing_type=sa.String(length=24),
    )
    op.alter_column(
        _DRAFT_TABLE,
        "status",
        comment="DRAFT / APPROVED / PUBLISHING / REJECTED / PUBLISHED",
        existing_type=sa.String(length=16),
    )
