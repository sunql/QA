"""P0-01 §T06 执行层落地验收（行/列/脱敏真正生效）。

本文件补上 T06 的最后一段：策略不再是「判定层结论」，而是**通过
``business_db_pool.execute_read_only`` 真正作用到业务 SQL 与结果行**。

覆盖（任务书 T06 完成判据）：

- 两个采购员、同一供应商、不同订单 ⇒ 金额与总行数各自隔离；
- 禁用列参与聚合（SUM / GROUP BY / HAVING）⇒ 按策略拒绝（不是静默忽略）；
- ``SELECT *`` ⇒ 只展开授权列；
- WHERE / ORDER BY / GROUP BY / HAVING 出现未授权列 ⇒ 拒绝；
- 原有固定查询过滤（如 ``WHERE STATUS='OPEN'``）不被行谓词覆盖；
- ``table_acl_enabled=false`` ⇒ SQL 逐字节不变、结果不受策略影响（零回归）；
- 脱敏列在结果层被替换；
- 调度 run 的 ``RequestScope.username`` 能绑定 ``source=SELF`` 行谓词。

真实库说明：业务表建在**同一个真实 PostgreSQL 测试实例**的独立 schema 里
（``p001_t06_*``），与元数据表隔离；每个用例建/删 schema，互不污染。
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import (
    AgentResponseLatency,
    AgentStatus,
    AgentTriggerType,
    DataSourceType,
    GrantSubjectType,
)
from app.domain.exceptions import TableAccessDenied, TableAclUnavailable
from app.domain.models import (
    AgentDefinition,
    AgentSchedule,
    DataPermissionAssetGrant,
    DataSource,
    SchemaCache,
    User,
)
from app.infrastructure import business_db_pool as pool
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.services.data_access_guard import assertTablesAllowed
from app.services.data_asset_key import AssetKey, canonicalAssetKey
from app.services.data_permission_asset_service import resolveEffectiveAssets
from app.tests._pg_support import resolveTestDatabaseUrl

pytestmark = pytest.mark.asyncio


# ---------------------------------------------------------------------------
# 业务表 / 数据源 / 授权夹具
# ---------------------------------------------------------------------------

_BUSINESS_COLUMNS = (
    "ID",
    "BUYER_CODE",
    "SUPPLIER_CODE",
    "AMOUNT",
    "SALARY",
    "STATUS",
)


@pytest_asyncio.fixture
async def businessEnv(dbSession: AsyncSession) -> AsyncIterator[SimpleNamespace]:
    """建真实业务表 + 数据源 + 权威目录；测试结束删 schema、清适配器缓存。"""
    await pool.reset_pool()  # 防上一用例（同 datasourceId）残留的 adapter 复用

    url = make_url(resolveTestDatabaseUrl())
    schema = f"p001_t06_{uuid.uuid4().hex[:8]}"
    table = f"t06_orders_{uuid.uuid4().hex[:6]}"

    await dbSession.execute(text(f'CREATE SCHEMA "{schema}"'))
    await dbSession.execute(
        text(
            f'CREATE TABLE "{schema}"."{table}" ('
            "id integer, buyer_code text, supplier_code text, "
            "amount numeric(12,2), salary numeric(12,2), status text)"
        )
    )
    await dbSession.execute(
        text(
            f'INSERT INTO "{schema}"."{table}" '
            "(id, buyer_code, supplier_code, amount, salary, status) VALUES "
            "(1,'BUYER_A','SUP1',100.00,1000.00,'OPEN'),"
            "(2,'BUYER_A','SUP1',50.00,2000.00,'CLOSED'),"
            "(3,'BUYER_B','SUP1',200.00,3000.00,'OPEN'),"
            "(4,'BUYER_C','SUP2',999.00,4000.00,'OPEN')"
        )
    )

    ds = DataSource(
        name=f"t06-ds-{uuid.uuid4().hex[:8]}",
        type=DataSourceType.POSTGRESQL,
        host=url.host or "localhost",
        port=url.port or 5432,
        database_name=url.database or "",
        username=url.username or "",
        password_encrypted="unused-build-adapter-directly",
        is_active=True,
        table_acl_enabled=True,
        table_acl_asset_mode="asset",
    )
    dbSession.add(ds)
    await dbSession.flush()
    dbSession.add(
        SchemaCache(
            datasource_id=ds.id,
            schema_name=schema,
            schema_data=[
                {
                    "table_name": table,
                    "owner": schema,
                    "columns": [
                        {"column_name": column} for column in _BUSINESS_COLUMNS
                    ],
                }
            ],
            schema_version="v-t06",
        )
    )
    await dbSession.commit()
    await dbSession.refresh(ds)

    qualified = f"{schema}.{table}"
    env = SimpleNamespace(
        url=url,
        schema=schema,
        table=table,
        qualified=qualified,
        datasourceId=ds.id,
        database=url.database or "",
    )
    try:
        yield env
    finally:
        try:
            await dbSession.rollback()
            await dbSession.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await dbSession.commit()
        except Exception:  # noqa: BLE001 - 清理失败不掩盖用例结论
            await dbSession.rollback()
        await pool.reset_pool()


@contextmanager
def _userScope(
    *,
    userId: int,
    username: str,
    datasourceId: int | None = None,
    roleCodes: tuple[str, ...] = (),
    application: str = "chat",
) -> Iterator[None]:
    token = setScope(
        RequestScope(
            scope_kind="user",
            user_id=userId,
            role_codes=roleCodes,
            datasource_id=datasourceId,
            application=application,
            username=username,
        )
    )
    try:
        yield
    finally:
        resetScope(token)


async def _mkUser(session: AsyncSession, username: str) -> User:
    user = User(username=username, display_name=username)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def _grant(
    session: AsyncSession,
    *,
    env: SimpleNamespace,
    subjectId: int,
    rowPredicate: dict[str, Any] | None = None,
    allowedColumns: list[str] | None = None,
    maskedColumns: list[dict[str, Any]] | None = None,
) -> None:
    """写一条用户直授的结构化资产授权。"""
    key = canonicalAssetKey(
        AssetKey(
            datasourceId=env.datasourceId,
            database=env.database,
            owner=env.schema,
            objectType="UNKNOWN",
            name=env.table,
        )
    )
    session.add(
        DataPermissionAssetGrant(
            subject_type=GrantSubjectType.USER.value,
            subject_id=subjectId,
            datasource_id=env.datasourceId,
            asset_key=key,
            object_type="UNKNOWN",
            owner_name=env.schema,
            object_name=env.table,
            row_predicate=rowPredicate,
            allowed_columns=allowedColumns,
            masked_columns=maskedColumns,
        )
    )
    await session.commit()


def _selfBuyerPredicate(username: str) -> dict[str, Any]:
    """``source=SELF`` 行谓词（绑定值取当前主体 username）。"""
    return {
        "column": "BUYER_CODE",
        "operator": "EQ",
        "values": [username],
        "source": "SELF",
    }


def _adapter(env: SimpleNamespace) -> Any:
    """直连业务库的适配器（绕过加密口令列；datasourceId 用于守卫判定）。"""
    url = env.url
    adapter = pool.build_adapter(
        DataSourceType.POSTGRESQL,
        url.host or "localhost",
        url.port or 5432,
        url.database or "",
        url.username or "",
        url.password or "",
    )
    adapter.datasourceId = env.datasourceId
    return adapter


def _money(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


# ---------------------------------------------------------------------------
# 1. 两个采购员同供应商不同订单 ⇒ 金额与总行数隔离
# ---------------------------------------------------------------------------


async def test_two_buyers_same_supplier_amounts_and_rowcounts(
    dbSession: AsyncSession, businessEnv: SimpleNamespace
) -> None:
    """C03 的真实执行证据：同一张表、同一供应商，各自只汇总本人订单。"""
    buyerA = await _mkUser(dbSession, "BUYER_A")
    buyerB = await _mkUser(dbSession, "BUYER_B")
    allowed = ["ID", "BUYER_CODE", "SUPPLIER_CODE", "AMOUNT", "STATUS"]
    for buyer in (buyerA, buyerB):
        await _grant(
            dbSession,
            env=businessEnv,
            subjectId=buyer.id,
            rowPredicate=_selfBuyerPredicate(buyer.username),
            allowedColumns=allowed,
        )

    sql = (
        f"SELECT COUNT(*) AS CNT, SUM(AMOUNT) AS TOTAL "
        f"FROM {businessEnv.qualified}"
    )
    adapter = _adapter(businessEnv)

    with _userScope(
        userId=buyerA.id,
        username=buyerA.username,
        datasourceId=businessEnv.datasourceId,
    ):
        rowsA = await adapter.execute_read_only(sql)
    with _userScope(
        userId=buyerB.id,
        username=buyerB.username,
        datasourceId=businessEnv.datasourceId,
    ):
        rowsB = await adapter.execute_read_only(sql)

    assert int(rowsA[0]["cnt"]) == 2, rowsA
    assert _money(rowsA[0]["total"]) == Decimal("150.00"), rowsA
    assert int(rowsB[0]["cnt"]) == 1, rowsB
    assert _money(rowsB[0]["total"]) == Decimal("200.00"), rowsB
    # 同一供应商：A/B 的订单都在 SUP1，隔离只能来自行谓词而不是供应商过滤。
    assert int(rowsA[0]["cnt"]) + int(rowsB[0]["cnt"]) == 3


# ---------------------------------------------------------------------------
# 2. 禁用列参与聚合 ⇒ 拒绝（不是静默忽略）
# ---------------------------------------------------------------------------


async def test_forbidden_column_in_aggregate_is_rejected(
    dbSession: AsyncSession,
    businessEnv: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SALARY 未授权 ⇒ ``SUM(SALARY)`` / ``GROUP BY SALARY`` 必须拒绝。"""
    buyer = await _mkUser(dbSession, "BUYER_A")
    await _grant(
        dbSession,
        env=businessEnv,
        subjectId=buyer.id,
        rowPredicate=_selfBuyerPredicate(buyer.username),
        allowedColumns=["ID", "AMOUNT"],
    )
    adapter = _adapter(businessEnv)

    def _boom() -> Any:  # pragma: no cover - 一旦被调用即失败
        raise AssertionError("策略拒绝时不得连接业务库执行查询")

    monkeypatch.setattr(adapter, "_ensureEngine", _boom)

    with _userScope(
        userId=buyer.id,
        username=buyer.username,
        datasourceId=businessEnv.datasourceId,
    ):
        with pytest.raises(TableAccessDenied):
            await adapter.execute_read_only(
                f"SELECT SUM(SALARY) AS TOTAL FROM {businessEnv.qualified}"
            )
        with pytest.raises(TableAccessDenied):
            await adapter.execute_read_only(
                f"SELECT AMOUNT, COUNT(*) AS CNT FROM {businessEnv.qualified} "
                "GROUP BY SALARY"
            )


