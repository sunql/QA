"""B03-PG：PostgreSQL 公共测试夹具按实际状态清理策略（仅测试进程）。

环境变量 ``QA_TEST_PG_RESET``：
- ``full``（默认）：沿用原范围，单事务清理 public 下除 alembic_version 外所有表；
- ``shadow``：在同一短事务内完成 catalog 快照、加锁、EXISTS 探测与闭包计算后仍执行 full；
- ``selective``：仅清理非空表、拥有已推进序列的空表及其反向 FK 闭包；
- 未知值：明确告警并回退 ``full``。

安全边界：
- 复用 ``assertTestDatabase`` 校验引擎 URL，并在连接后核实 ``current_database()``；
- 锁冲突 / 锁超时、权限错误、死锁与取消异常一律回滚并抛出，不吞错、不重试；
- 并发写者 / DDL 由全表 ``SHARE ROW EXCLUSIVE`` 锁 + 有限 ``lock_timeout`` 阻断（55P03），不误伤同进程后台读任务；
- 分区继承、RLS、TRUNCATE 触发器、目录并发漂移等无法证明等价时，回滚后在新事务核验并回退 full 一次；
- 任何外键触及 alembic_version 或跨 public 边界（含非 public 子表引用 public 父表）时直接终止；
- 所有实际 TRUNCATE 均保留 ``RESTART IDENTITY CASCADE``，并以实际 catalog/EXISTS 判定而非 reltuples/ORM。
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass
from typing import Any

import asyncpg
from sqlalchemy import text

from app.tests._pg_support import _TEST_DB_PATTERN, assertTestDatabase
from app.utils.qa_perf_ops import timedOperation

logger = logging.getLogger(__name__)

RESET_MODE_ENV = "QA_TEST_PG_RESET"
LOCK_TIMEOUT_ENV = "QA_TEST_PG_RESET_LOCK_TIMEOUT_MS"
DEFAULT_LOCK_TIMEOUT_MS = 3000
MAX_LOCK_TIMEOUT_MS = 60000
PROBE_CHUNK_SIZE = 64
PROTECTED_TABLE = "alembic_version"
VALID_MODES = frozenset({"full", "shadow", "selective"})

_NON_RECOVERABLE_ERRORS = (
    asyncpg.exceptions.InsufficientPrivilegeError,
    asyncpg.exceptions.InvalidAuthorizationSpecificationError,
    asyncpg.exceptions.InvalidPasswordError,
    asyncpg.exceptions.LockNotAvailableError,
    asyncpg.exceptions.DeadlockDetectedError,
    asyncpg.exceptions.QueryCanceledError,
)

_TABLES_SQL = """
SELECT c.oid, c.relname
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND c.relname <> 'alembic_version'
ORDER BY c.relname, c.oid
"""

_TABLE_SIGNATURE_SQL = """
SELECT c.oid, c.relname
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND c.relname <> 'alembic_version'
ORDER BY c.relname, c.oid
"""

_FK_SQL = """
SELECT c.conrelid, c.confrelid, p.relname AS parent_name, pn.nspname AS parent_schema
FROM pg_constraint c
JOIN pg_class t ON t.oid = c.conrelid
JOIN pg_class p ON p.oid = c.confrelid
JOIN pg_namespace pn ON pn.oid = p.relnamespace
WHERE c.contype = 'f' AND t.relnamespace = 'public'::regnamespace
"""

_SEQ_SQL = """
SELECT t.relname AS table_name, s.relname AS seq_name,
       seq.last_value IS NOT NULL AS advanced,
       pg_catalog.has_sequence_privilege(s.oid, 'SELECT') AS readable
FROM pg_depend d
JOIN pg_class s ON s.oid = d.objid AND s.relkind = 'S'
JOIN pg_class t ON t.oid = d.refobjid
JOIN pg_namespace n ON n.oid = t.relnamespace
LEFT JOIN pg_sequences seq
  ON seq.schemaname = n.nspname AND seq.sequencename = s.relname
WHERE d.deptype IN ('a', 'i')
  AND d.classid = 'pg_class'::regclass AND d.refclassid = 'pg_class'::regclass
  AND n.nspname = 'public' AND t.relname <> 'alembic_version'
