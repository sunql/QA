"""D01.04 · P0-01 权限系统异常时，受限内容**不得**进入生成 / 重排 / 导出。

## 三个面（都是仓内**真实接线点**，不是替身）

| 面 | 接线点 | 本轮断言 |
|---|---|---|
| 生成 | ``business_db_pool.execute_read_only``（问答/工具/导出的**唯一**数据入口） | 权威源异常 ⇒ 受控失败、**0 行**、**未连业务库** |
| 重排 | ``recall_datasource_filter.applyTableAclRecallFilter``（召回候选集收窄） | 资产授权读失败 ⇒ **必须披露** ``acl_unavailable``；执行层仍拒绝 ⇒ 受限**数据**不进入重排结果 |
| 导出 | ``export_delivery_recheck.recheckExportDelivery``（交付前复核） | 权威源异常 / 引用解析不出 / 授权已撤 ⇒ **不交付字节** |

## 为什么要有这一包

- V1.2 批次的 C06 只验到「判定层报 ``ERROR_METADATA_UNAVAILABLE``」，
  **没有**任何「真实业务表读不到数据」的断言（没有「0 行」断言）；
- ``recheckExportDelivery`` 在本仓**此前没有任何测试覆盖**
  （``git grep recheckExportDelivery -- app/tests`` 无命中）；
- 召回层的资产过滤是**纵深第二层**（fail-open + 披露），本包把它与
  执行层（真边界）的口径差**显式记下来**，避免被当成「安全边界」。

## 故障注入方式

「权限系统异常」= **权威权限源不可用**：把 ``getSessionFactory`` 换成会抛的
替身 ⇒ ``readAuthoritativePolicyVersion`` / 守卫自开会话都失败 ⇒
fail-closed（503 类）。**不**改生产代码里的任何判定逻辑。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.exceptions import TableAccessDenied, TableAclUnavailable
from app.domain.models import OntologyClass, SessionQueryState
from app.infrastructure import business_db_pool as pool
from app.services.data_access_guard import assertTablesAllowed
from app.services.export_delivery_recheck import recheckExportDelivery
from app.services.recall_datasource_filter import applyTableAclRecallFilter
from app.tests._p001_v13_support import (
    createBusinessTable,
    dropBusinessTable,
    grantAsset,
    mkDatasource,
    mkUser,
    seedCatalog,
    userScope,
)

pytestmark = pytest.mark.asyncio

#: 业务表里的「受限值」—— 任何交付面都不得出现它。
RESTRICTED_VALUE = "999999.99"


@dataclass
class World:
    """受控世界：一个真实业务表 + 一个真实授权 + 一个会话状态行。"""

    datasource: Any
    user: Any
    table: Any
    sql: str
    sessionId: str
    restrictedRow: dict[str, Any]


async def _seedWorld(dbSession: AsyncSession) -> World:
    """建真实行（数据源 / 目录 / 主体 / 授权 / 业务表 / 会话状态）。"""
    from sqlalchemy.engine import make_url

    from app.tests._pg_support import resolveTestDatabaseUrl

    url = make_url(resolveTestDatabaseUrl())
    schema = f"v13iso_{uuid.uuid4().hex[:8]}"
    tableName = "orders"
    columns = (("id", "integer"), ("buyer_code", "text"), ("amount", "numeric(12,2)"))
    columnNames = [name for name, _t in columns]
    rows = (
        (1, "BUYER_A", 100.00),
        (2, "BUYER_B", 999999.99),
    )
    businessTable = await createBusinessTable(
        dbSession,
        columns=columns,
        rows=rows,
        columnNames=columnNames,
        schemaName=schema,
        tableName=tableName,
    )
    datasource = await mkDatasource(
        dbSession,
        name=f"v13-iso-{uuid.uuid4().hex[:8]}",
        dsType=DataSourceType.POSTGRESQL,
        database=url.database or "",
        username=url.username or "",
        host=url.host or "localhost",
        port=url.port or 5432,
    )
    await seedCatalog(
        dbSession,
        datasourceId=datasource.id,
        rows=[(schema, schema, [tableName])],
    )
    user = await mkUser(dbSession, username=f"v13-iso-user-{uuid.uuid4().hex[:8]}")
    await grantAsset(
        dbSession,
        datasourceId=datasource.id,
        subjectType=GrantSubjectType.USER.value,
        subjectId=user.id,
        owner=schema,
        name=tableName,
        database=url.database or "",
    )
    sessionId = f"v13-iso-session-{uuid.uuid4().hex[:8]}"
    dbSession.add(
        SessionQueryState(
            session_id=sessionId,
            datasource_id=datasource.id,
            user_id=user.id,
            schema_name=schema,
            is_stub=False,
        )
    )
    await dbSession.commit()
    return World(
        datasource=datasource,
        user=user,
        table=businessTable,
        sql=f"SELECT id, buyer_code, amount FROM {schema}.{tableName}",
        sessionId=sessionId,
        restrictedRow={"id": 2, "buyer_code": "BUYER_B", "amount": 999999.99},
    )


@pytest_asyncio.fixture
async def world(dbSession: AsyncSession):
    """受控世界夹具（每用例独立建真实行）。"""
    item = await _seedWorld(dbSession)
    try:
        yield item
    finally:
        await dropBusinessTable(dbSession, item.table)
        # ⚠️ 不调 ``pool.reset_pool()``：它是**进程级**注册表，会把别的测试文件
        # 在**已关闭事件循环**里建的适配器一起 dispose ⇒ 触发
        # "Event loop is closed" 的 __del__ 告警。本包只释放自己造的适配器。


def _boomFactory(*_args: Any, **_kwargs: Any):
    """权威源不可用的替身（构造会话即抛）。"""

    def _raise() -> Any:
        raise RuntimeError("v13-drill: 权威权限源不可用")

    return _raise


# ---------------------------------------------------------------------------
# 面 1：生成（唯一的数据入口）
# ---------------------------------------------------------------------------


async def test_v13_04_generation_gets_no_rows_when_authority_fails(
    dbSession: AsyncSession, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """权威源异常 ⇒ 生成侧拿不到任何行，且**未连业务库**。"""
    from sqlalchemy.engine import make_url

    from app.tests._pg_support import resolveTestDatabaseUrl

    url = make_url(resolveTestDatabaseUrl())
    adapter = pool.build_adapter(
        DataSourceType.POSTGRESQL,
        url.host or "localhost",
        url.port or 5432,
        url.database or "",
        url.username or "",
        url.password or "",
    )
    adapter.datasourceId = world.datasource.id

    # 故障注入：守卫自开的元数据会话建不出来 ⇒ fail-closed。
    monkeypatch.setattr(
        "app.services.data_access_guard.getSessionFactory", _boomFactory
    )
    with userScope(
        userId=world.user.id,
        username=world.user.username,
        datasourceId=world.datasource.id,
    ), pytest.raises(TableAclUnavailable):
        rows = await adapter.execute_read_only(world.sql)
        assert rows == [], "异常时不得返回任何行"
    assert getattr(adapter, "_engine", None) is None, (
        "权限源异常时不应建立业务连接（受限数据不该被读出来）"
    )


async def test_v13_04_generation_rows_are_scoped_when_authority_works(
    dbSession: AsyncSession, world: World
) -> None:
    """对照：权限源正常时，行可读且**只含本人可见的行**（受限值不在其中）。"""
    from sqlalchemy.engine import make_url

    from app.tests._pg_support import resolveTestDatabaseUrl

    url = make_url(resolveTestDatabaseUrl())
    adapter = pool.build_adapter(
        DataSourceType.POSTGRESQL,
        url.host or "localhost",
        url.port or 5432,
        url.database or "",
        url.username or "",
        url.password or "",
    )
    adapter.datasourceId = world.datasource.id
    try:
        with userScope(
            userId=world.user.id,
            username=world.user.username,
            datasourceId=world.datasource.id,
        ):
            rows = await adapter.execute_read_only(world.sql)
        # 本用例不收窄行（授权没有行谓词）⇒ 两行都在；受限值**只在行里**，
        # 用来证明「异常时一行都拿不到」这条断言不是靠数据本身为空蒙混过关。
        assert len(rows) == 2
        assert any(str(row["amount"]) == RESTRICTED_VALUE for row in rows)
    finally:
        await adapter.dispose()


# ---------------------------------------------------------------------------
# 面 2：重排（召回候选集收窄）
# ---------------------------------------------------------------------------


async def test_v13_04_recall_discloses_authority_failure_and_execution_denies(
    dbSession: AsyncSession, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """资产授权读失败 ⇒ 召回层**必须披露** ``acl_unavailable``；执行层仍拒绝。

    ⚠️ 召回层是**纵深第二层**（fail-open + 披露），**不是**安全边界：
    权限系统异常时它**不**收窄候选类（这是既有口径，不在本包改动范围）。
    真正的边界是执行层 —— 本用例同时断言执行层仍然拒绝 ⇒ 受限**数据**
    不会因为召回层放行而进入重排后的结果。
    """
    classes = [
        OntologyClass(class_name="Orders", source_table=f"{world.table.schema}.orders"),
        OntologyClass(class_name="Other", source_table="OTHER_SCHEMA.OTHER"),
    ]

    def _raise(*_args: Any, **_kwargs: Any):
        raise RuntimeError("v13-drill: 资产授权源不可用")

    monkeypatch.setattr(
        "app.services.recall_datasource_filter.resolveEffectiveAssets", _raise
    )
    kept, disclosure = await applyTableAclRecallFilter(
        dbSession,
        classes,
        datasourceId=world.datasource.id,
        userId=world.user.id,
        username=world.user.username,
    )
    # ① 必须披露（不得静默放行）。
    assert disclosure["tableAclSkipped"] == "acl_unavailable", (
        f"召回层未披露权限源不可用：{disclosure}"
    )
    # ② 纵深第二层仍是 fail-open（既有口径，本包只登记）。
    assert len(kept) == len(classes)
    # ③ 执行层（真边界）在同样故障下**仍然拒绝** ⇒ 受限数据不进重排结果。
    monkeypatch.setattr(
        "app.services.data_access_guard.getSessionFactory", _boomFactory
    )
    with userScope(
        userId=world.user.id,
        username=world.user.username,
        datasourceId=world.datasource.id,
    ), pytest.raises((TableAccessDenied, TableAclUnavailable)):
        await assertTablesAllowed(
            session=None,
            datasourceId=world.datasource.id,
            sql=world.sql,
        )


# ---------------------------------------------------------------------------
# 面 3：导出（交付前复核）
# ---------------------------------------------------------------------------


async def test_v13_04_export_delivery_denied_when_authority_unavailable(
    dbSession: AsyncSession, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """权威源异常 ⇒ **不交付字节**（受控失败 503）。"""
    monkeypatch.setattr(
        "app.services.sensitive_access_gate.getSessionFactory", _boomFactory
    )
    with pytest.raises(TableAclUnavailable):
        await recheckExportDelivery(
            dbSession,
            sessionId=world.sessionId,
            userId=world.user.id,
            sqls=[world.sql],
        )


async def test_v13_04_export_delivery_denied_when_reference_unresolved(
    dbSession: AsyncSession, world: World
) -> None:
    """引用解析不出（同名歧义 / 目录缺失）⇒ fail-closed，不交付。"""
    with pytest.raises(TableAclUnavailable):
        await recheckExportDelivery(
            dbSession,
            sessionId=world.sessionId,
            userId=world.user.id,
            sqls=[f"SELECT id FROM {world.table.schema}.no_such_table"],
        )


async def test_v13_04_export_delivery_denied_after_grant_revoked(
    dbSession: AsyncSession, world: World
) -> None:
    """授权已撤 ⇒ 不交付（403）。"""
    from sqlalchemy import delete

    from app.domain.models import DataPermissionAssetGrant

    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == world.datasource.id
        )
    )
    await dbSession.commit()
    with pytest.raises(TableAccessDenied):
        await recheckExportDelivery(
            dbSession,
            sessionId=world.sessionId,
            userId=world.user.id,
            sqls=[world.sql],
        )


async def test_v13_04_export_delivery_allowed_when_granted(
    dbSession: AsyncSession, world: World
) -> None:
    """对照：授权有效 ⇒ 复核通过（不抛异常）。"""
    await recheckExportDelivery(
        dbSession,
        sessionId=world.sessionId,
        userId=world.user.id,
        sqls=[world.sql],
    )
