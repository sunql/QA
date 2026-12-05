"""验证迁移 0179：PDF 引擎对决（批 2b-i）的列扩展与 CHECK 重建。

**不变量（本测试存在的理由）**：
1. 降级到 0178 再升级 head 后，`document_block` 多出 `is_boilerplate`（非空、
   服务端默认 false）与 `table_data`（JSONB 可空），`document_parse_run` 多出
   `engine`（可空）——后续任务全部经 ORM 列消费；
2. `ck_document_block_type` 由 `IN ('text')` 扩为
   `IN ('text','table','table_row')`：`table` / `table_row` 可落库，非法值
   （如 `bogus`）仍被拒；`image` 自 0193 起合法，本用例不再拿它当负例；
3. **round-trip 的降级侧**：降级回 0178 后 CHECK 恢复旧值，`table` 重新被拒
   ——证明 drop+重建是同名替换，不是叠加了第二个约束。

**真的跑 alembic**（与 `test_document_parse_migration.py` 同款理由）：
本测试问的是「迁移 DDL 跑完后库里有什么」，抄一遍 SQL 证明不了迁移本身正确。
代价是短暂把测试库停在 0178，故整轮由 `try/finally` 复原到 head。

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
_PREV_REVISION = "0178"

#: 0179 新增列（表名 → 列名集合；与迁移/ORM 逐字一致）
_NEW_COLUMNS = {
    "document_block": {"is_boilerplate", "table_data"},
    "document_parse_run": {"engine"},
}
_BLOCK_TYPE_OLD_ENUM = "block_type IN ('text')"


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
    """降级 0178 → 升级 head，并无论如何复原到 head。"""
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
            "VALUES ('DOC-ENGINE-MIG', '引擎迁移测试', 'CONTRACT', 'v1.0', "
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


async def _insertRun(
    dbSession: AsyncSession, versionId: int, *, engine: str | None = None
) -> int:
    """插入一行解析运行（可选 engine 维度），返回 id。"""
    if engine is None:
        runRow = await dbSession.execute(
            text(
                "INSERT INTO document_parse_run "
                "(version_id, run_no, parser_name, parser_config_hash, quality_status) "
                "VALUES (:version_id, 1, 'unstructured', 'abc123', 'PENDING') "
                "RETURNING id"
            ),
            {"version_id": versionId},
        )
    else:
        runRow = await dbSession.execute(
            text(
                "INSERT INTO document_parse_run "
                "(version_id, run_no, parser_name, parser_config_hash, "
                " quality_status, engine) "
                "VALUES (:version_id, 1, 'unstructured', 'abc123', 'PENDING', :engine) "
                "RETURNING id"
            ),
            {"version_id": versionId, "engine": engine},
        )
    runId = int(runRow.scalar_one())
    await dbSession.commit()
    return runId


@pytest.mark.asyncio
async def test_0179_upgrade_adds_columns_and_extends_block_type(client, dbSession) -> None:
    """round-trip 后：三列存在且契约正确；table/table_row 可落库，非法值仍被拒。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)

    # 新进程/新连接做的 DDL，本会话须丢掉旧快照才看得见
    await dbSession.rollback()

    # Assert 1：三列由迁移建出，可空性/默认值符合契约
    columnRows = (
        await dbSession.execute(
            text(
                "SELECT table_name, column_name, is_nullable, column_default "
                "FROM information_schema.columns "
                "WHERE table_name IN ('document_block','document_parse_run') "
                "AND column_name IN "
                "('is_boilerplate','table_data','engine')"
            )
        )
    ).all()
    assert {row.column_name for row in columnRows} == {
        "is_boilerplate", "table_data", "engine",
    }, "0179 缺新增列"
    for tableName, expected in _NEW_COLUMNS.items():
        assert expected <= {
            row.column_name for row in columnRows if row.table_name == tableName
        }, f"0179 缺 {tableName} 的新列"

    def _column(tableName: str, columnName: str) -> object:
        rows = [
            row for row in columnRows
            if row.table_name == tableName and row.column_name == columnName
        ]
        assert len(rows) == 1, f"列 {tableName}.{columnName} 缺失或重复"
        return rows[0]

    boilerplateCol = _column("document_block", "is_boilerplate")
    assert boilerplateCol.is_nullable == "NO"
    assert "false" in (boilerplateCol.column_default or "").lower()
    assert _column("document_block", "table_data").is_nullable == "YES"
    assert _column("document_parse_run", "engine").is_nullable == "YES"

    # Assert 2：run.engine 可写可读（引擎维度由后续任务写入）
    versionId = await _seedVersion(dbSession)
    runId = await _insertRun(dbSession, versionId, engine="docling")
    engineValue = await _scalar(
        dbSession,
        "SELECT engine FROM document_parse_run WHERE id = :id",
        {"id": runId},
    )
    assert engineValue == "docling"

    # Assert 3：block_type 扩展后可落 table / table_row（含 table_data JSONB）
    for blockNo, blockType in ((1, "table"), (2, "table_row")):
        await dbSession.execute(
            text(
                "INSERT INTO document_block "
                "(parse_run_id, block_no, block_id, block_type, text, original_text, "
                " table_data) "
                "VALUES (:run_id, :block_no, :block_id, :block_type, 't', 't', "
                " '{\"header\": [\"a\", \"b\"], \"rows\": [[1, 2]]}'::jsonb)"
            ),
            {
                "run_id": runId,
                "block_no": blockNo,
                "block_id": f"b-00{blockNo}",
                "block_type": blockType,
            },
        )
    await dbSession.commit()

    # Assert 4：is_boilerplate 未显式写入时由 server_default 落 false
    boilerplate = await _scalar(
        dbSession,
        "SELECT is_boilerplate FROM document_block WHERE parse_run_id = :run_id "
        "AND block_no = 1",
        {"run_id": runId},
    )
    assert boilerplate is False

    # Assert 5：非枚举值（bogus）仍被 CHECK 拒绝（image 自 0193 起合法）
    with pytest.raises(IntegrityError, match="ck_document_block_type"):
        await dbSession.execute(
            text(
                "INSERT INTO document_block "
                "(parse_run_id, block_no, block_id, block_type, text, original_text) "
                "VALUES (:run_id, 3, 'b-003', 'bogus', 't', 't')"
            ),
            {"run_id": runId},
        )
    await dbSession.rollback()


