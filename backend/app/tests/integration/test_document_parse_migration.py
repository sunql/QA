"""验证迁移 0177：`document_parse_run` + `document_block` 新表。

**不变量（本测试存在的理由）**：
1. 降级到 0176 再升级 head 后，两张表存在且为空（纯新建、零回填）；
2. `document_parse_run` 的 `quality_status` CHECK 生效；
3. `document_block` 的 `block_type` / `review_status` CHECK 生效（`image` 自
   0193 起合法，非法值如 `bogus` 仍被拒）；
4. UNIQUE 索引与 FK 真的由迁移建出（ORM 与迁移双向一致的 DB 侧证据）。

**真的跑 alembic**（与 `test_document_version_migration.py` 同款理由）：
本测试问的是「迁移 DDL 跑完后库里有什么」，抄一遍 SQL 证明不了迁移本身正确。
代价是短暂把测试库停在 0176，故整轮由 `try/finally` 复原到 head。

安全闸：`alembic/env.py` **只读 `DATABASE_URL`**（`TEST_DATABASE_URL` 被静默
忽略），传错就会打到 prod。故 shell 出去之前强制校验库名以 `qa_metadata_test`
开头，不匹配直接失败、不执行任何 DDL。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.tests._pg_support import resolveTestDatabaseUrl

_BACKEND_ROOT = Path(__file__).resolve().parents[3]  # backend/
_REQUIRED_DB_PREFIX = "qa_metadata_test"
_ALEMBIC_TIMEOUT_SEC = 120
_PREV_REVISION = "0176"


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
    """降级 0176 → 升级 head，并无论如何复原到 head。"""
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")


async def _scalar(dbSession: AsyncSession, sql: str, params: dict | None = None) -> object:
    result = await dbSession.execute(text(sql), params or {})
    return result.scalar_one()


async def _seedVersion(dbSession: AsyncSession) -> int:
    """造一行 catalog + 一行 PUBLISHED version，供 FK 约束测试使用。"""
    catalogRow = await dbSession.execute(
        text(
            "INSERT INTO document_catalog "
            "(document_id, document_name, document_type, version, status, "
            " security_level, storage_url, mime_type, file_size, "
            " effective_date, created_time, updated_time) "
            "VALUES ('DOC-PARSE-MIG', '解析迁移测试', 'CONTRACT', 'v1.0', "
            " 'ACTIVE', 'L1', 's3://bucket/typed/obj', 'application/pdf', 4096, "
            " DATE '2026-01-01', now(), now()) "
            "RETURNING id"
        )
    )
    catalogId = int(catalogRow.scalar_one())
    await dbSession.commit()

    versionRow = await dbSession.execute(
        text(
            "INSERT INTO document_version "
            "(catalog_id, version_no, version_label, source_key, status) "
            "VALUES (:catalog_id, 1, 'v1.0', 's3://bucket/typed/obj', 'PUBLISHED') "
            "RETURNING id"
        ),
        {"catalog_id": catalogId},
    )
    versionId = int(versionRow.scalar_one())
    await dbSession.commit()
    return versionId


@pytest.mark.asyncio
async def test_migration_round_trip_creates_empty_tables(client, dbSession) -> None:
    """两表存在、零回填、索引/约束由迁移建出。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)

    # 新进程/新连接做的 DDL，本会话须丢掉旧快照才看得见
    await dbSession.rollback()

    # Assert 1：两张表存在
    for tableName in ("document_parse_run", "document_block"):
        regclass = await _scalar(dbSession, "SELECT to_regclass(:name)", {"name": tableName})
        assert regclass == tableName, f"迁移后缺表 {tableName}"

    # Assert 2：纯新建、零回填
    runCount = await _scalar(dbSession, "SELECT count(*) FROM document_parse_run")
    blockCount = await _scalar(dbSession, "SELECT count(*) FROM document_block")
    assert runCount == 0, "0177 不得回填 document_parse_run"
    assert blockCount == 0, "0177 不得回填 document_block"

    # Assert 3：唯一索引由迁移建出且属实唯一
    uniqueIndexes = (
        await dbSession.execute(
            text(
                "SELECT i.indexname, idx.indisunique FROM pg_indexes i "
                "JOIN pg_index idx ON idx.indexrelid = i.indexname::regclass "
                "WHERE i.tablename = 'document_block' "
                "AND i.indexname IN ('uq_document_block_no', "
                "'uq_document_block_block_id')"
            )
        )
    ).all()
    assert {row.indexname for row in uniqueIndexes} == {
        "uq_document_block_no", "uq_document_block_block_id",
    }, "0177 缺 document_block 唯一索引"
    assert all(row.indisunique for row in uniqueIndexes), "UNIQUE 索引必须唯一"

    # Assert 4：FK 由迁移建出（version_id / supersedes_id / parse_run_id）
    fkNames = {
        row.conname
        for row in (
            await dbSession.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conname IN ('fk_document_parse_run_version', "
                    "'fk_document_parse_run_supersedes', 'fk_document_block_run')"
                )
            )
        ).all()
    }
    assert fkNames == {
        "fk_document_parse_run_version",
        "fk_document_parse_run_supersedes",
        "fk_document_block_run",
    }, "0177 缺外键约束"


