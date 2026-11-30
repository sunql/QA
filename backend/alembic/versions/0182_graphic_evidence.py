"""Excel 作业指导书基础设施（批 2b-iii-a，0182）：`graphic_evidence`。

- `graphic_evidence`：一行 = 一次「媒体放置」（V0.2 FX11：媒体可复用，同一图片
  多处放置分别记录——`media_key`/`media_sha256` 允许跨行重复）。字段按 V0.2 §5
  「绘图及证据」契约：工作表身份、锚点区间、DrawingML 对象 ID/锚点类型、
  页面坐标 JSONB、对象角色、原媒体/预览引用、来源类型、确认状态、媒体完整性。
  `page_coords` 为可空 JSONB；ORM 侧必须 `JSONB(none_as_null=True)`
  （可空 JSONB 落 SQL NULL 的仓库规则）。
- `confirmation_status` CHECK 一次钉住全枚举 `('AUTO','CONFIRMED','REJECTED')`：
  本批只写 `AUTO`，复核状态机归 2b-iii-b——预先钉全枚举，避免届时再开迁移改
  CHECK。
- **RESTRICT FK**（批 2a 删除序红线）：`version_id` → `document_version`、
  `parse_run_id` → `document_parse_run`。**未来删除 document_version 前必须先
  删除本表**（以及 `graphic_relation`），否则 FK 拒绝删除。完整删除序（含既有
  批 2a 两跳）：
  `inspection_item` → `process_step` → `graphic_relation` →
  `graphic_evidence` → `document_block` → `document_parse_run` →
  `document_version`（`deleteDocument` 已按此序级联）。
- **纯新建，零回填**：证据由 Task 2 绘图提取器 + Task 4 落表在本次发布后写入。
- ORM（`app/domain/document_pipeline_models.py` 的 `GraphicEvidence`）与迁移必须
  双向一致（本仓 schema drift 已知坑）。

Revision ID: 0182；down_revision: 0181（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0182"
down_revision = "0181"
branch_labels = None
depends_on = None

_ANCHOR_TYPE_CHECK = "anchor_type IN ('one_cell','two_cell','absolute')"
_SOURCE_TYPE_CHECK = "source_type IN ('native_xlsx','converted_xls','ocr')"
_CONFIRMATION_CHECK = "confirmation_status IN ('AUTO','CONFIRMED','REJECTED')"


def upgrade() -> None:
    op.create_table(
        "graphic_evidence",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("version_id", sa.BigInteger, nullable=False),
        sa.Column("parse_run_id", sa.BigInteger, nullable=False),
        sa.Column("sheet_name", sa.String(128), nullable=False),
        sa.Column("cell_range", sa.String(64), nullable=False),
        sa.Column("object_id", sa.String(64), nullable=False),
        sa.Column("anchor_type", sa.String(16), nullable=False),
        sa.Column("page_coords", JSONB, nullable=True),
        sa.Column("object_role", sa.String(32), nullable=True),
        sa.Column("media_key", sa.String(512), nullable=True),
        sa.Column("preview_key", sa.String(512), nullable=True),
        sa.Column("source_type", sa.String(16), nullable=False),
        sa.Column(
            "confirmation_status", sa.String(16),
            nullable=False, server_default="AUTO",
        ),
        sa.Column("media_sha256", sa.String(64), nullable=True),
        sa.Column("media_size", sa.BigInteger, nullable=True),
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
            name="fk_graphic_evidence_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_graphic_evidence_parse_run",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(_ANCHOR_TYPE_CHECK, name="ck_graphic_evidence_anchor_type"),
        sa.CheckConstraint(_SOURCE_TYPE_CHECK, name="ck_graphic_evidence_source_type"),
        sa.CheckConstraint(_CONFIRMATION_CHECK, name="ck_graphic_evidence_confirmation"),
    )


def downgrade() -> None:
    # 依赖本表的 graphic_relation 由 0183 downgrade 先删除；此处直接 drop（对称）
    op.drop_table("graphic_evidence")
