"""研究任务台账：入队 / 认领（持租约）/ 续租 / 收尾 / 租约过期回收。

**职责边界**：本模块只碰 ``research_task`` 表与调用方传入的 session（与
``research_session_service`` 同口径 —— **全部不 commit，事务归调用方**），
唯一的例外是 ``reapOrphanedTasks`` 里对 ``sessionService.failSessionIfActiveForTurn``
的调用（同样不 commit，由调用方决定）。

**V1.4 · C03（V24）多副本语义**：历史设计假定**单进程**（启动即全孤儿）。
本版改为「**持有者 + 租约 + 原子条件更新**」：

======================  =====================================================
字段                    语义
======================  =====================================================
``worker_id``           **持有者** = 实例身份 ``{host}:{pid}:{bootNonce}``
                        （进程内恒定、跨进程唯一；每次进程启动换 nonce）
``lease_until``         **租约到期**时刻（``claimTask`` 落、``renewTaskLease`` 推）
``attempt``             认领次数（每次 ``claimTask`` +1）
======================  =====================================================

四条不变量（每条都有对应用例，见 ``test_v14_c03_research_task_lease.py``）：

1. **活跃任务不受另一实例启动影响** —— 回收只认 ``lease_until <= now`` 的 ``leased``
   行 ⇒ 另一副本启动时，租约仍有效的任务**一个字节都不动**（旧实现按 ``status='leased'``
   全量标 orphaned ⇒ 副本 A 启动会误杀副本 B 正在跑的任务）。
2. **失主拒写** —— ``finishTask`` 带 ``worker_id`` 守卫 ⇒ 租约被回收或易主后，
   原持有者的收尾写**被拒绝**（rowcount=0），不得覆盖新结果。
3. **只回收一次** —— 回收是**单条条件 UPDATE**（``WHERE status='leased' AND lease_until<=now``）
   ⇒ 两副本并发回收时只有一个 ``rowcount=1``。
4. **同会话不同执行号互不释放** —— 回收只释放**该台账所属执行**占用的执行权
   （按 ``turn_id`` 匹配 ``research_run_state``），不动同会话其它轮次。

**续租是必需件，不是可选件**：没有续租 ⇒ 长任务必然过期 ⇒ 被回收 ⇒ 那是
「只加过期过滤」的**假修复**（活着的任务被误杀 + 重复副作用）。长任务靠
``renewTaskLease``（持有者 + 租约仍有效）周期推 ``lease_until``。

**覆盖面边界**（``pending`` 窗口）：「入队 commit 成功、``claimTask`` 之前崩溃」留下的
``pending`` 台账**不走** leased 回收（会话停在 ``awaiting_user`` 且仍持执行权是
**合法**的跨重启暂停态，naive 回收会误杀）。它走**独立处置**：见
``markInterruptedPendingTasks`` —— 台账落 ``interrupted``（独立处置记录），
**不动会话**、**不自动重派**（重派须用户重新答检查点 = 显式批准）。

**回退**：见 ``Harness/changes/2026-12-17-v14-c03/rollback.md`` —— 恢复单实例调度
并停止新增领取，保留台账，按持有者核对后再恢复。
"""

from __future__ import annotations

import hashlib
import logging
import os
import socket
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.research_models import ResearchTask

logger = logging.getLogger(__name__)

TASK_KIND_TURN = "turn"
TASK_KIND_RESUME = "resume"
TASK_KINDS = frozenset({TASK_KIND_TURN, TASK_KIND_RESUME})
"""任务类型：``turn``（新轮次）/ ``resume``（checkpoint 决策续跑）。"""

TASK_STATUS_PENDING = "pending"
TASK_STATUS_LEASED = "leased"
TASK_STATUS_DONE = "done"
TASK_STATUS_FAILED = "failed"
TASK_STATUS_ORPHANED = "orphaned"
TASK_STATUS_INTERRUPTED = "interrupted"
TASK_STATUSES = frozenset(
    {
        TASK_STATUS_PENDING,
        TASK_STATUS_LEASED,
        TASK_STATUS_DONE,
        TASK_STATUS_FAILED,
        TASK_STATUS_ORPHANED,
        TASK_STATUS_INTERRUPTED,
    }
)
TERMINAL_TASK_STATUSES = frozenset(
    {
        TASK_STATUS_DONE,
        TASK_STATUS_FAILED,
        TASK_STATUS_ORPHANED,
        TASK_STATUS_INTERRUPTED,
    }
)
"""台账终态：``done`` / ``failed`` 由执行体写；``orphaned``（租约过期被回收）与
``interrupted``（pending 中断）**只**由 reaper 写。"""

