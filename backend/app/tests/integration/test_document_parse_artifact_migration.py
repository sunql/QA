"""验证迁移 0196：`document_parse_run` 加 artifact_key / artifact_hash / coverage。

**不变量（本测试存在的理由）**：
1. 降级到 0195 再升级 head 后，三列存在、可空；
2. **既有行在往返后三列仍为 NULL**（真「零回填」）——不是「表本来就空所以恒真」；
3. 三个 CHECK 真的生效（半记录 / 非 64 位小写十六进制 / coverage 非对象都被 PG 拒绝）；
4. downgrade 后三列与三个 CHECK 都消失（对称）。

**真的跑 alembic**（与 `test_document_parse_migration.py` 同款理由）：本测试问的是
「迁移 DDL 跑完后库里有什么」，抄一遍 SQL 证明不了迁移本身正确。整轮由
`try/finally` 复原到 head。

**为什么「零回填」必须先种一行再断言**：本目录的 `client` 夹具每个用例都 TRUNCATE
全库 ⇒ 直接断言 `count(*) == 0` 对**任何** `upgrade()` 实现都恒真（包括带回填的
实现）⇒ 空真断言。正确写法是「先种一行既有 run ⇒ 往返迁移 ⇒ 该行三列仍为 NULL」。

安全闸：`alembic/env.py` **只读 `DATABASE_URL`**（`TEST_DATABASE_URL` 被静默忽略），
传错就会打到 prod。故 shell 出去之前强制校验目标库（复用 `_pg_support` 的
**库名 + 回环主机双白名单**，比「只看库名」严）。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.tests import _pg_support
from app.tests._pg_support import resolveTestDatabaseUrl

pytestmark = pytest.mark.integration

_BACKEND_ROOT = Path(__file__).resolve().parents[3]  # backend/
_ALEMBIC_TIMEOUT_SEC = 120
_PREV_REVISION = "0195"
_TABLE = "document_parse_run"
_NEW_COLUMNS = ("artifact_key", "artifact_hash", "coverage")
_NEW_CHECKS = (
    "ck_document_parse_run_artifact_pair",
    "ck_document_parse_run_artifact_hash",
    "ck_document_parse_run_coverage",
)
_INSERT_RUN_SQL = (
    "INSERT INTO document_parse_run "
    "(version_id, run_no, parser_name, parser_config_hash, quality_status, "
    " artifact_key, artifact_hash, coverage) "
    "VALUES (:version_id, :run_no, 'text-blocks', :cfg, 'READY', "
    " :artifact_key, :artifact_hash, :coverage)"
)
_GOOD_HASH = "a" * 64


def _alembic(url: str, *args: str) -> str:
    """在测试库上跑一条 alembic 子命令；先过写库闸。"""
    _pg_support.assertTestDatabase(url)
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
    """降级 0195 → 升级 head，并无论如何复原到 head。"""
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")


async def _seedVersion(dbSession: AsyncSession) -> int:
    """造一行 catalog + 一行 PUBLISHED version，供 FK 约束测试使用。"""
    catalogRow = await dbSession.execute(
        text(
            "INSERT INTO document_catalog "
            "(document_id, document_name, document_type, version, status, "
            " security_level, storage_url, mime_type, file_size, "
            " effective_date, created_time, updated_time) "
            "VALUES ('DOC-ARTIFACT-MIG', '产物迁移测试', 'CONTRACT', 'v1.0', "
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


async def _seedLegacyRun(dbSession: AsyncSession, versionId: int, runNo: int) -> int:
    """种一行**不带产物指针**的既有 run（三列留 NULL）⇒ 往返后用于验零回填。"""
    row = await dbSession.execute(
        text(
            "INSERT INTO document_parse_run "
            "(version_id, run_no, parser_name, parser_config_hash, quality_status) "
            "VALUES (:version_id, :run_no, 'text-blocks', :cfg, 'READY') "
            "RETURNING id"
        ),
        {"version_id": versionId, "run_no": runNo, "cfg": "c" * 64},
    )
    runId = int(row.scalar_one())
    await dbSession.commit()
    return runId


async def _expectRejected(
    dbSession: AsyncSession,
    versionId: int,
    runNo: int,
    constraintName: str,
    **columns: object,
) -> None:
    """插入必须被 PG 拒绝，且错误信息里点名目标 CHECK；随后回滚。"""
    with pytest.raises(IntegrityError, match=constraintName):
        await dbSession.execute(
            text(_INSERT_RUN_SQL),
            {
                "version_id": versionId,
                "run_no": runNo,
                "cfg": "c" * 64,
                "artifact_key": None,
                "artifact_hash": None,
                "coverage": None,
                **columns,
            },
        )
    await dbSession.rollback()


@pytest.mark.asyncio
async def test_migration_adds_three_nullable_columns(client, dbSession) -> None:
    """三列存在、可空、类型正确。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()  # 新进程做的 DDL，本会话须丢旧快照

    rows = (
        await dbSession.execute(
            text(
                "SELECT column_name, is_nullable, data_type "
                "FROM information_schema.columns "
                "WHERE table_name = :table AND column_name = ANY(:names)"
            ),
            {"table": _TABLE, "names": list(_NEW_COLUMNS)},
        )
    ).all()
    assert {row.column_name for row in rows} == set(_NEW_COLUMNS)
    assert all(row.is_nullable == "YES" for row in rows), "三列必须可空"
    byName = {row.column_name: row.data_type for row in rows}
    assert byName["artifact_key"] == "character varying"
    assert byName["artifact_hash"] == "character varying"
    assert byName["coverage"] == "jsonb"

    checkNames = {
        row.conname
        for row in (
            await dbSession.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = to_regclass(:table) AND contype = 'c' "
                    "AND conname = ANY(:names)"
                ),
                {"table": _TABLE, "names": list(_NEW_CHECKS)},
            )
        ).all()
    }
    assert checkNames == set(_NEW_CHECKS), "0196 缺 CHECK 约束"


