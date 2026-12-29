"""迁移 0234：``business_object`` 发布指针（UI-B03 · V1.3）。

**真的跑 alembic**（与 ``test_publish_pointer_migration`` 同款理由）：本测试问的
是「迁移 DDL 跑完之后库里有什么」，抄一遍 SQL 证明不了迁移本身正确。

覆盖：
1. upgrade 后：新列存在（BIGINT、可空、无 server_default）+ 命名 FK
   ``fk_business_object_published_release`` 为 **RESTRICT**（confdeltype='r'）
   + 索引 ``ix_business_object_published_release``；
2. **round-trip 可逆**：head → 0233 → head 全程不丢 ``business_object`` 行
   （指针值会丢：它是**派生数据**，下次发布激活会重写 ⇒ 已在迁移文档串声明）；
3. downgrade 后列 / FK / 索引都不复存在；
4. FK RESTRICT 直删负例：对象指着某发布时直删该发布被拒；先清指针则成功。

安全闸：alembic 只在 ``qa_metadata_test*`` 库上跑（复用
``test_document_index_run._alembic`` 的写库闸）。
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.tests._pg_support import resolveTestDatabaseUrl
from app.tests.integration.test_document_index_run import _alembic

_PREV_REVISION = "0233"  # 0234 的前一版（round-trip 终点）
_TABLE = "business_object"
_FK_NAME = "fk_business_object_published_release"
_INDEX_NAME = "ix_business_object_published_release"


def _roundTripTo(url: str, revision: str) -> None:
    """降级到 revision → 升级 head，并无论如何复原到 head。"""
    try:
        _alembic(url, "downgrade", revision)
        _alembic(url, "upgrade", "head")
    finally:
        _alembic(url, "upgrade", "head")


@pytest.mark.asyncio
async def test_0234_adds_pointer_column_with_restrict_fk_and_index(
    client, dbSession: AsyncSession
) -> None:
    """upgrade 后：列存在 + FK RESTRICT + 索引存在。"""
    url = resolveTestDatabaseUrl()
    _roundTripTo(url, _PREV_REVISION)
    await dbSession.rollback()

    col = (
        await dbSession.execute(
            text(
                "SELECT data_type, is_nullable, column_default "
                "FROM information_schema.columns "
                "WHERE table_name = 'business_object' "
                "AND column_name = 'published_release_id'"
            )
        )
    ).first()
    assert col is not None, "0234 未建出 published_release_id 列"
    assert col[0] == "bigint"
    assert col[1] == "YES", "指针列必须可空（存量行 = 从未发布）"
    assert col[2] is None, "指针列不得有 server_default"

    fk = (
        await dbSession.execute(
            text(
                "SELECT confdeltype FROM pg_constraint "
                "WHERE conname = :name AND conrelid = 'business_object'::regclass"
            ),
            {"name": _FK_NAME},
        )
    ).first()
    assert fk is not None, f"FK {_FK_NAME} 不存在"
    # asyncpg 把 ``char`` 列读成 bytes（b'r'）⇒ 统一解码后再比。
    confdeltype = fk[0].decode() if isinstance(fk[0], bytes) else str(fk[0])
    assert confdeltype == "r", f"FK 必须是 RESTRICT（实际 {confdeltype}）"

    idx = (
        await dbSession.execute(
            text(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename = 'business_object' AND indexname = :name"
            ),
            {"name": _INDEX_NAME},
        )
    ).first()
    assert idx is not None, f"索引 {_INDEX_NAME} 不存在"


@pytest.mark.asyncio
async def test_0234_downgrade_removes_column_fk_and_index(
    client, dbSession: AsyncSession
) -> None:
    """downgrade 后：列 / FK / 索引都不复存在（可逆性）。"""
    url = resolveTestDatabaseUrl()
    try:
        _alembic(url, "downgrade", _PREV_REVISION)
        await dbSession.rollback()

        col = (
            await dbSession.execute(
                text(
                    "SELECT count(*) FROM information_schema.columns "
                    "WHERE table_name = 'business_object' "
                    "AND column_name = 'published_release_id'"
                )
            )
        ).scalar_one()
        assert col == 0, "downgrade 后列仍存在"

        fk = (
            await dbSession.execute(
                text(
                    "SELECT count(*) FROM pg_constraint "
                    "WHERE conname = :name AND conrelid = 'business_object'::regclass"
                ),
                {"name": _FK_NAME},
            )
        ).scalar_one()
        assert fk == 0, "downgrade 后 FK 仍存在"

        idx = (
            await dbSession.execute(
                text(
                    "SELECT count(*) FROM pg_indexes "
                    "WHERE tablename = 'business_object' AND indexname = :name"
                ),
                {"name": _INDEX_NAME},
            )
        ).scalar_one()
        assert idx == 0, "downgrade 后索引仍存在"
    finally:
        _alembic(url, "upgrade", "head")
        await dbSession.rollback()


@pytest.mark.asyncio
async def test_0234_round_trip_keeps_business_object_rows(
    client, dbSession: AsyncSession
) -> None:
    """head → 0233 → head：``business_object`` 行**不丢**（指针值会丢，属派生数据）。"""
    url = resolveTestDatabaseUrl()
    await dbSession.execute(
        text(
            "INSERT INTO business_object "
            "(code, name, primary_domain_id, created_time, updated_time) "
            "VALUES ('B03MIG', '迁移往返对象', 'PROCUREMENT', now(), now())"
        )
    )
    await dbSession.commit()

    _roundTripTo(url, _PREV_REVISION)
    await dbSession.rollback()

    count = (
        await dbSession.execute(
            text("SELECT count(*) FROM business_object WHERE code = 'B03MIG'")
        )
    ).scalar_one()
    assert count == 1, "round-trip 丢了业务对象行"
    pointer = (
        await dbSession.execute(
            text(
                "SELECT published_release_id FROM business_object "
                "WHERE code = 'B03MIG'"
            )
        )
    ).scalar_one()
    assert pointer is None, "指针是派生数据：重新 upgrade 后应为 NULL"


@pytest.mark.asyncio
async def test_fk_restrict_blocks_deleting_a_referenced_release(
    client, dbSession: AsyncSession
) -> None:
    """FK RESTRICT：对象指着某发布时直删该发布被拒；先清指针则成功。"""
    releaseId = (
        await dbSession.execute(
            text(
                "INSERT INTO semantic_release "
                "(version, status, schema_version, manifest_json, manifest_hash, "
                " created_time, updated_time) "
                "VALUES ('2026.12.29-b03-mig', 'ACTIVE', '2', '{}'::jsonb, "
                " :hash, now(), now()) RETURNING id"
            ),
            {"hash": "a" * 64},
        )
    ).scalar_one()
    await dbSession.execute(
        text(
            "INSERT INTO business_object "
            "(code, name, primary_domain_id, published_release_id, "
            " created_time, updated_time) "
            "VALUES ('B03MIGF', 'FK 守卫对象', 'PROCUREMENT', :rid, now(), now())"
        ),
        {"rid": releaseId},
    )
    await dbSession.commit()

    with pytest.raises(IntegrityError):
        await dbSession.execute(
            text("DELETE FROM semantic_release WHERE id = :rid"), {"rid": releaseId}
        )
    await dbSession.rollback()

    # 先清指针 ⇒ 删除放行
    await dbSession.execute(
        text(
            "UPDATE business_object SET published_release_id = NULL "
            "WHERE code = 'B03MIGF'"
        )
    )
    await dbSession.commit()
    await dbSession.execute(
        text("DELETE FROM semantic_release WHERE id = :rid"), {"rid": releaseId}
    )
    await dbSession.commit()
