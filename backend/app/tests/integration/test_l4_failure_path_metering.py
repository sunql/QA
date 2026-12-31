"""Q4-A03：L4 Agent Loop **失败路径**的 Token 计量回归。

缺陷背景（Q4-A03 取证）
----------------------
仓库硬约束 #3：「**每次 LLM 调用必须记录 Token 消耗与成本**」，且
``app/services/chat_l4.py`` 的模块 docstring 自己写着「含 L4 的 LLM 计量落账
（核心约束 #3 —— 失败路径也是计量路径）」。

但失败路径只覆盖了一半：

- **已覆盖**（``test_l4_agent_loop_metering.py::test_l4_mid_loop_failure_still_meters_spent_tokens``）：
  第 1 轮成功、第 2 轮抛错 ⇒ 第 1 轮的累计 token 由 ``run_agent_loop`` 的
  ``except`` 分支收敛成 ``terminated_reason="error"`` 的正常返回 ⇒ 落台账。
- **未覆盖**（本文件）：**失败的那一轮自己**已经花掉的 token 丢失。

``app/infrastructure/llm/openai_client.py:392-406`` 在「响应已收到、但
tool_calls 后处理解析失败」时会把**已读取**的 usage 挂到 ``LlmClientError.tokens``
上抛（这正是 §15 末尾第 3 项的约定：失败路径也是计量路径）。
而 ``app/services/agent_runtime_service.py:1070`` 的 ``except Exception:`` 把异常
**整个吞掉**、既不读 ``LlmClientError.tokens``、也不调用
``app/services/llm_retry_policy.py::consumedTokens`` ⇒ 那一轮真实计费的钱
在台账、监控埋点、会话成本报表里**全部消失**。

同仓已有正确范式（本次修复对齐它）：
- ``app/services/llm_retry_policy.py:99`` ``consumedTokens(exc)`` —— 用量 SSOT；
- ``app/services/ai_application_answer.py:261-273`` —— 失败路径用 ``consumedTokens``
  补记一条 ``cost_source=estimated`` 的台账行；
- ``app/services/agent_orchestration_metering.py:646-659`` —— 编排侧只信
  ``LlmClientError`` 携带的 token，其它异常一律按未知处理。

本文件走完整 API 链路（``POST /api/v1/chat`` + 真实 PostgreSQL）验证修复。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.domain.exceptions import LlmClientError
from app.domain.models import SessionTokenUsage
from app.models.system_config import SystemConfig
from app.tests.integration.test_chat_api import (
    _FakeAdapter,
    _PipelineLlm,
    _RouterFor,
    _seed,
    _StubEmbeddingService,
)

SESSION_ID = "q4a03-l4-failure-metering"

#: 失败那一轮「已经花掉」的用量（provider 已计费）。
_FAILED_PROMPT_TOKENS = 1500
_FAILED_COMPLETION_TOKENS = 200
#: 成本口径：与 test_chat_api._seed 的单价一致（0.001 in / 0.002 out 每 1k）。
_EXPECTED_COST = Decimal("0.0019")
#: 成本来源：按 ``token_usage_service`` 的 SSOT（:31-33）
#: 「measured = token 由 provider 上报、单价来自 llm_config」——
#: L4 的 ``complete_with_tools`` 是**非流式**调用，异常携带的是**完整**响应 usage
#: （不是流式中断那种「部分用量」）⇒ 属 measured，不是 estimated。
_EXPECTED_COST_SOURCE = "measured"

_QUESTION = "为什么各供应商的收货数量不同？"


@pytest.fixture
async def client(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncClient]:
    """本文件的 client：沿用 integration 目录的「真实 PG + 完整 API 链路」夹具。"""
    from app.tests._orchestration_support import orchestrationClient

    async for apiClient in orchestrationClient(monkeypatch):
        yield apiClient


class _FailingRoundL4Llm(_PipelineLlm):
    """L4 第 1 轮就失败，且异常**携带已消耗 token**。

    复刻真实形态：provider 已返回响应（含 usage），随后 tool_calls 后处理解析失败
    ⇒ ``OpenAiClient.complete_with_tools`` 把 usage 挂到 ``LlmClientError.tokens``
    上抛。此时钱已经花了。

    降级后的 L2/L3 由父类 ``complete`` 正常作答，保证请求仍返回 200 —— 本用例
    验证的是「已经花掉的 token 有没有落台账」，不是降级行为本身。
    """

    def __init__(self) -> None:
        super().__init__()
        self.tool_rounds = 0

    async def complete_with_tools(self, *, messages, tools, tool_choice="auto"):
        self.tool_rounds += 1
        raise LlmClientError(
            "模拟 tool_calls 后处理解析失败（响应已收到、usage 已读取）",
            tokens=(_FAILED_PROMPT_TOKENS, _FAILED_COMPLETION_TOKENS),
        )


async def _seedL4(session) -> tuple:
    """种子：model config + 数据源 + 本体类 + ENABLE_L4_AGENT_LOOP=true。"""
    config, ds = await _seed(session)
    session.add(
        SystemConfig(
            key="ENABLE_L4_AGENT_LOOP", value="true", description="集成测试开启 L4"
        )
    )
    await session.commit()
    return config, ds


def _installL4Fakes(monkeypatch, config, llm) -> None:
    import app.api.v1.chat as chat_module

    monkeypatch.setattr(chat_module._service, "_modelRouter", _RouterFor(config))
    monkeypatch.setattr(chat_module._service, "_llmFactory", lambda c: llm)
    monkeypatch.setattr(
        chat_module._service, "_adapterProvider", lambda dsId, ds: _FakeAdapter()
    )
    monkeypatch.setattr(chat_module._service, "_embedding", _StubEmbeddingService())


async def _ledgerRows(dbSession) -> list[SessionTokenUsage]:
    return [
        row
        for row in (
            await dbSession.execute(
                select(SessionTokenUsage).where(
                    SessionTokenUsage.session_id == SESSION_ID
                )
            )
        )
        .scalars()
        .all()
        if row.purpose == "l4_agent_loop"
    ]


@pytest.mark.asyncio
async def test_l4_failed_round_carries_consumed_tokens_into_ledger(
    client, dbSession, monkeypatch
) -> None:
    """失败那一轮已消耗的 token 必须落台账（``LlmClientError.tokens`` 通道）。

    修复前：``run_agent_loop`` 的 ``except`` 吞掉异常 ⇒ 该轮 token 无处可寻 ⇒
    ``session_token_usage`` 零行（降级后的 L2/L3 用量另有其行，但 L4 这笔账消失）。
    """
    config, ds = await _seedL4(dbSession)
    llm = _FailingRoundL4Llm()
    _installL4Fakes(monkeypatch, config, llm)

    resp = await client.post(
        "/api/v1/chat",
        json={
            "sessionId": SESSION_ID,
            "question": _QUESTION,
            "datasourceId": ds.id,
        },
    )
    assert resp.status_code == 200, resp.text
    # L4 失败 ⇒ 降级 L2/L3（回答不带 [L4:...] 前缀），但请求本身仍是 200。
    assert not resp.json()["answer"].startswith("[L4:"), resp.json()["answer"]
    assert llm.tool_rounds == 1, "L4 应当只跑了一轮就失败"

    rows = await _ledgerRows(dbSession)
    assert len(rows) == 1, (
        "失败那一轮的 LLM 用量必须落且仅落一条 l4_agent_loop 台账，"
        f"实际 {len(rows)} 行"
    )

    row = rows[0]
    assert row.prompt_tokens == _FAILED_PROMPT_TOKENS
    assert row.completion_tokens == _FAILED_COMPLETION_TOKENS
    assert row.total_tokens == _FAILED_PROMPT_TOKENS + _FAILED_COMPLETION_TOKENS
    # modelConfigId 必须透传：None 会让成本无法回溯到单价来源。
    assert row.model_config_id == config.id
    assert row.model_name == "test-model"
    # 成本来源必须是 provider 上报 + config 单价（measured）；不得写成「无法定价」。
    assert row.cost_source == _EXPECTED_COST_SOURCE
    assert row.cost == _EXPECTED_COST


@pytest.mark.asyncio
async def test_l4_failure_without_token_carrier_writes_no_extra_row(
    client, dbSession, monkeypatch
) -> None:
    """异常**不**携带 token 时不得凭空造用量行（0/0 不落行，保持既有口径）。

    这是修复的**反向防线**：若实现里把「异常没带 token」也记成一条 0/0 的行，
    台账会多出无意义的记录，且与「零 token 不落行」的既有口径相悖。
    """

    class _NoTokenL4Llm(_PipelineLlm):
        async def complete_with_tools(self, *, messages, tools, tool_choice="auto"):
            raise LlmClientError("模拟 provider 直接失败（无 usage 可读）")

    config, ds = await _seedL4(dbSession)
    _installL4Fakes(monkeypatch, config, _NoTokenL4Llm())

    resp = await client.post(
        "/api/v1/chat",
        json={
            "sessionId": SESSION_ID,
            "question": _QUESTION,
            "datasourceId": ds.id,
        },
    )
    assert resp.status_code == 200, resp.text

    assert await _ledgerRows(dbSession) == []
