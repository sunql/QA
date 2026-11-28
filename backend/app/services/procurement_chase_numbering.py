"""催货单编号生成（2026-11-28）。

两个编号：
- **催货单号** ``YYYYMMDD`` + 4 位**日内**流水（0001–9999）
- **批次号** ``P`` + ``YYYYMMDD`` + ``HHMMSS`` + 3 位**秒内**流水（001–999）

编号来源
--------
编号**不存在独立序列表**：已分配的最大号 = 催货单草稿表上同前缀的
``chase_no`` / ``request_no`` 最大值 ⇒ 锁内查一次 ⇒ +1 ⇒ 补零到 4/3 位。
（设计明确不用 PG sequence：序列全局递增，无法自然得到「日内 4 位」。）

⚠️ 取号必须**剥掉前缀再转 int**（``202611280042`` ⇒ 流水号 ``0042`` ⇒ 下一个 ``0043``）：
对整串转 int 会得到 202611280042 ⇒ 越界误判成「当日已用尽」。

并发安全
--------
取号在**创建事务内**完成，用 ``pg_advisory_xact_lock`` 把「同日」/「同秒」的并发
请求串行化：锁键由日期/秒派生 ⇒ 同一天（同一秒）的取号排队执行，**不会撞号**。
事务回滚 ⇒ 号也随之回滚（不取独立事务，避免「取了号没建单」的空洞）。

并发生效的三个前提（PG 语义，勿改）
----------------------------------
1. 锁是**事务级**的 ⇒ 一直持到事务结束 ⇒ 必须「取号 + 写行」同一事务，否则锁在
   写行前就释放 ⇒ 撞号。
2. 读到的是前一个事务**已提交**的行 ⇒ 依赖 PG 默认隔离级别 READ COMMITTED
   （每条语句新快照）。
3. 同一事务内连续取号：取号前 ``flush()`` ⇒ 本事务里已创建、尚未提交的草稿行
   对后续 ``max()`` 可见 ⇒ 一次创建出多张单（按供应商分组）时**各拿各的号**。
   ⚠️ 仓内 session 工厂是 ``autoflush=False`` ⇒ **必须显式 flush**，否则同一事务
   里第二张单会拿到与第一张相同的号。

⚠️ 仓内此前**没有** advisory lock 的生产代码先例（只有测试 mock 出现过函数名），
但 PG 侧函数已实测存在可用（``pg_proc`` 有 2 个重载）。锁是**事务级**的，
随事务结束自动释放，不需要显式解锁。

列存在性
--------
迁移 0174（给草稿表加 ``chase_no`` / ``request_no``）**之前**本模块就要能跑
（取号模块与迁移分属两个任务）⇒ 用 ``pg_catalog`` 探列是否存在。
**不用捕获 SQL 异常**：PG 里一条语句失败会**中止整个事务**，之后同事务的语句
全报 ``InFailedSQLTransaction`` ⇒ 一次探测失败会连累整个创建事务。
列不存在 ⇒ 视为「一个号都没分配过」⇒ 从 0001 / 001 起步（并告警，见下）。
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ValidationError

logger = logging.getLogger(__name__)

#: 单号上限（每日）
CHASE_NO_MAX_PER_DAY = 9999
#: 批次号上限（每秒）
REQUEST_NO_MAX_PER_SECOND = 999

#: 编号来源表（催货单草稿）
SOURCE_TABLE = "procurement_chase_draft"
#: 列名不能参数化（只能拼接）⇒ 白名单正则，杜绝注入
_COLUMN_NAME_PATTERN = re.compile(r"^[a-z_][a-z0-9_]*$")
#: 编号前缀（日期/秒时间戳 + 可选 'P'）⇒ 白名单正则，杜绝注入
_PREFIX_PATTERN = re.compile(r"^[A-Z0-9]{1,24}$")
#: 单号流水位数（尾部）
_CHASE_NO_WIDTH = 4
#: 批次号流水位数（尾部）
_REQUEST_NO_WIDTH = 3


def _utcNow(now: datetime | None) -> datetime:
    """归一到 UTC（naive 视为 UTC —— 不依赖服务器本地时区）。"""
    moment = now if now is not None else datetime.now(UTC)
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


async def _advisoryLock(session: AsyncSession, key: str) -> None:
    """事务级 advisory lock：同 key 的并发取号串行化（随事务结束自动释放）。"""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
        {"lock_key": key},
    )


async def _columnExists(session: AsyncSession, table: str, column: str) -> bool:
    """列是否存在（表不存在 ⇒ False）。查 ``pg_catalog``，不产生 SQL 错误。"""
    result = await session.execute(
        text(
            "SELECT EXISTS ("
            "SELECT 1 FROM pg_attribute "
            "WHERE attrelid = to_regclass(:table_name) "
            "AND attname = :column_name "
            "AND attnum > 0 AND NOT attisdropped)"
        ),
        {"table_name": table, "column_name": column},
    )
    return bool(result.scalar_one())


async def _currentMaxNo(
    session: AsyncSession,
    columnName: str,
    *,
    prefix: str,
    sequenceWidth: int,
) -> int | None:
    """同前缀下**已分配的最大流水号**；一个都没分配（或列不存在）⇒ None。

    口径：把前缀**剥掉**再转 int（``substring(col from len(prefix)+1)``）——
    ⚠️ 不能对整串 ``int()``（``"202611280042"`` → 202611280042 ⇒ 越界误判「已用尽」）。

    只认「前缀 + 纯数字」的行（``^前缀[0-9]{n,}$``）⇒ 历史脏数据（如 ``20261128XYZ``）
    不参与取号、也不会让 ``::int`` 转换炸掉；超长流水号（``[0-9]{n,}``）**照样计入**
    ⇒ 宁可报「已用尽」，也不静默发重复号。
    """
    if not _COLUMN_NAME_PATTERN.fullmatch(columnName):
        raise ValueError(f"非法列名：{columnName!r}")
    if not 1 <= sequenceWidth <= 9:
        raise ValueError(f"非法流水位数：{sequenceWidth!r}")
    if not _PREFIX_PATTERN.fullmatch(prefix):
        raise ValueError(f"非法编号前缀：{prefix!r}")
    if not await _columnExists(session, SOURCE_TABLE, columnName):
        logger.warning(
            "催货取号：表 %s 上不存在列 %s（迁移 0174 未落地？）⇒ 按 0 起算",
            SOURCE_TABLE,
            columnName,
        )
        return None
    result = await session.execute(
        text(
            f"SELECT max(CASE WHEN {columnName} ~ :number_pattern "
            f"THEN substring({columnName} from CAST(:suffix_start AS int))::int END) "
            f"FROM {SOURCE_TABLE} WHERE {columnName} LIKE :like_prefix"
        ),
        {
            "like_prefix": f"{prefix}%",
            "number_pattern": f"^{re.escape(prefix)}[0-9]{{{sequenceWidth},}}$",
            "suffix_start": len(prefix) + 1,
        },
    )
    value = result.scalar_one_or_none()
    return int(value) if value is not None else None


async def nextChaseNo(session: AsyncSession, *, now: datetime | None = None) -> str:
    """下一个催货单号：``YYYYMMDD`` + 4 位日内流水。

    调用方必须**在写行的事务内**调用（号与数据同生共死）。
    """
    moment = _utcNow(now)
    day = moment.strftime("%Y%m%d")
    await _advisoryLock(session, f"chase_no:{day}")
    await session.flush()
    current = await _currentMaxNo(
        session, "chase_no", prefix=day, sequenceWidth=_CHASE_NO_WIDTH
    )
    sequence = current or 0
    if sequence >= CHASE_NO_MAX_PER_DAY:
        raise ValidationError(
            f"当日催货单号已用尽（{CHASE_NO_MAX_PER_DAY} 张），请联系管理员"
        )
    return f"{day}{sequence + 1:04d}"


async def nextRequestNo(session: AsyncSession, *, now: datetime | None = None) -> str:
    """下一个批次号：``P`` + ``YYYYMMDD`` + ``HHMMSS`` + 3 位秒内流水。

    一次创建（可能出多张单）**只调用一次**，多张单共享同一批次号。
    """
    moment = _utcNow(now)
    prefix = "P" + moment.strftime("%Y%m%d%H%M%S")
    await _advisoryLock(session, f"request_no:{prefix}")
    await session.flush()
    current = await _currentMaxNo(
        session, "request_no", prefix=prefix, sequenceWidth=_REQUEST_NO_WIDTH
    )
    sequence = current or 0
    if sequence >= REQUEST_NO_MAX_PER_SECOND:
        raise ValidationError("当前秒内批次号已用尽，请稍后重试")
    return f"{prefix}{sequence + 1:03d}"
