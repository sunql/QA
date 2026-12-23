"""**流水线 / 平台类**探针实现（OPS-02）：
文档队列、索引延迟、后台任务租约、备份、迁移版本、服务版本。

全部**只读**：

- 不重领任务、不改租约、不动 ``document_processing_job``（只 SELECT）；
- 不触发备份/恢复动作，只读 ``system_config`` 里由备份流程回写的**时间戳**；
- 迁移版本只读 ``alembic_version`` 表与代码 head 做比对。
"""

from __future__ import annotations

import logging
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import text

from app.services.ops_health.outcome import ProbeContext, ProbeOutcome
from app.services.ops_health.vocabulary import (
    STATUS_ABNORMAL,
    STATUS_UNKNOWN,
)

logger = logging.getLogger(__name__)

#: 索引延迟统计窗口（小时）。
INDEX_LATENCY_WINDOW_HOURS = 24

#: 备份新鲜度阈值（秒）——**建议值（待确认）**。
BACKUP_MAX_AGE_SECONDS = 86400

#: 备份成功时间戳的 system_config 键。
BACKUP_SUCCESS_KEY = "OPS_BACKUP_LAST_SUCCESS_AT"

#: 最近一次**恢复演练**时间戳的 system_config 键。
BACKUP_RESTORE_KEY = "OPS_BACKUP_LAST_RESTORE_AT"


def _elapsedMs(start: float) -> int:
    return max(0, round((time.perf_counter() - start) * 1000))


def _unknown(detail: str) -> ProbeOutcome:
    return ProbeOutcome(status=STATUS_UNKNOWN, detail=detail)


def _abnormal(detail: str, *, latencyMs: int | None = None, value: float | None = None) -> ProbeOutcome:
    return ProbeOutcome(status=STATUS_ABNORMAL, latencyMs=latencyMs, detail=detail, value=value)


def _percentile95(samples: list[int]) -> int | None:
    """p95（就近取整）。样本为空 ⇒ None。"""
    if not samples:
        return None
    ordered = sorted(samples)
    index = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
    return ordered[index]


# ---------------------------------------------------------------------------
# 文档队列积压
# ---------------------------------------------------------------------------

_QUEUE_SQL = """
SELECT count(*) AS queued, min(created_time) AS oldest
FROM document_processing_job
WHERE state = 'QUEUED'
"""


async def probeDocumentQueue(ctx: ProbeContext) -> ProbeOutcome:
    """文档队列积压（最老 QUEUED 任务等待秒数）。"""
    if ctx.sessionFactory is None:
        return _unknown("未提供会话，无法核对队列积压")
    start = time.perf_counter()
    try:
        async with ctx.sessionFactory() as session:
            result = await session.execute(text(_QUEUE_SQL))
            row = result.one()
    except Exception as exc:  # noqa: BLE001
        logger.warning("document queue probe failed: %s", exc)
        return _abnormal("队列状态不可读", latencyMs=_elapsedMs(start))
    queued = int(row.queued or 0)
    oldest = row.oldest
    if oldest is None:
        return ProbeOutcome.normal(
            "无排队任务", latencyMs=_elapsedMs(start), value=0.0
        )
    oldestSeconds = max(0.0, (ctx.now - oldest).total_seconds())
    if oldestSeconds > 900:
        return _abnormal(
            f"队列积压 {int(oldestSeconds)} 秒（排队 {queued} 个）",
            latencyMs=_elapsedMs(start),
            value=oldestSeconds,
        )
    return ProbeOutcome.normal(
        f"排队 {queued} 个，最老 {int(oldestSeconds)} 秒",
        latencyMs=_elapsedMs(start),
        value=oldestSeconds,
    )


# ---------------------------------------------------------------------------
# 索引延迟
# ---------------------------------------------------------------------------