ORDER BY t.relname, s.relname
"""

_UNSAFE_SQL = """
SELECT
  (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname <> 'alembic_version'
      AND (c.relrowsecurity OR c.relforcerowsecurity)) AS rls_count,
  (SELECT count(*) FROM pg_inherits i
    JOIN pg_class c ON c.oid = i.inhparent
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public') AS inherit_count,
  (SELECT count(*) FROM pg_trigger t
    JOIN pg_class c ON c.oid = t.tgrelid
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND (t.tgtype & 32) <> 0) AS truncate_trigger_count
"""

_INCOMING_FK_SQL = """
SELECT count(*)
FROM pg_constraint c
JOIN pg_class p ON p.oid = c.confrelid
JOIN pg_namespace pn ON pn.oid = p.relnamespace
JOIN pg_class t ON t.oid = c.conrelid
JOIN pg_namespace tn ON tn.oid = t.relnamespace
WHERE c.contype = 'f' AND pn.nspname = 'public' AND tn.nspname <> 'public'
"""


class _SafetyFallback(Exception):
    """可恢复的安全回退信号：回滚当前事务后，在新事务按原入口执行一次 full。"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _UnsafeEnvironmentError(RuntimeError):
    """测试环境不满足独占清理前提（并发活动会话/受保护外键），不得回退或吞没。"""


@dataclass(frozen=True)
class _SequenceState:
    tableName: str
    seqName: str
    advanced: bool
    readable: bool


@dataclass(frozen=True)
class _CatalogSnapshot:
    tableOids: tuple[tuple[int, str], ...]
    foreignKeys: tuple[tuple[int, int], ...]
    protectedFkCount: int
    sequenceStates: tuple[_SequenceState, ...]
    unsafeReasons: tuple[str, ...]


@dataclass(frozen=True)
class ResetReport:
    """单次清理的脱敏指标（不含连接串、SQL 或业务值）。"""

    mode: str
    executedMode: str
    totalTables: int
    truncatedTables: tuple[str, ...]
    directTables: tuple[str, ...] = ()
    sequenceOnlyTables: tuple[str, ...] = ()
    closureTables: tuple[str, ...] = ()
    plannedTables: tuple[str, ...] = ()
    probeMs: float = 0.0
    lockWaitMs: float = 0.0
    truncateMs: float = 0.0
    totalMs: float = 0.0
    fallbackReason: str | None = None


def resolveResetMode(rawValue: str | None = None) -> str:
    """解析 QA_TEST_PG_RESET；未知值明确告警并回退 full。"""
    raw = os.environ.get(RESET_MODE_ENV, "full") if rawValue is None else rawValue
    normalized = (raw or "").strip().lower() or "full"
    if normalized not in VALID_MODES:
        logger.warning("未知 %s=%r，回退 full", RESET_MODE_ENV, raw)
        return "full"
    return normalized


def quoteIdentifier(identifier: str) -> str:
    """按 PostgreSQL 方言双引号引用标识符（转义内嵌双引号）。"""
    return '"' + identifier.replace('"', '""') + '"'


def qualifiedTable(tableName: str) -> str:
    return f"public.{quoteIdentifier(tableName)}"


async def probeNonEmptyTables(conn: Any, tables: list[str]) -> set[str]:
    """分批合并只读 EXISTS 探测，每表只看首行，不做全表计数或逐表往返。"""
    nonEmpty: set[str] = set()
    for start in range(0, len(tables), PROBE_CHUNK_SIZE):
        chunk = tables[start : start + PROBE_CHUNK_SIZE]
        unionSql = " UNION ALL ".join(
            f"SELECT {index} AS idx, EXISTS(SELECT 1 FROM {qualifiedTable(name)}) AS has_rows"
            for index, name in enumerate(chunk)
        )
        with timedOperation("postgres", "pg.reset_probe", collectionAlias="public"):
            rows = await conn.execute(text(unionSql))
        for row in rows:
            if row[1]:
                nonEmpty.add(chunk[row[0]])
    return nonEmpty


async def executeReset(engine: Any, mode: str | None = None) -> ResetReport:
    """按请求模式执行清理并返回脱敏报告；调用方负责外层 pg.truncate 总计时。"""
    started = time.monotonic()
    url = getattr(engine, "url", None)
    if url is None:
        raise RuntimeError("缺少有效的 PostgreSQL 引擎 URL，拒绝执行清理")
    assertTestDatabase(url.render_as_string(hide_password=False))
    resolvedMode = resolveResetMode(mode)
    if resolvedMode == "full":
        return await _executeFull(engine, requestedMode="full", started=started)
    try:
        return await _executePlanned(engine, requestedMode=resolvedMode, started=started)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        if _isNonRecoverable(exc):
            if _isLockTimeoutError(exc):
                await _logLockTimeoutBlockers(engine)
            raise
        reason = exc.reason if isinstance(exc, _SafetyFallback) else type(exc).__name__
        logger.warning("选择性清理回退 full（原因：%s）", reason)
        with timedOperation("postgres", "pg.reset_fallback", collectionAlias=reason):
            return await _executeFull(
                engine,
                requestedMode=resolvedMode,
                started=started,
                fallbackReason=reason,
            )


async def _executeFull(
    engine: Any,
    *,
    requestedMode: str,
    started: float,
    fallbackReason: str | None = None,
) -> ResetReport:
    """原全量清理路径：同一事务枚举 public 业务表并合并 TRUNCATE。"""
    async with engine.begin() as conn:
        await _verifyActualDatabase(conn, engine)
        protectedFkCount = await conn.scalar(
            text(
                "SELECT count(*) FROM pg_constraint c "
                "JOIN pg_class p ON p.oid = c.confrelid "
                "JOIN pg_namespace pn ON pn.oid = p.relnamespace "
                "JOIN pg_class t ON t.oid = c.conrelid "
                "WHERE c.contype = 'f' AND ("
                "(t.relnamespace = 'public'::regnamespace "
                " AND (pn.nspname <> 'public' OR p.relname = 'alembic_version')) "
                "OR (pn.nspname = 'public' AND t.relnamespace <> 'public'::regnamespace)"
                ")"
            )
        )
        if protectedFkCount:
            raise _UnsafeEnvironmentError(
                "全量清理的外键闭包会触及受保护表或跨 public schema，已终止"
            )
        tableRows = (
            await conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename <> 'alembic_version' ORDER BY 1"
                )
            )
        ).scalars().all()
        names = [str(name) for name in tableRows]
        truncateStart = time.monotonic()
        with timedOperation("postgres", "pg.reset_truncate", collectionAlias="full"):
            await _truncateTableSet(conn, names)
        truncateMs = _elapsedMs(truncateStart)
    return ResetReport(
        mode=requestedMode,
        executedMode="full",
        totalTables=len(names),
        truncatedTables=tuple(names),
        truncateMs=truncateMs,
        totalMs=_elapsedMs(started),
        fallbackReason=fallbackReason,
    )


