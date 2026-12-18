"""Feature Rule 注册表跨进程失效监听（FIX-02 · B04.03 / V3）。

## 机制（复用 permission_cache_monitor 的既有通知基础模式）

1. **PG LISTEN**（独立 asyncpg 连接，不占 SQLAlchemy 连接池）订阅
   ``feature_rule_registry`` 频道；
2. 写端（feature_rules API）在**写事务内** ``pg_notify``（提交才广播，
   回滚不广播 —— B04.02/C04）；
3. 收到通知 ⇒ **整快照原子重载**（``registry.warmUp``：先读全量、锁内整体
   替换 —— V3 允许的第二种策略「构建完整新快照再原子替换」）；
4. ``start()`` 先订阅、再做一次初始整快照同步：订阅前发生的变更由初始
   重载补齐（通知延迟恢复）；
5. 重载失败：warmUp 内部保留旧快照 + 标记降级（``isReady()=False``），
   消费方返回「不可评估」并告警 —— 过期快照不得当作正常空命中。

监听连接断开不影响本进程既有快照；下一次通知到达前由写端 API 的
``reloadOne``（同进程）保证本进程一致，跨副本由各副本自身的 monitor 兜底。
"""
from __future__ import annotations

import asyncio
import contextlib
import logging

from app.config import getSettings
from app.infrastructure.database import getSessionFactory
from app.services.feature_rule_registry import NOTIFY_CHANNEL, feature_rule_registry

logger = logging.getLogger(__name__)


def _asyncpgDsn() -> str:
    """``postgresql+asyncpg://`` → ``postgresql://``（asyncpg 原生 DSN）。"""
    return getSettings().databaseUrl.replace("+asyncpg", "")


class FeatureRuleCacheMonitor:
    """feature_rule 注册表 LISTEN + 整快照重载。单例由 ``getFeatureRuleCacheMonitor`` 持有。"""

    def __init__(self) -> None:
        self._conn = None
        self._reloadTask: asyncio.Task | None = None

    def isListening(self) -> bool:
        return self._conn is not None and not self._conn.is_closed()

    async def start(self) -> None:
        """建 LISTEN 连接并做一次初始整快照同步（幂等：已在线则跳过）。"""
        import asyncpg

        if self._conn is not None and not self._conn.is_closed():
            return
        self._conn = await asyncpg.connect(_asyncpgDsn())
        await self._conn.add_listener(NOTIFY_CHANNEL, self._onNotify)
        logger.info("event=FEATURE_RULE_REGISTRY_LISTEN channel=%s", NOTIFY_CHANNEL)
        # 先订阅、再同步：订阅前发生的变更由初始整快照补齐（通知延迟恢复）。
        await self.reloadNow()

    async def stop(self) -> None:
        conn, self._conn = self._conn, None
        if self._reloadTask is not None:
            self._reloadTask.cancel()
            try:
                await self._reloadTask
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 - 停止阶段不抛
                logger.warning("feature_rule 注册表重载任务停止异常", exc_info=True)
            self._reloadTask = None
        if conn is None:
            return
        with contextlib.suppress(Exception):
            await conn.remove_listener(NOTIFY_CHANNEL, self._onNotify)
        with contextlib.suppress(Exception):
            await conn.close()

    async def reloadNow(self) -> None:
        """整快照原子重载（通知回调 / 初始同步 / 运维触发 / 测试推进共用）。"""
        factory = getSessionFactory()
        async with factory() as session:
            await feature_rule_registry.warmUp(session)

    def _onNotify(self, _conn, _pid, _channel, payload: str) -> None:
        """LISTEN 回调（同步）：调度整快照重载任务。"""
        logger.info("event=FEATURE_RULE_REGISTRY_NOTIFY payload=%s", payload)
        if self._reloadTask is not None and not self._reloadTask.done():
            return  # 已有在途重载：整快照语义下合并即可
        self._reloadTask = asyncio.create_task(self._reloadSafely())

    async def _reloadSafely(self) -> None:
        try:
            await self.reloadNow()
        except Exception:  # noqa: BLE001 - 重载失败已由 warmUp 标记降级 + 告警
            logger.exception("feature_rule 注册表监听重载失败（旧快照保留，已降级）")


_monitor: FeatureRuleCacheMonitor | None = None


def getFeatureRuleCacheMonitor() -> FeatureRuleCacheMonitor:
    """进程级单例（lifespan start/stop 与测试共用）。"""
    global _monitor
    if _monitor is None:
        _monitor = FeatureRuleCacheMonitor()
    return _monitor
