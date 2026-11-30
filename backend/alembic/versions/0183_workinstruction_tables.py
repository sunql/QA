"""Excel 作业指导书基础设施（批 2b-iii-a，0183）：三张业务契约表。

- `graphic_relation`（图文关系，多对多）：步骤块 ↔ 绘图证据。同一图号/同一媒体
  哈希可多行存在（V0.2：重复图号或媒体哈希均可存在）。`review_status` CHECK
  钉全枚举 `('CANDIDATE','CONFIRMED','REJECTED')`，默认 `CANDIDATE`（候选不参与
  问答）。
- `process_step`（工序及工步）：V0.2 §5「保留原始值及任何规范化值」——每类语义
  字段成对落列（`*_raw` 原文 + 无后缀规范化值）。`step_block_id` 指向步骤原文块，
  工序级记录可为 NULL。
- `inspection_item`（检验项）：父工步 → `process_step`，其余为检验项目/特性符号/
  方法/样本量/频次/责任角色/反应计划/记录要求。
- **纯新建，零回填**：三表由 2b-iii-b（模板关联/图文关联/复核）填充，本批只建
  结构。
- **RESTRICT FK**（批 2a 删除序红线）：三表均挂 `document_version` /
  `document_parse_run`；`graphic_relation.step_block_id` → `document_block`、
  `graphic_relation.evidence_id` → `graphic_evidence`、
  `inspection_item.process_step_id` → `process_step`。**未来删除
  document_version 前必须先删除四张新表**。完整删除序（含既有批 2a 两跳）：
  `inspection_item` → `process_step` → `graphic_relation` →
  `graphic_evidence` → `document_block` → `document_parse_run` →
  `document_version`（本迁移的 downgrade 先删 `inspection_item`，再删
  `process_step`/`graphic_relation`；`graphic_evidence` 由 0182 downgrade
  删除；block/run 由既有删除路径处理）。
- ORM（`app/domain/document_pipeline_models.py` 的 `GraphicRelation` /
  `ProcessStep` / `InspectionItem`）与迁移必须双向一致（本仓 schema drift 已知坑）。

Revision ID: 0183；down_revision: 0182（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0183"
down_revision = "0182"
branch_labels = None
depends_on = None

_REVIEW_STATUS_CHECK = "review_status IN ('CANDIDATE','CONFIRMED','REJECTED')"


def upgrade() -> None:
    op.create_table(
        "graphic_relation",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.BigInteger, nullable=False),
        sa.Column("parse_run_id", sa.BigInteger, nullable=False),
        sa.Column("step_block_id", sa.BigInteger, nullable=False),
        sa.Column("figure_no", sa.String(32), nullable=True),
        sa.Column("evidence_id", sa.BigInteger, nullable=False),
        sa.Column("role", sa.String(32), nullable=True),
        sa.Column("match_basis", sa.String(128), nullable=True),
        sa.Column(
            "review_status", sa.String(16),
            nullable=False, server_default="CANDIDATE",
        ),
        sa.Column(
            "created_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_graphic_relation_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_graphic_relation_parse_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["step_block_id"],
            ["document_block.id"],
            name="fk_graphic_relation_step_block",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["graphic_evidence.id"],
            name="fk_graphic_relation_evidence",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(_REVIEW_STATUS_CHECK, name="ck_graphic_relation_review_status"),
    )

    op.create_table(
        "process_step",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.BigInteger, nullable=False),
        sa.Column("parse_run_id", sa.BigInteger, nullable=False),
        sa.Column("step_block_id", sa.BigInteger, nullable=True),
        sa.Column("process_name", sa.String(128), nullable=False),
        sa.Column("process_name_raw", sa.String(256), nullable=True),
        sa.Column("prev_process", sa.String(128), nullable=True),
        sa.Column("prev_process_raw", sa.String(256), nullable=True),
        sa.Column("next_process", sa.String(128), nullable=True),
        sa.Column("next_process_raw", sa.String(256), nullable=True),
        sa.Column("step_text", sa.Text, nullable=True),
        sa.Column("step_text_normalized", sa.Text, nullable=True),
        sa.Column("equipment", sa.String(256), nullable=True),
        sa.Column("equipment_raw", sa.String(256), nullable=True),
        sa.Column("material", sa.String(512), nullable=True),
        sa.Column("material_raw", sa.String(512), nullable=True),
        sa.Column("parameter", sa.String(512), nullable=True),
        sa.Column("parameter_raw", sa.String(512), nullable=True),
        sa.Column("control_point", sa.String(512), nullable=True),
        sa.Column("control_point_raw", sa.String(512), nullable=True),
        sa.Column("warning", sa.String(512), nullable=True),
        sa.Column("warning_raw", sa.String(512), nullable=True),
        sa.Column(
            "created_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_process_step_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_process_step_parse_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["step_block_id"],
            ["document_block.id"],
            name="fk_process_step_block",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "inspection_item",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.BigInteger, nullable=False),
        sa.Column("parse_run_id", sa.BigInteger, nullable=False),
        sa.Column("process_step_id", sa.BigInteger, nullable=False),
        sa.Column("item_name", sa.String(256), nullable=False),
        sa.Column("characteristic_symbol", sa.String(32), nullable=True),
        sa.Column("method", sa.String(256), nullable=True),
        sa.Column("sample_size", sa.String(64), nullable=True),
        sa.Column("frequency", sa.String(64), nullable=True),
        sa.Column("responsible_role", sa.String(64), nullable=True),
        sa.Column("reaction_plan", sa.String(512), nullable=True),
        sa.Column("record_requirement", sa.String(512), nullable=True),
        sa.Column(
            "created_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_inspection_item_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_inspection_item_parse_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["process_step_id"],
            ["process_step.id"],
            name="fk_inspection_item_process_step",
            ondelete="RESTRICT",
        ),
    )


def downgrade() -> None:
    # 删除序：子先于父（inspection_item → process_step；graphic_relation 引用
    # graphic_evidence，须先于 0182 的 downgrade 删除）
    op.drop_table("inspection_item")
    op.drop_table("process_step")
    op.drop_table("graphic_relation")
