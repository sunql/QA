"""批 2b-i PDF 引擎对决（0179）：块样板标记/表格结构 + run 引擎维度。

- `document_block.is_boilerplate`：B3 页眉/页脚重复样板标记（Boolean 非 NULL，
  server_default false）。规则：跨页重复率 >60% 且位于页首/尾 10% 且 <80 字符
  ⇒ true；**不删除**该块，切分时排除。
- `document_block.table_data`：B2 表格结构化数据（JSONB 可空：行列/表头/单元格）。
  表格同时产出 `table_row` 行级化文本块，供向量检索；本列供展示/证据渲染。
- `document_parse_run.engine`：解析引擎维度（String(32) 可空；NULL = 旧路径未走
  sidecar）。对决基准与发布路由据此记录胜者。
- `ck_document_block_type` 由 `IN ('text')` 扩为 `IN ('text','table','table_row')`：
  **drop 同名旧 CHECK + 重建**（不叠加第二个约束），与 ORM
  `app/domain/document_pipeline_models.py` 的 `DocumentBlock` 双向一致
  （本仓 schema drift 已知坑）。
- 纯加列 + CHECK 同名重建，**零回填**；`downgrade()` 对称：恢复旧 CHECK 并
  drop 三列。注意：降级后若已存在 table/table_row 块，旧 CHECK 重建会失败
  （新列语义无法在旧 schema 中表达；降级前须先清理这类解析产物）。

Revision ID: 0179；down_revision: "0178"（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0179"
down_revision = "0178"
branch_labels = None
depends_on = None

_BLOCK_TYPE_CHECK_OLD = "block_type IN ('text')"
_BLOCK_TYPE_CHECK_NEW = "block_type IN ('text','table','table_row')"
_CHECK_NAME = "ck_document_block_type"


def upgrade() -> None:
    op.add_column(
        "document_block",
        sa.Column(
            "is_boilerplate",
            sa.Boolean,
            nullable=False,
            server_default=sa.text("false"),
            comment="B3 页眉/页脚重复样板（不删除，切分排除）",
        ),
    )
    op.add_column(
        "document_block",
        sa.Column("table_data", JSONB, nullable=True),
    )
    op.add_column(
        "document_parse_run",
        sa.Column("engine", sa.String(32), nullable=True),
    )
    # 同名重建：先 drop 旧 CHECK，再建扩展枚举（避免两个约束并存）
    op.drop_constraint(_CHECK_NAME, "document_block", type_="check")
    op.create_check_constraint(_CHECK_NAME, "document_block", _BLOCK_TYPE_CHECK_NEW)


def downgrade() -> None:
    # 对称：恢复旧 CHECK，再 drop 三列（drop 列与 CONSTRAINT 顺序无关）
    op.drop_constraint(_CHECK_NAME, "document_block", type_="check")
    op.create_check_constraint(_CHECK_NAME, "document_block", _BLOCK_TYPE_CHECK_OLD)
    op.drop_column("document_parse_run", "engine")
    op.drop_column("document_block", "table_data")
    op.drop_column("document_block", "is_boilerplate")