_FINISHABLE_STATUSES = frozenset({TASK_STATUS_DONE, TASK_STATUS_FAILED})
"""``finishTask`` 允许写的状态（``orphaned`` / ``interrupted`` 不在此列 —— 那是 reaper 的专属语义）。"""

DEFAULT_LEASE_SECONDS = 300
"""默认租约 5min；env ``RESEARCH_TASK_LEASE_SECONDS`` 可覆盖。

⚠️ 与旧值（1800s）不同：旧值只在「单进程、启动即全回收」语义下做记录，
现在租约**真的被消费**（决定何时可回收）⇒ 必须短到「崩溃后用户能被解锁」的量级。
续租周期 = 租约 / 3（见 ``research_task_lease.py``）⇒ 活着的长任务不会过期。"""

LEASE_RENEW_DIVISOR = 3
"""续租周期 = 租约 / 3（容忍连续 2 次续租失败）。"""

MIN_LEASE_SECONDS = 3
"""**租约下限**：续租周期必须**严格小于**租约（否则第一次续租恰好落在到期点 ⇒
``lease_until > now`` 不成立 ⇒ 续租被拒 ⇒ 任务被误判失主）。租约 < 3s 一律抬到 3s。"""

DEFAULT_REAP_INTERVAL_SECONDS = 60
"""周期回收间隔（秒）；env ``RESEARCH_TASK_REAP_INTERVAL_SECONDS`` 可覆盖。"""

DEFAULT_PENDING_GRACE_SECONDS = 300
"""pending 中断的宽限期（秒）；env ``RESEARCH_TASK_PENDING_GRACE_SECONDS`` 可覆盖。

宽限期必须**远大于**「入队 → 后台任务认领」的延迟（实测毫秒级）⇒ 活实例里刚入队的
pending 台账绝不会被误判为中断。"""

_LEASE_SECONDS_ENV = "RESEARCH_TASK_LEASE_SECONDS"
_REAP_INTERVAL_ENV = "RESEARCH_TASK_REAP_INTERVAL_SECONDS"
_PENDING_GRACE_ENV = "RESEARCH_TASK_PENDING_GRACE_SECONDS"

ORPHAN_ERROR = "租约过期：原持有者失联，任务被回收"
"""reaper 写入 ``error`` 的原因文案（单一字面量，测试与观测共用）。"""

INTERRUPTED_ERROR = "进程中断：任务入队后未被认领（pending 中断）"
"""pending 中断处置写入 ``error`` 的原因文案（单一字面量，测试与观测共用）。"""

_WORKER_BOOT_NONCE = uuid.uuid4().hex[:8]
"""进程启动随机后缀：pid 会被复用 ⇒ ``host:pid`` 不能唯一标识「这一任进程」。"""

_WORKER_ID_MAX_LEN = 64
"""``research_task.worker_id`` 列宽（``String(64)``，见迁移 0121）⇒ 持有者标识不得超长。"""

_WORKER_HOST_MAX_LEN = 40
"""主机名截断上限：``40 + 1 + pid(≤10) + 1 + nonce(8) = 60 ≤ 64`` ⇒ 永不溢出。"""


def currentWorkerId() -> str:
    """**持有者身份**：``{host}:{pid}:{bootNonce}``。

    进程内恒定（同一任进程的所有认领共用）；跨进程唯一（pid + 启动后缀）。
    它同时是**失主拒写**的判据（``finishTask`` / ``renewTaskLease`` 的条件 UPDATE）。

    ⚠️ **长度必须 ≤ 列宽 64**：主机名过长（k8s 的 pod 名可达 63 字符）会撑爆
    ``research_task.worker_id`` ⇒ 认领直接抛 ``DataError`` ⇒ 每一轮研究都 500。
    ⇒ 主机名截断到 40；仍超长（理论上不可达）则退化为 sha256 摘要。
    """
    host = socket.gethostname()[:_WORKER_HOST_MAX_LEN]
    workerId = f"{host}:{os.getpid()}:{_WORKER_BOOT_NONCE}"
    if len(workerId) <= _WORKER_ID_MAX_LEN:
        return workerId
    return hashlib.sha256(workerId.encode("utf-8")).hexdigest()[:_WORKER_ID_MAX_LEN]