# ---------------------------------------------------------------------------
# 3. 星号只按授权列展开
# ---------------------------------------------------------------------------


async def test_star_expands_only_authorized_columns(
    dbSession: AsyncSession, businessEnv: SimpleNamespace
) -> None:
    buyer = await _mkUser(dbSession, "BUYER_A")
    await _grant(
        dbSession,
        env=businessEnv,
        subjectId=buyer.id,
        rowPredicate=_selfBuyerPredicate(buyer.username),
        allowedColumns=["ID", "AMOUNT"],
    )
    adapter = _adapter(businessEnv)

    with _userScope(
        userId=buyer.id,
        username=buyer.username,
        datasourceId=businessEnv.datasourceId,
    ):
        rows = await adapter.execute_read_only(
            f"SELECT * FROM {businessEnv.qualified} ORDER BY ID"
        )

    assert len(rows) == 2, rows
    assert {key.lower() for key in rows[0]} == {"id", "amount"}, rows[0]
    assert [_money(row["amount"]) for row in rows] == [
        Decimal("100.00"),
        Decimal("50.00"),
    ]


# ---------------------------------------------------------------------------
# 4. WHERE / ORDER BY / GROUP BY / HAVING 出现未授权列 ⇒ 拒绝
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sqlTemplate",
    [
        "SELECT ID FROM {t} WHERE SALARY > 0",
        "SELECT ID FROM {t} ORDER BY SALARY",
        "SELECT AMOUNT, COUNT(*) FROM {t} GROUP BY SALARY",
        "SELECT SUM(AMOUNT) FROM {t} HAVING SUM(SALARY) > 0",
        "SELECT ID FROM {t} ORDER BY SUM(SALARY)",
    ],
)
async def test_unauthorized_columns_in_clauses_are_rejected(
    dbSession: AsyncSession,
    businessEnv: SimpleNamespace,
    sqlTemplate: str,
) -> None:
    buyer = await _mkUser(dbSession, "BUYER_A")
    await _grant(
        dbSession,
        env=businessEnv,
        subjectId=buyer.id,
        rowPredicate=_selfBuyerPredicate(buyer.username),
        allowedColumns=["ID", "AMOUNT"],
    )
    adapter = _adapter(businessEnv)

    with _userScope(
        userId=buyer.id,
        username=buyer.username,
        datasourceId=businessEnv.datasourceId,
    ), pytest.raises(TableAccessDenied):
        await adapter.execute_read_only(
            sqlTemplate.format(t=businessEnv.qualified)
        )


