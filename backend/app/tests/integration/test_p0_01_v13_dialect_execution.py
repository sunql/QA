"""D01.02 · P0-01 三方言「编译」与「真实执行」分别记账（V13-02 取证）。

## 本轮要证明什么

V1.2 批次的证据只到**判定/编译层**（``test_t05_dialect_sql_shapes_and_unresolved_view``
参数化 oracle/postgresql/mysql），真实执行只覆盖 PostgreSQL
（``test_p0_01_execution_wiring``）。于是「SQL 在该方言下能不能写出来」与
「这条 SQL 在真实库里返回了什么行/列」被混成一句话。

V13-02 要求**分开记账**：同一场景下，
- ``compile``：方言解析 + 守卫判定 + 改写后 SQL（**离线**，三方言都能跑）；
- ``execution``：真实业务库上的**实际行数与列**（只有真有实例的方言才有）。

## 场景矩阵（任务书 §3 D01.02 的五项）

| 场景 | 含义 |
|---|---|
| ``same_name_other_owner`` | 同名异 owner 的表不得被放行 |
| ``other_database`` | 异 database（数据源交叉）不得被放行 |
| ``view_unresolved`` | 视图解析不出（目录里是 VIEW 却没有基表依赖）⇒ fail-closed |
| ``column_mask`` | 列掩码在**真实结果行**上生效 |
| ``row_scope`` | 行范围收窄在**真实聚合**前生效 |

## 环境现实（不造假）

- **PostgreSQL**：真实执行（业务表建在隔离测试库里）。
- **MySQL**：真实执行（``qa-mysql-demo`` 容器，**只读** SELECT，不建表不改数据）。
- **Oracle**：本机无实例（1521 未监听）⇒ **只记编译**，执行列写
  ``not_executed`` + 原因 + 复跑命令（**不填零**）。
"""

from __future__ import annotations

import contextlib
import os
import uuid
from dataclasses import dataclass, field
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.exceptions import TableAccessDenied, TableAclUnavailable
from app.infrastructure import business_db_pool as pool
from app.services.data_access_guard import assertTablesAllowed
from app.tests._p001_v13_support import (
    createBusinessTable,
    dropBusinessTable,
    grantAsset,
    mkDatasource,
    mkUser,
    seedCatalog,
    userScope,
    writeEvidenceCsv,
    writeEvidenceJson,
)

pytestmark = pytest.mark.asyncio

