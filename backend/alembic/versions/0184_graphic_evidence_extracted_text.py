"""`graphic_evidence.extracted_text`（批 2b-iii-a，0184）。

Task 1 裁决：`graphic_evidence` 需要文本落点——绘图提取器解析出的形状文字
（DrawingML `a:t` 片段）与 Task 4 图片 OCR 文本都写这一列。
**不塞 `page_coords`**：那是坐标 JSONB（EMU 原值 + 归一化），不是文本容器。

- 纯增量列：`Text` 可空（纯图片/连线无文本；OCR 失败时也保留 NULL + warning）。
- 零回填、无数据迁移；与 ORM（`app/domain/document_pipeline_models.py` 的
  `GraphicEvidence.extracted_text`）双向一致（本仓 schema drift 已知坑）。

Revision ID: 0184；down_revision: 0183（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0184"
down_revision = "0183"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "graphic_evidence",
        sa.Column("extracted_text", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("graphic_evidence", "extracted_text")
