"""验证迁移 0201：`data_permission_grant` + `data_source.table_acl_enabled`。

**不变量（本测试存在的理由）**：

1. 新表四列唯一约束之外，``table_name IS NULL``（全表授权）必须由**部分唯一索引**
   ``uq_data_permission_scope_null`` 兜住 —— PG 的普通 UNIQUE 把 NULL 当互不相等，
   没有这条索引，「全表授权」可重复插入 N 行，set-replace 写路径的幂等性就丢了。
2. ``subject_type`` 只接受 USER/ROLE/ORGANIZATION（与 ``GrantSubjectType`` 一致）。
3. ``table_acl_enabled`` 非空且服务端默认 false ⇒ 上线零行为变化（灰度开关）。
4. 降级对称：回 0200 后表与列都消失，重新升级可复原。

**真的跑 alembic**（与 ``test_pdf_engine_migration.py`` 同款理由）：本测试问的是
「迁移 DDL 跑完后库里有什么」，抄一遍 SQL 证明不了迁移本身正确。代价是短暂把
测试库停在 0200，故整轮由 ``try/finally`` 复原到 head。

安全闸：``alembic/env.py`` **只读 `DATABASE_URL`**（`TEST_DATABASE_URL` 被静默
忽略），传错就会打到 prod。故 shell 出去之前强制校验库名以 ``qa_metadata_test``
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
_PREV_REVISION = "0200"

_TABLE = "data_permission_grant"
_EXPECTED_COLUMNS = {
    "id",
    "subject_type",
    "subject_id",
    "datasource_id",
    "table_name",
    "created_time",
    "updated_time",
}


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
    """降级 0200 → 升级 head，并无论如何复原到 head。"""
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")


async def _scalar(dbSession: AsyncSession, sql: str, params: dict | None = None) -> object:
    result = await dbSession.execute(text(sql), params or {})
    return result.scalar_one()


async def _seedDatasource(dbSession: AsyncSession) -> int:
    """造一行 data_source（授权表 FK 依赖它），返回 id。"""
    row = await dbSession.execute(
        text(
            "INSERT INTO data_source "
            "(name, type, host, port, database_name, username, password_encrypted, "
            " is_active, is_default, created_time, updated_time) "
            "VALUES ('DS-DATA-PERM-MIG', 'oracle', 'localhost', 1521, 'THBI', "
            " 'qa_user', 'enc', true, false, now(), now()) "
            "RETURNING id"
        )
    )
    datasourceId = int(row.scalar_one())
    await dbSession.commit()
    return datasourceId


async def _insertGrant(
    dbSession: AsyncSession,
    datasourceId: int,
    *,
    subjectType: str = "USER",
    subjectId: int = 1,
    tableName: str | None = "PORDER",
) -> int:
    row = await dbSession.execute(
        text(
            "INSERT INTO data_permission_grant "
            "(subject_type, subject_id, datasource_id, table_name) "
            "VALUES (:subject_type, :subject_id, :datasource_id, :table_name) "
            "RETURNING id"
        ),
        {
            "subject_type": subjectType,
            "subject_id": subjectId,
            "datasource_id": datasourceId,
            "table_name": tableName,
        },
    )
    grantId = int(row.scalar_one())
    await dbSession.commit()
    return grantId


@pytest.mark.asyncio
async def test_0201_upgrade_creates_table_columns_and_constraints(client, dbSession) -> None:
    """round-trip 后：表/列存在；CHECK 拒绝非法主体；两个范围唯一性各就各位。"""
    url = resolveTestDatabaseUrl()
    _roundTripMigration(url)

    # 新进程/新连接做的 DDL，本会话须丢掉旧快照才看得见
    await dbSession.rollback()

    # Assert 1：data_source.table_acl_enabled 由迁移建出，非空、默认 false
    columnRows = (
        await dbSession.execute(
            text(
                "SELECT table_name, column_name, is_nullable, column_default "
                "FROM information_schema.columns "
                "WHERE table_name IN ('data_source', 'data_permission_grant')"
            )
        )
    ).all()

    aclColumn = [
        row for row in columnRows
        if row.table_name == "data_source" and row.column_name == "table_acl_enabled"
    ]
    assert len(aclColumn) == 1, "0201 缺 data_source.table_acl_enabled"
    assert aclColumn[0].is_nullable == "NO"
    assert "false" in (aclColumn[0].column_default or "").lower()

    grantColumns = {
        row.column_name for row in columnRows if row.table_name == _TABLE
    }
    assert grantColumns == _EXPECTED_COLUMNS, (
        f"0201 的 {_TABLE} 列集合不符：{sorted(grantColumns)}"
    )

    # Assert 2：服务端默认 false——不显式写该列时落 false（灰度开关零行为变化）
    datasourceId = await _seedDatasource(dbSession)
    aclEnabled = await _scalar(
        dbSession,
        "SELECT table_acl_enabled FROM data_source WHERE id = :id",
        {"id": datasourceId},
    )
    assert aclEnabled is False

    # Assert 3：普通唯一约束覆盖 (subject, ds, table_name) 非空行
    await _insertGrant(dbSession, datasourceId, tableName="PORDER")
    with pytest.raises(IntegrityError, match="uq_data_permission_scope"):
        await dbSession.execute(
            text(
                "INSERT INTO data_permission_grant "
                "(subject_type, subject_id, datasource_id, table_name) "
                "VALUES ('USER', 1, :datasource_id, 'PORDER')"
            ),
            {"datasource_id": datasourceId},
        )
    await dbSession.rollback()

    # Assert 4：部分唯一索引覆盖 table_name IS NULL（全表授权）——普通 UNIQUE
    # 对 NULL 不互斥，缺这条索引则同一主体可插入 N 行全表授权
    firstFullId = await _insertGrant(dbSession, datasourceId, subjectId=2, tableName=None)
    assert firstFullId > 0
    with pytest.raises(IntegrityError, match="uq_data_permission_scope_null"):
        await dbSession.execute(
            text(
                "INSERT INTO data_permission_grant "
                "(subject_type, subject_id, datasource_id, table_name) "
                "VALUES ('USER', 2, :datasource_id, NULL)"
            ),
            {"datasource_id": datasourceId},
        )
    await dbSession.rollback()

    # Assert 5：CHECK 只接受 USER/ROLE/ORGANIZATION
    with pytest.raises(IntegrityError, match="ck_data_permission_subject_type"):
        await dbSession.execute(
            text(
                "INSERT INTO data_permission_grant "
                "(subject_type, subject_id, datasource_id, table_name) "
                "VALUES ('BOGUS', 1, :datasource_id, 'PORDER')"
            ),
            {"datasource_id": datasourceId},
        )
    await dbSession.rollback()

    # Assert 6：datasource_id 物理 FK + ON DELETE CASCADE（删源即清授权）
    # 用独立 subject_id：Assert 3 的正例行已提交，复用 (USER, 1) 会撞普通唯一约束。
    await _insertGrant(dbSession, datasourceId, subjectId=3, tableName="PORDER")
    before = await _scalar(
        dbSession,
        "SELECT count(*) FROM data_permission_grant WHERE datasource_id = :id",
        {"id": datasourceId},
    )
    assert int(before) >= 1
    await dbSession.execute(
        text("DELETE FROM data_source WHERE id = :id"), {"id": datasourceId}
    )
    await dbSession.commit()
    after = await _scalar(
        dbSession,
        "SELECT count(*) FROM data_permission_grant WHERE datasource_id = :id",
        {"id": datasourceId},
    )
    assert int(after) == 0, "删数据源未级联清 data_permission_grant"


@pytest.mark.asyncio
async def test_0201_downgrade_drops_table_and_column(client, dbSession) -> None:
    """降级侧 round-trip：回 0200 后表与列都消失，升级可复原。"""
    url = resolveTestDatabaseUrl()
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        await dbSession.rollback()

        tableExists = await _scalar(
            dbSession, "SELECT to_regclass('public.data_permission_grant') IS NOT NULL"
        )
        assert tableExists is False, "0201 降级后 data_permission_grant 仍存在"

        columnCount = await _scalar(
            dbSession,
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'data_source' AND column_name = 'table_acl_enabled'",
        )
        assert int(columnCount) == 0, "0201 降级后 data_source.table_acl_enabled 仍存在"
    finally:
        await dbSession.rollback()
        _alembic(url, "upgrade", "head")