# ---------------------------------------------------------------------------
# 5. 原有固定查询过滤不丢
# ---------------------------------------------------------------------------


async def test_existing_fixed_filter_is_preserved(
    dbSession: AsyncSession, businessEnv: SimpleNamespace
) -> None:
    """固定模板里的过滤（供应商 + 状态）必须保留，并与行谓词 AND。"""
    buyer = await _mkUser(dbSession, "BUYER_A")
    await _grant(
        dbSession,
        env=businessEnv,
        subjectId=buyer.id,
        rowPredicate=_selfBuyerPredicate(buyer.username),
        allowedColumns=[
            "ID",
            "BUYER_CODE",
            "SUPPLIER_CODE",
            "AMOUNT",
            "STATUS",
        ],
    )
    # 采购固定查询的典型形态：按供应商/状态先过滤，行谓词再叠加。
    sql = (
        f"SELECT SUM(AMOUNT) AS TOTAL, COUNT(*) AS CNT "
        f"FROM {businessEnv.qualified} "
        "WHERE SUPPLIER_CODE = 'SUP1' AND STATUS = 'OPEN'"
    )
    adapter = _adapter(businessEnv)

    with _userScope(
        userId=buyer.id,
        username=buyer.username,
        datasourceId=businessEnv.datasourceId,
    ):
        # 直接看改写结果：固定过滤与行谓词同时存在。
        authorized = await assertTablesAllowed(
            session=dbSession,
            datasourceId=businessEnv.datasourceId,
            sql=sql,
        )
        rows = await adapter.execute_read_only(sql)

    upper = authorized.sql.upper()
    assert "SUPPLIER_CODE" in upper and "STATUS" in upper
    assert "BUYER_CODE" in upper
    # BUYER_A 在 SUP1 只有 ID1(100,OPEN) 与 ID2(50,CLOSED)：
    #   - 丢固定过滤 ⇒ 2 行 / 150；丢行谓词 ⇒ 2 行 / 300（含 BUYER_B 的 200）。
    assert int(rows[0]["cnt"]) == 1, rows
    assert _money(rows[0]["total"]) == Decimal("100.00"), rows


