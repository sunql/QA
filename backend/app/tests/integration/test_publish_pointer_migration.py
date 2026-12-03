"""验证迁移 0190：catalog 发布批次指针 + index_run 状态机六值（批 3b Task 2）。

**不变量（本测试存在的理由）**：
1. 迁移后 `document_catalog.published_index_run_id` 列存在（BIGINT NULL）+
   FK `fk_document_catalog_published_index_run` 为 **RESTRICT**（confdeltype='r'）；
2. `document_index_run.state` CHECK 扩为六值：`VERIFIED`/`RETIRED` 可插、
   第七值被 PG 拒绝；ORM `INDEX_RUN_STATE_CHECK` 与迁移字符串**逐字对称**
   （0188/0189 CHECK 两处同步坑——批 3b Task 3 顾虑 3）；
3. round-trip 含 0189 哨兵 NULL 行分支：0190 的 downgrade **不动 0189 语义**，
   NULL 溯源行 round-trip（head → 0189 → head）全程存活（终审 M6）；
4. `deleteDocument` 级联序：删 index_run 前先清 `catalog.published_index_run_id`
   指针（RESTRICT FK 在 catalog 上指向 index_run，照 `published_version_id`
   先清先例）——有指针的文档 DELETE 204 而非 500；
5. FK RESTRICT 直删负例：catalog 指着某 run 时直删该 run 被拒；先清指针则成功。

**真的跑 alembic**（与 `test_document_index_run.py` 同款理由）：本测试问的是
「迁移 DDL 跑完后库里有什么」，抄一遍 SQL 证明不了迁移本身正确。round-trip
终点是 **0189**（不是 0187）：0190 的 downgrade 不应触发 0189 的哨兵行清理
语义，NULL 行必须活着回到 head。

安全闸：`alembic/env.py` 只读 `DATABASE_URL`，`_alembic`（复用
`test_document_index_run`）执行前强制校验库名以 `qa_metadata_test` 开头。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_index_models import INDEX_RUN_STATE_CHECK
from app.tests._pg_support import resolveTestDatabaseUrl
from app.tests.integration.test_document_index_run import _alembic

_BACKEND_ROOT = Path(__file__).resolve().parents[3]  # backend/
_PREV_REVISION = "0189"  # round-trip 终点：不动 0189 哨兵语义（终审 M6）

_MIGRATION_FILE = (
    _BACKEND_ROOT / "alembic" / "versions" / "0190_publish_pointer_and_states.py"
)

#: 六值状态机（CHECK 逐字；0190 后合法全集）
_LEGAL_STATES_SIX = (
    "PENDING", "WRITING", "WRITTEN", "VERIFIED", "RETIRED", "FAILED",
)


async def _scalar(dbSession: AsyncSession, sql: str, params: dict | None = None) -> object:
    result = await dbSession.execute(text(sql), params or {})
    return result.scalar_one()


def _roundTripTo(url: str, revision: str) -> None:
    """降级到 revision → 升级 head，并无论如何复原到 head。"""
    try:
        _alembic(url, "downgrade", revision)
        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")


async def _seedCatalogAndRun(dbSession: AsyncSession) -> tuple[int, int, int]:
    """造 catalog + version + parse_run + WRITTEN index_run，返回 (catalogId, versionId, runId)。"""
    catalogRow = await dbSession.execute(
        text(
            "INSERT INTO document_catalog "
            "(document_id, document_name, document_type, version, status, "
            " security_level, storage_url, mime_type, file_size, "
            " effective_date, created_time, updated_time) "
            "VALUES ('DOC-PUB-PTR', '发布指针迁移测试', 'SOP', 'v1.0', "
            " 'ACTIVE', 'L1', 's3://bucket/typed/obj', "
            " 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', "
            " 4096, DATE '2026-01-01', now(), now()) "
            "RETURNING id"
        )
    )
    catalogId = int(catalogRow.scalar_one())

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

    runRow = await dbSession.execute(
        text(
            "INSERT INTO document_parse_run "
            "(version_id, run_no, parser_name, parser_config_hash, quality_status) "
            "VALUES (:version_id, 1, 'openpyxl', 'abc123', 'READY') "
            "RETURNING id"
        ),
        {"version_id": versionId},
    )
    parseRunId = int(runRow.scalar_one())

    runRow = await dbSession.execute(
        text(
            "INSERT INTO document_index_run "
            "(version_id, parse_run_id, run_no, model_id, chunk_profile, "
            " expected_count, written_count, state) "
            "VALUES (:version_id, :parse_run_id, 1, 'bge-m3', 'default-v1', 8, 8, 'WRITTEN') "
            "RETURNING id"
        ),
        {"version_id": versionId, "parse_run_id": parseRunId},
    )
    indexRunId = int(runRow.scalar_one())
    await dbSession.commit()
    return catalogId, versionId, indexRunId


# ---------------------------------------------------------------------------
# (1) 迁移后 catalog 新列存在 + FK RESTRICT + CHECK 六值正/负例 + 逐字对称
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_0190_adds_pointer_column_and_extends_state_check(
    client, dbSession
) -> None:
    """catalog 新列存在 + confdeltype='r'；CHECK 六值 VERIFIED/RETIRED 可插、第七值拒绝。"""
    url = resolveTestDatabaseUrl()
    _roundTripTo(url, _PREV_REVISION)
    await dbSession.rollback()

    # Assert 1：catalog 新列存在（BIGINT、可空、无 server_default）
    col = (
        await dbSession.execute(
            text(
                "SELECT data_type, is_nullable, column_default "
                "FROM information_schema.columns "
                "WHERE table_name = 'document_catalog' "
                "AND column_name = 'published_index_run_id'"
            )
        )
    ).one_or_none()
    assert col is not None, "0190 未给 document_catalog 加 published_index_run_id 列"
    assert col.data_type == "bigint", f"指针列类型须 bigint，实为 {col.data_type}"
    assert col.is_nullable == "YES", "指针列必须可空（NULL = 尚无已验证批次）"
    assert col.column_default is None, "指针列不得有 server_default"

    # Assert 2：FK 存在且 confdeltype='r'（RESTRICT）
    fkRow = (
        await dbSession.execute(
            text(
                "SELECT confdeltype FROM pg_constraint "
                "WHERE conname = 'fk_document_catalog_published_index_run' "
                "AND contype = 'f'"
            )
        )
    ).one_or_none()
    assert fkRow is not None, "0190 缺 FK fk_document_catalog_published_index_run"
    # asyncpg 把 "char" 列返回为 bytes（b'r'）；兼容文本/字节两种驱动形态
    assert fkRow.confdeltype in ("r", b"r"), (
        f"指针 FK 必须 ON DELETE RESTRICT，confdeltype={fkRow.confdeltype!r}"
    )

    # Assert 3：ORM 常量与迁移字符串逐字对称（0188/0189 两处同步坑）
    migrationSource = _MIGRATION_FILE.read_text(encoding="utf-8")
    match = re.search(r"(state IN \([^)]*\))", migrationSource)
    assert match is not None, "0190 迁移源码中找不到 state CHECK 字符串"
    assert match.group(1) == INDEX_RUN_STATE_CHECK, (
        "ORM INDEX_RUN_STATE_CHECK 与迁移 0190 的 CHECK 字符串不逐字对称："
        f"ORM={INDEX_RUN_STATE_CHECK!r} 迁移={match.group(1)!r}"
    )
    for legalState in _LEGAL_STATES_SIX:
        assert legalState in INDEX_RUN_STATE_CHECK, f"CHECK 缺状态 {legalState}"

    # Assert 4：六值正例——VERIFIED / RETIRED 可插（哨兵行：溯源列 NULL）
    for seq, state in enumerate(("VERIFIED", "RETIRED"), start=1):
        row = await dbSession.execute(
            text(
                "INSERT INTO document_index_run "
                "(version_id, parse_run_id, run_no, model_id, chunk_profile, "
                " expected_count, written_count, state) "
                "VALUES (NULL, NULL, :run_no, 'bge-m3', 'default-v1', 8, 8, :state) "
                "RETURNING id"
            ),
            {"run_no": 100 + seq, "state": state},
        )
        assert int(row.scalar_one()) > 0
        await dbSession.commit()

    # Assert 5：第七值负例——非六值枚举被 ck_document_index_run_state 拒绝
    with pytest.raises(IntegrityError, match="ck_document_index_run_state"):
        await dbSession.execute(
            text(
                "INSERT INTO document_index_run "
                "(version_id, parse_run_id, run_no, model_id, chunk_profile, state) "
                "VALUES (NULL, NULL, 999, 'bge-m3', 'default-v1', 'BOGUS')"
            )
        )
    await dbSession.rollback()


# ---------------------------------------------------------------------------
# (2) round-trip 含 0189 哨兵 NULL 行分支（终审 M6）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_0190_round_trip_preserves_0189_sentinel_null_rows(
    client, dbSession
) -> None:
    """head → 0189 → head：0190 downgrade 不动 0189 语义，NULL 溯源行全程存活。"""
    url = resolveTestDatabaseUrl()
    # Arrange：head 上造一行哨兵（NULL 溯源）+ 一行真溯源，state 取 0189 就合法的值
    sentinel = await dbSession.execute(
        text(
            "INSERT INTO document_index_run "
            "(version_id, parse_run_id, run_no, model_id, chunk_profile, state) "
            "VALUES (NULL, NULL, 201, 'bge-m3', 'default-v1', 'WRITTEN') "
            "RETURNING id"
        )
    )
    sentinelId = int(sentinel.scalar_one())
    catalogId, versionId, boundRunId = await _seedCatalogAndRun(dbSession)
    await dbSession.commit()

    # Act：round-trip 到 0189 再回 head（0190 downgrade 会跑）
    _roundTripTo(url, _PREV_REVISION)
    await dbSession.rollback()

    # Assert：两行都在（NULL 行未被 0190 downgrade 误清 = 不动 0189 语义）
    sentinelBack = await _scalar(
        dbSession,
        "SELECT count(*) FROM document_index_run "
        "WHERE id = :id AND version_id IS NULL AND parse_run_id IS NULL",
        {"id": sentinelId},
    )
    assert sentinelBack == 1, "round-trip 后 0189 哨兵 NULL 行丢失（0190 downgrade 越权清理）"
    boundBack = await _scalar(
        dbSession,
        "SELECT count(*) FROM document_index_run WHERE id = :id",
        {"id": boundRunId},
    )
    assert boundBack == 1, "round-trip 后真溯源批次行丢失"
    # 下游行未被波及
    assert await _scalar(
        dbSession, "SELECT count(*) FROM document_version WHERE id = :id",
        {"id": versionId},
    ) == 1
    assert await _scalar(
        dbSession, "SELECT count(*) FROM document_catalog WHERE id = :id",
        {"id": catalogId},
    ) == 1


# ---------------------------------------------------------------------------
# (3) deleteDocument 级联序：有指针的 catalog DELETE 204 而非 500
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_document_clears_published_pointer_before_index_run(
    client, dbSession
) -> None:
    """catalog.published_index_run_id 指着待删 run 时 DELETE 必须 204（先清指针再删）。"""
    # Arrange：经 API 建文档 + 直插 version/run/index_run + 落发布指针
    create = await client.post(
        "/api/v1/documents",
        json={
            "documentId": "DOC-PUB-DEL",
            "documentName": "待删除-有发布指针",
            "documentType": "SOP",
        },
    )
    assert create.status_code == 201, create.text
    docId = create.json()["id"]

    # 直插 version + parse_run + index_run（挂在 API 建出的 catalog 行上）
    versionRow = await dbSession.execute(
        text(
            "INSERT INTO document_version "
            "(catalog_id, version_no, version_label, source_key, status) "
            "VALUES (:catalog_id, 1, 'v1.0', 's3://bucket/typed/obj', 'PUBLISHED') "
            "RETURNING id"
        ),
        {"catalog_id": docId},
    )
    versionId = int(versionRow.scalar_one())
    parseRow = await dbSession.execute(
        text(
            "INSERT INTO document_parse_run "
            "(version_id, run_no, parser_name, parser_config_hash, quality_status) "
            "VALUES (:version_id, 1, 'openpyxl', 'abc123', 'READY') RETURNING id"
        ),
        {"version_id": versionId},
    )
    parseRunId = int(parseRow.scalar_one())
    runRow = await dbSession.execute(
        text(
            "INSERT INTO document_index_run "
            "(version_id, parse_run_id, run_no, model_id, chunk_profile, "
            " expected_count, written_count, state) "
            "VALUES (:version_id, :parse_run_id, 1, 'bge-m3', 'default-v1', 8, 8, 'WRITTEN') "
            "RETURNING id"
        ),
        {"version_id": versionId, "parse_run_id": parseRunId},
    )
    indexRunId = int(runRow.scalar_one())
    # 落发布指针：catalog 指着自己版本的 WRITTEN run（RESTRICT FK 会在删 run 时拦）
    await dbSession.execute(
        text(
            "UPDATE document_catalog SET published_index_run_id = :rid WHERE id = :cid"
        ),
        {"cid": docId, "rid": indexRunId},
    )
    await dbSession.commit()

    # Act
    response = await client.delete(f"/api/v1/documents/{docId}")

    # Assert：204（缺「先清指针」跳 ⇒ FK RESTRICT 恒 500）
    assert response.status_code == 204, response.text
    assert (await client.get(f"/api/v1/documents/{docId}")).status_code == 404
    assert await _scalar(
        dbSession,
        "SELECT count(*) FROM document_index_run WHERE id = :id",
        {"id": indexRunId},
    ) == 0


# ---------------------------------------------------------------------------
# (4) FK RESTRICT 直删负例
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fk_restrict_blocks_direct_delete_of_published_run(
    client, dbSession
) -> None:
    """catalog 指着某 run 时直删该 run 被拒；先清指针则删除成功。"""
    catalogId, _, indexRunId = await _seedCatalogAndRun(dbSession)
    await dbSession.execute(
        text(
            "UPDATE document_catalog SET published_index_run_id = :rid WHERE id = :cid"
        ),
        {"cid": catalogId, "rid": indexRunId},
    )
    await dbSession.commit()

    # 负例：不清指针直删 run ⇒ FK RESTRICT 拒绝
    with pytest.raises(IntegrityError, match="fk_document_catalog_published_index_run"):
        await dbSession.execute(
            text("DELETE FROM document_index_run WHERE id = :id"), {"id": indexRunId}
        )
    await dbSession.rollback()

    # 正例：先清指针（deleteDocument 级联序的同款动作）→ 删 run 成功
    await dbSession.execute(
        text(
            "UPDATE document_catalog SET published_index_run_id = NULL WHERE id = :cid"
        ),
        {"cid": catalogId},
    )
    await dbSession.execute(
        text("DELETE FROM document_index_run WHERE id = :id"), {"id": indexRunId}
    )
    await dbSession.commit()
    assert await _scalar(
        dbSession,
        "SELECT count(*) FROM document_index_run WHERE id = :id",
        {"id": indexRunId},
    ) == 0
