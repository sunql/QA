"""P1-03.T04 第四批：本体发布号 + 工具调用版本（迁移 0212）。

任务书（P1-03 T04）：*本体和工具记录发布号或调用版本，不记录明文密钥或原始敏感结果。*

- **本体发布号** → ``session_message.semantic_release_id``（逐条回答的快照；
  ``session_query_state.semantic_release_id`` 是会话级「下一轮钉住」的版本，会被
  下一轮覆写 ⇒ 不能当历史快照）。
- **工具调用版本** → ``agent_orchestration_step.tool_version``（TOOL 步骤创建时
  的 ``AgentToolConfig.version`` 快照）。

NULL = 未知（没走快照 / 降级直读 / 存量行），不回填。
真实 PostgreSQL。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.agent_orchestration_models import (
    AgentOrchestrationRun,
    AgentOrchestrationStep,
)
from app.domain.models import SessionMessage
from app.services.agent_orchestration_store import AgentOrchestrationStore
from app.services.chat_service import ChatService
from app.tests import _pg_support

pytestmark = pytest.mark.asyncio


class TestSemanticReleaseIdOnMessage:
    """``session_message.semantic_release_id``：逐条回答的本体发布号快照。"""

    async def test_assistant_row_carries_semantic_release_id(
        self, dbSession: AsyncSession
    ) -> None:
        svc = ChatService()
        await svc._storeSessionMessages(
            dbSession,
            "s-p103-t04-release",
            question="各供应商的收货数量汇总",
            answer="查询完成",
            sql="SELECT NAME, SUM(QTY) FROM PRECEIPT GROUP BY NAME",
            semantic_release_id=7,
        )
        rows = (
            (
                await dbSession.execute(
                    select(SessionMessage)
                    .where(SessionMessage.session_id == "s-p103-t04-release")
                    .order_by(SessionMessage.id.asc())
                )
            )
            .scalars()
            .all()
        )
        assistant = next(r for r in rows if r.role == "assistant")
        user = next(r for r in rows if r.role == "user")
        assert assistant.semantic_release_id == 7
        assert user.semantic_release_id is None

    async def test_default_semantic_release_id_is_null(
        self, dbSession: AsyncSession
    ) -> None:
        """没走快照 / 降级直读 ⇒ NULL = 未知（不猜、不回填）。"""
        svc = ChatService()
        await svc._storeSessionMessages(
            dbSession,
            "s-p103-t04-release-null",
            question="你好",
            answer="你好，有什么可以帮您？",
            sql=None,
        )
        row = (
            await dbSession.execute(
                select(SessionMessage).where(
                    SessionMessage.session_id == "s-p103-t04-release-null",
                    SessionMessage.role == "assistant",
                )
            )
        ).scalar_one()
        assert row.semantic_release_id is None


def _runRow(**overrides: Any) -> AgentOrchestrationRun:
    values: dict[str, Any] = {
        "run_id": str(uuid4()),
        "agent_code": "t04-version-agent",
        "profile_revision": 1,
        "instructions_snapshot": "instructions",
        "tool_bindings_snapshot": [],
        "max_observation_chars": 1000,
        "question": "how many suppliers?",
        "created_by": "tester",
        "model_config_id": 1,
        "status": "QUEUED",
        "max_iterations": 5,
        "max_tool_calls": 5,
        "max_cost_usd": Decimal("1"),
        "timeout_seconds": 60,
    }
    values.update(overrides)
    return AgentOrchestrationRun(**values)


@pytest.fixture()
async def sessionFactory(
    pg_engine: Any,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    await _pg_support._truncateAll(pg_engine)
    factory = async_sessionmaker(
        pg_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    yield factory
    await _pg_support._truncateAll(pg_engine)


class TestToolVersionOnStep:
    """``agent_orchestration_step.tool_version``：TOOL 步骤的调用版本快照。"""

    async def test_tool_step_records_tool_version(
        self, sessionFactory: async_sessionmaker[AsyncSession]
    ) -> None:
        store = AgentOrchestrationStore()
        now = datetime.now(UTC)
        async with sessionFactory() as session:
            session.add(_runRow())
            await session.commit()
        async with sessionFactory() as session:
            run = await store.claimNext(session, "worker-t04", 60, now)
            assert run is not None
            planStep = await store.getOrCreatePlanStep(
                session, run, "worker-t04", now
            )
            toolStep = await store.getOrCreateToolStep(
                session,
                run,
                planStep,
                "worker-t04",
                now,
                "wiki_search",
                {"query": "x"},
                toolVersion=3,
            )
            stepId = toolStep.id

        async with sessionFactory() as session:
            row = await session.get(AgentOrchestrationStep, stepId)
            assert row is not None
            assert row.tool_name == "wiki_search"
            assert row.tool_version == 3

    async def test_tool_version_defaults_to_null(
        self, sessionFactory: async_sessionmaker[AsyncSession]
    ) -> None:
        """不传 toolVersion ⇒ NULL = 未知。"""
        store = AgentOrchestrationStore()
        now = datetime.now(UTC)
        async with sessionFactory() as session:
            session.add(_runRow())
            await session.commit()
        async with sessionFactory() as session:
            run = await store.claimNext(session, "worker-t04", 60, now)
            assert run is not None
            planStep = await store.getOrCreatePlanStep(
                session, run, "worker-t04", now
            )
            toolStep = await store.getOrCreateToolStep(
                session, run, planStep, "worker-t04", now, "wiki_search", {}
            )
            stepId = toolStep.id
        async with sessionFactory() as session:
            row = await session.get(AgentOrchestrationStep, stepId)
            assert row is not None
            assert row.tool_version is None
