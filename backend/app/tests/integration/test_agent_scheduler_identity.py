"""定时调度的**执行身份**（数据表权限分支 0202 / 复审 I2）。

调度作业原先固定以 ``scope_kind="system"`` 执行 ⇒ ``assertTablesAllowed``
立即返回 ⇒ L0（数据源可见性）+ L1（表级 ACL）**全部跳过**；而调度作业没有
身份，``agent_tools_procurement._resolveBusinessDatasource`` 还会回退到
「默认活跃业务源」去查数据 ⇒ 定时任务对业务库的读**完全不受表 ACL 约束**
（与编排 runner 的「身份不可还原 ⇒ 暂停」是同一类洞）。

0202 之后：调度行带 ``user_id`` ⇒ 以该用户身份执行（表 ACL 对定时任务同样
生效）；身份不可还原 ⇒ **跳过该次执行**并留 error 运行日志（不放行）。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.enums import (
    AgentResponseLatency,
    AgentStatus,
    AgentTriggerType,
)
from app.domain.models import AgentDefinition, AgentSchedule, User
from app.domain.schemas import AgentScheduleCreate
from app.infrastructure.request_scope import currentScope
from app.services.agent_scheduler_service import AgentSchedulerService

pytestmark = pytest.mark.asyncio

_NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


class _FakeRuntime:
    """假运行时：记录调用与当时的 RequestScope。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.scopes: list[Any] = []

    async def run(
        self,
        session: AsyncSession,
        agent_code: str,
        input_text: str,
        *,
        actor: str | None = None,
        llm_factory: Any = None,
        llm_config: Any = None,
        user: Any = None,
        datasource: Any = None,
    ) -> Any:
        self.calls.append(
            {
                "agentCode": agent_code,
                "inputText": input_text,
                "actor": actor,
                "user": user,
                "datasource": datasource,
            }
        )
        self.scopes.append(currentScope())
        return SimpleNamespace(
            answer="ok",
            tokens_used=0,
            cost=Decimal("0"),
        )


async def _seedUser(session: AsyncSession, username: str) -> User:
    user = User(username=username, display_name=username)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def _seedAgent(session: AsyncSession, code: str) -> AgentDefinition:
    agent = AgentDefinition(
        agent_code=code,
        agent_name=f"{code} 调度身份测试",
        trigger_type=AgentTriggerType.SCHEDULED,
        response_latency=AgentResponseLatency.BATCH,
        data_domains=["PROCUREMENT"],
        data_layers=["FEATURE"],
        status=AgentStatus.ACTIVE,
        version="v1.0",
        owner="bob",
    )
    session.add(agent)
    await session.commit()
    await session.refresh(agent)
    return agent


async def _seedSchedule(
    session: AsyncSession,
    agent: AgentDefinition,
    *,
    userId: int | None,
) -> AgentSchedule:
    schedule = AgentSchedule(
        agent_id=agent.id,
        cron_expression="0 9 * * *",
        params={"input": "供应商 100001 风险等级"},
        is_active=True,
        next_run_at=_NOW - timedelta(minutes=1),
        user_id=userId,
    )
    session.add(schedule)
    await session.commit()
    await session.refresh(schedule)
    return schedule


async def test_schedule_runs_with_owner_user_scope(
    dbSession: AsyncSession,
) -> None:
    """调度行有 user_id ⇒ 以该用户身份执行（scope_kind=user），不再回落 system。"""
    user = await _seedUser(dbSession, "sched-user")
    agent = await _seedAgent(dbSession, "SCHED_IDENTITY_AGENT")
    schedule = await _seedSchedule(dbSession, agent, userId=user.id)

    runtime = _FakeRuntime()
    service = AgentSchedulerService(runtime=runtime)  # type: ignore[arg-type]

    log = await service.runSchedule(dbSession, schedule, _NOW)

    assert log is not None
    assert log.status == "success"
    assert runtime.calls, "调度没有真正执行"
    scope = runtime.scopes[0]
    assert scope is not None
    assert scope.scope_kind == "user"
    assert scope.user_id == user.id
    # T06 行谓词 source=SELF 的绑定值是**用户名**（员工号），调度作用域必须带上。
    assert scope.username == "sched-user"
    assert scope.application == "scheduler"
    # 身份随调用透传（工具层据此做 L0/L1 判定）
    assert runtime.calls[0]["user"] is not None
    assert runtime.calls[0]["user"].dbUserId == user.id