# ---------------------------------------------------------------------------
# 6. table_acl_enabled=false ⇒ 逐字节不变、结果不受策略影响（零回归）
# ---------------------------------------------------------------------------


async def test_acl_disabled_source_is_byte_identical_and_unfiltered(
    dbSession: AsyncSession, businessEnv: SimpleNamespace
) -> None:
    buyer = await _mkUser(dbSession, "BUYER_A")
    await _grant(
        dbSession,
        env=businessEnv,
        subjectId=buyer.id,
        rowPredicate=_selfBuyerPredicate(buyer.username),
        allowedColumns=["ID", "AMOUNT"],
    )
    # 即使 asset 口径，开关关闭必须优先 ⇒ 完全现行行为。
    ds = await dbSession.get(DataSource, businessEnv.datasourceId)
    assert ds is not None
    ds.table_acl_enabled = False
    await dbSession.commit()

    sql = (
        f"SELECT COUNT(*) AS CNT, SUM(AMOUNT) AS TOTAL "
        f"FROM {businessEnv.qualified}"
    )
    adapter = _adapter(businessEnv)

    with _userScope(
        userId=buyer.id,
        username=buyer.username,
        datasourceId=businessEnv.datasourceId,
    ):
        authorized = await assertTablesAllowed(
            session=dbSession,
            datasourceId=businessEnv.datasourceId,
            sql=sql,
        )
        rows = await adapter.execute_read_only(sql)

    assert authorized.sql == sql, "开关关闭时 SQL 必须逐字节不变"
    assert authorized.maskedColumns == frozenset()
    # 全表可见（4 行 / 1349），行谓词与列限制都不得生效。
    assert int(rows[0]["cnt"]) == 4, rows
    assert _money(rows[0]["total"]) == Decimal("1349.00"), rows


