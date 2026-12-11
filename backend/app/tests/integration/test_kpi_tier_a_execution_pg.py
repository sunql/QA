"""Tier A 执行器的真实 PG 行数上限（integration）：真实 asyncpg + 真实只读事务。

把测试元数据库自身当作业务库（不建任何表），用 generate_series 验证
execute_read_only(maxRows=...) 在真实连接上确实截断。
"""

from __future__ import annotations

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType
from app.domain.models import DataSource
from app.infrastructure import business_db_pool
from app.infrastructure.business_db_pool import dispose_adapter, get_adapter
from app.infrastructure.security.crypto import encryptApiKey
from app.tests._pg_support import resolveTestDatabaseUrl

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
async def _resetBusinessDbPools():
    """每用例前后释放 adapter 缓存（TRUNCATE 清不掉进程内 ``_adapters``）。

    ``_adapters`` 以 ``datasourceId`` 为键；TRUNCATE RESTART IDENTITY 后本用例
    新建的数据源会复用 id=1，若同进程更早的用例在 id=1 上缓存过 **Oracle**
    adapter，``get_adapter`` 会直接返回它 ⇒ 真实 Oracle 连接尝试 ⇒ 触发
    ``assertNoForbiddenOracleAttempt``（用例单独跑绿、整仓跑红）。
    与 ``test_kpi_tier_a_chat_api.py`` 同一处置。
    """
    await business_db_pool.reset_pool()
    yield
    await business_db_pool.reset_pool()


async def _seedSelfDatasource(dbSession: AsyncSession) -> DataSource:
    """把测试元数据库自身当作业务库：真实 asyncpg + 真实只读事务，不建任何表。"""
    url = make_url(resolveTestDatabaseUrl())
    ds = DataSource(
        name="tier-a-self-pg",
        type=DataSourceType.POSTGRESQL,
        host=url.host,
        port=url.port or 5432,
        database_name=url.database,
        username=url.username,
        password_encrypted=encryptApiKey(url.password or ""),
    )
    dbSession.add(ds)
    await dbSession.commit()
    await dbSession.refresh(ds)
    return ds


async def test_max_rows_truncates_real_query(dbSession: AsyncSession) -> None:
    ds = await _seedSelfDatasource(dbSession)
    adapter = get_adapter(ds.id, ds)
    try:
        rows = await adapter.execute_read_only(
            "SELECT g AS n FROM generate_series(1, 50) AS g", maxRows=10
        )
    finally:
        await dispose_adapter(ds.id)
    assert len(rows) == 10
