"""验证迁移 0182/0183：Excel 作业指导书四契约表（批 2b-iii-a）。

**不变量（本测试存在的理由）**：
1. 降级到 0181 再升级 head 后，四张表存在且为空（纯新建、零回填）；
2. 列集合/可空性/服务端默认与 spec §数据模型逐字一致（ORM 与迁移双向一致的
   DB 侧证据）；
3. 四个 CHECK 枚举真的生效（负例插入被 PG 拒绝）；
4. 全部 FK 为 **RESTRICT**（`confdeltype='r'`），且删除序红线成立：
   删除 `document_version` 前必须先删新表。

**真的跑 alembic**（与 `test_pdf_engine_migration.py` 同款理由）：
本测试问的是「迁移 DDL 跑完后库里有什么」，抄一遍 SQL 证明不了迁移本身正确。
代价是短暂把测试库停在 0181，故整轮由 `try/finally` 复原到 head。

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
_PREV_REVISION = "0181"

#: 四表列集合（与 ORM/迁移逐字一致）
_COLUMNS = {
    "graphic_evidence": {
        "id", "version_id", "parse_run_id", "sheet_name", "cell_range",
        "object_id", "anchor_type", "page_coords", "object_role",
        "extracted_text", "media_key", "preview_key", "source_type",
        "confirmation_status", "media_sha256", "media_size",
        "created_time", "updated_time",
    },
    "graphic_relation": {
        "id", "version_id", "parse_run_id", "step_block_id", "figure_no",
        "evidence_id", "role", "match_basis", "review_status",
        "created_time", "updated_time",
    },
    "process_step": {
        "id", "version_id", "parse_run_id", "step_block_id",
        "process_name", "process_name_raw",
        "prev_process", "prev_process_raw",
        "next_process", "next_process_raw",
        "step_text", "step_text_normalized",
        "equipment", "equipment_raw",
        "material", "material_raw",
        "parameter", "parameter_raw",
        "control_point", "control_point_raw",
        "warning", "warning_raw",
        "created_time", "updated_time",
    },
    "inspection_item": {
        "id", "version_id", "parse_run_id", "process_step_id",
        "item_name", "characteristic_symbol", "method", "sample_size",
        "frequency", "responsible_role", "reaction_plan",
        "record_requirement", "created_time", "updated_time",
    },
}

#: 新表 FK 名（全部必须 RESTRICT）
_RESTRICT_FK_NAMES = (
    "fk_graphic_evidence_version", "fk_graphic_evidence_parse_run",
    "fk_graphic_relation_version", "fk_graphic_relation_parse_run",
    "fk_graphic_relation_step_block", "fk_graphic_relation_evidence",
    "fk_process_step_version", "fk_process_step_parse_run",
    "fk_process_step_block",
    "fk_inspection_item_version", "fk_inspection_item_parse_run",
    "fk_inspection_item_process_step",
)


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
    """降级 0181 → 升级 head，并无论如何复原到 head。"""
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")


async def _scalar(dbSession: AsyncSession, sql: str, params: dict | None = None) -> object:
    result = await dbSession.execute(text(sql), params or {})
    return result.scalar_one()


async def _seedVersionRun(dbSession: AsyncSession) -> tuple[int, int]:
    """造一行 catalog + PUBLISHED version + PENDING run，返回 (versionId, runId)。"""
    catalogRow = await dbSession.execute(
        text(
            "INSERT INTO document_catalog "
            "(document_id, document_name, document_type, version, status, "
            " security_level, storage_url, mime_type, file_size, "
            " effective_date, created_time, updated_time) "
            "VALUES ('DOC-WI-MIG', '作业指导书迁移测试', 'SOP', 'v1.0', "
            " 'ACTIVE', 'L1', 's3://bucket/typed/obj', "
            " 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', "
            " 4096, DATE '2026-01-01', now(), now()) "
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

    runRow = await dbSession.execute(
        text(
            "INSERT INTO document_parse_run "
            "(version_id, run_no, parser_name, parser_config_hash, quality_status) "
            "VALUES (:version_id, 1, 'openpyxl', 'abc123', 'READY') "
            "RETURNING id"
        ),
        {"version_id": versionId},
    )
    runId = int(runRow.scalar_one())
    await dbSession.commit()
    return versionId, runId


async def _seedBlock(dbSession: AsyncSession, runId: int) -> int:
    blockRow = await dbSession.execute(
        text(
            "INSERT INTO document_block "
            "(parse_run_id, block_no, block_id, block_type, text, original_text) "
            "VALUES (:run_id, 1, 'b-001', 'text', '步骤原文', '步骤原文') "
            "RETURNING id"
        ),
        {"run_id": runId},
    )
    blockId = int(blockRow.scalar_one())
    await dbSession.commit()
    return blockId


async def _insertEvidence(
    dbSession: AsyncSession, versionId: int, runId: int,
    *, sourceType: str = "native_xlsx",
) -> int:
    row = await dbSession.execute(
        text(
            "INSERT INTO graphic_evidence "
            "(version_id, parse_run_id, sheet_name, cell_range, object_id, "
            " anchor_type, source_type) "
            "VALUES (:version_id, :run_id, 'Sheet1', 'D8:E12', '2', "
            " 'two_cell', :source_type) "
            "RETURNING id"
        ),
        {"version_id": versionId, "run_id": runId, "source_type": sourceType},
    )
    evidenceId = int(row.scalar_one())
    await dbSession.commit()
    return evidenceId


@pytest.mark.asyncio
async def test_0182_0183_round_trip_creates_four_tables(client, dbSession) -> None:
    """四表存在、零回填、列集合/默认/JSONB 形状由迁移建出。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)

    # 新进程/新连接做的 DDL，本会话须丢掉旧快照才看得见
    await dbSession.rollback()

    # Assert 1：四表存在
    for tableName in _COLUMNS:
        regclass = await _scalar(dbSession, "SELECT to_regclass(:name)", {"name": tableName})
        assert regclass == tableName, f"迁移后缺表 {tableName}"

    # Assert 2：纯新建、零回填
    for tableName in _COLUMNS:
        count = await _scalar(dbSession, f"SELECT count(*) FROM {tableName}")
        assert count == 0, f"迁移不得回填 {tableName}"

    # Assert 3：列集合/可空性逐表比对（information_schema 是 DB 侧真相）
    colRows = (
        await dbSession.execute(
            text(
                "SELECT table_name, column_name, is_nullable, column_default, "
                " data_type, udt_name "
                "FROM information_schema.columns "
                "WHERE table_name IN ('graphic_evidence','graphic_relation',"
                "'process_step','inspection_item')"
            )
        )
    ).all()
    byTable: dict[str, dict[str, object]] = {}
    for row in colRows:
        byTable.setdefault(row.table_name, {})[row.column_name] = row
    for tableName, expected in _COLUMNS.items():
        assert set(byTable.get(tableName, {})) == expected, (
            f"{tableName} 列集合与契约不一致："
            f"{sorted(set(byTable.get(tableName, {})) ^ expected)}"
        )

    # Assert 4：确认/复核状态服务端默认
    evidenceCols = byTable["graphic_evidence"]
    assert "AUTO" in (evidenceCols["confirmation_status"].column_default or "")
    relationCols = byTable["graphic_relation"]
    assert "CANDIDATE" in (relationCols["review_status"].column_default or "")

    # Assert 5：page_coords 为可空 JSONB（none_as_null 是 ORM 序列化规则，
    # DDL 侧只验类型/可空）
    assert evidenceCols["page_coords"].is_nullable == "YES"
    assert evidenceCols["page_coords"].udt_name == "jsonb"


