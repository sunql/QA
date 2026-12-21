"""0225：V1.4 ONT-04 · 关联有效期窗口（`document_entity_relation` 增两列）。

背景
----
ONT-04 登记的真实阻塞第 3 条：「P1-05 关系有效期 schema 缺口」——
``document_entity_relation`` 只有生效行、没有有效期列 ⇒「这条关联还算不算
生效」只能靠文档状态 / 生效日**间接**推导，无法按**关联自身**的有效期裁决。

本迁移（**只加列，不改既有行**）
--------------------------------
- ``valid_from``（TIMESTAMPTZ，**可空**）：关联生效起点；
- ``valid_to``（TIMESTAMPTZ，**可空**）：关联失效终点。

⚠️ **存量行零改写**：两列皆空 ⇒ 语义 = 「无期限约束」= **恒有效**
⇒ 与本迁移之前的读侧行为**逐条一致**（不 UPDATE、不回填、不猜起点）。

⚠️ **窗口语义**（唯一定义在
``app/services/knowledge/relation_validity.py``）：

- ``valid_from IS NULL`` ⇒ 立即生效（无起点）；
- ``valid_to IS NULL`` ⇒ 长期有效（无终点）；
- 两者皆空 ⇒ 恒有效；
- ``valid_to < now()`` ⇒ 已过期；
- ``valid_from > now()`` ⇒ 尚未生效。

⚠️ **CHECK 约束**：``ck_doc_rel_valid_range``（窗口自洽：起点不晚于终点）。
两列皆空 ⇒ 恒真 ⇒ 存量行不受影响。

⚠️ **迁移号编排（0224 归 #272）**
------------------------------
``0224`` 由**缺口线 2（PR #272，``0224_term_dictionary_review.py``）占用**
⇒ 本包让号到 **0225**，``down_revision = "0224"`` ⇒ 合并后链为
**0225 → 0224（#272）→ 0223（接线线 #271）→ 0222（P1-08）→ 0221（ONT-05）**
（单 head 连续）。

⚠️ **⚠️ 编排顺序（不是缺陷）**：本分支的基线上**没有 0224**（#272 尚未合入
main）⇒ 本地 `alembic upgrade head` 会因 ``down_revision="0224"`` 找不到
父节点而**断链**（``KeyError: '0224'``）。这是**迁移号编排顺序**问题，
**不是**本迁移的缺陷 ⇒ **不要**为了本地能跑而伪造一个 0224。

⇒ **复跑条件**：**#272 先合入 main** ⇒ 本分支 rebase 到含 0224 的 main
⇒ 再跑全套（此时 `alembic heads` 应为 **0225 (head)** 单 head，
`alembic upgrade head` / `downgrade 0224` / `upgrade head` 实跑通过）。

⚠️ **编号变更史（真实）**：本迁移最初写在 ``0225``（``down_revision="0222"``），
因接线消费线 **0223**（PR #271）先行合入 main（head ``b0f71b71``）而改号为
``0224``；随后缺口线 2（PR #272）开 PR 并占用 ``0224`` ⇒ 再次让号到
**0225**（``down_revision="0224"``）。**未伪造过任何迁移**。

downgrade
---------
逆序：删 CHECK ⇒ 删两列。**可逆**；但**已写入新列的窗口数据会随之丢失**
（关联退回「无期限约束」= 本迁移之前的语义）⇒ 回滚前须确认无窗口数据依赖。

Revision ID: 0225；down_revision: "0224"

Create Date: 2026-12-21
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0225"
down_revision = "0224"
branch_labels = None
depends_on = None

_TABLE = "document_entity_relation"
_CHECK_NAME = "ck_doc_rel_valid_range"


def upgrade() -> None:
    op.add_column(
        _TABLE,
        sa.Column(
            "valid_from",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="关联有效期起点（NULL = 立即生效 / 无起点）",
        ),
    )
    op.add_column(
        _TABLE,
        sa.Column(
            "valid_to",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="关联有效期终点（NULL = 长期有效 / 无终点）",
        ),
    )
    op.create_check_constraint(
        _CHECK_NAME,
        _TABLE,
        "valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from",
    )


def downgrade() -> None:
    op.drop_constraint(_CHECK_NAME, _TABLE, type_="check")
    op.drop_column(_TABLE, "valid_to")
    op.drop_column(_TABLE, "valid_from")
