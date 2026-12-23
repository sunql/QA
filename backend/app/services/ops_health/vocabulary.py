"""服务健康**五态**词汇表（OPS-02）——状态语义的唯一来源。

五态（与既有 ``/api/v1/system/status`` 的三态 ``up|down|not_configured`` 并存，
旧端点语义**不改**，本包是新端点的词汇表）：

============  ==========================================================
状态          含义
============  ==========================================================
``normal``    正常：探针在时限内成功，且样本未过期。
``abnormal``  异常：探针失败 / 超时 / 指标越阈。
``unknown``   未知：**无法判定**（未采样、样本过期、依赖不可用导致判不出）。
``not_configured`` 未配置：部署未配置该组件（如 MinIO 未配 endpoint）。
``disabled``  停用：可选组件被主动关闭。
============  ==========================================================

两条硬不变式（验收 C01 / C06 的判据）：

1. **未知永不折叠成正常** —— ``unknown`` 不参与「正常」判定，也**不会**在
   汇总里被当作 ``normal``。失联（探针中断、样本过期）⇒ 显示未知/陈旧。
2. **可选组件停用不误判全站故障** —— 只有 ``required`` 的探针参与全站汇总；
   可选探针（Neo4j、外部数据源、LLM、Embedding、备份、服务版本）即使异常
   也只进 ``degradedOptional``，不把全站判成故障。
"""

from __future__ import annotations

from collections.abc import Iterable

#: 正常：探针在时限内成功。
STATUS_NORMAL = "normal"

#: 异常：探针失败 / 超时 / 指标越阈。
STATUS_ABNORMAL = "abnormal"

#: 未知：无法判定（未采样 / 样本过期 / 依赖不可用）。
STATUS_UNKNOWN = "unknown"

#: 未配置：部署未配置该组件。
STATUS_NOT_CONFIGURED = "not_configured"

#: 停用：可选组件被主动关闭。
STATUS_DISABLED = "disabled"

#: 五个状态词（顺序固定，测试与文档共用）。
HEALTH_STATUSES: tuple[str, ...] = (
    STATUS_NORMAL,
    STATUS_ABNORMAL,
    STATUS_UNKNOWN,
    STATUS_NOT_CONFIGURED,
    STATUS_DISABLED,
)

#: 「不参与健康判定」的状态（未配置 / 停用 / 未知）。
NON_HEALTHY_STATUSES: frozenset[str] = frozenset(
    {STATUS_UNKNOWN, STATUS_NOT_CONFIGURED, STATUS_DISABLED}
)


def isNormal(status: str) -> bool:
    """是否正常态。"""
    return status == STATUS_NORMAL


def isAbnormal(status: str) -> bool:
    """是否异常态。"""
    return status == STATUS_ABNORMAL


def rollUpSiteStatus(*, statuses: Iterable[str], required: Iterable[str]) -> str:
    """汇总全站状态。

    只看 **required** 探针（键集合与 ``statuses`` 的键同名）。

    - 任一 required 探针 ``abnormal`` ⇒ ``abnormal``；
    - 否则任一 required 探针 ``unknown`` ⇒ ``unknown``（**不显示正常**）；
    - 否则任一 required 探针 ``normal`` ⇒ ``normal``；
    - required 全为未配置/停用 ⇒ ``not_configured``；
    - required 集合为空（调用方没给）⇒ ``unknown``（不猜）。
    """
    requiredSet = set(required)
    picked = [status for key, status in statuses if key in requiredSet]
    if not picked:
        return STATUS_UNKNOWN
    if any(status == STATUS_ABNORMAL for status in picked):
        return STATUS_ABNORMAL
    if any(status == STATUS_UNKNOWN for status in picked):
        return STATUS_UNKNOWN
    if any(status == STATUS_NORMAL for status in picked):
        return STATUS_NORMAL
    return STATUS_NOT_CONFIGURED


def degradedOptionalKeys(*, statuses: Iterable[str], required: Iterable[str]) -> list[str]:
    """列出「异常但不判全站故障」的可选探针键。

    可选组件异常**要看得见**（否则等于没监控），但**不得**因此把全站判成故障。
    """
    requiredSet = set(required)
    return sorted(
        key
        for key, status in statuses
        if key not in requiredSet and status == STATUS_ABNORMAL
    )
