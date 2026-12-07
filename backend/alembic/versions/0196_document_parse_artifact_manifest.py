"""批 5b（0196）：`document_parse_run` 解析产物清单指针 + coverage。

- `artifact_key` VARCHAR(512) NULL：清单对象键
  `documents/{catalogId}/{versionId}/{parseRunId}/manifest.json`（精确值）。
- `artifact_hash` VARCHAR(64) NULL：`manifest.json` **存储字节**的 SHA-256
  （小写十六进制）；与 `artifact_key` 同生同灭（CHECK 钉死）。
- `coverage` JSONB NULL：解析覆盖统计（可空 JSONB，ORM 侧 `none_as_null=True`）。
- 三个 CHECK 与 ORM 逐字一致；纯加列 + 加 CHECK，零回填、**不建索引**
  （`artifact_key` 从不作为查询条件，是指针而非检索键）。
- `downgrade()` 先 drop 三个 CHECK 再 drop 三列；对象存储中的产物**不回滚删除**
  （降级只回退 schema，产物可按前缀人工清理）。

Revision ID: 0196；down_revision: "0195"（5a 占 0195；实施时以 `alembic heads` 为准）。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0196"
down_revision = "0195"
branch_labels = None
depends_on = None

_TABLE = "document_parse_run"
_CK_PAIR = "ck_document_parse_run_artifact_pair"
_CK_HASH = "ck_document_parse_run_artifact_hash"
_CK_COVERAGE = "ck_document_parse_run_coverage"
_PAIR_SQL = "(artifact_key IS NULL) = (artifact_hash IS NULL)"
_HASH_SQL = "artifact_hash IS NULL OR artifact_hash ~ '^[0-9a-f]{64}$'"
_COVERAGE_SQL = "coverage IS NULL OR jsonb_typeof(coverage) = 'object'"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("artifact_key", sa.String(512), nullable=True))
    op.add_column(_TABLE, sa.Column("artifact_hash", sa.String(64), nullable=True))
    op.add_column(_TABLE, sa.Column("coverage", JSONB, nullable=True))
    op.create_check_constraint(_CK_PAIR, _TABLE, _PAIR_SQL)
    op.create_check_constraint(_CK_HASH, _TABLE, _HASH_SQL)
    op.create_check_constraint(_CK_COVERAGE, _TABLE, _COVERAGE_SQL)


def downgrade() -> None:
    op.drop_constraint(_CK_COVERAGE, _TABLE, type_="check")
    op.drop_constraint(_CK_HASH, _TABLE, type_="check")
    op.drop_constraint(_CK_PAIR, _TABLE, type_="check")
    op.drop_column(_TABLE, "coverage")
    op.drop_column(_TABLE, "artifact_hash")
    op.drop_column(_TABLE, "artifact_key")
