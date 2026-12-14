"""权限版本监听器：跨进程缓存失效（P0-07 T03/T04/T08）。

## 机制

1. **PG LISTEN**（独立 asyncpg 连接，不占 SQLAlchemy 连接池）订阅
   ``permission_policy_version`` 频道；
2. 通知只携带单调版本号 ⇒ ``applyVersion`` 只接受**更大**的版本
   （旧序号 / 重复通知不覆盖新值，C04）；
3. **短周期权威核对**（默认 1s）兜住「通知丢失 / 监听断开」：直接读
   ``permission_policy_version``；读失败 ⇒ 立即标记不健康并清空本地缓存
   （不再信任未验证的缓存，T04），随后由敏感操作走权威读取（T08）。
4. 监听连接断开 ⇒ 立即不健康 + 清缓存；重连时**先订阅、再同步版本**，
   避免「订阅前发生的变更」丢失。

## 进程内状态

- ``_knownVersion``：最近一次确认的权威版本（None = 尚未同步）；
- ``_healthy``：是否可以信任 ``_knownVersion``（False ⇒ 调用方必须走权威读）；
- ``_listening``：LISTEN 连接是否在线。

本模块**不**做缓存存储；它只负责「什么时候通知缓存失效」。缓存实现
（``data_permission_service``）与业务结果缓存通过 ``registerCacheInvalidator``
注册清理回调。
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable

from app.config import getSettings
from app.infrastructure.database import getSessionFactory
from app.services.policy_version_service import NOTIFY_CHANNEL, readVersion

logger = logging.getLogger(__name__)

#: 默认权威核对周期（秒）。与「普通缓存 ≤ 5s」的 5 秒预算留足余量。
DEFAULT_POLL_INTERVAL_SECONDS: float = 1.0

_cacheInvalidators: list[Callable[[], None]] = []


def registerCacheInvalidator(invalidator: Callable[[], None]) -> None:
    """注册一个「版本变化时清缓存」的回调（幂等由调用方保证）。"""
    if invalidator not in _cacheInvalidators:
        _cacheInvalidators.append(invalidator)


def clearRegisteredCaches() -> None:
    """执行所有已注册清理回调；回调异常不阻断其它回调。"""
    for invalidator in list(_cacheInvalidators):
        try:
            invalidator()
        except Exception:  # noqa: BLE001 - 清理失败不能阻断失效传播
            logger.warning("权限缓存失效回调失败", exc_info=True)


def _asyncpgDsn() -> str:
    """``postgresql+asyncpg://`` → ``postgresql://``（asyncpg 原生 DSN）。"""
    return getSettings().databaseUrl.replace("+asyncpg", "")


