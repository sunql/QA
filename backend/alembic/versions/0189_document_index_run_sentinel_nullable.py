"""哨兵溯源（批 3a Task 6）：`document_index_run` 溯源列放宽为可空。

手动向量化 / 同步上传路径（内存解析直切，无 DB blocks / parse_run）也要落
index_run + v2 影子写，但它们没有可挂的 version/parse_run 行：

- 同步上传：不建 `document_version` / `document_parse_run` 行；
- 手动向量化：catalog 可能挂已发布版本（version_id 用真值 FK），但
  parse_run 同样不存在。

派单哨兵口径是 `parse_run_id=0` / `version_id=0`，但 RESTRICT FK 无法指向
不存在的 id=0 行；造哨兵行（catalog 0 → version 0 → parse_run 0）又会向
所有目录列表/计数测试与生产列表注入幽灵文档 ⇒ 本迁移把两列放宽为 NULL：

- **DB 行侧哨兵 = NULL**（`version_id IS NULL` 即哨兵 run，`(version_id,
  run_no)` UNIQUE 对 NULL 天然放行——幂等重跑不撞约束）；
- **v2 记录侧哨兵 = 0**（Milvus INT64 媒介，无 FK —— 派单口径原样落在
  `document_embeddings_v2` 记录里，docstring 契约见
  `document_index_service.runIndexInline`）。

downgrade 先清 NULL 溯源行（影子行可重建，删了不丢真数据）再收回 NOT NULL。
ORM（`app/domain/document_pipeline_models.py`）与迁移双向一致（本仓 schema
drift 已知坑）；FK 仍为 RESTRICT（`test_migration_fks_are_restrict` 不变）。

Revision ID: 0189；down_revision: 0188。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0189"
down_revision = "0188"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "document_index_run", "version_id",
        existing_type=sa.BigInteger(), nullable=True,
    )
    op.alter_column(
        "document_index_run", "parse_run_id",
        existing_type=sa.BigInteger(), nullable=True,
    )


def downgrade() -> None:
    # 哨兵行（NULL 溯源列）不满足 NOT NULL，先清：v2 影子可按 run 重建。
    op.execute(
        "DELETE FROM document_index_run "
        "WHERE version_id IS NULL OR parse_run_id IS NULL"
    )
    op.alter_column(
        "document_index_run", "version_id",
        existing_type=sa.BigInteger(), nullable=False,
    )
    op.alter_column(
        "document_index_run", "parse_run_id",
        existing_type=sa.BigInteger(), nullable=False,
    )