async def test_schedule_skips_when_identity_unrestorable(
    dbSession: AsyncSession,
) -> None:
    """身份不可还原（user_id 为空 / 用户已删）⇒ 跳过执行并留 error 日志。

    **不放行**：旧实现在这里回落 ``scope_kind="system"`` ⇒ 表 ACL 对定时任务
    完全失效（复审 I2）。
    """
    agent = await _seedAgent(dbSession, "SCHED_NO_IDENTITY_AGENT")
    schedule = await _seedSchedule(dbSession, agent, userId=None)

    runtime = _FakeRuntime()
    service = AgentSchedulerService(runtime=runtime)  # type: ignore[arg-type]

    log = await service.runSchedule(dbSession, schedule, _NOW)

    assert runtime.calls == [], "身份不可还原时不得执行 Agent"
    assert log is not None
    assert log.status == "error"
    assert "身份" in (log.error or "")


async def test_create_schedule_defaults_to_creator_user(
    dbSession: AsyncSession,
) -> None:
    """新建调度默认落**创建者**为执行身份（否则首次执行就会被跳过）。"""
    user = await _seedUser(dbSession, "sched-creator")
    agent = await _seedAgent(dbSession, "SCHED_CREATE_AGENT")
    creator = CurrentUser(
        userId="sched-creator", roles=("admin",), dbUserId=user.id
    )

    service = AgentSchedulerService()
    read = await service.createSchedule(
        dbSession,
        agent.agent_code,
        AgentScheduleCreate(cron_expression="0 9 * * *", params={"input": "x"}),
        creator,
    )

    assert read.user_id == user.id


async def test_create_schedule_rejects_unknown_identity_user(
    dbSession: AsyncSession,
) -> None:
    """显式传一个不存在的 user_id ⇒ 创建即失败（别建出永远被跳过的调度）。"""
    agent = await _seedAgent(dbSession, "SCHED_BAD_IDENTITY_AGENT")
    creator = CurrentUser(userId="bob", roles=("admin",), dbUserId=None)

    service = AgentSchedulerService()
    with pytest.raises(Exception):
        await service.createSchedule(
            dbSession,
            agent.agent_code,
            AgentScheduleCreate(
                cron_expression="0 9 * * *", params={"input": "x"}, user_id=999999
            ),
            creator,
        )


async def test_toggle_schedule_preserves_identity(
    dbSession: AsyncSession,
) -> None:
    """编辑（启停）不改写执行身份：有身份保持原用户，缺身份保持 NULL（不会悄悄回填）。"""
    user = await _seedUser(dbSession, "sched-toggle-user")
    agent = await _seedAgent(dbSession, "SCHED_TOGGLE_AGENT")
    schedule = await _seedSchedule(dbSession, agent, userId=user.id)
    missing = await _seedSchedule(dbSession, agent, userId=None)
    actor = CurrentUser(userId="bob", roles=("admin",), dbUserId=user.id)
    service = AgentSchedulerService()

    toggled = await service.toggleSchedule(
        dbSession, agent.agent_code, schedule.id, actor
    )
    assert toggled.is_active is False
    assert toggled.user_id == user.id

    toggledMissing = await service.toggleSchedule(
        dbSession, agent.agent_code, missing.id, actor
    )
    assert toggledMissing.is_active is False
    assert toggledMissing.user_id is None