@pytest.mark.asyncio
async def test_0179_downgrade_restores_old_block_type_check(client, dbSession) -> None:
    """降级侧 round-trip：回到 0178 后 CHECK 恢复旧值，table 重新被拒。"""
    url = resolveTestDatabaseUrl()
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        await dbSession.rollback()

        versionId = await _seedVersion(dbSession)
        runId = await _insertRun(dbSession, versionId)

        with pytest.raises(IntegrityError, match="ck_document_block_type"):
            await dbSession.execute(
                text(
                    "INSERT INTO document_block "
                    "(parse_run_id, block_no, block_id, block_type, text, original_text) "
                    "VALUES (:run_id, 1, 'b-001', 'table', 't', 't')"
                ),
                {"run_id": runId},
            )

        # 回滚失败事务后再断言旧 CHECK 的原文（同名约束被恢复，而非多出一条）。
        # 注意 PG 会把 `IN ('text')` 规范化为 `= 'text'`，故不断言原字符串。
        # conrelid 限定到 document_block，防同名约束出现在别的表时误取。
        await dbSession.rollback()
        checkText = await _scalar(
            dbSession,
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = 'ck_document_block_type' "
            "AND conrelid = 'document_block'::regclass",
        )
        assert "'text'" in str(checkText), (
            f"0178 的 block_type CHECK 未恢复旧枚举：{checkText!r}"
        )
        assert _BLOCK_TYPE_OLD_ENUM not in str(checkText)
        assert "table" not in str(checkText), (
            f"降级后 CHECK 仍含新枚举（同名重建未生效）：{checkText!r}"
        )

        # 正例：旧枚举仍接受 text
        await dbSession.execute(
            text(
                "INSERT INTO document_block "
                "(parse_run_id, block_no, block_id, block_type, text, original_text) "
                "VALUES (:run_id, 1, 'b-001', 'text', 't', 't')"
            ),
            {"run_id": runId},
        )
        await dbSession.commit()
    finally:
        await dbSession.rollback()
        _alembic(url, "upgrade", "head")


@pytest.mark.asyncio
async def test_table_data_none_serializes_as_sql_null(client, dbSession) -> None:
    """可空 JSONB 规则：``table_data=None`` 必须落 SQL NULL，而非 JSON ``null``。

    否则 ``WHERE table_data IS NULL`` 查不到行、``IS NOT NULL`` 误计
    （Task 4 的 B2 提取器对「识别到表格但未解析成功」会合法产出 None）。
    """
    from app.domain.document_pipeline_models import BLOCK_TYPE_TABLE, DocumentBlock

    versionId = await _seedVersion(dbSession)
    runId = await _insertRun(dbSession, versionId, engine="docling")
    block = DocumentBlock(
        parse_run_id=runId,
        block_no=1,
        block_id="b-001",
        block_type=BLOCK_TYPE_TABLE,
        text="t",
        original_text="t",
        table_data=None,
    )
    dbSession.add(block)
    await dbSession.flush()

    isSqlNull = await _scalar(
        dbSession,
        "SELECT (table_data IS NULL) FROM document_block WHERE id = :id",
        {"id": block.id},
    )
    assert isSqlNull is True, "table_data=None 必须落 SQL NULL（none_as_null）"
    jsonNullCount = await _scalar(
        dbSession,
        "SELECT count(*) FROM document_block "
        "WHERE id = :id AND table_data = 'null'::jsonb",
        {"id": block.id},
    )
    assert jsonNullCount == 0, "table_data 不得序列化为 JSON null"
    await dbSession.rollback()
