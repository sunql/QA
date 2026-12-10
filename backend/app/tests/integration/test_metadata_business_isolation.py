"""元数据库 ↔ 业务库隔离（数据表权限分支 P1b / 设计 §5.4）。

背景：旧版 seed 脚本把三张业务表（``PORDER`` / ``BPSUPPLIER`` / ``PORDERQ``）
建在**元数据库**的 public schema 里 ⇒ 平台自己的 Agent 元数据库路径能读到业务
数据副本（绕过数据源路由）。现在业务表搬进**独立业务库** ``qa_business`` 的
``business`` schema，元数据库 public 彻底干净。

为什么必须是「独立库」而不是「同库 business schema」：DQ evaluator 的
``validate_identifier`` 正则是 ``^[A-Za-z_][A-Za-z0-9_]*$``（**禁止** ``.``）⇒
规则 SQL 只能写不带 schema 前缀的表名 ⇒ 只能靠**库级 search_path** 解析：

    ALTER DATABASE qa_business SET search_path = business, public

本模块钉住三件事：
1. 遗留副本会被清掉（``_cleanupLegacyMetadataTables`` 真删表）；
2. 元数据库 public 不含业务表（隔离不变量）；
3. seed 脚本源码不会把业务表写回元数据库（源码守卫：脚本形态漂移时红）。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from scripts.seed_data_quality_realdata import (
    BUSINESS_DB,
    BUSINESS_SCHEMA,
    _cleanupLegacyMetadataTables,
)

pytestmark = pytest.mark.asyncio

_BUSINESS_TABLES = ("PORDER", "BPSUPPLIER", "PORDERQ")
_SCRIPT_PATH = (
    Path(__file__).resolve().parents[3] / "scripts" / "seed_data_quality_realdata.py"
)


async def _businessTablesInMetadata(session: AsyncSession) -> list[str]:
    rows = (
        await session.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name = ANY(:names)"
            ),
            {"names": list(_BUSINESS_TABLES)},
        )
    ).scalars().all()
    return sorted(rows)


async def test_metadata_public_has_no_business_tables(
    dbSession: AsyncSession,
) -> None:
    """隔离不变量：元数据库 public 不含任何业务表副本。"""
    assert await _businessTablesInMetadata(dbSession) == []


async def test_cleanup_drops_legacy_business_copies(
    dbSession: AsyncSession,
) -> None:
    """遗留副本必须被真删掉（表名逐字枚举，不做通配 DROP）。"""
    for table in _BUSINESS_TABLES:
        await dbSession.execute(text(f'CREATE TABLE IF NOT EXISTS "{table}" (id int)'))
    await dbSession.commit()
    assert await _businessTablesInMetadata(dbSession) == sorted(_BUSINESS_TABLES)

    await _cleanupLegacyMetadataTables(dbSession)

    assert await _businessTablesInMetadata(dbSession) == []


async def test_seed_script_keeps_business_tables_out_of_metadata_db() -> None:
    """源码守卫：脚本形态漂移（业务表又回到元数据库 / 少了库级 search_path）时红。

    - 不得把业务表放进元数据库 public（旧形态 ``BUSINESS_SCHEMA = "public"``）；
    - 必须建独立业务库并设库级 search_path（否则 evaluator 写不出 schema 前缀）；
    - DataSource 必须指向业务库。
    """
    source = _SCRIPT_PATH.read_text(encoding="utf-8")

    assert 'BUSINESS_SCHEMA = "public"' not in source, (
        "业务表不得放回元数据库 public（设计 §5.4）"
    )
    assert f'BUSINESS_DB = "{BUSINESS_DB}"' in source
    assert f'BUSINESS_SCHEMA = "{BUSINESS_SCHEMA}"' in source
    assert "CREATE DATABASE" in source
    assert "SET search_path" in source
    assert "DROP DATABASE IF EXISTS" in source
    # DataSource 指向业务库（而不是元数据库 / 测试库）
    assert "database = BUSINESS_DB" in source


async def test_business_database_name_is_not_the_metadata_database() -> None:
    """业务库名不得等于元数据库名（否则等于没隔离）。"""
    assert BUSINESS_DB != "qa_metadata"
    assert BUSINESS_SCHEMA != "public"
