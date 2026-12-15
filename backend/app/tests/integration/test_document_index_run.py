"""验证迁移 0188：`document_index_run`（批 3a 版本化向量数据底座）。

**不变量（本测试存在的理由）**：
1. 降级到 0187 再升级 head 后表存在；TRUNCATE 后 round-trip 重新迁移，
   迁移后批次行可正常插入（本表无种子，比字典批简单——插入即证建表正确）；
2. 列集合/可空性/服务端默认与设计 §数据模型逐字一致（ORM 与迁移双向
   一致的 DB 侧证据）；
3. `state` CHECK 真的生效（负例插入被 PG 拒绝）；`(version_id, run_no)`
   UNIQUE 真的生效（同版本重 run_no 被 PG 拒绝）；
4. 两个 FK 为 **RESTRICT**（`confdeltype='r'`）——删除序红线：删
   `document_version`/`document_parse_run` 前必须先删 `document_index_run`；
5. `deleteDocument` 级联序已补 index_run 跳：带批次行的文档 DELETE 204，
   index_run 随 run/version 一起清空（缺这跳 ⇒ FK RESTRICT 恒 500）。

**真的跑 alembic**（与 `test_workbook_migration.py` 同款理由）：
本测试问的是「迁移 DDL 跑完后库里有什么」，抄一遍 SQL 证明不了迁移本身
正确。代价是短暂把测试库停在 0187，故整轮由 `try/finally` 复原到 head。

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

from app.domain.document_pipeline_models import (
    DocumentIndexRun,
    DocumentParseRun,
    DocumentVersion,
)
from app.tests._pg_support import resolveTestDatabaseUrl

_BACKEND_ROOT = Path(__file__).resolve().parents[3]  # backend/
_REQUIRED_DB_PREFIX = "qa_metadata_test"
_ALEMBIC_TIMEOUT_SEC = 120
_PREV_REVISION = "0187"

#: 列集合（与 ORM/迁移逐字一致）
#:
#: P1-07（0214）新增 ``embedding_model`` / ``embedding_dimension``：
#: 记录「建这批向量时**实际**用的 embedding 模型身份」——此前 ``model_id``
#: 写的是 env 默认模型名，索引行无法判定归属哪个模型 ⇒ 换版后旧索引会被
#: 静默混用（见 ``Harness/changes/2026-12-15-p1-07-batch2/baseline.md`` Q5）。
#: 两列**可空** ⇒ 存量行保持 NULL（身份未知，读取侧按既定口径放行并登记重建债）。
_COLUMNS = {
    "id", "version_id", "parse_run_id", "run_no", "model_id", "chunk_profile",
    "expected_count", "written_count", "state", "error_code",
    "created_time", "updated_time",
    "embedding_model", "embedding_dimension",
}

#: 新表 FK 名（全部必须 RESTRICT）
_RESTRICT_FK_NAMES = (
    "fk_document_index_run_version",
    "fk_document_index_run_parse_run",
)

#: 合法状态机（CHECK 逐字）
_LEGAL_STATES = ("PENDING", "WRITING", "WRITTEN", "FAILED")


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
    if result.returncode != 0:
        raise RuntimeError(
            f"alembic {' '.join(args)} 失败（rc={result.returncode}）："
            f"{result.stderr[-2000:]}"
        )
    return result.stdout


def _roundTripMigration(url: str) -> None:
    """降级 0187 → 升级 head，并无论如何复原到 head。"""
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")


async def _scalar(dbSession: AsyncSession, sql: str, params: dict | None = None) -> object:
    result = await dbSession.execute(text(sql), params or {})
    return result.scalar_one()


async def _seedVersionRun(dbSession: AsyncSession) -> tuple[int, int]:
    """造一行 catalog + PUBLISHED version + READY run，返回 (versionId, runId)。"""
    catalogRow = await dbSession.execute(
        text(
            "INSERT INTO document_catalog "
            "(document_id, document_name, document_type, version, status, "
            " security_level, storage_url, mime_type, file_size, "
            " effective_date, created_time, updated_time) "
            "VALUES ('DOC-IDX-MIG', '向量批次迁移测试', 'SOP', 'v1.0', "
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


async def _insertIndexRun(
    dbSession: AsyncSession, versionId: int, runId: int, runNo: int = 1,
) -> int:
    row = await dbSession.execute(
        text(
            "INSERT INTO document_index_run "
            "(version_id, parse_run_id, run_no, model_id, chunk_profile) "
            "VALUES (:version_id, :run_id, :run_no, 'bge-m3', 'default-v1') "
            "RETURNING id"
        ),
        {"version_id": versionId, "run_id": runId, "run_no": runNo},
    )
    indexRunId = int(row.scalar_one())
    await dbSession.commit()
    return indexRunId


@pytest.mark.asyncio
async def test_0188_round_trip_creates_table_and_accepts_rows(client, dbSession) -> None:
    """表存在、列集合逐字一致、服务端默认正确；round-trip 后行可插入。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()

    # Assert 1：表存在
    regclass = await _scalar(
        dbSession, "SELECT to_regclass(:name)", {"name": "document_index_run"}
    )
    assert regclass == "document_index_run", "迁移后缺表 document_index_run"

    # Assert 2：列集合/可空性逐字比对（information_schema 是 DB 侧真相）
    colRows = (
        await dbSession.execute(
            text(
                "SELECT column_name, is_nullable, column_default, udt_name "
                "FROM information_schema.columns "
                "WHERE table_name = 'document_index_run'"
            )
        )
    ).all()
    byName = {row.column_name: row for row in colRows}
    assert set(byName) == _COLUMNS, (
        f"列集合与契约不一致：{sorted(set(byName) ^ _COLUMNS)}"
    )

    # Assert 3：服务端默认（counts=0 / state=PENDING）+ 可空性
    assert "0" in (byName["expected_count"].column_default or "")
    assert "0" in (byName["written_count"].column_default or "")
    assert "PENDING" in (byName["state"].column_default or "")
    assert byName["error_code"].is_nullable == "YES"
    assert byName["state"].is_nullable == "NO"

    # Assert 4：本表无种子——TRUNCATE 后 round-trip 重新迁移，行可插入
    count = await _scalar(dbSession, "SELECT count(*) FROM document_index_run")
    assert count == 0, "迁移不得回填 document_index_run"
    versionId, runId = await _seedVersionRun(dbSession)
    indexRunId = await _insertIndexRun(dbSession, versionId, runId)
    state = await _scalar(
        dbSession,
        "SELECT state FROM document_index_run WHERE id = :id",
        {"id": indexRunId},
    )
    assert state == "PENDING", "state 不写时须由 server_default 落 PENDING"