_INDEX_LATENCY_SQL = """
SELECT CAST(ROUND(GREATEST(EXTRACT(EPOCH FROM (updated_time - created_time)), 0) * 1000) AS BIGINT) AS ms
FROM document_index_run
WHERE state IN ('WRITTEN', 'VERIFIED', 'FAILED')
  AND created_time >= :since
"""


async def probeIndexLatency(ctx: ProbeContext) -> ProbeOutcome:
    """索引写入延迟（近 24h p95）。**无样本 ⇒ unknown**，不冒充正常。"""
    if ctx.sessionFactory is None:
        return _unknown("未提供会话，无法核对索引延迟")
    start = time.perf_counter()
    since = ctx.now - timedelta(hours=INDEX_LATENCY_WINDOW_HOURS)
    try:
        async with ctx.sessionFactory() as session:
            result = await session.execute(text(_INDEX_LATENCY_SQL), {"since": since})
            samples = [int(row.ms or 0) for row in result.all()]
    except Exception as exc:  # noqa: BLE001
        logger.warning("index latency probe failed: %s", exc)
        return _abnormal("索引延迟不可读", latencyMs=_elapsedMs(start))
    p95 = _percentile95(samples)
    if p95 is None:
        return _unknown("近 24h 无索引样本（无法判定，不显示正常）")
    if p95 > 60000:
        return _abnormal(
            f"索引 p95 {p95} 毫秒（样本 {len(samples)}）",
            latencyMs=_elapsedMs(start),
            value=float(p95),
        )
    return ProbeOutcome.normal(
        f"索引 p95 {p95} 毫秒（样本 {len(samples)}）",
        latencyMs=_elapsedMs(start),
        value=float(p95),
    )


# ---------------------------------------------------------------------------
# 后台任务租约与心跳
# ---------------------------------------------------------------------------

_BACKGROUND_TASK_SQL = """
SELECT
    count(*) FILTER (
        WHERE state IN ('LEASED', 'RUNNING')
          AND lease_until IS NOT NULL
          AND lease_until < :now
    ) AS expired,
    count(*) FILTER (WHERE state IN ('LEASED', 'RUNNING')) AS active
FROM document_processing_job
"""


async def probeBackgroundTask(ctx: ProbeContext) -> ProbeOutcome:
    """后台任务租约/心跳。

    ⚠️ **只报告不重领**：过期租约由运维按流程回收；本探针不 UPDATE 任何行。
    """
    if ctx.sessionFactory is None:
        return _unknown("未提供会话，无法核对后台任务租约")
    start = time.perf_counter()
    try:
        async with ctx.sessionFactory() as session:
            result = await session.execute(text(_BACKGROUND_TASK_SQL), {"now": ctx.now})
            row = result.one()
    except Exception as exc:  # noqa: BLE001
        logger.warning("background task probe failed: %s", exc)
        return _abnormal("后台任务状态不可读", latencyMs=_elapsedMs(start))
    expired = int(row.expired or 0)
    active = int(row.active or 0)
    if expired > 0:
        return _abnormal(
            f"过期租约 {expired} 个（活跃执行 {active} 个）",
            latencyMs=_elapsedMs(start),
            value=float(expired),
        )
    return ProbeOutcome.normal(
        f"无过期租约（活跃执行 {active} 个）",
        latencyMs=_elapsedMs(start),
        value=0.0,
    )


# ---------------------------------------------------------------------------
# 备份新鲜度与恢复记录
# ---------------------------------------------------------------------------

_SYSTEM_CONFIG_SQL = (
    "SELECT key, value FROM system_config "
    "WHERE key = 'OPS_BACKUP_LAST_SUCCESS_AT' OR key = 'OPS_BACKUP_LAST_RESTORE_AT'"
)


