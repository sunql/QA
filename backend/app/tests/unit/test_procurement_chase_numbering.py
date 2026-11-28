"""催货单取号：日内 4 位流水 + 秒内 3 位流水 + 并发不撞号。

⚠️ **为什么用探针表**（而不是真的给 ``procurement_chase_draft`` 加列）
--------------------------------------------------------------------
``chase_no`` / ``request_no`` 两列由**迁移 0174**（任务②）加入，本任务（①）不改模型、
不加列 ⇒ ① 阶段真实草稿表上**没有**这两列。

取号逻辑要验的是「同前缀最大号 +1」「上限」「并发不撞号」⇒ 这些都要求**列存在**。
若在测试库里给真实表 ``ALTER TABLE ADD COLUMN``，任务②的 ``alembic upgrade head``
会撞 DuplicateColumn ⇒ **污染下游任务**。

⇒ 折中：测试建一张**同名同结构**的探针表（独立 schema，测完即删），
把模块的来源表常量指向它；「列不存在 ⇒ 视 0 起算」的降级路径用另一张**没有这两列**
的表复现（等价于「迁移 0174 未落地」的真实状态）。
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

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

#: 探针 schema（不在 public ⇒ 不进 alembic 元数据比对、不被 truncate 清库波及）
_PROBE_SCHEMA = "chase_no_probe"
#: 探针表：与真实草稿表同列同结构
_PROBE_TABLE = f"{_PROBE_SCHEMA}.chase_draft"
#: 探针表：与「迁移 0174 未落地」的真实草稿表同构（**没有** chase_no / request_no）
_LEGACY_TABLE = f"{_PROBE_SCHEMA}.chase_draft_legacy"


@pytest.fixture()
async def probeSchema(dbSession: AsyncSession) -> AsyncIterator[None]:
    """建两张探针表（测完即删 ⇒ 不污染任务②的迁移）。"""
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
    try:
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
    """脏数据（格式不符）不参与取号，也不炸（``::int`` 转换的安全网）。"""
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

    也守住「剥前缀再转 int」的口径：整串 ``int("2026112810000")`` = 2026112810000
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


# ---------------------------------------------------------------------------
# 批次号：P + 年月日 + 时分秒 + 3 位秒内流水
# ---------------------------------------------------------------------------


async def test_request_no_starts_at_one_when_no_row_yet(
    dbSession: AsyncSession, probeTable: None
) -> None:
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=UTC)
    assert await nextRequestNo(dbSession, now=at) == "P20261128071512001"


async def test_request_no_is_p_date_timeseconds_three_digits(
    dbSession: AsyncSession, probeTable: None
) -> None:
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=UTC)
    await _seedNo(dbSession, requestNo="P20261128071512001")
    second = await nextRequestNo(dbSession, now=at)
    assert second == "P20261128071512002", "同秒递增"


async def test_request_no_ignores_other_seconds(
    dbSession: AsyncSession, probeTable: None
) -> None:
    """别的秒的批次号不参与本秒流水（批次号自带时分秒 ⇒ 天然分桶）。"""
    await _seedNo(dbSession, requestNo="P20261128071513001")
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=UTC)
    assert await nextRequestNo(dbSession, now=at) == "P20261128071512001"


async def test_request_no_raises_when_second_limit_reached(
    dbSession: AsyncSession, probeTable: None
) -> None:
    await _seedNo(dbSession, requestNo=f"P20261128071512{REQUEST_NO_MAX_PER_SECOND:03d}")
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=UTC)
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
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=UTC)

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


async def test_next_chase_no_flushes_pending_draft(dbSession: AsyncSession) -> None:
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
# 降级路径：来源表上还没有 chase_no / request_no 两列（迁移 0174 未落地）
# ---------------------------------------------------------------------------


async def test_numbering_degrades_to_zero_when_column_missing(
    dbSession: AsyncSession, legacyTable: None
) -> None:
    """列不存在 ⇒ 视 0 起算（0001 / 001），**不抛错**。

    用一张**确实没有这两列**的表复现「迁移 0174 未落地」的状态。
    """
    day = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    assert await nextChaseNo(dbSession, now=day) == "202611280001"
    at = datetime(2026, 11, 28, 7, 15, 12, tzinfo=UTC)
    assert await nextRequestNo(dbSession, now=at) == "P20261128071512001"
    # 会话未被失败语句污染（降级是「查 pg_catalog」，不是「捕获 SQL 错误」）
    assert (await dbSession.execute(text("SELECT 1"))).scalar_one() == 1