@pytest.mark.asyncio
async def test_migration_check_and_unique_enforced(client, dbSession) -> None:
    """state CHECK 负例被拒；(version_id, run_no) UNIQUE 负例被拒。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()

    versionId, runId = await _seedVersionRun(dbSession)

    # 正例：四个合法状态全部落库
    for seq, legalState in enumerate(_LEGAL_STATES, start=1):
        await dbSession.execute(
            text(
                "INSERT INTO document_index_run "
                "(version_id, parse_run_id, run_no, model_id, chunk_profile, "
                " expected_count, written_count, state, error_code) "
                "VALUES (:version_id, :run_id, :run_no, 'bge-m3', 'default-v1', "
                " 8, 8, :state, :error_code)"
            ),
            {
                "version_id": versionId, "run_id": runId, "run_no": seq,
                "state": legalState,
                "error_code": "EMBED_TIMEOUT" if legalState == "FAILED" else None,
            },
        )
        await dbSession.commit()

    # 负例 1：state 非枚举 ⇒ ck_document_index_run_state
    with pytest.raises(IntegrityError, match="ck_document_index_run_state"):
        await dbSession.execute(
            text(
                "INSERT INTO document_index_run "
                "(version_id, parse_run_id, run_no, model_id, chunk_profile, state) "
                "VALUES (:version_id, :run_id, 99, 'bge-m3', 'default-v1', 'BOGUS')"
            ),
            {"version_id": versionId, "run_id": runId},
        )
    await dbSession.rollback()

    # 负例 2：同版本重 run_no ⇒ uq_document_index_run_no
    with pytest.raises(IntegrityError, match="uq_document_index_run_no"):
        await dbSession.execute(
            text(
                "INSERT INTO document_index_run "
                "(version_id, parse_run_id, run_no, model_id, chunk_profile) "
                "VALUES (:version_id, :run_id, 1, 'bge-m3', 'default-v1')"
            ),
            {"version_id": versionId, "run_id": runId},
        )
    await dbSession.rollback()


@pytest.mark.asyncio
async def test_migration_fks_are_restrict(client, dbSession) -> None:
    """两个 FK 必须 ON DELETE RESTRICT（confdeltype='r'）。"""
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
        "0188 缺外键约束"
    )
    # asyncpg 把 "char" 列返回为 bytes（b'r'）；兼容文本/字节两种驱动形态
    assert all(row.confdeltype in ("r", b"r") for row in rows), (
        "新表 FK 必须 ON DELETE RESTRICT："
        f"{[(r.conname, r.confdeltype) for r in rows if r.confdeltype not in ('r', b'r')]}"
    )


@pytest.mark.asyncio
async def test_delete_order_index_run_before_parents(client, dbSession) -> None:
    """删除序红线（直接构造行）：必须先删 index_run，再删 run/version。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)
    await dbSession.rollback()

    versionId, runId = await _seedVersionRun(dbSession)
    await _insertIndexRun(dbSession, versionId, runId)

    # 未删新表 ⇒ 删父 run 被 FK 拒绝（index_run 仍引用它）
    with pytest.raises(IntegrityError, match="fk_document_index_run_parse_run"):
        await dbSession.execute(
            text("DELETE FROM document_parse_run WHERE id = :id"), {"id": runId}
        )
    await dbSession.rollback()

    # （version 侧的 RESTRICT 由 test_migration_fks_are_restrict 的
    # confdeltype='r' 钉住——version 直删会先撞 parse_run 的 FK，链上
    # parse_run 先于 version，故这里不重复断言 version 直删负例。）

    # 按删除序：index_run → parse_run → version 成功
    await dbSession.execute(
        text("DELETE FROM document_index_run WHERE parse_run_id = :id"), {"id": runId}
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
        "SELECT count(*) FROM document_index_run WHERE version_id = :id",
        {"id": versionId},
    ) == 0


