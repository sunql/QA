"""验证迁移 0178：`retrieval_eval_run` 新表。

**不变量（本测试存在的理由）**：
1. 降级到 0177 后该表不存在，升级 head 后存在且为空（纯新建、零回填）；
2. JSONB `metrics` / NULL 的 `failures` 与布尔 `passed` 真能落库并读回；
3. `run_at` 为 timezone-aware（快照时间口径）。

**真的跑 alembic**（与 `test_document_parse_migration.py` 同款理由）：
本测试问的是「迁移 DDL 跑完后库里有什么」，抄一遍 SQL 证明不了迁移本身正确。
代价是短暂把测试库停在 0177，故整轮由 `try/finally` 复原到 head。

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
_PREV_REVISION = "0177"
_TABLE = "retrieval_eval_run"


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


async def _scalar(
    dbSession: AsyncSession, sql: str, params: dict | None = None
) -> object:
    result = await dbSession.execute(text(sql), params or {})
    return result.scalar_one()


@pytest.mark.asyncio
async def test_migration_round_trip_creates_empty_table(client, dbSession) -> None:
    """表存在、零回填；downgrade 真的把它删掉（对称迁移）。"""
    url = resolveTestDatabaseUrl()
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        await dbSession.rollback()
        absent = await _scalar(
            dbSession, "SELECT to_regclass(:name)", {"name": _TABLE}
        )
        assert absent is None, f"downgrade 0177 后 {_TABLE} 应不存在"

        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")

    # 新进程/新连接做的 DDL，本会话须丢掉旧快照才看得见
    await dbSession.rollback()

    present = await _scalar(
        dbSession, "SELECT to_regclass(:name)", {"name": _TABLE}
    )
    assert present == _TABLE, f"迁移后缺表 {_TABLE}"

    # 纯新建、零回填
    rowCount = await _scalar(dbSession, f"SELECT count(*) FROM {_TABLE}")
    assert rowCount == 0, f"0178 不得回填 {_TABLE}"


@pytest.mark.asyncio
async def test_migration_jsonb_and_boolean_columns_usable(
    client, dbSession,
) -> None:
    """JSONB / 布尔 / timestamptz 列由迁移建出且可写可读。"""
    url = resolveTestDatabaseUrl()
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")
    await dbSession.rollback()

    await dbSession.execute(
        text(
            "INSERT INTO retrieval_eval_run "
            "(run_at, golden_version, git_sha, case_count, corpus_doc_count, "
            " metrics, passed, failures, duration_ms) "
            "VALUES (now(), 1, 'deadbeef', 12, 40, "
            " '{\"recall_at_5\": 0.91, \"mrr\": 0.77}'::jsonb, true, NULL, 1234)"
        )
    )
    await dbSession.commit()

    row = (
        await dbSession.execute(
            text(
                "SELECT metrics->>'recall_at_5' AS recall, passed, "
                " duration_ms, failures, git_sha, "
                " (run_at AT TIME ZONE 'UTC') IS NOT NULL AS run_at_ok "
                "FROM retrieval_eval_run"
            )
        )
    ).one()
    assert row.recall == "0.91"
    assert row.passed is True
    assert row.duration_ms == 1234
    assert row.failures is None
    assert row.git_sha == "deadbeef"
    assert row.run_at_ok is True
