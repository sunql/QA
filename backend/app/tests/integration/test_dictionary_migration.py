"""字典两表 + 12 项文档类型种子（迁移 0187）。

**为什么真的要跑 alembic**（与 `test_workbook_migration.py` 同款理由）：
本测试问的是「迁移 DDL + 种子跑完后库里有什么」，抄一遍 SQL 证明不了
迁移本身正确。

**为什么每个用例都要 round-trip**：集成夹具 `client` 每个用例都
TRUNCATE 全库（`_pg_support._truncateAll`），迁移种下的 12 行会被清掉 ⇒
「迁移种子」这件事在每个用例开始时都得**重新落一次**。做法是
`downgrade 0186 → upgrade head`（顺带覆盖降级路径），并在 `finally` 里
保证复原到 head。

**写库闸**：`alembic/env.py` **只读 `DATABASE_URL`**（`TEST_DATABASE_URL`
被静默忽略），传错就会打到 prod。故 shell 出去之前强制校验库名以
`qa_metadata_test` 开头，不匹配直接失败、不执行任何 DDL。

**两条种子路径都要测**（修复轮 1）：
1. **迁移路径**：round-trip 出来的 12 行 —— 证明「迁移后必有 12 行」；
2. **脚本路径**（`scripts/seed_document_type_dictionary.py`）：可重跑的幂等种子
   —— 集成夹具每用例 TRUNCATE 全库，迁移种子随之消失，字典 API 用例
   （Task 4）靠这条路径拿到 12 行。两条路径共用同一份 SSOT 常量
   （`app/domain/dictionary_seed.py`）⇒ 不会漂移。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.dictionary_seed import DOCUMENT_TYPE_ITEMS
from app.models.dictionary_models import (
    DOCUMENT_TYPE_DICT,
    SystemDictionary,
    SystemDictionaryItem,
)
from app.tests._pg_support import resolveTestDatabaseUrl

pytestmark = pytest.mark.integration

_BACKEND_ROOT = Path(__file__).resolve().parents[3]  # backend/
_REQUIRED_DB_PREFIX = "qa_metadata_test"
_ALEMBIC_TIMEOUT_SEC = 120
_PREV_REVISION = "0186"

#: 12 项文档类型种子（与 frontend/src/types/document.ts 逐字一致）
_EXPECTED_CODES = {
    "CONTRACT", "8D_REPORT", "AUDIT_REPORT", "SPEC", "SOP",
    "QUALITY_AGREEMENT", "INSPECTION_SPEC", "REMEDIATION_REPORT",
    "PURCHASE_SPEC", "MEETING_MINUTES", "SAFETY_SHEET", "OTHER",
}
_EXPECTED_NAMES = {
    "CONTRACT": "合同", "8D_REPORT": "8D 报告", "AUDIT_REPORT": "审计报告",
    "SPEC": "规格书", "SOP": "SOP", "QUALITY_AGREEMENT": "质量协议",
    "INSPECTION_SPEC": "检验规范", "REMEDIATION_REPORT": "整改报告",
    "PURCHASE_SPEC": "采购规格", "MEETING_MINUTES": "会议纪要",
    "SAFETY_SHEET": "安全数据表", "OTHER": "其他",
}
#: 期望的 sort_order（与迁移种子逐字一致）
_EXPECTED_SORT_ORDERS = {
    "CONTRACT": 10, "8D_REPORT": 20, "AUDIT_REPORT": 30,
    "SPEC": 40, "SOP": 50, "QUALITY_AGREEMENT": 60,
    "INSPECTION_SPEC": 70, "REMEDIATION_REPORT": 80,
    "PURCHASE_SPEC": 90, "MEETING_MINUTES": 100,
    "SAFETY_SHEET": 110, "OTHER": 120,
}

#: 约束 / 索引名（ORM 与迁移必须逐字一致 —— 本仓 schema drift 已知坑）
_EXPECTED_CONSTRAINTS = ("uq_dictionary_item_code", "uq_system_dictionary_type")
_EXPECTED_INDEX = "ix_dictionary_item_type_enabled"


def _assertTestDb(url: str) -> None:
    """写库闸：只认测试库（名以 qa_metadata_test 开头），否则 raise。"""
    match = re.search(r"/([^/?]+)(?:\?|$)", url)
    dbName = match.group(1) if match else ""
    if not dbName.startswith(_REQUIRED_DB_PREFIX):
        raise RuntimeError(
            f"拒绝对非测试库执行迁移：解析到库名 {dbName!r}，"
            f"要求以 {_REQUIRED_DB_PREFIX!r} 开头。"
            "alembic/env.py 只读 DATABASE_URL（TEST_DATABASE_URL 被静默忽略），"
            "传错就会打到 prod。"
        )


def _alembic(url: str, *args: str) -> str:
    """在测试库上跑一条 alembic 子命令；先过写库闸。"""
    _assertTestDb(url)
    env = dict(os.environ)
    env["DATABASE_URL"] = url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=_BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=_ALEMBIC_TIMEOUT_SEC,
    )
    assert result.returncode == 0, (
        f"alembic {' '.join(args)} 失败（rc={result.returncode}）："
        f"{result.stderr[-2000:]}"
    )
    return result.stdout


def _roundTripMigration(url: str) -> None:
    """降级 0186 → 升级 head，并无论如何复原到 head。"""
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")


@pytest.fixture()
async def seededDictionary(dbSession: AsyncSession) -> AsyncSession:
    """把迁移种子重新落库（夹具每测试 TRUNCATE ⇒ 种子必须重新种）。

    依赖 `dbSession`（进而依赖 `client`）⇒ TRUNCATE 已经发生之后才跑。
    """
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    # 新进程做的 DDL，本会话须丢掉旧快照才看得见
    await dbSession.rollback()
    return dbSession


async def test_seed_has_twelve_document_types(seededDictionary: AsyncSession) -> None:
    rows = (
        await seededDictionary.execute(
            select(SystemDictionaryItem).where(
                SystemDictionaryItem.dict_type == DOCUMENT_TYPE_DICT
            )
        )
    ).scalars().all()
    assert len(rows) == 12, f"文档类型种子必须恰 12 行，实际 {len(rows)}"
    assert {r.item_code for r in rows} == _EXPECTED_CODES
    assert {r.item_code: r.item_name for r in rows} == _EXPECTED_NAMES
    assert all(r.enabled for r in rows)


async def test_seed_sort_order_is_stable(seededDictionary: AsyncSession) -> None:
    rows = (
        await seededDictionary.execute(
            select(SystemDictionaryItem)
            .where(SystemDictionaryItem.dict_type == DOCUMENT_TYPE_DICT)
            .order_by(SystemDictionaryItem.sort_order)
        )
    ).scalars().all()
    assert [r.item_code for r in rows][:3] == ["CONTRACT", "8D_REPORT", "AUDIT_REPORT"]
    assert len({r.sort_order for r in rows}) == 12
    assert {r.item_code: r.sort_order for r in rows} == _EXPECTED_SORT_ORDERS


async def test_dictionary_type_row_exists(seededDictionary: AsyncSession) -> None:
    row = (
        await seededDictionary.execute(
            select(SystemDictionary).where(
                SystemDictionary.dict_type == DOCUMENT_TYPE_DICT
            )
        )
    ).scalars().one()
    assert row.dict_name == "文档类型"
    assert row.enabled is True


async def test_constraint_and_index_names_match_orm(
    seededDictionary: AsyncSession,
) -> None:
    """DB 侧的约束 / 索引名与 ORM 声明逐字一致（drift 已知坑的双向证据）。"""
    constraintRows = (
        await seededDictionary.execute(
            text(
                "SELECT conname FROM pg_constraint "
                "WHERE conname = ANY(:names)"
            ),
            {"names": list(_EXPECTED_CONSTRAINTS)},
        )
    ).all()
    assert {row.conname for row in constraintRows} == set(_EXPECTED_CONSTRAINTS)

    indexRows = (
        await seededDictionary.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename = 'system_dictionary_item' AND indexname = :name"
            ),
            {"name": _EXPECTED_INDEX},
        )
    ).all()
    assert [row.indexname for row in indexRows] == [_EXPECTED_INDEX]

    # ORM 侧：同名约束 / 索引必须被声明（否则 drift 报 extra_index、
    # autogenerate 反过来提议 DROP）
    ormConstraints = {
        constraint.name
        for table in (SystemDictionary.__table__, SystemDictionaryItem.__table__)
        for constraint in table.constraints
        if constraint.name
    }
    assert set(_EXPECTED_CONSTRAINTS) <= ormConstraints
    ormIndexes = {
        index.name
        for table in (SystemDictionary.__table__, SystemDictionaryItem.__table__)
        for index in table.indexes
    }
    assert _EXPECTED_INDEX in ormIndexes


async def test_seed_is_insert_if_absent(seededDictionary: AsyncSession) -> None:
    """insert-if-absent：再 round-trip 一轮，种子仍恰 12 行（不重复、不丢）。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    _roundTripMigration(url)  # 第二轮：种子重建 + ON CONFLICT 不炸
    await seededDictionary.rollback()

    count = (
        await seededDictionary.execute(
            select(SystemDictionaryItem).where(
                SystemDictionaryItem.dict_type == DOCUMENT_TYPE_DICT
            )
        )
    ).scalars().all()
    assert len(count) == 12, f"第二轮 round-trip 后种子必须仍恰 12 行，实际 {len(count)}"

    typeCount = (
        await seededDictionary.execute(
            select(SystemDictionary).where(
                SystemDictionary.dict_type == DOCUMENT_TYPE_DICT
            )
        )
    ).scalars().all()
    assert len(typeCount) == 1, f"字典类型行必须恰 1 行，实际 {len(typeCount)}"


