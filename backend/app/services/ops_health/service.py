"""OPS-02 服务健康监控的**编排**（采集 → 落样 → 周期推进 → 报告）。

两种模式：

``live``（:meth:`OpsHealthService.collect`）
    实时跑一遍探针，落采样、推进告警周期，返回报告。

``snapshot``（:meth:`OpsHealthService.snapshot`）
    只读最近采样，**不发起任何探测**。用于「页面刷新 / 历史探针过期」场景：
    采样超过该探针的 ``staleAfterSeconds`` ⇒ 状态判为 ``unknown``（陈旧），
    **不会**继续显示实时正常（验收 C06 / C09）。

⚠️ 本模块**只读业务数据**：不重领任务、不改租约、不触发备份/恢复。
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.ops_health import repository
from app.services.ops_health.catalog import PROBE_CATALOG, requiredKeys
from app.services.ops_health.episodes import EpisodeState, applyStatus
from app.services.ops_health.notifications import (
    EVENT_ALERT,
    EVENT_RECOVERY,
    approvedChannelNames,
    dispatch,
)
from app.services.ops_health.outcome import ProbeContext, ProbeOutcome
from app.services.ops_health.probes import disabledProbeKeys, runProbes
from app.services.ops_health.sanitize import summarize
from app.services.ops_health.vocabulary import (
    STATUS_UNKNOWN,
    degradedOptionalKeys,
    rollUpSiteStatus,
)

logger = logging.getLogger(__name__)

#: 报告模式。
MODE_LIVE = "live"
MODE_SNAPSHOT = "snapshot"


def _outcomeOf(outcomes: dict[str, ProbeOutcome], key: str) -> ProbeOutcome:
    """取探针结果；缺失 ⇒ ``unknown``（**不冒充正常**）。"""
    return outcomes.get(key) or ProbeOutcome(status=STATUS_UNKNOWN, detail="未采集到结果")


class OpsHealthService:
    """服务健康、容量与恢复监控。"""

    def __init__(self, sessionFactory: async_sessionmaker[AsyncSession]) -> None:
        self._sessionFactory = sessionFactory

    # ------------------------------------------------------------------
    # live
    # ------------------------------------------------------------------

    async def collect(self) -> dict:
        """实时采集一次并返回报告（同时落采样与告警周期）。"""
        now = datetime.now(UTC)
        ctx = ProbeContext(
            sessionFactory=self._sessionFactory,
            now=now,
            disabledProbes=disabledProbeKeys(),
        )
        outcomes = await runProbes(ctx)
        safeDetails = {
            key: (summarize(outcome.detail) if outcome.detail else None)
            for key, outcome in outcomes.items()
        }

        async with self._sessionFactory() as session:
            for probe in PROBE_CATALOG:
                await repository.insertSample(
                    session,
                    probeKey=probe.key,
                    outcome=ProbeOutcome(
                        status=outcomes[probe.key].status,
                        latencyMs=outcomes[probe.key].latencyMs,
                        value=outcomes[probe.key].value,
                        detail=safeDetails[probe.key],
                    ),
                    checkedAt=now,
                )
            previousStates = await repository.latestEpisodeStates(session)
            for probe in PROBE_CATALOG:
                await self._advanceEpisode(
                    session,
                    probeKey=probe.key,
                    outcome=outcomes[probe.key],
                    detail=safeDetails[probe.key],
                    previous=previousStates.get(probe.key),
                    now=now,
                )
            lastSuccess = await repository.lastSuccessTimes(session)
            episodes = await repository.allEpisodes(session)
            await session.commit()

        return self._buildReport(
            mode=MODE_LIVE,
            generatedAt=now,
            outcomes=outcomes,
            safeDetails=safeDetails,
            lastSuccess=lastSuccess,
            episodes=episodes,
            sampleAges={key: 0 for key in outcomes},
            staleKeys=frozenset(),
        )

    async def _advanceEpisode(
        self,
        session: AsyncSession,
        *,
        probeKey: str,
        outcome: ProbeOutcome,
        detail: str | None,
        previous: EpisodeState | None,
        now: datetime,
    ) -> None:
        """推进一个探针的故障周期（含告警/恢复通知）。"""
        transition = applyStatus(
            previous,
            probeKey=probeKey,
            status=outcome.status,
            detail=detail,
            now=now,
        )
        alertAt = now if transition.shouldNotifyAlert else None
        recoveryAt = now if transition.shouldNotifyRecovery else None
        if transition.shouldNotifyAlert or transition.shouldNotifyRecovery:
            event = EVENT_ALERT if transition.shouldNotifyAlert else EVENT_RECOVERY
            outcomeNotification = dispatch(
                event=event,
                probeKey=probeKey,
                status=outcome.status,
                detail=detail,
                threshold=None,
            )
            # ⚠️ 未获准外发 ⇒ deliveredChannels 恒空、externalDeliveryCount 恒 0。
            logger.info(
                "ops-health notification %s probe=%s channels=%s",
                event,
                probeKey,
                outcomeNotification.deliveredChannels,
            )
        await repository.persistEpisode(
            session,
            transition,
            alertNotifiedAt=alertAt,
            recoveryNotifiedAt=recoveryAt,
        )

    # ------------------------------------------------------------------
    # snapshot
    # ------------------------------------------------------------------

    async def snapshot(self) -> dict:
        """只读最近采样，返回报告（不发起探测）。"""
        now = datetime.now(UTC)
        async with self._sessionFactory() as session:
            latest = await repository.latestSamples(session)
            lastSuccess = await repository.lastSuccessTimes(session)
            episodes = await repository.allEpisodes(session)

        outcomes: dict[str, ProbeOutcome] = {}
        safeDetails: dict[str, str | None] = {}
        sampleAges: dict[str, int] = {}
        staleKeys: set[str] = set()
        for probe in PROBE_CATALOG:
            row = latest.get(probe.key)
            if row is None:
                outcomes[probe.key] = ProbeOutcome(
                    status=STATUS_UNKNOWN, detail="从未采样"
                )
                safeDetails[probe.key] = "从未采样"
                sampleAges[probe.key] = None
                continue
            checkedAt = row["checkedAt"]
            age = max(0, int((now - checkedAt).total_seconds()))
            sampleAges[probe.key] = age
            detail = row["detail"]
            if age > probe.staleAfterSeconds:
                staleKeys.add(probe.key)
                # ⚠️ 过期时详情必须明说「已过期」——不能沿用上一次的 detail
                # （否则响应里同时出现 unknown/陈旧 与旧文本「正常」⇒ 误导）。
                staleDetail = "采样已过期（无法判定，不显示正常）"
                safeDetails[probe.key] = staleDetail
                outcomes[probe.key] = ProbeOutcome(
                    status=STATUS_UNKNOWN,
                    latencyMs=row["latencyMs"],
                    value=row["value"],
                    detail=staleDetail,
                )
                continue
            safeDetails[probe.key] = detail
            outcomes[probe.key] = ProbeOutcome(
                status=row["status"],
                latencyMs=row["latencyMs"],
                value=row["value"],
                detail=detail,
            )

        return self._buildReport(
            mode=MODE_SNAPSHOT,
            generatedAt=now,
            outcomes=outcomes,
            safeDetails=safeDetails,
            lastSuccess=lastSuccess,
            episodes=episodes,
            sampleAges=sampleAges,
            staleKeys=frozenset(staleKeys),
        )

    # ------------------------------------------------------------------
    # 组装
    # ------------------------------------------------------------------

    def _buildReport(
        self,
        *,
        mode: str,
        generatedAt: datetime,
        outcomes: dict[str, ProbeOutcome],
        safeDetails: dict[str, str | None],
        lastSuccess: dict[str, datetime],
        episodes: list[dict],
        sampleAges: dict[str, int | None],
        staleKeys: frozenset[str],
    ) -> dict:
        """把探针结果 + 周期 + 通知闸门组装成报告。"""
        required = requiredKeys()
        statusPairs = [
            (probe.key, _outcomeOf(outcomes, probe.key).status) for probe in PROBE_CATALOG
        ]
        siteStatus = rollUpSiteStatus(statuses=statusPairs, required=required)
        degraded = degradedOptionalKeys(statuses=statusPairs, required=required)

        probes = []
        for probe in PROBE_CATALOG:
            outcome = _outcomeOf(outcomes, probe.key)
            lastSuccessAt = lastSuccess.get(probe.key)
            probes.append(
                {
                    "key": probe.key,
                    "group": probe.group,
                    "required": probe.required,
                    "status": outcome.status,
                    "latency_ms": outcome.latencyMs,
                    "value": outcome.value,
                    "detail": safeDetails.get(probe.key),
                    "last_success_at": lastSuccessAt,
                    "sample_age_seconds": sampleAges.get(probe.key),
                    "is_stale": probe.key in staleKeys,
                    "threshold": probe.threshold,
                    "threshold_unit": probe.thresholdUnit,
                    "threshold_source": probe.thresholdSource,
                    "remediation": probe.remediation,
                    "owner": probe.owner,
                    "description": probe.description,
                }
            )

        externalDeliveryCount = sum(
            int(episode.get("externalDeliveryCount") or 0) for episode in episodes
        )
        return {
            "generated_at": generatedAt,
            "mode": mode,
            "site_status": siteStatus,
            "degraded_optional": degraded,
            "probes": probes,
            "episodes": episodes,
            "notification": {
                "approved_channels": list(approvedChannelNames()),
                "external_delivery_count": externalDeliveryCount,
            },
        }
