"""声明式模板配置 + 问题代码（批 2b-iii-b，0185）：两表 + 三版式种子。

- `workbook_template`（声明式模板配置）：一行 = 一种作业指导书版式
  （stamping 冲压 / injection 注塑 / assembly_packaging 装配包装）。
  `template_key` UNIQUE（新车间版式 = 加配置不改代码）；`locate_phrases`
  非空 JSONB（表头词组命中打分）；`column_map`/`step_band_rule` 可空 JSONB
  占位 `{"version": 1}`——**内部结构本批不定死**，2b-iii 后续按真实样本
  迭代（语义由 Task 3 关联层解释）；`figure_pattern` 图号正则
  （默认 `图\d+`）；`enabled` 打分参与开关。
- `workbook_issue`（问题代码）：一行 = 一个解析问题。`issue_code` CHECK
  钉五类（MISSING_FIELD / IMAGE_MISMATCH / PARAM_CONFLICT /
  POSSIBLE_MISSING_PAGE / DUPLICATE_PAGE）；`review_status` CHECK 钉
  OPEN|RESOLVED，默认 OPEN；`detail` 可空 JSONB；`block_id` 可空
  （run 级问题不挂块）。
- **种子**：INSERT 三版式定位词组（V0.2 §4.1-4.3 逐字），insert-if-absent
  （`ON CONFLICT (template_key) DO NOTHING`，与品牌种子同模式）+ INSERT 后
  SELECT 确认恰 3 行（fail-fast）。
- **RESTRICT FK**（批 2a 删除序红线）：`workbook_issue` 挂
  `document_version` / `document_parse_run` / `document_block`（可空，但
  有值时 RESTRICT）。删除序：`workbook_issue` → `document_parse_run` →
  `document_version`。
- ORM（`app/domain/document_pipeline_models.py` 的 `WorkbookTemplate` /
  `WorkbookIssue`）与迁移必须双向一致（本仓 schema drift 已知坑）。

Revision ID: 0185；down_revision: 0184（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0185"
down_revision = "0184"
branch_labels = None
depends_on = None

_ISSUE_CODE_CHECK = (
    "issue_code IN ('MISSING_FIELD','IMAGE_MISMATCH','PARAM_CONFLICT',"
    "'POSSIBLE_MISSING_PAGE','DUPLICATE_PAGE')"
)
_REVIEW_STATUS_CHECK = "review_status IN ('OPEN','RESOLVED')"

#: 三版式种子（V0.2 §4.1-4.3 定位词组逐字）
_SEED_ROWS = (
    ("stamping", "冲压", '["作业顺序","图片说明","控制重点"]'),
    ("injection", "注塑", '["操作步骤","制品常见缺陷"]'),
    (
        "assembly_packaging", "装配包装",
        '["工步内容","工序特性规范","控制方法","反应计划"]',
    ),
)


def upgrade() -> None:
    op.create_table(
        "workbook_template",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("template_key", sa.String(64), nullable=False),
        sa.Column("template_name", sa.String(128), nullable=False),
        sa.Column("locate_phrases", sa.dialects.postgresql.JSONB(), nullable=False),
        sa.Column("column_map", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("step_band_rule", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("figure_pattern", sa.String(64), nullable=True),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column(
            "created_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.Index("uq_workbook_template_key", "template_key", unique=True),
    )

    op.create_table(
        "workbook_issue",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.BigInteger, nullable=False),
        sa.Column("parse_run_id", sa.BigInteger, nullable=False),
        sa.Column("block_id", sa.BigInteger, nullable=True),
        sa.Column("issue_code", sa.String(32), nullable=False),
        sa.Column("detail", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column(
            "review_status", sa.String(16),
            nullable=False, server_default="OPEN",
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
            name="fk_workbook_issue_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_workbook_issue_parse_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["block_id"],
            ["document_block.id"],
            name="fk_workbook_issue_block",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(_ISSUE_CODE_CHECK, name="ck_workbook_issue_code"),
        sa.CheckConstraint(
            _REVIEW_STATUS_CHECK, name="ck_workbook_issue_review_status",
        ),
    )

    # ---- seed 三版式（insert-if-absent：ON CONFLICT DO NOTHING）----
    for templateKey, templateName, locatePhrases in _SEED_ROWS:
        op.execute(
            sa.text(
                "INSERT INTO workbook_template "
                "(template_key, template_name, locate_phrases, "
                " column_map, step_band_rule, figure_pattern, enabled) "
                "VALUES (:key, :name, CAST(:phrases AS jsonb), "
                " '{\"version\": 1}'::jsonb, '{\"version\": 1}'::jsonb, "
                " '图\\d+', TRUE) "
                "ON CONFLICT (template_key) DO NOTHING"
            ).bindparams(
                key=templateKey, name=templateName, phrases=locatePhrases,
            )
        )

    # INSERT 后 SELECT 确认（fail-fast：种子缺/重立即炸迁移）
    seedCount = op.get_bind().execute(
        sa.text("SELECT count(*) FROM workbook_template")
    ).scalar_one()
    if seedCount != 3:
        # 显式异常（而非 assert）：assert 在 python -O 下被跳过，种子缺/重会静默过关。
        raise RuntimeError(
            f"workbook_template 种子必须恰 3 行，实际 {seedCount}"
        )


def downgrade() -> None:
    # 删除序：子先于父（workbook_issue 引用 version/parse_run/block）
    op.drop_table("workbook_issue")
    op.drop_table("workbook_template")