# ---------------------------------------------------------------------------
# 可重跑 seed 脚本（修复轮 1）：迁移种子扛不住夹具每用例 TRUNCATE ⇒
# 字典 API 用例必须有一份「随时能重种」的脚本。这几条用例就是 Task 4 的
# 前置条件证明。
# ---------------------------------------------------------------------------


async def _countItems(dbSession: AsyncSession) -> int:
    rows = (
        await dbSession.execute(
            select(SystemDictionaryItem).where(
                SystemDictionaryItem.dict_type == DOCUMENT_TYPE_DICT
            )
        )
    ).scalars().all()
    return len(rows)


async def test_seed_script_restores_rows_after_truncate(dbSession: AsyncSession) -> None:
    """模拟夹具的 TRUNCATE：清空后 seed 脚本能把 12 行种回来（Task 4 依赖）。"""
    from scripts.seed_document_type_dictionary import seed_document_type_dictionary

    await dbSession.execute(
        text("DELETE FROM system_dictionary_item WHERE dict_type = :t"),
        {"t": DOCUMENT_TYPE_DICT},
    )
    await dbSession.execute(
        text("DELETE FROM system_dictionary WHERE dict_type = :t"),
        {"t": DOCUMENT_TYPE_DICT},
    )
    await dbSession.commit()
    assert await _countItems(dbSession) == 0

    count = await seed_document_type_dictionary(dbSession)
    await dbSession.commit()

    assert count == 12, f"seed 脚本应确保 12 项，实际 {count}"
    assert await _countItems(dbSession) == 12


