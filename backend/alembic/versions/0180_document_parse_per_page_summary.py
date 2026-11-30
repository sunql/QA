"""批 2b-i 逐页来源证据（0180）：`document_parse_run.per_page_summary` JSONB。

Task 3 的 ``RoutedParseResult.perPage``（每页 ``sourceMethod``/字符数/耗时）
在 worker 里被产出但无处落地 —— 对决统计无法区分「路由目标」与「引擎实际
调用」。本迁移只加一列（可空 JSONB）承载该证据；**不改任何既有列**。

- 列 ``per_page_summary``：JSONB 可空；值形如
  ``[{"page":1,"sourceMethod":"text_layer","chars":10,"ms":0}, ...]``。
  现状路径（PARSE_ENGINE_URL 空 / 非 PDF）无逐页证据 ⇒ SQL NULL。
- 与 ORM ``app/domain/document_pipeline_models.py`` 的
  ``DocumentParseRun.per_page_summary`` 双向一致（``JSONB(none_as_null=True)``
  —— 可空 JSONB 仓库规则，None 不得落 JSON ``null``）。
- 纯加列，零回填；``downgrade()`` 对称 drop。

Revision ID: 0180；down_revision: "0179"（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0180"
down_revision = "0179"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "document_parse_run",
        sa.Column("per_page_summary", JSONB, nullable=True),
    )


def downgrade() -> None:
    op.drop_column("document_parse_run", "per_page_summary")
