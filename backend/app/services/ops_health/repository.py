"""服务健康采样与告警周期的**持久化**（OPS-02）。

只读/只写本包自己的两张表（``service_health_probe_sample`` /
``service_health_alert_episode``），**不碰**业务表 —— 监控不得改租约、
不得重领任务、不得触发任何业务写入。

沿用仓库惯例：service 层走 ``text()`` 直查（零 ORM 耦合 + 失败安全），
ORM 模型只服务 Schema drift 校验与 autogenerate。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.ops_health.episodes import EpisodeState, EpisodeTransition
from app.services.ops_health.outcome import ProbeOutcome

_INSERT_SAMPLE_SQL = """
INSERT INTO service_health_probe_sample
    (probe_key, status, latency_ms, value, detail, checked_at)
VALUES (:probeKey, :status, :latencyMs, :value, :detail, :checkedAt)
"""

_LAST_SUCCESS_SQL = """
SELECT probe_key, max(checked_at) AS last_success_at
FROM service_health_probe_sample
WHERE status = 'normal'
GROUP BY probe_key
"""

_LATEST_SAMPLE_SQL = """
SELECT DISTINCT ON (probe_key)
       probe_key, status, latency_ms, value, detail, checked_at
FROM service_health_probe_sample
ORDER BY probe_key, checked_at DESC
"""

_LATEST_EPISODE_SQL = """
SELECT DISTINCT ON (probe_key)
       probe_key, episode_no, is_open, opened_at, closed_at, last_sample_at,
       last_status, last_detail, alert_count, recovery_count,
       external_delivery_count, alert_notified_at, recovery_notified_at
FROM service_health_alert_episode
ORDER BY probe_key, episode_no DESC
"""

_ALL_EPISODES_SQL = """
SELECT probe_key, episode_no, is_open, opened_at, closed_at, last_sample_at,
       last_status, last_detail, alert_count, recovery_count,
       external_delivery_count, alert_notified_at, recovery_notified_at
FROM service_health_alert_episode
ORDER BY opened_at DESC, id DESC
"""

_INSERT_EPISODE_SQL = """
INSERT INTO service_health_alert_episode
    (probe_key, episode_no, is_open, opened_at, closed_at, last_sample_at,
     last_status, last_detail, alert_count, recovery_count,
     external_delivery_count, alert_notified_at, recovery_notified_at)
VALUES (:probeKey, :episodeNo, :isOpen, :openedAt, :closedAt, :lastSampleAt,
        :lastStatus, :lastDetail, :alertCount, :recoveryCount,
        :externalDeliveryCount, :alertNotifiedAt, :recoveryNotifiedAt)
ON CONFLICT (probe_key, episode_no) DO UPDATE SET
    is_open = EXCLUDED.is_open,
    closed_at = EXCLUDED.closed_at,
    last_sample_at = EXCLUDED.last_sample_at,
    last_status = EXCLUDED.last_status,
    last_detail = EXCLUDED.last_detail,
    alert_count = EXCLUDED.alert_count,
    recovery_count = EXCLUDED.recovery_count,
    external_delivery_count = EXCLUDED.external_delivery_count,
    alert_notified_at = COALESCE(EXCLUDED.alert_notified_at, service_health_alert_episode.alert_notified_at),
    recovery_notified_at = COALESCE(EXCLUDED.recovery_notified_at, service_health_alert_episode.recovery_notified_at)
"""

_UPDATE_EPISODE_SQL = """
UPDATE service_health_alert_episode
SET is_open = :isOpen,
    closed_at = :closedAt,
    last_sample_at = :lastSampleAt,
    last_status = :lastStatus,
    last_detail = :lastDetail,
    alert_count = :alertCount,
    recovery_count = :recoveryCount,
    external_delivery_count = :externalDeliveryCount,
    alert_notified_at = COALESCE(:alertNotifiedAt, alert_notified_at),
    recovery_notified_at = COALESCE(:recoveryNotifiedAt, recovery_notified_at)
