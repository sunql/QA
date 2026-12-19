"""B03-PG：PostgreSQL 公共测试夹具按实际状态清理（PG01–PG08）。

真实 PostgreSQL + 完整 API 链路（Harness/rules/测试规范.md）：
- full / shadow / selective 三模式经 ``QA_TEST_PG_RESET`` 切换；
- 非白名单主机、错误库名、缺连接零清理；未知模式告警并回退 full；
- 序列（serial / identity / 回滚 nextval / setval / 无归属）、反向 FK 闭包、
  DDL 变更、特殊触发器、授权错误、锁冲突与取消均有真实库断言；
- 全空 / 稀疏 / 接近全量写入下记录真实清理表数与耗时。
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import asyncpg
import pytest
from httpx import AsyncClient
from sqlalchemy import event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import getSettings
from app.tests import _pg_support

pytestmark = pytest.mark.asyncio

_TEMP_PREFIX = "b03t_"
_LIMITED_ROLE = f"{_TEMP_PREFIX}limited"


@contextmanager
def captureTruncateSql(engine: Any) -> Iterator[list[str]]:
    """捕获引擎实际下发的 TRUNCATE 语句（只读观测，不改执行路径）。"""
    statements: list[str] = []

    def _capture(
        conn: Any,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: bool,
    ) -> None:
        if "TRUNCATE TABLE" in statement.upper():
            statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", _capture)
    try:
        yield statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _capture)


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


async def tableCount(engine: Any) -> int:
    async with engine.connect() as conn:
        return await conn.scalar(
            text("SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version'")
        ) or 0


async def nonEmptyTables(engine: Any) -> list[str]:
    """独立批量 EXISTS 探测真实非空业务表（不依赖被测模块的实现）。"""
    async with engine.connect() as conn:
        names = (
            await conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname='public' AND tablename<>'alembic_version' ORDER BY 1"
                )
            )
        ).scalars().all()
        if not names:
            return []
        probe = " UNION ALL ".join(
            f"SELECT '{n}' AS name, EXISTS(SELECT 1 FROM public.{quoted(n)}) AS has_rows"
            for n in names
        )
        rows = (await conn.execute(text(probe))).all()
        return [r[0] for r in rows if r[1]]


async def rowCount(engine: Any, tableName: str) -> int:
    async with engine.connect() as conn:
        return await conn.scalar(text(f"SELECT count(*) FROM public.{quoted(tableName)}")) or 0


async def sequenceLastValue(engine: Any, seqName: str) -> int | None:
    async with engine.connect() as conn:
        return await conn.scalar(
            text("SELECT last_value FROM pg_sequences WHERE schemaname='public' AND sequencename=:n"),
            {"n": seqName},
        )


async def alembicVersion(engine: Any) -> str | None:
    async with engine.connect() as conn:
        return await conn.scalar(text("SELECT version_num FROM public.alembic_version"))


async def dropTempObjects(engine: Any, extraSql: tuple[str, ...] = ()) -> None:
    """清理本文件创建的 ``b03t_`` 临时对象，避免影响后续用例的 schema 判定。"""
    async with engine.begin() as conn:
        rows = await conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename LIKE :p"),
            {"p": f"{_TEMP_PREFIX}%"},
        )
        for (name,) in rows:
            await conn.execute(text(f"DROP TABLE IF EXISTS public.{quoted(name)} CASCADE"))
        seqRows = await conn.execute(
            text("SELECT sequencename FROM pg_sequences WHERE schemaname='public' AND sequencename LIKE :p"),
            {"p": f"{_TEMP_PREFIX}%"},
        )
        for (name,) in seqRows:
            await conn.execute(text(f"DROP SEQUENCE IF EXISTS public.{quoted(name)} CASCADE"))
        await conn.execute(text(f"DROP FUNCTION IF EXISTS public.{_TEMP_PREFIX}noop_trig() CASCADE"))
        for ddl in extraSql:
            await conn.execute(text(ddl))


@pytest.fixture()
async def engine() -> Any:
    eng = await _pg_support._newEngine()
    try:
        yield eng
    finally:
        await dropTempObjects(eng)
        await eng.dispose()


@pytest.fixture()
def selectiveMode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QA_TEST_PG_RESET", "selective")


# ---------------------------------------------------------------------------
# 基线契约：旧路径对大量空表仍执行全量 TRUNCATE
# ---------------------------------------------------------------------------


async def test_baseline_fullTruncatesAllTablesEvenWhenMostlyEmpty(
    client: AsyncClient, engine: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("QA_TEST_PG_RESET", "full")
    resp = await client.post("/api/v1/wiki/pages", json={"title": "稀疏写入", "content": "仅 1 行"})
    assert resp.status_code == 201, resp.text
    before = await nonEmptyTables(engine)
    total = await tableCount(engine)
    assert 0 < len(before) <= 12 < total

    with captureTruncateSql(engine) as captured:
        await _pg_support._truncateAll(engine)

    assert len(captured) == 1
    truncated = [
        part.strip().split(".")[-1].strip('"')
        for part in captured[0].split("TABLE", 1)[1].split("RESTART IDENTITY", 1)[0].split(",")
    ]
    assert len(truncated) == total
    assert await nonEmptyTables(engine) == []


# ---------------------------------------------------------------------------
# PG01：主机/库名/连接守卫与未知模式回退
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "badUrl",
    [
        "postgresql+asyncpg://qa_user:x@10.0.0.8:5432/qa_metadata_test",
        "postgresql+asyncpg://qa_user:x@127.0.0.1:5435/qa_metadata",
        "postgresql+asyncpg://qa_user:x@127.0.0.1:5435/qa_metadata_testing",
    ],
)
async def test_pg01_rejectsUntrustedTargetBeforeCleanup(badUrl: str) -> None:
    from app.tests import _pg_reset

    with pytest.raises(RuntimeError, match="拒绝"):
        _pg_support.assertTestDatabase(badUrl)
    badEngine = create_async_engine(url=make_url(badUrl))
    try:
        with captureTruncateSql(badEngine) as captured, pytest.raises(RuntimeError):
            await _pg_reset.executeReset(badEngine)
        assert captured == []
    finally:
        await badEngine.dispose()


async def test_pg01_missingConnectionFailsFast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="真实 PG 测试需要"):
        _pg_support.resolveTestDatabaseUrl()


async def test_pg01_unknownModeWarnsAndFallsBackToFull(
    monkeypatch: pytest.MonkeyPatch, engine: Any, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("QA_TEST_PG_RESET", "turbo-delete")
    async with engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO public.wiki_page (page_id, title, content) VALUES ('pg01', 't', 'c')")
        )

    with caplog.at_level("WARNING"), captureTruncateSql(engine) as captured:
        await _pg_support._truncateAll(engine)

    assert any(
        "QA_TEST_PG_RESET" in rec.message and "turbo-delete" in rec.message
        for rec in caplog.records
    )
    assert len(captured) == 1
    assert await nonEmptyTables(engine) == []


async def test_pg01_actualDatabaseMismatchAbortsBeforeCleanup(engine: Any) -> None:
    """即使 engine.url 库名合法，连接后实际 current_database() 不符也必须零清理。"""
    from app.tests import _pg_reset

    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT current_database()")) == "qa_metadata_test"

    class _FakeResult:
        def scalar_one(self) -> str:
            return "qa_metadata"

    class _FakeConn:
        async def scalar(self, *args: Any, **kwargs: Any) -> str:
            return "qa_metadata"

    class _FakeBegin:
        async def __aenter__(self) -> _FakeConn:
            return _FakeConn()

        async def __aexit__(self, *args: Any) -> None:
            return None

    class _FakeEngine:
        url = engine.url

        def begin(self) -> _FakeBegin:
            return _FakeBegin()

    with pytest.raises(RuntimeError, match="库名"):
        await _pg_reset.executeReset(_FakeEngine())


# ---------------------------------------------------------------------------
# PG02：API 提交 + 独立连接原生 SQL 提交，两个 fixture 入口均清理且版本表不变
# ---------------------------------------------------------------------------


async def _verifyCommittedWritesCleared(apiClient: AsyncClient, engine: Any) -> None:
    from app.tests import _pg_reset

    created = await apiClient.post("/api/v1/wiki/pages", json={"title": "API 行", "content": "提交"})
    assert created.status_code == 201, created.text
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO public.audit_log (entity_type, entity_id, action, actor, created_at) "
                "VALUES ('native_sql', 1, 'CREATE', 'pg02', now())"
            )
        )
    versionBefore = await alembicVersion(engine)

    report = await _pg_reset.executeReset(engine)
    assert report.executedMode == "selective"
    assert {"wiki_page", "audit_log"} <= set(report.directTables)
    assert len(report.truncatedTables) < report.totalTables // 2
    assert await rowCount(engine, "wiki_page") == 0
    assert await rowCount(engine, "audit_log") == 0
    assert await alembicVersion(engine) == versionBefore


async def test_pg02_pgApiClientClearsApiAndNativeCommits(
    client: AsyncClient, engine: Any, selectiveMode: None
) -> None:
    await _verifyCommittedWritesCleared(client, engine)


async def test_pg02_pgClientFixtureClearsApiAndNativeCommits(
    pg_client: AsyncClient, engine: Any, selectiveMode: None
) -> None:
    await _verifyCommittedWritesCleared(pg_client, engine)


# ---------------------------------------------------------------------------
# PG03：序列与下一主键等价（nextval 回滚 / 删光行 / 非 1 起始 / identity / serial / 无归属）
# ---------------------------------------------------------------------------


async def _prepareSequenceCases(conn: Any) -> None:
    serialSeq = f"{_TEMP_PREFIX}seq_id_seq"
    identitySeq = f"{_TEMP_PREFIX}seq_ident_seq"
    unownedSeq = f"{_TEMP_PREFIX}seq_unowned"
    await conn.execute(
        text(
            f'CREATE TABLE public.{_TEMP_PREFIX}seq ('
            "id bigserial PRIMARY KEY, ident bigint GENERATED ALWAYS AS IDENTITY, val int)"
        )
    )
    await conn.execute(text(f"CREATE SEQUENCE public.{unownedSeq} START 5"))
    await conn.execute(text(f"SELECT nextval('{identitySeq}')"))
    await conn.execute(text(f"INSERT INTO public.{_TEMP_PREFIX}seq (val) VALUES (1)"))
    await conn.execute(text(f"DELETE FROM public.{_TEMP_PREFIX}seq"))
    await conn.execute(text(f"SELECT setval('public.{serialSeq}', 42, true)"))
    await conn.execute(text(f"SELECT nextval('public.{unownedSeq}')"))


async def test_pg03_sequenceResetParityWithFull(selectiveMode: None, engine: Any) -> None:
    from app.tests import _pg_reset

    serialSeq = f"{_TEMP_PREFIX}seq_id_seq"
    identitySeq = f"{_TEMP_PREFIX}seq_ident_seq"
    unownedSeq = f"{_TEMP_PREFIX}seq_unowned"
    await dropTempObjects(engine)
    async with engine.begin() as conn:
        await _prepareSequenceCases(conn)

    # 删除后回滚 nextval：行数为 0，但序列 last_value 已推进
    with pytest.raises(RuntimeError):
        async with engine.begin() as conn:
            await conn.execute(text(f"SELECT nextval('public.{serialSeq}')"))
            raise RuntimeError("rollback nextval")
    assert await rowCount(engine, f"{_TEMP_PREFIX}seq") == 0
    assert await sequenceLastValue(engine, serialSeq) is not None
    unownedBefore = await sequenceLastValue(engine, unownedSeq)

    selectiveReport = await _pg_reset.executeReset(engine, mode="selective")
    assert f"{_TEMP_PREFIX}seq" in selectiveReport.sequenceOnlyTables
    assert await sequenceLastValue(engine, serialSeq) is None
    assert await sequenceLastValue(engine, identitySeq) is None
    assert await sequenceLastValue(engine, unownedSeq) == unownedBefore

    async with engine.begin() as conn:
        await conn.execute(text(f"SELECT setval('public.{serialSeq}', 42, true)"))
        await conn.execute(text(f"SELECT setval('public.{identitySeq}', 17, true)"))
    fullReport = await _pg_reset.executeReset(engine, mode="full")
    assert fullReport.executedMode == "full"
    assert await sequenceLastValue(engine, serialSeq) is None
    assert await sequenceLastValue(engine, identitySeq) is None


async def test_pg03_nextPrimaryKeyMatchesFullAfterApiCreate(
    client: AsyncClient, selectiveMode: None, engine: Any
) -> None:
    from app.tests import _pg_reset

    async def nextWikiId() -> int:
        async with engine.connect() as conn:
            return await conn.scalar(text("SELECT nextval('public.wiki_page_id_seq')")) or 0

    for mode in ("selective", "full"):
        resp = await client.post("/api/v1/wiki/pages", json={"title": "主键对照", "content": "c"})
        assert resp.status_code == 201, resp.text
        with captureTruncateSql(engine) as captured:
            await _pg_reset.executeReset(engine, mode=mode)
        assert any(
            "RESTART IDENTITY" in statement.upper() and "CASCADE" in statement.upper()
            for statement in captured
        )
        assert await nextWikiId() == 1


# ---------------------------------------------------------------------------
# PG04：父子 / 循环 / 自引用 / 空子表序列 / 保留字表名的反向闭包
# ---------------------------------------------------------------------------


async def _prepareClosureCases(conn: Any, names: dict[str, str]) -> None:
    parent, child = names["parent"], names["child"]
    emptyChild, selfRef = names["emptyChild"], names["selfRef"]
    cycleA, cycleB, untouched = names["cycleA"], names["cycleB"], names["untouched"]
    await conn.execute(
        text(f'CREATE TABLE public.{quoted(parent)} (id serial PRIMARY KEY, parent_id bigint REFERENCES public.{quoted(parent)}(id))')
    )
    await conn.execute(
        text(f'CREATE TABLE public.{quoted(child)} (id serial PRIMARY KEY, order_id bigint NOT NULL REFERENCES public.{quoted(parent)}(id))')
    )
    await conn.execute(
        text(f'CREATE TABLE public.{quoted(emptyChild)} (id bigserial PRIMARY KEY, order_id bigint REFERENCES public.{quoted(parent)}(id))')
    )
    await conn.execute(
        text(f'CREATE TABLE public.{quoted(selfRef)} (id serial PRIMARY KEY, parent_id bigint REFERENCES public.{quoted(selfRef)}(id))')
    )
    await conn.execute(text(f'CREATE TABLE public.{quoted(cycleA)} (id serial PRIMARY KEY, b_id bigint)'))
    await conn.execute(
        text(f'CREATE TABLE public.{quoted(cycleB)} (id serial PRIMARY KEY, a_id bigint REFERENCES public.{quoted(cycleA)}(id))')
    )
    await conn.execute(
        text(
            f'ALTER TABLE public.{quoted(cycleA)} ADD CONSTRAINT fk_b03_cycle '
            f'FOREIGN KEY (b_id) REFERENCES public.{quoted(cycleB)}(id)'
        )
    )
    await conn.execute(text(f'CREATE TABLE public.{quoted(untouched)} (id serial PRIMARY KEY)'))
    for tbl in (parent, cycleB, selfRef):
        await conn.execute(text(f'INSERT INTO public.{quoted(tbl)} DEFAULT VALUES'))
    await conn.execute(text(f"SELECT nextval('public.{quoted(emptyChild + '_id_seq')}')"))


async def test_pg04_reverseFkClosureAndReservedIdentifiers(selectiveMode: None, engine: Any) -> None:
    from app.tests import _pg_reset

    keys = ("parent", "child", "emptyChild", "selfRef", "cycleA", "cycleB", "untouched")
    rawNames = ("Order", "Child", "EmptyChild", "Tree", "CycleA", "CycleB", "Untouched")
    names = {k: f"{_TEMP_PREFIX}{n}" for k, n in zip(keys, rawNames, strict=True)}
    await dropTempObjects(engine)
    async with engine.begin() as conn:
        await _prepareClosureCases(conn, names)

    report = await _pg_reset.executeReset(engine, mode="selective")
    truncated = set(report.truncatedTables)
    assert {names[k] for k in keys if k != "untouched"} <= truncated
    assert names["untouched"] not in truncated
    assert names["emptyChild"] in report.sequenceOnlyTables
    assert names["child"] in report.closureTables
    assert len(report.truncatedTables) < report.totalTables // 2
    assert await rowCount(engine, names["parent"]) == 0
    assert await rowCount(engine, names["cycleB"]) == 0
    assert await sequenceLastValue(engine, f"{names['untouched']}_id_seq") is None
    assert await sequenceLastValue(engine, f"{names['emptyChild']}_id_seq") is None


# ---------------------------------------------------------------------------
# PG05：DDL 变更、特殊触发器、探测异常回退 full，授权错误不放行
# ---------------------------------------------------------------------------


async def test_pg05_ddlNewTableAndRebuildAreDetected(selectiveMode: None, engine: Any) -> None:
    from app.tests import _pg_reset

    added, rebuilt = f"{_TEMP_PREFIX}Added", f"{_TEMP_PREFIX}Rebuilt"
    await dropTempObjects(engine)
    await _pg_reset.executeReset(engine, mode="selective")
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE TABLE public.{quoted(added)} (id serial PRIMARY KEY)"))
        await conn.execute(text(f"CREATE TABLE public.{quoted(rebuilt)} (id serial PRIMARY KEY)"))
        await conn.execute(text(f"INSERT INTO public.{quoted(added)} DEFAULT VALUES"))
    first = await _pg_reset.executeReset(engine, mode="selective")
    assert added in first.truncatedTables and rebuilt not in first.truncatedTables

    async with engine.begin() as conn:
        await conn.execute(text(f"DROP TABLE public.{quoted(rebuilt)}"))
        await conn.execute(text(f"CREATE TABLE public.{quoted(rebuilt)} (id serial PRIMARY KEY, extra text)"))
        await conn.execute(text(f"INSERT INTO public.{quoted(rebuilt)} (extra) VALUES ('new-oid')"))
    second = await _pg_reset.executeReset(engine, mode="selective")
    assert rebuilt in second.directTables
    assert await rowCount(engine, rebuilt) == 0


async def test_pg05_truncateTriggerFallsBackToFull(monkeypatch: pytest.MonkeyPatch, engine: Any) -> None:
    from app.tests import _pg_reset

    monkeypatch.setenv("QA_TEST_PG_RESET", "selective")
    tbl = f"{_TEMP_PREFIX}Trig"
    await dropTempObjects(engine)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE TABLE public.{tbl} (id serial PRIMARY KEY)"))
        await conn.execute(
            text(
                f"CREATE FUNCTION public.{_TEMP_PREFIX}noop_trig() RETURNS trigger "
                "LANGUAGE plpgsql AS $$ BEGIN RETURN NULL; END $$"
            )
        )
        await conn.execute(
            text(f"CREATE TRIGGER b03t_trunc BEFORE TRUNCATE ON public.{tbl} EXECUTE FUNCTION public.{_TEMP_PREFIX}noop_trig()")
        )
        await conn.execute(
            text("INSERT INTO public.wiki_page (page_id, title, content) VALUES ('pg05', 't', 'c')")
        )
    try:
        report = await _pg_reset.executeReset(engine, mode="selective")
        assert report.executedMode == "full"
        assert report.fallbackReason == "truncate_trigger"
        assert await rowCount(engine, "wiki_page") == 0
    finally:
        await dropTempObjects(engine)


async def test_pg05_recoverableProbeErrorRollsBackThenRunsFullOnce(
    monkeypatch: pytest.MonkeyPatch, engine: Any
) -> None:
    from app.tests import _pg_reset

    monkeypatch.setenv("QA_TEST_PG_RESET", "selective")
    async with engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO public.wiki_page (page_id, title, content) VALUES ('pg05b', 't', 'c')")
        )

    original = _pg_reset.probeNonEmptyTables
    calls = {"count": 0}

    async def brokenProbe(conn: Any, tables: list[str]) -> set[str]:
        calls["count"] += 1
        raise RuntimeError("simulated catalog drift")

    monkeypatch.setattr(_pg_reset, "probeNonEmptyTables", brokenProbe)
    try:
        with captureTruncateSql(engine) as captured:
            report = await _pg_reset.executeReset(engine, mode="selective")
    finally:
        monkeypatch.setattr(_pg_reset, "probeNonEmptyTables", original)
    assert calls["count"] == 1
    assert report.executedMode == "full"
    assert report.fallbackReason is not None
    assert len(captured) == 1
    assert await rowCount(engine, "wiki_page") == 0


async def test_pg05_insufficientPrivilegeIsNotSwallowed(
    monkeypatch: pytest.MonkeyPatch, engine: Any
) -> None:
    from app.tests import _pg_reset

    monkeypatch.setenv("QA_TEST_PG_RESET", "selective")
    secret = f"{_TEMP_PREFIX}Secret"
    await dropTempObjects(engine, (f"DROP ROLE IF EXISTS {quoted(_LIMITED_ROLE)}",))
    limitedUrl = make_url(_pg_support.resolveTestDatabaseUrl()).set(
        username=_LIMITED_ROLE, password="b03-limited-pw"
    )
    limitedEngine = create_async_engine(url=limitedUrl)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(f"CREATE ROLE {quoted(_LIMITED_ROLE)} LOGIN PASSWORD 'b03-limited-pw'")
            )
            await conn.execute(text(f"CREATE TABLE public.{quoted(secret)} (id serial PRIMARY KEY)"))
            await conn.execute(text(f"INSERT INTO public.{quoted(secret)} DEFAULT VALUES"))
            await conn.execute(text(f"REVOKE ALL ON public.{quoted(secret)} FROM {quoted(_LIMITED_ROLE)}"))
        with pytest.raises(ProgrammingError, match="permission denied"):
            await _pg_reset.executeReset(limitedEngine, mode="selective")
        assert await rowCount(engine, secret) == 1
    finally:
        await limitedEngine.dispose()
        await dropTempObjects(engine, (f"DROP ROLE IF EXISTS {quoted(_LIMITED_ROLE)}",))


async def test_pg05_crossSchemaIncomingFkFailsClosed(engine: Any) -> None:
    """非 public 子表引用 public 父表：TRUNCATE CASCADE 会越界清理，必须终止且不动数据。"""
    from app.tests import _pg_reset

    otherSchema = f"{_TEMP_PREFIX}other"
    parent = f"{_TEMP_PREFIX}xparent"
    child = f"{_TEMP_PREFIX}xchild"
    await dropTempObjects(engine)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {quoted(otherSchema)}"))
        await conn.execute(text(f"CREATE TABLE public.{quoted(parent)} (id int PRIMARY KEY)"))
        await conn.execute(text(f"INSERT INTO public.{quoted(parent)} VALUES (1)"))
        await conn.execute(
            text(
                f"CREATE TABLE {quoted(otherSchema)}.{quoted(child)} "
                f"(id int PRIMARY KEY, parent_id int REFERENCES public.{quoted(parent)}(id))"
            )
        )
        await conn.execute(
            text(f"INSERT INTO {quoted(otherSchema)}.{quoted(child)} VALUES (1, 1)")
        )
    try:
        for mode in ("selective", "full"):
            with pytest.raises(RuntimeError, match="非 public schema|跨 public schema"):
                await _pg_reset.executeReset(engine, mode=mode)
            assert await rowCount(engine, parent) == 1
            async with engine.connect() as conn:
                childRows = await conn.scalar(
                    text(f"SELECT count(*) FROM {quoted(otherSchema)}.{quoted(child)}")
                )
            assert childRows == 1
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {quoted(otherSchema)} CASCADE"))
        await dropTempObjects(engine)


async def test_pg05_selectiveUsesActualRowsNotRelTuples(engine: Any) -> None:
    """空表 ANALYZE 后插入新行不更新 reltuples，selective 仍须按 EXISTS 实际行判定。"""
    from app.tests import _pg_reset

    tbl = f"{_TEMP_PREFIX}staleStats"
    await dropTempObjects(engine)
    async with engine.begin() as conn:
        await conn.execute(text(f"CREATE TABLE public.{quoted(tbl)} (id serial PRIMARY KEY)"))
        await conn.execute(text(f"ANALYZE public.{quoted(tbl)}"))
        await conn.execute(text(f"INSERT INTO public.{quoted(tbl)} DEFAULT VALUES"))

    report = await _pg_reset.executeReset(engine, mode="selective")
    assert tbl in report.directTables
    assert await rowCount(engine, tbl) == 0


# ---------------------------------------------------------------------------
# PG06：故意占锁、取消异常 ⇒ 有界失败、无半清理、无遗留事务
# ---------------------------------------------------------------------------


async def _blockingConnection() -> asyncpg.Connection:
    dsn = make_url(_pg_support.resolveTestDatabaseUrl()).render_as_string(
        hide_password=False
    ).replace("postgresql+asyncpg://", "postgresql://")
    return await asyncpg.connect(dsn)


async def test_pg06_lockConflictFailsBoundedWithoutPartialCleanup(
    monkeypatch: pytest.MonkeyPatch, engine: Any
) -> None:
    monkeypatch.setenv("QA_TEST_PG_RESET", "selective")
    monkeypatch.setenv("QA_TEST_PG_RESET_LOCK_TIMEOUT_MS", "400")
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO public.audit_log (entity_type, entity_id, action, actor, created_at) "
                "VALUES ('wiki_page', 1, 'CREATE', 'pg06', now())"
            )
        )
        await conn.execute(
            text("INSERT INTO public.wiki_page (page_id, title, content) VALUES ('pg06', 't', 'c')")
        )

    blocker = await _blockingConnection()
    try:
        await blocker.execute("BEGIN")
        await blocker.execute("LOCK TABLE public.wiki_page IN ACCESS EXCLUSIVE MODE")
        started = time.monotonic()
        with pytest.raises(DBAPIError) as excInfo:
            await asyncio.wait_for(_pg_support._truncateAll(engine), timeout=5.0)
        assert getattr(excInfo.value.orig, "sqlstate", None) == "55P03"
        assert time.monotonic() - started < 3.0
    finally:
        await blocker.execute("ROLLBACK")
        await blocker.close()

    assert await rowCount(engine, "audit_log") == 1
    assert await rowCount(engine, "wiki_page") == 1
    await _pg_support._truncateAll(engine)
    assert await rowCount(engine, "audit_log") == 0
    assert await rowCount(engine, "wiki_page") == 0


async def test_pg06_cancellationPropagatesAndLeavesNoOpenTransaction(
    monkeypatch: pytest.MonkeyPatch, engine: Any
) -> None:
    monkeypatch.setenv("QA_TEST_PG_RESET", "selective")
    monkeypatch.setenv("QA_TEST_PG_RESET_LOCK_TIMEOUT_MS", "30000")
    blocker = await _blockingConnection()
    try:
        await blocker.execute("BEGIN")
        await blocker.execute("LOCK TABLE public.wiki_page IN ACCESS EXCLUSIVE MODE")
        task = asyncio.create_task(_pg_support._truncateAll(engine))
        await asyncio.sleep(0.1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        await blocker.execute("ROLLBACK")
        await blocker.close()

    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT 1")) == 1
    await _pg_support._truncateAll(engine)
    assert await nonEmptyTables(engine) == []


async def test_pg06_activeConcurrentWriterBlockedWithoutPartialCleanup(
    monkeypatch: pytest.MonkeyPatch, engine: Any
) -> None:
    """另一连接持写事务时，全表 SHARE ROW EXCLUSIVE 锁 + lock_timeout 中止清理且不部分清库。"""
    from app.tests import _pg_reset

    monkeypatch.setenv("QA_TEST_PG_RESET", "selective")
    monkeypatch.setenv("QA_TEST_PG_RESET_LOCK_TIMEOUT_MS", "300")
    async with engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO public.wiki_page (page_id, title, content) VALUES ('pg06-active', 't', 'c')")
        )

    blocker = await _blockingConnection()
    sleeper: asyncio.Task[Any] | None = None
    try:
        await blocker.execute("BEGIN")
        await blocker.execute(
            "UPDATE public.wiki_page SET title = 'concurrent' WHERE page_id = 'pg06-active'"
        )
        sleeper = asyncio.create_task(blocker.execute("SELECT pg_sleep(3)"))
        with pytest.raises(DBAPIError) as excInfo:
            await _pg_reset.executeReset(engine, mode="selective")
        assert getattr(excInfo.value.orig, "sqlstate", None) == "55P03"
        assert await rowCount(engine, "wiki_page") == 1
    finally:
        if sleeper is not None:
            await sleeper
        await blocker.execute("ROLLBACK")
        await blocker.close()

    await _pg_support._truncateAll(engine)
    assert await rowCount(engine, "wiki_page") == 0


async def test_pg06_activeReadOnlySessionDoesNotBlockCleanup(engine: Any) -> None:
    """回归 CI shard 0：同进程/另一连接的后台只读任务（active 查询）不应触发清理拒绝。"""
    from app.tests import _pg_reset

    async with engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO public.wiki_page (page_id, title, content) VALUES ('pg06-ro', 't', 'c')")
        )
    reader = await _blockingConnection()
    try:
        readerTask = asyncio.create_task(reader.execute("SELECT pg_sleep(0.6)"))
        await asyncio.sleep(0.05)
        report = await _pg_reset.executeReset(engine, mode="selective")
        assert report.executedMode == "selective"
        assert await rowCount(engine, "wiki_page") == 0
        await readerTask
    finally:
        await reader.close()


# ---------------------------------------------------------------------------
# PG07：正序 / 逆序 / 固定种子乱序下种子快照、权限、审计与下一主键等价
# ---------------------------------------------------------------------------


async def _runScenarioSteps(
    client: AsyncClient, engine: Any, order: list[str], monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for step in order:
        if step == "permission":
            monkeypatch.setenv("AUTH_STUB_ENABLED", "0")
            getSettings.cache_clear()
            try:
                denied = await client.post("/api/v1/wiki/pages/batch-delete", json={"pageIds": ["none"]})
                results["permission"] = denied.status_code
            finally:
                monkeypatch.delenv("AUTH_STUB_ENABLED", raising=False)
                getSettings.cache_clear()
        elif step == "seed":
            async with engine.connect() as conn:
                results["seed"] = {
                    t: await conn.scalar(text(f"SELECT count(*) FROM public.{t}"))
                    for t in ("agent_tool_config", "data_domain", "business_object")
                }
        elif step == "audit":
            created = await client.post("/api/v1/wiki/pages", json={"title": "审计", "content": "c"})
            assert created.status_code == 201, created.text
            pageId = created.json()["pageId"]
            deleted = await client.post("/api/v1/wiki/pages/batch-delete", json={"pageIds": [pageId]})
            assert deleted.status_code == 200, deleted.text
            async with engine.connect() as conn:
                results["audit"] = await conn.scalar(
                    text("SELECT count(*) FROM public.audit_log WHERE entity_type='wiki_page'")
                )
        elif step == "pk":
            async with engine.connect() as conn:
                results["pk"] = await conn.scalar(
                    text("SELECT last_value FROM pg_sequences WHERE sequencename='wiki_page_id_seq'")
                )
    return results


@pytest.mark.parametrize("shuffleSeed", [None, 7])
async def test_pg07_orderingSeedAuditAndNextPkParity(
    client: AsyncClient, engine: Any, monkeypatch: pytest.MonkeyPatch, shuffleSeed: int | None
) -> None:
    from app.tests import _pg_reset
    from scripts.seed_agent_tool_configs import seedAgentToolConfigs
    from scripts.seed_data_domain import seedDataDomains, seedLayerRules

    baseOrder = ["permission", "seed", "audit", "pk"]
    orders = [list(baseOrder), list(reversed(baseOrder))]
    if shuffleSeed is not None:
        shuffled = list(baseOrder)
        random.Random(shuffleSeed).shuffle(shuffled)
        orders.append(shuffled)

    for order in orders:
        snapshots: dict[str, dict[str, Any]] = {}
        for mode in ("full", "selective"):
            await _pg_reset.executeReset(engine, mode=mode)
            factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)
            async with factory() as session:
                await seedAgentToolConfigs(session)
                await session.commit()
                await seedDataDomains(session)
                await seedLayerRules(session)
                await session.commit()
            snapshots[mode] = await _runScenarioSteps(client, engine, order, monkeypatch)
        assert snapshots["selective"] == snapshots["full"], order


# ---------------------------------------------------------------------------
# PG08：全空 / 稀疏 / 接近全量写入的真实清理表数与成本计量
# ---------------------------------------------------------------------------


async def test_pg08_emptySparseAndDenseCostMeasurement(
    selectiveMode: None, engine: Any, client: AsyncClient
) -> None:
    from app.tests import _pg_reset

    await _pg_reset.executeReset(engine, mode="full")
    with captureTruncateSql(engine) as emptySql:
        emptyReport = await _pg_reset.executeReset(engine, mode="selective")
    assert emptyReport.truncatedTables == ()
    assert emptyReport.directTables == ()
    assert emptySql == []

    created = await client.post("/api/v1/wiki/pages", json={"title": "稀疏计量", "content": "c"})
    assert created.status_code == 201, created.text
    with captureTruncateSql(engine) as sparseSql:
        sparseReport = await _pg_reset.executeReset(engine, mode="selective")
    assert "wiki_page" in sparseReport.directTables
    assert 0 < len(sparseReport.truncatedTables) <= 16
    assert len(sparseReport.truncatedTables) < sparseReport.totalTables // 5
    assert len(sparseSql) == 1
    assert sparseReport.truncateMs < 200.0
    assert await nonEmptyTables(engine) == []

    denseTables = [f"{_TEMP_PREFIX}dense_{i:03d}" for i in range(120)]
    await dropTempObjects(engine)
    async with engine.begin() as conn:
        for name in denseTables:
            await conn.execute(text(f"CREATE TABLE public.{name} (id serial PRIMARY KEY, payload int)"))
            await conn.execute(text(f"INSERT INTO public.{name} (payload) VALUES (1)"))
    try:
        denseReport = await _pg_reset.executeReset(engine, mode="selective")
        truncated = set(denseReport.truncatedTables)
        assert set(denseTables) <= truncated
        assert len(truncated) >= 120
        assert len(truncated) == len(set(truncated))
        assert await nonEmptyTables(engine) == []
        assert denseReport.probeMs > 0 and denseReport.totalMs >= denseReport.probeMs
    finally:
        await dropTempObjects(engine)