class PermissionCacheMonitor:
    """权限版本 LISTEN + 周期核对。单例由 ``getPermissionCacheMonitor`` 持有。"""

    def __init__(
        self,
        *,
        pollIntervalSeconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
    ) -> None:
        self._pollInterval = max(0.05, float(pollIntervalSeconds))
        self._knownVersion: int | None = None
        self._healthy = False
        self._listening = False
        self._listenEnabled = True
        self._conn = None
        self._pollTask: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ 查询

    def currentVersion(self) -> int | None:
        """最近一次确认的权威版本；``None`` ⇒ 尚未同步。"""
        return self._knownVersion

    def isHealthy(self) -> bool:
        """``True`` ⇒ ``currentVersion()`` 可信（LISTEN 在线或周期核对成功）。"""
        return self._healthy and self._knownVersion is not None

    def isListening(self) -> bool:
        return self._listening and self._conn is not None and not self._conn.is_closed()

    def setPollInterval(self, seconds: float) -> None:
        """调整权威核对周期（测试 / 运维调参；必须在 ``start`` 前调用）。"""
        self._pollInterval = max(0.05, float(seconds))

    # ------------------------------------------------------------------ 生命周期

    async def start(self, *, listen: bool = True) -> None:
        """启动监听 + 周期核对。

        Args:
            listen: ``False`` ⇒ 不建 LISTEN 连接，只靠周期权威核对（用于
                「丢通知」场景的回归；生产默认 ``True``）。
        """
        async with self._lock:
            if self._pollTask is not None and not self._pollTask.done():
                return
            self._listenEnabled = listen
            if listen:
                # 先订阅、再读权威版本：订阅前发生的变更由随后的读取补齐。
                await self._subscribe()
            await self._syncAuthoritative()
            self._pollTask = asyncio.create_task(self._pollLoop())

    async def stop(self) -> None:
        """停止监听与轮询，并断开独立连接。"""
        async with self._lock:
            if self._pollTask is not None:
                self._pollTask.cancel()
                try:
                    await self._pollTask
                except asyncio.CancelledError:
                    pass
                except Exception:  # noqa: BLE001 - 停止阶段不抛
                    logger.warning("权限版本轮询任务停止异常", exc_info=True)
                self._pollTask = None
            await self._closeListener()
            self._healthy = False

    # ------------------------------------------------------------------ 对外操作

    def applyVersion(self, version: int) -> bool:
        """应用一个版本号；只接受**更大**的版本（C04：旧序号不回退）。

        Returns:
            ``True`` ⇒ 版本推进并已清理缓存；``False`` ⇒ 旧/重复通知被忽略。
        """
        try:
            candidate = int(version)
        except (TypeError, ValueError):
            return False
        if self._knownVersion is not None and candidate <= self._knownVersion:
            return False
        self._knownVersion = candidate
        clearRegisteredCaches()
        logger.info("event=PERMISSION_VERSION_APPLIED version=%s", candidate)
        return True

    async def sync(self) -> int | None:
        """立即读一次权威版本并应用（重连 / 测试用）。"""
        return await self._syncAuthoritative()

    async def pollOnce(self) -> int | None:
        """执行一次「权威核对」迭代（测试可手动推进，不必等周期）。"""
        return await self._pollIteration()

    async def dropListener(self) -> None:
        """断开 LISTEN 连接（模拟监听掉线；周期核对仍应兜住）。"""
        await self._closeListener()
        self._healthy = False
        clearRegisteredCaches()

    # ------------------------------------------------------------------ 内部

    async def _subscribe(self) -> None:
        import asyncpg

        try:
            self._conn = await asyncpg.connect(_asyncpgDsn())
            await self._conn.add_listener(NOTIFY_CHANNEL, self._onNotify)
            self._listening = True
            logger.info("event=PERMISSION_VERSION_LISTEN channel=%s", NOTIFY_CHANNEL)
        except Exception:  # noqa: BLE001 - 监听失败 ⇒ 降级为周期核对
            self._listening = False
            self._conn = None
            logger.warning("权限版本 LISTEN 建立失败，降级为周期核对", exc_info=True)

    async def _closeListener(self) -> None:
        conn, self._conn = self._conn, None
        self._listening = False
        if conn is None:
            return
        try:
            await conn.remove_listener(NOTIFY_CHANNEL, self._onNotify)
        except Exception:  # noqa: BLE001
            pass
        try:
            await conn.close()
        except Exception:  # noqa: BLE001
            pass

    async def _onNotify(self, _conn, _pid, _channel, payload: str) -> None:
        """LISTEN 回调：只解析版本号并做单调应用。"""
        try:
            data = json.loads(payload)
            version = int(data.get("version"))
        except (TypeError, ValueError, json.JSONDecodeError):
            logger.warning("忽略非法权限版本通知：%r", payload)
            return
        self.applyVersion(version)

    async def _syncAuthoritative(self) -> int | None:
        """从权威库读版本并应用；失败 ⇒ 不健康（不信任旧值）。"""
        try:
            async with getSessionFactory()() as session:
                version = await readVersion(session)
        except Exception:  # noqa: BLE001 - 权威库不可用 ⇒ 受控降级
            self._healthy = False
            clearRegisteredCaches()
            logger.warning("权限版本权威核对失败，缓存标记为不可信", exc_info=True)
            return None
        self._healthy = True
        self.applyVersion(version)
        return version

    async def _pollIteration(self) -> int | None:
        """单次核对；顺带检测监听掉线并尝试重连（先订阅、后同步）。"""
        if self._listenEnabled and not self.isListening():
            # 掉线：先标记不健康（调用方改走权威读），再尝试重连。
            self._healthy = False
            await self._subscribe()
        version = await self._syncAuthoritative()
        if self._listenEnabled and not self.isListening():
            self._healthy = False
        return version

    async def _pollLoop(self) -> None:
        while True:
            await asyncio.sleep(self._pollInterval)
            try:
                await self._pollIteration()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - 轮询自身不能死
                self._healthy = False
                logger.warning("权限版本轮询异常", exc_info=True)


_defaultMonitor: PermissionCacheMonitor | None = None


def getPermissionCacheMonitor() -> PermissionCacheMonitor:
    """返回进程内单例（应用 lifespan / 测试显式启动）。"""
    global _defaultMonitor
    if _defaultMonitor is None:
        _defaultMonitor = PermissionCacheMonitor()
        registerCacheInvalidator(_clearDataPermissionCache)
    return _defaultMonitor


def resetPermissionCacheMonitor() -> None:
    """测试用：丢弃单例（下一次 ``getPermissionCacheMonitor`` 重新创建）。"""
    global _defaultMonitor
    _defaultMonitor = None


def _clearDataPermissionCache() -> None:
    """默认失效回调：清空表级授权进程内缓存 + 已加载的业务结果缓存（延迟 import 避免环）。"""
    import sys

    from app.services.data_permission_service import getDataPermissionService

    getDataPermissionService().clearCache()
    pending = sys.modules.get("app.services.pending_delivery_query")
    if pending is not None and hasattr(pending, "clearPendingResultCache"):
        pending.clearPendingResultCache()
