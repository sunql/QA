"""验证迁移 0180：`document_parse_run.per_page_summary`（逐页 sourceMethod 证据）。

**不变量（本测试存在的理由）**：

1. 0180 给 ``document_parse_run`` 加 **可空 JSONB** ``per_page_summary``，
   worker 落 run 行时写入 ``RoutedParseResult.perPage``（「路由目标」与
   「引擎实际调用」的对决统计证据；Task 3 复审交接点）；
2. 可空 JSONB 必须 ``none_as_null=True``：``None`` 落 **SQL NULL** 而非
   JSON ``null``，否则 ``WHERE per_page_summary IS NULL`` 查不到行；
3. 降级回 0179 时该列被 drop（纯加列迁移的对称性）。

**真的跑 alembic**（与 `test_pdf_engine_migration.py` 同款理由）：本测试问的是
「迁移 DDL 跑完后库里有什么」，抄一遍 SQL 证明不了迁移本身正确。整轮由
``try/finally`` 复原到 head。

安全闸：`alembic/env.py` **只读 `DATABASE_URL`**，故 shell 出去前强制校验库名
以 ``qa_metadata_test`` 开头，不匹配直接失败、不执行任何 DDL。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.tests._pg_support import resolveTestDatabaseUrl

_BACKEND_ROOT = Path(__file__).resolve().parents[3]  # backend/
_REQUIRED_DB_PREFIX = "qa_metadata_test"
_ALEMBIC_TIMEOUT_SEC = 120
_PREV_REVISION = "0179"
_COLUMN_NAME = "per_page_summary"


def _assertTestDb(url: str) -> None:
    match = re.search(r"/([^/?]+)(?:\?|$)", url)
    dbName = match.group(1) if match else ""
    if not dbName.startswith(_REQUIRED_DB_PREFIX):
        raise RuntimeError(
            f"拒绝对非测试库执行迁移：解析到库名 {dbName!r}，"
            f"要求以 {_REQUIRED_DB_PREFIX!r} 开头。"
        )


def _alembic(url: str, *args: str) -> str:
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
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")


async def _scalar(
    dbSession: AsyncSession, sql: str, params: dict | None = None
) -> object:
    result = await dbSession.execute(text(sql), params or {})
    return result.scalar_one()


async def _seedVersion(dbSession: AsyncSession) -> int:
    """造一行 catalog + 一行 PUBLISHED version（run 行的 FK 前置）。"""
    catalogRow = await dbSession.execute(
        text(
            "INSERT INTO document_catalog "
            "(document_id, document_name, document_type, version, status, "
            " security_level, storage_url, mime_type, file_size, "
            " effective_date, created_time, updated_time) "
            "VALUES ('DOC-PER-PAGE-MIG', '逐页证据迁移测试', 'CONTRACT', 'v1.0', "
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


async def _insertRun(dbSession: AsyncSession, versionId: int) -> int:
    runRow = await dbSession.execute(
        text(
            "INSERT INTO document_parse_run "
            "(version_id, run_no, parser_name, parser_config_hash, quality_status) "
            "VALUES (:version_id, 1, 'text-blocks', 'abc123', 'PENDING') "
            "RETURNING id"
        ),
        {"version_id": versionId},
    )
    runId = int(runRow.scalar_one())
    await dbSession.commit()
    return runId


@pytest.mark.asyncio
async def test_0180_upgrade_adds_nullable_jsonb_column(
    client, dbSession: AsyncSession
) -> None:
    """round-trip 后：列存在、可空、JSONB；可写入逐页 sourceMethod 证据。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()  # 新进程 DDL：丢掉旧快照

    columnRow = (
        await dbSession.execute(
            text(
                "SELECT is_nullable, data_type FROM information_schema.columns "
                "WHERE table_name = 'document_parse_run' "
                "AND column_name = :name"
            ),
            {"name": _COLUMN_NAME},
        )
    ).first()
    assert columnRow is not None, "0180 缺 document_parse_run.per_page_summary"
    assert columnRow.is_nullable == "YES"
    assert columnRow.data_type == "jsonb"

    versionId = await _seedVersion(dbSession)
    runId = await _insertRun(dbSession, versionId)
    evidence = [
        {"page": 1, "sourceMethod": "text_layer", "chars": 12, "ms": 0},
        {"page": 2, "sourceMethod": "engine_ocr", "chars": 40, "ms": 210},
    ]
    await dbSession.execute(
        text(
            "UPDATE document_parse_run SET per_page_summary = "
            "(:summary)::jsonb WHERE id = :id"
        ),
        {"summary": _jsonLiteral(evidence), "id": runId},
    )
    await dbSession.commit()

    stored = await _scalar(
        dbSession,
        "SELECT per_page_summary FROM document_parse_run WHERE id = :id",
        {"id": runId},
    )
    assert stored == evidence


@pytest.mark.asyncio
async def test_0180_none_serializes_as_sql_null(client, dbSession: AsyncSession) -> None:
    """``None`` 必须落 SQL NULL（none_as_null），不是 JSON ``null``。"""
    from app.domain.document_pipeline_models import DocumentParseRun

    versionId = await _seedVersion(dbSession)
    run = DocumentParseRun(
        version_id=versionId,
        run_no=1,
        parser_name="text-blocks",
        parser_config_hash="f" * 64,
        quality_status="PENDING",
        per_page_summary=None,
    )
    dbSession.add(run)
    await dbSession.flush()

    isSqlNull = await _scalar(
        dbSession,
        "SELECT (per_page_summary IS NULL) FROM document_parse_run WHERE id = :id",
        {"id": run.id},
    )
    assert isSqlNull is True, "per_page_summary=None 必须落 SQL NULL"
    jsonNullCount = await _scalar(
        dbSession,
        "SELECT count(*) FROM document_parse_run WHERE id = :id "
        "AND per_page_summary = 'null'::jsonb",
        {"id": run.id},
    )
    assert jsonNullCount == 0
    await dbSession.rollback()


@pytest.mark.asyncio
async def test_0180_downgrade_drops_column(client, dbSession: AsyncSession) -> None:
    """降级回 0179 ⇒ 列被 drop（纯加列的对称降级）。"""
    url = resolveTestDatabaseUrl()
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        await dbSession.rollback()

        count = await _scalar(
            dbSession,
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'document_parse_run' AND column_name = :name",
            {"name": _COLUMN_NAME},
        )
        assert int(count) == 0, "0180 降级未 drop per_page_summary"
    finally:
        await dbSession.rollback()
        _alembic(url, "upgrade", "head")


def _jsonLiteral(value: object) -> str:
    """把 Python 证据结构序列化成 SQL 参数里的 JSON 文本。"""
    import json

    return json.dumps(value, ensure_ascii=False)
