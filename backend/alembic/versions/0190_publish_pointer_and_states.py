"""发布批次指针 + 状态机六值（批 3b Task 2）：catalog 指针 + index_run CHECK 扩。

- `document_catalog.published_index_run_id`：**当前生效向量批次**指针（nullable，
  BIGINT，FK→`document_index_run.id` **RESTRICT**）。NULL = 尚无已验证批次
  （兼容存量，不回填）。与 `published_version_id` 并存：版本指针管原件/元
  数据投影（0176），批次指针管 v2 检索的权威过滤（命中后按此对账，批 3b
  设计 §检索切换语义）。RESTRICT ⇒ `deleteDocument` 级联序在删 index_run
  前先清本指针（照 `published_version_id` 先清先例；0176 同款形态）。
- `document_index_run.state` CHECK 四值 → **六值**：`VERIFIED`（对账通过可
  发布）与 `RETIRED`（被 newer 批次取代/清理标记，3b 保留最近 2 批）。
  ⚠️ CHECK 字符串与 ORM `app/domain/document_index_models.py` 的
  `INDEX_RUN_STATE_CHECK` **逐字对称**（0188/0189 两处同步已知坑，
  `test_publish_pointer_migration` 钉住）。

downgrade 先摘 FK/新列，再清 3b 新状态行（影子记账可按 run 重建，0189 哨兵
清理同款口径——**不动 0189 的 NULL 哨兵语义**），最后收 CHECK 回四值。

Revision ID: 0190；down_revision: 0189（哨兵溯源批，经 `alembic heads` 核实）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0190"
down_revision = "0189"
branch_labels = None
depends_on = None

# ⚠️ 与 ORM INDEX_RUN_STATE_CHECK 逐字对称（勿改一字）
_STATE_CHECK_SIX = "state IN ('PENDING','WRITING','WRITTEN','VERIFIED','RETIRED','FAILED')"
# downgrade 收回的 0188 原值
_STATE_CHECK_FOUR = "state IN ('PENDING','WRITING','WRITTEN','FAILED')"

_FK_NAME = "fk_document_catalog_published_index_run"
_CHECK_NAME = "ck_document_index_run_state"


def upgrade() -> None:
    # catalog 批次指针（0176 published_version_id 同款形态：add column + 命名 FK）
    op.add_column(
        "document_catalog",
        sa.Column("published_index_run_id", sa.BigInteger, nullable=True),
    )
    op.create_foreign_key(
        _FK_NAME,
        "document_catalog",
        "document_index_run",
        ["published_index_run_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    # CHECK 四值 → 六值：drop/create 对称（约束名不变，0188 形态）
    op.drop_constraint(_CHECK_NAME, "document_index_run", type_="check")
    op.create_check_constraint(_CHECK_NAME, "document_index_run", _STATE_CHECK_SIX)


def downgrade() -> None:
    # 1) 先摘指针：FK 在 catalog 上，残留指针值不阻断 drop constraint，
    #    但必须先摘 FK 再清新状态行（否则指针指着待删 run 会撞 RESTRICT）。
    op.drop_constraint(_FK_NAME, "document_catalog", type_="foreignkey")
    op.drop_column("document_catalog", "published_index_run_id")
    # 2) 3b 新状态行不满足旧四值 CHECK：v2 影子记账可按 run 重建（0189
    #    哨兵清理同款口径）。0189 的 NULL 溯源行**不动**（本 downgrade 到
    #    0189 即停，不越权触发 0189 → 0188 的哨兵清理语义）。
    op.execute("DELETE FROM document_index_run WHERE state IN ('VERIFIED','RETIRED')")
    # 3) 收 CHECK 回四值
    op.drop_constraint(_CHECK_NAME, "document_index_run", type_="check")
    op.create_check_constraint(_CHECK_NAME, "document_index_run", _STATE_CHECK_FOUR)