async def _executePlanned(engine: Any, *, requestedMode: str, started: float) -> ResetReport:
    """短事务内完成加锁、目录复核、批量探测、序列筛选、FK 闭包与清理。"""
    async with engine.begin() as conn:
        await _verifyActualDatabase(conn, engine)
        await _applyLockTimeout(conn)
        catalog = await _fetchCatalog(conn)
        _assertNoProtectedFk(catalog)
        if catalog.unsafeReasons:
            raise _SafetyFallback(catalog.unsafeReasons[0])
        names = [name for _, name in catalog.tableOids if name != PROTECTED_TABLE]
        lockMs = await _lockCandidateTables(conn, names)
        if await _fetchTableSignature(conn) != catalog.tableOids:
            raise _SafetyFallback("catalog_changed")

        probeStart = time.monotonic()
        directNames = sorted(await probeNonEmptyTables(conn, names))
        probeMs = _elapsedMs(probeStart)
        sequenceOnly, closureNames, plannedNames = _buildResetSet(catalog, directNames)

        truncateStart = time.monotonic()
        with timedOperation("postgres", "pg.reset_truncate", collectionAlias=requestedMode):
            if requestedMode == "shadow":
                await _truncateTableSet(conn, names)
            else:
                await _truncateTableSet(conn, plannedNames)
        truncateMs = _elapsedMs(truncateStart)
    truncated = tuple(names if requestedMode == "shadow" else plannedNames)
    return ResetReport(
        mode=requestedMode,
        executedMode="full" if requestedMode == "shadow" else "selective",
        totalTables=len(names),
        truncatedTables=truncated,
        directTables=tuple(directNames),
        sequenceOnlyTables=tuple(sequenceOnly),
        closureTables=tuple(closureNames),
        plannedTables=tuple(plannedNames),
        probeMs=probeMs,
        lockWaitMs=lockMs,
        truncateMs=truncateMs,
        totalMs=_elapsedMs(started),
        fallbackReason="shadow_mode" if requestedMode == "shadow" else None,
    )