def _now() -> datetime:
    """时区感知的当前 UTC 时间。"""
    return datetime.now(UTC)


def _resolvePositiveInt(raw: str | None, default: int, envName: str) -> int:
    """解析正整数 env；缺失/非法 ⇒ 回落默认（只告警，不抛 —— 回收不应因此失败）。"""
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        logger.warning("非法 %s=%r，回落默认 %ds", envName, raw, default)
        return default
    if value <= 0:
        logger.warning("非法 %s=%r（非正整数），回落默认 %ds", envName, raw, default)
        return default
    return value


def resolveLeaseSeconds(override: int | None = None) -> int:
    """解析租约秒数：显式传入 > env > 默认；**下限** ``MIN_LEASE_SECONDS``。

    env 非法只告警并回落默认（不抛，认领不应因此失败）。
    """
    if override is not None:
        return max(MIN_LEASE_SECONDS, override)
    return max(
        MIN_LEASE_SECONDS,
        _resolvePositiveInt(
            os.environ.get(_LEASE_SECONDS_ENV), DEFAULT_LEASE_SECONDS, _LEASE_SECONDS_ENV
        ),
    )


def resolveReapIntervalSeconds(override: int | None = None) -> int:
    """周期回收间隔（秒）。"""
    if override is not None:
        return override
    return _resolvePositiveInt(
        os.environ.get(_REAP_INTERVAL_ENV), DEFAULT_REAP_INTERVAL_SECONDS, _REAP_INTERVAL_ENV
    )


def resolvePendingGraceSeconds(override: int | None = None) -> int:
    """pending 中断宽限期（秒）。"""
    if override is not None:
        return override
    return _resolvePositiveInt(
        os.environ.get(_PENDING_GRACE_ENV), DEFAULT_PENDING_GRACE_SECONDS, _PENDING_GRACE_ENV
    )


async def enqueueTask(
    session: AsyncSession,
    *,
    sessionId: uuid.UUID,
    turnId: uuid.UUID | None,
    kind: str,
    payload: dict | None = None,
) -> ResearchTask:
    """插入一条 ``pending`` 台账并 ``flush``（返回带 id 的对象）。非法 ``kind`` 显式抛。"""
    if kind not in TASK_KINDS:
        logger.warning("非法任务类型: kind=%s", kind)
        raise ValueError(f"非法任务类型 {kind}，合法值: {sorted(TASK_KINDS)}")
    row = ResearchTask(
        session_id=sessionId,
        turn_id=turnId,
        kind=kind,
        status=TASK_STATUS_PENDING,
        payload=dict(payload or {}),
    )
    session.add(row)
    await session.flush()
    logger.info("入队研究任务: id=%s session=%s kind=%s", row.id, sessionId, kind)
    return row


