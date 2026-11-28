"""催货单取号：日内 4 位流水 + 秒内 3 位流水 + 并发不撞号（业务日 UTC+8）。

⚠️ **为什么用探针表**（而不是真的给 ``procurement_chase_draft`` 加列）
--------------------------------------------------------------------
``chase_no`` / ``request_no`` 两列由**迁移 0174**（任务②）加入，本任务（①）不改模型、
不加列 ⇒ ① 阶段真实草稿表上**没有**这两列。

取号逻辑要验的是「同前缀最大号 +1」「上限」「并发不撞号」⇒ 这些都要求**列存在**。
若在测试库里给真实表 ``ALTER TABLE ADD COLUMN``，任务②的 ``alembic upgrade head``
会撞 DuplicateColumn ⇒ **污染下游任务**。

⇒ 折中：测试建一张**同名同结构**的探针表（独立 schema，测完即删），
把模块的来源表常量指向它。
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ValidationError
from app.domain.models import ProcurementChaseDraft
from app.services import procurement_chase_numbering as numbering
from app.services.procurement_chase_numbering import (
    CHASE_NO_MAX_PER_DAY,
    REQUEST_NO_MAX_PER_SECOND,
    nextChaseNo,
    nextRequestNo,
)

#: **业务时区**（UTC+8）——单号/批次号的日期口径（与导出服务同口径）
_BIZ = timezone(timedelta(hours=8))

#: 探针 schema（不在 public ⇒ 不进 alembic 元数据比对、不被 truncate 清库波及）
_PROBE_SCHEMA = "chase_no_probe"
#: 探针表：与真实草稿表同列同结构（**有** chase_no / request_no）
_PROBE_TABLE = f"{_PROBE_SCHEMA}.chase_draft"
#: 探针表：与「迁移 0174 未落地」的真实草稿表同构（**没有** chase_no / request_no）
_LEGACY_TABLE = f"{_PROBE_SCHEMA}.chase_draft_legacy"


@pytest.fixture()
async def probeSchema(dbSession: AsyncSession) -> AsyncIterator[None]:
    """建两张探针表（测完即删 ⇒ 不污染任务②的迁移）。

    ⚠️ 建表也放在 ``try`` 内 ⇒ 建表中途失败**不会残留 schema**
    （PG 的 DDL 事务性 + ``finally`` 里的 rollback + DROP 双保险）。
    """
    try:
        await dbSession.execute(text(f"CREATE SCHEMA IF NOT EXISTS {_PROBE_SCHEMA}"))
        await dbSession.execute(
            text(
                f"CREATE TABLE IF NOT EXISTS {_PROBE_TABLE} ("
                "id serial primary key, chase_no varchar(32), request_no varchar(32))"
            )
        )
        await dbSession.execute(
            text(
                f"CREATE TABLE IF NOT EXISTS {_LEGACY_TABLE} ("
                "id serial primary key, request_id varchar(64))"
            )
        )
        await dbSession.execute(text(f"DELETE FROM {_PROBE_TABLE}"))
        await dbSession.execute(text(f"DELETE FROM {_LEGACY_TABLE}"))
        await dbSession.commit()
        yield
    finally:
        await dbSession.rollback()
        await dbSession.execute(text(f"DROP SCHEMA IF EXISTS {_PROBE_SCHEMA} CASCADE"))
        await dbSession.commit()


@pytest.fixture()
async def probeTable(probeSchema: None, monkeypatch) -> AsyncIterator[None]:
    """把取号来源指向探针表（有 chase_no / request_no 两列）。"""
    monkeypatch.setattr(numbering, "SOURCE_TABLE", _PROBE_TABLE)


@pytest.fixture()
async def legacyTable(probeSchema: None, monkeypatch) -> AsyncIterator[None]:
    """把取号来源指向**没有**两列的探针表（= 迁移 0174 未落地的状态）。"""
    monkeypatch.setattr(numbering, "SOURCE_TABLE", _LEGACY_TABLE)


async def _seedNo(
    dbSession: AsyncSession,
    *,
    chaseNo: str | None = None,
    requestNo: str | None = None,
) -> None:
    """在探针表里造一行「已分配的单号」（模拟上一张已建好的催货单）。"""
    await dbSession.execute(
        text(f"INSERT INTO {_PROBE_TABLE} (chase_no, request_no) VALUES (:c, :r)"),
        {"c": chaseNo, "r": requestNo},
    )
    await dbSession.commit()


# ---------------------------------------------------------------------------
# 业务日口径（UTC+8）
# ---------------------------------------------------------------------------


async def test_chase_no_uses_business_day_not_utc_day(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """北京时间 11-29 07:00 ⇒ 单号日期是 **11-29**（不是 UTC 日的 11-28）。"""
    at = datetime(2026, 11, 29, 7, 0, 12, tzinfo=_BIZ)
    assert at.astimezone(UTC) == datetime(2026, 11, 28, 23, 0, 12, tzinfo=UTC)
    assert await nextChaseNo(dbSession, now=at) == "202611290001"


async def test_request_no_uses_business_day_not_utc_day(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """同一时刻 ⇒ 批次号也是业务日的时分秒（``P20261129070012`` 前缀）。"""
    at = datetime(2026, 11, 29, 7, 0, 12, tzinfo=_BIZ)
    assert await nextRequestNo(dbSession, now=at) == "P20261129070012001"


async def test_business_day_boundary_is_same_instant(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """同一时刻用 UTC 表达 ⇒ 单号与用 +08:00 表达**完全一致**（不因写法而变日期）。"""
    atUtc = datetime(2026, 11, 28, 23, 0, 12, tzinfo=UTC)
    atBiz = datetime(2026, 11, 29, 7, 0, 12, tzinfo=_BIZ)
    assert atUtc == atBiz
    # 取号只**读**已分配的最大号（写行是调用方的事）⇒ 两次都返回 0001，
    # 但**日期口径一致**（都是业务日 11-29，不是 UTC 日 11-28）。
    assert await nextChaseNo(dbSession, now=atUtc) == "202611290001"
    assert await nextChaseNo(dbSession, now=atBiz) == "202611290001"
    # 写行后再取 ⇒ 递增，且仍按业务日
    await _seedNo(dbSession, chaseNo="202611290001")
    assert await nextChaseNo(dbSession, now=atBiz) == "202611290002"


async def test_naive_now_is_read_as_utc_then_converted(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """naive ``now`` 按 UTC 解读后再转业务时区（不依赖容器本地时区）。"""
    naive = datetime(2026, 11, 28, 23, 0, 12)
    assert await nextChaseNo(dbSession, now=naive) == "202611290001"


# ---------------------------------------------------------------------------
# 单号：年月日 + 4 位日内流水
# ---------------------------------------------------------------------------


async def test_chase_no_starts_at_one_when_no_row_yet(
    dbSession: AsyncSession, probeTable: None
) -> None:
    day = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    assert await nextChaseNo(dbSession, now=day) == "202611280001"


async def test_chase_no_is_date_plus_four_digit_daily_sequence(
    dbSession: AsyncSession, probeTable: None
) -> None:
    day = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    await _seedNo(dbSession, chaseNo="202611280001")
    assert await nextChaseNo(dbSession, now=day) == "202611280002", "同日递增"


async def test_chase_no_resets_next_day(dbSession: AsyncSession, probeTable: None) -> None:
    await _seedNo(dbSession, chaseNo="202611280042")
    other = await nextChaseNo(dbSession, now=datetime(2026, 11, 29, 1, 0, tzinfo=UTC))
    assert other == "202611290001", "跨日归 1"


async def test_chase_no_ignores_other_days(dbSession: AsyncSession, probeTable: None) -> None:
    """别的日期的单号不参与当日流水（防跨日串号）。"""
    await _seedNo(dbSession, chaseNo="202611270999")
    day = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    assert await nextChaseNo(dbSession, now=day) == "202611280001"


async def test_chase_no_ignores_malformed_rows(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """脏数据（格式不符）不参与取号，也不炸（数值转换的安全网）。"""
    await _seedNo(dbSession, chaseNo="20261128XYZ")
    day = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    assert await nextChaseNo(dbSession, now=day) == "202611280001"


async def test_chase_no_raises_when_daily_limit_reached(
    dbSession: AsyncSession, probeTable: None
) -> None:
    await _seedNo(dbSession, chaseNo=f"20261128{CHASE_NO_MAX_PER_DAY:04d}")
    with pytest.raises(ValidationError):
        await nextChaseNo(dbSession, now=datetime(2026, 11, 28, 9, 0, tzinfo=UTC))


async def test_chase_no_raises_when_suffix_longer_than_four_digits(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """流水位超过 4 位 ⇒ 同样按「已用尽」处理（宁可报错也不发重复号）。

    也守住「剥前缀再转数值」的口径：整串 ``int("2026112810000")`` = 2026112810000
    ⇒ 会被误判成超限 ⇒ 只有剥掉前缀才拿得到真正的流水号（10000）。
    """
    await _seedNo(dbSession, chaseNo="2026112810000")
    with pytest.raises(ValidationError):
        await nextChaseNo(dbSession, now=datetime(2026, 11, 28, 9, 0, tzinfo=UTC))


async def test_chase_no_reads_suffix_not_whole_number(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """已分配的最大号是 ``202611280042`` ⇒ 取到 0042 ⇒ 下一个是 0043。

    守住「不能对整串转 int」（整串 = 202611280042 ⇒ 会误判成超限）。
    """
    await _seedNo(dbSession, chaseNo="202611280042")
    day = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    assert await nextChaseNo(dbSession, now=day) == "202611280043"


async def test_chase_no_raises_business_error_when_suffix_overflows_int4(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """流水位 ≥10 位（超 ``int4``）⇒ 抛**业务错**（「已用尽」），**不是** PG DataError。

    ⚠️ 若转换用 ``::int``，PG 会抛 ``integer out of range`` ⇒ **整事务中止**，
    调用方拿到的是 DataError 而不是可预期的业务错 ⇒ 用 ``::numeric`` 规避。
    """
    await _seedNo(dbSession, chaseNo="20261128" + "12345678901")
    with pytest.raises(ValidationError):
        await nextChaseNo(dbSession, now=datetime(2026, 11, 28, 9, 0, tzinfo=UTC))
    # 会话未被失败语句污染（业务错 ⇒ 不是 SQL 错误）
    assert (await dbSession.execute(text("SELECT 1"))).scalar_one() == 1


async def test_request_no_raises_business_error_when_suffix_overflows_int4(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """批次号同样：超长流水位 ⇒ 业务错，不是 DataError。"""
    await _seedNo(dbSession, requestNo="P20261128071512" + "12345678901")
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=_BIZ)
    with pytest.raises(ValidationError):
        await nextRequestNo(dbSession, now=at)
    assert (await dbSession.execute(text("SELECT 1"))).scalar_one() == 1


# ---------------------------------------------------------------------------
# 批次号：P + 年月日 + 时分秒 + 3 位秒内流水
# ---------------------------------------------------------------------------


async def test_request_no_starts_at_one_when_no_row_yet(
    dbSession: AsyncSession, probeTable: None
) -> None:
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=_BIZ)
    assert await nextRequestNo(dbSession, now=at) == "P20261128071512001"


async def test_request_no_is_p_date_timeseconds_three_digits(
    dbSession: AsyncSession, probeTable: None
) -> None:
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=_BIZ)
    await _seedNo(dbSession, requestNo="P20261128071512001")
    second = await nextRequestNo(dbSession, now=at)
    assert second == "P20261128071512002", "同秒递增"


async def test_request_no_ignores_other_seconds(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """别的秒的批次号不参与本秒流水（批次号自带时分秒 ⇒ 天然分桶）。"""
    await _seedNo(dbSession, requestNo="P20261128071513001")
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=_BIZ)
    assert await nextRequestNo(dbSession, now=at) == "P20261128071512001"


async def test_request_no_raises_when_second_limit_reached(
    dbSession: AsyncSession, probeTable: None
) -> None:
    await _seedNo(dbSession, requestNo=f"P20261128071512{REQUEST_NO_MAX_PER_SECOND:03d}")
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=_BIZ)
    with pytest.raises(ValidationError):
        await nextRequestNo(dbSession, now=at)


# ---------------------------------------------------------------------------
# 并发：真实生产语义（每请求一连接一事务）
# ---------------------------------------------------------------------------


async def test_concurrent_chase_no_never_duplicates(
    seedEngine: tuple, probeTable: None
) -> None:
    """并发取号不撞号（advisory lock 真互斥）。

    ⚠️ **为什么必须用多个独立 session/连接**（而不是同一个 session 上 ``gather``）：
    ``pg_advisory_xact_lock`` 是**事务级**锁 ⇒ 同一事务内重复取锁是**可重入**的
    （不阻塞自己）⇒ 同一 session 上的「并发」根本没有互斥 ⇒ 全部拿到同一个号。
    生产形态是「一请求 = 一连接 = 一事务」⇒ 这里也用**多个独立连接**，
    每个 worker：取号 → 写行 → **提交**（提交才释放锁、才让下一个 worker 看到本行）。
    """
    factory, _engine = seedEngine
    day = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)

    async def _takeOne() -> str:
        async with factory() as session:
            chaseNo = await nextChaseNo(session, now=day)
            await session.execute(
                text(f"INSERT INTO {_PROBE_TABLE} (chase_no) VALUES (:no)"),
                {"no": chaseNo},
            )
            await session.commit()
            return chaseNo

    results = await asyncio.gather(*[_takeOne() for _ in range(5)])
    assert len(set(results)) == 5, f"并发取号撞号：{results}"
    assert set(results) == {f"2026112800{i:02d}" for i in range(1, 6)}, results


async def test_concurrent_request_no_never_duplicates(
    seedEngine: tuple, probeTable: None
) -> None:
    """批次号同样不撞号（生产语义：独立连接 + 写行 + 提交）。"""
    factory, _engine = seedEngine
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=_BIZ)

    async def _takeOne() -> str:
        async with factory() as session:
            requestNo = await nextRequestNo(session, now=at)
            await session.execute(
                text(f"INSERT INTO {_PROBE_TABLE} (request_no) VALUES (:no)"),
                {"no": requestNo},
            )
            await session.commit()
            return requestNo

    results = await asyncio.gather(*[_takeOne() for _ in range(5)])
    assert len(set(results)) == 5, f"并发取号撞号：{results}"
    assert set(results) == {f"P20261128071512{i:03d}" for i in range(1, 6)}, results


async def test_concurrent_chase_no_across_business_day_boundary(
    seedEngine: tuple, probeTable: None
) -> None:
    """业务日边界附近并发：UTC 日与业务日不同 ⇒ 锁键仍按**业务日**归并 ⇒ 不撞号。

    ``now`` 取业务日 11-29 07:00（UTC 是 11-28 23:00）⇒ 锁键与号都用 11-29。
    """
    factory, _engine = seedEngine
    at = datetime(2026, 11, 29, 7, 0, 12, tzinfo=_BIZ)

    async def _takeOne() -> str:
        async with factory() as session:
            chaseNo = await nextChaseNo(session, now=at)
            await session.execute(
                text(f"INSERT INTO {_PROBE_TABLE} (chase_no) VALUES (:no)"),
                {"no": chaseNo},
            )
            await session.commit()
            return chaseNo

    results = await asyncio.gather(*[_takeOne() for _ in range(5)])
    assert len(set(results)) == 5, f"并发取号撞号：{results}"
    assert set(results) == {f"2026112900{i:02d}" for i in range(1, 6)}, results


async def test_concurrent_chase_no_across_utc_day_boundary_same_business_day(
    seedEngine: tuple, probeTable: None
) -> None:
    """**同一业务日、但 UTC 日不同**的并发 ⇒ 仍须互斥（锁键必须按业务日派生）。

    ⚠️ 这是**锁键口径**的判定用例：下面两个时刻
    ``2026-11-29 07:00+08:00``（UTC 日 = 11-28）与 ``2026-11-29 08:00+08:00``
    （UTC 日 = 11-29）**业务日相同**（都是 11-29）⇒ 编号前缀相同 ⇒ **必须共用一把锁**。

    若锁键误按 **UTC 日**派生 ⇒ 两个 worker 拿到**不同的锁** ⇒ 互斥失效 ⇒
    两组各自从 0001 起算 ⇒ **撞号**。
    """
    factory, _engine = seedEngine
    # 两个时刻：业务日都是 11-29，UTC 日分别是 11-28 / 11-29
    moments = [
        datetime(2026, 11, 29, 7, 0, 12, tzinfo=_BIZ),
        datetime(2026, 11, 29, 8, 0, 12, tzinfo=_BIZ),
    ]
    assert moments[0].astimezone(UTC).date() != moments[1].astimezone(UTC).date()
    assert moments[0].date() == moments[1].date()

    async def _takeOne(at: datetime) -> str:
        async with factory() as session:
            chaseNo = await nextChaseNo(session, now=at)
            await session.execute(
                text(f"INSERT INTO {_PROBE_TABLE} (chase_no) VALUES (:no)"),
                {"no": chaseNo},
            )
            await session.commit()
            return chaseNo

    results = await asyncio.gather(*[_takeOne(at) for at in moments * 4])
    assert len(set(results)) == 8, f"锁键口径不一致 ⇒ 并发撞号：{sorted(results)}"
    assert set(results) == {f"2026112900{i:02d}" for i in range(1, 9)}, results


async def test_same_transaction_two_allocations_are_distinct(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """同一事务里连续取号 ⇒ 拿到不同的号（一次创建出多张单的场景）。"""
    day = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    first = await nextChaseNo(dbSession, now=day)
    await dbSession.execute(
        text(f"INSERT INTO {_PROBE_TABLE} (chase_no) VALUES (:no)"), {"no": first}
    )
    second = await nextChaseNo(dbSession, now=day)
    assert first == "202611280001"
    assert second == "202611280002", "同事务内连续取号也必须递增"
    await dbSession.commit()


async def test_next_chase_no_flushes_pending_draft(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """取号会把会话里待写的草稿行 flush 掉（保证后一次取号能看见它）。

    这正是生产里「一次创建按供应商出多张单、每张单各取一个号」不撞号的根据。
    """
    draft = ProcurementChaseDraft(
        chase_draft_id=uuid.uuid4(),
        version=1,
        status="DRAFT",
        request_id="legacy",
        supplier_enterprise_key=1,
        supplier_code="B034",
        expected_reply_deadline=datetime(2026, 12, 1, tzinfo=UTC),
        payload_json={"lines": []},
        payload_hash="h",
        idempotency_key=f"flush-probe-{uuid.uuid4().hex}",
        created_by="admin",
    )
    dbSession.add(draft)
    assert draft.id is None, "尚未 flush"
    await nextChaseNo(dbSession, now=datetime(2026, 11, 28, 15, 0, tzinfo=UTC))
    assert draft.id is not None, "取号应 flush 待写行"
    await dbSession.rollback()


# ---------------------------------------------------------------------------
# 列不存在 ⇒ fail-fast（不静默发重复号）
# ---------------------------------------------------------------------------


async def test_numbering_raises_when_column_missing(
    dbSession: AsyncSession, legacyTable: None
) -> None:
    """来源表没有 ``chase_no`` / ``request_no`` ⇒ 抛业务错，**不**静默从 0001 起算。

    ⚠️ 静默起算会在「列被误删/改名」时发出**重复号**（DB 层无唯一索引兜底 ——
    那是任务②迁移要做成 UNIQUE 的事）⇒ 必须 fail-fast。

    用一张**确实没有这两列**的表复现「迁移 0174 未落地」的状态。
    """
    day = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    with pytest.raises(ValidationError, match="编号列不存在"):
        await nextChaseNo(dbSession, now=day)
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=_BIZ)
    with pytest.raises(ValidationError, match="编号列不存在"):
        await nextRequestNo(dbSession, now=at)
    # 会话未被失败语句污染（fail-fast 走的是业务错，不是失败 SQL）
    assert (await dbSession.execute(text("SELECT 1"))).scalar_one() == 1