async def _fetchCatalog(conn: Any) -> _CatalogSnapshot:
    with timedOperation("postgres", "pg.reset_catalog", collectionAlias="public"):
        tableRows = (await conn.execute(text(_TABLES_SQL))).all()
        fkRows = (await conn.execute(text(_FK_SQL))).all()
        incomingFkCount = await conn.scalar(text(_INCOMING_FK_SQL)) or 0
        seqRows = (await conn.execute(text(_SEQ_SQL))).all()
        unsafeRow = (await conn.execute(text(_UNSAFE_SQL))).one()
    protectedFkCount = sum(
        1 for row in fkRows if row[3] != "public" or row[2] == PROTECTED_TABLE
    ) + int(incomingFkCount)
    sequenceStates = tuple(
        _SequenceState(
            tableName=row[0],
            seqName=row[1],
            advanced=bool(row[2]),
            readable=bool(row[3]),
        )
        for row in seqRows
    )
    return _CatalogSnapshot(
        tableOids=tuple((row[0], row[1]) for row in tableRows),
        foreignKeys=tuple((row[0], row[1]) for row in fkRows),
        protectedFkCount=protectedFkCount,
        sequenceStates=sequenceStates,
        unsafeReasons=_unsafeReasons(unsafeRow),
    )


def _unsafeReasons(row: Any) -> tuple[str, ...]:
    reasons: list[str] = []
    if row[0]:
        reasons.append("rls_enabled")
    if row[1]:
        reasons.append("partition_inheritance")
    if row[2]:
        reasons.append("truncate_trigger")
    return tuple(reasons)


async def _fetchTableSignature(conn: Any) -> tuple[tuple[int, str], ...]:
    rows = (await conn.execute(text(_TABLE_SIGNATURE_SQL))).all()
    return tuple((row[0], row[1]) for row in rows)


def _assertNoProtectedFk(catalog: _CatalogSnapshot) -> None:
    if catalog.protectedFkCount:
        raise _UnsafeEnvironmentError(
            f"外键闭包会触及 {PROTECTED_TABLE} 或跨 public schema，原全清同样不安全，已终止"
        )


def _buildResetSet(
    catalog: _CatalogSnapshot, directNames: list[str]
) -> tuple[list[str], list[str], list[str]]:
    """合并非空表、已推进序列所属空表，并计算反向 FK 传递闭包（含循环/自引用）。"""
    if any(not state.readable for state in catalog.sequenceStates):
        raise _SafetyFallback("sequence_privilege")
    oidToName = dict(catalog.tableOids)
    tableOidSet = set(oidToName)
    nameToOid = {name: oid for oid, name in catalog.tableOids}
    advanced = {state.tableName for state in catalog.sequenceStates if state.advanced}
    sequenceOnly = sorted(advanced - set(directNames))

    childrenByParent: dict[int, list[int]] = {}
    for childOid, parentOid in catalog.foreignKeys:
        if childOid in tableOidSet and parentOid in tableOidSet:
            childrenByParent.setdefault(parentOid, []).append(childOid)

    visited = {nameToOid[name] for name in (*directNames, *sequenceOnly)}
    queue = list(visited)
    while queue:
        for childOid in childrenByParent.get(queue.pop(), []):
            if childOid not in visited:
                visited.add(childOid)
                queue.append(childOid)

    directSet = set(directNames) | set(sequenceOnly)
    closureNames = sorted(
        oidToName[oid] for oid in visited if oidToName[oid] not in directSet
    )
    plannedNames = sorted(oidToName[oid] for oid in visited)
    return sequenceOnly, closureNames, plannedNames


async def _lockCandidateTables(conn: Any, names: list[str]) -> float:
    """以确定顺序一次对候选表加 SHARE ROW EXCLUSIVE 锁，阻止并发写入。"""
    if not names:
        return 0.0
    started = time.monotonic()
    tableList = ", ".join(qualifiedTable(name) for name in sorted(names))
    with timedOperation("postgres", "pg.reset_lock", collectionAlias="public"):
        await conn.execute(text(f"LOCK TABLE {tableList} IN SHARE ROW EXCLUSIVE MODE"))
    return _elapsedMs(started)


async def _truncateTableSet(conn: Any, names: list[str]) -> None:
    if not names:
        return
    tableList = ", ".join(qualifiedTable(name) for name in sorted(names))
    await conn.execute(text(f"TRUNCATE TABLE {tableList} RESTART IDENTITY CASCADE"))


async def _verifyActualDatabase(conn: Any, engine: Any) -> None:
    expected = getattr(getattr(engine, "url", None), "database", None)
    actual = await conn.scalar(text("SELECT current_database()"))
    if not actual or not _TEST_DB_PATTERN.match(actual) or (expected and actual != expected):
        raise RuntimeError(
            f"连接后核实测试库名失败：期望 {expected!r}，实际 {actual!r}，拒绝清理"
        )


