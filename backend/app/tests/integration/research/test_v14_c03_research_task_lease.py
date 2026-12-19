"""V1.4 · C03：研究任务**租约**与实例恢复（多副本安全）。

**背景（V24）**：启动回收此前只按 ``status='leased'`` 全量标 ``orphaned``，且
``lease_until`` **只记录不消费** —— 历史设计假定**单进程**。多副本下：副本 A 启动
会**误杀**副本 B 正在跑的任务，并把 B 的活动会话打成 ``failed``（用户此后每次提交
都 409）。

**本文件是判据，不是文档**：每条用例对应任务书 §4 验收矩阵的一行。

============================  ==================================================
用例                          验收行
============================  ==================================================
``test_another_instance_start_does_not_reap_live_task``   C03-C01
``test_expired_task_is_reaped_once_by_competing_instances``  C03-C02
``test_original_holder_cannot_overwrite_after_reap``      C03-C02
``test_terminal_task_and_session_are_never_reversed``     C03-C03
``test_renewed_lease_survives_reaper``                   C03-C04
``test_heartbeat_renews_lease_while_task_runs``           C03-C04
``test_lease_renewal_is_refused_after_expiry``            C03-C04
``test_reaping_older_execution_does_not_release_newer_execution``  C03.04
``test_pending_interruption_has_own_disposition_record``  C03.04
``test_fresh_pending_task_is_not_treated_as_interrupted`` C03.04
``test_crashed_session_is_recovered_after_lease_expiry``  C03-C04
============================  ==================================================

**真实拓扑前提**：当前部署是**单副本**（``docker/docker-compose.yml`` 的 ``backend``
服务：``container_name: qa-backend`` 固定名 ⇒ compose 无法 scale 到 2；``Dockerfile.backend``
的 CMD 是 ``uvicorn app.main:app``（**无** ``--workers``）⇒ 1 进程）。本文件因此用
**两个独立 DB 事务**模拟「两个实例」，并用**可控时间**（``now=``）模拟租约到期 ——
不依赖真的起两个进程。
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1 import research as researchModule
from app.domain.enums import DataSourceType
from app.domain.models import DataSource
from app.domain.research_models import ResearchRunState
from app.infrastructure.security.crypto import encryptApiKey
from app.models.rbac import User
from app.services.research_session_service import ResearchSessionService
from app.services.research_task_lease import researchTaskLeaseHeartbeat
from app.services.research_task_service import (
    TASK_KIND_RESUME,
    TASK_KIND_TURN,
    claimTask,
    enqueueTask,
    finishTask,
    markInterruptedPendingTasks,
    reapOrphanedTasks,
    renewTaskLease,
)

pytestmark = pytest.mark.asyncio

_BASE = "/api/v1/research"
_QUESTION = "供应商收货量为什么下降"
_INSTANCE_A = "instance-a"
_INSTANCE_B = "instance-b"
_INSTANCE_C = "instance-c"


# ---------------------------------------------------------------------------
# 夹具 / 辅助
# ---------------------------------------------------------------------------


async def _seedDatasource(dbSession: AsyncSession) -> DataSource:
    ds = DataSource(
        name=f"v14-c03-oracle-{uuid.uuid4().hex[:8]}",
        type=DataSourceType.ORACLE,
        host="oracle-test",
        port=1521,
        database_name="THBIDB",
        username="THBI",
        password_encrypted=encryptApiKey("test-password"),
        is_active=True,
        is_default=True,
        oracle_version="19.0.0.0.0",
    )
    dbSession.add(ds)
    await dbSession.commit()
    return ds


@pytest.fixture()
async def authHeaders(dbSession: AsyncSession) -> dict[str, str]:
    dbSession.add(
        User(
            username="v14-c03-user",
            display_name="c03",
            email=None,
            enabled=True,
            password_hash=None,
        )
    )
    await dbSession.commit()
    await _seedDatasource(dbSession)
    return {"X-User-Id": "v14-c03-user"}


async def _createSession(client: AsyncClient, headers: dict[str, str]) -> str:
    created = await client.post(
        f"{_BASE}/sessions", json={"question": _QUESTION}, headers=headers
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


async def _newTurnAndRun(
    dbSession: AsyncSession, sid: str
) -> tuple[uuid.UUID, uuid.UUID]:
    """给会话造一条 turn + 真实 run_state，返回 ``(turnId, runStateId)``。"""
    sidUuid = uuid.UUID(sid)
    mode = await dbSession.scalar(
        text("SELECT mode FROM research_session WHERE id = :sid"), {"sid": sid}
    )
    turn = await researchModule._sessionService.appendTurn(
        dbSession, sessionId=sidUuid, role="user", content={"question": _QUESTION}
    )
    runState = ResearchRunState(session_id=sidUuid, turn_id=turn.id, mode=mode)
    dbSession.add(runState)
    await dbSession.commit()
    return turn.id, runState.id


async def _holdSession(
    dbSession: AsyncSession, sid: str, runStateId: uuid.UUID, *, status: str
) -> None:
    """把会话置成「持有某条 run_state 的执行权」的指定状态。"""
    await dbSession.execute(
        text(
            "UPDATE research_session SET status = :st, active_run_id = :rid "
            "WHERE id = :sid"
        ),
        {"st": status, "rid": runStateId, "sid": sid},
    )
    await dbSession.commit()


async def _leaseTask(
    dbSession: AsyncSession,
    sid: str,
    turnId: uuid.UUID,
    *,
    workerId: str,
    leaseSeconds: int = 300,
    claimedAt: datetime | None = None,
    kind: str = TASK_KIND_TURN,
):
    """入队 + 认领（落租约），返回台账行对象。"""
    task = await enqueueTask(
        dbSession, sessionId=uuid.UUID(sid), turnId=turnId, kind=kind
    )
    await dbSession.commit()
    claimed = await claimTask(
        dbSession,
        taskId=task.id,
        workerId=workerId,
        leaseSeconds=leaseSeconds,
        now=claimedAt,
    )
    await dbSession.commit()
    assert claimed is True, "认领必须成功（否则用例前提不成立）"
    return task


async def _taskRow(dbSession: AsyncSession, taskId: uuid.UUID) -> dict:
    """直查台账行（raw SQL：条件 UPDATE 用 ``synchronize_session=False``，ORM 对象会陈旧）。"""
    row = (
        await dbSession.execute(
            text(
                "SELECT id, kind, status, turn_id, attempt, worker_id, lease_until, error "
                "FROM research_task WHERE id = :tid"
            ),
            {"tid": taskId},
        )
    ).one()
    return dict(row._mapping)


async def _sessionState(dbSession: AsyncSession, sid: str) -> tuple[str, uuid.UUID | None]:
    row = (
        await dbSession.execute(
            text("SELECT status, active_run_id FROM research_session WHERE id = :sid"),
            {"sid": sid},
        )
    ).one()
    return str(row[0]), row[1]


def _secondSessionFactory(pg_engine) -> async_sessionmaker[AsyncSession]:
    """第二个「实例」的会话工厂（与被测实例不同的连接 ⇒ 独立事务）。"""
    return async_sessionmaker(
        pg_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )


# ---------------------------------------------------------------------------
# C03-C01：另一实例启动（租约有效）⇒ 活跃任务不变
# ---------------------------------------------------------------------------


async def test_another_instance_start_does_not_reap_live_task(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """**核心缺陷复现/回归**：实例 B 启动时，实例 A 正在跑、租约仍有效的任务**不被回收**。

    旧实现（只按 ``status='leased'`` 全量标 orphaned）在这里会把 A 的任务标成
    ``orphaned`` 并把会话打成 ``failed`` ⇒ **活跃任务被回收**、用户此后每次提交 409。
    """
    sid = await _createSession(client, authHeaders)
    turnId, runId = await _newTurnAndRun(dbSession, sid)
    await _holdSession(dbSession, sid, runId, status="running")
    t0 = datetime.now(UTC)
    task = await _leaseTask(
        dbSession, sid, turnId, workerId=_INSTANCE_A, leaseSeconds=300, claimedAt=t0
    )

    # 实例 B 启动（租约仍有效：t0+10s < t0+300s）
    reaped = await reapOrphanedTasks(
        dbSession, sessionService=ResearchSessionService(), now=t0 + timedelta(seconds=10)
    )
    await dbSession.commit()

    assert reaped == [], f"另一实例启动不得回收租约有效的活跃任务: {reaped}"
    row = await _taskRow(dbSession, task.id)
    assert row["status"] == "leased", row
    assert row["worker_id"] == _INSTANCE_A, "持有者不得被改写"
    status, run = await _sessionState(dbSession, sid)
    assert status == "running", f"活跃会话不得被打成 failed: {status}"
    assert run == runId, "活跃执行权不得被释放"


# ---------------------------------------------------------------------------
# C03-C02：过期任务两实例竞争回收 ⇒ 仅一次成功
# ---------------------------------------------------------------------------


async def test_expired_task_is_reaped_once_by_competing_instances(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
    pg_engine,
) -> None:
    """两个实例**并发**回收同一条过期任务 ⇒ 只有一个成功（原子条件 UPDATE）。

    用两个独立事务（独立连接）真并发：回收是**单条**条件 UPDATE
    （``WHERE status='leased' AND lease_until<=now``）⇒ 行锁串行化 ⇒ 一个 rowcount=1、
    另一个 rowcount=0。
    """
    sid = await _createSession(client, authHeaders)
    turnId, runId = await _newTurnAndRun(dbSession, sid)
    await _holdSession(dbSession, sid, runId, status="running")
    t0 = datetime.now(UTC)
    task = await _leaseTask(
        dbSession, sid, turnId, workerId=_INSTANCE_A, leaseSeconds=60, claimedAt=t0
    )
    expireAt = t0 + timedelta(seconds=61)

    factory = _secondSessionFactory(pg_engine)

    async def _reap() -> list[uuid.UUID]:
        async with factory() as session:
            ids = await reapOrphanedTasks(
                session, sessionService=ResearchSessionService(), now=expireAt
            )
            await session.commit()
            return ids

    results = await asyncio.gather(_reap(), _reap())
    winners = [ids for ids in results if ids]
    assert len(winners) == 1, f"过期任务只能被回收一次: {results}"
    assert winners[0] == [uuid.UUID(sid)]

    row = await _taskRow(dbSession, task.id)
    assert row["status"] == "orphaned", row
    status, run = await _sessionState(dbSession, sid)
    assert status == "failed", f"崩溃会话应落 failed 释放执行权: {status}"
    assert run is None, f"active_run_id 必须清空，否则仍是死路: {run}"


async def test_original_holder_cannot_overwrite_after_reap(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """**失主拒写**：租约被回收后，原持有者的收尾写**被拒绝**，不得覆盖新结果。

    ``finishTask`` 的条件 UPDATE 带 ``worker_id`` 守卫 ⇒ 持有者不是当前持有者时
    rowcount=0 ⇒ 台账状态保持 ``orphaned``（不被翻成 ``done``）。
    """
    sid = await _createSession(client, authHeaders)
    turnId, runId = await _newTurnAndRun(dbSession, sid)
    await _holdSession(dbSession, sid, runId, status="running")
    t0 = datetime.now(UTC)
    task = await _leaseTask(
        dbSession, sid, turnId, workerId=_INSTANCE_A, leaseSeconds=60, claimedAt=t0
    )

    await reapOrphanedTasks(
        dbSession,
        sessionService=ResearchSessionService(),
        now=t0 + timedelta(seconds=61),
    )
    await dbSession.commit()

    # 原持有者迟到地来收尾 ⇒ 必须被拒
    assert (
        await finishTask(
            dbSession, taskId=task.id, status="done", workerId=_INSTANCE_A
        )
        is False
    ), "失主的收尾写必须被拒绝"
    await dbSession.commit()
    row = await _taskRow(dbSession, task.id)
    assert row["status"] == "orphaned", f"台账不得被失主覆盖: {row['status']}"

    # 另一实例持有者（非当前持有者）同样被拒
    assert (
        await finishTask(
            dbSession, taskId=task.id, status="done", workerId=_INSTANCE_B
        )
        is False
    )


# ---------------------------------------------------------------------------
# C03-C03：已完成 / 失败任务不被反转
# ---------------------------------------------------------------------------


async def test_terminal_task_and_session_are_never_reversed(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """``done`` 会话 + 过期 ``leased`` 台账 ⇒ 台账 orphaned，但会话**仍 done**（不翻成 failed）。"""
    sid = await _createSession(client, authHeaders)
    turnId, runId = await _newTurnAndRun(dbSession, sid)
    t0 = datetime.now(UTC)
    task = await _leaseTask(
        dbSession, sid, turnId, workerId=_INSTANCE_A, leaseSeconds=60, claimedAt=t0
    )
    await dbSession.execute(
        text("UPDATE research_session SET status = 'done' WHERE id = :sid"), {"sid": sid}
    )
    await dbSession.commit()

    await reapOrphanedTasks(
        dbSession,
        sessionService=ResearchSessionService(),
        now=t0 + timedelta(seconds=61),
    )
    await dbSession.commit()

    status, _run = await _sessionState(dbSession, sid)
    assert status == "done", f"已终态会话不得被翻成 failed（丢报告）: {status}"
    row = await _taskRow(dbSession, task.id)
    assert row["status"] == "orphaned"

    # 已收尾的台账（done/failed）不被回收动
    for terminal in ("done", "failed"):
        await dbSession.execute(
            text("UPDATE research_task SET status = :st WHERE id = :tid"),
            {"st": terminal, "tid": task.id},
        )
        await dbSession.commit()
        await reapOrphanedTasks(
            dbSession,
            sessionService=ResearchSessionService(),
            now=t0 + timedelta(seconds=3600),
        )
        await dbSession.commit()
        row = await _taskRow(dbSession, task.id)
        assert row["status"] == terminal, f"终态台账不得被反转: {terminal} -> {row['status']}"


# ---------------------------------------------------------------------------
# C03-C04：长任务续租 / 崩溃 / 重启
# ---------------------------------------------------------------------------


async def test_renewed_lease_survives_reaper(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """长任务**续租**后不被回收 ⇒ 证明修法不是「只加过期过滤」。

    时序：t0 认领（租约 60s）→ t0+30s 续租（租约推到 t0+90s）→ t0+61s 回收尝试
    ⇒ 原租约虽已过期，但**续租把它推后了** ⇒ 活跃任务不变。
    """
    sid = await _createSession(client, authHeaders)
    turnId, runId = await _newTurnAndRun(dbSession, sid)
    await _holdSession(dbSession, sid, runId, status="running")
    t0 = datetime.now(UTC)
    task = await _leaseTask(
        dbSession, sid, turnId, workerId=_INSTANCE_A, leaseSeconds=60, claimedAt=t0
    )

    renewed = await renewTaskLease(
        dbSession,
        taskId=task.id,
        workerId=_INSTANCE_A,
        leaseSeconds=60,
        now=t0 + timedelta(seconds=30),
    )
    await dbSession.commit()
    assert renewed is True, "持有者必须能续租"

    reaped = await reapOrphanedTasks(
        dbSession,
        sessionService=ResearchSessionService(),
        now=t0 + timedelta(seconds=61),
    )
    await dbSession.commit()
    assert reaped == [], f"续租后的活跃任务不得被回收: {reaped}"
    row = await _taskRow(dbSession, task.id)
    assert row["status"] == "leased", row

    # 别的持有者不能续租（不是当前持有者）
    assert (
        await renewTaskLease(
            dbSession,
            taskId=task.id,
            workerId=_INSTANCE_B,
            leaseSeconds=60,
            now=t0 + timedelta(seconds=40),
        )
        is False
    ), "非持有者不得续租"


async def test_lease_renewal_is_refused_after_expiry(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """租约**已过期**后不得再续租（过期复活 = 与「失主拒写」相悖）。"""
    sid = await _createSession(client, authHeaders)
    turnId, _runId = await _newTurnAndRun(dbSession, sid)
    t0 = datetime.now(UTC)
    task = await _leaseTask(
        dbSession, sid, turnId, workerId=_INSTANCE_A, leaseSeconds=60, claimedAt=t0
    )

    assert (
        await renewTaskLease(
            dbSession,
            taskId=task.id,
            workerId=_INSTANCE_A,
            leaseSeconds=60,
            now=t0 + timedelta(seconds=61),
        )
        is False
    ), "过期租约不得复活"
    row = await _taskRow(dbSession, task.id)
    assert row["status"] == "leased", "续租失败不得改台账状态"


async def test_heartbeat_renews_lease_while_task_runs(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
    pg_engine,
) -> None:
    """**真实心跳**：任务执行期间 ``lease_until`` 被周期推前（租约 3s、每 1s 续一次）。

    这是「长任务不会因为跑得久而被回收」的**运行期**证据（不是手工调 ``renewTaskLease``）。
    """
    sid = await _createSession(client, authHeaders)
    turnId, runId = await _newTurnAndRun(dbSession, sid)
    await _holdSession(dbSession, sid, runId, status="running")
    task = await _leaseTask(
        dbSession, sid, turnId, workerId=_INSTANCE_A, leaseSeconds=3
    )
    before = (await _taskRow(dbSession, task.id))["lease_until"]

    factory = _secondSessionFactory(pg_engine)
    async with researchTaskLeaseHeartbeat(
        taskId=task.id,
        workerId=_INSTANCE_A,
        sessionFactory=factory,
        leaseSeconds=3,
        intervalSeconds=1,
    ) as state:
        await asyncio.sleep(2.2)

    after = (await _taskRow(dbSession, task.id))["lease_until"]
    assert after > before, f"心跳必须推后租约: {before} -> {after}"
    assert state.state.renewCount >= 1, f"心跳必须至少续租一次: {state.state.renewCount}"
    assert state.state.isLeaseLost is False


# ---------------------------------------------------------------------------
# C03.04：同会话不同执行号不会互相释放
# ---------------------------------------------------------------------------


async def test_reaping_older_execution_does_not_release_newer_execution(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """**同会话不同执行号互不释放**：回收第 1 轮的台账，不得废掉正在跑的**第 2 轮**。

    真实路径：某轮跑完把会话落成终态、但进程在 ``finishTask`` 之前崩了 ⇒ 台账停在
    ``leased``；用户随后提交新一轮（第 2 轮，会话 running + 持有第 2 轮的执行权）；
    此时周期回收扫到那条**过期**的第 1 轮台账 ⇒ 若释放不按执行号收口，会把正在跑的
    第 2 轮一起打成 failed 并清掉它的执行权（用户此后每次提交都 409）。
    """
    sid = await _createSession(client, authHeaders)
    turn1, run1 = await _newTurnAndRun(dbSession, sid)
    t0 = datetime.now(UTC)
    task1 = await _leaseTask(
        dbSession, sid, turn1, workerId=_INSTANCE_A, leaseSeconds=60, claimedAt=t0
    )
    # 会话推进到第 2 轮（持有第 2 轮的执行权）
    turn2, run2 = await _newTurnAndRun(dbSession, sid)
    await _holdSession(dbSession, sid, run2, status="running")

    reaped = await reapOrphanedTasks(
        dbSession,
        sessionService=ResearchSessionService(),
        now=t0 + timedelta(seconds=61),
    )
    await dbSession.commit()

    assert uuid.UUID(sid) in reaped, "第 1 轮的台账应被回收"
    row = await _taskRow(dbSession, task1.id)
    assert row["status"] == "orphaned", row

    status, run = await _sessionState(dbSession, sid)
    assert status == "running", f"第 1 轮被回收不得把第 2 轮打成 failed: {status}"
    assert run == run2, f"第 2 轮的执行权不得被第 1 轮的回收释放: {run}"
    assert turn1 != turn2


# ---------------------------------------------------------------------------
# C03.04：pending 中断的独立处置 + 未批准不自动重派
# ---------------------------------------------------------------------------


async def test_two_orphaned_turns_of_same_session_both_release_execution_right(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """**同会话两条过期台账** ⇒ 两条都要试释放（否则后一条的执行权永远不释放 ⇒ 永久 409）。

    场景（review MEDIUM-1）：第 1 轮崩了留下过期台账 T1；会话推进到第 2 轮（持有 run2）
    后第 2 轮也崩了，留下过期台账 T2。一轮回收**同时**拿到两行：

    - ``failSessionIfActiveForTurn(sid, turn1)`` ⇒ 不匹配（执行权指向 turn2）⇒ False；
    - 若实现按 sessionId **去重后跳过** ⇒ turn2 那行**永远不被试** ⇒
      会话停在 running + 持执行权 ⇒ 用户此后每次提交都 409（永久死路）。

    ⇒ 正确实现：去重只作用于**返回值**，释放动作必须逐行尝试。
    """
    sid = await _createSession(client, authHeaders)
    turn1, _run1 = await _newTurnAndRun(dbSession, sid)
    t0 = datetime.now(UTC)
    task1 = await _leaseTask(
        dbSession, sid, turn1, workerId=_INSTANCE_A, leaseSeconds=60, claimedAt=t0
    )
    # 会话推进到第 2 轮（持有 run2）
    turn2, run2 = await _newTurnAndRun(dbSession, sid)
    await _holdSession(dbSession, sid, run2, status="running")
    # 第 2 轮也崩了 ⇒ 又一条过期台账
    task2 = await _leaseTask(
        dbSession, sid, turn2, workerId=_INSTANCE_B, leaseSeconds=60, claimedAt=t0
    )

    reaped = await reapOrphanedTasks(
        dbSession,
        sessionService=ResearchSessionService(),
        now=t0 + timedelta(seconds=61),
    )
    await dbSession.commit()

    assert (await _taskRow(dbSession, task1.id))["status"] == "orphaned"
    assert (await _taskRow(dbSession, task2.id))["status"] == "orphaned"
    assert uuid.UUID(sid) in reaped, f"释放了执行权的会话应出现在回收列表: {reaped}"
    status, run = await _sessionState(dbSession, sid)
    assert status == "failed", f"第 2 轮的执行权必须被释放（否则永久 409）: {status}"
    assert run is None, f"active_run_id 必须清空: {run}"


async def test_pending_interruption_has_own_disposition_record(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """pending 中断（入队成功、认领前崩溃）⇒ **独立处置记录**（``interrupted``）。

    三条约束：

    1. 台账落**独立**终态 ``interrupted``（区别于租约过期的 ``orphaned``）+ 原因；
    2. **不动会话**（``awaiting_user`` + 仍持执行权是合法的跨重启暂停态 ⇒ 误杀用户）；
    3. **未批准不自动重派**：``interrupted`` 台账不可再被认领（重派须用户重新答检查点）。
    """
    sid = await _createSession(client, authHeaders)
    turnId, runId = await _newTurnAndRun(dbSession, sid)
    await _holdSession(dbSession, sid, runId, status="awaiting_user")
    task = await enqueueTask(
        dbSession, sessionId=uuid.UUID(sid), turnId=turnId, kind=TASK_KIND_RESUME
    )
    await dbSession.commit()

    # 宽限期已过（可控时间）
    interrupted = await markInterruptedPendingTasks(
        dbSession, now=datetime.now(UTC) + timedelta(seconds=3600), graceSeconds=300
    )
    await dbSession.commit()

    assert uuid.UUID(sid) in interrupted, f"pending 中断必须有处置记录: {interrupted}"
    row = await _taskRow(dbSession, task.id)
    assert row["status"] == "interrupted", row
    assert row["error"], "处置记录必须带原因（可观测）"

    # 会话不动
    status, run = await _sessionState(dbSession, sid)
    assert status == "awaiting_user", f"pending 中断不得动会话状态: {status}"
    assert run == runId, "pending 中断不得释放执行权"

    # 未批准不自动重派
    assert (
        await claimTask(dbSession, taskId=task.id, workerId=_INSTANCE_A) is False
    ), "已处置的中断台账不得被自动重派"


async def test_fresh_pending_task_is_not_treated_as_interrupted(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """**活实例里刚入队的 pending 不得被误判为中断**（宽限期内不动）。"""
    sid = await _createSession(client, authHeaders)
    turnId, _runId = await _newTurnAndRun(dbSession, sid)
    task = await enqueueTask(
        dbSession, sessionId=uuid.UUID(sid), turnId=turnId, kind=TASK_KIND_TURN
    )
    await dbSession.commit()

    interrupted = await markInterruptedPendingTasks(
        dbSession, now=datetime.now(UTC), graceSeconds=300
    )
    await dbSession.commit()
    assert interrupted == [], f"宽限期内的 pending 不得被处置: {interrupted}"
    row = await _taskRow(dbSession, task.id)
    assert row["status"] == "pending", row


# ---------------------------------------------------------------------------
# 崩溃后可恢复（有界，不是永久死路）
# ---------------------------------------------------------------------------


async def test_crashed_session_is_recovered_after_lease_expiry(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """崩溃 ⇒ 租约到期后回收 ⇒ 会话落 failed 释放执行权 ⇒ ``POST /turns`` 恢复可用（202）。

    这是本 Task 的用户可见价值：崩过一次之后，用户不再被**永久** 409 锁死
    （恢复时间从「永久」变成「有界」：租约时长 + 回收周期）。
    """
    sid = await _createSession(client, authHeaders)
    turnId, runId = await _newTurnAndRun(dbSession, sid)
    await _holdSession(dbSession, sid, runId, status="running")
    t0 = datetime.now(UTC)
    task = await _leaseTask(
        dbSession, sid, turnId, workerId=_INSTANCE_A, leaseSeconds=60, claimedAt=t0
    )

    # 崩溃态下新提交确实被挡住（证明「死路」真实存在，用例不形同虚设）
    accepted = await client.post(
        f"{_BASE}/sessions/{sid}/turns", json={"question": _QUESTION}, headers=authHeaders
    )
    assert accepted.status_code == 409, accepted.text

    await reapOrphanedTasks(
        dbSession,
        sessionService=ResearchSessionService(),
        now=t0 + timedelta(seconds=61),
    )
    await dbSession.commit()

    row = await _taskRow(dbSession, task.id)
    assert row["status"] == "orphaned", row
    status, run = await _sessionState(dbSession, sid)
    assert status == "failed", status
    assert run is None, run

    # 端到端：现在新提交必须被接受（不再是 409）
    accepted = await client.post(
        f"{_BASE}/sessions/{sid}/turns", json={"question": _QUESTION}, headers=authHeaders
    )
    assert accepted.status_code == 202, accepted.text