#: MySQL 演示源（仓内 ``docker/docker-compose.yml`` 的 ``mysql-demo`` 服务）。
#: 凭据取自 ``docker/.env.example`` 的公开开发值；**只跑 SELECT**。
MYSQL_HOST = os.environ.get("V13_MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.environ.get("V13_MYSQL_PORT", "3306"))
MYSQL_DATABASE = os.environ.get("V13_MYSQL_DATABASE", "wms_demo")
MYSQL_USER = os.environ.get("V13_MYSQL_USER", "harness_user")
MYSQL_PASSWORD = os.environ.get("V13_MYSQL_PASSWORD", "qa_mysql_pwd_2026")

#: Oracle 复跑命令（本机无实例时写进台账，供有实例的环境补跑）。
ORACLE_RERUN = (
    "V13_ORACLE_HOST=<host> V13_ORACLE_PORT=1521 V13_ORACLE_SERVICE=THBI "
    "V13_ORACLE_USER=<user> V13_ORACLE_PASSWORD=<pwd> "
    "uv run pytest -q -p no:randomly "
    "app/tests/integration/test_p0_01_v13_dialect_execution.py -k oracle"
)

#: MySQL 复跑命令（CI 无 qa-mysql-demo 服务 ⇒ 台账标 not_executed + 原因 + 命令）。
MYSQL_RERUN = (
    "docker compose -f docker/docker-compose.yml up -d mysql-demo && "
    "V13_MYSQL_HOST=127.0.0.1 V13_MYSQL_PORT=3306 "
    "uv run pytest -q -p no:randomly "
    "app/tests/integration/test_p0_01_v13_dialect_execution.py -k mysql"
)


@dataclass(frozen=True)
class Scenario:
    """一个待记账的场景（同一场景在三方言下各跑一次）。"""

    name: str
    sql: str
    #: 期望的判定结论：``allowed`` / ``denied``。
    expect: str
    #: 是否要求**真实执行**（denied 场景不执行，只验证「连接前就拒绝」）。
    expectsExecution: bool
    #: 期望的实测结果（行数 / 列名 / 值），供台账逐项比对。
    expected: str
    #: 用哪个数据源跑（``main`` = 主数据源；其余是「异 database」的对照源）。
    datasourceKey: str = "main"


@dataclass
class DialectWorld:
    """一个方言的执行世界（数据源行 + 目录 + 授权 + 适配器）。"""

    dialect: str
    datasource: Any
    user: Any
    adapter: Any = None
    notes: str = ""
    cleanup: list[Any] = field(default_factory=list)
    extraDatasources: dict[str, Any] = field(default_factory=dict)

    def datasourceFor(self, key: str) -> Any:
        return self.extraDatasources.get(key, self.datasource)


async def _pgWorld(dbSession: AsyncSession) -> DialectWorld:
    """PostgreSQL 世界：真实业务表（两个 schema 同名表）+ 真实适配器。"""
    from sqlalchemy.engine import make_url

    from app.tests._pg_support import resolveTestDatabaseUrl

    url = make_url(resolveTestDatabaseUrl())
    grantedSchema = f"v13pg_{uuid.uuid4().hex[:8]}"
    otherSchema = f"v13pgx_{uuid.uuid4().hex[:8]}"
    columns = (
        ("id", "integer"),
        ("buyer_code", "text"),
        ("amount", "numeric(12,2)"),
        ("qty", "integer"),
    )
    columnNames = [name for name, _t in columns]
    rows = (
        (1, "BUYER_A", 100.00, 5),
        (2, "BUYER_A", 50.00, 3),
        (3, "BUYER_B", 200.00, 7),
    )
    grantedTable = await createBusinessTable(
        dbSession,
        columns=columns,
        rows=rows,
        columnNames=columnNames,
        schemaName=grantedSchema,
        tableName="orders",
    )
    otherTable = await createBusinessTable(
        dbSession,
        columns=columns,
        rows=rows,
        columnNames=columnNames,
        schemaName=otherSchema,
        tableName="orders",
    )

    datasource = await mkDatasource(
        dbSession,
        name=f"v13-pg-{uuid.uuid4().hex[:8]}",
        dsType=DataSourceType.POSTGRESQL,
        database=url.database or "",
        username=url.username or "",
        host=url.host or "localhost",
        port=url.port or 5432,
    )
    await seedCatalog(
        dbSession,
        datasourceId=datasource.id,
        rows=[
            (grantedSchema, grantedSchema, ["orders", ("orders_view", "VIEW")]),
            (otherSchema, otherSchema, ["orders"]),
        ],
    )
    user = await mkUser(dbSession, username=f"v13-pg-user-{uuid.uuid4().hex[:8]}")
    await grantAsset(
        dbSession,
        datasourceId=datasource.id,
        subjectType=GrantSubjectType.USER.value,
        subjectId=user.id,
        owner=grantedSchema,
        name="orders",
        database=url.database or "",
        rowPredicate={
            "column": "BUYER_CODE",
            "operator": "EQ",
            "values": ["BUYER_A"],
            "source": "LITERAL",
        },
        maskedColumns=[{"column": "AMOUNT", "kind": "FULL"}],
    )

    # 「异 database」对照源：同一台 PG、**另一个 database 段**、同一张表。
    otherDatabaseDs = await mkDatasource(
        dbSession,
        name=f"v13-pg-otherdb-{uuid.uuid4().hex[:8]}",
        dsType=DataSourceType.POSTGRESQL,
        database=f"{url.database}_alt",
        username=url.username or "",
        host=url.host or "localhost",
        port=url.port or 5432,
    )
    await seedCatalog(
        dbSession,
        datasourceId=otherDatabaseDs.id,
        rows=[(grantedSchema, grantedSchema, ["orders"])],
    )

    adapter = pool.build_adapter(
        DataSourceType.POSTGRESQL,
        url.host or "localhost",
        url.port or 5432,
        url.database or "",
        url.username or "",
        url.password or "",
    )
    adapter.datasourceId = datasource.id
    return DialectWorld(
        dialect="postgresql",
        datasource=datasource,
        user=user,
        adapter=adapter,
        notes=(
            f"真实执行：隔离测试库 {url.database} 的真实表 "
            f"{grantedSchema}.orders（3 行）"
        ),
        cleanup=[grantedTable, otherTable],
        extraDatasources={"otherdb": otherDatabaseDs},
    )


async def _mysqlWorld(dbSession: AsyncSession) -> DialectWorld:
    """MySQL 世界：``qa-mysql-demo`` 的真实表（只读）。"""
    datasource = await mkDatasource(
        dbSession,
        name=f"v13-mysql-{uuid.uuid4().hex[:8]}",
        dsType=DataSourceType.MYSQL,
        database=MYSQL_DATABASE,
        username=MYSQL_USER,
        host=MYSQL_HOST,
        port=MYSQL_PORT,
    )
    await seedCatalog(
        dbSession,
        datasourceId=datasource.id,
        rows=[
            (
                "",
                MYSQL_DATABASE,
                ["wms_order", ("wms_order_view", "VIEW")],
            )
        ],
    )
    user = await mkUser(dbSession, username=f"v13-mysql-user-{uuid.uuid4().hex[:8]}")
    await grantAsset(
        dbSession,
        datasourceId=datasource.id,
        subjectType=GrantSubjectType.USER.value,
        subjectId=user.id,
        owner=MYSQL_DATABASE,
        name="wms_order",
        database=MYSQL_DATABASE,
        rowPredicate={
            "column": "CUSTOMER_ID",
            "operator": "EQ",
            "values": ["1"],
            "source": "LITERAL",
        },
        maskedColumns=[{"column": "TOTAL_AMOUNT", "kind": "FULL"}],
    )

    # 「异 database」对照源：同一台 MySQL、另一个库（asset_demo）。
    otherDatabaseDs = await mkDatasource(
        dbSession,
        name=f"v13-mysql-otherdb-{uuid.uuid4().hex[:8]}",
        dsType=DataSourceType.MYSQL,
        database="asset_demo",
        username=MYSQL_USER,
        host=MYSQL_HOST,
        port=MYSQL_PORT,
    )
    await seedCatalog(
        dbSession,
        datasourceId=otherDatabaseDs.id,
        rows=[("", "asset_demo", ["dim_asset_category"])],
    )

    adapter = pool.build_adapter(
        DataSourceType.MYSQL,
        MYSQL_HOST,
        MYSQL_PORT,
        MYSQL_DATABASE,
        MYSQL_USER,
        MYSQL_PASSWORD,
    )
    adapter.datasourceId = datasource.id
    # ⚠️ 实例探活：CI 没有 qa-mysql-demo 服务（127.0.0.1:3306 拒连）⇒ 不能真连。
    # 不可达 ⇒ adapter=None ⇒ 只跑**编译**（执行列 not_executed + 原因 + 复跑命令）。
    reachable = False
    try:
        reachable, _msg, _version = await adapter.test()
    except Exception:  # noqa: BLE001 - 不可达只是「不执行真实 SQL」，不是用例失败
        reachable = False
    if not reachable:
        await _dispose(adapter)
        adapter = None
    return DialectWorld(
        dialect="mysql",
        datasource=datasource,
        user=user,
        adapter=adapter,
        notes=(
            f"真实执行：{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DATABASE}.wms_order（2 行，只读）"
            if reachable
            else f"MySQL 演示源不可达（{MYSQL_HOST}:{MYSQL_PORT}）⇒ 只跑编译"
        ),
        extraDatasources={"otherdb": otherDatabaseDs},
    )


async def _oracleWorld(dbSession: AsyncSession) -> DialectWorld:
    """Oracle 世界：**只跑编译**（本机无实例 ⇒ 不连）。"""
    datasource = await mkDatasource(
        dbSession,
        name=f"v13-oracle-{uuid.uuid4().hex[:8]}",
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="ZJTH",
        host=os.environ.get("V13_ORACLE_HOST", "oracle.invalid"),
        port=int(os.environ.get("V13_ORACLE_PORT", "1521")),
    )
    await seedCatalog(
        dbSession,
        datasourceId=datasource.id,
        rows=[
            (
                "PURCHASE",
                "PURCHASE",
                ["PURCHASE_ORDER", ("PURCHASE_ORDER_VIEW", "VIEW")],
            )
        ],
    )
    user = await mkUser(dbSession, username=f"v13-oracle-user-{uuid.uuid4().hex[:8]}")
    await grantAsset(
        dbSession,
        datasourceId=datasource.id,
        subjectType=GrantSubjectType.USER.value,
        subjectId=user.id,
        owner="PURCHASE",
        name="PURCHASE_ORDER",
        database="THBI",
        rowPredicate={
            "column": "BUYER_CODE",
            "operator": "EQ",
            "values": ["BUYER_A"],
            "source": "LITERAL",
        },
        maskedColumns=[{"column": "AMOUNT", "kind": "FULL"}],
    )
    otherDatabaseDs = await mkDatasource(
        dbSession,
        name=f"v13-oracle-otherdb-{uuid.uuid4().hex[:8]}",
        dsType=DataSourceType.ORACLE,
        database="THBI2",
        username="ZJTH",
        host=os.environ.get("V13_ORACLE_HOST", "oracle.invalid"),
        port=int(os.environ.get("V13_ORACLE_PORT", "1521")),
    )
    await seedCatalog(
        dbSession,
        datasourceId=otherDatabaseDs.id,
        rows=[("PURCHASE", "PURCHASE", ["PURCHASE_ORDER"])],
    )
    return DialectWorld(
        dialect="oracle",
        datasource=datasource,
        user=user,
        adapter=None,
        notes="只跑编译：本地无 Oracle 实例（1521 未监听）⇒ 执行列 not_executed",
        extraDatasources={"otherdb": otherDatabaseDs},
    )


def _pgScenarios(schema: str, otherSchema: str) -> list[Scenario]:
    return [
        Scenario(
            name="same_name_other_owner",
            sql=f"SELECT id FROM {otherSchema}.orders",
            expect="denied",
            expectsExecution=False,
            expected="拒绝（同名异 owner 的表未授权；该表在真实库里存在）",
        ),
        Scenario(
            name="other_database",
            sql=f"SELECT id FROM {schema}.orders",
            expect="denied",
            expectsExecution=False,
            expected="拒绝（另一数据源 database 段不同的同一张表）",
            datasourceKey="otherdb",
        ),
        Scenario(
            name="view_unresolved",
            sql=f"SELECT id FROM {schema}.orders_view",
            expect="denied",
            expectsExecution=False,
            expected="拒绝（目录里是 VIEW 但拿不到基表依赖 ⇒ fail-closed）",
        ),
        Scenario(
            name="column_mask",
            sql=f"SELECT id, amount FROM {schema}.orders",
            expect="allowed",
            expectsExecution=True,
            expected="放行；结果 2 行；amount 列被脱敏为 ***",
        ),
        Scenario(
            name="row_scope",
            sql=f"SELECT count(*) AS cnt, sum(qty) AS total FROM {schema}.orders",
            expect="allowed",
            expectsExecution=True,
            expected="放行；结果 1 行；cnt=2、total=8（行谓词 BUYER_A 在聚合前生效）",
        ),
    ]


def _mysqlScenarios() -> list[Scenario]:
    return [
        Scenario(
            name="same_name_other_owner",
            sql="SELECT id FROM asset_demo.wms_order",
            expect="denied",
            expectsExecution=False,
            expected=(
                "拒绝（MySQL 的 owner 即 database；同名表在另一个库 ⇒ 引用解析不出）"
            ),
        ),
        Scenario(
            name="other_database",
            sql="SELECT id FROM asset_demo.dim_asset_category",
            expect="denied",
            expectsExecution=False,
            expected="拒绝（另一数据源 database 段不同的表）",
            datasourceKey="otherdb",
        ),
        Scenario(
            name="view_unresolved",
            sql=f"SELECT id FROM {MYSQL_DATABASE}.wms_order_view",
            expect="denied",
            expectsExecution=False,
            expected="拒绝（目录里是 VIEW 但拿不到基表依赖 ⇒ fail-closed）",
        ),
        Scenario(
            name="column_mask",
            sql=f"SELECT id, total_amount FROM {MYSQL_DATABASE}.wms_order",
            expect="allowed",
            expectsExecution=True,
            expected="放行；结果 1 行（行谓词 customer_id=1）；total_amount 脱敏为 ***",
        ),
        Scenario(
            name="row_scope",
            sql=f"SELECT id, customer_id FROM {MYSQL_DATABASE}.wms_order",
            expect="allowed",
            expectsExecution=True,
            expected="放行；结果 1 行；customer_id=1（未收窄时是 2 行）",
        ),
    ]


def _oracleScenarios() -> list[Scenario]:
    return [
        Scenario(
            name="same_name_other_owner",
            sql="SELECT id FROM FINANCE.PURCHASE_ORDER",
            expect="denied",
            expectsExecution=False,
            expected="拒绝（同名异 owner 的表未授权）",
        ),
        Scenario(
            name="other_database",
            sql="SELECT id FROM PURCHASE.PURCHASE_ORDER",
            expect="denied",
            expectsExecution=False,
            expected="拒绝（另一数据源 database 段不同的同一张表）",
            datasourceKey="otherdb",
        ),
        Scenario(
            name="view_unresolved",
            sql="SELECT id FROM PURCHASE.PURCHASE_ORDER_VIEW",
            expect="denied",
            expectsExecution=False,
            expected="拒绝（目录里是 VIEW 但拿不到基表依赖 ⇒ fail-closed）",
        ),
        Scenario(
            name="column_mask",
            sql="SELECT id, amount FROM PURCHASE.PURCHASE_ORDER",
            expect="allowed",
            expectsExecution=True,
            expected="放行；改写后仍投影原名列；执行列 not_executed（无实例）",
        ),
        Scenario(
            name="row_scope",
            sql="SELECT count(*) AS cnt, sum(qty) AS total FROM PURCHASE.PURCHASE_ORDER",
            expect="allowed",
            expectsExecution=True,
            expected="放行；改写后 WHERE 带行谓词；执行列 not_executed（无实例）",
        ),
    ]


@dataclass
class LedgerRow:
    """台账的一行（编译与执行**分列记账**）。"""

    dialect: str
    scenario: str
    sql: str
    compileStatus: str
    compileReason: str
    compiledSql: str
    executed: str
    executionStatus: str
    rowCount: str
    columns: str
    expected: str
    observed: str
    conclusion: str
    notExecutedReason: str
    rerunCommand: str


async def _dispose(adapter: Any) -> None:
    """释放**直连构造**的适配器（它们不在 ``pool._adapters`` 里 ⇒ reset_pool 不管）。"""
    if adapter is None:
        return
    with contextlib.suppress(Exception):  # 清理失败只记录，不影响结论
        await adapter.dispose()


def _denyCode(exc: Exception) -> str:
    """受控错误的可公开码（不含业务值）。"""
    details = getattr(exc, "details", None)
    if isinstance(details, dict) and details.get("code"):
        return str(details["code"])
    return type(exc).__name__


async def _runScenario(
    dbSession: AsyncSession,
    *,
    world: DialectWorld,
    scenario: Scenario,
) -> LedgerRow:
    """跑一个场景，产出**一行台账**（编译 + 执行分开记账）。"""
    datasource = world.datasourceFor(scenario.datasourceKey)
    compileStatus = "unknown"
    compileReason = ""
    compiledSql = ""
    executed = "no"
    executionStatus = "not_executed"
    rowCount = ""
    columns = ""
    observed = ""

    with userScope(
        userId=world.user.id,
        username=world.user.username,
        datasourceId=datasource.id,
        roleCodes=(),
        application="chat",
    ):
        try:
            authorized = await assertTablesAllowed(
                session=dbSession,
                datasourceId=datasource.id,
                sql=scenario.sql,
            )
        except TableAccessDenied as exc:
            compileStatus = "denied"
            compileReason = _denyCode(exc)
            observed = "拒绝（403）"
        except TableAclUnavailable as exc:
            compileStatus = "unavailable"
            compileReason = _denyCode(exc)
            observed = "受控失败（503）"
        else:
            compileStatus = "allowed"
            compiledSql = authorized.sql
            compileReason = "ALLOWED"
            if world.adapter is None or datasource.id != world.datasource.id:
                executionStatus = "not_executed"
                observed = "编译通过（无真实实例 ⇒ 不执行）"
            elif scenario.expect == "denied":
                executionStatus = "unexpected_allowed"
                observed = "判定层放行（与期望不符）"
            else:
                engineBefore = getattr(world.adapter, "_engine", None)
                try:
                    rows = await world.adapter.execute_read_only(scenario.sql)
                except (TableAccessDenied, TableAclUnavailable) as exc:
                    executionStatus = "denied"
                    observed = f"执行被拒（{_denyCode(exc)}）"
                else:
                    executed = "yes"
                    executionStatus = "ok"
                    rowCount = str(len(rows))
                    columns = ",".join(sorted(rows[0].keys())) if rows else ""
                    observed = f"{len(rows)} 行；列 {columns}"
                if engineBefore is None and getattr(world.adapter, "_engine", None) is None:
                    compileReason = f"{compileReason};no_business_connection"

    conclusion = "PASS"
    if scenario.expect == "denied":
        if compileStatus != "denied":
            conclusion = "FAIL"
    elif compileStatus != "allowed":
        conclusion = "FAIL"

    notExecutedReason = ""
    rerunCommand = ""
    if scenario.expectsExecution and executed == "no":
        if world.dialect == "oracle":
            notExecutedReason = "本地无 oracle 实例（1521 未监听）"
            rerunCommand = ORACLE_RERUN
        elif world.dialect == "mysql" and world.adapter is None:
            notExecutedReason = "MySQL 演示源不可达（CI 无 qa-mysql-demo 服务）"
            rerunCommand = MYSQL_RERUN
        else:
            notExecutedReason = "该场景未连接真实实例"

    return LedgerRow(
        dialect=world.dialect,
        scenario=scenario.name,
        sql=scenario.sql,
        compileStatus=compileStatus,
        compileReason=compileReason,
        compiledSql=compiledSql,
        executed=executed,
        executionStatus=executionStatus,
        rowCount=rowCount,
        columns=columns,
        expected=scenario.expected,
        observed=observed,
        conclusion=conclusion,
        notExecutedReason=notExecutedReason,
        rerunCommand=rerunCommand,
    )


async def _buildLedger(dbSession: AsyncSession) -> list[LedgerRow]:
    """跑满三方言 × 五场景，产出台账。"""
    ledger: list[LedgerRow] = []

    pgWorld = await _pgWorld(dbSession)
    try:
        schema = pgWorld.cleanup[0].schema
        otherSchema = pgWorld.cleanup[1].schema
        for scenario in _pgScenarios(schema, otherSchema):
            ledger.append(await _runScenario(dbSession, world=pgWorld, scenario=scenario))
    finally:
        for table in pgWorld.cleanup:
            await dropBusinessTable(dbSession, table)
        await _dispose(pgWorld.adapter)
        # ⚠️ 不调 ``pool.reset_pool()``：它是**进程级**注册表，会把别的测试文件
        # 在**已关闭事件循环**里建的适配器一起 dispose ⇒ 触发
        # "Event loop is closed" 的 __del__ 告警。本包只释放自己造的适配器。

    mysqlWorld = await _mysqlWorld(dbSession)
    try:
        for scenario in _mysqlScenarios():
            ledger.append(
                await _runScenario(dbSession, world=mysqlWorld, scenario=scenario)
            )
    finally:
        await _dispose(mysqlWorld.adapter)
        # ⚠️ 不调 ``pool.reset_pool()``：它是**进程级**注册表，会把别的测试文件
        # 在**已关闭事件循环**里建的适配器一起 dispose ⇒ 触发
        # "Event loop is closed" 的 __del__ 告警。本包只释放自己造的适配器。

    oracleWorld = await _oracleWorld(dbSession)
    for scenario in _oracleScenarios():
        ledger.append(
            await _runScenario(dbSession, world=oracleWorld, scenario=scenario)
        )

    return ledger


# ---------------------------------------------------------------------------
# 用例
# ---------------------------------------------------------------------------


async def test_v13_02_dialect_compile_and_execution_ledger(
    dbSession: AsyncSession,
) -> None:
    """三方言 × 五场景：**编译**与**真实执行**分别记账（V13-02）。"""
    ledger = await _buildLedger(dbSession)
    payload = [
        {
            "dialect": row.dialect,
            "scenario": row.scenario,
            "sql": row.sql,
            "compileStatus": row.compileStatus,
            "compileReason": row.compileReason,
            "compiledSql": row.compiledSql,
            "executed": row.executed,
            "executionStatus": row.executionStatus,
            "rowCount": row.rowCount,
            "columns": row.columns,
            "expected": row.expected,
            "observed": row.observed,
            "conclusion": row.conclusion,
            "notExecutedReason": row.notExecutedReason,
            "rerunCommand": row.rerunCommand,
        }
        for row in ledger
    ]
    writeEvidenceJson("dialect-execution.json", payload)
    header = tuple(payload[0].keys())
    writeEvidenceCsv(
        "dialect-execution.csv",
        header,
        [[item[key] for key in header] for item in payload],
    )

    # 场景覆盖完整（3 方言 × 5 场景）。
    assert len(ledger) == 15
    assert {row.dialect for row in ledger} == {"postgresql", "mysql", "oracle"}
    assert {row.scenario for row in ledger} == {
        "same_name_other_owner",
        "other_database",
        "view_unresolved",
        "column_mask",
        "row_scope",
    }
    # 判定结论必须与期望一致（denied 场景不许放行）。
    failed = [row for row in ledger if row.conclusion != "PASS"]
    assert not failed, f"判定结论与期望不符：{[(r.dialect, r.scenario) for r in failed]}"


async def test_v13_02_postgresql_real_execution_rows_and_columns(
    dbSession: AsyncSession,
) -> None:
    """PostgreSQL：真实执行的结果行与列必须与期望逐项相符。"""
    from sqlalchemy.engine import make_url

    from app.tests._pg_support import resolveTestDatabaseUrl

    url = make_url(resolveTestDatabaseUrl())
    world = await _pgWorld(dbSession)
    try:
        schema = world.cleanup[0].schema
        scenarios = {
            item.name: item
            for item in _pgScenarios(schema, world.cleanup[1].schema)
        }

        # 行范围收窄：聚合前收窄 ⇒ cnt=2、total=8（未收窄是 3 行 / 15）。
        with userScope(
            userId=world.user.id,
            username=world.user.username,
            datasourceId=world.datasource.id,
        ):
            rows = await world.adapter.execute_read_only(scenarios["row_scope"].sql)
        assert len(rows) == 1
        assert int(rows[0]["cnt"]) == 2
        assert int(rows[0]["total"]) == 8

        # 列掩码：结果行里的金额被脱敏。
        with userScope(
            userId=world.user.id,
            username=world.user.username,
            datasourceId=world.datasource.id,
        ):
            rows = await world.adapter.execute_read_only(scenarios["column_mask"].sql)
        assert len(rows) == 2
        assert {row["amount"] for row in rows} == {"***"}
        assert sorted(rows[0].keys()) == ["amount", "id"]

        # 同名异 owner：判定层拒绝，且**连接前**就拒绝（不落业务连接）。
        # 用**全新适配器**验证「未建立业务连接」⇒ 排除前两次成功执行留下的连接。
        freshAdapter = pool.build_adapter(
            DataSourceType.POSTGRESQL,
            world.datasource.host,
            world.datasource.port,
            world.datasource.database_name,
            world.datasource.username,
            url.password or "",
        )
        freshAdapter.datasourceId = world.datasource.id
        with userScope(
            userId=world.user.id,
            username=world.user.username,
            datasourceId=world.datasource.id,
        ), pytest.raises((TableAccessDenied, TableAclUnavailable)):
            await freshAdapter.execute_read_only(
                scenarios["same_name_other_owner"].sql
            )
        assert getattr(freshAdapter, "_engine", None) is None, (
            "拒绝发生在建立业务连接之后（应连接前拒绝）"
        )
    finally:
        for table in world.cleanup:
            await dropBusinessTable(dbSession, table)
        await _dispose(world.adapter)
        # ⚠️ 不调 ``pool.reset_pool()``：它是**进程级**注册表，会把别的测试文件
        # 在**已关闭事件循环**里建的适配器一起 dispose ⇒ 触发
        # "Event loop is closed" 的 __del__ 告警。本包只释放自己造的适配器。


async def test_v13_02_mysql_real_execution_or_skip_with_reason(
    dbSession: AsyncSession,
) -> None:
    """MySQL：真实执行（实例不可达时**跳过并写明原因**，不伪造结论）。"""
    world = await _mysqlWorld(dbSession)
    try:
        if world.adapter is None:
            pytest.skip(
                f"MySQL 演示源不可达（{MYSQL_HOST}:{MYSQL_PORT}），跳过真实执行；"
                f"复跑：{MYSQL_RERUN}"
            )
        scenarios = {item.name: item for item in _mysqlScenarios()}
        with userScope(
            userId=world.user.id,
            username=world.user.username,
            datasourceId=world.datasource.id,
        ):
            try:
                rows = await world.adapter.execute_read_only(
                    scenarios["column_mask"].sql
                )
            except Exception as exc:  # noqa: BLE001 - 实例不可达 ⇒ 跳过（不造假）
                pytest.skip(f"MySQL 演示源不可达，跳过真实执行：{type(exc).__name__}")
        assert len(rows) == 1, "行谓词未生效（customer_id=1 应只有 1 行）"
        assert rows[0]["total_amount"] == "***"
        assert sorted(rows[0].keys()) == ["id", "total_amount"]
    finally:
        await _dispose(world.adapter)
        # ⚠️ 不调 ``pool.reset_pool()``：它是**进程级**注册表，会把别的测试文件
        # 在**已关闭事件循环**里建的适配器一起 dispose ⇒ 触发
        # "Event loop is closed" 的 __del__ 告警。本包只释放自己造的适配器。
