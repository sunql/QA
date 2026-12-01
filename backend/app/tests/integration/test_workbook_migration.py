"""验证迁移 0185：声明式模板配置 + 问题代码（批 2b-iii-b）。

**不变量（本测试存在的理由）**：
1. 降级到 0184 再升级 head 后，两表存在；`workbook_template` 恰 3 行
   （stamping/injection/assembly_packaging），定位词组与 V0.2 §4.1-4.3
   逐字一致，round-trip 后种子仍在（insert-if-absent：ON CONFLICT DO
   NOTHING + template_key UNIQUE 双保险）；
2. 列集合/可空性/服务端默认与 spec §数据模型逐字一致（ORM 与迁移双向
   一致的 DB 侧证据）；
3. 两个 CHECK 枚举真的生效（负例插入被 PG 拒绝）；detail 不写 = SQL NULL；
4. 全部 FK 为 **RESTRICT**（`confdeltype='r'`）——删除序红线：
   删 `document_version`/`document_parse_run` 前必须先删 `workbook_issue`。

**真的跑 alembic**（与 `test_workinstruction_migration.py` 同款理由）：
本测试问的是「迁移 DDL + 种子跑完后库里有什么」，抄一遍 SQL 证明不了
迁移本身正确。代价是短暂把测试库停在 0184，故整轮由 `try/finally`
复原到 head。

安全闸：`alembic/env.py` **只读 `DATABASE_URL`**（`TEST_DATABASE_URL`
被静默忽略），传错就会打到 prod。故 shell 出去之前强制校验库名以
`qa_metadata_test` 开头，不匹配直接失败、不执行任何 DDL。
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
_PREV_REVISION = "0184"

#: 两表列集合（与 ORM/迁移逐字一致）
_COLUMNS = {
    "workbook_template": {
        "id", "template_key", "template_name", "locate_phrases",
        "column_map", "step_band_rule", "figure_pattern", "enabled",
        "created_time", "updated_time",
    },
    "workbook_issue": {
        "id", "version_id", "parse_run_id", "block_id", "issue_code",
        "detail", "review_status", "created_time", "updated_time",
    },
}

#: 新表 FK 名（全部必须 RESTRICT）
_RESTRICT_FK_NAMES = (
    "fk_workbook_issue_version",
    "fk_workbook_issue_parse_run",
    "fk_workbook_issue_block",
)

#: 三版式种子（V0.2 §4.1-4.3 定位词组逐字）
_SEED_LOCATE_PHRASES = {
    "stamping": ["作业顺序", "图片说明", "控制重点"],
    "injection": ["操作步骤", "制品常见缺陷"],
    "assembly_packaging": ["工步内容", "工序特性规范", "控制方法", "反应计划"],
}
_SEED_TEMPLATE_NAMES = {
    "stamping": "冲压",
    "injection": "注塑",
    "assembly_packaging": "装配包装",
}
#: JSONB 占位结构（2b-iii 后续按真实样本迭代，本批不定死内部 schema）
_PLACEHOLDER_JSON = {"version": 1}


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
    """降级 0184 → 升级 head，并无论如何复原到 head。"""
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
            "VALUES ('DOC-WB-MIG', '模板迁移测试', 'SOP', 'v1.0', "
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


async def _insertIssue(dbSession: AsyncSession, versionId: int, runId: int) -> int:
    row = await dbSession.execute(
        text(
            "INSERT INTO workbook_issue (version_id, parse_run_id, issue_code) "
            "VALUES (:version_id, :run_id, 'MISSING_FIELD') RETURNING id"
        ),
        {"version_id": versionId, "run_id": runId},
    )
    issueId = int(row.scalar_one())
    await dbSession.commit()
    return issueId


@pytest.mark.asyncio
async def test_0185_round_trip_creates_tables_and_three_seeds(client, dbSession) -> None:
    """两表存在；模板恰 3 行、定位词组逐字；问题表零回填。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)

    # 新进程/新连接做的 DDL，本会话须丢掉旧快照才看得见
    await dbSession.rollback()

    # Assert 1：两表存在、问题表零回填
    for tableName in _COLUMNS:
        regclass = await _scalar(dbSession, "SELECT to_regclass(:name)", {"name": tableName})
        assert regclass == tableName, f"迁移后缺表 {tableName}"
    issueCount = await _scalar(dbSession, "SELECT count(*) FROM workbook_issue")
    assert issueCount == 0, "迁移不得回填 workbook_issue"

    # Assert 2：列集合/可空性逐表比对（information_schema 是 DB 侧真相）
    colRows = (
        await dbSession.execute(
            text(
                "SELECT table_name, column_name, is_nullable, column_default, "
                " data_type, udt_name "
                "FROM information_schema.columns "
                "WHERE table_name IN ('workbook_template','workbook_issue')"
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

    # Assert 3：服务端默认（enabled=TRUE / review_status=OPEN）+ JSONB 类型
    templateCols = byTable["workbook_template"]
    assert "true" in (templateCols["enabled"].column_default or "")
    issueCols = byTable["workbook_issue"]
    assert "OPEN" in (issueCols["review_status"].column_default or "")
    for name in ("locate_phrases", "column_map", "step_band_rule"):
        assert templateCols[name].udt_name == "jsonb", f"{name} 必须 JSONB"
    assert issueCols["detail"].udt_name == "jsonb"
    assert issueCols["detail"].is_nullable == "YES"

    # Assert 4：恰 3 行种子，template_key 集合精确匹配
    seedRows = (
        await dbSession.execute(
            text(
                "SELECT template_key, template_name, locate_phrases, "
                " column_map, step_band_rule, figure_pattern, enabled "
                "FROM workbook_template"
            )
        )
    ).all()
    assert len(seedRows) == 3, f"模板种子必须恰 3 行，实际 {len(seedRows)}"
    byKey = {row.template_key: row for row in seedRows}
    assert set(byKey) == set(_SEED_LOCATE_PHRASES), (
        f"template_key 集合与契约不一致：{sorted(byKey)}"
    )
    for key, expectedPhrases in _SEED_LOCATE_PHRASES.items():
        row = byKey[key]
        assert row.template_name == _SEED_TEMPLATE_NAMES[key]
        assert list(row.locate_phrases) == expectedPhrases, (
            f"{key} 定位词组与 V0.2 逐字不一致：{row.locate_phrases!r}"
        )
        assert dict(row.column_map) == _PLACEHOLDER_JSON, (
            f"{key} column_map 必须占位 { _PLACEHOLDER_JSON }（2b-iii 再迭代）"
        )
        assert dict(row.step_band_rule) == _PLACEHOLDER_JSON
        assert row.figure_pattern == r"图\d+", (
            f"{key} figure_pattern 默认 图\\d+，实际 {row.figure_pattern!r}"
        )
        assert row.enabled is True


@pytest.mark.asyncio
async def test_seed_insert_if_absent_survives_second_round_trip(client, dbSession) -> None:
    """insert-if-absent：再降级/升级一轮，种子仍恰 3 行；重名插入被 UNIQUE 拒绝。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    _roundTripMigration(url)  # 第二轮：种子重建 + ON CONFLICT 不炸
    await dbSession.rollback()

    count = await _scalar(dbSession, "SELECT count(*) FROM workbook_template")
    assert count == 3, f"第二轮 round-trip 后种子必须仍恰 3 行，实际 {count}"

    # template_key UNIQUE 真生效：裸插重名被 PG 拒绝（insert-if-absent 的另一半）
    with pytest.raises(IntegrityError):
        await dbSession.execute(
            text(
                "INSERT INTO workbook_template "
                "(template_key, template_name, locate_phrases, enabled) "
                "VALUES ('stamping', '冒名冲压', '[]'::jsonb, TRUE)"
            )
        )
    await dbSession.rollback()
    count = await _scalar(dbSession, "SELECT count(*) FROM workbook_template")
    assert count == 3, "UNIQUE 拒绝后种子仍恰 3 行"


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
        "0185 缺外键约束"
    )
    # asyncpg 把 "char" 列返回为 bytes（b'r'）；兼容文本/字节两种驱动形态
    assert all(row.confdeltype in ("r", b"r") for row in rows), (
        "新表 FK 必须 ON DELETE RESTRICT："
        f"{[(r.conname, r.confdeltype) for r in rows if r.confdeltype not in ('r', b'r')]}"
    )


@pytest.mark.asyncio
async def test_migration_check_constraints_enforced(client, dbSession) -> None:
    """两个 CHECK 真的生效（负例插入被 PG 拒绝）；detail 不写 = SQL NULL。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()

    versionId, runId = await _seedVersionRun(dbSession)

    # 正例 1：合法问题落库，review_status 由 server_default 落 OPEN；
    # detail 不写 = SQL NULL（none_as_null 的 DB 侧证据）
    issueId = await _insertIssue(dbSession, versionId, runId)
    status = await _scalar(
        dbSession,
        "SELECT review_status FROM workbook_issue WHERE id = :id",
        {"id": issueId},
    )
    assert status == "OPEN"
    isSqlNull = await _scalar(
        dbSession,
        "SELECT (detail IS NULL) FROM workbook_issue WHERE id = :id",
        {"id": issueId},
    )
    assert isSqlNull is True

    # 正例 1b：UNKNOWN_TEMPLATE（0186 扩展枚举）合法
    await dbSession.execute(
        text(
            "INSERT INTO workbook_issue "
            "(version_id, parse_run_id, issue_code, detail) "
            "VALUES (:version_id, :run_id, 'UNKNOWN_TEMPLATE', "
            " '{\"status\":\"UNKNOWN\"}'::jsonb)"
        ),
        {"version_id": versionId, "run_id": runId},
    )
    await dbSession.commit()

    # 负例 1：issue_code 非六类枚举 ⇒ ck_workbook_issue_code
    with pytest.raises(IntegrityError, match="ck_workbook_issue_code"):
        await dbSession.execute(
            text(
                "INSERT INTO workbook_issue "
                "(version_id, parse_run_id, issue_code) "
                "VALUES (:version_id, :run_id, 'BOGUS')"
            ),
            {"version_id": versionId, "run_id": runId},
        )
    await dbSession.rollback()

    # 负例 2：review_status 非 OPEN|RESOLVED ⇒ ck_workbook_issue_review_status
    with pytest.raises(IntegrityError, match="ck_workbook_issue_review_status"):
        await dbSession.execute(
            text(
                "INSERT INTO workbook_issue "
                "(version_id, parse_run_id, issue_code, review_status) "
                "VALUES (:version_id, :run_id, 'IMAGE_MISMATCH', 'BOGUS')"
            ),
            {"version_id": versionId, "run_id": runId},
        )
    await dbSession.rollback()

    # 正例 2：block_id 可空、detail JSONB 可写、RESOLVED 合法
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
    await dbSession.execute(
        text(
            "INSERT INTO workbook_issue "
            "(version_id, parse_run_id, block_id, issue_code, detail, review_status) "
            "VALUES (:version_id, :run_id, :block_id, 'PARAM_CONFLICT', "
            " '{\"field\":\"pressure\",\"values\":[5,8]}'::jsonb, 'RESOLVED')"
        ),
        {"version_id": versionId, "run_id": runId, "block_id": blockId},
    )
    await dbSession.commit()


@pytest.mark.asyncio
async def test_delete_order_workbook_issue_before_parents(client, dbSession) -> None:
    """删除序红线：必须先删 workbook_issue，再删 run/version。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()

    versionId, runId = await _seedVersionRun(dbSession)
    await _insertIssue(dbSession, versionId, runId)

    # 未删新表 ⇒ 删父 run 被 FK 拒绝（workbook_issue 仍引用它）
    with pytest.raises(IntegrityError, match="fk_workbook_issue_parse_run"):
        await dbSession.execute(
            text("DELETE FROM document_parse_run WHERE id = :id"), {"id": runId}
        )
    await dbSession.rollback()

    # 按删除序：workbook_issue → parse_run → version 成功
    await dbSession.execute(
        text("DELETE FROM workbook_issue WHERE parse_run_id = :id"), {"id": runId}
    )
    await dbSession.execute(
        text("DELETE FROM document_parse_run WHERE id = :id"), {"id": runId}
    )
    await dbSession.execute(
        text("DELETE FROM document_version WHERE id = :id"), {"id": versionId}
    )
    await dbSession.commit()

    assert await _scalar(
        dbSession,
        "SELECT count(*) FROM document_version WHERE id = :id",
        {"id": versionId},
    ) == 0
