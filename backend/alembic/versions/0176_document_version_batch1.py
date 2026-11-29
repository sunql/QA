"""文档版本表（批 1，0176）：`document_version` + catalog 发布指针 + 存量回填。

- `document_version`：一行 = 目录的一个业务版本原件。状态机
  PENDING → PUBLISHED → SUPERSEDED；**部分唯一索引**
  `uq_document_version_active_catalog`
  `(catalog_id) WHERE status = 'PENDING'` 保证每 catalog **至多一个待发布
  版本**。PUBLISHED 行**不在**索引谓词内——换版登记时旧 PUBLISHED 与新的
  PENDING 必须并存（检索在 Worker 原子切换前继续命旧版本）；「换版进行中
  不能再换」的去重由活动 **job** 检查承担，不由版本索引承担；
  `uq_document_version_no` 保证 `(catalog_id, version_no)` 唯一。
  ORM（`app/domain/document_pipeline_models.py` 的 `DocumentVersion`）与迁移
  必须双向一致（本仓 schema drift 已知坑）。
- `document_catalog.published_version_id`：发布指针（nullable）。catalog 的
  `version`/`storage_url`/`content_hash` 等旧字段保留为**兼容投影**，由发布路径
  刷新；检索与列表零改动。
- **存量回填**：有原件的目录（`storage_url IS NOT NULL`）回填一行
  `version_no = 1`、`status = 'PUBLISHED'` 的初始版本，并让
  `published_version_id` 指向它；缺原件的目录不回填、指针保持 NULL
  （保留这类目录的检索能力）。
- `downgrade()` 对称：先撤 FK 与指针列，再撤索引与表（回填行随之删除；
  catalog 旧投影字段本就未改动）。

Revision ID: 0176；down_revision: 0175（迁移号串行占号，不留空号）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0176"
down_revision = "0175"
branch_labels = None
depends_on = None

_VERSION_STATE_CHECK = "status IN ('PENDING','PUBLISHED','SUPERSEDED')"
_VERSION_ACTIVE_WHERE = "status = 'PENDING'"


def upgrade() -> None:
    op.create_table(
        "document_version",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("catalog_id", sa.BigInteger, nullable=False),
        sa.Column("version_no", sa.Integer, nullable=False),
        sa.Column("version_label", sa.String(20), nullable=False),
        sa.Column("source_key", sa.String(512), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("mime_type", sa.String(120), nullable=True),
        sa.Column("file_size", sa.BigInteger, nullable=True),
        sa.Column("effective_at", sa.Date, nullable=True),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="PENDING"),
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
            ["catalog_id"],
            ["document_catalog.id"],
            name="fk_document_version_catalog",
        ),
        sa.CheckConstraint(_VERSION_STATE_CHECK, name="ck_document_version_status"),
    )
    op.create_index(
        "uq_document_version_no", "document_version",
        ["catalog_id", "version_no"], unique=True,
    )
    # ⚠️ 部分唯一索引（不是普通唯一索引）：每 catalog 至多一个 **PENDING**
    # 版本。PUBLISHED 不参与谓词 ⇒ 换版期间「旧 PUBLISHED + 新 PENDING」可并存
    # （这是原子发布切换设计的前提）。必须与 ORM
    # `uq_document_version_active_catalog`（postgresql_where 同谓词）一致。
    op.create_index(
        "uq_document_version_active_catalog", "document_version",
        ["catalog_id"], unique=True,
        postgresql_where=sa.text(_VERSION_ACTIVE_WHERE),
    )

    op.add_column(
        "document_catalog",
        sa.Column("published_version_id", sa.BigInteger, nullable=True),
    )
    op.create_foreign_key(
        "fk_document_catalog_published_version",
        "document_catalog",
        "document_version",
        ["published_version_id"],
        ["id"],
    )

    # 存量回填：有原件的目录回填初始发布版本（缺原件行不回填、指针保持 NULL）
    op.execute("""
        INSERT INTO document_version
            (catalog_id, version_no, version_label, source_key, sha256,
             mime_type, file_size, effective_at, status, created_by)
        SELECT id, 1, COALESCE(version, 'v1.0'), storage_url, content_hash,
               mime_type, file_size, effective_date, 'PUBLISHED', 'migration-backfill'
        FROM document_catalog WHERE storage_url IS NOT NULL
    """)
    op.execute("""
        UPDATE document_catalog c
        SET published_version_id = v.id
        FROM document_version v
        WHERE v.catalog_id = c.id AND v.version_no = 1
    """)


def downgrade() -> None:
    op.drop_constraint(
        "fk_document_catalog_published_version",
        "document_catalog",
        type_="foreignkey",
    )
    op.drop_column("document_catalog", "published_version_id")
    op.drop_index("uq_document_version_active_catalog",
                  table_name="document_version")
    op.drop_index("uq_document_version_no", table_name="document_version")
    op.drop_table("document_version")