def _parseTimestamp(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


async def probeBackup(ctx: ProbeContext) -> ProbeOutcome:
    """备份新鲜度。

    - 没有备份记录 ⇒ ``unknown``（**有备份不等于恢复成功**；没有更不等于正常）；
    - 距上次成功备份超过阈值 ⇒ ``abnormal``；
    - 恢复演练时间单独读出，供「恢复记录」展示。
    """
    if ctx.sessionFactory is None:
        return _unknown("未提供会话，无法核对备份")
    start = time.perf_counter()
    try:
        async with ctx.sessionFactory() as session:
            result = await session.execute(text(_SYSTEM_CONFIG_SQL))
            config = {row.key: row.value for row in result.all()}
    except Exception as exc:  # noqa: BLE001
        logger.warning("backup probe failed: %s", exc)
        return _abnormal("备份记录不可读", latencyMs=_elapsedMs(start))
    successAt = _parseTimestamp(config.get(BACKUP_SUCCESS_KEY))
    if successAt is None:
        return _unknown("没有备份成功记录（无法判定，不显示正常）")
    ageSeconds = max(0.0, (ctx.now - successAt).total_seconds())
    if ageSeconds > BACKUP_MAX_AGE_SECONDS:
        return _abnormal(
            f"备份已过期（距上次成功 {int(ageSeconds)} 秒）",
            latencyMs=_elapsedMs(start),
            value=ageSeconds,
        )
    restoreAt = _parseTimestamp(config.get(BACKUP_RESTORE_KEY))
    detail = f"距上次成功备份 {int(ageSeconds)} 秒"
    if restoreAt is not None:
        detail += f"；最近恢复演练 {restoreAt.isoformat()}"
    else:
        detail += "；无恢复演练记录"
    return ProbeOutcome.normal(detail, latencyMs=_elapsedMs(start), value=ageSeconds)


# ---------------------------------------------------------------------------
# 迁移版本
# ---------------------------------------------------------------------------


def codeHeadRevision() -> str | None:
    """代码侧 alembic head（读版本目录，不连库）。"""
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        backendRoot = Path(__file__).resolve().parents[3]
        cfg = Config()
        cfg.set_main_option("script_location", str(backendRoot / "alembic"))
        return ScriptDirectory.from_config(cfg).get_current_head()
    except Exception as exc:  # noqa: BLE001
        logger.warning("cannot resolve alembic head: %s", exc)
        return None


async def probeMigration(ctx: ProbeContext) -> ProbeOutcome:
    """数据库迁移版本与代码 head 的一致性。"""
    if ctx.sessionFactory is None:
        return _unknown("未提供会话，无法核对迁移版本")
    start = time.perf_counter()
    head = codeHeadRevision()
    if head is None:
        return _unknown("无法解析代码侧迁移 head")
    try:
        async with ctx.sessionFactory() as session:
            result = await session.execute(text("SELECT version_num FROM alembic_version"))
            rows = [row.version_num for row in result.all()]
    except Exception as exc:  # noqa: BLE001
        logger.warning("migration probe failed: %s", exc)
        return _unknown("迁移版本不可读（无法判定，不显示正常）")
    if not rows:
        return _unknown("数据库未记录迁移版本")
    current = rows[0]
    if current == head:
        return ProbeOutcome.normal(
            f"迁移版本 {current} 与代码 head 一致",
            latencyMs=_elapsedMs(start),
        )
    return _abnormal(
        f"迁移版本 {current} 与代码 head {head} 不一致",
        latencyMs=_elapsedMs(start),
    )


# ---------------------------------------------------------------------------
# 服务构建版本
# ---------------------------------------------------------------------------

_VERSION_ENV_NAMES = ("APP_VERSION", "BUILD_VERSION", "GIT_SHA", "IMAGE_TAG")


async def probeServiceVersion(ctx: ProbeContext) -> ProbeOutcome:
    """服务构建版本可读性。未注入版本 ⇒ unknown（不假装正常）。"""
    for name in _VERSION_ENV_NAMES:
        value = os.environ.get(name)
        if value:
            return ProbeOutcome.normal(f"{name}={value}")
    return _unknown("未注入构建版本（APP_VERSION / GIT_SHA 等）")
