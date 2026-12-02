"""通用字典配置两表 + 12 项文档类型种子（0187）。

- `system_dictionary`（字典类型）：一行 = 一种字典（本期只有「文档类型」）。
  `dict_type` UNIQUE（`uq_system_dictionary_type`）。
- `system_dictionary_item`（字典项）：一行 = 一个可选取值。`(dict_type,
  item_code)` UNIQUE（`uq_dictionary_item_code`）+ `(dict_type, enabled)`
  索引（`ix_dictionary_item_type_enabled`）。
- **种子**：12 项文档类型（与 `frontend/src/types/document.ts` 的
  `DOCUMENT_TYPE_OPTIONS` 逐字一致），insert-if-absent
  （`ON CONFLICT ... DO NOTHING`，与品牌/模板种子同模式）+ INSERT 后
  SELECT 确认恰 12 行（fail-fast，用 `RuntimeError` 而非 `assert` ——
  `python -O` 会跳过 assert）。

**种子数据不在本文件里**：12 项常量与两段 INSERT 语句都来自
`app/domain/dictionary_seed.py`（SSOT），与可重跑的
`scripts/seed_document_type_dictionary.py` 共用同一份 ⇒ 迁移种子与运行时
种子不会漂移（集成夹具每用例 TRUNCATE 全库，迁移种子会消失，故必须有
一个能重跑的脚本版本）。

为什么不在 `document_catalog.document_type` 上加 CHECK：字典项可运行时增删，
CHECK 钉死后新字典项写不进业务数据 ⇒ 写入合法性由应用层查字典保证。

ORM（`app/models/dictionary_models.py` 的 `SystemDictionary` /
`SystemDictionaryItem`）与本迁移必须双向一致（约束名逐字对齐，本仓 schema
drift 已知坑）。

Revision ID: 0187；down_revision: 0186。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op
from app.domain.dictionary_seed import (
    DICTIONARY_ITEM_INSERT_SQL,
    DICTIONARY_TYPE_INSERT_SQL,
    DOCUMENT_TYPE_DICT,
    DOCUMENT_TYPE_DICT_DESCRIPTION,
    DOCUMENT_TYPE_DICT_NAME,
    DOCUMENT_TYPE_ITEMS,
)

revision = "0187"
down_revision = "0186"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "system_dictionary",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("dict_type", sa.String(64), nullable=False),
        sa.Column("dict_name", sa.String(128), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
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
        sa.UniqueConstraint("dict_type", name="uq_system_dictionary_type"),
    )
    op.create_table(
        "system_dictionary_item",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("dict_type", sa.String(64), nullable=False),
        sa.Column("item_code", sa.String(64), nullable=False),
        sa.Column("item_name", sa.String(128), nullable=False),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("remark", sa.Text, nullable=True),
        sa.Column(
            "created_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_time", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dict_type", "item_code", name="uq_dictionary_item_code"),
        sa.Index("ix_dictionary_item_type_enabled", "dict_type", "enabled"),
    )

    op.execute(
        sa.text(DICTIONARY_TYPE_INSERT_SQL).bindparams(
            dict_type=DOCUMENT_TYPE_DICT,
            dict_name=DOCUMENT_TYPE_DICT_NAME,
            description=DOCUMENT_TYPE_DICT_DESCRIPTION,
        )
    )
    for itemCode, itemName, sortOrder in DOCUMENT_TYPE_ITEMS:
        op.execute(
            sa.text(DICTIONARY_ITEM_INSERT_SQL).bindparams(
                dict_type=DOCUMENT_TYPE_DICT,
                item_code=itemCode,
                item_name=itemName,
                sort_order=sortOrder,
            )
        )

    # INSERT 后 SELECT 确认（fail-fast，不用裸 assert —— python -O 会跳过）
    # 口径：这张表是刚建的，不可能有管理员新增项 ⇒ 总行数必须恰 12。
    count = op.get_bind().execute(
        sa.text(
            "SELECT count(*) FROM system_dictionary_item "
            "WHERE dict_type = :dict_type"
        ).bindparams(dict_type=DOCUMENT_TYPE_DICT)
    ).scalar_one()
    if count != len(DOCUMENT_TYPE_ITEMS):
        raise RuntimeError(
            f"system_dictionary_item 文档类型种子必须恰 {len(DOCUMENT_TYPE_ITEMS)} 行，"
            f"实际 {count}"
        )


def downgrade() -> None:
    op.drop_table("system_dictionary_item")
    op.drop_table("system_dictionary")
