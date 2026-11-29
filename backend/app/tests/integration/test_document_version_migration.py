"""验证迁移 0176：`document_version` 新表 + `document_catalog` 发布指针 + 存量回填。

**回填不变量（本测试存在的全部理由）**：
1. 迁移前已存在、**有原件**的目录（`storage_url IS NOT NULL`）必须回填一行
   初始版本（`version_no = 1`、`status = 'PUBLISHED'`、`source_key = storage_url`），
   且 `document_catalog.published_version_id` 指向该行；
2. 缺原件的目录（`storage_url IS NULL`）**不**回填，指针保持 `NULL`
   （设计决策：保留这类目录的检索能力，换版时再补原件）。

**真的跑 alembic**（与 `test_document_catalog_content_hash_unique_migration.py`
同款理由）：本测试问的是「降级到 0175 再升级到 head 之后，库里剩下什么」，
这是 alembic 运行时语义 —— 把回填 SQL 抄一遍重放证明不了迁移本身正确。
代价是它会短暂把测试库停在 0175，故整轮由 `try/finally` 复原到 head；
循环外任何断言失败都不会把库留在中间态。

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
from sqlalchemy.ext.asyncio import AsyncSession

from app.tests._pg_support import resolveTestDatabaseUrl

_BACKEND_ROOT = Path(__file__).resolve().parents[3]  # backend/
_REQUIRED_DB_PREFIX = "qa_metadata_test"
_ALEMBIC_TIMEOUT_SEC = 120
_PREV_REVISION = "0175"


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


async def _seedCatalog(
    dbSession: AsyncSession,
    *,
    documentId: str,
    storageUrl: str | None,
    contentHash: str | None = None,
) -> int:
    """造一行迁移前状态的 catalog（storage_url 决定是否应被回填）。"""
    row = await dbSession.execute(
        text(
            "INSERT INTO document_catalog "
            "(document_id, document_name, document_type, version, status, "
            " security_level, storage_url, content_hash, mime_type, file_size, "
            " effective_date, created_time, updated_time) "
            "VALUES (:document_id, :document_name, 'CONTRACT', 'v2.0', 'ACTIVE', "
            " 'L1', :storage_url, :content_hash, 'application/pdf', 4096, "
            " DATE '2026-01-01', now(), now()) "
            "RETURNING id"
        ),
        {
            "document_id": documentId,
            "document_name": f"回填测试 {documentId}",
            "storage_url": storageUrl,
            "content_hash": contentHash,
        },
    )
    catalogId = int(row.scalar_one())
    await dbSession.commit()
    return catalogId


@pytest.mark.asyncio
async def test_migration_backfill_seeds_initial_version(client, dbSession) -> None:
    """有原件 ⇒ 回填 v1 PUBLISHED + 指针；缺原件 ⇒ 无版本行、指针 NULL。"""
    url = resolveTestDatabaseUrl()
    # Arrange：先按 **迁移前** 形状造数（catalog 已存在，document_version 未存在）
    withStorageHash = "a" * 64
    withStorageId = await _seedCatalog(
        dbSession, documentId="DOC-BF-WITH", storageUrl="s3://bucket/typed/obj",
        contentHash=withStorageHash,
    )
    noStorageId = await _seedCatalog(
        dbSession, documentId="DOC-BF-WITHOUT", storageUrl=None,
    )

    try:
        # Act：降级到 0175（撤表与指针）→ 升级 head（触发回填）
        _alembic(url, "downgrade", _PREV_REVISION)
        _alembic(url, "upgrade", "head")
    finally:
        # 无论断言是否失败都把库复原到 head（幂等）
        _alembic(url, "upgrade", "head")

    # 新进程/新连接做的 DDL，本会话须丢掉旧快照才看得见
    await dbSession.rollback()

    # Assert 1：有原件的目录回填了且指针指向该行
    version = (
        await dbSession.execute(
            text(
                "SELECT v.id, v.version_no, v.version_label, v.status, "
                "       v.source_key, v.sha256, v.mime_type, v.file_size, "
                "       v.effective_at, v.created_by, c.published_version_id "
                "FROM document_version v "
                "JOIN document_catalog c ON c.id = v.catalog_id "
                "WHERE c.id = :catalog_id"
            ),
            {"catalog_id": withStorageId},
        )
    ).one()
    assert version.version_no == 1
    assert version.version_label == "v2.0"  # 回填沿用 catalog.version 标签
    assert version.status == "PUBLISHED"
    assert version.source_key == "s3://bucket/typed/obj"
    assert version.sha256 == withStorageHash
    assert version.mime_type == "application/pdf"
    assert version.file_size == 4096
    assert version.created_by == "migration-backfill"
    assert version.effective_at.isoformat() == "2026-01-01"
    assert version.published_version_id == version.id

    # Assert 2：缺原件的目录不回填，指针保持 NULL（保留检索能力）
    noStorageVersionCount = (
        await dbSession.execute(
            text("SELECT count(*) FROM document_version WHERE catalog_id = :c"),
            {"c": noStorageId},
        )
    ).scalar_one()
    assert noStorageVersionCount == 0
    noStoragePointer = (
        await dbSession.execute(
            text("SELECT published_version_id FROM document_catalog WHERE id = :c"),
            {"c": noStorageId},
        )
    ).scalar_one()
    assert noStoragePointer is None

    # Assert 3：全局不变量 —— 有原件的目录不存在「无版本行」的孤儿
    orphanCount = (
        await dbSession.execute(
            text(
                "SELECT count(*) FROM document_catalog c "
                "WHERE c.storage_url IS NOT NULL "
                "AND NOT EXISTS ("
                "  SELECT 1 FROM document_version v WHERE v.catalog_id = c.id"
                ")"
            )
        )
    ).scalar_one()
    assert orphanCount == 0
