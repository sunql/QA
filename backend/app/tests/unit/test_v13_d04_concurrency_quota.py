"""D04 · P1-07 配额并发占用与释放（V1.3）。

TDD RED。任务书 D04.03 / §4 **P1-07.X04**：

    「并发争用最后配额后取消 ⇒ **不超发**，**释放占用**并**保持用量一致**。」

仓内的「配额」= LLM 并发闸（``llmConcurrencyLimit``，``app/infrastructure/
llm/concurrency.py``）：全局 ``asyncio.Semaphore``，每次真实 HTTP 调用占一个
槽位。**取消**是最容易漏释放的场景（``async with`` 的 ``finally`` 只在
协程**退出**时跑；被取消的等待者若已 ``acquire`` 到槽位，必须归还）。

本套用例钉死三件事：

1. **不超发**：并发峰值不得超过 limit；
2. **释放占用**：等待者被取消 / 持有者被取消 ⇒ 槽位都要归还（不泄漏）；
3. **用量一致**：被取消的等待者**从未发起调用** ⇒ 不会有对应的计量行。
"""

from __future__ import annotations

import asyncio

import pytest

from app.infrastructure.llm.concurrency import (
    LLMConcurrencyManager,
    acquire_llm_concurrency,
    reset_llm_concurrency_manager,
)


@pytest.fixture(autouse=True)
def _resetManager():
    """每个用例用干净的全局单例（避免跨用例串味）。"""
    reset_llm_concurrency_manager()
    yield
    reset_llm_concurrency_manager()


def _useLimit(limit: int) -> None:
    """把全局并发闸的 limit 设成给定值（不依赖 settings）。"""
    import app.infrastructure.llm.concurrency as concurrencyModule

    concurrencyModule._llm_concurrency_manager = LLMConcurrencyManager(limit=limit)


class TestNoOverIssuing:
    async def test_concurrency_never_exceeds_limit(self) -> None:
        """不超发：并发 in-flight 不得超过 limit。"""
        _useLimit(2)
        inFlight = 0
        peak = 0
        lock = asyncio.Lock()

        async def _worker() -> None:
            nonlocal inFlight, peak
            async with acquire_llm_concurrency():
                async with lock:
                    inFlight += 1
                    peak = max(peak, inFlight)
                await asyncio.sleep(0.01)
                async with lock:
                    inFlight -= 1

        await asyncio.gather(*[_worker() for _ in range(10)])

        assert peak <= 2, f"并发峰值 {peak} 超过 limit 2"


class TestReleaseOnCancel:
    async def test_cancelled_holder_releases_the_slot(self) -> None:
        """持有者被取消 ⇒ 槽位归还（下一个 acquirer 能立刻拿到）。"""
        _useLimit(1)
        started = asyncio.Event()

        async def _holder() -> None:
            async with acquire_llm_concurrency():
                started.set()
                await asyncio.sleep(3600)

        task = asyncio.create_task(_holder())
        await started.wait()

        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        # 槽位必须已归还 ⇒ 下一个 acquirer 不阻塞
        await asyncio.wait_for(_acquireOnce(), timeout=2)

    async def test_cancelled_waiter_does_not_leak_the_slot(self) -> None:
        """等待者被取消 ⇒ 不得占住槽位（否则 limit 会被幽灵占用）。"""
        _useLimit(1)
        started = asyncio.Event()
        released = asyncio.Event()

        async def _holder() -> None:
            async with acquire_llm_concurrency():
                started.set()
                await released.wait()

        holder = asyncio.create_task(_holder())
        await started.wait()

        async def _waiter() -> None:
            async with acquire_llm_concurrency():
                pass

        waiter = asyncio.create_task(_waiter())
        await asyncio.sleep(0.05)  # 让 waiter 进入等待
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter

        released.set()
        await holder

        # 槽位必须仍可用（幽灵占用会让这里超时）
        await asyncio.wait_for(_acquireOnce(), timeout=2)

    async def test_cancelled_waiter_never_calls_the_provider(self) -> None:
        """用量一致：被取消的等待者**从未发起调用** ⇒ 不会有计量行。"""
        _useLimit(1)
        started = asyncio.Event()
        released = asyncio.Event()
        calls: list[int] = []

        async def _holder() -> None:
            async with acquire_llm_concurrency():
                started.set()
                await released.wait()

        holder = asyncio.create_task(_holder())
        await started.wait()

        async def _waiter() -> None:
            async with acquire_llm_concurrency():
                calls.append(1)

        waiter = asyncio.create_task(_waiter())
        await asyncio.sleep(0.05)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter

        released.set()
        await holder

        assert calls == [], "被取消的等待者不得发起真实调用（否则会多记计量）"


async def _acquireOnce() -> None:
    """获取并立即释放一个槽位（超时即说明槽位泄漏）。"""
    async with acquire_llm_concurrency():
        return