@pytest.mark.asyncio
async def test_delete_document_cascades_index_run(
    client, dbSession: AsyncSession
) -> None:
    """version 绑定行：带批次行的文档 DELETE 204，index_run 随级联清空。"""
    create = await client.post(
        "/api/v1/documents",
        json={
            "documentId": "DOC-IDX-DEL",
            "documentName": "待删除-向量批次",
            "documentType": "SOP",
        },
    )
    assert create.status_code == 201, create.text
    docId = create.json()["id"]

    version = DocumentVersion(
        catalog_id=docId, version_no=1, version_label="v1.0",
        source_key="s3://bucket/typed/obj", status="PUBLISHED",
    )
    dbSession.add(version)
    await dbSession.flush()
    run = DocumentParseRun(
        version_id=version.id, run_no=1, parser_name="openpyxl",
        parser_config_hash="abc123", quality_status="READY",
    )
    dbSession.add(run)
    await dbSession.flush()
    dbSession.add(DocumentIndexRun(
        version_id=version.id, parse_run_id=run.id, run_no=1,
        model_id="bge-m3", chunk_profile="default-v1",
        expected_count=8, written_count=8, state="WRITTEN",
    ))
    await dbSession.commit()

    response = await client.delete(f"/api/v1/documents/{docId}")
    assert response.status_code == 204, response.text
    assert (await client.get(f"/api/v1/documents/{docId}")).status_code == 404

    # index_run / 解析产物 / 版本全部清空（缺 index_run 跳 ⇒ FK RESTRICT 500）
    remaining = await _scalar(
        dbSession,
        "SELECT count(*) FROM document_index_run "
        "WHERE version_id IN (SELECT id FROM document_version "
        "WHERE catalog_id = :cid)",
        {"cid": docId},
    )
    assert remaining == 0, "document_index_run 未级联删除"
    assert await _scalar(
        dbSession, "SELECT count(*) FROM document_parse_run WHERE version_id = :id",
        {"id": version.id},
    ) == 0
    assert await _scalar(
        dbSession, "SELECT count(*) FROM document_version WHERE id = :id",
        {"id": version.id},
    ) == 0
