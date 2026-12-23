"""故障周期（episode）与**告警去重 / 恢复通知**状态机（OPS-02）。

一个探针的一次连续异常 = **一个故障周期**；周期内重复异常**不再告警**
（去重）；周期结束（探针回到 ``normal``）发**一次**恢复通知。

三条口径：

1. **缺数据不当恢复** —— ``unknown`` / ``not_configured`` / ``disabled``
   **不关闭**周期：只有显式 ``normal`` 才算恢复（C09）。
2. **恢复通知不重复** —— 周期关闭时通知一次；此后若再次异常 ⇒ 开新周期
   （episode_no + 1）并再次告警一次。
3. **外发为零** —— 未获准外发 ⇒ ``externalDeliveryCount`` 恒为 0；
   本模块只负责计数，不负责投递（投递见 :mod:`.notifications`）。

纯函数，无 IO：便于单测覆盖「连续三次异常后恢复两次」。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from app.services.ops_health.vocabulary import (
    STATUS_ABNORMAL,
    STATUS_NORMAL,
)

#: 周期事件类型。
EVENT_OPENED = "opened"
EVENT_REPEATED = "repeated"
EVENT_DEGRADED = "degraded"
EVENT_RECOVERED = "recovered"
EVENT_NONE = "none"


@dataclass(frozen=True)
class EpisodeState:
    """一个探针的当前周期状态（不可变快照）。"""

    probeKey: str
    episodeNo: int
    isOpen: bool
    alertCount: int
    recoveryCount: int
    externalDeliveryCount: int
    openedAt: datetime | None
    closedAt: datetime | None
    lastSampleAt: datetime | None
    lastStatus: str | None
    lastDetail: str | None


@dataclass(frozen=True)
class EpisodeTransition:
    """一次状态转移的结果。"""

    state: EpisodeState
    event: str
    shouldNotifyAlert: bool
    shouldNotifyRecovery: bool


def _noEpisode(probeKey: str, *, now: datetime) -> EpisodeState:
    """空状态（该探针还没有任何周期）。"""
    return EpisodeState(
        probeKey=probeKey,
        episodeNo=0,
        isOpen=False,
        alertCount=0,
        recoveryCount=0,
        externalDeliveryCount=0,
        openedAt=None,
        closedAt=None,
        lastSampleAt=None,
        lastStatus=None,
        lastDetail=None,
    )


def applyStatus(
    previous: EpisodeState | None,
    *,
    probeKey: str,
    status: str,
    detail: str | None,
    now: datetime,
) -> EpisodeTransition:
    """把一次探针结果应用到周期状态上（纯函数）。

    返回转移结果：``shouldNotifyAlert`` 为真 ⇒ 该探针的这次异常需要
    （首次）告警；``shouldNotifyRecovery`` 为真 ⇒ 需要（首次）恢复通知。
    """
    prior = previous or _noEpisode(probeKey, now=now)

    if status == STATUS_ABNORMAL:
        return _applyAbnormal(prior, probeKey=probeKey, detail=detail, now=now)
    if status == STATUS_NORMAL:
        return _applyNormal(prior, probeKey=probeKey, detail=detail, now=now)
    # unknown / not_configured / disabled：周期保持打开，不告警也不恢复。
    return EpisodeTransition(
        state=replace(
            prior,
            lastSampleAt=now,
            lastStatus=status,
            lastDetail=detail,
        ),
        event=EVENT_DEGRADED,
        shouldNotifyAlert=False,
        shouldNotifyRecovery=False,
    )


def _applyAbnormal(
    prior: EpisodeState,
    *,
    probeKey: str,
    detail: str | None,
    now: datetime,
) -> EpisodeTransition:
    """异常样本：开新周期或记入既有周期（去重）。"""
    if prior.isOpen:
        return EpisodeTransition(
            state=replace(
                prior,
                alertCount=prior.alertCount,
                lastSampleAt=now,
                lastStatus=STATUS_ABNORMAL,
                lastDetail=detail,
            ),
            event=EVENT_REPEATED,
            shouldNotifyAlert=False,
            shouldNotifyRecovery=False,
        )
    episodeNo = prior.episodeNo + 1
    return EpisodeTransition(
        state=EpisodeState(
            probeKey=probeKey,
            episodeNo=episodeNo,
            isOpen=True,
            alertCount=1,
            recoveryCount=0,
            externalDeliveryCount=prior.externalDeliveryCount,
            openedAt=now,
            closedAt=None,
            lastSampleAt=now,
            lastStatus=STATUS_ABNORMAL,
            lastDetail=detail,
        ),
        event=EVENT_OPENED,
        shouldNotifyAlert=True,
        shouldNotifyRecovery=False,
    )


def _applyNormal(
    prior: EpisodeState,
    *,
    probeKey: str,
    detail: str | None,
    now: datetime,
) -> EpisodeTransition:
    """正常样本：关闭打开中的周期（只通知一次）。"""
    if not prior.isOpen:
        return EpisodeTransition(
            state=replace(
                prior,
                lastSampleAt=now,
                lastStatus=STATUS_NORMAL,
                lastDetail=detail,
            ),
            event=EVENT_NONE,
            shouldNotifyAlert=False,
            shouldNotifyRecovery=False,
        )
    return EpisodeTransition(
        state=replace(
            prior,
            isOpen=False,
            recoveryCount=prior.recoveryCount + 1,
            closedAt=now,
            lastSampleAt=now,
            lastStatus=STATUS_NORMAL,
            lastDetail=detail,
        ),
        event=EVENT_RECOVERED,
        shouldNotifyAlert=False,
        shouldNotifyRecovery=True,
    )