async def claimTask(
    session: AsyncSession,
    *,
    taskId: uuid.UUID,
    workerId: str,
    leaseSeconds: int | None = None,
    now: datetime | None = None,
) -> bool:
    """原子认领：条件 UPDATE ``WHERE id=:id AND status='pending'`` ⇒ ``rowcount==1`` 为 True。

    认领同时**落租约**：``worker_id=持有者``、``lease_until=now+租约``、``attempt+1``。

    已是 ``done/failed/orphaned/interrupted/leased`` ⇒ False（**不重复执行**同一单元）。
    先读后写是 TOCTOU：两条并发后台任务都读到 pending ⇒ 双双放行 ⇒ 同一单元跑两遍（同
    ``claimActiveRun`` / ``releaseActiveRun`` 的原子条件 UPDATE 口径）。**不 commit**。

    ``now`` 供**可控时间**测试用（模拟「很久以前认领、现在租约已过期」）。
    """
    lease = resolveLeaseSeconds(leaseSeconds)
    current = now or _now()
    result = await session.execute(
        update(ResearchTask)
        .where(ResearchTask.id == taskId, ResearchTask.status == TASK_STATUS_PENDING)
        .values(
            status=TASK_STATUS_LEASED,
            worker_id=workerId,
            lease_until=current + timedelta(seconds=lease),
            attempt=ResearchTask.attempt + 1,
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 1:
        logger.info(
            "认领研究任务: task=%s worker=%s lease_until=%s",
            taskId,
            workerId,
            current + timedelta(seconds=lease),
        )
        return True
    status = await session.scalar(
        select(ResearchTask.status).where(ResearchTask.id == taskId)
    )
    logger.warning("研究任务认领未命中（已被处理或不存在）: task=%s status=%s", taskId, status)
    return False


async def renewTaskLease(
    session: AsyncSession,
    *,
    taskId: uuid.UUID,
    workerId: str,
    leaseSeconds: int | None = None,
    now: datetime | None = None,
) -> bool:
    """续租：条件 UPDATE ``WHERE id AND status='leased' AND worker_id=:持有者 AND lease_until>now``。

    **租约已过期 ⇒ 拒绝续租**（返回 False）：此时任务可能已被别人回收/接管，
    续租等于「过期后复活」⇒ 与「失主拒写」相悖。长任务靠它把 ``lease_until`` 一直推前。

    **不 commit**（事务归调用方）。
    """
    lease = resolveLeaseSeconds(leaseSeconds)
    current = now or _now()
    result = await session.execute(
        update(ResearchTask)
        .where(
            ResearchTask.id == taskId,
            ResearchTask.status == TASK_STATUS_LEASED,
            ResearchTask.worker_id == workerId,
            ResearchTask.lease_until.is_not(None),
            ResearchTask.lease_until > current,
        )
        .values(lease_until=current + timedelta(seconds=lease))
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 1:
        logger.info(
            "续租研究任务: task=%s worker=%s lease_until=%s",
            taskId,
            workerId,
            current + timedelta(seconds=lease),
        )
        return True
    logger.warning(
        "研究任务续租未命中（已过期 / 已易主 / 已收尾）: task=%s worker=%s", taskId, workerId
    )
    return False


async def finishTask(
    session: AsyncSession,
    *,
    taskId: uuid.UUID,
    status: str,
    error: str | None = None,
    workerId: str | None = None,
) -> bool:
    """收尾：条件 UPDATE ``WHERE id=:id AND status='leased'``（+ 持有者守卫）。**不 commit**。

    ``status`` 只允许 ``done`` / ``failed``（``orphaned`` / ``interrupted`` 归 reaper）。
    ``workerId`` 传入时追加**失主拒写**守卫：租约已被回收或易主的原持有者，
    其收尾写被拒绝（rowcount=0）⇒ 不得覆盖新结果。返回是否真的改了。

    未命中只记 WARNING（对账：谁改的？）。调用方负责把它挂进**同一次**提交或新事务
    （见 ``research.py`` 的 ``_markTerminalFailure`` / ``_finishTaskQuietly``）。
    """
    if status not in _FINISHABLE_STATUSES:
        logger.warning("非法收尾状态: task=%s status=%s", taskId, status)
        raise ValueError(f"非法收尾状态 {status}，合法值: {sorted(_FINISHABLE_STATUSES)}")
    conditions = [ResearchTask.id == taskId, ResearchTask.status == TASK_STATUS_LEASED]
    if workerId is not None:
        conditions.append(ResearchTask.worker_id == workerId)
    result = await session.execute(
        update(ResearchTask)
        .where(*conditions)
        .values(status=status, error=error)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        logger.warning(
            "研究任务收尾未命中（对账：谁改的？/ 租约已失主）: task=%s status=%s worker=%s",
            taskId,
            status,
            workerId,
        )
        return False
    return True


async def reapOrphanedTasks(
    session: AsyncSession,
    *,
    sessionService,
    now: datetime | None = None,
) -> list[uuid.UUID]:
    """**租约过期回收**：把 ``leased`` 且**租约已过期**的任务标 ``orphaned``。

    返回被 orphan 的 ``session_id`` 列表（去重、保序）。**不 commit**（调用方提交）。

    **回收条件**（多副本安全的核心）：``status='leased' AND (lease_until IS NULL OR lease_until<=now)``。
    - 租约**仍有效** ⇒ **不碰**（另一副本正在跑它）⇒ 副本启动不再误杀活跃任务；
    - ``lease_until IS NULL`` 视为过期（历史遗留行 / 认领未落租约）⇒ 否则永不可回收、
      会话被永久锁死；
    - 回收是**单条条件 UPDATE** ⇒ 两副本并发回收时只有一个 ``rowcount=1``（只回收一次）。

    **释放执行权按执行号收口**：只释放**本台账所属执行**（``turn_id`` 匹配
    ``research_run_state``）占用的执行权 ⇒ 同会话的其它轮次不被误释放。
    ``turn_id`` 为空（无法判定归属）时**不动会话**，只修正台账。

    **幂等**：第二次没有过期 ``leased`` 行 ⇒ 返回空、无额外写入。
    """
    current = now or _now()
    result = await session.execute(
        update(ResearchTask)
        .where(
            ResearchTask.status == TASK_STATUS_LEASED,
            or_(
                ResearchTask.lease_until.is_(None),
                ResearchTask.lease_until <= current,
            ),
        )
        .values(status=TASK_STATUS_ORPHANED, error=ORPHAN_ERROR)
        .returning(ResearchTask.session_id, ResearchTask.turn_id)
        .execution_options(synchronize_session=False)
    )
    rows = list(result.all())
    sessionIds: list[uuid.UUID] = []
    for sessionId, turnId in rows:
        if sessionId not in sessionIds:
            sessionIds.append(sessionId)
        if turnId is None:
            # 无法判定执行归属 ⇒ 只修正台账，不动会话（宁可留锁也不误杀别的轮次）
            logger.info("孤儿任务无 turn_id，仅修正台账: session=%s", sessionId)
            continue
        # **条件**失败（只用非终态会话 + 同一执行）：无条件 failSession 会把已 done 的
        # 会话翻成 failed 丢报告；不加执行号条件会误杀同会话的**其它**轮次。
        #
        # ⚠️ **每个 (sessionId, turnId) 都要试**（去重只作用于返回值）：同一会话可能有
        # **多条**过期台账（第 1 轮崩了、第 2 轮也崩了）⇒ 若按 sessionId 去重后跳过，
        # 第 1 条不匹配时（active_run_id 已指向第 2 轮）会把第 2 条**一起跳过** ⇒
        # 那一轮的执行权永远不被释放 ⇒ 会话被永久 409 锁死。
        freed = await sessionService.failSessionIfActiveForTurn(session, sessionId, turnId)
        if not freed:
            logger.info(
                "孤儿任务的会话已终态或执行号已变更，仅修正台账: session=%s turn=%s",
                sessionId,
                turnId,
            )
    if rows:
        logger.warning(
            "回收租约过期研究任务：%d 条台账、%d 个会话（now=%s）",
            len(rows),
            len(sessionIds),
            current.isoformat(),
        )
    return sessionIds


async def markInterruptedPendingTasks(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    graceSeconds: int | None = None,
) -> list[uuid.UUID]:
    """**pending 中断的独立处置**：把「入队成功、认领之前」中断的 ``pending`` 台账标 ``interrupted``。

    与 ``reapOrphanedTasks`` 是**两条独立处置**（不同终态、不同原因文案）：

    - ``orphaned`` = 租约过期的**在跑**任务被回收（释放执行权、允许用户重开）；
    - ``interrupted`` = **还没开始跑**的任务随进程一起没了（**不动会话**）。

    **不动会话**是刻意的：会话停在 ``awaiting_user`` 且仍持 ``active_run_id`` 是
    **合法**的跨重启暂停态（用户在等决策）⇒ naive 回收会把用户正在等的会话误杀。
    **不自动重派**：重派须用户重新答检查点（显式批准）。

    判定：``status='pending' AND created_at <= now - 宽限期``。宽限期远大于「入队 →
    认领」的实测延迟 ⇒ 活实例里刚入队的 pending 绝不会被误判。

    **不 commit**（事务归调用方）。返回被处置的 ``session_id`` 列表（去重、保序）。
    """
    current = now or _now()
    grace = resolvePendingGraceSeconds(graceSeconds)
    cutoff = current - timedelta(seconds=grace)
    result = await session.execute(
        update(ResearchTask)
        .where(
            ResearchTask.status == TASK_STATUS_PENDING,
            ResearchTask.created_at <= cutoff,
        )
        .values(status=TASK_STATUS_INTERRUPTED, error=INTERRUPTED_ERROR)
        .returning(ResearchTask.session_id)
        .execution_options(synchronize_session=False)
    )
    orphanSessionIds = list(result.scalars().all())
    sessionIds = list(dict.fromkeys(orphanSessionIds))
    if sessionIds:
        logger.warning(
            "处置 pending 中断研究任务：%d 条台账、%d 个会话（宽限期 %ds，不动会话、不自动重派）",
            len(orphanSessionIds),
            len(sessionIds),
            grace,
        )
    return sessionIds
