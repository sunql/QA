"""seed_document_type_dictionary —— 文档类型字典的**可重跑**幂等种子。

为什么需要它（Task 3 修复轮 1 的根因）：迁移 0187 的 12 行种子只在
`alembic upgrade head` 之后存在；集成测试夹具每个用例都会
`TRUNCATE <全库> RESTART IDENTITY CASCADE` ⇒ 迁移种子随之消失 ⇒
「字典 API 应返回 12 项」这类用例会拿到 0 行。

本脚本把同一份种子数据（SSOT 在 `app/domain/dictionary_seed.py`）落成
**运行时可重跑**的幂等写入：
- 迁移 0187 与本脚本 import **同一份常量与同一段 INSERT 语句**
  ⇒ 两处不会漂移；
- 幂等语义：`ON CONFLICT ... DO NOTHING`（insert-if-absent）⇒ 跑一次、
  跑两次、跑一百次结果一样；**不覆盖**既有行（管理员改过的 item_name /
  sort_order / enabled 不会被 seed 改回去）；
- 事后校验用 `raise RuntimeError`（**不用裸 assert** —— `python -O` 会跳过
  assert，种子缺失就会静默过关，这是仓库既有教训）。

校验口径说明：这里**不是**「总行数必须恰 12」——字典项可由管理员在运行时
新增（Task 4 的写面），库里多于 12 行是合法的。校验的是
**12 个预期 item_code 全部在库**（缺一个即炸）。
迁移 0187 用的是「总行数恰 12」——那张表是刚建的，不存在管理员新增项。

用法：
    python -m scripts.seed_document_type_dictionary      # CLI（连真实 PG）
测试 / 应用内：
    await seed_document_type_dictionary(session)         # 复用已有会话
    await seed_document_type_dictionary_with_factory(factory)
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.dictionary_seed import (
    DICTIONARY_ITEM_INSERT_SQL,
    DICTIONARY_TYPE_INSERT_SQL,
    DOCUMENT_TYPE_DICT,
    DOCUMENT_TYPE_DICT_DESCRIPTION,
    DOCUMENT_TYPE_DICT_NAME,
    DOCUMENT_TYPE_ITEMS,
)

logger = logging.getLogger(__name__)


async def seed_document_type_dictionary(session: AsyncSession) -> int:
    """幂等落种文档类型字典，返回**已确保存在**的字典项条数（12）。

    不自己 commit（与 `scripts/seed_agent_tool_configs.py` 同款约定：
    事务边界归调用方）——调用方记得 `await session.commit()`。
    """
    await session.execute(
        text(DICTIONARY_TYPE_INSERT_SQL),
        {
            "dict_type": DOCUMENT_TYPE_DICT,
            "dict_name": DOCUMENT_TYPE_DICT_NAME,
            "description": DOCUMENT_TYPE_DICT_DESCRIPTION,
        },
    )
    for itemCode, itemName, sortOrder in DOCUMENT_TYPE_ITEMS:
        await session.execute(
            text(DICTIONARY_ITEM_INSERT_SQL),
            {
                "dict_type": DOCUMENT_TYPE_DICT,
                "item_code": itemCode,
                "item_name": itemName,
                "sort_order": sortOrder,
            },
        )
    await session.flush()

    existing = set(
        (
            await session.execute(
                text(
                    "SELECT item_code FROM system_dictionary_item "
                    "WHERE dict_type = :dict_type"
                ),
                {"dict_type": DOCUMENT_TYPE_DICT},
            )
        )
        .scalars()
        .all()
    )
    missing = [code for code, _name, _sort in DOCUMENT_TYPE_ITEMS if code not in existing]
    if missing:
        # 显式异常（而非 assert）：assert 在 python -O 下被跳过，
        # 种子缺失就会静默过关，字典 API 会静悄悄少几项类型。
        raise RuntimeError(
            f"文档类型字典种子缺失 {len(missing)} 项：{missing}；"
            f"期望 {len(DOCUMENT_TYPE_ITEMS)} 项全部在库"
        )
    logger.info(
        "seed_document_type_dictionary: %d 项文档类型已就位", len(DOCUMENT_TYPE_ITEMS)
    )
    return len(DOCUMENT_TYPE_ITEMS)


async def seed_document_type_dictionary_with_factory(session_factory: Any) -> int:
    """自开会话的包装（CLI / 需要独立事务时用）。"""
    async with session_factory() as session:
        count = await seed_document_type_dictionary(session)
        await session.commit()
        return count


async def main() -> None:
    """Standalone 入口：连真实 PG 并跑一次 seed（运维 / CI 用）。"""
    from app.infrastructure.database import getSessionFactory

    factory = getSessionFactory()
    count = await seed_document_type_dictionary_with_factory(factory)
    print(f"seed_document_type_dictionary: {count} 项文档类型已就位")


if __name__ == "__main__":
    asyncio.run(main())
