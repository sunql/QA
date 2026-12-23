"""采购口径的**共享纯函数**（V1.5 B 线 · RULE-01 抽取）。

为什么抽出来
------------
「采购指标只保留一份权威口径」（RULE-01 验收）：净收货（含冲销）与未交量的算式
此前**只内联**在 ``ai_application_query._evaluateOverdue`` 里。RULE-01 的决策表
要给命中行解释「阈值 / 输入来源」，需要**同一份**净收货与未交量口径；若在
RULE-01 里再写一遍，就是第二套口径（= 禁止项）。

⇒ 本模块把两段算式抽成**纯函数**，**原口径与 RULE-01 共用同一实现**：

- :func:`netReceivedQty` —— 净收货（收货明细求和；明细里的负数即冲销）；
- :func:`openQtyOf` —— 未交量 = ``max(0, 订购量 − 净收货)``；
- :func:`closedStatusSet` / :func:`isClosedStatus` —— 关闭状态集合与判定。

⚠️ **本模块不新增口径**：所有函数逐字保留原算式与默认常量；
``ai_application_query`` 改为调用它们（行为等价，由既有回归测试守住）。

⚠️ **只读**：本模块不碰数据库、不发请求、不产生任何外部动作；只做数值与状态判定。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

#: 默认关闭状态（与 ``ai_application_query.DEFAULT_CLOSED_STATUSES`` 同源）。
DEFAULT_CLOSED_STATUSES: tuple[str, ...] = (
    "CLOSED",
    "CLOSE",
    "CANCELLED",
    "CANCELED",
    "已关闭",
)


def _toDecimal(value: Any) -> Decimal:
    """把入参统一成 :class:`~decimal.Decimal`（空值按 0）。"""
    if value is None:
        return Decimal(0)
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value or 0))


def orderQtyOf(payload: Mapping[str, Any]) -> Decimal:
    """订购量（缺字段按 0）。"""
    return _toDecimal(payload.get("orderQty"))


def netReceivedQty(payload: Mapping[str, Any]) -> Decimal:
    """净收货量。

    - 有 ``receipts`` 明细 ⇒ 明细 ``qty`` 求和（**负数即冲销**，直接计入）；
    - 无明细 ⇒ 取 ``netReceived`` 字段（已净额）。

    ⚠️ 这是**唯一**一份净收货实现（RULE-01 与采购口径共用）。
    """
    receipts = payload.get("receipts")
    if isinstance(receipts, list):
        total = Decimal(0)
        for item in receipts:
            qty = item.get("qty", 0) if isinstance(item, Mapping) else 0
            total += _toDecimal(qty)
        return total
    return _toDecimal(payload.get("netReceived"))


def openQtyOf(payload: Mapping[str, Any]) -> Decimal:
    """未交量 = ``max(0, 订购量 − 净收货)``（下限 0）。"""
    openQty = orderQtyOf(payload) - netReceivedQty(payload)
    return openQty if openQty > 0 else Decimal(0)


def closedStatusSet(config: Mapping[str, Any] | None = None) -> frozenset[str]:
    """关闭状态集合（大写、去空白）；配置缺省时用 :data:`DEFAULT_CLOSED_STATUSES`。

    ⚠️ **行为等价**：原口径是 ``{str(status).strip().upper() for status in (...)}``
    ⇒ **不丢弃空白项**（配置里写了空串就会进集合）。这里逐字保留该语义 ⇒
    「空状态行是否算关闭」在重构前后**结论一致**（不静默改变既有行为）。
    """
    raw: Iterable[Any] = (
        (config or {}).get("closedStatuses") or DEFAULT_CLOSED_STATUSES
    )
    return frozenset(str(status).strip().upper() for status in raw)


def isClosedStatus(
    status: Any, closedStatuses: frozenset[str] | Iterable[str]
) -> bool:
    """订单行是否属于「已关闭 / 已取消」（⇒ 排除，不参与逾期判定）。

    ⚠️ **行为等价**：原口径是 ``if orderStatus in closedStatuses``（``orderStatus``
    已 ``strip().upper()``）⇒ 这里是**纯集合成员判断**，不额外加「空值提前返回」
    ⇒ 重构前后「空状态 + 配置含空项」的边角结论一致。
    """
    normalized = str(status or "").strip().upper()
    if isinstance(closedStatuses, frozenset):
        return normalized in closedStatuses
    return normalized in {str(item).strip().upper() for item in closedStatuses}
