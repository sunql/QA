"""C03 · V1.4 **缺陷复现**（同一份文件可在「修复前」与「修复后」两版上跑）。

⚠️ **只用修复前就存在的 API**（``enqueueTask`` / ``claimTask`` /
``reapOrphanedTasks`` + 裸 SQL）⇒ 基线（RED）与修复后（GREEN）跑的是**同一份断言**，
差异只来自实现。**刻意不用** ``now=`` / ``renewTaskLease`` / ``lease_token`` 等新 API
（基线上不存在 ⇒ 只能报 ImportError，证明不了缺陷）。

缺陷（V24）：

1. **启动回收只按 ``status='leased'``** ⇒ 副本 A 启动会**误杀**副本 B 正在跑的任务
   （B 的租约仍有效），并把 B 的活动会话打成 ``failed`` ⇒ 用户此后每次提交都 409。
2. **释放执行权不按执行号收口** ⇒ 回收**第 1 轮**的过期台账时，会把同会话**正在跑的
   第 2 轮**一起打成 failed 并清掉它的执行权。

判据（修复后必须成立）：

- 场景一：租约**有效**的任务 ⇒ 回收**不动**它（台账仍 ``leased``、会话仍 ``running``、
  ``active_run_id`` 不变）。
- 场景二：租约**已过期**的第 1 轮台账 ⇒ 台账标 ``orphaned``，但会话**仍在跑第 2 轮**
  ⇒ 状态仍 ``running``、``active_run_id`` 仍指向第 2 轮。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import research as researchModule
from app.domain.enums import DataSourceType
from app.domain.models import DataSource
from app.domain.research_models import ResearchRunState
from app.infrastructure.security.crypto import encryptApiKey
from app.models.rbac import User
from app.services.research_session_service import ResearchSessionService
from app.services.research_task_service import (
    TASK_KIND_TURN,
    claimTask,
    enqueueTask,
    reapOrphanedTasks,
)

pytestmark = pytest.mark.asyncio

_BASE = "/api/v1/research"
_QUESTION = "供应商收货量为什么下降"


async def _seedDatasource(dbSession: AsyncSession) -> DataSource:
    ds = DataSource(
        name=f"c03-repro-oracle-{uuid.uuid4().hex[:8]}",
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
            username="c03-repro-user",
            display_name="repro",
            email=None,
            enabled=True,
            password_hash=None,
        )
    )
    await dbSession.commit()
    await _seedDatasource(dbSession)
    return {"X-User-Id": "c03-repro-user"}


async def _createSession(client: AsyncClient, headers: dict[str, str]) -> str:
    created = await client.post(
        f"{_BASE}/sessions", json={"question": _QUESTION}, headers=headers
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


async def _newTurnAndRun(
    dbSession: AsyncSession, sid: str
) -> tuple[uuid.UUID, uuid.UUID]:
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
    await dbSession.execute(
        text(
            "UPDATE research_session SET status = :st, active_run_id = :rid "
            "WHERE id = :sid"
        ),
        {"st": status, "rid": runStateId, "sid": sid},
    )
    await dbSession.commit()


async def _expireLease(dbSession: AsyncSession, taskId: uuid.UUID) -> None:
    """把租约拨到过去（裸 SQL ⇒ 基线与修复后都能用）。"""
    await dbSession.execute(
        text(
            "UPDATE research_task SET lease_until = :past WHERE id = :tid"
        ),
        {"past": datetime.now(UTC) - timedelta(seconds=60), "tid": taskId},
    )
    await dbSession.commit()


async def _taskStatus(dbSession: AsyncSession, taskId: uuid.UUID) -> str:
    return str(
        await dbSession.scalar(
            text("SELECT status FROM research_task WHERE id = :tid"), {"tid": taskId}
        )
    )


async def _sessionState(dbSession: AsyncSession, sid: str) -> tuple[str, uuid.UUID | None]:
    row = (
        await dbSession.execute(
            text("SELECT status, active_run_id FROM research_session WHERE id = :sid"),
            {"sid": sid},
        )
    ).one()
    return str(row[0]), row[1]


async def test_scenario_one_live_task_must_not_be_reaped(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """场景一：另一实例启动（租约有效）⇒ 活跃任务**不被回收**。"""
    sid = await _createSession(client, authHeaders)
    turnId, runId = await _newTurnAndRun(dbSession, sid)
    await _holdSession(dbSession, sid, runId, status="running")
    task = await enqueueTask(
        dbSession, sessionId=uuid.UUID(sid), turnId=turnId, kind=TASK_KIND_TURN
    )
    await dbSession.commit()
    assert await claimTask(dbSession, taskId=task.id, workerId="instance-a") is True
    await dbSession.commit()

    reaped = await reapOrphanedTasks(dbSession, sessionService=ResearchSessionService())
    await dbSession.commit()

    assert reaped == [], f"【缺陷】另一实例启动回收了租约有效的活跃任务: {reaped}"
    assert await _taskStatus(dbSession, task.id) == "leased", "【缺陷】活跃台账被标 orphaned"
    status, run = await _sessionState(dbSession, sid)
    assert status == "running", f"【缺陷】活跃会话被打成 {status}"
    assert run == runId, "【缺陷】活跃执行权被释放"


async def test_scenario_two_older_execution_must_not_release_newer_execution(
    client: AsyncClient,
    dbSession: AsyncSession,
    authHeaders: dict[str, str],
) -> None:
    """场景二：回收第 1 轮的过期台账 ⇒ 不得废掉同会话**正在跑的第 2 轮**。"""
    sid = await _createSession(client, authHeaders)
    turn1, _run1 = await _newTurnAndRun(dbSession, sid)
    task1 = await enqueueTask(
        dbSession, sessionId=uuid.UUID(sid), turnId=turn1, kind=TASK_KIND_TURN
    )
    await dbSession.commit()
    assert await claimTask(dbSession, taskId=task1.id, workerId="instance-a") is True
    await dbSession.commit()
    await _expireLease(dbSession, task1.id)

    # 会话推进到第 2 轮（持有第 2 轮的执行权）
    _turn2, run2 = await _newTurnAndRun(dbSession, sid)
    await _holdSession(dbSession, sid, run2, status="running")

    await reapOrphanedTasks(dbSession, sessionService=ResearchSessionService())
    await dbSession.commit()

    assert await _taskStatus(dbSession, task1.id) == "orphaned", "过期台账应被回收"
    status, run = await _sessionState(dbSession, sid)
    assert status == "running", f"【缺陷】第 1 轮被回收把第 2 轮打成 {status}"
    assert run == run2, "【缺陷】第 1 轮被回收释放了第 2 轮的执行权"
