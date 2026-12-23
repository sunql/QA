"""通知**外发闸门**（OPS-02）——「外发渠道仅在获准后启用」。

现实约束：**邮件 / 短信 / 钉钉在本环境没有凭据也没有授权** ⇒ 本包
**不实现任何外发通道**。外发渠道名单 :data:`EXTERNAL_CHANNEL_NAMES` 是空
元组 ⇒ :func:`dispatch` 的外发计数**结构上恒为 0**，不是「配置错了才为 0」。

保留的机制（获准后接上即可）：

- ``OPS_HEALTH_NOTIFICATION_CHANNELS`` 环境变量是**允许名单**；只有同时
  出现在名单里**且**在 :data:`EXTERNAL_CHANNEL_NAMES` 里实现的通道才会被
  投递。当前后者为空 ⇒ 名单写了也不生效（fail-closed）。
- 每次投递都写**内部审计**（episode 行上的计数与时间戳），审计**不是**
  外发；「未批准外发为零」指外发传输次数为零。

告警正文一律经 :func:`app.services.ops_health.sanitize.summarize` 脱敏：
不含密码、连接串、Bearer 令牌与业务敏感正文。
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from app.services.ops_health.sanitize import summarize

#: 允许名单的环境变量名。
CHANNELS_ENV_NAME = "OPS_HEALTH_NOTIFICATION_CHANNELS"

#: 已实现并获准的**外发**通道名。⚠️ 当前为空 —— 没有获准的外发通道。
#: 新增一个名字之前必须先拿到运维/业务签署（任务书：「外发渠道仅在获准后启用」）。
EXTERNAL_CHANNEL_NAMES: tuple[str, ...] = ()

#: 通知事件类型。
EVENT_ALERT = "alert"
EVENT_RECOVERY = "recovery"


@dataclass(frozen=True)
class NotificationOutcome:
    """一次通知尝试的结果（不可变）。"""

    event: str
    probeKey: str
    #: 允许名单里被点名的通道（当前恒空 —— 没有获准的外发通道）。
    approvedChannels: tuple[str, ...]
    #: 实际投递出去的通道（当前恒空）。
    deliveredChannels: tuple[str, ...]
    externalDeliveryCount: int
    payload: str


def approvedChannelNames() -> tuple[str, ...]:
    """返回**当前获准**的外发通道名。

    取环境变量允许名单 ∩ :data:`EXTERNAL_CHANNEL_NAMES`。后者为空 ⇒ 结果
    恒为空元组（fail-closed）。
    """
    raw = os.environ.get(CHANNELS_ENV_NAME, "")
    requested = tuple(part.strip() for part in raw.split(",") if part.strip())
    allowed = set(EXTERNAL_CHANNEL_NAMES)
    return tuple(name for name in requested if name in allowed)


def buildPayload(*, probeKey: str, status: str, detail: str | None, threshold: str | None) -> str:
    """构造告警正文（已脱敏、已截断）。

    只含：探针键、状态、阈值描述、脱敏后的详情。**不含**密码、连接串、
    Bearer 令牌与业务敏感正文。
    """
    parts = [f"probe={probeKey}", f"status={status}"]
    if threshold:
        parts.append(f"threshold={threshold}")
    if detail:
        parts.append(f"detail={summarize(detail)}")
    return " ".join(parts)


def dispatch(
    *,
    event: str,
    probeKey: str,
    status: str,
    detail: str | None,
    threshold: str | None,
) -> NotificationOutcome:
    """投递一次通知。

    当前**没有获准的外发通道** ⇒ ``deliveredChannels`` 恒为空、
    ``externalDeliveryCount`` 恒为 0。函数保留投递形状，获准后接上真实通道
    即可，无需改动调用方。
    """
    payload = buildPayload(
        probeKey=probeKey, status=status, detail=detail, threshold=threshold
    )
    # ⚠️ 获准名单 ∩ **已实现**的外发通道；后者（EXTERNAL_CHANNEL_NAMES）为空
    # ⇒ 实际投递恒为空 ⇒ 外发计数恒为 0（不是「配置错了才为 0」）。
    approved = approvedChannelNames()
    delivered: tuple[str, ...] = ()
    return NotificationOutcome(
        event=event,
        probeKey=probeKey,
        approvedChannels=approved,
        deliveredChannels=delivered,
        externalDeliveryCount=len(delivered),
        payload=payload,
    )
