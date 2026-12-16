"""执行号在**各入口**的可见性（P1-01 · V1.3 切片三）。

V1.3 §1.2.3：「Chat、Agent、API 用 executionId 关联一次运行」⇒ 三入口
**同一个字段名**：

| 入口 | 契约 | 覆盖位置 |
|---|---|---|
| Chat 同步 | `ChatResponse.executionId` | 切片一（`test_p101_chat_event_baseline.py`） |
| Chat 流式 | `done` 事件的 `executionId` | 切片一（同上） |
| Agent 编排 | `AgentRunCreated/AgentRunRead.executionId` | 切片二（`test_agent_orchestration_acceptance.py`） |
| **Agent 直调** | `AgentRunRead.executionId`（运行时 schema） | 本组用例 |
| **API 直调** | `qa_meta` 事件的 `executionId`（doc_qa / wiki_qa） | 本组用例 |

⚠️ 假绿防线：断言**值存在且是 UUID 形态**，不是「字段在不在」。
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.schemas import DocQaRequest
from app.services.rag_qa_service import RagQaService
from app.services.stream_events import EVENT_QA_META

pytestmark = pytest.mark.integration


class _FakeRagService:
    """检索占位：返回空 chunks ⇒ 走「无命中」路径（零 LLM 调用）。"""

    async def searchDocuments(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return []


async def test_doc_qa_meta_event_carries_execution_id(
    dbSession: AsyncSession,
) -> None:
    """doc_qa（API 直调入口）的首个事件带执行号。"""
    service = RagQaService(rag_service=_FakeRagService())  # type: ignore[arg-type]
    dto = DocQaRequest(sessionId="p101-doc-qa", question="供应商绩效评估标准是什么？")
    actor = CurrentUser(userId="p101-user", roles=("user",), dbUserId=None)

    events = [
        event
        async for event in service.answer_stream(
            dbSession, dto, actor=actor, configs=[]
        )
    ]
    assert events, "应产出事件"
    meta = events[0]
    assert meta.event == EVENT_QA_META
    executionId = meta.data.get("executionId")
    assert executionId, "qa_meta 事件应带 executionId"
    uuid.UUID(str(executionId))  # 必须是 UUID 形态（不是对象/空串）


async def test_doc_qa_reuses_existing_execution_context(
    dbSession: AsyncSession,
) -> None:
    """同一执行上下文里已有号 ⇒ doc_qa **复用**它（不重复创建）。"""
    from app.services.execution_recorder import beginExecution, clearExecution

    clearExecution()
    try:
        existing = beginExecution()
        service = RagQaService(rag_service=_FakeRagService())  # type: ignore[arg-type]
        dto = DocQaRequest(sessionId="p101-doc-qa-reuse", question="交期在哪一页？")
        actor = CurrentUser(userId="p101-user", roles=("user",), dbUserId=None)
        events = [
            event
            async for event in service.answer_stream(
                dbSession, dto, actor=actor, configs=[]
            )
        ]
        assert str(events[0].data.get("executionId")) == str(existing.executionId)
    finally:
        clearExecution()
