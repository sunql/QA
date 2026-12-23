"""0228：V1.5 RULE-01 · 版本化决策表 + 试算留痕。

背景
----
RULE-01（V1.5 B 线 · 业务规则与决策表）要补三件仓库里**还没有**的东西：

1. **版本化决策表**：既有 ``feature_rule`` 只有「特征 + 阈值档」，**没有**
   决策表（字段声明 / 条件组合 / 优先级 / 有效期 / 空值语义）、**没有**
   版本历史、**没有**「重复行 / 同级冲突 / 区间重叠」校验。
2. **审批后发布**：规则要有 DRAFT → APPROVED → PUBLISHED → ARCHIVED 的
   生命周期，审批绑定定义摘要（审批后改动 ⇒ 旧批准失效），发布前过冲突闸门。
3. **按版本失效缓存**：发布 / 回退后，进程内与跨实例的规则缓存必须按版本失效，
   保证「版本切换后不同实例结果一致」。

两张表
------
- ``business_rule_set``
  一个决策表的**一个版本**。版本身份 = ``(code, version)``；
  ``definition`` 存字段声明 + 决策行（JSONB）；``digest`` / ``approved_digest``
  分别是定义摘要与**审批绑定摘要**；``effective_from`` / ``effective_to``
  是有效期区间（左闭右开，空终点 = 长期有效）。
- ``business_rule_trial_run``
  试算 / 历史回放的**留痕**（只写本表 ⇒ 试算无业务副作用）。

⚠️ **存量行零改写**：本迁移只**新建**两张表，不动任何既有表 / 行。

⚠️ **迁移号编排（2026-12-23 顺延）**：本迁移原拟 ``0227``，与并行的
CHAT-01 迁移（``0227_answer_feedback.py``）**撞号** ⇒ 顺延为 ``0228``，
``down_revision = "0227"`` ⇒ 链为 ``0228 → 0227 → 0226 → 0225 → …``（单 head）。
（迁移**内容**未变 ⇒ 演练结论不变。）

⚠️ **迁移号顺延（合并前必改）**：本迁移与并行 **CHAT-01** 包
（``0227_answer_feedback.py``，同为 0227/0226）**撞号** ⇒ 两者都合并会产生
**双 head**。主控已定：**CHAT-01 先合**（PR #295）⇒ **本迁移合并前顺延为
``0228``**（``revision = "0228"`` / ``down_revision = "0227"``）。
⇒ 本地按 0227 开发与验证（单 head 才能跑迁移演练）⇒ **交付态为 0228**。
顺延只改编号，**不改迁移内容与可逆性** ⇒ 演练结论不变。
详见 ``Harness/changes/2026-12-23-v15-rule01/summary.md §7``。

downgrade
---------
删两张新表。
⚠️ **不静默删数据**：``business_rule_set`` 里的**已发布规则**在 downgrade 时
会随表删除 ⇒ **回退前须先导出**（``select code, version, status, definition
from business_rule_set``）并人工确认；本包不提供自动回填脚本（生产未启用）。
⇒ **落地为守卫**：``downgrade()`` 先探测表内行数，**非空 ⇒ 直接抛
``RuntimeError``**（响亮失败，不静默删数据）；空表才正常降级。
（与 ``0157`` 的降级守卫同款做法。）

Revision ID: 0228；down_revision: "0227"

Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0228"
down_revision = "0227"
branch_labels = None
depends_on = None

_RULE_SET_TABLE = "business_rule_set"
_TRIAL_TABLE = "business_rule_trial_run"

_JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.create_table(
        _RULE_SET_TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "code",
            sa.String(length=64),
            nullable=False,
            comment="规则集编码（同一 code 的多个 version 是同一张逻辑规则的演进）",
        ),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
            comment="版本号（同一 code 递增；发布身份 = code + version）",
        ),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column(
            "domain",
            sa.String(length=32),
            nullable=False,
            comment="领域（决定可用受控字段目录）",
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'DRAFT'"),
            comment="DRAFT / APPROVED / PUBLISHED / ARCHIVED",
        ),
        sa.Column(
            "definition",
            _JSONB,
            nullable=False,
            comment="决策表定义（字段声明 + 决策行）",
        ),
        sa.Column(
            "digest",
            sa.String(length=64),
            nullable=False,
            comment="定义摘要（canonical JSON 的 sha256）",
        ),
        sa.Column(
            "approved_digest",
            sa.String(length=64),
            nullable=True,
            comment="审批绑定的摘要（发布时复核 ⇒ 审批后改动则旧批准失效）",
        ),
        sa.Column(
            "effective_from",
            sa.Date(),
            nullable=True,
            comment="有效期起点（左闭）",
        ),
        sa.Column(
            "effective_to",
            sa.Date(),
            nullable=True,
            comment="有效期终点（右开）；空 = 长期有效",
        ),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("approved_by", sa.String(length=64), nullable=True),
        sa.Column("published_by", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('DRAFT','APPROVED','PUBLISHED','ARCHIVED')",
            name="ck_business_rule_set_status",
        ),
        sa.CheckConstraint(
            "version > 0",
            name="ck_business_rule_set_version_positive",
        ),
        sa.UniqueConstraint(
            "code", "version", name="uq_business_rule_set_code_version"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_business_rule_set_code_status",
        _RULE_SET_TABLE,
        ["code", "status", "effective_from", "effective_to"],
        unique=False,
    )

    op.create_table(
        _TRIAL_TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("rule_code", sa.String(length=64), nullable=False),
        sa.Column("rule_version", sa.Integer(), nullable=False),
        sa.Column(
            "snapshot_digest",
            sa.String(length=64),
            nullable=False,
            comment="输入快照摘要（同一快照 ⇒ 同一摘要 ⇒ 可复现）",
        ),
        sa.Column("result", _JSONB, nullable=False, comment="试算结果（结论 + 命中解释 + 差异）"),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column(
            "created_time",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "rule_version > 0",
            name="ck_business_rule_trial_run_version_positive",
        ),
        sa.UniqueConstraint("run_id", name="uq_business_rule_trial_run_run_id"),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    _assertNoPublishedRuleWouldBeLost()
    op.drop_table(_TRIAL_TABLE)
    op.drop_index(
        "ix_business_rule_set_code_status", table_name=_RULE_SET_TABLE
    )
    op.drop_table(_RULE_SET_TABLE)


def _assertNoPublishedRuleWouldBeLost() -> None:
    """降级前探测「有规则行会被删掉」⇒ **响亮失败**，不静默删数据。

    ⚠️ ``downgrade`` 会删掉 ``business_rule_set`` / ``business_rule_trial_run``
    两张表 ⇒ 表里的**已发布规则**与**试算留痕**会随之消失。
    ⇒ 这里**不做任何自动修复**（不删行、不改状态、不导出到别处）：删掉已发布
    规则 = 伪造「这条规则从未存在」的历史 ⇒ 必须人工裁决。

    ⇒ 若表内**存在任何规则行**，直接 ``RuntimeError`` ⇒ 操作者必须先自行导出
    （``select code, version, status, definition from business_rule_set``）并
    人工确认后再清空表重跑。
    ⇒ **空表**（本包上线前 / 已按 ``rollback.md`` 导出并清空）⇒ 正常降级。

    与 ``0157_semantic_release_domain_version`` 的降级守卫同款：**响亮失败**
    优于静默删数据。
    """
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT count(*) FROM business_rule_set")
    ).fetchall()
    ruleCount = int(rows[0][0]) if rows else 0
    if ruleCount == 0:
        return
    raise RuntimeError(
        "business_rule_set 存在 "
        f"{ruleCount} 行规则（含可能已发布的版本），downgrade 会连表删除 ⇒ "
        "已中止。请先导出（select code, version, status, definition, digest, "
        "effective_from, effective_to from business_rule_set）并人工确认后清空表，"
        "再重跑 downgrade。"
    )
