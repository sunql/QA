"""首页常用智能体卡（批 6 T6；2026-12-08 改为按采购员归属）。

⚠️ **范围口径（用户裁决 2026-12-08）**：按订单数据的采购员归属列
``DWD_PURCHASE_ORDER_DTL.BUYER_CODE``（采购员工号）过滤 —— 不再依赖催货单
``created_by``（催货单仅 admin 可建 ⇒ 生产上普通用户恒 ``NONE``，不可达）。
身份映射方案 A：``users.username`` 即员工号，直接匹配，无映射表。

```
admin    → 不过滤（scope = "ALL"）—— 近全部数据
非 admin → buyerCodes = (user.userId,)（CURRENT username = 员工号）
           传入 loadDeliveryTrackingOverview()（scope = "MY_ORDERS"）
username 为空（理论不可达） → scope = "NONE"，**不查 Oracle**
```

**降级**：数据源不可用 ⇒ 该卡返回 ``error`` 文案，其余首页块不受影响
（设计稿 §5「copilot-cards 失败 → 仅该卡降级」）。

⚠️ **口径映射**（既有返回结构见 ``app/services/delivery_tracking_overview.py``）::

    {"window": {...}, "summary": {...}, "bySupplier": [...]}
      summary      : orderArrivalRate / notArrivedOrders / totalOrders / totalLines / …
      bySupplier[] : supplierCode / supplierName / orderArrivalRate / notArrivedOrders / …

    ⇒ 本卡：arrivalRate ← orderArrivalRate；overdueCount ← notArrivedOrders
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import date
from typing import Any

import sqlalchemy as sa

from app.services.delivery_tracking_overview import loadDeliveryTrackingOverview

logger = logging.getLogger(__name__)

__all__ = [
    "SCOPE_ALL",
    "SCOPE_MY_ORDERS",
    "SCOPE_NONE",
    "collectDeliveryTrackingCard",
    "mapOverviewToCard",
    "resolveCardScope",
]

#: 全量范围（admin）。
SCOPE_ALL = "ALL"
#: 我的采购订单范围（非 admin，按员工号 = username 过滤）。
SCOPE_MY_ORDERS = "MY_ORDERS"
#: 无范围（非 admin 且 username 为空，理论不可达）⇒ **不查数据源**。
SCOPE_NONE = "NONE"

#: scope → 前端展示文案。
SCOPE_LABELS: dict[str, str] = {
    SCOPE_ALL: "全部数据",
    SCOPE_MY_ORDERS: "我的采购订单范围",
    SCOPE_NONE: "暂无采购订单数据",
}

#: 卡片类型标记。
CARD_TYPE_DELIVERY_TRACKING = "DELIVERY_TRACKING"
#: 卡片标题。
CARD_TITLE_DELIVERY_TRACKING = "到货跟踪"


def resolveCardScope(
    *,
    isAdmin: bool,
    username: str,
) -> dict[str, Any]:
    """范围解析（纯函数，可单测）。

    - admin ⇒ ``ALL``（不加采购员过滤）；
    - 非 admin 且 username 非空 ⇒ ``MY_ORDERS``（按员工号过滤）；
    - 非 admin 且 username 为空 ⇒ ``NONE``（不查数据源，理论兜底）。

    :returns: ``{"scope": str, "buyerCodes": tuple[str, ...]}``
    """
    if isAdmin:
        return {"scope": SCOPE_ALL, "buyerCodes": ()}
    employeeNo = str(username or "").strip()
    if not employeeNo:
        return {"scope": SCOPE_NONE, "buyerCodes": ()}
    return {"scope": SCOPE_MY_ORDERS, "buyerCodes": (employeeNo,)}


def mapOverviewToCard(
    overview: Mapping[str, Any],
    *,
    scope: str,
    asOf: str,
) -> dict[str, Any]:
    """既有到货跟踪返回结构 → 卡片载荷（纯函数，可单测）。

    字段映射（逐字段）：
    ``summary.orderArrivalRate`` → ``total.arrivalRate``；
    ``summary.notArrivedOrders`` → ``total.overdueCount``；
    ``bySupplier[].supplierCode/supplierName/orderArrivalRate/notArrivedOrders``
    → ``summary[].supplierCode/supplierName/arrivalRate/overdueCount``。

    ⚠️ **合计口径（2026-12-08 简化）**：``summary`` 与 ``bySupplier`` 两条 SQL
    现在**同过滤**（``buyerCodes`` 一并传入）⇒ ``summary`` 本身就是展示范围
    内的全量口径，``total`` 直接取 ``summary`` 即可，无需再用 ``bySupplier``
    聚合绕路（批 6 终审 IMPORTANT-3 的老问题已由 SQL 层根治）。
    """
    rawSummary = overview.get("summary", {}) or {}
    supplierSummaries = [
        {
            "supplierCode": str(item.get("supplierCode") or ""),
            "supplierName": item.get("supplierName"),
            "arrivalRate": item.get("orderArrivalRate"),
            "overdueCount": int(item.get("notArrivedOrders", 0) or 0),
        }
        for item in (overview.get("bySupplier", []) or [])
    ]
    card: dict[str, Any] = {
        "type": CARD_TYPE_DELIVERY_TRACKING,
        "title": CARD_TITLE_DELIVERY_TRACKING,
        "scope": scope,
        "scopeLabel": SCOPE_LABELS.get(scope, scope),
        "summary": supplierSummaries,
        "total": {
            "overdueCount": int(rawSummary.get("notArrivedOrders", 0) or 0),
            "arrivalRate": rawSummary.get("orderArrivalRate"),
        },
        "asOf": asOf,
        "error": None,
    }
    return card


async def collectDeliveryTrackingCard(
    session: sa.AsyncSession,
    *,
    userId: str,
    isAdmin: bool,
    anchorDay: int = 24,
    today: date | None = None,
) -> dict[str, Any]:
    """到货跟踪卡（scope 决定是否查数据源）。

    :param userId: 当前用户名 —— 方案 A 下即采购员工号（``BUYER_CODE``）。
    :param isAdmin: 是否 admin（admin ⇒ 全量范围）。
    :param anchorDay: 企业月度结算周期锚点日（默认 24）。
    :param today: 窗口基准日（默认今天；测试可注入）。
    """
    scopeInfo = resolveCardScope(isAdmin=isAdmin, username=userId)
    scope = str(scopeInfo["scope"])
    asOf = (today or date.today()).isoformat()
    if scope == SCOPE_NONE:
        # username 为空（理论不可达）⇒ **不查数据源**（不打 Oracle / THBI）。
        return mapOverviewToCard({}, scope=scope, asOf=asOf)
    try:
        overview = await loadDeliveryTrackingOverview(
            session,
            anchorDay=anchorDay,
            periodIndex=0,
            buyerCodes=tuple(scopeInfo["buyerCodes"]),
            today=today,
        )
    except Exception as exc:  # noqa: BLE001 —— 智能体卡失败只降级该卡，不阻塞首页
        logger.warning(
            "首页到货跟踪卡取数失败，降级为「数据源不可用」（用户=%s）",
            userId,
            exc_info=True,
        )
        card = mapOverviewToCard({}, scope=scope, asOf=asOf)
        card["error"] = f"数据源不可用：{str(exc)[:200]}"
        return card
    card = mapOverviewToCard(overview, scope=scope, asOf=asOf)
    _warnOnBuyerCodeMismatch(
        overview,
        scope=scope,
        buyerCodes=tuple(scopeInfo["buyerCodes"]),
        userId=userId,
    )
    return card


def _warnOnBuyerCodeMismatch(
    overview: Mapping[str, Any],
    *,
    scope: str,
    buyerCodes: tuple[str, ...],
    userId: str,
) -> None:
    """员工号与订单 ``BUYER_CODE`` 疑失配 ⇒ 记 warning（只加日志）。

    判定用**已过滤的** ``summary.totalOrders == 0``：summary 与 bySupplier 同
    过滤后仍 0 单，说明该员工号在窗口内没有任何采购订单，值得排障（可能
    员工号大小写 / 编码口径不一致）。不改变卡片返回值，只为排障留线索。
    """
    if scope != SCOPE_MY_ORDERS or not buyerCodes:
        return
    summary = overview.get("summary", {}) or {}
    totalOrders = int(summary.get("totalOrders", 0) or 0)
    if totalOrders == 0:
        logger.warning(
            "采购员工号与订单 BUYER_CODE 可能失配（用户=%s，采购员=%s）",
            userId,
            buyerCodes,
        )
