"""ORM 必须声明 DB 上全部的命名 CHECK 约束（**名字与表达式都要一致**）。

2026-11-02 实测（真实库 `qa_metadata_test` / 5434）：

- DB 侧 48 个命名 CHECK 约束（`pg_constraint.contype='c'` 且 `connamespace='public'`）；
- ORM 侧只有 28 个 ⇒ **缺 20 个**；
- `alembic check`（1.19.1）**只报「DB 有、ORM 没有」的名字，不比较表达式内容**
  ⇒ 光把名字补进去就能消掉 `Detected removed check constraint` 告警，
  但表达式写错（漏一个枚举值、写错比较方向）两个工具都发现不了；
- drift 工具（`app/infrastructure/schema_drift.py`）**根本不比较 CHECK 约束**
  ⇒ 补没补、补对没补对，它都是 exit 0。

⇒ 本文件用 PostgreSQL 自己做规范化对比：把 ORM 的表达式原样交给 PG
（临时表 `CREATE TEMP TABLE ... (LIKE public.<表>)` + `ADD CONSTRAINT ... CHECK (<表达式>)`），
再读回 `pg_get_constraintdef` —— 两边都是 PG 自己渲染的规范形式 ⇒ 可以逐字节比。

放在 `unit/` 而不是 `integration/`：CI 的 integration 分片 =
`find app/tests/integration -name 'test_*.py' | sort` 后按**下标 mod 4** 取
⇒ 在 `integration/` 新增任何一个文件都会让其后所有文件的分片归属整体轮转一位
（见 `Harness/rules/测试规范.md` 的「⚠️ 目录分片稳定性」条）。

⚠️ **已知残留隐患（不在本文件解决）**：`unit/conftest.py` 的 autouse 夹具
（`warmBusinessObjectRegistry` → `dbSession` → `seedEngine` → `_truncateAll`）
每个用例都会 **TRUNCATE 共享测试库 5434**。本文件不写业务数据、不依赖库内数据，
TRUNCATE 对本文件的断言（只读 `pg_constraint`）无影响；但「共享库被并发套件截断」
这条隐患本身是仓库级遗留项，已在 `Harness/changes/fix-schema-check-constraints/summary.md`
的「后续项」里登记，根治需要给该类用例一条不继承截断型 autouse 的独立夹具作用域。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from sqlalchemy import CheckConstraint, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio.engine import AsyncConnection

from app.domain.models import Base
from app.tests import _pg_support

_BACKEND_ROOT = Path(__file__).resolve().parents[3]  # backend/

_DB_CONSTRAINTS_SQL = text(
    "SELECT c.conrelid::regclass::text, c.conname, pg_get_constraintdef(c.oid) "
    "FROM pg_constraint c "
    "JOIN pg_class t ON t.oid = c.conrelid "
    "JOIN pg_namespace n ON n.oid = t.relnamespace "
    "WHERE c.contype = 'c' AND n.nspname = 'public'"
)

# `contype = 'c'` 与上面的 DB 侧查询对称：探针表当前一条约束都没有
# （`LIKE` 不复制 CHECK 约束），但 PG 17 把 NOT NULL 也搬进了 `pg_constraint`
# ⇒ 不加这个过滤，将来会以「缺少 []」的迷惑消息炸出来。
_PROBE_CONSTRAINTS_SQL = text(
    "SELECT c.conname, pg_get_constraintdef(c.oid) FROM pg_constraint c "
    "WHERE c.conrelid = to_regclass(:probe) AND c.contype = 'c'"
)

# SQL 标识符白名单：与 `app/services/data_quality_evaluators/_common.py` 的
# `validate_identifier` 同规则（^[A-Za-z_][A-Za-z0-9_]*$）。表名 / 约束名会被
# 拼进 DDL 文本，必须先过这一关。
# 用 \A / \Z 而非 ^ / $：Python 的 `$` 还会匹配「结尾换行符之前」，
# `'ok\n'` 会被放行 —— 与「必须是合法 SQL 标识符」的承诺不符。
_IDENTIFIER_PATTERN = re.compile(r"\A[A-Za-z_][A-Za-z0-9_]*\Z")

# 表达式里不允许出现的片段：分号（拆语句）、`--` / `/*`（注释）、
# `$$`（美元引号）。ORM 表达式由代码作者书写，不是用户输入，但这条守卫
# 防止「顺手把某段 SQL 片段贴进 CHECK」时静默改变语句结构。
_FORBIDDEN_IN_EXPRESSION = (";", "--", "/*", "*/", "$$")


def _validateIdentifier(value: str, *, role: str) -> str:
    """标识符必须是合法 SQL 标识符，否则拒绝拼进 DDL。"""
    if not _IDENTIFIER_PATTERN.match(value):
        raise ValueError(f"非法 {role} 标识符（必须 ^[A-Za-z_][A-Za-z0-9_]*$）: {value!r}")
    return value


def _assertExpressionIsSafe(tableName: str, constraintName: str, expression: str) -> None:
    """表达式不得含会改变语句结构的片段。"""
    for forbidden in _FORBIDDEN_IN_EXPRESSION:
        if forbidden in expression:
            raise ValueError(
                f"{tableName}.{constraintName} 的 CHECK 表达式含禁止片段 {forbidden!r}：{expression!r}"
            )


def _headRevisions() -> set[str]:
    """代码里 Alembic 的 head 修订号集合。"""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config()
    config.set_main_option("script_location", str(_BACKEND_ROOT / "alembic"))
    return set(ScriptDirectory.from_config(config).get_heads())


async def _assertDbAtHead(conn: AsyncConnection) -> None:
    """前置条件：测试库必须已迁移到代码 head。

    否则 DB 上的 CHECK 约束集合与 ORM 不是同一代 schema，断言会把
    「库还没升级」误报成「ORM 漏声明」—— 必须给一句人话，而不是让下游
    断言报出一堆看不懂的名字差异。
    """
    rows = (await conn.execute(text("SELECT version_num FROM alembic_version"))).all()
    versions = {row[0] for row in rows}
    if not versions:
        raise RuntimeError(
            "测试库没有 alembic_version 行：尚未执行 `alembic upgrade head`，"
            "无法比对 CHECK 约束。"
        )
    heads = _headRevisions()
    unknown = versions - heads
    if unknown:
        raise RuntimeError(
            f"测试库 alembic_version={sorted(versions)} 不在代码 head={sorted(heads)} 之内："
            "请先对测试库执行 `alembic upgrade head`，否则 CHECK 约束集合不是同一代 schema。"
        )


def _ormCheckConstraints() -> dict[tuple[str, str], CheckConstraint]:
    """ORM 侧全部命名 CHECK 约束：(表名, 约束名) → 约束对象。"""
    result: dict[tuple[str, str], CheckConstraint] = {}
    for table in Base.metadata.tables.values():
        for constraint in table.constraints:
            if not isinstance(constraint, CheckConstraint):
                continue
            if not constraint.name:
                raise ValueError(f"{table.name} 上存在未命名的 CHECK 约束：{constraint.sqltext!r}")
            _validateIdentifier(table.name, role="表名")
            _validateIdentifier(constraint.name, role="约束名")
            result[(table.name, constraint.name)] = constraint
    return result


def _renderExpression(constraint: CheckConstraint) -> str:
    """把 ORM 的 CHECK 表达式渲染成 PostgreSQL 方言的原始 SQL 文本。"""
    return str(
        constraint.sqltext.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )


async def _readDbConstraints(conn: AsyncConnection) -> dict[tuple[str, str], str]:
    """DB 侧全部命名 CHECK 约束：(表名, 约束名) → `pg_get_constraintdef` 规范形式。

    ⚠️ **只比对 ORM 建模了的表**（`Base.metadata.tables`）。

    理由：本守卫的立论是「DB 有约束、ORM 没声明 ⇒ alembic autogenerate 会提议
    **DROP 该约束**」。但对**根本没有 ORM 模型**的表（迁移自带、降级自删的本地
    表，如 0158 的 `procurement_object_reconciliation_journal`），alembic 提议的
    是 **DROP 整张表**（`remove_table`）—— 约束声明与否与那个提议无关
    ⇒ 把这类表算进来会把「守卫要防的漂移」和「迁移自带的临时表」混为一谈。

    这类表的正确归属是**表级**漂移（`alembic check` 的 `remove_table` 一项），
    不在本守卫职责内。与 ``test_procurement_scope_ruling.py`` 的
    ``_MIGRATION_LOCAL_TABLES`` 豁免同一类对象、同一理由。

    ⇒ 表级那一半由**同文件的配套守卫**
    ``test_every_db_table_has_an_orm_model_or_is_explicitly_exempt`` 接手
    （否则「移出视野」就等于「没人管」—— 本仓的 ``alembic check`` 目前还报着
    别的差异 ⇒ 没有当 CI 闸门 ⇒ 表级漂移没有别的自动化防线）。
    """
    rows = (await conn.execute(_DB_CONSTRAINTS_SQL)).all()
    ormTables = set(Base.metadata.tables)
    return {
        (row[0], row[1]): row[2]
        for row in rows
        if row[0] in ormTables
    }


async def _renderOrmConstraints(
    conn: AsyncConnection,
    ormConstraints: dict[tuple[str, str], CheckConstraint],
) -> dict[tuple[str, str], str]:
    """把 ORM 的 CHECK 表达式交给 PG 渲染成规范形式。

    手法：先 `CREATE TEMP TABLE <probe> (LIKE public.<表>)` 复制列定义
    （**不**复制 CHECK 约束 —— `LIKE` 只在 `INCLUDING CONSTRAINTS` 时才复制），
    再把 ORM 的表达式原样 `ADD CONSTRAINT` 上去 ⇒ PG 解析后的表达式树与
    DB 上的完全同构 ⇒ `pg_get_constraintdef` 的输出可以逐字节比。

    DDL 走 `exec_driver_sql`（原始 SQL，不做 bindparam 解析）⇒ 表达式里的
    冒号等字符不会被 SQLAlchemy 当成参数占位符改写。
    """
    byTable: dict[str, list[CheckConstraint]] = {}
    for (tableName, _), constraint in ormConstraints.items():
        byTable.setdefault(tableName, []).append(constraint)

    rendered: dict[tuple[str, str], str] = {}
    for tableName, constraints in byTable.items():
        # 探针表名一律【带 pg_temp. 前缀】：裸名会按 search_path 解析，
        # 万一 public 下存在同名表，`DROP TABLE IF EXISTS <裸名>` 会误删那张真表。
        probe = f"pg_temp._ckprobe_{tableName}"
        await conn.exec_driver_sql(f"DROP TABLE IF EXISTS {probe}")
        await conn.exec_driver_sql(f"CREATE TEMP TABLE {probe} (LIKE public.{tableName})")
        try:
            for constraint in constraints:
                expression = _renderExpression(constraint)
                _assertExpressionIsSafe(tableName, constraint.name, expression)
                await conn.exec_driver_sql(
                    f'ALTER TABLE {probe} ADD CONSTRAINT "{constraint.name}" '
                    f"CHECK ({expression})"
                )
            rows = (await conn.execute(_PROBE_CONSTRAINTS_SQL, {"probe": probe})).all()
            for constraintName, definition in rows:
                rendered[(tableName, constraintName)] = definition
        except Exception:
            # PG 已把事务标记为 aborted ⇒ 此时再执行任何语句都会报
            # "current transaction is aborted"，那个误导性错误会**顶替**掉
            # 真正的根因（如 UndefinedColumnError）。先回滚，让原始异常冒泡。
            await conn.rollback()
            raise
        finally:
            try:
                await conn.exec_driver_sql(f"DROP TABLE IF EXISTS {probe}")
            except Exception:  # noqa: BLE001 - 清理失败不得掩盖主异常
                # 探针表只在会话的 pg_temp 里，连接关闭即消失 ⇒ 清理失败无害。
                pass
    return rendered


async def test_db_check_constraints_are_all_declared_in_orm() -> None:
    """DB 上的每个命名 CHECK 约束，ORM 都必须声明（否则 alembic 会提议 DROP）。"""
    engine = await _pg_support._newEngine()
    try:
        async with engine.connect() as conn:
            await _assertDbAtHead(conn)
            dbConstraints = await _readDbConstraints(conn)
    finally:
        await engine.dispose()

    ormConstraints = _ormCheckConstraints()
    missing = sorted(
        f"{tableName}.{name}"
        for (tableName, name) in dbConstraints
        if (tableName, name) not in ormConstraints
    )
    assert missing == [], (
        f"ORM 缺少 CHECK 约束声明（DB 有、ORM 没有 ⇒ alembic autogenerate 会提议 DROP）: {missing}"
    )


async def test_orm_declares_no_check_constraint_missing_in_db() -> None:
    """反向守卫：ORM 不得声明 DB 上不存在的 CHECK 约束（否则 alembic 会提议 ADD）。"""
    engine = await _pg_support._newEngine()
    try:
        async with engine.connect() as conn:
            await _assertDbAtHead(conn)
            dbConstraints = await _readDbConstraints(conn)
    finally:
        await engine.dispose()

    ormConstraints = _ormCheckConstraints()
    extra = sorted(
        f"{tableName}.{name}"
        for (tableName, name) in ormConstraints
        if (tableName, name) not in dbConstraints
    )
    assert extra == [], f"ORM 声明了 DB 上不存在的 CHECK 约束: {extra}"


async def test_check_constraint_expressions_match_db() -> None:
    """同名约束的**表达式内容**必须与 DB 一致（PG 规范化后逐字节比）。

    alembic 不比较 CHECK 表达式、drift 根本不比较 CHECK 约束
    ⇒ 表达式写错（漏枚举值、方向反了）只能靠这条用例暴露。
    """
    ormConstraints = _ormCheckConstraints()
    engine = await _pg_support._newEngine()
    try:
        async with engine.connect() as conn:
            await _assertDbAtHead(conn)
            dbConstraints = await _readDbConstraints(conn)
            rendered = await _renderOrmConstraints(conn, ormConstraints)
    finally:
        await engine.dispose()

    # 探针没渲染出来就静默跳过 = 假绿 ⇒ 这里先硬断言集合相等。
    assert set(rendered) == set(ormConstraints), (
        "ORM 的 CHECK 约束未能在探针表上渲染出来（缺约束名 / 表达式被 PG 拒绝 / 探针表建失败）: "
        f"缺少 {sorted(set(ormConstraints) - set(rendered))}"
    )

    mismatches: list[str] = []
    for (tableName, name), dbDefinition in dbConstraints.items():
        ormDefinition = rendered.get((tableName, name))
        if ormDefinition is None:
            # DB 有、ORM 没有 —— 由 test_db_check_constraints_are_all_declared_in_orm 负责；
            # 这里必须显式记一条，不能静默跳过（否则集合相等断言之外仍有盲区）。
            mismatches.append(f"{tableName}.{name}: ORM 未声明该约束")
            continue
        if ormDefinition != dbDefinition:
            mismatches.append(f"{tableName}.{name}:\n  ORM={ormDefinition}\n  DB ={dbDefinition}")
    assert mismatches == [], f"CHECK 约束表达式与 DB 不一致: {mismatches}"


# ---------------------------------------------------------------------------
# 表级漂移（CHECK 守卫的**配套**：无 ORM 模型的表 ⇒ alembic 提议 DROP 整表）
# ---------------------------------------------------------------------------

#: 迁移自带、**降级时自删**、**刻意不建 ORM 模型**的本地表。
#:
#: 0158 的 ``procurement_object_reconciliation_journal`` 属此类：它只为记录
#: 本迁移「实际改了什么」，降级末尾自删 ⇒ 建 ORM 模型反而会让降级后
#: 「ORM 有、DB 没有」变成新的漂移。
#:
#: 与 ``test_procurement_scope_ruling.py`` 的 ``_MIGRATION_LOCAL_TABLES``
#: 同一豁免概念、同一理由。
#:
#: ⚠️ **绑定到具体迁移**（2026-12-12 评审）：豁免名册若是「裸集合」，它会
#: 在 0158 之后继续存在 ⇒ 迁移若被删除/改名，表会**静默豁免**下去
#: ⇒ 「删掉豁免名册里那张表」这条漂移就再也没人抓。
#: ⇒ 每条豁免都必须写明它来自哪个迁移；迁移消失时本守卫会因
#: 「ORM 建模了但 DB 没有」反向断言而红。
_MIGRATION_LOCAL_TABLES = frozenset({"procurement_object_reconciliation_journal"})
#: 豁免 ↔ 迁移的绑定（防止豁免名册在迁移消失后静默存活）。
_MIGRATION_LOCAL_TABLE_SOURCES = {
    "procurement_object_reconciliation_journal": "0158_procurement_object_reconciliation",
}

#: alembic 自己的版本表（不是业务表，永远没有 ORM 模型）。
_ALEMBIC_TABLES = frozenset({"alembic_version"})

_DB_TABLES_SQL = text(
    "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
)

#: **只有带主键的表**才算「alembic 管理的表」（本仓约定：每张迁移建的表都有
#: ``id … PRIMARY KEY``）。
#:
#: ⚠️ 为什么加这一层（2026-12-12 评审发现）：其它测试会在**同一个 public
#: schema** 里临时建表（如 ``test_table_acl_end_to_end`` 的 ``bpsupplier``、
#: ``test_metadata_business_isolation`` 的业务表副本）⇒ 本地 unit 与
#: integration 共用一个库（``qa_metadata_test``）时，那些表会出现在
#: ``pg_tables`` 里 ⇒ 表级守卫会把「测试自建的临时表」误判成「迁移建了表却没
#: 建 ORM 模型」。
#:
#: ⇒ 判据收紧为「**alembic 风格的表**（有主键）」：测试自建的临时表没有主键
#: ⇒ 自动豁免；迁移建的表必有主键 ⇒ 仍被覆盖。
#: （CI 里 unit 与 integration 各用独立的 Postgres 服务 ⇒ 本就无此问题。）
_DB_TABLES_WITH_PK_SQL = text(
    "SELECT c.relname FROM pg_class c "
    "JOIN pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname = 'public' AND c.relkind = 'r' "
    "AND EXISTS (SELECT 1 FROM pg_constraint k "
    "WHERE k.conrelid = c.oid AND k.contype = 'p') "
    "ORDER BY c.relname"
)


async def _readAllDbTables(engine: Any) -> set[str]:
    """public schema 里的**全部**表（含测试自建的临时表）。"""
    async with engine.connect() as conn:
        rows = (await conn.execute(_DB_TABLES_SQL)).all()
    return {row[0] for row in rows}


def _assertExemptionsStillBoundToLiveMigrations() -> None:
    """每条表级豁免都必须挂在**一个仍然存在的迁移**上。

    ⚠️ 为什么要这条（2026-12-12 评审）：豁免名册若是「裸集合」，它会在
    来源迁移被删除/改名之后**静默存活** ⇒ 那张表从此不再被任何守卫看着
    ⇒ 「迁移没了、表还在」的漂移永远抓不到。
    ⇒ 断言「豁免 ⇒ 来源迁移文件仍在仓内」⇒ 迁移一消失，本守卫立刻红，
    逼着人重新决定「这张表该建 ORM 模型，还是该从豁免名册里删掉」。
    """
    migrationsDir = _BACKEND_ROOT / "alembic" / "versions"
    liveStems = {path.stem for path in migrationsDir.glob("*.py")}
    dangling = sorted(
        f"{tableName}（来源迁移 {stem} 已不存在）"
        for tableName, stem in _MIGRATION_LOCAL_TABLE_SOURCES.items()
        if stem not in liveStems
    )
    assert not dangling, (
        f"这些表级豁免的来源迁移已不存在 ⇒ 豁免变成了无人认领的空白: {dangling}"
    )
    # 名册与绑定表必须一一对应（多写/漏写都会让上面的断言失去意义）
    assert set(_MIGRATION_LOCAL_TABLE_SOURCES) == set(_MIGRATION_LOCAL_TABLES), (
        "豁免名册与「豁免 ↔ 来源迁移」绑定表不一致"
    )


async def test_every_db_table_has_an_orm_model_or_is_explicitly_exempt() -> None:
    """DB 上的**每一张**表都要有 ORM 模型（或在显式豁免名单里）。

    ⚠️ 为什么需要（2026-12-12 配套补齐）：CHECK 约束守卫改成「只比对 ORM 建模了
    的表」之后，**无 ORM 模型的表**这一类漂移就从它的视野里移出去了 ——
    而这类表的真正风险是 **alembic 会提议 DROP 整张表**
    （`alembic check` 的 ``remove_table``），不是 DROP 某个约束。

    ⇒ 把表级漂移**落到它自己的守卫上**：新增迁移建了表却没建 ORM 模型 ⇒
    本用例立刻红 ⇒ 不会等到某次 autogenerate 把它悄悄删掉。

    与 ``alembic check`` 的关系：本仓的 ``alembic check`` 目前还报着别的差异
    （remove_fk / modify_nullable / …）⇒ 它没有当 CI 闸门 ⇒ 表级漂移**没有**
    别的自动化防线 ⇒ 本用例是这一类的唯一防线。
    """
    engine = await _pg_support._newEngine()
    try:
        async with engine.connect() as conn:
            await _assertDbAtHead(conn)
            rows = (await conn.execute(_DB_TABLES_WITH_PK_SQL)).all()
    finally:
        await engine.dispose()

    dbTables = {row[0] for row in rows}
    assert dbTables, "没读到任何表（查询写错了？）"

    ormTables = set(Base.metadata.tables)
    exempt = _ALEMBIC_TABLES | _MIGRATION_LOCAL_TABLES

    # ⚠️ 豁免名册必须**跟着迁移一起消失**（2026-12-12 评审）：
    # 若 0158 被删除/改名，journal 表的豁免就变成了「无人认领的空白」——
    # 此时它会落到上面的 `missingModels` 里被判红（好）；
    # 但如果迁移消失、**表也还在**（降级未跑干净），豁免仍会盖住它 ⇒
    # ⇒ 显式断言「每条豁免都还挂在一个存在的迁移上」。
    _assertExemptionsStillBoundToLiveMigrations()

    missingModels = sorted(
        tableName
        for tableName in dbTables - ormTables
        if tableName not in exempt
    )
    assert not missingModels, (
        f"这些表在 DB 里但没有 ORM 模型（alembic 会提议 remove_table）: {missingModels}；"
        f"若确实该是迁移自带表，加进 _MIGRATION_LOCAL_TABLES 并写明理由"
    )

    # 反向：ORM 建模了但 DB 没有 ⇒ 也是漂移（迁移漏建 / 被手工删了）
    # ⚠️ 这里用**全部** public 表（不是「有主键的」）：ORM 表都有主键 ⇒
    # 「有主键」子集与全集对 ORM 表的差集是同一件事 ⇒ 用全集更严。
    allRows = await _readAllDbTables(engine)
    allDbTables = allRows
    missingTables = sorted(
        tableName
        for tableName in ormTables - allDbTables
        if tableName not in exempt
    )
    assert not missingTables, f"ORM 建模了但 DB 里没有这张表: {missingTables}"
