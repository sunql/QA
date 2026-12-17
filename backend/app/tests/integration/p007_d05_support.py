"""D05 · P0-07 专项测试的**共享支持**（屏障 / 撤权 / 夹具）。

拆出来是为了让两个用例文件都低于仓库的文件规模上限（≤800 行），并避免
「撤权夹具」在两个文件里各写一份。

- ``_Gate``：一次性屏障（D05.03 的核心工具）——把流程停在「交付前的最后一道
  复核」入口，窗口内提交撤权再放行；
- ``_revokeRole``：**独立连接**上走正式写路径撤权（提交 + 版本递增 + 缓存清理）；
- ``_awaitTableState``：轮询 B 进程直到观测到期望的允许 / 拒绝状态；
- ``_resetPermissionState``：每用例清缓存 / 停监听 / 清交付台账（autouse）。

仅测试辅助；不参与生产路径。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine
from typing import Any

import pytest

from app.domain.enums import GrantSubjectType
from app.infrastructure.database import getSessionFactory
from app.services.data_permission_grant_service import (
    commitGrantWrite,
    replaceSubjectTableGrants,
)
from app.services.data_permission_service import getDataPermissionService
from app.services.permission_cache_monitor import (
    getPermissionCacheMonitor,
    resetPermissionCacheMonitor,
)
from app.services.sensitive_access_gate import getSensitiveArtifactRegistry
from app.tests.integration.test_p0_07_acceptance import (
    _MAX_LATENCY_MS,
    Worker,
)

#: 本包统一使用的受控表名。
_TABLE = "BPSUPPLIER"

__all__ = [
    "_Gate",
    "_MAX_LATENCY_MS",
    "_TABLE",
    "_awaitTableState",
    "_resetPermissionState",
    "_revokeRole",
]


class _Gate:
    """一次性屏障：命中后把流程**停住**，直到 ``release()``。

    D05.03 的核心工具：把代码停在「交付前的最后一道复核」入口，窗口内提交
    撤权，再放行 ⇒ 观察后续交付是否被拒。
    """

    def __init__(self) -> None:
        self.reached = asyncio.Event()
        self._released = asyncio.Event()
        self._armed = False
        self._hit = False

    def arm(self) -> None:
        """布防：布防后的**第一次**调用会停在屏障上。"""
        self._armed = True
        self._hit = False

    def wrap(
        self, target: Callable[..., Coroutine[Any, Any, Any]]
    ) -> Callable[..., Coroutine[Any, Any, Any]]:
        """包装一个协程函数：布防后第一次调用时停在屏障上。"""

        async def _gated(*args: Any, **kwargs: Any) -> Any:
            if self._armed and not self._hit:
                self._hit = True
                self.reached.set()
                await self._released.wait()
            return await target(*args, **kwargs)

        return _gated

    def release(self) -> None:
        self._released.set()

    async def wait_released(self) -> None:
        """等待放行（供同步构建函数所在的异步包装使用）。"""
        await self._released.wait()

    async def wait_reached(self, timeoutSeconds: float = 30.0) -> None:
        """等待命中屏障；超时即失败（避免用例挂死）。"""
        try:
            await asyncio.wait_for(self.reached.wait(), timeoutSeconds)
        except TimeoutError as exc:
            raise AssertionError(
                f"屏障未被命中（{timeoutSeconds}s 内没有到达复核点）"
            ) from exc


@pytest.fixture(autouse=True)
async def _resetPermissionState() -> AsyncIterator[None]:
    """每用例清缓存、停监听、清交付台账（单例状态不串味）。"""
    resetPermissionCacheMonitor()
    getDataPermissionService().clearCache()
    getSensitiveArtifactRegistry().clear()
    yield
    monitor = getPermissionCacheMonitor()
    await monitor.stop()
    resetPermissionCacheMonitor()
    getDataPermissionService().clearCache()
    getSensitiveArtifactRegistry().clear()


async def _revokeRole(
    *,
    subjectId: int,
    datasourceId: int,
    actor: str = "d05-test",
) -> None:
    """**独立连接**上走正式写路径撤权（提交 + 版本递增 + 缓存清理）。

    必须用独立连接：被屏障停住的读仍占着原会话的事务。
    """
    async with getSessionFactory()() as session:
        await replaceSubjectTableGrants(
            session,
            subjectType=GrantSubjectType.ROLE.value,
            subjectId=subjectId,
            datasourceId=datasourceId,
            fullAccess=False,
            tables=[],
            actor=actor,
        )
        await commitGrantWrite(session)


async def _awaitTableState(
    worker: Worker,
    *,
    userId: int,
    datasourceId: int,
    wantAllowed: bool,
    timeoutSeconds: float = 8.0,
) -> dict:
    """轮询 B 进程直到「允许/拒绝」达到期望状态（返回最后一次观测）。"""
    deadline = asyncio.get_running_loop().time() + timeoutSeconds
    last: dict = {}
    while asyncio.get_running_loop().time() < deadline:
        last = await worker.send(
            {
                "cmd": "peek",
                "requestId": "d05-await-state",
                "userId": userId,
                "datasourceId": datasourceId,
            }
        )
        allowed = _TABLE in last.get("tables", [])
        if allowed == wantAllowed:
            return last
        await asyncio.sleep(0.1)
    raise AssertionError(f"等待状态超时：期望 allowed={wantAllowed}，最后观测={last}")
