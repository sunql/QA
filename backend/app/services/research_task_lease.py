"""研究任务租约守护：续租心跳 + 周期回收（V1.4 · C03 · V24）。

**为什么单独成文件**：「租约语义」横跨三处调用点 —— 执行体（续租）、启动期（回收）、
运行期（周期回收）。放在 ``research_task_service.py`` 会让那个文件同时承担
「台账 CRUD」与「异步守护」两种关注点；本文件只管**异步守护**，台账语义仍归
``research_task_service``（单一事实源）。

**两条守护线**：

1. **续租心跳**（``researchTaskLeaseHeartbeat``）—— 长任务执行期间周期推
   ``lease_until``。**没有它，「租约过期回收」就是假修复**：长任务必然过期 ⇒
   被回收 ⇒ 活着的任务被误杀 + 重复副作用（这正是任务书禁止的「只加过期过滤」）。
2. **周期回收**（``researchTaskReaperLoop``）—— 多副本下「副本 A 启动回收副本 B
   正在跑的任务」不能靠启动期回收解决；必须是**周期**回收 + **租约 gate**：
   只回收**租约已过期**的行 ⇒ 活着的任务永远不被误杀，崩溃实例的任务在租约
   过期后被回收（用户从「永久 409」变成「有界等待」）。

**回退**：``Harness/changes/2026-12-17-v14-c03/rollback.md``（停周期回收 ⇒ 退回
单实例调度；台账保留，按持有者核对）。
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.research_task_service import (
    LEASE_RENEW_DIVISOR,
    markInterruptedPendingTasks,
    reapOrphanedTasks,
    renewTaskLease,
    resolveLeaseSeconds,
    resolveReapIntervalSeconds,
)

logger = logging.getLogger(__name__)

MIN_RENEW_INTERVAL_SECONDS = 1
"""续租周期下限（秒）：租约极短时至少 1s 一次，避免忙循环。"""


@dataclass(frozen=True)
class LeaseHeartbeatState:
    """心跳状态**不可变快照**（frozen ⇒ 调用方拿到的对象永远不会被改）。

    ``isLeaseLost`` 为 True ⇒ 本任务已**失去租约**（被回收 / 易主 / 租约过期）
    ⇒ 后续的收尾写会被 ``finishTask`` 的持有者守卫**拒绝**（失主拒写）。
    """

    isLeaseLost: bool = False
    renewCount: int = 0


class LeaseHeartbeat:
    """心跳句柄：对外只暴露**不可变快照** ``state``（每次更新都 ``replace`` 出新对象）。

    仓内全局纪律「不可变：始终创建新对象，禁止原地修改」⇒ 心跳内部**不**就地改
    ``LeaseHeartbeatState``，而是整体换成一个新快照。
    """

    def __init__(self, taskId: uuid.UUID, workerId: str) -> None:
        self.taskId = taskId
        self.workerId = workerId
        self._state = LeaseHeartbeatState()

    @property
    def state(self) -> LeaseHeartbeatState:
        """当前状态快照（不可变）。"""
        return self._state

    def _replace(self, **changes) -> None:
        """用新快照替换旧快照（**不是**原地修改）。"""
        self._state = replace(self._state, **changes)

    def markLeaseLost(self) -> None:
        self._replace(isLeaseLost=True)

    def countRenew(self) -> None:
        self._replace(renewCount=self._state.renewCount + 1)


def resolveRenewIntervalSeconds(leaseSeconds: int, override: int | None = None) -> int:
    """续租周期 = 租约 / 3（容忍连续 2 次续租失败），且**严格小于**租约。

    「严格小于」是硬约束：续租判据是 ``lease_until > now`` ⇒ 若周期 == 租约，
    第一次续租恰好落在到期点 ⇒ 续租被拒 ⇒ 任务被误判失主。
    """
    if override is not None:
        return max(MIN_RENEW_INTERVAL_SECONDS, min(override, max(1, leaseSeconds - 1)))
    return max(
        MIN_RENEW_INTERVAL_SECONDS,
        min(leaseSeconds // LEASE_RENEW_DIVISOR, max(1, leaseSeconds - 1)),
    )


@asynccontextmanager
async def researchTaskLeaseHeartbeat(
    *,
    taskId: uuid.UUID,
    workerId: str,
    sessionFactory: async_sessionmaker[AsyncSession],
    leaseSeconds: int | None = None,
    intervalSeconds: int | None = None,
) -> AsyncIterator[LeaseHeartbeat]:
    """在任务执行期间**周期续租**；退出时停心跳。产出**心跳句柄**（状态取快照）。

    **独立会话**：续租必须走**另一个** DB 会话 —— 执行体持有的会话可能正开着事务
    （行锁 / 未提交写）⇒ 同会话续租要么排队等锁、要么与执行体的事务纠缠。

    续租失败（租约已过期 / 已易主 / 任务已收尾）⇒ 标记 ``isLeaseLost`` 并停止
    心跳：**不再尝试复活**（过期后复活 = 与「失主拒写」相悖）。

    异常（非 CancelledError）只留痕并**继续**下一轮 —— 单次 DB 抖动不等于丢租约。
    """
    lease = resolveLeaseSeconds(leaseSeconds)
    interval = resolveRenewIntervalSeconds(lease, intervalSeconds)
    handle = LeaseHeartbeat(taskId=taskId, workerId=workerId)
    heartbeat = asyncio.create_task(
        _renewLoop(
            taskId=taskId,
            workerId=workerId,
            sessionFactory=sessionFactory,
            leaseSeconds=lease,
            intervalSeconds=interval,
            handle=handle,
        )
    )
    try:
        yield handle
    finally:
        heartbeat.cancel()
        try:
            await heartbeat
        except asyncio.CancelledError:
            # ⚠️ 只吞「我们自己取消子任务」带来的 CancelledError；若**外层**任务被取消
            # （服务关停 ⇒ Starlette 取消后台任务），必须**继续抛出** ⇒ 否则外层会带着
            # 已取消的语义继续跑完（收尾写 + commit），拖慢关停。
            current = asyncio.current_task()
            if current is not None and current.cancelling():
                raise
        except Exception:  # noqa: BLE001 —— 善后失败不掩盖调用方的异常
            logger.exception("研究任务心跳停止异常: task=%s", taskId)


async def _renewLoop(
    *,
    taskId: uuid.UUID,
    workerId: str,
    sessionFactory: async_sessionmaker[AsyncSession],
    leaseSeconds: int,
    intervalSeconds: int,
    handle: LeaseHeartbeat,
) -> None:
    """续租循环（内部任务）。"""
    while True:
        await asyncio.sleep(intervalSeconds)
        try:
            async with sessionFactory() as session:
                renewed = await renewTaskLease(
                    session,
                    taskId=taskId,
                    workerId=workerId,
                    leaseSeconds=leaseSeconds,
                )
                await session.commit()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 —— 单次续租异常不致命（下一轮再试）
            logger.exception("研究任务续租异常: task=%s worker=%s", taskId, workerId)
            continue
        if not renewed:
            handle.markLeaseLost()
            logger.error(
                "研究任务租约已失（过期 / 已易主 / 已收尾）: task=%s worker=%s —— "
                "后续收尾写将被持有者守卫拒绝",
                taskId,
                workerId,
            )
            return
        handle.countRenew()


async def reapResearchTasksOnce(
    *,
    sessionFactory: async_sessionmaker[AsyncSession],
    sessionService,
    now=None,
) -> dict[str, list[uuid.UUID]]:
    """跑一次回收（租约过期 + pending 中断处置），自带事务。

    返回 ``{"orphaned": [...], "interrupted": [...]}``（会话 id 列表）。
    """
    async with sessionFactory() as session:
        orphaned = await reapOrphanedTasks(session, sessionService=sessionService, now=now)
        interrupted = await markInterruptedPendingTasks(session, now=now)
        await session.commit()
    return {"orphaned": orphaned, "interrupted": interrupted}


async def researchTaskReaperLoop(
    *,
    sessionFactory: async_sessionmaker[AsyncSession],
    sessionServiceFactory,
    intervalSeconds: int | None = None,
) -> None:
    """**周期回收循环**（多副本安全的运行期守护）。

    每隔 ``intervalSeconds`` 跑一次 ``reapResearchTasksOnce``：

    - 只回收**租约已过期**的 ``leased`` 行 ⇒ 别的副本正在跑的任务**不受影响**；
    - ``pending`` 中断走**独立处置**（``interrupted``）⇒ 不动会话、不自动重派。

    单轮失败只留痕、不中断循环（回收是善后路径，不该把守护本身搞挂）。
    """
    interval = resolveReapIntervalSeconds(intervalSeconds)
    logger.info("研究任务回收守护启动（间隔 %ds）", interval)
    while True:
        await asyncio.sleep(interval)
        try:
            await reapResearchTasksOnce(
                sessionFactory=sessionFactory,
                sessionService=sessionServiceFactory(),
            )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 —— 守护循环必须活着
            logger.exception("研究任务周期回收失败（下一轮继续）")