@pytest.mark.asyncio
async def test_migration_check_constraints_enforced(client, dbSession) -> None:
    """三类 CHECK 真的生效（负例插入被 PG 拒绝）。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()

    versionId = await _seedVersion(dbSession)

    # 负例 1：quality_status 非枚举值 ⇒ ck_document_parse_run_status
    with pytest.raises(IntegrityError, match="ck_document_parse_run_status"):
        await dbSession.execute(
            text(
                "INSERT INTO document_parse_run "
                "(version_id, run_no, parser_name, parser_config_hash, quality_status) "
                "VALUES (:version_id, 1, 'unstructured', 'abc123', 'BOGUS')"
            ),
            {"version_id": versionId},
        )
    await dbSession.rollback()

    # 正例：合法 run 落库，作为 block 的 FK 父行
    runRow = await dbSession.execute(
        text(
            "INSERT INTO document_parse_run "
            "(version_id, run_no, parser_name, parser_config_hash, quality_status) "
            "VALUES (:version_id, 1, 'unstructured', 'abc123', 'PENDING') "
            "RETURNING id"
        ),
        {"version_id": versionId},
    )
    runId = int(runRow.scalar_one())
    await dbSession.commit()

    # 负例 2：block_type 非枚举值 ⇒ ck_document_block_type
    with pytest.raises(IntegrityError, match="ck_document_block_type"):
        await dbSession.execute(
            text(
                "INSERT INTO document_block "
                "(parse_run_id, block_no, block_id, block_type, text, original_text) "
                "VALUES (:run_id, 1, 'b-001', 'bogus', 't', 't')"
            ),
            {"run_id": runId},
        )
    await dbSession.rollback()

    # 负例 3：review_status 非枚举值 ⇒ ck_document_block_review_status
    with pytest.raises(IntegrityError, match="ck_document_block_review_status"):
        await dbSession.execute(
            text(
                "INSERT INTO document_block "
                "(parse_run_id, block_no, block_id, block_type, text, original_text, "
                " review_status) "
                "VALUES (:run_id, 1, 'b-001', 'text', 't', 't', 'BOGUS')"
            ),
            {"run_id": runId},
        )
    await dbSession.rollback()

    # 正例：合法块落库（含 JSONB locator/section_path）
    await dbSession.execute(
        text(
            "INSERT INTO document_block "
            "(parse_run_id, block_no, block_id, block_type, text, original_text, "
            " locator, section_path) "
            "VALUES (:run_id, 1, 'b-001', 'text', 't', 't', "
            " '{\"page\": 1}'::jsonb, '[\"a\", \"b\"]'::jsonb)"
        ),
        {"run_id": runId},
    )
    await dbSession.commit()

    locator = await _scalar(
        dbSession,
        "SELECT locator->>'page' FROM document_block WHERE parse_run_id = :run_id",
        {"run_id": runId},
    )
    assert locator == "1"
