"""首页常用智能体卡（批 6 T6）—— 到货跟踪，数据范围按催货单归属。

⚠️ **为什么范围只能挂在催货单上**：现有采购查询（``loadDeliveryTrackingOverview``
→ THBI Oracle）**无行级权限**（SQL 里没有 actor / departments 维度）
⇒ 若直接给普通用户展示全量到货数据 = 越权。
⇒ 本服务用唯一带归属的业务数据（``procurement_chase_draft.created_by``）
推导供应商集合，作为 ``supplierKeys`` 传入既有查询路径：

```
当前用户 → SELECT DISTINCT supplier_code FROM procurement_chase_draft
               WHERE created_by = :userId
        → 作为 supplierKeys 传入 loadDeliveryTrackingOverview()
admin    → supplierKeys=() = 全量（scope = "ALL"）
无催货单（非 admin） → scope = "NONE"，**不查 Oracle**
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
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

import sqlalchemy as sa
from sqlalchemy import select

from app.domain.procurement_chase_models import ProcurementChaseDraft
from app.services.delivery_tracking_overview import loadDeliveryTrackingOverview

logger = logging.getLogger(__name__)

__all__ = [
    "SCOPE_ALL",
    "SCOPE_MY_CHASE_DRAFTS",
    "SCOPE_NONE",
    "collectDeliveryTrackingCard",
    "mapOverviewToCard",
    "resolveCardScope",
    "resolveMySupplierCodes",
]

#: 全量范围（admin）。
SCOPE_ALL = "ALL"
#: 我的催货单范围（普通用户且有催货单）。
SCOPE_MY_CHASE_DRAFTS = "MY_CHASE_DRAFTS"
#: 无范围（普通用户且没有催货单）⇒ **不查数据源**。
SCOPE_NONE = "NONE"

#: scope → 前端展示文案。
SCOPE_LABELS: dict[str, str] = {
    SCOPE_ALL: "全部数据",
    SCOPE_MY_CHASE_DRAFTS: "我的催货单范围",
    SCOPE_NONE: "暂无催货单",
}

#: 卡片类型标记。
CARD_TYPE_DELIVERY_TRACKING = "DELIVERY_TRACKING"
#: 卡片标题。
CARD_TITLE_DELIVERY_TRACKING = "到货跟踪"


def resolveCardScope(
    *,
    isAdmin: bool,
    supplierCodes: Sequence[str],
) -> dict[str, Any]:
    """范围解析（纯函数，可单测）。

    - admin ⇒ ``ALL``（不加供应商过滤）；
    - 有催货单 ⇒ ``MY_CHASE_DRAFTS``（按供应商过滤）；
    - 无催货单 ⇒ ``NONE``（不查数据源）。

    :returns: ``{"scope": str, "supplierKeys": tuple[str, ...]}``
    """
    if isAdmin:
        return {"scope": SCOPE_ALL, "supplierKeys": ()}
    codes = tuple(dict.fromkeys(code for code in supplierCodes if code))
    if not codes:
        return {"scope": SCOPE_NONE, "supplierKeys": ()}
    return {"scope": SCOPE_MY_CHASE_DRAFTS, "supplierKeys": codes}


async def resolveMySupplierCodes(
    session: sa.AsyncSession,
    *,
    userId: str,
) -> list[str]:
    """该用户催货单里的 ``supplier_code`` 去重列表。

    ⚠️ ``created_by`` 存的是**用户名**（与 ``CurrentUser.userId`` 同口径），
    不是 DB 主键。
    """
    rows = (
        await session.execute(
            select(ProcurementChaseDraft.supplier_code)
            .where(ProcurementChaseDraft.created_by == userId)
            .distinct()
        )
    ).all()
    return [row.supplier_code for row in rows if row.supplier_code]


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
    """
    rawSummary = overview.get("summary", {}) or {}
    card: dict[str, Any] = {
        "type": CARD_TYPE_DELIVERY_TRACKING,
        "title": CARD_TITLE_DELIVERY_TRACKING,
        "scope": scope,
        "scopeLabel": SCOPE_LABELS.get(scope, scope),
        "summary": [
            {
                "supplierCode": str(item.get("supplierCode") or ""),
                "supplierName": item.get("supplierName"),
                "arrivalRate": item.get("orderArrivalRate"),
                "overdueCount": int(item.get("notArrivedOrders", 0) or 0),
            }
            for item in (overview.get("bySupplier", []) or [])
        ],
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

    :param userId: 当前用户名（催货单归属口径）。
    :param isAdmin: 是否 admin（admin ⇒ 全量范围）。
    :param anchorDay: 企业月度结算周期锚点日（默认 24）。
    :param today: 窗口基准日（默认今天；测试可注入）。
    """
    supplierCodes = (
        [] if isAdmin else await resolveMySupplierCodes(session, userId=userId)
    )
    scopeInfo = resolveCardScope(isAdmin=isAdmin, supplierCodes=supplierCodes)
    scope = str(scopeInfo["scope"])
    asOf = (today or date.today()).isoformat()
    if scope == SCOPE_NONE:
        # 无催货单 ⇒ **不查数据源**（不打 Oracle / THBI）。
        return mapOverviewToCard({}, scope=scope, asOf=asOf)
    try:
        overview = await loadDeliveryTrackingOverview(
            session,
            anchorDay=anchorDay,
            periodIndex=0,
            supplierKeys=tuple(scopeInfo["supplierKeys"]),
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
    _warnOnSupplierKeyMismatch(
        overview,
        scope=scope,
        supplierKeys=tuple(scopeInfo["supplierKeys"]),
        userId=userId,
    )
    return mapOverviewToCard(overview, scope=scope, asOf=asOf)


def _warnOnSupplierKeyMismatch(
    overview: Mapping[str, Any],
    *,
    scope: str,
    supplierKeys: tuple[str, ...],
    userId: str,
) -> None:
    """催货单供应商码与到货跟踪的 ``SUPPLIER_CODE`` 疑失配 ⇒ 记 warning（只加日志）。

    当 ``scope == MY_CHASE_DRAFTS``（确实传了供应商过滤）却查回 ``totalOrders == 0``
    且 ``bySupplier`` 为空时，多半是 ``procurement_chase_draft.supplier_code`` 与
    到货跟踪数据源的 ``SUPPLIER_CODE`` 编码体系不一致（非「该用户真的没有到货单」）。
    不改变卡片返回值，只为排障留下可检索的线索。
    """
    if scope != SCOPE_MY_CHASE_DRAFTS or not supplierKeys:
        return
    summary = overview.get("summary", {}) or {}
    totalOrders = int(summary.get("totalOrders", 0) or 0)
    bySupplier = overview.get("bySupplier", []) or []
    if totalOrders == 0 and not bySupplier:
        logger.warning(
            "催货单供应商码与到货跟踪 SUPPLIER_CODE 可能失配（用户=%s，供应商码=%s）",
            userId,
            supplierKeys,
        )
