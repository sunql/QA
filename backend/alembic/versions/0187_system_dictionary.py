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

revision = "0187"
down_revision = "0186"
branch_labels = None
depends_on = None

#: 12 项文档类型种子（与 frontend/src/types/document.ts 逐字一致）
_SEED_ITEMS = (
    ("CONTRACT", "合同", 10),
    ("8D_REPORT", "8D 报告", 20),
    ("AUDIT_REPORT", "审计报告", 30),
    ("SPEC", "规格书", 40),
    ("SOP", "SOP", 50),
    ("QUALITY_AGREEMENT", "质量协议", 60),
    ("INSPECTION_SPEC", "检验规范", 70),
    ("REMEDIATION_REPORT", "整改报告", 80),
    ("PURCHASE_SPEC", "采购规格", 90),
    ("MEETING_MINUTES", "会议纪要", 100),
    ("SAFETY_SHEET", "安全数据表", 110),
    ("OTHER", "其他", 120),
)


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
        sa.text(
            "INSERT INTO system_dictionary (dict_type, dict_name, description, enabled) "
            "VALUES ('DOCUMENT_TYPE', '文档类型', "
            "'作业指导书/合同/报告等文档的运行时类型字典（12 种）', TRUE) "
            "ON CONFLICT (dict_type) DO NOTHING"
        )
    )
    for code, name, sortOrder in _SEED_ITEMS:
        op.execute(
            sa.text(
                "INSERT INTO system_dictionary_item "
                "(dict_type, item_code, item_name, sort_order, enabled) "
                "VALUES ('DOCUMENT_TYPE', :code, :name, :sort, TRUE) "
                "ON CONFLICT (dict_type, item_code) DO NOTHING"
            ).bindparams(code=code, name=name, sort=sortOrder)
        )

    # INSERT 后 SELECT 确认（fail-fast，不用裸 assert —— python -O 会跳过）
    count = op.get_bind().execute(
        sa.text("SELECT count(*) FROM system_dictionary_item WHERE dict_type='DOCUMENT_TYPE'")
    ).scalar_one()
    if count != len(_SEED_ITEMS):
        raise RuntimeError(
            f"system_dictionary_item 文档类型种子必须恰 {len(_SEED_ITEMS)} 行，实际 {count}"
        )


def downgrade() -> None:
    op.drop_table("system_dictionary_item")
    op.drop_table("system_dictionary")
