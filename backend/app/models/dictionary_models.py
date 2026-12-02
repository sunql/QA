"""通用字典配置表（2026-12-02，迁移 0187）。

- `system_dictionary`：字典**类型**（dict_type 如 'DOCUMENT_TYPE'）。本期只有
  文档类型有数据，后续可加别的字典。
- `system_dictionary_item`：字典**项**（一个 dict_type 下的可选取值）。
  文档类型（12 种）的运行时 SSOT —— 前端下拉与后端写入校验都查这里。

为什么不用 CHECK 钉死取值：`system_dictionary_item` 可运行时增删，
若在 `document_catalog.document_type` 上加 CHECK，字典新增的类型就写不进数据
⇒ 写入合法性由**应用层查字典**保证（`services/dictionary_service.py`）。

约束名与迁移 0187 **逐字一致**（本仓 schema drift 已知坑：ORM 侧名字对不上
⇒ drift 报 extra_index / autogenerate 提议 DROP）：
- `uq_system_dictionary_type`（dict_type 唯一）
- `uq_dictionary_item_code`（dict_type + item_code 唯一）
- `ix_dictionary_item_type_enabled`（dict_type + enabled 索引）

本模块被 `app/domain/models.py` re-export —— Schema drift 校验与
alembic autogenerate 都靠 `Base.metadata` 看见这些表，漏 import ⇒ 被误报成
`extra_table`（drift）或被 autogenerate 提议 DROP。

种子**数据**不在本模块：12 项文档类型与两段 INSERT 语句在
`app/domain/dictionary_seed.py`（SSOT），迁移 0187 与
`scripts/seed_document_type_dictionary.py` 都从那里取 ⇒ 不会漂移。
本模块只 re-export `DOCUMENT_TYPE_DICT` 便于调用方一处 import。
"""

from __future__ import annotations

from sqlalchemy import Boolean, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.dictionary_seed import DOCUMENT_TYPE_DICT
from app.domain.models import Base, BigIntPk, TimestampMixin

__all__ = [
    "DOCUMENT_TYPE_DICT",
    "SystemDictionary",
    "SystemDictionaryItem",
]


class SystemDictionary(Base, TimestampMixin):
    """字典类型表：一行 = 一种字典（如「文档类型」）。"""

    __tablename__ = "system_dictionary"

    __table_args__ = (
        UniqueConstraint("dict_type", name="uq_system_dictionary_type"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    dict_type: Mapped[str] = mapped_column(String(64), nullable=False)
    dict_name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<SystemDictionary dict_type={self.dict_type!r}>"


class SystemDictionaryItem(Base, TimestampMixin):
    """字典项表：一行 = 一个可选取值。"""

    __tablename__ = "system_dictionary_item"

    __table_args__ = (
        UniqueConstraint("dict_type", "item_code", name="uq_dictionary_item_code"),
        Index("ix_dictionary_item_type_enabled", "dict_type", "enabled"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    dict_type: Mapped[str] = mapped_column(String(64), nullable=False)
    item_code: Mapped[str] = mapped_column(String(64), nullable=False)
    item_name: Mapped[str] = mapped_column(String(128), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    remark: Mapped[str | None] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<SystemDictionaryItem {self.dict_type}/{self.item_code}>"
