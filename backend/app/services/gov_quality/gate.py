"""GOV-01 · **扫描闸门**（暂停新增扫描的机制）。

为什么需要这个开关
------------------
任务书 C08 / T08 要求「**暂停新增扫描，保留历史与原报告，不批量改业务数据**」
⇒ 必须有一个**能停掉新扫描、又不动既有台账**的开关。

⚠️ **只闸「新增扫描」，不闸读**
------------------------------
``POST /scan`` 关闭 ⇒ 404；``GET /issues`` / ``/summary`` / ``/trend`` /
``/rules`` **照常** ⇒ 问题台账、历史批次、原报告**一律保留**（C08 的另一半）。

⚠️ **每次读当前设置**
--------------------
``getSettings()`` 带 ``@lru_cache`` ⇒ 改 env 后必须 ``cache_clear()``；
本函数**每次调用都重新读**，不在 import 期固化 ⇒ 热切换生效。

⚠️ **默认关**
------------
``ENABLE_GOV_QUALITY_SCAN`` 默认 **false** ⇒ 未签署前全量扫描不对外开。
"""

from __future__ import annotations

from app.config import getSettings


def scanEnabled() -> bool:
    """质量联查「发起新扫描」是否开放（**每次读当前设置**）。"""
    return bool(getSettings().enableGovQualityScan)


__all__ = ["scanEnabled"]
