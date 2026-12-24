"""0230：V1.5 ONT-08 · AI 辅助本体建模的候选存储。

背景
----
ONT-08（V1.5 C 线 · AI 辅助本体建模）要在**人工审阅**之下产出「本体建模候选」：
对象 / 属性 / 主外键关系 / 术语别名 / 指标文档关联 / 业务说明 / 规则候选。

仓库里**已有的**发现域（``discovery_candidate`` 等）**装不下**这些候选：

1. **类型封闭**：``discovery_candidate.candidate_type`` 的 CHECK 只允许
   ``OBJECT / PROPERTY / RELATION / CLASSIFICATION / METRIC`` ⇒ 装不下
   「术语」「指标文档关联」「业务说明」「规则候选」；
2. **没有溯源四件套**：无「理由 / 冲突 / 相似对象」列 ⇒ 评审看不到"为什么"；
3. **覆盖写语义**：发现域重跑是「先删后插」（一份 run 只有一套候选）⇒ 与
   ONT-08 的「重复提取保留驳回历史」**互斥**；
4. **命名空间**：``discovery_*`` 属发现域，``ontology_*`` 属**正式本体表**
   ⇒ 候选是「待审建议」，混进任一都会造成「AI 建议被当成正式本体」。

三张新表
--------
- ``modeling_run``
  一次建模提取运行：授权范围（表 / 文档 / 版本）、模型与 prompt 版本、
  **token / cost 计量**、耗时、状态。
- ``modeling_candidate``
  一条候选 + **四件套溯源**（``source_refs`` 来源 / ``reason`` 理由 /
  ``conflicts`` 冲突 / ``similar_objects`` 相似对象）。
  ⚠️ ``(scope_key, candidate_type, target_key)`` **唯一** ⇒ 同表同文档
  重复运行**不产生重复候选**（重复提取保留驳回历史）。
- ``modeling_candidate_event``
  候选的**处置流水**（提出 / 标无效 / 接受 / 修改 / 合并 / 驳回 / 作废 /
  重复提取）⇒ **驳回历史可查**。

⚠️ **存量行零改写**：本迁移只**新建**三张表，不动任何既有表 / 行。

⚠️ **迁移号编排**：本迁移 ``down_revision = "0229"`` ⇒ 链为
``0230 → 0229 → 0228 → 0227 → 0226 → …``（**单 head**；0229 是本包开工时
的 head ⇒ 本包新增唯一 head）。

downgrade
---------
删三张新表。
⚠️ **不静默删数据**：``modeling_candidate`` 里的**人工决定**（已接受 / 已驳回
/ 已合并）在 downgrade 时会随表删除 ⇒ **回退前须先导出**
（``select id, candidate_type, target_key, status, decided_by, decided_time
from modeling_candidate``）并人工确认；本包不提供自动回填脚本（生产未启用）。
⇒ **落地为守卫**：``downgrade()`` 先探测表内行数，**非空 ⇒ 直接抛
``RuntimeError``**（响亮失败，不静默删数据）；空表才正常降级。

Revision ID: 0230；down_revision: "0229"

Create Date: 2026-12-24
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0230"
down_revision = "0229"
branch_labels = None
depends_on = None

_JSONB = postgresql.JSONB(astext_type=postgresql.TEXT())

#: downgrade 守卫：这三张表里有行 ⇒ 拒绝降级（不静默删人工决定）。
_GUARDED_TABLES = ("modeling_candidate_event", "modeling_candidate", "modeling_run")


def upgrade() -> None:
    op.create_table(
        "modeling_run",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "scope_key",
            sa.String(length=64),
            nullable=False,
            comment="版本口径键 = 授权范围（表 + 列 + 文档 + 版本）的摘要",
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            comment="运行状态：PENDING/RUNNING/SUCCEEDED/FAILED/VOID",
        ),
        sa.Column(
            "source_ids",
            _JSONB,
            nullable=False,
            comment="参与的数据源 id（发现源）",
        ),
        sa.Column(
            "table_names",
            _JSONB,
            nullable=False,
            comment="实际使用的表名（授权过滤后的子集；无权表不入库）",
        ),
        sa.Column(
            "document_ids",
            _JSONB,
            nullable=False,
            comment="实际使用的文档 id（授权且未过期的）",
        ),
        sa.Column("model_version", sa.String(length=100), nullable=True),
        sa.Column(
            "prompt_version",
            sa.String(length=64),
            nullable=False,
            comment="生成候选所用的 prompt 版本",
        ),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, comment="输入 token"),
        sa.Column("completion_tokens", sa.Integer(), nullable=False, comment="输出 token"),
        sa.Column("cost", sa.Numeric(12, 6), nullable=False, comment="本次调用的成本"),
        sa.Column("elapsed_ms", sa.Integer(), nullable=False, comment="本次提取耗时（毫秒）"),
        sa.Column("error_detail", sa.Text(), nullable=True, comment="失败详情（不含密钥/正文）"),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column(
            "created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"
        ),
        sa.Column(
            "updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','RUNNING','SUCCEEDED','FAILED','VOID')",
            name="ck_modeling_run_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_modeling_run_scope_created",
        "modeling_run",
        ["scope_key", "created_time"],
    )

    op.create_table(
        "modeling_candidate",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "run_id",
            sa.BigInteger(),
            nullable=False,
            comment="最近一次产生/刷新该候选的运行",
        ),
        sa.Column(
            "scope_key",
            sa.String(length=64),
            nullable=False,
            comment="版本口径键（同版判定用）",
        ),
        sa.Column(
            "candidate_type",
            sa.String(length=20),
            nullable=False,
            comment="候选类型：OBJECT/PROPERTY/RELATION/TERM/METRIC_LINK/DESCRIPTION/RULE",
        ),
        sa.Column(
            "target_key",
            sa.String(length=160),
            nullable=False,
            comment="候选目标键（本体统一对象键）",
        ),
        sa.Column("payload", _JSONB, nullable=False, comment="候选内容"),
        sa.Column("reason", sa.Text(), nullable=False, comment="推荐理由"),
        sa.Column(
            "source_refs",
            _JSONB,
            nullable=False,
            comment="来源（表列/文档片段坐标）；为空则不得采纳",
        ),
        sa.Column(
            "conflicts",
            _JSONB,
            nullable=False,
            comment="冲突（与既有本体或授权边界的抵触点）",
        ),
        sa.Column(
            "similar_objects",
            _JSONB,
            nullable=False,
            comment="相似对象（可能重复的既有对象）",
        ),
        sa.Column("confidence", sa.Numeric(4, 3), nullable=True, comment="置信度 0~1"),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            comment="候选状态：PROPOSED/INVALID/ACCEPTED/MODIFIED/MERGED/REJECTED/VOID",
        ),
        sa.Column(
            "invalid_reason", sa.Text(), nullable=True, comment="无效原因（缺来源/字段越界/疑似脚本）"
        ),
        sa.Column("decision_note", sa.Text(), nullable=True, comment="人工处置备注"),
        sa.Column("decided_by", sa.String(length=64), nullable=True),
        sa.Column("decided_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "draft_ref",
            sa.String(length=64),
            nullable=True,
            comment="目标草稿号（INT-02 草稿键）/ 规则 code / 关联候选 id",
        ),
        sa.Column(
            "merged_into",
            sa.String(length=160),
            nullable=True,
            comment="合并去向（MERGED 时指向被并入的目标键）",
        ),
        sa.Column(
            "revision_count",
            sa.Integer(),
            nullable=False,
            comment="同版被重新提取的次数",
        ),
        sa.Column(
            "created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"
        ),
        sa.Column(
            "updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"
        ),
        sa.CheckConstraint(
            "candidate_type IN ('OBJECT','PROPERTY','RELATION','TERM',"
            "'METRIC_LINK','DESCRIPTION','RULE')",
            name="ck_modeling_candidate_type",
        ),
        sa.CheckConstraint(
            "status IN ('PROPOSED','INVALID','ACCEPTED','MODIFIED','MERGED',"
            "'REJECTED','VOID')",
            name="ck_modeling_candidate_status",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["modeling_run.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "scope_key",
            "candidate_type",
            "target_key",
            name="uq_modeling_candidate_scope_type_target",
        ),
    )
    op.create_index(
        "ix_modeling_candidate_run_id", "modeling_candidate", ["run_id"]
    )
    op.create_index(
        "ix_modeling_candidate_scope_status",
        "modeling_candidate",
        ["scope_key", "status"],
    )

    op.create_table(
        "modeling_candidate_event",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "candidate_id",
            sa.BigInteger(),
            nullable=False,
            comment="所属候选",
        ),
        sa.Column(
            "action",
            sa.String(length=20),
            nullable=False,
            comment="处置动作：PROPOSED/INVALID/ACCEPTED/MODIFIED/MERGED/REJECTED/VOID/REEXTRACTED",
        ),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("draft_ref", sa.String(length=64), nullable=True),
        sa.Column(
            "snapshot",
            _JSONB,
            nullable=False,
            comment="处置前的候选快照（前后对照用）",
        ),
        sa.Column(
            "created_time", sa.DateTime(timezone=True), nullable=False, comment="事件时间"
        ),
        sa.CheckConstraint(
            "action IN ('PROPOSED','INVALID','ACCEPTED','MODIFIED','MERGED',"
            "'REJECTED','VOID','REEXTRACTED')",
            name="ck_modeling_candidate_event_action",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"], ["modeling_candidate.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_modeling_candidate_event_candidate_id",
        "modeling_candidate_event",
        ["candidate_id", "id"],
    )


def downgrade() -> None:
    for table in _GUARDED_TABLES:
        count = op.get_bind().execute(
            sa.text(f"SELECT count(*) FROM {table}")  # noqa: S608 - 表名是模块内常量
        ).scalar_one()
        if count:
            raise RuntimeError(
                f"表 {table} 仍有 {count} 行（模型化候选与人工决定）"
                "⇒ 拒绝降级（不静默删数据）；请先导出并人工确认。"
            )
    op.drop_index(
        "ix_modeling_candidate_event_candidate_id",
        table_name="modeling_candidate_event",
    )
    op.drop_table("modeling_candidate_event")
    op.drop_index("ix_modeling_candidate_scope_status", table_name="modeling_candidate")
    op.drop_index("ix_modeling_candidate_run_id", table_name="modeling_candidate")
    op.drop_table("modeling_candidate")
    op.drop_index("ix_modeling_run_scope_created", table_name="modeling_run")
    op.drop_table("modeling_run")
