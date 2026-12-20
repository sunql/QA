"""0219：语义发布绑定**基线发布**（ONT-03 · V1.4 T05「批准绑定候选摘要与基线版本」）。

背景（ONT-03.T05 复现的功能缺口）
--------------------------------
激活路径此前**不校验「候选是基于哪一版批准的」**：

1. `discovery_proposal.base_release_id` 记录了提案的基线（审批人看到的基线）；
2. 但该基线**没有随发布行落库** —— `semantic_release` 里没有任何列能回答
   「这份快照是基于哪一版审出来的」；
3. `SemanticReleaseService.activate` 只做「把同作用域旧 ACTIVE 归档 + 新行转 ACTIVE」，
   **不比较当前生效基线**。

⇒ 后果（两个候选引用同一旧基线）：

    V1 ACTIVE ──┬── 提案 P1（base=V1）→ 批准 → 发布 V2（ACTIVE）
                └── 提案 P2（base=V1）→ 批准 → 发布 V3（ACTIVE）

P2 的批准依据是 **V1**，但它切掉了 P1 刚发布的 **V2** ⇒
「旧批准覆盖新基线」。审批人批准的是「相对 V1 的变更」，实际生效的却是
「相对 V2 的切换」——**批准与生效不是同一件事**。

最小修法（不重造发布流程）
--------------------------
本迁移**只加一列**，把「批准时的基线」钉到发布行上：

============  =====================  ==================================
列            类型                   含义
============  =====================  ==================================
base_release_id BIGINT                候选所基于的**基线发布** id（可空）
============  =====================  ==================================

- **可空** ⇒ 手工草稿（`createDraft`，从治理表现场编译）没有「审批基线」，
  恒 NULL；**NULL ≠ 校验通过**，只是「本条发布没有绑定基线」这一事实被如实记录。
- 外键指向 `semantic_release.id`（`ON DELETE RESTRICT`）⇒ 基线发布行不能被删掉
  再让候选失去参照。
- **不回填**：存量行恒 NULL = **未知**（不是「基线就是当前 ACTIVE」）。
  消费侧必须把 NULL 读作 unknown，不得默认通过。

⚠️ 本迁移**不改变任何既有发布流程的行为**（服务层的基线重验在 ONT-03 的
代码提交里落地，且只对**绑定了基线**的行生效）⇒ 存量发布与既有测试不受影响。

Revision ID: 0219；down_revision: "0218"（本批 D04 · P1-03 的 ``0218_evidence_envelope_binding``
先落地）。

Create Date: 2026-12-19
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0219"
down_revision = "0218"
branch_labels = None
depends_on = None

#: 与 ORM 的 ``BigIntPk`` 对齐：PostgreSQL 侧是 BIGINT。
_BIGINT = sa.BigInteger().with_variant(sa.Integer, "sqlite")


def upgrade() -> None:
    op.add_column(
        "semantic_release",
        sa.Column(
            "base_release_id",
            _BIGINT,
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_semantic_release_base_release",
        "semantic_release",
        "semantic_release",
        ["base_release_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_semantic_release_base_release",
        "semantic_release",
        ["base_release_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_semantic_release_base_release", table_name="semantic_release")
    op.drop_constraint(
        "fk_semantic_release_base_release", "semantic_release", type_="foreignkey"
    )
    op.drop_column("semantic_release", "base_release_id")