WHERE probe_key = :probeKey AND episode_no = :episodeNo
"""


async def insertSample(
    session: AsyncSession,
    *,
    probeKey: str,
    outcome: ProbeOutcome,
    checkedAt: datetime,
) -> None:
    """追加一条探针采样。"""
    await session.execute(
        text(_INSERT_SAMPLE_SQL),
        {
            "probeKey": probeKey,
            "status": outcome.status,
            "latencyMs": outcome.latencyMs,
            "value": outcome.value,
            "detail": outcome.detail,
            "checkedAt": checkedAt,
        },
    )


async def lastSuccessTimes(session: AsyncSession) -> dict[str, datetime]:
    """每个探针**最近一次正常**的时间。"""
    result = await session.execute(text(_LAST_SUCCESS_SQL))
    return {row.probe_key: row.last_success_at for row in result.all()}


async def latestSamples(session: AsyncSession) -> dict[str, dict]:
    """每个探针最近一条采样（快照模式用）。"""
    result = await session.execute(text(_LATEST_SAMPLE_SQL))
    return {
        row.probe_key: {
            "status": row.status,
            "latencyMs": row.latency_ms,
            "value": row.value,
            "detail": row.detail,
            "checkedAt": row.checked_at,
        }
        for row in result.all()
    }


async def latestEpisodeStates(session: AsyncSession) -> dict[str, EpisodeState]:
    """每个探针最近一个周期状态。"""
    result = await session.execute(text(_LATEST_EPISODE_SQL))
    return {row.probe_key: _rowToState(row) for row in result.all()}


async def allEpisodes(session: AsyncSession) -> list[dict]:
    """全部告警周期（按开启时间倒序）。"""
    result = await session.execute(text(_ALL_EPISODES_SQL))
    return [
        {
            "probeKey": row.probe_key,
            "episodeNo": row.episode_no,
            "isOpen": row.is_open,
            "openedAt": row.opened_at,
            "closedAt": row.closed_at,
            "lastSampleAt": row.last_sample_at,
            "lastStatus": row.last_status,
            "lastDetail": row.last_detail,
            "alertCount": row.alert_count,
            "recoveryCount": row.recovery_count,
            "externalDeliveryCount": row.external_delivery_count,
            "alertNotifiedAt": row.alert_notified_at,
            "recoveryNotifiedAt": row.recovery_notified_at,
        }
        for row in result.all()
    ]


async def persistEpisode(
    session: AsyncSession,
    transition: EpisodeTransition,
    *,
    alertNotifiedAt: datetime | None,
    recoveryNotifiedAt: datetime | None,
) -> None:
    """写入周期状态（新建或更新）。"""
    state = transition.state
    if state.episodeNo <= 0:
        return
    params = {
        "probeKey": state.probeKey,
        "episodeNo": state.episodeNo,
        "isOpen": state.isOpen,
        "openedAt": state.openedAt,
        "closedAt": state.closedAt,
        "lastSampleAt": state.lastSampleAt,
        "lastStatus": state.lastStatus,
        "lastDetail": state.lastDetail,
        "alertCount": state.alertCount,
        "recoveryCount": state.recoveryCount,
        "externalDeliveryCount": state.externalDeliveryCount,
        "alertNotifiedAt": alertNotifiedAt,
        "recoveryNotifiedAt": recoveryNotifiedAt,
    }
    if transition.event == "opened":
        # ⚠️ 用 upsert（ON CONFLICT DO UPDATE）而不是纯 INSERT：两个 admin 同时
        # 刷新会算出同一个 episode_no ⇒ 纯 INSERT 会撞唯一约束让整次采集回滚
        # （连带采样一起丢）。upsert 让并发刷新退化为「后写覆盖」，不丢数据。
        await session.execute(text(_INSERT_EPISODE_SQL), params)
        return
    await session.execute(text(_UPDATE_EPISODE_SQL), params)


def _rowToState(row) -> EpisodeState:
    """DB 行 → 周期状态（不可变快照）。"""
    return EpisodeState(
        probeKey=row.probe_key,
        episodeNo=row.episode_no,
        isOpen=row.is_open,
        alertCount=row.alert_count,
        recoveryCount=row.recovery_count,
        externalDeliveryCount=row.external_delivery_count,
        openedAt=row.opened_at,
        closedAt=row.closed_at,
        lastSampleAt=row.last_sample_at,
        lastStatus=row.last_status,
        lastDetail=row.last_detail,
    )