# ---------------------------------------------------------------------------
# 7. 结果层脱敏
# ---------------------------------------------------------------------------


async def test_masked_column_is_masked_in_result_rows(
    dbSession: AsyncSession, businessEnv: SimpleNamespace
) -> None:
    buyer = await _mkUser(dbSession, "BUYER_A")
    await _grant(
        dbSession,
        env=businessEnv,
        subjectId=buyer.id,
        rowPredicate=_selfBuyerPredicate(buyer.username),
        allowedColumns=["ID", "SALARY"],
        maskedColumns=[{"column": "SALARY", "kind": "FULL"}],
    )
    adapter = _adapter(businessEnv)

    with _userScope(
        userId=buyer.id,
        username=buyer.username,
        datasourceId=businessEnv.datasourceId,
    ):
        rows = await adapter.execute_read_only(
            f"SELECT ID, SALARY FROM {businessEnv.qualified} ORDER BY ID"
        )

    assert len(rows) == 2, rows
    assert all(row["salary"] == "***" for row in rows), rows
    # 非脱敏列保持原值（证明只动了脱敏列）。
    assert [int(row["id"]) for row in rows] == [1, 2]


# ---------------------------------------------------------------------------
# 8. 调度 run 的行谓词按发起人用户名生效
# ---------------------------------------------------------------------------


class _FakeRuntime:
    """假运行时：记录调用与当时的 RequestScope。"""

    def __init__(self) -> None:
        self.scopes: list[Any] = []

    async def run(self, *args: Any, **kwargs: Any) -> Any:
        from app.infrastructure.request_scope import currentScope

        self.scopes.append(currentScope())
        return SimpleNamespace(answer="ok", tokens_used=0, cost=Decimal("0"))


async def test_scheduler_scope_username_binds_self_row_predicate(
    dbSession: AsyncSession, businessEnv: SimpleNamespace
) -> None:
    from datetime import UTC, datetime

    from app.services.agent_scheduler_service import AgentSchedulerService

    buyer = await _mkUser(dbSession, "SCHED_BUYER")
    await _grant(
        dbSession,
        env=businessEnv,
        subjectId=buyer.id,
        rowPredicate=_selfBuyerPredicate(buyer.username),
        allowedColumns=["ID", "AMOUNT"],
    )

    agent = AgentDefinition(
        agent_code=f"T06_SCHED_{uuid.uuid4().hex[:6]}",
        agent_name="T06 调度行谓词",
        trigger_type=AgentTriggerType.SCHEDULED,
        response_latency=AgentResponseLatency.BATCH,
        data_domains=["PROCUREMENT"],
        data_layers=["FEATURE"],
        status=AgentStatus.ACTIVE,
        version="v1.0",
        owner="t06",
    )
    dbSession.add(agent)
    await dbSession.flush()
    schedule = AgentSchedule(
        agent_id=agent.id,
        cron_expression="0 9 * * *",
        params={"input": "x"},
        is_active=True,
        next_run_at=datetime(2026, 12, 12, 9, 0, tzinfo=UTC),
        user_id=buyer.id,
    )
    dbSession.add(schedule)
    await dbSession.commit()
    await dbSession.refresh(schedule)

    runtime = _FakeRuntime()
    service = AgentSchedulerService(runtime=runtime)  # type: ignore[arg-type]
    log = await service.runSchedule(
        dbSession, schedule, datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
    )

    assert log is not None and log.status == "success"
    assert runtime.scopes, "调度没有真正执行"
    scope = runtime.scopes[0]
    assert scope is not None
    assert scope.username == "SCHED_BUYER"
    assert scope.application == "scheduler"

    # 调度作用域里的 username 就是 SELF 谓词的绑定值。
    access = await resolveEffectiveAssets(
        dbSession,
        user_id=buyer.id,
        datasource_id=businessEnv.datasourceId,
        username=scope.username,
    )
    key = canonicalAssetKey(
        AssetKey(
            datasourceId=businessEnv.datasourceId,
            database=businessEnv.database,
            owner=businessEnv.schema,
            objectType="UNKNOWN",
            name=businessEnv.table,
        )
    )
    predicates = access.rowPredicates.get(key, ())
    assert [predicate.values for predicate in predicates] == [("SCHED_BUYER",)]


