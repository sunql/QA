"""0234：业务对象**发布指针**（UI-B03 · V1.3 NAV）。

背景
----
业务对象此前**没有任何发布状态**：``business_object`` 表无状态列，
``semantic_release`` 是**发布级**状态机（作用域 = 域或全局），
其 ``manifest_json.businessObjects`` 收录**全部**对象 ⇒ 「对象是否出现在
ACTIVE manifest 里」既会漏（发布后才建的对象）也会留（已删对象仍在历史
快照里）⇒ **不能**当作发布状态。

本迁移给出**权威指针**：``business_object.published_release_id`` 指向
``semantic_release.id``，**由发布写路径（``SemanticReleaseService.activate``）
写入**，读侧只读指针 + 该 release 的既有状态，**不在读取时推导 manifest
成员关系**。

形态照 ``document_catalog.published_index_run_id``（迁移 0190）先例：
可空 BIGINT + 命名 FK（**RESTRICT**）+ 普通索引。

- **可空** ⇒ 存量行恒 NULL = 「从未发布」（**不回填**：见下）。
- **RESTRICT** ⇒ 已被对象引用的发布行不能被删（删发布会先被 RESTRICT 拦下）。
- **不回填**：存量行恒 NULL = **未知**（不是「基线就是当前 ACTIVE」）。
  与迁移 0219 ``semantic_release.base_release_id`` **同款口径**
  （"消费侧必须把 NULL 读作 unknown，不得默认通过"）。
  不在迁移里按 manifest 成员关系回填，正是因为那正是本包要禁止的推导。
  存量对象会在**下一次发布激活**时被发布写路径写入指针。

⚠️ 本迁移**只加列**，不改任何既有行、不改任何既有发布流程的行为
（写指针的是 ``activate`` 成功路径，见 ``app/services/business_object_publish.py``）。

Revision ID: 0234；down_revision: "0233"
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0234"
down_revision = "0233"
branch_labels = None
depends_on = None

_TABLE = "business_object"
_FK_NAME = "fk_business_object_published_release"
_INDEX_NAME = "ix_business_object_published_release"
# ⚠️ 与 ORM ``app/domain/models.py::BusinessObject.published_release_id`` 的
# comment **逐字一致**（不一致 ⇒ ``alembic check`` 报「New upgrade operations」，
# 见 app/tests/unit/test_semantic_release_check_models.py 的注释漂移教训）。
_COLUMN_COMMENT = "已发布语义发布指针（semantic_release.id；NULL=从未发布）"


def upgrade() -> None:
    op.add_column(
        _TABLE,
        sa.Column(
            "published_release_id",
            sa.BigInteger(),
            nullable=True,
            comment=_COLUMN_COMMENT,
        ),
    )
    op.create_foreign_key(
        _FK_NAME,
        _TABLE,
        "semantic_release",
        ["published_release_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(_INDEX_NAME, _TABLE, ["published_release_id"])


def downgrade() -> None:
    # 先摘索引与 FK，再摘列（顺序与 upgrade 对称）。
    op.drop_index(_INDEX_NAME, table_name=_TABLE)
    op.drop_constraint(_FK_NAME, _TABLE, type_="foreignkey")
    op.drop_column(_TABLE, "published_release_id")
