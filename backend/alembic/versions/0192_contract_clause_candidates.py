"""抽取候选表：``contract_clause_candidate``（批 4a 图谱试点，0192）。

设计依据 `docs/superpowers/specs/2026-12-05-batch4a-graph-pilot-design.md`
「数据模型（迁移 0192）」节。闭环：**抽取 → 候选落表 → 人工复核 → 只 ACCEPTED
入图**；本迁移只建候选域底座（表 + 约束 + 索引），不含抽取/复核逻辑。

## 约束（各有明确目的）

- **``catalog_id`` / ``version_id`` → RESTRICT**：证据链不悬空。删除序红线
  （与 0177/0188 同款）：``document_service.deleteDocument`` 必须在删
  ``document_version`` 行前先清候选（按 catalog_id 删——两把 FK 都是 RESTRICT，
  按 catalog 删最稳）。
- **``status`` 五态 CHECK**（``CANDIDATE / NEEDS_EVIDENCE / ACCEPTED / REJECTED /
  MERGED``）：绕过 ORM 的写入只能落进「看起来有状态、其实没人知道状态」的坏行。
- **``evidence_refs`` JSONB NOT NULL + 非空 CHECK**：空证据的候选 = 不可复核的
  结论 ⇒ 库层拒绝（照 0166 ``ck_discovery_candidate_evidence_nonempty``）。
- **``confidence`` [0, 1] CHECK**：不可信区间外的置信度没有复核价值。
- **``block_ids`` JSON 数组 CHECK**：锚点契约（抽取原文的块引用）。
- **幂等唯一索引** ``uq_contract_clause_candidate_scope``：
  ``(version_id, COALESCE(clause_no, ''), content_hash)``。``COALESCE`` 不可省
  ——PG 的 UNIQUE 把 NULL 当互不相等，``clause_no`` 为 NULL 的重抽取会无限重复
  落行（同 0166 ``uq_discovery_profile_scope`` 的坑）。
- **四眼列**：``extracted_by``（抽取触发人）与 ``reviewed_by``（复核人）。
  ``reviewed_by != extracted_by`` 是跨列约束，CHECK 表达不了 ⇒ 服务层拒绝
  （Task 5），本迁移只提供判定输入列。

**手写**（禁 autogenerate）：纯加法 DDL，只建一张新表，不触碰任何既有表。
CHECK 表达式与列注释与 ``app/domain/contract_clause_models.py`` **逐字一致**
（``alembic check`` 只比约束名不比式/注释 ⇒ 单测
``test_contract_clause_migration.py`` 双向钉住）。

Revision ID: 0192；down_revision: 0191（`alembic heads` 已核实 = 0191 head）。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import text as sa_text
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0192"
down_revision = "0191"
branch_labels = None
depends_on = None

_TABLE = "contract_clause_candidate"

# 与 ORM `contract_clause_models.py` 逐字一致（勿改一字）。
_STATUS_CHECK = "status IN ('CANDIDATE','NEEDS_EVIDENCE','ACCEPTED','REJECTED','MERGED')"
_EVIDENCE_NONEMPTY_CHECK = (
    "jsonb_typeof(evidence_refs) = 'array' AND jsonb_array_length(evidence_refs) > 0"
)
_CONFIDENCE_RANGE_CHECK = (
    "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)"
)
_BLOCK_IDS_ARRAY_CHECK = "jsonb_typeof(block_ids) = 'array'"

COLUMN_COMMENTS = {
    "status": (
        "0192，批 4a 图谱试点：候选状态（CANDIDATE / NEEDS_EVIDENCE / ACCEPTED / "
        "REJECTED / MERGED）"
    ),
    "block_ids": "0192，批 4a 图谱试点：锚点 block id 数组（JSON 数组）",
    "evidence_refs": (
        "0192，批 4a 图谱试点：证据引用（JSON 数组；引用抽取当时版本的证据；不得为空）"
    ),
    "extracted_by": "0192，批 4a 图谱试点：抽取触发人（四眼：reviewed_by != extracted_by）",
    "reviewed_by": "0192，批 4a 图谱试点：复核人（四眼：必须与 extracted_by 不同）",
    "content_hash": "0192，批 4a 图谱试点：条款内容 SHA-256（幂等唯一键成员）",
}


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("catalog_id", sa.BigInteger(), nullable=False),
        sa.Column("version_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa_text("'CANDIDATE'"),
            comment=COLUMN_COMMENTS["status"],
        ),
        sa.Column("clause_no", sa.String(length=64), nullable=True),
        sa.Column("clause_type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("amount", sa.String(length=64), nullable=True),
        sa.Column("effective_date", sa.String(length=32), nullable=True),
        sa.Column("counterparty", sa.String(length=255), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column(
            "block_ids",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa_text("'[]'::jsonb"),
            comment=COLUMN_COMMENTS["block_ids"],
        ),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("llm_model", sa.String(length=64), nullable=False),
        sa.Column(
            "evidence_refs",
            postgresql.JSONB(),
            nullable=False,
            comment=COLUMN_COMMENTS["evidence_refs"],
        ),
        sa.Column(
            "extracted_by",
            sa.String(length=64),
            nullable=True,
            comment=COLUMN_COMMENTS["extracted_by"],
        ),
        sa.Column(
            "reviewed_by",
            sa.String(length=64),
            nullable=True,
            comment=COLUMN_COMMENTS["reviewed_by"],
        ),
        sa.Column("reviewed_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "content_hash",
            sa.String(length=64),
            nullable=False,
            comment=COLUMN_COMMENTS["content_hash"],
        ),
        # 与 TimestampMixin 对应（ORM 侧为 Python 默认，DDL 侧 now()；
        # alembic 未开 compare_server_default ⇒ 不产生漂移）。
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa_text("now()"),
        ),
        sa.Column(
            "updated_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa_text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["catalog_id"],
            ["document_catalog.id"],
            name="fk_contract_clause_candidate_catalog",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_contract_clause_candidate_version",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(_STATUS_CHECK, name="ck_contract_clause_candidate_status"),
        sa.CheckConstraint(
            _EVIDENCE_NONEMPTY_CHECK,
            name="ck_contract_clause_candidate_evidence_nonempty",
        ),
        sa.CheckConstraint(
            _CONFIDENCE_RANGE_CHECK,
            name="ck_contract_clause_candidate_confidence_range",
        ),
        sa.CheckConstraint(
            _BLOCK_IDS_ARRAY_CHECK,
            name="ck_contract_clause_candidate_block_ids_array",
        ),
    )
    # 幂等唯一索引：COALESCE 不可省（NULL 互不相等 ⇒ 直接唯一等于没建）。
    op.create_index(
        "uq_contract_clause_candidate_scope",
        _TABLE,
        ["version_id", sa_text("COALESCE(clause_no, '')"), "content_hash"],
        unique=True,
    )
    op.create_index("ix_contract_clause_candidate_catalog", _TABLE, ["catalog_id"])
    op.create_index("ix_contract_clause_candidate_version", _TABLE, ["version_id"])
    op.create_index("ix_contract_clause_candidate_status", _TABLE, ["status"])


def downgrade() -> None:
    op.drop_index("ix_contract_clause_candidate_status", table_name=_TABLE)
    op.drop_index("ix_contract_clause_candidate_version", table_name=_TABLE)
    op.drop_index("ix_contract_clause_candidate_catalog", table_name=_TABLE)
    op.drop_index("uq_contract_clause_candidate_scope", table_name=_TABLE)
    op.drop_table(_TABLE)
