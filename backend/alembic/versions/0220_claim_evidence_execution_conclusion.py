"""0220：结论 ↔ 证据绑定支持「问答结论」（V1.4 A03 · A03.01）。

背景
----
``claim_evidence``（0211 建、0218 扩）把「结论 ↔ 证据」落成多对多关系，但
``claim_id`` **NOT NULL ⇒ 只能挂 wiki 结论**（``knowledge_claim.id``）。

V1.4 A03.01 要在生产链路上接通「结论 ↔ 证据」时，发现真实生产里有两类结论：

1. **wiki 结论** —— ``knowledge_claim`` 行（页学习链抽取的事实原子）；
2. **问答结论** —— 一次执行/一步产出的**回答**（``session_message.content``），
   问答链路**没有** wiki 页行可指 ⇒ 无处安放 ``claim_id``。

⇒ 0218 交付的整套机制（``bindClaimEvidence`` / ``buildClaimMap`` /
``GET /evidences/{id}/target``）在生产上**一环都接不上**：绑定服务没有任何
生产调用方（V1.4 A03 的绑定链地图已固化该结论）。

本迁移（**只放宽约束 + 加一列，不回填、不改存量行**）：

- ``claim_evidence.claim_id`` ⇒ **可空**
  - ``IS NOT NULL`` ⇒ wiki 结论（语义与 0211/0218 完全一致，**零变化**）；
  - ``IS NULL`` ⇒ 问答结论，由 ``session_id`` + ``execution_id`` + ``step_id``
    定位（结论正文在 ``session_message``）。
  - ⚠️ ``NULL`` **不是「没有结论」**：读侧不得据此丢行。
- ``claim_evidence.session_id`` 新增（VARCHAR(64)，可空）⇒ 问答结论按会话
  归集（与 ``evidence.session_id`` 同口径，便于同一套 ACL 过滤复用）。

唯一约束 ``uq_claim_evidence_pair (claim_id, evidence_id)`` **保持不变**：
PostgreSQL 的 UNIQUE 视 NULL 互异 ⇒ 「同一 (会话, 步骤, 证据) 重复绑定」的
幂等由应用层保证（``bindExecutionEvidence`` 先查后写），不去改唯一约束
（改了会让 wiki 侧的「同一对只绑一次」语义变松）。

⚠️ 存量行**零改动**：``claim_id`` 全部非空 ⇒ 旧读侧（``inner join`` 语义）
逐字不变。

Revision ID: 0220；down_revision: "0219"（ONT-03 的 ``0219_semantic_release_base_release``
先落地）。

Create Date: 2026-12-20
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0220"
down_revision = "0219"
branch_labels = None
depends_on = None

_CLAIM_EVIDENCE = "claim_evidence"


def upgrade() -> None:
    op.add_column(
        _CLAIM_EVIDENCE,
        sa.Column("session_id", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_claim_evidence_session_id",
        _CLAIM_EVIDENCE,
        ["session_id"],
        postgresql_where=sa.text("session_id IS NOT NULL"),
    )
    # 放宽 claim_id 的 NOT NULL（不改 FK 与级联语义）。
    op.alter_column(
        _CLAIM_EVIDENCE,
        "claim_id",
        existing_type=sa.BigInteger(),
        nullable=True,
    )


def downgrade() -> None:
    # 回退前必须先把「问答结论」行清掉（它们的 claim_id 为 NULL，放宽前的
    # NOT NULL 约束无法承载）—— **不静默删数据**，直接报错让人工处置。
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM claim_evidence WHERE claim_id IS NULL
            ) THEN
                RAISE EXCEPTION
                    'claim_evidence 存在 claim_id IS NULL 的问答结论绑定行；'
                    '回退前需人工处置（删除或改挂 wiki 结论），本迁移不静默删数据';
            END IF;
        END $$;
        """
    )
    op.alter_column(
        _CLAIM_EVIDENCE,
        "claim_id",
        existing_type=sa.BigInteger(),
        nullable=False,
    )
    op.drop_index("ix_claim_evidence_session_id", table_name=_CLAIM_EVIDENCE)
    op.drop_column(_CLAIM_EVIDENCE, "session_id")