# ---------------------------------------------------------------------------
# T06 补证：分组 / X01 禁用金额列不可聚合 / T05 拒绝路径不触达业务库
# ---------------------------------------------------------------------------


async def test_t06_group_by_and_totals_scoped_before_aggregation(
    dbSession: AsyncSession, businessEnv: SimpleNamespace
) -> None:
    """分组查询只在本人可见行上聚合（同一供应商两采购员互不串行）。"""
    buyerA = await _mkUser(dbSession, "BUYER_A")
    buyerB = await _mkUser(dbSession, "BUYER_B")
    allowed = ["ID", "BUYER_CODE", "SUPPLIER_CODE", "AMOUNT", "STATUS"]
    for buyer in (buyerA, buyerB):
        await _grant(
            dbSession,
            env=businessEnv,
            subjectId=buyer.id,
            rowPredicate=_selfBuyerPredicate(buyer.username),
            allowedColumns=allowed,
        )
    adapter = _adapter(businessEnv)
    sql = (
        f"SELECT BUYER_CODE, COUNT(*) AS CNT, SUM(AMOUNT) AS TOTAL "
        f"FROM {businessEnv.qualified} WHERE SUPPLIER_CODE = 'SUP1' "
        "GROUP BY BUYER_CODE ORDER BY BUYER_CODE"
    )
    with _userScope(
        userId=buyerA.id,
        username=buyerA.username,
        datasourceId=businessEnv.datasourceId,
    ):
        rowsA = await adapter.execute_read_only(sql)
    with _userScope(
        userId=buyerB.id,
        username=buyerB.username,
        datasourceId=businessEnv.datasourceId,
    ):
        rowsB = await adapter.execute_read_only(sql)

    assert len(rowsA) == 1 and rowsA[0]["buyer_code"] == "BUYER_A", rowsA
    assert int(rowsA[0]["cnt"]) == 2 and _money(rowsA[0]["total"]) == Decimal("150.00")
    assert len(rowsB) == 1 and rowsB[0]["buyer_code"] == "BUYER_B", rowsB
    assert int(rowsB[0]["cnt"]) == 1 and _money(rowsB[0]["total"]) == Decimal("200.00")


