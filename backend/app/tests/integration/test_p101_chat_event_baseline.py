"""P1-01 旧链路**事件基线**（同步 / 流式 / 多轮 / 取消 / 重试）。

这是 P1-01「Chat 编排重构」的**重构前锚点**。计划（V1.2 §4）W1 的第一条就是
「立即录制同步、流式、多轮、取消和重试事件；替换旧路径等首批基线及模型网关」。

产物：``docs/1211/1214/P1-01/chat-event-baseline.json``（**签入仓库**）

录法：
- ``P101_RECORD=1`` ⇒ 重写产物（改旧链路时显式重录）；
- 默认 ⇒ **断言产物 == 当前行为** ⇒ 旧链路的事件序列被动过即红
  ⇒ 重构后必须逐项对照（计划：逐入口对照，无授权放宽或事实退化，可切回）。

⚠️ **录制口径**：录**事件名与键集**（形状），不录答案正文 / 数据值 ——
事实内容随语料变，**事件形状**才是重构必须保证不变的东西。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import SessionMessage, SessionQueryState
from app.tests.integration._chat_pipeline_fakes import (
    chatPayload,
    installChatFakes,
    seedChatFixture,
)

pytestmark = pytest.mark.integration

#: 产物路径（仓库根下 docs/1211/1214/P1-01/）
_REPO_ROOT = Path(__file__).resolve().parents[4]
_ARTIFACT = _REPO_ROOT / "docs" / "1211" / "1214" / "P1-01" / "chat-event-baseline.json"


def _parseSse(text: str) -> list[tuple[str, dict[str, Any]]]:
    """把 SSE 文本解析成 [(event, data)]（按帧序）。"""
    frames: list[tuple[str, dict[str, Any]]] = []
    for chunk in text.split("\n\n"):
        if not chunk.strip():
            continue
        event = ""
        data = ""
        for line in chunk.splitlines():
            if line.startswith("event:"):
                event = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data += line[len("data:") :].strip()
        if not event:
            continue
        try:
            payload = json.loads(data) if data else {}
        except json.JSONDecodeError:
            payload = {"_raw": data[:120]}
        frames.append((event, payload))
    return frames


async def _stateOf(dbSession: AsyncSession, sessionId: str) -> dict[str, Any]:
    row = (
        await dbSession.execute(
            select(SessionQueryState).where(SessionQueryState.session_id == sessionId)
        )
    ).scalar_one_or_none()
    if row is None:
        return {"exists": False}
    return {
        "exists": True,
        "turnCount": row.turn_count,
        "hasExecutionId": bool(row.last_execution_id),
        "hasInheritanceSnapshot": row.inheritance_snapshot is not None,
        "hasPolicyFingerprint": row.policy_fingerprint is not None,
        "hasSql": bool(row.last_sql),
    }


async def _messageCount(dbSession: AsyncSession, sessionId: str) -> int:
    return int(
        (
            await dbSession.execute(
                select(func.count())
                .select_from(SessionMessage)
                .where(SessionMessage.session_id == sessionId)
            )
        ).scalar_one()
    )


class TestChatEventBaseline:
    """录制五条链路的**事件形状**（重构前的锚点）。"""

    async def _recordAll(self, client, dbSession, monkeypatch) -> dict[str, Any]:
        config, _ds = await seedChatFixture(dbSession)
        llm = installChatFakes(monkeypatch, config)

        # ---- 1. 同步 ----
        syncResp = await client.post(
            "/api/v1/chat", json=chatPayload("各供应商的收货数量是多少？", sessionId="p101-sync")
        )
        assert syncResp.status_code == 200, syncResp.text
        syncBody = syncResp.json()
        syncRecord = {
            "httpStatus": syncResp.status_code,
            "responseKeys": sorted(syncBody.keys()),
            "carriesCitations": "citations" in syncBody,
            "carriesExecutionNo": any(
                key in syncBody for key in ("executionId", "executionNo", "runId")
            ),
            # P1-01 切片一：统一身份与执行号
            "executionIdPresent": bool(syncBody.get("executionId")),
            "intent": syncBody.get("intent"),
        }

        # ---- 2. 流式 ----
        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="p101-stream"),
        ) as stream:
            streamText = "".join([chunk async for chunk in stream.aiter_text()])
        frames = _parseSse(streamText)
        streamRecord = {
            "eventOrder": [name for name, _ in frames],
            "eventKeys": {name: sorted(data.keys()) for name, data in frames},
            "hasDoneEvent": any(name == "done" for name, _ in frames),
            "carriesCitationsEvent": any(
                name in ("qa_citations",) for name, _ in frames
            ),
            # done 事件带执行号（与同步响应同一把号）
            "doneCarriesExecutionId": any(
                name == "done" and "executionId" in data for name, data in frames
            ),
        }

        # ---- 3. 多轮（同会话第二轮）----
        firstTurn = await client.post(
            "/api/v1/chat", json=chatPayload("各供应商的收货数量是多少？", sessionId="p101-turn")
        )
        assert firstTurn.status_code == 200, firstTurn.text
        secondTurn = await client.post(
            "/api/v1/chat", json=chatPayload("再看一次按名称汇总", sessionId="p101-turn")
        )
        assert secondTurn.status_code == 200, secondTurn.text
        multiTurnRecord = {
            "secondTurnStatus": secondTurn.status_code,
            "secondTurnIntent": secondTurn.json().get("intent"),
            "state": await _stateOf(dbSession, "p101-turn"),
            "messageCount": await _messageCount(dbSession, "p101-turn"),
        }

        # ---- 4. 取消（客户端中途断开）----
        framesBeforeAbort: list[str] = []
        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="p101-cancel"),
        ) as stream:
            async for chunk in stream.aiter_text():
                if chunk.strip():
                    framesBeforeAbort.append(chunk)
                break  # 只读第一帧就断开 ⇒ 模拟客户端取消
        cancelRecord = {
            "framesBeforeAbort": len(framesBeforeAbort),
            "messageCountAfterAbort": await _messageCount(dbSession, "p101-cancel"),
            "state": await _stateOf(dbSession, "p101-cancel"),
        }

        # ---- 5. 重试（同一问题再问一次）----
        retryFirst = await client.post(
            "/api/v1/chat", json=chatPayload("重试问题", sessionId="p101-retry")
        )
        assert retryFirst.status_code == 200, retryFirst.text
        retrySecond = await client.post(
            "/api/v1/chat", json=chatPayload("重试问题", sessionId="p101-retry")
        )
        assert retrySecond.status_code == 200, retrySecond.text
        retryState = await _stateOf(dbSession, "p101-retry")
        retryRecord = {
            "secondRunStatus": retrySecond.status_code,
            "secondRunIntent": retrySecond.json().get("intent"),
            "state": retryState,
            "messageCount": await _messageCount(dbSession, "p101-retry"),
            "llmCalls": len(llm.calls),
        }

        return {
            "sync": syncRecord,
            "stream": streamRecord,
            "multiTurn": multiTurnRecord,
            "cancel": cancelRecord,
            "retry": retryRecord,
        }

    async def test_chat_event_baseline_matches_recorded_artifact(
        self, client, dbSession, monkeypatch
    ) -> None:
        """产物 == 当前行为；``P101_RECORD=1`` 时重写产物。"""
        recorded = await self._recordAll(client, dbSession, monkeypatch)
        payload = {
            "schema": "p101.chat-event-baseline/1",
            "note": (
                "P1-01 重构前的旧链路事件基线：录事件名与键集，不录正文/数据值。"
                "改动旧链路 ⇒ 显式 P101_RECORD=1 重录并说明差异。"
            ),
            "recorded": recorded,
        }
        if os.environ.get("P101_RECORD") == "1":
            _ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
            _ARTIFACT.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            pytest.skip("已重录基线产物（P101_RECORD=1）")

        assert _ARTIFACT.exists(), (
            f"基线产物缺失：{_ARTIFACT}（首次录制请跑 P101_RECORD=1）"
        )
        expected = json.loads(_ARTIFACT.read_text(encoding="utf-8"))
        assert recorded == expected["recorded"], (
            "旧链路事件形状变了 —— 重构前请核对差异并显式重录"
            "（P101_RECORD=1），不要默默改基线"
        )


    async def test_execution_id_is_present_in_both_entries(
        self, client, dbSession, monkeypatch
    ) -> None:
        """P1-01 切片一：执行号在**同步响应**与**流式 done 事件**都出现。

        作用：调用方能把「一条回答」与「它的证据 / 步骤 / 消息行」对上号
        （此前执行号只在服务端内部，外部无从关联）。
        """
        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)

        syncResp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="p101-exec"),
        )
        assert syncResp.status_code == 200, syncResp.text
        assert syncResp.json().get("executionId"), "同步响应应带 executionId"

        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="p101-exec-stream"),
        ) as stream:
            streamText = "".join([chunk async for chunk in stream.aiter_text()])
        doneFrames = [data for name, data in _parseSse(streamText) if name == "done"]
        assert doneFrames, "流式应产出 done 事件"
        assert doneFrames[-1].get("executionId"), "done 事件应带 executionId"