async def _applyLockTimeout(conn: Any) -> None:
    await conn.execute(
        text("SELECT set_config('lock_timeout', :timeoutMs, true)"),
        {"timeoutMs": str(_lockTimeoutMs())},
    )


def _isLockTimeoutError(exc: BaseException) -> bool:
    """沿异常链找 ``asyncpg.exceptions.LockNotAvailableError``（SQLAlchemy 会包一层 DBAPIError）。"""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, asyncpg.exceptions.LockNotAvailableError):
            return True
        seen.add(id(current))
        nextExc = getattr(current, "orig", None) or current.__cause__
        current = nextExc if isinstance(nextExc, BaseException) else None
    return False


async def _logLockTimeoutBlockers(engine: Any) -> None:
    """锁超时（55P03）时抓一份 ``pg_stat_activity`` 快照 —— 否则事后日志看不到是谁持锁。

    背景（2026-12-31 实测）：
    ``_executePlanned`` 先 ``LOCK TABLE ... SHARE ROW EXCLUSIVE``（成功），再
    ``TRUNCATE ... RESTART IDENTITY CASCADE``（要 ACCESS EXCLUSIVE）。PostgreSQL 的
    锁矩阵里**与 SHARE ROW EXCLUSIVE 相容、却与 ACCESS EXCLUSIVE 冲突**的只有
    ``ACCESS SHARE``（纯读）⇒ 只有「**别的会话开着读事务**」才会撞这一条
    （本地实验复现：另一连接 BEGIN + SELECT 后会得到同一条
    ``canceling statement due to lock timeout``；而「排队的写者」会先撞 deadlock）。

    但 PG 默认 ``log_lock_waits=off`` ⇒ PG 日志里看不到阻塞者。此函数在超时后
    **另开一条连接**查 ``pg_stat_activity``（持锁者此刻多半还在），把
    pid / state / wait_event / xact_age / pg_blocking_pids / query 摘要写进日志。

    ⚠️ 纯诊断：查询失败只告警，**绝不掩盖原来的异常**（原样 re-raise）。
    """
    try:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT pid, state, wait_event_type, wait_event, "
                        "       round(extract(epoch FROM now() - xact_start)::numeric) AS xact_age_s, "
                        "       pg_blocking_pids(pid) AS blockers, "
                        "       left(coalesce(query, ''), 200) AS q "
                        "FROM pg_stat_activity "
                        "WHERE datname = current_database() AND pid <> pg_backend_pid() "
                        "  AND state <> 'idle' "
                        "ORDER BY xact_start NULLS LAST"
                    )
                )
            ).all()
        logger.warning(
            "pg_reset 锁超时诊断：lock_timeout=%sms，当前非 idle 活动会话 %d 条",
            _lockTimeoutMs(),
            len(rows),
        )
        for row in rows[:20]:
            logger.warning(
                "  pg_reset 持锁候选 pid=%s state=%s wait=%s/%s xact_age=%ss blockers=%s q=%s",
                row[0], row[1], row[2], row[3], row[4], row[5], row[6],
            )
    except Exception as diagExc:  # noqa: BLE001 —— 诊断失败绝不能盖掉原异常
        logger.warning("pg_reset 锁超时诊断快照失败：%r", diagExc)


def _lockTimeoutMs() -> int:
    raw = os.environ.get(LOCK_TIMEOUT_ENV, "")
    if not raw:
        return DEFAULT_LOCK_TIMEOUT_MS
    try:
        value = int(raw)
    except ValueError:
        logger.warning("无效 %s=%r，使用默认 %dms", LOCK_TIMEOUT_ENV, raw, DEFAULT_LOCK_TIMEOUT_MS)
        return DEFAULT_LOCK_TIMEOUT_MS
    return min(max(value, 50), MAX_LOCK_TIMEOUT_MS)


def _isNonRecoverable(exc: BaseException) -> bool:
    """沿异常链识别权限、锁冲突、死锁与查询取消；此类错误绝不回退吞没。"""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, (_UnsafeEnvironmentError, *_NON_RECOVERABLE_ERRORS)):
            return True
        seen.add(id(current))
        nextExc = getattr(current, "orig", None) or current.__cause__
        current = nextExc if isinstance(nextExc, BaseException) else None
    return False


def _elapsedMs(started: float) -> float:
    return round((time.monotonic() - started) * 1000, 3)
