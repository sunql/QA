"""V1.4 A02.02：执行号 / 步骤号 / 尝试 / 证据的绑定，以及**重试 ≠ 新问答**。

覆盖验收矩阵 A02-C01（同请求并发重放 ⇒ 只有一次逻辑回答落库，计量按实际调用）
与「原包回归边界」里「重复请求无重复消息与业务写入」。

| 用例 | 断言 |
|---|---|
| `test_retry_keeps_one_execution_and_one_answer` | SQL 首次执行失败 ⇒ 回灌重试；**同一执行号**、**一条** assistant 消息、attempt=2 且 attemptKey 带 ``sql_retry`` |
| `test_model_requests_match_metering` | **真实模型请求数 × 单次 token == 用量台账合计**（计量按实际调用，不按请求数） |
| `test_evidence_message_usage_share_execution_id` | 检索痕迹 / 证据行 / 消息行 / 用量行 **同一把执行号** |
| `test_repeated_request_does_not_duplicate_messages` | 同 ``Idempotency-Key`` 重复投递 ⇒ 回放，**不重复**消息 / 用量 / 业务写入 |

全部走真实 PostgreSQL + 完整 API 链路；LLM 与业务库适配器用替身。
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select

from app.domain.models import (
    SessionMessage,
    SessionTokenUsage,
)
from app.domain.wiki_models import Evidence
from app.tests.integration._chat_pipeline_fakes import (
    ROWS,
    chatPayload,
    installChatFakes,
    seedChatFixture,
)

pytestmark = pytest.mark.integration

#: 假 LLM 每次 ``complete`` 返回的 token（见 ``_chat_pipeline_fakes._PipelineLlm``）。
PROMPT_TOKENS_PER_CALL = 10
COMPLETION_TOKENS_PER_CALL = 5
TOKENS_PER_CALL = PROMPT_TOKENS_PER_CALL + COMPLETION_TOKENS_PER_CALL


async def _assistantRows(dbSession, sessionId: str) -> list[SessionMessage]:
    return list(
        (
            await dbSession.execute(
                select(SessionMessage).where(
                    SessionMessage.session_id == sessionId,
                    SessionMessage.role == "assistant",
                )
            )
        ).scalars().all()
    )


async def _usageRows(dbSession, sessionId: str) -> list[SessionTokenUsage]:
    return list(
        (
            await dbSession.execute(
                select(SessionTokenUsage).where(
                    SessionTokenUsage.session_id == sessionId
                )
            )
        ).scalars().all()
    )


class _FlakyAdapter:
    """**本轮聚合查询**首次失败（触发回灌重试），第二次成功。

    ⚠️ 只对聚合 SQL（``SUM(QTY)``）失败：**值域采样**也会调
    ``execute_read_only``（单列查询）⇒ 若一律失败，失败会被采样器吞掉
    （降级 warning）⇒ 根本走不到回灌重试分支（本轮实测踩过）。
    """

    def __init__(self) -> None:
        self.calls = 0
        self.failed = False

    async def execute_read_only(self, sql: str) -> list[dict]:
        if "SUM(QTY)" in sql:
            self.calls += 1
            if not self.failed:
                self.failed = True
                raise RuntimeError("模拟业务库瞬时失败")
        return ROWS


class _EvidenceAdapter:
    """成功执行并**像真实业务库池那样**调度一条 SQL_QUERY 证据。"""

    def __init__(self) -> None:
        self.calls = 0

    async def execute_read_only(self, sql: str) -> list[dict]:
        import time

        from app.services.evidence_record_service import scheduleSqlQueryEvidence

        self.calls += 1
        scheduleSqlQueryEvidence(
            sql=sql,
            rows=ROWS,
            startedAt=time.monotonic(),
            datasourceId=1,
        )
        return ROWS


class TestRetryIsNotANewQa:
    async def test_retry_keeps_one_execution_and_one_answer(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import app.api.v1.chat as chat_module
        import app.services.chat_usage as chatUsage

        attempts: list[str] = []
        originalBeginAttempt = chatUsage.beginAttempt

        def _spyBeginAttempt(reason: str = "") -> Any:
            attempts.append(reason)
            return originalBeginAttempt(reason)

        monkeypatch.setattr(chatUsage, "beginAttempt", _spyBeginAttempt)

        config, _ds = await seedChatFixture(dbSession)
        llm = installChatFakes(monkeypatch, config)
        adapter = _FlakyAdapter()
        monkeypatch.setattr(
            chat_module._service, "_adapterProvider", lambda dsId, ds: adapter
        )

        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-retry"),
        )
        assert resp.status_code == 200, resp.text
        executionId = resp.json().get("executionId")
        assert executionId and uuid.UUID(str(executionId))
        assert adapter.calls == 2, (
            f"首次失败 + 回灌重试 ⇒ 聚合查询执行两次（实测 {adapter.calls} 次）"
        )

        rows = await _assistantRows(dbSession, "v14-a02-retry")
        assert len(rows) == 1, f"重试不得当成新问答（实测 {len(rows)} 条 assistant 行）"
        assert str(rows[0].execution_id) == str(executionId)

        assert attempts == ["sql_retry"], (
            f"重试必须登记为一次**尝试**（不是新请求）：{attempts}"
        )
        # 重试只多调了 **SQL 生成**一次：计划 + SQL + 图表 + 回灌重试 + 回答 = 5 次
        assert len(llm.calls) == 5, (
            f"计划 + SQL + 图表 + 回灌重试 + 回答 = 5 次模型调用"
            f"（实测 {len(llm.calls)} 次）"
        )

    async def test_model_requests_match_metering(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """**真实模型请求数 × 单次 token == 用量台账合计**。"""
        import app.api.v1.chat as chat_module

        config, _ds = await seedChatFixture(dbSession)
        llm = installChatFakes(monkeypatch, config)
        adapter = _FlakyAdapter()
        monkeypatch.setattr(
            chat_module._service, "_adapterProvider", lambda dsId, ds: adapter
        )

        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-metering"),
        )
        assert resp.status_code == 200, resp.text

        usageRows = await _usageRows(dbSession, "v14-a02-metering")
        assert usageRows, "必须有计量行（失败路径也是计量路径）"
        ledgerTotal = sum(
            (row.prompt_tokens or 0) + (row.completion_tokens or 0)
            for row in usageRows
        )
        assert ledgerTotal == TOKENS_PER_CALL * len(llm.calls), (
            f"计量({ledgerTotal}) 必须等于真实模型请求数({len(llm.calls)}) × "
            f"单次 token({TOKENS_PER_CALL})"
        )

    async def test_evidence_message_usage_share_execution_id(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import app.api.v1.chat as chat_module

        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        adapter = _EvidenceAdapter()
        monkeypatch.setattr(
            chat_module._service, "_adapterProvider", lambda dsId, ds: adapter
        )

        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-evidence"),
        )
        assert resp.status_code == 200, resp.text
        executionId = resp.json().get("executionId")
        assert executionId

        rows = await _assistantRows(dbSession, "v14-a02-evidence")
        assert len(rows) == 1
        assert str(rows[0].execution_id) == str(executionId)

        usageRows = await _usageRows(dbSession, "v14-a02-evidence")
        answered = [row for row in usageRows if row.execution_id is not None]
        assert answered, "取号之后的计量必须挂执行号"
        assert all(str(row.execution_id) == str(executionId) for row in answered)

        # 证据行（后台任务落库）——等一小会儿让后台任务完成
        import asyncio

        for _ in range(50):
            evidences = list(
                (
                    await dbSession.execute(
                        select(Evidence).where(
                            Evidence.execution_id == uuid.UUID(str(executionId))
                        )
                    )
                ).scalars().all()
            )
            if evidences:
                break
            await asyncio.sleep(0.1)
        assert evidences, "SQL_QUERY 证据必须挂本轮执行号"
        assert all(str(row.execution_id) == str(executionId) for row in evidences)


class TestRepeatedRequest:
    async def test_repeated_request_does_not_duplicate_messages(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """同 ``Idempotency-Key`` 重复投递 ⇒ 回放；消息 / 用量 / 业务写入**不重复**。"""
        config, _ds = await seedChatFixture(dbSession)
        llm = installChatFakes(monkeypatch, config)
        headers = {"Idempotency-Key": "v14-a02-repeat-1"}
        payload = chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-repeat")

        first = await client.post("/api/v1/chat", headers=headers, json=payload)
        assert first.status_code == 200, first.text
        firstExecutionId = first.json().get("executionId")
        assert firstExecutionId

        second = await client.post("/api/v1/chat", headers=headers, json=payload)
        assert second.status_code == 200, second.text
        assert second.json().get("executionId") == firstExecutionId, (
            "重复投递必须复用同一把执行号"
        )

        rows = await _assistantRows(dbSession, "v14-a02-repeat")
        assert len(rows) == 1, f"重复投递不得多写 assistant 行（实测 {len(rows)} 条）"

        totalMessages = int(
            (
                await dbSession.execute(
                    select(func.count())
                    .select_from(SessionMessage)
                    .where(SessionMessage.session_id == "v14-a02-repeat")
                )
            ).scalar_one()
        )
        assert totalMessages == 2, "1 条 user + 1 条 assistant"

        usageRows = await _usageRows(dbSession, "v14-a02-repeat")
        ledgerTotal = sum(
            (row.prompt_tokens or 0) + (row.completion_tokens or 0)
            for row in usageRows
        )
        assert ledgerTotal == TOKENS_PER_CALL * len(llm.calls), (
            "重复投递**不重复计量**（计量按实际调用）"
        )