async def test_x01_disabled_amount_column_cannot_be_aggregated(
    dbSession: AsyncSession,
    businessEnv: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """X01：表仍授权但金额列被禁用 ⇒ 不能通过聚合返回金额（拒绝且不执行查询）。"""
    buyer = await _mkUser(dbSession, "BUYER_A")
    await _grant(
        dbSession,
        env=businessEnv,
        subjectId=buyer.id,
        rowPredicate=_selfBuyerPredicate(buyer.username),
        allowedColumns=["ID", "BUYER_CODE", "SUPPLIER_CODE", "STATUS"],
    )
    adapter = _adapter(businessEnv)

    def _boom() -> Any:  # pragma: no cover - 被调用即失败
        raise AssertionError("禁用列聚合被拒绝时不得连接业务库")

    monkeypatch.setattr(adapter, "_ensureEngine", _boom)
    with _userScope(
        userId=buyer.id,
        username=buyer.username,
        datasourceId=businessEnv.datasourceId,
    ):
        for sql in (
            f"SELECT SUM(AMOUNT) AS TOTAL FROM {businessEnv.qualified}",
            f"SELECT BUYER_CODE, SUM(AMOUNT) AS TOTAL FROM {businessEnv.qualified} GROUP BY BUYER_CODE",
            f"SELECT COUNT(*) AS CNT FROM {businessEnv.qualified} WHERE AMOUNT > 0",
        ):
            with pytest.raises(TableAccessDenied):
                await adapter.execute_read_only(sql)


async def test_t05_guard_rejects_before_business_query_and_allows_cte_nested(
    dbSession: AsyncSession,
    businessEnv: SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T05：合法 CTE / 嵌套放行；同名异 schema / 未解析视图 / 无效语法在执行前拒绝。"""
    buyer = await _mkUser(dbSession, "BUYER_A")
    await _grant(
        dbSession,
        env=businessEnv,
        subjectId=buyer.id,
        rowPredicate=_selfBuyerPredicate(buyer.username),
        allowedColumns=["ID", "BUYER_CODE", "SUPPLIER_CODE", "AMOUNT", "STATUS"],
    )
    # 未解析视图：目录标记 VIEW 但无基表依赖；即使授权视图键也必须拒绝
    cacheRow = (
        await dbSession.execute(
            select(SchemaCache).where(
                SchemaCache.datasource_id == businessEnv.datasourceId,
                SchemaCache.schema_name == businessEnv.schema,
            )
        )
    ).scalar_one()
    cacheRow.schema_data = [
        *list(cacheRow.schema_data or []),
        {
            "table_name": "v_unresolved",
            "owner": businessEnv.schema,
            "object_type": "VIEW",
            "columns": [{"column_name": "ID"}],
        },
    ]
    await dbSession.commit()
    viewKey = canonicalAssetKey(
        AssetKey(
            datasourceId=businessEnv.datasourceId,
            database=businessEnv.database,
            owner=businessEnv.schema,
            objectType="VIEW",
            name="v_unresolved",
        )
    )
    dbSession.add(
        DataPermissionAssetGrant(
            subject_type=GrantSubjectType.USER.value,
            subject_id=buyer.id,
            datasource_id=businessEnv.datasourceId,
            asset_key=viewKey,
            object_type="VIEW",
            owner_name=businessEnv.schema,
            object_name="v_unresolved",
        )
    )
    await dbSession.commit()

    adapter = _adapter(businessEnv)
    with _userScope(
        userId=buyer.id,
        username=buyer.username,
        datasourceId=businessEnv.datasourceId,
    ):
        cteRows = await adapter.execute_read_only(
            f"WITH t AS (SELECT ID, AMOUNT FROM {businessEnv.qualified}) "
            "SELECT COUNT(*) AS CNT FROM t"
        )
        nestedRows = await adapter.execute_read_only(
            f"SELECT * FROM (SELECT ID FROM {businessEnv.qualified}) AS sub ORDER BY ID"
        )
    assert int(cteRows[0]["cnt"]) == 2, cteRows
    assert len(nestedRows) == 2, nestedRows

    def _boom() -> Any:  # pragma: no cover - 被调用即失败
        raise AssertionError("拒绝路径不得连接业务库")

    monkeypatch.setattr(adapter, "_ensureEngine", _boom)
    with _userScope(
        userId=buyer.id,
        username=buyer.username,
        datasourceId=businessEnv.datasourceId,
    ):
        # 同名真实表（异 schema 未授权）
        with pytest.raises(TableAccessDenied):
            await adapter.execute_read_only(f"SELECT * FROM other_schema.{businessEnv.table}")
        # 未解析视图
        with pytest.raises(TableAccessDenied):
            await adapter.execute_read_only(f"SELECT * FROM {businessEnv.schema}.v_unresolved")
        # 无效语法 ⇒ 503 受控失败（同样不触达业务库）
        with pytest.raises(TableAclUnavailable):
            await adapter.execute_read_only("SELECT FROM WHERE (")