@pytest.mark.asyncio
async def test_migration_fks_are_restrict(client, dbSession) -> None:
    """全部新表 FK 必须 ON DELETE RESTRICT（confdeltype='r'）。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()

    rows = (
        await dbSession.execute(
            text(
                "SELECT conname, confdeltype FROM pg_constraint "
                "WHERE conname = ANY(:names)"
            ),
            {"names": list(_RESTRICT_FK_NAMES)},
        )
    ).all()
    assert {row.conname for row in rows} == set(_RESTRICT_FK_NAMES), (
        "0182/0183 缺外键约束"
    )
    # asyncpg 把 "char" 列返回为 bytes（b'r'）；兼容文本/字节两种驱动形态
    assert all(row.confdeltype in ("r", b"r") for row in rows), (
        "新表 FK 必须 ON DELETE RESTRICT："
        f"{[(r.conname, r.confdeltype) for r in rows if r.confdeltype not in ('r', b'r')]}"
    )


@pytest.mark.asyncio
async def test_migration_check_constraints_enforced(client, dbSession) -> None:
    """四类 CHECK 真的生效（负例插入被 PG 拒绝）。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()

    versionId, runId = await _seedVersionRun(dbSession)

    # 负例 1：anchor_type 非枚举 ⇒ ck_graphic_evidence_anchor_type
    with pytest.raises(IntegrityError, match="ck_graphic_evidence_anchor_type"):
        await dbSession.execute(
            text(
                "INSERT INTO graphic_evidence "
                "(version_id, parse_run_id, sheet_name, cell_range, object_id, "
                " anchor_type, source_type) "
                "VALUES (:version_id, :run_id, 'Sheet1', 'D8:E12', '2', "
                " 'BOGUS', 'native_xlsx')"
            ),
            {"version_id": versionId, "run_id": runId},
        )
    await dbSession.rollback()

    # 负例 2：source_type 非枚举 ⇒ ck_graphic_evidence_source_type
    with pytest.raises(IntegrityError, match="ck_graphic_evidence_source_type"):
        await dbSession.execute(
            text(
                "INSERT INTO graphic_evidence "
                "(version_id, parse_run_id, sheet_name, cell_range, object_id, "
                " anchor_type, source_type) "
                "VALUES (:version_id, :run_id, 'Sheet1', 'D8:E12', '2', "
                " 'two_cell', 'BOGUS')"
            ),
            {"version_id": versionId, "run_id": runId},
        )
    await dbSession.rollback()

    # 正例 1：合法证据落库，confirmation_status 由 server_default 落 AUTO；
    # page_coords 不写 = SQL NULL
    evidenceId = await _insertEvidence(dbSession, versionId, runId)
    status = await _scalar(
        dbSession,
        "SELECT confirmation_status FROM graphic_evidence WHERE id = :id",
        {"id": evidenceId},
    )
    assert status == "AUTO"
    isSqlNull = await _scalar(
        dbSession,
        "SELECT (page_coords IS NULL) FROM graphic_evidence WHERE id = :id",
        {"id": evidenceId},
    )
    assert isSqlNull is True

    # 负例 3：confirmation_status 非枚举 ⇒ ck_graphic_evidence_confirmation
    with pytest.raises(IntegrityError, match="ck_graphic_evidence_confirmation"):
        await dbSession.execute(
            text(
                "INSERT INTO graphic_evidence "
                "(version_id, parse_run_id, sheet_name, cell_range, object_id, "
                " anchor_type, source_type, confirmation_status) "
                "VALUES (:version_id, :run_id, 'Sheet1', 'D8:E12', '2', "
                " 'two_cell', 'native_xlsx', 'BOGUS')"
            ),
            {"version_id": versionId, "run_id": runId},
        )
    await dbSession.rollback()

    # 正例 2：图文关系落库，review_status 默认 CANDIDATE
    blockId = await _seedBlock(dbSession, runId)
    relationRow = await dbSession.execute(
        text(
            "INSERT INTO graphic_relation "
            "(version_id, parse_run_id, step_block_id, figure_no, evidence_id) "
            "VALUES (:version_id, :run_id, :block_id, '图1', :evidence_id) "
            "RETURNING id"
        ),
        {
            "version_id": versionId, "run_id": runId,
            "block_id": blockId, "evidence_id": evidenceId,
        },
    )
    relationId = int(relationRow.scalar_one())
    await dbSession.commit()
    relationStatus = await _scalar(
        dbSession,
        "SELECT review_status FROM graphic_relation WHERE id = :id",
        {"id": relationId},
    )
    assert relationStatus == "CANDIDATE"

    # 负例 4：review_status 非枚举 ⇒ ck_graphic_relation_review_status
    with pytest.raises(IntegrityError, match="ck_graphic_relation_review_status"):
        await dbSession.execute(
            text(
                "INSERT INTO graphic_relation "
                "(version_id, parse_run_id, step_block_id, evidence_id, review_status) "
                "VALUES (:version_id, :run_id, :block_id, :evidence_id, 'BOGUS')"
            ),
            {
                "version_id": versionId, "run_id": runId,
                "block_id": blockId, "evidence_id": evidenceId,
            },
        )
    await dbSession.rollback()

    # 正例 3：工序及工步落库（原文/规范化双列），step_block 可空
    stepRow = await dbSession.execute(
        text(
            "INSERT INTO process_step "
            "(version_id, parse_run_id, process_name, process_name_raw, "
            " equipment, equipment_raw) "
            "VALUES (:version_id, :run_id, 'OP20', 'OP20 冲压', '冲床', '冲床 #3') "
            "RETURNING id"
        ),
        {"version_id": versionId, "run_id": runId},
    )
    stepId = int(stepRow.scalar_one())
    await dbSession.commit()

    # 正例 4：检验项挂父工步
    await dbSession.execute(
        text(
            "INSERT INTO inspection_item "
            "(version_id, parse_run_id, process_step_id, item_name, "
            " characteristic_symbol, sample_size, frequency) "
            "VALUES (:version_id, :run_id, :step_id, '外观检查', 'CTQ', '5', '每批')"
        ),
        {"version_id": versionId, "run_id": runId, "step_id": stepId},
    )
    await dbSession.commit()


