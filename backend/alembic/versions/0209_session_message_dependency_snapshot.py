"""0209：会话消息依赖快照列（P1-03.T01 统一证据链 · 最小契约）。

背景（任务书 §3.1 依赖字段 + 评审 J03）：历史回放目前只能判断「资产当前是否仍
被授权」，无法判断「这条历史结果是否是在**更宽**的行列/脱敏策略下算出来的」
（J03：表访问仍在、采购员范围缩小 ⇒ 旧汇总值不得继续展示）。判据是**执行时**
把权限判定指纹随消息落库，回放时与当前指纹比对。

设计（最小契约 v1，见 ``Harness/changes/2026-12-14-p103-t01-dependency-contract/``）：

- ``session_message`` 加 **3 个可空列**（不新增表；与 P0-09 评估结论
  「复用现有行、不并行建表」一致）：
  - ``policy_fingerprint``：执行时 ``PermissionDecision.policyVersion``
    （SHA-256[:16]，覆盖 数据源+资产集合+行/列/脱敏策略）；
  - ``policy_version``：执行时 ``permission_policy_version`` 单调计数（P0-07）；
  - ``policy_assets``：执行时引用的规范资产键列表（JSONB，诊断/审计用）。
- **可空 = 未知语义**：存量行 / 无身份路径（stub、system 域命令、闲聊）恒 NULL
  ⇒ 消费侧按「无法判定」处理（本批不改其放行行为，只落契约——见 summary「未做」）。

写入路径：执行层守卫（``data_access_guard``，asset 模式判定通过处）把判定快照
放进 ContextVar；对话落库点（``chat_context._storeSessionMessages``）读取并
随 assistant 行落库。只覆盖 chat 渠道的数据查询回答（doc_qa/wiki_qa 的
document_versions 维度属 P1-03.T05，本批不含）。

纯加列、无回填 ⇒ downgrade = 删列。

Revision ID: 0209；down_revision: "0208"。

Create Date: 2026-12-14
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0209"
down_revision = "0208"
branch_labels = None
depends_on = None

_TABLE = "session_message"


def upgrade() -> None:
    op.add_column(
        _TABLE,
        sa.Column("policy_fingerprint", sa.String(length=64), nullable=True),
    )
    op.add_column(
        _TABLE,
        sa.Column("policy_version", sa.BigInteger(), nullable=True),
    )
    # JSONB（PG）：资产键规范串列表；SQLite 测试无 JSONB ⇒ 用 JSON 变体。
    op.add_column(
        _TABLE,
        sa.Column(
            "policy_assets",
            sa.JSON().with_variant(
                sa.dialects.postgresql.JSONB(), "postgresql"
            ),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column(_TABLE, "policy_assets")
    op.drop_column(_TABLE, "policy_version")
    op.drop_column(_TABLE, "policy_fingerprint")