@pytest.mark.asyncio
async def test_migration_does_not_backfill_existing_rows(client, dbSession) -> None:
    """**真**零回填：既有行经「降级 0195 → 升级 head」后三列仍为 NULL。

    为什么要先种一行：`client` 夹具每个用例 TRUNCATE 全库 ⇒ 断言 `count(*) == 0`
    对任何 `upgrade()` 都恒真（含带回填的实现）⇒ 空真断言。这里种一行既有 run，
    往返迁移后读回它的三列 —— 只要 `upgrade()` 写了任何回填，这行就会带上值。
    """
    url = resolveTestDatabaseUrl()
    versionId = await _seedVersion(dbSession)
    runId = await _seedLegacyRun(dbSession, versionId, runNo=1)

    _roundTripMigration(url)
    await dbSession.rollback()

    row = (
        await dbSession.execute(
            text(
                "SELECT artifact_key, artifact_hash, coverage "
                "FROM document_parse_run WHERE id = :id"
            ),
            {"id": runId},
        )
    ).one()
    assert row.artifact_key is None, "0196 不得回填既有行的 artifact_key"
    assert row.artifact_hash is None, "0196 不得回填既有行的 artifact_hash"
    assert row.coverage is None, "0196 不得回填既有行的 coverage"

    # 该行必须**仍在**（迁移没删数据）
    stillThere = (
        await dbSession.execute(
            text("SELECT count(*) FROM document_parse_run WHERE id = :id"),
            {"id": runId},
        )
    ).scalar_one()
    assert stillThere == 1, "0196 往返迁移不得删除既有行"


@pytest.mark.asyncio
async def test_migration_check_constraints_enforced(client, dbSession) -> None:
    """三个 CHECK 真的生效（负例插入被 PG 拒绝）+ 一个正例。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()
    versionId = await _seedVersion(dbSession)

    # 负例 1/2：半记录（只有 key / 只有 hash）⇒ ck_document_parse_run_artifact_pair
    await _expectRejected(
        dbSession, versionId, 1, "ck_document_parse_run_artifact_pair",
        artifact_key="documents/1/1/1/manifest.json", artifact_hash=None,
    )
    await _expectRejected(
        dbSession, versionId, 2, "ck_document_parse_run_artifact_pair",
        artifact_key=None, artifact_hash=_GOOD_HASH,
    )

    # 负例 3：大写 / 截断 / 非 hex 哈希 ⇒ ck_document_parse_run_artifact_hash
    for badHash in ("A" * 64, "a" * 63, "zz" + "a" * 62):
        await _expectRejected(
            dbSession, versionId, 3, "ck_document_parse_run_artifact_hash",
            artifact_key="documents/1/1/3/manifest.json", artifact_hash=badHash,
        )

    # 负例 4：coverage 是数组 ⇒ ck_document_parse_run_coverage
    await _expectRejected(
        dbSession, versionId, 4, "ck_document_parse_run_coverage",
        artifact_key="documents/1/1/4/manifest.json",
        artifact_hash=_GOOD_HASH, coverage="[1,2]",
    )

    # 正例：成对写入 + 对象型 coverage 合法
    await dbSession.execute(
        text(_INSERT_RUN_SQL),
        {
            "version_id": versionId, "run_no": 5, "cfg": "c" * 64,
            "artifact_key": "documents/1/1/5/manifest.json",
            "artifact_hash": _GOOD_HASH, "coverage": '{"source":"blocks"}',
        },
    )
    await dbSession.commit()


@pytest.mark.asyncio
async def test_migration_downgrade_is_symmetric(client, dbSession) -> None:
    """downgrade 到 0195：三列与三个 CHECK 都消失；再 upgrade 复原。"""
    url = resolveTestDatabaseUrl()
    _alembic(url, "downgrade", _PREV_REVISION)
    try:
        await dbSession.rollback()
        columns = (
            await dbSession.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = :table AND column_name = ANY(:names)"
                ),
                {"table": _TABLE, "names": list(_NEW_COLUMNS)},
            )
        ).all()
        assert columns == [], "downgrade 后三列必须消失"
        checks = (
            await dbSession.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = to_regclass(:table) AND conname = ANY(:names)"
                ),
                {"table": _TABLE, "names": list(_NEW_CHECKS)},
            )
        ).all()
        assert checks == [], "downgrade 后三个 CHECK 必须消失"
    finally:
        _alembic(url, "upgrade", "head")