@pytest.mark.asyncio
async def test_delete_order_new_tables_before_version(client, dbSession) -> None:
    """删除序红线：必须先删新表（RESTRICT），再删 version。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()

    versionId, runId = await _seedVersionRun(dbSession)
    await _insertEvidence(dbSession, versionId, runId)

    # 未删新表 ⇒ 删父 run 被 FK 拒绝（graphic_evidence 仍引用它）
    with pytest.raises(IntegrityError, match="fk_graphic_evidence_parse_run"):
        await dbSession.execute(
            text("DELETE FROM document_parse_run WHERE id = :id"), {"id": runId}
        )
    await dbSession.rollback()

    # 按删除序：graphic_evidence → parse_run → version 成功
    await dbSession.execute(
        text("DELETE FROM graphic_evidence WHERE parse_run_id = :id"), {"id": runId}
    )
    await dbSession.execute(
        text("DELETE FROM document_parse_run WHERE id = :id"), {"id": runId}
    )
    await dbSession.execute(
        text("DELETE FROM document_version WHERE id = :id"), {"id": versionId}
    )
    await dbSession.commit()

    # 删除成功：version 已消失（证明新表先删是唯一可行删除序）
    assert await _scalar(
        dbSession,
        "SELECT count(*) FROM document_version WHERE id = :id",
        {"id": versionId},
    ) == 0