async def test_seed_script_is_idempotent(dbSession: AsyncSession) -> None:
    """可重跑：连跑三次，行数不变、不重复、不报错。"""
    from scripts.seed_document_type_dictionary import seed_document_type_dictionary

    for run in range(3):
        count = await seed_document_type_dictionary(dbSession)
        await dbSession.commit()
        assert count == 12, f"第 {run + 1} 次 seed 应返回 12，实际 {count}"
        assert await _countItems(dbSession) == 12, f"第 {run + 1} 次 seed 后行数必须仍 12"


async def test_seed_script_does_not_overwrite_existing_rows(
    dbSession: AsyncSession,
) -> None:
    """insert-if-absent 语义：已存在的行不被 seed 覆盖（管理员编辑要保住）。"""
    from scripts.seed_document_type_dictionary import seed_document_type_dictionary

    await dbSession.execute(
        text(
            "UPDATE system_dictionary_item SET item_name = '改名过的合同' "
            "WHERE dict_type = :t AND item_code = 'CONTRACT'"
        ),
        {"t": DOCUMENT_TYPE_DICT},
    )
    await dbSession.commit()

    await seed_document_type_dictionary(dbSession)
    await dbSession.commit()

    name = (
        await dbSession.execute(
            text(
                "SELECT item_name FROM system_dictionary_item "
                "WHERE dict_type = :t AND item_code = 'CONTRACT'"
            ),
            {"t": DOCUMENT_TYPE_DICT},
        )
    ).scalar_one()
    assert name == "改名过的合同", f"seed 不得覆盖既有行，实际 {name!r}"


async def test_seed_ssot_matches_frontend_document_type_options() -> None:
    """SSOT 常量必须与前端 `DOCUMENT_TYPE_OPTIONS` 逐字一致（code + 中文名）。

    前端文件只**读**（后端测试读前端契约，与
    `test_document_catalog_api.py` 同一思路：防止两边枚举漂移）。
    前端文件不存在时跳过（容器镜像里可能没带 frontend/）。
    """
    frontendFile = (
        Path(__file__).resolve().parents[4]
        / "frontend"
        / "src"
        / "types"
        / "document.ts"
    )
    if not frontendFile.exists():
        pytest.skip(f"前端契约文件不存在：{frontendFile}")

    content = frontendFile.read_text(encoding="utf-8")
    pairs = re.findall(
        r'\{\s*value:\s*"([A-Z0-9_]+)",\s*label:\s*"([^"]+)"\s*\}', content
    )
    # DOCUMENT_TYPE_OPTIONS 是第一段（DOCUMENT_STATUS_OPTIONS 之前）
    options = pairs[: len(DOCUMENT_TYPE_ITEMS)]

    frontend = {code: label for code, label in options}
    assert frontend == _EXPECTED_NAMES, (
        "SSOT 的 12 项与前端 DOCUMENT_TYPE_OPTIONS 不一致："
        f"{ {k: v for k, v in frontend.items() if _EXPECTED_NAMES.get(k) != v} }"
    )
    # SSOT 常量本身也要等于前端契约（不只是「code 集合相同」）
    ssot = {code: name for code, name, _sort in DOCUMENT_TYPE_ITEMS}
    assert ssot == frontend, (
        f"SSOT 常量与前端不一致：{ {k: (v, ssot.get(k)) for k, v in frontend.items() if ssot.get(k) != v} }"
    )

