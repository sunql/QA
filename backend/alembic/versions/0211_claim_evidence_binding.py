"""0211：结论 ↔ 证据 多对多绑定（P1-03.T04 第二批）。

背景（任务书 T04 完成判据）：*一个结论可多证据，一条证据可供多个结论，伪造或
未知引用不可绑定*。

``Evidence.claim_id`` 是**单**外键 ⇒ 一个证据只能挂一个结论 ⇒ 「一条证据供多个
结论」结构上做不到 ⇒ 关联必须落在**独立表**上。

本迁移：
- 新建 ``claim_evidence``（claim_id / evidence_id / role / created_time）；
  UNIQUE(claim_id, evidence_id) ⇒ 同一对只绑一次（幂等）；
  两个外键都是 ``ON DELETE CASCADE`` ⇒ 结论或证据被删 ⇒ 绑定随之消失
  （**不留孤儿绑定**）；
- **兼容双读**：``Evidence.claim_id`` **保留不动**（旧读者照旧可用）⇒ 本表是
  **权威**的多对多关系，``claim_id`` 退化为「主结论」提示；
- **不回填**：不给存量行补绑定 —— 补出来的关系**没有依据**（那正是「伪造引用」）。

Revision ID: 0211；down_revision: "0210"。

Create Date: 2026-12-14
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0211"
down_revision = "0210"
branch_labels = None
depends_on = None

_TABLE = "claim_evidence"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("claim_id", sa.BigInteger(), nullable=False),
        sa.Column("evidence_id", sa.BigInteger(), nullable=False),
        sa.Column("role", sa.String(length=30), nullable=False),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["claim_id"],
            ["knowledge_claim.id"],
            ondelete="CASCADE",
            name="fk_claim_evidence_claim",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["evidence.id"],
            ondelete="CASCADE",
            name="fk_claim_evidence_evidence",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "claim_id", "evidence_id", name="uq_claim_evidence_pair"
        ),
    )
    op.create_index(
        "ix_claim_evidence_claim_id", _TABLE, ["claim_id"]
    )
    op.create_index(
        "ix_claim_evidence_evidence_id", _TABLE, ["evidence_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_claim_evidence_evidence_id", table_name=_TABLE)
    op.drop_index("ix_claim_evidence_claim_id", table_name=_TABLE)
    op.drop_table(_TABLE)
